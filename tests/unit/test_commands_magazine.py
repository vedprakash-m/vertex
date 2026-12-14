from __future__ import annotations

from datetime import date, datetime, timezone
import json
from pathlib import Path
import shutil

from typer.testing import CliRunner
import pytest
import yaml

from src.commands import magazine
from src.commands.doctor import run_doctor


runner = CliRunner()
FIXTURE_ROOT = (
    Path(__file__).resolve().parents[1] / "fixtures" / "magazine" / "acme"
)


def _program_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    programs_root = tmp_path / "programs"
    program_root = programs_root / "acme"
    shutil.copytree(FIXTURE_ROOT, program_root)
    monkeypatch.setattr(magazine, "PROGRAMS_ROOT", programs_root)
    return program_root


def test_magazine_help_lists_v3_workflow_commands() -> None:
    result = runner.invoke(magazine.app, ["--help"])

    assert result.exit_code == 0
    assert {
        "item",
        "packets",
        "approve",
        "send",
        "lint",
        "status",
        "render",
        "record",
        "withdraw",
        "feedback",
        "read",
    } <= set(result.stdout.split())


def test_magazine_item_and_feedback_help_list_subcommands() -> None:
    item_help = runner.invoke(magazine.app, ["item", "--help"])
    feedback_help = runner.invoke(magazine.app, ["feedback", "--help"])

    assert item_help.exit_code == 0
    assert "new" in item_help.stdout
    assert "edit" in item_help.stdout
    assert feedback_help.exit_code == 0
    assert "record" in feedback_help.stdout
    assert "list" in feedback_help.stdout


def test_item_new_and_edit_delegate_to_authoring(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[object, ...]] = []
    monkeypatch.setattr(
        magazine.magazine_authoring,
        "item_new_command",
        lambda *args, **kwargs: calls.append((*args, kwargs)),
    )
    monkeypatch.setattr(
        magazine.magazine_authoring,
        "item_edit_command",
        lambda *args: calls.append(args),
    )
    item_file = tmp_path / "item.yaml"
    item_file.write_text(
        yaml.safe_dump(
            {
                "kind": "story",
                "id": "itm-story",
                "from_intake": "intake-1",
                "revision": 2,
            }
        ),
        encoding="utf-8",
    )

    new = runner.invoke(
        magazine.app,
        [
            "item",
            "new",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--kind",
            "story",
            "--id",
            "itm-story",
            "--from-intake",
            "intake-1",
        ],
    )
    edit = runner.invoke(
        magazine.app,
        [
            "item",
            "edit",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--item",
            "itm-story",
            "--expect-revision",
            "2",
            "--file",
            str(item_file),
        ],
    )

    assert new.exit_code == 0, new.output
    assert edit.exit_code == 0, edit.output
    assert calls == [
        (
            "acme",
            "acme_wins",
            "story",
            "itm-story",
            {"from_intake": "intake-1"},
        ),
        ("acme", "acme_wins", "itm-story", item_file, 2),
    ]


def test_plan_new_uses_spec_six_flags(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[object, ...]] = []
    monkeypatch.setattr(
        magazine.magazine_authoring,
        "plan_new_command",
        lambda *args: calls.append(args),
    )

    result = runner.invoke(
        magazine.app,
        [
            "plan",
            "new",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--issue",
            "2",
            "--date",
            "2026-12-15",
            "--publication",
            "manual",
            "--intake",
            "none",
        ],
    )

    assert result.exit_code == 0, result.output
    assert calls == [
        ("acme", "acme_wins", 2, date(2026, 12, 15), "manual", "none")
    ]


@pytest.mark.parametrize(
    ("command", "target", "extra"),
    [
        ("packets", "packets_command", ("--issue", "1")),
        ("lint", "lint_command", ("--issue", "1")),
        ("render", "render_command", ("--issue", "1", "--check")),
    ],
)
def test_authoring_routes_delegate_directly(
    monkeypatch: pytest.MonkeyPatch,
    command: str,
    target: str,
    extra: tuple[str, ...],
) -> None:
    calls: list[tuple[object, ...]] = []
    monkeypatch.setattr(
        magazine.magazine_authoring,
        target,
        lambda *args: calls.append(args),
    )

    result = runner.invoke(
        magazine.app,
        [
            command,
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            *extra,
        ],
    )

    assert result.exit_code == 0, result.output
    assert calls


