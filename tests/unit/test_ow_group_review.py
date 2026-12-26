from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from cli import app
from src.commands import migrate, signals
from src.core.journal import append_review_decision, append_signal, get_reviews_path, load_latest_review_decisions, read_review_log
from src.core.models import Confidence
from src.core.models_v2 import ReviewPolicy, Signal, SignalReviewDecision
from src.core.signal_review import compute_auto_approval_policies, signal_is_approved_for_evidence
from src.core.m365_signal_corpus import load_approved_m365_corpus_signals


NOW = datetime(2026, 6, 1, 12, tzinfo=timezone.utc)
runner = CliRunner()


def _root(tmp_path: Path, monkeypatch) -> Path:
    root = tmp_path / "programs"
    (root / "acme").mkdir(parents=True)
    (root / "acme" / "program.yaml").write_text(
        "schema_version: '2.0'\nid: acme\nname: Acme\nstorage_backend: file\n", encoding="utf-8",
    )
    monkeypatch.setattr(signals, "PROGRAMS_ROOT", root)
    return root


def _signal(id: str, *, key: str = "thread", timestamp: datetime = NOW, **metadata) -> Signal:
    review_policy = metadata.pop("review_policy", None)
    return Signal(id, timestamp, "workiq/email", "acme", "ws", (), "PRIVATE BODY " + id,
                  None, Confidence.MEDIUM, {"thread_id": key, "record_subject": "Subject", **metadata},
                  review_policy=review_policy)


def _seed(root: Path, *entries: Signal) -> None:
    for entry in entries:
        append_signal(entry, programs_root=root)


def _run(*args: str):
    return runner.invoke(app, ["signals", *args, "--program", "acme"])


def _group(root: Path) -> str:
    from src.core.group_review import list_signal_groups
    return next(iter(list_signal_groups("acme", programs_root=root)))["id"]


def _token(root: Path) -> str:
    from src.core.group_review import list_signal_groups
    group = next(iter(list_signal_groups("acme", programs_root=root)))
    return f"{group['id']}:{group['count']}:{group['digest']}"


def _decide(token: str, *, batch: str = "b1", decision: str = "approve", words: str = "reason"):
    return _run("decide", "--decision", decision, "--group", token, "--reviewer", "casey",
                "--words", words, "--batch-id", batch)


def test_group_review_line_expands_and_later_single_wins(tmp_path, monkeypatch):
    root = _root(tmp_path, monkeypatch)
    _seed(root, _signal("a"), _signal("b"))
    assert _decide(_token(root)).exit_code == 0
    append_review_decision("acme", SignalReviewDecision("a", "dismissed", datetime.now(timezone.utc) + timedelta(seconds=1), "casey"), root)
    append_review_decision("acme", SignalReviewDecision("a", "approved", datetime.now(timezone.utc) - timedelta(days=1), "automatic"), root)
    latest = load_latest_review_decisions("acme", programs_root=root)
    assert latest["a"].decision == "dismissed"
    assert latest["b"].batch_id == "b1"
    assert len(read_review_log("acme", programs_root=root)) == 4


def test_group_decide_refuses_changed_group_or_reused_batch_id(tmp_path, monkeypatch):
    root = _root(tmp_path, monkeypatch)
    _seed(root, _signal("a"), _signal("b", key="other"))
    tokens = []
    from src.core.group_review import list_signal_groups
    tokens = [f"{g['id']}:{g['count']}:{g['digest']}" for g in list_signal_groups("acme", programs_root=root)]
    _seed(root, _signal("c", key="other"))
    result = _run("decide", "--decision", "approve", "--group", tokens[0], "--group", tokens[1],
                  "--reviewer", "casey", "--words", "reason", "--batch-id", "b1")
    assert result.exit_code != 0
    assert not get_reviews_path("acme", root).exists()
    unchanged = next(g for g in list_signal_groups("acme", programs_root=root) if g["count"] == 1)
    token = f"{unchanged['id']}:{unchanged['count']}:{unchanged['digest']}"
    assert _decide(token).exit_code == 0
    before = get_reviews_path("acme", root).read_bytes()
    assert _decide(token).exit_code == 0
    assert get_reviews_path("acme", root).read_bytes() == before
    assert _decide(token, words="different").exit_code != 0
    assert get_reviews_path("acme", root).read_bytes() == before


