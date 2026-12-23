from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any, Literal

from src.core.ban_list_validator import BanListViolation, find_ban_list_violations
from src.core.config_loader import EditorialRules
from src.core.ledger.source_refs import (
    ADOWorkItemRef,
    KustoQueryRef,
    OperatorAssertionRef,
    validate_typed_source_ref,
)
from src.core.magazine.approvals import OwnerApproval
from src.core.magazine.digest import packet_digest
from src.core.magazine.models import (
    KIND_FIELDS,
    PRIMITIVE_KINDS,
    GateResult,
    PracticeItem,
    ResolvedIssue,
    StoryItem,
    UpdateItem,
    validate_stat_capacity,
    validate_url,
)
from src.core.magazine.packets import Attestation, Packet
from src.core.magazine.replies import ReplyRecord
from src.core.magazine.traversal import iter_text_spans

GateStage = Literal["load", "render", "confirm", "packets", "approve"]
GateMode = Literal["release", "preview"]


@dataclass(frozen=True, slots=True)
class GateContext:
    issue: ResolvedIssue
    packets: tuple[Packet, ...]
    attestations: tuple[Attestation, ...]
    editorial_rules: EditorialRules
    stage: GateStage
    rendered_text: str | None = None
    registry_names: tuple[str, ...] = ()
    ado_binding: tuple[str, str] | None = None
    replies: tuple[ReplyRecord, ...] = ()
    approvals: tuple[OwnerApproval, ...] = ()

    def __post_init__(self) -> None:
        if self.stage not in {"load", "render", "confirm", "packets", "approve"}:
            raise ValueError(
                "stage must be load, render, confirm, packets or approve."
            )
        if self.ado_binding is not None and (
            len(self.ado_binding) != 2
            or not all(isinstance(value, str) and value.strip() for value in self.ado_binding)
        ):
            raise ValueError("ado_binding must contain organization and project.")


