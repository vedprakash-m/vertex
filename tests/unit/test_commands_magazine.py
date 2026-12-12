from __future__ import annotations

from pathlib import Path
from dataclasses import replace
import shutil
import json
from types import SimpleNamespace
from datetime import datetime, timezone

from typer.testing import CliRunner
import pytest
import yaml
import hashlib

from src.commands import magazine
from src.commands.magazine import app
from src.commands.doctor import run_doctor
from src.core.magazine.archive import ArchiveWithdrawal
from src.core.operator_identity import OperatorIdentity
from src.core.magazine.store import load_item
from src.core.magazine.digest import render_digest
from src.core.magazine.models import (
    RenderArtifacts,
    RenderManifest,
    RenderMode,
)


runner = CliRunner()
FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "magazine" / "acme"


def _program_root(tmp_path: Path, monkeypatch) -> Path:
    programs_root = tmp_path / "programs"
    program_root = programs_root / "acme"
    shutil.copytree(FIXTURE_ROOT, program_root)
    monkeypatch.setattr(magazine, "PROGRAMS_ROOT", programs_root)
    return program_root


def test_magazine_help_lists_all_workflow_commands() -> None:
    result = runner.invoke(app, ["--help"])

    assert result.exit_code == 0
    for command in (
        "item",
        "packets",
        "attest",
        "approve",
        "send",
        "lint",
        "status",
        "render",
        "record",
        "confirm",
        "withdraw",
        "feedback",
    ):
        assert command in result.stdout


def test_doctor_magazine_resolves_program_without_status_edition(
    tmp_path: Path
) -> None:
    programs_root = tmp_path / "programs"
    shutil.copytree(FIXTURE_ROOT, programs_root / "acme")

    report = run_doctor(
        edition_name="acme_wins",
        magazine=True,
        programs_root=programs_root,
        reports_root=tmp_path / "reports",
        editions_root=tmp_path / "editions",
        archive_root=tmp_path / "archive",
        now=datetime.now(timezone.utc),
    )

    assert report.edition == "acme"
    assert {check.label for check in report.checks} >= {
        "Magazine References",
        "Magazine Edition IDs",
    }


def test_magazine_item_help_lists_new_and_edit() -> None:
    result = runner.invoke(app, ["item", "--help"])

    assert result.exit_code == 0
    assert "new" in result.stdout
    assert "edit" in result.stdout


def test_magazine_feedback_help_lists_record_and_list() -> None:
    result = runner.invoke(app, ["feedback", "--help"])

    assert result.exit_code == 0
    assert "record" in result.stdout
    assert "list" in result.stdout


@pytest.mark.parametrize("stage", ["save", "release"])
def test_approve_routes_stage_to_core_flow(
    tmp_path: Path,
    monkeypatch,
    stage: str,
) -> None:
    monkeypatch.setattr(magazine, "_require_interactive", lambda action: None)
    monkeypatch.setattr(
        magazine, "_resolve_program_root", lambda program: tmp_path / program
    )
    captured = {}

    def flow(program_root: Path, **kwargs):
        captured["program_root"] = program_root
        captured.update(kwargs)
        return {"stage": stage}

    monkeypatch.setattr(
        magazine, "_approve_save" if stage == "save" else "_approve_release", flow
    )
    result = runner.invoke(
        app,
        [
            "approve",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--issue",
            "1",
            "--stage",
            stage,
        ],
    )

    assert result.exit_code == 0, result.output
    assert captured["program_root"] == tmp_path / "acme"
    assert captured["program_id"] == "acme"
    assert captured["edition_id"] == "acme_wins"
    assert captured["issue"] == 1
    assert captured["is_tty"] is magazine._process_is_tty
    assert captured["prompt"] is magazine.typer.prompt