def test_undo_batch_skips_later_decisions(tmp_path, monkeypatch):
    root = _root(tmp_path, monkeypatch)
    _seed(root, _signal("a"), _signal("b"))
    assert _decide(_token(root)).exit_code == 0
    append_review_decision("acme", SignalReviewDecision("a", "dismissed", datetime.now(timezone.utc) + timedelta(seconds=1), "casey"), root)
    result = _run("reopen", "--undo-batch", "b1", "--reviewer", "casey", "--words", "undo")
    assert result.exit_code == 0 and "a" in result.output
    assert load_latest_review_decisions("acme", programs_root=root)["a"].decision == "dismissed"
    assert load_latest_review_decisions("acme", programs_root=root)["b"].decision == "deferred"
    before = get_reviews_path("acme", root).read_bytes()
    assert _run("reopen", "--undo-batch", "b1", "--reviewer", "casey", "--words", "again").exit_code == 0
    assert get_reviews_path("acme", root).read_bytes() == before
    assert _run("reopen", "--undo-batch", "missing", "--reviewer", "casey", "--words", "again").exit_code != 0


def test_group_decide_refuses_sqlite(tmp_path, monkeypatch):
    root = _root(tmp_path, monkeypatch)
    _seed(root, _signal("a"))
    from src.core import program_fact_store
    monkeypatch.setattr(program_fact_store, "resolve_fact_sor_mode", lambda **kwargs: "primary")
    assert _decide(_token(root)).exit_code != 0
    assert _run("reopen", "--undo-batch", "missing", "--reviewer", "casey", "--words", "x").exit_code != 0
    assert not get_reviews_path("acme", root).exists()


@pytest.mark.parametrize("target", ["sqlite", "file"])
@pytest.mark.parametrize("dry", [True, False])
def test_migrate_refuses_group_review_log(tmp_path, monkeypatch, target, dry):
    root = _root(tmp_path, monkeypatch)
    _seed(root, _signal("a"))
    assert _decide(_token(root)).exit_code == 0
    path = get_reviews_path("acme", root)
    rotated = path.parent / "rotated"
    rotated.mkdir()
    (rotated / "reviews.20260601T000000Z.1.jsonl").write_bytes(path.read_bytes())
    path.unlink()
    with pytest.raises(Exception, match="group_review"):
        migrate.run_storage_migration(program_id="acme", target_backend=target, programs_root=root, dry_run=dry)


def test_signal_groups_list_has_no_body(tmp_path, monkeypatch):
    root = _root(tmp_path, monkeypatch)
    _seed(root, _signal("a", label_unverified=True))
    result = _run("groups", "--format", "json")
    assert result.exit_code == 0
    group = json.loads(result.output)[0]
    assert group["unverified_label_count"] == 1
    assert "PRIVATE BODY" not in result.output
    assert "text" not in group and "preview" not in group and "body" not in group


