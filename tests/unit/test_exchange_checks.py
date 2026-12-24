import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from src.core.exchange.checks import (
    DraftRole,
    ProgramName,
    build_stub,
    check_draft,
    check_review,
    load_review,
)
from src.core.exchange.requests import Request, parse_request

PROGRAMS = (ProgramName("Alpha", ("A",)), ProgramName("Beta", ()))


def request(kind: str = "status_update") -> Request:
    return parse_request("REQ-20261223-01.md", f"---\nid: REQ-20261223-01\nkind: {kind}\nasked: 2026-12-23T00:00:00Z\n---\n1. One\n2. Two\n".encode())


def draft(body: str | None = None) -> bytes:
    return ("---\nid: REQ-20261223-01\nupdated: 2026-12-23T01:00:00+01:00\n"
            "data_as_of: 2026-12-22T00:00:00Z\nsource: vertex\n---\n\n" +
            (body if body is not None else "## 1\nAlpha and Beta\n\n## 2. Two\nA and Beta\n\nEND OF ANSWER\n")).encode()


def codes(data: bytes, role: DraftRole = DraftRole.ANSWER, kind: str = "status_update") -> set[str]:
    return {finding.code for finding in check_draft(data, role=role, request=request(kind), programs=PROGRAMS)}


def test_valid_full_and_stub() -> None:
    assert not codes(draft())
    stub = build_stub(request(), replaced_by="REQ-20261223-02", updated=datetime.now(UTC), data_as_of=datetime.now(UTC))
    assert not check_draft(stub, role=DraftRole.STUB, request=request(), programs=PROGRAMS, replaced_by="REQ-20261223-02")
    assert "stub" in check_draft(stub, role=DraftRole.STUB, request=request(), programs=PROGRAMS, replaced_by="REQ-20261223-03")[0].code


@pytest.mark.parametrize(("change", "code"), [
    (lambda b: b.replace(b"source: vertex", b"source: other"), "header"),
    (lambda b: b.replace(b"updated: 2026-12-23T01:00:00+01:00", b"updated: 2026-12-23T01:00:00"), "header"),
    (lambda b: b.replace(b"## 2. Two", b"## 3. Two"), "headings"),
    (lambda b: b.replace(b"and Beta", b"and [Beta](https://example.test/Beta)"), None),
    (lambda b: b.replace(b"and Beta", b"and [Other](https://example.test/Beta)"), "programs"),
    (lambda b: b.replace(b"Alpha and Beta", b"Alpha\n```\nBeta\n```"), "programs"),
    (lambda b: b.replace(b"Alpha and Beta", b"Alpha and Beta 12345678"), "ado_id"),
    (lambda b: b.replace(b"Alpha and Beta", b"Alpha and Beta [12345678](https://example.test/12345678)"), None),
    (lambda b: b.replace(b"Alpha and Beta", b"Alpha and Beta \xe2\x80\x94"), "em_dash"),
    (lambda b: b.replace(b"Alpha and Beta", b"Alpha and Beta ADO_PAT=longsecret123"), "secret"),
    (lambda b: b.replace(b"END OF ANSWER", b"END OF ANSWER\nextra"), "end"),
    (lambda b: b"\xff", "utf8"),
])
def test_full_faults(change, code: str | None) -> None:
    assert (code in codes(change(draft()))) if code else not codes(change(draft()))


def test_bare_ids_ignore_comments_but_secrets_do_not() -> None:
    assert "ado_id" not in codes(draft("## 1\nAlpha Beta <!-- 12345678 -->\n## 2\nAlpha Beta\nEND OF ANSWER"))
    assert "ado_id" not in codes(draft("## 1\nAlpha Beta\n<!--\n12345678\n-->\n## 2\nAlpha Beta\nEND OF ANSWER"))
    assert "ado_id" in codes(draft("## 1\nAlpha Beta <!-- 12345678 --> 87654321\n## 2\nAlpha Beta\nEND OF ANSWER"))
    assert "secret" in codes(draft("## 1\nAlpha Beta <!-- ADO_PAT=longsecret123 -->\n## 2\nAlpha Beta\nEND OF ANSWER"))


