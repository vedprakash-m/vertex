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

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_ROOT = REPO_ROOT / "tests" / "scripts"
FIXTURE_ROOT = REPO_ROOT / "tests" / "fixtures" / "magazine"
MANIFEST_PATH = Path(__file__).with_name("magazine_lane_manifest.json")

sys.path.insert(0, str(SCRIPTS_ROOT))
from magazine_harness import (  # noqa: E402
    ALLOWED_STATUS_ROUTES,
    execute_next_action,
    run_status_in_pty,
    run_status_in_process,
    seed_segment_workspace,
    status_action_route,
    validate_status_action,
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


@pytest.mark.parametrize(
    ("step", "issue"),
    [
        pytest.param(
            1,
            1,
            marks=pytest.mark.xfail(
                strict=True,
                reason="step 1 plan new: not implemented (owner AUTH)",
            ),
        ),
        pytest.param(
            2,
            2,
            marks=pytest.mark.xfail(
                strict=True,
                reason="step 2 plan new: not implemented (owner AUTH)",
            ),
        ),
    ],
)
def test_full_two_issue_lane_p6_executes_first_action(
    tmp_path: Path,
    step: int,
    issue: int,
) -> None:
    manifest = _manifest()
    program = str(manifest["program"])
    edition = str(manifest["edition"])
    issues = [int(value) for value in manifest["issues"]]
    assert issue in issues
    program_root = _stage_program(tmp_path, issues)
    plan_path = (
        program_root
        / "magazine"
        / "editions"
        / edition
        / "issues"
        / f"issue_{issue:03d}"
        / "plan.yaml"
    )
    plan_path.unlink()
    before = _snapshot(program_root)
    transcript = tmp_path / "placeholder-transcript.tsv"
    env = _lane_env(tmp_path, program_root.parent)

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
    assert status_action_route(action) in manifest["allowed_routes"]
    result = execute_next_action(
        action,
        issue=issue,
        transcript=transcript,
        cwd=REPO_ROOT,
        runner=CliRunner(),
        env=env,
    )
    assert result.returncode == 0, result.output
    assert _snapshot(program_root) != before
    assert plan_path.is_file(), (
        f"step {step} plan new: not implemented (owner AUTH)"
    )
    assert transcript.read_text(encoding="utf-8").startswith(
        f"{issue}\tagent\tvertex magazine plan new "
    )


def _assert_segment(
    tmp_path: Path,
    *,
    segment: str,
    segment_step: str | None = None,
) -> None:
    manifest = _manifest()
    issue = 1
    program = str(manifest["program"])
    edition = str(manifest["edition"])
    program_root = _stage_program(tmp_path, [issue, 2])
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
    status = run_status_in_process(
        CliRunner(),
        [
            *(["magazine"] if segment == "analytics_intake" else []),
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
    expected_route = {
        ("authoring", None): "plan",
        ("lifecycle_records", None): "approve",
        ("reads_writes", None): "record",
        ("analytics_intake", "metrics"): "metrics",
        ("analytics_intake", "trend"): "trend",
        ("analytics_intake", "intake"): "intake",
        ("status_doctor", None): "doctor",
    }[(segment, segment_step)]
    assert status_action_route(action) == expected_route, (
        f"segment {segment} {segment_step or ''}: "
        f"LIFE status did not derive {expected_route}"
    )
    transcript = tmp_path / f"{segment}.tsv"
    result = execute_next_action(
        action,
        issue=issue,
        transcript=transcript,
        cwd=REPO_ROOT,
        runner=CliRunner(),
        env=_lane_env(tmp_path, program_root.parent),
    )
    route = status_action_route(action)
    assert result.returncode == 0, (
        f"segment {segment} {route}: not implemented"
    )
    issue_root = (
        program_root
        / "magazine"
        / "editions"
        / edition
        / "issues"
        / "issue_001"
    )
    if segment == "authoring":
        assert (issue_root / "plan.yaml").is_file()
    elif segment == "lifecycle_records":
        assert (issue_root / "approvals.jsonl").is_file()
    elif segment == "reads_writes":
        assert (issue_root / "receipts.jsonl").is_file()
    elif segment == "analytics_intake":
        if segment_step == "trend":
            assert (
                program_root
                / "magazine"
                / "editions"
                / edition
                / "engagement.md"
            ).is_file()
        elif segment_step == "intake":
            assert (program_root / "magazine" / "intake").is_dir()
        else:
            assert (issue_root / "metrics.jsonl").is_file()
    else:
        doctor_payload = json.loads(result.output)
        assert doctor_payload["overall"] in {"HEALTHY", "UNHEALTHY"}
        assert doctor_payload["checks"]
    assert transcript.is_file()


@pytest.mark.xfail(
    strict=True,
    reason="segment authoring: plan through replied not implemented (owner AUTH)",
)
def test_segment_authoring(
    tmp_path: Path,
) -> None:
    _assert_segment(
        tmp_path,
        segment="authoring",
    )


@pytest.mark.xfail(
    strict=True,
    reason="segment lifecycle_records: not implemented (owner LIFE)",
)
def test_segment_lifecycle_records(
    tmp_path: Path,
) -> None:
    _assert_segment(
        tmp_path,
        segment="lifecycle_records",
    )


@pytest.mark.xfail(
    strict=True,
    reason="segment reads_writes: pin through published not implemented (owner RW)",
)
def test_segment_reads_writes(
    tmp_path: Path,
) -> None:
    _assert_segment(
        tmp_path,
        segment="reads_writes",
    )


@pytest.mark.parametrize("segment_step", ["metrics", "trend", "intake"])
def test_segment_analytics_intake(
    tmp_path: Path,
    segment_step: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.commands import magazine_lifecycle

    def status_command(
        program: str,
        edition: str,
        issue: int | None = None,
        intake: bool = False,
        json_output: bool = False,
        **kwargs,
    ) -> None:
        del intake, kwargs
        if segment_step == "intake":
            argv = [
                "vertex", "magazine", "intake", "import",
                "--program", program, "--edition", edition,
            ]
        else:
            argv = [
                "vertex", "magazine", segment_step,
                "--program", program, "--edition", edition,
                "--issue", str(issue),
            ]
        payload = {
            "position": {"items": [], "page": []},
            "blockers": [],
            "next": {
                "actor": "agent",
                "kind": "command",
                "argv": argv,
                "inputs": {},
                "handoff": None,
                "why": f"Execute the {segment_step} AIN lane step.",
            },
            "ved_minutes": {},
        }
        assert json_output
        print(json.dumps(payload, sort_keys=True))

    monkeypatch.setattr(
        magazine_lifecycle,
        "status_command",
        status_command,
    )
    _assert_segment(
        tmp_path,
        segment="analytics_intake",
        segment_step=segment_step,
    )


@pytest.mark.xfail(
    strict=True,
    reason="segment status_doctor: not implemented (owner LIFE)",
)
def test_segment_status_doctor(
    tmp_path: Path,
) -> None:
    _assert_segment(
        tmp_path,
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
