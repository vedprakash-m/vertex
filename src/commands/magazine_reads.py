"""Command handlers for magazine read, record and draft-ingestion surfaces."""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import hashlib
from typing import cast
from uuid import uuid4

import typer

from src.core.journal import PROGRAMS_ROOT
from src.core.jsonl_utils import parse_jsonl_line
from src.core.magazine.downloads import downloads_dir
from src.core.magazine.intake import import_intake_read
from src.core.magazine.paths import (
    resolve_edition_root,
    resolve_ingress_file,
    resolve_program_root,
)
from src.core.magazine.records import load_issue
from src.core.magazine.store import load_edition
from src.core.magazine.reads import (
    ReadRequest,
    ReadPurpose,
    find_download,
    load_read_plan,
    load_read_summary,
    record_read_summary,
    record_save_observation,
    resolve_read_plan,
    write_read_program,
)
from src.core.workspace_lease import acquire_lease, release_lease
from src.core.yaml_utils import load_yaml_mapping


def read_command(
    program: str,
    edition: str,
    issue: int | None,
    purpose: str,
    page_url: str | None,
    items: str | None,
) -> None:
    """Issue one contained read plan and the configured read wrapper."""
    programs_root = _active_programs_root()
    item_ids = (
        tuple(value.strip() for value in items.split(",") if value.strip())
        if items
        else ()
    )
    read_purpose = purpose.strip()
    if read_purpose not in {
        "pin",
        "check",
        "publish",
        "metrics",
        "intake-index",
        "intake-content",
    }:
        raise typer.BadParameter("--purpose is invalid")
    plan = resolve_read_plan(
        ReadRequest(
            program_id=program.strip(),
            edition_id=edition.strip(),
            issue=issue,
            purpose=cast(ReadPurpose, read_purpose),
            page_url=page_url,
            item_ids=item_ids,
        ),
        programs_root=programs_root,
        now=datetime.now(timezone.utc),
    )
    plan_path, wrapper_path = write_read_program(
        plan,
        programs_root=programs_root,
    )
    typer.echo(f"Read {plan.read_id}")
    typer.echo(f"Plan {plan_path}")
    typer.echo(f"Wrapper {wrapper_path}")
    for key, url in plan.urls:
        typer.echo(f"{key}: {url}")
    if plan.runner == "agent":
        typer.echo(
            f"Next: run the wrapper with the browser tool, save its JSON to "
            f"{wrapper_path.parent / 'summary.json'}, then run record --read "
            f"{plan.read_id}."
        )
    else:
        typer.echo(
            f"Next: Ved runs {wrapper_path} in the SharePoint tab, then record "
            f"--read {plan.read_id}."
        )