def test_limits_and_program_config() -> None:
    assert "size" in codes(draft("## 1\nAlpha Beta\n" + "x " * 77000))
    assert "status_size" in codes(draft("## 1\nAlpha Beta\n" + "x " * 7501), DraftRole.ROLLING)
    assert not codes(draft("## 1\nAlpha Beta\n" + "x " * 7400), DraftRole.ROLLING) - {"headings", "end", "programs"}
    assert "programs" in {f.code for f in check_draft(draft(), role=DraftRole.ANSWER, request=request(), programs=())}


def map_draft(block: str = "confirmed: true\nprograms:\n- name: Alpha\n  role: own\n  status: active\n  workstreams:\n  - id: lane\n    status: at risk\nqueries:\n- id: q\n  engine: kql\n  cluster: example\n  database: data\n  kql: table\n") -> bytes:
    return draft("Preamble\n\n```yaml\n" + block + "```\n\n## 1\nAlpha\n\n## 2. Two\nBeta\n\nEND OF ANSWER\n")


def test_map_and_yaml_faults() -> None:
    assert not codes(map_draft(), kind="map_check")
    assert "map" in codes(map_draft("confirmed: false\n"), kind="map_check")
    assert "map" in codes(map_draft("confirmed: yes\n"), kind="map_check")
    assert "map" in codes(map_draft("confirmed: TRUE\n"), kind="map_check")
    assert "map" in codes(map_draft("confirmed: true\nconfirmed: true\n"), kind="map_check")
    assert "map" in codes(map_draft("confirmed: true\nprograms: [{name: Alpha, aliases: &names [A]}, {name: Beta, aliases: *names}]\n"), kind="map_check")
    assert "map" in codes(map_draft("confirmed: true\nprograms: [{name: Alpha, aliases: [A], <<: {role: own}}]\n"), kind="map_check")
    assert "map" in codes(map_draft("confirmed: true\nqueries: [{id: x, engine: kql, cluster: c, database: d, kql: .bad}]\n"), kind="map_check")
    assert "map" in codes(map_draft("confirmed: true\nqueries: [{id: x, engine: saved_query, organization: o, project: p, query_id: bad}]\n"), kind="map_check")
    assert "map" in codes(map_draft("confirmed: true\nqueries: [{id: x, engine: wiql, organization: o, project: p, wiql: SELECT}, {id: x, engine: wiql, organization: o, project: p, wiql: SELECT}]\n"), kind="map_check")
    assert "map" in codes(map_draft("confirmed: true\nprograms: [{name: Alpha, status: at risk}]\n"), kind="map_check")
    assert "map" in codes(map_draft("confirmed: true\nprograms: [{name: Alpha, role: bad}]\n"), kind="map_check")
    assert "map" in codes(map_draft("confirmed: true\nqueries: [{id: x, engine: kql, cluster: c, database: d, kql: table, wiql: bad}]\n"), kind="map_check")
    assert "map" in codes(map_draft().replace(b"## 2. Two\nBeta", b"## 2. Two\n"), kind="map_check")
    assert "map" in codes(map_draft().replace(b"```yaml", b"```yaml\nconfirmed: true\n```\n```yaml"), kind="map_check")


def test_review(tmp_path: Path) -> None:
    data = draft()
    path = tmp_path / "draft.review.json"
    assert load_review(path) is None
    assert check_review(data, None)[0].code == "review"
    path.write_text(json.dumps({"sha256": hashlib.sha256(data).hexdigest(), "reviewer": "Owner One", "verdict": "pass"}))
    assert not check_review(data, load_review(path))
    assert check_review(b"stale", load_review(path))[0].code == "review"
    path.write_text(json.dumps({"sha256": hashlib.sha256(data).hexdigest(), "reviewer": "Owner One", "verdict": "fail"}))
    assert check_review(data, load_review(path))[0].code == "review"
    path.write_text("[]")
    assert load_review(path) is None


