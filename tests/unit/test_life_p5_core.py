from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace

import pytest
import yaml

from src.commands import magazine_lifecycle
from src.commands.doctor_checks import magazine_checks
from src.commands.doctor_checks.magazine_checks import run_magazine_doctor
from src.commands.magazine_lifecycle import status_command
from src.core.magazine import lifecycle, records, status
from src.core.magazine.cards import (
    VedCard,
    copy_page_card,
    grant_browser_access_card,
    publish_card,
    reader_visible_recovery_card,
    render_card,
    run_intake_status_script_card,
    run_save_script_card,
    send_card,
    view_draft_card,
)
from src.core.magazine.digest import packet_digest
from src.core.magazine.lifecycle import Lifecycle, LifecycleNext
from src.core.magazine.store import load_edition, load_plan, resolve_issue
from src.core.magazine.status import issue_status, next_action, status_json
from src.core.privacy_matrix import RetentionClass, SIDECAR_RETENTION
from src.core.privacy_purge import run_purge
from scripts import compare_magazine_fidelity


FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "magazine"
NOW = datetime(2026, 12, 12, 12, tzinfo=timezone.utc)


def _program_root(tmp_path: Path) -> Path:
    root = tmp_path / "programs" / "acme"
    shutil.copytree(FIXTURE_ROOT / "acme", root)
    return root


def _check(report, label: str):
    return next(row for row in report.checks if row.label == label)


def _make_setup_valid(
    program_root: Path,
    *,
    distribution_list: str = "audience@example.invalid",
) -> None:
    path = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "edition.yaml"
    )
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    payload["audiences"][0]["distribution_list"] = distribution_list
    payload["packet_email"] = {
        "subject": "Review requested",
        "intro": "Please review.",
        "instructions": "Reply with the code and Yes, Edit <changes>, or No.",
        "closing": "Thank you.",
    }
    payload["identifier_formats"] = ["ado_id"]
    path.write_text(
        yaml.safe_dump(payload, sort_keys=False),
        encoding="utf-8",
    )


def test_status_derives_json_and_action_from_lifecycle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _program_root(tmp_path)
    lifecycle_result = Lifecycle(
        position={"track": "page", "phase": "save_issued"},
        blockers=("open intent",),
        next=LifecycleNext(
            actor="ved",
            kind="handoff",
            inputs={"script": "scripts/save-a.js"},
            handoff={
                "type": "run_script",
                "artifact": "scripts/save-a.js",
                "expect": "VERTEX RESULT: OK",
            },
            why="The save script must be run.",
        ),
    )
    monkeypatch.setattr(records, "load_issue", lambda *_args: records.IssueRecords())
    monkeypatch.setattr(lifecycle, "evaluate", lambda *_args, **_kwargs: lifecycle_result)

    derived = issue_status(
        program_root=program_root,
        edition_id="acme_wins",
        issue=1,
        now=NOW,
    )
    payload = status_json(derived, {"console": 4, "sharepoint": 6})

    assert payload["position"] == lifecycle_result.position
    assert payload["blockers"] == ["open intent"]
    assert payload["next"] == {
        "actor": "ved",
        "kind": "handoff",
        "argv": [],
        "inputs": {"script": "scripts/save-a.js"},
        "handoff": {
            "type": "run_script",
            "artifact": "scripts/save-a.js",
            "expect": "VERTEX RESULT: OK",
        },
        "why": "The save script must be run.",
    }
    assert payload["ved_minutes"] == {"console": 4, "sharepoint": 6}
    action = next_action(derived)
    assert action.actor == "ved"
    assert action.kind == "handoff"


