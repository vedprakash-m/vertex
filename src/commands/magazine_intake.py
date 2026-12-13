from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import typer
import yaml

from src.core.journal import PROGRAMS_ROOT
from src.core.jsonl_utils import append_jsonl_lines, read_jsonl_records
from src.core.magazine import reads
from src.core.magazine.intake import (
    build_intake_vetting_proposals,
    decide_intake_rows,
    import_intake_read,
    import_intake_status_result,
)
from src.core.magazine.metrics import (
    build_engagement_issue_row,
    record_metric_summary,
    resolve_metric_anchor,
)
from src.core.magazine.paths import (
    resolve_ingress_file,
    resolve_magazine_path,
)
from src.core.magazine.trend import rewrite_engagement_trend
from src.core.operator_identity import capture_operator_identity
from src.core.workspace_lease import acquire_lease, release_lease
from src.core.yaml_utils import load_yaml_mapping


def intake_import(
    program: str,
    edition: str,
    *,
    read_id: str | None = None,
    status_result: bool = False,
    intent_id: str | None = None,
    file: Path | None = None,
) -> None:
    """Handle `magazine intake import` for read or Ved-run status-result input."""
    program = _identifier(program, "program")
    edition = _identifier(edition, "edition")
    _edition_root, intake_root, _config = _intake_context(program, edition)
    if status_result:
        if read_id is not None or intent_id is None:
            raise typer.BadParameter(
                "Status-result import requires --intent and cannot use --read."
            )
        fallback = file is None
        if file is None:
            source = _find_status_download(intake_root, intent_id)
        else:
            source = resolve_ingress_file(file, maximum_bytes=64 * 1024)
        result = _load_json_object(source)
        if result.get("intent_id") != intent_id:
            raise typer.BadParameter("Status result intent does not match --intent.")
        lease = acquire_lease(
            program,
            f"magazine-intake-{uuid4()}",
            programs_root=_active_programs_root(),
        )
        try:
            closed = import_intake_status_result(intake_root, result)
        finally:
            release_lease(lease, programs_root=_active_programs_root())
        if fallback:
            source.unlink()
        typer.echo(f"intake status closed={len(closed)} intent={intent_id}")
        return
    if read_id is None:
        raise typer.BadParameter("Intake import requires --read or --status-result.")
    summary_path = intake_root / "reads" / read_id / "summary.json"
    if not summary_path.is_file():
        raise typer.BadParameter(f"Intake read summary {read_id!r} was not ingested.")
    lease = acquire_lease(
        program,
        f"magazine-intake-{uuid4()}",
        programs_root=_active_programs_root(),
    )
    try:
        result = import_intake_read(
            intake_root,
            _load_json_object(summary_path),
        )
    finally:
        release_lease(lease, programs_root=_active_programs_root())
    typer.echo(
        "intake read "
        f"id={read_id} changed={len(_sequence(result.get('changed_ids')))} "
        f"rejected={len(_sequence(result.get('rejected_ids')))}"
    )


def intake_vet(
    program: str,
    edition: str,
    *,
    propose: bool = False,
) -> None:
    """Handle agent proposals or Ved's TTY-only intake decisions."""
    program = _identifier(program, "program")
    edition = _identifier(edition, "edition")
    _, intake_root, config = _intake_context(program, edition)
    if not propose and not _process_is_tty():
        raise typer.BadParameter("Intake decisions require an interactive terminal.")
    lease = acquire_lease(
        program,
        f"magazine-intake-{uuid4()}",
        programs_root=_active_programs_root(),
    )
    try:
        proposals = build_intake_vetting_proposals(intake_root)
        if propose:
            target = resolve_magazine_path(
                _active_programs_root(),
                program,
                "intake",
                str(UUID(_text(config.get("list_id"), "intake.list_id"))),
                "proposals.yaml",
            )
            _write_yaml_atomic(target, {
                "schema_version": "3.0",
                "proposals": list(proposals),
            })
            typer.echo(f"intake proposals {len(proposals)} {target}")
            return
        decisions: list[Mapping[str, object]] = []
        identity = capture_operator_identity(
            "magazine-intake-vet",
            require_os_principal=True,
        )
        signed_in = _signed_in_login(intake_root)
        typer.echo(f"Intake login: {signed_in}")
        if not typer.confirm("Is this you?", default=False):
            raise typer.Abort()
        for proposal in proposals:
            typer.echo(json.dumps(
                proposal["content"],
                ensure_ascii=False,
                indent=2,
            ))
            typer.echo(
                f"Proposal: {proposal['proposed_decision']} "
                f"({proposal['proposed_note']})"
            )
            decisions.append({
                "id": proposal["id"],
                "decision": typer.prompt(
                    "Decision (Accepted / Needs info / Declined)"
                ),
                "reasoning": typer.prompt(
                    "Private reasoning (optional)",
                    default="",
                ),
                "note": typer.prompt(
                    "Contributor-safe note",
                    default=str(proposal.get("proposed_note", "")),
                ),
            })
        rows = decide_intake_rows(
            intake_root,
            tuple(decisions),
            login={"login": signed_in, "principal": identity.principal},
            decided_at=datetime.now(UTC),
        )
        intent_id = uuid4().hex
        script = write_intake_status_script(
            intake_root,
            config=config,
            rows=rows,
            intent_id=intent_id,
            login=signed_in,
            os_principal=_text(identity.principal, "os_principal"),
        )
        typer.echo(f"intake status script {script}")
    finally:
        release_lease(lease, programs_root=_active_programs_root())


