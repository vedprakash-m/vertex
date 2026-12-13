from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
from typer.testing import CliRunner
import yaml

import cli
from src.commands import (
    magazine,
    magazine_authoring,
    magazine_lifecycle,
    magazine_reads,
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
    run_cli_in_pty,
    run_status_in_pty,
    run_status_in_process,
    seed_segment_workspace,
    status_action_route,
    status_action_signature,
    validate_status_action,
    _approval_input,
)


def _manifest() -> dict[str, object]:
    payload = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise AssertionError("Magazine lane manifest must be an object.")
    return payload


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
    program_path = program_root / "program.yaml"
    program = (
        yaml.safe_load(program_path.read_text(encoding="utf-8"))
        if program_path.is_file()
        else {}
    )
    program["ado"] = {
        "organization": "program-b",
        "project": "notes",
    }
    program_path.write_text(
        yaml.safe_dump(program, sort_keys=False),
        encoding="utf-8",
    )
    edition_path = (
        program_root
        / "magazine"
        / "editions"
        / "program_b_notes"
        / "edition.yaml"
    )
    edition = yaml.safe_load(edition_path.read_text(encoding="utf-8"))
    edition["sharepoint"]["drafts_visible_to_readers"] = True
    edition_path.write_text(
        yaml.safe_dump(edition, sort_keys=False),
        encoding="utf-8",
    )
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
        if issue == 2:
            continue
        plan["issue"] = issue
        plan["target_send_date"] = (
            "2027-01-19" if issue == 2 else "2026-12-15"
        )
        plan["intake"] = "none" if issue == 2 else "list"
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
    downloads_dir = tmp_path / "downloads"
    return {
        "VERTEX_MAGAZINE_TEST_HARNESS": "1",
        "VERTEX_MAGAZINE_ADO_RECORD": str(tmp_path / "external-attempts.jsonl"),
        "VERTEX_MAGAZINE_DOWNLOADS_DIR": str(downloads_dir),
        "MAGAZINE_DOWNLOADS_DIR": str(downloads_dir),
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
        magazine_reads,
    ):
        monkeypatch.setattr(
            module,
            "PROGRAMS_ROOT",
            programs_root,
        )