def test_send_routes_to_core_flow(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(magazine, "_require_interactive", lambda action: None)
    monkeypatch.setattr(
        magazine, "_resolve_program_root", lambda program: tmp_path / program
    )
    captured = {}

    def flow(program_root: Path, **kwargs):
        captured["program_root"] = program_root
        captured.update(kwargs)
        return {"outcome": "sent"}

    monkeypatch.setattr(magazine, "_send_flow", flow)
    result = runner.invoke(
        app,
        [
            "send",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--issue",
            "1",
        ],
    )

    assert result.exit_code == 0, result.output
    assert captured["program_root"] == tmp_path / "acme"
    assert captured["issue"] == 1
    assert captured["is_tty"] is magazine._process_is_tty
    assert captured["prompt"] is magazine.typer.prompt


@pytest.mark.parametrize(
    ("wrapper", "core_name"),
    [
        (magazine._approve_save, "approve_save"),
        (magazine._approve_release, "approve_release"),
        (magazine._send_flow, "send_flow"),
    ],
)
def test_human_flow_wrapper_fails_closed_without_core_result(
    tmp_path: Path,
    monkeypatch,
    wrapper,
    core_name: str,
) -> None:
    from src.core.magazine import approval

    monkeypatch.setattr(approval, core_name, lambda *args, **kwargs: None)
    with pytest.raises(RuntimeError, match="unavailable until ND is merged"):
        wrapper(
            tmp_path,
            program_id="acme",
            edition_id="acme_wins",
            issue=1,
            is_tty=lambda: True,
            prompt=lambda message: "yes",
        )


@pytest.mark.parametrize(
    ("wrapper", "core_name"),
    [
        (magazine._approve_save, "approve_save"),
        (magazine._approve_release, "approve_release"),
        (magazine._send_flow, "send_flow"),
    ],
)
def test_human_flow_wrapper_returns_core_result(
    tmp_path: Path,
    monkeypatch,
    wrapper,
    core_name: str,
) -> None:
    from src.core.magazine import approval

    expected = {"result": core_name}
    monkeypatch.setattr(
        approval, core_name, lambda *args, **kwargs: expected
    )

    assert wrapper(
        tmp_path,
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        is_tty=lambda: True,
        prompt=lambda message: "yes",
    ) is expected


def test_core_adapter_helpers_preserve_exact_contracts(
    tmp_path: Path, monkeypatch
) -> None:
    from src.core.magazine import lint, paths, receipts, status

    lint_report = object()
    issue_status = object()
    next_action = object()
    receipt = object()
    monkeypatch.setattr(lint, "run_lint", lambda **kwargs: lint_report)
    monkeypatch.setattr(
        status, "issue_status", lambda **kwargs: issue_status
    )
    monkeypatch.setattr(
        status, "next_action", lambda value: next_action
    )
    monkeypatch.setattr(
        paths, "resolve_program_root", lambda root, value: root / value
    )
    monkeypatch.setattr(
        receipts, "record_check", lambda *args, **kwargs: receipt
    )

    assert magazine._run_lint(
        program_root=tmp_path,
        edition_id="acme_wins",
        issue=1,
        editorial_rules=object(),
        registry_names=(),
    ) is lint_report
    assert magazine._issue_status(
        program_root=tmp_path,
        edition_id="acme_wins",
        issue=1,
    ) == (issue_status, next_action)
    monkeypatch.setattr(magazine, "PROGRAMS_ROOT", tmp_path)
    assert magazine._resolve_program_root("acme") == tmp_path / "acme"
    assert magazine._record_check(
        tmp_path / "receipts.jsonl",
        {},
        expected_page=object(),
        expected_projection=object(),
        render_digest="a" * 64,
        recorded=object(),
    ) is receipt


def test_registry_names_and_ado_binding_are_explicit(tmp_path: Path) -> None:
    issue = SimpleNamespace(
        registry_slice={
            "one": SimpleNamespace(display_name="Person B"),
            "two": SimpleNamespace(display_name="Person A"),
            "duplicate": SimpleNamespace(display_name="Person B"),
            "empty": SimpleNamespace(display_name=""),
        }
    )

    assert magazine._registry_names(issue) == ("Person A", "Person B")
    assert magazine._program_ado_binding(tmp_path) is None
    (tmp_path / "program.yaml").write_text("ado: invalid\n", encoding="utf-8")
    assert magazine._program_ado_binding(tmp_path) is None
    (tmp_path / "program.yaml").write_text(
        "ado:\n  organization: org\n  project: project\n",
        encoding="utf-8",
    )
    assert magazine._program_ado_binding(tmp_path) == ("org", "project")


def test_render_preview_writes_only_styled_preview(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(
        magazine, "_resolved_issue", lambda *args: (None, None, object())
    )
    artifacts = SimpleNamespace(preview_html="<html>preview</html>")
    modes = []

    def gate_results(*args, mode):
        modes.append(mode)
        return (), artifacts

    monkeypatch.setattr(magazine, "_gate_results", gate_results)
    writes = []
    monkeypatch.setattr(
        magazine,
        "_write_bytes",
        lambda path, payload: writes.append((path, payload)),
    )
    monkeypatch.setattr(magazine, "acquire_lease", lambda *args, **kwargs: "lease")
    monkeypatch.setattr(magazine, "release_lease", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        magazine,
        "_persist_render",
        lambda *args, **kwargs: pytest.fail("preview persisted render revision"),
    )
    monkeypatch.setattr(
        magazine,
        "_write_read_script",
        lambda *args, **kwargs: pytest.fail("preview issued read script"),
    )
    monkeypatch.setattr(magazine, "PROGRAMS_ROOT", tmp_path)

    result = runner.invoke(
        app,
        [
            "render",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--issue",
            "1",
            "--preview",
        ],
    )

    assert result.exit_code == 0, result.output
    assert modes == ["preview"]
    assert writes == [
        (
            tmp_path
            / "acme"
            / "magazine"
            / "editions"
            / "acme_wins"
            / "issues"
            / "issue_001"
            / "render"
            / "preview.html",
            b"<html>preview</html>",
        )
    ]


def test_render_rejects_check_and_preview_together() -> None:
    result = runner.invoke(
        app,
        [
            "render",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--issue",
            "1",
            "--check",
            "--preview",
        ],
    )

    assert result.exit_code != 0
    assert "mutually exclusive" in result.output


def test_render_preview_delays_qg4_until_html_exists(monkeypatch) -> None:
    from src.core.magazine import gates

    resolved = SimpleNamespace(registry_slice={})
    monkeypatch.setattr(
        magazine, "_packet_state", lambda *args: ((), ())
    )
    monkeypatch.setattr(
        magazine, "load_program_editorial_rules", lambda *args, **kwargs: object()
    )
    artifacts = SimpleNamespace(preview_html="<html>preview</html>")
    monkeypatch.setattr(
        magazine, "render_issue", lambda *args, **kwargs: artifacts
    )
    calls = []

    def evaluate(context, mode):
        calls.append(context.rendered_text)
        results = (
            SimpleNamespace(gate_id="MG-2", passed=True, diagnostics=("pending",)),
        )
        if context.rendered_text is None:
            results += (
                SimpleNamespace(
                    gate_id="QG-4",
                    passed=False,
                    diagnostics=("rendered text required",),
                ),
            )
        else:
            results += (
                SimpleNamespace(gate_id="QG-4", passed=True, diagnostics=()),
            )
        return results

    monkeypatch.setattr(gates, "evaluate_for_mode", evaluate, raising=False)
    final_results, rendered = magazine._gate_results(
        "acme", "acme_wins", resolved, mode="preview"
    )

    assert calls == [None, "<html>preview</html>"]
    assert rendered is artifacts
    assert [result.gate_id for result in final_results] == ["MG-2", "QG-4"]


def test_record_check_routes_release_projection_to_receipts(
    tmp_path: Path, monkeypatch
) -> None:
    _program_root(tmp_path, monkeypatch)
    readback = tmp_path / "check.json"
    readback.write_text("{}", encoding="utf-8")
    release = SimpleNamespace(archive_digest="a" * 64)
    monkeypatch.setattr(magazine, "_latest_release", lambda *args: release)
    monkeypatch.setattr(
        magazine,
        "_release_manifest",
        lambda release: {
            "binding": {
                "page_pin": {
                    "identity": {
                        "site": "https://acme.invalid/teams/example",
                        "list_id": "00000000-0000-0000-0000-000000000001",
                        "item_id": "42",
                        "file_name": "Issue-1.aspx",
                    }
                }
            }
        },
    )
    artifacts = SimpleNamespace(manifest=SimpleNamespace(render_digest="b" * 64))
    monkeypatch.setattr(magazine, "replay_release", lambda release: artifacts)
    expected_projection = object()
    monkeypatch.setattr(
        magazine, "project_expected", lambda *args: expected_projection
    )
    recorded = object()
    monkeypatch.setattr(
        magazine, "_operator_assertion", lambda *args: recorded
    )
    monkeypatch.setattr(magazine, "acquire_lease", lambda *args, **kwargs: "lease")
    monkeypatch.setattr(magazine, "release_lease", lambda *args, **kwargs: None)
    captured = {}

    def record_check(path, observation, **kwargs):
        captured["path"] = path
        captured["observation"] = observation
        captured.update(kwargs)
        return SimpleNamespace(mode="check", result="match")

    monkeypatch.setattr(magazine, "_record_check", record_check)
    result = runner.invoke(
        app,
        [
            "record",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--issue",
            "1",
            "--check",
            "--readback",
            str(readback),
        ],
    )

    assert result.exit_code == 0, result.output
    assert captured["observation"] == {}
    assert captured["expected_projection"] is expected_projection
    assert captured["render_digest"] == "b" * 64
    assert captured["recorded"] is recorded


def test_lint_routes_offline_state_to_core(
    tmp_path: Path, monkeypatch
) -> None:
    resolved = SimpleNamespace(
        registry_slice={
            "person:person_b": SimpleNamespace(display_name="Person B"),
            "person:person_a": SimpleNamespace(display_name="Person A"),
        }
    )
    monkeypatch.setattr(magazine, "_resolve_program_root", lambda program: tmp_path)
    monkeypatch.setattr(
        magazine, "_resolved_issue", lambda *args: (None, None, resolved)
    )
    monkeypatch.setattr(
        magazine, "load_program_editorial_rules", lambda *args, **kwargs: "rules"
    )
    monkeypatch.setattr(magazine, "acquire_lease", lambda *args, **kwargs: "lease")
    monkeypatch.setattr(magazine, "release_lease", lambda *args, **kwargs: None)
    captured = {}
    report = SimpleNamespace(
        gate_results=(SimpleNamespace(gate_id="MG-2", passed=True, diagnostics=("pending",)),),
        proposals=(),
        proposals_path=tmp_path / "proposals.yaml",
    )

    def run_lint(**kwargs):
        captured.update(kwargs)
        return report

    monkeypatch.setattr(magazine, "_run_lint", run_lint)
    result = runner.invoke(
        app,
        [
            "lint",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--issue",
            "1",
        ],
    )

    assert result.exit_code == 0, result.output
    assert captured["program_root"] == tmp_path
    assert captured["registry_names"] == ("Person A", "Person B")
    assert captured["editorial_rules"] == "rules"


def test_lint_reports_proposals_and_failing_gates(
    tmp_path: Path, monkeypatch
) -> None:
    resolved = SimpleNamespace(registry_slice={})
    monkeypatch.setattr(magazine, "_resolve_program_root", lambda program: tmp_path)
    monkeypatch.setattr(
        magazine, "_resolved_issue", lambda *args: (None, None, resolved)
    )
    monkeypatch.setattr(
        magazine, "load_program_editorial_rules", lambda *args, **kwargs: "rules"
    )
    monkeypatch.setattr(magazine, "acquire_lease", lambda *args, **kwargs: "lease")
    monkeypatch.setattr(magazine, "release_lease", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        magazine,
        "_run_lint",
        lambda **kwargs: SimpleNamespace(
            gate_results=(
                SimpleNamespace(
                    gate_id="MG-1",
                    passed=False,
                    diagnostics=("Use a source.",),
                ),
            ),
            proposals=(
                SimpleNamespace(
                    path="items.itm.featured.summary",
                    reason="Add evidence.",
                    original="Claim",
                    replacement="Sourced claim",
                ),
            ),
            proposals_path=tmp_path / "proposals.yaml",
        ),
    )

    result = runner.invoke(
        app,
        [
            "lint",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--issue",
            "1",
        ],
    )

    assert result.exit_code == 1
    assert "items.itm.featured.summary: Add evidence." in result.output
    assert "MG-1: Use a source." in result.output


def test_status_routes_derived_action_without_writes(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(magazine, "_resolve_program_root", lambda program: tmp_path)
    status = SimpleNamespace(
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        trail=(
            SimpleNamespace(
                item_id="itm-local",
                step="packet",
                state="missing",
                detail="No packet.",
            ),
        ),
    )
    action = SimpleNamespace(command="vertex magazine packets", reason="Packets are missing.")
    monkeypatch.setattr(
        magazine, "_issue_status", lambda **kwargs: (status, action)
    )

    result = runner.invoke(
        app,
        [
            "status",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--issue",
            "1",
        ],
    )

    assert result.exit_code == 0, result.output
    assert "packet [itm-local]: missing - No packet." in result.output
    assert "Next: vertex magazine packets - Packets are missing." in result.output


def test_feedback_record_and_list_are_idempotent(
    tmp_path: Path, monkeypatch
) -> None:
    program_root = _program_root(tmp_path, monkeypatch)
    args = [
        "feedback",
        "record",
        "--program",
        "acme",
        "--edition",
        "acme_wins",
        "--date",
        "2026-11-17",
        "--from",
        "Reviewer",
        "--request",
        "Keep the story order.",
        "--disposition",
        "Configuration change",
        "--note",
        "Apply from the next issue.",
    ]

    first = runner.invoke(app, args)
    duplicate = runner.invoke(app, args)
    listed = runner.invoke(
        app,
        [
            "feedback",
            "list",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
        ],
    )

    assert first.exit_code == 0 and "recorded" in first.output
    assert duplicate.exit_code == 0 and "duplicate" in duplicate.output
    assert listed.exit_code == 0
    assert "Keep the story order." in listed.output
    assert (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "feedback.md"
    ).is_file()


def test_feedback_declined_requires_reason(tmp_path: Path, monkeypatch) -> None:
    _program_root(tmp_path, monkeypatch)
    result = runner.invoke(
        app,
        [
            "feedback",
            "record",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--date",
            "2026-11-17",
            "--from",
            "Reviewer",
            "--request",
            "Add a restricted section.",
            "--disposition",
            "Declined",
            "--note",
            " ",
        ],
    )

    assert result.exit_code != 0
    assert "requires a note" in result.output


def test_feedback_rejects_bad_date_and_disposition(tmp_path: Path, monkeypatch) -> None:
    _program_root(tmp_path, monkeypatch)
    common = [
        "feedback",
        "record",
        "--program",
        "acme",
        "--edition",
        "acme_wins",
        "--from",
        "Reviewer",
        "--request",
        "Request",
        "--note",
        "Note",
    ]
    bad_date = runner.invoke(
        app,
        [*common, "--date", "2026-11-17T12:00:00", "--disposition", "Declined"],
    )
    bad_disposition = runner.invoke(
        app,
        [*common, "--date", "2026-11-17", "--disposition", "Unknown"],
    )

    assert "YYYY-MM-DD" in bad_date.output
    assert "must be one of" in bad_disposition.output


def test_magazine_help_has_no_approval_bypass_flags() -> None:
    for command in (
        "attest",
        "approve",
        "send",
        "confirm",
        "withdraw",
        "render",
        "record",
    ):
        result = runner.invoke(app, [command, "--help"])
        assert result.exit_code == 0
        assert "--yes" not in result.stdout
        assert "--force" not in result.stdout
        assert "--no-prompt" not in result.stdout


def test_interactive_helper_fails_closed(monkeypatch) -> None:
    monkeypatch.setattr(magazine.sys, "stdin", SimpleNamespace(isatty=lambda: False))
    with pytest.raises(Exception, match="interactive terminal"):
        magazine._require_interactive("attest")


def test_magazine_edition_resolves_one_program(tmp_path: Path) -> None:
    programs_root = tmp_path / "programs"
    _program = programs_root / "acme"
    shutil.copytree(FIXTURE_ROOT, _program)

    assert (
        magazine._resolve_magazine_program(
            "acme_wins", programs_root=programs_root
        )
        == "acme"
    )
    duplicate = programs_root / "program_b" / "magazine" / "editions" / "acme_wins"
    duplicate.mkdir(parents=True)
    shutil.copyfile(
        _program / "magazine" / "editions" / "acme_wins" / "edition.yaml",
        duplicate / "edition.yaml",
    )
    with pytest.raises(ValueError, match="ambiguous"):
        magazine._resolve_magazine_program(
            "acme_wins", programs_root=programs_root
        )


def test_ado_revision_verification_is_exact_and_bounded(
    tmp_path: Path, monkeypatch
) -> None:
    program_root = _program_root(tmp_path, monkeypatch)
    from src.core.magazine.store import load_item

    calls: list[dict] = []

    class FakeClient:
        def __init__(self, **kwargs):
            calls.append({"init": kwargs})

        def list_work_item_revisions(self, work_item_id, **kwargs):
            calls.append({"id": work_item_id, **kwargs})
            return [{"id": 1, "rev": 1}]

    item = load_item(program_root, "itm-local")
    packet = SimpleNamespace(resolved_item=SimpleNamespace(item=item))
    monkeypatch.setattr(magazine, "ADOClient", FakeClient)

    magazine._verify_ado_revisions((packet,))

    assert calls[-1] == {
        "id": 1,
        "start_after_revision": 0,
        "page_size": 1,
        "max_pages": 1,
    }

    class WrongClient(FakeClient):
        def list_work_item_revisions(self, work_item_id, **kwargs):
            return [{"id": work_item_id, "rev": 2}]

    monkeypatch.setattr(magazine, "ADOClient", WrongClient)
    with pytest.raises(ValueError, match="resolve exactly"):
        magazine._verify_ado_revisions((packet,))


def test_release_helpers_and_ado_refs_fail_closed(
    tmp_path: Path, monkeypatch
) -> None:
    release = SimpleNamespace(path=tmp_path / "release", arev=1)
    release.path.mkdir()
    (release.path / "manifest.json").write_text("{", encoding="utf-8")
    with pytest.raises(Exception):
        magazine._release_manifest(release)

    program_root = _program_root(tmp_path, monkeypatch)
    item = load_item(program_root, "itm-local")
    source = item.facts[0].sources[0]
    broken_source = replace(source, revision=None)
    broken_fact = replace(item.facts[0], sources=(broken_source,))
    broken_item = replace(item, facts=(broken_fact,))
    broken_packet = SimpleNamespace(
        resolved_item=SimpleNamespace(item=broken_item)
    )
    with pytest.raises(ValueError, match="missing a revision"):
        magazine._verify_ado_revisions((broken_packet,))


def test_readback_and_render_helpers_fail_closed(tmp_path: Path) -> None:
    bad_json = tmp_path / "bad.json"
    bad_json.write_text("[", encoding="utf-8")
    with pytest.raises(Exception, match="valid JSON"):
        magazine._read_observation(bad_json)
    bad_shape = tmp_path / "shape.json"
    bad_shape.write_text("[]", encoding="utf-8")
    with pytest.raises(Exception, match="JSON object"):
        magazine._read_observation(bad_shape)
    with pytest.raises(ValueError, match="No render"):
        magazine._load_latest_render(tmp_path)


def test_item_new_writes_valid_item_under_lease(tmp_path: Path, monkeypatch) -> None:
    program_root = _program_root(tmp_path, monkeypatch)
    input_file = tmp_path / "new-item.yaml"
    payload = yaml.safe_load(
        (program_root / "magazine" / "items" / "itm-update.yaml").read_text(
            encoding="utf-8"
        )
    )
    payload["id"] = "itm-new"
    input_file.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "item",
            "new",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--file",
            str(input_file),
        ],
    )

    assert result.exit_code == 0, result.output
    target = program_root / "magazine" / "items" / "itm-new.yaml"
    assert target.is_file()
    assert yaml.safe_load(target.read_text(encoding="utf-8"))["id"] == "itm-new"


def test_item_edit_increments_existing_revision(tmp_path: Path, monkeypatch) -> None:
    program_root = _program_root(tmp_path, monkeypatch)
    target = program_root / "magazine" / "items" / "itm-featured.yaml"
    original = yaml.safe_load(target.read_text(encoding="utf-8"))
    original["title"] = "A revised first pass"
    input_file = tmp_path / "edited-item.yaml"
    input_file.write_text(yaml.safe_dump(original, sort_keys=False), encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "item",
            "edit",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--item",
            "itm-featured",
            "--file",
            str(input_file),
        ],
    )

    assert result.exit_code == 0, result.output
    saved = yaml.safe_load(target.read_text(encoding="utf-8"))
    assert saved["title"] == "A revised first pass"
    assert saved["revision"] == 2


