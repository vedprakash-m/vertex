from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil

import pytest
import yaml

from src.commands.doctor_checks import magazine_checks
from src.commands.doctor_checks.magazine_checks import run_magazine_doctor
from src.commands.doctor_checks import (
    MAGAZINE_DOCTOR_CHECKS,
    MAGAZINE_DOCTOR_REGISTRY_ENTRY,
)
from src.core.ledger.source_refs import OperatorAssertionRef
from src.core.magazine.digest import packet_digest
from src.core.magazine.models import PageIdentity
from src.core.magazine.archive import ArchiveRevision
from src.core.magazine.packets import (
    Attestation,
    Packet,
    append_attestation,
    append_packet,
)
from src.core.magazine.approvals import OwnerApproval, append_owner_approval
from src.core.magazine.replies import (
    ReplyExcerpt,
    ReplyRecord,
    append_reply,
    append_reply_excerpt,
)
from src.core.magazine.receipts import (
    IntentOperation,
    ObservationOutcome,
    SaveIntent,
    close_intent,
    record_intent,
)
from src.core.magazine.store import load_edition, load_plan, resolve_issue


FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "magazine"
NOW = datetime(2027, 3, 1, 12, tzinfo=timezone.utc)
PAGE = PageIdentity(
    site="https://acme.invalid",
    list_id="site-pages",
    item_id="page-1",
    file_name="Example.aspx",
)
RECORDED = OperatorAssertionRef(
    asserted_by="person_a",
    asserted_at=NOW - timedelta(days=40),
    context="Owner confirmed.",
)


def test_doctor_registry_entry_matches_public_runner() -> None:
    assert MAGAZINE_DOCTOR_REGISTRY_ENTRY == ("magazine", run_magazine_doctor)
    assert "Magazine References" in MAGAZINE_DOCTOR_CHECKS
    assert "Magazine Metrics" in MAGAZINE_DOCTOR_CHECKS


@pytest.fixture
def program_roots(tmp_path: Path) -> tuple[Path, Path]:
    programs_root = tmp_path / "programs"
    shutil.copytree(FIXTURE_ROOT / "acme", programs_root / "acme")
    return programs_root, tmp_path / "editions"


def _report_check(report, label: str):
    return next(check for check in report.checks if check.label == label)


def _make_setup_valid(program_root: Path) -> None:
    path = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "edition.yaml"
    )
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    payload["audiences"][0]["distribution_list"] = "audience@example.invalid"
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


def _populate_current_attestations(program_root: Path) -> None:
    edition = load_edition(program_root, "acme_wins")
    plan = load_plan(program_root, "acme_wins", 1)
    issue = resolve_issue(program_root, edition, plan)
    issue_root = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
    )
    for index, resolved in enumerate(issue.items):
        packet = Packet(
            packet_id=f"packet-{index}",
            program_id="acme",
            edition_id="acme_wins",
            issue=1,
            item_id=resolved.item.id,
            item_revision=resolved.item.revision,
            owner_entity_id=resolved.owner.entity_id,
            digest=packet_digest(
                resolved,
                resolved.placement,
                evidence_labels=edition.evidence_labels,
                tiles=plan.tiles,
            ),
            resolved_item=resolved,
            created_at=NOW - timedelta(days=1),
        )
        append_packet(issue_root / "packets.jsonl", packet)
        append_attestation(
            issue_root / "attestations.jsonl",
            Attestation(
                packet_id=packet.packet_id,
                item_id=packet.item_id,
                digest=packet.digest,
                attester_entity_id=packet.owner_entity_id,
                verdict="yes",
                recorded=RECORDED,
            ),
        )
        reply = ReplyRecord(
            reply_id=f"reply-{index}",
            code=f"A{index}-aaaaaa",
            packet_id=packet.packet_id,
            item_id=packet.item_id,
            item_revision=packet.item_revision,
            digest=packet.digest,
            owner_entity_id=packet.owner_entity_id,
            verdict="yes",
            sender=f"owner-{index}@example.test",
            sender_not_owner=False,
            received_at=NOW - timedelta(hours=2),
            message_id=f"message-{index}",
            recorded_at=NOW - timedelta(hours=1),
        )
        append_reply(issue_root / "replies.jsonl", reply)
        append_reply_excerpt(
            issue_root / "reply_excerpts.jsonl",
            ReplyExcerpt(reply.reply_id, "Approved."),
        )
        append_owner_approval(
            issue_root / "approvals.jsonl",
            OwnerApproval(
                approval_id=f"approval-{index}",
                item_id=packet.item_id,
                item_revision=packet.item_revision,
                digest=packet.digest,
                reply_id=reply.reply_id,
                approved_by_os_principal=r"ACME\ved",
                approved_at=NOW - timedelta(minutes=30),
                rejected_reply_ids=(),
            ),
        )


