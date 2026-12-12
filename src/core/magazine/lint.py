from __future__ import annotations

import os
import re
from dataclasses import dataclass, replace
from pathlib import Path

import yaml

from src.core.config_loader import EditorialRules
from src.core.magazine.approvals import load_owner_approvals
from src.core.magazine.gates import (
    GateContext,
    _unreferenced_number_matches,
    evaluate_for_mode,
)
from src.core.magazine.models import GateResult, ResolvedIssue, TextOrigin
from src.core.magazine.packets import latest_packet
from src.core.magazine.paths import resolve_issue_root
from src.core.magazine.renderer import render_issue
from src.core.magazine.replies import current_replies, load_replies
from src.core.magazine.store import load_edition, load_plan, resolve_issue
from src.core.magazine.traversal import iter_text_spans
from src.core.yaml_utils import load_yaml_mapping


@dataclass(frozen=True, slots=True)
class LintProposal:
    proposal_id: str
    item_id: str | None
    path: str
    reason: str
    original: str
    replacement: str
    start: int
    end: int
    context: str


@dataclass(frozen=True, slots=True)
class LintReport:
    issue: int
    gate_results: tuple[GateResult, ...]
    proposals: tuple[LintProposal, ...]
    proposals_path: Path


def run_lint(
    *,
    program_root: Path,
    edition_id: str,
    issue: int,
    editorial_rules: object,
    registry_names: tuple[str, ...],
) -> LintReport:
    """Run authoring gates and write source-safe lint proposals."""
    if not isinstance(editorial_rules, EditorialRules):
        raise TypeError("editorial_rules must be EditorialRules.")
    program_root = program_root.resolve()
    edition = load_edition(program_root, edition_id)
    plan = load_plan(program_root, edition_id, issue)
    resolved = resolve_issue(program_root, edition, plan)
    issue_root = resolve_issue_root(
        program_root.parent,
        program_root.name,
        edition_id,
        issue,
    )
    packets = []
    for item in resolved.items:
        packet = latest_packet(
            issue_root / "packets.jsonl",
            program_id=edition.program_id,
            edition_id=edition_id,
            issue=issue,
            item_id=item.item.id,
        )
        if packet is None:
            continue
        packets.append(packet)
    replies = current_replies(load_replies(issue_root / "replies.jsonl"))
    approvals = load_owner_approvals(issue_root / "approvals.jsonl")
    context = GateContext(
        issue=resolved,
        packets=tuple(packets),
        attestations=(),
        replies=replies,
        approvals=approvals,
        editorial_rules=editorial_rules,
        stage="render",
        registry_names=tuple(registry_names),
        ado_binding=_ado_binding(program_root),
    )
    pre_render = tuple(
        result
        for result in evaluate_for_mode(context, "preview")
        if result.gate_id != "QG-4"
    )
    if all(result.passed for result in pre_render):
        artifacts = render_issue(resolved, pre_render, "1.0.0")
        gate_results = evaluate_for_mode(
            GateContext(
                issue=resolved,
                packets=tuple(packets),
                attestations=(),
                replies=replies,
                approvals=approvals,
                editorial_rules=editorial_rules,
                stage="render",
                rendered_text=artifacts.preview_html,
                registry_names=tuple(registry_names),
                ado_binding=_ado_binding(program_root),
            ),
            "preview",
        )
    else:
        gate_results = pre_render
    proposals = tuple(_proposals(resolved, gate_results))
    proposals_path = issue_root / "lint" / "proposals.yaml"
    payload = {
        "schema_version": "1.0",
        "edition_id": edition_id,
        "issue": issue,
        "proposals": [
            {
                "proposal_id": proposal.proposal_id,
                "item_id": proposal.item_id,
                "path": proposal.path,
                "reason": proposal.reason,
                "original": proposal.original,
                "replacement": proposal.replacement,
                "start": proposal.start,
                "end": proposal.end,
                "context": proposal.context,
            }
            for proposal in proposals
        ],
    }
    proposals_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = proposals_path.with_name(f".{proposals_path.name}.tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            yaml.safe_dump(payload, handle, sort_keys=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, proposals_path)
    finally:
        temporary.unlink(missing_ok=True)
    return LintReport(issue, gate_results, proposals, proposals_path)


def _ado_binding(program_root: Path) -> tuple[str, str] | None:
    path = program_root / "program.yaml"
    if not path.is_file():
        return None
    raw = load_yaml_mapping(path)
    ado = raw.get("ado")
    if not isinstance(ado, dict):
        return None
    organization = ado.get("organization") or ado.get("org")
    project = ado.get("project")
    if isinstance(organization, str) and organization.strip() and (
        isinstance(project, str) and project.strip()
    ):
        return organization, project
    return None


def _proposals(
    issue: ResolvedIssue,
    gate_results: tuple[GateResult, ...],
) -> list[LintProposal]:
    proposals: list[LintProposal] = []
    diagnostics = tuple(
        diagnostic
        for result in gate_results
        for diagnostic in result.diagnostics
    )
    number_paths = {
        diagnostic.split(":", 1)[0]
        for diagnostic in diagnostics
        if "unreferenced number in authored prose" in diagnostic
    }
    name_paths = {
        diagnostic.split(":", 1)[0]
        for diagnostic in diagnostics
        if "registry display name" in diagnostic
    }
    label_paths = {
        diagnostic.split(":", 1)[0]
        for diagnostic in diagnostics
        if "evidence label" in diagnostic
    }
    registry_by_name = {
        person.display_name.casefold(): person
        for person in issue.registry_slice.values()
    }
    for span in iter_text_spans(issue):
        if span.origin is not TextOrigin.AUTHORED:
            continue
        for match in (
            _unreferenced_number_matches(
                span.text,
                span.path,
                issue.edition.identifier_formats,
            )
            if span.path in number_paths
            else ()
        ):
            proposals.append(
                LintProposal(
                    proposal_id="",
                    item_id=span.item_id,
                    path=span.path,
                    reason=(
                        "Move the authored number into a sourced fact with a locator; "
                        "do not publish the proposed placeholder until evidence exists."
                    ),
                    original=span.text,
                    replacement=(
                        span.text[: match.start()]
                        + "{{fact:source-required}}"
                        + span.text[match.end() :]
                    ),
                    start=match.start(),
                    end=match.end(),
                    context=span.text,
                )
            )
        for label in (
            issue.edition.evidence_labels.values()
            if span.path in label_paths
            else ()
        ):
            for match in re.finditer(
                rf"\(\s*{re.escape(str(label))}\s*\)",
                span.text,
                flags=re.IGNORECASE,
            ):
                proposals.append(
                    LintProposal(
                        proposal_id="",
                        item_id=span.item_id,
                        path=span.path,
                        reason="Remove the typed evidence label from authored prose.",
                        original=span.text,
                        replacement=(
                            span.text[: match.start() - 1]
                            + span.text[match.end() :]
                            if match.start() > 0
                            and span.text[match.start() - 1] == " "
                            else span.text[: match.start()] + span.text[match.end() :]
                        ),
                        start=(
                            match.start() - 1
                            if match.start() > 0
                            and span.text[match.start() - 1] == " "
                            else match.start()
                        ),
                        end=match.end(),
                        context=span.text,
                    )
                )
        for person in registry_by_name.values() if span.path in name_paths else ():
            name = person.display_name
            for match in re.finditer(re.escape(name), span.text, flags=re.IGNORECASE):
                proposals.append(
                    LintProposal(
                        proposal_id="",
                        item_id=span.item_id,
                        path=span.path,
                        reason="Replace the copied registry display name with a person placeholder.",
                        original=span.text,
                        replacement=(
                            span.text[: match.start()]
                            + f"{{{{person:{person.entity_id}}}}}"
                            + span.text[match.end() :]
                        ),
                        start=match.start(),
                        end=match.end(),
                        context=span.text,
                    )
                )
    counters: dict[str, int] = {}
    identified: list[LintProposal] = []
    for proposal in proposals:
        if proposal.item_id is None:
            identified.append(proposal)
            continue
        counters[proposal.item_id] = counters.get(proposal.item_id, 0) + 1
        proposal_id = f"{proposal.item_id}-f{counters[proposal.item_id]}"
        identified.append(
            replace(
                proposal,
                proposal_id=proposal_id,
                replacement=proposal.replacement.replace(
                    "source-required", proposal_id
                ),
            )
        )
    return identified


__all__ = ["LintProposal", "LintReport", "run_lint"]
