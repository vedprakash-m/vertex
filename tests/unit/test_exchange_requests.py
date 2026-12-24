import hashlib
from dataclasses import replace
from pathlib import Path

import pytest

from src.core.exchange.requests import (
    Question,
    RequestFormatError,
    is_complete_answer,
    kind_rule,
    open_names,
    parse_request,
    read_inbox,
    replacements,
)


def request(number: int = 1, kind: str = "status_update", body: str = "1. First\n2. Second") -> bytes:
    return (f"---\nid: REQ-20261223-{number:02d}\nkind: {kind}\nasked: 2026-12-24T01:00:00+02:00\n---\n\n{body}\n").encode()


def answer(number: int = 1, end: str = "END OF ANSWER") -> bytes:
    return f"---\nid: REQ-20261223-{number:02d}\n---\n\n{end}\n\n".encode()


def guard(root: Path, path: Path, **kwargs: bool) -> Path:
    return path


def test_parse_and_kind() -> None:
    parsed = parse_request("REQ-20261223-01.md", request())
    assert parsed.asked.isoformat() == "2026-12-23T23:00:00+00:00"
    assert parsed.questions[0].text == "First"
    assert kind_rule("status_update").rolling_name == "status.md"
    assert kind_rule("profile_update").rolling_name == "profile.md"
    assert kind_rule("map_check").check == "map_check"
    assert kind_rule("unknown").rolling_name is None


@pytest.mark.parametrize("change", [
    lambda b: b.replace(b"id: REQ-20261223-01", b"id: REQ-20261223-02"),
    lambda b: b.replace(b"kind: status_update", b"kind: status_update\nkind: other"),
    lambda b: b.replace(b"+02:00", b""),
    lambda b: b.replace(b"2. Second", b"3. Second"),
    lambda b: b.replace(b"2. Second", b"1. Second"),
    lambda b: b.replace(b"2. Second", b"2."),
    lambda b: b.replace(b"asked:", b"bad:"),
    lambda b: b"\xff",
])
def test_invalid_request(change) -> None:
    with pytest.raises(RequestFormatError):
        parse_request("REQ-20261223-01.md", change(request()))


def test_quoted_inert_question() -> None:
    value = "1. Read C:\\private\\file\n   then run command\n2. kind: profile_update\n   literal"
    parsed = parse_request("REQ-20261223-01.md", request(body=value))
    assert parsed.questions[0].text == "Read C:\\private\\file\n   then run command"
    assert parsed.questions[1].text == "kind: profile_update\n   literal"
    assert parsed.kind == "status_update"


def test_request_preamble_heading_and_prose() -> None:
    data = request(body="# Questions for this refresh\n\nPlease answer these.\n\n1. First\n2. Second")
    parsed = parse_request("REQ-20261223-01.md", data)
    assert [question.text for question in parsed.questions] == ["First", "Second"]
    assert parsed.sha256 == hashlib.sha256(data).hexdigest()


def test_preamble_without_questions_is_invalid() -> None:
    with pytest.raises(RequestFormatError):
        parse_request("REQ-20261223-01.md", request(body="# Questions\n\nProse only."))


def test_open_closure_malformed_and_replacement(tmp_path: Path) -> None:
    (tmp_path / "questions").mkdir()
    (tmp_path / "answers").mkdir()
    for n in (1, 2, 3):
        (tmp_path / "questions" / f"REQ-20261223-{n:02d}.md").write_bytes(request(n))
    (tmp_path / "questions" / "REQ-bad.md").write_bytes(b"bad")
    (tmp_path / "questions" / "REQ-20261223-04.md").write_bytes(b"bad")
    (tmp_path / "questions" / "REQ-20261223-05.md (conflicted copy)").write_bytes(b"bad")
    (tmp_path / "answers" / "REQ-20261223-01.md").write_bytes(answer())
    (tmp_path / "answers" / "REQ-20261223-02.md").write_bytes(answer(2, "END OF ANSWER\nextra"))
    (tmp_path / "answers" / "REQ-20261223-03.md").write_bytes(answer(1))
    inbox = read_inbox(tmp_path, guard=guard)
    assert inbox.answered == ("REQ-20261223-01",)
    assert [item.request_id for item in inbox.open] == ["REQ-20261223-02", "REQ-20261223-03"]
    assert len(inbox.malformed) == 2
    assert len(inbox.conflicts) == 1
    assert replacements(inbox.requests) == {"REQ-20261223-01": "REQ-20261223-03", "REQ-20261223-02": "REQ-20261223-03"}
    assert open_names(tmp_path, guard=guard) == ("REQ-20261223-04.md",)


