from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from typing import Any

from src.core.exceptions import ConfigError
from src.core.magazine import lifecycle, records as lifecycle_records
from src.core.magazine.digest import packet_digest
from src.core.magazine.reads import ReadPlan, load_read_plan
from src.core.magazine.store import load_edition, load_plan, resolve_issue
from src.core.yaml_utils import load_yaml_mapping


@dataclass(frozen=True, slots=True)
class StatusTrail:
    item_id: str | None
    step: str
    state: str
    detail: str


@dataclass(frozen=True, slots=True)
class IssueStatus:
    program_id: str
    edition_id: str
    issue: int
    trail: tuple[StatusTrail, ...]
    position: dict[str, Any] = field(default_factory=dict)
    blockers: tuple[str, ...] = ()
    lifecycle_next: lifecycle.LifecycleNext | None = None


@dataclass(frozen=True, slots=True)
class NextAction:
    command: str
    reason: str
    actor: str = "agent"
    kind: str = "command"
    argv: tuple[str, ...] = ()
    inputs: dict[str, Any] = field(default_factory=dict)
    handoff: dict[str, Any] | None = None


def issue_status(
    *,
    program_root: Path,
    edition_id: str,
    issue: int,
    now: datetime | None = None,
) -> IssueStatus:
    """Derive the complete governance trail for one newsletter issue."""
    program_root = program_root.resolve()
    edition = load_edition(program_root, edition_id)
    resolved_now = now or datetime.now(timezone.utc)
    loaded_records = lifecycle_records.load_issue(
        program_root,
        edition_id,
        issue,
    )
    try:
        plan = load_plan(program_root, edition_id, issue)
    except (ConfigError, FileNotFoundError):
        plan_path = (
            program_root
            / "magazine"
            / "editions"
            / edition_id
            / "issues"
            / f"issue_{issue:03d}"
            / "plan.yaml"
        )
        if plan_path.exists():
            raise
        plan = None
    intake_mode = _record_plan(loaded_records).get("intake")
    edition_list_intake = _edition_list_intake(program_root, edition_id)
    list_intake = intake_mode in {"list", True} or (
        intake_mode not in {"none", "email"} and edition_list_intake
    )
    intake = None
    intake_progress = None
    if list_intake:
        edition_records = lifecycle_records.load_edition(
            program_root,
            edition_id,
        )
        intake = lifecycle.evaluate_edition(
            edition_records,
            edition,
            resolved_now,
        )
        intake_cycle_complete = (
            intake.next is None
            and intake.position.get("intake") == "status_written"
        )
        intake_progress = _intake_progress_action(
            program_root,
            edition,
            edition_records,
        )
    else:
        intake_cycle_complete = False
    resolved_items = (
        resolve_issue(program_root, edition, plan).items
        if plan is not None
        else ()
    )
    evaluated = lifecycle.evaluate(
        loaded_records,
        resolved_items,
        edition,
        resolved_now,
    )
    issue_next = _with_list_intake(
        evaluated.next,
        list_intake=list_intake
        and (
            intake_mode in {"list", True}
            or intake_cycle_complete
        ),
    )
    intake_item_next = (
        _new_intake_item_action(
            program_root,
            edition_id,
            loaded_records,
        )
        if evaluated.position.get("content") in {"planned", "authoring"}
        else None
    )
    intake_human_next = (
        _intake_human_action(
            program_root,
            edition_id,
            edition_records if intake is not None else None,
        )
        if list_intake
        else None
    )
    lifecycle_trail = (
        _lifecycle_trail(evaluated.position)
        + _record_trail(loaded_records, resolved_items)
    )
    if evaluated.blockers:
        lifecycle_trail += tuple(
            StatusTrail(None, "blocker", "blocked", blocker)
            for blocker in evaluated.blockers
        )
    read_next = _read_progress_action(
        program_root,
        edition,
        issue,
        issue_next,
        list_intake=list_intake,
        recorded_read_ids={
            str(row["read_id"])
            for row in (*loaded_records.receipts, *loaded_records.metrics)
            if row.get("read_id")
        },
    )
    draft_next = _draft_record_action(
        program_root,
        loaded_records,
        program_id=edition.program_id,
        edition_id=edition_id,
        issue=issue,
    )
    if draft_next is not None:
        return IssueStatus(
            edition.program_id,
            edition_id,
            issue,
            lifecycle_trail,
            dict(evaluated.position),
            tuple(evaluated.blockers),
            draft_next,
        )
    selected_next = (
        intake_item_next
        if intake_item_next is not None
        else issue_next
    )
    if not evaluated.blockers:
        if (
            issue_next is not None
            and "--purpose" in issue_next.argv
            and issue_next.argv[
                issue_next.argv.index("--purpose") + 1
            ] == "metrics"
            and intake is not None
            and intake.next is not None
            and tuple(intake.next.argv[:2]) == ("vertex", "doctor")
        ):
            return IssueStatus(
                edition.program_id,
                edition_id,
                issue,
                lifecycle_trail,
                dict(evaluated.position),
                (),
                issue_next,
            )
        if read_next is not None:
            return IssueStatus(
                edition.program_id,
                edition_id,
                issue,
                lifecycle_trail,
                dict(evaluated.position),
                tuple(evaluated.blockers),
                read_next,
            )
        if intake_human_next is not None:
            assert intake is not None
            intake_trail = _lifecycle_trail(intake.position)
            return IssueStatus(
                edition.program_id,
                edition_id,
                issue,
                intake_trail,
                dict(intake.position),
                tuple(intake.blockers),
                intake_human_next,
            )
        if intake_progress is not None and not intake_cycle_complete:
            assert intake is not None
            intake_trail = _lifecycle_trail(intake.position)
            return IssueStatus(
                edition.program_id,
                edition_id,
                issue,
                intake_trail,
                dict(intake.position),
                tuple(intake.blockers),
                intake_progress,
            )
        if intake_item_next is not None:
            selected_next = intake_item_next
            return IssueStatus(
                edition.program_id,
                edition_id,
                issue,
                lifecycle_trail,
                dict(evaluated.position),
                tuple(evaluated.blockers),
                selected_next,
            )
        candidates: list[tuple[int, int, lifecycle.LifecycleNext]] = []
        if (
            intake is not None
            and intake.next is not None
            and not intake_cycle_complete
        ):
            candidates.append((_actor_rank(intake.next.actor), 0, intake.next))
        if read_next is not None:
            candidates.append((_actor_rank(read_next.actor), 1, read_next))
        if issue_next is not None:
            candidates.append(
                (_actor_rank(issue_next.actor), 2, issue_next)
            )
        selected_next = (
            min(candidates, key=lambda candidate: candidate[:2])[2]
            if candidates
            else None
        )
        if intake is not None and selected_next is intake.next:
            intake_trail = _lifecycle_trail(intake.position)
            if intake.blockers:
                intake_trail += tuple(
                    StatusTrail(None, "blocker", "blocked", blocker)
                    for blocker in intake.blockers
                )
            return IssueStatus(
                edition.program_id,
                edition_id,
                issue,
                intake_trail,
                dict(intake.position),
                tuple(intake.blockers),
                intake.next,
            )
    return IssueStatus(
        edition.program_id,
        edition_id,
        issue,
        lifecycle_trail,
        dict(evaluated.position),
        tuple(evaluated.blockers),
        selected_next,
    )


