#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.core.backup import create_recovery_checkpoint, restore_recovery_checkpoint  # noqa: E402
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
    parser.add_argument("--to", required=True, type=Path, help="External destination directory, or .zip file with --archive.")
    parser.add_argument(
        "--source-root",
        type=Path,
        help="Recovery authority root; defaults to VERTEX_PROGRAMS_ROOT's parent.",
    )
    parser.add_argument("--parent", action="append", type=Path, default=[], help="Ordered parent checkpoint; repeat full first.")
    parser.add_argument("--checkpoint", action="append", type=Path, default=[], help="Ordered restore checkpoint; repeat full first.")
    parser.add_argument("--restore", action="store_true", help="Restore the explicit checkpoint chain to an empty --to root.")
    parser.add_argument("--archive", action="store_true", help="Publish one verified ZIP64 .zip and .sha256 sidecar; use a local non-synced destination, then copy the finished pair to a synced folder.")
    parser.add_argument("--change-committed-at", help="Known committed change time, as an ISO timestamp with timezone.")
    args = parser.parse_args(argv)
    try:
        if args.restore:
            if args.parent or args.source_root or args.change_committed_at:
                raise StateError("Recovery restore accepts only --to and --checkpoint.")
            restored = restore_recovery_checkpoint(args.to, checkpoints=args.checkpoint)
            print(json.dumps({
                "destination_root": str(restored.destination_root),
                "file_count": restored.file_count,
                "database_count": restored.database_count,
                "checkpoint_sha256": restored.checkpoint_sha256,
                "restore_duration_seconds": restored.restore_duration_seconds,
            }, indent=2, sort_keys=True))
            return 0
        if args.checkpoint:
            raise StateError("--checkpoint is only available with --restore.")
        committed_at = datetime.fromisoformat(args.change_committed_at) if args.change_committed_at else None
        result = create_recovery_checkpoint(
            args.to,
            source_root=args.source_root or _default_source_root(),
            parent_checkpoints=args.parent,
            change_committed_at=committed_at,
            archive=args.archive,
        )
    except (StateError, ValueError) as error:
        print(f"Checkpoint failed: {error}", file=sys.stderr)
        return 2
    print(
        json.dumps(
            {
                "destination_root": str(result.destination_root),
                "manifest_path": str(result.manifest_path),
                "file_count": result.file_count,
                "effective_file_count": result.effective_file_count,
                "program_ids": list(result.program_ids),
                "database_count": result.database_count,
                "checkpoint_sha256": result.checkpoint_sha256,
                "recovery_point_lag_seconds": result.recovery_point_lag_seconds,
                **({"sidecar_path": str(result.archive_sidecar_path)} if result.archive_sidecar_path else {}),
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
