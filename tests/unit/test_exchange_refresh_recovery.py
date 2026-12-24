import json
from datetime import date
from pathlib import Path

import pytest
from test_exchange_refresh import NOW, request, setup_exchange, stage

from src.core.exchange import refresh
from src.core.exchange.publish import RootRefused, exchange_lock

IDENT = "REQ-20261223-01"
NEW = "REQ-20261223-02"
LATER = "REQ-20261223-03"


def receipt(paths: refresh.RefreshPaths) -> dict:
    return json.loads((paths.state_dir / "receipt.json").read_text(encoding="utf-8"))


def save(paths: refresh.RefreshPaths, data: dict) -> None:
    (paths.state_dir / "receipt.json").write_text(json.dumps(data), encoding="utf-8")


def test_unreadable_receipt_and_invalid_entries_fail_closed(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    assert refresh.begin(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    (paths.state_dir / "receipt.json").write_bytes(b"\xff")
    assert refresh._read(paths, root) == {}
    assert refresh.status(paths, now=NOW).open_items[0].attempts == 0
    assert refresh.check(paths, now=NOW).message == "No readable receipt; run begin."
    assert refresh.finish(paths, now=NOW).message == "No readable receipt; run begin."
    assert refresh.quick_notice(paths, today=date(2026, 12, 23)) == refresh.Notice(1, 0, False)

    refresh.begin(paths, now=NOW)
    data = receipt(paths)
    data["entries"][IDENT]["hash"] = "bad"
    save(paths, data)
    invalid = refresh._read(paths, root)
    assert invalid["invalid"] and invalid["frozen"] and invalid["entries"] == {}
    assert refresh.check(paths, now=NOW).message == "The refresh receipt contains malformed entries."
    assert refresh.finish(paths, now=NOW).message == "The refresh receipt contains malformed entries."
    assert refresh.quick_notice(paths, today=date(2026, 12, 23)).unfinished
    assert refresh.begin(paths, now=NOW).work_orders == ()
    assert not (root / "status.md").exists()


def test_missing_root_folder_and_unsafe_root_are_distinct(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    root.rename(root.with_name("moved"))
    for command in (refresh.begin, refresh.finish, refresh.status, refresh.check):
        assert command(paths, now=NOW).outcome == refresh.Outcome.UNAVAILABLE
    with pytest.raises(OSError):
        refresh.quick_notice(paths, today=date(2026, 12, 23))
    root.with_name("moved").rename(root)
    (root / "questions").rename(root / "old-questions")
    for command in (refresh.begin, refresh.finish, refresh.status, refresh.check):
        assert command(paths, now=NOW).outcome == refresh.Outcome.UNAVAILABLE
    with pytest.raises(OSError):
        refresh.quick_notice(paths, today=date(2026, 12, 23))
    (paths.state_dir / "config.yaml").write_text(f"sync: on\nroot: {(tmp_path / 'unsafe').as_posix()}\n")
    for command in (refresh.begin, refresh.finish, refresh.status, refresh.check):
        assert command(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    with pytest.raises(RootRefused):
        refresh.quick_notice(paths, today=date(2026, 12, 23))


def test_disabled_commands_and_locked_commands_leave_no_receipt(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    (paths.state_dir / "config.yaml").write_text("sync: off\n")
    for command in (refresh.begin, refresh.finish, refresh.status, refresh.check):
        assert command(paths, now=NOW).outcome == refresh.Outcome.DISABLED
    assert refresh.quick_notice(paths, today=date(2026, 12, 23)) is None
    (paths.state_dir / "config.yaml").write_text(f"sync: on\nroot: {root.as_posix()}\n")
    with exchange_lock(paths.state_dir):
        for command in (refresh.begin, refresh.finish):
            result = command(paths, now=NOW)
            assert result.outcome == refresh.Outcome.INCOMPLETE
            assert result.message == "Another exchange refresh is active."
        assert refresh.status(paths, now=NOW).open_items[0].request_id == IDENT
        assert refresh.check(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert not (paths.state_dir / "receipt.json").exists()
    assert refresh.begin(paths, now=NOW).work_orders[0].request_id == IDENT


def test_frozen_changed_request_is_voided_and_begin_issues_new_work(tmp_path: Path, monkeypatch) -> None:
    from src.core.exchange import publish

    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    old = refresh.begin(paths, now=NOW).work_orders[0]
    stage(old, IDENT)
    original = publish._rename

    def stop(source, target, *, replace):
        if target.name == f"{IDENT}.md":
            raise OSError("crash")
        original(source, target, replace=replace)

    monkeypatch.setattr(publish, "_rename", stop)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert (root / "status.md").exists()
    question = root / "questions" / f"{IDENT}.md"
    question.write_text(question.read_text().replace("What changed?", "What changed today?"))
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    data = receipt(paths)
    assert data["entries"][IDENT]["void"] == "request changed"
    assert data["entries"][IDENT]["attempts"] == 2
    assert IDENT not in data["verified"]
    assert refresh.check(paths, now=NOW).drafts[0].findings[0].code == "void"
    assert refresh.status(paths, now=NOW).open_items[0].last_failure == "request changed"
    new = refresh.begin(paths, now=NOW).work_orders[0]
    assert new.request_sha256 != old.request_sha256 and new.staging_dir != old.staging_dir
    assert not list(new.staging_dir.iterdir())
    assert receipt(paths)["entries"][IDENT]["attempts"] == 2
    stage(new, IDENT)
    monkeypatch.setattr(publish, "_rename", original)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE


def test_lost_staged_bytes_voids_then_retries_only_unplaced(tmp_path: Path, monkeypatch) -> None:
    from src.core.exchange import publish

    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    order = refresh.begin(paths, now=NOW).work_orders[0]
    stage(order, IDENT)
    original = publish._rename

    def stop(source, target, *, replace):
        if target.name == f"{IDENT}.md":
            raise OSError("crash")
        original(source, target, replace=replace)

    monkeypatch.setattr(publish, "_rename", stop)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert (root / "status.md").exists()
    (order.staging_dir / f"{IDENT}.md").write_bytes(b"damaged")
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert receipt(paths)["entries"][IDENT]["void"] == "staged bytes lost"
    assert refresh.status(paths, now=NOW).open_items[0].last_failure == "staged bytes lost"
    assert refresh.check(paths, now=NOW).drafts[0].findings[0].code == "void"
    resumed = refresh.begin(paths, now=NOW).work_orders[0]
    assert resumed.files_to_stage == (f"{IDENT}.md",)
    assert receipt(paths)["entries"][IDENT]["targets"] == {"status.md": refresh._sha((root / "status.md").read_bytes())}
    stage(resumed, IDENT)
    monkeypatch.setattr(publish, "_rename", original)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE


def test_missing_map_blocks_only_that_request_and_status_reports_metadata(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, IDENT, "map_check")
    (root / "questions" / "REQ-20261223-99.txt").write_text("bad")
    (root / "questions" / "REQ-20261223-98.md").write_text("bad")
    (root / "questions" / "REQ-20261223-97 conflict.md").write_text("bad")
    order = refresh.begin(paths, now=NOW).work_orders[0]
    assert order.work_map_path == root.parent / "work-map.yaml"
    assert refresh.status(paths, now=NOW).malformed[0].name == "REQ-20261223-98.md"
    assert refresh.status(paths, now=NOW).conflicts == ("REQ-20261223-97 conflict.md",)
    stage(order, IDENT)
    assert refresh.check(paths, now=NOW).drafts[0].findings[-1].code == "work_map"
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert not (root / "answers" / f"{IDENT}.md").exists()
    assert refresh.status(paths, now=NOW).open_items[0].attempts == 1


def test_quick_notice_names_only_and_invalid_date(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    (root / "questions" / "REQ-20261399-01.md").write_text("not a valid request")
    (root / "questions" / "REQ-20261201-01.md").write_text("not a valid request")
    (root / "answers" / "REQ-20261201-01.md").write_text("incomplete")
    assert refresh.quick_notice(paths, today=date(2026, 12, 23)) == refresh.Notice(1, None, False)
    (root / "questions" / "REQ-20261201-02.md").write_text("not a valid request")
    assert refresh.quick_notice(paths, today=date(2026, 12, 23)) == refresh.Notice(2, 22, False)
    assert refresh.status(paths, now=NOW).malformed


def test_completed_run_rechecks_current_request_and_reports_later(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    order = refresh.begin(paths, now=NOW).work_orders[0]
    stage(order, IDENT)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    request(root, LATER, "custom")
    assert refresh.finish(paths, now=NOW).later == (LATER,)
    assert refresh.finish(paths, now=NOW).answered == (IDENT,)
    assert refresh.status(paths, now=NOW).open_items[0].request_id == LATER
    assert refresh.begin(paths, now=NOW).work_orders[0].request_id == LATER


def test_voided_replacement_recovers_without_discarding_membership(tmp_path: Path, monkeypatch) -> None:
    from src.core.exchange import publish

    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    request(root, NEW)
    orders = refresh.begin(paths, now=NOW).work_orders
    stage(orders[1], NEW)
    original = publish._rename

    def stop(source, target, *, replace):
        if target.name == f"{NEW}.md":
            raise OSError("crash")
        original(source, target, replace=replace)

    monkeypatch.setattr(publish, "_rename", stop)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    data = receipt(paths)
    assert data["edges"] == {IDENT: NEW}
    assert data["entries"][IDENT]["targets"]
    assert not (root / "answers" / f"{IDENT}.md").exists()
    data["entries"][NEW]["void"] = "staged bytes lost"
    data["entries"][IDENT]["void"] = "replacement unavailable"
    save(paths, data)
    resumed = refresh.begin(paths, now=NOW)
    assert [order.request_id for order in resumed.work_orders] == [IDENT, NEW]
    assert resumed.work_orders[0].replaced_by == NEW
    assert resumed.work_orders[0].files_to_stage == ()
    assert receipt(paths)["entries"][IDENT]["void"] is None
    monkeypatch.setattr(publish, "_rename", original)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE


def test_missing_request_and_program_config_are_reported(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    refresh.begin(paths, now=NOW)
    (paths.state_dir / "programs.yaml").unlink()
    assert refresh.check(paths, now=NOW).message == "Program configuration is missing or invalid."
    (root / "questions" / f"{IDENT}.md").unlink()
    assert refresh.check(paths, now=NOW).drafts[0].findings[0].code == "missing_request"
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert receipt(paths)["entries"][IDENT]["void"] == "request is missing"
    assert refresh.status(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE


def test_existing_complete_answer_is_verified_and_status_keeps_attempts(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    assert refresh.begin(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    answer = root / "answers" / f"{IDENT}.md"
    answer.write_text(f"---\nid: {IDENT}\n---\nEND OF ANSWER\n")
    assert refresh.check(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    data = receipt(paths)
    assert data["entries"][IDENT]["external"] is True
    assert data["entries"][IDENT]["attempts"] == 2
    assert refresh.status(paths, now=NOW).answered == (IDENT,)
    assert not (root / "status.md").exists()
    answer.write_text("changed")
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert refresh.status(paths, now=NOW).open_items[0].request_id == IDENT


def test_receipt_shape_and_frozen_later_requests(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    refresh.begin(paths, now=NOW)
    data = receipt(paths)
    data["entries"] = []
    save(paths, data)
    assert refresh._read(paths, root) == {}
    refresh.begin(paths, now=NOW)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    request(root, LATER, "custom")
    assert refresh.finish(paths, now=NOW).later == (LATER,)
    assert refresh.begin(paths, now=NOW).later == (LATER,)
    assert LATER not in receipt(paths)["entries"]
    assert refresh.quick_notice(paths, today=date(2026, 12, 23)).open_count == 2
