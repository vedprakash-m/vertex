from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Any, ContextManager, Mapping
from uuid import uuid4

import yaml

from src.core.archive_store import (
    _promote_directory_with_rollback,
    _rollback_promotions,
    _to_jsonable,
    _write_atomic_bytes,
    _write_atomic_json,
)
from src.core.ledger.source_refs import OperatorAssertionRef
from src.core.magazine.renderer import render_issue
from src.core.magazine.store import load_edition, load_plan, resolve_issue
from src.core.workspace_lease import (
    acquire_lease,
    cooperative_capture_fence,
    LeaseHandle,
    release_lease,
)

if TYPE_CHECKING:
    from src.core.magazine.models import PagePin, RenderArtifacts, ResolvedIssue
    from src.core.magazine.packets import Attestation, Packet


_PROGRAM_ID = re.compile(r"^[a-z][a-z0-9_]{1,39}$")
_EDITION_ID = _PROGRAM_ID
_ITEM_ID = re.compile(r"^itm-[a-z0-9-]{1,60}$")
_MUTATION_DOMAIN = "magazine_archive"


@dataclass(frozen=True, slots=True)
class ReleaseBinding:
    render_digest: str
    page_pin: PagePin
    draft_observation_id: str
    page_version: str
    audience_id: str
    approval_id: str


@dataclass(frozen=True, slots=True)
class ConfirmReleaseRequest:
    program_id: str
    edition_id: str
    issue: int
    binding: ReleaseBinding
    artifacts: RenderArtifacts
    packets: tuple[Packet, ...]
    attestations: tuple[Attestation, ...]
    publisher_approval: Any
    correction_of: int | None


@dataclass(frozen=True, slots=True)
class WithdrawReleaseRequest:
    program_id: str
    edition_id: str
    issue: int
    arev: int
    reason: str
    recorded: OperatorAssertionRef


@dataclass(frozen=True, slots=True)
class ArchiveRevision:
    edition_id: str
    issue: int
    arev: int
    path: Path
    archive_digest: str


@dataclass(frozen=True, slots=True)
class ArchiveConfirmation:
    created: bool
    revision: ArchiveRevision
    archive_digest: str


@dataclass(frozen=True, slots=True)
class ArchiveWithdrawal:
    arev: int
    tombstone_path: Path
    removed_archive_digest: str


@dataclass(frozen=True, slots=True)
class ArchiveTombstone:
    schema_version: str
    state: str
    withdrawn_at: datetime
    recorded: OperatorAssertionRef
    reason: str
    removed_archive_digest: str


def confirm_release(
    request: ConfirmReleaseRequest,
    *,
    workspace_root: Path,
    programs_root: Path,
) -> ArchiveConfirmation:
    mode = getattr(request.artifacts, "render_mode", None)
    if isinstance(mode, Enum):
        mode = mode.value
    if str(mode) == "reference_comparison":
        raise ValueError("reference_comparison artifacts cannot confirm a release")
    if request.binding.render_digest != request.artifacts.manifest.render_digest:
        raise ValueError("release binding render digest differs from the render manifest")
    if (
        request.artifacts.edition_id != request.edition_id
        or request.artifacts.issue != request.issue
    ):
        raise ValueError("release artifacts differ from the requested edition or issue")
    issue_root = _issue_archive_root(
        request.program_id,
        request.edition_id,
        request.issue,
        workspace_root=workspace_root,
        programs_root=programs_root,
    )
    with _lease(request.program_id, programs_root):
        for arev in _revision_numbers(issue_root):
            revision = load_release(
                programs_root / request.program_id,
                request.edition_id,
                request.issue,
                arev,
            )
            if revision is None or not verify_release(revision):
                continue
            manifest = _read_manifest(revision.path)
            if manifest.get("binding") == _to_jsonable(request.binding):
                return ArchiveConfirmation(False, revision, revision.archive_digest)

        arev = max(_revision_numbers(issue_root), default=0) + 1
        final = issue_root / f"arev_{arev}"
        staging = issue_root / f".staging-{arev}-{uuid4().hex}"
        rollback_root = staging / ".rollback"
        staging.mkdir(parents=True, exist_ok=False)
        rollback_entries: list[Any] = []
        try:
            _write_revision(
                staging,
                request,
                program_root=programs_root / request.program_id,
            )
            archive_digest = _read_manifest(staging)["archive_digest"]
            _promote_directory_with_rollback(
                staging,
                final,
                rollback_root,
                rollback_entries,
            )
        except BaseException:
            _rollback_promotions(rollback_entries)
            shutil.rmtree(staging, ignore_errors=True)
            raise
        shutil.rmtree(final / ".rollback", ignore_errors=True)
        revision = ArchiveRevision(
            edition_id=request.edition_id,
            issue=request.issue,
            arev=arev,
            path=final,
            archive_digest=str(archive_digest),
        )
        return ArchiveConfirmation(True, revision, revision.archive_digest)


