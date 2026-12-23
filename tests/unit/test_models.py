from __future__ import annotations

import dataclasses
from datetime import date, datetime, timezone
from typing import Any, get_type_hints

import pytest

from src.core.models import ArchiveEntry, ArchiveIndex, AttributionTier, Comment, Confidence, ConfirmedDimension
from src.core.models import DRISummary, DeltaKind, DeltaSet, DimensionRisk, EditionType, Enrichment
from src.core.models import EvidencePacket, FreshnessItem, FreshnessReport, ItemDelta, LearningEntry
from src.core.models import NotificationRecord, NotifyPreview, PersonProfile, ProgramContext, ReportData
from src.core.models import ReviewSection, ReviewState, ReviewStatus, Revision, RiskLevel, RunManifest
from src.core.models import ScorecardDelta, ScorecardEvidencePacket, Snapshot, SnapshotItem, WorkItem
from src.core.models import Workstream
import src.core.models_v2 as models_v2
from src.core.models_v2 import HygieneCoverageAlert, KustoQuery, Signal, SignalUsageMarker
from src.core.program_context import MaturityLevel
from src.core.view_models import Citation, DeltaReport, EditionMeta, HealthSummary, ScorecardData
from src.core.view_models import Top3Item, WorkstreamData


FROZEN_MODEL_CLASSES = (
    Revision,
    Comment,
    EvidencePacket,
    Enrichment,
    ScorecardEvidencePacket,
    ItemDelta,
    DeltaSet,
    DimensionRisk,
    ScorecardDelta,
    FreshnessItem,
    FreshnessReport,
    DRISummary,
    ReportData,
    ReviewSection,
    ReviewStatus,
    NotifyPreview,
    NotificationRecord,
    SnapshotItem,
    ConfirmedDimension,
    Snapshot,
    ArchiveEntry,
    ArchiveIndex,
    RunManifest,
    Workstream,
    PersonProfile,
    ProgramContext,
    LearningEntry,
)

FROZEN_VIEW_MODEL_CLASSES = (
    HealthSummary,
    Top3Item,
    Citation,
    WorkstreamData,
    ScorecardData,
    DeltaReport,
    EditionMeta,
)


@pytest.mark.parametrize(
    ("enum_type", "value", "expected"),
    (
        (RiskLevel, "HIGH", RiskLevel.HIGH),
        (RiskLevel, None, RiskLevel.UNKNOWN),
        (Confidence, "medium", Confidence.MEDIUM),
        (Confidence, None, Confidence.NONE),
        (DeltaKind, "risk_up", DeltaKind.RISK_UP),
        (AttributionTier, "TIER2", AttributionTier.TIER2),
        (ReviewState, "approved", ReviewState.APPROVED),
        (EditionType, "focused", EditionType.FOCUSED),
    ),
)
def test_enum_from_string_parses_canonical_values(enum_type: type, value: str | None, expected: object) -> None:
    assert enum_type.from_string(value) == expected


@pytest.mark.parametrize(
    ("enum_type", "valid_values", "uppercase_fallback", "fallback"),
    (
        (RiskLevel, {"blocked", "high", "medium", "low", "done", "unknown"}, "UNKNOWN", RiskLevel.UNKNOWN),
        (Confidence, {"high", "medium", "low", "none"}, "NONE", Confidence.NONE),
    ),
)
def test_enum_fallback_configuration_is_not_a_member(
    enum_type: type, valid_values: set[str], uppercase_fallback: str, fallback: object
) -> None:
    assert {member.value for member in enum_type} == valid_values
    assert enum_type(uppercase_fallback) is fallback
    with pytest.raises(ValueError):
        enum_type("NOT_A_MEMBER")
    assert enum_type.from_string(uppercase_fallback) == fallback
    assert enum_type.from_string("not-a-member") == fallback


def test_review_state_from_string_rejects_unknown_values() -> None:
    with pytest.raises(ValueError):
        ReviewState.from_string("not_a_state")
    with pytest.raises(ValueError):
        ReviewState("PENDING")


@pytest.mark.parametrize("cls", FROZEN_MODEL_CLASSES + FROZEN_VIEW_MODEL_CLASSES)
def test_frozen_dataclass_contracts(cls: type) -> None:
    assert dataclasses.is_dataclass(cls)
    assert cls.__dataclass_params__.frozen is True
    assert hasattr(cls, "__slots__")


def test_tsa_g22_work_item_is_frozen_and_keeps_defaults_independent() -> None:
    first = WorkItem(
        id=1,
        type="Feature",
        title="Title",
        state="Active",
        assigned_to="Operator",
        assigned_to_email="operator@example.com",
        area_path="Example\\Contoso\\Acme",
        iteration_path="One\\FY26\\Q4",
        target_date=date(2026, 6, 30),
        risk_level=RiskLevel.MEDIUM,
        tags=["acme"],
        custom_fields={"score": 1},
    )
    second = WorkItem(
        id=2,
        type="Risk",
        title="Other",
        state="Active",
        assigned_to=None,
        assigned_to_email=None,
        area_path="Example\\Contoso\\Contoso",
        iteration_path="One\\FY26\\Q4",
        target_date=None,
        risk_level=RiskLevel.HIGH,
        tags=[],
        custom_fields={},
    )

    first.revisions.append(
        Revision(
            work_item_id=1,
            rev_number=2,
            changed_by="Operator",
            changed_by_email="operator@example.com",
            changed_date=datetime(2026, 5, 5, 9, 0, tzinfo=timezone.utc),
            fields_changed={"State": ("New", "Active")},
        )
    )

    assert dataclasses.is_dataclass(WorkItem)
    assert WorkItem.__dataclass_params__.frozen is True
    assert hasattr(WorkItem, "__slots__")
    with pytest.raises(dataclasses.FrozenInstanceError):
        first.title = "Changed"
    assert len(first.revisions) == 1
    assert second.revisions == []
    assert first.comments is not second.comments
    assert first.fetched_at.tzinfo == timezone.utc


