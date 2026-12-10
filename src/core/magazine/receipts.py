from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
import json
from pathlib import Path
from typing import Any
import warnings

from src.core.jsonl_utils import append_jsonl_line, parse_jsonl_line
from src.core.ledger.source_refs import OperatorAssertionRef, source_ref_to_dict
from src.core.magazine.normalize import PageObservation, Projection, compare_projection, normalize_observation
from src.core.magazine.models import PageIdentity, PagePin


@dataclass(frozen=True, slots=True)
class Receipt:
    mode: str
    observation_id: str
    observed_at: datetime
    page: PageIdentity
    page_version: str | None
    result: str
    render_digest: str | None
    archive_digest: str | None
    audience_id: str | None
    publish_observation_id: str | None
    active_minutes: int | None
    recorded: OperatorAssertionRef


@dataclass(frozen=True, slots=True)
class MetricObservation:
    page: PageIdentity
    observation_id: str
    observed_at: datetime
    published_at: datetime
    metric: str
    interval: str
    value: int
    complete: bool


def _wire_time(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _time(value: object, name: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"{name} must be an ISO-8601 string.")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError(f"{name} must be an ISO-8601 string.") from error
    if parsed.tzinfo is None:
        raise ValueError(f"{name} must include a UTC offset.")
    return parsed.astimezone(timezone.utc)


def _observation(value: PageObservation | Mapping[str, object]) -> PageObservation:
    return value if isinstance(value, PageObservation) else normalize_observation(value)


def _recorded(value: OperatorAssertionRef) -> OperatorAssertionRef:
    if not isinstance(value, OperatorAssertionRef):
        raise ValueError("recorded must be an OperatorAssertionRef.")
    return value


def _identity(
    value: PagePin | PageIdentity | Mapping[str, str],
) -> PageIdentity:
    if isinstance(value, PagePin):
        return value.identity
    if isinstance(value, PageIdentity):
        return value
    return PageIdentity(**{
        name: value[name]
        for name in ("site", "list_id", "item_id", "file_name")
    })


def _page_matches(
    expected: PagePin | PageIdentity | Mapping[str, str],
    observed: PageIdentity,
) -> bool:
    return _identity(expected) == observed


def _receipt_payload(record: Receipt) -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "mode": record.mode,
        "observation_id": record.observation_id,
        "observed_at": _wire_time(record.observed_at),
        "page": {
            "site": record.page.site,
            "list_id": record.page.list_id,
            "item_id": record.page.item_id,
            "file_name": record.page.file_name,
        },
        "page_version": record.page_version,
        "result": record.result,
        "render_digest": record.render_digest,
        "archive_digest": record.archive_digest,
        "audience_id": record.audience_id,
        "publish_observation_id": record.publish_observation_id,
        "active_minutes": record.active_minutes,
        "recorded": source_ref_to_dict(record.recorded),
    }


def _receipt_from_payload(payload: Mapping[str, object]) -> Receipt:
    if payload.get("schema_version") != "1.0":
        raise ValueError("Unsupported receipt schema version.")
    mode, result, page, recorded = (
        payload.get("mode"), payload.get("result"),
        payload.get("page"), payload.get("recorded"),
    )
    if mode not in {"pin", "draft", "publish", "send"} or result not in {
        "match", "fail", "sent", "failed", "unknown",
    }:
        raise ValueError("Invalid receipt mode or result.")
    if not isinstance(page, Mapping) or not all(
        isinstance(page.get(key), str)
        for key in ("site", "list_id", "item_id", "file_name")
    ):
        raise ValueError("Invalid receipt page.")
    if not isinstance(recorded, Mapping):
        raise ValueError("Invalid receipt operator assertion.")
    minutes = payload.get("active_minutes")
    if minutes is not None and (
        isinstance(minutes, bool) or not isinstance(minutes, int)
    ):
        raise ValueError("Invalid receipt active_minutes.")
    page_version = payload.get("page_version")
    if page_version is not None and not isinstance(page_version, str):
        raise ValueError("Invalid receipt page_version.")
    optional = lambda key: str(payload[key]) if payload.get(key) is not None else None
    return Receipt(
        str(mode), str(payload["observation_id"]),
        _time(payload["observed_at"], "observed_at"),
        _identity({str(key): str(value) for key, value in page.items()}),
        page_version, str(result), optional("render_digest"), optional("archive_digest"),
        optional("audience_id"), optional("publish_observation_id"), minutes,
        OperatorAssertionRef(
            asserted_by=str(recorded["asserted_by"]),
            asserted_at=_time(recorded["asserted_at"], "recorded.asserted_at"),
            context=str(recorded["context"]) if isinstance(recorded.get("context"), str) else None,
            vault_hash=str(recorded["vault_hash"]) if isinstance(recorded.get("vault_hash"), str) else None,
            principal=str(recorded["principal"]) if isinstance(recorded.get("principal"), str) else None,
            machine=str(recorded["machine"]) if isinstance(recorded.get("machine"), str) else None,
            session=str(recorded["session"]) if isinstance(recorded.get("session"), str) else None,
        ),
    )