def test_map_shape_and_recursive_fields() -> None:
    good = """confirmed: true
programs:
- name: Alpha
  aliases: [A]
  role: support
  status: paused
  ado: {organization: example, project: example, area_paths: [area], tags: [tag]}
  icm: {services: [service], teams: [team]}
  workstreams: [{id: lane, parent_item: 42, status: at risk}]
  documents: [{title: title, url: url, holds: holds}]
  methods: [method]
queries:
- {id: a, engine: wiql, organization: o, project: p, wiql: SELECT, target: good}
- {id: b, engine: saved_query, organization: o, project: p, query_id: '12345678-1234-1234-1234-123456789abc'}
- {id: c, engine: kql, cluster: cluster, database: data, kql: table}
m365:
- {id: m, program: Alpha, question: text, days: 14}
retired: {queries: [old], m365: [old]}
"""
    assert not codes(map_draft(good), kind="map_check")
    faults = [
        "confirmed: true\nversion: 1\n",
        "confirmed: true\nprograms: [{name: Alpha, kusto: {cluster: c, database: d}}]\n",
        "confirmed: true\nprograms: [{name: Alpha, icm: {organization: o}}]\n",
        "confirmed: true\nprograms: [{name: Alpha, icm: {project: p}}]\n",
        "confirmed: true\nprograms: [{name: Alpha, icm: {area_paths: [a]}}]\n",
        "confirmed: true\nretired: {workstreams: [old]}\n",
        "confirmed: true\nretired: {queries: [old, old]}\n",
        "confirmed: true\nqueries: [{id: x, engine: kusto, cluster: c, database: d, kql: table}]\n",
        "confirmed: true\nprograms: [{name: Alpha, workstreams: [{id: x, parent_item: true}]}]\n",
        "confirmed: true\nprograms: [{name: Alpha, icm: {services: wrong}}]\n",
        "confirmed: true\nqueries: [{id: x, engine: kql, cluster: c, database: d, kql: table, target: 3}]\n",
        "confirmed: true\nprograms: [{name: Alpha, aliases: wrong}]\n",
        "confirmed: true\nprograms: [{name: Alpha, ado: {area_paths: wrong}}]\n",
        "confirmed: true\nprograms: [{name: Alpha, documents: wrong}]\n",
        "confirmed: true\nprograms: [{name: Alpha, documents: [{title: 3}]}]\n",
        "confirmed: true\nprograms: [{name: Alpha, workstreams: [{id: x, status: 3}]}]\n",
        "confirmed: true\nprograms: [{name: Alpha, fake: a}]\n",
        "confirmed: true\nqueries: [{id: x, engine: invalid}]\n",
        "confirmed: true\nqueries: [{id: x, engine: wiql, organization: o, project: p}]\n",
        "confirmed: true\nqueries: [{id: x, engine: saved_query, organization: o, project: p, query_id: '12345678-1234-1234-1234-123456789abc', wiql: bad}]\n",
        "confirmed: true\nm365: [{id: m, days: wrong}]\n",
        "confirmed: true\nretired: {queries: wrong}\n",
        "confirmed: true\nprograms: [{name: Alpha}, {name: Alpha}]\n",
        "confirmed: true\nqueries: not-a-list\n",
        "confirmed: true\nprograms: [{name: Alpha, workstreams: [{id: x, fake: no}]}]\n",
        "confirmed: true\nretired: {fake: [x]}\n",
    ]
    for fault in faults:
        assert "map" in codes(map_draft(fault), kind="map_check")


def test_protocol_roles_and_parent_items() -> None:
    for role in ("own", "co-lead", "support", "advise"):
        for parent in ("42", "'ABC-42'"):
            value = f"confirmed: true\nprograms: [{{name: Alpha, role: {role}, workstreams: [{{id: lane, parent_item: {parent}, status: any status text}}]}}]\n"
            assert not codes(map_draft(value), kind="map_check")