def withdraw_release(
    request: WithdrawReleaseRequest,
    *,
    workspace_root: Path,
    programs_root: Path,
) -> ArchiveWithdrawal:
    if not request.reason.strip():
        raise ValueError("withdrawal reason is required")
    issue_root = _issue_archive_root(
        request.program_id,
        request.edition_id,
        request.issue,
        workspace_root=workspace_root,
        programs_root=programs_root,
    )
    revision_path = issue_root / f"arev_{request.arev}"
    with _lease(request.program_id, programs_root):
        revision = load_release(
            programs_root / request.program_id,
            request.edition_id,
            request.issue,
            request.arev,
        )
        if revision is None:
            raise ValueError(f"archive revision arev_{request.arev} does not exist")
        if (revision_path / "tombstone.json").exists():
            raise ValueError(f"archive revision arev_{request.arev} is withdrawn")
        if not verify_release(revision):
            raise ValueError(f"archive revision arev_{request.arev} is corrupt")

        tombstone = ArchiveTombstone(
            schema_version="1.0",
            state="withdrawn",
            withdrawn_at=datetime.now(timezone.utc),
            recorded=_to_jsonable(request.recorded),
            reason=request.reason,
            removed_archive_digest=revision.archive_digest,
        )
        staging = issue_root / f".withdraw-{request.arev}-{uuid4().hex}"
        rollback_root = staging / ".rollback"
        staging.mkdir(parents=True, exist_ok=False)
        _write_atomic_json(staging / "tombstone.json", _to_jsonable(tombstone))
        rollback_entries: list[Any] = []
        try:
            _promote_directory_with_rollback(
                staging,
                revision_path,
                rollback_root,
                rollback_entries,
            )
        except BaseException:
            _rollback_promotions(rollback_entries)
            shutil.rmtree(staging, ignore_errors=True)
            raise
        shutil.rmtree(revision_path / ".rollback", ignore_errors=True)
    return ArchiveWithdrawal(
        arev=request.arev,
        tombstone_path=revision_path / "tombstone.json",
        removed_archive_digest=revision.archive_digest,
    )


def load_release(
    program_root: Path,
    edition_id: str,
    issue: int,
    arev: int,
) -> ArchiveRevision | None:
    if not _EDITION_ID.fullmatch(edition_id) or issue <= 0 or arev <= 0:
        raise ValueError("invalid archive revision identity")
    path = (
        program_root
        / "magazine"
        / "archive"
        / edition_id
        / f"issue_{issue:03d}"
        / f"arev_{arev}"
    )
    if not path.is_dir():
        return None
    try:
        payload = _read_manifest(path)
    except (OSError, ValueError, TypeError, json.JSONDecodeError, KeyError):
        return ArchiveRevision(
            edition_id=edition_id,
            issue=issue,
            arev=arev,
            path=path,
            archive_digest="",
        )
    return ArchiveRevision(
        edition_id=edition_id,
        issue=issue,
        arev=arev,
        path=path,
        archive_digest=str(payload["archive_digest"]),
    )


