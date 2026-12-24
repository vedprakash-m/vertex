import hashlib
import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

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


def programs(paths: refresh.RefreshPaths) -> None:
    for ident, name in (("alpha", "Alpha"), ("beta", "Beta")):
        folder = paths.state_dir.parent / ident
        folder.mkdir(exist_ok=True)
        (folder / "program.yaml").write_text(f"id: {ident}\n")
    (paths.state_dir / "programs.yaml").write_text(
        "programs:\n  - name: Alpha\n    aliases: [A]\n  - name: Beta\n    aliases: []\n")


def answer(ident: str, body: str, *, header: str = "") -> bytes:
    return (f"---\nid: {ident}\nupdated: 2026-12-23T10:00:00+00:00\n"
            f"data_as_of: 2026-12-23T10:00:00+00:00\nsource: vertex\n{header}---\n\n"
            f"{body}\n\nEND OF ANSWER\n").encode()


def stage_answer(order: refresh.WorkOrder, ident: str, body: str, *, reviewed: bool = True) -> None:
    data = answer(ident, body)
    for name in order.files_to_stage:
        path = order.staging_dir / name
        path.write_bytes(data)
        review = path.with_name(path.stem + ".review.json")
        if reviewed:
            review.write_text(json.dumps({"sha256": hashlib.sha256(data).hexdigest(), "reviewer": "Reviewer", "verdict": "pass"}))


def fact(ident: str, claim: str, *, label: str = "confirmed", source: str = "source-one") -> str:
    return f"- [F:{ident}] 2026-12-23 | {label} | {claim} | source: {source}"


def published_alpha_fact(tmp_path: Path) -> refresh.RefreshPaths:
    paths, root = setup_exchange(tmp_path)
    programs(paths)
    ident = "REQ-20261223-01"
    request(root, ident, "custom")
    order = refresh.begin(paths, now=NOW).work_orders[0]
    stage_answer(order, ident, "## 1. What changed?\nAlpha and Beta.\n"
                 + fact("alpha-1", "The deployment finished.", source="https://dev.azure.com/example/1"))
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    return paths


def test_checked_draft_marker_alone_uses_the_neighbouring_paragraph(tmp_path: Path, monkeypatch) -> None:
    import cli
    from src.commands import context_refresh

    paths = published_alpha_fact(tmp_path)
    monkeypatch.setattr(context_refresh, "_paths", lambda: paths)
    examples = (
        ("previous", "Earlier paragraph.\n\n\n<!-- fact: alpha-1 -->\n", 4, "Earlier paragraph."),
        ("multi", "Earlier line one.\nEarlier line two.\n\n<!-- fact: alpha-1 -->\n", 4, "Earlier line one. Earlier line two."),
        ("next", "<!-- fact: alpha-1 -->\n\n\nNext paragraph.\n", 1, "Next paragraph."),
        ("alone", "<!-- fact: alpha-1 -->\n", 1, ""),
    )
    for name, text, line, expected in examples:
        draft = tmp_path / f"{name}.md"
        draft.write_text(text, encoding="utf-8")
        result = CliRunner().invoke(cli.app, ["context", "refresh", "facts", "--program", "alpha", "--check", str(draft)])
        assert result.exit_code == 0, result.output
        assert "The deployment finished." in result.output
        if expected:
            assert f"{draft}:{line}: alpha-1: {expected}" in result.output
        else:
            assert f"{draft}:{line}: alpha-1: alpha-1 |" in result.output


def test_checked_facts_refuse_invalid_program_before_reading_and_report_disabled(tmp_path: Path, monkeypatch) -> None:
    import cli
    from src.commands import context_refresh

    paths = refresh.RefreshPaths(tmp_path / "state", tmp_path / "home")
    monkeypatch.setattr(context_refresh, "_paths", lambda: paths)
    runner = CliRunner()
    with monkeypatch.context() as patch:
        def refuse_read(*args, **kwargs):
            raise AssertionError("invalid program must not read anything")

        patch.setattr(Path, "read_text", refuse_read)
        result = runner.invoke(cli.app, ["context", "refresh", "facts", "--program", "alpha-1",
                                         "--check", str(tmp_path / "missing.md")])
        assert result.exit_code == 1 and "Invalid program ID." in result.output
    result = runner.invoke(cli.app, ["context", "refresh", "facts", "--program", "alpha"])
    assert result.exit_code == 3 and "disabled: Exchange disabled." in result.output


