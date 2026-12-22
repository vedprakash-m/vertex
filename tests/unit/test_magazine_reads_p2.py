from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess

import pytest
import yaml
from typer.testing import CliRunner

from src.commands import magazine
from src.commands import magazine_reads
from src.core.magazine.reads import (
    ReadPlan,
    ReadRequest,
    ReadSummary,
    find_download,
    ingest_readback,
    load_read_plan,
    load_read_summary as _load_read_summary,
    record_save_observation as _record_save_observation,
    resolve_read_plan,
    write_read_program,
)


FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "magazine"
NOW = datetime(2026, 12, 12, 23, tzinfo=timezone.utc)
runner = CliRunner()


def load_read_summary(
    plan: ReadPlan,
    source: Path | dict[str, object],
    *,
    now: datetime | None = None,
) -> ReadSummary:
    return _load_read_summary(
        plan,
        source,
        now=now or NOW + timedelta(minutes=1),
    )


def record_save_observation(**kwargs: object) -> dict[str, object]:
    return _record_save_observation(**kwargs, now=NOW + timedelta(minutes=1))  # type: ignore[arg-type]


@pytest.fixture(autouse=True)
def fixed_magazine_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):  # type: ignore[no-untyped-def]
            value = NOW + timedelta(minutes=1)
            return value if tz is not None else value.replace(tzinfo=None)

    monkeypatch.setattr(magazine_reads, "datetime", FrozenDateTime)


def _canonical_json(value: object) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def test_pin_plan_uses_console_default_and_writes_only_contained_program_files(
    tmp_path: Path,
) -> None:
    programs = tmp_path / "programs"
    fixture = (
        FIXTURE_ROOT
        / "acme"
        / "magazine"
        / "editions"
        / "acme_wins"
    )
    target = programs / "acme" / "magazine" / "editions" / "acme_wins"
    target.mkdir(parents=True)
    (target / "edition.yaml").write_bytes((fixture / "edition.yaml").read_bytes())

    plan = resolve_read_plan(
        ReadRequest(
            program_id="acme",
            edition_id="acme_wins",
            issue=1,
            purpose="pin",
            page_url="https://acme.invalid/teams/example/SitePages/Example.aspx",
        ),
        programs_root=programs,
        now=NOW,
    )

    assert plan.runner == "console"
    assert [key for key, _url in plan.urls] == [
        "pin-resolve",
        "site-page",
        "item",
        "file-state",
        "versions",
        "current-user",
    ]
    assert all(url.startswith("https://acme.invalid/") for _key, url in plan.urls)
    assert all("TopicHeader" not in url for _key, url in plan.urls)
    assert all("ModerationStatus" not in url for _key, url in plan.urls)

    plan_path, wrapper_path = write_read_program(plan, programs_root=programs)
    assert plan_path == (
        target
        / "issues"
        / "issue_001"
        / "browser"
        / plan.read_id
        / "plan.json"
    )
    assert wrapper_path.parent == plan_path.parent
    assert wrapper_path.name == "read_console.js"
    wrapper = wrapper_path.read_text(encoding="utf-8")
    embedded_plan = json.loads(plan_path.read_text(encoding="utf-8"))
    for entry in embedded_plan["urls"]:
        assert entry["url"] in wrapper
    assert "fetch(" in wrapper
    assert "__VERTEX_" not in wrapper


def test_pin_plan_refuses_other_site_and_missing_issue(
    tmp_path: Path,
) -> None:
    programs = tmp_path / "programs"
    target = (
        programs
        / "acme"
        / "magazine"
        / "editions"
        / "acme_wins"
    )
    target.mkdir(parents=True)
    source = (
        FIXTURE_ROOT
        / "acme"
        / "magazine"
        / "editions"
        / "acme_wins"
        / "edition.yaml"
    )
    target.joinpath("edition.yaml").write_bytes(source.read_bytes())

    with pytest.raises(ValueError, match="configured site"):
        resolve_read_plan(
            ReadRequest(
                "acme",
                "acme_wins",
                1,
                "pin",
                "https://outside.invalid/example.aspx",
            ),
            programs_root=programs,
            now=NOW,
        )
    with pytest.raises(ValueError, match="issue"):
        resolve_read_plan(
            ReadRequest("acme", "acme_wins", None, "pin", "https://acme.invalid/page.aspx"),
            programs_root=programs,
            now=NOW,
        )


