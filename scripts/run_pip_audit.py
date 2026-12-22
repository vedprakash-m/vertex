#!/usr/bin/env python3
"""Local parity for the CI pip-audit step (WS-7).

Wraps `pip-audit` with the same defaults the CI workflow uses so a developer
can run the audit locally and get the same exit code and output. This is a
thin shim: it does NOT swallow errors or rewrite findings. The explicitly
approved Pillow exception is printed on stderr and passed to pip-audit only
while active; all other advisories remain failures.

Exit codes mirror pip-audit's own:
- 0: no vulnerabilities found
- 1: vulnerabilities found
- 2: invalid arguments / setup error
- 3+: pip-audit internal error (raised)

BL-C5: requirements.txt is retired (pyproject.toml + its extras are now the
sole packaging authority). By default this audits the CURRENTLY INSTALLED
environment (pip-audit's own default with no `-r`/`--requirement` flag),
which is correct as long as the environment was set up via `pip install -e
".[dev,ai,ai-local,m365,kusto,render]"` (CI's install step). Pass
`--requirement <path>` explicitly if you want to audit a specific
requirements file instead (e.g. a generated lock file).

Usage:
    python scripts/run_pip_audit.py --strict
    python scripts/run_pip_audit.py --strict --requirement some-lock-file.txt
    python scripts/run_pip_audit.py --help
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from datetime import date, datetime, timezone
from importlib import metadata
from pathlib import Path

from packaging.version import Version

# Make `src/` importable so this script can be run from the repo root.
_REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO_ROOT))


@dataclass(frozen=True, slots=True)
class _AuditException:
    id: str
    package: str
    last_affected_version: str
    expiry: date
    reason: str


_PILLOW_EXCEPTION = _AuditException(
    id="CVE-2026-137940",
    package="pillow",
    last_affected_version="13.0.0",
    expiry=date(2027, 1, 5),
    reason="no fixed release exists; Pillow is present only through matplotlib; Vertex does not import Pillow directly or use ImageMath.",
)


def _pillow_exception_id() -> str | None:
    exception = _PILLOW_EXCEPTION
    today = datetime.now(timezone.utc).date()  # noqa: UP017 - Python 3.11 UTC convention
    try:
        installed = metadata.version(exception.package)
    except metadata.PackageNotFoundError:
        installed = None
    if today > exception.expiry:
        status = "lapsed; no ignore passed"
    elif installed is None:
        status = "inactive: Pillow is not installed; no ignore passed"
    elif Version(installed) > Version(exception.last_affected_version):
        status = f"inactive: installed Pillow {installed} exceeds {exception.last_affected_version}; no ignore passed"
    else:
        status = "active"
    print(
        f"Pillow audit exception {status}: {exception.id}; expires {exception.expiry.isoformat()} "
        f"(UTC inclusive); {exception.reason}",
        file=sys.stderr,
    )
    return exception.id if status == "active" else None


def _build_argparser() -> argparse.ArgumentParser:
    """Forward common pip-audit flags. Anything we don't know about we pass through."""
    parser = argparse.ArgumentParser(
        prog="run_pip_audit",
        description="Local-dev parity for the CI pip-audit step (WS-7).",
    )
    # We deliberately forward the most-common flags rather than re-implement
    # pip-audit's full CLI; the goal is parity, not a new interface.
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero on any vulnerability (CI default).",
    )
    parser.add_argument(
        "--requirement",
        "-r",
        type=Path,
        default=None,
        help="Audit this requirements file instead of the current environment.",
    )
    parser.add_argument(
        "--vulnerability-service",
        choices=("osv", "pypi"),
        default="osv",
        help="Vulnerability service (default: osv, keyless).",
    )
    return parser


def main(argv: tuple[str, ...] | None = None) -> int:
    args = _build_argparser().parse_args(argv)
    exception_id = _pillow_exception_id()

    if args.requirement is not None and not args.requirement.exists():
        print(
            f"ERROR: requirements file not found: {args.requirement}",
            file=sys.stderr,
        )
        return 2

    # We invoke pip-audit as a subprocess so the local run reports findings
    # the same way the CI step does. `python -m pip_audit` is the canonical
    # entry point; we pass our args through verbatim after the module name.
    # No `--requirement` means pip-audit falls back to its own default:
    # audit the currently installed environment.
    extra: list[str] = ["--requirement", str(args.requirement)] if args.requirement is not None else []
    if args.strict:
        extra.append("--strict")
    if args.vulnerability_service:
        extra.extend(["--vulnerability-service", args.vulnerability_service])
    if exception_id is not None:
        extra.extend(["--ignore-vuln", exception_id])

    import subprocess  # local import — only needed when the script is invoked.

    cmd = [sys.executable, "-m", "pip_audit", *extra]
    print(f"$ {' '.join(cmd)}", file=sys.stderr)
    result = subprocess.run(cmd, check=False)
    return result.returncode


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