def test_render_routes_to_authoring_preview(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[object, ...]] = []
    monkeypatch.setattr(
        magazine.magazine_authoring,
        "render_command",
        lambda *args: calls.append(args),
    )

    result = runner.invoke(
        magazine.app,
        [
            "render",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--issue",
            "1",
        ],
    )

    assert result.exit_code == 0, result.output
    assert calls == [("acme", "acme_wins", 1, False)]


def test_render_rejects_removed_preview_flag() -> None:
    result = runner.invoke(
        magazine.app,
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
    assert "No such option: --preview" in result.output


@pytest.mark.parametrize(
    ("command", "target", "extra"),
    [
        ("send", "send_command", ()),
        (
            "withdraw",
            "withdraw_command",
            ("--arev", "1", "--reason", "Correction."),
        ),
    ],
)
def test_lifecycle_routes_delegate_directly(
    monkeypatch: pytest.MonkeyPatch,
    command: str,
    target: str,
    extra: tuple[str, ...],
) -> None:
    calls: list[tuple[object, ...]] = []
    monkeypatch.setattr(
        magazine.magazine_lifecycle,
        target,
        lambda *args, **kwargs: (
            calls.append((*args, kwargs)) or {}
        ),
    )

    issue_args = () if command == "confirm" else ("--issue", "1")
    result = runner.invoke(
        magazine.app,
        [
            command,
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            *issue_args,
            *extra,
        ],
    )

    assert result.exit_code == 0, result.output
    assert calls


def test_approve_routes_save_release_and_abandon_to_lifecycle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lifecycle: list[tuple[object, ...]] = []
    monkeypatch.setattr(
        magazine.magazine_lifecycle,
        "approve_command",
        lambda *args, **kwargs: (
            lifecycle.append((*args, kwargs)) or {"ok": True}
        ),
    )

    save = runner.invoke(
        magazine.app,
        [
            "approve",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--issue",
            "1",
            "--stage",
            "save",
        ],
    )
    abandon = runner.invoke(
        magazine.app,
        [
            "approve",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--issue",
            "1",
            "--abandon-save",
            "--reason",
            "Superseded.",
        ],
    )

    assert save.exit_code == 0, save.output
    assert abandon.exit_code == 0, abandon.output
    assert lifecycle[0][3] == "save"
    assert lifecycle[0][4] is False
    assert lifecycle[1][4] is True


def test_approve_save_prints_compact_action_card(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        magazine.magazine_lifecycle,
        "approve_command",
        lambda *_args, **_kwargs: {
            "approval_id": "save-1",
            "bundle_path": "/issue/render/bundle/save.js",
            "page_url": "https://example.test/teams/news/SitePages/issue.aspx",
            "page_version": "2.0",
            "artifacts": "RenderArtifacts(huge)",
        },
    )

    result = runner.invoke(
        magazine.app,
        [
            "approve",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--issue",
            "1",
            "--stage",
            "save",
        ],
    )

    assert result.exit_code == 0, result.output
    assert result.output == (
        "SAVE APPROVED\n"
        "Approval: save-1\n"
        "Script: /issue/render/bundle/save.js\n"
        "Target: https://example.test/teams/news/SitePages/issue.aspx\n"
        "Expected version: 2.0\n"
        "Next: Run the issued save script, then record its result.\n"
    )
    assert "RenderArtifacts" not in result.output


@pytest.mark.parametrize(
    ("command", "message"),
    [
        ("attest", "REMOVED: replies are recorded with replies add and confirmed in approve --stage save"),
        ("confirm", "REMOVED: use approve --stage release"),
    ],
)
def test_removed_commands_exit_two_with_required_text(
    command: str,
    message: str,
) -> None:
    result = runner.invoke(magazine.app, [command])

    assert result.exit_code == 2
    assert message in result.output


def test_record_routes_v3_read_and_draft(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, tuple[object, ...]]] = []
    monkeypatch.setattr(
        magazine.magazine_reads,
        "record_read_command",
        lambda *args: calls.append(("read", args)),
    )
    monkeypatch.setattr(
        magazine.magazine_reads,
        "record_draft_command",
        lambda *args: calls.append(("draft", args)),
    )
    input_file = tmp_path / "readback.json"
    input_file.write_text("{}", encoding="utf-8")

    read = runner.invoke(
        magazine.app,
        [
            "record",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--read",
            "read-1",
            "--file",
            str(input_file),
        ],
    )
    draft = runner.invoke(
        magazine.app,
        [
            "record",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--issue",
            "1",
            "--draft",
            "--intent",
            "intent-1",
            "--file",
            str(input_file),
        ],
    )
    assert read.exit_code == 0, read.output
    assert draft.exit_code == 0, draft.output
    assert calls == [
        ("read", ("acme", "acme_wins", "read-1", input_file)),
        (
            "draft",
            ("acme", "acme_wins", 1, "intent-1", input_file),
        ),
    ]


