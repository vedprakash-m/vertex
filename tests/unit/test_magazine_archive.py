from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
from types import SimpleNamespace

import pytest

import src.core.magazine.archive as magazine_archive
from src.core.ledger.source_refs import OperatorAssertionRef
from src.core.magazine.models import RenderArtifacts, RenderManifest, RenderMode, ResolvedPerson
from src.core.magazine.renderer import render_issue
from src.core.magazine.store import load_edition, load_plan, resolve_issue
from src.core.magazine.archive import (
    ConfirmReleaseRequest,
    ReleaseBinding,
    WithdrawReleaseRequest,
    confirm_release,
    is_confirmed,
    load_release,
    replay_release,
    verify_release,
    withdraw_release,
)


@dataclass(frozen=True, slots=True)
class _Packet:
    packet_id: str
    item_id: str
    item_revision: int
    resolved_item: dict[str, object]


@dataclass(frozen=True, slots=True)
class _Attestation:
    packet_id: str
    verdict: str


@dataclass(frozen=True, slots=True)
class _PublisherApproval:
    approval_id: str
    recorded: OperatorAssertionRef


FIXTURE_ROOT = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "magazine"
    / "acme"
)
_REAL_RESOLVE_ARCHIVE_ISSUE = magazine_archive._resolve_archive_issue


@pytest.fixture(autouse=True)
def synthetic_archive_resolution(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        magazine_archive,
        "_resolve_archive_issue",
        lambda _root, _request: SimpleNamespace(
            registry_slice={
                "person:owner": ResolvedPerson("person_owner", "Owner")
            }
        ),
    )


def _request() -> ConfirmReleaseRequest:
    return ConfirmReleaseRequest(
        program_id="acme",
        edition_id="wins",
        issue=2,
        binding=ReleaseBinding(
            render_digest="a" * 64,
            page_pin={
                "site": "https://example.test/sites/demo",
                "list_id": "site-pages",
                "item_id": 42,
                "file_name": "Example.aspx",
            },
            draft_observation_id="draft-1",
            page_version="7.0",
            audience_id="storage-engineers",
            approval_id="publish-1",
        ),
        artifacts=RenderArtifacts(
            schema_version="1.0",
            edition_id="wins",
            issue=2,
            revision=1,
            render_mode=RenderMode.ISSUE,
            canvas_json=b'[{"controlType":4}]\n',
            payload_json=b'{"Title":"Example"}\n',
            preview_html="<html>Example</html>\n",
            expected_json=b'{"sections":[]}\n',
            manifest=RenderManifest(
                schema_version="1.0",
                edition_id="wins",
                issue=2,
                revision=1,
                input_digest="d" * 64,
                renderer_version="1.0",
                file_hashes=(("payload.json", "e" * 64),),
                render_digest="a" * 64,
            ),
        ),
        packets=(
            _Packet(
                packet_id="packet-1",
                item_id="itm-story",
                item_revision=1,
                resolved_item={"owner": "person:owner", "facts": []},
            ),
        ),
        attestations=(_Attestation(packet_id="packet-1", verdict="yes"),),
        publisher_approval=_PublisherApproval(
            approval_id="publish-1",
            recorded=OperatorAssertionRef(
                asserted_by="operator",
                asserted_at=datetime(2026, 12, 10, 12, tzinfo=timezone.utc),
                principal="operator",
            ),
        ),
        correction_of=None,
    )


def _confirm(tmp_path: Path, request: ConfirmReleaseRequest):
    programs = tmp_path / "programs"
    magazine = programs / request.program_id / "magazine"
    edition = magazine / "editions" / request.edition_id
    issue = edition / "issues" / f"issue_{request.issue:03d}"
    (magazine / "items").mkdir(parents=True, exist_ok=True)
    issue.mkdir(parents=True, exist_ok=True)
    (edition / "edition.yaml").write_text("edition_id: wins\n", encoding="utf-8")
    (issue / "plan.yaml").write_text("issue: 2\n", encoding="utf-8")
    for packet in request.packets:
        (magazine / "items" / f"{packet.item_id}.yaml").write_text(
            f"id: {packet.item_id}\nrevision: {packet.item_revision}\n",
            encoding="utf-8",
        )
    return confirm_release(request, workspace_root=tmp_path, programs_root=programs)


