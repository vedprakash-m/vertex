"""Private, best-effort record of logical ADOClient requests."""
from __future__ import annotations

import json
import os
import sys
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Mapping

import portalocker

_usage_dir: Path | None = None
_command: str | None = None
_cleaned = False
_warned = False
_lock = threading.Lock()
_headers = {
    name.lower(): name for name in (
        "Retry-After", "X-RateLimit-Resource", "X-RateLimit-Limit",
        "X-RateLimit-Remaining", "X-RateLimit-Reset", "X-RateLimit-Delay",
        "X-RateLimit-Cost",
    )
}


def set_command(name: str | None) -> None:
    """Set the Vertex command for requests made by this process."""
    global _command
    with _lock:
        _command = f"vertex {name}" if name else "vertex"


def record(
    *, kind: str, ms: int, status: int | str, query: str | None = None,
    headers: Mapping[str, str] | None = None,
) -> None:
    """Append one record without ever failing its caller."""
    global _cleaned, _warned
    warning = False
    try:
        with _lock:
            now = datetime.now(timezone.utc)
            script = (sys.argv[0] if sys.argv else "").replace("\\", "/").rsplit("/", 1)[-1]
            if script in {"", "-", "-c"}:
                script = "python-inline"
            row: dict[str, object] = {
                "time": now.isoformat(), "who": _command or script, "query": query,
                "kind": kind, "ms": ms, "status": status,
            }
            allowed = {
                _headers[key.lower()]: value for key, value in (headers or {}).items()
                if key.lower() in _headers and isinstance(value, str)
            }
            if allowed:
                row["headers"] = allowed
            folder = _usage_dir or Path.home() / ".vertex" / "usage"
            folder.mkdir(parents=True, exist_ok=True)
            if not _cleaned:
                _cleaned = True
                for path in folder.glob("*.jsonl"):
                    prefix, separator, pid = path.stem.rpartition("-")
                    if not separator or not pid.isdigit():
                        continue
                    try:
                        if (now.date() - date.fromisoformat(prefix)).days > 90 and path.is_file():
                            path.unlink()
                    except ValueError:
                        continue
                    except Exception:
                        warning = True
            with (folder / f"{now.date()}-{os.getpid()}.jsonl").open("a", encoding="utf-8") as stream:
                portalocker.lock(stream, portalocker.LOCK_EX)
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception:
        warning = True
    finally:
        if warning:
            try:
                with _lock:
                    if not _warned:
                        _warned = True
                        print("Warning: ADO usage record could not be written.", file=sys.stderr)
            except Exception:
                pass