def verify_release(revision: ArchiveRevision) -> bool:
    path = revision.path
    tombstone_path = path / "tombstone.json"
    if tombstone_path.exists():
        return False
    try:
        manifest = _read_manifest(path)
        expected_files = manifest["files"]
        if not isinstance(expected_files, dict) or not expected_files:
            return False
        expected_paths = {_safe_relative(path, relative) for relative in expected_files}
        actual_paths = {
            item
            for item in path.rglob("*")
            if item.is_file() and item.name != "manifest.json"
        }
        if actual_paths != expected_paths:
            return False
        for relative, digest in expected_files.items():
            file_path = _safe_relative(path, str(relative))
            if _sha256(file_path.read_bytes()) != str(digest):
                return False
        archive_digest = manifest.pop("archive_digest")
        return (
            revision.archive_digest == str(archive_digest)
            and _sha256(_canonical_json(manifest)) == str(archive_digest)
        )
    except (OSError, ValueError, TypeError, json.JSONDecodeError, KeyError):
        return False


def replay_release(revision: ArchiveRevision) -> RenderArtifacts:
    if (revision.path / "tombstone.json").exists():
        raise ValueError("archive revision is withdrawn")
    if not verify_release(revision):
        raise ValueError("archive revision is corrupt")
    manifest = _read_manifest(revision.path)
    input_root = revision.path / "inputs"
    with TemporaryDirectory(prefix="vertex-magazine-replay-") as temporary:
        program_root = Path(temporary) / str(manifest["program_id"])
        edition_id = str(manifest["render"]["edition_id"])
        issue_number = int(manifest["render"]["issue"])
        magazine_root = program_root / "magazine"
        edition_root = magazine_root / "editions" / edition_id
        issue_root = edition_root / "issues" / f"issue_{issue_number:03d}"
        for relative, destination in (
            ("edition.yaml", edition_root / "edition.yaml"),
            ("plan.yaml", issue_root / "plan.yaml"),
            ("people_directory.yaml", program_root / "people_directory.yaml"),
        ):
            _copy_replay_input(input_root / relative, destination)
        for source in sorted((input_root / "items").rglob("*")):
            if source.is_file():
                destination = (
                    magazine_root
                    / "items"
                    / source.relative_to(input_root / "items")
                )
                _copy_replay_input(source, destination)
        edition = load_edition(program_root, edition_id)
        plan = load_plan(program_root, edition_id, issue_number)
        replayed = render_issue(
            resolve_issue(program_root, edition, plan),
            (),
            str(manifest["renderer_version"]),
        )
    expected = {
        "canvas_json": (revision.path / "canvas.json").read_bytes(),
        "payload_json": (revision.path / "payload.json").read_bytes(),
        "preview_html": (revision.path / "preview.html").read_text(encoding="utf-8"),
        "expected_json": (revision.path / "expected.json").read_bytes(),
    }
    for name, archived in expected.items():
        if getattr(replayed, name) != archived:
            raise ValueError(f"archive replay differs for {name}")
    return replayed


def is_confirmed(render_digest: str, *, edition_root: Path, issue: int) -> bool:
    if issue <= 0 or not edition_root.is_absolute():
        raise ValueError("invalid edition root or issue")
    edition_id = edition_root.name
    program_root = edition_root.parent.parent.parent
    for arev in _revision_numbers(
        program_root / "magazine" / "archive" / edition_id / f"issue_{issue:03d}"
    ):
        revision = load_release(program_root, edition_id, issue, arev)
        if revision is None or not verify_release(revision):
            continue
        if str(_read_manifest(revision.path).get("binding", {}).get("render_digest")) == render_digest:
            return True
    return False