def test_agent_wrapper_has_no_fetch_and_refuses_operation_overrun(
    tmp_path: Path,
) -> None:
    programs = tmp_path / "programs"
    target = programs / "acme" / "magazine" / "editions" / "acme_wins"
    target.mkdir(parents=True)
    config = yaml.safe_load(
        (
            FIXTURE_ROOT
            / "acme"
            / "magazine"
            / "editions"
            / "acme_wins"
            / "edition.yaml"
        ).read_text(encoding="utf-8")
    )
    config["sharepoint"]["page_read_runner"] = "agent"
    (target / "edition.yaml").write_text(
        yaml.safe_dump(config, sort_keys=False),
        encoding="utf-8",
    )
    plan = resolve_read_plan(
        ReadRequest(
            "acme",
            "acme_wins",
            1,
            "pin",
            "https://acme.invalid/teams/example/SitePages/Example.aspx",
        ),
        programs_root=programs,
        now=NOW,
    )
    plan_path, wrapper_path = write_read_program(plan, programs_root=programs)

    assert wrapper_path.name == "read_guest.js"
    wrapper = wrapper_path.read_text(encoding="utf-8")
    assert "fetch(" not in wrapper
    assert plan_path.read_text(encoding="utf-8").strip()
    for key, _url in plan.urls:
        assert key in wrapper

    over_budget = replace(
        plan,
        urls=tuple((f"item-{index}", "https://example.invalid") for index in range(257)),
    )
    with pytest.raises(ValueError, match="256-operation"):
        write_read_program(over_budget, programs_root=programs)


