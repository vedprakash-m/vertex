"""Read-only weekly confirmation candidate and command rendering."""

from __future__ import annotations

import errno
import json
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Any

import typer

from src.core.confirmation_policy import candidate_hash, gate_details, notice
from src.core.draft_artifact_store import load_draft_manifest
from src.core.edition_resolver import get_program_output_dir
from src.core.exceptions import ConfigError, ConfirmError
from src.core.manifest_writer import hash_jsonable
from src.core.workspace_paths import REPO_ROOT

if TYPE_CHECKING:
    from src.commands.confirm_stages.draft_loaders import ConfirmDraftManifest
    from src.commands.confirm_stages.facade_support import ConfirmResult


def decode_choice(value: str | None) -> dict[str, Any] | None:
    if value is None:
        return None
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError as error:
        raise typer.BadParameter("Owner choice must be a JSON object.") from error
    if not isinstance(parsed, dict):
        raise typer.BadParameter("Owner choice must be a JSON object.")
    return parsed


def confirm_ready_command(
    edition: str = typer.Option(..., "--edition", help="Edition name."),
    issue: int | None = typer.Option(None, "--issue", help="Issue to prepare; defaults to next issue."),
    format: str = typer.Option("human", "--format", help="Output format: human or json."),
    force_gate: list[str] | None = typer.Option(None, "--force-gate", help="Named force: GATE:REASON (repeatable)."),  # noqa: B008
) -> None:
    _ready(edition, issue, format, force_gate, preview=False)


def confirm_preview_command(
    edition: str = typer.Option(..., "--edition", help="Edition name."),
    issue: int | None = typer.Option(None, "--issue", help="Issue to prepare; defaults to next issue."),
    format: str = typer.Option("human", "--format", help="Output format: human or json."),
    force_gate: list[str] | None = typer.Option(None, "--force-gate", help="Named force: GATE:REASON (repeatable)."),  # noqa: B008
) -> None:
    _ready(edition, issue, format, force_gate, preview=True)


def _ready(edition: str, issue: int | None, format: str, force_gate: list[str] | None, *, preview: bool) -> None:
    from src.commands.confirm import (
        _next_issue_number_impl,
        _preflight_confirm_workspace,
        confirm_issue,
    )
    from src.core.archive_store import read_archive_index

    programs_root, reports_root, archive_root = _preflight_confirm_workspace()
    resolved = issue if issue is not None else _next_issue_number_impl(read_archive_index(edition, archive_root=archive_root))
    try:
        result = confirm_issue(edition, resolved, dry_run=True, candidate=preview, readiness=not preview, force_gate=tuple(force_gate or ()),
                               reports_root=reports_root, archive_root=archive_root, programs_root=programs_root,
                               emit_operator_checks=format != "json")
    except ConfirmError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=2) from error
    if result.candidate is None:
        raise typer.Exit(code=2)
    if format == "json":
        typer.echo(json.dumps(result.candidate, indent=2, sort_keys=True))
    elif format == "human":
        render_ready_result(result, edition=edition)
    else:
        raise typer.BadParameter("--format must be human or json.")
    raise typer.Exit(code=0 if not result.failures else result.exit_code)