def _actor_rank(actor: str) -> int:
    return 0 if actor == "agent" else 1


def _draft_record_action(
    program_root: Path,
    records: lifecycle_records.LoadedIssueRecords,
    *,
    program_id: str,
    edition_id: str,
    issue: int,
) -> lifecycle.LifecycleNext | None:
    completed = {
        row.get("intent_id")
        for row in records.receipts
        if (
            row.get("record_type") == "observation"
            and row.get("kind") == "draft"
            and row.get("intent_id")
        )
    }
    for intent in reversed(records.receipts):
        intent_id = intent.get("intent_id")
        if (
            intent.get("record_type") != "intent"
            or intent.get("operation") != "save"
            or intent.get("outcome") != "open"
            or intent_id in completed
            or not isinstance(intent_id, str)
        ):
            continue
        configured = os.environ.get("MAGAZINE_DOWNLOADS_DIR")
        if configured:
            downloads = Path(configured).expanduser().resolve()
        else:
            raw = load_yaml_mapping(
                program_root
                / "magazine"
                / "editions"
                / edition_id
                / "edition.yaml",
                required=False,
            )
            magazine = raw.get("magazine")
            configured = (
                magazine.get("downloads_dir")
                if isinstance(magazine, Mapping)
                else None
            )
            downloads = (
                Path(configured).expanduser().resolve()
                if isinstance(configured, str) and configured.strip()
                else (Path.home() / "Downloads").resolve()
            )
        if not (downloads / f"vertex-save-{intent_id}.json").is_file():
            return None
        return lifecycle.LifecycleNext(
            actor="agent",
            kind="command",
            argv=(
                "vertex",
                "magazine",
                "record",
                "--program",
                program_id,
                "--edition",
                edition_id,
                "--draft",
                "--intent",
                intent_id,
                "--issue",
                str(issue),
            ),
            why="Record the completed save download before QA.",
        )
    return None


