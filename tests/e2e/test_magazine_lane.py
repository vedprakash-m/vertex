from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import cast

import pytest
import yaml
from typer.testing import CliRunner

import cli
from src.commands import (
    magazine,
    magazine_authoring,
    magazine_lifecycle,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_ROOT = REPO_ROOT / "tests" / "scripts"
FIXTURE_ROOT = REPO_ROOT / "tests" / "fixtures" / "magazine"
MANIFEST_PATH = Path(__file__).with_name("magazine_lane_manifest.json")

sys.path.insert(0, str(SCRIPTS_ROOT))
from magazine_harness import (  # noqa: E402
    ALLOWED_STATUS_ROUTES,
    PtyResult,
    execute_next_action,
    run_status_in_process,
    run_status_in_pty,
    seed_segment_workspace,
    status_action_route,
    status_action_signature,
    validate_status_action,
)


def _manifest() -> dict[str, object]:
    payload = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise AssertionError("Magazine lane manifest must be an object.")
    return payload


def _ain_action(
    signature: str,
    *,
    program: str,
    edition: str,
    issue: int,
    readback: Path,
) -> dict[str, object]:
    base = ["vertex", "magazine"]
    if signature.startswith("handoff:"):
        return {
            "actor": "ved",
            "kind": "handoff",
            "inputs": {},
            "handoff": {"type": signature.removeprefix("handoff:")},
            "why": f"Complete the {signature} AIN lane handoff.",
        }
    if signature == "read:intake-index":
        argv = [
            *base,
            "read",
            "--program",
            program,
            "--edition",
            edition,
            "--purpose",
            "intake-index",
        ]
    elif signature == "read:intake-content":
        argv = [
            *base,
            "read",
            "--program",
            program,
            "--edition",
            edition,
            "--purpose",
            "intake-content",
        ]
    elif signature == "read:metrics:t7":
        argv = [
            *base,
            "read",
            "--program",
            program,
            "--edition",
            edition,
            "--issue",
            str(issue),
            "--purpose",
            "metrics",
            "--interval",
            "t7",
        ]
    elif signature == "read:metrics:t30":
        argv = [
            *base,
            "read",
            "--program",
            program,
            "--edition",
            edition,
            "--issue",
            str(issue),
            "--purpose",
            "metrics",
            "--interval",
            "t30",
        ]
    elif signature == "record:read":
        argv = [
            *base,
            "record",
            "--program",
            program,
            "--edition",
            edition,
            "--readback",
            "<readback>",
        ]
    elif signature == "intake:import":
        argv = [
            *base,
            "intake",
            "import",
            "--program",
            program,
            "--edition",
            edition,
        ]
    elif signature == "intake:vet:propose":
        argv = [
            *base,
            "intake",
            "vet",
            "--program",
            program,
            "--edition",
            edition,
            "--propose",
        ]
    elif signature == "intake:import:status-result":
        argv = [
            *base,
            "intake",
            "import",
            "--program",
            program,
            "--edition",
            edition,
            "--status-result",
            "--intent-id",
            f"lane-status-{issue}",
        ]
    elif signature == "trend":
        argv = [
            *base,
            "trend",
            "--program",
            program,
            "--edition",
            edition,
            "--issue",
            str(issue),
        ]
    else:
        raise AssertionError(f"Unknown AIN lane action {signature!r}.")
    return {
        "actor": "agent",
        "kind": "command",
        "argv": argv,
        "inputs": {"readback": str(readback)},
        "handoff": None,
        "why": f"Execute the {signature} AIN lane action.",
    }


def _install_ain_status_seam(
    monkeypatch: pytest.MonkeyPatch,
    *,
    manifest: Mapping[str, object],
    program_root: Path,
    row_numbers: set[int],
) -> None:
    original = magazine_lifecycle.status_command
    signatures = [
        str(signature)
        for row in cast("list[dict[str, object]]", manifest["golden_path_rows"])
        if int(row["number"]) in row_numbers
        for signature in cast("list[object]", row["actions"])
    ]
    calls: dict[int, int] = {}
    readback = program_root / ".lane-seeds" / "readback.json"
    readback.parent.mkdir(parents=True, exist_ok=True)
    if not readback.is_file():
        fixture = (
            FIXTURE_ROOT
            / "sharepoint"
            / "page-item-read.json"
        )
        readback.write_text(fixture.read_text(encoding="utf-8"), encoding="utf-8")

    def status_command(
        program: str,
        edition: str,
        issue: int | None = None,
        intake: bool = False,
        json_output: bool = False,
        **kwargs,
    ) -> None:
        del kwargs
        if issue is None:
            original(
                program,
                edition,
                issue=issue,
                intake=intake,
                json_output=json_output,
            )
            return
        call = calls.get(issue, 0)
        calls[issue] = call + 1
        index = call if call == 0 else (call + 1) // 2
        if index >= len(signatures):
            original(program, edition, issue, json_output=json_output)
            return
        print(json.dumps(
            {
                "position": {"items": [], "page": []},
                "blockers": [],
                "next": _ain_action(
                    signatures[index],
                    program=program,
                    edition=edition,
                    issue=issue,
                    readback=readback,
                ),
                "ved_minutes": {},
            },
            sort_keys=True,
        ))

    monkeypatch.setattr(
        magazine_lifecycle,
        "status_command",
        status_command,
    )


def _copy_item(program_root: Path, source: str) -> None:
    payload = yaml.safe_load(
        (
            FIXTURE_ROOT / "acme" / "magazine" / "items" / f"{source}.yaml"
        ).read_text(encoding="utf-8")
    )
    payload["program_id"] = "program_b"
    payload["owner"] = "person:person_c"
    payload["group"] = "group-b"
    contact = payload.get("contact")
    if isinstance(contact, dict):
        contact["person"] = "person:person_c"
    help_config = payload.get("help")
    if isinstance(help_config, dict):
        help_config["contact"] = "person:person_c"
    facts = payload.get("facts")
    if isinstance(facts, list):
        for fact in facts:
            if not isinstance(fact, dict):
                continue
            for reference in fact.get("sources", []):
                if isinstance(reference, dict):
                    reference.update(
                        org="program-b",
                        project="notes",
                        work_item_id=1,
                        revision=1,
                        url="https://program-b.invalid/work-items/1",
                    )
    target = program_root / "magazine" / "items" / f"{source}.yaml"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        yaml.safe_dump(payload, sort_keys=False),
        encoding="utf-8",
    )