def test_checked_facts_report_unreadable_draft_and_unavailable_index(tmp_path: Path, monkeypatch) -> None:
    import cli
    from src.commands import context_refresh

    paths, _ = setup_exchange(tmp_path)
    monkeypatch.setattr(context_refresh, "_paths", lambda: paths)
    runner = CliRunner()
    draft = tmp_path / "draft.md"
    draft.write_bytes(b"\xff")
    args = ["context", "refresh", "facts", "--program", "alpha", "--check", str(draft)]
    result = runner.invoke(cli.app, args)
    assert result.exit_code == 1 and "Draft cannot be read:" in result.output
    assert "draft.md" in result.output
    draft.write_text("A readable draft.", encoding="utf-8")
    with monkeypatch.context() as patch:
        original = Path.read_text

        def denied(path: Path, *args, **kwargs):
            if path == draft:
                raise PermissionError("draft unavailable")
            return original(path, *args, **kwargs)

        patch.setattr(Path, "read_text", denied)
        result = runner.invoke(cli.app, args)
        assert result.exit_code == 1 and "Draft cannot be read:" in result.output
    with monkeypatch.context() as patch:
        original = Path.glob

        def denied(path: Path, pattern: str, **kwargs):
            if path == paths.state_dir and pattern == "facts.damaged-*.json":
                raise PermissionError("index unavailable")
            return original(path, pattern, **kwargs)

        patch.setattr(Path, "glob", denied)
        result = runner.invoke(cli.app, ["context", "refresh", "facts", "--program", "alpha"])
        assert result.exit_code == 4 and "The fact index cannot be read." in result.output