def _read_progress_action(
    program_root: Path,
    edition: object,
    issue: int,
    issue_next: lifecycle.LifecycleNext | None,
    *,
    list_intake: bool,
    recorded_read_ids: set[str] | None = None,
) -> lifecycle.LifecycleNext | None:
    purpose = None
    if issue_next is not None and "--purpose" in issue_next.argv:
        purpose_index = issue_next.argv.index("--purpose") + 1
        if purpose_index < len(issue_next.argv):
            purpose = issue_next.argv[purpose_index]
    edition_id = str(getattr(edition, "edition_id", ""))
    edition_root = (
        program_root
        / "magazine"
        / "editions"
        / edition_id
    )
    issue_root = (
        edition_root
        / "issues"
        / f"issue_{issue:03d}"
        / "browser"
    )
    intake_root = program_root / "magazine" / "intake"
    recorded = recorded_read_ids or set()
    for receipts_path in intake_root.glob("*/receipts.jsonl"):
        recorded.update(
            str(row["read_id"])
            for row in lifecycle_records.load_issue_records(
                receipts_path,
                issue=0,
                kind="receipt",
            )
            if row.get("read_id")
        )
    page_plans = _read_plans(issue_root.glob("*/plan.json"))
    page_plan = max(
        (
            plan
            for plan in page_plans
            if (
                plan.purpose == purpose
                if purpose in {"pin", "check", "publish", "metrics"}
                else plan.purpose in {"pin", "check", "publish"}
            )
        ),
        key=lambda plan: plan.issued_at,
        default=None,
    )
    if page_plan is None:
        return (
            issue_next
            if purpose in {"pin", "check", "publish"}
            else None
        )
    program_id = str(getattr(edition, "program_id", ""))
    if list_intake and page_plan.purpose in {"pin", "check"}:
        intake_plans = _read_plans(
            intake_root.glob(
                "*/reads/*/plan.json"
            )
        )
        latest_intake = max(
            (plan for plan in intake_plans if plan.purpose == "intake-index"),
            key=lambda plan: plan.issued_at,
            default=None,
        )
        if (
            latest_intake is None
            or latest_intake.issued_at < page_plan.issued_at
        ):
            return lifecycle.LifecycleNext(
                actor="agent",
                kind="command",
                argv=(
                    "vertex", "magazine", "read",
                    "--program", program_id,
                    "--edition", edition_id,
                    "--purpose", "intake-index",
                ),
                why="Refresh the intake index before recording the page read.",
            )
        if latest_intake.read_id not in recorded:
            read_id = latest_intake.read_id
        else:
            if page_plan.read_id in recorded:
                return issue_next
            read_id = page_plan.read_id
    else:
        if page_plan.read_id in recorded:
            return issue_next
        read_id = page_plan.read_id
    summary_paths = (
        issue_root / read_id / "summary.json",
        *intake_root.glob(f"*/reads/{read_id}/summary.json"),
    )
    if not any(path.is_file() for path in summary_paths):
        return None
    return lifecycle.LifecycleNext(
        actor="agent",
        kind="command",
        argv=(
            "vertex", "magazine", "record",
            "--program", program_id,
            "--edition", edition_id,
            "--read", read_id,
        ),
        why="Record the outstanding read plan before continuing.",
    )


def _read_plans(paths: Iterable[Path]) -> tuple[ReadPlan, ...]:
    return tuple(load_read_plan(path) for path in paths)