def evaluate_mg1(context: GateContext) -> GateResult:
    if context.stage == "load":
        return _pass("MG-1", "MG-1 applies at render and confirm.")
    diagnostics: list[str] = []
    group_ids = {str(group.id) for group in context.issue.edition.groups}
    display_names = tuple(dict.fromkeys((
        *(
            _strip_name_qualifier(person.display_name)
            for person in context.issue.registry_slice.values()
            if isinstance(getattr(person, "display_name", None), str)
            and person.display_name.strip()
        ),
        *(
            _strip_name_qualifier(name)
            for name in context.registry_names
            if isinstance(name, str) and name.strip()
        ),
    )))
    resolved_by_id = {resolved.item.id for resolved in context.issue.items}
    for group_id, item_id in getattr(context.issue.plan, "about_latest", {}).items():
        if group_id not in group_ids:
            diagnostics.append(
                f"about_latest: group {group_id!r} does not exist."
            )
        if item_id not in resolved_by_id:
            diagnostics.append(
                f"about_latest: group {group_id!r} references unknown "
                f"item {item_id!r}."
            )

    for span in _authored_spans(context):
        text_without_placeholders = _PLACEHOLDER_RE.sub("", span.text)
        for display_name in display_names:
            if _contains_literal_name(text_without_placeholders, display_name):
                diagnostics.append(
                    f"{span.path}: registry display name must use a "
                    f"person placeholder: {display_name!r}. Use "
                    "{{person:<entity-id>}}; for an unregistered person, "
                    "call register_onboarding_facts."
                )

    for resolved in context.issue.items:
        item = resolved.item
        if item.group not in group_ids:
            diagnostics.append(f"{item.id}: unresolved group {item.group!r}.")
        if context.issue.registry_slice.get(item.owner) != resolved.owner:
            diagnostics.append(f"{item.id}: owner reference did not resolve to {item.owner!r}.")
        for fact in getattr(item, "facts", ()):
            if not isinstance(fact.locator, str) or not fact.locator.strip():
                diagnostics.append(f"{item.id}.{fact.id}: locator is required.")
            if not fact.sources:
                diagnostics.append(f"{item.id}.{fact.id}: at least one source is required.")
            for source in fact.sources:
                if not isinstance(source, (ADOWorkItemRef, KustoQueryRef, OperatorAssertionRef)):
                    diagnostics.append(f"{item.id}.{fact.id}: unsupported source reference {type(source).__name__}.")
                    continue
                try:
                    validate_typed_source_ref(source)
                except ValueError as error:
                    diagnostics.append(f"{item.id}.{fact.id}: {error}")
                if isinstance(source, ADOWorkItemRef) and (
                    not isinstance(source.revision, int)
                    or isinstance(source.revision, bool)
                    or source.revision <= 0
                ):
                    diagnostics.append(f"{item.id}.{fact.id}: ADO source revision is required.")
                if (
                    isinstance(source, ADOWorkItemRef)
                    and context.ado_binding is not None
                    and (
                        source.org.casefold(),
                        source.project.casefold(),
                    )
                    != tuple(value.casefold() for value in context.ado_binding)
                ):
                    diagnostics.append(
                        f"{item.id}.{fact.id}: ADO source does not match the program binding."
                    )
            source_types = tuple(type(source) for source in fact.sources)
            label = _enum_value(fact.label)
            if label == "measured" and source_types and not any(
                issubclass(source_type, (ADOWorkItemRef, KustoQueryRef))
                for source_type in source_types
            ):
                diagnostics.append(f"{item.id}.{fact.id}: measured facts require ADO or Kusto evidence.")
            if source_types and all(issubclass(source_type, OperatorAssertionRef) for source_type in source_types):
                if label != "reported":
                    diagnostics.append(f"{item.id}.{fact.id}: operator-only facts must be reported.")

        _check_authored_link(getattr(item, "cta", None), f"{item.id}.cta", diagnostics)
        contact = getattr(item, "contact", None)
        if contact is not None and getattr(contact, "url", None):
            _check_url(contact.url, f"{item.id}.contact.url", diagnostics)
        help_config = getattr(item, "help", None)
        for link in getattr(help_config, "links", ()):
            _check_authored_link(link, f"{item.id}.help.links", diagnostics)
        for link in getattr(item, "footer_links", ()):
            if link.url.startswith("#"):
                try:
                    validate_url(link.url, fragment=True)
                except ValueError as error:
                    diagnostics.append(f"{item.id}.footer_links: {error}")
            else:
                _check_authored_link(link, f"{item.id}.footer_links", diagnostics)
        for fact in getattr(item, "facts", ()):
            if fact.cite_url is not None:
                _check_url(fact.cite_url, f"{item.id}.{fact.id}.cite_url", diagnostics)

    for static_line in context.issue.edition.static_lines:
        if static_line.url is not None:
            _check_url(
                static_line.url,
                f"static_lines.{static_line.section}.url",
                diagnostics,
            )
    for group in context.issue.edition.groups:
        _check_authored_link(group.link, f"groups.{group.id}.link", diagnostics)
    for tile in getattr(context.issue.plan, "tiles", ()):
        target = next((value for value in context.issue.items if value.item.id == tile.item_id), None)
        fact = next((value for value in getattr(target.item, "facts", ()) if value.id == tile.fact_id), None) if target else None
        if fact is None:
            diagnostics.append(f"tiles.{tile.item_id}.{tile.fact_id}: unknown item or fact.")
        elif not fact.sources:
            diagnostics.append(f"tiles.{tile.item_id}.{tile.fact_id}: at least one source is required.")
    for plug in getattr(context.issue.plan, "article_plugs", ()):
        _check_url(plug.url, "plan.article_plugs.url", diagnostics)
        for link in getattr(plug, "links", ()):
            _check_authored_link(link, "plan.article_plugs.links", diagnostics)
    closing = getattr(context.issue.plan, "closing", None)
    if closing is not None:
        _check_authored_link(closing.link, "plan.closing.link", diagnostics)
    banner = getattr(getattr(context.issue.edition, "page", None), "banner", None)
    if banner is not None and banner.url is not None:
        _check_url(banner.url, f"page.banner.url", diagnostics)
    return _result("MG-1", diagnostics)


