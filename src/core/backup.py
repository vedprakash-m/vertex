from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import tempfile
import time
import uuid
import zipfile
import zlib
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Iterator, Sequence

from src.core._db import open_program_db
from src.core.checkpoint_store import (
    SQLITE_BACKUP_SUFFIXES,
    _SQLITE_BUSY_TIMEOUT_SECONDS,
    _copy_checkpoint_file,
)
from src.core.exceptions import StateError
from src.core.gather_run_manifest import (
    GATHER_MUTATION_DOMAIN,
    resolve_latest_committed_manifest,
)
from src.core.reality_store import get_program_reality_db_path
from src.core.workspace_lease import (
    LeaseHeldByAnotherOwner,
    LeaseRenewalHeartbeat,
    acquire_lease,
    get_workspace_lease_db_path,
    release_lease,
)
from src.core.workspace_paths import is_bare_identifier


REPO_ROOT = Path(__file__).resolve().parents[2]
BACKUP_MANIFEST_NAME = "backup_manifest.json"
RECOVERY_CHECKPOINT_MANIFEST_NAME = "recovery_checkpoint_manifest.json"
RECOVERY_ARCHIVE_SIDECAR_SUFFIX = ".sha256"
_BACKUP_ROOTS = ("programs", "knowledge", "editions", "reports")
_RECOVERY_ATTEMPTS = 3
_RECOVERY_PUBLISH_SECONDS = 60.0
_WINDOWS_RESERVED = frozenset(
    {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
    | {f"{prefix}{number}" for prefix in ("COM", "LPT") for number in "123456789¹²³"}
)


class _GenerationChanged(StateError):
    pass


class _RecoveryPublishTimeout(StateError):
    pass


def _recovery_publish_clock() -> float:
    return time.monotonic()


def _recovery_publish_sleep(seconds: float) -> None:
    time.sleep(seconds)


@dataclass(frozen=True, slots=True)
class BackupFileRecord:
    relative_path: str
    sha256: str
    size_bytes: int


@dataclass(frozen=True, slots=True)
class RepositoryBackupResult:
    destination_root: Path
    manifest_path: Path
    file_count: int
    capture_scope: str = "repository_subset"
    declared_scope_check: str = "not_checked"
    absent_unassessed_store_count: int | None = 0


@dataclass(frozen=True, slots=True)
class RepositoryRestoreResult:
    """WS-23: result of a backup → destination restore operation."""
    source_backup_root: Path
    destination_root: Path
    file_count: int
    preflight_verified: bool
    manifest_path: Path
    capture_scope: str = "legacy_unspecified"
    declared_scope_check: str = "not_checked"
    absent_unassessed_store_count: int | None = None


@dataclass(frozen=True, slots=True)
class RepositoryRecoveryCheckpointResult:
    destination_root: Path
    manifest_path: Path
    file_count: int
    program_ids: tuple[str, ...]
    database_count: int
    checkpoint_sha256: str
    effective_file_count: int
    recovery_point_lag_seconds: float | None
    archive_sidecar_path: Path | None = None


@dataclass(frozen=True, slots=True)
class RepositoryRecoveryRestoreResult:
    destination_root: Path
    file_count: int
    database_count: int
    checkpoint_sha256: str
    restore_duration_seconds: float


@dataclass(frozen=True, slots=True)
class _RecoveryCheckpoint:
    root: Path
    recovery: dict[str, Any]
    backup: dict[str, Any]
    checkpoint_sha256: str
    sequence: int
    kind: str
    stored_files: frozenset[str]
    deleted_files: frozenset[str]


@dataclass(frozen=True, slots=True)
class BackupVerificationResult:
    checked_file_count: int
    missing_paths: tuple[str, ...]
    mismatched_paths: tuple[str, ...]
    capture_scope: str = "legacy_unspecified"
    declared_scope_check: str = "unassessed"
    absent_unassessed_store_count: int | None = None

    @property
    def is_valid(self) -> bool:
        return not self.missing_paths and not self.mismatched_paths


@dataclass(frozen=True, slots=True)
class BackupReferenceHit:
    backup_root: Path
    manifest_path: Path
    matching_paths: tuple[str, ...]


def create_repository_backup(
    destination_root: Path,
    *,
    source_root: Path = REPO_ROOT,
    _excluded_relative_paths: frozenset[str] = frozenset(),
    _source_files: tuple[Path, ...] | None = None,
    _declared_scope: dict[str, Any] | None = None,
) -> RepositoryBackupResult:
    declared_scope = _declared_scope if _declared_scope is not None else _capture_scope(source_root.absolute())
    resolved_source_root = source_root.resolve()
    resolved_destination_root = destination_root.resolve()
    _prepare_destination_root(resolved_destination_root)

    file_records: list[BackupFileRecord] = []
    source_files, included_roots = _capture_source_files(
        resolved_source_root,
        declared_scope,
        excluded_relative_paths=_excluded_relative_paths,
    ) if _source_files is None else (_source_files, _included_backup_roots(resolved_source_root))
    for source_file in source_files:
        relative_path = source_file.relative_to(resolved_source_root)
        destination_file = resolved_destination_root / relative_path
        destination_file.parent.mkdir(parents=True, exist_ok=True)
        try:
            _copy_checkpoint_file(source_file, destination_file)
        except (sqlite3.Error, OSError) as error:
            raise StateError(f"Backup file capture failed (including SQLite): {source_file}: {error}") from error
        file_records.append(
            BackupFileRecord(
                relative_path=relative_path.as_posix(),
                sha256=_hash_file(destination_file),
                size_bytes=destination_file.stat().st_size,
            )
        )

    manifest_path = resolved_destination_root / BACKUP_MANIFEST_NAME
    manifest_payload = {
        "schema_version": "1.1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_root": str(resolved_source_root),
        "included_roots": included_roots,
        "declared_scope": declared_scope,
        "files": [
            {
                "relative_path": record.relative_path,
                "sha256": record.sha256,
                "size_bytes": record.size_bytes,
            }
            for record in file_records
        ],
    }
    if not _verify_manifest(resolved_destination_root, manifest_payload).is_valid:
        raise StateError("Backup captured files do not satisfy declared capture obligations.")
    _write_atomic_json(manifest_path, manifest_payload)
    return RepositoryBackupResult(
        destination_root=resolved_destination_root,
        manifest_path=manifest_path,
        file_count=len(file_records),
        absent_unassessed_store_count=sum(
            record["source_state"] == "absent_unassessed"
            for record in declared_scope["fact_reality_stores"]
        ),
    )


def create_recovery_checkpoint(
    destination_root: Path,
    *,
    source_root: Path = REPO_ROOT,
    parent_checkpoints: Sequence[Path] = (),
    change_committed_at: datetime | None = None,
    archive: bool = False,
) -> RepositoryRecoveryCheckpointResult:
    if archive:
        return _create_recovery_archive(
            destination_root, source_root=source_root, parent_checkpoints=parent_checkpoints,
            change_committed_at=change_committed_at,
        )
    _path_kind(destination_root)
    source = source_root.resolve()
    destination = destination_root.resolve()
    if destination == source or destination.is_relative_to(source):
        raise StateError("Recovery checkpoint destination must be outside the source root.")
    if not source.is_dir():
        raise StateError(f"Recovery checkpoint source root is not a directory: {source}")
    private: set[Path] = set()
    with _materialize_recovery_checkpoints(parent_checkpoints, destination.parent, private) as materialized:
        return _create_recovery_checkpoint_from_parents(
            destination, source, materialized, change_committed_at, private,
        )


def _create_recovery_checkpoint_from_parents(
    destination: Path, source: Path, parents: Sequence[Path],
    change_committed_at: datetime | None, private: set[Path],
) -> RepositoryRecoveryCheckpointResult:
    parent_records = _validate_recovery_chain(parents)
    for parent in parent_records:
        if parent.recovery.get("source_root") != str(source):
            raise StateError("Recovery checkpoint parent source identity differs; require a new full checkpoint.")
    # Archive materialization is process-owned; external folder parents stay untrusted.
    trusted = {parent.root: parent for parent in parent_records if parent.root in private}
    preexisting = destination.exists()
    if preexisting:
        _prepare_destination_root(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        for attempt in range(_RECOVERY_ATTEMPTS):
            with _recovery_staging(".vertex-checkpoint-", destination.parent) as temporary:
                stage = Path(temporary) / "checkpoint"
                try:
                    result = _create_recovery_checkpoint(
                        stage, source_root=source, parent_checkpoints=parents,
                        change_committed_at=change_committed_at, trusted_parents=trusted,
                    )
                except _GenerationChanged as error:
                    if attempt + 1 == _RECOVERY_ATTEMPTS:
                        raise StateError("Recovery checkpoint source generation changed during capture after retries.") from error
                    continue
                _publish_recovery_stage(stage, destination)
                return RepositoryRecoveryCheckpointResult(
                    destination, destination / RECOVERY_CHECKPOINT_MANIFEST_NAME,
                    result.file_count, result.program_ids, result.database_count,
                    result.checkpoint_sha256, result.effective_file_count, result.recovery_point_lag_seconds,
                )
        raise StateError("Recovery checkpoint capture attempts exhausted.")
    finally:
        if preexisting and not destination.exists():
            destination.mkdir(parents=True, exist_ok=True)


def _create_recovery_checkpoint(
    destination_root: Path,
    *,
    source_root: Path,
    parent_checkpoints: Sequence[Path],
    change_committed_at: datetime | None,
    trusted_parents: dict[Path, _RecoveryCheckpoint],
) -> RepositoryRecoveryCheckpointResult:
    resolved_source_root = source_root.resolve()
    resolved_destination_root = destination_root.resolve()
    started_at = datetime.now(timezone.utc)  # noqa: UP017
    if change_committed_at is not None and (
        change_committed_at.tzinfo is None or change_committed_at.utcoffset() is None
    ):
        raise StateError("Recovery checkpoint change commit time must include a timezone.")
    if change_committed_at is not None and change_committed_at > started_at:
        raise StateError("Recovery checkpoint change commit time is in the future.")
    if (
        resolved_destination_root == resolved_source_root
        or resolved_destination_root.is_relative_to(resolved_source_root)
    ):
        raise StateError("Recovery checkpoint destination must be outside the source root.")
    if not resolved_source_root.is_dir():
        raise StateError(f"Recovery checkpoint source root is not a directory: {resolved_source_root}")
    parents = _validate_recovery_chain(parent_checkpoints, trusted_parents)
    parent = parents[-1] if parents else None
    if parent is not None:
        for checkpoint in parents:
            if (resolved_destination_root.is_relative_to(checkpoint.root)
                    or checkpoint.root.is_relative_to(resolved_destination_root)):
                raise StateError("Incremental checkpoint destination overlaps its parent chain.")
    _prepare_destination_root(resolved_destination_root)
    declared_scope = _capture_scope(resolved_source_root.absolute())
    program_ids = tuple(str(program_id) for program_id in declared_scope["program_ids"])
    programs_root = resolved_source_root / "programs"
    excluded_paths = frozenset(
        get_workspace_lease_db_path(program_id, programs_root=programs_root)
        .relative_to(resolved_source_root)
        .as_posix()
        for program_id in program_ids
    )
    with _hold_checkpoint_run_mutex(program_ids, programs_root) as heartbeats:
        paths, _ = _capture_source_files(resolved_source_root, declared_scope, excluded_relative_paths=excluded_paths)
        with _observe_recovery_databases(resolved_source_root, declared_scope, excluded_paths, paths=paths) as database_state:
            for heartbeat in heartbeats:
                heartbeat.renew_now()
            source_before = _capture_file_inventory(
                resolved_source_root,
                declared_scope,
                excluded_paths,
                paths=paths,
            )
            program_watermarks = _recovery_program_watermarks(resolved_source_root, program_ids)
            if parent is None:
                backup_result = create_repository_backup(
                    resolved_destination_root,
                    source_root=resolved_source_root,
                    _excluded_relative_paths=excluded_paths,
                    _source_files=paths,
                    _declared_scope=declared_scope,
                )
                backup_manifest = _load_manifest(backup_result.manifest_path)
                databases = _recovery_database_records(resolved_destination_root, backup_manifest)
                stored = frozenset(entry["relative_path"] for entry in backup_manifest["files"])
                deleted: frozenset[str] = frozenset()
            else:
                with tempfile.TemporaryDirectory(prefix="vertex-incremental-", dir=resolved_destination_root.parent) as temp:
                    capture_root = Path(temp)
                    backup_result = create_repository_backup(
                        capture_root,
                        source_root=resolved_source_root,
                        _excluded_relative_paths=excluded_paths,
                        _source_files=paths,
                        _declared_scope=declared_scope,
                    )
                    backup_manifest = _load_manifest(backup_result.manifest_path)
                    current = {entry["relative_path"]: entry["sha256"] for entry in backup_manifest["files"]}
                    previous = {entry["relative_path"]: entry["sha256"] for entry in parent.backup["files"]}
                    stored = frozenset(path for path, digest in current.items() if previous.get(path) != digest)
                    deleted = frozenset(path for path in previous if path not in current)
                    backup_manifest["stored_files"] = sorted(stored)
                    backup_manifest["deleted_files"] = sorted(deleted)
                    for relative in sorted(stored):
                        src = capture_root / relative
                        dst = resolved_destination_root / relative
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(src, dst)
                    _write_atomic_json(resolved_destination_root / BACKUP_MANIFEST_NAME, backup_manifest)
                    databases = _recovery_database_records(capture_root, backup_manifest)
                    _verify_delta_files(resolved_destination_root, backup_manifest)
                    _restore_spot_check(capture_root, expected_program_watermarks=program_watermarks,
                                        expected_databases=databases, program_ids=program_ids)
            source_after = _capture_file_inventory(
                resolved_source_root,
                declared_scope,
                excluded_paths,
                paths=paths,
            )
            if source_after != source_before:
                raise _GenerationChanged("Recovery checkpoint source changed while the run mutex was held.")
            if _capture_scope(resolved_source_root.absolute()) != declared_scope:
                raise _GenerationChanged("Recovery checkpoint declared scope changed while the run mutex was held.")
            final_paths, _ = _capture_source_files(resolved_source_root, declared_scope, excluded_relative_paths=excluded_paths)
            if paths != final_paths:
                raise _GenerationChanged("Recovery checkpoint source file list changed while the run mutex was held.")
            if database_state.changed():
                raise _GenerationChanged("Recovery checkpoint database generation changed while the run mutex was held.")

            verify_result = verify_repository_backup(resolved_destination_root)
            if not verify_result.is_valid:
                raise StateError("Recovery checkpoint backup verification failed.")
            for heartbeat in heartbeats:
                heartbeat.renew_now()

            if parent is None:
                _restore_spot_check(
                    resolved_destination_root,
                    expected_program_watermarks=program_watermarks,
                    expected_databases=databases,
                    program_ids=program_ids,
                )
            for heartbeat in heartbeats:
                heartbeat.renew_now()

            manifest_path = resolved_destination_root / RECOVERY_CHECKPOINT_MANIFEST_NAME
            completed_at = datetime.now(timezone.utc)  # noqa: UP017
            _write_atomic_json(
                manifest_path,
                {
                    "schema_version": "1.0",
                    "created_at": completed_at.isoformat(),
                    "capture_started_at": started_at.isoformat(),
                    "source_root": str(resolved_source_root),
                    "backup_manifest": BACKUP_MANIFEST_NAME,
                    "backup_manifest_sha256": _hash_file(resolved_destination_root / BACKUP_MANIFEST_NAME),
                    "capture_scope": "repository_subset",
                    "kind": "incremental" if parent else "full",
                    "sequence": parent.sequence + 1 if parent else 0,
                    "parent": ({"checkpoint_sha256": parent.checkpoint_sha256, "sequence": parent.sequence}
                               if parent else None),
                    "change_committed_at": change_committed_at.isoformat() if change_committed_at else None,
                    "recovery_point_lag_seconds": (
                        (completed_at - change_committed_at).total_seconds() if change_committed_at else None
                    ),
                    "excluded_ephemeral_paths": sorted(excluded_paths),
                    "exclusion_reasons": {
                        relative_path: (
                            "Ephemeral gather mutex state; recreate it after isolated restore."
                        )
                        for relative_path in sorted(excluded_paths)
                    },
                    "program_watermarks": program_watermarks,
                    "databases": databases,
                    "recovery_invariants": {
                        "backup_integrity": "passed",
                        "database_integrity": "passed",
                        "restore_hashes": "passed",
                        "source_unchanged": "passed",
                        "watermark_round_trip": "passed",
                    },
                },
            )
            checkpoint_id = _checkpoint_id(resolved_destination_root)
            if parent is not None:
                _validate_recovery_chain((*parent_checkpoints, resolved_destination_root), trusted_parents)
            return RepositoryRecoveryCheckpointResult(
                destination_root=resolved_destination_root,
                manifest_path=manifest_path,
                file_count=len(stored),
                program_ids=program_ids,
                database_count=len(databases),
                checkpoint_sha256=checkpoint_id,
                effective_file_count=backup_result.file_count,
                recovery_point_lag_seconds=(
                    (completed_at - change_committed_at).total_seconds() if change_committed_at else None
                ),
            )


def _path_kind(path: Path, kinds: dict[Path, str | None] | None = None) -> str | None:
    try:
        for candidate in (*reversed(path.parents), path):
            if kinds is not None and candidate in kinds:
                if kinds[candidate] is None:
                    return None
                if candidate == path:
                    return kinds[candidate]
                continue
            try:
                metadata = candidate.lstat()
            except FileNotFoundError:
                if kinds is not None:
                    kinds[candidate] = None
                return None
            if stat.S_ISLNK(metadata.st_mode) or (
                getattr(metadata, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
                and (candidate == path or not _cloud_reparse_tag(getattr(metadata, "st_reparse_tag", 0)))
            ):
                raise StateError("Backup scope cannot traverse links or reparse points.")
            kind = "dir" if stat.S_ISDIR(metadata.st_mode) else "file" if stat.S_ISREG(metadata.st_mode) else None
            if kinds is not None and kind == "dir":
                kinds[candidate] = kind
            if candidate != path and kind != "dir":
                raise StateError("Backup scope ancestors must be directories.")
        if kind is not None:
            return kind
        raise StateError("Backup scope contains an unsupported filesystem entry.")
    except OSError as error:
        raise StateError("Backup scope metadata is inaccessible.") from error


def _cloud_reparse_tag(tag: int) -> bool:
    return tag in (0x9000001A, 0x9000001B) or (tag & 0xFFFF0FFF) == 0x9000001A


def _publish_recovery_stage(stage: Path, destination: Path) -> None:
    preexisting = destination.exists()
    if preexisting:
        _prepare_destination_root(destination)
    started = _recovery_publish_clock()
    delay = 0.1
    while True:
        try:
            if preexisting and destination.exists():
                _prepare_destination_root(destination)
                destination.rmdir()
            os.rename(stage, destination)
            return
        except OSError as error:
            if preexisting and not destination.exists():
                destination.mkdir(parents=True, exist_ok=True)
            if not isinstance(error, PermissionError) and getattr(error, "winerror", None) not in (5, 32, 33):
                raise
            remaining = _RECOVERY_PUBLISH_SECONDS - (_recovery_publish_clock() - started)
            if remaining <= 0:
                winerror = getattr(error, "winerror", None)
                detail = f"{error}; winerror={winerror}" if winerror is not None else str(error)
                raise _RecoveryPublishTimeout(
                    f"Recovery publication timed out; verified staging retained at: {stage}; last OS error: {detail}"
                ) from error
            _recovery_publish_sleep(min(delay, remaining))
            delay = min(delay * 2, 1.0)


def _publish_recovery_archive_file(stage: Path, destination: Path, *, windows: bool | None = None) -> None:
    if windows is True or (windows is None and os.name == "nt"):
        _publish_recovery_stage(stage, destination)
        return
    try:
        os.link(stage, destination)
    except FileExistsError:
        raise
    except OSError as error:
        raise StateError(f"Recovery checkpoint archive requires hard-link publication: {destination}: {error}") from error
    stage.unlink()


def _archive_publication_identity(path: Path) -> tuple[int, int]:
    metadata = path.stat()
    return metadata.st_dev, metadata.st_ino


@contextmanager
def _recovery_staging(prefix: str, parent: Path) -> Iterator[str]:
    temporary = tempfile.mkdtemp(prefix=prefix, dir=parent)
    try:
        yield temporary
    except _RecoveryPublishTimeout:
        raise
    except BaseException as original:
        try:
            shutil.rmtree(temporary, onerror=_writable_remove)
        except OSError as cleanup:
            raise original from cleanup
        raise
    else:
        shutil.rmtree(temporary, onerror=_writable_remove)


def _archive_sidecar(path: Path) -> Path:
    return path.with_name(path.name + RECOVERY_ARCHIVE_SIDECAR_SUFFIX)


def _is_recovery_archive(path: Path) -> bool:
    return path.suffix.lower() == ".zip" and not path.is_dir()


def _archive_member_path(name: str) -> str:
    if name in (BACKUP_MANIFEST_NAME, RECOVERY_CHECKPOINT_MANIFEST_NAME):
        return name
    _validate_recovery_path(name)
    return name


def _archive_members(zipped: zipfile.ZipFile) -> dict[str, zipfile.ZipInfo]:
    members: dict[str, zipfile.ZipInfo] = {}
    seen: set[str] = set()
    for info in zipped.infolist():
        name = info.filename
        if info.orig_filename != name or info.flag_bits & 1:
            raise StateError("Recovery checkpoint archive contains an unsafe member.")
        if info.is_dir():
            name = name[:-1]
        _archive_member_path(name)
        kind = stat.S_IFMT(info.external_attr >> 16) if info.create_system == 3 else 0
        if kind not in ((0, stat.S_IFDIR) if info.is_dir() else (0, stat.S_IFREG)):
            raise StateError(f"Recovery checkpoint archive member is not a regular file: {name}")
        if name.casefold() in seen:
            raise StateError(f"Recovery checkpoint archive contains duplicate members: {name}")
        seen.add(name.casefold())
        if not info.is_dir():
            members[name] = info
    if BACKUP_MANIFEST_NAME not in members or RECOVERY_CHECKPOINT_MANIFEST_NAME not in members:
        raise StateError("Recovery checkpoint archive is missing a manifest.")
    return members


def _archive_manifest(zipped: zipfile.ZipFile, info: zipfile.ZipInfo) -> dict[str, Any]:
    with zipped.open(info) as stream:
        payload = json.load(stream, object_pairs_hook=_unique_manifest_object)
    if not isinstance(payload, dict):
        raise StateError("Recovery checkpoint archive manifest must be a JSON object.")
    return payload


def _hash_stream(stream: Any, destination: Path | None = None) -> str:
    digest = hashlib.sha256()
    if destination is None:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    else:
        with destination.open("wb") as output:
            while chunk := stream.read(1024 * 1024):
                output.write(chunk)
                digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def _verify_archive_payload(
    zipped: zipfile.ZipFile, root: Path | None = None, *, expected: Path | None = None,
) -> None:
    members = _archive_members(zipped)
    recovery = _archive_manifest(zipped, members[RECOVERY_CHECKPOINT_MANIFEST_NAME])
    backup = _archive_manifest(zipped, members[BACKUP_MANIFEST_NAME])
    _validate_manifest(backup)
    if recovery.get("schema_version") != "1.0" or backup.get("schema_version") != "1.1":
        raise StateError("Unsupported recovery checkpoint archive schema.")
    stored = _path_set(backup["stored_files"], "stored_files") if "stored_files" in backup else frozenset(
        entry["relative_path"] for entry in backup["files"]
    )
    _validate_recovery_paths(root or Path(), stored, physical=False)
    required = {BACKUP_MANIFEST_NAME, RECOVERY_CHECKPOINT_MANIFEST_NAME} | stored
    if set(members) != required:
        raise StateError("Recovery checkpoint archive members disagree with its manifest.")
    hashes = {entry["relative_path"]: entry["sha256"] for entry in backup["files"]}
    if not stored.issubset(hashes):
        raise StateError("Recovery checkpoint archive stored files are not in its manifest.")
    if "deleted_files" in backup:
        _path_set(backup["deleted_files"], "deleted_files")
    for name, info in members.items():
        target = None
        if root is not None:
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
        with zipped.open(info) as stream:
            digest = _hash_stream(stream, target)
        if name in hashes and digest != hashes[name]:
            raise StateError(f"Recovery checkpoint archive checksum mismatch: {name}")
        if (name == BACKUP_MANIFEST_NAME and recovery.get("backup_manifest_sha256") != digest
                and ("backup_manifest_sha256" in recovery or any(key in recovery for key in (
                    "kind", "sequence", "parent", "capture_started_at", "change_committed_at", "recovery_point_lag_seconds",
                )))):
            raise StateError("Recovery checkpoint archive backup manifest hash mismatch.")
        if expected is not None and digest != _hash_file(expected / name):
            raise StateError(f"Recovery checkpoint archive differs from its checkpoint: {name}")
        if target is not None and name in stored:
            mode = (info.external_attr >> 16) & 0o777
            if mode:
                target.chmod(mode)


def _check_archive_sidecar(path: Path) -> None:
    _path_kind(path)
    if not path.is_file():
        raise StateError(f"Recovery checkpoint archive is not a file: {path}")
    sidecar = _archive_sidecar(path)
    _path_kind(sidecar)
    metadata = _load_manifest(sidecar)
    if (metadata.get("schema_version") != "1.0" or type(metadata.get("size_bytes")) is not int
            or metadata["size_bytes"] != path.stat().st_size
            or metadata.get("sha256") != _hash_file(path)):
        raise StateError(f"Recovery checkpoint archive size or SHA-256 mismatch: {path}")


def _extract_recovery_archive(path: Path, root: Path) -> None:
    try:
        _check_archive_sidecar(path)
        root.mkdir()
        with zipfile.ZipFile(path) as zipped:
            _verify_archive_payload(zipped, root)
    except (OSError, ValueError, RuntimeError, EOFError, zipfile.BadZipFile, zlib.error) as error:
        raise StateError(f"Recovery checkpoint archive is invalid: {path}: {error}") from error


@contextmanager
def _materialize_recovery_checkpoints(
    paths: Sequence[Path], parent: Path, private: set[Path] | None = None,
) -> Iterator[tuple[Path, ...]]:
    if not any(_is_recovery_archive(path) for path in paths):
        yield tuple(paths)
        return
    parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".vertex-archive-read-", dir=parent) as temporary:
        materialized = []
        for index, path in enumerate(paths):
            if _is_recovery_archive(path):
                root = Path(temporary) / str(index)
                _extract_recovery_archive(path, root)
                materialized.append(root)
                if private is not None:
                    private.add(root)
            else:
                materialized.append(path)
        yield tuple(materialized)


def _create_recovery_archive(
    destination: Path, *, source_root: Path, parent_checkpoints: Sequence[Path],
    change_committed_at: datetime | None,
) -> RepositoryRecoveryCheckpointResult:
    _path_kind(destination)
    destination = destination.resolve()
    _path_kind(_archive_sidecar(destination))
    if (destination.suffix.lower() != ".zip" or os.path.lexists(destination)
            or os.path.lexists(_archive_sidecar(destination))):
        raise StateError("Recovery checkpoint archive destination must be a new .zip file with no sidecar.")
    if destination.resolve().is_relative_to(source_root.resolve()):
        raise StateError("Recovery checkpoint destination must be outside the source root.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    sidecar = _archive_sidecar(destination)
    with tempfile.TemporaryDirectory(prefix=".vertex-checkpoint-archive-", dir=destination.parent) as temporary:
        stage = Path(temporary)
        checkpoint = stage / "checkpoint"
        private: set[Path] = set()
        with _materialize_recovery_checkpoints(parent_checkpoints, destination.parent, private) as parents:
            result = _create_recovery_checkpoint_from_parents(
                checkpoint, source_root.resolve(), parents, change_committed_at, private,
            )
        if parent_checkpoints:
            # The final chain check already read this private incremental checkpoint.
            manifest = _load_manifest(checkpoint / BACKUP_MANIFEST_NAME)
            stored = manifest["stored_files"]
        else:
            stored = _read_recovery_checkpoint(checkpoint).stored_files
        paths = [BACKUP_MANIFEST_NAME, RECOVERY_CHECKPOINT_MANIFEST_NAME, *sorted(stored)]
        archive = stage / "archive.zip"
        staged_sidecar = stage / "archive.zip.sha256"
        try:
            with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as zipped:
                for name in paths:
                    path = checkpoint / name
                    info = zipfile.ZipInfo.from_file(path, name)
                    info.compress_type = zipfile.ZIP_DEFLATED
                    with path.open("rb") as source, zipped.open(info, "w", force_zip64=True) as output:
                        shutil.copyfileobj(source, output, 1024 * 1024)
            with zipfile.ZipFile(archive) as zipped:
                _verify_archive_payload(zipped, expected=checkpoint)
            _write_atomic_json(staged_sidecar, {
                "schema_version": "1.0", "size_bytes": archive.stat().st_size, "sha256": _hash_file(archive),
            })
            identities = {
                destination: _archive_publication_identity(archive),
                sidecar: _archive_publication_identity(staged_sidecar),
            }
            try:
                _publish_recovery_archive_file(archive, destination)
                _publish_recovery_archive_file(staged_sidecar, sidecar)
            except BaseException as original:
                cleanup_error = None
                for published in (sidecar, destination):
                    try:
                        if published.is_file() and _archive_publication_identity(published) == identities[published]:
                            published.unlink()
                    except OSError as error:
                        cleanup_error = error
                if cleanup_error is not None:
                    raise original from cleanup_error
                raise
        except (OSError, ValueError, RuntimeError, EOFError, zipfile.BadZipFile, zlib.error) as error:
            raise StateError(f"Recovery checkpoint archive creation failed: {destination}: {error}") from error
    return RepositoryRecoveryCheckpointResult(
        destination, destination, result.file_count, result.program_ids, result.database_count,
        result.checkpoint_sha256, result.effective_file_count, result.recovery_point_lag_seconds, sidecar,
    )


def _capture_source_files(
    source_root: Path,
    declared_scope: dict[str, Any],
    *,
    excluded_relative_paths: frozenset[str],
) -> tuple[tuple[Path, ...], list[str]]:
    source_files: list[Path] = []
    included_roots: list[str] = []
    for root_name in _BACKUP_ROOTS:
        source_path = source_root / root_name
        source_kind = _path_kind(source_path)
        if source_kind is None:
            continue
        if source_kind != "dir":
            raise StateError("Backup scope roots must be directories.")
        included_roots.append(root_name)
        source_files.extend(_iter_files(source_path))
    source_files.extend(
        source_root / record["relative_path"]
        for record in declared_scope["fact_reality_stores"]
        if record["source_state"] == "present"
    )
    for program_id in declared_scope["program_ids"]:
        confirmation_log = source_root / "vertex-db" / program_id / "_confirmations.jsonl"
        confirmation_kind = _path_kind(confirmation_log)
        if confirmation_kind == "file":
            source_files.append(confirmation_log)
        elif confirmation_kind is not None:
            raise StateError("Backup confirmation logs must be regular files.")

    selected: list[Path] = []
    seen: set[str] = set()
    for source_file in source_files:
        relative_path = source_file.relative_to(source_root).as_posix()
        if relative_path in excluded_relative_paths:
            continue
        if source_file.name.endswith(("-wal", "-shm", "-journal")):
            database = source_file.with_name(source_file.name.rsplit("-", 1)[0])
            if database.suffix.lower() in SQLITE_BACKUP_SUFFIXES and database.is_file():
                continue
        if relative_path in seen:
            continue
        seen.add(relative_path)
        selected.append(source_file)
    return tuple(selected), included_roots


def _included_backup_roots(source: Path) -> list[str]:
    return [name for name in _BACKUP_ROOTS if _path_kind(source / name) == "dir"]


def _capture_file_inventory(
    source_root: Path,
    declared_scope: dict[str, Any],
    excluded_relative_paths: frozenset[str],
    *,
    paths: tuple[Path, ...] | None = None,
) -> dict[str, tuple[int, str]]:
    source_files = paths if paths is not None else _capture_source_files(
        source_root, declared_scope, excluded_relative_paths=excluded_relative_paths,
    )[0]
    try:
        return {
            path.relative_to(source_root).as_posix(): (path.stat().st_size, _hash_file(path))
            for path in source_files
        }
    except OSError as error:
        raise StateError("Recovery checkpoint source inventory failed.") from error


@dataclass(frozen=True, slots=True)
class _DatabaseObservation:
    path: Path
    connection: sqlite3.Connection

    def value(self) -> tuple[int, int | None, str | None]:
        row = self.connection.execute("PRAGMA data_version").fetchone()
        if row is None or type(row[0]) is not int:
            raise StateError(f"Recovery checkpoint database generation is unreadable: {self.path}")
        wal = Path(f"{self.path}-wal")
        try:
            return row[0], wal.stat().st_size, _hash_file(wal) if wal.exists() else None
        except FileNotFoundError:
            return row[0], None, None

    def read(self) -> tuple[int, int | None, str | None]:
        try:
            return self.value()
        except (sqlite3.Error, OSError) as error:
            raise StateError(f"Recovery checkpoint database observation failed: {self.path}: {error}") from error


@dataclass(frozen=True, slots=True)
class _DatabaseObservations:
    initial: dict[str, tuple[int, int | None, str | None]]
    databases: tuple[_DatabaseObservation, ...]

    def changed(self) -> bool:
        return any(self.initial[str(database.path)] != database.read() for database in self.databases)


def _recovery_observer_immutable(path: Path) -> bool:
    if Path(f"{path}-wal").exists() or Path(f"{path}-shm").exists():
        return False
    try:
        with path.open("rb") as handle:
            header = handle.read(20)
    except OSError as error:
        raise StateError(f"Recovery checkpoint database observation failed: {path}: {error}") from error
    # A dormant WAL database opened normally creates -wal/-shm. Immutable
    # avoids that; new sidecars are still detected by _DatabaseObservation.value.
    return len(header) == 20 and header[:16] == b"SQLite format 3\x00" and header[18:20] == b"\x02\x02"


@contextmanager
def _observe_recovery_databases(
    source_root: Path, declared_scope: dict[str, Any], excluded: frozenset[str],
    *, paths: tuple[Path, ...] | None = None,
) -> Iterator[_DatabaseObservations]:
    if paths is None:
        paths, _ = _capture_source_files(source_root, declared_scope, excluded_relative_paths=excluded)
    with ExitStack() as stack:
        databases = []
        for path in paths:
            if path.suffix.lower() not in SQLITE_BACKUP_SUFFIXES:
                continue
            try:
                connection = stack.enter_context(open_program_db(
                    path, read_only=True, immutable=_recovery_observer_immutable(path),
                    busy_timeout_ms=int(_SQLITE_BUSY_TIMEOUT_SECONDS * 1000),
                ))
            except sqlite3.Error as error:
                raise StateError(f"Recovery checkpoint database observation failed: {path}: {error}") from error
            databases.append(_DatabaseObservation(path, connection))
        yield _DatabaseObservations({str(database.path): database.read() for database in databases}, tuple(databases))


@contextmanager
def _hold_checkpoint_run_mutex(
    program_ids: tuple[str, ...],
    programs_root: Path,
) -> Iterator[tuple[LeaseRenewalHeartbeat, ...]]:
    owner = f"recovery-checkpoint:{uuid.uuid4().hex[:12]}"
    handles = []
    heartbeats: list[LeaseRenewalHeartbeat] = []
    try:
        for program_id in program_ids:
            handle = acquire_lease(
                program_id,
                owner,
                mutation_domain=GATHER_MUTATION_DOMAIN,
                ttl_seconds=600,
                programs_root=programs_root,
            )
            handles.append(handle)
            heartbeat = LeaseRenewalHeartbeat(
                handle,
                programs_root=programs_root,
                interval_seconds=120.0,
            )
            heartbeat.start()
            heartbeats.append(heartbeat)
        yield tuple(heartbeats)
    except LeaseHeldByAnotherOwner as error:
        raise StateError(
            f"Recovery checkpoint run mutex is held for '{error.holder}' until "
            f"{error.expires_at.isoformat()}."
        ) from error
    finally:
        for heartbeat in reversed(heartbeats):
            heartbeat.stop()
        for handle in reversed(handles):
            release_lease(handle, programs_root=programs_root)


def _recovery_program_watermarks(
    source_root: Path,
    program_ids: tuple[str, ...],
) -> list[dict[str, Any]]:
    programs_root = source_root / "programs"
    result: list[dict[str, Any]] = []
    for program_id in program_ids:
        program_root = programs_root / program_id
        try:
            latest_run = resolve_latest_committed_manifest(
                program_id,
                programs_root=programs_root,
            )
        except (OSError, TypeError, ValueError) as error:
            raise StateError(
                f"Recovery checkpoint cannot resolve the latest run for '{program_id}'."
            ) from error
        ledger_tails = _jsonl_tail_records(program_root / "ledger" / "events", source_root)
        result.append(
            {
                "program_id": program_id,
                "last_run_id": latest_run.run_id if latest_run is not None else None,
                "last_run_manifest_hash": (
                    latest_run.manifest_hash if latest_run is not None else None
                ),
                "confirmed_snapshot_count": sum(
                    1
                    for path in (program_root / "archive").rglob("issue_*.snapshot.json")
                    if path.is_file()
                ),
                "ledger_tail": ledger_tails[-1] if ledger_tails else None,
                "journal_tails": _jsonl_tail_records(program_root / "journal", source_root),
            }
        )
    return result


def _jsonl_tail_records(root: Path, source_root: Path) -> list[dict[str, Any]]:
    if not root.exists():
        return []
    records = []
    for path in sorted(root.rglob("*.jsonl")):
        if not path.is_file():
            continue
        line_count = 0
        last_line = b""
        try:
            with path.open("rb") as handle:
                for line in handle:
                    line_count += 1
                    if line.strip():
                        last_line = line
        except OSError as error:
            raise StateError(f"Recovery checkpoint journal tail is unreadable: {path}") from error
        records.append(
            {
                "relative_path": path.relative_to(source_root).as_posix(),
                "line_count": line_count,
                "last_line_sha256": (
                    f"sha256:{hashlib.sha256(last_line).hexdigest()}" if last_line else None
                ),
            }
        )
    return records


def _recovery_database_records(
    root: Path,
    backup_manifest: dict[str, Any],
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for entry in backup_manifest["files"]:
        relative_path = str(entry["relative_path"])
        path = root / Path(relative_path)
        if path.suffix.lower() not in SQLITE_BACKUP_SUFFIXES:
            continue
        _assert_sqlite_integrity(path)
        records.append(
            {
                "relative_path": relative_path,
                "sha256": str(entry["sha256"]),
                "user_version": _sqlite_schema_version(path),
                "integrity_check": "ok",
            }
        )
    return records


def _assert_sqlite_integrity(path: Path) -> None:
    try:
        with open_program_db(path, read_only=True) as connection:
            rows = connection.execute("PRAGMA integrity_check").fetchall()
    except sqlite3.Error as error:
        raise StateError(f"Recovery checkpoint database integrity check failed: {path}") from error
    if [str(row[0]) for row in rows] != ["ok"]:
        raise StateError(f"Recovery checkpoint database integrity check failed: {path}")


def _sqlite_schema_version(path: Path) -> int:
    try:
        with open_program_db(path, read_only=True) as connection:
            row = connection.execute("PRAGMA user_version").fetchone()
    except sqlite3.Error as error:
        raise StateError(f"Backup database schema is unreadable: {path}") from error
    if row is None or type(row[0]) is not int:
        raise StateError(f"Backup database schema is invalid: {path}")
    return row[0]


def _restore_spot_check(
    checkpoint_root: Path,
    *,
    expected_program_watermarks: list[dict[str, Any]],
    expected_databases: list[dict[str, Any]],
    program_ids: tuple[str, ...],
) -> None:
    with tempfile.TemporaryDirectory(prefix="vertex-recovery-spot-check-", dir=checkpoint_root.parent) as temp_root:
        restored_root = Path(temp_root) / "restored"
        restore_repository_backup(checkpoint_root, restored_root)
        restored_watermarks = _recovery_program_watermarks(restored_root, program_ids)
        if restored_watermarks != expected_program_watermarks:
            raise StateError("Recovery checkpoint restore watermarks do not match the capture.")
        backup_manifest = _load_manifest(checkpoint_root / BACKUP_MANIFEST_NAME)
        restored_databases = _recovery_database_records(restored_root, backup_manifest)
        if restored_databases != expected_databases:
            raise StateError("Recovery checkpoint restored databases do not match the capture.")


def _checkpoint_id(root: Path) -> str:
    hashes = [
        _hash_file(root / RECOVERY_CHECKPOINT_MANIFEST_NAME),
        _hash_file(root / BACKUP_MANIFEST_NAME),
    ]
    return "sha256:" + hashlib.sha256(json.dumps(hashes, separators=(",", ":")).encode()).hexdigest()


def _path_set(value: Any, label: str) -> frozenset[str]:
    if not isinstance(value, list) or not all(isinstance(path, str) and path for path in value):
        raise StateError(f"Recovery checkpoint {label} must be a list of contained paths.")
    for path in value:
        _validate_recovery_path(path)
    if len({path.casefold() for path in value}) != len(value) or value != sorted(value):
        raise StateError(f"Recovery checkpoint {label} must be unique and sorted.")
    return frozenset(value)


def _validate_recovery_path(path: str) -> None:
    if (PureWindowsPath(path).drive or "\\" in path or path.startswith("/")
            or any(part in ("", ".", "..") for part in path.split("/"))
            or path in (BACKUP_MANIFEST_NAME, RECOVERY_CHECKPOINT_MANIFEST_NAME)):
        raise StateError(f"Recovery checkpoint path is unsafe: {path}")
    for part in path.split("/"):
        if (part.endswith((" ", ".")) or any(ord(char) < 32 or char in '<>:"|?*' for char in part)
                or part.split(".", 1)[0].upper() in _WINDOWS_RESERVED
                or (re.fullmatch(r"[^.]{1,6}~[0-9]+", part.split(".", 1)[0], re.IGNORECASE)
                    and len(part.split(".", 1)[0]) <= 8)):
            raise StateError(f"Recovery checkpoint path contains a Windows alias: {path}")


def _validate_recovery_paths(root: Path, paths: frozenset[str], *, physical: bool, tombstones: bool = False) -> None:
    names: dict[str, str] = {}
    kinds: dict[Path, str | None] = {}
    listings: dict[Path, dict[str, list[Path]]] = {}
    for path in sorted(paths):
        _validate_recovery_path(path)
        key = path.casefold()
        if key in names and names[key] != path:
            raise StateError(f"Recovery checkpoint paths collide by case: {path}")
        names[key] = path
    for path in paths:
        parts = path.split("/")
        if any("/".join(parts[:index]).casefold() in names for index in range(1, len(parts))):
            raise StateError(f"Recovery checkpoint path conflicts with a file: {path}")
        if not physical:
            continue
        current = root
        for part in parts:
            kind = _path_kind(current, kinds)
            if kind is None:
                break
            if kind != "dir":
                if tombstones:
                    break
                raise StateError(f"Recovery checkpoint path ancestor is not a directory: {path}")
            if current not in listings:
                entries: dict[str, list[Path]] = {}
                for entry in current.iterdir():
                    entries.setdefault(entry.name.casefold(), []).append(entry)
                listings[current] = entries
            matches = listings[current].get(part.casefold(), [])
            if len(matches) > 1 or (matches and matches[0].name != part):
                raise StateError(f"Recovery checkpoint path contains a case alias: {path}")
            current = current / part
            if matches:
                _path_kind(current, kinds)


def _read_recovery_checkpoint(root: Path) -> _RecoveryCheckpoint:
    _path_kind(root)
    root = root.resolve()
    recovery = _load_manifest(root / RECOVERY_CHECKPOINT_MANIFEST_NAME)
    backup = _load_manifest(root / BACKUP_MANIFEST_NAME)
    if recovery.get("schema_version") != "1.0":
        raise StateError("Unsupported recovery checkpoint schema_version.")
    if backup.get("schema_version") != "1.1":
        raise StateError("Recovery checkpoint chains require backup schema 1.1.")
    if recovery.get("backup_manifest", BACKUP_MANIFEST_NAME) != BACKUP_MANIFEST_NAME:
        raise StateError("Recovery checkpoint references an unsupported backup manifest.")
    modern = ("kind", "sequence", "parent", "capture_started_at", "change_committed_at", "recovery_point_lag_seconds")
    if "backup_manifest_sha256" not in recovery:
        if any(key in recovery for key in modern):
            raise StateError("Current recovery checkpoint backup manifest hash is required.")
    elif recovery["backup_manifest_sha256"] != _hash_file(root / BACKUP_MANIFEST_NAME):
        raise StateError("Recovery checkpoint backup manifest hash mismatch.")
    _validate_manifest(backup)
    kind = recovery.get("kind", "full")
    sequence = recovery.get("sequence", 0)
    if kind not in ("full", "incremental") or type(sequence) is not int or sequence < 0:
        raise StateError("Recovery checkpoint kind or sequence is invalid.")
    if (kind == "full" and sequence != 0) or (kind == "incremental" and sequence == 0):
        raise StateError("Recovery checkpoint sequence does not match its kind.")
    if kind == "full" and ("stored_files" in backup or "deleted_files" in backup):
        raise StateError("A full recovery checkpoint cannot contain delta fields.")
    if kind == "incremental" and ("stored_files" not in backup or "deleted_files" not in backup):
        raise StateError("An incremental recovery checkpoint is missing delta fields.")
    effective = {entry["relative_path"] for entry in backup["files"]}
    stored = _path_set(backup["stored_files"], "stored_files") if kind == "incremental" else frozenset(effective)
    deleted = _path_set(backup["deleted_files"], "deleted_files") if kind == "incremental" else frozenset()
    _validate_recovery_paths(root, frozenset(effective), physical=True)
    _validate_recovery_paths(root, frozenset(path for path in deleted if path.casefold() not in
                                              {item.casefold() for item in effective}),
                              physical=True, tombstones=True)
    if not stored.issubset(effective) or deleted & effective or stored & deleted:
        raise StateError("Recovery checkpoint delta conflicts with its effective inventory.")
    if kind == "full" and recovery.get("parent") is not None:
        raise StateError("A full recovery checkpoint cannot have a parent.")
    if kind == "incremental":
        parent = recovery.get("parent")
        if (not isinstance(parent, dict) or not isinstance(parent.get("checkpoint_sha256"), str)
                or not parent["checkpoint_sha256"].startswith("sha256:")
                or type(parent.get("sequence")) is not int or parent["sequence"] != sequence - 1):
            raise StateError("Recovery checkpoint parent binding is invalid.")
    if not isinstance(recovery.get("program_watermarks"), list) or not isinstance(recovery.get("databases"), list):
        raise StateError("Recovery checkpoint watermarks or databases are missing.")
    if recovery.get("capture_scope") != "repository_subset" or not isinstance(recovery.get("recovery_invariants"), dict):
        raise StateError("Recovery checkpoint scope or invariants are missing.")
    if any(recovery["recovery_invariants"].get(key) != "passed" for key in (
        "backup_integrity", "database_integrity", "restore_hashes", "source_unchanged", "watermark_round_trip",
    )):
        raise StateError("Recovery checkpoint invariants did not pass.")
    if not _verify_manifest(root, backup).is_valid:
        raise StateError(f"Recovery checkpoint {kind} files failed verification.")
    return _RecoveryCheckpoint(
        root, recovery, backup, _checkpoint_id(root), sequence, kind, stored, deleted,
    )


def _validate_recovery_chain(
    checkpoints: Sequence[Path], trusted: dict[Path, _RecoveryCheckpoint] | None = None,
) -> tuple[_RecoveryCheckpoint, ...]:
    if not checkpoints:
        return ()
    result: list[_RecoveryCheckpoint] = []
    for path in checkpoints:
        checkpoint = trusted.get(path.resolve()) if trusted is not None else None
        if checkpoint is None:
            checkpoint = _read_recovery_checkpoint(path)
        if not result:
            if checkpoint.kind != "full":
                raise StateError("Recovery checkpoint chain must start with a full checkpoint.")
        else:
            parent = result[-1]
            if (checkpoint.kind != "incremental" or checkpoint.sequence != parent.sequence + 1
                    or checkpoint.recovery["parent"] != {
                        "checkpoint_sha256": parent.checkpoint_sha256, "sequence": parent.sequence,
                    }):
                raise StateError("Recovery checkpoint parent is missing, altered or reordered.")
            if _stable_recovery_scope(checkpoint.backup.get("declared_scope")) != _stable_recovery_scope(parent.backup.get("declared_scope")):
                raise StateError("Recovery checkpoint declared scope differs from its parent.")
            old = {entry["relative_path"]: entry["sha256"] for entry in parent.backup["files"]}
            new = {entry["relative_path"]: entry["sha256"] for entry in checkpoint.backup["files"]}
            if (checkpoint.deleted_files != frozenset(old.keys() - new.keys())
                    or checkpoint.stored_files != frozenset(path for path in new if old.get(path) != new[path])):
                raise StateError("Recovery checkpoint delta disagrees with its parent inventory.")
            _validate_recovery_paths(parent.root, checkpoint.deleted_files, physical=True, tombstones=True)
        result.append(checkpoint)
    return tuple(result)


def _stable_recovery_scope(scope: Any) -> Any:
    if not isinstance(scope, dict):
        return scope
    stores = scope.get("fact_reality_stores")
    if not isinstance(stores, list):
        return scope
    return {**scope, "fact_reality_stores": [
        {key: value for key, value in store.items() if key != "source_state"} if isinstance(store, dict) else store
        for store in stores
    ]}


def _verify_delta_files(root: Path, manifest: dict[str, Any]) -> None:
    if not _verify_manifest(root, manifest).is_valid:
        raise StateError("Recovery checkpoint stored delta files failed verification.")


def restore_recovery_checkpoint(
    destination_root: Path,
    *,
    checkpoints: Sequence[Path],
) -> RepositoryRecoveryRestoreResult:
    """Restore an explicitly ordered full-plus-incremental chain into an empty root."""
    started = time.perf_counter()
    _path_kind(destination_root)
    destination = destination_root.resolve()
    with _materialize_recovery_checkpoints(checkpoints, destination.parent) as materialized:
        return _restore_recovery_checkpoint(destination_root, materialized, started)


def _restore_recovery_checkpoint(
    destination_root: Path, checkpoints: Sequence[Path], started: float,
) -> RepositoryRecoveryRestoreResult:
    chain = _validate_recovery_chain(checkpoints)
    if not chain:
        raise StateError("Recovery checkpoint restore requires a full checkpoint.")
    _path_kind(destination_root)
    destination = destination_root.resolve()
    for checkpoint in chain:
        if destination.is_relative_to(checkpoint.root) or checkpoint.root.is_relative_to(destination):
            raise StateError("Recovery checkpoint restore destination overlaps its checkpoint chain.")
        source = checkpoint.recovery.get("source_root")
        if isinstance(source, str) and (destination.is_relative_to(Path(source).resolve())
                                        or Path(source).resolve().is_relative_to(destination)):
            raise StateError("Recovery checkpoint restore destination overlaps its source root.")
    preexisting = destination.exists()
    if preexisting:
        _prepare_destination_root(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        with _recovery_staging(".vertex-restore-", destination.parent) as temporary:
            stage = Path(temporary) / "restore"
            stage.mkdir()
            result = _restore_recovery_chain(stage, chain)
            _publish_recovery_stage(stage, destination)
            return RepositoryRecoveryRestoreResult(
                destination, result.file_count, result.database_count, result.checkpoint_sha256,
                time.perf_counter() - started,
            )
    finally:
        if preexisting and not destination.exists():
            destination.mkdir(parents=True, exist_ok=True)


def _restore_recovery_chain(
    destination: Path, chain: tuple[_RecoveryCheckpoint, ...],
) -> RepositoryRecoveryRestoreResult:
    effective = {entry["relative_path"]: entry["sha256"] for entry in chain[-1].backup["files"]}
    attributes: dict[str, int] = {}
    try:
        for checkpoint in chain:
            for relative in sorted(checkpoint.deleted_files):
                target = destination / relative
                if target.exists():
                    target.unlink()
                attributes.pop(relative, None)
                parent = target.parent
                while parent != destination and parent.exists() and not any(parent.iterdir()):
                    parent.rmdir()
                    parent = parent.parent
            for relative in sorted(checkpoint.stored_files):
                src = checkpoint.root / relative
                target = destination / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, target)
                mode = stat.S_IMODE(src.stat().st_mode)
                attributes[relative] = mode
                if not mode & stat.S_IWRITE:
                    target.chmod(mode | stat.S_IWRITE)
        for relative, digest in effective.items():
            if not (destination / relative).is_file() or _hash_file(destination / relative) != digest:
                raise StateError(f"Recovery checkpoint restored file checksum mismatch: {relative}")
        latest = chain[-1]
        program_ids = tuple(latest.backup["declared_scope"]["program_ids"])
        if _recovery_program_watermarks(destination, program_ids) != latest.recovery["program_watermarks"]:
            raise StateError("Recovery checkpoint restored watermarks do not match the capture.")
        if _recovery_database_records(destination, latest.backup) != latest.recovery["databases"]:
            raise StateError("Recovery checkpoint restored databases do not match the capture.")
        for relative, mode in attributes.items():
            (destination / relative).chmod(mode)
        return RepositoryRecoveryRestoreResult(
            destination, len(effective), len(latest.recovery["databases"]),
            latest.checkpoint_sha256, 0.0,
        )
    except (OSError, StateError):
        for entry in destination.iterdir():
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry, onerror=_writable_remove)
            else:
                entry.chmod(stat.S_IMODE(entry.stat().st_mode) | stat.S_IWRITE)
                entry.unlink()
        raise


def _writable_remove(function: Any, path: str, error: Any) -> None:
    os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    function(path)


def _capture_scope(source_root: Path) -> dict[str, Any]:
    programs_root = source_root / "programs"
    db_root = source_root / "vertex-db"
    for setting, expected in (("VERTEX_PROGRAMS_ROOT", programs_root), ("VERTEX_DB_PATH", db_root)):
        configured = os.environ.get(setting)
        if configured is not None and (
            not configured.strip() or not configured.isprintable()
            or not Path(configured).is_absolute() or Path(configured) != expected
        ):
            raise StateError(f"Unsupported backup authority mapping: {setting}.")
    kind = _path_kind(programs_root)
    if kind not in (None, "dir"):
        raise StateError("Backup programs mapping must be a directory.")
    programs: list[str] = []
    try:
        for entry in sorted(programs_root.iterdir()) if kind == "dir" else ():
            entry_kind = _path_kind(entry)
            if entry_kind != "dir" or entry.name.startswith("_"):
                continue
            metadata_kind = _path_kind(entry / "program.yaml")
            if metadata_kind is None:
                continue
            if metadata_kind != "file" or not is_bare_identifier(entry.name):
                raise StateError("Backup program metadata must be a regular file with a bare program identifier.")
            programs.append(entry.name)
    except OSError as error:
        raise StateError("Backup program enumeration failed.") from error
    stores = []
    for program_id in programs:
        database = get_program_reality_db_path(program_id, programs_root=programs_root)
        expected = db_root / program_id / "vertex.sqlite3"
        if database != expected:
            raise StateError("Unsupported backup database authority mapping.")
        database_kind = _path_kind(database)
        if database_kind not in (None, "file"):
            raise StateError("Backup fact/reality database must be a regular file.")
        stores.append({
            "program_id": program_id,
            "relative_path": database.relative_to(source_root).as_posix(),
            "source_state": "present" if database_kind == "file" else "absent_unassessed",
        })
    return {"kind": "repository_subset", "program_ids": programs, "fact_reality_stores": stores}


def _validate_manifest(manifest: dict[str, Any]) -> tuple[str, int | None]:
    version = manifest.get("schema_version", "1.0")
    if version not in ("1.0", "1.1"):
        raise StateError("Unsupported backup manifest schema_version.")
    files = manifest.get("files")
    if not isinstance(files, list):
        raise StateError("Backup manifest is missing a valid 'files' list.")
    paths: list[str] = []
    for entry in files:
        if not isinstance(entry, dict):
            raise StateError("Backup manifest contains an invalid file entry.")
        relative = entry.get("relative_path")
        checksum = entry.get("sha256")
        if not isinstance(relative, str) or not relative:
            raise StateError("Backup manifest contains an invalid relative_path value.")
        if not isinstance(checksum, str) or not checksum.startswith("sha256:"):
            raise StateError("Backup manifest contains an invalid checksum.")
        if version == "1.1" and (
            PureWindowsPath(relative).drive or "\\" in relative or relative.startswith("/")
            or any(part in ("", ".", "..") for part in relative.split("/"))
        ):
            raise StateError("Backup manifest paths must be contained relative paths.")
        paths.append(relative)
    if version == "1.0":
        return "legacy_unspecified", None
    if len(set(path.casefold() for path in paths)) != len(paths):
        raise StateError("Backup manifest contains duplicate file paths.")
    scope = manifest.get("declared_scope")
    if not isinstance(scope, dict) or scope.get("kind") != "repository_subset":
        raise StateError("Backup manifest requires declared_scope kind repository_subset.")
    programs = scope.get("program_ids")
    stores = scope.get("fact_reality_stores")
    if not isinstance(programs, list) or not all(
        isinstance(program, str) and is_bare_identifier(program) and not program.startswith("_")
        for program in programs
    ):
        raise StateError("Backup declared_scope requires valid program_ids.")
    if len(set(program.casefold() for program in programs)) != len(programs):
        raise StateError("Backup declared_scope contains duplicate programs.")
    captured_programs = {
        parts[1] for path in paths
        if len(parts := PurePosixPath(path).parts) == 3 and parts[0] == "programs"
        and parts[2] == "program.yaml" and not parts[1].startswith("_")
    }
    if captured_programs != set(programs) or not isinstance(stores, list) or len(stores) != len(programs):
        raise StateError("Backup declared_scope program inventory does not match captured metadata.")
    seen: set[str] = set()
    absent = 0
    for store in stores:
        if not isinstance(store, dict):
            raise StateError("Backup declared_scope contains an invalid store obligation.")
        program = store.get("program_id")
        if not isinstance(program, str) or program not in programs or program in seen:
            raise StateError("Backup declared_scope store program is missing, duplicate or unknown.")
        seen.add(program)
        expected = f"vertex-db/{program}/vertex.sqlite3"
        state = store.get("source_state")
        if store.get("relative_path") != expected or state not in ("present", "absent_unassessed"):
            raise StateError("Backup declared_scope contains an invalid canonical store obligation.")
        if (state == "present") != (expected in paths):
            raise StateError("Backup declared_scope store obligation does not match captured files.")
        absent += state == "absent_unassessed"
    return "repository_subset", absent


def verify_repository_backup(destination_root: Path) -> BackupVerificationResult:
    resolved_destination_root = destination_root.resolve()
    manifest = _load_manifest(resolved_destination_root / BACKUP_MANIFEST_NAME)
    return _verify_manifest(resolved_destination_root, manifest)


def _verify_manifest(resolved_destination_root: Path, manifest: dict[str, Any]) -> BackupVerificationResult:
    capture_scope, absent = _validate_manifest(manifest)
    missing_paths: list[str] = []
    mismatched_paths: list[str] = []
    files = manifest["files"]
    if "stored_files" in manifest:
        stored = _path_set(manifest["stored_files"], "stored_files")
        if "deleted_files" not in manifest:
            raise StateError("An incremental backup is missing deleted_files.")
        deleted = _path_set(manifest["deleted_files"], "deleted_files")
        effective = {entry["relative_path"] for entry in files}
        if not stored.issubset(effective) or deleted & effective or stored & deleted:
            raise StateError("Incremental backup delta conflicts with its effective inventory.")
        files = [entry for entry in files if entry["relative_path"] in stored]
    for entry in files:
        relative_path = entry["relative_path"]
        expected_sha = entry["sha256"]
        file_path = resolved_destination_root / Path(relative_path)
        if not file_path.exists():
            missing_paths.append(relative_path)
            continue

        if _hash_file(file_path) != expected_sha:
            mismatched_paths.append(relative_path)

    return BackupVerificationResult(
        checked_file_count=len(files),
        missing_paths=tuple(missing_paths),
        mismatched_paths=tuple(mismatched_paths),
        capture_scope=capture_scope,
        declared_scope_check=(
            "unassessed" if capture_scope == "legacy_unspecified" else
            "failed" if missing_paths or mismatched_paths else "passed"
        ),
        absent_unassessed_store_count=absent,
    )


def find_backups_referencing_paths(search_root: Path, *, relative_paths: set[str]) -> tuple[BackupReferenceHit, ...]:
    if not relative_paths:
        return ()
    resolved_search_root = search_root.resolve()
    if not resolved_search_root.exists() or not resolved_search_root.is_dir():
        return ()
    hits: list[BackupReferenceHit] = []
    for manifest_path in sorted(resolved_search_root.glob(f"**/{BACKUP_MANIFEST_NAME}")):
        payload = _load_manifest(manifest_path)
        files = payload.get("files")
        if not isinstance(files, list):
            continue
        matching = sorted(
            str(entry.get("relative_path"))
            for entry in files
            if isinstance(entry, dict) and isinstance(entry.get("relative_path"), str) and entry["relative_path"] in relative_paths
        )
        if not matching:
            continue
        hits.append(
            BackupReferenceHit(
                backup_root=manifest_path.parent,
                manifest_path=manifest_path,
                matching_paths=tuple(matching),
            )
        )
    return tuple(hits)


# WS-23: restore a backup to a destination root. Refuses unless the backup
# pre-flight verifies (no missing/mismatched files in the backup itself).
# The destination root MUST be empty (we never overwrite a live program
# tree — that would defeat the whole purpose of the restore).
def restore_repository_backup(
    backup_root: Path,
    destination_root: Path,
    *,
    skip_preflight: bool = False,
) -> RepositoryRestoreResult:
    """Restore a backup created by `create_repository_backup` to `destination_root`.

    Args:
        backup_root: the directory holding the backup (must contain
            `BACKUP_MANIFEST_NAME` + the file tree).
        destination_root: where to copy the restored files. **Must be empty.**
        skip_preflight: if True, skip the verify step. ONLY for the clean-machine
            drill where the operator has independently verified; defaults to False
            so a corrupt backup cannot be silently restored.

    Raises:
        StateError if the backup doesn't verify, the destination isn't empty,
        or any restore copy fails.
    """
    resolved_backup_root = backup_root.resolve()
    resolved_destination_root = destination_root.resolve()
    manifest = _load_manifest(resolved_backup_root / BACKUP_MANIFEST_NAME)
    capture_scope, absent = _validate_manifest(manifest)
    if "stored_files" in manifest:
        raise StateError("An incremental checkpoint cannot be restored as a standalone repository backup.")
    files = manifest["files"]

    if not skip_preflight:
        verify_result = _verify_manifest(resolved_backup_root, manifest)
        if not verify_result.is_valid:
            details = []
            if verify_result.missing_paths:
                details.append(f"missing={list(verify_result.missing_paths[:3])}")
            if verify_result.mismatched_paths:
                details.append(f"mismatched={list(verify_result.mismatched_paths[:3])}")
            raise StateError(
                f"Backup pre-flight failed; restore refused: {'; '.join(details)}"
            )

    # Refuse to restore into a non-empty destination. This is the safety
    # guarantee: a restore is a *recovery* operation, not a merge.
    if resolved_destination_root.exists():
        if not resolved_destination_root.is_dir():
            raise StateError(
                f"Restore destination must be a directory: {resolved_destination_root}"
            )
        if any(resolved_destination_root.iterdir()):
            raise StateError(
                f"Restore destination must be empty: {resolved_destination_root}"
            )
    resolved_destination_root.mkdir(parents=True, exist_ok=True)

    restored_count = 0
    for entry in files:
        relative_path = entry["relative_path"]
        source_file = resolved_backup_root / Path(relative_path)
        if not source_file.exists():
            raise StateError(
                f"Backup manifest references missing file: {relative_path}"
            )
        destination_file = resolved_destination_root / Path(relative_path)
        try:
            destination_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_file, destination_file)
        except OSError as error:
            raise StateError(f"Restore file copy failed: {relative_path}") from error
        if not skip_preflight:
            try:
                restored_sha = _hash_file(destination_file)
            except OSError as error:
                raise StateError(f"Restore file integrity read failed: {relative_path}") from error
            if restored_sha != entry["sha256"]:
                raise StateError(f"Restore file checksum mismatch: {relative_path}")
        restored_count += 1

    return RepositoryRestoreResult(
        source_backup_root=resolved_backup_root,
        destination_root=resolved_destination_root,
        file_count=restored_count,
        preflight_verified=not skip_preflight,
        manifest_path=resolved_backup_root / BACKUP_MANIFEST_NAME,
        capture_scope=capture_scope,
        declared_scope_check="not_checked" if skip_preflight else verify_result.declared_scope_check,
        absent_unassessed_store_count=absent,
    )


def _prepare_destination_root(destination_root: Path) -> None:
    if destination_root.exists() and not destination_root.is_dir():
        raise StateError(f"Backup destination must be a directory: {destination_root}")
    if destination_root.exists() and any(destination_root.iterdir()):
        raise StateError(f"Backup destination must be empty: {destination_root}")
    destination_root.mkdir(parents=True, exist_ok=True)


def _iter_files(root: Path) -> tuple[Path, ...]:
    files: list[Path] = []

    def visit(directory: Path) -> None:
        try:
            entries = sorted(directory.iterdir())
        except OSError as error:
            raise StateError(f"Backup scope enumeration failed: {directory}") from error
        for path in entries:
            kind = _path_kind(path)
            if kind == "dir":
                visit(path)
            elif kind == "file":
                files.append(path)
            else:
                raise StateError(f"Backup scope entry disappeared during enumeration: {path}")

    visit(root)
    return tuple(files)


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(65536)
            if not chunk:
                break
            digest.update(chunk)
    return f"sha256:{digest.hexdigest()}"


def _unique_manifest_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise StateError("Backup manifest contains duplicate JSON properties.")
        result[key] = value
    return result


def _load_manifest(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise StateError(f"Backup manifest was not found: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_manifest_object)
    except json.JSONDecodeError as error:
        raise StateError(f"Backup manifest is not valid JSON: {path}") from error
    if not isinstance(payload, dict):
        raise StateError("Backup manifest must be a JSON object.")
    return payload


def _write_atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    with temp_path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp_path, path)