def render_ready_result(result: ConfirmResult, *, edition: str) -> None:
    if result.candidate is None:
        return
    from src.core.confirmation_policy import REASONS
    candidate = result.candidate
    typer.echo(f"{candidate.get('display_name') or edition} issue {result.issue_number} is ready to read.")
    if candidate.get("issue_path"):
        link = Path(candidate["issue_path"]).resolve().as_uri()
        typer.echo(f"[Open the finished issue]({link})")
    else:
        typer.echo("The issue changed. A new preview is needed.")
    for warning in candidate.get("warnings", ()):
        typer.echo(warning)
    rows = {row.get("gate"): row for row in candidate["blockers"]}
    overdue = {row["id"] for row in rows.get("QG-9", {}).get("items", [])}
    fresh = {row["id"] for row in rows.get("QG-1", {}).get("items", [])} - overdue
    if overdue:
        n = len(overdue)
        typer.echo(f"{n} {'item has' if n == 1 else 'items have'} a target date in the past and {'is' if n == 1 else 'are'} still open.")
        typer.echo("Choices: Fix it; Publish and show it openly; Not now.")
    if fresh:
        n = len(fresh)
        typer.echo(f"{n} {'item needs' if n == 1 else 'items need'} a current check before this goes out.")
    elif "QG-1" in rows and (not overdue or not rows["QG-1"].get("items")):
        typer.echo(plain_message(rows["QG-1"].get("plain") or rows["QG-1"].get("message") or "Items need a current check before this goes out."))
    if "QG-9" in rows and not overdue:
        typer.echo(plain_message(rows["QG-9"].get("plain") or rows["QG-9"].get("message") or "Target dates need attention before this goes out."))
    if "QG-3" in rows:
        sections = rows["QG-3"].get("sections") or []
        if sections:
            typer.echo("These sections still need your review: " + ", ".join(sections) + ".")
        else:
            typer.echo("Some sections still need your review.")
    for row in candidate["blockers"]:
        if row.get("gate") not in {"QG-1", "QG-3", "QG-9"}:
            typer.echo(plain_message(row.get("plain") or row.get("message") or "This issue still needs attention."))
    for exception in candidate["exceptions"]:
        code = exception.get("selected_reason")
        if code in REASONS:
            if exception.get("gate") == "QG-9":
                n = len({row["id"] for row in exception.get("items", [])})
                plain = f"{n} {'item' if n == 1 else 'items'} will go out marked as past due"
            elif exception.get("gate") == "QG-1":
                selected_overdue = {row["id"] for row in candidate["exceptions"] if row.get("gate") == "QG-9" for row in row.get("items", [])}
                n = len({row["id"] for row in exception.get("items", [])} - overdue - selected_overdue)
                if not n:
                    continue
                plain = f"{n} {'item' if n == 1 else 'items'} will go out without a current check"
            else:
                plain = {"ACTION_DATE_MISSING": "Missing action dates were accepted", "EDITORIAL_WARNING": "Editorial warnings were accepted"}.get(code, REASONS[code][0])
            typer.echo(plain + ".")
    claim_check = candidate.get("claim_check")
    if claim_check is not None:
        typer.echo(f"Claim check: {claim_check}.")
    if candidate.get("passed") and candidate.get("issue_path"):
        typer.echo("Nothing blocks this issue. Is this the final version?")
        typer.echo("Choices: Yes, this is final; Not yet.")


def plain_message(message: str) -> str:
    import re
    return re.sub(r"\bQG-[A-Z0-9-]+\b(?:\s+[A-Z]+-\d+)?\s*:?\s*|\s*\[forceable with --force\]", "", message).strip()


def revalidate_confirmation_candidate(*, edition: str, issue: int, candidate: dict[str, Any], preflight: tuple, forces: dict[str, str], gates: tuple, choice: dict[str, Any], archive_bytes: tuple[bytes, bytes, bytes], snapshot_hash: str) -> None:
    from datetime import datetime, timezone

    from src.commands.confirm import _load_confirm_preflight
    from src.core.confirmation_policy import require_version, timestamp, validate_forces
    from src.core.exceptions import ConfirmError
    from src.core.manifest_writer import hash_content, hash_jsonable
    from src.core.review_status_store import load_review_status

    programs, reports, archive, _, draft, _, overrides = preflight
    fresh = _load_confirm_preflight(edition, issue, reports_root=reports, archive_root=archive, programs_root=programs, post_weekly_summary_card=False, dry_run=False)
    if hash_jsonable(fresh[4]) != hash_jsonable(draft) or hash_jsonable(fresh[6]) != hash_jsonable(overrides):
        raise ConfirmError("The confirmation version changed since the owner saw it; review the new version.")
    checks = {
        "config": hash_jsonable(fresh[3].config),
        "manifest": hash_jsonable(load_draft_manifest(edition, issue, programs_root=programs)),
        "snapshot": snapshot_hash,
    }
    raw_review: list[bytes] = []
    load_review_status(edition, reports_root=reports, capture=raw_review, **({"programs_root": programs} if getattr(fresh[3], "program_id", None) is not None else {}))
    checks["review"] = hash_content(raw_review[0]) if raw_review else candidate.get("review_fallback_hash") or hash_jsonable(None)
    if any(candidate[f"{name}_hash"] != value for name, value in checks.items()):
        raise ConfirmError("The confirmation version changed since the owner saw it; review the new version.")
    hashes = {}
    for name, content in zip(("html", "md", "eml"), archive_bytes, strict=True):
        hashes[name] = hash_content(content)
        if Path(candidate[f"{name}_path"]).read_bytes() != content or hashes[name] != candidate[f"{name}_hash"]:
            raise ConfirmError("The confirmation version changed since the owner saw it; review the new version.")
    require_version(candidate["version"], hash_jsonable({"html": hashes["html"], "markdown": hashes["md"], "eml": hashes["eml"], "evidence": candidate["evidence_hash"]}))
    if forces:
        validate_forces(forces, gates, now=datetime.now(timezone.utc), decided_at=timestamp(choice["when"]))  # noqa: UP017