def test_checked_facts_list_and_draft_citations_are_read_only(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    programs(paths)
    ident = "REQ-20261223-01"
    request(root, ident, "custom")
    order = refresh.begin(paths, now=NOW).work_orders[0]
    body = ("## 1. What changed?\nAlpha and Beta.\n"
            + fact("alpha-1", "The deployment finished.", source="https://dev.azure.com/example/1") + "\n"
            + fact("beta-1", "The owner is casey."))
    stage_answer(order, ident, body)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    before = {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()}
    accepted = tmp_path / "accepted.md"
    accepted.write_text("The deployment finished. <!-- fact: alpha-1 -->\n", encoding="utf-8")
    proposed = tmp_path / "proposed.md"
    proposed.write_text("A different statement. <!-- fact: beta-1 -->\n", encoding="utf-8")
    listed = refresh.facts(paths, "alpha")
    assert listed.outcome == refresh.Outcome.COMPLETE
    assert len(listed.facts) == 1
    assert listed.facts[0].fact.id == "alpha-1"
    assert listed.facts[0].fact.date == "2026-12-23"
    assert listed.facts[0].fact.label == "confirmed"
    assert listed.facts[0].fact.claim == "The deployment finished."
    assert listed.facts[0].fact.source == "https://dev.azure.com/example/1"
    checked = refresh.facts(paths, "alpha", files=(accepted,))
    assert checked.outcome == refresh.Outcome.COMPLETE
    assert len(checked.citations) == 1
    assert checked.citations[0].fact.id == "alpha-1"
    assert checked.citations[0].line == 1
    assert checked.citations[0].text == "The deployment finished."
    assert refresh.facts(paths, "alpha", files=(proposed,)).outcome == refresh.Outcome.INCOMPLETE
    assert [item.reason for item in refresh.facts(paths, "alpha", files=(accepted, proposed)).citations] == [None, "wrong program"]
    assert all(path.read_bytes() == data for path, data in before.items())


def test_checked_facts_refuse_missing_changed_wrong_program_and_other_root(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    programs(paths)
    ident = "REQ-20261223-01"
    request(root, ident, "custom")
    order = refresh.begin(paths, now=NOW).work_orders[0]
    stage_answer(order, ident, "## 1. What changed?\nAlpha and Beta.\n" + fact("alpha-1", "Published"))
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    draft = tmp_path / "draft.md"
    draft.write_text("<!-- fact: alpha-1 -->\n<!-- fact: alpha-2 -->\n<!-- fact: beta-1 -->\n", encoding="utf-8")
    result = refresh.facts(paths, "alpha", files=(draft,))
    assert result.outcome == refresh.Outcome.INCOMPLETE
    assert len(result.citations) == 3
    assert [item.reason for item in result.citations] == [None, "missing fact", "wrong program"]
    index = paths.state_dir / "facts.json"
    original = index.read_bytes()
    published = root / "answers" / f"{ident}.md"
    published.write_bytes(published.read_bytes() + b"\n")
    assert not refresh.facts(paths, "alpha").facts
    assert refresh.facts(paths, "alpha", files=(draft,)).citations[0].reason == "published answer changed"
    published.write_bytes(answer(ident, "## 1. What changed?\nAlpha and Beta.\n" + fact("alpha-1", "Published")))
    index.write_text(original.decode().replace('"claim": "Published"', '"claim": "Changed"'), encoding="utf-8")
    assert not refresh.facts(paths, "alpha").facts
    assert refresh.facts(paths, "alpha", files=(draft,)).citations[0].reason == "published answer changed"
    index.write_bytes(original)
    index.write_text(original.decode().replace(str(root).replace("\\", "\\\\"), str(root.parent / "other").replace("\\", "\\\\")), encoding="utf-8")
    assert refresh.facts(paths, "alpha").outcome == refresh.Outcome.INCOMPLETE
    assert refresh.facts(paths, "alpha", files=(draft,)).outcome == refresh.Outcome.INCOMPLETE
    index.write_bytes(original)
    draft.write_text("No citation here.\n", encoding="utf-8")
    assert "no checked citations found" in refresh.facts(paths, "alpha", files=(draft,)).message
    assert refresh.facts(paths, "alpha", files=(draft,)).outcome == refresh.Outcome.COMPLETE


def test_checked_drafts_refuse_paths_before_reading(tmp_path: Path, monkeypatch) -> None:
    paths, _ = setup_exchange(tmp_path / "workspace")
    outside = tmp_path / "outside"
    outside.mkdir()
    wrong = outside / "draft.md"
    wrong.write_text("private refused text", encoding="utf-8")
    wrong_suffix = paths.state_dir.parent / "draft.txt"
    wrong_suffix.write_text("private refused text", encoding="utf-8")
    directory = paths.state_dir.parent / "directory.md"
    directory.mkdir()
    missing = paths.state_dir.parent / "missing.md"
    original = Path.read_text
    reads = []

    def read(path: Path, *args, **kwargs):
        if path in (wrong, wrong_suffix, directory, missing):
            reads.append(path)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read)
    for draft in (wrong, wrong_suffix, directory, missing):
        result = refresh.facts(paths, "alpha", files=(draft,))
        assert result.outcome == refresh.Outcome.INCOMPLETE
        assert "refused" in result.message.lower()
        assert "private refused text" not in repr(result)
        assert not result.citations
    assert not reads
    inside = paths.state_dir.parent / "inside.md"
    inside.write_text("No marker.", encoding="utf-8")
    assert refresh.facts(paths, "alpha", files=(inside,)).outcome == refresh.Outcome.COMPLETE
    staged = paths.state_dir / "staging" / "draft.md"
    staged.parent.mkdir()
    staged.write_text("No marker.", encoding="utf-8")
    assert refresh.facts(paths, "alpha", files=(staged,)).outcome == refresh.Outcome.COMPLETE


def test_checked_drafts_refuse_links_and_junctions_before_reading(tmp_path: Path, monkeypatch) -> None:
    import stat
    from types import SimpleNamespace

    paths, _ = setup_exchange(tmp_path / "workspace")
    folder = paths.state_dir.parent / "drafts"
    folder.mkdir()
    target = tmp_path / "outside.md"
    target.write_text("private refused text", encoding="utf-8")
    link = folder / "linked.md"
    linked_dir = folder / "linked-dir"
    original = Path.lstat
    reads = []
    read_text = Path.read_text

    def read(path: Path, *args, **kwargs):
        if path == target or path == link or path == linked_dir / "outside.md" or path.parent.name == "junction":
            reads.append(path)
        return read_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read)
    try:
        link.symlink_to(target)
        linked_dir.symlink_to(tmp_path, target_is_directory=True)
    except OSError:
        pass
    else:
        for draft in (link, linked_dir / "outside.md"):
            result = refresh.facts(paths, "alpha", files=(draft,))
            assert result.outcome == refresh.Outcome.INCOMPLETE
            assert "refused" in result.message.lower() and "private refused text" not in repr(result)
    assert not reads

    junction = folder / "junction"
    junction.mkdir()
    draft = junction / "draft.md"
    draft.write_text("private refused text", encoding="utf-8")

    def lstat(path: Path, *args, **kwargs):
        result = original(path, *args, **kwargs)
        if path == junction:
            return SimpleNamespace(st_mode=result.st_mode, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT,
                                   st_reparse_tag=0xA0000003)
        return result

    monkeypatch.setattr(Path, "lstat", lstat)
    result = refresh.facts(paths, "alpha", files=(draft,))
    assert result.outcome == refresh.Outcome.INCOMPLETE
    assert "refused" in result.message.lower() and "private refused text" not in repr(result)
    assert draft not in reads