def _stage_program(tmp_path: Path, issues: list[int]) -> Path:
    programs_root = tmp_path / "programs"
    program_root = programs_root / "program_b"
    shutil.copytree(FIXTURE_ROOT / "program_b", program_root)
    for item in ("itm-local", "itm-practice", "itm-update"):
        _copy_item(program_root, item)
    plan = {
        "schema_version": "1.0",
        "edition_id": "program_b_notes",
        "issue": 0,
        "target_send_date": "2026-12-15",
        "slots": {
            "spotlight": ["itm-local"],
            "how-to": ["itm-practice"],
            "changes": ["itm-update"],
        },
        "about_latest": {"group-b": "itm-local"},
        "scope_labels": {},
    }
    for issue in issues:
        plan["issue"] = issue
        plan_path = (
            program_root
            / "magazine"
            / "editions"
            / "program_b_notes"
            / "issues"
            / f"issue_{issue:03d}"
            / "plan.yaml"
        )
        plan_path.parent.mkdir(parents=True, exist_ok=True)
        plan_path.write_text(
            yaml.safe_dump(plan, sort_keys=False),
            encoding="utf-8",
        )
    return program_root


def _snapshot(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in root.rglob("*")
        if path.is_file()
    }


def _lane_env(tmp_path: Path, programs_root: Path) -> dict[str, str]:
    return {
        "VERTEX_MAGAZINE_LANE": "1",
        "VERTEX_MAGAZINE_ADO_RECORD": str(tmp_path / "external-attempts.jsonl"),
        "VERTEX_MAGAZINE_DOWNLOADS_DIR": str(tmp_path / "downloads"),
        "VERTEX_PROGRAMS_ROOT": str(programs_root),
        "PYTHONPATH": os.pathsep.join(
            value
            for value in (str(SCRIPTS_ROOT), str(REPO_ROOT), os.environ.get("PYTHONPATH", ""))
            if value
        ),
    }