def record_read_command(
    program: str,
    edition: str,
    read_id: str,
    file: Path | None,
    now: datetime | None = None,
) -> None:
    """Validate and record one page, metrics or intake read."""
    programs_root = _active_programs_root()
    read_plan_path = _find_plan(
        program.strip(),
        edition.strip(),
        read_id.strip(),
    )
    plan = load_read_plan(read_plan_path)
    summary_path = read_plan_path.parent / "summary.json"
    download: Path | None = None
    source = file
    if source is None and summary_path.is_file():
        source = summary_path
    if source is None and plan.runner == "console":
        download = find_download(
            downloads_dir=downloads_dir(
                load_edition(
                    resolve_program_root(programs_root, plan.program_id),
                    plan.edition_id,
                )
            ),
            kind="read",
            identifier=plan.read_id,
            issued_at=plan.issued_at,
            maximum_bytes=64 * 1024,
        )
        source = download
    if source is None:
        raise typer.BadParameter(
            f"Read summary is missing; expected {summary_path}."
        )
    if source.stat().st_size > 64 * 1024:
        raise typer.BadParameter("Read summary exceeds the 64 KB maximum.")
    try:
        source = resolve_ingress_file(source, maximum_bytes=64 * 1024)
    except ValueError as error:
        if "contain one object" in str(error):
            raise typer.BadParameter(
                "Read summary must contain one JSON object."
            ) from error
        raise typer.BadParameter(str(error)) from error
    raw = source.read_bytes()
    try:
        payload = parse_jsonl_line(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as error:
        raise typer.BadParameter("Read summary JSON is malformed.") from error
    if not isinstance(payload, dict):
        raise typer.BadParameter("Read summary must contain one JSON object.")
    summary = load_read_summary(
        plan,
        payload,
        now=now or datetime.now(timezone.utc),
    )
    edition_root = resolve_edition_root(
        programs_root,
        plan.program_id,
        plan.edition_id,
    )
    lease = acquire_lease(
        plan.program_id,
        f"magazine-read-{uuid4()}",
        programs_root=programs_root,
    )
    try:
        if summary_path.exists() and summary_path.read_bytes() != raw:
            raise typer.BadParameter(
                "read_id is already bound to different summary bytes"
            )
        if plan.purpose in {"intake-index", "intake-content"}:
            intake_root = (
                resolve_program_root(programs_root, plan.program_id)
                / "magazine"
                / "intake"
                / str(plan.target["list_id"])
            )
            import_intake_read(
                intake_root,
                payload,
            )
            result = "imported"
        else:
            publish_binding = None
            if plan.purpose == "publish":
                if plan.issue is None:
                    raise typer.BadParameter("Publish read plan is missing its issue.")
                publish_binding = _publish_binding(edition_root, plan.issue)
            records_path = record_read_summary(
                plan,
                summary,
                edition_root=edition_root,
                publish_binding=publish_binding,
            )
            result = records_path.name
            if plan.purpose == "metrics":
                _write_metrics_outputs(
                    programs_root,
                    plan.program_id,
                    plan.edition_id,
                    plan.issue,
                    pin_epoch=plan.pin_epoch,
                )
        _write_bytes_atomic(summary_path, raw)
    finally:
        release_lease(
            lease,
            programs_root=programs_root,
            require_unchanged=True,
        )
    if download is not None:
        download.unlink()
    typer.echo(f"{plan.purpose} {summary.read_id} {result}")


def record_draft_command(
    program: str,
    edition: str,
    issue: int,
    intent_id: str,
    file: Path | None,
    now: datetime | None = None,
) -> None:
    """Validate and reconcile one Ved-run save download."""
    programs_root = _active_programs_root()
    edition_root = resolve_edition_root(programs_root, program, edition)
    issue_root = edition_root / "issues" / f"issue_{issue:03d}"
    receipts_path = issue_root / "receipts.jsonl"
    lease = acquire_lease(
        program,
        f"magazine-draft-record-{uuid4()}",
        programs_root=programs_root,
    )
    try:
        loaded = load_issue(
            resolve_program_root(programs_root, program),
            edition,
            issue,
        )
        intent = _open_intent(loaded.receipts, intent_id)
        download: Path | None = None
        source = file
        if source is None:
            download = find_download(
                downloads_dir=downloads_dir(
                    load_edition(
                        resolve_program_root(programs_root, program),
                        edition,
                    )
                ),
                kind="save",
                identifier=intent_id,
                issued_at=_parse_time(intent.get("issued_at"), "intent issued_at"),
                maximum_bytes=2 * 1024 * 1024,
            )
            source = download
        if source.stat().st_size > 2 * 1024 * 1024:
            raise typer.BadParameter("Save download exceeds the 2 MB maximum.")
        try:
            source = resolve_ingress_file(
                source,
                maximum_bytes=2 * 1024 * 1024,
            )
        except ValueError as error:
            if "contain one object" in str(error):
                raise typer.BadParameter(
                    "Save download must contain one JSON object."
                ) from error
            raise typer.BadParameter(str(error)) from error
        raw = source.read_bytes()
        try:
            observation = parse_jsonl_line(raw.decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError) as error:
            raise typer.BadParameter("Save download JSON is malformed.") from error
        if not isinstance(observation, dict):
            raise typer.BadParameter("Save download must contain one JSON object.")
        payload = _approved_save_payload(issue_root, intent)
        render_digest, field_hashes = _expected_save_fields(
            issue_root, intent, payload=payload,
        )
        if intent.get("render_digest") != render_digest:
            raise typer.BadParameter("Approved render changed since the save intent.")
        record = record_save_observation(
            receipts_path=receipts_path,
            intent=intent,
            observation=observation,
            download_bytes=raw,
            expected_render_digest=render_digest,
            expected_field_hashes=field_hashes,
            now=now or datetime.now(timezone.utc),
            expected_canvas_hashes=_expected_canvas_hashes(payload, intent),
        )
        if download is not None:
            download.unlink()
    finally:
        release_lease(
            lease,
            programs_root=programs_root,
            require_unchanged=True,
        )
    typer.echo(
        f"draft {intent_id} {record['outcome']} "
        f"{record.get('version') or ''}".rstrip()
    )


def _find_plan(program: str, edition: str, read_id: str) -> Path:
    if not read_id or Path(read_id).name != read_id:
        raise typer.BadParameter("read_id must be one safe name component.")
    programs_root = _active_programs_root()
    edition_root = resolve_edition_root(programs_root, program, edition)
    magazine_root = resolve_program_root(programs_root, program) / "magazine"
    candidates = [
        path
        for path in (
            *edition_root.glob(f"issues/issue_*/browser/{read_id}/plan.json"),
            *magazine_root.glob(f"intake/*/reads/{read_id}/plan.json"),
        )
        if path.is_file() and path.resolve().is_relative_to(
            magazine_root.resolve()
        )
    ]
    if not candidates:
        raise typer.BadParameter(f"Read plan {read_id!r} was not found.")
    if len(candidates) != 1:
        raise typer.BadParameter(f"Read plan {read_id!r} is ambiguous.")
    return candidates[0]


def _write_bytes_atomic(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        with temporary.open("wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _active_programs_root() -> Path:
    configured = os.environ.get("VERTEX_PROGRAMS_ROOT")
    return Path(configured).expanduser().resolve() if configured else PROGRAMS_ROOT


def _open_intent(
    receipts: tuple[Mapping[str, object], ...],
    intent_id: str,
) -> dict[str, object]:
    if not receipts:
        raise typer.BadParameter("No open save intent exists.")
    intents: list[dict[str, object]] = []
    closed: set[str] = set()
    legacy_seen = False
    for item in receipts:
        if not isinstance(item, Mapping):
            raise typer.BadParameter("Receipt journal contains a non-object row.")
        row = dict(item)
        if row.get("schema_version") != "3.0":
            legacy_seen = True
            continue
        if (
            row.get("record_type") == "intent"
            and row.get("operation") == "save"
            and row.get("intent_id") == intent_id
        ):
            intents.append(row)
        if (
            row.get("record_type") == "observation"
            and row.get("kind") == "draft"
            and row.get("outcome") in {"match", "mismatch", "failed"}
            and row.get("intent_id") == intent_id
        ):
            closed.add(intent_id)
    if not intents:
        if legacy_seen:
            raise typer.BadParameter("LEGACY RECORDS: re-pin this issue.")
        raise typer.BadParameter(f"No open save intent {intent_id!r} exists.")
    if intent_id in closed:
        raise typer.BadParameter(f"Save intent {intent_id!r} is already closed.")
    return intents[-1]


def _expected_save_fields(
    issue_root: Path,
    intent: Mapping[str, object] | None = None,
    *,
    payload: Mapping[str, object] | None = None,
) -> tuple[str, dict[str, str]]:
    from src.core.magazine.bundle import _sharepoint_topic

    if payload is None:
        payload = _approved_save_payload(issue_root, intent)
    revision = _latest_render_revision(issue_root)
    if payload is None:
        raise typer.BadParameter("No approved render revision exists.")
    if revision is not None and not (
        intent is not None and (issue_root / "render" / "bundle" / "save.js").is_file()
    ):
        manifest = json.loads((revision / "manifest.json").read_text(encoding="utf-8"))
        render = manifest.get("render_digest")
        if (
            intent is not None and intent.get("render_digest") is not None
            and render != intent["render_digest"]
        ):
            raise typer.BadParameter("Approved render digest does not match the open intent.")
    else:
        render = intent.get("render_digest") if intent is not None else None
    if not isinstance(render, str):
        raise typer.BadParameter("Render manifest is missing render_digest.")
    if "BannerImageUrl" not in payload or payload["BannerImageUrl"] is None:
        raise typer.BadParameter("Approved save payload is missing banner.")
    from src.core.magazine.canvas import with_description_settings

    values = {
        "title": payload.get("Title"),
        "topic": payload.get("TopicHeader", _sharepoint_topic(payload.get("LayoutWebpartsContent"))),
        "banner": payload.get("BannerImageUrl"),
        "description": payload.get("Description", ""),
        "canvas": with_description_settings(payload.get("CanvasContent1")),
        "layout": payload.get("LayoutWebpartsContent"),
    }
    hashes = {
        key: hashlib.sha256(_field_text(value)).hexdigest()
        for key, value in values.items()
    }
    return render, hashes


def _approved_save_payload(
    issue_root: Path, intent: Mapping[str, object] | None,
) -> Mapping[str, object] | None:
    from src.core.magazine.bundle import _sharepoint_payload

    script = issue_root / "render" / "bundle" / "save.js"
    if script.is_file() and intent is not None:
        values: dict[str, object] = {}
        for line in script.read_text(encoding="utf-8").splitlines():
            for name in ("PAYLOAD", "INTENT"):
                prefix = f"const {name} = "
                if line.startswith(prefix) and line.endswith(";"):
                    if name in values:
                        raise typer.BadParameter("Approved save bundle contains duplicate bindings.")
                    try:
                        values[name] = json.loads(line[len(prefix):-1])
                    except json.JSONDecodeError as error:
                        raise typer.BadParameter("Approved save bundle binding is malformed.") from error
        payload, embedded = values.get("PAYLOAD"), values.get("INTENT")
        if not isinstance(payload, Mapping) or not isinstance(embedded, Mapping):
            raise typer.BadParameter("Approved save bundle is missing payload or intent.")
        if (
            embedded.get("intent_id") != intent.get("intent_id")
            or embedded.get("render_digest") != intent.get("render_digest")
            or embedded.get("payload_fingerprint") != intent.get("payload_fingerprint")
            or hashlib.sha256(_field_text(payload)).hexdigest() != intent.get("payload_fingerprint")
        ):
            raise typer.BadParameter("Approved save bundle does not match the open intent.")
        return dict(payload)
    revision = _latest_render_revision(issue_root)
    if revision is None:
        return None
    payload = json.loads((revision / "payload.json").read_text(encoding="utf-8"))
    sharepoint = _sharepoint_payload(payload)
    if (
        intent is not None and intent.get("payload_fingerprint") is not None
        and hashlib.sha256(_field_text(sharepoint)).hexdigest() != intent["payload_fingerprint"]
    ):
        raise typer.BadParameter("Approved render payload does not match the open intent.")
    return sharepoint


def _latest_render_revision(issue_root: Path) -> Path | None:
    return max(
        (
            path
            for path in (issue_root / "render").glob("rev_*")
            if path.is_dir()
            and path.name.removeprefix("rev_").isdigit()
        ),
        key=lambda path: int(path.name.removeprefix("rev_")),
        default=None,
    )


def _expected_canvas_hashes(
    payload: Mapping[str, object] | None, intent: Mapping[str, object],
) -> tuple[str, ...]:
    from src.core.magazine.canvas import predicted_canvas_hash, with_description_settings

    if payload is None or "CanvasContent1" not in payload:
        return ()
    target = intent.get("target", intent.get("page"))
    if not isinstance(target, Mapping) or not isinstance(target.get("site"), str):
        return ()
    canvas = with_description_settings(payload["CanvasContent1"])
    raw = hashlib.sha256(_field_text(canvas)).hexdigest()
    return tuple(dict.fromkeys((raw, predicted_canvas_hash(canvas, target["site"]))))


def _publish_binding(
    edition_root: Path,
    issue: int,
) -> dict[str, object]:
    from src.core.magazine.archive import load_release, verify_release

    program_root = edition_root.parents[2]
    archive_root = (
        program_root
        / "magazine"
        / "archive"
        / edition_root.name
        / f"issue_{issue:03d}"
    )
    revisions = []
    for path in archive_root.glob("arev_*") if archive_root.is_dir() else ():
        suffix = path.name.removeprefix("arev_")
        if not path.is_dir() or not suffix.isdigit():
            continue
        release = load_release(program_root, edition_root.name, issue, int(suffix))
        if release is not None and verify_release(release):
            revisions.append(release)
    release = max(revisions, key=lambda value: value.arev, default=None)
    if release is None:
        raise typer.BadParameter("Publish read requires a confirmed release.")
    manifest = json.loads((release.path / "manifest.json").read_text(encoding="utf-8"))
    binding = manifest.get("binding")
    approval = manifest.get("publisher_approval")
    page_pin = binding.get("page_pin") if isinstance(binding, dict) else None
    page = page_pin.get("identity") if isinstance(page_pin, dict) else None
    required = (
        binding.get("render_digest") if isinstance(binding, dict) else None,
        binding.get("page_version") if isinstance(binding, dict) else None,
        approval.get("asserted_at") if isinstance(approval, dict) else None,
    )
    if (
        not isinstance(page, dict)
        or not all(isinstance(value, str) and value for value in required)
    ):
        raise typer.BadParameter("Confirmed release binding is incomplete.")
    return {
        "render_digest": required[0],
        "archive_digest": release.archive_digest,
        "page": dict(page),
        "page_version": required[1],
        "approved_at": required[2],
    }


def _write_metrics_outputs(
    programs_root: Path,
    program: str,
    edition: str,
    issue: int | None,
    *,
    pin_epoch: int,
) -> None:
    from src.core.magazine.metrics import (
        build_engagement_issue_row,
        resolve_metric_anchor,
    )
    from src.core.magazine.trend import rewrite_engagement_trend

    if issue is None:
        raise typer.BadParameter("Metrics read plan is missing its issue.")
    loaded = load_issue(
        resolve_program_root(programs_root, program),
        edition,
        issue,
    )
    issue_root = (
        resolve_edition_root(programs_root, program, edition)
        / "issues"
        / f"issue_{issue:03d}"
    )
    edition_path = issue_root.parents[1] / "edition.yaml"
    edition_config = load_yaml_mapping(edition_path)
    metrics_plan = dict(loaded.plan)
    metrics_plan.setdefault("publication", "vertex")
    metrics_plan.setdefault("issue", issue)
    metrics_plan.setdefault("prior_owner_ids", ())
    metrics_plan.setdefault(
        "adoption_row_labels",
        edition_config.get("adoption_row_labels", ()),
    )
    release = (
        _metrics_release(
            loaded.receipts,
            loaded.releases,
            issue_root.parents[1],
            edition,
            issue,
        )
        if metrics_plan["publication"] == "vertex"
        else None
    )
    pin = next(
        (
            row
            for row in reversed(loaded.receipts)
            if row.get("record_type") == "observation"
            and row.get("kind") == "pin"
            and row.get("pin_epoch") == pin_epoch
            and row.get("result") == "match"
        ),
        {},
    )
    resolve_metric_anchor(
        issue_root,
        plan=metrics_plan,
        release=release,
        pin=pin,
    )
    engagement = build_engagement_issue_row(
        issue_root,
        release=release,
        plan=metrics_plan,
        sent=True,
        withdrawn=bool(release and release.get("withdrawn") is True),
    )
    _write_bytes_atomic(
        issue_root / "engagement.json",
        json.dumps(engagement, sort_keys=True, separators=(",", ":")).encode("utf-8")
        + b"\n",
    )
    rows = tuple(
        json.loads(path.read_bytes())
        for path in sorted(
            issue_root.parents[1].glob("issues/issue_*/engagement.json")
        )
    )
    rewrite_engagement_trend(issue_root.parents[1] / "engagement.md", rows)


def _metrics_release(
    receipts: tuple[Mapping[str, object], ...],
    releases: tuple[Mapping[str, object], ...],
    edition_root: Path,
    edition: str,
    issue: int,
) -> Mapping[str, object]:
    published = next(
        (
            row
            for row in reversed(receipts)
            if row.get("record_type") == "observation"
            and row.get("kind") == "publish"
            and row.get("result") == "match"
        ),
        None,
    )
    revision = next(
        (
            row
            for row in reversed(releases)
            if row.get("state") == "released"
        ),
        None,
    )
    if published is None or revision is None:
        raise typer.BadParameter("Metrics require a verified release.")
    binding = revision.get("binding")
    page_pin = binding.get("page_pin") if isinstance(binding, Mapping) else None
    observed_at = published.get("observed_at")
    if not isinstance(page_pin, Mapping) or not isinstance(observed_at, str):
        raise typer.BadParameter("Verified release is missing its binding.")
    arev = revision.get("arev")
    if isinstance(arev, bool) or not isinstance(arev, int):
        raise typer.BadParameter("Verified release is missing its revision.")
    archive_root = (
        edition_root.parents[2]
        / "magazine"
        / "archive"
        / edition
        / f"issue_{issue:03d}"
        / f"arev_{arev}"
    )
    items = tuple(
        {
            "kind": payload.get("kind"),
            "owner_entity_id": payload.get("owner"),
            "row_label": payload.get("row_label"),
        }
        for path in sorted((archive_root / "inputs" / "items").glob("*.yaml"))
        if (payload := load_yaml_mapping(path))
    )
    return {
        "verified": True,
        "withdrawn": False,
        "published_at": observed_at,
        "page_pin": dict(page_pin),
        "items": items,
    }


def _field_text(value: object) -> bytes:
    if value is None:
        text = ""
    elif isinstance(value, str):
        text = value
    else:
        text = json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
    return text.encode("utf-8")


def _parse_time(value: object, name: str) -> datetime:
    if not isinstance(value, str):
        raise typer.BadParameter(f"{name} must be an ISO-8601 string.")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise typer.BadParameter(f"{name} must be an ISO-8601 string.") from error
    if parsed.tzinfo is None:
        raise typer.BadParameter(f"{name} must include a UTC offset.")
    return parsed


__all__ = [
    "read_command",
    "record_draft_command",
    "record_read_command",
]