def load_receipts(path: Path) -> tuple[Receipt, ...]:
    if not path.exists():
        return ()
    records: list[Receipt] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        payload = parse_jsonl_line(line)
        if not isinstance(payload, Mapping):
            raise ValueError("Receipt journal entries must be objects.")
        records.append(_receipt_from_payload(payload))
    return tuple(records)


def _append(path: Path, receipt: Receipt) -> Receipt:
    duplicate = next(
        (row for row in load_receipts(path) if row.observation_id == receipt.observation_id),
        None,
    )
    if duplicate is not None:
        return duplicate
    line = json.dumps(
        _receipt_payload(receipt), sort_keys=True, separators=(",", ":"),
    ) + "\n"
    append_jsonl_line(path, line)
    return receipt


def latest_receipt(receipts: Iterable[Receipt], mode: str) -> Receipt | None:
    matches = [
        (index, record)
        for index, record in enumerate(receipts)
        if record.mode == mode
    ]
    return max(matches, key=lambda item: (item[1].observed_at, item[0]))[1] if matches else None


def record_pin(
    path: Path, observation: PageObservation | Mapping[str, object], *,
    expected_page: PagePin | PageIdentity | Mapping[str, str] | None = None,
    recorded: OperatorAssertionRef,
) -> Receipt:
    observed = _observation(observation)
    recorded = _recorded(recorded)
    if expected_page is not None and not _page_matches(expected_page, observed.page):
        raise ValueError("Readback page identity does not match the expected pin.")
    return _append(path, Receipt(
        "pin", observed.observation_id, observed.observed_at, observed.page,
        observed.page_version, "match",
        None, None, None, None, None, recorded,
    ))


def record_draft(
    path: Path, observation: PageObservation | Mapping[str, object], *,
    expected_page: PagePin | PageIdentity | Mapping[str, str], expected_projection: Projection,
    render_digest: str, recorded: OperatorAssertionRef,
) -> Receipt:
    observed = _observation(observation)
    matched = (
        _page_matches(expected_page, observed.page)
        and observed.publication.get("render_digest") == render_digest
        and compare_projection(expected_projection, observed.canvas).matches
    )
    return _append(path, Receipt(
        "draft", observed.observation_id, observed.observed_at, observed.page,
        observed.page_version,
        "match" if matched else "fail", render_digest, None, None, None, None,
        _recorded(recorded),
    ))


def _require_publication(observed: PageObservation) -> datetime:
    publication = observed.publication
    if observed.has_newer_draft:
        raise ValueError("Readback has a newer draft; publication cannot be verified.")
    published = publication.get("published_version")
    if not isinstance(published, str) or not published:
        raise ValueError("Readback is not published.")
    if publication.get("latest_published_version") != published:
        raise ValueError("Readback is not the latest published version.")
    if observed.page_version != published:
        raise ValueError("Readback current version is not the published version.")
    try:
        major = float(published).is_integer()
    except ValueError as error:
        raise ValueError("Readback published version is invalid.") from error
    if not major:
        raise ValueError("Readback current version is not a published major version.")
    if publication.get("approved") is False:
        raise ValueError("Readback publication is pending content approval.")
    published_at = publication.get("published_at")
    if not isinstance(published_at, str) or not published_at:
        raise ValueError("Readback publication time is missing.")
    return _time(published_at, "publication.published_at")


def record_publish(
    path: Path, observation: PageObservation | Mapping[str, object], *,
    expected_page: PagePin | PageIdentity | Mapping[str, str], expected_projection: Projection,
    archive_digest: str, render_digest: str, recorded: OperatorAssertionRef,
) -> Receipt:
    observed = _observation(observation)
    _require_publication(observed)
    matched = (
        _page_matches(expected_page, observed.page)
        and observed.publication.get("render_digest") == render_digest
        and compare_projection(expected_projection, observed.canvas).matches
    )
    return _append(path, Receipt(
        "publish", observed.observation_id, observed.observed_at, observed.page,
        observed.page_version,
        "match" if matched else "fail", render_digest, archive_digest,
        None, None, None, _recorded(recorded),
    ))


def record_sent(
    path: Path, result: str, *, archive_digest: str,
    publish_observation_id: str, audience_id: str, active_minutes: int | None,
    recorded: OperatorAssertionRef,
) -> Receipt:
    if result not in {"sent", "failed", "unknown"}:
        raise ValueError("Send result must be sent, failed or unknown.")
    if active_minutes is not None and active_minutes < 0:
        raise ValueError("active_minutes cannot be negative.")
    publish = latest_receipt(load_receipts(path), "publish")
    if (
        publish is None or publish.result != "match"
        or publish.archive_digest != archive_digest
        or publish.observation_id != publish_observation_id
    ):
        raise ValueError("Send requires the latest publish match for the release.")
    recorded = _recorded(recorded)
    key_time = recorded.asserted_at.astimezone(timezone.utc)
    observation_id = (
        f"send:{archive_digest}:{publish_observation_id}:{result}:{_wire_time(key_time)}"
    )
    if result == "unknown":
        warnings.warn("Newsletter send state is unknown.", RuntimeWarning, stacklevel=2)
    return _append(path, Receipt(
        "send", observation_id, key_time, publish.page, None, result,
        publish.render_digest,
        archive_digest, audience_id, publish_observation_id, active_minutes, recorded,
    ))


