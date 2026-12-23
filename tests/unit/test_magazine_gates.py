from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.core.config_loader import EditorialRules, VerbositySettings
from src.core.ledger.source_refs import ADOWorkItemRef, OperatorAssertionRef
from src.core.magazine import gates
from src.core.magazine.digest import packet_digest
from src.core.magazine.gates import GateContext, evaluate_all, evaluate_mg1, evaluate_mg2, evaluate_mg3
from src.core.magazine.gates import evaluate_mg4, evaluate_mg5, evaluate_mg6
from src.core.magazine.models import Placement
from src.core.magazine.packets import Attestation, Packet
from src.core.magazine.store import load_edition, load_plan, resolve_issue


UTC = timezone.utc
FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "magazine"


def test_email_parser_handles_valueless_href_and_nested_cell_attributes() -> None:
    parser = gates._EmailHTML()
    parser.feed('<table style="border-style:none"><tr><td style="border-style:none"><a href>Label</a>'
                '<table style="border-style:none"><tr><td style="border-style:none">Nested</td></tr></table>'
                '</td></tr></table>')
    assert parser.urls == []
    assert "Label Nested" in parser.visible


def _fact(**overrides: object) -> SimpleNamespace:
    values: dict[str, object] = {
        "id": "fact-time",
        "display": "90-130 sec",
        "caption": "per review",
        "label": SimpleNamespace(value="reported"),
        "label_date": None,
        "period": None,
        "sources": (
            OperatorAssertionRef(
                asserted_by="person_a",
                asserted_at=datetime(2026, 11, 1, tzinfo=UTC),
                context="Owner confirmed.",
            ),
        ),
        "locator": "Validation note",
        "cite_url": None,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _item(**overrides: object) -> SimpleNamespace:
    values: dict[str, object] = {
        "id": "itm-featured",
        "revision": 1,
        "program_id": "acme",
        "kind": SimpleNamespace(value="story"),
        "title": "A useful change",
        "summary": "A concise description.",
        "owner": "person_a",
        "group": "team-a",
        "workstream_ids": ("ws-example",),
        "status": SimpleNamespace(text="Prototype", tone="gray", note=None),
        "headline": ("fact-time",),
        "cta": SimpleNamespace(label="Read the note", url="https://acme.invalid/note"),
        "contact": None,
        "facts": (_fact(),),
        "kind_fields": {"before": "Before", "after": "After", "how_it_works": "Method"},
        "sensitivity": "internal",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _section(**overrides: object) -> SimpleNamespace:
    values: dict[str, object] = {
        "id": "featured",
        "kinds": (SimpleNamespace(value="story"),),
        "min_items": 1,
        "max_items": 1,
        "primitive": "featured_single",
        "requires": ("before", "after", "how_it_works"),
        "headline_max": 2,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _resolved_item(*, item: SimpleNamespace | None = None) -> SimpleNamespace:
    item = item or _item()
    return SimpleNamespace(
        item=item,
        placement=SimpleNamespace(section_id="featured", issue=1),
        owner=SimpleNamespace(entity_id="person_a", display_name="Person A"),
        contact=None,
        help_contact=None,
        references={},
        issue_references={},
    )


def _issue(*, resolved_items: tuple[SimpleNamespace, ...] | None = None) -> SimpleNamespace:
    resolved_items = resolved_items or (_resolved_item(),)
    edition = SimpleNamespace(
        edition_id="acme_wins",
        program_id="acme",
        sections=(_section(),),
        groups=(
            SimpleNamespace(
                id="team-a",
                workstream_ids=("ws-example",),
                link=SimpleNamespace(label="Program page", url="https://acme.invalid"),
            ),
        ),
        audiences=(SimpleNamespace(id="engineering"),),
        static_lines=(),
        style_literals=("\u2014", "Sponsors:"),
        evidence_labels={"measured": "measured", "reported": "reported", "estimated": "estimated"},
        identifier_formats=(
            "workstream_id",
            "version",
            "sku_tier",
            "sev_range",
            "pr_number",
            "ado_id",
            "t_plus",
            "time_range",
        ),
    )
    plan = SimpleNamespace(edition_id="acme_wins", issue=1)
    return SimpleNamespace(
        edition=edition,
        plan=plan,
        items=resolved_items,
        registry_slice={"person_a": resolved_items[0].owner},
    )


def test_mg1_allows_only_explicit_http_authored_links(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gates, "_authored_spans", lambda context: ())
    issue = _issue()
    issue.items[0].item.cta = SimpleNamespace(label="Guide", url="http://acme.invalid/guide", allow_http=True)
    assert evaluate_mg1(_context(issue=issue)).passed
    issue.items[0].item.cta.allow_http = False
    assert not evaluate_mg1(_context(issue=issue)).passed


def test_c6_effective_styles_nested_tables_and_stat_roles() -> None:
    assert gates.evaluate_email_safe('<table style="border-style:solid;border-style:none"><tr><td style="border-style:solid;border-style:none;padding:0 !important"><table style="border-style:none"><tr><td style="border-style:none;padding:0 !important"></td></tr></table></td></tr></table>').passed
    assert not gates.evaluate_email_safe('<table style="border-style:none"><tr><td style="border-style:none;border-top:solid"><strong data-stat="true">12</strong></td></tr></table>').passed
    assert "stat-size" in " ".join(gates.evaluate_email_safe('<table style="border-style:none"><tr><td style="border-style:none"><strong data-stat="true">12</strong></td></tr></table>').diagnostics)
    assert "stat-size" in " ".join(gates.evaluate_email_safe('<strong data-stat="true">12</strong>').diagnostics)


def test_ban_list_decodes_visible_text_and_checks_urls_separately() -> None:
    rules = replace(_context().editorial_rules, banned_phrases=("bad phrase",))
    context = replace(_context(), editorial_rules=rules, rendered_text='<p>bad&nbsp;  phrase</p><a href="https://bad.invalid/">good</a>')
    assert gates._find_qg4_violations(context)
    assert not gates._find_qg4_violations(replace(context, rendered_text='<a href="https://bad.invalid/">good</a>'))
    raw = replace(context, rendered_text='<a href="https://sample.kusto.windows.net/query">good</a>')
    assert any("raw cluster URI" in value.phrase for value in gates._find_qg4_violations(raw))


def test_c6_padding_priority_property_case_and_banner_topic() -> None:
    base = '<table style="border-style:none"><tr><td style="border-style:none;{}"></td></tr></table>'
    assert "empty-padding" in " ".join(gates.evaluate_email_safe(base.format("padding:0 !important;PADDING:8px !important")).diagnostics)
    assert gates.evaluate_email_safe(base.format("PADDING:0 !important;padding:8px")).passed
    assert gates.evaluate_email_safe(base.format("padding:0 !important;padding-left:0 !important")).passed
    assert "empty-padding" in " ".join(gates.evaluate_email_safe(base.format("padding:0 0 0 0 0 !important")).diagnostics)
    assert not gates.evaluate_email_safe([{"webPartData": {"properties": {"topicHeader": "bad \u2014 mark"}}}]).passed


def test_c6_identifies_statistics_by_role_not_numeric_text() -> None:
    assert "stat-size" in " ".join(gates.evaluate_email_safe('<strong data-stat="true" class="fontSizeLarge">42%</strong>').diagnostics)
    assert "stat-size" in " ".join(gates.evaluate_email_safe('<span data-stat="true"><strong class="fontSizeLarge">42%</strong></span>').diagnostics)
    assert "stat-size" in " ".join(gates.evaluate_email_safe('<span class="fontSizeXxLargePlus"><strong class="fontSizeLarge">42%</strong></span>').diagnostics)
    assert gates.evaluate_email_safe('<strong class="fontSizeLarge">42</strong>').passed
    assert gates.evaluate_email_safe('<strong data-stat="true" class="fontSizeXLargePlus">42%</strong>').passed


def test_mg4_names_exact_field_number_and_supported_token() -> None:
    context = _fixture_context()
    item = context.issue.items[0]
    issue = replace(context.issue, items=(replace(item, item=replace(item.item, title="Synthetic intake 1")), *context.issue.items[1:]))
    result = evaluate_mg4(replace(context, issue=issue))
    assert any("items.itm-featured.title" in text and "'1'" in text and "{{fact:<id>}}" in text for text in result.diagnostics)


def test_gates_validate_item_link_contexts_and_stat_pair(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gates, "_authored_spans", lambda context: ())
    monkeypatch.setattr(gates, "iter_text_spans", lambda *args: ())
    issue = _issue()
    item = issue.items[0].item
    item.contact = SimpleNamespace(url="http://acme.invalid/contact")
    item.help = SimpleNamespace(links=(SimpleNamespace(label="Guide", url="http://acme.invalid/help"),))
    item.footer_links = (SimpleNamespace(label="Internal", url="#section"), SimpleNamespace(label="Bad", url="#bad slug"), SimpleNamespace(label="External", url="https://acme.invalid/footer"))
    result = evaluate_mg1(_context(issue=issue))
    assert any("contact.url" in value for value in result.diagnostics)
    assert any("help.links" in value for value in result.diagnostics)
    assert any("footer_links" in value for value in result.diagnostics)
    for ids in (("unknown",), ("fact-time", "fact-time"), ("fact-time",)):
        item.stat_pair = ids
        assert "stat_pair" in " ".join(evaluate_mg6(_context(issue=issue)).diagnostics)
    issue.edition.static_lines = (SimpleNamespace(section="featured"),)
    issue.items = ()
    assert not any("item count" in value for value in evaluate_mg6(_context(issue=issue)).diagnostics)
    assert gates.evaluate_email_safe('<table style="border-style:none"><tr><td style="border-style:none;border:solid!important;border-top:none"><strong>plain</strong></td></tr></table>').passed is False
    assert gates.evaluate_email_safe('<table style="border-style:none"><tr><td style="border-style:none;border:solid;border-top:none!important"><strong>plain</strong></td></tr></table>').passed is False
    assert gates._field_present(SimpleNamespace(started_as="Today"), "before")


def _context(
    *,
    issue: SimpleNamespace | None = None,
    packets: tuple[Packet, ...] = (),
    attestations: tuple[Attestation, ...] = (),
    stage: str = "render",
    rendered_text: str | None = "A useful change",
) -> GateContext:
    return GateContext(
        issue=issue or _issue(),
        packets=packets,
        attestations=attestations,
        editorial_rules=EditorialRules(
            schema_version="1.0",
            stale_warn_days=14,
            stale_block_days=30,
            banned_phrases=(),
            banned_openings=(),
            verbosity=VerbositySettings(None, None, None, None, None),
        ),
        stage=stage,
        rendered_text=rendered_text,
    )


def _span(text: str, *, origin: str = "authored", path: str = "items.itm-featured.summary") -> SimpleNamespace:
    return SimpleNamespace(
        origin=SimpleNamespace(value=origin),
        path=path,
        text=text,
        item_id="itm-featured",
        placement=None,
    )


@pytest.mark.parametrize(("html", "rule"), [
    ('<table></table>', 'table-border'),
    ('<td></td>', 'cell-border'),
    ('<td style="border-style:none;">&nbsp;</td>', 'empty-cell'),
    ('<td style="border-style:none;background:linear-gradient(red,blue);"></td>', 'solid-fill'),
    ('<td style="border-style:none;border:1px solid red;"></td>', 'solid-border'),
    ('<td style="border-style:none;"></td>', 'empty-padding'),
    ('<strong data-stat="true">42%</strong>', 'stat-size'),
    ('<p>bad — mark</p>', 'em-dash'),
])
def test_email_safe_gate_names_each_bad_rule(html: str, rule: str) -> None:
    from src.core.magazine.gates import evaluate_email_safe
    result = evaluate_email_safe(html)
    assert not result.passed
    assert any(rule in value for value in result.diagnostics)


def test_email_safe_gate_accepts_synthetic_card() -> None:
    from src.core.magazine.gates import evaluate_email_safe
    html = ('<table style="border-style:none;"><tr><td style="border-style:none;'
            'padding:0 !important;"></td><td style="border-style:none;">'
            '<strong class="fontSizeXLargePlus">42%</strong></td></tr></table>')
    assert evaluate_email_safe(html).passed


def _packet(*, packet_id: str = "packet-1", digest: str = "a" * 64) -> Packet:
    program_root = FIXTURE_ROOT / "acme"
    edition = load_edition(program_root, "acme_wins")
    plan = load_plan(program_root, "acme_wins", 1)
    resolved = next(
        item
        for item in resolve_issue(program_root, edition, plan).items
        if item.item.id == "itm-featured"
    )
    return Packet(
        packet_id=packet_id,
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        item_id="itm-featured",
        item_revision=1,
        owner_entity_id="person_a",
        digest=digest,
        resolved_item=resolved,
        created_at=datetime(2026, 11, 1, 10, tzinfo=UTC),
    )


def _attestation(packet: Packet, *, verdict: str = "yes") -> Attestation:
    return Attestation(
        packet_id=packet.packet_id,
        item_id=packet.item_id,
        digest=packet.digest,
        attester_entity_id=packet.owner_entity_id,
        verdict=verdict,
        recorded=OperatorAssertionRef(
            asserted_by=packet.owner_entity_id,
            asserted_at=datetime(2026, 11, 1, 11, tzinfo=UTC),
            context="Owner replied.",
        ),
    )


def _fixture_context(*, rendered_text: str = "A useful change") -> GateContext:
    program_root = FIXTURE_ROOT / "acme"
    edition = load_edition(program_root, "acme_wins")
    plan = load_plan(program_root, "acme_wins", 1)
    issue = resolve_issue(program_root, edition, plan)
    issue = replace(
        issue,
        edition=replace(
            issue.edition,
            about_closing="For help, contact {{person:person_a}}.",
        ),
    )
    packets = tuple(
        Packet(
            packet_id=f"packet-{index}",
            program_id=issue.edition.program_id,
            edition_id=issue.edition.edition_id,
            issue=issue.plan.issue,
            item_id=resolved.item.id,
            item_revision=resolved.item.revision,
            owner_entity_id=resolved.owner.entity_id,
            digest=packet_digest(
                resolved,
                resolved.placement,
                evidence_labels=issue.edition.evidence_labels,
                tiles=issue.plan.tiles,
            ),
            resolved_item=resolved,
            created_at=datetime(2026, 11, 1, 10, index, tzinfo=UTC),
        )
        for index, resolved in enumerate(issue.items)
    )
    attestations = tuple(_attestation(packet) for packet in packets)
    return _context(
        issue=issue,
        packets=packets,
        attestations=attestations,
        rendered_text=rendered_text,
    )


def test_all_gate_identifiers_are_registered_and_non_forceable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gates, "iter_text_spans", lambda *_: iter(()))
    monkeypatch.setattr(gates, "packet_digest", lambda resolved, placement, **_: "a" * 64)
    monkeypatch.setattr(gates, "_find_qg4_violations", lambda context: ())
    packet = _packet()
    results = evaluate_all(
        _context(
            packets=(packet,),
            attestations=(_attestation(packet),),
        )
    )

    assert [result.gate_id for result in results] == [
        "MG-1",
        "MG-2",
        "MG-3",
        "MG-4",
        "MG-5",
        "MG-6",
        "QG-4",
    ]
    assert all(hasattr(result, "forceable") is False for result in results)


def test_gate_context_and_stage_guards() -> None:
    with pytest.raises(ValueError, match="stage"):
        _context(stage="batch")  # type: ignore[arg-type]

    assert evaluate_mg1(_context(stage="load")).passed
    assert evaluate_mg2(_context(stage="load")).passed
    assert evaluate_mg3(_context(stage="confirm")).passed
    assert evaluate_mg4(_context(stage="confirm")).passed
    assert evaluate_mg5(_context(stage="confirm")).passed
    assert evaluate_mg6(_context(stage="confirm")).passed
    assert next(
        result
        for result in evaluate_all(replace(_fixture_context(), stage="confirm"))
        if result.gate_id == "QG-4"
    ).passed


def test_qg4_requires_full_rendered_text() -> None:
    result = next(
        result
        for result in evaluate_all(_fixture_context(rendered_text=None))
        if result.gate_id == "QG-4"
    )
    assert not result.passed
    assert "rendered text" in result.diagnostics[0]


def test_preview_mode_marks_mg2_pending_without_weakening_release(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(gates, "iter_text_spans", lambda *_: iter(()))
    monkeypatch.setattr(gates, "packet_digest", lambda resolved, placement, **_: "a" * 64)
    monkeypatch.setattr(gates, "_find_qg4_violations", lambda context: ())
    context = _context()

    preview = gates.evaluate_for_mode(context, "preview")
    release = gates.evaluate_for_mode(context, "release")

    assert next(result for result in preview if result.gate_id == "MG-2").passed
    assert any(
        "pending" in diagnostic.casefold()
        for diagnostic in next(
            result for result in preview if result.gate_id == "MG-2"
        ).diagnostics
    )
    assert not next(result for result in release if result.gate_id == "MG-2").passed


def test_mg2_reports_unknown_tile_caption_fact_and_mg3_still_runs() -> None:
    from src.core.magazine.models import TileConfig
    context = _fixture_context()
    issue = replace(context.issue, plan=replace(context.issue.plan, tiles=(TileConfig("itm-featured", "first-pass-time", "A {{fact:missing}} caption"),)))
    context = replace(context, issue=issue)
    result = evaluate_mg2(context)
    assert not result.passed
    assert result.diagnostics == ("itm-featured: tile caption references missing fact 'missing'.",)
    assert any("plan.tiles.0.caption: references missing fact 'missing'." in value for value in evaluate_mg3(context).diagnostics)
    with pytest.raises(ValueError, match="unknown fact 'missing'"):
        packet_digest(issue.items[0], issue.items[0].placement, tiles=issue.plan.tiles)


def test_mg1_accepts_static_line_without_url_and_checks_all_registry_names(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    issue = _issue()
    issue.edition.static_lines = (
        SimpleNamespace(
            section="featured",
            label="Share a win",
            text="Send a note.",
            url=None,
        ),
    )
    monkeypatch.setattr(
        gates,
        "iter_text_spans",
        lambda *_: iter((_span("External Person drafted this."),)),
    )
    context = replace(
        _context(issue=issue),
        registry_names=("External Person",),
    )

    result = evaluate_mg1(context)

    assert any("registry display name" in diagnostic for diagnostic in result.diagnostics)
    assert not any("static_lines" in diagnostic for diagnostic in result.diagnostics)


def test_mg1_rejects_ado_source_outside_program_binding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    item = _item(
        facts=(
            _fact(
                label=SimpleNamespace(value="measured"),
                sources=(
                    ADOWorkItemRef(
                        org="outside",
                        project="elsewhere",
                        work_item_id=17,
                        revision=2,
                    ),
                ),
            ),
        ),
    )
    issue = _issue(resolved_items=(_resolved_item(item=item),))
    monkeypatch.setattr(gates, "iter_text_spans", lambda *_: iter(()))
    result = evaluate_mg1(
        replace(
            _context(issue=issue),
            ado_binding=("acme", "engineering"),
        )
    )

    assert not result.passed
    assert any(
        "ADO source does not match the program binding"
        in diagnostic
        for diagnostic in result.diagnostics
    )


def test_synthetic_fixture_passes_all_gates() -> None:
    results = evaluate_all(_fixture_context())
    assert all(result.passed for result in results), results


def test_qg4_uses_existing_ban_list_evaluator() -> None:
    results = evaluate_all(_fixture_context(rendered_text="We unlock a repeatable workflow."))
    assert not next(result for result in results if result.gate_id == "QG-4").passed


def test_mg1_rejects_authored_registry_name_and_bad_fact(monkeypatch: pytest.MonkeyPatch) -> None:
    item = _item(
        cta=SimpleNamespace(label="Open", url="http://acme.invalid"),
        facts=(
            _fact(
                sources=(ADOWorkItemRef(org="acme", project="example", work_item_id=1),),
                label=SimpleNamespace(value="measured"),
                locator="",
            ),
        ),
    )
    monkeypatch.setattr(
        gates,
        "iter_text_spans",
        lambda *_: iter((_span("Person A approved the copy."),)),
    )

    result = evaluate_mg1(_context(issue=_issue(resolved_items=(_resolved_item(item=item),))))

    assert result.gate_id == "MG-1"
    assert not result.passed
    assert any("registry display name" in diagnostic for diagnostic in result.diagnostics)
    assert any("revision" in diagnostic for diagnostic in result.diagnostics)
    assert any("locator" in diagnostic for diagnostic in result.diagnostics)
    assert any("https" in diagnostic for diagnostic in result.diagnostics)


def test_mg1_covers_unresolved_and_source_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    item = _item(
        group="missing",
        cta=SimpleNamespace(label="", url=""),
        facts=(
            _fact(
                label=SimpleNamespace(value="measured"),
                locator="",
                sources=(SimpleNamespace(ref_type="unknown"),),
                cite_url="http://acme.invalid/note",
            ),
            _fact(
                id="fact-no-source",
                label=SimpleNamespace(value="estimated"),
                sources=(),
            ),
            _fact(
                id="fact-operator",
                label=SimpleNamespace(value="estimated"),
                sources=_fact().sources,
            ),
        ),
    )
    issue = _issue(resolved_items=(_resolved_item(item=item),))
    issue.registry_slice = {}
    monkeypatch.setattr(gates, "iter_text_spans", lambda *_: iter(()))

    result = evaluate_mg1(_context(issue=issue))

    assert not result.passed
    assert any("unresolved group" in diagnostic for diagnostic in result.diagnostics)
    assert any("owner reference" in diagnostic for diagnostic in result.diagnostics)
    assert any("unsupported source" in diagnostic for diagnostic in result.diagnostics)
    assert any("at least one source" in diagnostic for diagnostic in result.diagnostics)
    assert any("operator-only" in diagnostic for diagnostic in result.diagnostics)
    assert any("requires a label and URL" in diagnostic for diagnostic in result.diagnostics)


def test_mg2_accepts_only_latest_current_yes_attestation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gates, "packet_digest", lambda resolved, placement, **_: "a" * 64)
    current = _packet()
    stale = _packet(packet_id="packet-stale", digest="b" * 64)
    yes = _attestation(current)
    no = _attestation(current, verdict="no")

    assert evaluate_mg2(_context(packets=(stale, current), attestations=(yes,))).passed
    assert not evaluate_mg2(_context(packets=(current, stale), attestations=(yes,))).passed
    assert not evaluate_mg2(_context(packets=(current,), attestations=(yes, no))).passed
    wrong_owner = Attestation(
        packet_id=current.packet_id,
        item_id=current.item_id,
        digest=current.digest,
        attester_entity_id="person_b",
        verdict="yes",
        recorded=yes.recorded,
    )
    assert not evaluate_mg2(_context(packets=(current,), attestations=(wrong_owner,))).passed


def test_mg2_diagnoses_each_currentness_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gates, "packet_digest", lambda resolved, placement, **_: "a" * 64)
    current = _packet()
    assert not evaluate_mg2(_context()).passed
    assert not evaluate_mg2(_context(packets=(replace(current, item_revision=2),))).passed
    assert not evaluate_mg2(_context(packets=(replace(current, owner_entity_id="person_b"),))).passed
    assert not evaluate_mg2(_context(packets=(current,))).passed
    assert not evaluate_mg2(
        _context(
            packets=(current,),
            attestations=(
                replace(
                    _attestation(current),
                    packet_id="packet-stale",
                ),
            ),
        )
    ).passed


def test_mg3_rejects_placeholders_and_missing_fact(monkeypatch: pytest.MonkeyPatch) -> None:
    item = _item(headline=("missing-fact",))
    monkeypatch.setattr(gates, "iter_text_spans", lambda *_: iter((_span("Pending [TBD] copy."),)))

    result = evaluate_mg3(
        _context(
            issue=_issue(resolved_items=(_resolved_item(item=item),)),
            rendered_text="Pending TODO copy.",
        )
    )

    assert not result.passed
    assert any("[TBD]" in diagnostic for diagnostic in result.diagnostics)
    assert any("TODO" in diagnostic for diagnostic in result.diagnostics)
    assert any("missing-fact" in diagnostic for diagnostic in result.diagnostics)


def test_mg3_rejects_unresolved_placeholder_in_rendered_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(gates, "iter_text_spans", lambda *_: iter(()))

    result = evaluate_mg3(
        _context(rendered_text="<p>Latest: {{fact:build-time}}</p>")
    )

    assert not result.passed
    assert any(
        "unresolved placeholder '{{fact:build-time}}'" in diagnostic
        for diagnostic in result.diagnostics
    )


def test_update_fact_passes_source_placeholder_and_number_gates() -> None:
    context = _fixture_context()
    update = next(
        resolved for resolved in context.issue.items
        if resolved.item.id == "itm-update"
    )
    update_item = replace(
        update.item,
        summary="The loop reached {{fact:adoption-count}} workflows.",
        facts=(_fact(id="adoption-count", display="2"),),
    )
    issue = replace(
        context.issue,
        items=tuple(
            replace(update, item=update_item)
            if resolved.item.id == update.item.id
            else resolved
            for resolved in context.issue.items
        ),
    )
    fact_context = replace(context, issue=issue)

    assert evaluate_mg1(fact_context).passed
    assert evaluate_mg3(fact_context).passed
    assert evaluate_mg4(fact_context).passed


def test_update_raw_number_still_fails_mg4() -> None:
    context = _fixture_context()
    update = next(
        resolved for resolved in context.issue.items
        if resolved.item.id == "itm-update"
    )
    update_item = replace(
        update.item,
        summary="The loop was reused by 2 workflows.",
        facts=(),
    )
    issue = replace(
        context.issue,
        items=tuple(
            replace(update, item=update_item)
            if resolved.item.id == update.item.id
            else resolved
            for resolved in context.issue.items
        ),
    )

    result = evaluate_mg4(replace(context, issue=issue))

    assert not result.passed
    assert any("items.itm-update.summary" in diagnostic for diagnostic in result.diagnostics)


def test_update_missing_fact_reference_fails_mg3() -> None:
    context = _fixture_context()
    update = next(
        resolved for resolved in context.issue.items
        if resolved.item.id == "itm-update"
    )
    update_item = replace(
        update.item,
        summary="The loop reached {{fact:missing-count}} workflows.",
        facts=(),
    )
    issue = replace(
        context.issue,
        items=tuple(
            replace(update, item=update_item)
            if resolved.item.id == update.item.id
            else resolved
            for resolved in context.issue.items
        ),
    )

    result = evaluate_mg3(replace(context, issue=issue))

    assert not result.passed
    assert any("missing fact 'missing-count'" in diagnostic for diagnostic in result.diagnostics)


def test_mg4_checks_authored_spans_but_not_facts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        gates,
        "iter_text_spans",
        lambda *_: iter(
            (
                _span("fell from 3,000 to 800"),
                _span("90-130 sec", origin="fact"),
                _span("WS06, v10, Pv1, Sev0-2, PR 44, ADO 40700225, T+30 and 11:30-12:15 PT"),
                _span("Sep 2026", path="items.itm-featured.status.text"),
                _span("Jun-Jul 2026", path="items.itm-featured.status.text"),
                _span("A (measured) claim"),
            )
        ),
    )

    result = evaluate_mg4(_context())

    assert not result.passed
    assert sum("unreferenced number" in diagnostic for diagnostic in result.diagnostics) == 1
    assert sum("evidence label" in diagnostic for diagnostic in result.diagnostics) == 1


def test_mg6_rejects_unknown_placement_and_primitive(monkeypatch: pytest.MonkeyPatch) -> None:
    item = _item(kind=SimpleNamespace(value="practice"))
    unknown = _resolved_item(item=item)
    unknown.placement.section_id = "missing"
    compatible = _resolved_item(item=item)
    issue = _issue(resolved_items=(unknown, compatible))
    issue.edition.sections[0].primitive = "cards"
    issue.edition.sections[0].min_items = 2
    monkeypatch.setattr(gates, "iter_text_spans", lambda *_: iter(()))

    result = evaluate_mg6(_context(issue=issue))

    assert not result.passed
    assert any("does not exist" in diagnostic for diagnostic in result.diagnostics)
    assert any("primitive" in diagnostic for diagnostic in result.diagnostics)
    assert any("outside" in diagnostic for diagnostic in result.diagnostics)


def test_mg5_rejects_restricted_item() -> None:
    item = _item(sensitivity="restricted")
    result = evaluate_mg5(_context(issue=_issue(resolved_items=(_resolved_item(item=item),))))
    assert not result.passed
    assert "restricted" in result.diagnostics[0]


def test_mg6_rejects_layout_and_style_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    item = _item(
        headline=("fact-time", "fact-time", "fact-time"),
        kind_fields={"before": "Before"},
        workstream_ids=("ws-example", "ws-missing"),
    )
    issue = _issue(resolved_items=(_resolved_item(item=item),))
    issue.edition.sections[0].headline_max = 2
    monkeypatch.setattr(gates, "iter_text_spans", lambda *_: iter((_span("Wins \u2014 and reuse"),)))

    result = evaluate_mg6(_context(issue=issue, rendered_text="Wins \u2014 and reuse"))

    assert not result.passed
    assert any("requires" in diagnostic for diagnostic in result.diagnostics)
    assert any("headline" in diagnostic for diagnostic in result.diagnostics)
    assert any("group" in diagnostic for diagnostic in result.diagnostics)
    assert any("style literal" in diagnostic for diagnostic in result.diagnostics)
    issue.edition.sections[0].headline_max = 3
    assert any("capacity" in diagnostic for diagnostic in evaluate_mg6(_context(issue=issue)).diagnostics)


def test_mg1_rejects_unknown_about_latest_item(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    issue = _issue()
    issue.plan.about_latest = {"team-a": "itm-missing"}
    monkeypatch.setattr(gates, "iter_text_spans", lambda *_: iter(()))

    result = evaluate_mg1(_context(issue=issue))

    assert not result.passed
    assert any("about_latest" in diagnostic for diagnostic in result.diagnostics)


def test_mg6_accepts_about_only_update_placement(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    item = _item(
        id="itm-about-team-a",
        kind=SimpleNamespace(value="update"),
        workstream_ids=(),
        summary="A governed About update.",
    )
    resolved = _resolved_item(item=item)
    resolved.placement = Placement("about:team-a", 1)
    issue = _issue(resolved_items=(resolved,))
    issue.edition.sections[0].min_items = 0
    issue.plan.about_latest = {"team-a": item.id}
    monkeypatch.setattr(gates, "iter_text_spans", lambda *_: iter(()))

    result = evaluate_mg6(_context(issue=issue))

    assert result.passed


def test_mg2_requires_reply_for_about_only_item() -> None:
    program_root = FIXTURE_ROOT / "acme"
    edition = load_edition(program_root, "acme_wins")
    plan = load_plan(program_root, "acme_wins", 1)
    slots = dict(plan.slots)
    slots["adoption"] = ()
    plan = replace(
        plan,
        slots=slots,
        about_latest={"team-a": "itm-update"},
    )
    issue = resolve_issue(program_root, edition, plan)
    about_item = next(
        resolved
        for resolved in issue.items
        if resolved.item.id == "itm-update"
    )
    packet = Packet(
        packet_id="packet-about",
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        item_id=about_item.item.id,
        item_revision=about_item.item.revision,
        owner_entity_id=about_item.owner.entity_id,
        digest=packet_digest(
            about_item,
            about_item.placement,
            evidence_labels=edition.evidence_labels,
            tiles=plan.tiles,
        ),
        resolved_item=about_item,
        created_at=datetime(2026, 12, 10, tzinfo=UTC),
    )

    result = evaluate_mg2(
        _context(issue=issue, packets=(packet,), attestations=())
    )

    assert not result.passed
    assert any(
        "no owner reply" in diagnostic
        for diagnostic in result.diagnostics
    )