def test_tsa_g17_signal_usage_marker_matches_persisted_schema() -> None:
    used_at = datetime(2026, 5, 8, 9, 0, tzinfo=timezone.utc)
    marker = SignalUsageMarker(
        signal_id="signal-1",
        issue_number=7,
        edition_id="acme-weekly",
        manifest_id="manifest-1",
        used_at=used_at,
    )

    assert tuple(field.name for field in dataclasses.fields(marker)) == (
        "signal_id",
        "issue_number",
        "edition_id",
        "manifest_id",
        "used_at",
        "record_type",
    )
    assert marker.record_type == "usage_marker"
    assert marker.used_at == used_at


def test_tsa_g18_signal_metadata_is_an_untyped_dictionary() -> None:
    signal = Signal(
        id="signal-1",
        timestamp=datetime(2026, 5, 8, 9, 0, tzinfo=timezone.utc),
        source="manual",
        program_id="acme",
        workstream_id=None,
        entity_refs=(),
        text="Manual evidence.",
        raw_ref=None,
        confidence=Confidence.HIGH,
        metadata={"source_type": "manual"},
    )

    assert get_type_hints(Signal)["metadata"] == dict[str, Any] | None
    assert signal.metadata == {"source_type": "manual"}
    assert not hasattr(models_v2, "SignalMetadata")


def test_tsa_g20_context_maturity_uses_implemented_maturity_level() -> None:
    assert [(level.name, level.value, str(level)) for level in MaturityLevel] == [
        ("L0", 0, "L0"),
        ("L1", 1, "L1"),
        ("L2", 2, "L2"),
        ("L3", 3, "L3"),
        ("L4", 4, "L4"),
    ]
    assert not hasattr(models_v2, "ContextMaturityLevel")


def test_tsa_g35_hygiene_coverage_alert_matches_runtime_model() -> None:
    alert = HygieneCoverageAlert(
        recipient_alias="maintainer",
        recipient_email="maintainer@example.com",
        recipient_display_name="Maintainer",
        total_items=10,
        items_missing_multiple_fields=3,
        required_fields=("state", "assigned_to"),
        observed_ratio=0.3,
        threshold_ratio=0.25,
        summary_text="Coverage threshold exceeded.",
    )

    assert tuple(field.name for field in dataclasses.fields(alert)) == (
        "recipient_alias",
        "recipient_email",
        "recipient_display_name",
        "total_items",
        "items_missing_multiple_fields",
        "required_fields",
        "observed_ratio",
        "threshold_ratio",
        "summary_text",
        "confidence",
    )
    assert alert.confidence == Confidence.NONE


def test_model_properties_and_annotations_match_the_spec_contract() -> None:
    freshness = FreshnessReport(issue_number=7, items=(), blocks=0, warns=1, infos=2)
    review_status = ReviewStatus(
        issue_number=7,
        sections=(
            ReviewSection(
                section_id="exec_summary",
                state=ReviewState.APPROVED,
                reviewer="lead@example.com",
                note=None,
                updated_at=datetime(2026, 5, 5, 9, 0, tzinfo=timezone.utc),
            ),
        ),
    )

    report_hints = get_type_hints(ReportData)
    confirmed_dimension_hints = get_type_hints(ConfirmedDimension)

    assert freshness.is_clean is True
    assert review_status.all_approved is True
    assert report_hints["exec_summary_text"] is str
    assert confirmed_dimension_hints["scorecard_name"] is str
    assert "overrides.yaml" in (DimensionRisk.__doc__ or "")


def test_kusto_query_supports_phase1_extension_fields_with_safe_defaults() -> None:
    query = KustoQuery(
        id="acme-deployment-p50-p90",
        cluster="https://example3.kusto.windows.net",
        database="Deployment",
        kql="PFDeployments | take 1",
        section="Deployment Velocity",
        render_as="metric_highlight",
        confidence="medium",
    )

    assert query.catalog_source is None
    assert query.validated_at is None
    assert query.owner_alias is None
    assert query.expected_cardinality == "zero_ok"
    assert query.kusto_no_safety is False
    assert query.last_cycle_succeeded is None
    assert query.metric_id is None
    assert query.assertion_ids == ()


def test_kusto_query_accepts_phase1_extension_fields() -> None:
    validated_at = datetime(2026, 5, 17, 14, 2, tzinfo=timezone.utc)

    query = KustoQuery(
        id="acme-readiness-scorecard",
        cluster="https://example1.kusto.windows.net",
        database="ExampleDb1",
        kql="print Current=0.0",
        section="Readiness Scorecard",
        render_as="metric_highlight",
        confidence="low",
        catalog_source={"dashboard_name": "Acme Readiness", "page_name": "Readiness Scorecard"},
        validated_at=validated_at,
        owner_alias="testowner",
        expected_cardinality="scalar_required",
        kusto_no_safety=True,
        last_cycle_succeeded=True,
        metric_id="acme.readiness_scorecard",
        assertion_ids=("assertion-001", "assertion-002"),
    )

    assert query.catalog_source == {"dashboard_name": "Acme Readiness", "page_name": "Readiness Scorecard"}
    assert query.validated_at == validated_at
    assert query.owner_alias == "testowner"
    assert query.expected_cardinality == "scalar_required"
    assert query.kusto_no_safety is True
    assert query.last_cycle_succeeded is True
    assert query.metric_id == "acme.readiness_scorecard"
    assert query.assertion_ids == ("assertion-001", "assertion-002")