def evaluate_mg2(context: GateContext) -> GateResult:
    if context.stage in {"load", "packets"}:
        return _pass("MG-2", "MG-2 does not apply at this stage.")
    diagnostics: list[str] = []
    for resolved in context.issue.items:
        item = resolved.item
        if str(item.sensitivity).casefold() == "restricted":
            continue
        latest_packet = _latest_packet_for_resolved(context.packets, context.issue, resolved)
        if latest_packet is None:
            diagnostics.append(f"{item.id}: no packet exists for this placement.")
            continue
        fact_ids = {fact.id for fact in getattr(item, "facts", ())}
        missing = [
            fact_id
            for tile in getattr(context.issue.plan, "tiles", ())
            if tile.item_id == item.id
            for fact_id in _FACT_TOKEN_RE.findall(tile.caption)
            if fact_id not in fact_ids
        ]
        if missing:
            diagnostics.extend(f"{item.id}: tile caption references missing fact {fact_id!r}." for fact_id in missing)
            continue
        expected_digest = packet_digest(
            resolved,
            resolved.placement,
            evidence_labels=context.issue.edition.evidence_labels,
            tiles=getattr(context.issue.plan, "tiles", ()),
        )
        if (
            context.attestations
            and not context.replies
            and latest_packet.digest
            == packet_digest(resolved, resolved.placement, tiles=getattr(context.issue.plan, "tiles", ()))
        ):
            expected_digest = latest_packet.digest
        if latest_packet.digest != expected_digest:
            diagnostics.append(f"{item.id}: latest packet digest is stale.")
            continue
        if latest_packet.item_revision != item.revision:
            diagnostics.append(f"{item.id}: latest packet has a stale item revision.")
            continue
        if latest_packet.owner_entity_id != resolved.owner.entity_id:
            diagnostics.append(f"{item.id}: latest packet has a stale owner.")
            continue
        latest_reply = _latest_reply_for_code(context.replies, latest_packet.reply_code)
        if context.replies or not context.attestations:
            if latest_reply is None:
                diagnostics.append(
                    f"{item.id}: current packet has no owner reply."
                )
                continue
            if (
                latest_reply.packet_id != latest_packet.packet_id
                or latest_reply.item_id != item.id
                or latest_reply.item_revision != item.revision
                or latest_reply.digest != latest_packet.digest
                or latest_reply.owner_entity_id != latest_packet.owner_entity_id
            ):
                diagnostics.append(
                    f"{item.id}: latest reply does not cover the current packet."
                )
                continue
            if latest_reply.verdict != "yes":
                diagnostics.append(
                    f"{item.id}: latest reply verdict is {latest_reply.verdict!r}."
                )
                continue
            if context.stage in {"confirm", "approve"}:
                approval = _latest_owner_approval(context.approvals, item.id)
                if (
                    approval is None
                    or approval.reply_id != latest_reply.reply_id
                    or approval.item_revision != item.revision
                    or approval.digest != latest_packet.digest
                ):
                    diagnostics.append(
                        f"{item.id}: current reply is not confirmed by the operator."
                    )
            continue
        latest_attestation = _latest_attestation_for_item(
            context.attestations, item.id
        )
        if latest_attestation is None:
            diagnostics.append(f"{item.id}: current packet has no attestation.")
            continue
        if (
            latest_attestation.packet_id == latest_packet.packet_id
            and latest_attestation.digest == latest_packet.digest
            and latest_attestation.attester_entity_id == latest_packet.owner_entity_id
            and latest_attestation.verdict == "yes"
        ):
            continue
        diagnostics.append(
            f"{item.id}: latest attestation does not cover the current packet."
        )
    return _result("MG-2", diagnostics)


def evaluate_mg3(context: GateContext) -> GateResult:
    if context.stage not in {"render", "packets", "approve"}:
        return _pass("MG-3", "MG-3 applies at render.")
    diagnostics: list[str] = []
    for span in iter_text_spans(context.issue.edition, context.issue.plan, context.issue.items):
        match = _PLACEHOLDER_BLOCK_RE.search(span.text)
        if match:
            diagnostics.append(f"{span.path}: blocked placeholder {match.group(0)!r} found.")
    if context.rendered_text is not None:
        match = _PLACEHOLDER_BLOCK_RE.search(context.rendered_text)
        if match:
            diagnostics.append(f"rendered text: blocked placeholder {match.group(0)!r} found.")
        for unresolved in _PLACEHOLDER_RE.finditer(context.rendered_text):
            diagnostics.append(
                f"rendered text: unresolved placeholder {unresolved.group(0)!r} found."
            )

    for resolved in context.issue.items:
        item = resolved.item
        fact_ids = {fact.id for fact in getattr(item, "facts", ())}
        for fact_id in getattr(item, "headline", ()):
            if fact_id not in fact_ids:
                diagnostics.append(f"{item.id}: headline references missing fact {fact_id!r}.")
        for span in iter_text_spans(context.issue):
            if (
                span.item_id == item.id
                and f"items.{item.id}.facts." not in span.path
            ):
                for fact_id in _FACT_TOKEN_RE.findall(span.text):
                    if fact_id not in fact_ids:
                        diagnostics.append(
                            f"{span.path}: references missing fact {fact_id!r}."
                        )
    return _result("MG-3", diagnostics)