def _metric_payload(metric: MetricObservation) -> dict[str, object]:
    return {
        "schema_version": "1.0",
        "page": {
            "site": metric.page.site,
            "list_id": metric.page.list_id,
            "item_id": metric.page.item_id,
            "file_name": metric.page.file_name,
        },
        "observation_id": metric.observation_id,
        "observed_at": _wire_time(metric.observed_at),
        "published_at": _wire_time(metric.published_at),
        "metric": metric.metric, "interval": metric.interval,
        "value": metric.value, "complete": metric.complete,
    }


def _metric_keys(path: Path) -> set[tuple[str, str, str]]:
    return {
        (row.observation_id, row.metric, row.interval)
        for row in load_metric_observations(path)
    }


def load_metric_observations(path: Path) -> tuple[MetricObservation, ...]:
    if not path.exists():
        return ()
    metrics: list[MetricObservation] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        payload = parse_jsonl_line(line)
        if not isinstance(payload, Mapping):
            raise ValueError("Metric journal entries must be objects.")
        if payload.get("schema_version") != "1.0":
            raise ValueError("Unsupported metric schema version.")
        page = payload.get("page")
        if not isinstance(page, Mapping):
            raise ValueError("Invalid metric page.")
        value, complete = payload.get("value"), payload.get("complete")
        if isinstance(value, bool) or not isinstance(value, int) or not isinstance(complete, bool):
            raise ValueError("Invalid metric value.")
        metrics.append(MetricObservation(
            page=_identity({str(key): str(item) for key, item in page.items()}),
            observation_id=str(payload["observation_id"]),
            observed_at=_time(payload["observed_at"], "observed_at"),
            published_at=_time(payload["published_at"], "published_at"),
            metric=str(payload["metric"]),
            interval=str(payload["interval"]),
            value=value,
            complete=complete,
        ))
    return tuple(metrics)


def _metric_rows(value: object, name: str) -> list[tuple[str, int, bool]]:
    rows = value if isinstance(value, list) else [value]
    result: list[tuple[str, int, bool]] = []
    for row in rows:
        if row is None:
            continue
        if not isinstance(row, Mapping):
            raise ValueError(f"Analytics {name} must contain objects.")
        interval, count, complete = row.get("interval"), row.get("value"), row.get("complete")
        if not isinstance(interval, str) or isinstance(count, bool) or not isinstance(count, int) or not isinstance(complete, bool):
            raise ValueError(f"Analytics {name} row is invalid.")
        result.append((interval, count, complete))
    return result


def record_metrics(
    path: Path, observation: PageObservation | Mapping[str, object], *,
    recorded: OperatorAssertionRef,
) -> tuple[MetricObservation, ...]:
    observed, seen = _observation(observation), _metric_keys(path)
    _recorded(recorded)
    published_at = _require_publication(observed)
    result: list[MetricObservation] = []
    for name in ("views_daily", "unique_viewers_daily", "unique_viewers_lifetime"):
        for interval, value, complete in _metric_rows(observed.analytics.get(name), name):
            key = (observed.observation_id, name, interval)
            if key in seen:
                continue
            metric = MetricObservation(
                observed.page, observed.observation_id, observed.observed_at,
                published_at, name, interval, value, complete,
            )
            append_jsonl_line(
                path,
                json.dumps(
                    _metric_payload(metric), sort_keys=True, separators=(",", ":"),
                ) + "\n",
            )
            seen.add(key)
            result.append(metric)
    return tuple(result)


def _after_publication_day(metric: MetricObservation) -> bool:
    try:
        return date.fromisoformat(metric.interval) > metric.published_at.date()
    except ValueError:
        return False


def metric_totals(
    observations: Sequence[MetricObservation], *, published_at: datetime,
) -> dict[str, int | None]:
    latest: dict[tuple[str, str], MetricObservation] = {}
    for metric in observations:
        key = (metric.metric, metric.interval)
        current = latest.get(key)
        if (
            current is None or (
                not current.complete and metric.observed_at >= current.observed_at
            ) or (
                current.complete and metric.complete
                and metric.observed_at >= current.observed_at
            )
        ):
            latest[key] = metric
    views = [
        row for row in latest.values()
        if row.metric == "views_daily" and row.complete
        and row.observed_at >= published_at and _after_publication_day(row)
    ]
    lifetimes = [
        row for row in latest.values()
        if row.metric == "unique_viewers_lifetime" and row.complete
    ]
    lifetime = max(lifetimes, key=lambda row: row.observed_at) if lifetimes else None
    return {
        "views": sum(row.value for row in views) if views else None,
        "complete_days": len(views),
        "unique_viewers_daily": None,
        "unique_viewers_lifetime": lifetime.value if lifetime else None,
    }