def test_status_handler_emits_executable_lifecycle_json(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    program_root = _program_root(tmp_path)

    status_command(
        "acme",
        "acme_wins",
        1,
        json_output=True,
        programs_root=program_root.parent,
    )

    payload = json.loads(capsys.readouterr().out)
    assert set(payload) == {"position", "blockers", "next", "ved_minutes"}
    assert set(payload["next"]) == {
        "actor",
        "kind",
        "argv",
        "inputs",
        "handoff",
        "why",
    }
    assert payload["next"]["argv"][:2] == ["vertex", "magazine"]
    assert payload["next"]["argv"][2] in {"plan", "packets", "replies"}
    assert payload["ved_minutes"] == {}


def test_intake_status_advances_index_content_and_imports(
    tmp_path: Path,
) -> None:
    from src.core.magazine.reads import ReadPlan

    program_root = tmp_path / "acme"
    list_id = "11111111-1111-1111-1111-111111111111"
    intake_root = program_root / "magazine" / "intake" / list_id / "reads"
    issued_at = NOW
    index_plan = ReadPlan(
        read_id="index-1",
        purpose="intake-index",
        pin_epoch=0,
        issued_at=issued_at,
        expires_at=issued_at + timedelta(hours=2),
        runner="agent",
        urls=(),
        program_id="acme",
        edition_id="acme_wins",
        issue=None,
        target={"list_id": list_id},
        root_relative=("intake", list_id, "reads", "index-1"),
    )
    index_summary = {
        "schema_version": "3.0",
        "read_id": "index-1",
        "purpose": "intake-index",
        "pin_epoch": 0,
        "observed_at": issued_at.isoformat(),
        "runner": "agent",
        "calls": [],
        "summary_digest": "a" * 64,
        "list_id": list_id,
        "complete": True,
        "count": 1,
        "signed_in": {
            "id": "operator",
            "login": "operator@example.invalid",
            "email": "operator@example.invalid",
        },
        "rows": [
            {
                "id": "1",
                "etag": '"1"',
                "modified": issued_at.isoformat(),
                "content_sha256": "index",
            }
        ],
    }
    index_path = intake_root / "index-1"
    index_path.mkdir(parents=True)
    (index_path / "plan.json").write_text(
        json.dumps({
            "schema_version": "3.0",
            "read_id": index_plan.read_id,
            "program_id": index_plan.program_id,
            "edition_id": index_plan.edition_id,
            "purpose": index_plan.purpose,
            "pin_epoch": index_plan.pin_epoch,
            "issued_at": index_plan.issued_at.isoformat(),
            "expires_at": index_plan.expires_at.isoformat(),
            "runner": index_plan.runner,
            "urls": [],
            "target": index_plan.target,
        }),
        encoding="utf-8",
    )
    (index_path / "summary.json").write_text(
        json.dumps(index_summary),
        encoding="utf-8",
    )
    config = SimpleNamespace(program_id="acme", edition_id="acme_wins")

    content = status._intake_progress_action(
        program_root,
        config,
        records.EditionRecords(),
    )

    assert content is not None
    assert content.argv[2] == "read"
    assert content.argv[content.argv.index("--purpose") + 1] == "intake-content"
    content_plan = ReadPlan(
        read_id="content-1",
        purpose="intake-content",
        pin_epoch=0,
        issued_at=issued_at + timedelta(seconds=1),
        expires_at=issued_at + timedelta(hours=2),
        runner="agent",
        urls=(),
        program_id="acme",
        edition_id="acme_wins",
        issue=None,
        target={"list_id": list_id},
        root_relative=("intake", list_id, "reads", "content-1"),
    )
    content_path = intake_root / "content-1"
    content_path.mkdir()
    (content_path / "plan.json").write_text(
        json.dumps({
            "schema_version": "3.0",
            "read_id": content_plan.read_id,
            "program_id": content_plan.program_id,
            "edition_id": content_plan.edition_id,
            "purpose": content_plan.purpose,
            "pin_epoch": content_plan.pin_epoch,
            "issued_at": content_plan.issued_at.isoformat(),
            "expires_at": content_plan.expires_at.isoformat(),
            "runner": content_plan.runner,
            "urls": [],
            "target": content_plan.target,
        }),
        encoding="utf-8",
    )
    (content_path / "summary.json").write_text(
        json.dumps({
            **index_summary,
            "read_id": "content-1",
            "purpose": "intake-content",
            "rows": [],
        }),
        encoding="utf-8",
    )

    record = status._intake_progress_action(
        program_root,
        config,
        records.EditionRecords(),
    )
    imported_index = records.EditionRecords(
        receipts=(
            {
                "record_type": "intake_read",
                "read_id": "index-1",
            },
        )
    )
    import_content = status._intake_progress_action(
        program_root,
        config,
        imported_index,
    )

    assert record is not None
    assert record.argv[2] == "record"
    assert record.argv[-1] == "index-1"
    assert import_content is not None
    assert import_content.argv[2:4] == ("intake", "import")
    assert import_content.argv[-1] == "content-1"


def test_status_routes_plan_with_accepted_intake_to_item_new(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _program_root(tmp_path)
    edition_path = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "edition.yaml"
    )
    edition = yaml.safe_load(edition_path.read_text(encoding="utf-8"))
    list_id = "11111111-1111-1111-1111-111111111111"
    edition["intake"] = {"enabled": True, "list_id": list_id}
    edition_path.write_text(
        yaml.safe_dump(edition, sort_keys=False),
        encoding="utf-8",
    )
    fingerprint = "a" * 64
    item_root = program_root / "magazine" / "intake" / list_id / "1"
    item_root.mkdir(parents=True)
    (item_root / "decision.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": "3.0",
                "decision": "Accepted",
                "reasoning": "Synthetic accepted intake.",
                "note": "Accepted for this issue.",
                "decided_fingerprint": fingerprint,
                "etag": '"1"',
                "decided_at": "2026-12-12T12:00:00+00:00",
            }
        ),
        encoding="utf-8",
    )
    (item_root / f"{fingerprint}.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": "3.0",
                "id": "1",
                "content_sha256": fingerprint,
                "content": {"Kind": "story"},
            }
        ),
        encoding="utf-8",
    )
    loaded = records.LoadedIssueRecords(
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        plan={"intake": "list", "slots": {"featured": []}},
    )

    action = status._new_intake_item_action(
        program_root,
        "acme_wins",
        loaded,
    )

    assert action is not None
    assert action.argv == (
        "vertex",
        "magazine",
        "item",
        "new",
        "--program",
        "acme",
        "--edition",
        "acme_wins",
        "--id",
        "itm-intake-1",
        "--kind",
        "story",
        "--from-intake",
        "1",
    )
    plan_path = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
        / "plan.yaml"
    )
    plan_path.unlink()
    monkeypatch.setattr(
        status.lifecycle_records,
        "load_edition",
        lambda *_args, **_kwargs: records.EditionRecords(),
    )
    monkeypatch.setattr(
        lifecycle,
        "evaluate_edition",
        lambda *_args, **_kwargs: lifecycle.EditionLifecycle(
            position={"intake": "status_written"}
        ),
    )
    monkeypatch.setattr(
        status,
        "_intake_progress_action",
        lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr(
        status,
        "_intake_human_action",
        lambda *_args, **_kwargs: None,
    )
    initial = issue_status(
        program_root=program_root,
        edition_id="acme_wins",
        issue=1,
    ).lifecycle_next
    assert initial is not None
    assert initial.argv[2:4] == ("plan", "new")
    assert initial.argv[-2:] == ("--intake", "list")
    seeded = records.LoadedIssueRecords(
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        plan={
            "intake": "list",
            "slots": {"featured": ["itm-featured"]},
        },
    )
    assert status._new_intake_item_action(
        program_root,
        "acme_wins",
        seeded,
    ) is None
    item_path = (
        program_root
        / "magazine"
        / "items"
        / "itm-intake-1.yaml"
    )
    source = yaml.safe_load(
        (
            program_root
            / "magazine"
            / "items"
            / "itm-featured.yaml"
        ).read_text(encoding="utf-8")
    )
    source["id"] = "itm-intake-1"
    source["revision"] = 1
    item_path.write_text(yaml.safe_dump(source, sort_keys=False), encoding="utf-8")

    edit = status._new_intake_item_action(
        program_root,
        "acme_wins",
        loaded,
    )

    assert edit is not None
    assert edit.argv[2:4] == ("item", "edit")
    assert edit.argv[-2:] == ("--file", str(item_path.resolve()))
    source["revision"] = 2
    item_path.write_text(
        yaml.safe_dump(source, sort_keys=False),
        encoding="utf-8",
    )
    place = status._new_intake_item_action(
        program_root,
        "acme_wins",
        loaded,
    )
    assert place is not None
    assert place.argv[2:4] == ("plan", "place")
    assert place.argv[-4:-2] == ("--item", "itm-intake-1")

    placed = records.LoadedIssueRecords(
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        plan={
            "intake": "list",
            "slots": {"featured": ["itm-intake-1"]},
        },
    )
    second_root = (
        program_root / "magazine" / "intake" / list_id / "2"
    )
    second_root.mkdir(parents=True)
    second_fingerprint = "b" * 64
    (second_root / "decision.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": "3.0",
                "decision": "Accepted",
                "decided_fingerprint": second_fingerprint,
            }
        ),
        encoding="utf-8",
    )
    (second_root / f"{second_fingerprint}.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": "3.0",
                "id": "2",
                "content_sha256": second_fingerprint,
                "content": {"Kind": "practice"},
            }
        ),
        encoding="utf-8",
    )
    second = status._new_intake_item_action(
        program_root,
        "acme_wins",
        placed,
    )
    assert second is not None
    assert second.argv[8:10] == ("--id", "itm-intake-2")
    assert second.argv[-1] == "2"
    shutil.rmtree(second_root)

    lint = status._new_intake_item_action(
        program_root,
        "acme_wins",
        placed,
    )

    assert lint is not None
    assert lint.argv[2:4] == ("lint", "--program")
    lint_path = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
        / "lint"
        / "proposals.yaml"
    )
    lint_path.parent.mkdir(parents=True)
    lint_path.write_text("schema_version: '1.0'\nproposals: []\n", encoding="utf-8")

    render = status._new_intake_item_action(
        program_root,
        "acme_wins",
        placed,
    )

    assert render is not None
    assert render.argv[2:4] == ("render", "--program")
    assert render.argv[-2:] == ("--issue", "1")
    preview_path = (
        lint_path.parent.parent
        / "render"
        / "preview.meta.json"
    )
    preview_path.parent.mkdir(parents=True)
    preview_path.write_text("{}", encoding="utf-8")

    reviewed = status._new_intake_item_action(
        program_root,
        "acme_wins",
        placed,
    )
    assert reviewed is None
    monkeypatch.setattr(records, "load_issue", lambda *_args: placed)
    monkeypatch.setattr(records, "load_edition", lambda *_args: records.EditionRecords())
    monkeypatch.setattr(
        lifecycle,
        "evaluate_edition",
        lambda *_args: lifecycle.EditionLifecycle({"intake": "status_written"}),
    )
    monkeypatch.setattr(
        lifecycle,
        "evaluate",
        lambda *_args: Lifecycle(
            position={"content": "authoring"},
            next=LifecycleNext(
                actor="agent",
                kind="command",
                argv=("vertex", "magazine", "packets"),
                why="packets",
            ),
        ),
    )

    selected = issue_status(
        program_root=program_root,
        edition_id="acme_wins",
        issue=1,
        now=NOW,
    )

    assert selected.lifecycle_next is not None
    assert selected.lifecycle_next.argv == (
        "vertex",
        "magazine",
        "packets",
    )


