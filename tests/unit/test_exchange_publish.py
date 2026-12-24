from __future__ import annotations

import hashlib
import os
import stat
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import portalocker
import pytest

from src.core.exchange.publish import (
    ExchangeConfig,
    LockBusy,
    PublishItem,
    PublishStatus,
    RootRefused,
    exchange_lock,
    guard_path,
    guard_work_map,
    load_config,
    publish,
    resolve_root,
)


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _root(tmp_path: Path) -> tuple[Path, Path]:
    home = tmp_path / "home"
    root = home / "OneDrive" / "state" / "work" / "vertex-link"
    root.mkdir(parents=True)
    return home, root


def _item(name: str, data: bytes = b"new", kind: str = "status_update") -> PublishItem:
    return PublishItem("REQ-20261223-01", kind, "request-hash", name, data, _digest(data))


def _answer() -> str:
    return "answers/REQ-20261223-01.md"


def test_config_missing_malformed_and_sync_values(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    assert load_config(path) == ExchangeConfig(False, None)
    path.write_text("sync: on\nroot: relative\n", encoding="utf-8")
    assert load_config(path) == ExchangeConfig(True, Path("relative"))
    path.write_text("sync: off\nroot: relative\n", encoding="utf-8")
    assert load_config(path) == ExchangeConfig(False, Path("relative"))
    path.write_text("sync: 'on'\nroot: relative\n", encoding="utf-8")
    assert load_config(path).sync is True
    path.write_text("sync: 'off'\n", encoding="utf-8")
    assert load_config(path).sync is False
    for text in ("[", "[]", "sync: maybe", "sync: true\nsync: false"):
        path.write_text(text, encoding="utf-8")
        assert load_config(path) == ExchangeConfig(False, None)


def test_root_containment_original_components_and_work_map(tmp_path: Path) -> None:
    home, root = _root(tmp_path)
    assert resolve_root(root, home=home) == root.resolve()
    assert guard_path(root, root / "missing", allow_missing_leaf=True) == root / "missing"
    with pytest.raises(RootRefused):
        guard_path(root, root / "missing" / "leaf", allow_missing_leaf=True)
    (root.parent / "work-map.yaml").write_text("ok", encoding="utf-8")
    assert guard_work_map(root) == root.parent / "work-map.yaml"
    with pytest.raises(RootRefused):
        resolve_root(root.parent / "wrong", home=home)
    with pytest.raises(RootRefused):
        resolve_root(tmp_path / "else" / "vertex-link", home=home)
    with pytest.raises(RootRefused):
        guard_path(root, root.parent / "other")
    (root / "questions").mkdir()
    (root / "questions" / "leaf").write_bytes(b"leaf")
    assert guard_path(root, root / "questions" / "leaf") == root / "questions" / "leaf"
    with pytest.raises(RootRefused):
        guard_path(root, root / "questions" / "missing")


@pytest.mark.skipif(sys.platform != "win32", reason="junction creation uses Windows")
def test_junction_at_every_level_refuses_without_writes(tmp_path: Path) -> None:
    home, root = _root(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    root.rmdir()
    result = subprocess.run(["cmd", "/c", "mklink", "/J", str(root), str(outside)], capture_output=True, check=False)
    assert result.returncode == 0, result.stderr
    with pytest.raises(RootRefused):
        resolve_root(root, home=home)
    (outside / "keep").write_bytes(b"safe")
    with pytest.raises(RootRefused):
        guard_path(root, root / "keep")
    (outside / "keep").unlink()
    root.rmdir()
    root.mkdir()
    (root / "answers").mkdir()
    (root / "answers").rmdir()
    result = subprocess.run(["cmd", "/c", "mklink", "/J", str(root / "answers"), str(outside)], capture_output=True, check=False)
    assert result.returncode == 0
    assert publish(root, (_item(_answer()),), known_hashes={}, recheck=lambda _: True)[0].status is PublishStatus.REFUSED
    assert list(outside.iterdir()) == []


def test_symlink_at_root_parent_leaf_and_sibling_map(tmp_path: Path) -> None:
    home, root = _root(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    links = [(root.parent / "linked", root), (root / "leaf", outside / "leaf")]
    for link, destination in links:
        try:
            link.symlink_to(destination, target_is_directory=destination.is_dir())
        except (NotImplementedError, OSError):
            pytest.skip("symlink creation not permitted")
    with pytest.raises(RootRefused):
        resolve_root(root.parent / "linked" / "vertex-link", home=home)
    with pytest.raises(RootRefused):
        guard_path(root, root / "leaf", allow_missing_leaf=True)
    map_path = root.parent / "work-map.yaml"
    (outside / "map").write_text("safe", encoding="utf-8")
    map_path.symlink_to(outside / "map")
    with pytest.raises(RootRefused):
        guard_work_map(root)
    with pytest.raises(RootRefused):
        guard_path(root, root / "leaf" / "child", allow_missing_leaf=True)


def test_cloud_tag_allowed_but_other_reparse_and_links_refused(tmp_path: Path) -> None:
    _, root = _root(tmp_path)
    leaf = root / "leaf"
    leaf.touch()
    original = Path.lstat

    def injected(path: Path, **kwargs: object) -> os.stat_result:
        result = original(path, **kwargs)
        if path == leaf:
            return SimpleNamespace(
                st_mode=stat.S_IFREG, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT,
                st_reparse_tag=0x9000001A,
            )
        return result

    with patch.object(Path, "lstat", injected):
        assert guard_path(root, leaf) == leaf
    with patch.object(Path, "lstat", lambda path, **kwargs: (
        SimpleNamespace(st_mode=stat.S_IFREG, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT, st_reparse_tag=0xA0000003)
        if path == leaf else original(path, **kwargs)
    )), pytest.raises(RootRefused):
        guard_path(root, leaf)


def test_publish_target_allowlist_and_hashes(tmp_path: Path) -> None:
    _, root = _root(tmp_path)
    for name, kind in (("else.md", "status_update"), ("profile.md", "status_update"), ("status.md", "other"),
                       ("answers/../escape.md", "status_update"), ("answers/REQ-20261223-02.md", "status_update")):
        result = publish(root, (_item(name, kind=kind),), known_hashes={}, recheck=lambda _: True)
        assert result[0].status is PublishStatus.REFUSED
    item = _item("status.md")
    broken = PublishItem(item.request_id, item.kind, item.request_sha256, item.target_name, item.data, "wrong")
    assert publish(root, (broken,), known_hashes={}, recheck=lambda _: True)[0].status is PublishStatus.REFUSED
    assert not (root / "status.md").exists()


def test_publish_order_no_clobber_and_recheck(tmp_path: Path) -> None:
    _, root = _root(tmp_path)
    seen: list[str] = []

    def recheck(item: PublishItem) -> bool:
        seen.append(item.target_name)
        return True

    rolling = _item("status.md", b"rolling")
    answer = _item(_answer(), b"answer")
    assert [r.status for r in publish(root, (rolling, answer), known_hashes={}, recheck=recheck)] == [
        PublishStatus.WRITTEN, PublishStatus.WRITTEN,
    ]
    assert (root / "status.md").read_bytes() == b"rolling"
    assert (root / _answer()).read_bytes() == b"answer"
    assert seen == ["status.md", "status.md", _answer(), _answer()]
    assert publish(root, (answer,), known_hashes={}, recheck=lambda _: True)[0].status is PublishStatus.PRESENT
    different = _item(_answer(), b"different")
    assert publish(root, (different,), known_hashes={}, recheck=lambda _: True)[0].status is PublishStatus.REFUSED
    complete = b"---\nid: REQ-20261223-01\n---\nEND OF ANSWER\n"
    (root / _answer()).write_bytes(complete)
    known = {different.target_name: frozenset({_digest(complete)})}
    assert publish(root, (different,), known_hashes=known, recheck=lambda _: True)[0].status is PublishStatus.REFUSED
    assert (root / _answer()).read_bytes() == complete


def test_publish_replaces_only_known_incomplete_answer_and_unconditional_rolling(tmp_path: Path) -> None:
    _, root = _root(tmp_path)
    (root / "answers").mkdir()
    target = root / _answer()
    target.write_bytes(b"partial")
    item = _item(_answer())
    assert publish(root, (item,), known_hashes={}, recheck=lambda _: True)[0].status is PublishStatus.REFUSED
    assert publish(root, (item,), known_hashes={item.target_name: frozenset({_digest(b"partial")})},
                   recheck=lambda _: True)[0].status is PublishStatus.WRITTEN
    assert target.read_bytes() == b"new"
    (root / "status.md").write_bytes(b"old")
    assert publish(root, (_item("status.md"),), known_hashes={}, recheck=lambda _: True)[0].status is PublishStatus.WRITTEN
    assert (root / "status.md").read_bytes() == b"new"


def test_recheck_before_existing_and_each_rename_stops_batch(tmp_path: Path) -> None:
    _, root = _root(tmp_path)
    (root / "status.md").write_bytes(b"old")
    item = _item("status.md")
    assert publish(root, (item, _item(_answer())), known_hashes={}, recheck=lambda _: False)[0].status is PublishStatus.REFUSED
    assert (root / "status.md").read_bytes() == b"old"
    calls = 0

    def changing(_: PublishItem) -> bool:
        nonlocal calls
        calls += 1
        return calls <= 2

    with patch("src.core.exchange.publish.os.replace", side_effect=PermissionError(13, "locked")), patch(
        "src.core.exchange.publish.time.sleep"
    ):
        assert publish(root, (item,), known_hashes={}, recheck=changing)[0].status is PublishStatus.REFUSED
    assert (root / "status.md").read_bytes() == b"old"
    assert sorted(p.name for p in root.iterdir()) == ["answers", "status.md"]


def test_rename_boundaries_retries_temp_cleanup_and_no_clobber(tmp_path: Path) -> None:
    _, root = _root(tmp_path)
    item = _item(_answer())
    real_rename = os.rename
    calls: list[tuple[Path, Path]] = []
    delays: list[float] = []

    def retry_once(source: Path, target: Path) -> None:
        calls.append((source, target))
        if len(calls) == 1:
            raise PermissionError(13, "locked")
        real_rename(source, target)

    with patch("src.core.exchange.publish.os.rename", side_effect=retry_once), patch("src.core.exchange.publish.time.sleep", side_effect=delays.append):
        assert publish(root, (item,), known_hashes={}, recheck=lambda _: True)[0].status is PublishStatus.WRITTEN
    assert delays == [0.1]
    assert len(calls) == 2 and calls[0] == calls[1]
    assert calls[0][0].parent == root / "answers" and calls[0][1] == root / _answer()
    assert sorted(p.name for p in (root / "answers").iterdir()) == ["REQ-20261223-01.md"]
    replacement = _item(_answer(), b"different")
    (root / _answer()).write_bytes(b"partial")
    calls.clear()
    delays.clear()
    real_replace = os.replace

    def replace(source: Path, target: Path) -> None:
        calls.append((source, target))
        real_replace(source, target)

    with patch("src.core.exchange.publish.os.replace", side_effect=replace), patch("src.core.exchange.publish.os.rename") as rename:
        assert publish(root, (replacement,), known_hashes={replacement.target_name: frozenset({_digest(b"partial")})},
                       recheck=lambda _: True)[0].status is PublishStatus.WRITTEN
        rename.assert_not_called()
    assert len(calls) == 1 and calls[0][0].parent == root / "answers"
    (root / _answer()).unlink()
    with patch("src.core.exchange.publish.os.rename", side_effect=PermissionError(13, "locked")), patch(
        "src.core.exchange.publish.time.sleep", side_effect=delays.append
    ):
        assert publish(root, (item,), known_hashes={}, recheck=lambda _: True)[0].status is PublishStatus.FAILED
    assert delays == [0.1, 0.25]
    assert list((root / "answers").iterdir()) == []


def test_temporary_exclusive_guard_fsync_and_readback(tmp_path: Path) -> None:
    _, root = _root(tmp_path)
    item = _item("status.md")
    with patch("src.core.exchange.publish.os.fsync") as fsync, patch(
        "src.core.exchange.publish.os.replace", side_effect=PermissionError(13, "locked")
    ) as rename, patch("src.core.exchange.publish.time.sleep"):
        assert publish(root, (item,), known_hashes={}, recheck=lambda _: True)[0].status is PublishStatus.FAILED
        assert fsync.call_count == 1
        assert rename.call_count == 3
    assert sorted(path.name for path in root.iterdir()) == ["answers"]
    assert list((root / "answers").iterdir()) == []
    with patch("src.core.exchange.publish.os.open", wraps=os.open) as opened:
        assert publish(root, (item,), known_hashes={}, recheck=lambda _: True)[0].status is PublishStatus.WRITTEN
    flags = opened.call_args_list[0].args[1]
    assert flags & os.O_EXCL and flags & os.O_CREAT


@pytest.mark.parametrize(("name", "kind"), [("status.md", "status_update"), ("profile.md", "profile_update")])
def test_rolling_temp_files_are_inside_answers_and_foreign_matching_files_survive(tmp_path: Path, name: str, kind: str) -> None:
    _, root = _root(tmp_path)
    answers = root / "answers"
    answers.mkdir()
    foreign = answers / f".{name}.{'a' * 32}.tmp"
    foreign.write_bytes(b"foreign")
    unrelated = answers / f".{name}.keep.tmp"
    unrelated.write_bytes(b"keep")
    outside = root / f".{name}.{'b' * 32}.tmp"
    outside.write_bytes(b"outside")
    original = os.replace
    calls = []

    def rename(source, target):
        calls.append((source, target))
        assert source.parent == answers
        assert source.read_bytes() == b"new"
        return original(source, target)

    with patch("src.core.exchange.publish.os.replace", side_effect=rename):
        assert publish(root, (_item(name, kind=kind),), known_hashes={}, recheck=lambda _: True)[0].status is PublishStatus.WRITTEN
    assert calls[0][1] == root / name
    assert foreign.read_bytes() == b"foreign" and unrelated.read_bytes() == b"keep" and outside.read_bytes() == b"outside"
    assert (root / name).read_bytes() == b"new"
    with patch("src.core.exchange.publish.os.replace", side_effect=OSError(2, "failure")):
        assert publish(root, (_item(name, b"other", kind=kind),), known_hashes={},
                       recheck=lambda _: True)[0].status is PublishStatus.FAILED
    assert foreign.read_bytes() == b"foreign"
    assert sorted(path.name for path in answers.iterdir()) == sorted([foreign.name, unrelated.name])


def test_foreign_linked_temp_survives_and_rolling_folder_race(tmp_path: Path, monkeypatch) -> None:
    _, root = _root(tmp_path)
    answers = root / "answers"
    answers.mkdir()
    outside = tmp_path / "outside"
    outside.write_bytes(b"safe")
    linked = answers / f".status.md.{'c' * 32}.tmp"
    try:
        linked.symlink_to(outside)
    except (NotImplementedError, OSError):
        pytest.skip("symlink creation not permitted")
    assert publish(root, (_item("status.md"),), known_hashes={}, recheck=lambda _: True)[0].status is PublishStatus.WRITTEN
    assert linked.is_symlink() and outside.read_bytes() == b"safe"
    linked.unlink()
    answers.rmdir()
    original = Path.mkdir

    def raced(path, *args, **kwargs):
        if path == answers:
            original(path, *args, **kwargs)
            raise FileExistsError("other writer")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", raced)
    assert publish(root, (_item("profile.md", kind="profile_update"),), known_hashes={},
                   recheck=lambda _: True)[0].status is PublishStatus.WRITTEN


def test_lock_nonblocking_and_released(tmp_path: Path) -> None:
    with exchange_lock(tmp_path), pytest.raises(LockBusy), exchange_lock(tmp_path):
        pass
    with exchange_lock(tmp_path):
        pass
    assert [p.name for p in tmp_path.iterdir()] == ["exchange.lock"]


def test_failed_readback_stays_failed_and_wrong_target_never_created(tmp_path: Path) -> None:
    _, root = _root(tmp_path)
    item = _item("status.md")
    with patch("src.core.exchange.publish._read_target", return_value=b"wrong"):
        assert publish(root, (item,), known_hashes={}, recheck=lambda _: True)[0].status is PublishStatus.FAILED
    assert (root / "status.md").read_bytes() == b"new"


def test_root_and_guard_errors_do_not_write(tmp_path: Path) -> None:
    home, root = _root(tmp_path)
    wrong = root.parent / "not-vertex-link"
    wrong.mkdir()
    with pytest.raises(RootRefused):
        guard_path(wrong, wrong)
    with pytest.raises(RootRefused):
        guard_path(tmp_path / "vertex-link", tmp_path / "vertex-link")
    with pytest.raises(RootRefused):
        guard_work_map(root)
    (root.parent / "work-map.yaml").mkdir()
    with pytest.raises(RootRefused):
        guard_work_map(root)
    (root.parent / "work-map.yaml").rmdir()
    (root.parent / "work-map.yaml").write_bytes(b"map")
    (root / "answers").mkdir()
    (root / "answers" / "file").write_bytes(b"safe")
    with pytest.raises(RootRefused):
        guard_path(root, root / "answers" / "file" / "child")
    with patch("src.core.exchange.publish.os.path.realpath", side_effect=OSError("denied")):
        with pytest.raises(RootRefused):
            resolve_root(root, home=home)
        with pytest.raises(RootRefused):
            guard_path(root, root)
        with pytest.raises(RootRefused):
            guard_work_map(root)
    original = Path.lstat
    def inaccessible(path: Path) -> os.stat_result:
        if path == root:
            raise PermissionError("denied")
        return original(path)

    with patch.object(Path, "lstat", inaccessible), pytest.raises(RootRefused):
        resolve_root(root, home=home)


def test_root_redirect_escape_and_original_dotdot(tmp_path: Path) -> None:
    home, root = _root(tmp_path)
    (root.parent / "other").mkdir()
    with pytest.raises(RootRefused):
        guard_path(root, root / ".." / "other")
    (root.parent / "file").write_bytes(b"file")
    with pytest.raises(RootRefused):
        resolve_root(root.parent / "file" / ".." / "vertex-link", home=home)
    original = os.path.realpath
    outside = tmp_path / "outside"
    with patch("src.core.exchange.publish.os.path.realpath", side_effect=lambda value: (
        str(outside) if Path(value) == root else original(value)
    )):
        with pytest.raises(RootRefused):
            resolve_root(root, home=home)
        with pytest.raises(RootRefused):
            guard_path(root, root)
        (root.parent / "work-map.yaml").write_bytes(b"map")
        with pytest.raises(RootRefused):
            guard_work_map(root)


def test_existing_hash_recheck_refusal_and_changed_target(tmp_path: Path) -> None:
    _, root = _root(tmp_path)
    item = _item("status.md")
    (root / "status.md").write_bytes(item.data)
    assert publish(root, (item,), known_hashes={}, recheck=lambda _: False)[0].status is PublishStatus.REFUSED
    with patch("src.core.exchange.publish._read_target", side_effect=[item.data, b"changed"]):
        assert publish(root, (item,), known_hashes={}, recheck=lambda _: True)[0].status is PublishStatus.REFUSED
    with patch("src.core.exchange.publish._read_target", side_effect=[item.data, None]):
        assert publish(root, (item,), known_hashes={}, recheck=lambda _: True)[0].status is PublishStatus.REFUSED


def test_racing_target_and_cleanup_failures(tmp_path: Path) -> None:
    _, root = _root(tmp_path)
    item = _item(_answer())
    (root / "answers").mkdir()

    def appears(source: Path, target: Path) -> None:
        target.write_bytes(item.data)
        raise FileExistsError(17, "exists")

    with patch("src.core.exchange.publish.os.rename", side_effect=appears):
        assert publish(root, (item,), known_hashes={}, recheck=lambda _: True)[0].status is PublishStatus.PRESENT
    assert (root / _answer()).read_bytes() == item.data
    assert len(list((root / "answers").iterdir())) == 1
    (root / _answer()).unlink()

    def other(source: Path, target: Path) -> None:
        target.write_bytes(b"other")
        raise FileExistsError(17, "exists")

    with patch("src.core.exchange.publish.os.rename", side_effect=other):
        assert publish(root, (item,), known_hashes={}, recheck=lambda _: True)[0].status is PublishStatus.REFUSED
    assert (root / _answer()).read_bytes() == b"other"
    (root / _answer()).unlink()

    def change_on_recheck(_: PublishItem) -> bool:
        if list((root / "answers").glob("*.tmp")):
            (root / _answer()).write_bytes(b"other")
        return True

    with patch("src.core.exchange.publish.os.rename") as rename:
        assert publish(root, (item,), known_hashes={}, recheck=change_on_recheck)[0].status is PublishStatus.REFUSED
        rename.assert_not_called()
    assert (root / _answer()).read_bytes() == b"other"


def test_recheck_race_matching_target_and_unexpected_error(tmp_path: Path) -> None:
    _, root = _root(tmp_path)
    item = _item(_answer())
    (root / "answers").mkdir()

    def match_on_recheck(_: PublishItem) -> bool:
        if list((root / "answers").glob("*.tmp")):
            (root / _answer()).write_bytes(item.data)
        return True

    with patch("src.core.exchange.publish.os.rename") as rename:
        assert publish(root, (item,), known_hashes={}, recheck=match_on_recheck)[0].status is PublishStatus.PRESENT
        rename.assert_not_called()
    (root / _answer()).unlink()
    with patch("src.core.exchange.publish.os.rename", side_effect=OSError(2, "failure")):
        assert publish(root, (item,), known_hashes={}, recheck=lambda _: True)[0].status is PublishStatus.FAILED
    assert list((root / "answers").iterdir()) == []
    with patch("src.core.exchange.publish.os.open", side_effect=OSError(2, "failure")):
        assert publish(root, (item,), known_hashes={}, recheck=lambda _: True)[0].status is PublishStatus.FAILED
    assert list((root / "answers").iterdir()) == []


def test_profile_and_invalid_id_and_nonfile_targets(tmp_path: Path) -> None:
    _, root = _root(tmp_path)
    item = _item("profile.md", kind="profile_update")
    assert publish(root, (item,), known_hashes={}, recheck=lambda _: True)[0].status is PublishStatus.WRITTEN
    bad = PublishItem("../escape", "status_update", "hash", "status.md", b"x", _digest(b"x"))
    assert publish(root, (bad,), known_hashes={}, recheck=lambda _: True)[0].status is PublishStatus.REFUSED
    (root / "status.md").mkdir()
    assert publish(root, (_item("status.md"),), known_hashes={}, recheck=lambda _: True)[0].status is PublishStatus.REFUSED
    assert publish(root, (), known_hashes={}, recheck=lambda _: True) == ()


def test_lock_exception_cleanup_and_missing_state(tmp_path: Path) -> None:
    state = tmp_path / "new" / "state"
    with pytest.raises(ValueError), exchange_lock(state):
        raise ValueError("intentional")
    with exchange_lock(state):
        pass
    with patch("src.core.exchange.publish.portalocker.lock", side_effect=portalocker.exceptions.LockException("busy")), pytest.raises(LockBusy), exchange_lock(state):
        pass


def test_work_map_resolution_failure_and_temp_cleanup_failure(tmp_path: Path) -> None:
    _, root = _root(tmp_path)
    map_path = root.parent / "work-map.yaml"
    map_path.write_bytes(b"map")
    realpath = os.path.realpath
    with patch("src.core.exchange.publish.os.path.realpath", side_effect=lambda path: (
        str(tmp_path / "outside") if Path(path) == map_path else realpath(path)
    )), pytest.raises(RootRefused):
        guard_work_map(root)
    with patch("src.core.exchange.publish.os.path.realpath", side_effect=lambda path: (
        (_ for _ in ()).throw(OSError("denied")) if Path(path) == map_path else realpath(path)
    )), pytest.raises(RootRefused):
        guard_work_map(root)
    item = _item("status.md")
    original_unlink = Path.unlink

    def no_cleanup(path: Path, *args: object, **kwargs: object) -> None:
        if path.name.endswith(".tmp"):
            raise PermissionError("denied")
        original_unlink(path, *args, **kwargs)

    with patch("src.core.exchange.publish.os.replace", side_effect=OSError(2, "failure")), patch.object(
        Path, "unlink", no_cleanup
    ):
        assert publish(root, (item,), known_hashes={}, recheck=lambda _: True)[0].status is PublishStatus.FAILED
    assert len(list((root / "answers").glob("*.tmp"))) == 1
    for temp in (root / "answers").glob("*.tmp"):
        temp.unlink()


def test_recheck_precedes_answers_folder_creation(tmp_path: Path) -> None:
    _, root = _root(tmp_path)

    def recheck(_: PublishItem) -> bool:
        assert not (root / "answers").exists()
        return False

    assert publish(root, (_item(_answer()),), known_hashes={}, recheck=recheck)[0].status is PublishStatus.REFUSED
    assert not (root / "answers").exists()


def test_recheck_precedes_temporary_file_creation(tmp_path: Path) -> None:
    _, root = _root(tmp_path)

    def recheck(_: PublishItem) -> bool:
        assert not list((root / "answers").glob("*.tmp"))
        return False

    assert publish(root, (_item("status.md"),), known_hashes={}, recheck=recheck)[0].status is PublishStatus.REFUSED
    assert not list(root.iterdir())


def test_temp_identity_is_rechecked_before_every_rename(tmp_path: Path) -> None:
    _, root = _root(tmp_path)
    item = _item("status.md")
    calls = 0
    original = os.replace

    def rename(source: Path, target: Path) -> None:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise PermissionError(13, "locked")
        original(source, target)

    def recheck(_: PublishItem) -> bool:
        if calls == 1:
            temp = next((root / "answers").glob("*.tmp"))
            temp.rename(tmp_path / "ours")
            temp.write_bytes(b"foreign")
        return True

    with patch("src.core.exchange.publish.os.replace", side_effect=rename), patch(
        "src.core.exchange.publish.time.sleep"
    ):
        assert publish(root, (item,), known_hashes={}, recheck=recheck)[0].status is PublishStatus.REFUSED
    assert calls == 1
    assert not (root / "status.md").exists()
    assert (tmp_path / "ours").read_bytes() == item.data
    assert next((root / "answers").glob("*.tmp")).read_bytes() == b"foreign"


def test_temp_hash_is_rechecked_before_rename(tmp_path: Path) -> None:
    _, root = _root(tmp_path)
    item = _item("status.md")
    calls = 0

    def recheck(_: PublishItem) -> bool:
        nonlocal calls
        calls += 1
        if calls == 2:
            next((root / "answers").glob("*.tmp")).write_bytes(b"tampered")
        return True

    with patch("src.core.exchange.publish.os.replace", wraps=os.replace) as rename:
        assert publish(root, (item,), known_hashes={}, recheck=recheck)[0].status is PublishStatus.REFUSED
        rename.assert_not_called()
    assert not (root / "status.md").exists()


def test_collision_rechecks_fresh_target_bytes(tmp_path: Path) -> None:
    _, root = _root(tmp_path)
    item = _item(_answer())
    calls = 0

    def collision(source: Path, target: Path) -> None:
        target.write_bytes(item.data)
        raise FileExistsError(17, "exists")

    def recheck(_: PublishItem) -> bool:
        nonlocal calls
        calls += 1
        if calls == 4:
            (root / _answer()).write_bytes(b"foreign")
        return True

    with patch("src.core.exchange.publish.os.rename", side_effect=collision):
        assert publish(root, (item,), known_hashes={}, recheck=recheck)[0].status is PublishStatus.REFUSED
    assert calls == 4
    assert (root / _answer()).read_bytes() == b"foreign"


def test_collision_rechecks_even_when_first_bytes_differ(tmp_path: Path) -> None:
    _, root = _root(tmp_path)
    item = _item(_answer())
    calls = 0

    def collision(source: Path, target: Path) -> None:
        target.write_bytes(b"foreign")
        raise FileExistsError(17, "exists")

    def recheck(_: PublishItem) -> bool:
        nonlocal calls
        calls += 1
        if calls == 4:
            (root / _answer()).write_bytes(item.data)
        return True

    with patch("src.core.exchange.publish.os.rename", side_effect=collision):
        assert publish(root, (item,), known_hashes={}, recheck=recheck)[0].status is PublishStatus.PRESENT
    assert calls == 4
    assert (root / _answer()).read_bytes() == item.data
