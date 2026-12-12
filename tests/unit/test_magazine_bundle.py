from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
from io import StringIO
import json
from pathlib import Path

import pytest

import src.core.magazine.bundle as magazine_bundle
from src.core.ledger.source_refs import OperatorAssertionRef
from src.core.magazine.bundle import (
    DRAFT_VISIBILITY_ANSWER,
    DraftVisibilityApproval,
    append_approval,
    current_approval,
)
from src.core.magazine.models import PageIdentity, PagePin


@pytest.fixture
def pin() -> PagePin:
    return PagePin(
        identity=PageIdentity(
            site="https://example.test/sites/demo",
            list_id="site-pages",
            item_id="42",
            file_name="Example.aspx",
        )
    )


@pytest.fixture
def approval(pin: PagePin) -> DraftVisibilityApproval:
    return DraftVisibilityApproval(
        approval_id="approval-1",
        page_pin=pin,
        expected_version="7.0",
        render_digest="b" * 64,
        answer=DRAFT_VISIBILITY_ANSWER,
        recorded_at=datetime(2026, 12, 10, 12, tzinfo=timezone.utc),
        recorded=OperatorAssertionRef(
            asserted_by="operator",
            asserted_at=datetime(2026, 12, 10, 12, tzinfo=timezone.utc),
            principal="operator",
        ),
    )


def test_append_approval_is_idempotent_and_binds_current_lookup(
    tmp_path: Path, pin: PagePin, approval: DraftVisibilityApproval,
) -> None:
    path = tmp_path / "draft-visibility.jsonl"

    assert append_approval(path, approval) is True
    assert append_approval(path, approval) is False
    assert path.read_text(encoding="utf-8").count("\n") == 1
    assert current_approval(
        path,
        page_pin=pin,
        expected_version=approval.expected_version,
        render_digest=approval.render_digest,
    ) == approval


def test_append_approval_rejects_reused_id_with_different_binding(
    tmp_path: Path, approval: DraftVisibilityApproval,
) -> None:
    path = tmp_path / "draft-visibility.jsonl"
    append_approval(path, approval)

    with pytest.raises(ValueError, match="approval_id"):
        append_approval(path, replace(approval, expected_version="8.0"))


def test_current_approval_returns_none_for_missing_or_nonmatching_log(
    tmp_path: Path, pin: PagePin, approval: DraftVisibilityApproval,
) -> None:
    path = tmp_path / "draft-visibility.jsonl"
    assert current_approval(
        path,
        page_pin=pin,
        expected_version="7.0",
        render_digest="b" * 64,
    ) is None
    append_approval(path, approval)
    assert current_approval(
        path,
        page_pin=pin,
        expected_version="8.0",
        render_digest=approval.render_digest,
    ) is None


@pytest.mark.parametrize("text", ["not-json\n", "[]\n", "\n"])
def test_current_approval_refuses_malformed_records(
    tmp_path: Path, pin: PagePin, text: str,
) -> None:
    path = tmp_path / "draft-visibility.jsonl"
    path.write_text(text, encoding="utf-8")
    if text == "\n":
        assert current_approval(
            path,
            page_pin=pin,
            expected_version="7.0",
            render_digest="b" * 64,
        ) is None
        return
    with pytest.raises(ValueError, match="approval record"):
        current_approval(
            path,
            page_pin=pin,
            expected_version="7.0",
            render_digest="b" * 64,
        )


def test_current_approval_refuses_non_operator_recorded_identity(
    tmp_path: Path, pin: PagePin, approval: DraftVisibilityApproval,
) -> None:
    path = tmp_path / "draft-visibility.jsonl"
    append_approval(path, approval)
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["recorded"] = {"ref_type": "ado_work_item"}
    path.write_text(json.dumps(payload) + "\n", encoding="utf-8")

    with pytest.raises(ValueError, match="recorded"):
        current_approval(
            path,
            page_pin=pin,
            expected_version=approval.expected_version,
            render_digest=approval.render_digest,
        )


def test_append_approval_skips_unrelated_ids(
    tmp_path: Path, approval: DraftVisibilityApproval,
) -> None:
    path = tmp_path / "draft-visibility.jsonl"
    append_approval(path, approval)
    assert append_approval(
        path,
        replace(approval, approval_id="approval-2"),
    )


def test_save_template_contains_no_program_site_or_page_identity() -> None:
    source = (
        Path(magazine_bundle.__file__).with_name("templates") / "save.js"
    ).read_text(encoding="utf-8")

    assert "microsoft.sharepoint.com" not in source
    assert "page 87" not in source.lower()
    assert "__VERTEX_PIN__" in source
    assert "__VERTEX_PAYLOAD__" in source


def test_read_records_skips_blank_lines() -> None:
    assert magazine_bundle._read_records(StringIO('\n{"id":"one"}\n')) == [
        {"id": "one"}
    ]


def test_p5_dead_public_magazine_apis_are_absent() -> None:
    from src.core.magazine import archive, receipts, renderer

    assert not hasattr(magazine_bundle, "issue_save_bundle")
    assert not hasattr(receipts, "metric_totals")
    assert not hasattr(archive, "is_confirmed")
    assert not hasattr(renderer, "render_payload")