def test_status_handler_renders_production_ved_action_card(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _program_root(tmp_path)
    derived = status.IssueStatus(
        "acme",
        "acme_wins",
        1,
        (),
        {"release": "save_issued"},
    )
    selected = status.NextAction(
        command="save script",
        reason="Run the issued save script.",
        actor="ved",
        kind="handoff",
        handoff={
            "type": "run_script",
            "artifact": "scripts/save-intent-1.js",
            "expect": "download",
        },
    )
    monkeypatch.setattr(magazine_lifecycle, "issue_status", lambda **_kwargs: derived)
    monkeypatch.setattr(magazine_lifecycle, "next_action", lambda _status: selected)
    monkeypatch.setattr(
        magazine_lifecycle.lifecycle_records,
        "load_issue",
        lambda *_args: records.LoadedIssueRecords(
            reads=(
                {
                    "purpose": "pin",
                    "page": {
                        "page_url": "https://acme.invalid/SitePages/issue-1.aspx"
                    },
                },
            )
        ),
    )

    magazine_lifecycle.status_command(
        "acme",
        "acme_wins",
        1,
        programs_root=program_root.parent,
    )

    output = capsys.readouterr().out
    assert "VED ACTION  Run save script" in output
    assert "scripts/save-intent-1.js" in output
    assert "https://acme.invalid/SitePages/issue-1.aspx" in output


def test_status_handler_emits_intake_lifecycle_json(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    program_root = _program_root(tmp_path)

    status_command(
        "acme",
        "acme_wins",
        intake=True,
        json_output=True,
        programs_root=program_root.parent,
    )

    payload = json.loads(capsys.readouterr().out)
    assert payload["position"] == {"intake": "none"}
    assert payload["next"]["argv"][2] == "read"
    assert payload["next"]["argv"][
        payload["next"]["argv"].index("--purpose") + 1
    ] == "intake-index"


def test_status_uses_published_lifecycle_when_available(
    tmp_path: Path,
) -> None:
    derived = issue_status(
        program_root=_program_root(tmp_path),
        edition_id="acme_wins",
        issue=1,
        now=NOW,
    )

    assert derived.lifecycle_next is not None
    assert next_action(derived).argv == derived.lifecycle_next.argv
    assert status_json(derived)["position"]


def test_status_propagates_legacy_records_without_falling_back(
    tmp_path: Path,
) -> None:
    program_root = _program_root(tmp_path)
    receipts = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
        / "receipts.jsonl"
    )
    receipts.write_text(
        json.dumps({"schema_version": "2.0", "mode": "pin"}) + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match=r"^LEGACY RECORDS:"):
        issue_status(
            program_root=program_root,
            edition_id="acme_wins",
            issue=1,
            now=NOW,
        )


def test_status_marks_stale_item_rows_not_current_yes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _program_root(tmp_path)
    records_value = records.LoadedIssueRecords(
        plan={"slots": {"featured": ("itm-featured",)}},
        packets=(
            {
                "schema_version": "3.0",
                "packet_id": "packet-old",
                "code": "OLD",
                "item_id": "itm-featured",
                "item_revision": 1,
                "digest": "a" * 64,
            },
        ),
        replies=(
            {
                "schema_version": "3.0",
                "reply_id": "reply-old",
                "packet_id": "packet-old",
                "item_id": "itm-featured",
                "item_revision": 1,
                "digest": "a" * 64,
                "verdict": "yes",
                "sender": "owner@example.invalid",
            },
        ),
        approvals=(
            {
                "schema_version": "3.0",
                "approval_id": "approval-old",
                "reply_id": "reply-old",
                "item_id": "itm-featured",
                "item_revision": 1,
                "digest": "a" * 64,
            },
        ),
    )
    result = Lifecycle(position={"content": "authoring", "items": {}})
    monkeypatch.setattr(records, "load_issue", lambda *_args: records_value)
    monkeypatch.setattr(lifecycle, "evaluate", lambda *_args: result)

    derived = issue_status(
        program_root=program_root,
        edition_id="acme_wins",
        issue=1,
        now=NOW,
    )
    featured = [
        row for row in derived.trail
        if row.item_id == "itm-featured"
        and row.step in {"packet_code", "reply", "approval"}
    ]

    assert featured
    assert all(row.state in {"stale", "missing"} for row in featured)


def test_doctor_fails_each_strict_615_configuration_error(
    tmp_path: Path,
) -> None:
    program_root = _program_root(tmp_path)
    edition_path = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "edition.yaml"
    )
    text = edition_path.read_text(encoding="utf-8")
    text = text.replace(
        'list_id: "00000000-0000-0000-0000-000000000001"',
        'list_id: "Site Pages"',
    )
    text = text.replace(
        'distribution_list: "audience@example.invalid"',
        'distribution_list: "Example Audience"',
    )
    text = text.replace(
        "identifier_formats: [ado_id, sev_range, time_range, sku_tier]",
        "identifier_formats: [unknown]",
    )
    text = text.replace(
        '  instructions: "Reply with the code and Yes, Edit <changes>, or No."\n',
        "",
    )
    edition_path.write_text(text, encoding="utf-8")
    plan_path = edition_path.parent / "issues" / "issue_001" / "plan.yaml"
    plan_path.write_text(
        plan_path.read_text(encoding="utf-8").replace(
            "target_send_date: 2026-11-17",
            "target_send_date: 2026-11-21",
        ),
        encoding="utf-8",
    )

    report = run_magazine_doctor(
        program_id="acme",
        programs_root=tmp_path / "programs",
        editions_root=tmp_path / "editions",
        now=NOW,
    )
    detail = _check(report, "Magazine Setup").detail

    assert "list ID" in detail
    assert "distribution list" in detail
    assert "packet_email" in detail
    assert "target send date is not a weekday" in detail
    assert "identifier format" in detail