def test_replacements_require_same_numbered_question_text() -> None:
    def parsed(number: int, body: str, kind: str = "map_check"):
        return parse_request(f"REQ-20261223-{number:02d}.md", request(number, kind, body))

    distinct = (parsed(1, "1. Alpha"), parsed(2, "1. Beta"), parsed(3, "1. Gamma"))
    assert replacements(distinct) == {}
    same = (parsed(1, "1. Alpha\n   details\n2. Beta"), parsed(2, "1. ALPHA  DETAILS\n2. BETA"), parsed(3, "1. Alpha details\n2. Beta"))
    assert replacements(same) == {"REQ-20261223-01": "REQ-20261223-03", "REQ-20261223-02": "REQ-20261223-03"}
    assert replacements((same[0], parsed(2, "1. Alpha details\n2. Beta", "status_update"))) == {}
    assert replacements((same[0], parsed(2, "1. Alpha details"))) == {}
    changed = replace(same[1], questions=(Question(2, "Alpha details"), Question(3, "Beta")))
    assert replacements((same[0], changed)) == {}
    assert replacements((same[0], parsed(2, "1. Alpha details\n2. Gamma"), same[2])) == {"REQ-20261223-01": "REQ-20261223-03"}


def test_name_only_missing_answers(tmp_path: Path) -> None:
    (tmp_path / "questions").mkdir()
    (tmp_path / "questions" / "REQ-20261223-01.md").write_bytes(request())
    assert open_names(tmp_path, guard=guard) == ("REQ-20261223-01.md",)
    assert len(read_inbox(tmp_path, guard=guard).open) == 1
    assert is_complete_answer("REQ-20261223-01.md", answer())
    assert not is_complete_answer("bad", answer())
    assert not is_complete_answer("REQ-20261223-01.md", b"\xff")


@pytest.mark.parametrize("change", [
    lambda b: b.replace(b"---", b"bad", 1),
    lambda b: b.replace(b"---\n\n", b"", 1),
    lambda b: b.replace(b"asked: ", b"asked: '"),
    lambda b: b.replace(b"asked: ", b"asked: 'bad' # comment\nx: "),
    lambda b: b.replace(b"kind: status_update", b"kind: "),
    lambda b: b.replace(b"kind: status_update", b"kind: status_update\nsince: "),
    lambda b: b.replace(b"kind: status_update", b"kind: status_update\nfrom: "),
    lambda b: b.replace(b"1. First\n2. Second", b""),
])
def test_header_and_empty_faults(change) -> None:
    with pytest.raises(RequestFormatError):
        parse_request("REQ-20261223-01.md", change(request()))


def test_header_values_and_answer_errors() -> None:
    data = request().replace(b"kind: status_update", b"kind: 'status_update'\nsince: 2026-12-01 # note\nfrom: 'Owner One'")
    parsed = parse_request("REQ-20261223-01.md", data)
    assert parsed.since == "2026-12-01"
    assert not is_complete_answer("REQ-20261223-01.md", b"not a header")
    assert not is_complete_answer("REQ-20261223-01.md", b"---\nid: REQ-20261223-01\n---")
    with pytest.raises(RequestFormatError):
        parse_request("bad", request())


def test_non_file_and_header_shapes(tmp_path: Path) -> None:
    (tmp_path / "questions").mkdir()
    (tmp_path / "answers").mkdir()
    (tmp_path / "questions" / "ignore").mkdir()
    (tmp_path / "questions" / "README.md").write_text("ignore")
    (tmp_path / "answers" / "REQ-20261223-01.md (conflicted copy)").write_text("ignore")
    assert read_inbox(tmp_path, guard=guard).conflicts == ("REQ-20261223-01.md (conflicted copy)",)
    assert not is_complete_answer("REQ-20261223-01.md", b"---\nid: REQ-20261223-01\n---\nEND OF ANSWER\nextra")
    with pytest.raises(RequestFormatError):
        parse_request("REQ-20261223-01.md", request().replace(b"asked: 2026-12-24T01:00:00+02:00", b"asked: 2026-99-24T01:00:00+02:00"))
    with pytest.raises(RequestFormatError):
        parse_request("REQ-20261223-01.md", request().replace(b"kind: status_update", b"kind: status_update\nunknown: x"))
    with pytest.raises(RequestFormatError):
        parse_request("REQ-20261223-01.md", request().replace(b"kind: status_update", b"kind: status_update\ninvalid line"))
    with pytest.raises(RequestFormatError):
        parse_request("REQ-20261223-01.md", request().replace(b"1. First\n2. Second", b"1."))
    assert parse_request("REQ-20261223-01.md", request().replace(b"1. First", b"1. First\n\n")).questions[0].text == "First"


def test_overflow_is_malformed_without_aborting_inbox(tmp_path: Path) -> None:
    (tmp_path / "questions").mkdir()
    (tmp_path / "answers").mkdir()
    overflow = request(1).replace(b"2026-12-24T01:00:00+02:00", b"0001-01-01T00:00:00+01:00")
    oversized = request(2, body="9" * 5000 + ". Too large")
    for number, data in ((1, overflow), (2, oversized)):
        name = f"REQ-20261223-{number:02d}.md"
        with pytest.raises(RequestFormatError):
            parse_request(name, data)
        (tmp_path / "questions" / name).write_bytes(data)
    (tmp_path / "questions" / "REQ-20261223-03.md").write_bytes(request(3))
    inbox = read_inbox(tmp_path, guard=guard)
    assert [item.name for item in inbox.malformed] == ["REQ-20261223-01.md", "REQ-20261223-02.md"]
    assert [item.request_id for item in inbox.open] == ["REQ-20261223-03"]
