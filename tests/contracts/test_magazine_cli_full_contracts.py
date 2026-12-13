from __future__ import annotations

import ast
from pathlib import Path
import subprocess
import sys

from typer.testing import CliRunner
import pytest

from src.commands import magazine


REPO_ROOT = Path(__file__).resolve().parents[2]
runner = CliRunner()


def test_magazine_cli_exposes_v3_newsletter_surface() -> None:
    help_result = runner.invoke(magazine.app, ["--help"])

    assert help_result.exit_code == 0, help_result.output
    assert {"approve", "send", "lint", "status", "read", "record"} <= {
        command
        for command in ("approve", "send", "lint", "status", "read", "record")
        if command in help_result.output
    }

    option_contracts = {
        "read": {"--purpose", "--page-url", "--items"},
        "approve": {"--issue", "--stage", "save", "release"},
        "send": {"--issue"},
        "lint": {"--issue"},
        "status": {"--issue"},
        "render": {"--issue", "--preview", "--check"},
        "record": {
            "--issue",
            "--read",
            "--intent",
            "--file",
            "--readback",
        },
    }
    for command, expected in option_contracts.items():
        result = runner.invoke(magazine.app, [command, "--help"])
        assert result.exit_code == 0, result.output
        assert all(token in result.output for token in expected)


def test_record_sent_route_is_removed() -> None:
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
            "--sent",
            "sent",
        ],
    )

    assert result.exit_code != 0
    assert "No such option: --sent" in result.output


@pytest.mark.parametrize(
    "arguments",
    [
        pytest.param(
            ["intake", "vet", "--propose"],
            marks=pytest.mark.xfail(
                strict=True,
                reason="intake vet TTY refusal is owned by AIN",
            ),
        ),
        pytest.param(
            ["approve", "--stage", "save"],
            marks=pytest.mark.xfail(
                strict=True,
                reason="approve save TTY refusal is owned by LIFE",
            ),
        ),
        pytest.param(
            ["approve", "--stage", "release"],
            marks=pytest.mark.xfail(
                strict=True,
                reason="approve release TTY refusal is owned by LIFE",
            ),
        ),
        ["approve", "--abandon-save", "--reason", "Superseded."],
        pytest.param(
            ["send"],
            marks=pytest.mark.xfail(
                strict=True,
                reason="send TTY refusal is owned by LIFE",
            ),
        ),
        pytest.param(
            ["withdraw", "--arev", "1", "--reason", "Correction."],
            marks=pytest.mark.xfail(
                strict=True,
                reason="withdraw TTY refusal is owned by LIFE",
            ),
        ),
    ],
)
def test_human_only_commands_refuse_non_tty_real_cli(
    arguments: list[str],
) -> None:
    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            "from cli import app; app()",
            "magazine",
            *arguments,
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            *(
                []
                if arguments[0] == "intake"
                else ["--issue", "1"]
            ),
        ],
        cwd=REPO_ROOT,
        input="",
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
        timeout=30,
    )

    assert completed.returncode != 0
    assert "interactive terminal" in completed.stdout.lower()


def test_magazine_cli_has_no_direct_network_seam() -> None:
    source_path = REPO_ROOT / "src" / "commands" / "magazine.py"
    tree = ast.parse(source_path.read_text(encoding="utf-8"))
    forbidden = {
        "httpx",
        "requests",
        "socket",
        "urllib",
        "urllib3",
        "aiohttp",
        "subprocess",
    }
    imports = {
        alias.name.split(".", 1)[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    } | {
        node.module.split(".", 1)[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module
    }

    assert imports.isdisjoint(forbidden)
    assert not any(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "ADOClient"
        for node in ast.walk(tree)
    )


def test_magazine_cli_routes_program_b_without_rebinding(monkeypatch) -> None:
    calls: list[tuple[str, str, int]] = []
    monkeypatch.setattr(
        magazine.magazine_lifecycle,
        "send_command",
        lambda program, edition, issue: calls.append(
            (program, edition, issue)
        ),
    )

    result = runner.invoke(
        magazine.app,
        [
            "send",
            "--program",
            "program_b",
            "--edition",
            "program_b_notes",
            "--issue",
            "1",
        ],
    )

    assert result.exit_code == 0, result.output
    assert calls == [("program_b", "program_b_notes", 1)]