@pytest.mark.parametrize(
    ("target_date", "expected_status"),
    [("2026-12-17", "ok"), ("2026-12-19", "fail"), ("2026-12-20", "fail")],
)
def test_doctor_setup_accepts_weekday_send_dates_only(
    tmp_path: Path, target_date: str, expected_status: str,
) -> None:
    program_root = _program_root(tmp_path)
    plan_path = (
        program_root / "magazine" / "editions" / "acme_wins"
        / "issues" / "issue_001" / "plan.yaml"
    )
    plan_path.write_text(
        plan_path.read_text(encoding="utf-8").replace(
            "target_send_date: 2026-11-17", f"target_send_date: {target_date}",
        ),
        encoding="utf-8",
    )
    _make_setup_valid(program_root, distribution_list="audience@example.test")
    report = run_magazine_doctor(
        program_id="acme", programs_root=tmp_path / "programs",
        editions_root=tmp_path / "editions", now=NOW,
    )
    check = _check(report, "Magazine Setup")
    assert check.status == expected_status, check.detail
    assert ("target send date is not a weekday" in check.detail) == (expected_status == "fail")


def test_doctor_setup_rejects_incomplete_intake_config(
    tmp_path: Path,
) -> None:
    program_root = _program_root(tmp_path)
    plan_path = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
        / "plan.yaml"
    )
    plan_path.write_text(
        plan_path.read_text(encoding="utf-8") + "intake: list\n",
        encoding="utf-8",
    )

    report = run_magazine_doctor(
        program_id="acme",
        programs_root=tmp_path / "programs",
        editions_root=tmp_path / "editions",
        now=NOW,
    )

    assert _check(report, "Magazine Setup").status == "fail"
    assert "intake is enabled with incomplete configuration" in (
        _check(report, "Magazine Setup").detail
    )