def prepare_confirmation_candidate(
    edition: str, issue: int, bundle: Any, draft_state: dict[str, Any], draft_manifest: ConfirmDraftManifest,
    artifacts: tuple[Any, ...], forced: tuple[Any, ...], forces: dict[str, str], failures: tuple[str, ...],
    programs_root: Path, *, write: bool, reports_root: Path | None = None, review_bytes: list[bytes] | None = None,
    gather_guard_mark: Any = None,
) -> dict[str, Any]:
    from src.commands.confirm import (
        _build_confirmed_eml_bytes,
        _parse_datetime_required,
    )
    from src.core.gather_unfinished import guard_edition
    if write and gather_guard_mark is None:
        gather_guard_mark = guard_edition(edition, programs_root)

    root = get_program_output_dir(edition, programs_root=programs_root) / f"issue_{issue:03d}"
    html, markdown = artifacts[4], artifacts[5]
    if forces:
        message = notice(forced, artifacts[6], forces, programs_root)
        if message:
            detail = ""
            dates = {}
            for gate in forced:
                if gate.gate_id in {"QG-1", "QG-9"}:
                    for row in gate_details(gate, artifacts[6], programs_root):
                        if row.get("date") and (row["id"] not in dates or gate.gate_id == "QG-9"):
                            dates[row["id"]] = (row["date"], gate.gate_id == "QG-9")
            detail = "; ".join(f"{item}: {date}" + (" (past due)" if overdue else "") for item, (date, overdue) in dates.items())
            html_notice = f'<p style="margin:0 0 16px 0; padding:10px 12px; border:1px solid #6B7280; font-size:13px; line-height:1.5; color:#111827;"><strong>Publication exception:</strong> {escape(message)}'
            if detail:
                html_notice += f"<br>{escape(detail)}"
            html_notice += "</p>"
            if "</h1>" in html:
                html = html.replace("</h1>", "</h1>" + html_notice, 1)
            else:
                html = html_notice + html
            markdown_notice = f"Publication exception: {message}" + (f"\n{detail}" if detail else "")
            markdown = markdown.replace("\n", f"\n\n{markdown_notice}\n", 1) if "\n" in markdown else f"{markdown_notice}\n\n{markdown}"
    html = html if html.endswith("\n") else html + "\n"
    markdown = markdown if markdown.endswith("\n") else markdown + "\n"
    generated = _parse_datetime_required(draft_state["generated_at"]) if draft_state.get("generated_at") else artifacts[6].generated_at
    eml = _build_confirmed_eml_bytes(bundle, issue_number=issue, as_of=artifacts[6].ado_data_as_of,
                                      html_body=html, markdown_body=markdown,
                                      suggested_subject=str(artifacts[3].metadata.get("suggested_subject") or ""),
                                      generated_at=generated)
    from src.core.manifest_writer import hash_content
    raw_review = review_bytes[0] if review_bytes else None
    evidence = {
        "draft": draft_state, "manifest": load_draft_manifest(edition, issue, programs_root=programs_root),
        "config": hash_jsonable(bundle.config), "forces": forces,
        "review": artifacts[6].review_status,
        "review_bytes": hash_content(raw_review) if raw_review is not None else None,
        "snapshot": hash_jsonable(artifacts[2]),
    }
    version = candidate_hash(html.encode("utf-8"), markdown.encode("utf-8"), eml, evidence)
    root = root / version.removeprefix("sha256:")
    paths = {name: root / f"issue_{issue:03d}.confirm.{name}" for name in ("html", "md", "eml")}
    bound = {"evidence_hash": hash_jsonable(evidence), "config_hash": evidence["config"],
             "manifest_hash": hash_jsonable(evidence["manifest"]), "snapshot_hash": evidence["snapshot"],
             "review_hash": hash_content(raw_review) if raw_review is not None else hash_jsonable(artifacts[6].review_status),
             "review_fallback_hash": hash_jsonable(artifacts[6].review_status),
             "html_hash": hash_content(html.encode("utf-8")), "md_hash": hash_content(markdown.encode("utf-8")), "eml_hash": hash_content(eml)}
    if write and not root.exists():
        guard_edition(edition, programs_root, since=gather_guard_mark)
        root.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=root.parent, prefix=".preview-") as scratch:
            pending = Path(scratch) / "preview"
            pending.mkdir()
            for name, content in (("html", html.encode("utf-8")), ("md", markdown.encode("utf-8")), ("eml", eml)):
                (pending / paths[name].name).write_bytes(content)
            try:
                pending.rename(root)
            except OSError as error:
                if error.errno not in {errno.EEXIST, errno.ENOTEMPTY}:
                    raise
    title = getattr(getattr(getattr(bundle, "config", None), "edition", None), "title", "") or getattr(getattr(bundle, "program", None), "name", "")
    import re
    display_name = re.sub(r"\s*[-|:]\s*(?:Issue|Week).*$", "", title, flags=re.IGNORECASE)
    display_name = re.sub(r"\s+(?:Issue|Week)\s*(?:\{|#|\d).*$", "", display_name, flags=re.IGNORECASE)
    display_name = re.sub(r"\s+(?:Weekly|Status|Program)(?:\s+(?:Status|Report))?$", "", display_name, flags=re.IGNORECASE).strip() or edition
    issue_path = paths["html"] if all(paths[name].is_file() and hash_content(paths[name].read_bytes()) == bound[f"{name}_hash"] for name in ("html", "md", "eml")) else None
    if write and issue_path is None:
        raise ConfirmError("The versioned preview is incomplete or changed; no files were overwritten.")
    risk_warnings = tuple(warning for warning in artifacts[1] if warning.startswith("Risk register presentation"))
    return {
        "version": version, "html_path": str(paths["html"]), "md_path": str(paths["md"]), "eml_path": str(paths["eml"]),
        "issue_path": str(issue_path) if issue_path is not None else None,
        **bound,
        "html_bytes": html.encode("utf-8"), "md_bytes": markdown.encode("utf-8"), "eml_bytes": eml,
        "blockers": [], "exceptions": [], "passed": not failures,
        "display_name": display_name,
        **({"warnings": risk_warnings} if risk_warnings else {}),
    }


