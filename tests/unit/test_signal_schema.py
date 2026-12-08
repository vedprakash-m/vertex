from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from src.core.journal import _signal_to_record
from src.core.models import Confidence
from src.core.models_v2 import Signal


def test_signal_schema_accepts_journal_signal_record(repo_root: Path) -> None:
    validator = _validator(repo_root)
    record = _signal_to_record(
        Signal(
            id="a1b2c3",
            timestamp=datetime(2026, 5, 8, 14, 30, tzinfo=timezone.utc),
            source="workiq/email",
            program_id="acme",
            workstream_id="deployment_readiness",
            entity_refs=("WI:12345", "P:priya_raghavan"),
            text="Priya: UD chunking fix delayed to June 15",
            raw_ref="msg:AAMkAD",
            confidence=Confidence.MEDIUM,
            metadata={"source_type": "email", "message_id": "AAMkAD", "sender_alias": "priya"},
            thread_id=None,
        )
    )

    validator.validate(record)


def test_signal_schema_rejects_text_longer_than_500_chars(repo_root: Path) -> None:
    validator = _validator(repo_root)
    signal = Signal(
        id="d4e5f6",
        timestamp=datetime(2026, 5, 8, 9, 0, tzinfo=timezone.utc),
        source="ado/revision",
        program_id="acme",
        workstream_id="deployment_readiness",
        entity_refs=("WI:36830830",),
        text="x" * 500,
        raw_ref=None,
        confidence=Confidence.HIGH,
        metadata={"field": "TargetDate", "prior": "2026-06-01", "current": "2026-07-10"},
        thread_id=None,
    )
    record = _signal_to_record(signal)
    record["text"] = "x" * 501

    errors = list(validator.iter_errors(record))

    assert errors
    assert any("is too long" in error.message for error in errors)


@pytest.mark.parametrize(
    "source",
    (
        "workiq",
        "workiq/email",
        "WORKIQ/Email",
        "teams",
        "Teams/chat",
        "transcript",
        "Transcript/meeting",
    ),
)
def test_signal_boundary_accepts_4000_chars_for_classified_m365_sources(source: str) -> None:
    signal = Signal(
        id="m365-signal",
        timestamp=datetime(2026, 5, 8, 9, 0, tzinfo=timezone.utc),
        source=source,
        program_id="acme",
        workstream_id="deployment_readiness",
        entity_refs=(),
        text="x" * 4000,
        raw_ref=None,
        confidence=Confidence.MEDIUM,
    )

    assert len(signal.text) == 4000


def test_tsa_g16_signal_boundary_rejects_text_above_source_limit() -> None:
    with pytest.raises(ValueError, match=r"ado/revision.*500"):
        Signal(
            id="oversized-ado",
            timestamp=datetime(2026, 5, 8, 9, 0, tzinfo=timezone.utc),
            source="ado/revision",
            program_id="acme",
            workstream_id="deployment_readiness",
            entity_refs=("WI:36830830",),
            text="x" * 501,
            raw_ref=None,
            confidence=Confidence.HIGH,
            metadata={"field": "TargetDate", "prior": "2026-06-01", "current": "2026-07-10"},
            thread_id=None,
        )

    with pytest.raises(ValueError, match=r"workiq/email.*4000"):
        Signal(
            id="oversized-workiq",
            timestamp=datetime(2026, 5, 8, 9, 0, tzinfo=timezone.utc),
            source="workiq/email",
            program_id="acme",
            workstream_id="deployment_readiness",
            entity_refs=(),
            text="x" * 4001,
            raw_ref=None,
            confidence=Confidence.MEDIUM,
        )

    with pytest.raises(ValueError, match=r"sharepoint.*500"):
        Signal(
            id="oversized-other",
            timestamp=datetime(2026, 5, 8, 9, 0, tzinfo=timezone.utc),
            source="sharepoint",
            program_id="acme",
            workstream_id="deployment_readiness",
            entity_refs=(),
            text="x" * 501,
            raw_ref=None,
            confidence=Confidence.MEDIUM,
        )


@pytest.mark.parametrize("source", ("workiq", "WORKIQ/Email", "Teams/chat", "Transcript/meeting"))
def test_signal_schema_accepts_4000_chars_for_classified_m365_source(
    repo_root: Path,
    source: str,
) -> None:
    validator = _validator(repo_root)
    signal = Signal(
        id="m365-signal",
        timestamp=datetime(2026, 5, 8, 9, 0, tzinfo=timezone.utc),
        source=source,
        program_id="acme",
        workstream_id="deployment_readiness",
        entity_refs=(),
        text="x" * 4000,
        raw_ref=None,
        confidence=Confidence.MEDIUM,
    )

    validator.validate(_signal_to_record(signal))


def test_signal_schema_rejects_501_chars_for_non_m365_source(repo_root: Path) -> None:
    validator = _validator(repo_root)
    signal = Signal(
        id="other-signal",
        timestamp=datetime(2026, 5, 8, 9, 0, tzinfo=timezone.utc),
        source="sharepoint",
        program_id="acme",
        workstream_id="deployment_readiness",
        entity_refs=(),
        text="x" * 500,
        raw_ref=None,
        confidence=Confidence.MEDIUM,
    )
    record = _signal_to_record(signal)
    record["text"] = "x" * 501

    assert any("is too long" in error.message for error in validator.iter_errors(record))


def _validator(repo_root: Path) -> Draft202012Validator:
    schema = json.loads((repo_root / "reports" / "schemas" / "signal.schema.json").read_text(encoding="utf-8"))
    return Draft202012Validator(schema)