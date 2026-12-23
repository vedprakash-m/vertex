from __future__ import annotations

from dataclasses import dataclass
from html import escape
import re
from typing import TYPE_CHECKING, Literal, Mapping, Sequence, TypedDict, cast

if TYPE_CHECKING:
    from src.core.magazine.models import (
        ActionLink,
        GroupConfig,
        ItemFact,
        Placement,
        PracticeItem,
        ResolvedIssue,
        ResolvedItem,
        ResolvedPerson,
        SectionConfig,
        StoryItem,
        UpdateItem,
    )


@dataclass(frozen=True, slots=True)
class RenderBlock:
    section_id: str
    primitive: str
    emphasis: str
    parts: tuple[Mapping[str, object], ...]


class TextControl(TypedDict):
    kind: Literal["text"]
    html: str


class ButtonControl(TypedDict):
    kind: Literal["button"]
    label: str
    url: str


PrimitiveControl = TextControl | ButtonControl


class RenderPart(TypedDict):
    section_factor: int
    row: int
    controls: tuple[PrimitiveControl, ...]


_PRIMITIVE_KINDS = {
    "featured_single": frozenset({"story"}),
    "grid_2": frozenset({"story"}),
    "steps": frozenset({"practice"}),
    "rows": frozenset({"update"}),
    "about": frozenset(),
}

_PRIMITIVE_REQUIRED_FIELDS = {
    "featured_single": frozenset(
        {
            "title",
            "owner",
            "group",
            "summary",
            "body",
            "before",
            "after",
            "how_it_works",
            "headline",
            "status",
            "contact",
            "cta",
            "team",
        }
    ),
    "grid_2": frozenset(
        {
            "title",
            "owner",
            "group",
            "summary",
            "body",
            "headline",
            "status",
            "contact",
            "cta",
            "team",
        }
    ),
    "steps": frozenset(
        {
            "title",
            "summary",
            "owner",
            "group",
            "steps",
            "help",
            "cta",
        }
    ),
    "rows": frozenset({"summary", "owner", "group", "as_of", "row_label", "cta"}),
    "about": frozenset(),
}
_FACT_TOKEN_RE = re.compile(r"\{\{fact:([^{}]+)\}\}")


def validate_primitive_compatibility(section: SectionConfig) -> None:
    """Validate the static primitive, kind and required-field contract."""

    primitive = section.primitive
    allowed_kinds = _PRIMITIVE_KINDS.get(primitive)
    if allowed_kinds is None:
        raise ValueError(f"Unknown newsletter primitive: {primitive!r}.")

    actual_kinds = frozenset(section.kinds)
    if primitive == "about":
        compatible = not actual_kinds
    else:
        compatible = bool(actual_kinds) and actual_kinds <= allowed_kinds
    if not compatible:
        raise ValueError(
            f"Newsletter primitive {primitive!r} is incompatible with kinds "
            f"{sorted(actual_kinds)!r}."
        )

    unsupported = frozenset(section.requires) - _PRIMITIVE_REQUIRED_FIELDS[primitive]
    if unsupported:
        raise ValueError(
            f"Newsletter primitive {primitive!r} cannot satisfy requires "
            f"{sorted(unsupported)!r}."
        )


def _text_control(html: str) -> TextControl:
    return {"kind": "text", "html": html}


def _button_control(label: str, url: str) -> ButtonControl:
    return {"kind": "button", "label": label, "url": url}


def _part(
    section_factor: int,
    controls: Sequence[PrimitiveControl],
    *,
    row: int = 0,
) -> RenderPart:
    return {
        "section_factor": section_factor,
        "row": row,
        "controls": tuple(controls),
    }


def _palette_secondary(issue: ResolvedIssue) -> str:
    return getattr(
        issue.edition.palette,
        "text_secondary",
        None,
    ) or issue.edition.palette.status_tones["gray"][1]


def _palette_primary(issue: ResolvedIssue) -> str | None:
    return getattr(issue.edition.palette, "text_primary", None)