def test_item_new_rejects_program_mismatch_before_write(tmp_path: Path, monkeypatch) -> None:
    program_root = _program_root(tmp_path, monkeypatch)
    input_file = tmp_path / "mismatch.yaml"
    payload = yaml.safe_load(
        (program_root / "magazine" / "items" / "itm-update.yaml").read_text(
            encoding="utf-8"
        )
    )
    payload.update(id="itm-mismatch", program_id="program_b")
    input_file.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "item",
            "new",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--file",
            str(input_file),
        ],
    )

    assert result.exit_code != 0
    assert not (program_root / "magazine" / "items" / "itm-mismatch.yaml").exists()


def test_item_new_and_edit_validate_existing_state(tmp_path: Path, monkeypatch) -> None:
    program_root = _program_root(tmp_path, monkeypatch)
    existing = program_root / "magazine" / "items" / "itm-featured.yaml"
    args = [
        "--program",
        "acme",
        "--edition",
        "acme_wins",
        "--file",
        str(existing),
    ]
    duplicate = runner.invoke(app, ["item", "new", *args])
    missing = runner.invoke(
        app,
        [
            "item",
            "edit",
            *args,
            "--item",
            "itm-missing",
        ],
    )

    assert duplicate.exit_code != 0
    assert missing.exit_code != 0


