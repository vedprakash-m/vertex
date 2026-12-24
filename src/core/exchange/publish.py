from __future__ import annotations

import errno
import hashlib
import os
import re
import stat
import time
import uuid
from collections.abc import Callable, Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

import portalocker
import yaml

from src.core.exchange.requests import is_complete_answer, kind_rule
from src.core.yaml_utils import UniqueKeySafeLoader


@dataclass(frozen=True, slots=True)
class ExchangeConfig:
    sync: bool
    root: Path | None


@dataclass(frozen=True, slots=True)
class PublishItem:
    request_id: str
    kind: str
    request_sha256: str
    target_name: str
    data: bytes
    sha256: str


class PublishStatus(str, Enum):
    WRITTEN = "written"
    PRESENT = "present"
    REFUSED = "refused"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class PublishResult:
    target_name: str
    status: PublishStatus
    detail: str


class RootRefused(ValueError):
    pass


class _MissingPath(RootRefused, FileNotFoundError):
    pass


class _UnavailablePath(RootRefused, OSError):
    pass


class LockBusy(RuntimeError):
    pass


def load_config(path: Path) -> ExchangeConfig:
    try:
        with path.open(encoding="utf-8") as handle:
            document = yaml.load(handle, Loader=UniqueKeySafeLoader)
    except (OSError, UnicodeError, yaml.YAMLError):
        return ExchangeConfig(False, None)
    if not isinstance(document, dict):
        return ExchangeConfig(False, None)
    sync = document.get("sync")
    if isinstance(sync, str):
        sync = {"on": True, "off": False}.get(sync.lower())
    if not isinstance(sync, bool):
        return ExchangeConfig(False, None)
    root = document.get("root")
    if not isinstance(root, str) or not root.strip():
        return ExchangeConfig(False, None)
    return ExchangeConfig(sync, Path(root))


def _absolute(path: Path) -> Path:
    return path if path.is_absolute() else Path.cwd() / path


def _normalized(path: Path) -> Path:
    return Path(os.path.abspath(path))


def _inside(path: Path, parent: Path) -> bool:
    try:
        Path(os.path.normcase(path)).relative_to(Path(os.path.normcase(parent)))
        return True
    except ValueError:
        return False


def _cloud_tag(tag: int) -> bool:
    return tag in (0x9000001A, 0x9000001B) or (tag & 0xFFFF0FFF) == 0x9000001A


def _metadata(path: Path) -> os.stat_result | None:
    try:
        result = path.lstat()
    except FileNotFoundError:
        return None
    except OSError as error:
        raise _UnavailablePath("Exchange path metadata cannot be read.") from error
    reparse = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    if stat.S_ISLNK(result.st_mode) or (
        getattr(result, "st_file_attributes", 0) & reparse
        and not _cloud_tag(getattr(result, "st_reparse_tag", 0))
    ):
        raise RootRefused("Exchange paths cannot traverse links or reparse points.")
    return result


def _components(path: Path, boundary: Path, *, missing: bool = False) -> None:
    current = boundary
    boundary_metadata = _metadata(current)
    if boundary_metadata is not None and not stat.S_ISDIR(boundary_metadata.st_mode):
        raise RootRefused("Exchange path ancestors must be directories.")
    if boundary_metadata is None and not missing:
        raise _MissingPath("Exchange path ancestor is missing.")
    remaining = path.relative_to(boundary).parts
    for index, part in enumerate(remaining):
        current = current / part
        metadata = _metadata(current)
        if metadata is None:
            if not missing:
                raise _MissingPath("Exchange path ancestor is missing.")
            continue
        if index != len(remaining) - 1 and not stat.S_ISDIR(metadata.st_mode):
            raise RootRefused("Exchange path ancestors must be directories.")


def _boundary(path: Path) -> Path:
    for parent in (*reversed(path.parents), path):
        if parent.name.casefold() == "onedrive":
            return parent
    raise RootRefused("Exchange root must be under OneDrive.")


def _original_components(path: Path, boundary: Path) -> None:
    # Preserve '..' while checking originals, so a redirect cannot be hidden by normalization.
    current = boundary
    _metadata(boundary)
    remaining = path.relative_to(boundary).parts
    for index, part in enumerate(remaining):
        current = current / part
        metadata = _metadata(current)
        if index != len(remaining) - 1 and metadata is not None and not stat.S_ISDIR(metadata.st_mode):
            raise RootRefused("Exchange path ancestors must be directories.")


def resolve_root(configured: Path, *, home: Path) -> Path:
    original = _absolute(configured)
    normalized = _normalized(original)
    home_boundary = _normalized(_absolute(home) / "OneDrive")
    if normalized.name.casefold() != "vertex-link" or not _inside(normalized, home_boundary):
        raise RootRefused("Exchange root must end in vertex-link under the profile OneDrive.")
    boundary = _boundary(original)
    _original_components(original, boundary)
    _components(normalized, _boundary(normalized), missing=True)
    try:
        resolved = Path(os.path.realpath(original))
        resolved_home = Path(os.path.realpath(home_boundary))
    except (OSError, ValueError) as error:
        raise RootRefused("Exchange root cannot be resolved.") from error
    if not _inside(_normalized(resolved), _normalized(resolved_home)):
        raise RootRefused("Exchange root escapes the profile OneDrive.")
    return resolved