def _palette_surface(issue: ResolvedIssue) -> str:
    return getattr(
        issue.edition.palette,
        "surface",
        None,
    ) or issue.edition.palette.status_tones["gray"][0]


def _typography_value(issue: ResolvedIssue, name: str, default: str) -> str:
    typography = getattr(issue.edition, "typography", None)
    return getattr(typography, name, default)


def _section_heading(issue: ResolvedIssue, section: SectionConfig) -> str:
    return (
        f"<h2>{escape(section.title, quote=True)}</h2>"
        f'<p><span style="color:{escape(_palette_secondary(issue), quote=True)};">'
        f"{escape(section.subtitle, quote=True)}</span></p>"
    )


def _card(issue: ResolvedIssue, html: str) -> str:
    return (
        '<table style="width:100%;border-collapse:collapse;'
        'border-style:none;border-width:0;">'
        '<tbody><tr style="border-style:none;border-width:0;">'
        f'<td style="background-color:{escape(_palette_surface(issue), quote=True)};'
        f'padding:18px 20px;'
        f'vertical-align:top;border-style:none;border-width:0;">'
        f"{html}</td></tr></tbody></table>"
    )


def resolve_fact_text(
    evidence_labels: Mapping[str, str],
    fact: ItemFact,
) -> str:
    label = evidence_labels.get(
        _evidence_label_value(fact.label),
        _evidence_label_value(fact.label),
    )
    date = (
        f", {fact.label_date.strftime('%b')} {fact.label_date.day}"
        if fact.label_date is not None
        else ""
    )
    return f"{fact.display} ({label}{date})"


def resolve_item_plain_text(
    text: str | None,
    resolved: ResolvedItem,
    evidence_labels: Mapping[str, str],
    *,
    show_evidence: bool = True,
) -> str:
    if text is None:
        return ""
    rendered = text

    def replace_fact(match: re.Match[str]) -> str:
        fact_id = match.group(1)
        fact = next(
            (
                value
                for value in getattr(resolved.item, "facts", ())
                if value.id == fact_id
            ),
            None,
        )
        if fact is None:
            raise ValueError(
                f"Item {resolved.item.id!r} references unknown fact "
                f"{fact_id!r}."
            )
        return resolve_fact_text(evidence_labels, fact) if show_evidence else fact.display

    rendered = _FACT_TOKEN_RE.sub(replace_fact, rendered)
    for token, display_name in resolved.references.items():
        rendered = rendered.replace(token, display_name)
    for reference, person in resolved.issue_references.items():
        if reference.startswith("person:"):
            rendered = rendered.replace("{{" + reference + "}}", person.display_name)
    return rendered


def _resolved_plain_text(
    issue: ResolvedIssue,
    text: str | None,
    resolved: ResolvedItem,
) -> str:
    return resolve_item_plain_text(
        text,
        resolved,
        issue.edition.evidence_labels,
    )


def _resolved_text(
    issue: ResolvedIssue,
    text: str | None,
    resolved: ResolvedItem,
) -> str:
    return escape(_resolved_plain_text(issue, text, resolved), quote=True)


def _accent_link(
    issue: ResolvedIssue,
    label: str,
    url: str,
    *,
    text_decoration: str | None = "none",
) -> str:
    rendered_label = label.rstrip()
    if not rendered_label.endswith("›"):
        rendered_label += "\u00a0›"
    decoration = (
        "text-decoration:none;"
        if text_decoration is not None
        else ""
    )
    return (
        f'<a href="{escape(url, quote=True)}" '
        f'style="color:{escape(issue.edition.palette.accent, quote=True)};'
        f'{decoration}">'
        f"{escape(rendered_label, quote=True).replace(chr(160), '&nbsp;')}</a>"
    )


def _resolved_update_text(
    issue: ResolvedIssue,
    resolved: ResolvedItem,
    item: UpdateItem,
) -> str:
    return _resolved_text(issue, item.summary, resolved)


def _evidence_label_value(label: object) -> str:
    value = getattr(label, "value", label)
    return str(value)


def _item_for_part(issue: ResolvedIssue, item_id: str) -> ResolvedItem | None:
    for resolved in issue.items:
        if resolved.item.id == item_id:
            return resolved
    return None