def test_withdraw_requires_tty_and_typed_issue(
    tmp_path: Path, monkeypatch
) -> None:
    _program_root(tmp_path, monkeypatch)
    monkeypatch.setattr(magazine, "_require_interactive", lambda action: None)
    prompted: list[str] = []

    def issue_prompt(message: str) -> str:
        prompted.append(message)
        return "1"

    monkeypatch.setattr(magazine.typer, "prompt", issue_prompt)
    monkeypatch.setattr(
        magazine,
        "capture_operator_identity",
        lambda *args, **kwargs: OperatorIdentity(
            "magazine", "operator", "host", "session"
        ),
    )
    captured = {}

    def withdraw(request, **kwargs):
        captured["request"] = request
        captured["kwargs"] = kwargs
        return ArchiveWithdrawal(1, tmp_path / "tombstone.json", "a" * 64)

    monkeypatch.setattr(magazine, "withdraw_release", withdraw)

    result = runner.invoke(
        app,
        [
            "withdraw",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--issue",
            "1",
            "--arev",
            "1",
            "--reason",
            "Privacy correction",
        ],
    )

    assert result.exit_code == 0, result.output
    assert prompted
    assert captured["request"].issue == 1
    assert captured["request"].arev == 1
    assert captured["request"].reason == "Privacy correction"
    assert captured["request"].recorded.principal == "operator"