def guard_path(root: Path, path: Path, *, allow_missing_leaf: bool = False) -> Path:
    root_original = _absolute(root)
    root_normal = _normalized(root_original)
    if root_normal.name.casefold() != "vertex-link":
        raise RootRefused("Exchange root must end in vertex-link.")
    boundary = _boundary(root_original)
    _original_components(root_original, boundary)
    _components(root_normal, _boundary(root_normal))
    original = _absolute(path) if path.is_absolute() else root_original / path
    normalized = _normalized(original)
    if not _inside(normalized, root_normal):
        raise RootRefused("Exchange path escapes its root.")
    _original_components(original, boundary)
    _components(normalized, boundary, missing=True)
    if not allow_missing_leaf:
        if _metadata(normalized) is None:
            raise _MissingPath("Exchange path is missing.")
    else:
        parent = normalized.parent
        if not _inside(parent, root_normal) or _metadata(parent) is None:
            raise _MissingPath("Exchange path parent is missing.")
    try:
        resolved = _normalized(Path(os.path.realpath(original)))
        resolved_root = _normalized(Path(os.path.realpath(root_original)))
        resolved_boundary = _normalized(Path(os.path.realpath(boundary)))
    except (OSError, ValueError) as error:
        raise _UnavailablePath("Exchange path cannot be resolved.") from error
    if not _inside(resolved_root, resolved_boundary) or not _inside(resolved, resolved_root):
        raise RootRefused("Exchange path escapes its root.")
    return normalized


def guard_work_map(root: Path) -> Path:
    root_path = guard_path(root, root)
    candidate = root_path.parent / "work-map.yaml"
    _original_components(candidate, _boundary(root_path))
    _components(candidate, _boundary(root_path))
    metadata = _metadata(candidate)
    if metadata is None or not stat.S_ISREG(metadata.st_mode):
        raise RootRefused("Exchange work map is missing or not a file.")
    try:
        resolved = _normalized(Path(os.path.realpath(candidate)))
        if resolved != _normalized(candidate):
            raise RootRefused("Exchange work map escapes its parent.")
    except (OSError, ValueError) as error:
        raise RootRefused("Exchange work map cannot be resolved.") from error
    return candidate


@contextmanager
def _locked(state_dir: Path) -> Iterator[None]:
    state_dir.mkdir(parents=True, exist_ok=True)
    with (state_dir / "exchange.lock").open("a+", encoding="utf-8") as handle:
        try:
            portalocker.lock(handle, portalocker.LOCK_EX | portalocker.LOCK_NB)
        except portalocker.exceptions.LockException as error:
            raise LockBusy("Another exchange refresh is active.") from error
        try:
            yield
        finally:
            portalocker.unlock(handle)


def exchange_lock(state_dir: Path) -> AbstractContextManager[None]:
    return _locked(state_dir)


def _target(item: PublishItem) -> Path | None:
    if not re.fullmatch(r"REQ-[0-9]{8}-[0-9]{2}", item.request_id):
        return None
    if item.target_name in (f"answers/{item.request_id}.md", f"answers\\{item.request_id}.md"):
        return Path("answers") / f"{item.request_id}.md"
    rolling = kind_rule(item.kind).rolling_name
    if rolling is not None and item.target_name == rolling:
        return Path(rolling)
    return None


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_target(target: Path) -> bytes | None:
    try:
        return target.read_bytes()
    except FileNotFoundError:
        return None


def _is_lock(error: OSError) -> bool:
    return isinstance(error, PermissionError) or error.errno in {
        errno.EACCES, errno.EBUSY, errno.EAGAIN, errno.EWOULDBLOCK,
    } or getattr(error, "winerror", None) in (5, 32, 33)


def _same_file(path: Path, identity: os.stat_result) -> bool:
    metadata = _metadata(path)
    return metadata is not None and (metadata.st_dev, metadata.st_ino) == (identity.st_dev, identity.st_ino)


def _verified_temp(root: Path, temp: Path, identity: os.stat_result, planned_hash: str) -> bool:
    guard_path(root, temp)
    if not _same_file(temp, identity):
        return False
    try:
        return _digest(temp.read_bytes()) == planned_hash
    except OSError:
        return False


def _cleanup(temp: Path, identity: os.stat_result) -> None:
    try:
        if _same_file(temp, identity):
            temp.unlink()
    except (OSError, RootRefused):
        pass


def _rename(source: Path, target: Path, *, replace: bool) -> None:
    if replace:
        os.replace(source, target)
    else:
        os.rename(source, target)


