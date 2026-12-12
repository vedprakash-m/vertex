from __future__ import annotations

from pathlib import Path
from dataclasses import asdict, replace
from datetime import date, datetime, timezone
import hashlib
import json
import os
import shutil
import sys
from collections.abc import Callable, Mapping
from typing import Any, Literal, cast
from uuid import uuid4

import typer

from src.core.journal import PROGRAMS_ROOT
from src.core.ledger.source_refs import OperatorAssertionRef
from src.core.ado_client import ADOClient
from src.core.ledger.source_refs import ADOWorkItemRef
from src.core.config_loader import load_program_editorial_rules
from src.core.magazine.digest import packet_digest, render_digest
from src.core.magazine.feedback import (
    FeedbackDisposition,
    FeedbackRecord,
    append_feedback,
    load_feedback,
    render_feedback,
)
from src.core.magazine.archive import WithdrawReleaseRequest, withdraw_release
from src.core.magazine.archive import (
    ConfirmReleaseRequest,
    ReleaseBinding,
    confirm_release,
    load_release,
    replay_release,
    verify_release,
)
from src.core.magazine.gates import (
    GateContext,
    evaluate_all,
    evaluate_mg1,
    evaluate_mg2,
    evaluate_mg3,
    evaluate_mg4,
    evaluate_mg5,
    evaluate_mg6,
)
from src.core.magazine.models import (
    PageIdentity,
    PagePin,
    RenderArtifacts,
    RenderManifest,
    RenderMode,
)
from src.core.magazine.metrics import (
    rewrite_engagement,
    summarize_engagement,
)
from src.core.magazine.normalize import (
    Projection,
    normalize_observation,
    project_expected,
)
from src.core.magazine.packets import (
    Attestation,
    Packet,
    append_attestation,
    append_packet,
    current_attestation,
    latest_packet,
    packet_by_id,
)
from src.core.magazine.receipts import (
    load_metric_observations,
    latest_receipt,
    load_receipts,
    record_draft as append_draft_receipt,
    record_pin as append_pin_receipt,
    record_publish as append_publish_receipt,
    record_metrics as append_metric_observations,
)
from src.core.magazine.renderer import render_issue
from src.core.magazine.store import (
    item_from_payload,
    load_edition,
    load_plan,
    resolve_issue,
    write_item,
)
from src.core.operator_identity import capture_operator_identity
from src.core.workspace_lease import acquire_lease, release_lease
from src.core.yaml_utils import load_yaml_mapping

from src.commands import (
    magazine_authoring,
    magazine_intake,
    magazine_lifecycle,
    magazine_reads,
)
from src.core.magazine import intake, lifecycle, reads, trend
from src.core.magazine import status as magazine_status


app = typer.Typer(help="Create and verify SharePoint newsletter issues.")
item_app = typer.Typer(help="Create or revise an editorial item.")
feedback_app = typer.Typer(help="Record and list newsletter feedback.")
plan_app = typer.Typer(help="Create and revise magazine issue plans.")
intake_app = typer.Typer(help="Import and vet bounded newsletter intake.")
replies_app = typer.Typer(help="Record owner replies and excerpts.")
app.add_typer(item_app, name="item")
app.add_typer(feedback_app, name="feedback")
app.add_typer(plan_app, name="plan")
app.add_typer(intake_app, name="intake")
app.add_typer(replies_app, name="replies")
_MAGAZINE_LANE_MODULES = (
    magazine_authoring,
    magazine_intake,
    magazine_lifecycle,
    magazine_reads,
    intake,
    lifecycle,
    magazine_status,
    reads,
    trend,
)


def _lane_routing_enabled() -> bool:
    return os.environ.get("VERTEX_MAGAZINE_LANE") == "1"


def _process_is_tty() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


def _require_interactive(action: str) -> None:
    if not _process_is_tty():
        raise typer.BadParameter(f"{action} requires an interactive terminal.")


def _operator_assertion(action: str, context: str) -> OperatorAssertionRef:
    identity = capture_operator_identity(
        f"magazine-{action}", require_os_principal=True
    )
    return OperatorAssertionRef(
        asserted_by=identity.actor,
        asserted_at=datetime.now(timezone.utc),
        context=context,
        principal=identity.principal,
        machine=identity.machine,
        session=identity.session,
    )


def _run_lint(
    *,
    program_root: Path,
    edition_id: str,
    issue: int,
    editorial_rules: object,
    registry_names: tuple[str, ...],
):
    from src.core.magazine.lint import run_lint

    return run_lint(
        program_root=program_root,
        edition_id=edition_id,
        issue=issue,
        editorial_rules=editorial_rules,
        registry_names=registry_names,
    )


def _resolve_program_root(program_id: str) -> Path:
    from src.core.magazine.paths import resolve_program_root

    return resolve_program_root(PROGRAMS_ROOT, program_id)


def _record_check(
    path: Path,
    observation: Mapping[str, object],
    *,
    expected_page: PagePin,
    expected_projection: Projection,
    render_digest: str,
    recorded: OperatorAssertionRef,
):
    from src.core.magazine.receipts import record_check

    return record_check(
        path,
        observation,
        expected_page=expected_page,
        expected_projection=expected_projection,
        render_digest=render_digest,
        recorded=recorded,
    )


def _approve_save(
    program_root: Path,
    *,
    program_id: str,
    edition_id: str,
    issue: int,
    is_tty: Callable[[], bool],
    prompt: Callable[[str], str],
) -> Mapping[str, Any]:
    from src.core.magazine.approval import approve_save

    result = approve_save(
        program_root,
        program_id=program_id,
        edition_id=edition_id,
        issue=issue,
        is_tty=is_tty,
        prompt=prompt,
    )
    if not isinstance(result, Mapping):
        raise RuntimeError(
            "approve --stage save is unavailable until ND is merged."
        )
    return result


def _approve_release(
    program_root: Path,
    *,
    program_id: str,
    edition_id: str,
    issue: int,
    is_tty: Callable[[], bool],
    prompt: Callable[[str], str],
) -> Mapping[str, Any]:
    from src.core.magazine.approval import approve_release

    result = approve_release(
        program_root,
        program_id=program_id,
        edition_id=edition_id,
        issue=issue,
        is_tty=is_tty,
        prompt=prompt,
    )
    if not isinstance(result, Mapping):
        raise RuntimeError(
            "approve --stage release is unavailable until ND is merged."
        )
    return result