def test_withdraw_rejects_wrong_typed_issue_before_effect(
    tmp_path: Path, monkeypatch
) -> None:
    _program_root(tmp_path, monkeypatch)
    monkeypatch.setattr(magazine, "_require_interactive", lambda action: None)
    monkeypatch.setattr(magazine.typer, "prompt", lambda message: "2")
    called = False

    def withdraw(*args, **kwargs):
        nonlocal called
        called = True

    monkeypatch.setattr(magazine, "withdraw_release", withdraw)
    result = runner.invoke(
        app,
        [
            "withdraw",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--issue",
            "1",
            "--arev",
            "1",
            "--reason",
            "Privacy correction",
        ],
    )

    assert result.exit_code != 0
    assert called is False


@pytest.mark.parametrize(
    "extra",
    [
        [],
        ["--pin", "--draft"],
        ["--draft", "--check"],
        ["--publish", "--metrics"],
    ],
)
def test_record_requires_exactly_one_mode(extra: list[str]) -> None:
    result = runner.invoke(
        app,
        ["record", "--program", "acme", "--edition", "acme_wins", *extra],
    )

    assert result.exit_code != 0
    assert "exactly one record mode" in result.output


def test_record_requires_issue_and_readback(tmp_path: Path, monkeypatch) -> None:
    _program_root(tmp_path, monkeypatch)
    missing_issue = runner.invoke(
        app,
        [
            "record",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--pin",
        ],
    )
    readback = tmp_path / "readback.json"
    readback.write_text("{}", encoding="utf-8")
    missing_readback = runner.invoke(
        app,
        [
            "record",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--issue",
            "1",
            "--pin",
        ],
    )

    assert missing_issue.exit_code != 0
    assert missing_readback.exit_code != 0
    assert "readback" in missing_readback.output.lower()


def test_attest_validation_failures_are_explicit(tmp_path: Path, monkeypatch) -> None:
    _program_root(tmp_path, monkeypatch)
    base = [
        "attest",
        "--program",
        "acme",
        "--edition",
        "acme_wins",
        "--packet",
        "pkt-missing",
        "--note",
        "Owner replied.",
    ]
    bad_verdict = runner.invoke(app, [*base, "--verdict", "maybe"])
    blank_note = runner.invoke(
        app,
        [
            "attest",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--packet",
            "pkt-missing",
            "--verdict",
            "yes",
            "--note",
            " ",
        ],
    )
    missing_packet = runner.invoke(app, [*base, "--verdict", "yes"])

    assert "yes, no, or edit" in bad_verdict.output
    assert "--note is required" in blank_note.output
    assert "missing or ambiguous" in missing_packet.output


def test_record_modes_reject_missing_prerequisites(tmp_path: Path, monkeypatch) -> None:
    _program_root(tmp_path, monkeypatch)
    monkeypatch.setattr(magazine, "_require_interactive", lambda action: None)
    monkeypatch.setattr(
        magazine,
        "capture_operator_identity",
        lambda *args, **kwargs: OperatorIdentity(
            "magazine", "operator", "host", "session"
        ),
    )
    readback = tmp_path / "readback.json"
    readback.write_text("{}", encoding="utf-8")
    common = [
        "record",
        "--program",
        "acme",
        "--edition",
        "acme_wins",
        "--issue",
        "1",
    ]
    pin = runner.invoke(app, [*common, "--pin", "--readback", str(readback)])
    draft = runner.invoke(app, [*common, "--draft", "--readback", str(readback)])
    publish = runner.invoke(
        app, [*common, "--publish", "--readback", str(readback)]
    )
    assert "requires --item-id" in pin.output
    assert "No matching pin" in draft.output
    assert "No confirmed release" in publish.output


def test_confirm_rejects_unlisted_audience_and_unapproved_prompts(
    tmp_path: Path, monkeypatch
) -> None:
    _program_root(tmp_path, monkeypatch)
    monkeypatch.setattr(magazine, "_require_interactive", lambda action: None)
    base = [
        "confirm",
        "--program",
        "acme",
        "--edition",
        "acme_wins",
        "--issue",
        "1",
    ]
    audience = runner.invoke(app, [*base, "--audience", "missing"])
    assert "must be one of" in audience.output

    monkeypatch.setattr(magazine.typer, "prompt", lambda message: "2")
    typed = runner.invoke(app, [*base, "--audience", "engineering"])
    assert "did not match" in typed.output

    responses = iter(["1", "no"])
    monkeypatch.setattr(magazine.typer, "prompt", lambda message: next(responses))
    access = runner.invoke(app, [*base, "--audience", "engineering"])
    assert "Page access was not approved" in access.output

    responses = iter(["1", "yes", "no"])
    monkeypatch.setattr(magazine.typer, "prompt", lambda message: next(responses))
    recipients = runner.invoke(app, [*base, "--audience", "engineering"])
    assert "Recipient list was not approved" in recipients.output


def _packet_records(program_root: Path) -> list[dict]:
    path = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
        / "packets.jsonl"
    )
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line
    ]


def test_packets_and_attest_produce_current_owner_approval(
    tmp_path: Path, monkeypatch
) -> None:
    program_root = _program_root(tmp_path, monkeypatch)
    monkeypatch.setattr(magazine, "_require_interactive", lambda action: None)
    monkeypatch.setattr(
        magazine,
        "capture_operator_identity",
        lambda *args, **kwargs: OperatorIdentity(
            "magazine", "operator", "host", "session"
        ),
    )
    monkeypatch.setattr(
        magazine.typer,
        "prompt",
        lambda message: message.rsplit(" ", 1)[-1],
    )
    result = runner.invoke(
        app,
        [
            "packets",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--issue",
            "1",
        ],
    )
    assert result.exit_code == 0, result.output
    packets = _packet_records(program_root)
    assert len(packets) == 4

    result = runner.invoke(
        app,
        [
            "attest",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--packet",
            packets[0]["packet_id"],
            "--verdict",
            "yes",
            "--note",
            "Owner replied in the review.",
        ],
    )
    assert result.exit_code == 0, result.output
    attestations = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
        / "attestations.jsonl"
    ).read_text(encoding="utf-8")
    assert packets[0]["packet_id"] in attestations


def test_render_check_passes_only_after_all_current_attestations(
    tmp_path: Path, monkeypatch
) -> None:
    program_root = _program_root(tmp_path, monkeypatch)
    monkeypatch.setattr(magazine, "_require_interactive", lambda action: None)
    monkeypatch.setattr(
        magazine,
        "capture_operator_identity",
        lambda *args, **kwargs: OperatorIdentity(
            "magazine", "operator", "host", "session"
        ),
    )
    monkeypatch.setattr(
        magazine.typer,
        "prompt",
        lambda message: message.rsplit(" ", 1)[-1],
    )

    base = ["--program", "acme", "--edition", "acme_wins"]
    assert runner.invoke(app, ["packets", *base, "--issue", "1"]).exit_code == 0
    blocked = runner.invoke(app, ["render", *base, "--issue", "1", "--check"])
    assert blocked.exit_code != 0
    assert "MG-2" in blocked.output

    for packet in _packet_records(program_root):
        result = runner.invoke(
            app,
            [
                "attest",
                *base,
                "--packet",
                packet["packet_id"],
                "--verdict",
                "yes",
                "--note",
                "Owner replied yes.",
            ],
        )
        assert result.exit_code == 0, result.output

    passed = runner.invoke(app, ["render", *base, "--issue", "1", "--check"])
    assert passed.exit_code == 0, passed.output
    assert "Gates passed" in passed.output
    assert not (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
        / "render"
    ).exists()