def test_doctor_v3_attestation_check_covers_stale_and_missing_bindings(
    tmp_path: Path,
) -> None:
    program_root = _program_root(tmp_path)
    edition = load_edition(program_root, "acme_wins")
    plan = load_plan(program_root, "acme_wins", 1)
    resolved_issue = resolve_issue(program_root, edition, plan)
    item = resolved_issue.items[0]
    issue_root = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
    )
    wrapped = magazine_checks._ResolvedMagazineIssue(
        replace(resolved_issue, items=(item,)),
        issue_root,
    )
    digest = packet_digest(
        item,
        item.placement,
        evidence_labels=resolved_issue.edition.evidence_labels,
        tiles=resolved_issue.plan.tiles,
    )
    packets = issue_root / "packets.jsonl"
    replies = issue_root / "replies.jsonl"
    excerpts = issue_root / "reply_excerpts.jsonl"
    approvals = issue_root / "approvals.jsonl"

    packet = {
        "schema_version": "3.0",
        "packet_id": "packet-1",
        "item_id": item.item.id,
        "item_revision": item.item.revision,
        "digest": "b" * 64,
    }
    packets.write_text(json.dumps(packet) + "\n", encoding="utf-8")
    assert "packet is stale" in magazine_checks._attestation_check(
        (wrapped,)
    ).detail

    packet["digest"] = digest
    packets.write_text(json.dumps(packet) + "\n", encoding="utf-8")
    assert "current yes reply is missing" in magazine_checks._attestation_check(
        (wrapped,)
    ).detail

    reply = {
        "schema_version": "3.0",
        "reply_id": "reply-1",
        "packet_id": "packet-1",
        "item_id": item.item.id,
        "item_revision": item.item.revision,
        "digest": digest,
        "verdict": "yes",
    }
    replies.write_text(json.dumps(reply) + "\n", encoding="utf-8")
    assert "reply excerpt is missing" in magazine_checks._attestation_check(
        (wrapped,)
    ).detail

    excerpts.write_text(
        json.dumps(
            {
                "schema_version": "3.0",
                "reply_id": "reply-1",
                "text": "Approved.",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    assert "approval is missing" in magazine_checks._attestation_check(
        (wrapped,)
    ).detail

    approvals.write_text(
        json.dumps(
            {
                "schema_version": "3.0",
                "approval_id": "approval-1",
                "reply_id": "reply-1",
                "item_id": item.item.id,
                "item_revision": item.item.revision,
                "digest": digest,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    assert magazine_checks._attestation_check((wrapped,)).status == "ok"

    changed_labels = dict(resolved_issue.edition.evidence_labels)
    changed_labels["measured"] = "Observed by label change"
    changed_issue = replace(
        resolved_issue,
        edition=replace(
            resolved_issue.edition,
            evidence_labels=changed_labels,
        ),
    )
    stale = magazine_checks._attestation_check(
        (
            magazine_checks._ResolvedMagazineIssue(
                replace(changed_issue, items=(item,)),
                issue_root,
            ),
        )
    )
    assert "packet is stale" in stale.detail


def test_doctor_rejects_person_email_as_distribution_list(
    tmp_path: Path,
) -> None:
    program_root = _program_root(tmp_path)
    _make_setup_valid(
        program_root,
        distribution_list="audience@example.invalid",
    )
    directory = program_root / "people_directory.yaml"
    directory.write_text(
        directory.read_text(encoding="utf-8")
        + "\n  - entity_id: sender\n"
        "    display_name: Sender\n"
        "    email: audience@example.invalid\n",
        encoding="utf-8",
    )

    report = run_magazine_doctor(
        program_id="acme",
        programs_root=tmp_path / "programs",
        editions_root=tmp_path / "editions",
        now=NOW,
    )

    assert _check(report, "Magazine Setup").status == "fail"
    assert "person address" in _check(report, "Magazine Setup").detail


def test_doctor_person_address_check_falls_back_to_shared_registry(
    tmp_path: Path,
) -> None:
    program_root = _program_root(tmp_path)
    _make_setup_valid(
        program_root,
        distribution_list="audience@example.invalid",
    )
    shared = tmp_path / "knowledge"
    shared.mkdir()
    (shared / "people_directory.yaml").write_text(
        "schema_version: '1.0'\n"
        "people:\n"
        "  - entity_id: sender\n"
        "    display_name: Sender\n"
        "    email: audience@example.invalid\n",
        encoding="utf-8",
    )

    report = run_magazine_doctor(
        program_id="acme",
        programs_root=tmp_path / "programs",
        editions_root=tmp_path / "editions",
        now=NOW,
    )

    assert _check(report, "Magazine Setup").status == "fail"
    assert "person address" in _check(report, "Magazine Setup").detail


def test_retention_matrix_covers_new_v3_artifacts_and_not_screens() -> None:
    paths = {rule.artifact_path for rule in SIDECAR_RETENTION}

    assert "magazine/editions/<edition>/issues/<issue>/reply_excerpts.jsonl" in paths
    assert "magazine/editions/<edition>/issues/<issue>/scripts/*.js" in paths
    assert "magazine/editions/<edition>/issues/<issue>/browser/downloads/*.json" in paths
    assert not any(path.endswith("/screens/*.png") for path in paths)
    life_of_program = {
        rule.artifact_path
        for rule in SIDECAR_RETENTION
        if rule.retention is RetentionClass.INDEFINITE
    }
    assert "magazine/editions/<edition>/issues/<issue>/replies.jsonl" in life_of_program
    assert "magazine/editions/<edition>/issues/<issue>/approvals.jsonl" in life_of_program
    assert "magazine/editions/<edition>/engagement.md" in life_of_program


def test_magazine_purge_uses_send_or_creation_and_is_idempotent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    issue = (
        tmp_path
        / "acme"
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
    )
    excerpt = issue / "reply_excerpts.jsonl"
    download = issue / "browser" / "downloads" / "save.json"
    script = issue / "scripts" / "save-intent-1.js"
    for path in (excerpt, download, script):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("content\n", encoding="utf-8")
    (issue / "receipts.jsonl").write_text(
        "\n".join(
            (
                json.dumps(
                    {
                        "schema_version": "3.0",
                        "record_type": "send_attempt",
                        "status": "sent",
                        "resolved_at": "2026-09-01T12:00:00+00:00",
                    }
                ),
                json.dumps(
                    {
                        "schema_version": "3.0",
                        "record_type": "intent",
                        "intent_id": "intent-1",
                        "outcome": "closed",
                    }
                ),
                json.dumps(
                    {
                        "schema_version": "3.0",
                        "record_type": "observation",
                        "kind": "draft",
                        "result": "match",
                    }
                ),
            )
        )
        + "\n",
        encoding="utf-8",
    )
    old = (NOW - timedelta(days=15)).timestamp()
    os.utime(excerpt, (old, old))
    monkeypatch.setattr(
        "src.core.privacy_purge._file_birth_time",
        lambda _path: NOW - timedelta(days=101),
    )

    applied = run_purge(
        "acme",
        programs_root=tmp_path,
        now=NOW,
        apply=True,
    )
    assert applied.total_rows_purged == 3
    assert not excerpt.exists()
    assert not download.exists()
    assert not script.exists()

    repeated = run_purge(
        "acme",
        programs_root=tmp_path,
        now=NOW,
        apply=True,
    )
    assert repeated.total_rows_purged == 0


def test_purge_covers_intake_scripts_plans_summaries_and_malformed_rows(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    list_root = (
        tmp_path
        / "acme"
        / "magazine"
        / "intake"
        / "list-1"
    )
    script = list_root / "scripts" / "intake-status-intent-1.js"
    plan = list_root / "reads" / "read-1" / "plan.json"
    summary = list_root / "reads" / "read-1" / "summary.json"
    wrapper = list_root / "reads" / "read-1" / "read_guest.js"
    for path in (script, plan, summary, wrapper):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("content", encoding="utf-8")
    (list_root / "receipts.jsonl").write_text(
        "\nnot-json\n"
        + json.dumps(
            {
                "schema_version": "3.0",
                "record_type": "intent",
                "intent_id": "intent-1",
                "outcome": "closed",
            }
        )
        + "\n[]\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "src.core.privacy_purge._file_birth_time",
        lambda _path: NOW - timedelta(days=101),
    )

    report = run_purge(
        "acme",
        programs_root=tmp_path,
        now=NOW,
        apply=True,
    )

    assert report.total_rows_purged == 4
    assert not any(path.exists() for path in (script, plan, summary, wrapper))


def test_purge_keeps_excerpts_when_latest_epoch_has_no_completed_draft(
    tmp_path: Path,
) -> None:
    issue = (
        tmp_path
        / "acme"
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
    )
    excerpt = issue / "reply_excerpts.jsonl"
    excerpt.parent.mkdir(parents=True)
    excerpt.write_text('{"reply_id":"r"}\n', encoding="utf-8")
    (issue / "receipts.jsonl").write_text(
        "\n".join(
            json.dumps(row)
            for row in (
                {
                    "schema_version": "3.0",
                    "record_type": "observation",
                    "kind": "pin",
                    "pin_epoch": 1,
                },
                {
                    "schema_version": "3.0",
                    "record_type": "observation",
                    "kind": "draft",
                    "pin_epoch": 1,
                    "outcome": "match",
                },
                {
                    "schema_version": "3.0",
                    "record_type": "observation",
                    "kind": "pin",
                    "pin_epoch": 2,
                },
            )
        )
        + "\n",
        encoding="utf-8",
    )

    report = run_purge(
        "acme",
        programs_root=tmp_path,
        now=NOW,
        apply=True,
    )

    assert excerpt.exists()
    assert report.total_rows_purged == 0


def test_purge_deletes_old_open_script_by_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    script = (
        tmp_path
        / "acme"
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
        / "scripts"
        / "save-open-intent.js"
    )
    script.parent.mkdir(parents=True)
    script.write_text("issued\n", encoding="utf-8")
    monkeypatch.setattr(
        "src.core.privacy_purge._file_birth_time",
        lambda _path: NOW - timedelta(days=101),
    )

    report = run_purge(
        "acme",
        programs_root=tmp_path,
        now=NOW,
        apply=True,
    )

    assert not script.exists()
    assert report.total_rows_purged == 1


def test_purge_rejects_program_escape_and_junction_before_deletion(
    tmp_path: Path,
) -> None:
    programs = tmp_path / "programs"
    outside = tmp_path / "outside"
    programs.mkdir()
    outside.mkdir()
    artifact = outside / "magazine" / "artifact.txt"
    artifact.parent.mkdir()
    artifact.write_text("keep", encoding="utf-8")

    with pytest.raises(ValueError, match="program id"):
        run_purge("../outside", programs_root=programs, apply=True)

    link = programs / "acme"
    try:
        os.symlink(outside, link, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Directory symlinks are unavailable on this host.")
    with pytest.raises(ValueError, match="escapes"):
        run_purge("acme", programs_root=programs, apply=True)
    assert artifact.read_text(encoding="utf-8") == "keep"


def test_cards_are_exact_shape_and_name_only_issued_file() -> None:
    card = run_save_script_card(
        issued_file="scripts/save-intent-1.js",
        page_url="https://acme.invalid/page",
    )
    rendered = render_card(card)

    assert rendered.startswith("VED ACTION  Run save script\nDO:     1.")
    assert "\nEXPECT: " in rendered
    assert "\nTHEN:   tell the agent " in rendered
    assert "\nIF IT FAILS:\n" in rendered
    assert "scripts/save-intent-1.js" in rendered
    assert "template" not in rendered
    assert len(card.steps) <= 4
    assert len(card.failures) <= 3

    recovery = reader_visible_recovery_card(
        correction=False,
        issued_file=None,
        page_url="https://acme.invalid/page",
    )
    assert isinstance(recovery, VedCard)
    assert "delete the page" in render_card(recovery).casefold()


@pytest.mark.parametrize(
    ("steps", "failures", "message"),
    (
        ((), (("failure", "fix"),), "one to four steps"),
        (tuple(f"s{i}" for i in range(5)), (("failure", "fix"),), "one to four steps"),
        (("step",), (), "one to three failures"),
        (("step",), tuple(("failure", "fix") for _ in range(4)), "one to three failures"),
    ),
)
def test_cards_reject_invalid_shape(
    steps: tuple[str, ...],
    failures: tuple[tuple[str, str], ...],
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        VedCard("Action", steps, "Expect", "Then", failures)


@pytest.mark.parametrize("issued_file", (None, "", "templates/save.js"))
def test_card_issued_file_validation_rejects_missing_or_template_paths(
    issued_file: str | None,
) -> None:
    with pytest.raises(ValueError, match="required|issued file"):
        run_save_script_card(
            issued_file=issued_file,
            page_url="https://acme.invalid/page",
        )


@pytest.mark.parametrize(
    "card",
    (
        run_intake_status_script_card(
            issued_file="scripts/intake-status-1.js",
            page_url="https://acme.invalid/intake",
        ),
        view_draft_card(page_url="https://acme.invalid/draft"),
        publish_card(page_url="https://acme.invalid/draft"),
        send_card(distribution_list="audience@example.invalid"),
        copy_page_card(source_url="https://acme.invalid/previous"),
        grant_browser_access_card(site_url="https://acme.invalid"),
        reader_visible_recovery_card(
            correction=True,
            page_url="https://acme.invalid/draft",
        ),
    ),
)
def test_each_ved_card_has_golden_shape(card: VedCard) -> None:
    rendered = render_card(card)

    assert rendered.count("VED ACTION  ") == 1
    assert rendered.count("\nDO:     ") == 1
    assert rendered.count("\nEXPECT: ") == 1
    assert rendered.count("\nTHEN:   ") == 1
    assert rendered.count("\nIF IT FAILS:\n") == 1
    assert 1 <= len(card.steps) <= 4
    assert 1 <= len(card.failures) <= 3


def test_each_ved_card_matches_golden_file() -> None:
    expected = json.loads(
        (FIXTURE_ROOT / "ved_cards.json").read_text(encoding="utf-8")
    )
    cards = {
        "run_save_script": run_save_script_card(
            issued_file="scripts/save-intent-1.js",
            page_url="https://acme.invalid/page",
        ),
        "run_intake_status_script": run_intake_status_script_card(
            issued_file="scripts/intake-status-1.js",
            page_url="https://acme.invalid/intake",
        ),
        "view_draft": view_draft_card(page_url="https://acme.invalid/draft"),
        "publish": publish_card(page_url="https://acme.invalid/draft"),
        "send": send_card(distribution_list="audience@example.invalid"),
        "copy_page": copy_page_card(
            source_url="https://acme.invalid/previous"
        ),
        "grant_browser_access": grant_browser_access_card(
            site_url="https://acme.invalid"
        ),
        "reader_visible_recovery_new": reader_visible_recovery_card(
            correction=False,
            page_url="https://acme.invalid/draft",
        ),
        "reader_visible_recovery_correction": reader_visible_recovery_card(
            correction=True,
            page_url="https://acme.invalid/draft",
        ),
    }

    assert {name: render_card(card) for name, card in cards.items()} == expected


def test_doctor_fails_pending_send_and_pre_v3_records(
    tmp_path: Path,
) -> None:
    program_root = _program_root(tmp_path)
    issue_root = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
    )
    (issue_root / "receipts.jsonl").write_text(
        "\n".join(
            (
                json.dumps(
                    {
                        "schema_version": "3.0",
                        "record_type": "send_attempt",
                        "attempt_id": "send-1",
                        "status": "pending",
                    }
                ),
                json.dumps({"schema_version": "2.0", "record_type": "qa"}),
            )
        )
        + "\n",
        encoding="utf-8",
    )

    report = run_magazine_doctor(
        program_id="acme",
        programs_root=tmp_path / "programs",
        editions_root=tmp_path / "editions",
        now=NOW,
    )

    assert _check(report, "Magazine Send State").status == "fail"
    assert _check(report, "Magazine Records").status == "fail"


def test_fidelity_cli_is_safe_for_cp1252_console_and_keeps_failure_exit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    report = compare_magazine_fidelity.FidelityReport(
        render_digest="a" * 64,
        comparisons=(
            compare_magazine_fidelity.FidelityComparison(
                name="active-baseline",
                expected_differences=(),
                unexpected_differences=("expected '漢字', observed 'changed'",),
            ),
        ),
    )
    monkeypatch.setattr(
        compare_magazine_fidelity,
        "compare_fidelity",
        lambda **_kwargs: report,
    )
    binary = io.BytesIO()
    console = io.TextIOWrapper(binary, encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", console)

    exit_code = compare_magazine_fidelity.main(
        (
            "--program-root",
            str(tmp_path),
            "--edition",
            "acme_wins",
            "--issue",
            "1",
            "--oracle",
            str(tmp_path / "oracle.json"),
            "--baseline",
            str(tmp_path / "baseline.json"),
        )
    )

    console.flush()
    assert exit_code == 1
    assert "\\u6f22\\u5b57" in binary.getvalue().decode("cp1252")


def test_doctor_uses_v3_send_attempt_for_retention_and_send_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _program_root(tmp_path)
    issue_root = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
    )
    artifact = issue_root / "browser" / "downloads" / "save.json"
    artifact.parent.mkdir(parents=True)
    artifact.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(
        "src.commands.doctor_checks.magazine_checks._birth_time",
        lambda _path: NOW - timedelta(days=120),
    )
    (issue_root / "receipts.jsonl").write_text(
        json.dumps(
            {
                "schema_version": "3.0",
                "record_type": "send_attempt",
                "attempt_id": "send-1",
                "status": "sent",
                "resolved_at": (NOW - timedelta(days=10)).isoformat(),
            }
        )
        + "\n",
        encoding="utf-8",
    )

    report = run_magazine_doctor(
        program_id="acme",
        programs_root=tmp_path / "programs",
        editions_root=tmp_path / "editions",
        now=NOW,
    )

    assert _check(report, "Magazine Send State").status == "ok"
    assert _check(report, "Magazine Retention").status == "ok"


def test_doctor_scans_nested_records_and_archive_manifests(
    tmp_path: Path,
) -> None:
    program_root = _program_root(tmp_path)
    paths = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
        / "browser"
        / "read-1"
        / "summary.json",
        program_root
        / "magazine"
        / "intake"
        / "list-1"
        / "decisions"
        / "decision.json",
        program_root
        / "magazine"
        / "archive"
        / "acme_wins"
        / "issue_001"
        / "arev_1"
        / "manifest.json",
        program_root
        / "magazine"
        / "archive"
        / "acme_wins"
        / "issue_001"
        / "arev_2"
        / "tombstone.json",
    )
    for path in paths:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"schema_version": "2.0", "record_type": "legacy"}),
            encoding="utf-8",
        )

    report = run_magazine_doctor(
        program_id="acme",
        programs_root=tmp_path / "programs",
        editions_root=tmp_path / "editions",
        now=NOW,
    )
    check = _check(report, "Magazine Records")

    assert check.status == "fail"
    for path in paths:
        assert str(path.relative_to(program_root)) in check.detail


def test_doctor_v3_archive_validation_accepts_valid_and_reports_invalid(
    tmp_path: Path,
) -> None:
    program_root = _program_root(tmp_path)
    archive_root = (
        program_root
        / "magazine"
        / "archive"
        / "acme_wins"
        / "issue_001"
    )
    revision = archive_root / "arev_1"
    revision.mkdir(parents=True)
    manifest = revision / "manifest.json"
    valid = {
        "schema_version": "3.0",
        "archive_digest": "a" * 64,
        "binding": {"pin_epoch": 1},
        "publisher_approval": {
            "recorded": {"asserted_at": (NOW - timedelta(days=1)).isoformat()}
        },
    }
    manifest.write_text(json.dumps(valid), encoding="utf-8")

    check, releases = magazine_checks._archive_check(program_root)
    assert check.status == "ok"
    assert releases[0].confirmed_at is not None

    valid["binding"]["pin_epoch"] = True
    manifest.write_text(json.dumps(valid), encoding="utf-8")
    invalid, invalid_releases = magazine_checks._archive_check(program_root)
    assert invalid.status == "fail"
    assert "v3 archive manifest is invalid" in invalid.detail
    assert invalid_releases == ()


def test_doctor_v3_delivery_checks_publish_send_and_metric_states(
    tmp_path: Path,
) -> None:
    program_root = _program_root(tmp_path)
    issues, errors = magazine_checks._resolve_issues(program_root)
    assert not errors
    issue_root = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
    )
    old_publish = NOW - timedelta(days=40)
    (issue_root / "receipts.jsonl").write_text(
        "\n".join(
            json.dumps(row)
            for row in (
                {
                    "schema_version": "3.0",
                    "record_type": "observation",
                    "kind": "publish",
                    "read_id": "publish-1",
                    "pin_epoch": 2,
                    "result": "match",
                    "reasons": [],
                    "observed_at": old_publish.isoformat(),
                },
                {
                    "schema_version": "3.0",
                    "record_type": "send_attempt",
                    "attempt_id": "send-1",
                    "kind": "issue",
                    "arev": 1,
                    "observation_id": "publish-1",
                    "distribution": "audience@example.invalid",
                    "status": "failed",
                    "resolved_at": (old_publish + timedelta(hours=1)).isoformat(),
                },
            )
        )
        + "\n",
        encoding="utf-8",
    )
    release = magazine_checks._VerifiedRelease(
        "acme_wins",
        1,
        1,
        "a" * 64,
        {"pin_epoch": 2},
        NOW - timedelta(days=41),
    )

    publish, send, metrics = magazine_checks._delivery_checks(
        program_root,
        issues,
        (release,),
        NOW,
    )
    assert publish.status == "ok"
    assert send.status == "warn"
    assert metrics.status == "warn"

    (issue_root / "receipts.jsonl").write_text("", encoding="utf-8")
    publish, send, metrics = magazine_checks._delivery_checks(
        program_root,
        issues,
        (release,),
        NOW,
    )
    assert publish.status == "warn"
    assert send.status == "ok"
    assert metrics.status == "ok"


def test_doctor_v3_intent_states_cover_invalid_open_and_parse_errors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _program_root(tmp_path)
    issues, errors = magazine_checks._resolve_issues(program_root)
    assert not errors
    issue_root = issues[0].root
    (issue_root / "receipts.jsonl").write_text(
        json.dumps({"schema_version": "3.0"}) + "\n",
        encoding="utf-8",
    )
    loaded = records.LoadedIssueRecords(
        receipts=(
            {
                "schema_version": "3.0",
                "record_type": "intent",
                "intent_id": "intent-invalid",
                "outcome": "broken",
            },
            {
                "schema_version": "3.0",
                "record_type": "intent",
                "intent_id": "intent-parse",
                "outcome": "open",
                "expires_at": "not-a-date",
            },
            {
                "schema_version": "3.0",
                "record_type": "intent",
                "intent_id": "intent-expired",
                "outcome": "open",
                "expires_at": (NOW - timedelta(minutes=1)).isoformat(),
            },
            {
                "schema_version": "3.0",
                "record_type": "intent",
                "intent_id": "intent-closed",
                "outcome": "closed",
            },
        )
    )
    monkeypatch.setattr(magazine_checks.lifecycle_records, "load_issue", lambda *_: loaded)

    check = magazine_checks._intent_check(program_root, issues, NOW)
    assert check.status == "fail"
    assert "invalid intent state" in check.detail
    assert "not-a-date" in check.detail


def test_doctor_retention_covers_intake_scripts_reads_and_closed_issue_scripts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _program_root(tmp_path)
    issues, errors = magazine_checks._resolve_issues(program_root)
    assert not errors
    issue_root = issues[0].root
    (issue_root / "receipts.jsonl").write_text(
        json.dumps(
            {
                "schema_version": "3.0",
                "record_type": "intent",
                "intent_id": "intent-1",
                "outcome": "closed",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    issue_script = issue_root / "scripts" / "save-intent-1.js"
    issue_script.parent.mkdir()
    issue_script.write_text("issued", encoding="utf-8")
    list_root = program_root / "magazine" / "intake" / "list-1"
    intake_script = list_root / "scripts" / "intake-intent-2.js"
    intake_read = list_root / "reads" / "read-1" / "summary.json"
    for path in (intake_script, intake_read):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}", encoding="utf-8")
    (list_root / "receipts.jsonl").write_text(
        json.dumps(
            {
                "schema_version": "3.0",
                "record_type": "intent",
                "intent_id": "intent-2",
                "outcome": "abandoned",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        magazine_checks,
        "_birth_time",
        lambda _path: NOW - timedelta(days=91),
    )

    check = magazine_checks._retention_check(program_root, issues, NOW)

    assert check.status == "warn"
    assert "save-intent-1.js" in check.detail
    assert "intake-intent-2.js" in check.detail
    assert "summary.json" in check.detail


def test_doctor_record_and_time_helpers_cover_malformed_inputs(
    tmp_path: Path,
) -> None:
    missing = tmp_path / "missing.jsonl"
    assert magazine_checks._jsonl_rows(missing) == ()
    mixed = tmp_path / "mixed.jsonl"
    mixed.write_text("\nnot-json\n[]\n{}\n", encoding="utf-8")
    assert magazine_checks._jsonl_rows(mixed) == ({},)

    malformed_send = tmp_path / "receipts.jsonl"
    malformed_send.write_text(
        json.dumps(
            {
                "record_type": "send_attempt",
                "status": "sent",
                "resolved_at": "bad",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    assert magazine_checks._latest_send_time(malformed_send) is None
    assert magazine_checks._current_draft_matched(malformed_send) is False

    legacy_legacy = tmp_path / "acme"
    issue_root = (
        legacy_legacy
        / "magazine"
        / "editions"
        / "wins"
        / "issues"
        / "issue_001"
    )
    issue_root.mkdir(parents=True)
    (issue_root / "receipts.jsonl").write_text(
        "\nnot-json\n[]\n",
        encoding="utf-8",
    )
    check = magazine_checks._records_check(legacy_legacy)
    assert check.status == "fail"
    assert "malformed record" in check.detail