def evaluate_mg4(context: GateContext) -> GateResult:
    if context.stage not in {"render", "packets", "approve"}:
        return _pass("MG-4", "MG-4 applies at render.")
    diagnostics: list[str] = []
    selected_formats = set(context.issue.edition.identifier_formats)
    evidence_labels = tuple(str(label) for label in context.issue.edition.evidence_labels.values())
    for span in _authored_spans(context):
        text = _PLACEHOLDER_RE.sub("", span.text)
        for name, pattern in _IDENTIFIER_PATTERNS.items():
            if name in selected_formats:
                text = pattern.sub("", text)
        if span.path.endswith("status.text"):
            text = _STATUS_MONTH_RE.sub("", text)
        matches = _unreferenced_number_matches(
            span.text,
            span.path,
            selected_formats,
        )
        if matches:
            numbers = ", ".join(repr(match.group()) for match in matches)
            diagnostics.append(f"{span.path}: unreferenced number in authored prose: {span.text!r}. Found: {numbers}. Use {{{{fact:<id>}}}} for a sourced fact; if it is only an identifier, remove the digit or use a supported identifier format.")
        for label in evidence_labels:
            if re.search(rf"\(\s*{re.escape(label)}\s*\)", text, flags=re.IGNORECASE):
                diagnostics.append(f"{span.path}: evidence label {label!r} is typed in authored prose.")
    return _result("MG-4", diagnostics)


def _unreferenced_number_matches(
    text: str,
    path: str,
    selected_formats: set[str] | tuple[str, ...],
) -> tuple[re.Match[str], ...]:
    selected = set(selected_formats)
    excluded: list[tuple[int, int]] = [
        match.span()
        for match in _PLACEHOLDER_RE.finditer(text)
    ]
    for name, pattern in _IDENTIFIER_PATTERNS.items():
        if name in selected:
            excluded.extend(match.span() for match in pattern.finditer(text))
    if path.endswith("status.text"):
        excluded.extend(match.span() for match in _STATUS_MONTH_RE.finditer(text))
    return tuple(
        match
        for match in re.finditer(r"\d+(?:,\d{3})*(?:\.\d+)?", text)
        if not any(
            match.start() >= start and match.end() <= end
            for start, end in excluded
        )
    )


def evaluate_mg5(context: GateContext) -> GateResult:
    if context.stage not in {"render", "packets", "approve"}:
        return _pass("MG-5", "MG-5 applies at render.")
    if context.stage == "packets":
        return _pass("MG-5", "Restricted items are omitted from packet drafts.")
    diagnostics = tuple(
        f"{resolved.item.id}: restricted items cannot render."
        for resolved in context.issue.items
        if str(getattr(resolved.item, "sensitivity", "")).casefold() == "restricted"
    )
    return _result("MG-5", list(diagnostics))