def test_record_rejects_mixed_v3_modes(tmp_path: Path) -> None:
    input_file = tmp_path / "readback.json"
    input_file.write_text("{}", encoding="utf-8")
    result = runner.invoke(
        magazine.app,
        [
            "record",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--issue",
            "1",
            "--read",
            "read-1",
            "--draft",
            "--file",
            str(input_file),
        ],
    )

    assert result.exit_code != 0
    assert "mutually exclusive" in result.output


def test_status_routes_derived_action_without_writes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(
        magazine.magazine_lifecycle,
        "status_command",
        lambda **kwargs: calls.append(kwargs),
    )
    monkeypatch.setattr(magazine, "PROGRAMS_ROOT", tmp_path)

    result = runner.invoke(
        magazine.app,
        [
            "status",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--issue",
            "1",
            "--json",
        ],
    )

    assert result.exit_code == 0, result.output
    assert calls == [
        {
            "program": "acme",
            "edition": "acme_wins",
            "issue": 1,
            "intake": False,
            "json_output": True,
            "programs_root": tmp_path,
        }
    ]


def test_doctor_magazine_resolves_program_without_status_edition(
    tmp_path: Path,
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


def test_feedback_record_and_list_are_idempotent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _program_root(tmp_path, monkeypatch)
    base = [
        "--program",
        "acme",
        "--edition",
        "acme_wins",
        "--date",
        "2026-06-01",
        "--from",
        "Ved",
        "--request",
        "Keep the evidence visible.",
        "--disposition",
        "Content correction",
        "--note",
        "Keep.",
    ]

    first = runner.invoke(
        magazine.app,
        ["feedback", "record", *base],
    )
    second = runner.invoke(
        magazine.app,
        ["feedback", "record", *base],
    )
    listed = runner.invoke(
        magazine.app,
        ["feedback", "list", "--program", "acme", "--edition", "acme_wins"],
    )

    assert first.exit_code == 0, first.output
    assert second.exit_code == 0, second.output
    assert "recorded" in first.output
    assert "duplicate" in second.output
    assert listed.exit_code == 0
    assert "Keep the evidence visible." in listed.output


def test_feedback_declined_requires_reason(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _program_root(tmp_path, monkeypatch)
    result = runner.invoke(
        magazine.app,
        [
            "feedback",
            "record",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--date",
            "2026-06-01",
            "--from",
            "Ved",
            "--request",
            "Why?",
            "--disposition",
            "Declined",
            "--note",
            "",
        ],
    )

    assert result.exit_code != 0


def test_magazine_edition_resolves_one_program(
    tmp_path: Path,
) -> None:
    programs_root = tmp_path / "programs"
    program_root = programs_root / "acme"
    shutil.copytree(FIXTURE_ROOT, program_root)

    assert (
        magazine._resolve_magazine_program(
            "acme_wins",
            programs_root=programs_root,
        )
        == "acme"
    )
    duplicate = (
        programs_root
        / "program_b"
        / "magazine"
        / "editions"
        / "acme_wins"
    )
    duplicate.mkdir(parents=True)
    shutil.copyfile(
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "edition.yaml",
        duplicate / "edition.yaml",
    )
    with pytest.raises(ValueError, match="ambiguous"):
        magazine._resolve_magazine_program(
            "acme_wins",
            programs_root=programs_root,
        )


def test_magazine_help_has_no_approval_bypass_or_sent_flags() -> None:
    help_results = [
        runner.invoke(magazine.app, [command, "--help"])
        for command in ("approve", "send", "withdraw", "render", "record")
    ]

    assert all(result.exit_code == 0 for result in help_results)
    assert all("--force" not in result.output for result in help_results)
    assert all("--yes" not in result.output for result in help_results)
    assert "--sent" not in help_results[-1].output