def _intake_progress_action(
    program_root: Path,
    edition: object,
    records: lifecycle_records.EditionRecords,
) -> lifecycle.LifecycleNext | None:
    plan_rows: list[
        tuple[ReadPlan, Path, Mapping[str, object]]
    ] = []
    for path in sorted(
        (program_root / "magazine" / "intake").glob(
            "*/reads/*/plan.json"
        )
    ):
        summary_path = path.parent / "summary.json"
        if not summary_path.is_file():
            continue
        payload = json.loads(summary_path.read_text(encoding="utf-8"))
        if not isinstance(payload, Mapping):
            continue
        plan_rows.append((load_read_plan(path), summary_path, payload))
    if not plan_rows:
        return None
    recorded = {
        str(row.get("read_id"))
        for row in records.receipts
        if row.get("record_type") == "intake_read"
    }
    indexes = sorted(
        (
            row
            for row in plan_rows
            if row[0].purpose == "intake-index"
        ),
        key=lambda row: row[0].issued_at,
    )
    contents = sorted(
        (
            row
            for row in plan_rows
            if row[0].purpose == "intake-content"
        ),
        key=lambda row: row[0].issued_at,
    )
    if not indexes:
        return None
    index_plan, _index_path, index_summary = indexes[-1]
    program_id = str(getattr(edition, "program_id", ""))
    edition_id = str(getattr(edition, "edition_id", ""))
    index_recorded = index_plan.read_id in recorded
    content = contents[-1] if contents else None
    if not index_recorded and content is not None:
        return lifecycle.LifecycleNext(
            actor="agent",
            kind="command",
            argv=(
                "vertex", "magazine", "record",
                "--program", program_id,
                "--edition", edition_id,
                "--read", index_plan.read_id,
            ),
            why="Record the complete intake index before importing content.",
        )
    if content is not None and content[0].read_id not in recorded:
        return lifecycle.LifecycleNext(
            actor="agent",
            kind="command",
            argv=(
                "vertex", "magazine", "intake", "import",
                "--program", program_id,
                "--edition", edition_id,
                "--read", content[0].read_id,
            ),
            why="Import the completed intake content read.",
        )
    if index_recorded and content is not None:
        return None
    rows = index_summary.get("rows")
    if not isinstance(rows, list):
        return None
    item_ids = tuple(
        str(row.get("id"))
        for row in rows
        if isinstance(row, Mapping) and row.get("id")
    )
    if not item_ids:
        return None
    return lifecycle.LifecycleNext(
        actor="agent",
        kind="command",
        argv=(
            "vertex", "magazine", "read",
            "--program", program_id,
            "--edition", edition_id,
            "--purpose", "intake-content",
            "--items", ",".join(item_ids),
        ),
        why="Read the intake rows identified by the complete index.",
    )


def _intake_human_action(
    program_root: Path,
    edition_id: str,
    records: lifecycle_records.EditionRecords | None,
) -> lifecycle.LifecycleNext | None:
    if records is None:
        return None
    edition_path = (
        program_root
        / "magazine"
        / "editions"
        / edition_id
        / "edition.yaml"
    )
    intake = load_yaml_mapping(edition_path).get("intake")
    if not isinstance(intake, Mapping):
        return None
    list_id = intake.get("list_id")
    if not isinstance(list_id, str) or not list_id.strip():
        return None
    intake_root = program_root / "magazine" / "intake" / list_id.strip()
    completed_intents = {
        str(row.get("intent_id"))
        for row in records.receipts
        if row.get("record_type") == "intake_status_result"
    }
    open_intent = next(
        (
            row
            for row in reversed(records.receipts)
            if row.get("record_type") == "intent"
            and row.get("operation") == "intake_status"
            and row.get("outcome") == "open"
            and str(row.get("intent_id")) not in completed_intents
        ),
        None,
    )
    if open_intent is not None:
        intent_id = open_intent.get("intent_id")
        if not isinstance(intent_id, str) or not intent_id:
            return None
        configured = os.environ.get("MAGAZINE_DOWNLOADS_DIR")
        downloads_dir = (
            Path(configured).expanduser().resolve()
            if configured
            else (Path.home() / "Downloads").resolve()
        )
        result_path = downloads_dir / f"vertex-intake-{intent_id}.json"
        if result_path.is_file():
            return None
        script = intake_root / "scripts" / f"intake-status-{intent_id}.js"
        return lifecycle.LifecycleNext(
            actor="ved",
            kind="handoff",
            handoff={
                "type": "intake-status-script",
                "artifact": str(script),
                "script": str(script),
                "expect": result_path.name,
            },
            why="Run the issued intake status script.",
        )
    if completed_intents:
        return None
    proposals = intake_root / "proposals.yaml"
    if proposals.is_file() and not records.decisions:
        return lifecycle.LifecycleNext(
            actor="ved",
            kind="handoff",
            handoff={
                "type": "intake-vet",
                "artifact": str(proposals),
                "intake_root": str(intake_root),
                "edition_path": str(edition_path),
                "expect": "accepted, needs-info or declined intake decisions",
            },
            why="Review and decide the prepared intake proposals.",
        )
    return None