def test_group_decisions_do_not_train(tmp_path, monkeypatch):
    root = _root(tmp_path, monkeypatch)
    entries = tuple(_signal(str(i), key=str(i), review_policy=ReviewPolicy.PENDING) for i in range(12))
    _seed(root, *entries)
    for index in range(10):
        append_review_decision("acme", SignalReviewDecision(str(index), "approved", NOW, "casey"), root)
    assert compute_auto_approval_policies(entries, load_latest_review_decisions("acme", programs_root=root), min_sample=10)
    from src.core.group_review import list_signal_groups
    for g in list_signal_groups("acme", programs_root=root):
        assert _decide(f"{g['id']}:{g['count']}:{g['digest']}", batch=g["id"]).exit_code == 0
    states = load_latest_review_decisions("acme", programs_root=root)
    assert signal_is_approved_for_evidence(entries[10], states), (states.get("10"), states.get("11"), list_signal_groups("acme", programs_root=root), get_reviews_path("acme", root).read_text())
    assert not compute_auto_approval_policies(entries, states, min_sample=11)
    corpus = {s.id for s in load_approved_m365_corpus_signals(
        "acme", as_of=NOW + timedelta(days=1), programs_root=root,
    )}
    assert entries[0].id in corpus and entries[10].id not in corpus
    assert not (root / "acme" / "_feedback" / "salience_events.jsonl").exists()


def test_group_dismiss_and_undo_do_not_train(tmp_path, monkeypatch):
    root = _root(tmp_path, monkeypatch)
    _seed(root, _signal("a", review_policy=ReviewPolicy.PENDING), _signal("b", key="other", review_policy=ReviewPolicy.PENDING))
    from src.core.group_review import list_signal_groups
    group = list_signal_groups("acme", programs_root=root)[0]
    token = f"{group['id']}:{group['count']}:{group['digest']}"
    assert _decide(token, decision="dismiss").exit_code == 0
    assert _run("reopen", "--undo-batch", "b1", "--reviewer", "casey", "--words", "undo").exit_code == 0
    states = load_latest_review_decisions("acme", programs_root=root)
    assert any(state.decision == "deferred" and state.batch_id is not None for state in states.values())
    assert not compute_auto_approval_policies((_signal("a"), _signal("b", key="other")), states, min_sample=1)
    assert not load_approved_m365_corpus_signals("acme", as_of=NOW + timedelta(days=1), programs_root=root)


def test_group_decide_refuses_torn_tail_and_dry_run_writes_nothing(tmp_path, monkeypatch):
    root = _root(tmp_path, monkeypatch)
    _seed(root, _signal("a"))
    token = _token(root)
    result = _run("decide", "--decision", "approve", "--group", token, "--reviewer", "casey",
                  "--words", "reason", "--batch-id", "b1", "--dry-run")
    assert result.exit_code == 0 and "b1" in result.output
    assert not get_reviews_path("acme", root).exists()
    path = get_reviews_path("acme", root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'{"record_type":"review"}')
    before = path.read_bytes()
    result = _decide(token)
    assert result.exit_code != 0 and "newline" in result.output and "PRIVATE BODY" not in result.output
    assert path.read_bytes() == before


def test_equal_time_keeps_file_order_and_catchup_stays_per_record(tmp_path, monkeypatch):
    root = _root(tmp_path, monkeypatch)
    from dataclasses import replace
    _seed(root, replace(_signal("a"), source="vertex/catchup"), replace(_signal("b"), source="vertex/catchup"))
    from src.core.group_review import list_signal_groups
    assert len(list_signal_groups("acme", programs_root=root)) == 2
    token = _token(root)
    assert _decide(token).exit_code == 0
    path = get_reviews_path("acme", root)
    record = json.loads(path.read_text(encoding="utf-8"))
    member = record["groups"][0]["members"][0]
    append_review_decision("acme", SignalReviewDecision(member, "dismissed", datetime.fromisoformat(record["reviewed_at"]), "casey"), root)
    assert load_latest_review_decisions("acme", programs_root=root)[member].decision == "dismissed"