def test_html_comments_are_not_coverage_or_map_notes() -> None:
    assert "programs" in codes(draft("## 1\nAlpha <!-- Beta -->\n## 2\nAlpha Beta\nEND OF ANSWER"))
    assert "programs" in codes(draft("## 1\nAlpha\n<!--\nBeta\n## 3\n```\n-->\n## 2\nAlpha Beta\nEND OF ANSWER"))
    assert "headings" not in codes(draft("## 1\nAlpha Beta\n<!--\n## 3\n-->\n## 2\nAlpha Beta\nEND OF ANSWER"))
    assert "map" in codes(map_draft().replace(b"## 2. Two\nBeta", b"## 2. Two\n<!-- Beta -->"), kind="map_check")
    assert "map" in codes(map_draft().replace(b"## 2. Two\nBeta", b"## 2. Two\n<!--\nBeta\n-->"), kind="map_check")


def test_headings_fences_and_header_errors() -> None:
    assert "header" in codes(draft().replace(b"---", b"bad", 1))
    assert "header" in codes(draft().replace(b"id: REQ-20261223-01", b"id: REQ-20261223-02"))
    assert "header" in codes(draft().replace(b"---\n\n## 1", b"---\n\n## 1", 1).replace(b"data_as_of: 2026-12-22T00:00:00Z", b"data_as_of: bad"))
    assert "headings" in codes(draft("## 1\nAlpha Beta\n## 1\nAlpha Beta\n## 2\nAlpha Beta\nEND OF ANSWER"))
    assert "headings" in codes(draft("## 2\nAlpha Beta\n## 1\nAlpha Beta\nEND OF ANSWER"))
    assert "headings" in codes(draft("## 1.Title\nAlpha Beta\n## 2\nAlpha Beta\nEND OF ANSWER"))
    assert "map" in codes(map_draft().replace(b"## 1\nAlpha", b"## 1\nAlpha\n\n```text\nopen"), kind="map_check")
    assert "map" in codes(map_draft().replace(b"Preamble", b"## 1\nPreamble"), kind="map_check")
    assert "programs" in {f.code for f in check_draft(draft(), role=DraftRole.ANSWER, request=request(), programs=(ProgramName(" ", ()),))}
    assert "secret" in codes(draft().replace(b"Alpha and Beta", b"Alpha and Beta " + b"q" * 45))
    assert not codes(draft().replace(b"Alpha and Beta", b"Alpha and Beta " + b"a" * 40))
    assert "ado_id" not in codes(draft().replace(b"Alpha and Beta", b"Alpha and Beta [ref]: https://example.test/12345678"))
    assert "ado_id" not in codes(draft().replace(b"Alpha and Beta", b"Alpha and Beta REQ-20261223-01"))


def test_review_errors_and_stub_dates(tmp_path: Path) -> None:
    path = tmp_path / "draft.review.json"
    path.write_bytes(b"\xff")
    assert load_review(path) is None
    path.write_text(json.dumps({"sha256": "0" * 64, "reviewer": "", "verdict": "pass"}))
    assert load_review(path) is None
    path.write_text(json.dumps({"sha256": "0" * 64, "reviewer": "Owner One", "verdict": "pass"}))
    assert check_review(b"x", load_review(path))
    with pytest.raises(ValueError):
        build_stub(request(), replaced_by="REQ-20261223-02", updated=datetime.now(), data_as_of=datetime.now(UTC))
    assert "stub" in codes(draft("## 1\nAlpha Beta\nEND OF ANSWER"), DraftRole.STUB)


def test_fact_markers_are_visible_answer_list_entries_only() -> None:
    bad = "- [F:alpha-x] 2026-12-23 | guess | claim | source: source"
    body = f"## 1\nAlpha Beta\n<!-- {bad} -->\n```\n{bad}\n```\n## 2\nAlpha Beta\nEND OF ANSWER"
    assert "fact" not in codes(draft(body))
    assert "fact" not in codes(draft(body.replace("```\n", "```\n")), DraftRole.ROLLING)
    assert "fact" in codes(draft(body.replace("<!-- " + bad + " -->", bad)))