def write_intake_status_script(
    intake_root: Path,
    *,
    config: Mapping[str, object],
    rows: tuple[Mapping[str, object], ...],
    intent_id: str,
    login: str,
    os_principal: str,
) -> Path:
    """Generate the human-run status script without executing provider writes."""
    issued_at = datetime.now(UTC)
    expires_at = issued_at + timedelta(hours=4)
    list_id = str(UUID(_text(config.get("list_id"), "intake.list_id")))
    site = _text(config.get("site"), "intake.site").rstrip("/")
    columns = _mapping(config.get("columns"), "intake.columns")
    plan = {
        "intent_id": _text(intent_id, "intent_id"),
        "site": site,
        "list_id": list_id,
        "login": _text(login, "login"),
        "issued_at": issued_at.isoformat(),
        "expires_at": expires_at.isoformat(),
        "columns": {
            "status": _text(columns.get("status"), "intake.columns.status"),
            "status_note": _text(
                columns.get("status_note"),
                "intake.columns.status_note",
            ),
            "issue": _text(columns.get("issue"), "intake.columns.issue"),
        },
        "rows": list(rows),
    }
    payload_fingerprint = hashlib.sha256(
        json.dumps(
            plan,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()
    plan["payload_fingerprint"] = payload_fingerprint
    target = intake_root / "scripts" / f"intake-status-{intent_id}.js"
    template = (
        Path(__file__).resolve().parents[2] / "templates" / "intake_status.js"
    ).read_text(encoding="utf-8")
    if "__VERTEX_INTAKE_STATUS_PLAN__" not in template:
        raise ValueError("intake_status.js template placeholder is missing.")
    rendered = template.replace(
        "__VERTEX_INTAKE_STATUS_PLAN__",
        json.dumps(plan, sort_keys=True, separators=(",", ":")),
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(rendered)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    append_jsonl_lines(
        intake_root / "receipts.jsonl",
        (
            json.dumps(
                {
                    "schema_version": "3.0",
                    "record_type": "intent",
                    "operation": "intake_status",
                    "intent_id": plan["intent_id"],
                    "login": plan["login"],
                    "os_principal": _text(os_principal, "os_principal"),
                    "target": {
                        "site": plan["site"],
                        "list_id": plan["list_id"],
                    },
                    "payload_fingerprint": payload_fingerprint,
                    "rows": list(rows),
                    "issued_at": issued_at.isoformat(),
                    "expires_at": expires_at.isoformat(),
                    "outcome": "open",
                    "reason": None,
                },
                sort_keys=True,
                separators=(",", ":"),
            )
            + "\n",
        ),
    )
    return target


def metrics_command(
    program: str,
    edition: str,
    issue: int,
    file: Path | None = None,
) -> None:
    """Record analytics for one published or manual issue."""
    program = _identifier(program, "program")
    edition = _identifier(edition, "edition")
    if file is None:
        raise typer.BadParameter("Metrics recording requires --file.")
    summary = _load_json_object(
        resolve_ingress_file(file, maximum_bytes=64 * 1024)
    )
    plan = summary.get("plan")
    release = summary.get("release")
    if not isinstance(plan, Mapping) or (
        release is not None and not isinstance(release, Mapping)
    ):
        raise typer.BadParameter(
            "Metrics summary must include validated plan and release bindings."
        )
    issue_root = _issue_root(program, edition, issue)
    lease = acquire_lease(
        program,
        f"magazine-metrics-{uuid4()}",
        programs_root=_active_programs_root(),
    )
    try:
        rows = record_metric_summary(
            issue_root,
            summary,
            release=release,
            plan=plan,
        )
    finally:
        release_lease(lease, programs_root=_active_programs_root())
    row = build_engagement_issue_row(
        issue_root,
        release=release,
        plan=plan,
        sent=True,
        withdrawn=bool(release and release.get("withdrawn") is True),
    )
    _write_json_atomic(issue_root / "engagement.json", row)
    typer.echo(f"metrics rows={len(rows)} issue={issue}")


def trend_command(
    program: str,
    edition: str,
    issue: int,
) -> None:
    """Compute the engagement trend for one published or manual issue."""
    program = _identifier(program, "program")
    edition = _identifier(edition, "edition")
    issue_root = _issue_root(program, edition, issue)
    engagement_row_path = issue_root / "engagement.json"
    if not engagement_row_path.is_file():
        if not (issue_root / "metrics.jsonl").is_file():
            raise typer.BadParameter(
                "Trend recording requires previously recorded metrics."
            )
        plan = load_yaml_mapping(issue_root / "plan.yaml")
        archive_root = resolve_magazine_path(
            _active_programs_root(),
            program,
            "archive",
            edition,
            f"issue_{issue:03d}",
        )
        release, archived = _trend_release(archive_root)
        publication = plan.get("publication")
        if publication not in {"manual", "vertex"}:
            if publication is not None or (archived and release is None):
                raise typer.BadParameter(
                    "Trend metrics require a valid publication binding."
                )
            plan = {
                **dict(plan),
                "publication": "vertex" if release is not None else "manual",
            }
        summary = _recorded_metrics_summary(issue_root)
        resolve_metric_anchor(
            issue_root,
            release=release,
            plan=plan,
            pin=summary,
        )
        receipts = read_jsonl_records(
            issue_root / "receipts.jsonl",
            repair_corruption=False,
        )
        sent = any(
            row.get("record_type") == "send_attempt"
            and row.get("status") == "sent"
            for row in receipts
        )
        withdrawn = bool(release and release.get("state") == "withdrawn")
        _write_json_atomic(
            engagement_row_path,
            build_engagement_issue_row(
                issue_root,
                release=release,
                plan=plan,
                sent=sent,
                withdrawn=withdrawn,
            ),
        )
    edition_root = resolve_magazine_path(
        _active_programs_root(),
        program,
        "editions",
        edition,
    )
    rows = tuple(
        _load_json_object(path)
        for path in sorted(
            (edition_root / "issues").glob("issue_*/engagement.json")
        )
    )
    lease = acquire_lease(
        program,
        f"magazine-trend-{uuid4()}",
        programs_root=_active_programs_root(),
    )
    try:
        path = rewrite_engagement_trend(
            edition_root / "engagement.md",
            rows,
        )
    finally:
        release_lease(lease, programs_root=_active_programs_root())
    typer.echo(f"trend {path}")


def _trend_release(
    archive_root: Path,
) -> tuple[Mapping[str, object] | None, bool]:
    revisions = sorted(
        (
            int(path.name.removeprefix("arev_"))
            for path in archive_root.glob("arev_*")
            if path.name.removeprefix("arev_").isdigit()
        ),
        reverse=True,
    )
    for arev in revisions:
        manifest_path = archive_root / f"arev_{arev}" / "manifest.json"
        if not manifest_path.is_file():
            continue
        manifest = _load_json_object(manifest_path)
        binding = _mapping(manifest.get("binding"), "release binding")
        approval = _mapping(
            manifest.get("publisher_approval"),
            "publisher approval",
        )
        return {
            "verified": True,
            "withdrawn": False,
            "published_at": _text(
                approval.get("asserted_at"),
                "publisher_approval.asserted_at",
            ),
            "page_pin": _mapping(
                binding.get("page_pin"),
                "release binding.page_pin",
            ),
            "manifest": manifest,
        }, bool(revisions)
    return None, bool(revisions)


def _recorded_metrics_summary(issue_root: Path) -> Mapping[str, object]:
    recorded_ids = {
        _text(row.get("read_id"), "metric read_id")
        for row in read_jsonl_records(
            issue_root / "metrics.jsonl",
            repair_corruption=False,
        )
    }
    candidates = []
    for path in (issue_root / "browser").glob("*/summary.json"):
        summary = _load_json_object(path)
        if (
            summary.get("purpose") == "metrics"
            and summary.get("read_id") in recorded_ids
        ):
            candidates.append(summary)
    if not candidates:
        raise typer.BadParameter(
            "Trend metrics require a recorded read summary."
        )
    return max(
        candidates,
        key=lambda summary: _text(
            summary.get("observed_at"),
            "metrics observed_at",
        ),
    )


def _intake_context(
    program: str,
    edition: str,
) -> tuple[Path, Path, Mapping[str, object]]:
    edition_root = resolve_magazine_path(
        _active_programs_root(), program, "editions", edition
    )
    edition_path = edition_root / "edition.yaml"
    if not edition_path.is_file():
        raise typer.BadParameter(f"Edition {edition!r} does not exist.")
    config = load_yaml_mapping(edition_path).get("intake")
    raw = _mapping(config, "edition intake")
    if raw.get("enabled") is not True:
        raise typer.BadParameter("Intake is not enabled for this edition.")
    list_id = str(UUID(_text(raw.get("list_id"), "intake.list_id")))
    intake_root = resolve_magazine_path(
        _active_programs_root(), program, "intake", list_id
    )
    return edition_root, intake_root, raw


def _active_programs_root() -> Path:
    configured = os.environ.get("VERTEX_PROGRAMS_ROOT")
    return Path(configured) if configured else PROGRAMS_ROOT


def _issue_root(program: str, edition: str, issue: int) -> Path:
    return resolve_magazine_path(
        _active_programs_root(),
        program,
        "editions",
        edition,
        "issues",
        f"issue_{issue:03d}",
    )


def _signed_in_login(intake_root: Path) -> str:
    index_path = intake_root / "index.json"
    if not index_path.is_file():
        raise typer.BadParameter("A complete intake index is required before vetting.")
    index = _mapping(_load_json_object(index_path), "intake index")
    signed_in = _mapping(index.get("signed_in"), "index.signed_in")
    return _text(signed_in.get("login"), "index.signed_in.login")


def _find_status_download(intake_root: Path, intent_id: str) -> Path:
    identifier = _artifact_id(intent_id)
    receipts_path = intake_root / "receipts.jsonl"
    issued_at: datetime | None = None
    for row in read_jsonl_records(receipts_path, repair_corruption=False):
        if (
            row.get("record_type") == "intent"
            and row.get("operation") == "intake_status"
            and row.get("intent_id") == identifier
        ):
            issued_at = datetime.fromisoformat(
                _text(row.get("issued_at"), "intent.issued_at")
            )
    if issued_at is None:
        raise typer.BadParameter(
            f"No issued intake-status intent {identifier!r} exists."
        )
    try:
        return reads.find_download(
            downloads_dir=Path.home() / "Downloads",
            kind="intake",
            identifier=identifier,
            issued_at=issued_at,
            maximum_bytes=64 * 1024,
        )
    except ValueError as error:
        raise typer.BadParameter(str(error)) from error


def _identifier(value: str, field: str) -> str:
    normalized = value.strip()
    if (
        not normalized
        or normalized in {".", ".."}
        or "/" in normalized
        or "\\" in normalized
    ):
        raise typer.BadParameter(f"{field} has invalid format.")
    return normalized


def _artifact_id(value: str) -> str:
    normalized = _text(value, "intent_id")
    if not all(
        char.isascii() and (char.isalnum() or char in "._-")
        for char in normalized
    ):
        raise typer.BadParameter("intent_id has invalid format.")
    return normalized


def _text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be non-empty text.")
    return value.strip()


def _mapping(value: object, field: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{field} must be an object.")  # noqa: TRY004
    return value


def _sequence(value: object) -> tuple[object, ...]:
    if value is None:
        return ()
    if not isinstance(value, (list, tuple)):
        raise ValueError("Expected sequence.")  # noqa: TRY004
    return tuple(value)


def _load_json_object(path: Path) -> Mapping[str, object]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise typer.BadParameter("Input JSON is malformed.") from error
    return _mapping(payload, str(path))


def _write_yaml_atomic(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            yaml.safe_dump(
                dict(payload),
                handle,
                sort_keys=False,
                allow_unicode=True,
            )
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _write_json_atomic(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(
                dict(payload),
                handle,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
            )
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _process_is_tty() -> bool:
    import sys

    return sys.stdin.isatty() and sys.stdout.isatty()


__all__ = [
    "intake_import",
    "intake_vet",
    "metrics_command",
    "trend_command",
    "write_intake_status_script",
]