def _placed_items(
    issue: ResolvedIssue,
    section: SectionConfig,
    placement: Placement,
) -> tuple[ResolvedItem, ...]:
    return tuple(
        resolved
        for resolved in issue.items
        if resolved.placement.section_id == section.id
        and resolved.placement.issue == placement.issue
    )


def _group(issue: ResolvedIssue, group_id: str) -> GroupConfig | None:
    for group in issue.edition.groups:
        if group.id == group_id:
            return group
    return None


def _marker(
    issue: ResolvedIssue,
    item: StoryItem | PracticeItem | UpdateItem,
    *,
    color: str | None = None,
) -> str:
    group = _group(issue, item.group)
    label = group.label if group is not None else item.group
    marker_color = color or issue.edition.palette.groups.get(
        item.group, issue.edition.palette.accent
    )
    small = _typography_value(issue, "marker", "fontSizeSmall")
    return (
        f'<p><span class="{escape(small, quote=True)}">'
        f'<span style="color:{escape(marker_color, quote=True)};">■</span>&nbsp;'
        f'<span style="color:{escape(_palette_secondary(issue), quote=True)};">'
        f"{escape(label, quote=True)}</span></span></p>"
    )


def _fact_by_id(item: StoryItem, fact_id: str) -> ItemFact | None:
    for fact in item.facts:
        if fact.id == fact_id:
            return fact
    return None


def _headline_stat(
    issue: ResolvedIssue,
    resolved: ResolvedItem,
    fact: ItemFact,
    *,
    featured: bool,
) -> str:
    label = issue.edition.evidence_labels.get(
        _evidence_label_value(fact.label),
        _evidence_label_value(fact.label),
    )
    date = (
        f" {fact.label_date.strftime('%b')} {fact.label_date.day}"
        if fact.label_date is not None
        else ""
    )
    size = _typography_value(
        issue,
        "featured_stat" if featured else "grid_stat",
        "fontSizeXxLargePlus" if featured else "fontSizeXLargePlus",
    )
    caption_class = _typography_value(issue, "caption", "fontSizeSmall")
    return (
        f'<p><span class="{escape(size, quote=True)}">'
        f'<span style="color:{escape(issue.edition.palette.accent, quote=True)};">'
        f"{escape(fact.display, quote=True)}</span></span><br>"
        f'<span class="{escape(caption_class, quote=True)}">'
        f'<span style="color:{escape(_palette_secondary(issue), quote=True)};">'
        f"{_resolved_text(issue, fact.caption, resolved)} · "
        f"{escape(label, quote=True)}{escape(date, quote=True)}</span></span></p>"
    )


def _headline_facts(
    issue: ResolvedIssue,
    resolved: ResolvedItem,
    item: StoryItem,
    *,
    featured: bool,
) -> str:
    return "".join(
        _headline_stat(issue, resolved, fact, featured=featured)
        for fact_id in item.headline
        if (fact := _fact_by_id(item, fact_id)) is not None
    )


def _status(
    issue: ResolvedIssue,
    resolved: ResolvedItem,
    item: StoryItem,
) -> str:
    status = item.status
    if status is None:
        return ""
    background, foreground = issue.edition.palette.status_tones[status.tone]
    owner_team = status.note
    if not owner_team:
        owner_team = resolved.owner.display_name
        if item.team:
            owner_team = f"{owner_team}, {item.team}"
    pill_class = _typography_value(issue, "pill", "fontSizeSmall")
    return (
        f'<p><span class="{escape(pill_class, quote=True)}"><span style="'
        f"background-color:{escape(background, quote=True)};"
        f"color:{escape(foreground, quote=True)};"
        '"><strong>●&nbsp;'
        f"{_resolved_text(issue, status.text, resolved)}"
        "</strong></span>&nbsp;&nbsp;"
        f'<span style="color:{escape(_palette_secondary(issue), quote=True)};">'
        f"{_resolved_text(issue, owner_team, resolved)}</span></span></p>"
    )


