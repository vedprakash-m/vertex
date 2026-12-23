from __future__ import annotations

from collections.abc import Iterator
import re

from .models import (
    EditionConfig,
    IssuePlan,
    ItemFact,
    Placement,
    PracticeItem,
    ResolvedIssue,
    ResolvedItem,
    ResolvedPerson,
    StoryItem,
    TextOrigin,
    TextSpan,
    UpdateItem,
)


_PERSON_TOKEN = re.compile(r"\{\{(person:[^}]+)\}\}")


def _span(
    origin: TextOrigin,
    path: str,
    text: str,
    *,
    item_id: str | None = None,
    placement: Placement | None = None,
) -> TextSpan:
    return TextSpan(
        origin=origin,
        path=path,
        text=text,
        item_id=item_id,
        placement=placement,
    )


def _fact_spans(issue: ResolvedIssue, resolved: ResolvedItem, fact: ItemFact) -> Iterator[TextSpan]:
    base = f"items.{resolved.item.id}.facts.{fact.id}"
    yield _span(
        TextOrigin.FACT,
        f"{base}.display",
        fact.display,
        item_id=resolved.item.id,
        placement=resolved.placement,
    )
    yield _span(
        TextOrigin.FACT,
        f"{base}.caption",
        fact.caption,
        item_id=resolved.item.id,
        placement=resolved.placement,
    )
    yield _span(
        TextOrigin.FACT,
        f"{base}.label",
        issue.edition.evidence_labels[fact.label.value],
        item_id=resolved.item.id,
        placement=resolved.placement,
    )
    if fact.label_date is not None:
        yield _span(
            TextOrigin.FACT,
            f"{base}.label_date",
            fact.label_date.isoformat(),
            item_id=resolved.item.id,
            placement=resolved.placement,
        )


def _authored_item_spans(resolved: ResolvedItem) -> Iterator[TextSpan]:
    item = resolved.item
    base = f"items.{item.id}"
    values: list[tuple[str, str]] = []
    if isinstance(item, StoryItem):
        values.extend((("title", item.title),))
        for name in ("eyebrow", "status_line", "started_as", "today", "how_it_works", "try_it"):
            value = getattr(item, name, None)
            if value is not None:
                values.append((name, value))
        for index, link in enumerate(getattr(item, "footer_links", ())):
            values.append((f"footer_links.{index}.label", link.label))
        if item.summary is not None:
            values.append(("summary", item.summary))
        if item.team is not None:
            values.append(("team", item.team))
        if item.status is not None:
            values.append(("status.text", item.status.text))
            if item.status.note is not None:
                values.append(("status.note", item.status.note))
        values.extend((f"kind_fields.{key}", value) for key, value in item.kind_fields.items())
        if item.cta is not None:
            values.append(("cta.label", item.cta.label))
        if item.contact and item.contact.label is not None:
            values.append(("contact.label", item.contact.label))
    elif isinstance(item, PracticeItem):
        values.extend((("title", item.title), ("summary", item.summary)))
        values.extend((f"steps.{index}", step) for index, step in enumerate(item.steps))
        if item.help is not None:
            values.append(("help.text", item.help.text))
            for index, link in enumerate(item.help.links):
                values.append((f"help.links.{index}.label", link.label))
        if item.cta is not None:
            values.append(("cta.label", item.cta.label))
    elif isinstance(item, UpdateItem):
        values.append(("summary", item.summary))
        if item.row_label is not None:
            values.append(("row_label", item.row_label))
        if item.cta is not None:
            values.append(("cta.label", item.cta.label))
    for suffix, text in values:
        yield _span(
            TextOrigin.AUTHORED,
            f"{base}.{suffix}",
            text,
            item_id=item.id,
            placement=resolved.placement,
        )


def _person_reference_spans(issue: ResolvedIssue) -> Iterator[TextSpan]:
    for group in issue.edition.groups:
        for group_index, people_group in enumerate(group.people):
            for person_index, ref in enumerate(people_group):
                person = issue.registry_slice[ref]
                yield _span(
                    TextOrigin.REFERENCE,
                    f"groups.{group.id}.people.{group_index}.{person_index}",
                    person.display_name,
                )
    for span in _reader_authored_spans(issue):
        for ref in _PERSON_TOKEN.findall(span.text):
            if ref not in issue.registry_slice:
                continue
            yield _span(
                TextOrigin.REFERENCE,
                f"placeholders.{ref}",
                issue.registry_slice[ref].display_name,
            )


def _reader_authored_spans(issue: ResolvedIssue) -> Iterator[TextSpan]:
    for span in iter_text_spans(issue, include_references=False):
        if span.origin == TextOrigin.AUTHORED:
            yield span

def _resolved_issue_from_parts(
    edition: EditionConfig,
    plan: IssuePlan,
    items: tuple[ResolvedItem, ...],
) -> ResolvedIssue:
    registry: dict[str, ResolvedPerson] = {}
    for resolved in items:
        registry.update(resolved.issue_references)
        registry[resolved.item.owner] = resolved.owner
        registry[resolved.owner.entity_id] = resolved.owner
        if resolved.contact is not None and isinstance(resolved.item, StoryItem):
            registry[resolved.item.contact.person] = resolved.contact  # type: ignore[union-attr]
            registry[resolved.contact.entity_id] = resolved.contact
        if resolved.help_contact is not None and isinstance(resolved.item, PracticeItem):
            registry[resolved.item.help.contact] = resolved.help_contact  # type: ignore[union-attr]
            registry[resolved.help_contact.entity_id] = resolved.help_contact
        for token, display_name in resolved.references.items():
            ref = token.removeprefix("{{").removesuffix("}}")
            registry.setdefault(
                ref, ResolvedPerson(ref.removeprefix("person:"), display_name)
            )
    return ResolvedIssue(edition, plan, items, registry)