def _new_intake_item_action(
    program_root: Path,
    edition_id: str,
    records: lifecycle_records.LoadedIssueRecords,
) -> lifecycle.LifecycleNext | None:
    plan = _record_plan(records)
    if plan.get("intake") != "list":
        return None
    if records.releases:
        return None
    placed = {
        item_id
        for item_ids in plan.get("slots", {}).values()
        if isinstance(item_ids, (list, tuple))
        for item_id in item_ids
    }
    raw = load_yaml_mapping(
        program_root
        / "magazine"
        / "editions"
        / edition_id
        / "edition.yaml"
    )
    intake = raw.get("intake")
    if not isinstance(intake, Mapping) or intake.get("enabled") is not True:
        return None
    list_id = intake.get("list_id")
    if not isinstance(list_id, str) or not list_id.strip():
        return None
    intake_root = program_root / "magazine" / "intake" / list_id.strip()
    if placed and not any(item_id.startswith("itm-intake-") for item_id in placed):
        return None
    for item_root in sorted(path for path in intake_root.glob("*") if path.is_dir()):
        kind = _accepted_intake_kind(item_root)
        if kind is None:
            continue
        item_id = f"itm-intake-{item_root.name}"
        item_path = (
            program_root / "magazine" / "items" / f"{item_id}.yaml"
        )
        if item_path.exists():
            item_payload = load_yaml_mapping(item_path)
            revision = item_payload.get("revision")
            if item_id in placed:
                missing = _missing_intake_item_action(
                    program_root,
                    edition_id,
                    records,
                    intake_root,
                )
                if missing is not None:
                    return missing
                lint_path = (
                    program_root
                    / "magazine"
                    / "editions"
                    / edition_id
                    / "issues"
                    / f"issue_{records.issue:03d}"
                    / "lint"
                    / "proposals.yaml"
                )
                if not lint_path.is_file():
                    return lifecycle.LifecycleNext(
                        actor="agent",
                        kind="command",
                        argv=(
                            "vertex",
                            "magazine",
                            "lint",
                            "--program",
                            records.program_id,
                            "--edition",
                            edition_id,
                            "--issue",
                            str(records.issue),
                        ),
                        why="Run authoring lint before issuing owner packets.",
                    )
                preview_path = (
                    lint_path.parent.parent
                    / "render"
                    / "preview.meta.json"
                )
                if not preview_path.is_file():
                    return lifecycle.LifecycleNext(
                        actor="agent",
                        kind="command",
                        argv=(
                            "vertex",
                            "magazine",
                            "render",
                            "--program",
                            records.program_id,
                            "--edition",
                            edition_id,
                            "--issue",
                            str(records.issue),
                        ),
                        why="Render the linted issue for operator preview review.",
                    )
                continue
            if revision == 1:
                return lifecycle.LifecycleNext(
                    actor="agent",
                    kind="command",
                    argv=(
                        "vertex",
                        "magazine",
                        "item",
                        "edit",
                        "--program",
                        records.program_id,
                        "--edition",
                        edition_id,
                        "--item",
                        item_id,
                        "--expect-revision",
                        "1",
                        "--file",
                        str(item_path.resolve()),
                    ),
                    why=f"Review and confirm authored intake item {item_id!r}.",
                )
            if item_id not in placed:
                section = _item_section(raw, kind)
                return lifecycle.LifecycleNext(
                    actor="agent",
                    kind="command",
                    argv=(
                        "vertex",
                        "magazine",
                        "plan",
                        "place",
                        "--program",
                        records.program_id,
                        "--edition",
                        edition_id,
                        "--issue",
                        str(records.issue),
                        "--item",
                        item_id,
                        "--section",
                        section,
                    ),
                    why=f"Place intake-derived item {item_id!r} in the issue.",
                )
            continue
        return _intake_item_new_action(
            program_root,
            edition_id,
            records,
            item_root,
            kind,
        )
    return None