def test_about_only_item_packets_attests_and_renders_with_gates(
    tmp_path: Path, monkeypatch
) -> None:
    program_root = _program_root(tmp_path, monkeypatch)
    plan_path = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
        / "plan.yaml"
    )
    plan = yaml.safe_load(plan_path.read_text(encoding="utf-8"))
    plan["slots"]["adoption"] = []
    plan["about_latest"] = {"team-a": "itm-update"}
    plan_path.write_text(yaml.safe_dump(plan, sort_keys=False), encoding="utf-8")
    monkeypatch.setattr(magazine, "_require_interactive", lambda action: None)
    monkeypatch.setattr(
        magazine,
        "capture_operator_identity",
        lambda *args, **kwargs: OperatorIdentity(
            "magazine", "operator", "host", "session"
        ),
    )
    monkeypatch.setattr(
        magazine.typer,
        "prompt",
        lambda message: message.rsplit(" ", 1)[-1],
    )
    base = ["--program", "acme", "--edition", "acme_wins"]

    packets_result = runner.invoke(
        app, ["packets", *base, "--issue", "1"]
    )
    assert packets_result.exit_code == 0, packets_result.output
    packets = _packet_records(program_root)
    about_packet = next(
        packet
        for packet in packets
        if packet["resolved_item"]["placement"]["section_id"] == "about:team-a"
    )

    blocked = runner.invoke(
        app, ["render", *base, "--issue", "1", "--check"]
    )
    assert blocked.exit_code != 0
    assert "MG-2" in blocked.output

    for packet in packets:
        attested = runner.invoke(
            app,
            [
                "attest",
                *base,
                "--packet",
                packet["packet_id"],
                "--verdict",
                "yes",
                "--note",
                "Owner replied yes.",
            ],
        )
        assert attested.exit_code == 0, attested.output

    rendered = runner.invoke(
        app, ["render", *base, "--issue", "1"]
    )
    assert rendered.exit_code == 0, rendered.output
    assert about_packet["item_id"] == "itm-update"
    render_root = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
        / "render"
    )
    assert (render_root / "rev_1" / "gates.json").exists()


def test_attest_rejects_superseded_packet(tmp_path: Path, monkeypatch) -> None:
    _program_root(tmp_path, monkeypatch)
    monkeypatch.setattr(magazine, "_require_interactive", lambda action: None)
    base = ["--program", "acme", "--edition", "acme_wins"]
    assert runner.invoke(app, ["packets", *base, "--issue", "1"]).exit_code == 0
    old_packet = _packet_records(tmp_path / "programs" / "acme")[0]
    assert runner.invoke(app, ["packets", *base, "--issue", "1"]).exit_code == 0

    result = runner.invoke(
        app,
        [
            "attest",
            *base,
            "--packet",
            old_packet["packet_id"],
            "--verdict",
            "yes",
            "--note",
            "Owner replied.",
        ],
    )

    assert result.exit_code != 0
    assert "stale" in result.output.lower()


