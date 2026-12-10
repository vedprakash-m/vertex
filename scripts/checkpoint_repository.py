#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.core.backup import create_recovery_checkpoint  # noqa: E402
from src.core.exceptions import StateError  # noqa: E402


def _default_source_root() -> Path:
    configured = os.environ.get("VERTEX_PROGRAMS_ROOT")
    if configured is None or not configured.strip():
        return REPO_ROOT
    programs_root = Path(configured).expanduser()
    if programs_root.name != "programs":
        raise StateError("VERTEX_PROGRAMS_ROOT must end in 'programs' for checkpoint capture.")
    return programs_root.parent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Create a mutex-protected, restore-verified Vertex recovery checkpoint."
    )
    parser.add_argument("--to", required=True, type=Path, help="External destination directory.")
    parser.add_argument(
        "--source-root",
        type=Path,
        help="Recovery authority root; defaults to VERTEX_PROGRAMS_ROOT's parent.",
    )
    args = parser.parse_args(argv)
    try:
        result = create_recovery_checkpoint(
            args.to,
            source_root=args.source_root or _default_source_root(),
        )
    except StateError as error:
        print(f"Checkpoint failed: {error}", file=sys.stderr)
        return 2
    print(
        json.dumps(
            {
                "destination_root": str(result.destination_root),
                "manifest_path": str(result.manifest_path),
                "file_count": result.file_count,
                "program_ids": list(result.program_ids),
                "database_count": result.database_count,
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