def _publish(
    root: Path, item: PublishItem, relative: Path, known_hashes: Mapping[str, frozenset[str]],
    recheck: Callable[[PublishItem], bool],
) -> PublishResult:
    answer = relative.parent == Path("answers")
    parent = root / relative.parent
    temp_parent = root / "answers"
    if answer:
        guard_path(root, temp_parent, allow_missing_leaf=True)
        if _metadata(temp_parent) is None:
            if not recheck(item):
                return PublishResult(item.target_name, PublishStatus.REFUSED, "Exchange recheck refused the target.")
            try:
                temp_parent.mkdir()
            except FileExistsError:
                pass
        guard_path(root, temp_parent)
    target = guard_path(root, parent / relative.name, allow_missing_leaf=True)
    if not target.parent.is_dir():
        raise RootRefused("Exchange target parent is missing.")
    metadata = _metadata(target)
    if metadata is not None and not stat.S_ISREG(metadata.st_mode):
        raise RootRefused("Exchange target is not a file.")
    current = _read_target(target)
    if current is not None and _digest(current) == item.sha256:
        if not recheck(item):
            return PublishResult(item.target_name, PublishStatus.REFUSED, "Exchange recheck refused the target.")
        verified = _read_target(guard_path(root, target))
        if verified is None or _digest(verified) != item.sha256:
            return PublishResult(item.target_name, PublishStatus.REFUSED, "Exchange target changed.")
        return PublishResult(item.target_name, PublishStatus.PRESENT, "Target already has the intended hash.")
    if answer and current is not None and (
        _digest(current) not in known_hashes.get(item.target_name, frozenset())
        or is_complete_answer(f"{item.request_id}.md", current)
    ):
        return PublishResult(item.target_name, PublishStatus.REFUSED, "Existing answer is not an owned incomplete target.")
    replace = not answer or current is not None
    temp = temp_parent / f".{target.name}.{uuid.uuid4().hex}.tmp"
    if not recheck(item):
        return PublishResult(item.target_name, PublishStatus.REFUSED, "Exchange recheck refused the target.")
    if not answer:
        guard_path(root, temp_parent, allow_missing_leaf=True)
        if _metadata(temp_parent) is None:
            try:
                temp_parent.mkdir()
            except FileExistsError:
                pass
        guard_path(root, temp_parent)
    temp = guard_path(root, temp, allow_missing_leaf=True)
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    identity = os.fstat(fd)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(item.data)
            handle.flush()
            os.fsync(handle.fileno())
        guard_path(root, temp)
        attempt = 0
        while True:
            if not recheck(item):
                return PublishResult(item.target_name, PublishStatus.REFUSED, "Exchange recheck refused the target.")
            if not _verified_temp(root, temp, identity, item.sha256):
                return PublishResult(item.target_name, PublishStatus.REFUSED, "Exchange temporary file changed.")
            guard_path(root, target, allow_missing_leaf=True)
            current = _read_target(target)
            if answer and current is not None:
                if _digest(current) == item.sha256:
                    return PublishResult(item.target_name, PublishStatus.PRESENT, "Target already has the intended hash.")
                if _digest(current) not in known_hashes.get(item.target_name, frozenset()) or is_complete_answer(f"{item.request_id}.md", current):
                    return PublishResult(item.target_name, PublishStatus.REFUSED, "Existing answer is not an owned incomplete target.")
                replace = True
            if answer and current is None:
                replace = False
            try:
                _rename(temp, target, replace=replace)
            except OSError as error:
                if isinstance(error, FileExistsError):
                    if not recheck(item):
                        return PublishResult(item.target_name, PublishStatus.REFUSED, "Exchange recheck refused the target.")
                    current = _read_target(guard_path(root, target, allow_missing_leaf=True))
                    if current is not None and _digest(current) == item.sha256:
                        return PublishResult(item.target_name, PublishStatus.PRESENT, "Target already has the intended hash.")
                    return PublishResult(item.target_name, PublishStatus.REFUSED, "Exchange target already exists.")
                if not _is_lock(error) or attempt == 2:
                    raise
                time.sleep((0.1, 0.25)[attempt])
                attempt += 1
            else:
                published = _read_target(guard_path(root, target))
                if published is None or _digest(published) != item.sha256:
                    return PublishResult(item.target_name, PublishStatus.FAILED, "Exchange read-back hash did not match.")
                return PublishResult(item.target_name, PublishStatus.WRITTEN, "Target written and verified.")
    finally:
        _cleanup(temp, identity)


def publish(
    root: Path, items: tuple[PublishItem, ...], *, known_hashes: Mapping[str, frozenset[str]],
    recheck: Callable[[PublishItem], bool],
) -> tuple[PublishResult, ...]:
    results: list[PublishResult] = []
    for item in items:
        relative = _target(item)
        if relative is None or _digest(item.data) != item.sha256:
            result = PublishResult(item.target_name, PublishStatus.REFUSED, "Invalid exchange target or data hash.")
        else:
            try:
                result = _publish(guard_path(root, root), item, relative, known_hashes, recheck)
            except RootRefused as error:
                result = PublishResult(item.target_name, PublishStatus.REFUSED, str(error))
            except OSError as error:
                result = PublishResult(item.target_name, PublishStatus.FAILED, f"Exchange publication failed: {error}")
        results.append(result)
        if result.status in (PublishStatus.REFUSED, PublishStatus.FAILED):
            break
    return tuple(results)