def _contact(issue: ResolvedIssue, resolved: ResolvedItem, item: StoryItem) -> str:
    contact = item.contact
    if contact is None:
        return ""
    if resolved.contact is None:
        raise ValueError(f"Item {item.id!r} has an unresolved contact.")
    label = contact.label or issue.edition.ui_labels["contact"]
    primary = _palette_primary(issue)
    open_color = (
        f'<span style="color:{escape(primary, quote=True)};">'
        if primary is not None
        else ""
    )
    close_color = "</span>" if primary is not None else ""
    return (
        f"<p>{open_color}<strong>{escape(label, quote=True)}</strong> "
        f"{escape(resolved.contact.display_name, quote=True)}."
        f"{close_color}</p>"
    )


def _cta_controls(
    issue: ResolvedIssue,
    resolved: ResolvedItem,
    action: ActionLink | None,
) -> tuple[ButtonControl, ...]:
    if action is None:
        return ()
    return (
        _button_control(
            _resolved_plain_text(issue, action.label, resolved),
            action.url,
        ),
    )


def _grid_cta_controls(
    issue: ResolvedIssue,
    resolved: ResolvedItem,
    item: StoryItem,
) -> tuple[ButtonControl, ...]:
    if item.cta is None or item.contact is None:
        return _cta_controls(issue, resolved, item.cta)
    contact_label = issue.edition.ui_labels.get("contact", "").rstrip(":").strip()
    if contact_label:
        action_label = item.cta.label.casefold().strip()
        contact_action = contact_label.casefold()
        if action_label == contact_action or action_label.startswith(
            contact_action + " "
        ):
            return ()
    return _cta_controls(issue, resolved, item.cta)


def _requires_html(
    issue: ResolvedIssue,
    resolved: ResolvedItem,
    item: StoryItem,
    section: SectionConfig,
) -> str:
    rendered: list[str] = []
    for field in section.requires:
        label = issue.edition.ui_labels.get(field, field)
        text = item.kind_fields.get(field, "")
        rendered.append(
            f"<p><strong>{escape(label, quote=True)}</strong> "
            f"{_resolved_text(issue, text, resolved)}</p>"
        )
    return "".join(rendered)


def render_featured_single(
    issue: ResolvedIssue,
    section: SectionConfig,
    placement: Placement,
) -> RenderBlock:
    placed = _placed_items(issue, section, placement)
    if not placed:
        if section.min_items:
            raise ValueError(f"Section {section.id!r} requires a featured story.")
        return RenderBlock(section.id, section.primitive, section.emphasis, ())
    resolved = placed[0]
    item = cast("StoryItem", resolved.item)
    left = _headline_facts(issue, resolved, item, featured=True) + _status(
        issue, resolved, item
    )
    right = (
        f"<h3>{_resolved_text(issue, item.title, resolved)}</h3>"
        f"{_marker(issue, item)}"
        f"{_requires_html(issue, resolved, item, section)}"
    )
    return RenderBlock(
        section.id,
        section.primitive,
        section.emphasis,
        (
            _part(
                4,
                (_text_control(left), *_cta_controls(issue, resolved, item.cta)),
            ),
            _part(8, (_text_control(right),)),
        ),
    )


def render_grid_2(
    issue: ResolvedIssue,
    section: SectionConfig,
    placement: Placement,
) -> RenderBlock:
    placed = _placed_items(issue, section, placement)
    has_single_last_row = len(placed) % 2 == 1
    parts: list[Mapping[str, object]] = []
    for index, resolved in enumerate(placed):
        factor = (
            12
            if len(placed) == 1
            or (has_single_last_row and index == len(placed) - 1)
            else 6
        )
        item = cast("StoryItem", resolved.item)
        html = (
            f"<h3>{_resolved_text(issue, item.title, resolved)}</h3>"
            f"{_marker(issue, item)}"
            f"{_headline_facts(issue, resolved, item, featured=False)}"
            f"<p>{_resolved_text(issue, item.summary, resolved)}</p>"
            f"{_status(issue, resolved, item)}"
            f"{_contact(issue, resolved, item)}"
        )
        parts.append(
            _part(
                factor,
                (
                    _text_control(html),
                    *_grid_cta_controls(issue, resolved, item),
                ),
                row=index // 2,
            )
        )
    return RenderBlock(section.id, section.primitive, section.emphasis, tuple(parts))