def iter_text_spans(
    edition_or_issue: EditionConfig | ResolvedIssue,
    plan: IssuePlan | None = None,
    items: tuple[ResolvedItem, ...] | None = None,
    *,
    include_references: bool = True,
) -> Iterator[TextSpan]:
    """Yield every reader-visible string with its source origin."""
    if isinstance(edition_or_issue, ResolvedIssue):
        issue = edition_or_issue
    else:
        if plan is None or items is None:
            raise TypeError("plan and items are required with an EditionConfig.")
        issue = _resolved_issue_from_parts(edition_or_issue, plan, items)
    edition = issue.edition
    edition_values = (
        ("page.title", edition.page.title),
        ("page.topic", edition.page.topic),
        ("page.banner.alt", edition.page.banner.alt),
        ("about_intro", edition.about_intro),
        ("about_closing", edition.about_closing),
        *(("intro." + str(index), text) for index, text in enumerate(edition.intro)),
        *(("footer." + str(index), text) for index, text in enumerate(edition.footer)),
    )
    for path, text in edition_values:
        yield _span(TextOrigin.AUTHORED, path, text)
    for name in ("title", "topic", "banner_alt"):
        yield _span(TextOrigin.AUTHORED, f"page.title_web_part.{name}", getattr(edition.page.title_web_part, name))

    for section in edition.sections:
        yield _span(TextOrigin.AUTHORED, f"sections.{section.id}.title", section.title)
        yield _span(
            TextOrigin.AUTHORED, f"sections.{section.id}.subtitle", section.subtitle
        )
    for name, label in edition.ui_labels.items():
        yield _span(TextOrigin.AUTHORED, f"ui_labels.{name}", label)
    for index, line in enumerate(edition.static_lines):
        yield _span(TextOrigin.AUTHORED, f"static_lines.{index}.label", line.label)
        yield _span(TextOrigin.AUTHORED, f"static_lines.{index}.text", line.text)
    for group in edition.groups:
        yield _span(TextOrigin.AUTHORED, f"groups.{group.id}.label", group.label)
        for key in ("story_label", "people_display"):
            value = getattr(group, key, None)
            if value:
                yield _span(TextOrigin.AUTHORED, f"groups.{group.id}.{key}", value)
        yield _span(
            TextOrigin.AUTHORED,
            f"groups.{group.id}.members_label",
            group.members_label,
        )
        yield _span(
            TextOrigin.AUTHORED,
            f"groups.{group.id}.public_goal",
            group.public_goal,
        )
        if group.link is not None:
            yield _span(
                TextOrigin.AUTHORED,
                f"groups.{group.id}.link.label",
                group.link.label,
            )
    for group_id, label in issue.plan.scope_labels.items():
        yield _span(TextOrigin.AUTHORED, f"scope_labels.{group_id}", label)
    for index, tile in enumerate(getattr(issue.plan, "tiles", ())):
        owner = next((row for row in issue.items if row.item.id == tile.item_id), None)
        yield _span(
            TextOrigin.AUTHORED, f"plan.tiles.{index}.caption", tile.caption,
            item_id=tile.item_id, placement=owner.placement if owner is not None else None,
        )
    for index, plug in enumerate(getattr(issue.plan, "article_plugs", ())):
        for key in ("label", "description"):
            yield _span(TextOrigin.AUTHORED, f"plan.article_plugs.{index}.{key}", getattr(plug, key))
        for link_index, link in enumerate(getattr(plug, "links", ())):
            yield _span(TextOrigin.AUTHORED, f"plan.article_plugs.{index}.links.{link_index}.label", link.label)
    closing = getattr(issue.plan, "closing", None)
    if closing is not None:
        for key in ("title", "text", "forward"):
            yield _span(TextOrigin.AUTHORED, f"plan.closing.{key}", getattr(closing, key))
        yield _span(TextOrigin.AUTHORED, "plan.closing.link.label", closing.link.label)

    group_counts = {group.id: 0 for group in edition.groups}
    for resolved in issue.items:
        yield from _authored_item_spans(resolved)
        group_counts[resolved.item.group] += 1
        if isinstance(resolved.item, (StoryItem, PracticeItem, UpdateItem)):
            for fact in resolved.item.facts:
                yield from _fact_spans(issue, resolved, fact)
        if isinstance(resolved.item, PracticeItem):
            for index in range(len(resolved.item.steps)):
                yield _span(
                    TextOrigin.GENERATED,
                    f"items.{resolved.item.id}.steps.{index}.step_number",
                    str(index + 1),
                    item_id=resolved.item.id,
                    placement=resolved.placement,
                )
        yield _span(
            TextOrigin.REFERENCE,
            f"items.{resolved.item.id}.owner",
            resolved.owner.display_name,
            item_id=resolved.item.id,
            placement=resolved.placement,
        )
        if resolved.contact is not None:
            yield _span(
                TextOrigin.REFERENCE,
                f"items.{resolved.item.id}.contact.person",
                resolved.contact.display_name,
                item_id=resolved.item.id,
                placement=resolved.placement,
            )
        if resolved.help_contact is not None:
            yield _span(
                TextOrigin.REFERENCE,
                f"items.{resolved.item.id}.help.contact",
                resolved.help_contact.display_name,
                item_id=resolved.item.id,
                placement=resolved.placement,
            )

    for group_id, count in group_counts.items():
        yield _span(TextOrigin.GENERATED, f"scope.{group_id}.count", str(count))
    if include_references:
        yield from _person_reference_spans(issue)
