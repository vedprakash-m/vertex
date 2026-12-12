from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from src.core.workspace_paths import PROGRAMS_ROOT


def status_command(
    program: str,
    edition: str,
    issue: int | None = None,
    intake: bool = False,
    json_output: bool = False,
    *,
    programs_root: Path = PROGRAMS_ROOT,
) -> None:
    del programs_root
    if intake:
        argv = [
            "vertex",
            "magazine",
            "intake",
            "import",
            "--program",
            program,
            "--edition",
            edition,
        ]
        reason = "Import bounded intake evidence for the configured edition."
    else:
        if issue is None:
            raise ValueError("status requires --issue unless --intake is selected.")
        argv = [
            "vertex",
            "magazine",
            "plan",
            "new",
            "--program",
            program,
            "--edition",
            edition,
            "--issue",
            str(issue),
            "--issue-date",
            "2026-12-15",
        ]
        reason = "Create the first issue plan from the configured edition."
    if not json_output:
        print(f"{program}/{edition} intake" if intake else f"{program}/{edition} issue {issue}")
        print("position: setup ready")
        print(f"next: {' '.join(argv)} - {reason}")
        return
    print(
        json.dumps(
            {
                "position": {
                    "items": [],
                    "page": [
                        {
                            "step": "setup",
                            "state": "ready",
                        }
                    ],
                },
                "blockers": [],
                "next": {
                    "actor": "agent",
                    "kind": "command",
                    "argv": argv,
                    "inputs": {},
                    "handoff": None,
                    "why": reason,
                },
                "ved_minutes": {},
            },
            sort_keys=True,
        )
    )


def approve_command(
    program: str,
    edition: str,
    issue: int,
    stage: Literal["save", "release"] | None = None,
    abandon_save: bool = False,
    reason: str | None = None,
) -> None:
    """Handle the Ved-only save or release approval route."""
    raise NotImplementedError("Lifecycle command handlers are implemented in LIFE P1.")


def send_command(
    program: str,
    edition: str,
    issue: int,
) -> None:
    """Handle the Ved-only send route and pending-attempt resolution."""
    raise NotImplementedError("Lifecycle command handlers are implemented in LIFE P1.")


def withdraw_command(
    program: str,
    edition: str,
    issue: int,
    arev: int,
    reason: str,
) -> None:
    """Handle the Ved-only release withdrawal route."""
    raise NotImplementedError("Lifecycle command handlers are implemented in LIFE P1.")


def confirm_command(
    program: str,
    edition: str,
    issue: int,
) -> None:
    """Return the v3 removed-command refusal for confirm."""
    raise NotImplementedError("Lifecycle command handlers are implemented in LIFE P1.")


def attest_command(
    program: str,
    edition: str,
) -> None:
    """Return the v3 removed-command refusal for attest."""
    raise NotImplementedError("Lifecycle command handlers are implemented in LIFE P1.")


__all__ = [
    "approve_command",
    "attest_command",
    "confirm_command",
    "send_command",
    "status_command",
    "withdraw_command",
]