def evaluate_mg6(context: GateContext) -> GateResult:
    if context.stage == "confirm":
        return _pass("MG-6", "MG-6 applies at load and render.")
    diagnostics: list[str] = []
    edition = context.issue.edition
    sections_by_id = {section.id: section for section in edition.sections}
    group_ids = {str(group.id) for group in edition.groups}
    counts = {section.id: 0 for section in edition.sections}
    for resolved in context.issue.items:
        section_id = resolved.placement.section_id
        if section_id.startswith("about:"):
            group_id = section_id.removeprefix("about:")
            if group_id not in group_ids:
                diagnostics.append(
                    f"{resolved.item.id}: About placement group "
                    f"{group_id!r} does not exist."
                )
                continue
            if context.issue.plan.about_latest.get(group_id) != resolved.item.id:
                diagnostics.append(
                    f"{resolved.item.id}: About placement does not match "
                    f"plan.about_latest[{group_id!r}]."
                )
            if _item_kind(resolved.item) != "update":
                diagnostics.append(
                    f"{resolved.item.id}: About-only placements require an update item."
                )
            if resolved.item.group != group_id:
                diagnostics.append(
                    f"{resolved.item.id}: About placement group {group_id!r} "
                    f"does not match item group {resolved.item.group!r}."
                )
            _check_workstream_groups(resolved, edition.groups, diagnostics)
            continue
        if section_id not in sections_by_id:
            diagnostics.append(f"{resolved.item.id}: placement section {section_id!r} does not exist.")
            continue
        counts[section_id] += 1
        section = sections_by_id[section_id]
        kind = _item_kind(resolved.item)
        section_kinds = {_enum_value(section_kind) for section_kind in section.kinds}
        if section.primitive != "about" and kind not in section_kinds:
            diagnostics.append(f"{resolved.item.id}: kind {kind!r} is not allowed in {section_id!r}.")
        compatible_kinds = _PRIMITIVE_KINDS.get(section.primitive)
        if compatible_kinds is None or (section.primitive != "about" and kind not in compatible_kinds):
            diagnostics.append(
                f"{section_id}: primitive {section.primitive!r} is incompatible with kind {kind!r}."
            )
        for required in section.requires:
            if not _field_present(resolved.item, required):
                diagnostics.append(f"{resolved.item.id}: section {section_id!r} requires {required!r}.")
            if required not in _KIND_FIELDS.get(kind, set()):
                diagnostics.append(f"{section_id}: requires field {required!r} is not available to kind {kind!r}.")
        headline_max = section.headline_max
        try:
            validate_stat_capacity(section, headline_max or 0)
        except ValueError as error:
            diagnostics.append(f"{section_id}: {error}")
        if headline_max is not None and len(getattr(resolved.item, "headline", ())) > headline_max:
            diagnostics.append(
                f"{resolved.item.id}: headline count exceeds {section_id!r} headline_max {headline_max}."
            )
        ids = getattr(resolved.item, "stat_pair", ())
        if ids:
            facts = {fact.id for fact in getattr(resolved.item, "facts", ())}
            if len(ids) != len(set(ids)) or set(ids) - facts:
                diagnostics.append(f"{resolved.item.id}: stat_pair contains unknown or duplicate fact IDs.")
            if headline_max is not None and len(ids) != headline_max:
                diagnostics.append(f"{resolved.item.id}: stat_pair must contain exactly {headline_max} fact IDs.")
        try:
            validate_stat_capacity(section, len(ids or getattr(resolved.item, "headline", ())))
        except ValueError as error:
            diagnostics.append(f"{resolved.item.id}: {error}")
        _check_workstream_groups(resolved, edition.groups, diagnostics)

    for section in edition.sections:
        if section.primitive == "about":
            continue
        count = counts[section.id]
        if not count and any(line.section == section.id for line in context.issue.edition.static_lines):
            count = 1
        if count < section.min_items or count > section.max_items:
            diagnostics.append(
                f"{section.id}: item count {count} is outside "
                f"{section.min_items}..{section.max_items}."
            )
    style_literals = tuple(context.issue.edition.style_literals)
    candidates = tuple(
        iter_text_spans(context.issue.edition, context.issue.plan, context.issue.items)
    )
    for literal in style_literals:
        parser = _EmailHTML()
        if context.rendered_text is not None:
            parser.feed(context.rendered_text)
            parser.close()
        if any(literal in span.text for span in candidates) or (
            context.rendered_text is not None and literal in parser.visible
        ):
            diagnostics.append(f"style literal {literal!r} is present in reader-visible text.")
    return _result("MG-6", diagnostics)


def evaluate_all(context: GateContext) -> tuple[GateResult, ...]:
    return (
        evaluate_mg1(context),
        evaluate_mg2(context),
        evaluate_mg3(context),
        evaluate_mg4(context),
        evaluate_mg5(context),
        evaluate_mg6(context),
        _evaluate_qg4(context),
    )


def evaluate_for_mode(
    context: GateContext,
    mode: GateMode = "release",
) -> tuple[GateResult, ...]:
    """Evaluate gates for release or authoring preview."""
    if mode not in {"release", "preview"}:
        raise ValueError("mode must be release or preview.")
    results = evaluate_all(context)
    if mode == "release":
        return results
    pending = []
    for result in results:
        if result.gate_id != "MG-2":
            pending.append(result)
            continue
        diagnostics = (
            *result.diagnostics,
            "MG-2 is pending in preview mode; current confirmed owner replies are required before approval.",
        )
        pending.append(
            GateResult(
                gate_id="MG-2",
                passed=True,
                diagnostics=tuple(dict.fromkeys(diagnostics)),
            )
        )
    return tuple(pending)


def _evaluate_qg4(context: GateContext) -> GateResult:
    if context.stage not in {"render", "approve"}:
        return _pass("QG-4", "QG-4 applies at render.")
    diagnostics = [
        f"{violation.location}: banned {violation.phrase!r} matched {violation.matched_text!r}."
        for violation in _find_qg4_violations(context)
    ]
    if context.rendered_text is None:
        diagnostics.append("rendered text is required for QG-4.")
    return _result("QG-4", diagnostics)


def _find_qg4_violations(context: GateContext) -> tuple[BanListViolation, ...]:
    if context.rendered_text is None:
        return ()
    parser = _EmailHTML()
    parser.feed(context.rendered_text)
    parser.close()
    return find_ban_list_violations(
        {"magazine": parser.visible, "magazine href": " ".join(parser.urls)},
        context.editorial_rules,
    )