def test_group_tokens_and_reopen_guards(tmp_path, monkeypatch):
    from src.core.group_review import parse_group_tokens
    for tokens in ([], ["bad"], ["id:no:digest"], ["id:0:digest"], ["id:1:digest", "id:1:digest"]):
        with pytest.raises(ValueError):
            parse_group_tokens(tokens)
    root = _root(tmp_path, monkeypatch)
    _seed(root, _signal("a"), _signal("b", key="other"))
    from src.core.group_review import list_signal_groups
    groups = list_signal_groups("acme", programs_root=root)
    token = f"{groups[0]['id']}:{groups[0]['count']}:{groups[0]['digest']}"
    assert _decide(token).exit_code == 0
    assert _run("reopen", "--undo-batch", "b1", "--group", groups[1]["id"], "--reviewer", "casey",
                "--words", "x").exit_code != 0
    assert _run("reopen", "--undo-batch", "b1", "--group", groups[0]["id"], "--reviewer", "casey",
                "--words", "x", "--dry-run").exit_code == 0
    assert _run("reopen", "--undo-batch", "b1", "--group", groups[0]["id"], "--reviewer", "casey",
                "--words", "x").exit_code == 0
    path = get_reviews_path("acme", root)
    undo = json.loads(path.read_text().splitlines()[-1])["batch_id"]
    assert _run("reopen", "--undo-batch", undo, "--reviewer", "casey", "--words", "again").exit_code != 0


def test_meeting_series_and_record_fallback(tmp_path, monkeypatch):
    root = _root(tmp_path, monkeypatch)
    from dataclasses import replace
    _seed(root, replace(_signal("a"), metadata={"series_master_id": "series"}),
          replace(_signal("b"), metadata={"series_id": "series"}),
          replace(_signal("c"), metadata={}),
          replace(_signal("d"), metadata={}))
    from src.core.group_review import list_signal_groups
    groups = list_signal_groups("acme", programs_root=root)
    assert sorted(g["count"] for g in groups) == [1, 1, 2]


def test_trust_census_reads_expanded_group_decisions(tmp_path, monkeypatch):
    from scripts import trust_census
    root = _root(tmp_path, monkeypatch)
    monkeypatch.setattr(trust_census, "PROGRAMS_ROOT", root)
    _seed(root, _signal("a"), _signal("b"))
    assert _decide(_token(root)).exit_code == 0
    census = trust_census._census_program("acme")
    assert census["review_decisions"] == {"approved": 2, "dismissed": 0, "deferred": 0, "pending": 0}


def test_only_email_threads_group_other_sources_stay_per_record(tmp_path, monkeypatch):
    from dataclasses import replace
    root = _root(tmp_path, monkeypatch)
    _seed(root, _signal("a"), _signal("b"),
          replace(_signal("c"), source="teams"),
          replace(_signal("d"), source="teams"),
          replace(_signal("e"), source="workiq/chat"),
          replace(_signal("f"), source="manual"),
          replace(_signal("g"), source="custom", metadata={"source_type": "email", "thread_id": "thread"}),
          replace(_signal("h"), source="teams", metadata={"source_type": "email", "thread_id": "thread"}))
    from src.core.group_review import list_signal_groups
    groups = list_signal_groups("acme", programs_root=root)
    assert sorted(g["count"] for g in groups) == [1, 1, 1, 1, 4]


def test_duplicate_signal_id_across_groups_is_flagged_and_refused_atomically(tmp_path, monkeypatch):
    root = _root(tmp_path, monkeypatch)
    _seed(root, _signal("same", key="one"), _signal("same", key="two"), _signal("safe", key="safe"))
    from src.core.group_review import list_signal_groups
    groups = list_signal_groups("acme", programs_root=root)
    assert sum(g.get("ambiguous") is True for g in groups) == 2
    assert all(g.get("ambiguous_signal_ids") == ["same"] for g in groups if g.get("ambiguous"))
    safe = next(g for g in groups if not g.get("ambiguous"))
    unsafe = next(g for g in groups if g.get("ambiguous"))
    result = _run("decide", "--decision", "approve", "--group",
                  f"{safe['id']}:{safe['count']}:{safe['digest']}", "--group",
                  f"{unsafe['id']}:{unsafe['count']}:{unsafe['digest']}",
                  "--reviewer", "casey", "--words", "reason", "--batch-id", "b1")
    assert result.exit_code != 0 and "ambiguous" in result.output.lower()
    assert not get_reviews_path("acme", root).exists()
    human = _run("groups")
    assert human.exit_code == 0 and "ambiguous" in human.output.lower()