def _write_revision(
    root: Path,
    request: ConfirmReleaseRequest,
    *,
    program_root: Path,
) -> None:
    artifacts = {
        "canvas.json": _require_bytes(request.artifacts, "canvas_json"),
        "payload.json": _require_bytes(request.artifacts, "payload_json"),
        "preview.html": _require_bytes(request.artifacts, "preview_html"),
        "expected.json": _require_bytes(request.artifacts, "expected_json"),
    }
    for relative, content in artifacts.items():
        _write_atomic_bytes(root / relative, content)

    inputs = _archive_inputs(program_root, request)
    for relative, content in inputs.items():
        destination = _safe_relative(root / "inputs", str(relative), base=root / "inputs")
        _write_atomic_bytes(destination, _as_bytes(content))

    render_manifest = request.artifacts.manifest
    manifest: dict[str, Any] = {
        "schema_version": "1.0",
        "program_id": request.program_id,
        "binding": _to_jsonable(request.binding),
        "render": {
            "schema_version": request.artifacts.schema_version,
            "edition_id": request.artifacts.edition_id,
            "issue": request.artifacts.issue,
            "revision": request.artifacts.revision,
            "render_mode": _to_jsonable(request.artifacts.render_mode),
            "manifest": _to_jsonable(render_manifest),
        },
        "renderer_version": render_manifest.renderer_version,
        "ado_revisions": _ado_revisions(request.packets),
        "packet_ids": _identifiers(request.packets, "packet_id"),
        "attestation_ids": _identifiers(request.attestations, "packet_id"),
        "correction_of": request.correction_of,
        "publisher_approval": _to_jsonable(request.publisher_approval),
        "files": {
            path.relative_to(root).as_posix(): _sha256(path.read_bytes())
            for path in sorted(root.rglob("*"))
            if path.is_file()
        },
    }
    manifest["archive_digest"] = _sha256(_canonical_json(manifest))
    _write_atomic_json(root / "manifest.json", manifest)


def _archive_inputs(
    program_root: Path,
    request: ConfirmReleaseRequest,
) -> dict[str, bytes]:
    magazine_root = program_root / "magazine"
    edition_root = magazine_root / "editions" / request.edition_id
    issue_root = edition_root / "issues" / f"issue_{request.issue:03d}"
    inputs = {
        "edition.yaml": (edition_root / "edition.yaml").read_bytes(),
        "plan.yaml": (issue_root / "plan.yaml").read_bytes(),
    }
    registry_rows = []
    resolved_issue = _resolve_archive_issue(program_root, request)
    for packet in request.packets:
        item_id = str(_field(packet, "item_id") or "")
        revision = _field(packet, "item_revision")
        if not _ITEM_ID.fullmatch(item_id) or not isinstance(revision, int):
            raise ValueError("packet item identity is required")
        source = magazine_root / "items" / f"{item_id}.yaml"
        content = source.read_bytes()
        payload = yaml.safe_load(content)
        if (
            not isinstance(payload, dict)
            or payload.get("id") != item_id
            or payload.get("revision") != revision
        ):
            raise ValueError(f"source item revision changed for {item_id}")
        inputs[f"items/{item_id}.yaml"] = content
        resolved_item = _field(packet, "resolved_item")
        registry_rows.append(
            {
                "item_id": item_id,
                "owner": _to_jsonable(_field(resolved_item, "owner")),
                "contact": _to_jsonable(_field(resolved_item, "contact")),
                "help_contact": _to_jsonable(_field(resolved_item, "help_contact")),
                "references": _to_jsonable(_field(resolved_item, "references")),
            }
        )
    inputs["registry.json"] = _canonical_json(registry_rows)
    aliases_by_entity: dict[str, set[str]] = {}
    for reference, person in resolved_issue.registry_slice.items():
        aliases_by_entity.setdefault(person.entity_id, set()).update(
            (person.entity_id, reference)
        )
    inputs["people_directory.yaml"] = yaml.safe_dump(
        {
            "schema_version": "1.0",
            "people": [
                {
                    "entity_id": entity_id,
                    "display_name": next(
                        person.display_name
                        for person in resolved_issue.registry_slice.values()
                        if person.entity_id == entity_id
                    ),
                    "aliases": sorted(aliases),
                }
                for entity_id, aliases in sorted(aliases_by_entity.items())
            ],
        },
        sort_keys=False,
    ).encode("utf-8")
    return inputs


def _resolve_archive_issue(
    program_root: Path,
    request: ConfirmReleaseRequest,
) -> ResolvedIssue:
    edition = load_edition(program_root, request.edition_id)
    plan = load_plan(program_root, request.edition_id, request.issue)
    return resolve_issue(program_root, edition, plan)