def test_previous_full_answer_is_pinned_skips_stub_and_preserves_section_bytes(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    old, stub, current = "REQ-20261220-01", "REQ-20261221-01", "REQ-20261223-01"
    request(root, old)
    old_body = "## 1. What changed?\nAlpha: same bytes  \n\n## 2. Details\nAlpha: old.\n"
    (root / "questions" / f"{old}.md").write_text((root / "questions" / f"{old}.md").read_text() + "2. Details\n")
    prior = answer(old, old_body)
    (root / "answers" / f"{old}.md").write_bytes(prior)
    request(root, stub)
    (root / "questions" / f"{stub}.md").write_text((root / "questions" / f"{stub}.md").read_text() + "2. Details\n")
    (root / "answers" / f"{stub}.md").write_bytes(answer(stub, f"replaced by {current}"))
    request(root, current)
    (root / "questions" / f"{current}.md").write_text((root / "questions" / f"{current}.md").read_text() + "2. Details\n")
    order = refresh.begin(paths, now=NOW).work_orders[0]
    assert order.previous_path == order.staging_dir / "previous.md"
    assert order.previous_sha256 == hashlib.sha256(prior).hexdigest()
    assert order.previous_path.read_bytes() == prior
    stage_answer(order, current, old_body.replace("Alpha: old.", "Alpha: new."), reviewed=False)
    checked = refresh.check(paths, now=NOW)
    messages = [f.message for d in checked.drafts for f in d.findings]
    assert any("Section 1" in message and "unchanged" in message for message in messages), messages
    assert any("Section 2" in message and "changed" in message for message in messages), messages
    assert any("header" in message.lower() for message in messages), messages
    assert any("rolling" in f.message.lower() for d in checked.drafts for f in d.findings)
    assert checked.outcome == refresh.Outcome.INCOMPLETE
    assert not (root / "answers" / "previous.md").exists()


def test_pinned_previous_changed_or_unreviewed_area_refuses_publication(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    old, current = "REQ-20261220-01", "REQ-20261223-01"
    request(root, old)
    (root / "answers" / f"{old}.md").write_bytes(answer(old, "## 1. What changed?\nAlpha: same."))
    request(root, current)
    order = refresh.begin(paths, now=NOW).work_orders[0]
    stage_answer(order, current, "## 1. What changed?\nAlpha: changed.", reviewed=False)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    stage_answer(order, current, "## 1. What changed?\nAlpha: changed.")
    order.previous_path.write_bytes(b"altered")
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert not (root / "status.md").exists()
    assert not (root / "answers" / f"{current}.md").exists()


def test_facts_are_program_scoped_and_reused_across_answers(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    programs(paths)
    old, current = "REQ-20261220-01", "REQ-20261223-01"
    request(root, old, "custom")
    (root / "answers" / f"{old}.md").write_bytes(answer(old, "## 1. What changed?\nAlpha: old."))
    request(root, current, "custom")
    order = refresh.begin(paths, now=NOW).work_orders[0]
    body = "## 1. What changed?\nAlpha and Beta.\n" + fact("alpha-1", "Same claim") + "\n" + fact("beta-1", "Same claim")
    stage_answer(order, current, body)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    index = json.loads((paths.state_dir / "facts.json").read_text())
    assert {item["id"] for item in index["facts"]} == {"alpha-1", "beta-1"}
    assert all(item["root"] == str(root) and item["request_id"] == current and item["answer_sha256"] for item in index["facts"])
    later = "REQ-20261224-01"
    request(root, later, "custom")
    order = refresh.begin(paths, now=NOW).work_orders[0]
    stage_answer(order, later, "## 1. What changed?\nAlpha and Beta.\n" + fact("alpha-1", "same   CLAIM"))
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    assert len(json.loads((paths.state_dir / "facts.json").read_text())["facts"]) == 2


@pytest.mark.parametrize(("facts", "message"), [
    ([fact("alpha-1", "One"), fact("alpha-1", "One")], "duplicate"),
    ([fact("alpha-1", "One"), fact("alpha-2", "one")], "claim"),
    ([fact("alpha-1", "One"), fact("alpha-1", "Two")], "duplicate"),
    ([fact("unknown-1", "One")], "prefix"),
    ([fact("alpha-1", "One", label="guess")], "label"),
])
def test_fact_conflicts_fail_before_publication(tmp_path: Path, facts: list[str], message: str) -> None:
    paths, root = setup_exchange(tmp_path)
    programs(paths)
    ident = "REQ-20261223-01"
    request(root, ident, "custom")
    order = refresh.begin(paths, now=NOW).work_orders[0]
    stage_answer(order, ident, "## 1. What changed?\nAlpha and Beta.\n" + "\n".join(facts))
    checked = refresh.check(paths, now=NOW)
    assert checked.outcome == refresh.Outcome.INCOMPLETE
    assert any(message in finding.message.lower() for draft in checked.drafts for finding in draft.findings)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert not (root / "answers" / f"{ident}.md").exists()
    assert not (paths.state_dir / "facts.json").exists()


def test_two_planned_answers_cannot_share_id_or_claim_and_external_records_nothing(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    programs(paths)
    first, second = "REQ-20261223-01", "REQ-20261223-02"
    request(root, first, "custom")
    request(root, second, "other")
    orders = refresh.begin(paths, now=NOW).work_orders
    stage_answer(orders[0], first, "## 1. What changed?\nAlpha and Beta.\n" + fact("alpha-1", "One"))
    stage_answer(orders[1], second, "## 1. What changed?\nAlpha and Beta.\n" + fact("alpha-1", "Two"))
    assert refresh.check(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert not (root / "answers" / f"{first}.md").exists()
    assert not (root / "answers" / f"{second}.md").exists()
    (root / "answers" / f"{first}.md").write_bytes(answer(first, "## 1. What changed?\nAlpha and Beta.\n" + fact("alpha-2", "External")))
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert not (paths.state_dir / "facts.json").exists()


def test_fact_index_interruption_never_gets_ahead_and_completed_rerun_repairs(tmp_path: Path, monkeypatch) -> None:
    paths, root = setup_exchange(tmp_path)
    programs(paths)
    first, second = "REQ-20261223-01", "REQ-20261223-02"
    request(root, first, "custom")
    request(root, second, "other")
    orders = refresh.begin(paths, now=NOW).work_orders
    stage_answer(orders[0], first, "## 1. What changed?\nAlpha and Beta.\n" + fact("alpha-1", "One"))
    stage_answer(orders[1], second, "## 1. What changed?\nAlpha and Beta.\n" + fact("alpha-2", "Two"))
    original = refresh.publish

    def interrupted(*args, **kwargs):
        result = original(*args, **kwargs)
        if not (paths.state_dir / "facts.json").exists():
            raise RuntimeError("interrupted before index")
        return result

    monkeypatch.setattr(refresh, "publish", interrupted)
    with pytest.raises(RuntimeError):
        refresh.finish(paths, now=NOW)
    assert (root / "answers" / f"{first}.md").exists()
    assert (root / "answers" / f"{second}.md").exists()
    assert not (paths.state_dir / "facts.json").exists()
    monkeypatch.setattr(refresh, "publish", original)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    index = paths.state_dir / "facts.json"
    data = index.read_bytes()
    assert len(json.loads(data)["facts"]) == 2
    index.unlink()
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    assert json.loads(index.read_bytes()) == json.loads(data)
    index.write_bytes(b"broken")
    assert "fact index" in refresh.finish(paths, now=NOW).message.lower()
    assert index.read_bytes() == b"broken"


def test_unreadable_index_blocks_empty_check_and_finish(tmp_path: Path) -> None:
    paths, _ = setup_exchange(tmp_path)
    (paths.state_dir / "facts.json").write_bytes(b"broken")
    for command in (refresh.begin, refresh.check, refresh.finish):
        report = command(paths, now=NOW)
        assert report.outcome == refresh.Outcome.INCOMPLETE and "facts.json" in report.message
    assert (paths.state_dir / "facts.json").read_bytes() == b"broken"


def test_fact_validator_rejects_duplicate_inside_candidate_answer() -> None:
    from src.core.exchange.checks import Fact
    from src.core.exchange.facts import FactAnswer, validate

    item = Fact("alpha-1", "alpha", "2026-12-23", "confirmed", "Claim", "source")
    candidate = FactAnswer("REQ-20261223-01", b"answer", (item, item))
    assert "Duplicate" in validate({}, (candidate,))[0]


def test_fact_validator_rejects_blank_claim_or_source() -> None:
    from src.core.exchange.checks import Fact
    from src.core.exchange.facts import FactAnswer, validate

    for claim, source in ((" ", "source"), ("claim", " ")):
        item = Fact("alpha-1", "alpha", "2026-12-23", "confirmed", claim, source)
        assert "Blank" in validate({}, (FactAnswer("REQ-20261223-01", b"answer", (item,)),))[0]


def test_published_answer_is_indexed_before_drop_or_new_run(tmp_path: Path, monkeypatch) -> None:
    paths, root = setup_exchange(tmp_path)
    programs(paths)
    first, second = "REQ-20261223-01", "REQ-20261223-02"
    request(root, first, "custom")
    request(root, second, "other")
    orders = refresh.begin(paths, now=NOW).work_orders
    stage_answer(orders[0], first, "## 1. What changed?\nAlpha and Beta.\n" + fact("alpha-1", "Published"))
    stage_answer(orders[1], second, "## 1. What changed?\nAlpha and Beta.\n" + fact("alpha-2", "Later"))
    original = refresh.publish

    def interrupted(*args, **kwargs):
        result = original(*args, **kwargs)
        raise RuntimeError("after publication")

    monkeypatch.setattr(refresh, "publish", interrupted)
    with pytest.raises(RuntimeError):
        refresh.finish(paths, now=NOW)
    monkeypatch.setattr(refresh, "publish", original)
    (root / "questions" / f"{first}.md").unlink()
    (root / "answers" / f"{second}.md").unlink()
    assert refresh.drop(paths, first, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    index = json.loads((paths.state_dir / "facts.json").read_text())
    assert [item["id"] for item in index["facts"]] == ["alpha-1"]


def test_new_run_reconciles_verified_answers_before_replacing_receipt(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    programs(paths)
    first, second = "REQ-20261223-01", "REQ-20261223-02"
    request(root, first, "custom")
    order = refresh.begin(paths, now=NOW).work_orders[0]
    stage_answer(order, first, "## 1. What changed?\nAlpha and Beta.\n" + fact("alpha-1", "Published"))
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    (paths.state_dir / "facts.json").unlink()
    request(root, second, "other")
    assert refresh.begin(paths, now=NOW).work_orders[0].request_id == second
    assert json.loads((paths.state_dir / "facts.json").read_text())["facts"][0]["id"] == "alpha-1"


def test_base_requires_inbox_completion_and_question_change_clears_pin(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    old, current = "REQ-20261220-01", "REQ-20261223-01"
    request(root, old)
    (root / "answers" / f"{old}.md").write_bytes(answer(old, "## 1. What changed?\nAlpha: same."))
    (root / "questions" / f"{old}.md").write_text((root / "questions" / f"{old}.md").read_text().replace("What changed?", "Different?"))
    request(root, current)
    order = refresh.begin(paths, now=NOW).work_orders[0]
    assert order.previous_path is None
    (root / "questions" / f"{old}.md").write_text((root / "questions" / f"{old}.md").read_text().replace("Different?", "What changed?"))
    order = refresh.begin(paths, now=NOW).work_orders[0]
    assert order.previous_path is not None
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    question = root / "questions" / f"{current}.md"
    question.write_text(question.read_text().replace("What changed?", "Changed?"))
    order = refresh.begin(paths, now=NOW).work_orders[0]
    assert order.previous_path is None


def test_index_replay_errors_block_completion_and_repair_archives_index(tmp_path: Path, monkeypatch) -> None:
    paths, root = setup_exchange(tmp_path)
    programs(paths)
    ident = "REQ-20261223-01"
    request(root, ident, "custom")
    order = refresh.begin(paths, now=NOW).work_orders[0]
    stage_answer(order, ident, "## 1. What changed?\nAlpha and Beta.\n" + fact("alpha-1", "One"))
    original = refresh.save_index

    def failed(*args, **kwargs):
        raise OSError("replay failed")

    monkeypatch.setattr(refresh, "save_index", failed)
    report = refresh.finish(paths, now=NOW)
    assert report.outcome == refresh.Outcome.INCOMPLETE and "replay failed" in report.message
    assert not (paths.state_dir / "facts.json").exists()
    monkeypatch.setattr(refresh, "save_index", original)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    healthy = (paths.state_dir / "receipt.json").read_bytes()
    index = paths.state_dir / "facts.json"
    index.write_bytes(b"broken index")
    assert refresh.repair(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    assert (paths.state_dir / "receipt.json").read_bytes() == healthy
    assert next(paths.state_dir.glob("facts.damaged-*.json")).read_bytes() == b"broken index"
    assert json.loads(index.read_text())["facts"][0]["id"] == "alpha-1"


def test_index_save_repeats_private_identity_guard(tmp_path: Path, monkeypatch) -> None:
    paths, root = setup_exchange(tmp_path)
    programs(paths)
    ident = "REQ-20261223-01"
    request(root, ident, "custom")
    order = refresh.begin(paths, now=NOW).work_orders[0]
    stage_answer(order, ident, "## 1. What changed?\nAlpha and Beta.\n" + fact("alpha-1", "One"))
    original = refresh._guard_state
    events = []

    def guard(value, shared=None):
        events.append("guard")
        return original(value, shared)

    original_apply = refresh.apply

    def apply(*args, **kwargs):
        events.append("apply")
        return original_apply(*args, **kwargs)

    def save(*args, **kwargs):
        events.append("save")
        from src.core.exchange.facts import save
        return save(*args, **kwargs)

    monkeypatch.setattr(refresh, "_guard_state", guard)
    monkeypatch.setattr(refresh, "apply", apply)
    monkeypatch.setattr(refresh, "save_index", save)
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    assert events[events.index("save") - 1] == "guard"


def test_repair_retries_index_rebuild_after_archive_when_save_failed(tmp_path: Path, monkeypatch) -> None:
    paths, root = setup_exchange(tmp_path)
    programs(paths)
    ident = "REQ-20261223-01"
    request(root, ident, "custom")
    order = refresh.begin(paths, now=NOW).work_orders[0]
    stage_answer(order, ident, "## 1. What changed?\nAlpha and Beta.\n" + fact("alpha-1", "One"))
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    index = paths.state_dir / "facts.json"
    index.write_bytes(b"broken")
    original = refresh.save_index

    def failed(*args, **kwargs):
        raise OSError("retry")

    monkeypatch.setattr(refresh, "save_index", failed)
    assert "retry" in refresh.repair(paths, now=NOW).message
    assert index.read_bytes() == b"broken"
    assert not list(paths.state_dir.glob("facts.damaged-*.json"))
    monkeypatch.setattr(refresh, "save_index", original)
    assert refresh.repair(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    assert json.loads(index.read_text())["facts"][0]["id"] == "alpha-1"


def test_pinned_base_clears_when_inbox_no_longer_counts_it_complete(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    old, current = "REQ-20261220-01", "REQ-20261223-01"
    request(root, old)
    (root / "answers" / f"{old}.md").write_bytes(answer(old, "## 1. What changed?\nAlpha: same."))
    request(root, current)
    assert refresh.begin(paths, now=NOW).work_orders[0].previous_path is not None
    (root / "answers" / f"{old}.md").write_bytes(b"unfinished")
    assert next(order for order in refresh.begin(paths, now=NOW).work_orders if order.request_id == current).previous_path is None


def test_repair_rebuilds_all_complete_answer_files_without_receipt(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    programs(paths)
    old, newer = "REQ-20261220-01", "REQ-20261223-01"
    (root / "answers" / f"{old}.md").write_bytes(answer(old, "## 1\nAlpha and Beta.\n" + fact("alpha-7", "Old")))
    (root / "answers" / f"{newer}.md").write_bytes(answer(newer, "## 1\nAlpha and Beta.\n" + fact("beta-3", "New")))
    (root / "answers" / "not-an-answer.md").write_bytes(b"ignored")
    index = paths.state_dir / "facts.json"
    index.write_bytes(b"damaged")
    assert refresh.repair(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    assert {item["id"] for item in json.loads(index.read_text())["facts"]} == {"alpha-7", "beta-3"}
    assert not (paths.state_dir / "receipt.json").exists()


def test_repair_refuses_named_unreadable_answer_and_changes_nothing(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    programs(paths)
    ident = "REQ-20261223-01"
    (root / "answers" / f"{ident}.md").write_bytes(b"\xff")
    index = paths.state_dir / "facts.json"
    index.write_bytes(b"damaged")
    report = refresh.repair(paths, now=NOW)
    assert report.outcome == refresh.Outcome.INCOMPLETE and f"{ident}.md" in report.message
    assert index.read_bytes() == b"damaged"
    assert not list(paths.state_dir.glob("facts.damaged-*.json"))


def test_damaged_index_stays_blocking_until_replacement_is_saved(tmp_path: Path, monkeypatch) -> None:
    paths, root = setup_exchange(tmp_path)
    programs(paths)
    ident = "REQ-20261223-01"
    (root / "answers" / f"{ident}.md").write_bytes(answer(ident, "## 1\nAlpha and Beta.\n" + fact("alpha-1", "One")))
    index = paths.state_dir / "facts.json"
    index.write_bytes(b"damaged")
    original = refresh.save_index

    def failed(*args, **kwargs):
        assert index.read_bytes() == b"damaged"
        raise OSError("crash before replacement")

    monkeypatch.setattr(refresh, "save_index", failed)
    assert refresh.repair(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    assert index.read_bytes() == b"damaged"
    assert refresh.begin(paths, now=NOW).outcome == refresh.Outcome.INCOMPLETE
    monkeypatch.setattr(refresh, "save_index", original)
    assert refresh.repair(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    assert json.loads(index.read_text())["facts"][0]["id"] == "alpha-1"
    assert next(paths.state_dir.glob("facts.damaged-*.json")).read_bytes() == b"damaged"


def test_missing_index_with_archive_remains_blocked(tmp_path: Path) -> None:
    paths, _ = setup_exchange(tmp_path)
    (paths.state_dir / "facts.damaged-20261223T120000000000Z.json").write_bytes(b"damaged")
    for command in (refresh.begin, refresh.check, refresh.finish):
        report = command(paths, now=NOW)
        assert report.outcome == refresh.Outcome.INCOMPLETE and "repair" in report.message


def test_next_fact_ids_follow_reconciliation_in_same_begin(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    programs(paths)
    old, current = "REQ-20261220-01", "REQ-20261223-01"
    request(root, old, "custom")
    order = refresh.begin(paths, now=NOW).work_orders[0]
    stage_answer(order, old, "## 1. What changed?\nAlpha and Beta.\n" + fact("alpha-8", "Old"))
    assert refresh.finish(paths, now=NOW).outcome == refresh.Outcome.COMPLETE
    (paths.state_dir / "facts.json").unlink()
    request(root, current, "custom")
    order = refresh.begin(paths, now=NOW).work_orders[0]
    assert ("alpha", 9) in order.fact_numbers


def test_fact_index_rejects_wrong_root_bad_rows_and_conflicting_claims(tmp_path: Path) -> None:
    from src.core.exchange.facts import read_index

    paths, root = setup_exchange(tmp_path)
    index = paths.state_dir / "facts.json"
    for data in ({"version": 1, "root": "wrong", "facts": []},
                 {"version": 1, "root": str(root), "facts": [{"id": "bad"}]}):
        index.write_text(json.dumps(data))
        with pytest.raises(ValueError):
            read_index(index, root)
    row = {"id": "alpha-1", "program": "alpha", "date": "2026-12-23", "label": "confirmed",
           "claim": "One", "source": "source", "request_id": "REQ-20261223-01",
           "root": str(root), "answer_sha256": "a" * 64}
    for data in ([{**row, "date": "bad"}], [row, row], [row, {**row, "id": "alpha-2"}]):
        index.write_text(json.dumps({"version": 1, "root": str(root), "facts": data}))
        with pytest.raises(ValueError):
            read_index(index, root)


def test_program_id_mapping_refuses_ambiguous_alias_and_invalid_config(tmp_path: Path) -> None:
    paths, _ = setup_exchange(tmp_path)
    programs(paths)
    (paths.state_dir.parent / "broken").mkdir()
    (paths.state_dir.parent / "broken" / "program.yaml").write_text("[")
    (paths.state_dir / "programs.yaml").write_text(
        "programs:\n  - name: Alpha\n    aliases: []\n  - name: Other\n    aliases: [Alpha]\n")
    assert all(program.id is None for program in refresh._programs(paths) if program.name in {"Alpha", "Other"})


def test_previous_pin_missing_and_repeated_begin_keeps_pin(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    old, current = "REQ-20261220-01", "REQ-20261223-01"
    request(root, old)
    (root / "answers" / f"{old}.md").write_bytes(answer(old, "## 1. What changed?\nAlpha: same."))
    request(root, current)
    first = refresh.begin(paths, now=NOW).work_orders[0]
    second = refresh.begin(paths, now=NOW).work_orders[0]
    assert second.previous_sha256 == first.previous_sha256
    first.previous_path.unlink()
    stage_answer(second, current, "## 1. What changed?\nAlpha: changed.")
    assert any(f.code == "previous" for draft in refresh.check(paths, now=NOW).drafts for f in draft.findings)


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
    for value in ("[]", '{"version": 2}'):
        (paths.state_dir / "receipt.json").write_text(value)
        assert refresh._read(paths, root)["invalid"]
    for value in ('{"version": 1, "root": "wrong"}', '{"version": 1, "root": "wrong", "entries": {}}'):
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


def test_work_orders_show_explicit_since_and_provisional_asked_default(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    ident, explicit = "REQ-20261223-01", "REQ-20261223-02"
    request(root, ident)
    request(root, explicit, "custom")
    path = root / "questions" / f"{explicit}.md"
    path.write_text(path.read_text().replace("asked: ", "since: 2026-12-01\nasked: "))
    orders = refresh.begin(paths, now=NOW).work_orders
    assert orders[0].since == "2026-11-23T10:00:00+00:00" and orders[0].since_default
    assert orders[1].since == "2026-12-01" and not orders[1].since_default


def test_distinct_question_sets_of_same_kind_both_get_full_orders(tmp_path: Path) -> None:
    paths, root = setup_exchange(tmp_path)
    older, newer = "REQ-20261223-01", "REQ-20261223-02"
    request(root, older)
    request(root, newer)
    path = root / "questions" / f"{newer}.md"
    path.write_text(path.read_text().replace("What changed?", "What is blocked?"))
    orders = refresh.begin(paths, now=NOW).work_orders
    assert [order.replaced_by for order in orders] == [None, None]
    assert [order.files_to_stage for order in orders] == [
        ("status.md", f"{older}.md"), ("status.md", f"{newer}.md")]