def _result(gate_id: str, diagnostics: Iterable[str]) -> GateResult:
    values = tuple(dict.fromkeys(diagnostics))
    return GateResult(gate_id=gate_id, passed=not values, diagnostics=values)


def _pass(gate_id: str, diagnostic: str) -> GateResult:
    del diagnostic
    return GateResult(gate_id=gate_id, passed=True, diagnostics=())


def _latest_packet_for_resolved(
    packets: tuple[Packet, ...],
    issue: ResolvedIssue,
    resolved: Any,
) -> Packet | None:
    latest = None
    for packet in packets:
        if (
            packet.program_id == issue.edition.program_id
            and packet.edition_id == issue.edition.edition_id
            and packet.issue == issue.plan.issue
            and packet.item_id == resolved.item.id
        ):
            latest = packet
    return latest


def _latest_attestation_for_item(attestations: tuple[Attestation, ...], item_id: str) -> Attestation | None:
    latest = None
    for attestation in attestations:
        if attestation.item_id == item_id:
            latest = attestation
    return latest


def _latest_reply_for_code(
    replies: tuple[ReplyRecord, ...], code: str
) -> ReplyRecord | None:
    latest = None
    for reply in replies:
        if reply.code == code and (
            latest is None
            or (reply.received_at, reply.recorded_at)
            > (latest.received_at, latest.recorded_at)
        ):
            latest = reply
    return latest


def _latest_owner_approval(
    approvals: tuple[OwnerApproval, ...], item_id: str
) -> OwnerApproval | None:
    latest = None
    for approval in approvals:
        if approval.item_id == item_id:
            latest = approval
    return latest


def _authored_spans(context: GateContext) -> tuple[Any, ...]:
    return tuple(
        span
        for span in iter_text_spans(context.issue.edition, context.issue.plan, context.issue.items)
        if _enum_value(span.origin) == "authored"
    )


def _check_authored_link(value: Any, path: str, diagnostics: list[str]) -> None:
    if value is None:
        return
    label = getattr(value, "label", None)
    url = getattr(value, "url", None)
    if not isinstance(label, str) or not label.strip() or not isinstance(url, str) or not url.strip():
        diagnostics.append(f"{path}: link requires a label and URL.")
        return
    _check_url(url, f"{path}.url", diagnostics, allow_http=path.endswith(".cta") and getattr(value, "allow_http", False))


def _check_url(value: object, path: str, diagnostics: list[str], *, allow_http: bool = False) -> None:
    try:
        validate_url(value, allow_http=allow_http)
    except ValueError as error:
        diagnostics.append(f"{path}: {error}")