def test_confirm_exact_retry_reuses_revision_without_writing(
    tmp_path: Path,
) -> None:
    root = tmp_path
    programs = root / "programs"
    request = _request()

    first = _confirm(root, request)
    before = _archive_snapshot(first.revision.path)
    second = _confirm(root, request)

    assert second.created is False
    assert second.revision == first.revision
    assert _archive_snapshot(first.revision.path) == before
    assert verify_release(first.revision) is True
    assert is_confirmed(
        request.binding.render_digest,
        edition_root=programs / "acme" / "magazine" / "editions" / "wins",
        issue=request.issue,
    )


def test_confirm_records_archived_ado_revisions_once(tmp_path: Path) -> None:
    request = _request()
    packet = replace(
        request.packets[0],
        resolved_item={
            "owner": "person:owner",
            "facts": [
                {
                    "sources": [
                        {
                            "ref_type": "ado_work_item",
                            "organization": "example",
                            "project": "demo",
                            "work_item_id": 12,
                            "revision": 3,
                        }
                    ]
                }
            ],
        },
    )
    confirmation = _confirm(
        tmp_path,
        replace(request, packets=(packet,)),
    )
    manifest = json.loads(
        (confirmation.revision.path / "manifest.json").read_text(encoding="utf-8")
    )

    assert manifest["ado_revisions"] == [
        {
            "organization": "example",
            "project": "demo",
            "ref_type": "ado_work_item",
            "revision": 3,
            "work_item_id": 12,
        }
    ]


def test_confirm_changed_release_binding_creates_new_revision(
    tmp_path: Path,
) -> None:
    root = tmp_path
    programs = root / "programs"
    request = _request()
    first = _confirm(root, request)
    changed = replace(
        request,
        binding=replace(request.binding, audience_id="leadership"),
    )

    second = _confirm(root, changed)

    assert first.revision.arev == 1
    assert second.revision.arev == 2
    assert second.created is True


def test_confirm_refuses_reference_comparison_artifacts(tmp_path: Path) -> None:
    request = _request()
    request = replace(
        request,
        artifacts=replace(
            request.artifacts,
            render_mode=RenderMode.REFERENCE_COMPARISON,
        ),
    )

    with pytest.raises(ValueError, match="reference_comparison"):
        confirm_release(
            request,
            workspace_root=tmp_path,
            programs_root=tmp_path / "programs",
        )


def test_confirm_refuses_render_manifest_identity_mismatch(tmp_path: Path) -> None:
    request = _request()
    mismatched_digest = replace(
        request.artifacts.manifest,
        render_digest="b" * 64,
    )
    with pytest.raises(ValueError, match="render digest"):
        _confirm(
            tmp_path,
            replace(
                request,
                artifacts=replace(request.artifacts, manifest=mismatched_digest),
            ),
        )
    with pytest.raises(ValueError, match="edition or issue"):
        _confirm(tmp_path, replace(request, artifacts=replace(
            request.artifacts, issue=3
        )))


def test_confirm_refuses_invalid_identity_and_external_program_root(
    tmp_path: Path,
) -> None:
    request = _request()
    for field, value in (
        ("program_id", "bad/path"),
        ("edition_id", "bad/path"),
        ("issue", 0),
    ):
        with pytest.raises(ValueError):
            confirm_release(
                replace(request, **{field: value}),
                workspace_root=tmp_path,
                programs_root=tmp_path / "programs",
            )
    with pytest.raises(ValueError, match="within workspace_root"):
        confirm_release(
            request,
            workspace_root=tmp_path / "workspace",
            programs_root=tmp_path / "external",
        )


def test_confirm_skips_corrupt_revision_before_allocating_next(
    tmp_path: Path,
) -> None:
    root = tmp_path
    programs = root / "programs"
    request = _request()
    first = _confirm(root, request)
    (first.revision.path / "canvas.json").write_bytes(b"corrupt")

    second = _confirm(root, request)

    assert second.revision.arev == 2


def test_confirm_failure_discards_staging(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    request = _request()
    monkeypatch.setattr(
        magazine_archive,
        "_promote_directory_with_rollback",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("promotion failed")),
    )

    with pytest.raises(OSError, match="promotion failed"):
        _confirm(tmp_path, request)
    issue_root = (
        tmp_path
        / "programs"
        / "acme"
        / "magazine"
        / "archive"
        / "wins"
        / "issue_002"
    )
    assert list(issue_root.glob(".staging-*")) == []
    assert list(issue_root.glob("arev_*")) == []