def _accepted_intake_kind(item_root: Path) -> str | None:
    decision_path = item_root / "decision.yaml"
    if not decision_path.is_file():
        return None
    decision = load_yaml_mapping(decision_path)
    fingerprint = decision.get("decided_fingerprint")
    if (
        decision.get("decision") != "Accepted"
        or not isinstance(fingerprint, str)
    ):
        return None
    revision_path = item_root / f"{fingerprint}.yaml"
    if not revision_path.is_file():
        return None
    revision = load_yaml_mapping(revision_path)
    content = revision.get("content")
    if (
        revision.get("id") != item_root.name
        or revision.get("content_sha256") != fingerprint
        or not isinstance(content, Mapping)
    ):
        return None
    kind = str(content.get("Kind", "")).strip().casefold()
    return kind if kind in {"story", "practice", "update"} else None


def _intake_item_new_action(
    program_root: Path,
    edition_id: str,
    records: lifecycle_records.LoadedIssueRecords,
    item_root: Path,
    kind: str,
) -> lifecycle.LifecycleNext:
    item_id = f"itm-intake-{item_root.name}"
    return lifecycle.LifecycleNext(
        actor="agent",
        kind="command",
        argv=(
            "vertex",
            "magazine",
            "item",
            "new",
            "--program",
            records.program_id,
            "--edition",
            edition_id,
            "--id",
            item_id,
            "--kind",
            kind,
            "--from-intake",
            item_root.name,
        ),
        why=f"Create an authored item from accepted intake {item_root.name!r}.",
    )


def _missing_intake_item_action(
    program_root: Path,
    edition_id: str,
    records: lifecycle_records.LoadedIssueRecords,
    intake_root: Path,
) -> lifecycle.LifecycleNext | None:
    for item_root in sorted(path for path in intake_root.glob("*") if path.is_dir()):
        kind = _accepted_intake_kind(item_root)
        if kind is None:
            continue
        item_path = (
            program_root
            / "magazine"
            / "items"
            / f"itm-intake-{item_root.name}.yaml"
        )
        if not item_path.exists():
            return _intake_item_new_action(
                program_root,
                edition_id,
                records,
                item_root,
                kind,
            )
    return None


def _item_section(edition: Mapping[str, object], kind: str) -> str:
    sections = edition.get("sections")
    if isinstance(sections, list):
        for raw_section in sections:
            if not isinstance(raw_section, Mapping):
                continue
            kinds = raw_section.get("kinds")
            section_id = raw_section.get("id")
            if (
                isinstance(section_id, str)
                and isinstance(kinds, (list, tuple))
                and kind in kinds
            ):
                return section_id
    raise ValueError(f"No section accepts intake item kind {kind!r}.")


def _with_list_intake(
    action: lifecycle.LifecycleNext | None,
    *,
    list_intake: bool,
) -> lifecycle.LifecycleNext | None:
    if (
        action is None
        or not list_intake
        or tuple(action.argv[:4]) != ("vertex", "magazine", "plan", "new")
    ):
        return action
    return lifecycle.LifecycleNext(
        actor=action.actor,
        kind=action.kind,
        argv=(*action.argv, "--intake", "list"),
        inputs=action.inputs,
        handoff=action.handoff,
        why=action.why,
    )


def _pending_read_plans(paths: Iterable[Path]) -> tuple[ReadPlan, ...]:
    return tuple(
        plan
        for path in paths
        if not (path.parent / "summary.json").exists()
        for plan in (load_read_plan(path),)
    )


def _edition_list_intake(program_root: Path, edition_id: str) -> bool:
    raw = load_yaml_mapping(
        program_root
        / "magazine"
        / "editions"
        / edition_id
        / "edition.yaml",
        required=False,
    )
    intake = raw.get("intake")
    return isinstance(intake, Mapping) and intake.get("enabled") is True


def _trail_state(value: object) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        state = value.get("state") or value.get("position") or value.get("phase")
        return str(state) if state is not None else "present"
    return "present"


def _lifecycle_trail(
    position: Mapping[str, object],
) -> tuple[StatusTrail, ...]:
    rows: list[StatusTrail] = []
    for field, value in position.items():
        if field == "items" and isinstance(value, dict):
            for item_id, item_value in value.items():
                rows.append(StatusTrail(
                    str(item_id),
                    "position",
                    _trail_state(item_value),
                    f"Item lifecycle position: {_trail_state(item_value)}.",
                ))
            continue
        key, separator, item_id = str(field).partition(":")
        rows.append(StatusTrail(
            (item_id or None) if separator else None,
            key,
            _trail_state(value),
            f"{key} position: {json.dumps(value, default=str, sort_keys=True)}.",
        ))
    return tuple(rows)