def test_conflicting_same_id_in_one_group_is_ambiguous(tmp_path, monkeypatch):
    from dataclasses import replace
    root = _root(tmp_path, monkeypatch)
    _seed(root, _signal("same"), replace(_signal("same"), text="different"))
    from src.core.group_review import list_signal_groups
    groups = list_signal_groups("acme", programs_root=root)
    assert len(groups) == 1 and groups[0].get("ambiguous") is True
    assert _decide(_token(root)).exit_code != 0
    assert not get_reviews_path("acme", root).exists()


@pytest.mark.parametrize("batch", ["", " ", "a b", "bad/name", "a:b", "x" * 65, "é"])
def test_batch_id_rejects_invalid_values_on_write_and_undo(tmp_path, monkeypatch, batch):
    root = _root(tmp_path, monkeypatch)
    _seed(root, _signal("a"))
    token = _token(root)
    result = _decide(token, batch=batch)
    assert result.exit_code != 0 and "invalid batch" in result.output.lower()
    assert not get_reviews_path("acme", root).exists()
    result = _run("reopen", "--undo-batch", batch, "--reviewer", "casey", "--words", "undo")
    assert result.exit_code != 0 and "invalid batch" in result.output.lower()
    assert not get_reviews_path("acme", root).exists()


def test_batch_id_accepts_bounds_and_safe_characters(tmp_path, monkeypatch):
    root = _root(tmp_path, monkeypatch)
    _seed(root, _signal("a"), _signal("b", key="other"))
    from src.core.group_review import list_signal_groups
    groups = list_signal_groups("acme", programs_root=root)
    for group, batch in zip(groups, ("A", "a0._-" + "x" * 59)):
        token = f"{group['id']}:{group['count']}:{group['digest']}"
        assert _decide(token, batch=batch).exit_code == 0
    assert _run("reopen", "--undo-batch", "A", "--reviewer", "casey", "--words", "undo").exit_code == 0


def test_group_append_validates_batch_and_undo_ids(tmp_path, monkeypatch):
    from src.core import journal
    root = _root(tmp_path, monkeypatch)
    for record in ({"batch_id": "bad/id"}, {"batch_id": "safe", "undo_of": "bad/id"}):
        with pytest.raises(ValueError, match="Invalid batch"):
            journal.append_group_review("acme", record, root)
    assert not get_reviews_path("acme", root).exists()


@pytest.mark.parametrize("writer", ["single", "usage", "group"])
def test_review_rotation_never_prunes_group_segments(tmp_path, monkeypatch, writer):
    from src.core import journal
    from src.core.models_v2 import SignalUsageMarker
    root = _root(tmp_path, monkeypatch)
    _seed(root, _signal("a"), _signal("b", key="other"))
    assert _decide(_token(root)).exit_code == 0
    path = get_reviews_path("acme", root)
    rotated = path.parent / "rotated"
    rotated.mkdir()
    group_path = rotated / "reviews.20260101T000000Z.1.jsonl"
    path.replace(group_path)
    group_bytes = group_path.read_bytes()
    for suffix in range(2, 7):
        (rotated / f"reviews.20260101T000000Z.{suffix}.jsonl").write_text(
            json.dumps({"record_type": "review", "signal_id": f"old{suffix}", "decision": "approved",
                        "reviewed_at": NOW.isoformat(), "reviewed_by": "casey"}) + "\n", encoding="utf-8",
        )
    monkeypatch.setattr(journal, "_REVIEWS_MAX_BYTES", 1)
    path.write_text('{"record_type":"usage_marker"}\n', encoding="utf-8")
    if writer == "single":
        append_review_decision("acme", SignalReviewDecision("new", "approved", NOW, "casey"), root)
    elif writer == "usage":
        journal.append_usage_marker("acme", SignalUsageMarker("new", 1, "edition", "manifest", NOW), root)
    else:
        remaining = next(g for g in journal.read_group_reviews("acme", root) if g["batch_id"] == "b1")
        journal.append_group_review("acme", {**remaining, "batch_id": "b2"}, root)
    assert group_path.read_bytes() == group_bytes
    assert len(list(rotated.glob("reviews.*.jsonl"))) == 7