def render_steps(
    issue: ResolvedIssue,
    section: SectionConfig,
    placement: Placement,
) -> RenderBlock:
    placed = _placed_items(issue, section, placement)
    if not placed:
        return RenderBlock(section.id, section.primitive, section.emphasis, ())
    resolved = placed[0]
    item = cast("PracticeItem", resolved.item)
    large = _typography_value(issue, "large", "fontSizeLarge")
    steps = "".join(
        f'<p><span class="{escape(large, quote=True)}">'
        f'<span style="color:{escape(issue.edition.palette.accent, quote=True)};">'
        f"<strong>{index}</strong></span></span>&nbsp;&nbsp;"
        f"{_resolved_text(issue, step, resolved)}</p>"
        for index, step in enumerate(item.steps, start=1)
    )
    main = (
        f"<h3>{_resolved_text(issue, item.title, resolved)}</h3>"
        f"{_marker(issue, item)}"
        f"<p>{_resolved_text(issue, item.summary, resolved)}</p>"
        f"{steps}"
    )
    help_html = ""
    help_controls: tuple[PrimitiveControl, ...] = ()
    if item.help is not None:
        if resolved.help_contact is None:
            raise ValueError(f"Item {item.id!r} has an unresolved help contact.")
        help_html = (
            f"<p><strong>{escape(issue.edition.ui_labels['get_help'], quote=True)}</strong></p>"
            f'<p><span style="color:{escape(_palette_secondary(issue), quote=True)};">'
            f"{_resolved_text(issue, item.help.text, resolved)}</span></p>"
            f'<p><span style="color:{escape(_palette_secondary(issue), quote=True)};">'
            f"{escape(issue.edition.ui_labels['contact_inline'], quote=True)} "
            f"{escape(resolved.help_contact.display_name, quote=True)}</span></p>"
        )
        help_controls = (_text_control(_card(issue, help_html)),)
    return RenderBlock(
        section.id,
        section.primitive,
        section.emphasis,
        (
            _part(8, (_text_control(main),)),
            _part(
                4,
                (*help_controls, *_cta_controls(issue, resolved, item.cta)),
            ),
        ),
    )


def render_rows(
    issue: ResolvedIssue,
    section: SectionConfig,
    placement: Placement,
) -> RenderBlock:
    placed = _placed_items(issue, section, placement)
    rows: list[str] = []
    for resolved in placed:
        item = cast("UpdateItem", resolved.item)
        label = item.row_label or ""
        link = ""
        if item.cta is not None:
            link = " " + _accent_link(
                issue,
                _resolved_plain_text(issue, item.cta.label, resolved),
                item.cta.url,
                text_decoration=getattr(
                    item.cta,
                    "text_decoration",
                    "none",
                ),
            )
        rows.append(
            f"<strong>{escape(label, quote=True)}</strong>"
            f'<span style="color:{escape(_palette_secondary(issue), quote=True)};">:</span>&nbsp;'
            f"{_resolved_update_text(issue, resolved, item)}{link}"
        )
    for line in issue.edition.static_lines:
        if line.section != section.id:
            continue
        link = ""
        if line.url:
            link = " " + _accent_link(issue, line.label, line.url)
        rows.append(
            f"<strong>{escape(line.label, quote=True)}</strong>"
            f'<span style="color:{escape(_palette_secondary(issue), quote=True)};">:</span>&nbsp;'
            f"{_replace_edition_references(line.text, getattr(issue, 'registry_slice', {}))}{link}"
        )
    return RenderBlock(
        section.id,
        section.primitive,
        section.emphasis,
        (
            _part(
                12,
                (
                    _text_control(
                        _section_heading(issue, section)
                        + "<p>"
                        + "<br>".join(rows)
                        + "</p>"
                    ),
                ),
            ),
        )
        if rows
        else (),
    )