def load_confirm_preflight(edition_name: str, issue_number: int, *, reports_root: Path | None, archive_root: Path | None, programs_root: Path | None, post_weekly_summary_card: bool, dry_run: bool) -> tuple[Path, Path, Path, Any, dict[str, Any], ConfirmDraftManifest, Any]:
    from src.commands.confirm import (
        _CONFIRM_PROGRAMS_ROOT,
        _assert_state_authority_for_confirm,
        _load_confirm_draft_manifest,
        _load_confirm_overrides,
        _load_draft_state,
        _validate_weekly_summary_card_request,
        load_bundle,
        resolve_report_workspace_roots,
    )

    selected_programs_root = programs_root or (_CONFIRM_PROGRAMS_ROOT if _CONFIRM_PROGRAMS_ROOT != REPO_ROOT / "programs" else None)
    programs_root, reports_root, archive_root = resolve_report_workspace_roots(
        selected_programs_root, reports_root, archive_root,
    )
    bundle = load_bundle(edition_name, reports_root=reports_root, programs_root=programs_root)
    if not dry_run:
        _assert_state_authority_for_confirm(bundle.program.id, programs_root=programs_root)
    artifact_root_kwargs = {"programs_root": programs_root} if getattr(bundle, "program_id", None) is not None else {}
    draft_state = _load_draft_state(edition_name, issue_number, programs_root=programs_root)
    draft_manifest = _load_confirm_draft_manifest(edition_name, issue_number, draft_state=draft_state, programs_root=programs_root)
    if hash_jsonable(bundle.config) != draft_manifest.config_hash: raise ConfigError("Confirmation configuration changed since the draft was generated. Re-run `vertex report --dry-run` and review the updated draft before confirming.")
    expected_program_context_sha256 = draft_state.get("program_context_sha256")
    if expected_program_context_sha256 is not None and (getattr(bundle, "program_context", None) is None or hash_jsonable(bundle.program_context) != expected_program_context_sha256): raise ConfigError("Program context changed since the draft was generated. Re-run `vertex report --dry-run` and review the updated draft before confirming.")
    if post_weekly_summary_card:
        _validate_weekly_summary_card_request(bundle=bundle, draft_state=draft_state)
    overrides_document = _load_confirm_overrides(
        edition_name, issue_number, bundle, reports_root, **artifact_root_kwargs,
        allow_missing=dry_run,
    )
    return programs_root, reports_root, archive_root, bundle, draft_state, draft_manifest, overrides_document


def has_unresolved_override_risks(overrides_document: Any) -> bool:
    return any(
        dimension.risk is None and not dimension.hide_from_scorecard
        for scorecard in overrides_document.scorecards
        for dimension in scorecard.dimensions
    )