def test_reference_and_attestation_checks_use_resolved_current_state(
    program_roots: tuple[Path, Path],
) -> None:
    programs_root, editions_root = program_roots
    _populate_current_attestations(programs_root / "acme")

    report = run_magazine_doctor(
        program_id="acme",
        programs_root=programs_root,
        editions_root=editions_root,
        now=NOW,
    )

    assert _report_check(report, "Magazine References").status == "ok"
    assert _report_check(report, "Magazine Attestations").status == "ok"

    featured = programs_root / "acme" / "magazine" / "items" / "itm-featured.yaml"
    featured.write_text(
        featured.read_text(encoding="utf-8").replace(
            "A review workflow now produces a useful starting point.",
            "A changed review workflow produces a useful starting point.",
        ),
        encoding="utf-8",
    )
    stale = run_magazine_doctor(
        program_id="acme",
        programs_root=programs_root,
        editions_root=editions_root,
        now=NOW,
    )
    assert _report_check(stale, "Magazine Attestations").status == "warn"
    assert "stale" in _report_check(stale, "Magazine Attestations").detail


def test_attestation_check_reports_missing_no_and_malformed(
    program_roots: tuple[Path, Path],
) -> None:
    programs_root, editions_root = program_roots
    missing = run_magazine_doctor(
        program_id="acme",
        programs_root=programs_root,
        editions_root=editions_root,
        now=NOW,
    )
    assert "packet is missing" in _report_check(
        missing, "Magazine Attestations"
    ).detail

    _populate_current_attestations(programs_root / "acme")
    issue_root = (
        programs_root
        / "acme"
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
    )
    packet_lines = (issue_root / "packets.jsonl").read_text(encoding="utf-8").splitlines()
    latest_packet_payload = json.loads(packet_lines[-1])
    if latest_packet_payload["schema_version"] == "3.0":
        append_reply(
            issue_root / "replies.jsonl",
            ReplyRecord(
                reply_id="reply-rejected",
                code="R1-aaaaaa",
                packet_id=latest_packet_payload["packet_id"],
                item_id=latest_packet_payload["item_id"],
                item_revision=latest_packet_payload["item_revision"],
                digest=latest_packet_payload["digest"],
                owner_entity_id=latest_packet_payload["owner_entity_id"],
                verdict="no",
                sender="owner-rejected@example.test",
                sender_not_owner=False,
                received_at=NOW,
                message_id="message-rejected",
                recorded_at=NOW,
            ),
        )
        expected = "current yes reply is missing"
    else:
        append_attestation(
            issue_root / "attestations.jsonl",
            Attestation(
                packet_id=latest_packet_payload["packet_id"],
                item_id=latest_packet_payload["item_id"],
                digest=latest_packet_payload["digest"],
                attester_entity_id=latest_packet_payload["owner_entity_id"],
                verdict="no",
                recorded=RECORDED,
            ),
        )
        expected = "latest verdict is 'no'"
    rejected = run_magazine_doctor(
        program_id="acme",
        programs_root=programs_root,
        editions_root=editions_root,
        now=NOW,
    )
    assert expected in _report_check(
        rejected, "Magazine Attestations"
    ).detail

    (issue_root / "packets.jsonl").write_text("[]\n", encoding="utf-8")
    malformed = run_magazine_doctor(
        program_id="acme",
        programs_root=programs_root,
        editions_root=editions_root,
        now=NOW,
    )
    assert "Invalid JSONL record" in _report_check(
        malformed, "Magazine Attestations"
    ).detail


