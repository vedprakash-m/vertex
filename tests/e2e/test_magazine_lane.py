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
def test_status_json_driver_executes_first_action(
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
    assert status_action_route(action) == "plan"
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
    assert "attest" not in allowed
    assert "confirm" not in allowed

    result = CliRunner().invoke(cli.app, ["magazine", "--help"])
    assert result.exit_code == 0, result.output
    assert all(
        route in result.output
        for route in ("plan", "item", "status", "render", "withdraw")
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