def _send_flow(
    program_root: Path,
    *,
    program_id: str,
    edition_id: str,
    issue: int,
    is_tty: Callable[[], bool],
    prompt: Callable[[str], str],
) -> Mapping[str, Any]:
    from src.core.magazine.approval import send_flow

    result = send_flow(
        program_root,
        program_id=program_id,
        edition_id=edition_id,
        issue=issue,
        is_tty=is_tty,
        prompt=prompt,
    )
    if not isinstance(result, Mapping):
        raise RuntimeError("send is unavailable until ND is merged.")
    return result


def _write_item(
    *,
    program: str,
    edition: str,
    input_file: Path,
    expected_item_id: str | None,
    require_existing: bool,
) -> None:
    program_root = _resolve_program_root(program.strip())
    load_edition(program_root, edition.strip())
    item = item_from_payload(load_yaml_mapping(input_file))
    if item.program_id != program.strip():
        raise typer.BadParameter(
            f"Item program_id {item.program_id!r} does not match {program!r}."
        )
    if expected_item_id is not None and item.id != expected_item_id:
        raise typer.BadParameter(
            f"Item id {item.id!r} does not match --item {expected_item_id!r}."
        )
    target = program_root / "magazine" / "items" / f"{item.id}.yaml"
    if require_existing and not target.is_file():
        raise typer.BadParameter(f"Item {item.id!r} does not exist.")
    if not require_existing and target.exists():
        raise typer.BadParameter(f"Item {item.id!r} already exists.")

    lease = acquire_lease(
        program.strip(),
        f"magazine-item-{uuid4()}",
        programs_root=PROGRAMS_ROOT,
    )
    try:
        written = write_item(program_root, item)
    finally:
        release_lease(lease, programs_root=PROGRAMS_ROOT)
    typer.echo(str(written))


def _issue_paths(program_root: Path, edition_id: str, issue: int):
    edition_root = program_root / "magazine" / "editions" / edition_id
    issue_root = edition_root / "issues" / f"issue_{issue:03d}"
    return edition_root, issue_root


def _resolve_magazine_program(
    edition_id: str,
    *,
    programs_root: Path = PROGRAMS_ROOT,
) -> str:
    matches = [
        path.parents[3].name
        for path in programs_root.glob(
            f"*/magazine/editions/{edition_id}/edition.yaml"
        )
        if path.is_file()
    ]
    if len(matches) != 1:
        detail = "missing" if not matches else "ambiguous"
        raise ValueError(
            f"Newsletter edition {edition_id!r} has {detail} program binding."
        )
    return matches[0]


def _resolved_issue(program: str, edition: str, issue: int):
    program_root = _resolve_program_root(program)
    descriptor = load_edition(program_root, edition)
    plan = load_plan(program_root, edition, issue)
    return descriptor, plan, resolve_issue(program_root, descriptor, plan)


def _packet_state(
    program: str,
    edition: str,
    issue,
) -> tuple[tuple[Packet, ...], tuple[Attestation, ...]]:
    program_root = _resolve_program_root(program)
    _edition_root, issue_root = _issue_paths(program_root, edition, issue.plan.issue)
    packets_path = issue_root / "packets.jsonl"
    attestations_path = issue_root / "attestations.jsonl"
    packets: list[Packet] = []
    attestations: list[Attestation] = []
    for resolved in issue.items:
        packet = latest_packet(
            packets_path,
            program_id=program,
            edition_id=edition,
            issue=issue.plan.issue,
            item_id=resolved.item.id,
        )
        if packet is None:
            continue
        packets.append(packet)
        attestation = current_attestation(attestations_path, packet)
        if attestation is not None:
            attestations.append(attestation)
    return tuple(packets), tuple(attestations)


def _registry_names(issue) -> tuple[str, ...]:
    return tuple(
        sorted(
            {
                person.display_name
                for person in issue.registry_slice.values()
                if person.display_name
            }
        )
    )


def _program_ado_binding(program_root: Path) -> tuple[str, str] | None:
    path = program_root / "program.yaml"
    if not path.is_file():
        return None
    ado = load_yaml_mapping(path).get("ado")
    if not isinstance(ado, dict):
        return None
    organization = ado.get("organization") or ado.get("org")
    project = ado.get("project")
    if (
        isinstance(organization, str)
        and organization.strip()
        and isinstance(project, str)
        and project.strip()
    ):
        return organization, project
    return None


def _gate_results(
    program: str,
    edition: str,
    issue,
    *,
    mode: Literal["release", "preview"] = "release",
):
    packets, attestations = _packet_state(program, edition, issue)
    editorial = load_program_editorial_rules(
        program, programs_root=PROGRAMS_ROOT
    )
    context = GateContext(
        issue=issue,
        packets=packets,
        attestations=attestations,
        editorial_rules=editorial,
        stage="render",
        registry_names=_registry_names(issue),
        ado_binding=_program_ado_binding(_resolve_program_root(program)),
    )
    if mode == "preview":
        from src.core.magazine.gates import evaluate_for_mode

        preliminary = tuple(
            result
            for result in evaluate_for_mode(context, mode)
            if result.gate_id != "QG-4"
        )
    else:
        preliminary = tuple(
            evaluator(context)
            for evaluator in (
                evaluate_mg1,
                evaluate_mg2,
                evaluate_mg3,
                evaluate_mg4,
                evaluate_mg5,
                evaluate_mg6,
            )
        )
    if any(not result.passed for result in preliminary):
        return preliminary, None
    artifacts = render_issue(issue, preliminary, "1.0.0")
    final_context = GateContext(
        issue=issue,
        packets=packets,
        attestations=attestations,
        editorial_rules=editorial,
        stage="render",
        rendered_text=artifacts.preview_html,
        registry_names=_registry_names(issue),
        ado_binding=_program_ado_binding(_resolve_program_root(program)),
    )
    if mode == "preview":
        return evaluate_for_mode(final_context, mode), artifacts
    return evaluate_all(final_context), artifacts


def _manifest_payload(artifacts) -> dict:
    payload = asdict(artifacts.manifest)
    payload["rev"] = payload.pop("revision")
    return payload


def _retag_render_revision(artifacts, revision: int):
    manifest = replace(artifacts.manifest, revision=revision, render_digest="")
    manifest = replace(manifest, render_digest=render_digest(manifest))
    return replace(artifacts, revision=revision, manifest=manifest)


def _write_bytes(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())


