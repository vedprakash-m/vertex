from __future__ import annotations

from typing import Literal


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
    "withdraw_command",
]
