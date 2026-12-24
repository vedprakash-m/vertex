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
    assert refresh._read(paths, root)["invalid"]
    for command in (refresh.begin, refresh.check, refresh.finish, refresh.status):
        report = command(paths, now=NOW)
        assert report.outcome == refresh.Outcome.INCOMPLETE
        assert "vertex context refresh repair" in report.message
    assert refresh.quick_notice(paths, today=date(2026, 12, 23)) == refresh.Notice(1, 0, True)

    assert refresh.repair(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    refresh.begin(paths, now=NOW)
    data = receipt(paths)
    data["entries"][IDENT]["hash"] = "bad"
    save(paths, data)
    invalid = refresh._read(paths, root)
    assert invalid["invalid"] and invalid["frozen"] and invalid["entries"] == {}
    assert "vertex context refresh repair" in refresh.check(paths, now=NOW).message
    assert "vertex context refresh repair" in refresh.finish(paths, now=NOW).message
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
    assert refresh._read(paths, root)["invalid"]
    assert refresh.repair(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    refresh.begin(paths, now=NOW)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    request(root, LATER, "custom")
    assert refresh.finish(paths, now=NOW).later == (LATER,)
    assert refresh.begin(paths, now=NOW).later == (LATER,)
    assert LATER not in receipt(paths)["entries"]
    assert refresh.quick_notice(paths, today=date(2026, 12, 23)).open_count == 2


def test_repair_archives_unique_bytes_preserves_drafts_and_never_resumes(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    order = refresh.begin(paths, now=NOW).work_orders[0]
    stage(order, IDENT)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    healthy = (paths.state_dir / "receipt.json").read_bytes()
    assert refresh.repair(paths, now=NOW).message == "Nothing to repair."
    assert (paths.state_dir / "receipt.json").read_bytes() == healthy
    for damaged in (b'{"version":', b"\xff"):
        (paths.state_dir / "receipt.json").write_bytes(damaged)
        assert refresh.repair(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
        archived = sorted(paths.state_dir.glob("receipt.damaged-*.json"))
        assert archived[-1].read_bytes() == damaged
        assert not (paths.state_dir / "receipt.json").exists()
        assert (order.staging_dir / "status.md").exists()
        assert (order.staging_dir / "status.review.json").exists()
        assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    assert len(archived) == 2
    assert refresh.repair(paths, now=NOW).message == "Nothing to repair."


def test_repair_requires_lock_and_preserves_unfinished_receipt(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    refresh.begin(paths, now=NOW)
    damaged = b'{"version": 1, "entries":'
    (paths.state_dir / "receipt.json").write_bytes(damaged)
    with exchange_lock(paths.state_dir):
        assert refresh.repair(paths, now=NOW).message == "Another exchange refresh is active."
    assert (paths.state_dir / "receipt.json").read_bytes() == damaged
    assert refresh.repair(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert (root / "status.md").exists() is False


@pytest.mark.parametrize("completed", [False, True])
def test_terminal_malformed_names_author_and_never_nothing_open(tmp_path: Path, completed: bool) -> None:
    paths, root = setup_exchange(tmp_path)
    if completed:
        request(root, IDENT)
        order = refresh.begin(paths, now=NOW).work_orders[0]
        stage(order, IDENT)
        assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    (root / "questions" / "REQ-20261223-99.md").write_text("broken")
    (root / "questions" / "REQ-20261223-98.txt").write_text("broken")
    for command in (refresh.begin, refresh.check, refresh.finish, refresh.status):
        report = command(paths, now=NOW)
        assert report.outcome == refresh.Outcome.INCOMPLETE
        assert "REQ-20261223-99.md" in report.message
        assert "REQ-20261223-98.txt" in report.message
        assert "ask the author to correct them" in report.message
        assert "Nothing open" not in report.message


def test_drop_refuses_present_malformed_and_untracked_paths(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    refresh.begin(paths, now=NOW)
    assert refresh.drop(paths, IDENT, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    (root / "questions" / f"{IDENT}.md").write_text("broken")
    assert refresh.drop(paths, IDENT, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert "drop" not in refresh.status(paths, now=NOW).message
    assert refresh.drop(paths, "../unsafe", now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert refresh.drop(paths, NEW, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert IDENT in receipt(paths)["entries"]


def test_drop_missing_replacement_reissues_predecessor_with_fresh_review(tmp_path: Path, monkeypatch) -> None:
    from src.core.exchange import publish

    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    request(root, NEW)
    orders = refresh.begin(paths, now=NOW).work_orders
    old_staging = orders[0].staging_dir
    stage(orders[1], NEW)
    original = publish._rename

    def stop(source, target, *, replace):
        if target.name == f"{NEW}.md":
            raise OSError("crash")
        original(source, target, replace=replace)

    monkeypatch.setattr(publish, "_rename", stop)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    monkeypatch.setattr(publish, "_rename", original)
    (root / "questions" / f"{NEW}.md").unlink()
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert receipt(paths)["entries"][IDENT]["void"] == "replacement unavailable"
    for command in (refresh.status, refresh.finish):
        report = command(paths, now=NOW)
        assert NEW in report.message and f"vertex context refresh drop {NEW}" in report.message
    assert refresh.drop(paths, NEW, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    data = receipt(paths)
    assert set(data["entries"]) == {IDENT}
    assert data["edges"] == {} and NEW not in data["verified"]
    assert any(item["id"] == NEW and item["action"] == "dropped" for item in data["audit"])
    assert data["entries"][IDENT]["void"] is None
    assert data["entries"][IDENT]["targets"] == {}
    assert old_staging.exists()
    order = refresh.begin(paths, now=NOW).work_orders[0]
    assert order.replaced_by is None and order.files_to_stage == ("status.md", f"{IDENT}.md")
    assert order.staging_dir != old_staging
    assert not list(order.staging_dir.iterdir())
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    stage(order, IDENT)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE


def test_drop_sole_member_keeps_audit_and_closes_not_answered(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    refresh.begin(paths, now=NOW)
    (root / "questions" / f"{IDENT}.md").unlink()
    report = refresh.drop(paths, IDENT, now=NOW)
    assert report.outcome == refresh.Outcome.COMPLETE and "closed by drop" in report.message
    assert report.answered == ()
    data = receipt(paths)
    assert data["entries"] == {} and data["edges"] == {} and data["verified"] == []
    assert data["audit"][0]["id"] == IDENT and data["audit"][0]["action"] == "dropped"
    assert data["completed"] and data["closed_by_drop"]
    assert refresh.status(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    assert refresh.begin(paths, now=NOW).message == "Refresh closed by drop."
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    assert refresh.finish(paths, now=NOW).answered == ()
    assert refresh.drop(paths, IDENT, now=NOW).outcome == refresh.Outcome.COMPLETE
    assert len(receipt(paths)["audit"]) == 1


def test_repair_and_drop_do_not_change_verified_receipt(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    order = refresh.begin(paths, now=NOW).work_orders[0]
    stage(order, IDENT)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    verified = (paths.state_dir / "receipt.json").read_bytes()
    assert refresh.repair(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    assert (paths.state_dir / "receipt.json").read_bytes() == verified
    (root / "questions" / f"{IDENT}.md").unlink()
    assert refresh.drop(paths, IDENT, now=NOW).outcome == refresh.Outcome.COMPLETE
    assert receipt(paths)["audit"][0]["action"] == "dropped"


def test_drop_removes_outgoing_edges_and_keeps_audit_for_next_run(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    request(root, NEW)
    refresh.begin(paths, now=NOW)
    (root / "questions" / f"{IDENT}.md").unlink()
    assert refresh.drop(paths, IDENT, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert receipt(paths)["edges"] == {}
    assert refresh.drop(paths, IDENT, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert len(receipt(paths)["audit"]) == 1
    (root / "questions" / f"{NEW}.md").unlink()
    assert refresh.drop(paths, NEW, now=NOW).outcome == refresh.Outcome.COMPLETE
    request(root, LATER, "custom")
    assert refresh.begin(paths, now=NOW).work_orders[0].request_id == LATER
    assert [item["id"] for item in receipt(paths)["audit"]] == [IDENT, NEW]


def test_receipt_wrong_version_matching_root_is_damaged_and_other_root_is_absent(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    data = refresh._new(root)
    data["version"] = 2
    save(paths, data)
    assert refresh._read(paths, root)["invalid"]
    data["root"] = "other"
    save(paths, data)
    assert refresh._read(paths, root) == {}
    assert refresh.repair(paths, now=NOW).message == "Nothing to repair."
    assert receipt(paths) == data


def test_terminal_receipt_missing_request_and_malformed_are_diagnosed(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    order = refresh.begin(paths, now=NOW).work_orders[0]
    stage(order, IDENT)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    (root / "questions" / f"{IDENT}.md").unlink()
    for command in (refresh.begin, refresh.check, refresh.status):
        report = command(paths, now=NOW)
        assert report.outcome == refresh.Outcome.INCOMPLETE
        assert f"vertex context refresh drop {IDENT}" in report.message
    data = refresh._new(root)
    save(paths, data)
    (root / "questions" / "REQ-20261223-99.md").write_text("broken")
    assert "ask the author" in refresh.finish(paths, now=NOW).message
    assert refresh.drop(paths, IDENT, now=NOW).outcome == refresh.Outcome.INCOMPLETE


def test_repair_and_drop_exceptions_do_not_mutate_receipt(tmp_path: Path, monkeypatch) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    refresh.begin(paths, now=NOW)
    healthy = (paths.state_dir / "receipt.json").read_bytes()
    (paths.state_dir / "config.yaml").write_text("sync: off\n")
    assert refresh.repair(paths, now=NOW).outcome == refresh.Outcome.DISABLED
    assert refresh.drop(paths, IDENT, now=NOW).outcome == refresh.Outcome.DISABLED
    (paths.state_dir / "config.yaml").write_text(f"sync: on\nroot: {root.as_posix()}\n")
    (root / "questions" / f"{IDENT}.md").unlink()
    with exchange_lock(paths.state_dir):
        assert refresh.drop(paths, IDENT, now=NOW).message == "Another exchange refresh is active."
    (paths.state_dir / "receipt.json").write_bytes(b"broken")
    assert refresh.drop(paths, IDENT, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    (paths.state_dir / "receipt.json").write_bytes(healthy)
    monkeypatch.setattr(refresh, "guard_path", lambda *args, **kwargs: (_ for _ in ()).throw(RootRefused("unsafe")))
    assert refresh.drop(paths, IDENT, now=NOW).message == "unsafe"
    monkeypatch.undo()
    (paths.state_dir / "receipt.json").write_bytes(b"broken")
    original = Path.rename

    def refuse(source, target):
        raise OSError("cannot rename")

    monkeypatch.setattr(Path, "rename", refuse)
    assert refresh.repair(paths, now=NOW).outcome == refresh.Outcome.UNAVAILABLE
    assert (paths.state_dir / "receipt.json").read_bytes() == b"broken"
    monkeypatch.setattr(Path, "rename", original)
    monkeypatch.setattr(refresh, "_root", lambda *args, **kwargs: (_ for _ in ()).throw(RootRefused("unsafe")))
    assert refresh.repair(paths, now=NOW).message == "unsafe"


def test_drop_preserves_unknown_predecessor_state_and_missing_verified_list(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    request(root, NEW)
    refresh.begin(paths, now=NOW)
    data = receipt(paths)
    data["entries"][IDENT]["void"] = "request changed"
    data.pop("verified")
    save(paths, data)
    (root / "questions" / f"{NEW}.md").unlink()
    assert refresh.drop(paths, NEW, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert receipt(paths)["entries"][IDENT]["void"] == "request changed"


def test_drop_from_completed_run_keeps_remaining_verified_member(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    request(root, NEW, "custom")
    for order in refresh.begin(paths, now=NOW).work_orders:
        stage(order, order.request_id)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    (root / "questions" / f"{IDENT}.md").unlink()
    report = refresh.drop(paths, IDENT, now=NOW)
    assert report.outcome == refresh.Outcome.COMPLETE and report.answered == (NEW,)
    assert refresh.finish(paths, now=NOW).answered == (NEW,)


def _routes(paths):
    return (lambda: refresh.begin(paths, now=NOW), lambda: refresh.finish(paths, now=NOW),
            lambda: refresh.repair(paths, now=NOW), lambda: refresh.drop(paths, IDENT, now=NOW))


@pytest.mark.parametrize("location", ["same", "child", "parent"])
def test_private_state_overlap_refuses_all_writers_before_creating_anything(tmp_path: Path, location: str) -> None:
    original, root = setup_exchange(tmp_path)
    state = {"same": root, "child": root / "private", "parent": root.parent}[location]
    state.mkdir(exist_ok=True)
    (state / "config.yaml").write_text(f"sync: on\nroot: {root.as_posix()}\n")
    paths = refresh.RefreshPaths(state, original.home)
    request(root, IDENT)
    for command in _routes(paths):
        report = command()
        assert report.outcome == refresh.Outcome.INCOMPLETE and "overlap" in report.message.lower()
    assert not (state / "exchange.lock").exists()
    assert not (state / "receipt.json").exists()
    assert not (root / "status.md").exists()


@pytest.mark.parametrize("linked", ["state", "lock"])
def test_linked_private_state_or_lock_refuses_all_writers(tmp_path: Path, linked: str) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    if linked == "state":
        actual = tmp_path / "actual"
        paths.state_dir.rename(actual)
        (root / "config.yaml").write_text(f"sync: on\nroot: {root.as_posix()}\n")
        link, target = paths.state_dir, root
    else:
        target = root / "redirect.lock"
        link = paths.state_dir / "exchange.lock"
    try:
        link.symlink_to(target, target_is_directory=linked == "state")
    except (NotImplementedError, OSError):
        pytest.skip("symlink creation not permitted")
    for command in _routes(paths):
        report = command()
        assert report.outcome == refresh.Outcome.INCOMPLETE and "link" in report.message.lower()
    assert not (root / "exchange.lock").exists()
    assert not (root / "redirect.lock").exists()
    assert not (root / "receipt.json").exists()


@pytest.mark.parametrize(("field", "value"), [("root", None), ("root", ""), ("version", True),
                                              ("verified", None), ("frozen", "yes"), ("audit", {}), ("closed_by_drop", "yes")])
def test_invalid_top_level_receipt_fields_never_start_new_plan(tmp_path: Path, field: str, value) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    refresh.begin(paths, now=NOW)
    data = receipt(paths)
    data[field] = value
    save(paths, data)
    raw = (paths.state_dir / "receipt.json").read_bytes()
    assert refresh._read(paths, root)["invalid"]
    for command in (_routes(paths)[0], _routes(paths)[1], _routes(paths)[3]):
        report = command()
        assert report.outcome == refresh.Outcome.INCOMPLETE and "repair" in report.message
    assert (paths.state_dir / "receipt.json").read_bytes() == raw
    assert refresh.repair(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    assert next(paths.state_dir.glob("receipt.damaged-*.json")).read_bytes() == raw


@pytest.mark.parametrize(("field", "value"), [("remaining", None), ("remaining", ["../outside"]),
                                              ("known", {"status.md": None}), ("failure", []),
                                              ("void", []), ("external", "yes"), ("verified", None),
                                              ("staged", []), ("targets", {"../outside": "a" * 64})])
def test_invalid_consumed_entry_fields_are_damaged(tmp_path: Path, field: str, value) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    refresh.begin(paths, now=NOW)
    data = receipt(paths)
    data["entries"][IDENT][field] = value
    save(paths, data)
    assert refresh._read(paths, root)["invalid"]
    assert refresh.begin(paths, now=NOW).work_orders == ()
    assert "repair" in refresh.finish(paths, now=NOW).message


def test_repair_after_interrupted_publish_requires_new_staging_and_reviews(tmp_path: Path, monkeypatch) -> None:
    from src.core.exchange import publish

    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    request(root, NEW, "custom")
    orders = refresh.begin(paths, now=NOW).work_orders
    for order in orders:
        stage(order, order.request_id)
    original = publish._rename

    def stop(source, target, *, replace):
        if target.name == f"{NEW}.md":
            raise OSError("crash")
        original(source, target, replace=replace)

    monkeypatch.setattr(publish, "_rename", stop)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert (root / "answers" / f"{IDENT}.md").exists()
    (root / "answers" / f"{IDENT}.md").unlink()
    (root / "status.md").write_bytes(b"newer rolling bytes")
    (paths.state_dir / "receipt.json").write_bytes(b'{"version":')
    assert refresh.repair(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    assert len(list(paths.state_dir.glob("receipt.damaged-*.json"))) == 1
    assert all((order.staging_dir / f"{order.request_id}.review.json").exists() for order in orders)
    monkeypatch.setattr(publish, "_rename", original)
    new = refresh.begin(paths, now=NOW).work_orders
    assert len(new) == 2
    assert all(order.staging_dir != old.staging_dir and not list(order.staging_dir.iterdir())
               for order, old in zip(new, orders))
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert (root / "status.md").read_bytes() == b"newer rolling bytes"
    assert not (root / "answers" / f"{IDENT}.md").exists()
    assert not (root / "answers" / f"{NEW}.md").exists()


def test_drop_resets_unpublished_stub_even_before_finish_voids_it(tmp_path: Path, monkeypatch) -> None:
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
    assert receipt(paths)["entries"][IDENT]["targets"]
    assert not (root / "answers" / f"{IDENT}.md").exists()
    (root / "questions" / f"{NEW}.md").unlink()
    assert refresh.drop(paths, NEW, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert receipt(paths)["entries"][IDENT]["targets"] == {}
    assert receipt(paths)["entries"][IDENT]["planned"] == {}
    order = refresh.begin(paths, now=NOW).work_orders[0]
    assert order.files_to_stage == ("status.md", f"{IDENT}.md")
    monkeypatch.setattr(publish, "_rename", original)
    stage(order, IDENT)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE


@pytest.mark.parametrize("changed", [False, True])
def test_drop_never_reports_another_changed_or_deleted_member_answered(tmp_path: Path, changed: bool) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    request(root, NEW, "custom")
    request(root, LATER, "map_check")
    for order in refresh.begin(paths, now=NOW).work_orders:
        if order.request_id == LATER:
            (root.parent / "work-map.yaml").write_text("workstreams: []\n")
            (order.staging_dir / f"{LATER}.md").write_text(f"---\nid: {LATER}\n---\nEND OF ANSWER\n")
        else:
            stage(order, order.request_id)
    data = refresh._read(paths, root)
    for ident in (IDENT, NEW, LATER):
        data["entries"][ident]["targets"] = {f"{ident}.md": "a" * 64}
    data["verified"] = [IDENT, NEW, LATER]
    data["completed"] = True
    save(paths, data)
    for ident in (IDENT, NEW, LATER):
        answer = root / "answers" / f"{ident}.md"
        answer.write_text(f"---\nid: {ident}\n---\nEND OF ANSWER\n")
        data["entries"][ident]["targets"][f"{ident}.md"] = refresh._sha(answer.read_bytes())
    save(paths, data)
    (root / "questions" / f"{IDENT}.md").unlink()
    question = root / "questions" / f"{NEW}.md"
    if changed:
        question.write_text(question.read_text().replace("What changed?", "What changed today?"))
    else:
        question.unlink()
    report = refresh.drop(paths, IDENT, now=NOW)
    assert report.outcome == refresh.Outcome.INCOMPLETE
    assert NEW not in report.answered
    assert LATER not in report.answered
    if not changed:
        assert f"vertex context refresh drop {NEW}" in report.message


def test_completed_malformed_and_missing_member_are_both_reported(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    order = refresh.begin(paths, now=NOW).work_orders[0]
    stage(order, IDENT)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    (root / "questions" / f"{IDENT}.md").unlink()
    (root / "questions" / "REQ-20261223-99.md").write_text("broken")
    for command in (refresh.status, refresh.finish):
        report = command(paths, now=NOW)
        assert report.outcome == refresh.Outcome.INCOMPLETE
        assert "REQ-20261223-99.md" in report.message and "ask the author" in report.message
        assert IDENT in report.message and f"vertex context refresh drop {IDENT}" in report.message


def test_private_state_filesystem_aliases_and_existing_parents_are_refused(tmp_path: Path, monkeypatch) -> None:
    import os

    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    original = os.path.samefile
    calls = []

    def alias(left, right):
        calls.append((Path(left), Path(right)))
        if Path(left) == paths.state_dir.parent and Path(right) == root:
            return True
        return original(left, right)

    monkeypatch.setattr(os.path, "samefile", alias)
    for command in _routes(paths):
        report = command()
        assert report.outcome == refresh.Outcome.INCOMPLETE and "overlap" in report.message.lower()
    assert (paths.state_dir.parent, root) in calls
    assert not (paths.state_dir / "exchange.lock").exists()


@pytest.mark.parametrize("operation", ["lock", "create", "rename", "write"])
def test_private_state_guard_repeats_immediately_before_operations(tmp_path: Path, monkeypatch, operation: str) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    if operation == "rename":
        (paths.state_dir / "receipt.json").write_bytes(b"broken")
    elif operation == "write":
        refresh.begin(paths, now=NOW)
    original = refresh._guard_state
    seen = []
    calls = 0

    def guard(value, shared=None):
        nonlocal calls
        if shared is not None:
            calls += 1
            if calls == 2:
                raise RootRefused("overlap at operation")
        return original(value, shared)

    monkeypatch.setattr(refresh, "_guard_state", guard)
    if operation == "lock":
        report = refresh.begin(paths, now=NOW)
    elif operation == "create":
        original_mkdir = Path.mkdir

        def mkdir(path, *args, **kwargs):
            if path.parent == paths.state_dir / "staging":
                seen.append(path)
            return original_mkdir(path, *args, **kwargs)

        monkeypatch.setattr(Path, "mkdir", mkdir)
        report = refresh.begin(paths, now=NOW)
    elif operation == "rename":
        report = refresh.repair(paths, now=NOW)
    else:
        report = refresh.finish(paths, now=NOW)
    assert report.outcome == refresh.Outcome.INCOMPLETE and "overlap at operation" in report.message
    assert not seen


def test_repairs_with_clock_rollback_always_get_fresh_generation(tmp_path: Path) -> None:
    from datetime import timedelta

    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    first = refresh.begin(paths, now=NOW).work_orders[0]
    stage(first, IDENT)
    (paths.state_dir / "receipt.json").write_bytes(b"broken")
    assert refresh.repair(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    second = refresh.begin(paths, now=NOW).work_orders[0]
    assert second.staging_dir != first.staging_dir
    stage(second, IDENT)
    (paths.state_dir / "receipt.json").write_bytes(b"broken again")
    assert refresh.repair(paths, now=NOW - timedelta(days=1)).outcome == refresh.Outcome.COMPLETE
    third = refresh.begin(paths, now=NOW).work_orders[0]
    assert third.staging_dir not in (first.staging_dir, second.staging_dir)
    assert not list(third.staging_dir.iterdir())
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE


def test_frozen_plan_with_escaped_lone_surrogate_is_damaged(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    refresh.begin(paths, now=NOW)
    raw = (paths.state_dir / "receipt.json").read_text()
    raw = raw.replace('"planned": {}', '"planned": {"status.md": "\\ud800"}')
    raw = raw.replace('"frozen": false', '"frozen": true')
    assert "\\ud800" in raw
    (paths.state_dir / "receipt.json").write_text(raw)
    assert refresh._read(paths, root)["invalid"]
    for command in (refresh.begin, refresh.check, refresh.finish, refresh.status):
        assert "repair" in command(paths, now=NOW).message


def test_canonical_recovery_docs_name_staging_suffixes() -> None:
    repo = Path(__file__).resolve().parents[2]
    spec = (repo / "specs" / "vertex-tech-spec.md").read_text(encoding="utf-8")
    changelog = (repo / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "`-g-<32 hex characters>`" in spec and "`-reissued-<REQ-id>`" in spec
    assert "`-g-<32 hex>`" in changelog and "`-reissued-<REQ-id>`" in changelog


def test_drop_preserves_published_stub_without_reissuing_it(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    request(root, NEW)
    orders = refresh.begin(paths, now=NOW).work_orders
    stage(orders[1], NEW)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    stub = (root / "answers" / f"{IDENT}.md").read_bytes()
    (root / "questions" / f"{NEW}.md").unlink()
    assert refresh.drop(paths, NEW, now=NOW).outcome == refresh.Outcome.COMPLETE
    assert receipt(paths)["entries"][IDENT]["targets"] == {f"{IDENT}.md": refresh._sha(stub)}
    assert "staging" not in receipt(paths)["entries"][IDENT]
    assert refresh.begin(paths, now=NOW).work_orders == ()


@pytest.mark.parametrize("operation", ["begin", "stub"])
def test_exact_staging_identity_rechecked_after_lock(tmp_path: Path, monkeypatch, operation: str) -> None:
    import os

    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    if operation == "stub":
        request(root, NEW)
    original = refresh.exchange_lock
    original_same = os.path.samefile
    held = False
    exact = None

    def lock(state):
        context = original(state)

        class Locked:
            def __enter__(self):
                nonlocal held
                context.__enter__()
                held = True

            def __exit__(self, *args):
                return context.__exit__(*args)

        return Locked()

    def same(left, right):
        if held and exact is not None and Path(left) == exact and Path(right) == root:
            return True
        return original_same(left, right)

    monkeypatch.setattr(refresh, "exchange_lock", lock)
    monkeypatch.setattr(os.path, "samefile", same)
    if operation == "begin":
        exact = paths.state_dir / "staging" / f"{IDENT}-{refresh._sha((root / 'questions' / f'{IDENT}.md').read_bytes())[:12]}"
        report = refresh.begin(paths, now=NOW)
    else:
        orders = refresh.begin(paths, now=NOW).work_orders
        exact = orders[0].staging_dir
        held = False
        stage(orders[1], NEW)
        report = refresh.finish(paths, now=NOW)
    assert report.outcome == refresh.Outcome.INCOMPLETE and "overlap" in report.message.lower()
    if operation == "begin":
        assert not exact.exists()
    else:
        assert not (exact / f"{IDENT}.md").exists()


def test_deeply_nested_receipt_is_damaged_not_an_exception(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    refresh.begin(paths, now=NOW)
    raw = (paths.state_dir / "receipt.json").read_bytes()
    (paths.state_dir / "receipt.json").write_bytes(b"[" * 2000 + b"0" + b"]" * 2000)
    assert refresh._read(paths, root)["invalid"]
    for command in (refresh.begin, refresh.check, refresh.finish, refresh.status):
        assert "repair" in command(paths, now=NOW).message
    assert refresh.repair(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    assert next(paths.state_dir.glob("receipt.damaged-*.json")).read_bytes() == b"[" * 2000 + b"0" + b"]" * 2000
    assert raw


@pytest.mark.parametrize("marker", [b"broken", b"\xff"])
def test_repair_regenerates_corrupt_marker_without_touching_healthy_receipt(tmp_path: Path, marker: bytes) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, IDENT)
    order = refresh.begin(paths, now=NOW).work_orders[0]
    stage(order, IDENT)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    healthy = (paths.state_dir / "receipt.json").read_bytes()
    (paths.state_dir / "staging-generation").write_bytes(marker)
    assert refresh.repair(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    assert (paths.state_dir / "receipt.json").read_bytes() == healthy
    assert refresh._new_generation(paths) not in (None, "broken")
    request(root, NEW, "custom")
    new = refresh.begin(paths, now=NOW).work_orders[0]
    assert new.staging_dir != paths.state_dir / "staging" / f"{NEW}-{new.request_sha256[:12]}"
    assert refresh.repair(paths, now=NOW).message == "Nothing to repair."
