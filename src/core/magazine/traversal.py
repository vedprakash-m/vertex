from __future__ import annotations

from collections.abc import Iterator
import re

from .models import (
    ItemFact,
    Placement,
    PracticeItem,
    ResolvedIssue,
    ResolvedItem,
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
    for ref, person in issue.registry_slice.items():
        if ref == person.entity_id:
            continue
        yield _span(TextOrigin.REFERENCE, f"references.{ref}", person.display_name)
    for group in issue.edition.groups:
        for group_index, people_group in enumerate(group.people):
            for person_index, ref in enumerate(people_group):
                person = issue.registry_slice[ref]
                yield _span(
                    TextOrigin.REFERENCE,
                    f"groups.{group.id}.people.{group_index}.{person_index}",
                    person.display_name,
                )
    authored_values = (
        issue.edition.about_closing,
        *issue.edition.intro,
        issue.edition.page.description,
        *issue.edition.footer,
    )
    for value in authored_values:
        for ref in _PERSON_TOKEN.findall(value):
            yield _span(
                TextOrigin.REFERENCE,
                f"placeholders.{ref}",
                issue.registry_slice[ref].display_name,
            )


def iter_text_spans(issue: ResolvedIssue) -> Iterator[TextSpan]:
    """Yield every reader-visible string with its source origin."""
    edition = issue.edition
    edition_values = (
        ("page.title", edition.page.title),
        ("page.topic", edition.page.topic),
        ("page.description", edition.page.description),
        ("page.banner.alt", edition.page.banner.alt),
        ("about_intro", edition.about_intro),
        ("about_closing", edition.about_closing),
        *(("intro." + str(index), text) for index, text in enumerate(edition.intro)),
        *(("footer." + str(index), text) for index, text in enumerate(edition.footer)),
    )
    for path, text in edition_values:
        yield _span(TextOrigin.AUTHORED, path, text)

    for section in edition.sections:
        yield _span(TextOrigin.AUTHORED, f"sections.{section.id}.title", section.title)
        yield _span(
            TextOrigin.AUTHORED, f"sections.{section.id}.subtitle", section.subtitle
        )
    for index, line in enumerate(edition.static_lines):
        yield _span(TextOrigin.AUTHORED, f"static_lines.{index}.label", line.label)
        yield _span(TextOrigin.AUTHORED, f"static_lines.{index}.text", line.text)
    for group in edition.groups:
        yield _span(TextOrigin.AUTHORED, f"groups.{group.id}.label", group.label)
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

    group_counts = {group.id: 0 for group in edition.groups}
    for resolved in issue.items:
        yield from _authored_item_spans(resolved)
        group_counts[resolved.item.group] += 1
        if isinstance(resolved.item, StoryItem):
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
    yield from _person_reference_spans(issue)