def test_duplicate_fact_id_in_one_answer_is_rejected_directly() -> None:
    from src.core.exchange.checks import extract_facts

    line = "- [F:alpha-1] 2026-12-23 | confirmed | claim | source: source"
    data = draft("## 1\nAlpha Beta\n" + line + "\n" + line + "\n## 2\nAlpha Beta\nEND OF ANSWER")
    facts, findings = extract_facts(data, request(), (ProgramName("Alpha", (), "alpha"),))
    assert len(facts) == 1 and "Duplicate" in findings[0].message


def test_answer_structure_rejects_malformed_full_baselines_and_compares_sections() -> None:
    from src.core.exchange.checks import answer_structure, compare_answer

    data = draft()
    assert answer_structure(data.replace(b"source: vertex", b"source: external"), request(), full=True) is None
    assert answer_structure(data.replace(b"updated: 2026-12-23T01:00:00+01:00", b"updated: bad"), request(), full=True) is None
    assert answer_structure(data.replace(b"## 2. Two\nA and Beta", b"## 2. Two\n"), request(), full=True) is None
    assert compare_answer(data, b"broken", request()) == ()
    assert compare_answer(data, data, request())[0].code == "section_unchanged"
    assert compare_answer(data.replace(b"Alpha and Beta", b"Alpha changed Beta"), data, request())[0].code == "section_changed"


@pytest.mark.parametrize(("line", "message"), [
    ("- [F:alpha-0] 2026-12-23 | confirmed | claim | source: source", "positive"),
    ("- [F:alpha-1] 2026-13-23 | confirmed | claim | source: source", "date"),
    ("- [F:alpha-1] 2026-12-23 | guess | claim | source: source", "label"),
    ("- [F:other-1] 2026-12-23 | confirmed | claim | source: source", "prefix"),
])
def test_fact_parser_rejects_invalid_numbers_dates_labels_and_prefixes(line: str, message: str) -> None:
    from src.core.exchange.checks import extract_facts

    data = draft("## 1\nAlpha Beta\n" + line + "\n## 2\nAlpha Beta\nEND OF ANSWER")
    facts, findings = extract_facts(data, request(), (ProgramName("Alpha", (), "alpha"),))
    assert facts == () and message in findings[0].message.lower()


def test_early_terminator_and_duplicate_fact_fail_closed() -> None:
    from src.core.exchange.checks import extract_facts

    line = "- [F:alpha-1] 2026-12-23 | confirmed | claim | source: source"
    data = draft("## 1\nAlpha Beta\nEND OF ANSWER\n" + line + "\n" + line + "\n## 2\nAlpha Beta\nEND OF ANSWER")
    facts, findings = extract_facts(data, request(), (ProgramName("Alpha", (), "alpha"),))
    assert facts == () and any("terminator" in f.message.lower() for f in findings)
    assert any("terminator" in f.message.lower() for f in check_draft(data, role=DraftRole.ANSWER, request=request(), programs=PROGRAMS))


def test_blank_fact_claim_or_source_and_indented_code_are_refused() -> None:
    from src.core.exchange.checks import extract_facts

    program = (ProgramName("Alpha", (), "alpha"),)
    for line in ("- [F:alpha-1] 2026-12-23 | confirmed |   | source: source",
                 "- [F:alpha-1] 2026-12-23 | confirmed | claim | source:   ",
                 "- [F:alpha-1] 2026-12-23 | confirmed | claim | source:"):
        data = draft("## 1\nAlpha Beta\n" + line + "\n## 2\nAlpha Beta\nEND OF ANSWER")
        facts, findings = extract_facts(data, request(), program)
        assert facts == () and any("blank" in f.message.lower() for f in findings)
    line = "- [F:alpha-1] 2026-12-23 | confirmed | claim | source: source"
    data = draft("## 1\nAlpha Beta\n    " + line + "\n\t" + line + "\n## 2\nAlpha Beta\nEND OF ANSWER")
    assert extract_facts(data, request(), program) == ((), ())
