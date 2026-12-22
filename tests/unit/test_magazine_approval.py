from __future__ import annotations

import json
import shutil
import subprocess
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from email import policy
from email.parser import BytesParser
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import portalocker
import pytest
import yaml

import src.core.magazine.approval as approval
from src.commands import magazine_reads
from src.core.ledger.source_refs import OperatorAssertionRef
from src.core.magazine.approvals import (
    OwnerApproval,
    append_owner_approval,
    load_owner_approvals,
)
from src.core.magazine.bundle import DRAFT_VISIBILITY_ANSWER
from src.core.magazine.models import GateResult, PageIdentity
from src.core.magazine.normalize import PageObservation, project_expected
from src.core.magazine.packets import (
    generate_packets,
    latest_packet,
)
from src.core.magazine.receipts import (
    IntentOperation,
    SaveIntent,
    ObservationOutcome,
    close_intent,
    latest_receipt,
    load_intents,
    load_receipts,
    record_check,
    record_draft,
    record_intent,
    record_pin,
    record_publish,
)
from src.core.magazine.reads import record_save_observation
from src.core.magazine.replies import (
    ReplyExcerpt,
    ReplyRecord,
    append_reply,
    append_reply_excerpt,
    load_replies,
    load_reply_excerpts,
)
from src.core.magazine.store import load_edition, load_plan, resolve_issue

FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "magazine"
_RECORDED = OperatorAssertionRef(
    asserted_by="operator",
    asserted_at=datetime(2026, 11, 3, 12, tzinfo=timezone.utc),
    context="Approved in a terminal.",
    principal="EXAMPLE\\operator",
    machine="example-host",
    session="session-1",
)
_VERIFY_ADO_REVISIONS = approval._verify_ado_revisions


def test_owner_approval_duplicate_releases_lock_before_handle_close(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
) -> None:
    path = tmp_path / "approvals.jsonl"
    first = OwnerApproval("approval-1", "item-1", 1, "a" * 64, "reply-1",
                          "EXAMPLE\\operator", _RECORDED.asserted_at, ())
    second = replace(first, approval_id="approval-2", reply_id="reply-2")
    assert append_owner_approval(path, first)
    assert append_owner_approval(path, second)
    real_unlock = portalocker.unlock
    outcomes: list[str] = []

    def unlock(handle) -> None:
        try:
            real_unlock(handle)
        except OSError as error:
            outcomes.append(str(error))
            raise
        assert not handle.closed
        child = subprocess.run(
            [sys.executable, "-c",
             ("import portalocker,sys; lock=portalocker.Lock(sys.argv[1],mode='r+',timeout=0); "
              "lock.acquire(); lock.release()"),
             str(path)],
            capture_output=True, text=True, check=False,
        )
        outcomes.append(child.stderr)
        assert child.returncode == 0, child.stderr

    monkeypatch.setattr("portalocker.portalocker.unlock", unlock)
    assert not append_owner_approval(path, first)
    assert outcomes == [""]
    assert "suppressed error while releasing lock" not in caplog.text