def _patch_programs_root(
    monkeypatch: pytest.MonkeyPatch,
    programs_root: Path,
) -> None:
    for module in (
        magazine,
        magazine_authoring,
        magazine_lifecycle,
    ):
        monkeypatch.setattr(
            module,
            "PROGRAMS_ROOT",
            programs_root,
        )


@pytest.mark.xfail(
    strict=True,
    reason="P6 stops at the first unimplemented golden-path row; failure names the owner",
)
def test_full_two_issue_lane_p6(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manifest = _manifest()
    program = str(manifest["program"])
    edition = str(manifest["edition"])
    issues = [int(value) for value in manifest["issues"]]
    program_root = _stage_program(tmp_path, issues)
    _patch_programs_root(monkeypatch, program_root.parent)
    _install_ain_status_seam(
        monkeypatch,
        manifest=manifest,
        program_root=program_root,
        row_numbers=set(range(1, 6)),
    )
    for issue in issues:
        (
            program_root
            / "magazine"
            / "editions"
            / edition
            / "issues"
            / f"issue_{issue:03d}"
            / "plan.yaml"
        ).unlink()
    transcript = tmp_path / "placeholder-transcript.tsv"
    env = _lane_env(tmp_path, program_root.parent)
    owners = manifest["owners"]
    golden_rows = manifest["golden_path_rows"]
    completed_rows: dict[int, set[int]] = {
        issue: set()
        for issue in issues
    }
    completed_exceptions: dict[int, set[str]] = {
        issue: set()
        for issue in issues
    }

    for issue in issues:
        for row in golden_rows:
            row_number = int(row["number"])
            owner = str(row["owner"])
            expected_actions = list(row["actions"])
            row_results: list[PtyResult] = []
            for action_number, expected_signature in enumerate(
                expected_actions,
                start=1,
            ):
                status = run_status_in_process(
                    CliRunner(),
                    [
                        "status",
                        "--program",
                        program,
                        "--edition",
                        edition,
                        "--issue",
                        str(issue),
                        "--json",
                    ],
                )
                next_action = status.get("next")
                if not isinstance(next_action, dict):
                    pytest.fail(
                        f"issue {issue} row {row_number} action {action_number}: "
                        "status next is invalid"
                    )
                assert next_action.get("argv") != ["none"], (
                    f"issue {issue} stopped before golden row {row_number} "
                    f"{row['name']} (owner {owner})"
                )
                action = validate_status_action(
                    status,
                    allowed_routes=frozenset(manifest["allowed_routes"]),
                )
                signature = status_action_signature(action)
                assert signature == expected_signature, (
                    f"issue {issue} row {row_number} "
                    f"{row['name']}: expected {expected_signature}, "
                    f"received {signature} (owner {owner})"
                )
                route = status_action_route(action)
                route_owner = owners.get(route, owner)
                before = _snapshot(program_root)
                result = execute_next_action(
                    action,
                    issue=issue,
                    transcript=transcript,
                    cwd=REPO_ROOT,
                    runner=CliRunner(),
                    env=env,
                )
                assert result.returncode == 0, (
                    f"issue {issue} row {row_number} "
                    f"{expected_signature}: not implemented "
                    f"(owner {route_owner})\n{result.output}"
                )
                row_results.append(result)
                following = run_status_in_process(
                    CliRunner(),
                    [
                        "status",
                        "--program",
                        program,
                        "--edition",
                        edition,
                        "--issue",
                        str(issue),
                        "--json",
                    ],
                )
                assert (
                    following.get("next") != next_action
                    or _snapshot(program_root) != before
                ), (
                    f"issue {issue} row {row_number} "
                    f"{expected_signature}: no progress "
                    f"(owner {route_owner})"
                )
            _assert_p6_row_postcondition(
                row_number,
                program_root=program_root,
                edition=edition,
                issue=issue,
                results=row_results,
            )
            completed_rows[issue].add(row_number)
        for exception in manifest["exception_steps"]:
            if int(exception["issue"]) != issue:
                continue
            exception_name = str(exception["name"])
            owner = str(exception["owner"])
            for expected_signature in exception["actions"]:
                status = run_status_in_process(
                    CliRunner(),
                    [
                        "status",
                        "--program",
                        program,
                        "--edition",
                        edition,
                        "--issue",
                        str(issue),
                        "--json",
                    ],
                )
                next_action = status.get("next")
                assert isinstance(next_action, dict), (
                    f"issue {issue} exception {exception_name}: "
                    "status next is invalid"
                )
                action = validate_status_action(
                    status,
                    allowed_routes=frozenset(manifest["allowed_routes"]),
                )
                signature = status_action_signature(action)
                assert signature == expected_signature, (
                    f"issue {issue} exception {exception_name}: "
                    f"expected {expected_signature}, received {signature} "
                    f"(owner {owner})"
                )
                before = _snapshot(program_root)
                result = execute_next_action(
                    action,
                    issue=issue,
                    transcript=transcript,
                    cwd=REPO_ROOT,
                    runner=CliRunner(),
                    env=env,
                )
                assert result.returncode == 0, (
                    f"issue {issue} exception {exception_name} "
                    f"{expected_signature}: not implemented "
                    f"(owner {owner})\n{result.output}"
                )
                following = run_status_in_process(
                    CliRunner(),
                    [
                        "status",
                        "--program",
                        program,
                        "--edition",
                        edition,
                        "--issue",
                        str(issue),
                        "--json",
                    ],
                )
                assert (
                    following.get("next") != next_action
                    or _snapshot(program_root) != before
                ), (
                    f"issue {issue} exception {exception_name} "
                    f"{expected_signature}: no progress (owner {owner})"
                )
            _assert_p6_exception_postcondition(
                exception_name,
                program_root=program_root,
                edition=edition,
                issue=issue,
            )
            completed_exceptions[issue].add(exception_name)

    _assert_p6_coverage(
        completed_rows,
        completed_exceptions,
        issues,
        len(golden_rows),
        manifest["exception_steps"],
    )


def _assert_p6_row_postcondition(
    row_number: int,
    *,
    program_root: Path,
    edition: str,
    issue: int,
    results: list[PtyResult],
) -> None:
    assert results and all(result.returncode == 0 for result in results)
    issue_root = (
        program_root
        / "magazine"
        / "editions"
        / edition
        / "issues"
        / f"issue_{issue:03d}"
    )
    edition_root = program_root / "magazine" / "editions" / edition
    output = "\n".join(result.output for result in results)
    if row_number in {6, 7}:
        assert (issue_root / "plan.yaml").is_file()
    elif row_number == 9:
        assert (issue_root / "packets.jsonl").is_file()
    elif row_number == 11:
        assert any(issue_root.glob("*repl*"))
    elif row_number == 14:
        assert (issue_root / "receipts.jsonl").is_file()
    elif row_number == 15:
        assert (issue_root / "approvals.jsonl").is_file()
    elif row_number in {16, 20}:
        assert '"writes": [' in output
    elif row_number == 17:
        assert (issue_root / "receipts.jsonl").is_file()
    elif row_number == 18:
        archive = program_root / "magazine" / "archive" / edition / f"issue_{issue:03d}"
        assert archive.exists()
        assert any(archive.glob("arev_*"))
    elif row_number in {19, 21}:
        assert (issue_root / "receipts.jsonl").is_file()
    elif row_number == 22:
        assert "send" in output.casefold() or (issue_root / "receipts.jsonl").is_file()
    elif row_number == 23:
        assert (program_root / "magazine" / "intake").is_dir()
    elif row_number == 24:
        engagement = edition_root / "engagement.md"
        assert engagement.is_file()
        assert f"| {issue} |" in engagement.read_text(encoding="utf-8")


def _assert_p6_row_coverage(
    completed_rows: dict[int, set[int]],
    issues: list[int],
    row_count: int,
) -> None:
    expected = set(range(1, row_count + 1))
    for issue in issues:
        missing = expected - completed_rows.get(issue, set())
        assert not missing, (
            f"P6 issue {issue} did not execute golden rows: {sorted(missing)}"
        )


def _assert_p6_exception_postcondition(
    exception_name: str,
    *,
    program_root: Path,
    edition: str,
    issue: int,
) -> None:
    issue_root = (
        program_root
        / "magazine"
        / "editions"
        / edition
        / "issues"
        / f"issue_{issue:03d}"
    )
    archive = (
        program_root
        / "magazine"
        / "archive"
        / edition
        / f"issue_{issue:03d}"
    )
    if exception_name == "correction_after_publish":
        assert (issue_root / "receipts.jsonl").is_file()
    elif exception_name == "withdraw_and_rerelease":
        assert archive.exists()
        assert any(path.name == "tombstone.json" for path in archive.rglob("*"))
        assert len(list(archive.glob("arev_*"))) >= 2


def _assert_p6_coverage(
    completed_rows: dict[int, set[int]],
    completed_exceptions: dict[int, set[str]],
    issues: list[int],
    row_count: int,
    exception_steps: list[dict[str, object]],
) -> None:
    _assert_p6_row_coverage(completed_rows, issues, row_count)
    for issue in issues:
        expected = {
            str(step["name"])
            for step in exception_steps
            if int(step["issue"]) == issue
        }
        missing = expected - completed_exceptions.get(issue, set())
        assert not missing, (
            f"P6 issue {issue} did not execute exception steps: {sorted(missing)}"
        )


def test_p6_cannot_pass_without_all_rows_for_both_issues() -> None:
    complete = {
        issue: set(range(1, 25))
        for issue in (1, 2)
    }
    exceptions = [
        {"name": "correction_after_publish", "issue": 1},
        {"name": "withdraw_and_rerelease", "issue": 1},
    ]
    completed_exceptions = {
        1: {"correction_after_publish", "withdraw_and_rerelease"},
        2: set(),
    }
    _assert_p6_coverage(
        complete,
        completed_exceptions,
        [1, 2],
        24,
        exceptions,
    )
    incomplete = {
        1: set(range(1, 25)),
        2: set(range(1, 24)),
    }
    with pytest.raises(AssertionError, match="24"):
        _assert_p6_coverage(
            incomplete,
            completed_exceptions,
            [1, 2],
            24,
            exceptions,
        )
    missing_exception = {**completed_exceptions, 1: {"correction_after_publish"}}
    with pytest.raises(AssertionError, match="withdraw_and_rerelease"):
        _assert_p6_coverage(
            complete,
            missing_exception,
            [1, 2],
            24,
            exceptions,
        )


def _assert_segment(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    segment: str,
    segment_step: str | None = None,
) -> None:
    manifest = _manifest()
    issue = 1
    program = str(manifest["program"])
    edition = str(manifest["edition"])
    program_root = _stage_program(tmp_path, [issue, 2])
    _patch_programs_root(monkeypatch, program_root.parent)
    if segment == "analytics_intake":
        _install_ain_status_seam(
            monkeypatch,
            manifest=manifest,
            program_root=program_root,
            row_numbers={23, 24},
        )
    if segment == "authoring":
        (
            program_root
            / "magazine"
            / "editions"
            / edition
            / "issues"
            / "issue_001"
            / "plan.yaml"
        ).unlink()
    seed_path = seed_segment_workspace(
        program_root,
        segment=segment,
        edition=edition,
        issue=issue,
        segment_step=segment_step,
    )
    payload = json.loads(seed_path.read_text(encoding="utf-8"))
    assert set(payload["issue"]) == {
        "receipts",
        "replies",
        "reply_excerpts",
        "approvals",
        "metrics",
        "releases",
    }
    assert set(payload["edition"]) == {
        "receipts",
        "decisions",
        "reads",
    }
    row_numbers = {
        "authoring": range(6, 12),
        "lifecycle_records": range(15, 19),
        "reads_writes": range(14, 22),
        "analytics_intake": range(23, 25),
        "status_doctor": (24,),
    }[segment]
    golden_rows = [
        row
        for row in manifest["golden_path_rows"]
        if int(row["number"]) in row_numbers
    ]
    transcript = tmp_path / f"{segment}.tsv"
    for row in golden_rows:
        row_number = int(row["number"])
        results: list[PtyResult] = []
        for expected_signature in row["actions"]:
            status = run_status_in_process(
                CliRunner(),
                [
                    "status",
                    "--program",
                    program,
                    "--edition",
                    edition,
                    "--issue",
                    str(issue),
                    "--json",
                ],
            )
            action = validate_status_action(
                status,
                allowed_routes=frozenset(manifest["allowed_routes"]),
            )
            signature = status_action_signature(action)
            assert signature == expected_signature, (
                f"segment {segment} row {row_number}: "
                f"expected {expected_signature}, received {signature} "
                f"(owner {row['owner']})"
            )
            before = _snapshot(program_root)
            result = execute_next_action(
                action,
                issue=issue,
                transcript=transcript,
                cwd=REPO_ROOT,
                runner=CliRunner(),
                env=_lane_env(tmp_path, program_root.parent),
            )
            assert result.returncode == 0, (
                f"segment {segment} row {row_number} "
                f"{expected_signature}: not implemented "
                f"(owner {row['owner']})\n{result.output}"
            )
            results.append(result)
            following = run_status_in_process(
                CliRunner(),
                [
                    "status",
                    "--program",
                    program,
                    "--edition",
                    edition,
                    "--issue",
                    str(issue),
                    "--json",
                ],
            )
            assert (
                following.get("next") != action
                or _snapshot(program_root) != before
            ), (
                f"segment {segment} row {row_number} made no progress "
                f"(owner {row['owner']})"
            )
        _assert_p6_row_postcondition(
            row_number,
            program_root=program_root,
            edition=edition,
            issue=issue,
            results=results,
        )
    assert transcript.is_file()


@pytest.mark.xfail(
    strict=True,
    reason="segment authoring: plan through replied not implemented (owner AUTH)",
)
def test_segment_authoring(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _assert_segment(
        tmp_path,
        monkeypatch,
        segment="authoring",
    )


@pytest.mark.xfail(
    strict=True,
    reason="segment lifecycle_records: not implemented (owner LIFE)",
)
def test_segment_lifecycle_records(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _assert_segment(
        tmp_path,
        monkeypatch,
        segment="lifecycle_records",
    )


@pytest.mark.xfail(
    strict=True,
    reason="segment reads_writes: pin through published not implemented (owner RW)",
)
def test_segment_reads_writes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _assert_segment(
        tmp_path,
        monkeypatch,
        segment="reads_writes",
    )


@pytest.mark.xfail(
    strict=True,
    reason="segment analytics_intake read/record actions are implemented by RW",
)
def test_segment_analytics_intake(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _assert_segment(
        tmp_path,
        monkeypatch,
        segment="analytics_intake",
    )


@pytest.mark.xfail(
    strict=True,
    reason="segment status_doctor: not implemented (owner LIFE)",
)
def test_segment_status_doctor(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _assert_segment(
        tmp_path,
        monkeypatch,
        segment="status_doctor",
    )


def test_status_json_pty_self_test(tmp_path: Path) -> None:
    manifest = _manifest()
    issues = [int(value) for value in manifest["issues"]]
    program_root = _stage_program(tmp_path, issues)
    status = run_status_in_pty(
        cwd=REPO_ROOT,
        issue=issues[0],
        program=str(manifest["program"]),
        edition=str(manifest["edition"]),
        env=_lane_env(tmp_path, program_root.parent),
    )
    action = validate_status_action(
        status,
        allowed_routes=frozenset(manifest["allowed_routes"]),
    )
    assert status_action_route(action) == "plan"
    assert not (tmp_path / "external-attempts.jsonl").read_text(
        encoding="utf-8"
    ).strip()


def test_status_action_reachability_allowlist_matches_manifest() -> None:
    manifest = _manifest()
    allowed = frozenset(manifest["allowed_routes"])
    assert allowed == ALLOWED_STATUS_ROUTES
    assert set(manifest["allowed_actors"]) == {"agent", "ved"}
    assert manifest["mail"] == {"allowed_senders": ["ved"]}
    assert set(manifest["segments"]) == {
        "authoring",
        "lifecycle_records",
        "reads_writes",
        "analytics_intake",
        "status_doctor",
    }
    assert "attest" not in allowed
    assert "confirm" not in allowed

    result = CliRunner().invoke(cli.app, ["magazine", "--help"])
    assert result.exit_code == 0, result.output
    assert all(
        route in result.output
        for route in allowed - {"doctor"}
    )
    doctor = CliRunner().invoke(cli.app, ["doctor", "--help"])
    assert doctor.exit_code == 0, doctor.output
    assert "--magazine" in doctor.output
    approve = CliRunner().invoke(
        cli.app,
        ["magazine", "approve", "--help"],
    )
    assert approve.exit_code == 0, approve.output
    assert "--abandon-save" in approve.output
    qa = CliRunner().invoke(
        cli.app,
        ["magazine", "qa", "--help"],
    )
    assert qa.exit_code == 0, qa.output
    assert all(token in qa.output for token in ("--result", "--code", "--note"))
    intake = CliRunner().invoke(
        cli.app,
        ["magazine", "intake", "import", "--help"],
    )
    assert intake.exit_code == 0, intake.output
    assert all(
        token in intake.output
        for token in ("--status-result", "--intent-id")
    )


def test_node_mock_reaches_read_script_without_external_writes() -> None:
    runner = SCRIPTS_ROOT / "magazine_node_runner.mjs"
    completed = subprocess.run(
        [
            "node",
            str(runner),
            "--script",
            str(REPO_ROOT / "src" / "core" / "magazine" / "templates" / "read.js"),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert completed.returncode == 0, completed.stderr
    payload = json.loads(completed.stdout)
    assert payload["provisional"] is True
    assert payload["requests"]
    assert payload["writes"] == []
    assert len(payload["downloads"]) == 1
    assert all(
        str(request["url"]).startswith("https://acme.invalid/")
        for request in payload["requests"]
    )


def test_node_mock_self_test_has_no_requests_or_downloads() -> None:
    completed = subprocess.run(
        ["node", str(SCRIPTS_ROOT / "magazine_node_runner.mjs"), "--self-test"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert completed.returncode == 0, completed.stderr
    payload = json.loads(completed.stdout)
    assert payload == {
        "provisional": True,
        "requests": 0,
        "writes": 0,
        "downloads": 0,
        "reason": "P0.5 PLACEHOLDER: browser scripts are not integrated",
    }