class _EmailHTML(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.diagnostics: list[str] = []
        self.cells: list[tuple[dict[str, str | None], list[str], bool]] = []
        self.strong: list[tuple[dict[str, str | None], list[str], bool]] = []
        self.text: list[str] = []
        self.urls: list[str] = []
        self.spans: list[bool] = []
        self.hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        css = self._style(values.get("style"))
        href = values.get("href")
        if tag == "a" and isinstance(href, str) and href:
            self.urls.append(href)
        if tag in {"script", "style"}:
            self.hidden += 1
        if tag in {"p", "h1", "h2", "h3", "h4", "div", "br", "td", "li"}:
            self.text.append(" ")
        if tag == "table" and css.get("border-style") != "none":
            self.diagnostics.append("table-border: each table must declare border-style:none.")
        if tag == "table" and self.cells:
            cell_attrs, content, _ = self.cells[-1]
            self.cells[-1] = (cell_attrs, content, True)
        if tag == "td":
            if css.get("border-style") != "none" and not all(css.get(f"border-{side}-style") == "none" for side in ("top", "right", "bottom", "left")):
                self.diagnostics.append("cell-border: each td must declare border-style:none.")
            self.cells.append((values, [], False))
        if tag == "strong":
            self.strong.append((values, [], any(self.spans)))
        if tag == "span":
            self.spans.append(values.get("data-stat") == "true" or bool(re.search(r"\bfontSize(?:XxLargePlus|XLargePlus|Super)\b", values.get("class") or "")))
        if any(value.casefold() == "solid" or " solid " in f" {value.casefold()} " for value in self._edges(values.get("style")).values()):
            self.diagnostics.append("solid-border: solid borders are not email-safe.")
        for name, value in css.items():
            if name in {"background", "background-image", "background-color"} and (
                "gradient" in value.casefold() or "rgba(" in value.casefold()
            ):
                self.diagnostics.append("solid-fill: gradients and rgba fills are not email-safe.")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"} and self.hidden:
            self.hidden -= 1
        if tag in {"p", "h1", "h2", "h3", "h4", "div", "td", "li"}:
            self.text.append(" ")
        if tag == "td" and self.cells:
            attrs, content, nested = self.cells.pop()
            value = "".join(content)
            if not nested and value and not value.strip("\u00a0 \t\n\r"):
                self.diagnostics.append("empty-cell: cells cannot contain only whitespace or &nbsp;.")
            if not nested and not value.strip("\u00a0 \t\n\r") and not self._padding_safe(attrs.get("style")):
                self.diagnostics.append("empty-padding: empty cells must use padding:0 !important.")
        if tag == "strong" and self.strong:
            attrs, content, parent_role = self.strong.pop()
            role = attrs.get("data-stat") == "true" or parent_role
            if role and not re.search(r"\bfontSize(?:XxLargePlus|XLargePlus|Super)\b", attrs.get("class") or ""):
                self.diagnostics.append("stat-size: large numbers must carry their size class on strong.")
        if tag == "span" and self.spans:
            self.spans.pop()

    def handle_data(self, data: str) -> None:
        if self.hidden:
            return
        self.text.append(data)
        if "\u2014" in data:
            self.diagnostics.append("em-dash: reader-visible text cannot contain an em dash.")
        for _, content, _ in self.cells:
            content.append(data)
        for _, content, _ in self.strong:
            content.append(data)

    @property
    def visible(self) -> str:
        return " ".join("".join(self.text).replace("\u00a0", " ").split())

    @staticmethod
    def _style(value: str | None) -> dict[str, str]:
        styles: dict[str, tuple[str, bool]] = {}
        for entry in (value or "").split(";"):
            if ":" not in entry:
                continue
            key, item = entry.split(":", 1)
            key, item = key.strip().casefold(), item.strip().casefold()
            important = item.endswith("!important")
            if key not in styles or not styles[key][1] or important:
                styles[key] = (item, important)
        return {key: item.removesuffix("!important").strip() for key, (item, _) in styles.items()}

    @staticmethod
    def _padding_safe(value: str | None) -> bool:
        sides = dict.fromkeys(("top", "right", "bottom", "left"), ("", False))
        for entry in (value or "").split(";"):
            if ":" not in entry:
                continue
            key, item = (part.strip().casefold() for part in entry.split(":", 1))
            priority = item.endswith("!important")
            item = item.removesuffix("!important").strip()
            if key == "padding":
                values = item.split()
                if not 1 <= len(values) <= 4:
                    continue
                expanded = (values * 4 if len(values) == 1 else
                            (values[0], values[1], values[0], values[1]) if len(values) == 2 else
                            (values[0], values[1], values[2], values[1]) if len(values) == 3 else tuple(values))
                targets = dict(zip(sides, expanded))
            elif key.startswith("padding-") and key.removeprefix("padding-") in sides:
                targets = {key.removeprefix("padding-"): item}
            else:
                continue
            for side, padding in targets.items():
                if not sides[side][1] or priority:
                    sides[side] = (padding, priority)
        return all(padding == "0" and priority for padding, priority in sides.values())

    @staticmethod
    def _edges(value: str | None) -> dict[str, str]:
        edges = dict.fromkeys(("top", "right", "bottom", "left"), "")
        important: set[str] = set()
        for entry in (value or "").split(";"):
            if ":" not in entry:
                continue
            key, style = (part.strip().casefold() for part in entry.split(":", 1))
            priority = style.endswith("!important")
            style = style.removesuffix("!important").strip()
            if key in {"border", "border-style"}:
                targets = tuple(edges)
            elif key.startswith("border-") and key.removeprefix("border-").removesuffix("-style") in edges:
                targets = (key.removeprefix("border-").removesuffix("-style"),)
            else:
                continue
            for side in targets:
                if side not in important or priority:
                    edges[side] = style
                    if priority:
                        important.add(side)
        return edges


def evaluate_email_safe(canvas: object) -> GateResult:
    """Check the deterministic SharePoint email rendering contract."""
    if isinstance(canvas, (list, tuple)):
        html = "".join(str(control.get("innerHTML", "")) for control in canvas if isinstance(control, dict))
        for control in canvas:
            if isinstance(control, dict):
                data = control.get("webPartData")
                if isinstance(data, dict):
                    properties = data.get("properties")
                    if isinstance(properties, dict):
                        html += str(properties.get("htmlTitle", ""))
                        html += str(properties.get("title", ""))
                        html += str(properties.get("topicHeader", ""))
    elif isinstance(canvas, str):
        html = canvas
    else:
        return _result("C6", ("canvas: expected HTML or canvas controls.",))
    parser = _EmailHTML()
    parser.feed(html)
    parser.close()
    return _result("C6", parser.diagnostics)


def _field_present(item: Any, field: str) -> bool:
    if field in {"before", "after"}:
        alias = {"before": "started_as", "after": "today"}[field]
        if getattr(item, alias, None):
            return True
    value = getattr(item, field, None)
    if value is not None and value != "" and value != ():
        return True
    kind_fields = getattr(item, "kind_fields", {})
    return field in kind_fields and kind_fields[field] is not None and kind_fields[field] != ""


def _check_workstream_groups(resolved: Any, groups: tuple[Any, ...], diagnostics: list[str]) -> None:
    for workstream_id in getattr(resolved.item, "workstream_ids", ()):
        matches = tuple(group.id for group in groups if workstream_id in group.workstream_ids)
        if len(matches) != 1:
            diagnostics.append(
                f"{resolved.item.id}: workstream {workstream_id!r} must belong to exactly one group; found {len(matches)}."
            )


def _enum_value(value: Any) -> str:
    raw = getattr(value, "value", value)
    return str(raw)


def _item_kind(item: Any) -> str:
    configured = getattr(item, "kind", None)
    if configured is not None:
        return _enum_value(configured)
    if isinstance(item, StoryItem):
        return "story"
    if isinstance(item, PracticeItem):
        return "practice"
    if isinstance(item, UpdateItem):
        return "update"
    return type(item).__name__


def _strip_name_qualifier(value: str) -> str:
    return re.sub(r"\s*\([^)]*\)\s*$", "", value).strip()


def _contains_literal_name(text: str, display_name: str) -> bool:
    return re.search(rf"(?<![\w-]){re.escape(display_name)}(?![\w-])", text, flags=re.IGNORECASE) is not None


_PLACEHOLDER_RE = re.compile(r"\{\{[^{}]+\}\}")
_FACT_TOKEN_RE = re.compile(r"\{\{fact:([^{}]+)\}\}")
_PLACEHOLDER_BLOCK_RE = re.compile(r"\[(?:TBD)[^\]]*\]|\bTBD\b|\bTODO\b", flags=re.IGNORECASE)
_STATUS_MONTH_RE = re.compile(
    r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
    r"Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    r"(?:\s*[-\u2013]\s*(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?))?"
    r"\s+\d{4}\b",
    flags=re.IGNORECASE,
)
_IDENTIFIER_PATTERNS: dict[str, re.Pattern[str]] = {
    "workstream_id": re.compile(r"\bWS\d+(?:-[A-Za-z0-9-]+)?\b", flags=re.IGNORECASE),
    "version": re.compile(r"\bv\d+(?:\.\d+)*\b", flags=re.IGNORECASE),
    "sku_tier": re.compile(r"\b[PSE]v\d+\b", flags=re.IGNORECASE),
    "sev_range": re.compile(r"\bSev\d+(?:\s*[-\u2013]\s*\d+)?\b", flags=re.IGNORECASE),
    "pr_number": re.compile(r"\bPR\s*\d+\b", flags=re.IGNORECASE),
    "ado_id": re.compile(r"\bADO\s+\d+\b", flags=re.IGNORECASE),
    "product_name": re.compile(r"\b(?:AI|ML)[A-Za-z0-9.-]*\b", flags=re.IGNORECASE),
    "t_plus": re.compile(r"\bT\+\d+\b", flags=re.IGNORECASE),
    "time_range": re.compile(
        r"\b\d{1,2}:\d{2}(?:\s*(?:PT|PST|PDT))?\s*[-\u2013]\s*"
        r"\d{1,2}:\d{2}\s*(?:PT|PST|PDT)\b",
        flags=re.IGNORECASE,
    ),
}
_PRIMITIVE_KINDS = PRIMITIVE_KINDS
_KIND_FIELDS = KIND_FIELDS

GATE_EVALUATORS = (evaluate_mg1, evaluate_mg2, evaluate_mg3, evaluate_mg4, evaluate_mg5, evaluate_mg6)


__all__ = [
    "GATE_EVALUATORS",
    "GateContext",
    "GateMode",
    "evaluate_all",
    "evaluate_for_mode",
    "evaluate_mg1",
    "evaluate_mg2",
    "evaluate_mg3",
    "evaluate_mg4",
    "evaluate_mg5",
    "evaluate_mg6",
]