@pytest.fixture(autouse=True)
def _avoid_external_ado_release_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    approve_release = approval.approve_release
    monkeypatch.setattr(
        approval,
        "approve_release",
        lambda program_root, **kwargs: _approve_release_with_v3_receipts(
            approve_release, program_root, **kwargs
        ),
    )
    monkeypatch.setattr(
        approval,
        "_verify_ado_revisions",
        lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr(
        approval,
        "_utcnow",
        lambda: datetime(2026, 11, 3, 14, 31, tzinfo=timezone.utc),
    )


def _approve_release_with_v3_receipts(
    approve_release,
    program_root: Path,
    **kwargs,
) -> object:
    path = _issue_root(program_root) / "receipts.jsonl"
    rows = (
        [
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        if path.is_file()
        else []
    )
    migrated = []
    for row in rows:
        if row.get("schema_version") == "3.0":
            migrated.append(row)
            continue
        mode = str(row["mode"])
        payload: dict[str, object] = {
            "schema_version": "3.0",
            "record_type": "observation",
            "kind": mode,
            "observed_at": row["observed_at"],
            "pin_epoch": row["pin_epoch"],
            "result": row["outcome"],
            "reasons": [],
            "target": row["page"],
            "version": row.get("page_version"),
            "render_digest": row.get("render_digest"),
            "recorded": row.get("recorded"),
        }
        if mode == "draft":
            payload.update(
                {
                    "intent_id": row.get("intent_id")
                    or str(row["observation_id"]),
                    "outcome": row["outcome"],
                    "field_hashes": {},
                    "projection_match": row["outcome"] == "match",
                    "download_sha256": row.get("render_digest")
                    or "0" * 64,
                    "checked_out": False,
                }
            )
        else:
            payload["read_id"] = row["observation_id"]
        migrated.append(payload)
    if path.is_file():
        path.write_text(
            "".join(json.dumps(row) + "\n" for row in migrated),
            encoding="utf-8",
        )
    return approve_release(program_root, **kwargs)


def _copy_program(tmp_path: Path) -> Path:
    program_root = tmp_path / "programs" / "acme"
    shutil.copytree(FIXTURE_ROOT / "acme", program_root)
    (program_root / "people_directory.yaml").write_text(
        "schema_version: \"1.0\"\n"
        "people:\n"
        "  - entity_id: person_a\n"
        "    display_name: Person A\n"
        "    aliases: [person_a]\n"
        "    email: person-a@example.test\n"
        "  - entity_id: person_b\n"
        "    display_name: Person B\n"
        "    aliases: [person_b]\n"
        "    email: person-b@example.test\n",
        encoding="utf-8",
    )
    return program_root


def _packet_email() -> dict[str, str]:
    return {
        "subject": "Review Acme issue {issue}",
        "from_display_name": "Newsletter Operator",
        "from_email": "operator@example.test",
        "intro": "Review these items.",
        "instructions": "Reply with the code and Yes, Edit <changes>, or No.",
        "closing": "Thank you.",
    }


def _page() -> PageIdentity:
    return PageIdentity(
        site="https://example.test/sites/acme",
        list_id="site-pages",
        item_id="42",
        file_name="Acme-Issue-001.aspx",
    )


def _observation(
    observation_id: str,
    *,
    observed_at: datetime,
    page_version: str = "3.0",
    publication: dict[str, object] | None = None,
) -> PageObservation:
    return PageObservation(
        observation_id=observation_id,
        observed_at=observed_at,
        page=_page(),
        page_version=page_version,
        has_newer_draft=False,
        publication=publication or {},
        canvas=approval_project(),
        analytics={},
    )


def approval_project():
    from src.core.magazine.normalize import Projection

    return Projection(
        title="Example",
        topic="Example",
        description="Example",
        banner_url="https://example.test/banner.png",
        banner_alt="Example",
        sections=(),
    )


def _issue_root(program_root: Path) -> Path:
    return (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
    )


def _prepare_save(program_root: Path) -> tuple[tuple[object, ...], object]:
    edition = load_edition(program_root, "acme_wins")
    plan = load_plan(program_root, "acme_wins", 1)
    resolved = resolve_issue(program_root, edition, plan)
    packets = generate_packets(
        program_root,
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        resolved_items=resolved.items,
        packet_email=_packet_email(),
        now=datetime(2026, 11, 1, 12, tzinfo=timezone.utc),
        evidence_labels=edition.evidence_labels,
    )
    replies = []
    for index, packet in enumerate(packets):
        sender_not_owner = index == 0
        sender = (
            "forwarded@example.test"
            if sender_not_owner
            else "person-a@example.test"
            if packet.owner_entity_id == "person_a"
            else "person-b@example.test"
        )
        replies.append(
            ReplyRecord(
                reply_id=f"rpl-{index + 1}",
                code=packet.reply_code,
                packet_id=packet.packet_id,
                item_id=packet.item_id,
                item_revision=packet.item_revision,
                digest=packet.digest,
                owner_entity_id=packet.owner_entity_id,
                verdict="yes",
                sender=sender,
                sender_not_owner=sender_not_owner,
                received_at=datetime(
                    2026, 11, 2, 12, index, tzinfo=timezone.utc
                ),
                message_id=f"message-{index}",
                recorded_at=datetime(
                    2026, 11, 2, 12, 1, index, tzinfo=timezone.utc
                ),
            )
        )
    issue_root = _issue_root(program_root)
    for reply in replies:
        append_reply(issue_root / "replies.jsonl", reply)
        append_reply_excerpt(
            issue_root / "reply_excerpts.jsonl",
            ReplyExcerpt(reply.reply_id, f"Yes for {reply.item_id}."),
        )
    record_pin(
        issue_root / "receipts.jsonl",
        _observation(
            "pin-1",
            observed_at=datetime(2026, 11, 2, 12, tzinfo=timezone.utc),
        ),
        expected_page=_page(),
        recorded=_RECORDED,
    )
    return packets, resolved


def _save_prompt(question: str) -> str:
    if "Reject reply row numbers" in question:
        return "none"
    if "Is this you" in question:
        return "yes"
    if "Type issue number" in question:
        return "1"
    if "draft visibility approval" in question:
        return DRAFT_VISIBILITY_ANSWER
    if "Page access matches" in question or "Recipient list matches" in question:
        return "yes"
    raise AssertionError(f"Unexpected prompt: {question}")


def _approve_save(
    program_root: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    intents: list[dict[str, object]] = []
    monkeypatch.setattr(
        approval,
        "_operator_assertion",
        lambda action, context: replace(
            _RECORDED,
            context=context,
        ),
    )
    monkeypatch.setattr(
        approval,
        "_new_save_intent",
        lambda **_kwargs: object(),
    )
    monkeypatch.setattr(
        approval,
        "_record_save_intent",
        lambda **kwargs: intents.append(kwargs) or object(),
    )
    monkeypatch.setattr(
        approval,
        "_issue_save_bytes",
        lambda **kwargs: b"// intent-bound save bundle\n",
    )
    result = approval.approve_save(
        program_root,
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        is_tty=lambda: True,
        prompt=_save_prompt,
    )
    return result, intents


def _approve_save_with_receipts(
    program_root: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    new_save_intent = approval._new_save_intent

    def bound_save_intent(**kwargs):
        expected = kwargs["expected"]
        return new_save_intent(
            **{
                **kwargs,
                "expected": replace(
                    expected,
                    layout_fingerprint="a" * 64,
                ),
            }
        )

    monkeypatch.setattr(
        approval,
        "_operator_assertion",
        lambda action, context: replace(
            _RECORDED,
            asserted_at=approval.datetime.now(timezone.utc),
            context=context,
        ),
    )
    monkeypatch.setattr(approval, "_new_save_intent", bound_save_intent)
    monkeypatch.setattr(
        approval,
        "_issue_save_bytes",
        lambda **kwargs: b"// intent-bound save bundle\n",
    )
    return approval.approve_save(
        program_root,
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        is_tty=lambda: True,
        prompt=_save_prompt,
    )


@pytest.mark.parametrize("scenario", ("raw", "provider", "canvas", "description", "tampered", "missing"))
def test_approval_bundle_without_revision_records_changed_description_and_body(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scenario: str,
) -> None:
    from src.core.magazine.canvas import predicted_canvas_hash

    program_root = _copy_program(tmp_path)
    _prepare_save(program_root)
    issue_root = _issue_root(program_root)
    receipts = issue_root / "receipts.jsonl"
    pin = json.loads(receipts.read_text(encoding="utf-8").splitlines()[0])
    old_hashes = {key: sha256(value.encode()).hexdigest() for key, value in {
        "title": "old title", "topic": "", "banner": "/old.png",
        "description": "old description", "canvas": "old body", "layout": "live layout",
    }.items()}
    pin.update({
        "schema_version": "3.0", "record_type": "observation", "kind": "pin",
        "read_id": "pin-1", "pin_epoch": 1, "version": "3.0",
        "result": "match", "reasons": [], "layout_fingerprint": old_hashes["layout"],
        "field_hashes": old_hashes, "signed_in": {"id": "17", "login": "account@example.test",
        "email": "account@example.test"}, "checked_out": False,
    })
    receipts.write_text(json.dumps(pin) + "\n", encoding="utf-8")
    monkeypatch.setattr(approval, "_operator_assertion", lambda action, context: replace(
        _RECORDED, asserted_at=approval.datetime.now(UTC), context=context,
    ))
    result = approval.approve_save(
        program_root, program_id="acme", edition_id="acme_wins", issue=1,
        is_tty=lambda: True, prompt=_save_prompt,
    )
    assert not list((issue_root / "render").glob("rev_*"))
    script_path = Path(result["bundle_path"])
    script = script_path.read_text(encoding="utf-8")
    payload = json.loads(next(line.removeprefix("const PAYLOAD = ").removesuffix(";")
                             for line in script.splitlines() if line.startswith("const PAYLOAD = ")))
    intent = next(json.loads(line) for line in receipts.read_text(encoding="utf-8").splitlines()
                  if json.loads(line).get("record_type") == "intent")
    assert intent["field_hashes"] == old_hashes
    assert set(payload) == {"Title", "CanvasContent1", "LayoutWebpartsContent"}
    assert payload["LayoutWebpartsContent"] == "[]"
    assert payload["CanvasContent1"] != "old body"
    monkeypatch.setattr(magazine_reads, "PROGRAMS_ROOT", program_root.parent)
    canvas = sha256(payload["CanvasContent1"].encode()).hexdigest()
    if scenario == "provider":
        canvas = predicted_canvas_hash(payload["CanvasContent1"], intent["target"]["site"])
    if scenario == "canvas":
        controls = json.loads(payload["CanvasContent1"])
        for row in controls:
            if not isinstance(row, dict):
                continue
            entries = list(reversed(list(row.items())))
            for key in ("innerHTML", "webPartData"):
                if key in row:
                    entries = [(key, row[key]), *(entry for entry in entries if entry[0] != key)]
            row.clear()
            row.update(entries)
        arbitrary = json.dumps(controls, ensure_ascii=False, separators=(",", ":"))
        assert arbitrary != payload["CanvasContent1"]
        canvas = sha256(arbitrary.encode()).hexdigest()
    observation = {
        "schema_version": "3.0", "record_type": "save_observation", "intent_id": intent["intent_id"],
        "pin_epoch": 1, "outcome": "saved", "observed_at": "2026-11-03T14:32:00Z",
        "checkout_version": "3.1", "version": "3.2", "checked_out": False,
        "page_layout_type": "Article",
        "page": intent["target"],
        "render_digest": result["render_digest"], "payload_fingerprint": intent["payload_fingerprint"],
        "field_hashes": {
            "title": sha256(payload["Title"].encode()).hexdigest(),
            "topic": sha256(b"").hexdigest(),
            "banner": sha256(b"").hexdigest(),
            "description": sha256(b"" if scenario != "description" else b"wrong").hexdigest(),
            "canvas": canvas,
            "layout": sha256(b"[]").hexdigest(),
        },
    }
    if scenario == "description":
        assert observation["field_hashes"]["description"] != sha256(b"").hexdigest()
    download = tmp_path / "save.json"
    download.write_text(json.dumps(observation), encoding="utf-8")
    if scenario == "tampered":
        tampered = script.replace(f'"Title":{json.dumps(payload["Title"])}', '"Title":"tampered"')
        assert tampered != script
        script_path.write_text(tampered, encoding="utf-8")
    if scenario == "missing":
        script_path.unlink()
    if scenario in {"tampered", "missing"}:
        with pytest.raises(Exception, match="does not match|No approved render revision"):
            magazine_reads.record_draft_command(
                "acme", "acme_wins", 1, intent["intent_id"], download,
                now=datetime(2026, 11, 3, 14, 33, tzinfo=UTC),
            )
        return
    magazine_reads.record_draft_command(
        "acme", "acme_wins", 1, intent["intent_id"], download,
        now=datetime(2026, 11, 3, 14, 33, tzinfo=UTC),
    )
    recorded = json.loads(receipts.read_text(encoding="utf-8").splitlines()[-1])
    assert recorded["kind"] == "draft"
    assert recorded["outcome"] == ("mismatch" if scenario == "canvas" else "match")
    assert recorded["field_hashes"] == observation["field_hashes"]
    assert json.loads(receipts.read_text(encoding="utf-8").splitlines()[0])["field_hashes"] == old_hashes


def _record_draft_match(
    program_root: Path,
    artifacts,
    *,
    include_check: bool = True,
):
    observation = PageObservation(
        observation_id="draft-1",
        observed_at=datetime(2026, 11, 3, 13, tzinfo=timezone.utc),
        page=_page(),
        page_version="3.1",
        has_newer_draft=False,
        publication={"render_digest": artifacts.manifest.render_digest},
        canvas=project_expected(artifacts),
        analytics={},
    )
    record_draft(
        _issue_root(program_root) / "receipts.jsonl",
        observation,
        expected_page=_page(),
        expected_projection=project_expected(artifacts),
        render_digest=artifacts.manifest.render_digest,
        recorded=_RECORDED,
    )
    if include_check:
        record_check(
            _issue_root(program_root) / "receipts.jsonl",
            replace(
                observation,
                observation_id="check-before-release",
                observed_at=datetime(2026, 11, 3, 13, 30, tzinfo=timezone.utc),
            ),
            expected_page=_page(),
            expected_projection=project_expected(artifacts),
            render_digest=artifacts.manifest.render_digest,
            recorded=_RECORDED,
        )


def _approve_release(
    program_root: Path,
) -> dict[str, object]:
    answers = iter(("engineering", "1", "yes", "yes", "yes"))
    return dict(
        approval.approve_release(
            program_root,
            program_id="acme",
            edition_id="acme_wins",
            issue=1,
            is_tty=lambda: True,
            prompt=lambda _question: next(answers),
        )
    )


def _enable_reader_visible(program_root: Path) -> None:
    path = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "edition.yaml"
    )
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    payload["sharepoint"]["drafts_visible_to_readers"] = True
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")


def _publish(
    program_root: Path,
    artifacts,
    release_result: dict[str, object],
) -> None:
    digest = artifacts.manifest.render_digest
    record_publish(
        _issue_root(program_root) / "receipts.jsonl",
        PageObservation(
            observation_id="publish-1",
            observed_at=datetime(2026, 11, 3, 14, tzinfo=timezone.utc),
            page=_page(),
            page_version="4.0",
            has_newer_draft=False,
            publication={
                "render_digest": digest,
                "published_version": "4.0",
                "latest_published_version": "4.0",
                "published_at": "2026-11-03T13:30:00Z",
                "approved": True,
            },
            canvas=project_expected(artifacts),
            analytics={},
        ),
        expected_page=_page(),
        expected_projection=project_expected(artifacts),
        archive_digest=str(release_result["archive_digest"]),
        render_digest=digest,
        recorded=_RECORDED,
        draft_observation_id="draft-1",
    )
    record_check(
        _issue_root(program_root) / "receipts.jsonl",
        PageObservation(
            observation_id="check-after-publish",
            observed_at=datetime(2026, 11, 3, 14, 30, tzinfo=timezone.utc),
            page=_page(),
            page_version="4.0",
            has_newer_draft=False,
            publication={
                "render_digest": digest,
                "published_version": "4.0",
                "latest_published_version": "4.0",
                "published_at": "2026-11-03T13:30:00Z",
                "approved": True,
            },
            canvas=project_expected(artifacts),
            analytics={},
        ),
        expected_page=_page(),
        expected_projection=project_expected(artifacts),
        render_digest=digest,
        recorded=_RECORDED,
    )


def test_approve_save_rejects_non_tty_without_prompting(
    tmp_path: Path,
) -> None:
    program_root = _copy_program(tmp_path)
    _prepare_save(program_root)

    with pytest.raises(ValueError, match="interactive terminal"):
        approval.approve_save(
            program_root,
            program_id="acme",
            edition_id="acme_wins",
            issue=1,
            is_tty=lambda: False,
            prompt=lambda _question: (_ for _ in ()).throw(
                AssertionError("prompted a non-TTY flow")
            ),
        )

    assert not (_issue_root(program_root) / "render" / "bundle").exists()


def test_approve_save_admits_rows_records_intent_and_preserves_excerpts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _copy_program(tmp_path)
    packets, _resolved = _prepare_save(program_root)

    result, intents = _approve_save(program_root, monkeypatch)

    assert Path(str(result["bundle_path"])).is_file()
    assert len(intents) == 1
    excerpts = load_reply_excerpts(
        _issue_root(program_root) / "reply_excerpts.jsonl"
    )
    assert len(excerpts) == len(packets)
    approvals = load_owner_approvals(
        _issue_root(program_root) / "approvals.jsonl"
    )
    assert len(approvals) == len(packets)
    for packet in packets:
        owner_approval = next(
            value for value in approvals if value.item_id == packet.item_id
        )
        assert owner_approval.digest == packet.digest
        assert owner_approval.item_revision == packet.item_revision
        assert (
            owner_approval.approved_by_os_principal
            == _RECORDED.principal
        )


def test_approve_save_reuses_exact_live_intent_binding(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _copy_program(tmp_path)
    packets, _resolved = _prepare_save(program_root)

    first = _approve_save_with_receipts(program_root, monkeypatch)
    second = _approve_save_with_receipts(program_root, monkeypatch)

    receipts_path = _issue_root(program_root) / "receipts.jsonl"
    approvals_path = _issue_root(program_root) / "approvals.jsonl"
    assert first["approval_id"] == second["approval_id"]
    assert len(load_intents(receipts_path)) == 1
    assert len(load_owner_approvals(approvals_path)) == len(packets)


def test_approve_save_rebinds_after_failed_intent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _copy_program(tmp_path)
    packets, _resolved = _prepare_save(program_root)
    first = _approve_save_with_receipts(program_root, monkeypatch)
    receipts_path = _issue_root(program_root) / "receipts.jsonl"
    failed_intent = load_intents(receipts_path)[0]
    close_intent(
        receipts_path,
        intent_id=failed_intent.intent_id,
        observation_id="failed-save-1",
        outcome=ObservationOutcome.FAILED,
        observed_at=failed_intent.created_at + timedelta(seconds=1),
        page=failed_intent.page,
        page_version=failed_intent.expected_version,
        payload_fingerprint=failed_intent.payload_fingerprint,
        layout_fingerprint=failed_intent.layout_fingerprint,
        render_digest=failed_intent.render_digest,
        recorded=_RECORDED,
    )

    second = _approve_save_with_receipts(program_root, monkeypatch)
    third = _approve_save_with_receipts(program_root, monkeypatch)

    intents = load_intents(receipts_path)
    approvals = load_owner_approvals(
        _issue_root(program_root) / "approvals.jsonl"
    )
    assert second["approval_id"] != first["approval_id"]
    assert third["approval_id"] == second["approval_id"]
    assert intents[-1].intent_id != failed_intent.intent_id
    assert len(intents) == 2
    assert len(approvals) == len(packets) * 2


def test_approve_save_rebinds_after_expired_open_intent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _copy_program(tmp_path)
    _prepare_save(program_root)
    first = _approve_save_with_receipts(program_root, monkeypatch)
    receipts_path = _issue_root(program_root) / "receipts.jsonl"
    expired_intent = load_intents(receipts_path)[0]
    now = expired_intent.expires_at + timedelta(seconds=1)

    monkeypatch.setattr(approval, "_utcnow", lambda: now)
    second = _approve_save_with_receipts(program_root, monkeypatch)

    intents = load_intents(receipts_path)
    assert second["approval_id"] != first["approval_id"]
    assert intents[-1].intent_id != expired_intent.intent_id
    assert len(intents) == 2


def test_approve_save_reissues_intent_from_current_issuance_clock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _copy_program(tmp_path)
    _prepare_save(program_root)
    receipts_path = _issue_root(program_root) / "receipts.jsonl"
    pin = load_receipts(receipts_path)[0]
    layout_fingerprint = "d" * 64
    receipts_path.write_text(
        json.dumps(
            {
                "schema_version": "3.0",
                "record_type": "observation",
                "kind": "pin",
                "read_id": pin.observation_id,
                "pin_epoch": pin.pin_epoch,
                "observed_at": pin.observed_at.isoformat(),
                "result": "match",
                "reasons": [],
                "target": {
                    "site": pin.page.site,
                    "list_id": pin.page.list_id,
                    "item_id": pin.page.item_id,
                    "file_name": pin.page.file_name,
                },
                "version": pin.page_version,
                "layout_fingerprint": layout_fingerprint,
                "field_hashes": {"layout": layout_fingerprint},
                "signed_in": {
                    "id": "17",
                    "login": "account-a@example.invalid",
                    "email": "account-a@example.invalid",
                },
                "recorded": {
                    "asserted_by": pin.recorded.asserted_by,
                    "asserted_at": pin.recorded.asserted_at.isoformat(),
                },
            },
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    first_issued_at = datetime(2026, 11, 3, 9, tzinfo=timezone.utc)
    second_issued_at = first_issued_at + timedelta(hours=5)
    issuance_times = iter((first_issued_at, second_issued_at))
    intents: list[SaveIntent] = []
    monkeypatch.setattr(approval, "_utcnow", lambda: next(issuance_times))
    monkeypatch.setattr(
        approval,
        "_operator_assertion",
        lambda action, context: replace(_RECORDED, context=context),
    )
    monkeypatch.setattr(
        approval,
        "_record_save_intent",
        lambda **kwargs: intents.append(kwargs["intent"]),
    )
    monkeypatch.setattr(
        approval,
        "_issue_save_bytes",
        lambda **_kwargs: b"// intent-bound save bundle\n",
    )

    for _ in range(2):
        approval.approve_save(
            program_root,
            program_id="acme",
            edition_id="acme_wins",
            issue=1,
            is_tty=lambda: True,
            prompt=_save_prompt,
        )

    assert len(intents) == 2
    assert intents[0].created_at == first_issued_at
    assert intents[0].expires_at == first_issued_at + timedelta(hours=4)
    assert intents[1].created_at == second_issued_at
    assert intents[1].expires_at == second_issued_at + timedelta(hours=4)
    assert intents[1].expires_at > second_issued_at


def test_approve_save_detects_reply_change_during_prompt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _copy_program(tmp_path)
    _prepare_save(program_root)
    monkeypatch.setattr(approval, "_operator_assertion", lambda *_: _RECORDED)
    monkeypatch.setattr(approval, "_new_save_intent", lambda **_: object())
    monkeypatch.setattr(approval, "_record_save_intent", lambda **_: None)
    changed = False

    def prompt(question: str) -> str:
        nonlocal changed
        if "Type issue number" in question and not changed:
            changed = True
            (_issue_root(program_root) / "replies.jsonl").write_text(
                (_issue_root(program_root) / "replies.jsonl").read_text(
                    encoding="utf-8"
                )
                + "\n",
                encoding="utf-8",
            )
            return "1"
        return _save_prompt(question)

    with pytest.raises(ValueError, match="INPUTS CHANGED"):
        approval.approve_save(
            program_root,
            program_id="acme",
            edition_id="acme_wins",
            issue=1,
            is_tty=lambda: True,
            prompt=prompt,
        )

    assert not (_issue_root(program_root) / "render" / "bundle").exists()


def test_approve_save_rejected_reply_blocks_save_without_item_approval(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _copy_program(tmp_path)
    _prepare_save(program_root)
    monkeypatch.setattr(approval, "_operator_assertion", lambda *_: _RECORDED)

    def prompt(question: str) -> str:
        if "Reject reply row numbers" in question:
            return "1"
        return _save_prompt(question)

    with pytest.raises(ValueError, match="MG-2"):
        approval.approve_save(
            program_root,
            program_id="acme",
            edition_id="acme_wins",
            issue=1,
            is_tty=lambda: True,
            prompt=prompt,
        )

    assert load_owner_approvals(
        _issue_root(program_root) / "approvals.jsonl"
    ) == ()
    assert not (_issue_root(program_root) / "render" / "bundle").exists()


def test_abandon_save_closes_open_intent_and_removes_script(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _copy_program(tmp_path)
    script = (
        _issue_root(program_root)
        / "render"
        / "bundle"
        / "save.js"
    )
    script.parent.mkdir(parents=True)
    script.write_text("save script", encoding="utf-8")
    intent = SimpleNamespace(
        intent_id="intent-open",
        page=_page(),
        expected_version="3.0",
        payload_fingerprint="a" * 64,
        layout_fingerprint="b" * 64,
        render_digest="c" * 64,
    )
    state = SimpleNamespace(open_intents=(intent,))
    monkeypatch.setattr(approval, "load_receipts", lambda *_args, **_kwargs: ())
    monkeypatch.setattr(approval, "readiness", lambda *_args, **_kwargs: state)
    monkeypatch.setattr(approval, "_operator_assertion", lambda *_args: _RECORDED)
    closed: list[dict[str, object]] = []
    monkeypatch.setattr(
        approval,
        "close_intent",
        lambda _path, **kwargs: closed.append(kwargs)
        or SimpleNamespace(
            observation_id=kwargs["observation_id"],
            result=kwargs["outcome"].value,
        ),
    )

    result = approval.abandon_save(
        program_root,
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        reason="Download was lost.",
        is_tty=lambda: True,
        prompt=lambda _question: "1",
    )

    assert result["intent_id"] == "intent-open"
    assert result["result"] == "abandoned"
    assert closed[0]["intent_id"] == "intent-open"
    assert not script.exists()


def test_approve_save_retries_after_failed_save_observation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _copy_program(tmp_path)
    _prepare_save(program_root)
    first, _intents = _approve_save(program_root, monkeypatch)
    issue_root = _issue_root(program_root)
    receipts_path = issue_root / "receipts.jsonl"
    pin = load_receipts(receipts_path)[0]
    render_digest = str(first["render_digest"])
    layout_fingerprint = "d" * 64
    field_hashes = {"layout": layout_fingerprint}
    pin_payload = {
        "schema_version": "3.0",
        "record_type": "observation",
        "kind": "pin",
        "read_id": pin.observation_id,
        "pin_epoch": pin.pin_epoch,
        "observed_at": pin.observed_at.isoformat(),
        "result": "match",
        "reasons": [],
        "target": {
            "site": pin.page.site,
            "list_id": pin.page.list_id,
            "item_id": pin.page.item_id,
            "file_name": pin.page.file_name,
        },
        "version": pin.page_version,
        "layout_fingerprint": layout_fingerprint,
        "field_hashes": field_hashes,
        "recorded": {
            "asserted_by": pin.recorded.asserted_by,
            "asserted_at": pin.recorded.asserted_at.isoformat(),
        },
    }
    receipts_path.write_text(
        json.dumps(pin_payload, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    pin = load_receipts(receipts_path)[0]
    intent = SaveIntent(
        schema_version="3.0",
        intent_id="intent-failed",
        operation=IntentOperation.SAVE,
        principal=_RECORDED.principal or "",
        created_at=datetime(2026, 11, 3, 14, 30, tzinfo=timezone.utc),
        expires_at=datetime(2026, 11, 3, 18, 30, tzinfo=timezone.utc),
        page=pin.page,
        pin_epoch=pin.pin_epoch,
        expected_version=pin.page_version or "",
        layout_fingerprint=layout_fingerprint,
        payload_fingerprint="c" * 64,
        render_digest=render_digest,
        recorded=_RECORDED,
        login="account-a@example.invalid",
        os_principal=_RECORDED.principal,
        pinned_user_id="17",
        field_hashes=field_hashes,
    )
    record_intent(receipts_path, intent)
    observation = {
        "schema_version": "3.0",
        "record_type": "save_observation",
        "intent_id": intent.intent_id,
        "pin_epoch": intent.pin_epoch,
        "outcome": "failed",
        "step": "save",
        "discarded": True,
        "observed_at": "2026-11-03T14:31:00Z",
        "page": {
            "site": intent.page.site,
            "list_id": intent.page.list_id,
            "item_id": intent.page.item_id,
            "file_name": intent.page.file_name,
        },
        "version": intent.expected_version,
        "field_hashes": field_hashes,
        "render_digest": render_digest,
        "provider_error_code": "save.failed",
    }
    failed = record_save_observation(
        receipts_path=receipts_path,
        intent={
            "schema_version": intent.schema_version,
            "intent_id": intent.intent_id,
            "pin_epoch": intent.pin_epoch,
            "expected_version": intent.expected_version,
            "issued_at": intent.created_at.isoformat(),
            "expires_at": intent.expires_at.isoformat(),
            "target": observation["page"],
            "payload_fingerprint": intent.payload_fingerprint,
            "login": intent.login,
            "pinned_user_id": intent.pinned_user_id,
            "layout_hash": intent.layout_fingerprint,
        },
        observation=observation,
        download_bytes=json.dumps(observation).encode(),
        expected_render_digest=render_digest,
        expected_field_hashes=field_hashes,
        now=datetime(2026, 11, 3, 14, 32, tzinfo=timezone.utc),
    )

    assert failed["outcome"] == "failed"
    assert first["render_digest"] == render_digest
    second, second_intents = _approve_save(program_root, monkeypatch)
    assert second["render_digest"] == render_digest
    assert len(second_intents) == 1


def test_approve_save_shows_dropped_items_and_ignores_their_replies(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    program_root = _copy_program(tmp_path)
    _prepare_save(program_root)
    plan_path = _issue_root(program_root) / "plan.yaml"
    plan_payload = yaml.safe_load(plan_path.read_text(encoding="utf-8"))
    plan_payload["slots"]["local"] = []
    plan_payload["dropped_items"] = {
        "itm-local": "The source was withdrawn."
    }
    plan_path.write_text(
        yaml.safe_dump(plan_payload, sort_keys=False),
        encoding="utf-8",
    )

    result, _intents = _approve_save(program_root, monkeypatch)

    assert "Dropped: itm-local | The source was withdrawn." in capsys.readouterr().out
    assert len(result["approval_ids"]) == 3


def test_approve_save_does_not_record_intent_before_bundle_validation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _copy_program(tmp_path)
    _prepare_save(program_root)
    monkeypatch.setattr(approval, "_operator_assertion", lambda *_: _RECORDED)
    monkeypatch.setattr(approval, "_new_save_intent", lambda **_: object())
    recorded: list[object] = []
    monkeypatch.setattr(
        approval,
        "_record_save_intent",
        lambda **kwargs: recorded.append(kwargs),
    )
    monkeypatch.setattr(
        approval,
        "_issue_save_bytes",
        lambda **_: (_ for _ in ()).throw(ValueError("invalid bundle")),
    )

    with pytest.raises(ValueError, match="invalid bundle"):
        approval.approve_save(
            program_root,
            program_id="acme",
            edition_id="acme_wins",
            issue=1,
            is_tty=lambda: True,
            prompt=_save_prompt,
        )

    assert recorded == []
    assert not (_issue_root(program_root) / "render" / "bundle").exists()
    assert load_owner_approvals(
        _issue_root(program_root) / "approvals.jsonl"
    ) == ()


def test_approve_save_detects_approval_change_during_prompt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _copy_program(tmp_path)
    _prepare_save(program_root)
    monkeypatch.setattr(approval, "_operator_assertion", lambda *_: _RECORDED)
    monkeypatch.setattr(approval, "_new_save_intent", lambda **_: object())
    monkeypatch.setattr(approval, "_record_save_intent", lambda **_: None)
    changed = False

    def prompt(question: str) -> str:
        nonlocal changed
        if "Type issue number" in question and not changed:
            changed = True
            (_issue_root(program_root) / "approvals.jsonl").write_text(
                "{}\n", encoding="utf-8"
            )
            return "1"
        return _save_prompt(question)

    with pytest.raises(ValueError, match="INPUTS CHANGED"):
        approval.approve_save(
            program_root,
            program_id="acme",
            edition_id="acme_wins",
            issue=1,
            is_tty=lambda: True,
            prompt=prompt,
        )


@pytest.mark.parametrize(
    ("failure", "expected"),
    (
        ("excerpt", "excerpt"),
        ("identity", "Pinned user"),
        ("issue", "approve save"),
        ("visibility", "did not match"),
        ("pin", "pin or draft"),
    ),
)
def test_approve_save_rejects_incomplete_confirmations_and_pin(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
    expected: str,
) -> None:
    program_root = _copy_program(tmp_path)
    _prepare_save(program_root)
    monkeypatch.setattr(approval, "_new_save_intent", lambda **_: object())
    monkeypatch.setattr(approval, "_record_save_intent", lambda **_: None)
    monkeypatch.setattr(approval, "_operator_assertion", lambda *_: _RECORDED)
    if failure == "excerpt":
        (_issue_root(program_root) / "reply_excerpts.jsonl").unlink()
    if failure == "pin":
        (_issue_root(program_root) / "receipts.jsonl").unlink()

    def prompt(question: str) -> str:
        if "Reject reply row numbers" in question:
            return "none"
        if "Is this you" in question:
            return "no" if failure == "identity" else "yes"
        if "Type issue number" in question:
            return "2" if failure == "issue" else "1"
        return "no" if failure == "visibility" else DRAFT_VISIBILITY_ANSWER

    with pytest.raises(ValueError, match=expected):
        approval.approve_save(
            program_root,
            program_id="acme",
            edition_id="acme_wins",
            issue=1,
            is_tty=lambda: True,
            prompt=prompt,
        )


def test_approve_release_requires_visual_confirmation_not_screenshot_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _copy_program(tmp_path)
    _prepare_save(program_root)
    saved, _intents = _approve_save(program_root, monkeypatch)
    artifacts = saved["artifacts"]
    _record_draft_match(program_root, artifacts)
    monkeypatch.setattr(approval, "_operator_assertion", lambda *_: _RECORDED)

    questions: list[str] = []
    answers = iter(("engineering", "1", "yes", "yes", "yes"))
    result = approval.approve_release(
        program_root,
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        is_tty=lambda: True,
        prompt=lambda question: questions.append(question) or next(answers),
    )

    assert result["created"] is True
    assert any("desktop and at 390 px" in question for question in questions)
    assert not (_issue_root(program_root) / "screens").exists()


def test_approve_release_creates_bound_revision(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _copy_program(tmp_path)
    _packets, resolved = _prepare_save(program_root)
    saved, _intents = _approve_save(program_root, monkeypatch)
    artifacts = saved["artifacts"]
    _record_draft_match(program_root, artifacts)
    assert resolved.items
    monkeypatch.setattr(approval, "_operator_assertion", lambda *_: _RECORDED)

    result = _approve_release(program_root)

    assert result["created"] is True
    release = approval._latest_release(program_root, "acme_wins", 1)
    assert release is not None
    manifest = approval._release_manifest(release)
    assert manifest["binding"]["draft_observation_id"] == "draft-1"
    assert manifest["binding"]["audience_id"] == "engineering"


def test_release_reads_v3_packets_and_refuses_legacy_raw_records(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _copy_program(tmp_path)
    _prepare_save(program_root)
    issue_root = _issue_root(program_root)
    packets_path = issue_root / "packets.jsonl"
    packet_rows = [
        json.loads(line)
        for line in packets_path.read_text(encoding="utf-8").splitlines()
    ]
    assert packet_rows
    if {row["schema_version"] for row in packet_rows} != {"3.0"}:
        pytest.skip("Packet 3.0 serialization is supplied by approved AUTH 35fba198.")

    saved, _intents = _approve_save(program_root, monkeypatch)
    _record_draft_match(program_root, saved["artifacts"])
    monkeypatch.setattr(approval, "_operator_assertion", lambda *_: _RECORDED)

    result = _approve_release(program_root)
    release = approval._latest_release(program_root, "acme_wins", 1)
    assert release is not None
    assert release.archive_digest == result["archive_digest"]
    manifest = approval._release_manifest(release)
    assert manifest["schema_version"] == "3.0"

    packet_rows[0]["schema_version"] = "1.0"
    packets_path.write_text(
        json.dumps(packet_rows[0]) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Unsupported packet schema_version"):
        approval._admit_replies(
            load_replies(issue_root / "replies.jsonl"),
            program_root,
            "acme",
            "acme_wins",
            1,
            resolve_issue(
                program_root,
                load_edition(program_root, "acme_wins"),
                load_plan(program_root, "acme_wins", 1),
            ),
            packets_path,
        )


def test_approve_release_succeeds_before_check_record(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _copy_program(tmp_path)
    _prepare_save(program_root)
    saved, _intents = _approve_save(program_root, monkeypatch)
    _record_draft_match(
        program_root,
        saved["artifacts"],
        include_check=False,
    )
    monkeypatch.setattr(approval, "_operator_assertion", lambda *_: _RECORDED)

    result = _approve_release(program_root)

    assert result["created"] is True


def test_approve_release_blocks_draft_projection_mismatch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _copy_program(tmp_path)
    _prepare_save(program_root)
    saved, _intents = _approve_save(program_root, monkeypatch)
    artifacts = saved["artifacts"]
    draft = PageObservation(
        observation_id="draft-mismatch",
        observed_at=datetime(2026, 11, 3, 13, tzinfo=timezone.utc),
        page=_page(),
        page_version="3.1",
        has_newer_draft=False,
        publication={"render_digest": artifacts.manifest.render_digest},
        canvas=replace(project_expected(artifacts), title="Wrong title"),
        analytics={},
    )
    record_draft(
        _issue_root(program_root) / "receipts.jsonl",
        draft,
        expected_page=_page(),
        expected_projection=project_expected(artifacts),
        render_digest=artifacts.manifest.render_digest,
        recorded=_RECORDED,
    )
    monkeypatch.setattr(approval, "_operator_assertion", lambda *_: _RECORDED)

    with pytest.raises(ValueError, match="draft match"):
        _approve_release(program_root)


@pytest.mark.parametrize("qa_result", ("skipped", "issues"))
def test_approve_release_accepts_skipped_or_acknowledged_qa(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    qa_result: str,
) -> None:
    program_root = _copy_program(tmp_path)
    _prepare_save(program_root)
    saved, _intents = _approve_save(program_root, monkeypatch)
    _record_draft_match(
        program_root,
        saved["artifacts"],
        include_check=False,
    )
    code = "link" if qa_result == "issues" else ""
    qa_path = _issue_root(program_root) / "receipts.jsonl"
    with qa_path.open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps(
                {
                    "schema_version": "3.0",
                    "record_type": "qa",
                    "observed_at": "2026-11-03T13:45:00+00:00",
                    "draft_observation_id": "draft-1",
                    "render_digest": saved["artifacts"].manifest.render_digest,
                    "pin_epoch": 1,
                    "result": qa_result,
                    "codes": [code] if code else [],
                    "note": "Not a release blocker.",
                }
            )
            + "\n",
        )
    monkeypatch.setattr(approval, "_operator_assertion", lambda *_: _RECORDED)
    acknowledged: list[str] = []
    answers = iter(
        ("engineering", "1", "yes", "yes", "yes", code)
        if code
        else ("engineering", "1", "yes", "yes", "yes")
    )

    result = approval.approve_release(
        program_root,
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        is_tty=lambda: True,
        prompt=lambda question: (
            acknowledged.append(question) or next(answers)
        ),
    )

    assert result["created"] is True
    if code:
        assert any(f"Acknowledge QA issue {code}" in question for question in acknowledged)


def test_reader_visible_save_moves_release_checks_before_script(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    program_root = _copy_program(tmp_path)
    _prepare_save(program_root)
    _enable_reader_visible(program_root)
    events: list[str] = []
    monkeypatch.setattr(
        approval,
        "_verify_ado_revisions",
        lambda *_args, **_kwargs: events.append("ado"),
    )
    monkeypatch.setattr(
        approval,
        "_operator_assertion",
        lambda action, context: replace(_RECORDED, context=context),
    )
    monkeypatch.setattr(
        approval,
        "_new_save_intent",
        lambda **_kwargs: object(),
    )
    monkeypatch.setattr(
        approval,
        "_record_save_intent",
        lambda **_kwargs: events.append("intent"),
    )
    monkeypatch.setattr(
        approval,
        "_issue_save_bytes",
        lambda **_kwargs: events.append("script") or b"save",
    )
    questions: list[str] = []

    approval.approve_save(
        program_root,
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        is_tty=lambda: True,
        prompt=lambda question: questions.append(question) or _save_prompt(question),
    )

    assert events == ["ado", "script", "intent"]
    assert any("Page access matches audience" in question for question in questions)
    assert any("Recipient list matches" in question for question in questions)
    assert "this session ends with publish" in capsys.readouterr().out.lower()


def test_release_lease_is_acquired_only_after_reader_confirmations(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _copy_program(tmp_path)
    _prepare_save(program_root)
    saved, _intents = _approve_save(program_root, monkeypatch)
    _record_draft_match(
        program_root,
        saved["artifacts"],
        include_check=False,
    )
    questions: list[str] = []
    original = approval.acquire_lease

    def acquire(*args, **kwargs):
        assert "desktop and at 390 px" in "\n".join(questions)
        assert any("Page access matches audience" in value for value in questions)
        assert any("Recipient list matches" in value for value in questions)
        return original(*args, **kwargs)

    monkeypatch.setattr(approval, "acquire_lease", acquire)
    monkeypatch.setattr(approval, "_operator_assertion", lambda *_: _RECORDED)
    answers = iter(("engineering", "1", "yes", "yes", "yes"))

    approval.approve_release(
        program_root,
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        is_tty=lambda: True,
        prompt=lambda question: questions.append(question) or next(answers),
    )


def test_reader_visible_release_failure_prints_recovery_card(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    program_root = _copy_program(tmp_path)
    _prepare_save(program_root)
    _enable_reader_visible(program_root)
    saved, _intents = _approve_save(program_root, monkeypatch)
    _record_draft_match(
        program_root,
        saved["artifacts"],
        include_check=False,
    )
    questions: list[str] = []
    monkeypatch.setattr(
        approval,
        "_render",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            ValueError("RELEASE BLOCKED: live gate failed")
        ),
    )
    answers = iter(("engineering", "1", "yes"))

    with pytest.raises(ValueError, match="RELEASE BLOCKED"):
        approval.approve_release(
            program_root,
            program_id="acme",
            edition_id="acme_wins",
            issue=1,
            is_tty=lambda: True,
            prompt=lambda question: questions.append(question) or next(answers),
        )

    output = capsys.readouterr().out
    assert "Recover reader-visible draft" in output
    assert "Delete the page." in output
    assert "recovery complete; re-pin" in output
    assert not any("Page access matches audience" in question for question in questions)
    assert not any("Recipient list matches" in question for question in questions)


def test_latest_withdrawn_release_does_not_fall_back(
    tmp_path: Path,
) -> None:
    program_root = _copy_program(tmp_path)
    base = (
        program_root
        / "magazine"
        / "archive"
        / "acme_wins"
        / "issue_001"
    )
    (base / "arev_1").mkdir(parents=True)
    (base / "arev_2").mkdir(parents=True)
    (base / "arev_2" / "tombstone.json").write_text(
        '{"state":"withdrawn"}\n',
        encoding="utf-8",
    )

    assert approval._latest_release(program_root, "acme_wins", 1) is None


@pytest.mark.parametrize("delta_minutes", (121, -1))
def test_send_refuses_stale_or_future_publish_and_names_check_action(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    delta_minutes: int,
) -> None:
    program_root = _copy_program(tmp_path)
    artifacts, release_result = _released(program_root, monkeypatch)
    _publish(program_root, artifacts, release_result)
    publish = latest_receipt(
        load_receipts(_issue_root(program_root) / "receipts.jsonl"),
        "publish",
    )
    assert publish is not None
    monkeypatch.setattr(
        approval,
        "_utcnow",
        lambda: publish.observed_at + timedelta(minutes=delta_minutes),
    )

    with pytest.raises(
        ValueError,
        match=r"0 to 120 minutes.*read --purpose publish",
    ):
        approval.send_flow(
            program_root,
            program_id="acme",
            edition_id="acme_wins",
            issue=1,
            is_tty=lambda: True,
            prompt=lambda _question: "yes",
        )


def test_send_acquires_lease_after_operator_prompts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _copy_program(tmp_path)
    artifacts, release_result = _released(program_root, monkeypatch)
    _publish(program_root, artifacts, release_result)
    questions: list[str] = []
    original = approval.acquire_lease

    def acquire(*args, **kwargs):
        assert any("Active minutes" in question for question in questions)
        return original(*args, **kwargs)

    monkeypatch.setattr(approval, "acquire_lease", acquire)
    answers = iter(("1", "yes", "yes", "sent", "4"))

    approval.send_flow(
        program_root,
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        is_tty=lambda: True,
        prompt=lambda question: questions.append(question) or next(answers),
    )


def test_release_ado_verification_refuses_changed_revision_and_scope(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _copy_program(tmp_path)
    (program_root / "program.yaml").write_text(
        "ado:\n  organization: acme\n  project: example\n",
        encoding="utf-8",
    )
    _prepare_save(program_root)
    edition = load_edition(program_root, "acme_wins")
    resolved = resolve_issue(
        program_root,
        edition,
        load_plan(program_root, "acme_wins", 1),
    )

    current_revision = 1

    class Client:
        def __init__(self, organization: str, project: str, **_kwargs) -> None:
            assert (organization, project) == ("acme", "example")

        def get_work_items(
            self,
            work_item_ids: list[int],
            *,
            fields: tuple[str, ...],
        ):
            assert work_item_ids == [1]
            assert fields == ("System.Rev",)
            return [{"id": 1, "rev": current_revision}]

    monkeypatch.setattr(approval, "ADOClient", Client)
    _VERIFY_ADO_REVISIONS(program_root, resolved)
    current_revision = 2
    with pytest.raises(ValueError, match="revision changed"):
        _VERIFY_ADO_REVISIONS(program_root, resolved)

    (program_root / "program.yaml").write_text(
        "ado:\n  organization: other\n  project: example\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="outside the program binding"):
        _VERIFY_ADO_REVISIONS(program_root, resolved)


def test_approve_release_detects_source_change_during_prompt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _copy_program(tmp_path)
    _packets, resolved = _prepare_save(program_root)
    saved, _intents = _approve_save(program_root, monkeypatch)
    artifacts = saved["artifacts"]
    _record_draft_match(program_root, artifacts)
    assert resolved.items
    answers = iter(("engineering", "1", "yes", "yes", "yes"))
    changed = False

    def prompt(question: str) -> str:
        nonlocal changed
        if "Type issue number" in question and not changed:
            changed = True
            plan = _issue_root(program_root) / "plan.yaml"
            plan.write_text(
                plan.read_text(encoding="utf-8") + "\n# changed\n",
                encoding="utf-8",
            )
        return next(answers)

    monkeypatch.setattr(approval, "_operator_assertion", lambda *_: _RECORDED)
    with pytest.raises(ValueError, match="INPUTS CHANGED"):
        approval.approve_release(
            program_root,
            program_id="acme",
            edition_id="acme_wins",
            issue=1,
            is_tty=lambda: True,
            prompt=prompt,
        )


def _released(program_root: Path, monkeypatch: pytest.MonkeyPatch):
    _packets, resolved = _prepare_save(program_root)
    saved, _intents = _approve_save(program_root, monkeypatch)
    artifacts = saved["artifacts"]
    _record_draft_match(program_root, artifacts)
    assert resolved.items
    monkeypatch.setattr(approval, "_operator_assertion", lambda *_: _RECORDED)
    result = _approve_release(program_root)
    return artifacts, result


def test_send_flow_requires_tty_and_latest_publish_match(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _copy_program(tmp_path)
    artifacts, release_result = _released(program_root, monkeypatch)
    _publish(program_root, artifacts, release_result)
    answers = iter(("1", "yes", "yes", "sent", "4"))

    result = approval.send_flow(
        program_root,
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        is_tty=lambda: True,
        prompt=lambda _question: next(answers),
    )

    assert result["result"] == "sent"
    assert result["draft_path"] == "send/issue_001.eml"
    send = latest_receipt(
        load_receipts(_issue_root(program_root) / "receipts.jsonl"),
        "send",
    )
    assert send is not None
    assert send.active_minutes == 4
    draft_path = _issue_root(program_root) / "send" / "issue_001.eml"
    message = BytesParser(policy=policy.default).parsebytes(
        draft_path.read_bytes()
    )
    assert str(message["To"]) == "example-audience"
    assert message["Cc"] is None
    assert message["Bcc"] is None
    assert message["X-Unsent"] == "1"


@pytest.mark.parametrize("outcome", ("failed", "unknown"))
@pytest.mark.parametrize("draft_damage", ("damaged", "missing"))
def test_send_flow_failed_or_unknown_allows_damaged_or_missing_draft(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    outcome: str,
    draft_damage: str,
) -> None:
    program_root = _copy_program(tmp_path)
    artifacts, release_result = _released(program_root, monkeypatch)
    _publish(program_root, artifacts, release_result)
    answers = iter(("1", "yes", "yes", outcome, "4"))
    damaged = False

    def prompt(question: str) -> str:
        nonlocal damaged
        answer = next(answers)
        if "Active minutes" in question and not damaged:
            damaged = True
            draft_path = _issue_root(program_root) / "send" / "issue_001.eml"
            if draft_damage == "missing":
                draft_path.unlink()
            else:
                draft_path.write_bytes(b"damaged")
        return answer

    result = approval.send_flow(
        program_root,
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        is_tty=lambda: True,
        prompt=prompt,
    )

    assert result["result"] == outcome
    send = latest_receipt(
        load_receipts(_issue_root(program_root) / "receipts.jsonl"),
        "send",
    )
    assert send is not None
    assert send.result == outcome


def test_send_flow_rejects_newer_draft_after_publish(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _copy_program(tmp_path)
    artifacts, release_result = _released(program_root, monkeypatch)
    _publish(program_root, artifacts, release_result)
    record_pin(
        _issue_root(program_root) / "receipts.jsonl",
        _observation(
            "pin-newer",
            observed_at=datetime(2026, 11, 3, 15, tzinfo=timezone.utc),
            page_version="5.0",
        ),
        expected_page=_page(),
        recorded=_RECORDED,
    )

    with pytest.raises(ValueError, match="latest observation"):
        approval.send_flow(
            program_root,
            program_id="acme",
            edition_id="acme_wins",
            issue=1,
            is_tty=lambda: True,
            prompt=lambda _question: "yes",
        )


@pytest.mark.parametrize("flow", ("release", "send"))
def test_release_and_send_refuse_non_tty(
    tmp_path: Path, flow: str,
) -> None:
    program_root = _copy_program(tmp_path)
    function = approval.approve_release if flow == "release" else approval.send_flow

    with pytest.raises(ValueError, match="interactive terminal"):
        function(
            program_root,
            program_id="acme",
            edition_id="acme_wins",
            issue=1,
            is_tty=lambda: False,
            prompt=lambda _question: (_ for _ in ()).throw(
                AssertionError("prompted a non-TTY flow")
            ),
        )


def test_approve_release_rejects_invalid_audience_and_missing_draft(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _copy_program(tmp_path)
    _prepare_save(program_root)
    with pytest.raises(ValueError, match="audience"):
        approval.approve_release(
            program_root,
            program_id="acme",
            edition_id="acme_wins",
            issue=1,
            is_tty=lambda: True,
            prompt=lambda _question: "unknown",
        )

    _approve_save(program_root, monkeypatch)
    answers = iter(("engineering", "1", "yes", "yes", "yes"))
    with pytest.raises(ValueError, match="draft"):
        approval.approve_release(
            program_root,
            program_id="acme",
            edition_id="acme_wins",
            issue=1,
            is_tty=lambda: True,
            prompt=lambda _question: next(answers),
        )


def test_send_flow_rejects_missing_release_and_invalid_outcome(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _copy_program(tmp_path)
    with pytest.raises(ValueError, match="verified release"):
        approval.send_flow(
            program_root,
            program_id="acme",
            edition_id="acme_wins",
            issue=1,
            is_tty=lambda: True,
            prompt=lambda _question: "1",
        )

    artifacts, release_result = _released(program_root, monkeypatch)
    _publish(program_root, artifacts, release_result)
    answers = iter(("1", "yes", "yes", "maybe"))
    with pytest.raises(ValueError, match="outcome"):
        approval.send_flow(
            program_root,
            program_id="acme",
            edition_id="acme_wins",
            issue=1,
            is_tty=lambda: True,
            prompt=lambda _question: next(answers),
        )


def test_send_flow_rejects_negative_active_minutes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _copy_program(tmp_path)
    artifacts, release_result = _released(program_root, monkeypatch)
    _publish(program_root, artifacts, release_result)
    answers = iter(("1", "yes", "yes", "sent", "-1"))

    with pytest.raises(ValueError, match="negative"):
        approval.send_flow(
            program_root,
            program_id="acme",
            edition_id="acme_wins",
            issue=1,
            is_tty=lambda: True,
            prompt=lambda _question: next(answers),
        )


def test_approval_admission_rejects_missing_packet_and_sender_flag(
    tmp_path: Path,
) -> None:
    program_root = _copy_program(tmp_path)
    packets, resolved = _prepare_save(program_root)
    issue_root = _issue_root(program_root)
    replies = load_replies(issue_root / "replies.jsonl")
    with pytest.raises(ValueError, match="does not exist"):
        approval._admit_replies(
            (replace(replies[0], packet_id="missing"), *replies[1:]),
            program_root,
            "acme",
            "acme_wins",
            1,
            resolved,
            issue_root / "packets.jsonl",
        )
    original = next(reply for reply in replies if not reply.sender_not_owner)
    with pytest.raises(ValueError, match="sender flag"):
        approval._admit_replies(
            (replace(original, sender="wrong@example.test"),),
            program_root,
            "acme",
            "acme_wins",
            1,
            resolved,
            issue_root / "packets.jsonl",
        )
    assert packets


def test_approval_admission_ignores_prior_reissued_packet_replies(
    tmp_path: Path,
) -> None:
    program_root = _copy_program(tmp_path)
    packets, resolved = _prepare_save(program_root)
    issue_root = _issue_root(program_root)
    changed_item = resolved.items[0]
    item_path = (
        program_root
        / "magazine"
        / "items"
        / f"{changed_item.item.id}.yaml"
    )
    payload = yaml.safe_load(item_path.read_text(encoding="utf-8"))
    payload["revision"] = changed_item.item.revision + 1
    item_path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    edition = load_edition(program_root, "acme_wins")
    reissued = resolve_issue(
        program_root,
        edition,
        load_plan(program_root, "acme_wins", 1),
    )
    new_packets = generate_packets(
        program_root,
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        resolved_items=reissued.items,
        packet_email=_packet_email(),
        now=datetime(2026, 11, 3, 12, tzinfo=timezone.utc),
        evidence_labels=edition.evidence_labels,
    )
    current_packet = next(
        packet
        for packet in new_packets
        if packet.item_id == changed_item.item.id
    )
    append_reply(
        issue_root / "replies.jsonl",
        ReplyRecord(
            reply_id="rpl-reissued",
            code=current_packet.reply_code,
            packet_id=current_packet.packet_id,
            item_id=current_packet.item_id,
            item_revision=current_packet.item_revision,
            digest=current_packet.digest,
            owner_entity_id=current_packet.owner_entity_id,
            verdict="yes",
            sender="person-a@example.test",
            sender_not_owner=False,
            received_at=datetime(2026, 11, 3, 13, tzinfo=timezone.utc),
            message_id="message-reissued",
            recorded_at=datetime(2026, 11, 3, 13, 1, tzinfo=timezone.utc),
        ),
    )

    admitted = approval._admit_replies(
        load_replies(issue_root / "replies.jsonl"),
        program_root,
        "acme",
        "acme_wins",
        1,
        reissued,
        issue_root / "packets.jsonl",
    )

    assert {packet.packet_id for _reply, packet in admitted} == {
        latest_packet(
            issue_root / "packets.jsonl",
            program_id="acme",
            edition_id="acme_wins",
            issue=1,
            item_id=item.item.id,
        ).packet_id
        for item in reissued.items
    }
    assert any(packet.packet_id != current_packet.packet_id for packet in packets)


def test_approval_root_and_confirmations_are_typed(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError, match="program or issue"):
        approval._program_root(tmp_path, "wrong", "wins", 1)
    with pytest.raises(ValueError, match="did not match"):
        approval._require_exact(
            lambda _question: "no", "Confirm", "yes"
        )


def test_adr_intent_and_script_are_bound_to_payload(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = {
        "title": "Example",
        "topic": "Weekly",
        "description": "Description",
        "banner": {"url": "/banner.png", "alt": "Banner"},
        "canvas": [{"controlType": 4}],
        "layout": (
            '[{"webPartData":{"properties":{"title":"Example",'
            '"topicHeader":"Weekly","showTopicHeader":true}}}]'
        ),
    }
    sharepoint_payload = {
        "Title": "Example",
        "CanvasContent1": '[{"controlType":4}]',
        "LayoutWebpartsContent": "[]",
    }

    class SaveIntent:
        def __init__(self, **values: object) -> None:
            self.__dict__.update(values)

    recorded_rows: list[tuple[Path, object]] = []
    monkeypatch.setattr(approval, "SaveIntent", SaveIntent)
    monkeypatch.setattr(
        approval,
        "record_intent",
        lambda path, intent: recorded_rows.append((path, intent)) or intent,
    )
    monkeypatch.setattr(
        approval,
        "issue_save_script",
        lambda artifacts, pin, version, digest, intent, approved: (
            b"intent-bound"
        ),
    )
    pin = SimpleNamespace(
        identity=_page(),
    )
    visible = SimpleNamespace(
        page_pin=pin,
        expected_version="3.0",
        recorded_at=_RECORDED.asserted_at - timedelta(hours=1),
        recorded=replace(
            _RECORDED,
            asserted_at=_RECORDED.asserted_at - timedelta(hours=1),
        ),
        approval_id="approval-1",
    )
    artifacts = SimpleNamespace(
        payload_json=json.dumps(payload).encode("utf-8"),
        manifest=SimpleNamespace(render_digest="a" * 64),
    )
    expected = SimpleNamespace(
        pin_epoch=2,
        layout_fingerprint="b" * 64,
    )

    intent = approval._new_save_intent(
        approval=visible,
        artifacts=artifacts,
        operator=_RECORDED,
        expected=expected,
        issued_at=datetime(2026, 11, 3, 14, 30, tzinfo=timezone.utc),
    )
    repeated = approval._new_save_intent(
        approval=visible,
        artifacts=artifacts,
        operator=replace(
            _RECORDED,
            asserted_at=datetime(2026, 11, 3, 13, tzinfo=timezone.utc),
        ),
        expected=expected,
        issued_at=datetime(2026, 11, 3, 14, 30, tzinfo=timezone.utc),
    )

    assert intent.payload_fingerprint == sha256(
        json.dumps(
            sharepoint_payload,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
    assert intent.pin_epoch == 2
    assert repeated.intent_id == intent.intent_id
    assert intent.created_at == datetime(
        2026, 11, 3, 14, 30, tzinfo=timezone.utc
    )
    assert repeated.created_at == intent.created_at
    assert repeated.recorded != intent.recorded
    assert repeated.recorded == replace(
        _RECORDED,
        asserted_at=datetime(2026, 11, 3, 13, tzinfo=timezone.utc),
    )
    assert intent.recorded == _RECORDED
    assert approval._record_save_intent(
        issue_root=tmp_path,
        intent=intent,
    ) == intent
    assert recorded_rows[0][0] == tmp_path / "receipts.jsonl"
    assert approval._issue_save_bytes(
        artifacts=artifacts,
        pin=pin,
        expected_version="3.0",
        render_digest="a" * 64,
        intent=intent,
        approval=visible,
    ) == b"intent-bound"


def test_save_payload_fingerprint_validates_and_preserves_api_shape() -> None:
    api_payload = {
        "Title": "Example",
        "CanvasContent1": "[]",
        "LayoutWebpartsContent": "<div />",
        "BannerImageUrl": "/banner.png",
    }
    encoded = json.dumps(api_payload).encode("utf-8")

    assert approval._save_payload_fingerprint(
        SimpleNamespace(payload_json=encoded)
    ) == sha256(
        json.dumps(
            {
                "Title": "Example",
                "CanvasContent1": "[]",
                "LayoutWebpartsContent": "[]",
            },
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
    assert api_payload["LayoutWebpartsContent"] == "<div />"
    with pytest.raises(ValueError, match="canvas"):
        approval._save_payload_fingerprint(
            SimpleNamespace(payload_json=b'{"title":"Example"}')
        )


def test_approval_helpers_fail_closed_on_state_errors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _copy_program(tmp_path)
    packets, resolved = _prepare_save(program_root)
    issue_root = _issue_root(program_root)
    replies = load_replies(issue_root / "replies.jsonl")
    stale = replace(
        resolved,
        items=(
            replace(
                resolved.items[0],
                item=replace(resolved.items[0].item, title="changed"),
            ),
            *resolved.items[1:],
        ),
    )
    with pytest.raises(ValueError, match="stale"):
        approval._admit_replies(
            replies[:1],
            program_root,
            "acme",
            "acme_wins",
            1,
            stale,
            issue_root / "packets.jsonl",
        )
    monkeypatch.setattr(
        approval,
        "evaluate_mg1",
        lambda _context: GateResult("MG-1", False, ("invalid",)),
    )
    with pytest.raises(ValueError, match="MG-1"):
        approval._render(
            program_root, "acme", "acme_wins", 1, resolved
        )
    assert packets


def test_approval_helpers_validate_receipts_release_and_identity(
    tmp_path: Path,
) -> None:
    assert approval._expected_save_receipt(()) is None
    pin = SimpleNamespace(
        mode="pin",
        result="match",
        observed_at=datetime(2026, 11, 3, 12, tzinfo=timezone.utc),
        pin_epoch=2,
    )
    stale_draft = SimpleNamespace(
        mode="draft",
        result="match",
        observed_at=datetime(2026, 11, 3, 13, tzinfo=timezone.utc),
        pin_epoch=1,
    )
    newer_pin = SimpleNamespace(
        mode=pin.mode,
        result=pin.result,
        observed_at=datetime(2026, 11, 3, 14, tzinfo=timezone.utc),
        pin_epoch=pin.pin_epoch,
    )
    assert approval._expected_save_receipt((stale_draft, pin, newer_pin)) == newer_pin
    failed_draft = SimpleNamespace(
        mode=stale_draft.mode,
        result="fail",
        observed_at=datetime(2026, 11, 3, 15, tzinfo=timezone.utc),
        pin_epoch=2,
        intent_id="intent-1",
        draft_committed=False,
    )
    assert approval._expected_save_receipt((pin, failed_draft)) == pin
    mismatch = SimpleNamespace(
        **{**vars(failed_draft), "result": "mismatch"},
    )
    assert approval._expected_save_receipt((pin, mismatch)) is None
    abandoned = SimpleNamespace(**{**vars(failed_draft), "result": "abandoned"})
    assert approval._expected_save_receipt((pin, abandoned)) is None
    failed_pin = SimpleNamespace(
        mode="pin",
        result="fail",
        observed_at=datetime(2026, 11, 3, 16, tzinfo=timezone.utc),
        pin_epoch=2,
    )
    assert approval._expected_save_receipt((pin, failed_pin)) is None

    invalid_release_dir = (
        tmp_path
        / "program"
        / "magazine"
        / "archive"
        / "wins"
        / "issue_001"
        / "arev_bad"
    )
    invalid_release_dir.mkdir(parents=True)
    assert approval._latest_release(tmp_path / "program", "wins", 1) is None
    release = SimpleNamespace(path=tmp_path)
    (tmp_path / "manifest.json").write_text("[]\n", encoding="utf-8")
    with pytest.raises(ValueError, match="must be an object"):
        approval._release_manifest(release)

    publish = SimpleNamespace(
        mode="publish",
        result="match",
        archive_digest="archive",
        render_digest="render",
        observed_at=datetime(2026, 11, 3, 14, tzinfo=timezone.utc),
        page=_page(),
    )
    release = SimpleNamespace(archive_digest="archive")
    with pytest.raises(ValueError, match="binding is missing"):
        approval._require_fresh_publish((publish,), release, {"publisher_approval": {}})
    manifest = {
        "publisher_approval": {
            "asserted_at": "2026-11-03T15:00:00Z",
        },
        "binding": {
            "page_pin": {
                "identity": {
                    "site": _page().site,
                    "list_id": _page().list_id,
                    "item_id": _page().item_id,
                    "file_name": _page().file_name,
                }
            },
            "render_digest": "render",
        },
    }
    manifest["binding"]["render_digest"] = "other"
    with pytest.raises(ValueError, match="render digest"):
        approval._require_fresh_publish((publish,), release, manifest)
    manifest["binding"]["render_digest"] = "render"
    with pytest.raises(ValueError, match="predates"):
        approval._require_fresh_publish((publish,), release, manifest)
    manifest["publisher_approval"]["asserted_at"] = "2026-11-03T13:00:00Z"
    manifest["binding"]["page_pin"]["identity"]["item_id"] = "wrong"
    with pytest.raises(ValueError, match="another page"):
        approval._require_fresh_publish((publish,), release, manifest)


def test_intent_refuses_missing_epoch_or_principal() -> None:
    pin = SimpleNamespace(identity=_page())
    visible = SimpleNamespace(
        page_pin=pin,
        expected_version="3.0",
        recorded_at=_RECORDED.asserted_at,
        recorded=_RECORDED,
        approval_id="approval-1",
    )
    artifacts = SimpleNamespace(
        payload_json=b"{}",
        manifest=SimpleNamespace(render_digest="a" * 64),
    )
    with pytest.raises(ValueError, match="epoch and layout"):
        approval._new_save_intent(
            approval=visible,
            artifacts=artifacts,
            operator=_RECORDED,
            expected=SimpleNamespace(),
            issued_at=_RECORDED.asserted_at,
        )
    with pytest.raises(ValueError, match="OS principal"):
        approval._new_save_intent(
            approval=visible,
            artifacts=artifacts,
            operator=replace(_RECORDED, principal=None),
            expected=SimpleNamespace(
                pin_epoch=1,
                layout_fingerprint="b" * 64,
            ),
            issued_at=_RECORDED.asserted_at,
        )


def test_send_flow_detects_release_change_during_prompt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _copy_program(tmp_path)
    artifacts, release_result = _released(program_root, monkeypatch)
    _publish(program_root, artifacts, release_result)
    release = approval._latest_release(program_root, "acme_wins", 1)
    assert release is not None
    answers = iter(("1", "yes", "yes", "sent", "4"))
    changed = False

    def prompt(question: str) -> str:
        nonlocal changed
        answer = next(answers)
        if "Send now" in question and not changed:
            changed = True
            manifest = release.path / "manifest.json"
            manifest.write_text(
                manifest.read_text(encoding="utf-8") + "\n",
                encoding="utf-8",
            )
        return answer

    with pytest.raises(ValueError, match="INPUTS CHANGED"):
        approval.send_flow(
            program_root,
            program_id="acme",
            edition_id="acme_wins",
            issue=1,
            is_tty=lambda: True,
            prompt=prompt,
        )