def render_about(
    issue: ResolvedIssue,
    section: SectionConfig,
    placement: Placement,
) -> RenderBlock:
    small = _typography_value(issue, "caption", "fontSizeSmall")
    parts: list[Mapping[str, object]] = [
        _part(
            12,
            (
                _text_control(
                    _section_heading(issue, section)
                    + f"<p>{escape(issue.edition.about_intro, quote=True)}</p>"
                ),
            ),
        )
    ]
    for group_index, group in enumerate(issue.edition.groups):
        color = issue.edition.palette.groups.get(
            group.id, issue.edition.palette.accent
        )
        members = ""
        if "members_label" in section.about_fields:
            members = (
                "<br>"
                f'<span class="{escape(small, quote=True)}">'
                f'<span style="color:{escape(_palette_secondary(issue), quote=True)};">'
                f"{escape(group.members_label, quote=True)}</span></span>"
            )
        values: list[str] = [
            (
                f'<p><span style="color:{escape(color, quote=True)};">■</span>&nbsp;'
                f"<strong>{escape(group.label, quote=True)}</strong>{members}</p>"
            )
        ]
        for field in section.about_fields:
            label = issue.edition.ui_labels.get(field, field)
            if field == "members_label":
                continue
            elif field == "goal":
                value = escape(group.public_goal, quote=True)
            elif field == "people":
                value = "; ".join(
                    ", ".join(
                        _person_name(issue, ref) for ref in nested_group
                    )
                    for nested_group in group.people
                )
            elif field == "latest":
                item_id = issue.plan.about_latest.get(group.id)
                resolved = _item_for_part(issue, item_id) if item_id else None
                if resolved is None:
                    continue
                if hasattr(resolved.item, "title"):
                    latest_titled = cast("StoryItem | PracticeItem", resolved.item)
                    value = escape(latest_titled.title, quote=True)
                else:
                    latest_update = cast("UpdateItem", resolved.item)
                    value = _resolved_update_text(issue, resolved, latest_update)
            elif field == "link":
                if group.link is None:
                    continue
                link_html = _accent_link(
                    issue,
                    group.link.label,
                    group.link.url,
                    text_decoration=getattr(
                        group.link,
                        "text_decoration",
                        "none",
                    ),
                )
                values.append(
                    f'<p><span class="{escape(small, quote=True)}">'
                    f"{link_html}</span></p>"
                )
                continue
            else:
                continue
            value_color = _palette_primary(issue)
            values.append(
                f'<p><span class="{escape(small, quote=True)}">'
                f'<span style="color:{escape(_palette_secondary(issue), quote=True)};">'
                f"{escape(label, quote=True)}</span><br>"
                + (
                    f'<span style="color:{escape(value_color, quote=True)};">'
                    if value_color is not None
                    else ""
                )
                + value
                + ("</span>" if value_color is not None else "")
                + "</span></p>"
            )
        parts.append(
            _part(
                4,
                (_text_control(_card(issue, "".join(values))),),
                row=1 + group_index // 3,
            )
        )
    closing_row = 1 + (len(issue.edition.groups) + 2) // 3
    parts.append(
        _part(
            12,
            (
                _text_control(
                    "<p>"
                    f'<span style="color:{escape(_palette_secondary(issue), quote=True)};">'
                    + _replace_edition_references(
                        issue.edition.about_closing,
                        issue.registry_slice,
                    )
                    + "</span>"
                    + "</p>"
                ),
            ),
            row=closing_row,
        )
    )
    return RenderBlock(section.id, section.primitive, section.emphasis, tuple(parts))


def _person_name(issue: ResolvedIssue, reference: str) -> str:
    person = issue.registry_slice[reference]
    return escape(person.display_name, quote=True)


def _replace_edition_references(
    text: str,
    registry_slice: Mapping[str, ResolvedPerson],
) -> str:
    rendered = escape(text, quote=True)
    for reference, person in registry_slice.items():
        if not reference.startswith("person:"):
            continue
        rendered = rendered.replace(
            "{{" + reference + "}}",
            escape(person.display_name, quote=True),
        )
    return rendered