def test_verify_and_replay_refuse_corrupt_archive(tmp_path: Path) -> None:
    root = tmp_path
    programs = root / "programs"
    request = _request()
    confirmation = _confirm(root, request)
    (confirmation.revision.path / "canvas.json").write_bytes(b"corrupt")

    assert verify_release(confirmation.revision) is False
    assert not is_confirmed(
        request.binding.render_digest,
        edition_root=programs / "acme" / "magazine" / "editions" / "wins",
        issue=request.issue,
    )
    with pytest.raises(ValueError, match="corrupt"):
        replay_release(confirmation.revision)


def test_replay_reproduces_render_bytes_from_archived_inputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        magazine_archive,
        "_resolve_archive_issue",
        _REAL_RESOLVE_ARCHIVE_ISSUE,
    )
    render_calls: list[tuple[object, tuple[object, ...], str]] = []
    render_issue_impl = magazine_archive.render_issue

    def record_render(issue, gate_results, renderer_version):
        render_calls.append((issue, gate_results, renderer_version))
        return render_issue_impl(issue, gate_results, renderer_version)

    monkeypatch.setattr(magazine_archive, "render_issue", record_render)
    programs = tmp_path / "programs"
    program_root = programs / "acme"
    shutil.copytree(FIXTURE_ROOT, program_root)
    edition = load_edition(program_root, "acme_wins")
    plan = load_plan(program_root, "acme_wins", 1)
    issue = resolve_issue(program_root, edition, plan)
    artifacts = render_issue(issue, (), "1.0.0")
    packets = tuple(
        _Packet(
            packet_id=f"packet-{resolved.item.id}",
            item_id=resolved.item.id,
            item_revision=resolved.item.revision,
            resolved_item=resolved,
        )
        for resolved in issue.items
    )
    request = replace(
        _request(),
        edition_id="acme_wins",
        issue=1,
        binding=replace(
            _request().binding,
            render_digest=artifacts.manifest.render_digest,
        ),
        artifacts=artifacts,
        packets=packets,
        attestations=tuple(
            _Attestation(packet.packet_id, "yes") for packet in packets
        ),
    )
    confirmation = confirm_release(
        request,
        workspace_root=tmp_path,
        programs_root=programs,
    )

    replayed = replay_release(confirmation.revision)

    assert replayed.canvas_json == artifacts.canvas_json
    assert replayed.payload_json == artifacts.payload_json
    assert replayed.preview_html == artifacts.preview_html
    assert replayed.expected_json == artifacts.expected_json
    assert replayed.manifest.render_digest == artifacts.manifest.render_digest
    assert len(render_calls) == 1
    assert render_calls[0][2] == "1.0.0"


def test_withdraw_replaces_revision_with_tombstone_only(tmp_path: Path) -> None:
    root = tmp_path
    programs = root / "programs"
    request = _request()
    confirmation = _confirm(root, request)
    removed_digest = confirmation.revision.archive_digest

    result = withdraw_release(
        WithdrawReleaseRequest(
            program_id=request.program_id,
            edition_id=request.edition_id,
            issue=request.issue,
            arev=confirmation.revision.arev,
            reason="privacy correction",
            recorded=OperatorAssertionRef(
                asserted_by="operator",
                asserted_at=datetime(2026, 12, 10, 12, tzinfo=timezone.utc),
                principal="operator",
            ),
        ),
        workspace_root=root,
        programs_root=programs,
    )

    assert result.removed_archive_digest == removed_digest
    assert [path.name for path in confirmation.revision.path.iterdir()] == [
        "tombstone.json"
    ]
    tombstone = json.loads(result.tombstone_path.read_text(encoding="utf-8"))
    assert tombstone["state"] == "withdrawn"
    assert tombstone["removed_archive_digest"] == removed_digest
    withdrawn = load_release(
        programs / "acme", request.edition_id, request.issue, confirmation.revision.arev
    )
    assert withdrawn is not None
    assert verify_release(withdrawn) is False
    with pytest.raises(ValueError, match="withdrawn"):
        replay_release(confirmation.revision)
    assert not is_confirmed(
        request.binding.render_digest,
        edition_root=programs / "acme" / "magazine" / "editions" / "wins",
        issue=request.issue,
    )


def test_archive_reads_do_not_repair_corruption(tmp_path: Path) -> None:
    root = tmp_path
    programs = root / "programs"
    confirmation = _confirm(root, _request())
    manifest = confirmation.revision.path / "manifest.json"
    manifest.unlink()
    loaded = load_release(programs / "acme", "wins", 2, 1)

    assert loaded is not None
    assert verify_release(loaded) is False
    assert not manifest.exists()