def _latest_row(
    rows: tuple[Mapping[str, object], ...],
    predicate,
) -> Mapping[str, object] | None:
    return next((row for row in reversed(rows) if predicate(row)), None)


def _record_trail(
    records: lifecycle_records.IssueRecords,
    items: tuple[Any, ...],
) -> tuple[StatusTrail, ...]:
    rows: list[StatusTrail] = []
    for resolved in items:
        item_id = resolved.item.id
        revision = resolved.item.revision
        digest = packet_digest(resolved, resolved.placement)
        packet = _latest_row(
            _record_packets(records),
            lambda row: row.get("item_id") == item_id,
        )
        packet_ref = (
            packet
            if packet
            and packet.get("item_revision") == revision
            and packet.get("digest") == digest
            else None
        )
        packet_current = packet_ref is not None
        reply = _latest_row(
            records.replies,
            lambda row: row.get("item_id") == item_id,
        )
        reply_ref = (
            reply
            if reply
            and packet_ref
            and reply.get("packet_id") == packet_ref.get("packet_id")
            and reply.get("item_revision") == revision
            and reply.get("digest") == digest
            else None
        )
        reply_current = reply_ref is not None
        approval = _latest_row(
            records.approvals,
            lambda row: row.get("item_id") == item_id,
        )
        approval_ref = (
            approval
            if approval
            and reply_ref
            and approval.get("reply_id") == reply_ref.get("reply_id")
            and approval.get("item_revision") == revision
            and approval.get("digest") == digest
            else None
        )
        approval_current = approval_ref is not None
        rows.extend((
            StatusTrail(
                item_id,
                "revision",
                "current",
                f"Item revision {resolved.item.revision}.",
            ),
            StatusTrail(
                item_id,
                "intake_binding",
                "bound" if _record_plan(records).get("intake") not in {None, "none"}
                else "none",
                (
                    f"Plan intake mode is {_record_plan(records).get('intake')!r}."
                    if _record_plan(records).get("intake") not in {None, "none"}
                    else "No intake row is bound for this item."
                ),
            ),
            StatusTrail(
                item_id,
                "packet_code",
                (
                    str(packet_ref.get("code", "current"))
                    if packet_ref
                    else "stale"
                    if packet
                    else "missing"
                ),
                (
                    f"Packet {packet.get('packet_id', 'unknown')} "
                    f"code {packet.get('code', 'unavailable')}."
                )
                if packet
                else "No current packet is recorded.",
            ),
            StatusTrail(
                item_id,
                "reply",
                (
                    str(reply_ref.get("verdict", "missing"))
                    if reply_ref
                    else "stale"
                    if reply
                    else "missing"
                ),
                (
                    f"Reply {reply.get('reply_id', 'unknown')} from "
                    f"{reply.get('sender', 'unknown sender')}"
                    f"{' (sender mismatch)' if reply.get('sender_not_owner') else ''}."
                )
                if reply
                else "No owner reply is recorded.",
            ),
            StatusTrail(
                item_id,
                "approval",
                "approved" if approval_current else "stale" if approval else "missing",
                (
                    f"Approval {approval.get('approval_id', 'unknown')} is recorded."
                    if approval
                    else "Ved approval is missing."
                ),
            ),
        ))

    pin = _latest_row(
        records.receipts,
        lambda row: row.get("record_type") == "observation"
        and row.get("kind") == "pin",
    )
    epoch = pin.get("pin_epoch") if pin else None
    intent = _latest_row(
        records.receipts,
        lambda row: row.get("record_type") == "intent",
    )
    draft = _latest_row(
        records.receipts,
        lambda row: row.get("record_type") == "observation"
        and row.get("kind") == "draft",
    )
    qa = _latest_row(
        records.receipts,
        lambda row: row.get("record_type") == "qa",
    )
    check = _latest_row(
        records.receipts,
        lambda row: row.get("record_type") == "observation"
        and row.get("kind") == "check",
    )
    publish = _latest_row(
        records.receipts,
        lambda row: row.get("record_type") == "observation"
        and row.get("kind") == "publish",
    )
    send = _latest_row(
        records.receipts,
        lambda row: row.get("record_type") == "send_attempt",
    )
    release = records.releases[-1] if records.releases else None
    rows.extend((
        StatusTrail(
            None,
            "pin_epoch",
            str(epoch) if epoch is not None else "missing",
            f"Current pin epoch is {epoch}." if epoch is not None else "No pin epoch is recorded.",
        ),
        StatusTrail(
            None,
            "intents",
            str(intent.get("outcome", "missing")) if intent else "none",
            json.dumps(intent, default=str, sort_keys=True)
            if intent
            else "No intent is recorded.",
        ),
        StatusTrail(
            None,
            "draft",
            str(draft.get("outcome", draft.get("result", "missing")))
            if draft
            else "missing",
            f"Draft observation: {json.dumps(draft, default=str, sort_keys=True)}."
            if draft
            else "No draft observation is recorded.",
        ),
        StatusTrail(
            None,
            "qa",
            str(qa.get("result", "missing")) if qa else "missing",
            f"QA result: {qa.get('result', 'unknown')}."
            if qa
            else "No QA result is recorded.",
        ),
        StatusTrail(
            None,
            "release",
            str(release.get("state", "missing")) if release else "missing",
            f"Archive revision: {json.dumps(release, default=str, sort_keys=True)}."
            if release
            else "No release is recorded.",
        ),
        StatusTrail(
            None,
            "pre_publish_check",
            str(check.get("result", "missing")) if check else "missing",
            "Pre-publish check is recorded." if check else "No pre-publish check is recorded.",
        ),
        StatusTrail(
            None,
            "publish",
            str(publish.get("result", "missing")) if publish else "missing",
            "Publish observation is recorded." if publish else "No publish observation is recorded.",
        ),
        StatusTrail(
            None,
            "send_attempt",
            str(send.get("status", "missing")) if send else "none",
            f"Send attempt {send.get('attempt_id', 'unknown')}: {send.get('status', 'unknown')}."
            if send
            else "No send attempt is recorded.",
        ),
        StatusTrail(
            None,
            "metrics",
            "recorded" if records.metrics else "missing",
            f"{len(records.metrics)} metric observation(s).",
        ),
    ))
    return tuple(rows)