def test_attestation_check_reports_packet_without_required_approval(
    program_roots: tuple[Path, Path],
) -> None:
    programs_root, editions_root = program_roots
    _populate_current_attestations(programs_root / "acme")
    evidence = (
        programs_root
        / "acme"
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
        / "packets.jsonl"
    )
    packet_schema = json.loads(
        evidence.read_text(encoding="utf-8").splitlines()[0]
    )["schema_version"]
    evidence = evidence.with_name(
        "approvals.jsonl" if packet_schema == "3.0" else "attestations.jsonl"
    )
    evidence.unlink()

    report = run_magazine_doctor(
        program_id="acme",
        programs_root=programs_root,
        editions_root=editions_root,
        now=NOW,
    )

    expected = (
        "approval is missing"
        if packet_schema == "3.0"
        else "attestation is missing or stale"
    )
    assert expected in _report_check(
        report, "Magazine Attestations"
    ).detail


def test_attestation_check_refuses_legacy_raw_packet(
    program_roots: tuple[Path, Path],
) -> None:
    programs_root, editions_root = program_roots
    _populate_current_attestations(programs_root / "acme")
    packets = (
        programs_root
        / "acme"
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
        / "packets.jsonl"
    )
    payload = json.loads(packets.read_text(encoding="utf-8").splitlines()[0])
    if payload["schema_version"] != "3.0":
        pytest.skip("Strict packet 3.0 refusal is supplied by approved AUTH 35fba198.")
    payload["schema_version"] = "1.0"
    packets.write_text(json.dumps(payload) + "\n", encoding="utf-8")

    report = run_magazine_doctor(
        program_id="acme",
        programs_root=programs_root,
        editions_root=editions_root,
        now=NOW,
    )
    assert "Unsupported packet schema_version" in _report_check(
        report, "Magazine Attestations"
    ).detail


def test_reference_errors_are_reported_without_blocking_other_checks(
    program_roots: tuple[Path, Path],
) -> None:
    programs_root, editions_root = program_roots
    featured = programs_root / "acme" / "magazine" / "items" / "itm-featured.yaml"
    featured.write_text(
        featured.read_text(encoding="utf-8").replace(
            "owner: person:person_a",
            "owner: person:missing",
        ),
        encoding="utf-8",
    )

    report = run_magazine_doctor(
        program_id="acme",
        programs_root=programs_root,
        editions_root=editions_root,
        now=NOW,
    )

    assert _report_check(report, "Magazine References").status == "fail"
    assert _report_check(report, "Magazine Archives").status == "ok"
    invalid = (
        programs_root
        / "acme"
        / "magazine"
        / "editions"
        / "invalid"
        / "edition.yaml"
    )
    invalid.parent.mkdir(parents=True)
    invalid.write_text("[]\n", encoding="utf-8")
    invalid_report = run_magazine_doctor(
        program_id="acme",
        programs_root=programs_root,
        editions_root=editions_root,
        now=NOW,
    )
    assert "invalid" in _report_check(
        invalid_report, "Magazine References"
    ).detail


def test_program_without_magazine_is_informational(tmp_path: Path) -> None:
    (tmp_path / "programs" / "acme").mkdir(parents=True)
    report = run_magazine_doctor(
        program_id="acme",
        programs_root=tmp_path / "programs",
        now=NOW,
    )
    assert {check.status for check in report.checks} == {"info"}
    with pytest.raises(ValueError, match="UTC offset"):
        run_magazine_doctor(
            program_id="acme",
            programs_root=tmp_path / "programs",
            now=NOW.replace(tzinfo=None),
        )