def test_generated_guest_wrapper_runs_under_node_and_python_verifies_result(
    tmp_path: Path,
) -> None:
    programs = tmp_path / "programs"
    target = programs / "acme" / "magazine" / "editions" / "acme_wins"
    target.mkdir(parents=True)
    config = yaml.safe_load(
        (
            FIXTURE_ROOT
            / "acme"
            / "magazine"
            / "editions"
            / "acme_wins"
            / "edition.yaml"
        ).read_text(encoding="utf-8")
    )
    config["sharepoint"]["page_read_runner"] = "agent"
    (target / "edition.yaml").write_text(
        yaml.safe_dump(config, sort_keys=False),
        encoding="utf-8",
    )
    plan = resolve_read_plan(
        ReadRequest(
            "acme",
            "acme_wins",
            1,
            "pin",
            (
                "https://acme.invalid/teams/example/SitePages/"
                "synthetic-newsletter.aspx"
            ),
        ),
        programs_root=programs,
        now=datetime.now(timezone.utc),
    )
    _plan_path, wrapper_path = write_read_program(plan, programs_root=programs)
    script = r"""
const fs = require("fs");
const wrapper = fs.readFileSync(process.argv[1], "utf8");
const fixtures = process.argv[2] + "/";
let body = "";
const tab = {
  goto: async url => {
    if (
      url.includes("GetFileByServerRelativeUrl") &&
      url.includes("$select=CheckOutType")
    ) {
      body = JSON.stringify({CheckOutType: 2});
    } else if (url.includes("GetFileByServerRelativeUrl")) {
      body = fs.readFileSync(fixtures + "pin-by-url.json", "utf8");
    } else if (url.includes("/sitepages/pages(")) {
      body = JSON.stringify({
        Version: "2.1",
        IsPageCheckedOutToCurrentUser: false
      });
    } else if (url.includes("/versions?")) {
      body = fs.readFileSync(fixtures + "page-versions.json", "utf8");
    } else if (url.includes("/currentuser")) {
      body = fs.readFileSync(fixtures + "current-user.json", "utf8");
    } else {
      body = fs.readFileSync(fixtures + "page-item-read.json", "utf8");
    }
    return url;
  },
  locator: () => ({innerText: async () => body})
};
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
new AsyncFunction("tab", wrapper)(tab)
  .then(value => process.stdout.write(JSON.stringify(value)))
  .catch(error => { console.error(error); process.exit(1); });
"""
    completed = subprocess.run(
        [
            "node",
            "-e",
            script,
            str(wrapper_path),
            str(FIXTURE_ROOT / "sharepoint"),
        ],
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr
    summary = load_read_summary(
        plan,
        json.loads(completed.stdout),
        now=datetime.now(timezone.utc),
    )
    assert summary.fields["page"]["item_id"] == "9001"  # type: ignore[index]
    assert summary.fields["signed_in"]["login"]  # type: ignore[index]


def test_summary_validation_checks_digest_plan_expiry_and_binding() -> None:
    plan = _plan()
    payload = _summary_payload(plan)
    summary = load_read_summary(plan, payload)

    assert summary.read_id == plan.read_id
    assert summary.fields["version"] == "7.1"

    corrupted = dict(payload)
    corrupted["version"] = "7.2"
    with pytest.raises(ValueError, match="SUMMARY CORRUPT"):
        load_read_summary(plan, corrupted)

    with pytest.raises(ValueError, match="expired"):
        load_read_summary(
            replace(plan, expires_at=NOW - timedelta(seconds=1)),
            payload,
        )


def test_summary_rejects_another_plan_and_oversized_file(
    tmp_path: Path,
) -> None:
    plan = _plan()
    payload = _summary_payload(plan)
    path = tmp_path / "summary.json"
    path.write_text(json.dumps(payload), encoding="utf-8")

    wrong = dict(payload)
    wrong["read_id"] = "read-other"
    wrong["summary_digest"] = _digest(wrong)
    with pytest.raises(ValueError, match="read_id"):
        load_read_summary(plan, wrong)

    path.write_bytes(b"x" * (64 * 1024 + 1))
    with pytest.raises(ValueError, match="64 KB"):
        load_read_summary(plan, path)


def test_read_and_record_commands_persist_pin_summary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    programs = tmp_path / "programs"
    target = (
        programs
        / "acme"
        / "magazine"
        / "editions"
        / "acme_wins"
    )
    target.mkdir(parents=True)
    target.joinpath("edition.yaml").write_bytes(
        (
            FIXTURE_ROOT
            / "acme"
            / "magazine"
            / "editions"
            / "acme_wins"
            / "edition.yaml"
        ).read_bytes()
    )
    monkeypatch.setattr(magazine_reads, "PROGRAMS_ROOT", programs)
    issued = runner.invoke(
        magazine.app,
        [
            "read",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--issue",
            "1",
            "--purpose",
            "pin",
            "--page-url",
            "https://acme.invalid/teams/example/SitePages/Example.aspx",
        ],
    )
    assert issued.exit_code == 0, issued.output
    read_id = issued.stdout.splitlines()[0].split()[-1]
    plan_path = (
        target / "issues" / "issue_001" / "browser" / read_id / "plan.json"
    )
    plan = load_read_plan(plan_path)
    payload = _summary_payload(plan)
    payload["page"] = {
        "site": plan.target["site"],
        "list_id": plan.target["list_id"],
        "item_id": "42",
        "file_name": plan.target["file_name"],
        "url": plan.target["page_url"],
    }
    payload["calls"] = [
        {"url_key": key, "outcome": "ok", "code": None}
        for key, _url in plan.urls
    ]
    payload["summary_digest"] = _digest(payload)
    source = tmp_path / "vertex-read.json"
    source.write_text(json.dumps(payload), encoding="utf-8")

    magazine_reads.record_read_command(
        "acme",
        "acme_wins",
        read_id,
        source,
    )
    summary_path = plan_path.parent / "summary.json"
    assert summary_path.read_bytes() == source.read_bytes()
    receipts = [
        json.loads(line)
        for line in (
            target / "issues" / "issue_001" / "receipts.jsonl"
        ).read_text(encoding="utf-8").splitlines()
    ]
    assert receipts[-1]["kind"] == "pin"
    assert receipts[-1]["read_id"] == read_id


def test_ingress_copies_exact_accepted_bytes_under_issue_root(
    tmp_path: Path,
) -> None:
    source = tmp_path / "incoming" / "summary.json"
    source.parent.mkdir()
    raw = b'{"ok":true}\n'
    source.write_bytes(raw)
    issue_root = tmp_path / "program" / "issues" / "issue_001"

    accepted = ingest_readback(
        source=source,
        issue_root=issue_root,
        maximum_bytes=len(raw),
    )

    assert accepted == (issue_root / source.name).resolve()
    assert accepted.read_bytes() == raw


def test_find_download_selects_newest_exact_match_and_refuses_size(
    tmp_path: Path,
) -> None:
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    older = downloads / "vertex-save-intent-1.json"
    newer = downloads / "vertex-save-intent-1 (1).json"
    wrong = downloads / "vertex-save-intent-10.json"
    older.write_text("{}", encoding="utf-8")
    newer.write_text("{}", encoding="utf-8")
    wrong.write_text("{}", encoding="utf-8")
    for path, timestamp in (
        (older, NOW.timestamp() - 2),
        (newer, NOW.timestamp() + 2),
        (wrong, NOW.timestamp() + 4),
    ):
        os.utime(path, (timestamp, timestamp))

    assert find_download(
        downloads_dir=downloads,
        kind="save",
        identifier="intent-1",
        issued_at=NOW,
        maximum_bytes=2,
    ) == newer.resolve()

    intake = downloads / "vertex-intake-status-1 (1).json"
    intake.write_text("{}", encoding="utf-8")
    os.utime(intake, (NOW.timestamp() + 5, NOW.timestamp() + 5))
    assert find_download(
        downloads_dir=downloads,
        kind="intake",
        identifier="status-1",
        issued_at=NOW,
        maximum_bytes=2,
    ) == intake.resolve()

    newer.write_text("x" * 3, encoding="utf-8")
    os.utime(newer, (NOW.timestamp() + 3, NOW.timestamp() + 3))
    with pytest.raises(ValueError, match="maximum"):
        find_download(
            downloads_dir=downloads,
            kind="save",
            identifier="intent-1",
            issued_at=NOW,
            maximum_bytes=2,
        )


@pytest.mark.parametrize(
    ("outcome", "hash_change", "expected_result"),
    [
        ("saved", False, "match"),
        ("saved", True, "mismatch"),
        ("failed", False, "failed"),
    ],
)
def test_save_download_reconciliation_closes_only_complete_results(
    tmp_path: Path,
    outcome: str,
    hash_change: bool,
    expected_result: str,
) -> None:
    path = tmp_path / "receipts.jsonl"
    field_hashes = {
        "title": "a" * 64,
        "topic": "b" * 64,
        "banner": "c" * 64,
        "description": "d" * 64,
        "canvas": "e" * 64,
        "layout": "f" * 64,
    }
    observed = dict(field_hashes)
    if hash_change:
        observed["canvas"] = "0" * 64
    intent = {
        "intent_id": "intent-1",
        "pin_epoch": 1,
        "expected_version": "7.0",
        "issued_at": "2026-12-12T19:00:00Z",
        "expires_at": "2026-12-12T22:00:00Z",
        "login": "i:0#.f|membership|account_a@example.com",
        "pinned_user_id": "17",
        "payload_fingerprint": "c" * 64,
        "layout_hash": field_hashes["layout"],
    }
    payload = {
        "schema_version": "3.0",
        "record_type": "save_observation",
        "intent_id": "intent-1",
        "pin_epoch": 1,
        "outcome": outcome,
        "page_layout_type": "Article",
        "step": "done" if outcome == "saved" else "save",
        "provider_error_code": None,
        "observed_at": "2026-12-12T20:05:00Z",
        "page": {},
        "checkout_version": "7.1" if outcome == "saved" else None,
        "version": "7.2" if outcome == "saved" else "7.0",
        "checked_out": False if outcome == "saved" else None,
        "field_hashes": observed,
        "render_digest": "1" * 64,
        "payload_fingerprint": (
            intent["payload_fingerprint"] if outcome == "saved" else None
        ),
    }
    raw = json.dumps(payload).encode()

    record = record_save_observation(
        receipts_path=path,
        intent=intent,
        observation=payload,
        download_bytes=raw,
        expected_render_digest="1" * 64,
        expected_field_hashes=field_hashes,
    )

    assert record["outcome"] == expected_result
    assert record["layout_fingerprint"] == field_hashes["layout"]
    assert record["signed_in"] == {
        "id": "17",
        "login": "i:0#.f|membership|account_a@example.com",
        "email": "",
    }
    assert record["projection_match"] is (expected_result == "match")
    assert record["download_sha256"] == hashlib.sha256(raw).hexdigest()
    assert json.loads(path.read_text(encoding="utf-8"))["outcome"] == expected_result


@pytest.mark.parametrize(
    ("intent_version", "checkout_version", "final_version"),
    [
        ("7.0", "7.0", "7.2"),
        ("7.0", "7.1", "7.1"),
        ("0.3", "0.4", "0.5"),
    ],
)
@pytest.mark.parametrize("observed_layout_matches_pin", (True, False))
def test_save_download_binds_pre_save_layout_and_accepts_checkout_advance(
    tmp_path: Path,
    intent_version: str,
    checkout_version: str,
    final_version: str,
    observed_layout_matches_pin: bool,
) -> None:
    path = tmp_path / "receipts.jsonl"
    pinned_layout = "e" * 64
    path.write_text(
        json.dumps({
            "record_type": "observation",
            "schema_version": "3.0",
            "kind": "pin",
            "result": "match",
            "read_id": "read-1",
            "observed_at": "2026-12-12T18:00:00Z",
            "reasons": [],
            "pin_epoch": 1,
            "layout_fingerprint": pinned_layout,
        }) + "\n",
        encoding="utf-8",
    )
    intent = {
        "intent_id": "intent-1",
        "pin_epoch": 1,
        "expected_version": intent_version,
        "issued_at": "2026-12-12T19:00:00Z",
        "expires_at": "2026-12-12T22:00:00Z",
        "login": "operator@example.invalid",
        "pinned_user_id": "17",
        "layout_hash": pinned_layout,
    }
    expected_hashes = {
        "title": "a" * 64,
        "topic": "b" * 64,
        "banner": "c" * 64,
        "description": "d" * 64,
        "canvas": "f" * 64,
        "layout": "0" * 64,
    }
    observed_hashes = dict(expected_hashes)
    observed_hashes["layout"] = (
        expected_hashes["layout"] if observed_layout_matches_pin else "9" * 64
    )
    observation = {
        "schema_version": "3.0",
        "record_type": "save_observation",
        "intent_id": "intent-1",
        "pin_epoch": 1,
        "outcome": "saved",
        "page_layout_type": "Article",
        "step": "done",
        "observed_at": "2026-12-12T20:05:00Z",
        "page": {},
        "checkout_version": checkout_version,
        "version": final_version,
        "checked_out": False,
        "version_changed": True,
        "field_hashes": observed_hashes,
        "render_digest": "1" * 64,
    }

    record = record_save_observation(
        receipts_path=path,
        intent=intent,
        observation=observation,
        download_bytes=json.dumps(observation).encode(),
        expected_render_digest="1" * 64,
        expected_field_hashes=expected_hashes,
    )

    assert record["outcome"] == (
        "match" if observed_layout_matches_pin else "mismatch"
    )
    assert record["field_hashes"]["layout"] == observed_hashes["layout"]
    assert record["version"] == final_version
    assert record["checkout_version"] == checkout_version
    assert record["checked_out"] is False
    assert record["layout_fingerprint"] == observed_hashes["layout"]
    assert record["pre_save_layout_fingerprint"] == pinned_layout
    if observed_layout_matches_pin:
        second_layout = observed_hashes["layout"]
        second_version = final_version.split(".")[0] + "." + str(int(final_version.split(".")[1]) + 1)
        second = {
            **observation, "intent_id": "intent-2", "observed_at": "2026-12-12T20:10:00Z",
            "checkout_version": final_version, "version": second_version,
        }
        second_record = record_save_observation(
            receipts_path=path,
            intent={**intent, "intent_id": "intent-2", "expected_version": final_version,
                    "layout_hash": second_layout},
            observation=second, download_bytes=json.dumps(second).encode(),
            expected_render_digest="1" * 64, expected_field_hashes=expected_hashes,
        )
        assert second_record["outcome"] == "match"
        assert second_record["layout_fingerprint"] == second_layout
        assert second_record["pre_save_layout_fingerprint"] == second_layout


def test_failed_save_download_closes_intent(
    tmp_path: Path,
) -> None:
    path = tmp_path / "receipts.jsonl"
    intent = {
        "intent_id": "intent-1",
        "pin_epoch": 1,
        "expected_version": "7.0",
        "issued_at": "2026-12-12T19:00:00Z",
        "expires_at": "2026-12-12T22:00:00Z",
        "login": "i:0#.f|membership|account_a@example.com",
        "pinned_user_id": "17",
        "payload_fingerprint": "c" * 64,
    }
    hashes = {
        "canvas": "a" * 64,
        "layout": "b" * 64,
    }
    intent["layout_hash"] = hashes["layout"]
    failed = {
        "schema_version": "3.0",
        "record_type": "save_observation",
        "intent_id": "intent-1",
        "pin_epoch": 1,
        "outcome": "failed",
        "step": "save",
        "error_message": "SharePoint request failed: 500",
        "discarded": True,
        "observed_at": "2026-12-12T20:00:00Z",
        "version": "7.0",
        "field_hashes": hashes,
        "render_digest": "b" * 64,
    }
    failed_record = record_save_observation(
        receipts_path=path,
        intent=intent,
        observation=failed,
        download_bytes=b"failed",
        expected_render_digest="b" * 64,
        expected_field_hashes=hashes,
    )
    assert failed_record["discarded"] is True
    assert failed_record["outcome"] == "failed"
    assert failed_record["error_message"] == "SharePoint request failed: 500"
    committed = {
        **failed, "intent_id": "intent-2", "step": "article", "draft_committed": True,
        "error_message": "Draft committed; stop and re-pin.",
        "checkout_version": "7.1", "version": "7.2", "checked_out": False,
        "page_layout_type": "Home", "layout_fingerprint": "0" * 64,
    }
    committed_record = record_save_observation(
        receipts_path=path, intent={**intent, "intent_id": "intent-2"},
        observation=committed, download_bytes=b"committed",
        expected_render_digest="b" * 64, expected_field_hashes=hashes,
    )
    assert committed_record["draft_committed"] is True
    assert committed_record["layout_fingerprint"] == "0" * 64
    assert committed_record["pre_save_layout_fingerprint"] == hashes["layout"]
    assert committed_record["version"] == "7.2"
    assert "stop and re-pin" in committed_record["error_message"]
    saved = {
        **failed,
        "outcome": "saved",
        "step": "done",
        "observed_at": "2026-12-12T20:01:00Z",
        "checkout_version": "7.1",
        "version": "7.2",
        "checked_out": False,
        "payload_fingerprint": intent["payload_fingerprint"],
    }
    with pytest.raises(ValueError, match="already closed"):
        record_save_observation(
            receipts_path=path,
            intent=intent,
            observation=saved,
            download_bytes=b"saved",
            expected_render_digest="b" * 64,
            expected_field_hashes=hashes,
        )
    assert len(path.read_text(encoding="utf-8").splitlines()) == 2


def _plan() -> ReadPlan:
    return ReadPlan(
        read_id="read-1",
        purpose="check",
        pin_epoch=1,
        issued_at=NOW - timedelta(seconds=1),
        expires_at=datetime(2099, 12, 12, 23, 9, tzinfo=timezone.utc),
        runner="agent",
        urls=(
            (
                "item",
                "https://acme.invalid/teams/example/_api/web/"
                "lists(guid'list')/items(42)",
            ),
        ),
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        target={
            "site": "https://acme.invalid/teams/example",
            "list_id": "list",
            "item_id": "42",
            "file_name": "Example.aspx",
            "page_url": "https://acme.invalid/teams/example/SitePages/Example.aspx",
        },
        root_relative=("issues", "issue_001", "browser", "read-1"),
    )


def _summary_payload(plan: ReadPlan) -> dict[str, object]:
    payload: dict[str, object] = {
        "schema_version": "3.0",
        "read_id": plan.read_id,
        "purpose": plan.purpose,
        "pin_epoch": plan.pin_epoch,
        "observed_at": plan.issued_at.astimezone(timezone.utc)
        .isoformat()
        .replace("+00:00", "Z"),
        "runner": plan.runner,
        "calls": [{"url_key": "item", "outcome": "ok", "code": None}],
        "page": dict(plan.target),
        "version": "7.1",
        "versions": [{"version": "7.1", "created": None}],
        "latest_published_version": "7.0",
        "published_at": "2026-12-12T19:00:00Z",
        "promoted_state": 2,
        "page_layout_type": "Article",
        "moderation": 0,
        "checked_out": False,
        "checkout_user_id": None,
        "signed_in": {
            "id": "17",
            "login": "i:0#.f|membership|account_a@example.com",
            "email": "account_a@example.com",
        },
        "hashes": {
            "title": hashlib.sha256(b"Example").hexdigest(),
            "topic": hashlib.sha256(b"Topic").hexdigest(),
            "banner": hashlib.sha256(b"Banner").hexdigest(),
            "description": hashlib.sha256(b"Description").hexdigest(),
            "canvas": hashlib.sha256(b"[]").hexdigest(),
            "layout": hashlib.sha256(b"{}").hexdigest(),
        },
    }
    payload["summary_digest"] = _digest(payload)
    return payload


def _digest(payload: dict[str, object]) -> str:
    unsigned = dict(payload)
    unsigned.pop("summary_digest", None)
    return hashlib.sha256(_canonical_json(unsigned)).hexdigest()
