"""Direct coverage for the extracted confirm claim-extractor resolution cluster.

Guards the D-25 / Phase 3 extraction from ``src/commands/confirm.py`` into
``src/commands/confirm_stages/claim_resolution.py``. These helpers decide
whether AI claim extraction runs and translate extractor failures into operator
warnings; they never persist claims (the durable write stays in confirm.py).
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.ai.claim_extractor import (
    ClaimExtractorBudgetError,
    ClaimExtractorError,
    ClaimExtractorSafetyError,
)
from src.core.claim_tracker import ClaimExtractionResult
from src.core.exceptions import ConfigError
from src.commands.confirm_stages import claim_resolution
from src.commands.confirm_stages.claim_resolution import (
    claim_extractor_mode,
    evaluate_claim_evidence_gate,
    evaluate_claim_extraction_calibration_gate,
    prepare_confirm_claim_extraction_for_v2,
    record_confirmed_claims_for_v2,
    render_claim_extractor_fallback_warning,
    resolve_confirm_claim_extraction,
)


@pytest.mark.parametrize(
    "raw_program, expected",
    [
        (None, None),
        ("not-a-dict", None),
        ({}, None),
        ({"ai": {"enabled": False}}, None),
        ({"ai": {"enabled": True}}, "calibration"),
        ({"ai": {"enabled": True, "claim_extractor": {}}}, "calibration"),
        ({"ai": {"enabled": True, "claim_extractor": {"mode": "production"}}}, "production"),
        ({"ai": {"enabled": True, "claim_extractor": {"mode": "PRODUCTION"}}}, "production"),
        ({"ai": {"enabled": True, "claim_extractor": {"mode": "bogus"}}}, "calibration"),
        ({"ai": {"enabled": True, "claim_extractor": {"mode": None}}}, "calibration"),
    ],
)
def test_claim_extractor_mode(raw_program, expected) -> None:
    assert claim_extractor_mode(raw_program) == expected


@pytest.mark.parametrize(
    "message, fragment",
    [
        ("HTTP 429 too many requests", "rate limit"),
        ("rate limit exceeded", "rate limit"),
        ("operation timed out", "timed out"),
        ("request timeout", "timed out"),
        ("invalid json payload", "invalid structured output"),
        ("non-object payload received", "invalid structured output"),
        ("some other failure", "fell back to regex extractor: some other failure"),
    ],
)
def test_render_claim_extractor_fallback_warning(message, fragment) -> None:
    assert fragment in render_claim_extractor_fallback_warning(ClaimExtractorError(message))


def _resolved(raw_program: dict):
    return SimpleNamespace(raw_program=raw_program, program=SimpleNamespace(id="acme"))


def _call(resolved, *, legacy=False):
    return resolve_confirm_claim_extraction(
        resolved=resolved,
        edition_name="acme_weekly",
        issue_number=5,
        confirmed_at=datetime(2026, 6, 5, 12, 0, 0),
        narratives={},
        items=(),
        valid_workstream_ids=(),
        legacy_regex_extractor=legacy,
    )


def test_resolve_legacy_regex_short_circuits() -> None:
    assert _call(_resolved({"ai": {"enabled": True}}), legacy=True) == (None, "regex", ())


def test_resolve_ai_disabled_falls_back_to_regex() -> None:
    assert _call(_resolved({"ai": {"enabled": False}})) == (None, "regex", ())


def test_resolve_success_path(monkeypatch) -> None:
    sentinel = object()

    class _FakeExtractor:
        @staticmethod
        def from_program(program):
            return SimpleNamespace(extract_claims=lambda **_kwargs: sentinel)

    monkeypatch.setattr(claim_resolution, "ClaimExtractor", _FakeExtractor)
    result, mode, warnings = _call(_resolved({"ai": {"enabled": True, "claim_extractor": {"mode": "production"}}}))
    assert result is sentinel and mode == "production" and warnings == ()


def test_resolve_extractor_error_falls_back_with_warning(monkeypatch) -> None:
    def _raise(**_kwargs):
        raise ClaimExtractorError("HTTP 429 rate limit")

    class _FakeExtractor:
        @staticmethod
        def from_program(program):
            return SimpleNamespace(extract_claims=_raise)

    monkeypatch.setattr(claim_resolution, "ClaimExtractor", _FakeExtractor)
    result, mode, warnings = _call(_resolved({"ai": {"enabled": True}}))
    assert result is None and mode == "regex"
    assert len(warnings) == 1 and "rate limit" in warnings[0]


@pytest.mark.parametrize(
    "error, fragment",
    [
        (ClaimExtractorBudgetError("budget exceeded"), "budget exceeded"),
        (ClaimExtractorSafetyError("pii detected"), "safety pipeline"),
    ],
)
def test_resolve_budget_and_safety_errors_raise_runtime(monkeypatch, error, fragment) -> None:
    def _raise(**_kwargs):
        raise error

    class _FakeExtractor:
        @staticmethod
        def from_program(program):
            return SimpleNamespace(extract_claims=_raise)

    monkeypatch.setattr(claim_resolution, "ClaimExtractor", _FakeExtractor)
    with pytest.raises(RuntimeError) as excinfo:
        _call(_resolved({"ai": {"enabled": True}}))
    assert fragment in str(excinfo.value)


def _calibration_record(*, mode="calibration", ai_only=0, regex_only=0):
    return SimpleNamespace(mode=mode, ai_only_count=ai_only, regex_only_count=regex_only)


def test_evaluate_calibration_gate_none_and_non_calibration() -> None:
    assert evaluate_claim_extraction_calibration_gate(None).results == ()
    assert evaluate_claim_extraction_calibration_gate(_calibration_record(mode="production")).results == ()


def test_evaluate_calibration_gate_within_tolerance_passes() -> None:
    report = evaluate_claim_extraction_calibration_gate(_calibration_record(ai_only=1, regex_only=1))
    assert len(report.results) == 1
    gate = report.results[0]
    assert gate.gate_id == "QG-CE1" and gate.passed is True and gate.forceable is True


def test_evaluate_calibration_gate_ai_heavy_divergence_fails() -> None:
    report = evaluate_claim_extraction_calibration_gate(_calibration_record(ai_only=3, regex_only=1))
    gate = report.results[0]
    assert gate.passed is False
    assert "AI extraction found more" in gate.message


def test_evaluate_calibration_gate_regex_heavy_divergence_fails() -> None:
    report = evaluate_claim_extraction_calibration_gate(_calibration_record(ai_only=1, regex_only=4))
    gate = report.results[0]
    assert gate.passed is False
    assert "Regex extraction found more" in gate.message


@pytest.mark.parametrize(
    ("entity_refs", "expected_message"),
    [
        ((), "1 unsupported claim(s), 0 dangling/unapproved evidence reference(s)"),
        (("WI:999",), "1 unsupported claim(s), 1 dangling/unapproved evidence reference(s)"),
        (("WI:1001", "WI:999"), "0 unsupported claim(s), 1 dangling/unapproved evidence reference(s)"),
        (("DEP:database",), "1 unsupported claim(s), 1 dangling/unapproved evidence reference(s)"),
    ],
)
def test_evaluate_claim_evidence_gate_blocks_missing_or_unapproved_refs(
    entity_refs: tuple[str, ...],
    expected_message: str,
) -> None:
    extraction_result = ClaimExtractionResult(
        claims=(
            SimpleNamespace(
                id="claim-1",
                text="Ship the change.",
                entity_refs=entity_refs,
            ),
        ),
        decision_asks=(),
    )

    report = evaluate_claim_evidence_gate(
        extraction_result,
        items=(SimpleNamespace(id=1001),),
    )

    assert len(report.results) == 1
    gate = report.results[0]
    assert gate.gate_id == "RELO-QG-05"
    assert gate.passed is False
    assert gate.exit_code == 3
    assert gate.forceable is False
    assert expected_message in gate.message


def test_evaluate_claim_evidence_gate_accepts_attributable_claims() -> None:
    extraction_result = ClaimExtractionResult(
        claims=(
            SimpleNamespace(
                id="claim-1",
                text="Ship the change.",
                entity_refs=("WI:1001",),
            ),
        ),
        decision_asks=(),
    )

    report = evaluate_claim_evidence_gate(
        extraction_result,
        items=(SimpleNamespace(id=1001),),
    )

    assert report.qg_results == {"RELO-QG-05": True}
    assert report.results[0].exit_code == 3
    assert report.results[0].forceable is False


def test_evaluate_claim_evidence_gate_uses_shared_grounding_and_excludes_decision_asks() -> None:
    extraction_result = ClaimExtractionResult(
        claims=(
            SimpleNamespace(
                id="claim-1",
                text="Ship the change.",
                evidence_refs=("WI:1001",),
                entity_refs=("WI:999",),
            ),
        ),
        decision_asks=(
            SimpleNamespace(
                id="ask-1",
                text="Choose the option.",
                evidence_refs=(),
                entity_refs=("WI:999",),
            ),
        ),
    )

    report = evaluate_claim_evidence_gate(
        extraction_result,
        items=(SimpleNamespace(id=1001),),
    )

    assert report.qg_results == {"RELO-QG-05": True}


def test_prepare_claim_extraction_unresolved_edition_returns_empty(tmp_path: Path) -> None:
    reports_root = tmp_path / "repo" / "reports"
    reports_root.mkdir(parents=True)
    result = prepare_confirm_claim_extraction_for_v2(
        edition_name="nonexistent_edition",
        issue_number=1,
        confirmed_at=datetime(2026, 6, 5, 12, 0, 0),
        reports_root=reports_root,
        items=(),
    )
    assert result == (None, "", (), None)


def test_prepare_claim_extraction_builds_calibration_record(monkeypatch, tmp_path: Path) -> None:
    reports_root = tmp_path / "repo" / "reports"
    reports_root.mkdir(parents=True)
    resolved = SimpleNamespace(program=SimpleNamespace(id="acme"), workstreams=())
    monkeypatch.setattr(
        claim_resolution,
        "resolve_edition",
        lambda edition_name, editions_root, programs_root: resolved,
    )
    monkeypatch.setattr(claim_resolution, "load_narratives", lambda *a, **k: {})
    extraction_sentinel = ClaimExtractionResult(claims=(), decision_asks=(), warnings=())
    monkeypatch.setattr(
        claim_resolution,
        "resolve_confirm_claim_extraction",
        lambda **_kwargs: (extraction_sentinel, "calibration", ("warn",)),
    )
    built = {}

    def _build(**kwargs):
        built.update(kwargs)
        return "calibration-record"

    monkeypatch.setattr(claim_resolution, "build_claim_extraction_calibration_record", _build)
    result, mode, warnings, record = prepare_confirm_claim_extraction_for_v2(
        edition_name="acme_weekly",
        issue_number=2,
        confirmed_at=datetime(2026, 6, 5, 12, 0, 0),
        reports_root=reports_root,
        items=(),
    )
    assert result is extraction_sentinel and mode == "calibration" and warnings == ("warn",)
    assert record == "calibration-record"
    assert built["ai_extracted"] is extraction_sentinel and built["program_id"] == "acme"


def test_prepare_claim_extraction_passes_structured_runner_flag(monkeypatch, tmp_path: Path) -> None:
    reports_root = tmp_path / "repo" / "reports"
    reports_root.mkdir(parents=True)
    resolved = SimpleNamespace(program=SimpleNamespace(id="acme"), workstreams=())
    captured: dict[str, object] = {}
    monkeypatch.setattr(
        claim_resolution,
        "resolve_edition",
        lambda edition_name, editions_root, programs_root: resolved,
    )
    monkeypatch.setattr(claim_resolution, "load_narratives", lambda *a, **k: {})
    monkeypatch.setattr(
        claim_resolution,
        "resolve_confirm_claim_extraction",
        lambda **kwargs: captured.update(kwargs) or (None, "regex", ()),
    )

    prepare_confirm_claim_extraction_for_v2(
        edition_name="acme_weekly",
        issue_number=2,
        confirmed_at=datetime(2026, 6, 5, 12, 0, 0),
        reports_root=reports_root,
        items=(),
        use_structured_runner=True,
    )

    assert captured["use_structured_runner"] is True


def test_prepare_claim_extraction_regex_mode_prepares_result_without_calibration(monkeypatch, tmp_path: Path) -> None:
    reports_root = tmp_path / "repo" / "reports"
    reports_root.mkdir(parents=True)
    resolved = SimpleNamespace(program=SimpleNamespace(id="acme"), workstreams=())
    monkeypatch.setattr(
        claim_resolution,
        "resolve_edition",
        lambda edition_name, editions_root, programs_root: resolved,
    )
    monkeypatch.setattr(claim_resolution, "load_narratives", lambda *a, **k: {})
    monkeypatch.setattr(
        claim_resolution,
        "resolve_confirm_claim_extraction",
        lambda **_kwargs: (None, "regex", ()),
    )
    result, mode, warnings, record = prepare_confirm_claim_extraction_for_v2(
        edition_name="acme_weekly",
        issue_number=2,
        confirmed_at=datetime(2026, 6, 5, 12, 0, 0),
        reports_root=reports_root,
        items=(),
    )
    assert result == ClaimExtractionResult(claims=(), decision_asks=(), warnings=())
    assert mode == "regex" and record is None


def test_prepare_claim_extraction_uses_explicit_programs_root(monkeypatch, tmp_path: Path) -> None:
    reports_root = tmp_path / "legacy" / "reports"
    selected_root = tmp_path / "selected" / "programs"
    selected_edition = selected_root / "acme" / "editions" / "acme_weekly.yaml"
    selected_edition.parent.mkdir(parents=True)
    selected_edition.write_text("program_id: acme\n", encoding="utf-8")
    resolved = SimpleNamespace(program=SimpleNamespace(id="acme"), workstreams=())
    resolution_calls = []
    narrative_calls = []
    extraction_calls = []

    def resolve(edition_name, *, editions_root, programs_root):
        resolution_calls.append((edition_name, editions_root, programs_root))
        return resolved

    monkeypatch.setattr(claim_resolution, "resolve_edition", resolve)
    monkeypatch.setattr(
        claim_resolution, "load_narratives",
        lambda *args, **kwargs: narrative_calls.append((args, kwargs)) or {},
    )
    monkeypatch.setattr(
        claim_resolution, "resolve_confirm_claim_extraction",
        lambda **kwargs: extraction_calls.append(kwargs) or (None, "regex", ()),
    )

    result = prepare_confirm_claim_extraction_for_v2(
        edition_name="acme_weekly",
        issue_number=2,
        confirmed_at=datetime(2026, 6, 5, 12, 0, 0),
        reports_root=reports_root,
        items=(),
        programs_root=selected_root,
    )

    assert result == (
        ClaimExtractionResult(claims=(), decision_asks=(), warnings=()),
        "regex",
        (),
        None,
    )
    assert resolution_calls == [("acme_weekly", selected_root.parent / "editions", selected_root)]
    assert narrative_calls[0][1]["programs_root"] == selected_root
    assert extraction_calls[0]["programs_root"] == selected_root


def test_record_confirmed_claims_for_v2_returns_empty_when_edition_is_missing(tmp_path: Path) -> None:
    reports_root = tmp_path / "repo" / "reports"
    reports_root.mkdir(parents=True)
    assert (
        record_confirmed_claims_for_v2(
            edition_name="missing_edition",
            issue_number=1,
            confirmed_at=datetime(2026, 6, 5, 12, 0, 0),
            reports_root=reports_root,
            items=(),
        )
        == ()
    )


def test_record_confirmed_claims_for_v2_keeps_legacy_file_not_found_fallback(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    reports_root = tmp_path / "repo" / "reports"

    def fail_resolution(*args, **kwargs):
        raise FileNotFoundError("legacy edition is missing")

    monkeypatch.setattr(claim_resolution, "resolve_edition", fail_resolution)

    assert record_confirmed_claims_for_v2(
        edition_name="missing_edition",
        issue_number=1,
        confirmed_at=datetime(2026, 6, 5, 12, 0, 0),
        reports_root=reports_root,
        items=(),
    ) == ()


def test_record_confirmed_claims_for_v2_skips_resolution_when_result_is_precomputed(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    reports_root = tmp_path / "repo" / "reports"
    reports_root.mkdir(parents=True)
    resolved = SimpleNamespace(
        program=SimpleNamespace(id="acme"),
        workstreams=(SimpleNamespace(id="ws-a", area_paths=("Area\\A",)),),
    )
    extraction_sentinel = ClaimExtractionResult(claims=(), decision_asks=(), warnings=())
    persist_calls: list[dict[str, object]] = []
    resolution_called = False

    monkeypatch.setattr(
        claim_resolution,
        "resolve_edition",
        lambda edition_name, editions_root, programs_root: resolved,
    )
    monkeypatch.setattr(claim_resolution, "load_claim_narratives", lambda *args, **kwargs: {"exec_summary": "ok"})

    def _unexpected_resolution(**_kwargs):
        nonlocal resolution_called
        resolution_called = True
        raise AssertionError("claim extraction should not be re-resolved")

    monkeypatch.setattr(claim_resolution, "resolve_confirm_claim_extraction", _unexpected_resolution)

    def _record(**kwargs):
        persist_calls.append(kwargs)
        return SimpleNamespace(
            warnings=("persisted warning",),
            written_claims=("claim-1",),
            written_decision_asks=(),
        )

    monkeypatch.setattr(claim_resolution, "record_confirmed_claims", _record)

    warnings = record_confirmed_claims_for_v2(
        edition_name="acme_weekly",
        issue_number=2,
        confirmed_at=datetime(2026, 6, 5, 12, 0, 0),
        reports_root=reports_root,
        items=(),
        extraction_result=extraction_sentinel,
        extraction_mode="production",
        resolve_extraction_if_missing=False,
    )

    assert resolution_called is False
    assert persist_calls and persist_calls[0]["extraction_result"] is extraction_sentinel
    assert persist_calls[0]["extraction_mode"] == "production"
    assert warnings == (
        "persisted warning",
        "Claim tracker recorded 1 claim(s) and 0 decision ask(s).",
    )


@pytest.mark.parametrize("hidden_name", ["ws_hidden-section.md", "ws_hidden_section.md", "chapter_hidden-section.md"])
def test_hidden_claims_are_reextracted_for_persistence_but_gate_keeps_original(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, hidden_name: str,
) -> None:
    reports_root = tmp_path / "reports"
    resolved = SimpleNamespace(
        program=SimpleNamespace(id="acme"), raw_program={},
        workstreams=(SimpleNamespace(id="visible", area_paths=()),),
    )
    monkeypatch.setattr(claim_resolution, "resolve_edition", lambda *args, **kwargs: resolved)
    narratives = {
        hidden_name: "WI:999 Hidden commitment expected by June 15.",
        "ws_visible.md": "WI:1001 Visible commitment expected by June 16.",
        "exec_summary.md": "Need LT decision on the visible timeline.",
    }
    monkeypatch.setattr(claim_resolution, "load_narratives", lambda *args, **kwargs: dict(narratives))
    monkeypatch.setattr(claim_resolution, "load_claim_narratives", lambda *args, **kwargs: dict(narratives))
    monkeypatch.setattr(claim_resolution, "ClaimExtractor", SimpleNamespace(from_program=lambda program: SimpleNamespace(
        extract_claims=lambda **kwargs: claim_resolution.extract_claims_from_confirmed_narratives(
            program_id="acme", edition_id="acme_weekly", issue_number=2, claim_date=datetime(2026, 6, 5).date(),
            narratives=kwargs["narratives"],
        ),
    )))
    monkeypatch.setattr(claim_resolution, "claim_extractor_mode", lambda raw: "production")
    from src.core.claim_tracker import load_claim_entries, load_decision_asks
    from src.core.models import RiskLevel, WorkItem

    item = WorkItem(id=1001, title="Visible", type="Task", state="Active", area_path="Area\\A",
                    assigned_to=None, assigned_to_email=None, iteration_path="Area\\A", target_date=None,
                    risk_level=RiskLevel.LOW, tags=[], custom_fields={})
    calls = []
    real_extract = claim_resolution.extract_claims_from_confirmed_narratives

    def extract(**kwargs):
        calls.append(kwargs["narratives"])
        return real_extract(**kwargs)

    monkeypatch.setattr(claim_resolution, "extract_claims_from_confirmed_narratives", extract)
    original, _, _, _ = prepare_confirm_claim_extraction_for_v2(
        edition_name="acme_weekly", issue_number=2, confirmed_at=datetime(2026, 6, 5),
        reports_root=reports_root, items=(item,),
    )
    assert original is not None and len(original.claims) == 2
    assert not evaluate_claim_evidence_gate(original, items=(item,)).passed
    assert evaluate_claim_evidence_gate(
        claim_resolution.ClaimExtractionResult(claims=original.claims[1:], decision_asks=original.decision_asks),
        items=(item,),
    ).passed
    warnings = record_confirmed_claims_for_v2(
        edition_name="acme_weekly", issue_number=2, confirmed_at=datetime(2026, 6, 5),
        reports_root=reports_root, items=(item,), extraction_result=original, extraction_mode="production",
        resolve_extraction_if_missing=False, removed_sections=("hidden_section",),
    )
    assert calls[-1] == {key: value for key, value in narratives.items() if key != hidden_name}
    assert [claim.text for claim in load_claim_entries("acme", tmp_path / "programs")] == [
        "WI:1001 Visible commitment expected by June 16",
    ]
    assert [ask.text for ask in load_decision_asks("acme", tmp_path / "programs")] == [
        "Need LT decision on the visible timeline",
    ]
    assert any("1 claim(s) and 1 decision ask(s)" in warning for warning in warnings)


def test_hidden_paraphrase_and_ask_are_not_persisted_from_precomputed_result(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    from src.core.claim_tracker import load_claim_entries, load_decision_asks

    reports_root = tmp_path / "reports"
    resolved = SimpleNamespace(program=SimpleNamespace(id="acme"), raw_program={}, workstreams=())
    monkeypatch.setattr(claim_resolution, "resolve_edition", lambda *args, **kwargs: resolved)
    monkeypatch.setattr(claim_resolution, "load_claim_narratives", lambda *args, **kwargs: {
        "ws_hidden-section.md": "Hidden text", "ws_visible.md": "Visible text",
    })
    original = claim_resolution.ClaimExtractionResult(
        claims=(SimpleNamespace(text="Hidden paraphrase"),), decision_asks=(SimpleNamespace(text="Hidden ask"),),
    )
    seen = []

    def resolve(**kwargs):
        seen.append(kwargs["narratives"])
        return claim_resolution.ClaimExtractionResult(claims=(), decision_asks=()), "production", ("reran",)

    monkeypatch.setattr(claim_resolution, "resolve_confirm_claim_extraction", resolve)
    warnings = record_confirmed_claims_for_v2(
        edition_name="acme_weekly", issue_number=2, confirmed_at=datetime(2026, 6, 5),
        reports_root=reports_root, items=(), extraction_result=original, extraction_mode="production",
        resolve_extraction_if_missing=False, removed_sections=("hidden_section",),
    )
    assert seen == [{"ws_visible.md": "Visible text"}]
    assert "reran" in warnings
    assert not load_claim_entries("acme", tmp_path / "programs")
    assert not load_decision_asks("acme", tmp_path / "programs")


def test_removed_section_without_narrative_preserves_precomputed_result(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    resolved = SimpleNamespace(program=SimpleNamespace(id="acme"), workstreams=())
    monkeypatch.setattr(claim_resolution, "resolve_edition", lambda *args, **kwargs: resolved)
    monkeypatch.setattr(claim_resolution, "load_claim_narratives", lambda *args, **kwargs: {"ws_visible.md": "Visible"})
    monkeypatch.setattr(claim_resolution, "resolve_confirm_claim_extraction", lambda **kwargs: pytest.fail("must not rerun"))
    recorded = []
    monkeypatch.setattr(claim_resolution, "record_confirmed_claims", lambda **kwargs: recorded.append(kwargs) or SimpleNamespace(
        warnings=(), written_claims=(), written_decision_asks=(),
    ))
    original = claim_resolution.ClaimExtractionResult(claims=(), decision_asks=())
    record_confirmed_claims_for_v2(
        edition_name="acme_weekly", issue_number=2, confirmed_at=datetime(2026, 6, 5),
        reports_root=tmp_path / "reports", items=(), extraction_result=original, extraction_mode="production",
        resolve_extraction_if_missing=False, removed_sections=("hidden-section",),
    )
    assert recorded[0]["extraction_result"] is original


def test_claim_retry_uses_archived_narratives_not_live_edits_or_deletes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    from src.core.claim_tracker import load_claim_entries

    reports_root = tmp_path / "reports"
    archive_root = tmp_path / "archive"
    live = reports_root / "acme_weekly" / "narratives" / "issue_002"
    archived = archive_root / "acme_weekly" / "narratives" / "issue_002"
    live.mkdir(parents=True)
    archived.mkdir(parents=True)
    (live / "ws_hidden.md").write_text("WI:999 Live hidden commitment expected by June 15.")
    (archived / "ws_hidden.md").write_text("WI:999 Archived hidden commitment expected by June 15.")
    (archived / "ws_visible.md").write_text("WI:1001 Archived visible commitment expected by June 16.")
    (live / "ws_visible.md").write_text("WI:1001 Live visible commitment expected by June 17.")
    resolved = SimpleNamespace(program=SimpleNamespace(id="acme"), raw_program={}, workstreams=())
    monkeypatch.setattr(claim_resolution, "resolve_edition", lambda *args, **kwargs: resolved)
    initial = claim_resolution.ClaimExtractionResult(claims=(), decision_asks=())
    seen = []

    def resolve(**kwargs):
        seen.append(kwargs["narratives"])
        return claim_resolution.extract_claims_from_confirmed_narratives(
            program_id="acme", edition_id="acme_weekly", issue_number=2, claim_date=datetime(2026, 6, 5).date(),
            narratives=kwargs["narratives"],
        ), "regex", ()

    monkeypatch.setattr(claim_resolution, "resolve_confirm_claim_extraction", resolve)
    kwargs = dict(edition_name="acme_weekly", issue_number=2, confirmed_at=datetime(2026, 6, 5),
                  reports_root=reports_root, archive_root=archive_root, items=(),
                  extraction_result=initial, extraction_mode="regex", resolve_extraction_if_missing=False,
                  removed_sections=("hidden",))
    record_confirmed_claims_for_v2(**kwargs)
    (live / "ws_hidden.md").unlink()
    (live / "ws_visible.md").write_text("WI:1001 Changed live commitment expected by June 18.")
    record_confirmed_claims_for_v2(**kwargs)
    assert seen == [{"ws_visible.md": "WI:1001 Archived visible commitment expected by June 16."}] * 2
    assert [claim.text for claim in load_claim_entries("acme", tmp_path / "programs")] == [
        "WI:1001 Archived visible commitment expected by June 16",
    ]


def test_qualified_hidden_ids_keep_other_sections_distinct(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    reports_root = tmp_path / "reports"
    archive = tmp_path / "archive" / "acme_weekly" / "narratives" / "issue_002"
    archive.mkdir(parents=True)
    for name in ("ws_foo.md", "chapter_foo.md", "ws_bar.md"):
        (archive / name).write_text(name, encoding="utf-8")
    resolved = SimpleNamespace(program=SimpleNamespace(id="acme"), raw_program={}, workstreams=())
    monkeypatch.setattr(claim_resolution, "resolve_edition", lambda *args, **kwargs: resolved)
    seen = []
    monkeypatch.setattr(claim_resolution, "resolve_confirm_claim_extraction", lambda **kwargs: (
        seen.append(kwargs["narratives"]) or claim_resolution.ClaimExtractionResult(claims=(), decision_asks=()), "regex", (),
    ))
    original = claim_resolution.ClaimExtractionResult(claims=(), decision_asks=())
    record_confirmed_claims_for_v2(
        edition_name="acme_weekly", issue_number=2, confirmed_at=datetime(2026, 6, 5),
        reports_root=reports_root, archive_root=tmp_path / "archive", items=(),
        extraction_result=original, resolve_extraction_if_missing=False, removed_sections=("workstream:foo",),
    )
    assert seen == [{"chapter_foo.md": "chapter_foo.md", "ws_bar.md": "ws_bar.md"}]


def test_claim_rerun_keeps_structured_runner_choice(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    archive = tmp_path / "archive" / "acme_weekly" / "narratives" / "issue_002"
    archive.mkdir(parents=True)
    (archive / "ws_hidden.md").write_text("Hidden")
    resolved = SimpleNamespace(program=SimpleNamespace(id="acme"), raw_program={}, workstreams=())
    monkeypatch.setattr(claim_resolution, "resolve_edition", lambda *args, **kwargs: resolved)
    seen = []
    monkeypatch.setattr(claim_resolution, "resolve_confirm_claim_extraction", lambda **kwargs: (
        seen.append(kwargs["use_structured_runner"]) or claim_resolution.ClaimExtractionResult(claims=(), decision_asks=()), "regex", (),
    ))
    record_confirmed_claims_for_v2(
        edition_name="acme_weekly", issue_number=2, confirmed_at=datetime(2026, 6, 5),
        reports_root=tmp_path / "reports", archive_root=tmp_path / "archive", items=(),
        extraction_result=claim_resolution.ClaimExtractionResult(claims=(), decision_asks=()),
        resolve_extraction_if_missing=False, removed_sections=("hidden",), use_structured_runner=True,
    )
    assert seen == [True]


def test_record_confirmed_claims_for_v2_does_not_reextract_without_precomputed_gate_decision(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    reports_root = tmp_path / "repo" / "reports"
    reports_root.mkdir(parents=True)
    resolved = SimpleNamespace(program=SimpleNamespace(id="acme"), workstreams=())
    monkeypatch.setattr(
        claim_resolution,
        "resolve_edition",
        lambda *args, **kwargs: resolved,
    )
    monkeypatch.setattr(claim_resolution, "load_claim_narratives", lambda *args, **kwargs: {})
    monkeypatch.setattr(
        claim_resolution,
        "resolve_confirm_claim_extraction",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("must not re-extract")),
    )
    monkeypatch.setattr(
        claim_resolution,
        "record_confirmed_claims",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("must not persist")),
    )

    warnings = record_confirmed_claims_for_v2(
        edition_name="acme_weekly",
        issue_number=2,
        confirmed_at=datetime(2026, 6, 5, 12, 0, 0),
        reports_root=reports_root,
        items=(),
        extraction_result=None,
        resolve_extraction_if_missing=False,
    )

    assert warnings == ()


def test_record_confirmed_claims_for_v2_uses_explicit_programs_root(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    reports_root = tmp_path / "legacy" / "reports"
    selected_root = tmp_path / "selected" / "programs"
    selected_edition = selected_root / "acme" / "editions" / "acme_weekly.yaml"
    selected_edition.parent.mkdir(parents=True)
    selected_edition.write_text("program_id: acme\n", encoding="utf-8")
    resolved = SimpleNamespace(
        program=SimpleNamespace(id="acme"),
        workstreams=(SimpleNamespace(id="ws-a", area_paths=("Area\\A",)),),
    )
    resolution_calls = []
    narrative_calls = []
    record_calls = []

    def resolve(edition_name, *, editions_root, programs_root):
        resolution_calls.append((edition_name, editions_root, programs_root))
        return resolved

    monkeypatch.setattr(claim_resolution, "resolve_edition", resolve)
    monkeypatch.setattr(
        claim_resolution, "load_claim_narratives",
        lambda *args, **kwargs: narrative_calls.append((args, kwargs)) or {"exec_summary": "selected"},
    )
    monkeypatch.setattr(
        claim_resolution, "record_confirmed_claims",
        lambda **kwargs: record_calls.append(kwargs) or SimpleNamespace(
            warnings=(), written_claims=(), written_decision_asks=(),
        ),
    )

    warnings = record_confirmed_claims_for_v2(
        edition_name="acme_weekly",
        issue_number=2,
        confirmed_at=datetime(2026, 6, 5, 12, 0, 0),
        reports_root=reports_root,
        items=(),
        extraction_result=ClaimExtractionResult(claims=(), decision_asks=(), warnings=()),
        resolve_extraction_if_missing=False,
        programs_root=selected_root,
    )

    assert warnings == ()
    assert resolution_calls == [("acme_weekly", selected_root.parent / "editions", selected_root)]
    assert narrative_calls[0][1]["programs_root"] == selected_root
    assert record_calls[0]["programs_root"] == selected_root


def test_record_confirmed_claims_for_v2_does_not_swallow_missing_explicit_program_config(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    reports_root = tmp_path / "legacy" / "reports"
    selected_root = tmp_path / "selected" / "programs"
    selected_edition = selected_root / "acme" / "editions" / "acme_weekly.yaml"
    selected_edition.parent.mkdir(parents=True)
    selected_edition.write_text("program_id: acme\n", encoding="utf-8")
    resolution_calls = []
    provider_calls = []

    def fail_resolution(*args, **kwargs):
        resolution_calls.append((args, kwargs))
        raise FileNotFoundError("selected program configuration is missing")

    monkeypatch.setattr(claim_resolution, "resolve_edition", fail_resolution)
    monkeypatch.setattr(
        claim_resolution,
        "load_claim_narratives",
        lambda *args, **kwargs: provider_calls.append(("narratives", args, kwargs)) or {},
    )
    monkeypatch.setattr(
        claim_resolution,
        "record_confirmed_claims",
        lambda **kwargs: provider_calls.append(("record", kwargs)),
    )

    with pytest.raises(FileNotFoundError, match="selected program configuration is missing"):
        record_confirmed_claims_for_v2(
            edition_name="acme_weekly",
            issue_number=2,
            confirmed_at=datetime(2026, 6, 5, 12, 0, 0),
            reports_root=reports_root,
            items=(),
            extraction_result=ClaimExtractionResult(claims=(), decision_asks=(), warnings=()),
            resolve_extraction_if_missing=False,
            programs_root=selected_root,
        )

    assert len(resolution_calls) == 1
    assert provider_calls == []


@pytest.mark.parametrize("helper", ["prepare", "record"])
@pytest.mark.parametrize("root_case", ["missing", "relative", "legacy_decoy"])
def test_explicit_claim_root_rejects_invalid_selection_before_resolution_or_io(
    helper: str,
    root_case: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    reports_root = tmp_path / "legacy" / "reports"
    reports_root.mkdir(parents=True)
    if root_case == "missing":
        selected_root = tmp_path / "selected" / "missing-programs"
    elif root_case == "relative":
        selected_root = Path("selected-relative-programs")
    else:
        selected_root = tmp_path / "selected" / "programs"
        selected_root.mkdir(parents=True)
        decoy_editions = selected_root.parent / "editions"
        decoy_editions.mkdir()
        (decoy_editions / "acme_weekly.yaml").write_text("program_id: acme\n", encoding="utf-8")

    resolved = SimpleNamespace(
        program=SimpleNamespace(id="acme"),
        workstreams=(),
    )
    resolution_calls = []
    provider_calls = []
    monkeypatch.setattr(
        claim_resolution,
        "resolve_edition",
        lambda *args, **kwargs: resolution_calls.append((args, kwargs)) or resolved,
    )
    monkeypatch.setattr(
        claim_resolution,
        "load_narratives",
        lambda *args, **kwargs: provider_calls.append(("narratives", args, kwargs)) or {},
    )
    monkeypatch.setattr(
        claim_resolution,
        "load_claim_narratives",
        lambda *args, **kwargs: provider_calls.append(("narratives", args, kwargs)) or {},
    )
    monkeypatch.setattr(
        claim_resolution,
        "resolve_confirm_claim_extraction",
        lambda **kwargs: provider_calls.append(("extract", kwargs)) or (None, "regex", ()),
    )
    monkeypatch.setattr(
        claim_resolution,
        "record_confirmed_claims",
        lambda **kwargs: provider_calls.append(("record", kwargs))
        or SimpleNamespace(warnings=(), written_claims=(), written_decision_asks=()),
    )

    with pytest.raises(ConfigError):
        if helper == "prepare":
            prepare_confirm_claim_extraction_for_v2(
                edition_name="acme_weekly",
                issue_number=2,
                confirmed_at=datetime(2026, 6, 5, 12, 0, 0),
                reports_root=reports_root,
                items=(),
                programs_root=selected_root,
            )
        else:
            record_confirmed_claims_for_v2(
                edition_name="acme_weekly",
                issue_number=2,
                confirmed_at=datetime(2026, 6, 5, 12, 0, 0),
                reports_root=reports_root,
                items=(),
                extraction_result=ClaimExtractionResult(claims=(), decision_asks=(), warnings=()),
                resolve_extraction_if_missing=False,
                programs_root=selected_root,
            )

    assert resolution_calls == []
    assert provider_calls == []


def test_record_confirmed_claims_for_v2_resolves_missing_extraction_and_merges_warnings(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    reports_root = tmp_path / "repo" / "reports"
    reports_root.mkdir(parents=True)
    resolved = SimpleNamespace(
        program=SimpleNamespace(id="acme"),
        workstreams=(SimpleNamespace(id="ws-a", area_paths=("Area\\A",)),),
    )
    extraction_sentinel = object()

    monkeypatch.setattr(
        claim_resolution,
        "resolve_edition",
        lambda edition_name, editions_root, programs_root: resolved,
    )
    monkeypatch.setattr(claim_resolution, "load_claim_narratives", lambda *args, **kwargs: {"exec_summary": "ok"})
    monkeypatch.setattr(
        claim_resolution,
        "resolve_confirm_claim_extraction",
        lambda **kwargs: (extraction_sentinel, "calibration", ("extractor warning",)),
    )
    monkeypatch.setattr(
        claim_resolution,
        "record_confirmed_claims",
        lambda **kwargs: SimpleNamespace(
            warnings=("persisted warning",),
            written_claims=(),
            written_decision_asks=("ask-1",),
        ),
    )

    warnings = record_confirmed_claims_for_v2(
        edition_name="acme_weekly",
        issue_number=2,
        confirmed_at=datetime(2026, 6, 5, 12, 0, 0),
        reports_root=reports_root,
        items=(),
    )

    assert warnings == (
        "extractor warning",
        "persisted warning",
        "Claim tracker recorded 0 claim(s) and 1 decision ask(s).",
    )