@pytest.mark.parametrize(
    "invalid_reason",
    ["", "   "],
)
def test_withdraw_refuses_empty_reason(tmp_path: Path, invalid_reason: str) -> None:
    with pytest.raises(ValueError, match="reason is required"):
        withdraw_release(
            WithdrawReleaseRequest("acme", "wins", 2, 1, invalid_reason, {}),
            workspace_root=tmp_path,
            programs_root=tmp_path / "programs",
        )


def test_withdraw_refuses_missing_corrupt_or_already_withdrawn_revision(
    tmp_path: Path,
) -> None:
    root = tmp_path
    programs = root / "programs"
    request = WithdrawReleaseRequest(
        "acme",
        "wins",
        2,
        1,
        "privacy correction",
        OperatorAssertionRef(
            asserted_by="operator",
            asserted_at=datetime(2026, 12, 10, 12, tzinfo=timezone.utc),
            principal="operator",
        ),
    )
    with pytest.raises(ValueError, match="does not exist"):
        withdraw_release(request, workspace_root=root, programs_root=programs)

    confirmation = _confirm(root, _request())
    (confirmation.revision.path / "canvas.json").write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="corrupt"):
        withdraw_release(request, workspace_root=root, programs_root=programs)
    (confirmation.revision.path / "canvas.json").write_bytes(
        b'[{"controlType":4}]\n'
    )
    withdraw_release(request, workspace_root=root, programs_root=programs)
    with pytest.raises(ValueError, match="withdrawn"):
        withdraw_release(request, workspace_root=root, programs_root=programs)


def test_load_release_refuses_invalid_identity_and_missing_revision(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError, match="identity"):
        load_release(tmp_path, "../wins", 2, 1)
    assert load_release(tmp_path, "wins", 2, 1) is None


def test_verify_release_rejects_empty_file_manifest_or_unlisted_file(
    tmp_path: Path,
) -> None:
    confirmation = _confirm(tmp_path, _request())
    manifest_path = confirmation.revision.path / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["files"] = {}
    manifest_path.write_text(json.dumps(manifest) + "\n", encoding="utf-8")
    assert verify_release(confirmation.revision) is False

    manifest["files"] = {"canvas.json": magazine_archive._sha256(
        (confirmation.revision.path / "canvas.json").read_bytes()
    )}
    manifest_path.write_text(json.dumps(manifest) + "\n", encoding="utf-8")
    assert verify_release(confirmation.revision) is False


def test_is_confirmed_refuses_invalid_root_and_ignores_empty_archive(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError, match="invalid edition root"):
        is_confirmed("digest", edition_root=Path("relative"), issue=2)
    assert is_confirmed(
        "digest",
        edition_root=tmp_path / "programs" / "acme" / "magazine" / "editions" / "wins",
        issue=2,
    ) is False


def test_confirm_refuses_nonbytes_content_and_stale_source_revision(
    tmp_path: Path,
) -> None:
    request = _request()
    with pytest.raises(ValueError):
        _confirm(
            tmp_path,
            replace(request, artifacts=replace(request.artifacts, canvas_json=[])),
        )
    _confirm(tmp_path, request)
    source = (
        tmp_path
        / "programs"
        / "acme"
        / "magazine"
        / "items"
        / "itm-story.yaml"
    )
    source.write_text("id: itm-story\nrevision: 2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="revision changed"):
        confirm_release(
            replace(
                request,
                binding=replace(request.binding, render_digest="b" * 64),
                artifacts=replace(
                    request.artifacts,
                    manifest=replace(
                        request.artifacts.manifest,
                        render_digest="b" * 64,
                    ),
                ),
            ),
            workspace_root=tmp_path,
            programs_root=tmp_path / "programs",
        )


def test_archive_module_does_not_import_status_snapshot_writers() -> None:
    source = Path(magazine_archive.__file__).read_text(encoding="utf-8")

    assert "snapshot_store" not in source
    assert "write_confirmed" not in source
    assert "status index" not in source


def test_confirm_refuses_input_path_traversal(tmp_path: Path) -> None:
    request = _request()
    packet = replace(request.packets[0], item_id="../escape")
    request = replace(request, packets=(packet,))

    with pytest.raises(ValueError, match="identity"):
        _confirm(tmp_path, request)

    assert not (tmp_path / "escape.yaml").exists()


def _archive_snapshot(path: Path) -> dict[str, bytes]:
    return {
        str(item.relative_to(path)): item.read_bytes()
        for item in sorted(path.rglob("*"))
        if item.is_file()
    }