def test_render_writes_one_immutable_revision_and_reuses_exact_retry(
    tmp_path: Path, monkeypatch
) -> None:
    program_root = _program_root(tmp_path, monkeypatch)
    monkeypatch.setattr(magazine, "_require_interactive", lambda action: None)
    monkeypatch.setattr(
        magazine,
        "capture_operator_identity",
        lambda *args, **kwargs: OperatorIdentity(
            "magazine", "operator", "host", "session"
        ),
    )
    monkeypatch.setattr(
        magazine.typer,
        "prompt",
        lambda message: message.rsplit(" ", 1)[-1],
    )
    base = ["--program", "acme", "--edition", "acme_wins"]
    assert runner.invoke(app, ["packets", *base, "--issue", "1"]).exit_code == 0
    for packet in _packet_records(program_root):
        result = runner.invoke(
            app,
            [
                "attest",
                *base,
                "--packet",
                packet["packet_id"],
                "--verdict",
                "yes",
                "--note",
                "Owner approved.",
            ],
        )
        assert result.exit_code == 0, result.output

    first = runner.invoke(app, ["render", *base, "--issue", "1"])
    second = runner.invoke(app, ["render", *base, "--issue", "1"])

    assert first.exit_code == 0, first.output
    assert second.exit_code == 0, second.output
    render_root = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
        / "render"
    )
    assert [path.name for path in render_root.iterdir()] == ["rev_1"]
    revision = render_root / "rev_1"
    assert {
        "canvas.json",
        "expected.json",
        "gates.json",
        "manifest.json",
        "payload.json",
        "preview.html",
    } <= {path.name for path in revision.iterdir()}
    assert (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "read.js"
    ).is_file()
    manifest = json.loads((revision / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["rev"] == 1
    assert len(manifest["render_digest"]) == 64


def test_render_loader_rejects_tampered_bytes(tmp_path: Path, monkeypatch) -> None:
    program_root = _program_root(tmp_path, monkeypatch)
    monkeypatch.setattr(magazine, "_require_interactive", lambda action: None)
    monkeypatch.setattr(
        magazine,
        "capture_operator_identity",
        lambda *args, **kwargs: OperatorIdentity(
            "magazine", "operator", "host", "session"
        ),
    )
    monkeypatch.setattr(
        magazine.typer,
        "prompt",
        lambda message: message.rsplit(" ", 1)[-1],
    )
    base = ["--program", "acme", "--edition", "acme_wins"]
    assert runner.invoke(app, ["packets", *base, "--issue", "1"]).exit_code == 0
    for packet in _packet_records(program_root):
        assert runner.invoke(
            app,
            [
                "attest",
                *base,
                "--packet",
                packet["packet_id"],
                "--verdict",
                "yes",
                "--note",
                "Owner approved.",
            ],
        ).exit_code == 0
    assert runner.invoke(app, ["render", *base, "--issue", "1"]).exit_code == 0
    issue_root = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
    )
    (issue_root / "render" / "rev_1" / "payload.json").write_text(
        "{}", encoding="utf-8"
    )

    with pytest.raises(ValueError, match="hash"):
        magazine._load_latest_render(issue_root)


@pytest.mark.parametrize("case", ["shape", "set", "missing", "digest"])
def test_render_loader_rejects_invalid_manifests(
    tmp_path: Path, case: str
) -> None:
    revision = tmp_path / "render" / "rev_1"
    revision.mkdir(parents=True)
    files = {
        "canvas.json": b"[]",
        "expected.json": b"[]",
        "payload.json": b"{}",
        "preview.html": b"<p>x</p>",
    }
    hashes = [
        [name, hashlib.sha256(payload).hexdigest()]
        for name, payload in files.items()
    ]
    for name, payload in files.items():
        (revision / name).write_bytes(payload)
    manifest = {
        "schema_version": "1.0",
        "edition_id": "acme_wins",
        "issue": 1,
        "rev": 1,
        "input_digest": "a" * 64,
        "renderer_version": "1.0.0",
        "file_hashes": hashes,
    }
    if case == "shape":
        manifest["file_hashes"] = "invalid"
    elif case == "set":
        manifest["file_hashes"] = [hashes[0]]
    elif case == "missing":
        (revision / "canvas.json").unlink()
    manifest["render_digest"] = render_digest(manifest)
    if case == "digest":
        manifest["render_digest"] = "0" * 64
    (revision / "manifest.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )

    with pytest.raises(ValueError):
        magazine._load_latest_render(tmp_path)


def test_prior_owner_ids_read_only_earlier_issue_inputs(
    tmp_path: Path, monkeypatch
) -> None:
    releases = {}
    for issue, owner in ((1, "person:person_a"), (2, "person:person_b")):
        path = tmp_path / f"arev-{issue}"
        items = path / "inputs" / "items"
        items.mkdir(parents=True)
        (items / "item.yaml").write_text(
            f"owner: {owner}\n", encoding="utf-8"
        )
        releases[issue] = SimpleNamespace(path=path)
    monkeypatch.setattr(
        magazine,
        "_latest_release",
        lambda program, edition, issue: releases.get(issue),
    )

    assert magazine._prior_owner_ids("acme", "acme_wins", 3) == {
        "person:person_a",
        "person:person_b",
    }


def test_record_pin_and_draft_bind_exact_page_and_render(
    tmp_path: Path, monkeypatch
) -> None:
    program_root = _program_root(tmp_path, monkeypatch)
    monkeypatch.setattr(magazine, "_require_interactive", lambda action: None)
    monkeypatch.setattr(
        magazine,
        "capture_operator_identity",
        lambda *args, **kwargs: OperatorIdentity(
            "magazine", "operator", "host", "session"
        ),
    )
    def prompt(message: str) -> str:
        return message.rsplit(" ", 1)[-1]

    monkeypatch.setattr(magazine.typer, "prompt", prompt)
    base = ["--program", "acme", "--edition", "acme_wins"]
    assert runner.invoke(app, ["packets", *base, "--issue", "1"]).exit_code == 0
    for packet in _packet_records(program_root):
        assert runner.invoke(
            app,
            [
                "attest",
                *base,
                "--packet",
                packet["packet_id"],
                "--verdict",
                "yes",
                "--note",
                "Owner approved.",
            ],
        ).exit_code == 0
    assert runner.invoke(app, ["render", *base, "--issue", "1"]).exit_code == 0

    revision = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
        / "render"
        / "rev_1"
    )
    manifest = json.loads((revision / "manifest.json").read_text(encoding="utf-8"))
    payload = json.loads((revision / "payload.json").read_text(encoding="utf-8"))
    page = {
        "site": "https://acme.invalid/teams/example",
        "list_id": "00000000-0000-0000-0000-000000000001",
        "item_id": "42",
        "file_name": "Issue-1.aspx",
    }

    def write_readback(name: str, version: str, publication: dict) -> Path:
        path = tmp_path / name
        path.write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "observation_id": name,
                    "observed_at": "2026-11-17T18:00:00Z",
                    "page": page,
                    "page_version": version,
                    "has_newer_draft": False,
                    "publication": publication,
                    "checkout": None,
                    "payload": payload,
                    "analytics": {},
                }
            ),
            encoding="utf-8",
        )
        return path

    pin = write_readback(
        "pin.json",
        "1.0",
        {
            "published_version": None,
            "latest_published_version": None,
            "published_at": None,
            "approved": None,
        },
    )
    pinned = runner.invoke(
        app,
        [
            "record",
            *base,
            "--issue",
            "1",
            "--pin",
            "--item-id",
            "42",
            "--file-name",
            "Issue-1.aspx",
            "--readback",
            str(pin),
        ],
    )
    assert pinned.exit_code == 0, pinned.output
    saved = runner.invoke(app, ["render", *base, "--issue", "1"])
    assert saved.exit_code == 0, saved.output
    issue_root = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
    )
    assert not (issue_root / "render" / "bundle" / "save.js").exists()
    assert not (issue_root / "approvals.jsonl").exists()

    draft = write_readback(
        "draft.json",
        "2.0",
        {
            "render_digest": manifest["render_digest"],
            "published_version": None,
            "latest_published_version": None,
            "published_at": None,
            "approved": None,
        },
    )
    verified = runner.invoke(
        app,
        [
            "record",
            *base,
            "--issue",
            "1",
            "--draft",
            "--readback",
            str(draft),
        ],
    )
    assert verified.exit_code == 0, verified.output
    receipts = [
        json.loads(line)
        for line in (
            program_root
            / "magazine"
            / "editions"
            / "acme_wins"
            / "issues"
            / "issue_001"
            / "receipts.jsonl"
        ).read_text(encoding="utf-8").splitlines()
    ]
    assert [receipt["mode"] for receipt in receipts] == ["pin", "draft"]
    assert receipts[0]["page_version"] == "1.0"
    assert receipts[1]["page_version"] == "2.0"


