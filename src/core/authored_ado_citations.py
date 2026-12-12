from __future__ import annotations

from html import unescape
from dataclasses import replace
from typing import Any, Mapping
import re
from urllib.parse import unquote, urlsplit

from src.core.models import AttributionTier, WorkItem
from src.core.view_models import Citation, WorkstreamData


_URL_PATTERN = re.compile(r"https?://[^\s<>\"']+")
_TRAILING_URL_PUNCTUATION = ".,;:!?)]}"
_WORK_ITEM_ENTITY_RE = re.compile(r"^(?:workitem|work_item|work-item|ado):([1-9]\d*)$", re.IGNORECASE)


def collect_pinned_work_item_ids(
    *,
    gather_run_manifest: Any | None,
    fact_snapshot: Any | None,
) -> frozenset[int]:
    work_item_ids: set[int] = set()
    for row in getattr(gather_run_manifest, "query_results", ()) or ():
        for value in getattr(row, "membership_ids", ()) or ():
            parsed = _positive_work_item_id(value)
            if parsed is not None:
                work_item_ids.add(parsed)

    for fact in getattr(fact_snapshot, "facts", ()) or ():
        for reference in getattr(fact, "entity_refs", ()) or ():
            match = _WORK_ITEM_ENTITY_RE.fullmatch(str(reference).strip())
            if match:
                work_item_ids.add(int(match.group(1)))
        _collect_payload_work_item_ids(getattr(fact, "payload", {}) or {}, work_item_ids)
    return frozenset(work_item_ids)


def build_authored_ado_citations(
    narrative: str,
    *,
    organization: str,
    project: str,
    pinned_items: Mapping[int, WorkItem],
    limit: int = 6,
) -> tuple[Citation, ...]:
    if limit <= 0:
        return ()
    citations: list[Citation] = []
    seen_item_ids: set[int] = set()
    for raw_url in _extract_http_urls(narrative):
        work_item_id = _matching_work_item_id(
            raw_url,
            organization=organization,
            project=project,
        )
        if (
            work_item_id is None
            or work_item_id in seen_item_ids
            or work_item_id not in pinned_items
        ):
            continue
        seen_item_ids.add(work_item_id)
        item = pinned_items[work_item_id]
        citations.append(
            Citation(
                work_item_id=work_item_id,
                title=item.title,
                ado_url=(
                    f"https://dev.azure.com/{organization}/{project}"
                    f"/_workitems/edit/{work_item_id}"
                ),
                tier=AttributionTier.TIER2,
            )
        )
        if len(citations) >= limit:
            break
    return tuple(citations)


def augment_workstream_ado_citations(
    workstreams: tuple[WorkstreamData, ...],
    narratives: Mapping[str, str],
    *,
    organization: str,
    project: str,
    pinned_items: Mapping[int, WorkItem],
    limit: int = 6,
) -> tuple[WorkstreamData, ...]:
    if not pinned_items:
        return workstreams
    return tuple(
        replace(
            workstream,
            citations=merge_citations(
                build_authored_ado_citations(
                    narratives.get(workstream.section_id, ""),
                    organization=organization,
                    project=project,
                    pinned_items=pinned_items,
                    limit=limit,
                ),
                tuple(workstream.citations),
                limit=limit,
            ),
        )
        for workstream in workstreams
    )


def merge_citations(
    preferred: tuple[Citation, ...],
    existing: tuple[Citation, ...],
    *,
    limit: int,
) -> tuple[Citation, ...]:
    merged: list[Citation] = []
    seen: set[tuple[int | None, str]] = set()
    for citation in (*preferred, *existing):
        key = (citation.work_item_id, citation.ado_url)
        if key in seen:
            continue
        seen.add(key)
        merged.append(citation)
        if len(merged) >= limit:
            break
    return tuple(merged)


def _extract_http_urls(text: str) -> tuple[str, ...]:
    urls = (
        unescape(match.group(0).rstrip(_TRAILING_URL_PUNCTUATION))
        for match in _URL_PATTERN.finditer(text)
    )
    return tuple(dict.fromkeys(urls))


def _matching_work_item_id(
    raw_url: str,
    *,
    organization: str,
    project: str,
) -> int | None:
    parsed = urlsplit(raw_url)
    if parsed.scheme.casefold() != "https" or (parsed.hostname or "").casefold() != "dev.azure.com":
        return None
    parts = tuple(unquote(part) for part in parsed.path.split("/") if part)
    if (
        len(parts) != 5
        or parts[0].casefold() != organization.casefold()
        or parts[1].casefold() != project.casefold()
        or parts[2].casefold() != "_workitems"
        or parts[3].casefold() != "edit"
    ):
        return None
    return _positive_work_item_id(parts[4])


def _positive_work_item_id(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if not isinstance(value, str) or not value.isdigit():
        return None
    parsed = int(value)
    return parsed if parsed > 0 else None


def _collect_payload_work_item_ids(value: Any, work_item_ids: set[int]) -> None:
    if not isinstance(value, Mapping):
        return
    for key, nested in value.items():
        normalized_key = str(key).casefold()
        if normalized_key == "work_item_id":
            parsed = _positive_work_item_id(nested)
            if parsed is not None:
                work_item_ids.add(parsed)
        elif normalized_key.endswith("work_item_ids"):
            values = nested if isinstance(nested, (tuple, list, set, frozenset)) else (nested,)
            for item_id in values:
                parsed = _positive_work_item_id(item_id)
                if parsed is not None:
                    work_item_ids.add(parsed)
        elif isinstance(nested, Mapping):
            _collect_payload_work_item_ids(nested, work_item_ids)
