#!/usr/bin/env python3
"""Local parity for the CI pip-audit step (WS-7).

Wraps `pip-audit` with the same defaults the CI workflow uses so a developer
can run the audit locally and get the same exit code and output. This is a
thin shim: it does NOT swallow errors or rewrite findings. The explicitly
approved Pillow exception is read from governance/audit-exceptions.json,
printed on stderr, and passed to pip-audit only while active and valid.
An absent or invalid policy passes no ignore; all other advisories remain failures.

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
import json
import sys
from dataclasses import dataclass
from datetime import date, datetime, timezone
from importlib import metadata
from pathlib import Path

from packaging.version import InvalidVersion, Version

# Make `src/` importable so this script can be run from the repo root.
_REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO_ROOT))
_AUDIT_EXCEPTIONS_PATH = _REPO_ROOT / "governance" / "audit-exceptions.json"


@dataclass(frozen=True, slots=True)
class _AuditException:
    id: str
    alias: str
    package: str
    last_affected_version: str
    expiry: date
    reason: str
    approval: str


def _unique_policy_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"invalid duplicate key: {key}")
        result[key] = value
    return result


def _load_pillow_exception() -> _AuditException:
    try:
        data = json.loads(_AUDIT_EXCEPTIONS_PATH.read_text(encoding="utf-8"), object_pairs_hook=_unique_policy_keys)
    except FileNotFoundError as exc:
        raise ValueError("missing policy file") from exc
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("invalid policy file") from exc
    if not isinstance(data, dict) or set(data) != {"schema_version", "exceptions"}:
        raise ValueError("invalid policy structure")
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise ValueError("invalid policy schema version")
    if not isinstance(data["exceptions"], list) or len(data["exceptions"]) != 1:
        raise ValueError("policy must contain exactly one exception")
    record = data["exceptions"][0]
    fields = {"id", "alias", "package", "last_affected_version", "expires", "reason", "approval"}
    if not isinstance(record, dict) or set(record) != fields:
        raise ValueError("invalid exception fields")
    if any(not isinstance(record[field], str) or not record[field].strip() for field in fields):
        raise ValueError("invalid exception field value")
    if record["id"] != "CVE-2026-137940" or record["package"] != "pillow" or record["alias"] != "GHSA-rr9w-vmjp-9cg9":
        raise ValueError("unsupported exception ID, package or alias")
    try:
        expiry = date.fromisoformat(record["expires"])
        if expiry.isoformat() != record["expires"]:
            raise ValueError("invalid expiry format")
        Version(record["last_affected_version"])
    except (ValueError, InvalidVersion) as exc:
        raise ValueError("invalid expiry or last affected version") from exc
    return _AuditException(
        id=record["id"], alias=record["alias"], package=record["package"],
        last_affected_version=record["last_affected_version"], expiry=expiry,
        reason=record["reason"], approval=record["approval"],
    )


def _pillow_exception_id() -> str | None:
    try:
        exception = _load_pillow_exception()
    except ValueError as exc:
        print(f"Audit exception policy: {exc}; no ignore passed", file=sys.stderr)
        return None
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