def _ado_revisions(packets: tuple[Any, ...]) -> list[dict[str, Any]]:
    revisions: dict[tuple[Any, ...], dict[str, Any]] = {}

    def visit(value: Any) -> None:
        if isinstance(value, Mapping):
            if value.get("ref_type") == "ado_work_item":
                key = (
                    value.get("organization"),
                    value.get("project"),
                    value.get("work_item_id"),
                    value.get("revision"),
                )
                revisions[key] = dict(value)
            for nested in value.values():
                visit(nested)
        elif isinstance(value, (tuple, list)):
            for nested in value:
                visit(nested)

    for packet in packets:
        visit(_to_jsonable(_field(packet, "resolved_item")))
    return list(revisions[key] for key in sorted(revisions, key=str))


def _identifiers(values: tuple[Any, ...], key: str) -> list[str]:
    identifiers: list[str] = []
    for value in values:
        identifier = _field(value, key)
        if not identifier:
            raise ValueError(f"{key} is required")
        identifiers.append(str(identifier))
    return identifiers


def _field(value: Any, name: str) -> Any:
    if isinstance(value, Mapping):
        return value.get(name)
    return getattr(value, name, None)


def _require_bytes(value: object, name: str) -> bytes:
    raw = getattr(value, name, None)
    if raw is None:
        raise ValueError(f"render artifacts do not contain {name}")
    return _as_bytes(raw)


def _as_bytes(value: Any) -> bytes:
    if isinstance(value, bytes):
        return value
    if isinstance(value, str):
        return value.encode("utf-8")
    raise ValueError("archive content must be bytes or text")


def _safe_relative(root: Path, relative: str, *, base: Path | None = None) -> Path:
    candidate = (base or root) / relative
    resolved_root = (base or root).resolve()
    try:
        resolved = candidate.resolve()
        resolved.relative_to(resolved_root)
    except (OSError, ValueError) as error:
        raise ValueError(f"path escapes archive inputs: {relative!r}") from error
    return resolved


def _issue_archive_root(
    program_id: str,
    edition_id: str,
    issue: int,
    *,
    workspace_root: Path,
    programs_root: Path,
) -> Path:
    if not _PROGRAM_ID.fullmatch(program_id):
        raise ValueError("invalid program_id")
    if not _EDITION_ID.fullmatch(edition_id):
        raise ValueError("invalid edition_id")
    if issue <= 0:
        raise ValueError("issue must be positive")
    resolved_workspace = workspace_root.resolve()
    resolved_programs = programs_root.resolve()
    try:
        resolved_programs.relative_to(resolved_workspace)
    except ValueError as error:
        raise ValueError("programs_root must stay within workspace_root") from error
    return (
        resolved_programs
        / program_id
        / "magazine"
        / "archive"
        / edition_id
        / f"issue_{issue:03d}"
    )


class _lease:
    def __init__(self, program_id: str, programs_root: Path) -> None:
        self._program_id = program_id
        self._programs_root = programs_root
        self._handle: LeaseHandle | None = None
        self._capture: ContextManager[None] | None = None

    def __enter__(self) -> None:
        lease_path = self._programs_root / self._program_id / "ledger"
        self._capture = cooperative_capture_fence(lease_path)
        self._capture.__enter__()
        try:
            self._handle = acquire_lease(
                self._program_id,
                f"magazine-archive:{os.getpid()}",
                mutation_domain=_MUTATION_DOMAIN,
                programs_root=self._programs_root,
            )
        except BaseException:
            self._capture.__exit__(*sys.exc_info())
            self._capture = None
            raise

    def __exit__(self, exc_type, exc, traceback) -> None:
        try:
            if self._handle is not None:
                release_lease(
                    self._handle,
                    programs_root=self._programs_root,
                    require_unchanged=True,
                )
        finally:
            if self._capture is not None:
                self._capture.__exit__(exc_type, exc, traceback)


def _revision_numbers(issue_root: Path) -> list[int]:
    if not issue_root.exists():
        return []
    revisions = []
    for child in issue_root.iterdir():
        match = re.fullmatch(r"arev_(\d+)", child.name)
        if match and child.is_dir():
            revisions.append(int(match.group(1)))
    return sorted(revisions)


def _read_manifest(path: Path) -> dict[str, Any]:
    payload = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("archive manifest must be a JSON object")
    return payload


def _copy_replay_input(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)


def _canonical_json(value: Any) -> bytes:
    return (
        json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        + "\n"
    ).encode("utf-8")


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()