def test_archive_check_fails_corrupt_but_ignores_tombstone(
    program_roots: tuple[Path, Path],
) -> None:
    programs_root, editions_root = program_roots
    revision = (
        programs_root
        / "acme"
        / "magazine"
        / "archive"
        / "acme_wins"
        / "issue_001"
        / "arev_1"
    )
    revision.mkdir(parents=True)
    (revision / "manifest.json").write_text("{not-json", encoding="utf-8")

    report = run_magazine_doctor(
        program_id="acme",
        programs_root=programs_root,
        editions_root=editions_root,
        now=NOW,
    )
    assert _report_check(report, "Magazine Archives").status == "fail"

    (revision / "tombstone.json").write_text(
        json.dumps({"schema_version": "1.0", "state": "withdrawn"}),
        encoding="utf-8",
    )
    withdrawn = run_magazine_doctor(
        program_id="acme",
        programs_root=programs_root,
        editions_root=editions_root,
        now=NOW,
    )
    assert _report_check(withdrawn, "Magazine Archives").status == "ok"


def test_archive_manifest_and_missing_release_are_corrupt(
    program_roots: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    programs_root, editions_root = program_roots
    program_root = programs_root / "acme"
    revision = _fake_release(program_root)
    manifest = json.loads((revision.path / "manifest.json").read_text(encoding="utf-8"))
    manifest["publisher_approval"]["recorded"]["asserted_at"] = 4
    (revision.path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setattr(magazine_checks, "load_release", lambda *_args: revision)
    monkeypatch.setattr(magazine_checks, "verify_release", lambda _revision: True)
    report = run_magazine_doctor(
        program_id="acme",
        programs_root=programs_root,
        editions_root=editions_root,
        now=NOW,
    )
    assert _report_check(report, "Magazine Archives").status == "fail"

    monkeypatch.setattr(magazine_checks, "load_release", lambda *_args: None)
    missing = run_magazine_doctor(
        program_id="acme",
        programs_root=programs_root,
        editions_root=editions_root,
        now=NOW,
    )
    assert _report_check(missing, "Magazine Archives").status == "fail"


def test_archive_accepts_operator_assertion_as_publisher_approval(
    program_roots: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    programs_root, editions_root = program_roots
    program_root = programs_root / "acme"
    revision = _fake_release(program_root)
    manifest_path = revision.path / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["publisher_approval"] = {
        "ref_type": "operator_assertion",
        "asserted_at": (NOW - timedelta(days=1)).isoformat(),
    }
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setattr(magazine_checks, "load_release", lambda *_args: revision)
    monkeypatch.setattr(magazine_checks, "verify_release", lambda _revision: True)

    report = run_magazine_doctor(
        program_id="acme",
        programs_root=programs_root,
        editions_root=editions_root,
        now=NOW,
    )

    assert _report_check(report, "Magazine Archives").status == "ok"


def test_release_without_issue_inputs_is_a_delivery_failure(
    program_roots: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    programs_root, editions_root = program_roots
    program_root = programs_root / "acme"
    revision = _fake_release(program_root)
    revision = replace(
        revision,
        issue=2,
        path=(
            program_root
            / "magazine"
            / "archive"
            / "acme_wins"
            / "issue_002"
            / "arev_1"
        ),
    )
    revision.path.mkdir(parents=True)
    (revision.path / "manifest.json").write_text(
        (program_root / "magazine" / "archive" / "acme_wins" / "issue_001" / "arev_1" / "manifest.json")
        .read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    monkeypatch.setattr(magazine_checks, "load_release", lambda *_args: revision)
    monkeypatch.setattr(magazine_checks, "verify_release", lambda _revision: True)

    report = run_magazine_doctor(
        program_id="acme",
        programs_root=programs_root,
        editions_root=editions_root,
        now=NOW,
    )

    assert "issue inputs are missing" in _report_check(
        report, "Magazine Publish Receipts"
    ).detail


def _fake_release(program_root: Path) -> ArchiveRevision:
    revision_path = (
        program_root
        / "magazine"
        / "archive"
        / "acme_wins"
        / "issue_001"
        / "arev_1"
    )
    revision_path.mkdir(parents=True, exist_ok=True)
    (revision_path / "manifest.json").write_text(
        json.dumps(
            {
                "archive_digest": "a" * 64,
                "publisher_approval": {
                    "recorded": {
                        "asserted_at": (NOW - timedelta(days=40)).isoformat(),
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    return ArchiveRevision(
        edition_id="acme_wins",
        issue=1,
        arev=1,
        path=revision_path,
        archive_digest="a" * 64,
    )


def _receipt_payload(
    *,
    mode: str,
    result: str,
    observed_at: datetime,
    archive_digest: str = "a" * 64,
    observation_id: str,
) -> dict[str, object]:
    return {
        "schema_version": "1.0",
        "mode": mode,
        "observation_id": observation_id,
        "observed_at": observed_at.isoformat(),
        "page": {
            "site": PAGE.site,
            "list_id": PAGE.list_id,
            "item_id": PAGE.item_id,
            "file_name": PAGE.file_name,
        },
        "page_version": "1.0",
        "result": result,
        "render_digest": "r" * 64,
        "archive_digest": archive_digest,
        "audience_id": "engineering",
        "publish_observation_id": "publish-1" if mode == "send" else None,
        "active_minutes": None,
        "recorded": {
            "ref_type": "operator_assertion",
            "asserted_by": "person_a",
            "asserted_at": observed_at.isoformat(),
            "context": "Recorded for doctor test.",
            "vault_hash": None,
            "principal": "operator",
            "machine": "host",
            "session": "session",
        },
    }


def _record_test_intent(path: Path, intent_id: str, expires_at: datetime) -> SaveIntent:
    intent = SaveIntent(
        schema_version="2.0",
        intent_id=intent_id,
        operation=IntentOperation.SAVE,
        principal="operator",
        created_at=expires_at - timedelta(hours=1),
        expires_at=expires_at,
        page=PAGE,
        pin_epoch=1,
        expected_version="1.0",
        layout_fingerprint="b" * 64,
        payload_fingerprint="c" * 64,
        render_digest="d" * 64,
        recorded=RECORDED,
    )
    return record_intent(path, intent)


def test_receipt_age_checks_report_missing_publish_send_unknown_and_missing_metrics(
    program_roots: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    programs_root, editions_root = program_roots
    program_root = programs_root / "acme"
    revision = _fake_release(program_root)
    monkeypatch.setattr(magazine_checks, "load_release", lambda *_args: revision)
    monkeypatch.setattr(magazine_checks, "verify_release", lambda _revision: True)

    issue_root = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
    )
    no_publish = run_magazine_doctor(
        program_id="acme",
        programs_root=programs_root,
        editions_root=editions_root,
        now=NOW,
    )
    assert _report_check(no_publish, "Magazine Publish Receipts").status == "warn"

    receipts = issue_root / "receipts.jsonl"
    observed = NOW - timedelta(days=36)
    payloads = [
        _receipt_payload(
            mode="publish",
            result="match",
            observed_at=observed,
            observation_id="publish-1",
        ),
        _receipt_payload(
            mode="send",
            result="unknown",
            observed_at=observed + timedelta(hours=1),
            observation_id="send-1",
        ),
    ]
    receipts.write_text(
        "".join(json.dumps(payload, sort_keys=True) + "\n" for payload in payloads),
        encoding="utf-8",
    )
    with_receipts = run_magazine_doctor(
        program_id="acme",
        programs_root=programs_root,
        editions_root=editions_root,
        now=NOW,
    )

    assert _report_check(with_receipts, "Magazine Publish Receipts").status == "ok"
    assert _report_check(with_receipts, "Magazine Send State").status == "warn"
    assert _report_check(with_receipts, "Magazine Metrics").status == "warn"

    failed_publish = _receipt_payload(
        mode="publish",
        result="fail",
        observed_at=observed + timedelta(hours=2),
        observation_id="publish-2",
    )
    with receipts.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(failed_publish) + "\n")
    latest_failed = run_magazine_doctor(
        program_id="acme",
        programs_root=programs_root,
        editions_root=editions_root,
        now=NOW,
    )
    assert _report_check(
        latest_failed, "Magazine Publish Receipts"
    ).status == "warn"


def test_malformed_receipts_are_a_delivery_failure(
    program_roots: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    programs_root, editions_root = program_roots
    program_root = programs_root / "acme"
    revision = _fake_release(program_root)
    monkeypatch.setattr(magazine_checks, "load_release", lambda *_args: revision)
    monkeypatch.setattr(magazine_checks, "verify_release", lambda _revision: True)
    receipts = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
        / "receipts.jsonl"
    )
    receipts.write_text("[]\n", encoding="utf-8")

    report = run_magazine_doctor(
        program_id="acme",
        programs_root=programs_root,
        editions_root=editions_root,
        now=NOW,
    )

    assert _report_check(report, "Magazine Publish Receipts").status == "fail"
    assert _report_check(report, "Magazine Metrics").status == "fail"


def test_malformed_metrics_and_naive_confirmation_are_failures(
    program_roots: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    programs_root, editions_root = program_roots
    program_root = programs_root / "acme"
    revision = _fake_release(program_root)
    manifest_path = revision.path / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["publisher_approval"]["recorded"]["asserted_at"] = (
        NOW - timedelta(days=40)
    ).replace(tzinfo=None).isoformat()
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setattr(magazine_checks, "load_release", lambda *_args: revision)
    monkeypatch.setattr(magazine_checks, "verify_release", lambda _revision: True)

    naive = run_magazine_doctor(
        program_id="acme",
        programs_root=programs_root,
        editions_root=editions_root,
        now=NOW,
    )
    assert _report_check(naive, "Magazine Archives").status == "fail"

    manifest["publisher_approval"]["recorded"]["asserted_at"] = (
        NOW - timedelta(days=40)
    ).isoformat()
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    issue_root = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
    )
    (issue_root / "receipts.jsonl").write_text(
        json.dumps(
            _receipt_payload(
                mode="publish",
                result="match",
                observed_at=NOW - timedelta(days=36),
                observation_id="publish-1",
            )
        )
        + "\n",
        encoding="utf-8",
    )
    (issue_root / "metrics.jsonl").write_text("[]\n", encoding="utf-8")
    malformed_metrics = run_magazine_doctor(
        program_id="acme",
        programs_root=programs_root,
        editions_root=editions_root,
        now=NOW,
    )
    assert _report_check(
        malformed_metrics, "Magazine Publish Receipts"
    ).status == "ok"
    assert _report_check(
        malformed_metrics, "Magazine Metrics"
    ).status == "fail"


def test_edition_id_collision_is_reported(
    program_roots: tuple[Path, Path],
) -> None:
    programs_root, editions_root = program_roots
    editions_root.mkdir(parents=True)
    (editions_root / "acme_wins.yaml").write_text("edition_id: acme_wins\n", encoding="utf-8")

    report = run_magazine_doctor(
        program_id="acme",
        programs_root=programs_root,
        editions_root=editions_root,
        now=NOW,
    )

    collision = _report_check(report, "Magazine Edition IDs")
    assert collision.status == "fail"
    assert "acme_wins" in collision.detail


def test_intent_check_reports_open_and_expired_operations(
    program_roots: tuple[Path, Path],
) -> None:
    programs_root, editions_root = program_roots
    issue_root = (
        programs_root
        / "acme"
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
    )
    _record_test_intent(
        issue_root / "receipts.jsonl",
        "intent-save-1",
        NOW - timedelta(hours=1),
    )

    report = run_magazine_doctor(
        program_id="acme",
        programs_root=programs_root,
        editions_root=editions_root,
        now=NOW,
    )

    check = _report_check(report, "Magazine Intents")
    assert check.status == "fail"
    assert "intent-save-1" in check.detail
    assert "expired" in check.detail.casefold()


def test_retention_check_reports_old_excerpts_packets_and_browser_outputs(
    program_roots: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    programs_root, editions_root = program_roots
    issue_root = (
        programs_root
        / "acme"
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
    )
    excerpts = issue_root / "reply_excerpts.jsonl"
    packet = issue_root / "packets" / "owner.eml"
    browser = issue_root / "browser" / "downloads" / "draft.json"
    packet.parent.mkdir()
    browser.parent.mkdir(parents=True)
    (issue_root / "receipts.jsonl").unlink(missing_ok=True)
    for path in (excerpts, packet, browser):
        path.write_text("old\n", encoding="utf-8")
    excerpt_time = (NOW - timedelta(days=15)).timestamp()
    artifact_time = (NOW - timedelta(days=91)).timestamp()
    os.utime(excerpts, (excerpt_time, excerpt_time))
    os.utime(packet, (artifact_time, artifact_time))
    os.utime(browser, (artifact_time, artifact_time))
    monkeypatch.setattr(
        "src.commands.doctor_checks.magazine_checks._birth_time",
        lambda path: datetime.fromtimestamp(
            path.stat().st_mtime, tz=timezone.utc
        ),
    )

    report = run_magazine_doctor(
        program_id="acme",
        programs_root=programs_root,
        editions_root=editions_root,
        now=NOW,
    )

    check = _report_check(report, "Magazine Retention")
    assert check.status == "warn"
    assert "reply_excerpts.jsonl" in check.detail
    assert "owner.eml" in check.detail
    assert "draft.json" in check.detail


def test_intent_check_handles_open_closed_and_malformed_rows(
    program_roots: tuple[Path, Path],
) -> None:
    programs_root, editions_root = program_roots
    issue_root = (
        programs_root
        / "acme"
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
    )
    receipts = issue_root / "receipts.jsonl"
    _record_test_intent(receipts, "intent-open", NOW + timedelta(hours=1))
    open_report = run_magazine_doctor(
        program_id="acme",
        programs_root=programs_root,
        editions_root=editions_root,
        now=NOW,
    )
    assert _report_check(open_report, "Magazine Intents").status == "warn"

    close_intent(
        receipts,
        intent_id="intent-open",
        observation_id="observation-close",
        outcome=ObservationOutcome.NO_CHANGE,
        observed_at=NOW,
        page=PAGE,
        page_version="1.0",
        payload_fingerprint="c" * 64,
        layout_fingerprint="b" * 64,
        render_digest="d" * 64,
        recorded=RECORDED,
    )
    closed_report = run_magazine_doctor(
        program_id="acme",
        programs_root=programs_root,
        editions_root=editions_root,
        now=NOW,
    )
    assert _report_check(closed_report, "Magazine Intents").status == "ok"

    receipts.write_text("[]\n", encoding="utf-8")
    malformed_report = run_magazine_doctor(
        program_id="acme",
        programs_root=programs_root,
        editions_root=editions_root,
        now=NOW,
    )
    assert _report_check(malformed_report, "Magazine Intents").status == "fail"


def test_setup_and_retention_checks_report_clean_fixture(
    program_roots: tuple[Path, Path],
) -> None:
    programs_root, editions_root = program_roots
    _make_setup_valid(programs_root / "acme")

    report = run_magazine_doctor(
        program_id="acme",
        programs_root=programs_root,
        editions_root=editions_root,
        now=NOW,
    )

    assert _report_check(report, "Magazine Setup").status == "ok"
    assert _report_check(report, "Magazine Retention").status == "ok"