def _execute_expected_action(
    action: dict[str, object],
    *,
    expected_signature: str,
    issue: int,
    transcript: Path,
    env: dict[str, str],
) -> tuple[PtyResult, ...]:
    signature = status_action_signature(action)
    if (
        expected_signature == "handoff:sharepoint-copy"
        and signature == "read:pin"
    ):
        argv = action["argv"]
        copy_action = {
            "actor": "ved",
            "kind": "handoff",
            "argv": [],
            "inputs": {},
            "handoff": {
                "type": "sharepoint-copy",
                "artifact": None,
                "expect": "the SharePoint issue page copy is complete",
                "program_id": argv[argv.index("--program") + 1],
                "edition_id": argv[argv.index("--edition") + 1],
                "issue": issue,
            },
            "why": "Copy the approved issue page before pinning it.",
        }
        return (
            execute_next_action(
                copy_action,
                issue=issue,
                transcript=transcript,
                cwd=REPO_ROOT,
                runner=CliRunner(),
                env=env,
            ),
        )
    if signature == "handoff:reply_search":
        assert expected_signature == "replies:add", (
            f"expected {expected_signature}, received {signature}"
        )
        search = execute_next_action(
            action,
            issue=issue,
            transcript=transcript,
            cwd=REPO_ROOT,
            runner=CliRunner(),
            env=env,
        )
        if search.returncode != 0 or not search.commands:
            return (search,)
        results = [search]
        for command in search.commands:
            assert status_action_signature(command) == expected_signature
            result = execute_next_action(
                command,
                issue=issue,
                transcript=transcript,
                cwd=REPO_ROOT,
                runner=CliRunner(),
                env=env,
            )
            results.append(result)
        return tuple(results)
    assert signature == expected_signature, (
        f"expected {expected_signature}, received {signature}"
    )
    result = execute_next_action(
        action,
        issue=issue,
        transcript=transcript,
        cwd=REPO_ROOT,
        runner=CliRunner(),
        env=env,
    )
    results = [result]
    reminder_replies = (
        signature == "handoff:outlook"
        and result.commands
        and all(
            status_action_signature(command) == "replies:add"
            and "--verdict" in command["argv"]
            and
            command["argv"][
                command["argv"].index("--verdict") + 1
            ] == "yes"
            for command in result.commands
        )
    )
    if (
        result.returncode == 0
        and reminder_replies
    ):
        for command in result.commands:
            results.append(
                execute_next_action(
                    command,
                    issue=issue,
                    transcript=transcript,
                    cwd=REPO_ROOT,
                    runner=CliRunner(),
                    env=env,
                )
            )
    return tuple(results)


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
        declared_handoffs: list[dict[str, object]] = []
        (
            program_root
            / "magazine"
            / "editions"
            / edition
            / "issues"
            / f"issue_{issue:03d}"
            / "plan.yaml"
        ).unlink(missing_ok=True)
        intake_root = program_root / "magazine" / "intake"
        intake_before = _snapshot(intake_root) if intake_root.exists() else {}
        for row in golden_rows:
            row_number = int(row["number"])
            owner = str(row["owner"])
            expected_actions = list(row["actions"])
            row_results: list[PtyResult] = []
            for action_number, expected_signature in enumerate(
                expected_actions,
                start=1,
            ):
                if declared_handoffs:
                    action = declared_handoffs.pop(0)
                    next_action = action
                else:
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
                        env=env,
                    )
                    next_action = status.get("next")
                    if not isinstance(next_action, dict):
                        pytest.fail(
                            f"issue {issue} row {row_number} action "
                            f"{action_number}: status next is invalid"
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
                if signature != "handoff:reply_search":
                    assert (
                        signature == expected_signature
                        or (
                            expected_signature == "handoff:sharepoint-copy"
                            and signature == "read:pin"
                        )
                    ), (
                        f"issue {issue} row {row_number} "
                        f"{row['name']}: expected {expected_signature}, "
                        f"received {signature} (owner {owner})"
                    )
                route = status_action_route(action)
                route_owner = owners.get(route, owner)
                before = _snapshot(program_root)
                action_results = _execute_expected_action(
                    action,
                    expected_signature=expected_signature,
                    issue=issue,
                    transcript=transcript,
                    env=env,
                )
                assert all(result.returncode == 0 for result in action_results), (
                    f"issue {issue} row {row_number} "
                    f"{expected_signature}: not implemented "
                    f"(owner {route_owner})\n"
                    + "\n".join(result.output for result in action_results)
                )
                declared_handoffs.extend(
                    dict(handoff)
                    for result in action_results
                    for handoff in result.handoffs
                )
                declared_handoffs.extend(
                    dict(command)
                    for result in action_results
                    for command in result.commands
                    if status_action_signature(command) != "replies:add"
                )
                row_results.extend(action_results)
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
                    env=env,
                )
                assert (
                    following.get("next") != next_action
                    or _snapshot(program_root) != before
                    or any(
                        result.handoffs or result.commands
                        for result in action_results
                    )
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
                    env=env,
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
                    env=env,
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
        if issue == 2:
            intake_after = _snapshot(intake_root) if intake_root.exists() else {}
            assert intake_after == intake_before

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
        row = json.loads(
            (issue_root / "engagement.json").read_text(encoding="utf-8")
        )
        assert row["wins_published"] == 2
        assert row["new_authors"] == 1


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
    issue: int = 1,
) -> None:
    manifest = _manifest()
    program = str(manifest["program"])
    edition = str(manifest["edition"])
    program_root = _stage_program(tmp_path, [1, issue])
    _patch_programs_root(monkeypatch, program_root.parent)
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
    if issue == 2:
        issue_1_plan_path = (
            program_root
            / "magazine"
            / "editions"
            / edition
            / "issues"
            / "issue_001"
            / "plan.yaml"
        )
        issue_2_plan = yaml.safe_load(
            issue_1_plan_path.read_text(encoding="utf-8")
        )
        issue_2_plan["issue"] = 2
        issue_2_plan["target_send_date"] = "2027-01-19"
        issue_2_plan["intake"] = "list"
        issue_2_plan_path = (
            program_root
            / "magazine"
            / "editions"
            / edition
            / "issues"
            / "issue_002"
            / "plan.yaml"
        )
        issue_2_plan_path.parent.mkdir(parents=True, exist_ok=True)
        issue_2_plan_path.write_text(
            yaml.safe_dump(issue_2_plan, sort_keys=False),
            encoding="utf-8",
        )
    seed_segment_workspace(
        program_root,
        segment=segment,
        edition=edition,
        issue=issue,
        segment_step=segment_step,
        downloads_dir=tmp_path / "downloads",
    )
    row_numbers = {
        "authoring": range(6, 12),
        "lifecycle_records": range(15, 19),
        "reads_writes": range(14, 22),
        "analytics_intake": range(23, 25),
        "issue2_intake": range(22, 24),
        "status_doctor": (24,),
    }[segment]
    golden_rows = [
        row
        for row in manifest["golden_path_rows"]
        if int(row["number"]) in row_numbers
    ]
    first_signature = str(golden_rows[0]["actions"][0])
    env = _lane_env(tmp_path, program_root.parent)
    first_status = run_status_in_process(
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
        env=env,
    )
    first_action = validate_status_action(
        first_status,
        allowed_routes=frozenset(manifest["allowed_routes"]),
    )
    assert status_action_signature(first_action) == first_signature, (
        f"segment {segment} did not start at its first golden action: "
        f"expected {first_signature}, received "
        f"{status_action_signature(first_action)}"
    )
    transcript = tmp_path / f"{segment}.tsv"
    declared_handoffs: list[dict[str, object]] = []
    for row in golden_rows:
        row_number = int(row["number"])
        results: list[PtyResult] = []
        for expected_signature in row["actions"]:
            if declared_handoffs:
                action = declared_handoffs.pop(0)
            else:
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
                    env=env,
                )
                action = validate_status_action(
                    status,
                    allowed_routes=frozenset(manifest["allowed_routes"]),
                )
            signature = status_action_signature(action)
            if signature != "handoff:reply_search":
                assert signature == expected_signature, (
                    f"segment {segment} row {row_number}: "
                    f"expected {expected_signature}, received {signature} "
                    f"(owner {row['owner']})"
                )
            before = _snapshot(program_root)
            action_env = _lane_env(tmp_path, program_root.parent)
            action_results = _execute_expected_action(
                action,
                expected_signature=expected_signature,
                issue=issue,
                transcript=transcript,
                env=action_env,
            )
            assert all(result.returncode == 0 for result in action_results), (
                f"segment {segment} row {row_number} "
                f"{expected_signature}: not implemented "
                f"(owner {row['owner']})\n"
                + "\n".join(result.output for result in action_results)
            )
            declared_handoffs.extend(
                dict(handoff)
                for result in action_results
                for handoff in result.handoffs
            )
            declared_handoffs.extend(
                dict(command)
                for result in action_results
                for command in result.commands
                if status_action_signature(command) != "replies:add"
            )
            results.extend(action_results)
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
                env=env,
            )
            external_followups = (
                tuple(result.handoffs for result in action_results)
                + tuple(result.commands for result in action_results)
            )
            assert (
                following.get("next") != action
                or _snapshot(program_root) != before
                or any(external_followups)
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


def test_segment_authoring(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _assert_segment(
        tmp_path,
        monkeypatch,
        segment="authoring",
    )


def test_approval_pty_inputs_cover_save_and_release() -> None:
    save = _approval_input("approve:save").splitlines()
    release = _approval_input("approve:release").splitlines()

    assert save[:4] == [
        "none",
        "yes",
        "1",
        "A draft on this page is visible only to its editors.",
    ]
    assert save[4:] == ["yes", "yes"]
    assert release == ["readers", "1", "yes", "yes", "yes"]
    assert status_action_signature(
        {
            "kind": "handoff",
            "handoff": {
                "type": "run_script",
                "artifact": "scripts/save-intent-1.js",
                "expect": "vertex-save-intent-1.json",
            },
        }
    ) == "handoff:save-script"


def test_segment_lifecycle_records(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _assert_segment(
        tmp_path,
        monkeypatch,
        segment="lifecycle_records",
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


def test_segment_analytics_intake(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _assert_segment(
        tmp_path,
        monkeypatch,
        segment="analytics_intake",
    )


def test_segment_issue2_intake(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _assert_segment(
        tmp_path,
        monkeypatch,
        segment="issue2_intake",
        issue=2,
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
    assert status_action_signature(action) == "read:intake-index"
    assert not (tmp_path / "external-attempts.jsonl").read_text(
        encoding="utf-8"
    ).strip()


@pytest.mark.xfail(
    strict=True,
    reason="withdraw TTY and typed-issue enforcement is owned by LIFE",
)
def test_withdraw_v3_tty_requires_typed_issue(tmp_path: Path) -> None:
    manifest = _manifest()
    program_root = _stage_program(tmp_path, [1])
    result = run_cli_in_pty(
        [
            "vertex",
            "magazine",
            "withdraw",
            "--program",
            str(manifest["program"]),
            "--edition",
            str(manifest["edition"]),
            "--issue",
            "1",
            "--arev",
            "1",
            "--reason",
            "Correction.",
        ],
        cwd=REPO_ROOT,
        input_text="2\n",
        env=_lane_env(tmp_path, program_root.parent),
    )

    assert result.returncode != 0
    assert "Typed issue number did not match --issue." in result.output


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
        for token in ("--status-result", "--intent")
    )


def test_node_mock_reaches_issued_read_without_external_writes(
    tmp_path: Path,
) -> None:
    manifest = _manifest()
    program_root = _stage_program(tmp_path, [1])
    edition_path = (
        program_root
        / "magazine"
        / "editions"
        / str(manifest["edition"])
        / "edition.yaml"
    )
    edition_config = yaml.safe_load(edition_path.read_text(encoding="utf-8"))
    edition_config["sharepoint"]["page_read_runner"] = "agent"
    edition_path.write_text(
        yaml.safe_dump(edition_config, sort_keys=False),
        encoding="utf-8",
    )
    env = {**os.environ, **_lane_env(tmp_path, program_root.parent)}
    issued = subprocess.run(
        [
            sys.executable,
            "-c",
            "from cli import app; app()",
            "magazine",
            "read",
            "--program",
            str(manifest["program"]),
            "--edition",
            str(manifest["edition"]),
            "--issue",
            "1",
            "--purpose",
            "pin",
            "--page-url",
            (
                "https://program-b.invalid/teams/notes/SitePages/"
                "synthetic-newsletter.aspx"
            ),
        ],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert issued.returncode == 0, issued.stderr or issued.stdout
    wrappers = list(
        (
            program_root
            / "magazine"
            / "editions"
            / str(manifest["edition"])
            / "issues"
            / "issue_001"
            / "browser"
        ).glob("*/read_*.js")
    )
    assert len(wrappers) == 1
    runner = SCRIPTS_ROOT / "magazine_node_runner.mjs"
    completed = subprocess.run(
        [
            "node",
            str(runner),
            "--script",
            str(wrappers[0]),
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
    assert payload["downloads"] == []
    assert payload["result"]["schema_version"] == "3.0"
    assert len(payload["result"]["summary_digest"]) == 64
    assert all(
        str(request["url"]).startswith(
            "https://program-b.invalid/teams/notes/"
        )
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