def _record_plan(
    records: lifecycle_records.IssueRecords,
) -> Mapping[str, object]:
    value = getattr(records, "plan", {})
    return value if isinstance(value, Mapping) else {}


def _record_packets(
    records: lifecycle_records.IssueRecords,
) -> tuple[Mapping[str, object], ...]:
    value = getattr(records, "packets", ())
    return value if isinstance(value, tuple) else tuple(value)


def next_action(status: IssueStatus) -> NextAction:
    """Expose the action derived by the single lifecycle evaluation."""
    candidate = status.lifecycle_next
    if candidate is None:
        return NextAction(
            command=(
                f"vertex doctor --edition {status.edition_id} "
                "--magazine --format json"
            ),
            reason="Run the completed-issue magazine doctor check.",
            argv=(
                "vertex",
                "doctor",
                "--edition",
                status.edition_id,
                "--magazine",
                "--format",
                "json",
            ),
        )
    return NextAction(
        command=" ".join(candidate.argv),
        reason=candidate.why,
        actor=candidate.actor,
        kind=candidate.kind,
        argv=tuple(candidate.argv),
        inputs=dict(candidate.inputs),
        handoff=dict(candidate.handoff) if candidate.handoff is not None else None,
    )


def status_json(
    status: IssueStatus,
    ved_minutes: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return the 6.15 JSON contract without independently reordering state."""
    action = status.lifecycle_next
    if action is not None:
        next_payload: dict[str, Any] = {
            "actor": action.actor,
            "kind": action.kind,
            "argv": list(action.argv),
            "inputs": dict(action.inputs),
            "handoff": (
                dict(action.handoff) if action.handoff is not None else None
            ),
            "why": action.why,
        }
    else:
        selected = next_action(status)
        next_payload = {
            "actor": selected.actor,
            "kind": selected.kind,
            "argv": list(selected.argv or tuple(selected.command.split())),
            "inputs": selected.inputs,
            "handoff": selected.handoff,
            "why": selected.reason,
        }
    return {
        "position": dict(status.position),
        "blockers": list(status.blockers),
        "next": next_payload,
        "ved_minutes": dict(ved_minutes or {}),
    }
__all__ = [
    "IssueStatus",
    "NextAction",
    "StatusTrail",
    "issue_status",
    "next_action",
    "status_json",
]