def test_generic_rotation_preserves_only_review_group_segments(tmp_path):
    from src.core.journal import _hold_group_review
    from src.core.jsonl_utils import rotate_jsonl_if_oversize
    for stem in ("reviews", "other"):
        path = tmp_path / f"{stem}.jsonl"
        rotated = tmp_path / "rotated"
        rotated.mkdir(exist_ok=True)
        group_path = rotated / f"{stem}.20260101T000000Z.1.jsonl"
        group_path.write_text('{"record_type":"group_review"}\n', encoding="utf-8")
        for index in range(2, 6):
            (rotated / f"{stem}.20260101T000000Z.{index}.jsonl").write_text("{}\n", encoding="utf-8")
        path.write_text("{}\n", encoding="utf-8")
        assert rotate_jsonl_if_oversize(path, 1, keep_all=_hold_group_review if stem == "reviews" else None)
        assert group_path.exists() is (stem == "reviews")


def test_group_dismissal_and_undo_do_not_supply_tenth_approval(tmp_path, monkeypatch):
    root = _root(tmp_path, monkeypatch)
    entries = tuple(_signal(str(i), key=str(i), review_policy=ReviewPolicy.PENDING) for i in range(11))
    _seed(root, *entries)
    for index in range(9):
        append_review_decision("acme", SignalReviewDecision(str(index), "approved", NOW, "casey"), root)
    from src.core.group_review import _group_id, list_signal_groups
    groups = list_signal_groups("acme", programs_root=root)
    group = next(g for g in groups if g["id"] == _group_id("acme", "email_thread", "9"))
    token = f"{group['id']}:{group['count']}:{group['digest']}"
    assert _decide(token, decision="dismiss").exit_code == 0
    states = load_latest_review_decisions("acme", programs_root=root)
    assert not compute_auto_approval_policies(entries, states, min_sample=10)
    assert _run("reopen", "--undo-batch", "b1", "--reviewer", "casey", "--words", "undo").exit_code == 0
    states = load_latest_review_decisions("acme", programs_root=root)
    assert not compute_auto_approval_policies(entries, states, min_sample=10)
    append_review_decision("acme", SignalReviewDecision("9", "approved", datetime.now(timezone.utc) + timedelta(seconds=1), "casey"), root)
    states = load_latest_review_decisions("acme", programs_root=root)
    assert compute_auto_approval_policies(entries, states, min_sample=10).get("10") == ReviewPolicy.AUTO_APPROVED


def test_rotation_keeps_the_later_single_decision(tmp_path):
    import json
    from src.core.journal import _hold_group_review
    from src.core.jsonl_utils import rotate_jsonl_if_oversize

    path = tmp_path / "reviews.jsonl"
    lines = [json.dumps({"record_type": "group_review", "batch_id": "one"}), json.dumps({"signal_id": "later"})]
    for line in [*lines, *["{}"] * 6]:
        path.write_text(line + "\n", encoding="utf-8")
        assert rotate_jsonl_if_oversize(path, 1, retain=2, keep_all=_hold_group_review)
    kept = "".join(entry.read_text(encoding="utf-8") for entry in (tmp_path / "rotated").iterdir())
    assert all(line in kept for line in lines)
