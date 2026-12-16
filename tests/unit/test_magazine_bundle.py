from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
from enum import Enum
from io import StringIO
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import src.core.magazine.bundle as magazine_bundle
from src.core.ledger.source_refs import OperatorAssertionRef
from src.core.magazine.bundle import (
    DRAFT_VISIBILITY_ANSWER,
    DraftVisibilityApproval,
    _sharepoint_payload,
    _sharepoint_topic,
    append_approval,
    current_approval,
    issue_save_bundle,
)
from src.core.magazine.models import PageIdentity, PagePin


def test_sharepoint_payload_projects_topic_from_layout_without_list_field() -> None:
    layout = json.dumps([{
        "webPartData": {
            "properties": {
                "title": "Synthetic newsletter",
                "topicHeader": "Synthetic topic",
                "showTopicHeader": True,
            }
        }
    }])
    projected = _sharepoint_payload({
        "Title": "Synthetic newsletter",
        "TopicHeader": "Synthetic topic",
        "BannerImageUrl": "/banner.png",
        "CanvasContent1": "[]",
        "LayoutWebpartsContent": layout,
    })

    assert projected["TopicHeader"] == "Synthetic topic"
    assert projected["Description"] == ""
    assert json.loads(projected["CanvasContent1"])[-1]["pageSettingsSlice"] == {
        "isDefaultDescription": False,
    }
    assert _sharepoint_topic(projected["LayoutWebpartsContent"]) == "Synthetic topic"
    with pytest.raises(ValueError, match="banner"):
        _sharepoint_payload({
            "Title": "Synthetic newsletter", "CanvasContent1": "[]", "LayoutWebpartsContent": layout,
        })


def test_sharepoint_legacy_payload_omits_nonexistent_topic_field() -> None:
    projected = _sharepoint_payload({
        "title": "Synthetic newsletter",
        "topic": "Synthetic topic",
        "banner": {"url": "/banner.png"},
        "canvas": [],
        "layout": "",
    })

    assert projected["TopicHeader"] == "Synthetic topic"
    assert _sharepoint_topic(projected["LayoutWebpartsContent"]) == ""


def test_sharepoint_topic_decodes_double_encoded_title_area_html() -> None:
    layout = (
        '<div data-sp-controldata="{&amp;quot;webPartData&amp;quot;:'
        '{&amp;quot;properties&amp;quot;:{&amp;quot;title&amp;quot;:'
        '&amp;quot;Synthetic newsletter&amp;quot;,&amp;quot;topicHeader&amp;quot;:'
        '&amp;quot;Synthetic topic&amp;quot;,&amp;quot;showTopicHeader&amp;quot;:'
        'true}}}"></div>'
    )

    assert _sharepoint_topic(layout) == "Synthetic topic"


@dataclass(frozen=True, slots=True)
class _Artifacts:
    payload_json: bytes
    mode: str = "issue"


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
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["schema_version"] == "3.0"
    assert payload["record_type"] == "draft_visibility"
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


@pytest.mark.parametrize(
    ("change", "field"),
    [
        (
            lambda value, pin: replace(
                value,
                page_pin=PagePin(
                    identity=replace(pin.identity, item_id="43")
                ),
            ),
            "page_pin",
        ),
        (lambda value, _pin: replace(value, expected_version="8.0"), "expected_version"),
        (lambda value, _pin: replace(value, render_digest="c" * 64), "render_digest"),
        (lambda value, _pin: replace(value, answer="yes"), "answer"),
    ],
)
def test_issue_save_bundle_refuses_stale_or_non_protocol_approval(
    pin: PagePin,
    approval: DraftVisibilityApproval,
    change,
    field: str,
) -> None:
    with pytest.raises(ValueError, match=field):
        issue_save_bundle(
            _Artifacts(payload_json=b'{"title":"Example"}'),
            pin,
            approval.expected_version,
            approval.render_digest,
            change(approval, pin),
        )


def test_issue_save_bundle_refuses_reference_render(
    pin: PagePin, approval: DraftVisibilityApproval,
) -> None:
    with pytest.raises(ValueError, match="reference_comparison"):
        issue_save_bundle(
            _Artifacts(payload_json=b'{"title":"Example"}', mode="reference_comparison"),
            pin,
            approval.expected_version,
            approval.render_digest,
            approval,
        )


@pytest.mark.parametrize(
    "artifacts",
    [
        SimpleNamespace(payload_json=b"\xff"),
        SimpleNamespace(payload_json="{"),
        SimpleNamespace(payload_json=[]),
        SimpleNamespace(),
    ],
)
def test_issue_save_bundle_refuses_invalid_payload(
    pin: PagePin,
    approval: DraftVisibilityApproval,
    artifacts: SimpleNamespace,
) -> None:
    with pytest.raises(ValueError, match="payload"):
        issue_save_bundle(
            artifacts,
            pin,
            approval.expected_version,
            approval.render_digest,
            approval,
        )


def test_issue_save_bundle_accepts_payload_object_and_enum_mode(
    pin: PagePin, approval: DraftVisibilityApproval,
) -> None:
    class Mode(str, Enum):
        ISSUE = "issue"

    source = issue_save_bundle(
        SimpleNamespace(payload={"Title": "Example"}, mode=Mode.ISSUE),
        pin,
        approval.expected_version,
        approval.render_digest,
        approval,
    )

    assert b'"Title":"Example"' in source


def test_issue_save_bundle_embeds_exact_pin_version_digest_and_payload(
    pin: PagePin, approval: DraftVisibilityApproval,
) -> None:
    payload = b'{"Title":"Example","CanvasContent1":"[]"}\n'

    source = issue_save_bundle(
        _Artifacts(payload_json=payload),
        pin,
        approval.expected_version,
        approval.render_digest,
        approval,
    ).decode("utf-8")

    assert json.loads(_extract_json(source, "PIN")) == {
        "file_name": pin.identity.file_name,
        "item_id": pin.identity.item_id,
        "list_id": pin.identity.list_id,
        "site": pin.identity.site,
    }
    assert json.loads(_extract_json(source, "EXPECTED_VERSION")) == approval.expected_version
    assert json.loads(_extract_json(source, "RENDER_DIGEST")) == approval.render_digest
    assert json.loads(_extract_json(source, "PAYLOAD")) == json.loads(payload)
    assert "__VERTEX_INTENT__" not in source
    assert '"operation":"blocked"' in source
    for endpoint in (
        "/_api/contextinfo",
        "/checkoutpage",
        "/savepageasdraft",
        "/discardpage",
    ):
        assert endpoint in source
    assert source.count('method: "POST"') == 4
    assert 'method: "POST"' in source
    assert "/_api/web/currentuser" in source
    assert "/_api/sitepages/publish" not in source
    assert "/discardpage" in source


def test_issue_save_bundle_refuses_template_missing_required_marker(
    monkeypatch: pytest.MonkeyPatch,
    pin: PagePin,
    approval: DraftVisibilityApproval,
) -> None:
    monkeypatch.setattr(Path, "read_text", lambda *_args, **_kwargs: "no markers")
    with pytest.raises(ValueError, match="missing required marker"):
        issue_save_bundle(
            _Artifacts(payload_json=b'{"Title":"Example"}'),
            pin,
            approval.expected_version,
            approval.render_digest,
            approval,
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


def _extract_json(source: str, name: str) -> object:
    prefix = f"const {name} = "
    start = source.index(prefix) + len(prefix)
    end = source.index(";\n", start)
    return source[start:end]