def _write_json(path: Path, payload: object) -> None:
    _write_bytes(
        path,
        (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
        .encode("utf-8"),
    )


def _persist_render(
    issue_root: Path,
    artifacts,
    gate_results,
) -> Path:
    render_root = issue_root / "render"
    render_root.mkdir(parents=True, exist_ok=True)
    for revision_path in sorted(render_root.glob("rev_*")):
        manifest_path = revision_path / "manifest.json"
        if not manifest_path.is_file():
            continue
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if (
            manifest.get("input_digest") == artifacts.manifest.input_digest
            and manifest.get("renderer_version")
            == artifacts.manifest.renderer_version
        ):
            return revision_path

    revision_numbers = [
        int(path.name.removeprefix("rev_"))
        for path in render_root.glob("rev_*")
        if path.name.removeprefix("rev_").isdigit()
    ]
    revision = max(revision_numbers, default=0) + 1
    persisted = _retag_render_revision(artifacts, revision)
    final = render_root / f"rev_{revision}"
    staging = render_root / f".staging-{uuid4().hex}"
    staging.mkdir(parents=False, exist_ok=False)
    try:
        _write_bytes(staging / "canvas.json", persisted.canvas_json)
        _write_bytes(staging / "payload.json", persisted.payload_json)
        _write_bytes(staging / "expected.json", persisted.expected_json)
        _write_bytes(
            staging / "preview.html",
            persisted.preview_html.encode("utf-8"),
        )
        _write_json(
            staging / "gates.json",
            {
                "schema_version": "1.0",
                "results": [asdict(result) for result in gate_results],
            },
        )
        _write_json(staging / "manifest.json", _manifest_payload(persisted))
        staging.replace(final)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return final


def _latest_release(
    program: str,
    edition: str,
    issue: int,
):
    program_root = _resolve_program_root(program)
    issue_root = (
        program_root
        / "magazine"
        / "archive"
        / edition
        / f"issue_{issue:03d}"
    )
    if not issue_root.exists():
        return None
    releases = []
    for path in issue_root.glob("arev_*"):
        if not path.is_dir():
            continue
        try:
            arev = int(path.name.removeprefix("arev_"))
        except ValueError:
            continue
        release = load_release(program_root, edition, issue, arev)
        if release is not None and verify_release(release):
            releases.append(release)
    return max(releases, key=lambda release: release.arev, default=None)


def _release_manifest(release) -> dict:
    payload = json.loads(
        (release.path / "manifest.json").read_text(encoding="utf-8")
    )
    if not isinstance(payload, dict):
        raise ValueError("Archive manifest is invalid.")
    return payload


def _verify_ado_revisions(packets: tuple[Packet, ...]) -> None:
    revisions: dict[tuple[str, str, int, int], ADOWorkItemRef] = {}
    for packet in packets:
        item = packet.resolved_item.item
        facts = getattr(item, "facts", ())
        for fact in facts:
            for source in fact.sources:
                if isinstance(source, ADOWorkItemRef):
                    if source.revision is None:
                        raise ValueError("ADO fact is missing a revision.")
                    revisions[
                        (
                            source.org,
                            source.project,
                            source.work_item_id,
                            source.revision,
                        )
                    ] = source
    for (org, project, work_item_id, revision) in revisions:
        client = ADOClient(organization=org, project=project)
        rows = client.list_work_item_revisions(
            work_item_id,
            start_after_revision=revision - 1,
            page_size=1,
            max_pages=1,
        )
        if (
            len(rows) != 1
            or rows[0].get("id") != work_item_id
            or rows[0].get("rev") != revision
        ):
            raise ValueError(
                f"ADO work item {work_item_id} revision {revision} "
                "did not resolve exactly."
            )


def _load_latest_render(issue_root: Path) -> RenderArtifacts:
    revisions = sorted(
        (
            path
            for path in (issue_root / "render").glob("rev_*")
            if path.is_dir()
        ),
        key=lambda path: int(path.name.removeprefix("rev_")),
    )
    if not revisions:
        raise ValueError("No render revision exists for this issue.")
    path = revisions[-1]
    raw = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    hashes = raw.get("file_hashes")
    if not isinstance(hashes, list):
        raise ValueError("Render manifest file hashes are invalid.")
    expected_files = {
        "canvas.json",
        "expected.json",
        "payload.json",
        "preview.html",
    }
    parsed_hashes: dict[str, str] = {}
    for row in hashes:
        if (
            not isinstance(row, list)
            or len(row) != 2
            or not isinstance(row[0], str)
            or not isinstance(row[1], str)
        ):
            raise ValueError("Render manifest file hashes are invalid.")
        parsed_hashes[row[0]] = row[1]
    if set(parsed_hashes) != expected_files:
        raise ValueError("Render manifest file hash set is invalid.")
    for name, expected in parsed_hashes.items():
        file_path = path / name
        if not file_path.is_file():
            raise ValueError(f"Render file {name!r} is missing.")
        actual = hashlib.sha256(file_path.read_bytes()).hexdigest()
        if actual != expected:
            raise ValueError(f"Render file {name!r} hash does not match.")
    if raw.get("render_digest") != render_digest(raw):
        raise ValueError("Render manifest digest does not match.")
    manifest = RenderManifest(
        schema_version=str(raw["schema_version"]),
        edition_id=str(raw["edition_id"]),
        issue=int(raw["issue"]),
        revision=int(raw["rev"]),
        input_digest=str(raw["input_digest"]),
        renderer_version=str(raw["renderer_version"]),
        file_hashes=tuple((name, value) for name, value in parsed_hashes.items()),
        render_digest=str(raw["render_digest"]),
    )
    return RenderArtifacts(
        schema_version=manifest.schema_version,
        edition_id=manifest.edition_id,
        issue=manifest.issue,
        revision=manifest.revision,
        render_mode=RenderMode.ISSUE,
        canvas_json=(path / "canvas.json").read_bytes(),
        payload_json=(path / "payload.json").read_bytes(),
        preview_html=(path / "preview.html").read_text(encoding="utf-8"),
        expected_json=(path / "expected.json").read_bytes(),
        manifest=manifest,
    )


def _read_observation(readback: Path) -> dict:
    try:
        payload = json.loads(readback.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise typer.BadParameter("--readback must be valid JSON.") from error
    if not isinstance(payload, dict):
        raise typer.BadParameter("--readback must contain a JSON object.")
    return payload


def _prior_owner_ids(
    program: str,
    edition: str,
    current_issue: int,
) -> set[str]:
    owners: set[str] = set()
    for issue in range(1, current_issue):
        release = _latest_release(program, edition, issue)
        if release is None:
            continue
        for path in (release.path / "inputs" / "items").glob("*.yaml"):
            payload = load_yaml_mapping(path)
            owner = payload.get("owner")
            if isinstance(owner, str):
                owners.add(owner)
    return owners


@item_app.command("new")
def item_new_command(
    program: str = typer.Option(..., "--program", help="Program id."),
    edition: str = typer.Option(..., "--edition", help="Newsletter edition id."),
    input_file: Path = typer.Option(
        ..., "--file", exists=True, file_okay=True, dir_okay=False, readable=True
    ),
) -> None:
    if _lane_routing_enabled():
        payload = load_yaml_mapping(input_file)
        magazine_authoring.item_new_command(
            program,
            edition,
            str(payload["kind"]),
            str(payload["id"]),
            from_intake=(
                str(payload["from_intake"])
                if payload.get("from_intake") is not None
                else None
            ),
        )
        return
    _write_item(
        program=program,
        edition=edition,
        input_file=input_file,
        expected_item_id=None,
        require_existing=False,
    )


@item_app.command("edit")
def item_edit_command(
    program: str = typer.Option(..., "--program", help="Program id."),
    edition: str = typer.Option(..., "--edition", help="Newsletter edition id."),
    item_id: str = typer.Option(..., "--item", help="Existing item id."),
    input_file: Path = typer.Option(
        ..., "--file", exists=True, file_okay=True, dir_okay=False, readable=True
    ),
) -> None:
    if _lane_routing_enabled():
        payload = load_yaml_mapping(input_file)
        try:
            expected_revision = int(payload["revision"])
        except (KeyError, TypeError, ValueError) as error:
            raise typer.BadParameter(
                "--file must contain an integer revision."
            ) from error
        magazine_authoring.item_edit_command(
            program,
            edition,
            item_id,
            input_file,
            expected_revision,
        )
        return
    _write_item(
        program=program,
        edition=edition,
        input_file=input_file,
        expected_item_id=item_id,
        require_existing=True,
    )


@feedback_app.command("record")
def feedback_record_command(
    program: str = typer.Option(..., "--program", help="Program id."),
    edition: str = typer.Option(..., "--edition", help="Newsletter edition id."),
    feedback_date: str = typer.Option(..., "--date", help="Feedback date (YYYY-MM-DD)."),
    source: str = typer.Option(..., "--from", help="Feedback source or person label."),
    request: str = typer.Option(..., "--request", help="What they asked."),
    disposition: str = typer.Option(..., "--disposition", help="Validated disposition."),
    note: str = typer.Option(..., "--note", help="Disposition note; required for Declined."),
) -> None:
    program = program.strip()
    edition = edition.strip()
    program_root = _resolve_program_root(program)
    load_edition(program_root, edition)
    try:
        parsed_date = date.fromisoformat(feedback_date)
    except ValueError as error:
        raise typer.BadParameter("--date must be YYYY-MM-DD.") from error
    try:
        parsed_disposition = FeedbackDisposition(disposition)
    except ValueError:
        enum_name = disposition.strip().upper().replace(" ", "_").replace("-", "_")
        try:
            parsed_disposition = FeedbackDisposition[enum_name]
        except KeyError as error:
            choices = ", ".join(item.value for item in FeedbackDisposition)
            raise typer.BadParameter(
                f"--disposition must be one of: {choices}."
            ) from error
    try:
        record = FeedbackRecord(
            feedback_date=parsed_date,
            source=source.strip(),
            request=request.strip(),
            disposition=parsed_disposition,
            note=note.strip(),
        )
    except ValueError as error:
        raise typer.BadParameter(str(error)) from error
    feedback_path = (
        program_root
        / "magazine"
        / "editions"
        / edition
        / "feedback.md"
    )
    lease = acquire_lease(
        program,
        f"magazine-feedback-{uuid4()}",
        programs_root=PROGRAMS_ROOT,
    )
    try:
        added = append_feedback(feedback_path, record)
    finally:
        release_lease(lease, programs_root=PROGRAMS_ROOT)
    typer.echo(
        "recorded" if added else "duplicate"
    )


@feedback_app.command("list")
def feedback_list_command(
    program: str = typer.Option(..., "--program", help="Program id."),
    edition: str = typer.Option(..., "--edition", help="Newsletter edition id."),
) -> None:
    program = program.strip()
    edition = edition.strip()
    program_root = _resolve_program_root(program)
    load_edition(program_root, edition)
    feedback_path = (
        program_root
        / "magazine"
        / "editions"
        / edition
        / "feedback.md"
    )
    typer.echo(render_feedback(load_feedback(feedback_path)), nl=False)


@app.command("packets")
def packets_command(
    program: str = typer.Option(..., "--program", help="Program id."),
    edition: str = typer.Option(..., "--edition", help="Newsletter edition id."),
    issue: int = typer.Option(..., "--issue", min=1),
) -> None:
    if _lane_routing_enabled():
        magazine_authoring.packets_command(program, edition, issue)
        return
    program = program.strip()
    edition = edition.strip()
    _descriptor, _plan, resolved = _resolved_issue(program, edition, issue)
    edition_root, issue_root = _issue_paths(
        _resolve_program_root(program), edition, issue
    )
    packets_path = issue_root / "packets.jsonl"
    lease = acquire_lease(
        program,
        f"magazine-packets-{uuid4()}",
        programs_root=PROGRAMS_ROOT,
    )
    try:
        for item in resolved.items:
            packet = Packet(
                packet_id=f"pkt-{uuid4().hex}",
                program_id=program,
                edition_id=edition,
                issue=issue,
                item_id=item.item.id,
                item_revision=item.item.revision,
                owner_entity_id=item.owner.entity_id,
                digest=packet_digest(item, item.placement),
                resolved_item=item,
                created_at=datetime.now(timezone.utc),
            )
            append_packet(packets_path, packet)
            typer.echo(
                f"{packet.packet_id} {packet.item_id} {packet.digest}"
            )
    finally:
        release_lease(lease, programs_root=PROGRAMS_ROOT)


@app.command("attest")
def attest_command(
    program: str = typer.Option(..., "--program", help="Program id."),
    edition: str = typer.Option(..., "--edition", help="Newsletter edition id."),
    packet: str = typer.Option(..., "--packet", help="Packet id."),
    verdict: str = typer.Option(..., "--verdict", help="yes, no, or edit."),
    note: str = typer.Option(..., "--note", help="How and when the owner replied."),
) -> None:
    if verdict not in {"yes", "no", "edit"}:
        raise typer.BadParameter("--verdict must be yes, no, or edit.")
    if not note.strip():
        raise typer.BadParameter("--note is required.")
    program = program.strip()
    edition = edition.strip()
    edition_root, _ = _issue_paths(_resolve_program_root(program), edition, 1)
    matches: list[tuple[Path, Packet]] = []
    for packets_path in sorted((edition_root / "issues").glob("issue_*/packets.jsonl")):
        found = packet_by_id(packets_path, packet)
        if found is not None:
            matches.append((packets_path, found))
    if len(matches) != 1:
        raise typer.BadParameter(
            f"Packet {packet!r} is missing or ambiguous."
        )
    packets_path, packet_record = matches[0]
    _descriptor, _plan, resolved = _resolved_issue(
        program, edition, packet_record.issue
    )
    resolved_item = next(
        (
            item
            for item in resolved.items
            if item.item.id == packet_record.item_id
        ),
        None,
    )
    if resolved_item is None:
        raise typer.BadParameter("Packet item is not placed in this issue.")
    current = latest_packet(
        packets_path,
        program_id=program,
        edition_id=edition,
        issue=packet_record.issue,
        item_id=packet_record.item_id,
    )
    if (
        current is None
        or current.packet_id != packet_record.packet_id
        or current.digest
        != packet_digest(resolved_item, resolved_item.placement)
        or current.owner_entity_id != resolved_item.owner.entity_id
    ):
        raise typer.BadParameter("Packet is stale; issue owner packets again.")

    _require_interactive("attest")
    typed_packet = typer.prompt(
        f"Type packet ID to attest: {current.packet_id}"
    ).strip()
    if typed_packet != current.packet_id:
        raise typer.BadParameter("Typed packet ID did not match --packet.")
    recorded = _operator_assertion("attest", note.strip())
    issue_root = packets_path.parent
    lease = acquire_lease(
        program,
        f"magazine-attest-{uuid4()}",
        programs_root=PROGRAMS_ROOT,
    )
    try:
        append_attestation(
            issue_root / "attestations.jsonl",
            Attestation(
                packet_id=current.packet_id,
                item_id=current.item_id,
                digest=current.digest,
                attester_entity_id=current.owner_entity_id,
                verdict=cast(Literal["yes", "no", "edit"], verdict),
                recorded=recorded,
            ),
        )
    finally:
        release_lease(lease, programs_root=PROGRAMS_ROOT)
    typer.echo(f"{current.packet_id} {verdict}")


@app.command("lint")
def lint_command(
    program: str = typer.Option(..., "--program", help="Program id."),
    edition: str = typer.Option(..., "--edition", help="Newsletter edition id."),
    issue: int = typer.Option(..., "--issue", min=1),
) -> None:
    if _lane_routing_enabled():
        magazine_authoring.lint_command(program, edition, issue)
        return
    program = program.strip()
    edition = edition.strip()
    program_root = _resolve_program_root(program)
    _descriptor, _plan, resolved = _resolved_issue(program, edition, issue)
    lease = acquire_lease(
        program,
        f"magazine-lint-{uuid4()}",
        programs_root=PROGRAMS_ROOT,
    )
    try:
        report = _run_lint(
            program_root=program_root,
            edition_id=edition,
            issue=issue,
            editorial_rules=load_program_editorial_rules(
                program, programs_root=PROGRAMS_ROOT
            ),
            registry_names=_registry_names(resolved),
        )
    finally:
        release_lease(lease, programs_root=PROGRAMS_ROOT)
    for result in report.gate_results:
        typer.echo(
            f"{result.gate_id}: "
            f"{'; '.join(result.diagnostics) if result.diagnostics else 'passed'}"
        )
    for proposal in report.proposals:
        typer.echo(
            f"{proposal.path}: {proposal.reason}: "
            f"{proposal.original!r} -> {proposal.replacement!r}"
        )
    typer.echo(str(report.proposals_path))
    if any(not result.passed for result in report.gate_results):
        raise typer.Exit(code=1)


@app.command("status")
def status_command(
    program: str = typer.Option(..., "--program", help="Program id."),
    edition: str = typer.Option(..., "--edition", help="Newsletter edition id."),
    issue: int | None = typer.Option(None, "--issue", min=1),
    intake: bool = typer.Option(
        False,
        "--intake",
        help="Inspect the edition intake position.",
    ),
    json_output: bool = typer.Option(
        False,
        "--json",
        help="Emit the lifecycle next action as JSON.",
    ),
) -> None:
    magazine_lifecycle.status_command(
        program=program.strip(),
        edition=edition.strip(),
        issue=issue,
        intake=intake,
        json_output=json_output,
        programs_root=PROGRAMS_ROOT,
    )


@plan_app.command("new")
def plan_new_command(
    program: str = typer.Option(..., "--program", help="Program id."),
    edition: str = typer.Option(..., "--edition", help="Newsletter edition id."),
    issue: int = typer.Option(..., "--issue", min=1),
    issue_date: str = typer.Option(
        ..., "--issue-date", help="Target publication date."
    ),
    publication: str = typer.Option("vertex", "--publication"),
    intake: str = typer.Option("none", "--intake"),
) -> None:
    magazine_authoring.plan_new_command(
        program,
        edition,
        issue,
        date.fromisoformat(issue_date),
        publication,
        intake,
    )


@plan_app.command("place")
def plan_place_command(
    program: str = typer.Option(..., "--program"),
    edition: str = typer.Option(..., "--edition"),
    issue: int = typer.Option(..., "--issue", min=1),
    item: str = typer.Option(..., "--item"),
    section: str = typer.Option(..., "--section"),
    position: int | None = typer.Option(None, "--position", min=0),
) -> None:
    magazine_authoring.plan_place_command(
        program,
        edition,
        issue,
        item,
        section,
        position,
    )


@plan_app.command("drop")
def plan_drop_command(
    program: str = typer.Option(..., "--program"),
    edition: str = typer.Option(..., "--edition"),
    issue: int = typer.Option(..., "--issue", min=1),
    item: str = typer.Option(..., "--item"),
    reason: str = typer.Option(..., "--reason"),
) -> None:
    magazine_authoring.plan_drop_command(
        program,
        edition,
        issue,
        item,
        reason,
    )


@intake_app.command("import")
def intake_import_command(
    program: str = typer.Option(..., "--program"),
    edition: str = typer.Option(..., "--edition"),
    read_id: str | None = typer.Option(None, "--read-id"),
    status_result: bool = typer.Option(False, "--status-result"),
    intent_id: str | None = typer.Option(None, "--intent-id"),
    file: Path | None = typer.Option(
        None, "--file", exists=True, file_okay=True, dir_okay=False, readable=True
    ),
) -> None:
    magazine_intake.intake_import(
        program,
        edition,
        read_id=read_id,
        status_result=status_result,
        intent_id=intent_id,
        file=file,
    )


@intake_app.command("vet")
def intake_vet_command(
    program: str = typer.Option(..., "--program"),
    edition: str = typer.Option(..., "--edition"),
    propose: bool = typer.Option(False, "--propose"),
) -> None:
    magazine_intake.intake_vet(program, edition, propose=propose)


@replies_app.command("add")
def replies_add_command(
    program: str = typer.Option(..., "--program"),
    edition: str = typer.Option(..., "--edition"),
    issue: int = typer.Option(..., "--issue", min=1),
    code: str = typer.Option(..., "--code"),
    verdict: str = typer.Option(..., "--verdict"),
    sender: str = typer.Option(..., "--sender"),
    received: str = typer.Option(..., "--received"),
    excerpt_file: Path = typer.Option(
        ..., "--excerpt-file", exists=True, file_okay=True, dir_okay=False, readable=True
    ),
    message_id: str | None = typer.Option(None, "--message-id"),
) -> None:
    magazine_authoring.replies_add_command(
        program,
        edition,
        issue,
        code,
        verdict,
        sender,
        received,
        excerpt_file,
        message_id,
    )


@app.command("read")
def read_command(
    program: str = typer.Option(..., "--program"),
    edition: str = typer.Option(..., "--edition"),
    issue: int | None = typer.Option(None, "--issue", min=1),
    purpose: str = typer.Option(..., "--purpose"),
    page_url: str | None = typer.Option(None, "--page-url"),
    items: str | None = typer.Option(None, "--items"),
    interval: str | None = typer.Option(None, "--interval"),
) -> None:
    magazine_reads.read_command(
        program,
        edition,
        issue,
        purpose,
        page_url,
        items,
        interval,
    )


@app.command("metrics")
def metrics_command(
    program: str = typer.Option(..., "--program"),
    edition: str = typer.Option(..., "--edition"),
    issue: int = typer.Option(..., "--issue", min=1),
    file: Path | None = typer.Option(
        None, "--file", exists=True, file_okay=True, dir_okay=False, readable=True
    ),
) -> None:
    magazine_intake.metrics_command(program, edition, issue, file)


@app.command("trend")
def trend_command(
    program: str = typer.Option(..., "--program"),
    edition: str = typer.Option(..., "--edition"),
    issue: int = typer.Option(..., "--issue", min=1),
) -> None:
    magazine_intake.trend_command(program, edition, issue)


@app.command("qa")
def qa_command(
    program: str = typer.Option(..., "--program"),
    edition: str = typer.Option(..., "--edition"),
    issue: int = typer.Option(..., "--issue", min=1),
    result: str = typer.Option(..., "--result"),
    code: str = typer.Option(..., "--code"),
    note: str = typer.Option(..., "--note"),
) -> None:
    magazine_authoring.qa_command(
        program,
        edition,
        issue,
        result,
        code,
        note,
    )


@app.command("approve")
def approve_command(
    program: str = typer.Option(..., "--program", help="Program id."),
    edition: str = typer.Option(..., "--edition", help="Newsletter edition id."),
    issue: int = typer.Option(..., "--issue", min=1),
    stage: Literal["save", "release"] | None = typer.Option(
        None, "--stage", help="Approval stage."
    ),
    abandon_save: bool = typer.Option(False, "--abandon-save"),
    reason: str | None = typer.Option(None, "--reason"),
) -> None:
    if abandon_save:
        magazine_authoring.approve_command(
            program,
            edition,
            issue,
            stage,
            abandon_save=True,
            reason=reason,
        )
        return
    if _lane_routing_enabled():
        magazine_lifecycle.approve_command(
            program,
            edition,
            issue,
            stage,
            abandon_save=False,
            reason=reason,
        )
        return
    if stage is None:
        raise typer.BadParameter("--stage is required unless --abandon-save is selected.")
    _require_interactive(f"approve {stage}")
    program = program.strip()
    edition = edition.strip()
    flow = _approve_save if stage == "save" else _approve_release
    result = flow(
        _resolve_program_root(program),
        program_id=program,
        edition_id=edition,
        issue=issue,
        is_tty=_process_is_tty,
        prompt=typer.prompt,
    )
    typer.echo(json.dumps(dict(result), default=str, sort_keys=True))


@app.command("send")
def send_command(
    program: str = typer.Option(..., "--program", help="Program id."),
    edition: str = typer.Option(..., "--edition", help="Newsletter edition id."),
    issue: int = typer.Option(..., "--issue", min=1),
) -> None:
    if _lane_routing_enabled():
        magazine_lifecycle.send_command(program, edition, issue)
        return
    _require_interactive("send")
    result = _send_flow(
        _resolve_program_root(program.strip()),
        program_id=program.strip(),
        edition_id=edition.strip(),
        issue=issue,
        is_tty=_process_is_tty,
        prompt=typer.prompt,
    )
    typer.echo(json.dumps(dict(result), default=str, sort_keys=True))


@app.command("render")
def render_command(
    program: str = typer.Option(..., "--program", help="Program id."),
    edition: str = typer.Option(..., "--edition", help="Newsletter edition id."),
    issue: int = typer.Option(..., "--issue", min=1),
    check: bool = typer.Option(False, "--check", help="Evaluate without writing."),
    preview: bool = typer.Option(
        False,
        "--preview",
        help="Write a styled preview without issuing scripts or intents.",
    ),
) -> None:
    if _lane_routing_enabled():
        magazine_authoring.render_command(program, edition, issue, check)
        return
    if check and preview:
        raise typer.BadParameter("--check and --preview are mutually exclusive.")
    program = program.strip()
    edition = edition.strip()
    _descriptor, _plan, resolved = _resolved_issue(program, edition, issue)
    results, artifacts = _gate_results(
        program,
        edition,
        resolved,
        mode="preview" if preview else "release",
    )
    failures = tuple(result for result in results if not result.passed)
    if failures:
        for result in failures:
            typer.echo(
                f"{result.gate_id}: {'; '.join(result.diagnostics)}",
                err=True,
            )
        raise typer.Exit(code=1)
    if check:
        typer.echo("Gates passed.")
        return
    if artifacts is None:
        raise RuntimeError("Passed gates did not produce render artifacts.")
    edition_root, issue_root = _issue_paths(
        _resolve_program_root(program), edition, issue
    )
    if preview:
        preview_path = issue_root / "render" / "preview.html"
        lease = acquire_lease(
            program,
            f"magazine-preview-{uuid4()}",
            programs_root=PROGRAMS_ROOT,
        )
        try:
            _write_bytes(preview_path, artifacts.preview_html.encode("utf-8"))
        finally:
            release_lease(lease, programs_root=PROGRAMS_ROOT)
        typer.echo(str(preview_path))
        return
    lease = acquire_lease(
        program,
        f"magazine-render-{uuid4()}",
        programs_root=PROGRAMS_ROOT,
    )
    try:
        revision_path = _persist_render(issue_root, artifacts, results)
    finally:
        release_lease(lease, programs_root=PROGRAMS_ROOT)
    typer.echo(str(revision_path))


@app.command("record")
def record_command(
    program: str = typer.Option(..., "--program", help="Program id."),
    edition: str = typer.Option(..., "--edition", help="Newsletter edition id."),
    read_id: str | None = typer.Option(None, "--read"),
    intent_id: str | None = typer.Option(None, "--intent"),
    file: Path | None = typer.Option(
        None, "--file", exists=True, file_okay=True, dir_okay=False, readable=True
    ),
    pin: bool = typer.Option(False, "--pin"),
    draft: bool = typer.Option(False, "--draft"),
    check: bool = typer.Option(False, "--check"),
    publish: bool = typer.Option(False, "--publish"),
    metrics: bool = typer.Option(False, "--metrics"),
    issue: int | None = typer.Option(None, "--issue", min=1),
    item_id: str | None = typer.Option(None, "--item-id"),
    file_name: str | None = typer.Option(None, "--file-name"),
    readback: Path | None = typer.Option(
        None, "--readback", exists=True, file_okay=True, dir_okay=False, readable=True
    ),
) -> None:
    if read_id is not None:
        if intent_id is not None or draft or pin or check or publish or metrics:
            raise typer.BadParameter("--read is mutually exclusive with draft modes.")
        magazine_reads.record_read_command(program, edition, read_id, file)
        return
    if draft and intent_id is not None:
        if issue is None:
            raise typer.BadParameter("--issue is required with --draft.")
        if read_id is not None or pin or check or publish or metrics:
            raise typer.BadParameter("--draft must be the only record mode.")
        magazine_reads.record_draft_command(program, edition, issue, intent_id, file)
        return
    if _lane_routing_enabled():
        if metrics:
            if issue is None:
                raise typer.BadParameter("--issue is required.")
            magazine_intake.metrics_command(program, edition, issue, readback)
            return
        if draft:
            if issue is None:
                raise typer.BadParameter("--issue is required.")
            magazine_reads.record_draft_command(
                program,
                edition,
                issue,
                "P0.5",
                readback,
            )
            return
        magazine_reads.record_read_command(
            program,
            edition,
            "P0.5",
            readback,
        )
        return
    modes = (pin, draft, check, publish, metrics)
    if sum(1 for selected in modes if selected) != 1:
        raise typer.BadParameter("Select exactly one record mode.")
    if issue is None:
        raise typer.BadParameter("--issue is required.")
    program = program.strip()
    edition = edition.strip()
    program_root = _resolve_program_root(program)
    descriptor = load_edition(program_root, edition)
    _edition_root, issue_root = _issue_paths(program_root, edition, issue)
    receipts_path = issue_root / "receipts.jsonl"
    recorded = _operator_assertion("record", f"Record {edition} issue {issue}.")
    if readback is None:
        raise typer.BadParameter("--readback is required for this record mode.")

    lease = acquire_lease(
        program,
        f"magazine-record-{uuid4()}",
        programs_root=PROGRAMS_ROOT,
    )
    try:
        if pin:
            if item_id is None or file_name is None:
                raise typer.BadParameter(
                    "--pin requires --item-id and --file-name."
                )
            expected = PagePin(
                PageIdentity(
                    site=descriptor.sharepoint.site,
                    list_id=descriptor.sharepoint.list_id,
                    item_id=item_id,
                    file_name=file_name,
                )
            )
            receipt = append_pin_receipt(
                receipts_path,
                _read_observation(readback),  # type: ignore[arg-type]
                expected_page=expected,
                recorded=recorded,
            )
        elif draft:
            receipts = load_receipts(receipts_path)
            pin_receipt = latest_receipt(receipts, "draft")
            if pin_receipt is None or pin_receipt.result != "match":
                pin_receipt = latest_receipt(receipts, "pin")
            if pin_receipt is None or pin_receipt.result != "match":
                raise typer.BadParameter("No matching pin or draft receipt exists.")
            artifacts = _load_latest_render(issue_root)
            expected_projection = project_expected(
                artifacts, descriptor.sharepoint.site
            )
            receipt = append_draft_receipt(
                receipts_path,
                _read_observation(readback),  # type: ignore[arg-type]
                expected_page=PagePin(pin_receipt.page),
                expected_projection=expected_projection,
                render_digest=artifacts.manifest.render_digest,
                recorded=recorded,
            )
        elif check:
            release = _latest_release(program, edition, issue)
            if release is None:
                raise typer.BadParameter("No confirmed release exists for this issue.")
            manifest = _release_manifest(release)
            binding = manifest.get("binding")
            if not isinstance(binding, dict):
                raise typer.BadParameter("Confirmed release binding is missing.")
            artifacts = replay_release(release)
            expected_projection = project_expected(
                artifacts, descriptor.sharepoint.site
            )
            page_pin = binding.get("page_pin")
            if not isinstance(page_pin, dict) or not isinstance(
                page_pin.get("identity"), dict
            ):
                raise typer.BadParameter("Confirmed release page pin is missing.")
            receipt = _record_check(
                receipts_path,
                _read_observation(readback),
                expected_page=PagePin(PageIdentity(**page_pin["identity"])),
                expected_projection=expected_projection,
                render_digest=artifacts.manifest.render_digest,
                recorded=recorded,
            )
        elif publish:
            release = _latest_release(program, edition, issue)
            if release is None:
                raise typer.BadParameter("No confirmed release exists for this issue.")
            manifest = _release_manifest(release)
            binding = manifest.get("binding")
            if not isinstance(binding, dict):
                raise typer.BadParameter("Confirmed release binding is missing.")
            artifacts = replay_release(release)
            expected_projection = project_expected(
                artifacts, descriptor.sharepoint.site
            )
            page_pin = binding.get("page_pin")
            if not isinstance(page_pin, dict) or not isinstance(
                page_pin.get("identity"), dict
            ):
                raise typer.BadParameter("Confirmed release page pin is missing.")
            page = PageIdentity(**page_pin["identity"])
            receipt = append_publish_receipt(
                receipts_path,
                _read_observation(readback),  # type: ignore[arg-type]
                expected_page=PagePin(page),
                expected_projection=expected_projection,
                archive_digest=release.archive_digest,
                render_digest=artifacts.manifest.render_digest,
                recorded=recorded,
            )
        elif metrics:
            observation = _read_observation(readback)  # type: ignore[arg-type]
            release = _latest_release(program, edition, issue)
            if release is None:
                raise typer.BadParameter("No confirmed release exists for metrics.")
            binding = _release_manifest(release).get("binding")
            if not isinstance(binding, dict) or not isinstance(
                binding.get("page_pin"), dict
            ):
                raise typer.BadParameter("Confirmed release page pin is missing.")
            identity_payload = binding["page_pin"].get("identity")
            if not isinstance(identity_payload, dict):
                raise typer.BadParameter("Confirmed release page identity is missing.")
            normalized = normalize_observation(observation)
            if normalized.page != PageIdentity(**identity_payload):
                raise typer.BadParameter(
                    "Metrics readback belongs to another page."
                )
            artifacts = replay_release(release)
            if (
                normalized.publication.get("render_digest")
                != artifacts.manifest.render_digest
            ):
                raise typer.BadParameter(
                    "Metrics readback does not name the confirmed render."
                )
            metrics_path = issue_root / "metrics.jsonl"
            append_metric_observations(
                metrics_path,
                observation,
                recorded=recorded,
            )
            observations = load_metric_observations(metrics_path)
            if not observations:
                raise typer.BadParameter("No metric rows were recorded.")
            _descriptor, _plan, resolved = _resolved_issue(
                program, edition, issue
            )
            row = summarize_engagement(
                resolved,
                observations,
                prior_owner_ids=_prior_owner_ids(program, edition, issue),
                published_at=observations[0].published_at,
            )
            engagement_path = rewrite_engagement(
                (
                    program_root
                    / "magazine"
                    / "editions"
                    / edition
                    / "engagement.md"
                ),
                (row,),
            )
            typer.echo(f"metrics {len(observations)} {engagement_path}")
            return
        else:
            raise AssertionError("Unreachable record mode.")
    finally:
        release_lease(lease, programs_root=PROGRAMS_ROOT)
    typer.echo(f"{receipt.mode} {receipt.result}")


@app.command("confirm")
def confirm_command(
    program: str = typer.Option(..., "--program", help="Program id."),
    edition: str = typer.Option(..., "--edition", help="Newsletter edition id."),
    issue: int = typer.Option(..., "--issue", min=1),
    audience: str = typer.Option(..., "--audience", help="Configured audience id."),
) -> None:
    _require_interactive("confirm")
    program = program.strip()
    edition = edition.strip()
    descriptor = load_edition(_resolve_program_root(program), edition)
    audience_ids = {item.id for item in descriptor.audiences}
    if audience not in audience_ids:
        raise typer.BadParameter(
            f"--audience must be one of: {', '.join(sorted(audience_ids))}."
        )
    typed_issue = typer.prompt(f"Type issue number {issue} to confirm").strip()
    if typed_issue != str(issue):
        raise typer.BadParameter("Typed issue number did not match --issue.")
    if typer.prompt(
        f"Page access matches audience {audience}? Type yes"
    ).strip() != "yes":
        raise typer.BadParameter("Page access was not approved.")
    if typer.prompt(
        f"Recipient list matches audience {audience}? Type yes"
    ).strip() != "yes":
        raise typer.BadParameter("Recipient list was not approved.")

    _descriptor, _plan, resolved = _resolved_issue(program, edition, issue)
    results, rendered = _gate_results(program, edition, resolved)
    failures = tuple(result for result in results if not result.passed)
    if failures:
        raise typer.BadParameter(
            "Gates failed: "
            + "; ".join(result.gate_id for result in failures)
        )
    artifacts = _load_latest_render(
        _issue_paths(_resolve_program_root(program), edition, issue)[1]
    )
    if rendered is None or (
        artifacts.manifest.render_digest != rendered.manifest.render_digest
    ):
        raise typer.BadParameter("Render artifacts are stale; render again.")
    _edition_root, issue_root = _issue_paths(
        _resolve_program_root(program), edition, issue
    )
    receipts = load_receipts(issue_root / "receipts.jsonl")
    draft = latest_receipt(receipts, "draft")
    if (
        draft is None
        or draft.result != "match"
        or draft.render_digest != artifacts.manifest.render_digest
        or draft.page_version is None
    ):
        raise typer.BadParameter(
            "Current render has no successful draft receipt."
        )
    packets, attestations = _packet_state(program, edition, resolved)
    _verify_ado_revisions(packets)
    recorded = _operator_assertion(
        "confirm",
        f"Publisher approved issue {issue}, audience {audience}, access and recipients.",
    )
    principal = recorded.principal or recorded.asserted_by
    approval_id = "apv-" + hashlib.sha256(
        "|".join(
            (
                principal,
                artifacts.manifest.render_digest,
                draft.observation_id,
                audience,
                draft.page.site,
                draft.page.list_id,
                draft.page.item_id,
                draft.page.file_name,
            )
        ).encode("utf-8")
    ).hexdigest()
    previous = _latest_release(program, edition, issue)
    confirmation = confirm_release(
        ConfirmReleaseRequest(
            program_id=program,
            edition_id=edition,
            issue=issue,
            binding=ReleaseBinding(
                render_digest=artifacts.manifest.render_digest,
                page_pin=PagePin(draft.page),
                draft_observation_id=draft.observation_id,
                page_version=draft.page_version,
                audience_id=audience,
                approval_id=approval_id,
            ),
            artifacts=artifacts,
            packets=packets,
            attestations=attestations,
            publisher_approval=recorded,
            correction_of=previous.arev if previous is not None else None,
        ),
        workspace_root=PROGRAMS_ROOT.parent,
        programs_root=PROGRAMS_ROOT,
    )
    typer.echo(
        f"arev_{confirmation.revision.arev} "
        f"{'created' if confirmation.created else 'reused'}"
    )


@app.command("withdraw")
def withdraw_command(
    program: str = typer.Option(..., "--program", help="Program id."),
    edition: str = typer.Option(..., "--edition", help="Newsletter edition id."),
    issue: int = typer.Option(..., "--issue", min=1),
    arev: int = typer.Option(..., "--arev", min=1),
    reason: str = typer.Option(..., "--reason", help="Privacy withdrawal reason."),
) -> None:
    if _lane_routing_enabled():
        magazine_lifecycle.withdraw_command(
            program,
            edition,
            issue,
            arev,
            reason,
        )
        return
    if not reason.strip():
        raise typer.BadParameter("--reason is required.")
    _require_interactive("withdraw")
    program_root = _resolve_program_root(program.strip())
    load_edition(program_root, edition.strip())
    typed_issue = typer.prompt(f"Type issue number {issue} to withdraw").strip()
    if typed_issue != str(issue):
        raise typer.BadParameter("Typed issue number did not match --issue.")
    recorded = _operator_assertion(
        "withdraw",
        f"Withdraw newsletter {edition} issue {issue} arev {arev}.",
    )
    result = withdraw_release(
        WithdrawReleaseRequest(
            program_id=program.strip(),
            edition_id=edition.strip(),
            issue=issue,
            arev=arev,
            reason=reason.strip(),
            recorded=recorded,
        ),
        workspace_root=PROGRAMS_ROOT.parent,
        programs_root=PROGRAMS_ROOT,
    )
    typer.echo(str(result.tombstone_path))
