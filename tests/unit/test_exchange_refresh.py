import hashlib
import json
from datetime import UTC, date, datetime
from pathlib import Path

from src.core.exchange import refresh

NOW = datetime(2026, 12, 23, 12, tzinfo=UTC)


def setup_exchange(tmp_path: Path) -> tuple[refresh.RefreshPaths, Path]:
    home = tmp_path / "home"
    root = home / "OneDrive" / "vertex-link"
    (root / "questions").mkdir(parents=True)
    (root / "answers").mkdir()
    state = tmp_path / "state"
    state.mkdir()
    (state / "config.yaml").write_text(f"sync: on\nroot: {root.as_posix()}\n")
    (state / "programs.yaml").write_text("programs:\n  - name: Alpha\n    aliases: []\n")
    return refresh.RefreshPaths(state, home), root


def request(root: Path, ident: str, kind: str = "status_update") -> None:
    (root / "questions" / f"{ident}.md").write_text(
        f"---\nid: {ident}\nkind: {kind}\nasked: 2026-12-23T10:00:00+00:00\n---\n1. What changed?\n"
    )


def test_disabled_missing_unavailable_and_empty(tmp_path: Path) -> None:
    paths = refresh.RefreshPaths(tmp_path / "state", tmp_path / "home")
    assert refresh.begin(paths, now=NOW).outcome == refresh.Outcome.DISABLED
    paths.state_dir.mkdir()
    (paths.state_dir / "config.yaml").write_text("sync: off\n")
    assert refresh.status(paths, now=NOW).outcome == refresh.Outcome.DISABLED
    (paths.state_dir / "config.yaml").write_text(f"sync: on\nroot: {(paths.home / 'OneDrive' / 'vertex-link').as_posix()}\n")
    assert refresh.status(paths, now=NOW).outcome == refresh.Outcome.UNAVAILABLE
    paths, root = setup_exchange(tmp_path / "other")
    assert refresh.begin(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    assert not list((root / "answers").iterdir())


def test_begin_check_attempts_later_and_receipt(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, "REQ-20261223-01")
    started = refresh.begin(paths, now=NOW)
    assert started.outcome == refresh.Outcome.INCOMPLETE
    assert started.work_orders[0].files_to_stage == ("status.md", "REQ-20261223-01.md")
    assert started.work_orders[0].questions[0].text == "What changed?"
    assert refresh.check(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert refresh.status(paths, now=NOW).open_items[0].attempts == 1
    request(root, "REQ-20261223-02", "custom")
    assert "REQ-20261223-02" in refresh.finish(paths, now=NOW).later
    assert refresh.begin(paths, now=NOW).work_orders[0].request_id == "REQ-20261223-01"


def test_quick_names_age_and_unfinished(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, "REQ-20261201-01")
    notice = refresh.quick_notice(paths, today=date(2026, 12, 23))
    assert notice and notice.open_count == 1 and notice.oldest_days == 22
    refresh.begin(paths, now=NOW)
    assert refresh.quick_notice(paths, today=date(2026, 12, 23)).unfinished


def test_map_work_order_and_unreadable_map(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, "REQ-20261223-01", "map_check")
    order = refresh.begin(paths, now=NOW).work_orders[0]
    assert order.work_map_path == root.parent / "work-map.yaml"
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert not list((root / "answers").iterdir())


def test_check_reports_findings_for_missing_drafts(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    request(root, "REQ-20261223-01")
    refresh.begin(paths, now=NOW)
    checked = refresh.check(paths, now=NOW)
    assert checked.outcome == refresh.Outcome.INCOMPLETE
    assert checked.drafts[0].file_name == "status.md"
    assert checked.drafts[0].findings


def stage(order: refresh.WorkOrder, ident: str) -> None:
    text = (f"---\nid: {ident}\nupdated: 2026-12-23T10:00:00+00:00\n"
            "data_as_of: 2026-12-23T10:00:00+00:00\nsource: vertex\n---\n\n"
            "## 1. What changed?\nAlpha: no change.\n\nEND OF ANSWER\n").encode()
    for name in order.files_to_stage:
        path = order.staging_dir / name
        path.write_bytes(text)
        path.with_name(path.stem + ".review.json").write_text(json.dumps({
            "sha256": hashlib.sha256(text).hexdigest(), "reviewer": "Reviewer", "verdict": "pass",
        }))


def test_crash_resume_and_no_second_writes(tmp_path: Path, monkeypatch) -> None:
    from src.core.exchange import publish

    paths, root = setup_exchange(tmp_path)
    ident = "REQ-20261223-01"
    request(root, ident)
    order = refresh.begin(paths, now=NOW).work_orders[0]
    stage(order, ident)
    assert refresh.check(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    original = publish._rename
    calls = []

    def crash(source, target, *, replace):
        calls.append(target.name)
        if target.name == ident + ".md":
            raise OSError("crash")
        original(source, target, replace=replace)

    monkeypatch.setattr(publish, "_rename", crash)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert calls == ["status.md", ident + ".md"]
    assert (root / "status.md").exists()
    assert not (root / "answers" / (ident + ".md")).exists()
    monkeypatch.setattr(publish, "_rename", original)
    calls = []

    def record(source, target, *, replace):
        calls.append(target.name)
        original(source, target, replace=replace)

    monkeypatch.setattr(publish, "_rename", record)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    assert calls == [ident + ".md"]
    calls.clear()
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    assert calls == []


def test_replacement_is_after_verified_new_answer(tmp_path: Path, monkeypatch) -> None:
    from src.core.exchange import publish

    paths, root = setup_exchange(tmp_path)
    older, newer = "REQ-20261223-01", "REQ-20261223-02"
    request(root, older)
    request(root, newer)
    orders = refresh.begin(paths, now=NOW).work_orders
    assert orders[0].replaced_by == newer and orders[0].files_to_stage == ()
    stage(orders[1], newer)
    original = publish._rename
    calls = []

    def record(source, target, *, replace):
        if target.name == older + ".md":
            assert (root / "answers" / (newer + ".md")).read_bytes().endswith(b"END OF ANSWER\n")
        calls.append(target.name)
        original(source, target, replace=replace)

    monkeypatch.setattr(publish, "_rename", record)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    assert calls == ["status.md", newer + ".md", older + ".md"]
    assert b"replaced by " + newer.encode() in (root / "answers" / (older + ".md")).read_bytes()


def test_begin_new_run_after_completed_and_status_attempts(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    old, new = "REQ-20261223-01", "REQ-20261223-02"
    request(root, old)
    order = refresh.begin(paths, now=NOW).work_orders[0]
    stage(order, old)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    request(root, new, "profile_update")
    assert refresh.finish(paths, now=NOW).later == (new,)
    assert refresh.begin(paths, now=NOW).work_orders[0].request_id == new
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert refresh.status(paths, now=NOW).open_items[0].attempts == 1


def test_request_change_before_and_after_freeze(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    ident = "REQ-20261223-01"
    request(root, ident)
    first = refresh.begin(paths, now=NOW).work_orders[0]
    stage(first, ident)
    (root / "questions" / (ident + ".md")).write_text(
        f"---\nid: {ident}\nkind: status_update\nasked: 2026-12-23T10:00:00+00:00\n---\n1. Changed?\n"
    )
    second = refresh.begin(paths, now=NOW).work_orders[0]
    assert second.request_sha256 != first.request_sha256
    assert not list(second.staging_dir.iterdir())
    stage(second, ident)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE


def test_missing_review_and_lost_staged_file(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    ident = "REQ-20261223-01"
    request(root, ident)
    order = refresh.begin(paths, now=NOW).work_orders[0]
    stage(order, ident)
    (order.staging_dir / "status.review.json").unlink()
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert not (root / "status.md").exists()
    stage(order, ident)
    (order.staging_dir / "status.md").unlink()
    assert refresh.check(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE


def test_busy_lock_and_unsafe_root(tmp_path: Path) -> None:
    from src.core.exchange.publish import exchange_lock

    paths, root = setup_exchange(tmp_path)
    request(root, "REQ-20261223-01")
    with exchange_lock(paths.state_dir):
        assert refresh.begin(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
        assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    (paths.state_dir / "config.yaml").write_text(f"sync: on\nroot: {(tmp_path / 'unsafe').as_posix()}\n")
    assert refresh.status(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE


def test_abrupt_crash_saves_chain_before_first_rename(tmp_path: Path, monkeypatch) -> None:
    from src.core.exchange import publish

    class Crash(BaseException):
        pass

    paths, root = setup_exchange(tmp_path)
    older, newer = "REQ-20261223-01", "REQ-20261223-02"
    request(root, older)
    request(root, newer)
    orders = refresh.begin(paths, now=NOW).work_orders
    stage(orders[1], newer)
    original = publish._rename
    calls = []

    def crash(source, target, *, replace):
        calls.append(target.name)
        receipt = json.loads((paths.state_dir / "receipt.json").read_text())
        assert receipt["frozen"] is True
        assert set(receipt["entries"]) == {older, newer}
        assert receipt["edges"] == {older: newer}
        assert receipt["entries"][older]["targets"]
        assert receipt["entries"][newer]["targets"]
        if target.name == newer + ".md":
            raise Crash()
        original(source, target, replace=replace)

    monkeypatch.setattr(publish, "_rename", crash)
    try:
        refresh.finish(paths, now=NOW)
    except Crash:
        pass
    else:
        raise AssertionError("crash was swallowed")
    assert calls == ["status.md", newer + ".md"]
    monkeypatch.setattr(publish, "_rename", original)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    assert (root / "answers" / (older + ".md")).exists()


def test_completion_freshly_rechecks_cached_verified_hash(tmp_path: Path, monkeypatch) -> None:
    paths, root = setup_exchange(tmp_path)
    ident = "REQ-20261223-01"
    request(root, ident)
    order = refresh.begin(paths, now=NOW).work_orders[0]
    stage(order, ident)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    (root / "answers" / (ident + ".md")).write_bytes(b"changed")
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE


def test_bytes_checked_are_exact_bytes_planned(tmp_path: Path, monkeypatch) -> None:
    paths, root = setup_exchange(tmp_path)
    ident = "REQ-20261223-01"
    request(root, ident)
    order = refresh.begin(paths, now=NOW).work_orders[0]
    stage(order, ident)
    original = Path.read_bytes
    changed = False

    def read(path):
        nonlocal changed
        data = original(path)
        if path == order.staging_dir / "status.md" and not changed:
            changed = True
            path.write_bytes(data.replace(b"Alpha", b"Other"))
        return data

    monkeypatch.setattr(Path, "read_bytes", read)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    assert b"Alpha" in (root / "status.md").read_bytes()


def test_program_config_variants(tmp_path: Path) -> None:
    paths, _ = setup_exchange(tmp_path)
    config = paths.state_dir / "programs.yaml"
    for text in ("programs: []", "programs: invalid", "programs:\n  - 3", "programs:\n  - name: Alpha\n    aliases: invalid"):
        config.write_text(text)
        assert refresh._programs(paths) is None
    config.write_text("programs:\n  Alpha: Alpha\n")
    assert refresh._programs(paths)[0].name == "Alpha"
    config.unlink()
    assert refresh._programs(paths) is None


def test_missing_receipt_and_corrupt_receipt(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    ident = "REQ-20261223-01"
    request(root, ident)
    assert refresh.check(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    for value in ("[]", '{"version": 2}', '{"version": 1, "root": "wrong"}', '{"version": 1, "root": "wrong", "entries": {}}'):
        (paths.state_dir / "receipt.json").write_text(value)
        assert refresh._read(paths, root) == {}
    refresh.begin(paths, now=NOW)
    (root / "questions" / (ident + ".md")).unlink()
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE


def test_recheck_and_changed_staged_bytes(tmp_path: Path) -> None:
    from src.core.exchange.publish import PublishItem

    paths, root = setup_exchange(tmp_path)
    ident = "REQ-20261223-01"
    request(root, ident)
    order = refresh.begin(paths, now=NOW).work_orders[0]
    entry = refresh._read(paths, root)["entries"][ident]
    item = PublishItem(ident, "status_update", entry["hash"], "status.md", b"x", "0" * 64)
    assert refresh._recheck(paths, root, entry, item)
    assert not refresh._recheck(paths, root, entry, PublishItem("REQ-20261223-02", "status_update", entry["hash"], "status.md", b"x", "0" * 64))
    (paths.state_dir / "config.yaml").write_text("sync: off")
    assert not refresh._recheck(paths, root, entry, item)
    (paths.state_dir / "config.yaml").write_text(f"sync: on\nroot: {root.as_posix()}\n")
    stage(order, ident)
    assert refresh.check(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    assert refresh._complete(root, {"entries": {}}) is False


def test_finish_relists_membership_after_publish(tmp_path: Path, monkeypatch) -> None:
    paths, root = setup_exchange(tmp_path)
    ident = "REQ-20261223-01"
    request(root, ident)
    order = refresh.begin(paths, now=NOW).work_orders[0]
    stage(order, ident)
    original = refresh._inbox
    reads = 0

    def changed(value):
        nonlocal reads
        reads += 1
        result = original(value)
        if reads > 1 and (root / "answers" / (ident + ".md")).exists():
            (root / "questions" / (ident + ".md")).unlink(missing_ok=True)
            return original(value)
        return result

    monkeypatch.setattr(refresh, "_inbox", changed)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE


def test_lost_staging_resets_only_unplaced_and_keeps_membership(tmp_path: Path, monkeypatch) -> None:
    from src.core.exchange import publish

    paths, root = setup_exchange(tmp_path)
    ident = "REQ-20261223-01"
    request(root, ident)
    order = refresh.begin(paths, now=NOW).work_orders[0]
    stage(order, ident)
    original = publish._rename

    def fail(source, target, *, replace):
        if target.name == ident + ".md":
            raise OSError("crash")
        original(source, target, replace=replace)

    monkeypatch.setattr(publish, "_rename", fail)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    (order.staging_dir / (ident + ".md")).unlink()
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    resumed = refresh.begin(paths, now=NOW)
    assert resumed.work_orders[0].request_id == ident
    assert resumed.work_orders[0].files_to_stage == (ident + ".md",)
    assert (root / "status.md").exists()


def test_partial_publish_does_not_use_now_invalid_frozen_bytes(tmp_path: Path, monkeypatch) -> None:
    from src.core.exchange import publish

    paths, root = setup_exchange(tmp_path)
    ident = "REQ-20261223-01"
    request(root, ident)
    order = refresh.begin(paths, now=NOW).work_orders[0]
    stage(order, ident)
    original = publish._rename

    def fail(source, target, *, replace):
        if target.name == ident + ".md":
            raise OSError("crash")
        original(source, target, replace=replace)

    monkeypatch.setattr(publish, "_rename", fail)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    (order.staging_dir / (ident + ".review.json")).unlink()
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert not (root / "answers" / (ident + ".md")).exists()


def test_hand_answer_closes_without_draft(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    ident = "REQ-20261223-01"
    request(root, ident)
    refresh.begin(paths, now=NOW)
    data = (f"---\nid: {ident}\n---\nEND OF ANSWER\n").encode()
    (root / "answers" / (ident + ".md")).write_bytes(data)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    receipt = json.loads((paths.state_dir / "receipt.json").read_text())
    assert receipt["entries"][ident]["external"] is True


def test_check_includes_new_missing_and_void_entries(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    ident = "REQ-20261223-01"
    request(root, ident)
    refresh.begin(paths, now=NOW)
    request(root, "REQ-20261223-02", "custom")
    assert any(d.request_id == "REQ-20261223-02" for d in refresh.check(paths, now=NOW).drafts)
    (root / "questions" / (ident + ".md")).unlink()
    assert any(d.request_id == ident for d in refresh.check(paths, now=NOW).drafts)


def test_stub_rechecks_newer_before_rename(tmp_path: Path, monkeypatch) -> None:
    paths, root = setup_exchange(tmp_path)
    older, newer = "REQ-20261223-01", "REQ-20261223-02"
    request(root, older)
    request(root, newer)
    orders = refresh.begin(paths, now=NOW).work_orders
    stage(orders[1], newer)
    current = refresh._newer_current
    calls = 0

    def changed(*args):
        nonlocal calls
        calls += 1
        return current(*args) if calls == 1 else False

    monkeypatch.setattr(refresh, "_newer_current", changed)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert calls == 2
    assert not (root / "answers" / (older + ".md")).exists()


def test_preexisting_incomplete_answer_is_not_owned(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    ident = "REQ-20261223-01"
    request(root, ident)
    target = root / "answers" / (ident + ".md")
    target.write_bytes(b"unfinished elsewhere")
    order = refresh.begin(paths, now=NOW).work_orders[0]
    stage(order, ident)
    report = refresh.finish(paths, now=NOW)
    assert report.outcome == refresh.Outcome.INCOMPLETE
    assert "an unfinished answer that Vertex did not write is in the way" in report.message
    assert target.read_bytes() == b"unfinished elsewhere"
    receipt = json.loads((paths.state_dir / "receipt.json").read_text())
    assert hashlib.sha256(b"unfinished elsewhere").hexdigest() not in receipt["entries"][ident].get("known", {}).get(ident + ".md", [])


def test_direct_begin_detects_lost_frozen_bytes(tmp_path: Path, monkeypatch) -> None:
    from src.core.exchange import publish

    paths, root = setup_exchange(tmp_path)
    ident = "REQ-20261223-01"
    request(root, ident)
    order = refresh.begin(paths, now=NOW).work_orders[0]
    stage(order, ident)
    original = publish._rename

    def fail(source, target, *, replace):
        if target.name == ident + ".md":
            raise OSError("crash")
        original(source, target, replace=replace)

    monkeypatch.setattr(publish, "_rename", fail)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    (order.staging_dir / (ident + ".md")).unlink()
    resumed = refresh.begin(paths, now=NOW)
    assert resumed.work_orders[0].files_to_stage == (ident + ".md",)
    assert (root / "status.md").exists()


def test_direct_begin_recovers_changed_frozen_request(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    ident = "REQ-20261223-01"
    request(root, ident)
    first = refresh.begin(paths, now=NOW).work_orders[0]
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    (root / "questions" / (ident + ".md")).write_text(
        f"---\nid: {ident}\nkind: status_update\nasked: 2026-12-23T10:00:00+00:00\n---\n1. Changed?\n"
    )
    resumed = refresh.begin(paths, now=NOW)
    assert resumed.work_orders[0].request_sha256 != first.request_sha256
    assert resumed.work_orders[0].staging_dir != first.staging_dir


def test_batch_stub_rechecks_dependency_and_hashes_one_read(tmp_path: Path, monkeypatch) -> None:
    from src.core.exchange import publish

    paths, root = setup_exchange(tmp_path)
    older, newer = "REQ-20261223-01", "REQ-20261223-02"
    request(root, older)
    request(root, newer)
    orders = refresh.begin(paths, now=NOW).work_orders
    stage(orders[1], newer)
    original = publish._rename

    def fail(source, target, *, replace):
        if target.name == older + ".md":
            raise OSError("crash")
        original(source, target, replace=replace)

    monkeypatch.setattr(publish, "_rename", fail)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    monkeypatch.setattr(refresh, "_newer_current", lambda *args: False)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert not (root / "answers" / (older + ".md")).exists()


def test_final_inbox_adopts_external_answer(tmp_path: Path, monkeypatch) -> None:
    paths, root = setup_exchange(tmp_path)
    first, second = "REQ-20261223-01", "REQ-20261223-02"
    request(root, first)
    request(root, second, "custom")
    orders = refresh.begin(paths, now=NOW).work_orders
    stage(orders[0], first)
    original = refresh.publish

    def publish_then_answer(*args, **kwargs):
        result = original(*args, **kwargs)
        (root / "answers" / (second + ".md")).write_bytes(f"---\nid: {second}\n---\nEND OF ANSWER\n".encode())
        return result

    monkeypatch.setattr(refresh, "publish", publish_then_answer)
    report = refresh.finish(paths, now=NOW)
    assert report.outcome == refresh.Outcome.COMPLETE
    receipt = json.loads((paths.state_dir / "receipt.json").read_text())
    assert receipt["entries"][second]["external"] is True


def test_frozen_check_lists_later_without_failing(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    first, later = "REQ-20261223-01", "REQ-20261223-02"
    request(root, first)
    order = refresh.begin(paths, now=NOW).work_orders[0]
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    stage(order, first)
    request(root, later, "custom")
    report = refresh.check(paths, now=NOW)
    assert report.outcome == refresh.Outcome.COMPLETE
    assert later in report.message


def test_newer_hash_is_from_the_single_target_read(tmp_path: Path, monkeypatch) -> None:
    paths, root = setup_exchange(tmp_path)
    ident = "REQ-20261223-01"
    request(root, ident)
    refresh.begin(paths, now=NOW)
    receipt = refresh._read(paths, root)
    entry = receipt["entries"][ident]
    data = b"verified"
    entry["targets"][ident + ".md"] = hashlib.sha256(data).hexdigest()
    reads = []

    def read(_root, target):
        reads.append(target)
        return data if len(reads) == 1 else b"changed"

    monkeypatch.setattr(refresh, "_read_target", read)
    assert refresh._newer_current(paths, root, receipt, ident)
    assert reads == [ident + ".md"]