def test_confirm_archives_current_draft_and_exact_retry_is_noop(
    tmp_path: Path, monkeypatch
) -> None:
    program_root = _program_root(tmp_path, monkeypatch)

    def prompt(message: str) -> str:
        if "Type packet ID" in message:
            return message.rsplit(" ", 1)[-1]
        if "Type issue number" in message:
            return "1"
        return "yes"

    monkeypatch.setattr(magazine, "_require_interactive", lambda action: None)
    monkeypatch.setattr(magazine.typer, "prompt", prompt)
    monkeypatch.setattr(
        magazine,
        "capture_operator_identity",
        lambda *args, **kwargs: OperatorIdentity(
            "magazine", "operator", "host", "session"
        ),
    )
    monkeypatch.setattr(magazine, "_verify_ado_revisions", lambda packets: None)
    base = ["--program", "acme", "--edition", "acme_wins"]
    assert runner.invoke(app, ["packets", *base, "--issue", "1"]).exit_code == 0
    for packet in _packet_records(program_root):
        assert runner.invoke(
            app,
            [
                "attest",
                *base,
                "--packet",
                packet["packet_id"],
                "--verdict",
                "yes",
                "--note",
                "Owner approved.",
            ],
        ).exit_code == 0
    assert runner.invoke(app, ["render", *base, "--issue", "1"]).exit_code == 0
    revision = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
        / "render"
        / "rev_1"
    )
    manifest = json.loads((revision / "manifest.json").read_text(encoding="utf-8"))
    payload = json.loads((revision / "payload.json").read_text(encoding="utf-8"))
    page = {
        "site": "https://acme.invalid/teams/example",
        "list_id": "00000000-0000-0000-0000-000000000001",
        "item_id": "42",
        "file_name": "Issue-1.aspx",
    }

    def readback(
        name: str,
        version: str,
        published: bool,
        analytics: dict | None = None,
    ) -> Path:
        path = tmp_path / name
        path.write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "observation_id": name,
                    "observed_at": "2026-11-17T18:00:00Z",
                    "page": page,
                    "page_version": version,
                    "has_newer_draft": False,
                    "publication": {
                        "render_digest": manifest["render_digest"],
                        "published_version": version if published else None,
                        "latest_published_version": version if published else None,
                        "published_at": "2026-11-17T17:00:00Z" if published else None,
                        "approved": True if published else None,
                    },
                    "checkout": None,
                    "payload": payload,
                    "analytics": analytics or {},
                }
            ),
            encoding="utf-8",
        )
        return path

    pin = readback("confirm-pin.json", "1.0", False)
    assert runner.invoke(
        app,
        [
            "record",
            *base,
            "--issue",
            "1",
            "--pin",
            "--item-id",
            "42",
            "--file-name",
            "Issue-1.aspx",
            "--readback",
            str(pin),
        ],
    ).exit_code == 0
    assert runner.invoke(app, ["render", *base, "--issue", "1"]).exit_code == 0
    draft = readback("confirm-draft.json", "2.0", False)
    assert runner.invoke(
        app,
        ["record", *base, "--issue", "1", "--draft", "--readback", str(draft)],
    ).exit_code == 0

    first = runner.invoke(
        app,
        [
            "confirm",
            *base,
            "--issue",
            "1",
            "--audience",
            "engineering",
        ],
    )
    second = runner.invoke(
        app,
        [
            "confirm",
            *base,
            "--issue",
            "1",
            "--audience",
            "engineering",
        ],
    )

    assert first.exit_code == 0, first.output
    assert second.exit_code == 0, second.output
    archive = (
        program_root
        / "magazine"
        / "archive"
        / "acme_wins"
        / "issue_001"
    )
    assert [path.name for path in archive.iterdir() if path.is_dir()] == ["arev_1"]
    publish = readback("confirm-publish.json", "3.0", True)
    published = runner.invoke(
        app,
        ["record", *base, "--issue", "1", "--publish", "--readback", str(publish)],
    )
    assert published.exit_code == 0, published.output
    monkeypatch.setattr(
        magazine,
        "_send_flow",
        lambda *args, **kwargs: {"outcome": "sent"},
    )
    monkeypatch.setattr(
        magazine, "_resolve_program_root", lambda program: program_root
    )
    sent = runner.invoke(app, ["send", *base, "--issue", "1"])
    assert sent.exit_code == 0, sent.output
    receipt_modes = [
        json.loads(line)["mode"]
        for line in (
            program_root
            / "magazine"
            / "editions"
            / "acme_wins"
            / "issues"
            / "issue_001"
            / "receipts.jsonl"
        ).read_text(encoding="utf-8").splitlines()
    ]
    assert receipt_modes[-1] == "publish"
    metrics = readback(
        "confirm-metrics.json",
        "3.0",
        True,
        analytics={
            "views_daily": [
                *[
                    {
                        "interval": f"2026-11-{day}",
                        "value": 10 if day == 18 else 15 if day == 19 else 0,
                        "complete": True,
                    }
                    for day in range(18, 25)
                ],
            ],
            "unique_viewers_daily": [
                {"interval": "2026-11-18", "value": 8, "complete": True}
            ],
            "unique_viewers_lifetime": [
                {"interval": "lifetime", "value": 9, "complete": True}
            ],
        },
    )
    measured = runner.invoke(
        app,
        ["record", *base, "--issue", "1", "--metrics", "--readback", str(metrics)],
    )
    assert measured.exit_code == 0, measured.output
    engagement = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "engagement.md"
    ).read_text(encoding="utf-8")
    assert "| 1 | 25 | Unknown | 9 | 3 | 2 | 1 |" in engagement


def test_packet_state_empty_and_edit_missing_target(
    tmp_path: Path, monkeypatch
) -> None:
    program_root = _program_root(tmp_path, monkeypatch)
    descriptor = magazine.load_edition(program_root, "acme_wins")
    plan = magazine.load_plan(program_root, "acme_wins", 1)
    issue = magazine.resolve_issue(program_root, descriptor, plan)
    assert magazine._packet_state("acme", "acme_wins", issue) == ((), ())

    payload = yaml.safe_load(
        (program_root / "magazine" / "items" / "itm-featured.yaml").read_text(
            encoding="utf-8"
        )
    )
    payload["id"] = "itm-missing"
    source = tmp_path / "missing-item.yaml"
    source.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    result = runner.invoke(
        app,
        [
            "item",
            "edit",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--item",
            "itm-missing",
            "--file",
            str(source),
        ],
    )
    assert result.exit_code != 0
    assert "does not exist" in result.output


def test_render_staging_cleanup(
    tmp_path: Path, monkeypatch
) -> None:
    manifest = RenderManifest(
        "1.0",
        "acme_wins",
        1,
        1,
        "a" * 64,
        "1.0.0",
        (
            ("canvas.json", "b" * 64),
            ("expected.json", "b" * 64),
            ("payload.json", "b" * 64),
            ("preview.html", "b" * 64),
        ),
        "c" * 64,
    )
    artifacts = RenderArtifacts(
        "1.0",
        "acme_wins",
        1,
        1,
        RenderMode.ISSUE,
        b"[]",
        b"{}",
        "<p>x</p>",
        b"{}",
        manifest,
    )
    monkeypatch.setattr(
        magazine,
        "_write_bytes",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            RuntimeError("write failed")
        ),
    )
    with pytest.raises(RuntimeError, match="write failed"):
        magazine._persist_render(tmp_path, artifacts, ())
    assert not list((tmp_path / "render").glob(".staging-*"))


def test_attest_rejects_wrong_typed_packet_id(tmp_path: Path, monkeypatch) -> None:
    program_root = _program_root(tmp_path, monkeypatch)
    monkeypatch.setattr(magazine, "_require_interactive", lambda action: None)
    monkeypatch.setattr(magazine.typer, "prompt", lambda message: "wrong")
    base = ["--program", "acme", "--edition", "acme_wins"]
    assert runner.invoke(app, ["packets", *base, "--issue", "1"]).exit_code == 0
    packet = _packet_records(program_root)[0]

    result = runner.invoke(
        app,
        [
            "attest",
            *base,
            "--packet",
            packet["packet_id"],
            "--verdict",
            "yes",
            "--note",
            "Owner approved.",
        ],
    )

    assert result.exit_code != 0
    assert "Typed packet ID" in result.output
