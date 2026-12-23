"""Public read-plan and readback contracts for the magazine Ved-run lane."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
from pathlib import Path
import re
from typing import Literal, cast
from urllib.parse import quote, urlparse, urlunparse
from uuid import uuid4

from src.core.jsonl_utils import read_jsonl_records
from src.core.magazine.metrics import manual_pin_publication_time, manual_pin_published_version
from src.core.magazine.paths import (
    resolve_edition_root,
    resolve_issue_root,
    resolve_magazine_root,
    resolve_program_root,
)
from src.core.magazine.records import (
    append_issue_record,
    append_save_observation,
    active_release,
    load_issue,
    load_issue_records,
    ReleaseState,
)
from src.core.yaml_utils import load_yaml_mapping


ReadPurpose = Literal[
    "pin",
    "check",
    "publish",
    "metrics",
    "intake-index",
    "intake-content",
]
ReadRunner = Literal["agent", "console"]


@dataclass(frozen=True, slots=True)
class ReadRequest:
    """One validated page or intake read request."""

    program_id: str
    edition_id: str
    issue: int | None
    purpose: ReadPurpose
    page_url: str | None = None
    item_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ReadPlan:
    """Immutable read plan written beneath the contained browser or intake root."""

    read_id: str
    purpose: ReadPurpose
    pin_epoch: int
    issued_at: datetime
    expires_at: datetime
    runner: ReadRunner
    urls: tuple[tuple[str, str], ...]
    program_id: str
    edition_id: str
    issue: int | None
    target: Mapping[str, object]
    root_relative: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ReadSummary:
    """Validated v3 summary before receipt recording."""

    read_id: str
    purpose: ReadPurpose
    pin_epoch: int
    observed_at: datetime
    runner: ReadRunner
    calls: tuple[Mapping[str, object], ...]
    fields: Mapping[str, object]
    summary_digest: str


def resolve_read_plan(
    request: ReadRequest,
    *,
    programs_root: Path,
    now: datetime,
) -> ReadPlan:
    """Resolve and validate one purpose-specific read plan."""
    if request.purpose not in {
        "pin",
        "check",
        "publish",
        "metrics",
        "intake-index",
        "intake-content",
    }:
        raise ValueError("read purpose is invalid")
    if now.tzinfo is None:
        raise ValueError("read plan time must include a UTC offset")
    issue_is_required = request.purpose not in {"intake-index", "intake-content"}
    if issue_is_required and request.issue is None:
        raise ValueError("issue is required for page reads")
    if not issue_is_required and request.issue is not None:
        raise ValueError("issue must be omitted for intake reads")

    program_root = resolve_program_root(programs_root, request.program_id)
    edition_root = resolve_edition_root(
        programs_root, request.program_id, request.edition_id
    )
    config_path = edition_root / "edition.yaml"
    if not config_path.is_file():
        raise ValueError("edition.yaml is missing")
    config = load_yaml_mapping(config_path)
    sharepoint = config.get("sharepoint")
    if not isinstance(sharepoint, Mapping):
        raise ValueError("sharepoint configuration is missing")
    site = _required_string(sharepoint.get("site"), "sharepoint.site").rstrip("/")
    list_id = _required_string(sharepoint.get("list_id"), "sharepoint.list_id")
    site_url = urlparse(site)
    if site_url.scheme != "https" or not site_url.netloc:
        raise ValueError("sharepoint.site must be an HTTPS URL")

    read_id = uuid4().hex
    urls: tuple[tuple[str, str], ...]
    if request.purpose in {"intake-index", "intake-content"}:
        intake = config.get("intake")
        if not isinstance(intake, Mapping):
            raise ValueError("intake configuration is missing")
        intake_list = _required_string(
            intake.get("list_id"), "intake.list_id"
        )
        columns_raw = intake.get("columns")
        if not isinstance(columns_raw, Mapping):
            raise ValueError("intake.columns is missing")
        columns = {
            name: _required_string(
                columns_raw.get(name),
                f"intake.columns.{name}",
            )
            for name in (
                "title",
                "owner",
                "team",
                "kind",
                "problem",
                "what_changed",
                "before_and_after",
                "evidence",
                "try_it",
                "restricted_content",
                "status",
                "status_note",
                "issue",
            )
        }
        target: dict[str, object] = {
            "site": site,
            "list_id": intake_list,
            "columns": columns,
        }
        if request.purpose == "intake-index":
            urls = (
                (
                    "intake-index",
                    f"{site}/_api/v2.1/sites/root/lists/{intake_list}/items"
                    "?$select=id,eTag,lastModifiedDateTime&$expand=fields&$top=500",
                ),
                (
                    "current-user",
                    f"{site}/_api/web/currentuser"
                    "?$select=Id,LoginName,Title,Email",
                ),
            )
        else:
            if len(request.item_ids) < 1 or len(request.item_ids) > 15:
                raise ValueError("intake-content requires 1 to 15 item IDs")
            urls = tuple(
                (
                    f"intake-item:{item_id}",
                    f"{site}/_api/v2.1/sites/root/lists/{intake_list}/items/"
                    f"{quote(item_id, safe='')}?$expand=fields",
                )
                for item_id in request.item_ids
            )
        runner: ReadRunner = "agent"
        pin_epoch = 0
        root_relative = ("intake", intake_list, "reads", read_id)
    else:
        issue_root = resolve_issue_root(
            programs_root, request.program_id, request.edition_id, request.issue or 0
        )
        loaded = load_issue(program_root, request.edition_id, request.issue or 0)
        latest_pin = _latest_pin(loaded.receipts)
        if request.purpose == "pin":
            if not request.page_url:
                raise ValueError("page URL is required for pin reads")
            page_url = _contained_page_url(site, request.page_url)
            target = {
                "site": site,
                "list_id": list_id,
                "item_id": "",
                "file_name": Path(urlparse(page_url).path).name,
                "page_url": page_url,
            }
            urls = _page_urls(
                site,
                list_id,
                "{item}",
                pin_path=urlparse(page_url).path,
                file_path=urlparse(page_url).path,
            )
            pin_epoch = (latest_pin[0] + 1) if latest_pin else 1
        else:
            if latest_pin is None:
                raise ValueError("No matching page pin exists for this read")
            pin_epoch, page = latest_pin
            item_id = str(page["item_id"])
            page_url = str(page.get("page_url") or "")
            target = dict(page)
            if not page_url:
                page_url = _page_url_from_identity(page)
                target["page_url"] = page_url
            urls = _page_urls(
                site,
                list_id,
                item_id,
                file_path=urlparse(page_url).path,
            )
            if request.purpose == "metrics":
                anchor = (now.date() - timedelta(days=30)).isoformat()
                today = now.date().isoformat()
                urls = (
                    (
                        "analytics-lifetime",
                        f"{site}/_api/v2.1/sites/root/lists/"
                        f"{list_id}/items/{item_id}/driveItem/analytics/allTime",
                    ),
                    (
                        "analytics-daily",
                        f"{site}/_api/v2.1/sites/root/lists/"
                        f"{list_id}/items/{item_id}/driveItem/"
                        f"getActivitiesByInterval(startDateTime='{anchor}',"
                        f"endDateTime='{today}',interval='day')",
                    ),
                    (
                        "analytics-window-7",
                        f"{site}/_api/v2.1/sites/root/lists/"
                        f"{list_id}/items/{item_id}/driveItem/"
                        f"getActivitiesByInterval(startDateTime='"
                        f"{(now.date() - timedelta(days=7)).isoformat()}',"
                        f"endDateTime='{today}',interval='week')",
                    ),
                )
            if request.purpose in {"check", "publish"}:
                state = active_release(loaded)
                if state.release is None and request.purpose == "publish":
                    raise ValueError("Publish read requires a confirmed release.")
                if state.release is not None and state.refusal == "release was withdrawn":
                    raise ValueError("Read not ready: release was withdrawn")
                if state.pin_epoch is not None and pin_epoch != state.pin_epoch:
                    raise ValueError("Read not ready: page was re-pinned after release approval")
                draft_version = state.draft_version or _latest_draft_version(loaded.receipts)
                if state.draft_observation_id is not None:
                    target.update(state.fields())
                if isinstance(draft_version, str):
                    target["expected_version"] = (
                        _next_major_version(draft_version)
                        if request.purpose == "publish"
                        else draft_version
                    )
        configured_runner = sharepoint.get("page_read_runner", "console")
        if configured_runner not in {"agent", "console"}:
            raise ValueError("sharepoint.page_read_runner must be agent or console")
        runner = cast(
            ReadRunner,
            "agent"
            if request.purpose == "metrics"
            else configured_runner
        )
        root_relative = ("issues", f"issue_{request.issue:03d}", "browser", read_id)

    issued_at = now.astimezone(timezone.utc).replace(microsecond=0)
    return ReadPlan(
        read_id=read_id,
        purpose=request.purpose,
        pin_epoch=pin_epoch,
        issued_at=issued_at,
        expires_at=issued_at + timedelta(hours=2),
        runner=runner,
        urls=urls,
        program_id=request.program_id,
        edition_id=request.edition_id,
        issue=request.issue,
        target=target,
        root_relative=root_relative,
    )


def write_read_program(
    plan: ReadPlan,
    *,
    programs_root: Path,
) -> tuple[Path, Path]:
    """Write plan.json and the selected guest or console wrapper."""
    edition_root = resolve_edition_root(programs_root, plan.program_id, plan.edition_id)
    if len(plan.urls) > 256:
        raise ValueError("read plan exceeds the 256-operation budget")
    base = (
        resolve_magazine_root(programs_root, plan.program_id)
        if plan.purpose.startswith("intake-")
        else edition_root
    )
    root = base.joinpath(*plan.root_relative)
    if not root.resolve().is_relative_to(base.resolve()):
        raise ValueError("read plan output escapes its authorized root")
    plan_payload = {
        "schema_version": "3.0",
        "read_id": plan.read_id,
        "program_id": plan.program_id,
        "edition_id": plan.edition_id,
        "purpose": plan.purpose,
        "pin_epoch": plan.pin_epoch,
        "issued_at": _wire_time(plan.issued_at),
        "expires_at": _wire_time(plan.expires_at),
        "runner": plan.runner,
        "urls": [
            {"url_key": key, "url": url}
            for key, url in plan.urls
        ],
        "target": dict(plan.target),
    }
    plan_bytes = _canonical_json(plan_payload) + b"\n"
    if len(plan_bytes) > 64 * 1024:
        raise ValueError("read plan exceeds the 64 KB source budget")
    wrapper_name = "read_guest.js" if plan.runner == "agent" else "read_console.js"
    template = (
        Path(__file__).with_name("templates") / wrapper_name
    ).read_text(encoding="utf-8")
    core = (
        Path(__file__).with_name("templates") / "read_core.js"
    ).read_text(encoding="utf-8")
    replacements = {
        "__VERTEX_PLAN__": _canonical_json(plan_payload).decode("utf-8"),
        "__VERTEX_READ_CORE__": core,
    }
    for marker, value in replacements.items():
        if marker not in template:
            raise ValueError(f"{wrapper_name} is missing required marker {marker}")
        template = template.replace(marker, value)
    wrapper_bytes = template.encode("utf-8")
    if len(wrapper_bytes) > 64 * 1024:
        raise ValueError("read program exceeds the 64 KB source budget")
    root.mkdir(parents=True, exist_ok=True)
    plan_path = root / "plan.json"
    wrapper_path = root / wrapper_name
    plan_path.write_bytes(plan_bytes)
    wrapper_path.write_bytes(wrapper_bytes)
    return plan_path, wrapper_path


def load_read_plan(path: Path) -> ReadPlan:
    """Load one generated v3 read plan for recording."""
    raw = _read_bounded(path, 64 * 1024)
    try:
        payload = json.loads(raw)
    except (UnicodeError, json.JSONDecodeError) as error:
        raise ValueError("read plan JSON is malformed") from error
    if not isinstance(payload, Mapping) or payload.get("schema_version") != "3.0":
        raise ValueError("read plan must use schema version 3.0")
    urls_raw = payload.get("urls")
    target = payload.get("target")
    if not isinstance(urls_raw, list) or not isinstance(target, Mapping):
        raise ValueError("read plan URLs or target are invalid")
    urls: list[tuple[str, str]] = []
    for row in urls_raw:
        if not isinstance(row, Mapping):
            raise ValueError("read plan URL entry must be an object")
        key = row.get("url_key")
        url = row.get("url")
        if not isinstance(key, str) or not isinstance(url, str):
            raise ValueError("read plan URL entry is invalid")
        urls.append((key, url))
    purpose = payload.get("purpose")
    if purpose not in {
        "pin",
        "check",
        "publish",
        "metrics",
        "intake-index",
        "intake-content",
    }:
        raise ValueError("read plan purpose is invalid")
    runner = payload.get("runner")
    if runner not in {"agent", "console"}:
        raise ValueError("read plan runner is invalid")
    parts = path.resolve().parent.name
    del parts
    root = path.parent.parent
    if "intake" in path.parts:
        root_relative = tuple(path.parent.parts[path.parent.parts.index("intake"):])
        issue = None
    else:
        root_relative = tuple(
            path.parent.parts[path.parent.parts.index("issues"):]
        )
        issue_name = path.parent.parts[path.parent.parts.index("issues") + 1]
        match = re.fullmatch(r"issue_(\d{3,})", issue_name)
        if match is None:
            raise ValueError("read plan issue path is invalid")
        issue = int(match.group(1))
    program_index = path.parent.parts.index("magazine") - 1
    program_id = payload.get("program_id", path.parts[program_index])
    edition_id = payload.get("edition_id")
    if not isinstance(program_id, str) or not program_id:
        raise ValueError("read plan program_id is invalid")
    if not isinstance(edition_id, str) or not edition_id:
        try:
            edition_index = path.parent.parts.index("editions")
        except ValueError as error:
            raise ValueError("read plan edition_id is missing") from error
        edition_id = path.parts[edition_index + 1]
    pin_epoch = payload.get("pin_epoch")
    if (
        isinstance(pin_epoch, bool)
        or not isinstance(pin_epoch, int)
        or pin_epoch < (0 if purpose.startswith("intake-") else 1)
    ):
        raise ValueError("read plan pin_epoch is invalid")
    return ReadPlan(
        read_id=str(payload["read_id"]),
        purpose=cast(ReadPurpose, purpose),
        pin_epoch=pin_epoch,
        issued_at=_parse_time(payload.get("issued_at"), "issued_at"),
        expires_at=_parse_time(payload.get("expires_at"), "expires_at"),
        runner=cast(ReadRunner, runner),
        urls=tuple(urls),
        program_id=program_id,
        edition_id=edition_id,
        issue=issue,
        target=dict(target),
        root_relative=root_relative,
    )


def load_read_summary(
    plan: ReadPlan,
    source: Path | Mapping[str, object],
    *,
    now: datetime,
) -> ReadSummary:
    """Contain, parse and validate one read summary without persisting it."""
    if isinstance(source, Path):
        raw = _read_bounded(source, 64 * 1024)
        try:
            payload = json.loads(raw)
        except (UnicodeError, json.JSONDecodeError) as error:
            raise ValueError("Ingress JSON is malformed") from error
    else:
        raw = _canonical_json(source) + b"\n"
        if len(raw) > 64 * 1024:
            raise ValueError("Read summary exceeds the 64 KB maximum")
        payload = dict(source)
    if not isinstance(payload, Mapping):
        raise ValueError("Read summary must contain one object")
    if payload.get("schema_version") != "3.0":
        raise ValueError("Read summary must use schema version 3.0")
    if payload.get("read_id") != plan.read_id:
        raise ValueError("Read summary read_id does not match the plan")
    if payload.get("purpose") != plan.purpose:
        raise ValueError("Read summary purpose does not match the plan")
    if payload.get("pin_epoch") != plan.pin_epoch:
        raise ValueError("Read summary pin_epoch does not match the plan")
    if payload.get("runner") != plan.runner:
        raise ValueError("Read summary runner does not match the plan")
    observed_at = _parse_time(payload.get("observed_at"), "observed_at")
    if now > plan.expires_at.astimezone(timezone.utc):
        raise ValueError("Read plan has expired")
    if observed_at < plan.issued_at.astimezone(timezone.utc):
        raise ValueError("Read summary predates the plan")
    if observed_at > now:
        raise ValueError("Read summary observed_at is in the future")
    if observed_at > plan.expires_at.astimezone(timezone.utc):
        raise ValueError("Read summary exceeds the plan expiry")
    calls_raw = payload.get("calls")
    if not isinstance(calls_raw, list):
        raise ValueError("Read summary calls must be a list")
    calls: list[Mapping[str, object]] = []
    for call in calls_raw:
        if not isinstance(call, Mapping):
            raise ValueError("Read summary call must be an object")
        if call.get("outcome") not in {
            "ok",
            "auth_redirect",
            "not_json",
            "provider_error",
            "retryable_provider_error",
        }:
            raise ValueError("Read summary call outcome is invalid")
        code = call.get("code")
        if code is not None and (
            not isinstance(code, str)
            or re.fullmatch(r"[A-Za-z0-9._-]{1,80}", code) is None
        ):
            raise ValueError("Read summary call code is invalid")
        retry_after = call.get("retry_after_seconds")
        if retry_after is not None and (
            isinstance(retry_after, bool)
            or not isinstance(retry_after, int)
            or retry_after <= 0
        ):
            raise ValueError("Read summary retry_after_seconds is invalid")
        calls.append(dict(call))
    _validate_call_outcomes(plan, calls)
    _validate_summary_target(plan, payload)
    digest = payload.get("summary_digest")
    if not isinstance(digest, str):
        raise ValueError("Read summary digest is required")
    base_keys = {
        "schema_version",
        "read_id",
        "purpose",
        "pin_epoch",
        "observed_at",
        "runner",
        "calls",
        "summary_digest",
    }
    fields = {
        key: value for key, value in payload.items()
        if key not in base_keys
    }
    summary = ReadSummary(
        read_id=plan.read_id,
        purpose=plan.purpose,
        pin_epoch=plan.pin_epoch,
        observed_at=observed_at,
        runner=plan.runner,
        calls=tuple(calls),
        fields=fields,
        summary_digest=digest,
    )
    verify_summary_digest(summary)
    _validate_purpose_fields(summary)
    return summary


def verify_summary_digest(summary: ReadSummary) -> None:
    """Verify the canonical v3 summary digest."""
    payload = {
        **dict(summary.fields),
        "schema_version": "3.0",
        "read_id": summary.read_id,
        "purpose": summary.purpose,
        "pin_epoch": summary.pin_epoch,
        "observed_at": _wire_time(summary.observed_at),
        "runner": summary.runner,
        "calls": [dict(call) for call in summary.calls],
    }
    encoded = _canonical_json(payload)
    actual = hashlib.sha256(encoded).hexdigest()
    if not hmac.compare_digest(actual, summary.summary_digest):
        raise ValueError(
            "RECORD REFUSED: SUMMARY CORRUPT: re-run the read"
        )


def _wire_time(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("summary observed_at must include a UTC offset")
    return (
        value.astimezone(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _canonical_json(value: object) -> bytes:
    _require_canonical_values(value)
    return json.dumps(
        _canonicalize(value),
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=False,
        allow_nan=False,
    ).encode("utf-8")


def _canonicalize(value: object) -> object:
    if isinstance(value, Mapping):
        return {
            key: _canonicalize(value[key])
            for key in sorted(
                value,
                key=lambda item: item.encode("utf-16-be", "surrogatepass"),
            )
        }
    if isinstance(value, (list, tuple)):
        return [_canonicalize(child) for child in value]
    return value


def _require_canonical_values(value: object) -> None:
    if value is None or isinstance(value, (str, bool, int)):
        return
    if isinstance(value, float):
        raise ValueError("Canonical summary values must be integers, not floats")
    if isinstance(value, Mapping):
        for key, child in value.items():
            if not isinstance(key, str):
                raise ValueError("Canonical summary keys must be strings")
            _require_canonical_values(child)
        return
    if isinstance(value, (list, tuple)):
        for child in value:
            _require_canonical_values(child)
        return
    raise ValueError("Canonical summary contains an unsupported value")


def _required_string(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value


def _page_read_record(
    plan: ReadPlan,
    summary: ReadSummary,
    base: Mapping[str, object],
    receipts: tuple[Mapping[str, object], ...],
    state: ReleaseState | None = None,
) -> dict[str, object]:
    page = summary.fields.get("page")
    hashes = summary.fields.get("hashes")
    signed_in = summary.fields.get("signed_in")
    if not isinstance(page, Mapping) or not isinstance(hashes, Mapping):
        raise ValueError("Page read summary is missing page hashes")
    if not isinstance(signed_in, Mapping):
        raise ValueError("Page read summary is missing signed-in identity")
    record: dict[str, object] = {
        **base,
        "page": dict(page),
        "version": summary.fields.get("version"),
        "checked_out": summary.fields.get("checked_out"),
        "field_hashes": dict(hashes),
        "layout_fingerprint": str(hashes["layout"]),
        "page_layout_type": summary.fields.get("page_layout_type"),
        "signed_in": dict(signed_in),
        "result": "match",
        "reasons": [],
    }
    if summary.purpose == "pin":
        for key in ("published_at", "latest_published_version", "latest_published_version_at"):
            if summary.fields.get(key) is not None:
                record[key] = summary.fields[key]
    if summary.fields.get("checked_out") is not False:
        record["result"] = "mismatch"
        record["reasons"] = ["page is checked out"]
    if summary.purpose in {"check", "publish"}:
        if summary.fields.get("page_layout_type") != "Article":
            record["result"] = "mismatch"
            reasons = cast(list[object], record["reasons"])
            reasons.append("page layout type is not Article")
        expected_version = plan.target.get("expected_version")
        if (
            isinstance(expected_version, str)
            and summary.fields.get("version") != expected_version
        ):
            record["result"] = "mismatch"
            reasons = cast(list[object], record["reasons"])
            reasons.append("expected page version is not current")
        exact = state.draft if state is not None else None
        if state is not None and state.draft_observation_id is not None:
            if any(plan.target.get(key) != value for key, value in state.fields().items()):
                if any(key not in plan.target for key in state.fields()):
                    raise ValueError("Read plan lacks release binding; issue a new read")
                raise ValueError("Read plan release binding changed; issue a new read")
            if summary.pin_epoch != state.pin_epoch or plan.pin_epoch != state.pin_epoch:
                raise ValueError("Read plan pin epoch differs from release; issue a new read")
            record.update({key: plan.target[key] for key in state.fields()})
        reference = (
            dict(field_hashes)
            if exact is not None and exact.get("outcome", exact.get("result")) == "match"
            and isinstance(field_hashes := exact.get("field_hashes"), Mapping)
            else None if state is not None and state.draft_observation_id is not None
            else _latest_reference_hashes(receipts)
        )
        if reference is None:
            record["result"] = "mismatch"
            reasons = cast(list[object], record["reasons"])
            reasons.append("no verified draft reference")
        elif dict(hashes) != reference:
            record["result"] = "mismatch"
            reasons = cast(list[object], record["reasons"])
            reasons.append("field hashes changed")
        if state is not None and state.refusal is not None and not (
            summary.purpose == "check" and state.refusal == "no approved release"
        ):
            record["result"] = "mismatch"
            reasons = cast(list[object], record["reasons"])
            reasons.append(state.refusal)
            if summary.purpose == "publish" and state.refusal == "release was withdrawn":
                raise ValueError("Publish read requires an active release.")
    if summary.purpose == "publish":
        version = summary.fields.get("version")
        if not _is_published_major_version(version):
            record["result"] = "mismatch"
            prior_reasons = record["reasons"]
            reasons = list(prior_reasons) if isinstance(prior_reasons, list) else []
            reasons.append("page is not a published major SitePage version")
            record["reasons"] = reasons
    return record


def _latest_reference_hashes(
    receipts: Path | tuple[Mapping[str, object], ...],
) -> dict[str, object] | None:
    if isinstance(receipts, Path):
        receipts = load_issue_records(receipts, issue=1, kind="receipt")
    matches: list[dict[str, object]] = []
    for row in receipts:
        field_hashes = row.get("field_hashes")
        if (
            isinstance(row, Mapping)
            and row.get("kind") == "draft"
            and row.get("outcome", row.get("result")) == "match"
            and isinstance(field_hashes, Mapping)
        ):
            matches.append(dict(field_hashes))
    return matches[-1] if matches else None


def _load_issue_receipts(
    edition_root: Path,
    plan: ReadPlan,
    issue: int,
) -> tuple[Mapping[str, object], ...]:
    receipts_path = (
        edition_root / "issues" / f"issue_{issue:03d}" / "receipts.jsonl"
    )
    if (
        edition_root.name == plan.edition_id
        and edition_root.parent.name == "editions"
    ):
        return load_issue(
            edition_root.parents[2],
            plan.edition_id,
            issue,
        ).receipts
    return load_issue_records(receipts_path, issue=issue, kind="receipt")


def _active_release(edition_root: Path, plan: ReadPlan, issue: int) -> ReleaseState | None:
    if edition_root.name != plan.edition_id or edition_root.parent.name != "editions":
        return None
    return active_release(load_issue(edition_root.parents[2], plan.edition_id, issue))


def _metric_records(summary: ReadSummary) -> tuple[dict[str, object], ...]:
    records: list[dict[str, object]] = []
    lifetime = summary.fields.get("lifetime")
    daily = summary.fields.get("daily")
    windows = summary.fields.get("window_aggregates")
    if isinstance(lifetime, Mapping):
        if _valid_metric(lifetime):
            records.append({
                "schema_version": "3.0",
                "read_id": summary.read_id,
                "observed_at": _wire_time(summary.observed_at),
                "lifetime": "lifetime",
                "views": lifetime["views"],
                "unique_viewers": lifetime["unique_viewers"],
                "complete": lifetime["complete"],
            })
    if isinstance(daily, list):
        for row in daily:
            if not isinstance(row, Mapping) or not _valid_metric(row):
                continue
            records.append({
                "schema_version": "3.0",
                "read_id": summary.read_id,
                "observed_at": _wire_time(summary.observed_at),
                "day": row["date"],
                "views": row["views"],
                "unique_viewers": row["unique_viewers"],
                "complete": row["complete"],
            })
    if isinstance(windows, Mapping):
        for identifier, row in windows.items():
            if not isinstance(row, Mapping) or not _valid_metric(row):
                continue
            records.append({
                "schema_version": "3.0",
                "read_id": summary.read_id,
                "observed_at": _wire_time(summary.observed_at),
                "window": str(identifier),
                "views": row["views"],
                "unique_viewers": row["unique_viewers"],
                "complete": row["complete"],
            })
    if not records:
        raise ValueError("Read summary contains no valid metric rows")
    return tuple(records)


def _require_verified_publish(
    receipts: Path | tuple[Mapping[str, object], ...],
    plan: ReadPlan,
    summary: ReadSummary,
    *,
    manual: bool = False,
) -> None:
    if isinstance(receipts, Path):
        receipts = load_issue_records(receipts, issue=1, kind="receipt")
    if not receipts:
        raise ValueError("Metrics require a matching manual publication pin" if manual else "Metrics require a verified publish observation")
    latest = None
    for row in receipts:
        if (
            isinstance(row, Mapping)
            and row.get("kind") == ("pin" if manual else "publish")
            and row.get("record_type") == "observation"
        ):
            latest = row
    page = summary.fields.get("page")
    published_page = latest.get("page") if isinstance(latest, Mapping) else None
    if (
        latest is None
        or latest.get("result") != "match"
        or latest.get("pin_epoch") != plan.pin_epoch
        or not isinstance(page, Mapping)
        or not isinstance(published_page, Mapping)
        or any(
            published_page.get(key) != page.get(key)
            for key in ("site", "list_id", "item_id", "file_name")
        )
    ):
        raise ValueError("Metrics require a matching manual publication pin" if manual else "Metrics require a verified publish observation")
    if manual:
        published_version = manual_pin_published_version(latest)
        publication_time = manual_pin_publication_time(latest)
        current = summary.fields.get("version")
        observed_published = summary.fields.get("latest_published_version")
        if published_version is None or not isinstance(publication_time, str) or not publication_time:
            raise ValueError("Metrics require a matching manual publication pin for a published version; take a fresh pin.")
        try:
            _parse_time(publication_time, "publication time")
            if current is not None and (
                not isinstance(current, str)
                or _page_version_tuple(current)[0] != _page_version_tuple(published_version)[0]
            ):
                raise ValueError("Metrics page version differs from the manual publication pin; take a fresh pin.")
            if observed_published is not None and observed_published != published_version:
                raise ValueError("Metrics published version differs from the manual publication pin; take a fresh pin.")
        except ValueError as error:
            raise ValueError("Metrics require a matching manual publication pin for a published version; take a fresh pin.") from error


def _valid_metric(row: Mapping[str, object]) -> bool:
    return (
        isinstance(row.get("views"), int)
        and not isinstance(row.get("views"), bool)
        and isinstance(row.get("unique_viewers"), int)
        and not isinstance(row.get("unique_viewers"), bool)
        and isinstance(row.get("complete"), bool)
    )


def _next_major_version(version: str) -> str:
    return f"{_page_version_tuple(version)[0] + 1}.0"


def _is_published_major_version(version: object) -> bool:
    if not isinstance(version, str):
        return False
    try:
        parsed = _page_version_tuple(version)
    except ValueError:
        return False
    return all(component == 0 for component in parsed[1:])


def _page_version_tuple(version: str) -> tuple[int, int, int]:
    parts = version.split(".")
    if (
        len(parts) not in {2, 3}
        or not all(part.isdigit() for part in parts)
    ):
        raise ValueError("Page version is invalid")
    parsed = tuple(int(part) for part in parts)
    padded = parsed + (0,) * (3 - len(parsed))
    return padded[0], padded[1], padded[2]


def _contained_page_url(site: str, page_url: str) -> str:
    parsed = urlparse(page_url)
    configured = urlparse(site)
    if (
        parsed.scheme != "https"
        or parsed.netloc.casefold() != configured.netloc.casefold()
        or not parsed.path.casefold().startswith(
            configured.path.rstrip("/").casefold() + "/"
        )
    ):
        raise ValueError("pin page URL must be on the configured site")
    if parsed.query or parsed.fragment:
        raise ValueError("pin page URL must not contain a query or fragment")
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))


def _page_url_from_identity(page: Mapping[str, object]) -> str:
    return f"{str(page['site']).rstrip('/')}/SitePages/{page['file_name']}"


def _page_urls(
    site: str,
    list_id: str,
    item_id: str,
    *,
    pin_path: str | None = None,
    file_path: str | None = None,
) -> tuple[tuple[str, str], ...]:
    fields = (
        "Title,BannerImageUrl,Description,FileRef,FileLeafRef,"
        "CanvasContent1,LayoutWebpartsContent,OData__UIVersionString,"
        "PromotedState,CheckoutUser/Id,CheckoutUser/Title,"
        "File/Name,File/CheckOutType"
    )
    item = (
        f"{site}/_api/web/lists(guid'{list_id}')/items({item_id})"
        f"?$select={fields}&$expand=CheckoutUser,File"
    )
    rows: list[tuple[str, str]] = []
    if pin_path is not None:
        encoded_path = quote(pin_path, safe="/-_.~")
        rows.append((
            "pin-resolve",
            f"{site}/_api/web/GetFileByServerRelativeUrl("
            f"'{encoded_path}')/ListItemAllFields?$select=ID",
        ))
    rows.extend((
        (
            "site-page",
            f"{site}/_api/sitepages/pages({item_id})",
        ),
        ("item", item),
        (
            "file-state",
            f"{site}/_api/web/GetFileByServerRelativeUrl("
            f"'{quote(file_path or '', safe='/-_.~')}')?$select=CheckOutType",
        ),
        (
            "versions",
            f"{site}/_api/web/lists(guid'{list_id}')/items({item_id})/"
            "versions?$select=VersionLabel,Created",
        ),
        (
            "current-user",
            f"{site}/_api/web/currentuser?$select=Id,LoginName,Title,Email",
        ),
    ))
    return tuple(rows)


def _latest_draft_version(
    receipts: Path | tuple[Mapping[str, object], ...],
) -> str | None:
    if isinstance(receipts, Path):
        receipts = load_issue_records(receipts, issue=1, kind="receipt")
    for row in reversed(receipts):
        version = row.get("version")
        if (
            row.get("record_type") == "observation"
            and row.get("kind") == "draft"
            and row.get("outcome", row.get("result")) == "match"
            and isinstance(version, str)
            and version
        ):
            return version
    return None


def _latest_pin(
    receipts: Path | tuple[Mapping[str, object], ...],
) -> tuple[int, dict[str, object]] | None:
    if isinstance(receipts, Path):
        receipts = load_issue_records(receipts, issue=1, kind="receipt")
    matches: list[tuple[int, dict[str, object]]] = []
    for row in receipts:
        if not isinstance(row, Mapping):
            continue
        if (
            row.get("record_type") != "observation"
            or row.get("kind", row.get("mode")) != "pin"
            or row.get("result", row.get("outcome")) != "match"
        ):
            continue
        page = row.get("page")
        epoch = row.get("pin_epoch")
        if isinstance(page, Mapping) and isinstance(epoch, int):
            matches.append((epoch, dict(page)))
    return max(matches, key=lambda value: value[0]) if matches else None


def _read_bounded(path: Path, maximum: int) -> bytes:
    resolved = path.resolve()
    if not resolved.is_file():
        raise ValueError("Ingress path must name an existing file")
    with resolved.open("rb") as handle:
        raw = handle.read(maximum + 1)
    if len(raw) > maximum:
        raise ValueError(f"Read summary exceeds the 64 KB maximum")
    return raw


def _parse_time(value: object, name: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"{name} must be an ISO-8601 string")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError(f"{name} must be an ISO-8601 string") from error
    if parsed.tzinfo is None:
        raise ValueError(f"{name} must include a UTC offset")
    return parsed.astimezone(timezone.utc)


def _validate_summary_target(
    plan: ReadPlan,
    payload: Mapping[str, object],
) -> None:
    if plan.purpose in {"intake-index", "intake-content"}:
        if payload.get("list_id") != plan.target.get("list_id"):
            raise ValueError("Read summary target list does not match the plan")
        return
    page = payload.get("page")
    if not isinstance(page, Mapping):
        raise ValueError("Read summary page is missing")
    for key in ("site", "list_id", "file_name"):
        expected = plan.target.get(key)
        if expected and page.get(key) != expected:
            raise ValueError(f"Read summary page {key} does not match the plan")
    expected_url = plan.target.get("page_url")
    if (
        expected_url
        and page.get("url", page.get("page_url")) != expected_url
    ):
        raise ValueError("Read summary page URL does not match the plan")
    item_id = plan.target.get("item_id")
    if item_id and page.get("item_id") != item_id:
        raise ValueError("Read summary page item_id does not match the plan")


def _validate_call_outcomes(
    plan: ReadPlan,
    calls: tuple[Mapping[str, object], ...] | list[Mapping[str, object]],
) -> None:
    if plan.purpose == "metrics":
        return
    required = {key for key, _url in plan.urls}
    seen = {str(call.get("url_key")): call for call in calls}
    if not required.issubset(seen):
        raise ValueError("Read summary is missing a planned call")
    if any(
        seen.get(key, {}).get("outcome") != "ok"
        for key in required
    ):
        raise ValueError("RECORD REFUSED: READ INCOMPLETE: re-run the read")


def _validate_purpose_fields(summary: ReadSummary) -> None:
    if summary.purpose in {"pin", "check", "publish"}:
        required = {
            "page",
            "version",
            "versions",
            "latest_published_version",
            "published_at",
            "promoted_state",
            "moderation",
            "checked_out",
            "checkout_user_id",
            "signed_in",
            "hashes",
        }
        missing = required - summary.fields.keys()
        if missing:
            raise ValueError(
                f"Page read summary is missing {sorted(missing)[0]}"
            )
        hashes = summary.fields["hashes"]
        if not isinstance(hashes, Mapping) or set(hashes) != {
            "title",
            "topic",
            "banner",
            "description",
            "canvas",
            "layout",
        } or not all(
            isinstance(value, str)
            and re.fullmatch(r"[0-9a-f]{64}", value) is not None
            for value in hashes.values()
        ):
            raise ValueError("Page read summary field hashes are invalid")
        if "page_layout_type" in summary.fields and (
            summary.fields["page_layout_type"] is not None
            and not isinstance(summary.fields["page_layout_type"], str)
        ):
            raise ValueError("Page read summary page_layout_type must be a string or null")
        versions = summary.fields["versions"]
        if not isinstance(versions, list) or len(versions) > 20:
            raise ValueError("Page read summary versions are invalid")
        signed_in = summary.fields["signed_in"]
        if (
            not isinstance(signed_in, Mapping)
            or not isinstance(signed_in.get("id"), str)
            or not signed_in.get("id")
            or not isinstance(signed_in.get("login"), str)
            or not signed_in.get("login")
            or not isinstance(signed_in.get("email"), str)
        ):
            raise ValueError("Page read summary signed_in is invalid")
        page = summary.fields["page"]
        if not isinstance(summary.fields.get("checked_out"), bool):
            raise ValueError("Page read summary checked_out must be boolean")
        if (
            not isinstance(page, Mapping)
            or not isinstance(page.get("item_id"), str)
            or not page.get("item_id")
            or not isinstance(summary.fields["version"], str)
            or not summary.fields["version"]
        ):
            raise ValueError("Page read summary page identity is incomplete")
        return
    if summary.purpose == "metrics":
        if not isinstance(summary.fields.get("page"), Mapping):
            raise ValueError("Metrics read summary page is missing")
        if not (
            summary.fields.get("lifetime") is None
            or isinstance(summary.fields.get("lifetime"), Mapping)
        ):
            raise ValueError("Metrics read summary lifetime is invalid")
        if not (
            summary.fields.get("daily") is None
            or isinstance(summary.fields.get("daily"), list)
        ):
            raise ValueError("Metrics read summary daily rows are invalid")
        return
    if summary.purpose == "intake-index":
        for key in ("list_id", "complete", "count", "signed_in", "rows"):
            if key not in summary.fields:
                raise ValueError(f"Intake index summary is missing {key}")
        if not isinstance(summary.fields["complete"], bool):
            raise ValueError("Intake index complete must be a boolean")
        if (
            not isinstance(summary.fields["count"], int)
            or isinstance(summary.fields["count"], bool)
            or not isinstance(summary.fields["rows"], list)
        ):
            raise ValueError("Intake index count or rows are invalid")
        return
    if summary.purpose == "intake-content":
        if not isinstance(summary.fields.get("list_id"), str) or not isinstance(
            summary.fields.get("rows"), list
        ):
            raise ValueError("Intake content summary is invalid")


def ingest_readback(
    *,
    source: Path,
    issue_root: Path,
    maximum_bytes: int,
) -> Path:
    """Validate one ingress file and copy the exact accepted bytes."""
    if (
        isinstance(maximum_bytes, bool)
        or not isinstance(maximum_bytes, int)
        or maximum_bytes < 1
    ):
        raise ValueError("maximum_bytes must be a positive integer")
    resolved = source.resolve()
    if not resolved.is_file():
        raise ValueError("Ingress path must name an existing file")
    with resolved.open("rb") as handle:
        raw = handle.read(maximum_bytes + 1)
    if len(raw) > maximum_bytes:
        raise ValueError(
            f"Ingress file exceeds the maximum size of {maximum_bytes} bytes"
        )
    try:
        payload = json.loads(raw)
    except (UnicodeError, json.JSONDecodeError) as error:
        raise ValueError("Ingress JSON is malformed") from error
    if not isinstance(payload, Mapping):
        raise ValueError("Ingress JSON must contain one object")
    root = issue_root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    destination = (root / resolved.name).resolve()
    if not destination.is_relative_to(root):
        raise ValueError("Ingress destination escapes the issue root")
    destination.write_bytes(raw)
    return destination


def record_read_summary(
    plan: ReadPlan,
    summary: ReadSummary,
    *,
    edition_root: Path,
    publish_binding: Mapping[str, object] | None = None,
) -> Path:
    """Append one validated v3 page or metrics observation."""
    if plan.purpose in {"intake-index", "intake-content"}:
        raise ValueError(
            "intake reads are imported by the intake command, not receipts"
        )
    issue = plan.issue
    if issue is None:
        raise ValueError("page read plan is missing its issue")
    issue_root = (
        edition_root / "issues" / f"issue_{issue:03d}"
    ).resolve()
    if not issue_root.is_relative_to(edition_root.resolve()):
        raise ValueError("read receipt path escapes the edition root")
    now_payload = {
        "record_type": "observation",
        "schema_version": "3.0",
        "read_id": summary.read_id,
        "kind": summary.purpose,
        "observed_at": _wire_time(summary.observed_at),
        "pin_epoch": summary.pin_epoch,
        "summary_digest": summary.summary_digest,
    }
    if summary.purpose == "publish":
        if not isinstance(publish_binding, Mapping):
            raise ValueError("Publish read requires a confirmed release binding")
        render_digest = publish_binding.get("render_digest")
        archive_digest = publish_binding.get("archive_digest")
        draft_observation_id = publish_binding.get("draft_observation_id")
        release_revision = publish_binding.get("release_revision")
        release_epoch = publish_binding.get("pin_epoch")
        if not all(
            isinstance(value, str)
            and re.fullmatch(r"[0-9a-f]{64}", value) is not None
            for value in (render_digest, archive_digest)
        ):
            raise ValueError("Publish read release binding is invalid")
        if not isinstance(draft_observation_id, str) or not draft_observation_id:
            raise ValueError("Publish read release binding is missing its draft observation")
        release_page = publish_binding.get("page")
        summary_page = summary.fields.get("page")
        if (
            not isinstance(release_page, Mapping)
            or not isinstance(summary_page, Mapping)
            or any(
                summary_page.get(key) != release_page.get(key)
                for key in ("site", "list_id", "item_id", "file_name")
            )
        ):
            raise ValueError("Publish read page differs from the release")
        draft_version = publish_binding.get("page_version")
        if (
            not isinstance(draft_version, str)
            or summary.fields.get("version") != _next_major_version(draft_version)
        ):
            raise ValueError("Publish read version differs from the release")
        approved_at = _parse_time(
            publish_binding.get("approved_at"),
            "approved_at",
        )
        if summary.observed_at.replace(microsecond=0) < approved_at.replace(microsecond=0):
            raise ValueError("Publish read predates the release approval")
        now_payload.update(
            render_digest=render_digest,
            archive_digest=archive_digest,
            draft_observation_id=draft_observation_id,
            release_revision=release_revision,
            draft_version=draft_version,
        )
        if isinstance(release_epoch, int) and summary.pin_epoch != release_epoch:
            raise ValueError("Publish read pin epoch differs from the release")
    if summary.purpose == "metrics":
        receipts = _load_issue_receipts(edition_root, plan, issue)
        plan_path = issue_root / "plan.yaml"
        publication = load_yaml_mapping(plan_path).get("publication") if plan_path.exists() else None
        _require_verified_publish(receipts, plan, summary, manual=publication == "manual")
        records_path = issue_root / "metrics.jsonl"
        records = _metric_records(summary)
    else:
        records_path = issue_root / "receipts.jsonl"
        receipts = _load_issue_receipts(edition_root, plan, issue)
        records = (
            _page_read_record(plan, summary, now_payload, receipts, _active_release(edition_root, plan, issue)),
        )
    issue_root.mkdir(parents=True, exist_ok=True)
    for record in records:
        append_issue_record(
            records_path,
            record,
            issue=issue,
            kind="metric" if summary.purpose == "metrics" else "receipt",
            identity=("read_id", "day", "window"),
        )
    return records_path


def record_save_observation(
    *,
    receipts_path: Path,
    intent: Mapping[str, object],
    observation: Mapping[str, object],
    download_bytes: bytes,
    expected_render_digest: str,
    expected_field_hashes: Mapping[str, str],
    now: datetime,
    expected_canvas_hashes: tuple[str, ...] = (),
) -> dict[str, object]:
    """Reconcile one bounded save download against its open intent."""
    if (
        observation.get("schema_version") != "3.0"
        or observation.get("record_type") != "save_observation"
    ):
        raise ValueError("Save download must use the v3 save observation schema")
    if observation.get("intent_id") != intent.get("intent_id"):
        raise ValueError("Save download intent_id does not match the open intent")
    if observation.get("pin_epoch") != intent.get("pin_epoch"):
        raise ValueError("Save download pin_epoch does not match the open intent")
    expected_page = intent.get("target", intent.get("page"))
    observed_page = observation.get("page")
    if isinstance(expected_page, Mapping):
        if not isinstance(observed_page, Mapping):
            raise ValueError("Save download page is missing")
        for key in ("site", "list_id", "item_id", "file_name"):
            if expected_page.get(key) != observed_page.get(key):
                raise ValueError("Save download page does not match the open intent")
    outcome = observation.get("outcome")
    if outcome not in {"saved", "failed"}:
        raise ValueError("Save download outcome is invalid")
    if (
        outcome == "saved"
        and intent.get("payload_fingerprint") is not None
        and observation.get("payload_fingerprint") != intent.get(
            "payload_fingerprint"
        )
    ):
        raise ValueError("Save download payload fingerprint does not match the intent")
    code = observation.get("provider_error_code")
    if code is not None and (
        not isinstance(code, str)
        or re.fullmatch(r"[A-Za-z0-9._-]{1,80}", code) is None
    ):
        raise ValueError("Save download provider error code is invalid")
    field_hashes = observation.get("field_hashes")
    if field_hashes is not None and not isinstance(field_hashes, Mapping):
        raise ValueError("Save download field_hashes must be an object")
    observed_at = _parse_time(observation.get("observed_at"), "observed_at")
    issued_at = _parse_time(intent.get("issued_at"), "intent issued_at")
    expires_at = _parse_time(intent.get("expires_at"), "intent expires_at")
    if expires_at <= issued_at:
        raise ValueError("Save intent expires_at must follow issued_at")
    if observed_at > now.astimezone(timezone.utc):
        raise ValueError("Save observation observed_at is in the future")
    if observed_at < issued_at:
        raise ValueError("Save observation predates intent issuance")
    if observed_at > expires_at:
        raise ValueError("Save observation exceeds intent expiry")
    layout_fingerprint = intent.get(
        "layout_hash",
        intent.get("layout_fingerprint"),
    )
    pinned_layout = None
    if receipts_path.is_file():
        pin_epoch = intent.get("pin_epoch")
        for row in reversed(
            read_jsonl_records(receipts_path, repair_corruption=False)
        ):
            if (
                row.get("record_type") == "observation"
                and (
                    (row.get("kind") == "pin" and row.get("result") == "match")
                    or (row.get("kind") == "draft" and row.get("outcome") == "match")
                )
                and row.get("pin_epoch") == pin_epoch
            ):
                pinned_layout = row.get("layout_fingerprint")
                break
    expected_intent_layout = (
        pinned_layout
        if isinstance(pinned_layout, str)
        else expected_field_hashes.get("layout")
    )
    expected_saved_field_hashes = {
        key: value for key, value in expected_field_hashes.items() if key != "description"
    }
    result = "match"
    if outcome == "failed":
        if observation.get("render_digest") != expected_render_digest:
            raise ValueError(
                "Save download render digest does not match the open intent"
            )
        result = "failed"
    elif (
        {key: value for key, value in (field_hashes or {}).items() if key != "description"}
        != expected_saved_field_hashes
        and not (
            isinstance(field_hashes, Mapping)
            and field_hashes.get("canvas") in expected_canvas_hashes
            and {key: value for key, value in field_hashes.items() if key not in {"canvas", "description"}}
            == {key: value for key, value in expected_saved_field_hashes.items() if key != "canvas"}
        )
        or observation.get("render_digest") != expected_render_digest
        or observation.get("page_layout_type") != "Article"
    ):
        result = "mismatch"
    intent_version = str(intent.get("expected_version") or "")
    checkout_version = observation.get("checkout_version")
    version = observation.get("version")
    if outcome == "saved":
        if (
            not isinstance(checkout_version, str)
            or _page_version_tuple(checkout_version)
            < _page_version_tuple(intent_version)
            or _page_version_tuple(checkout_version)[0]
            != _page_version_tuple(intent_version)[0]
        ):
            raise ValueError("Save observation checkout version is invalid")
        version_changed = observation.get("version_changed")
        if (
            version_changed is not None
            and not isinstance(version_changed, bool)
        ):
            raise ValueError("Save observation version_changed is invalid")
        if version_changed is False:
            raise ValueError("Save observation reports no version change")
        if (
            not isinstance(version, str)
            or _page_version_tuple(version)
            < _page_version_tuple(checkout_version)
            or _page_version_tuple(version) <= _page_version_tuple(intent_version)
            or _page_version_tuple(version)[0]
            != _page_version_tuple(intent_version)[0]
        ):
            raise ValueError("Save observation version did not advance")
        if observation.get("checked_out") is not False:
            raise ValueError("Save observation requires a checked-in SitePage")
    discarded = observation.get("discarded")
    if discarded is not None and not isinstance(discarded, bool):
        raise ValueError("Save observation discarded is invalid")
    error_message = observation.get("error_message")
    if error_message is not None and (
        not isinstance(error_message, str) or len(error_message) > 200
    ):
        raise ValueError("Save observation error_message is invalid")
    login = intent.get("login")
    pinned_user_id = intent.get("pinned_user_id")
    if (
        not isinstance(login, str)
        or not login
        or isinstance(pinned_user_id, bool)
        or not isinstance(pinned_user_id, (str, int))
        or not isinstance(layout_fingerprint, str)
        or re.fullmatch(r"[0-9a-f]{64}", layout_fingerprint) is None
        or layout_fingerprint != expected_intent_layout
    ):
        raise ValueError("Save observation intent identity or layout is invalid")
    committed = observation.get("draft_committed", outcome == "saved")
    if committed is not None and not isinstance(committed, bool):
        raise TypeError("Save observation draft_committed is invalid")
    post_layout = observation.get("layout_fingerprint")
    if post_layout is not None and (
        not isinstance(post_layout, str)
        or re.fullmatch(r"[0-9a-f]{64}", post_layout) is None
    ):
        raise ValueError("Save observation layout_fingerprint is invalid")
    if post_layout is None and committed is True and isinstance(field_hashes, Mapping):
        post_layout = field_hashes.get("layout")
    record: dict[str, object] = {
        "record_type": "observation",
        "schema_version": "3.0",
        "kind": "draft",
        "intent_id": intent.get("intent_id"),
        "observed_at": _wire_time(observed_at),
        "pin_epoch": intent.get("pin_epoch"),
        "outcome": result,
        "result": result,
        "version": version,
        "page": dict(observed_page) if isinstance(observed_page, Mapping) else {},
        "render_digest": expected_render_digest,
        "layout_fingerprint": post_layout if committed is True and isinstance(post_layout, str) else layout_fingerprint,
        "pre_save_layout_fingerprint": layout_fingerprint,
        "draft_committed": committed,
        "signed_in": {
            "id": str(pinned_user_id),
            "login": login,
            "email": "",
        },
        "field_hashes": dict(field_hashes or {}),
        "page_layout_type": observation.get("page_layout_type"),
        "projection_match": result == "match",
        "download_sha256": hashlib.sha256(download_bytes).hexdigest(),
        "step": observation.get("step"),
        "provider_error_code": observation.get("provider_error_code"),
        "checkout_version": checkout_version,
        "checked_out": observation.get("checked_out"),
        "discarded": discarded,
        "error_message": error_message,
    }
    append_save_observation(receipts_path, record)
    return record


def find_download(
    *,
    downloads_dir: Path,
    kind: Literal["read", "save", "intake"],
    identifier: str,
    issued_at: datetime,
    maximum_bytes: int,
) -> Path:
    """Find the newest exact-prefix download after issuance."""
    if kind not in {"read", "save", "intake"}:
        raise ValueError("Download kind must be read, save, or intake")
    if (
        not isinstance(identifier, str)
        or not identifier
        or Path(identifier).name != identifier
        or "/" in identifier
        or "\\" in identifier
    ):
        raise ValueError("Download identifier must be one safe name component")
    if (
        isinstance(maximum_bytes, bool)
        or not isinstance(maximum_bytes, int)
        or maximum_bytes < 1
    ):
        raise ValueError("maximum_bytes must be a positive integer")
    if issued_at.tzinfo is None:
        raise ValueError("Download issuance time must include a UTC offset")
    root = downloads_dir.resolve()
    if not root.is_dir():
        raise ValueError(f"No download found in {root}")
    pattern = re.compile(
        rf"vertex-{re.escape(kind)}-{re.escape(identifier)}"
        r"(?: \(\d+\))?\.json",
        re.IGNORECASE,
    )
    candidates = []
    for path in root.iterdir():
        if not pattern.fullmatch(path.name) or not path.is_file():
            continue
        resolved = path.resolve()
        if not resolved.is_relative_to(root):
            continue
        modified = datetime.fromtimestamp(resolved.stat().st_mtime, timezone.utc)
        if modified >= issued_at.astimezone(timezone.utc):
            candidates.append((modified, resolved))
    if not candidates:
        raise ValueError(f"No download found in {root}")
    modified, selected = max(candidates, key=lambda row: (row[0], row[1].name))
    del modified
    if selected.stat().st_size > maximum_bytes:
        raise ValueError(
            f"Download exceeds the maximum size of {maximum_bytes} bytes"
        )
    return selected


__all__ = [
    "ReadPlan",
    "ReadRequest",
    "ReadRunner",
    "ReadPurpose",
    "ReadSummary",
    "find_download",
    "ingest_readback",
    "load_read_summary",
    "load_read_plan",
    "record_read_summary",
    "record_save_observation",
    "resolve_read_plan",
    "verify_summary_digest",
    "write_read_program",
]
