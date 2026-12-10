from pathlib import Path
import os
import re
import shlex
import subprocess
import sys


REPO_ROOT = Path(__file__).resolve().parents[2]
RUNBOOK = REPO_ROOT / "governance" / "runbooks" / "operator-weekly-runbook.md"


def test_tracked_operator_runbook_is_name_free_and_complete() -> None:
    assert RUNBOOK.exists()
    text = RUNBOOK.read_text(encoding="utf-8").lower()

    for heading in ("weekly cycle", "backup and restore", "incident"):
        assert heading in text

    forbidden_fragments = (
        ("ai", "eng"),
        ("xp", "f"),
        ("arm", "ada"),
    )
    for fragments in forbidden_fragments:
        assert "".join(fragments) not in text


def test_operator_runbook_documented_vertex_commands_exist() -> None:
    text = RUNBOOK.read_text(encoding="utf-8")
    command_lines = [
        match.group(1)
        for match in re.finditer(r"`(vertex [^`]+)`", text)
    ]
    assert command_lines

    for command_line in command_lines:
        tokens = shlex.split(command_line)
        assert tokens[0] == "vertex"
        args = tokens[1:]
        cli_args = list(args)
        if args[:2] == ["config", "validate"]:
            help_args = ["config", "validate", "--help"]
        elif args and args[0] == "backup":
            help_args = ["backup", "--help"]
        else:
            help_args = [args[0], "--help"]

        env = dict(os.environ)
        env["PYTHONUTF8"] = "1"
        env["COLUMNS"] = "120"
        env["LINES"] = "50"
        env["TERM"] = "dumb"
        env["NO_COLOR"] = "1"
        result = subprocess.run(
            [sys.executable, "cli.py", *help_args],
            cwd=REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        assert result.returncode == 0, (
            f"{command_line}: subcommand/CLI help failed\n"
            f"{result.stdout}\n{result.stderr}"
        )
        help_text = (result.stdout + result.stderr).lower()
        for flag in (token for token in cli_args if token.startswith("-")):
            assert flag in help_text, f"{command_line}: flag {flag} is absent from CLI help"
