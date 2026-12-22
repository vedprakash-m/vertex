from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Mapping, Sequence
import yaml

if os.name != "nt":
    import pty
    import select


@dataclass(frozen=True, slots=True)
class PtyResult:
    returncode: int
    output: str
    handoffs: tuple[Mapping[str, object], ...] = ()
    commands: tuple[Mapping[str, object], ...] = ()


ALLOWED_STATUS_ACTORS = frozenset({"agent", "ved"})
LIFECYCLE_INPUT_FIXTURES = {
    "date": {
        1: "2026-12-15",
        2: "2027-01-19",
    },
    "item": "itm-local",
    "section": "spotlight",
    "page_url": (
        "https://program-b.invalid/teams/notes/"
        "SitePages/synthetic-newsletter.aspx"
    ),
    "result": "pass",
    "code": "none",
    "note": "Synthetic lane seed.",
    "intent_id": "intake-status-seed",
}
ALLOWED_STATUS_ROUTES = frozenset(
    {
        "approve",
        "doctor",
        "feedback",
        "intake",
        "item",
        "lint",
        "packets",
        "plan",
        "qa",
        "read",
        "record",
        "render",
        "replies",
        "send",
        "status",
        "withdraw",
    }
)
_HANDOFF_PREFIX = "HANDOFF "
_ACTION_PREFIX = "ACTION "


def _command_handoffs(output: str) -> tuple[Mapping[str, object], ...]:
    handoffs: list[Mapping[str, object]] = []
    for line in output.splitlines():
        if not line.startswith(_HANDOFF_PREFIX):
            continue
        payload = json.loads(line.removeprefix(_HANDOFF_PREFIX))
        if not isinstance(payload, dict):
            raise AssertionError("HANDOFF output must be an object.")
        if payload.get("kind") != "handoff" or not isinstance(
            payload.get("handoff"), dict
        ):
            raise AssertionError("HANDOFF output must declare a handoff.")
        handoffs.append(payload)
    return tuple(handoffs)


def _command_actions(output: str) -> tuple[Mapping[str, object], ...]:
    actions: list[Mapping[str, object]] = []
    for line in output.splitlines():
        if not line.startswith(_ACTION_PREFIX):
            continue
        payload = json.loads(line.removeprefix(_ACTION_PREFIX))
        if not isinstance(payload, dict):
            raise AssertionError("ACTION output must be an object.")
        if payload.get("kind") != "command" or not isinstance(
            payload.get("argv"), list
        ):
            raise AssertionError("ACTION output must declare a command.")
        actions.append(payload)
    return tuple(actions)


def _edited_item_fixture(
    argv: Sequence[str],
    *,
    env: Mapping[str, str],
    transcript: Path,
) -> str:
    values = list(argv)
    programs_root = env.get("VERTEX_PROGRAMS_ROOT")
    if not programs_root:
        raise AssertionError("item edit fixture requires VERTEX_PROGRAMS_ROOT.")
    try:
        program = values[values.index("--program") + 1]
        item_id = values[values.index("--item") + 1]
    except (ValueError, IndexError) as error:
        raise AssertionError("item edit fixture requires program and item.") from error
    source = (
        Path(programs_root)
        / program
        / "magazine"
        / "items"
        / f"{item_id}.yaml"
    )
    target = transcript.parent / f"{item_id}-edit.yaml"
    target.write_bytes(source.read_bytes())
    return str(target)


def _mailbox_path(transcript: Path) -> Path:
    return transcript.with_suffix(".mailbox.json")


def _read_harness_jsonl(path: Path) -> list[dict[str, object]]:
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _simulate_outlook_handoff(
    action: Mapping[str, object],
    *,
    transcript: Path,
) -> PtyResult:
    handoff = action.get("handoff")
    if not isinstance(handoff, Mapping):
        raise AssertionError("Outlook handoff payload is missing.")
    artifact = handoff.get("artifact")
    if not isinstance(artifact, str) or not artifact:
        raise AssertionError("Outlook handoff artifact is missing.")
    packets_dir = Path(artifact)
    packets_path = packets_dir.parent / "packets.jsonl"
    packets = _read_harness_jsonl(packets_path)
    if not packets:
        raise AssertionError("Outlook handoff has no packet records.")
    program_root = packets_dir.parents[5]
    from src.core.magazine.packets import _owner_emails

    owner_emails = _owner_emails(program_root)
    replies_path = packets_dir.parent / "replies.jsonl"
    existing_replies = _read_harness_jsonl(replies_path)
    answered_packet_ids = {
        str(row.get("packet_id"))
        for row in existing_replies
    }
    current: dict[str, dict[str, object]] = {}
    for packet in packets:
        current[str(packet["item_id"])] = packet
    fixture_root = transcript.parent / "reply-fixtures"
    fixture_root.mkdir(parents=True, exist_ok=True)
    mailbox: list[dict[str, object]] = []
    for index, packet in enumerate(current.values()):
        packet_id = str(packet["packet_id"])
        if packet_id in answered_packet_ids:
            continue
        verdict = (
            "edit"
            if index == 0 and not existing_replies
            else "yes"
        )
        excerpt_path = fixture_root / f"{packet_id}.txt"
        excerpt_path.write_text(
            (
                "Please revise this item."
                if verdict == "edit"
                else "Yes, this is accurate."
            ),
            encoding="utf-8",
        )
        sender = owner_emails.get(str(packet["owner_entity_id"]))
        if sender is None:
            raise AssertionError(
                f"Packet owner {packet['owner_entity_id']!r} has no fixture email."
            )
        mailbox.append(
            {
                "program_id": packet["program_id"],
                "edition_id": packet["edition_id"],
                "issue": packet["issue"],
                "code": packet["reply_code"],
                "verdict": verdict,
                "sender": sender,
                "received": (
                    datetime(2026, 12, 12, 18, tzinfo=timezone.utc)
                    + timedelta(minutes=index)
                ).isoformat(),
                "excerpt_file": str(excerpt_path),
                "message_id": f"message-{packet_id}",
            }
        )
    mailbox_path = _mailbox_path(transcript)
    mailbox_path.write_text(
        json.dumps(mailbox, sort_keys=True, separators=(",", ":")),
        encoding="utf-8",
    )
    return PtyResult(
        0,
        json.dumps(
            {
                "mailbox": str(mailbox_path),
                "replies": len(mailbox),
            },
            sort_keys=True,
        ),
        commands=_mailbox_reply_commands(mailbox),
    )


def _simulate_reply_search_handoff(
    action: Mapping[str, object],
    *,
    transcript: Path,
) -> PtyResult:
    mailbox_path = _mailbox_path(transcript)
    mailbox = (
        json.loads(mailbox_path.read_text(encoding="utf-8"))
        if mailbox_path.exists()
        else []
    )
    if not isinstance(mailbox, list):
        raise AssertionError("Simulated mailbox must contain a list.")
    commands = _mailbox_reply_commands(mailbox)
    return PtyResult(
        0,
        json.dumps(
            {"mailbox": str(mailbox_path), "commands": len(commands)},
            sort_keys=True,
        ),
        commands=commands,
    )


def _mailbox_reply_commands(
    mailbox: list[object],
) -> tuple[Mapping[str, object], ...]:
    commands: list[Mapping[str, object]] = []
    for row in mailbox:
        if not isinstance(row, dict):
            raise AssertionError("Simulated mailbox reply must be an object.")
        argv = [
            "vertex",
            "magazine",
            "replies",
            "add",
            "--program",
            str(row["program_id"]),
            "--edition",
            str(row["edition_id"]),
            "--issue",
            str(row["issue"]),
            "--code",
            str(row["code"]),
            "--verdict",
            str(row["verdict"]),
            "--from",
            str(row["sender"]),
            "--received",
            str(row["received"]),
            "--excerpt-file",
            str(row["excerpt_file"]),
        ]
        if row.get("message_id"):
            argv.extend(("--message-id", str(row["message_id"])))
        commands.append(
            {
                "actor": "agent",
                "kind": "command",
                "argv": argv,
                "inputs": {},
                "handoff": None,
                "why": f"Record owner reply {row['code']} with its excerpt.",
            }
        )
    return tuple(commands)


def _simulate_sharepoint_copy_handoff(
    action: Mapping[str, object],
) -> PtyResult:
    handoff = action.get("handoff")
    if not isinstance(handoff, Mapping):
        raise AssertionError("SharePoint copy handoff payload is missing.")
    return PtyResult(
        0,
        json.dumps({"copied": True}, sort_keys=True),
        commands=(
            {
                "actor": "agent",
                "kind": "command",
                "argv": [
                    "vertex",
                    "magazine",
                    "read",
                    "--program",
                    str(handoff["program_id"]),
                    "--edition",
                    str(handoff["edition_id"]),
                    "--issue",
                    str(handoff["issue"]),
                    "--purpose",
                    "pin",
                    "--page-url",
                    "<page_url>",
                ],
                "inputs": {
                    "page_url": (
                        "SharePoint issue page URL "
                        "(external input: operator)"
                    )
                },
                "handoff": None,
                "why": "Pin the copied SharePoint issue page.",
            },
        ),
    )


def run_status_in_process(
    runner,
    argv: Sequence[str],
    *,
    env: Mapping[str, str] | None = None,
) -> dict[str, object]:
    from cli import app

    values = list(argv)
    if values and values[0] != "magazine":
        values.insert(0, "magazine")
    result = runner.invoke(app, values, env=dict(env) if env else None)
    if result.exit_code != 0:
        raise AssertionError(
            result.output or repr(result.exception)
        ) from result.exception
    return parse_status_payload(result.output)


def parse_status_payload(output: str) -> dict[str, object]:
    clean_output = re.sub(
        r"\x1b\[[0-?]*[ -/]*[@-~]",
        "",
        output,
    ).strip()
    payload = json.loads(clean_output)
    if not isinstance(payload, dict):
        raise AssertionError("status --json must return an object")
    return payload


def validate_status_action(
    payload: Mapping[str, object],
    *,
    allowed_routes: frozenset[str] = ALLOWED_STATUS_ROUTES,
) -> Mapping[str, object]:
    action = payload.get("next")
    if not isinstance(action, Mapping):
        raise AssertionError("status --json must contain a next action")
    kind = action.get("kind")
    if kind not in {"command", "handoff"}:
        raise AssertionError("status next action must be a command or handoff")
    actor = action.get("actor")
    if actor not in ALLOWED_STATUS_ACTORS:
        raise AssertionError(f"status next action has unknown actor {actor!r}")
    if kind == "command":
        argv = action.get("argv")
        if not isinstance(argv, list) or not argv or not all(
            isinstance(value, str) for value in argv
        ):
            raise AssertionError("status next action argv must be a string list")
        route = status_action_route(action)
        if route not in allowed_routes:
            raise AssertionError(
                f"status next action route is not allowlisted: {route!r}"
            )
    elif not isinstance(action.get("handoff"), dict):
        raise AssertionError("status handoff action must contain a handoff object")
    if not isinstance(action.get("inputs"), dict):
        raise AssertionError("status next action inputs must be an object")
    if "handoff" not in action:
        raise AssertionError("status next action is missing handoff")
    why = action.get("why")
    if not isinstance(why, str) or not why.strip():
        raise AssertionError("status next action is missing a reason")
    if not isinstance(payload.get("position"), dict):
        raise AssertionError("status position must be an object")
    if not isinstance(payload.get("blockers"), list):
        raise AssertionError("status blockers must be a list")
    if not isinstance(payload.get("ved_minutes"), dict):
        raise AssertionError("status ved_minutes must be an object")
    return action


def status_action_route(action: Mapping[str, object]) -> str:
    if action.get("kind") == "handoff":
        return "handoff"
    argv = action.get("argv")
    if not isinstance(argv, list):
        raise AssertionError("status next action argv is missing")
    try:
        magazine_index = argv.index("magazine")
    except ValueError as error:
        if len(argv) > 1 and argv[0] in {"vertex", "vx"}:
            return str(argv[1])
        raise AssertionError("status next action is not an executable command") from error
    if magazine_index + 1 >= len(argv):
        raise AssertionError("status next action is missing its route")
    return str(argv[magazine_index + 1])


def status_action_signature(action: Mapping[str, object]) -> str:
    if action.get("kind") == "handoff":
        handoff = action.get("handoff")
        if not isinstance(handoff, Mapping):
            raise AssertionError("handoff action payload is missing")
        handoff_type = str(handoff.get("type", "unknown"))
        artifact = str(handoff.get("artifact") or "")
        if handoff_type == "run_script" and artifact.startswith("scripts/save-"):
            return "handoff:save-script"
        if handoff_type == "run_script" and "intake-status" in artifact:
            return "handoff:intake-status-script"
        if (
            handoff_type == "ui_action"
            and "SharePoint page is published"
            in str(handoff.get("expect", ""))
        ):
            return "handoff:publish"
        return f"handoff:{handoff_type}"
    argv = action.get("argv")
    if not isinstance(argv, list):
        raise AssertionError("status command action argv is missing")
    route = status_action_route(action)
    if "magazine" in argv:
        tail = [str(value) for value in argv[argv.index("magazine") + 1 :]]
    elif len(argv) > 1 and argv[0] in {"vertex", "vx"}:
        tail = [str(value) for value in argv[1:]]
    else:
        raise AssertionError("status action is not an executable command")
    if route in {"plan", "item", "replies", "intake"} and len(tail) > 1:
        if route == "intake" and "--status-result" in tail:
            return "intake:import:status-result"
        if route == "intake" and tail[1] == "vet" and "--propose" in tail:
            return "intake:vet:propose"
        return ":".join(tail[:2])
    if route == "read" and "--purpose" in tail:
        purpose = tail[tail.index("--purpose") + 1]
        if purpose == "metrics" and "--interval" in tail:
            purpose += ":" + tail[tail.index("--interval") + 1]
        return f"read:{purpose}"
    if route == "record":
        for mode in ("pin", "draft", "check", "publish", "metrics"):
            if f"--{mode}" in tail:
                return f"record:{mode}"
        return "record:read"
    if route == "approve" and "--stage" in tail:
        return "approve:" + tail[tail.index("--stage") + 1]
    if route == "packets" and "--reminders" in tail:
        return "packets:reminders"
    return route


def seed_segment_workspace(
    program_root: Path,
    *,
    segment: str,
    edition: str,
    issue: int,
    segment_step: str | None = None,
    downloads_dir: Path,
) -> None:
    completed_fields = {
        "authoring": (),
        "lifecycle_records": ("replies", "reply_excerpts"),
        "reads_writes": ("replies", "reply_excerpts", "approvals"),
        "analytics_intake": (
            "receipts",
            "replies",
            "reply_excerpts",
            "approvals",
            "releases",
        ),
        "status_doctor": (
            "receipts",
            "replies",
            "reply_excerpts",
            "approvals",
            "metrics",
            "releases",
        ),
        "issue2_intake": (
            "receipts",
            "replies",
            "reply_excerpts",
            "approvals",
            "releases",
        ),
    }
    if segment not in completed_fields:
        raise AssertionError(f"Unknown magazine lane segment: {segment}")
    _seed_completed_intake(
        program_root,
        edition=edition,
        complete_status_result=segment != "analytics_intake",
        downloads_dir=downloads_dir,
    )
    packets = ()
    if segment in {
        "reads_writes",
        "lifecycle_records",
        "analytics_intake",
        "issue2_intake",
        "status_doctor",
    }:
        packets = _seed_completed_authoring_rows(
            program_root,
            edition=edition,
            issue=issue,
        )
    if segment == "lifecycle_records":
        _seed_pinned_issue(program_root, edition=edition, issue=issue)
    if segment in {"analytics_intake", "issue2_intake", "status_doctor"}:
        _seed_sent_issue(
            program_root,
            edition=edition,
            issue=issue,
            packets=packets,
            mark_sent=segment != "issue2_intake",
        )


def _seed_completed_authoring_rows(
    program_root: Path,
    *,
    edition: str,
    issue: int,
) -> tuple[object, ...]:
    from datetime import datetime, timezone

    from src.core.magazine.digest import packet_digest
    from src.core.magazine.packets import (
        Packet,
        append_packet,
    )
    from src.core.magazine.replies import (
        ReplyExcerpt,
        ReplyRecord,
        append_reply,
        append_reply_excerpt,
    )
    from src.commands import magazine_authoring
    from src.core.magazine.store import (
        load_edition,
        load_item,
        load_plan,
        resolve_issue,
        write_item,
    )
    from src.core.yaml_utils import load_yaml_mapping

    config = load_edition(program_root, edition)
    edition_payload = load_yaml_mapping(
        program_root / "magazine" / "editions" / edition / "edition.yaml"
    )
    intake = edition_payload.get("intake")
    if not isinstance(intake, dict) or intake.get("enabled") is not True:
        raise AssertionError("Completed authoring seed requires list intake.")
    intake_root = (
        program_root / "magazine" / "intake" / str(intake["list_id"])
    )
    accepted = next(
        (
            path
            for path in sorted(intake_root.iterdir())
            if path.is_dir()
            and (path / "decision.yaml").is_file()
            and load_yaml_mapping(path / "decision.yaml").get("decision")
            == "Accepted"
        ),
        None,
    )
    if accepted is None:
        raise AssertionError("Completed authoring seed requires accepted intake.")
    item_id = f"itm-intake-{accepted.name}"
    item_path = program_root / "magazine" / "items" / f"{item_id}.yaml"
    if not item_path.exists():
        magazine_authoring.item_new_command(
            program_root.name,
            edition,
            "story",
            item_id,
            from_intake=accepted.name,
        )
        write_item(program_root, load_item(program_root, item_id))
    plan_path = (
        program_root
        / "magazine"
        / "editions"
        / edition
        / "issues"
        / f"issue_{issue:03d}"
        / "plan.yaml"
    )
    plan_payload = load_yaml_mapping(plan_path)
    slots = {
        str(section_id): []
        for section_id in plan_payload.get("slots", {})
        if isinstance(section_id, str)
    }
    slots["spotlight"] = [item_id]
    plan_payload["slots"] = slots
    plan_payload["about_latest"] = {"group-b": item_id}
    plan_path.write_text(
        yaml.safe_dump(dict(plan_payload), sort_keys=False),
        encoding="utf-8",
    )
    plan = load_plan(program_root, edition, issue)
    resolved = resolve_issue(program_root, config, plan)
    issue_root = (
        program_root
        / "magazine"
        / "editions"
        / edition
        / "issues"
        / f"issue_{issue:03d}"
    )
    seeded_at = datetime(2026, 12, 12, tzinfo=timezone.utc)
    packets = tuple(
        Packet(
            packet_id=f"pkt-seed-{index:03d}",
            program_id=program_root.name,
            edition_id=edition,
            issue=issue,
            item_id=item.item.id,
            item_revision=item.item.revision,
            owner_entity_id=item.owner.entity_id,
            digest=packet_digest(
                item,
                item.placement,
                evidence_labels=config.evidence_labels,
                tiles=plan.tiles,
            ),
            resolved_item=item,
            created_at=seeded_at,
            reply_code=f"A{index}-"
            + packet_digest(
                item,
                item.placement,
                evidence_labels=config.evidence_labels,
                tiles=plan.tiles,
            )[:6],
        )
        for index, item in enumerate(resolved.items, start=1)
    )
    for index, packet in enumerate(packets, start=1):
        append_packet(issue_root / "packets.jsonl", packet)
        reply_id = f"rpl-seed-{index:03d}"
        append_reply(
            issue_root / "replies.jsonl",
            ReplyRecord(
                reply_id=reply_id,
                code=packet.reply_code,
                packet_id=packet.packet_id,
                item_id=packet.item_id,
                item_revision=packet.item_revision,
                digest=packet.digest,
                owner_entity_id=packet.owner_entity_id,
                verdict="yes",
                sender=f"owner-{index}@example.invalid",
                sender_not_owner=True,
                received_at=seeded_at,
                message_id=f"seed-message-{index}",
                recorded_at=seeded_at,
            ),
        )
        append_reply_excerpt(
            issue_root / "reply_excerpts.jsonl",
            ReplyExcerpt(
                reply_id=reply_id,
                text="Approved for publication.",
            ),
        )
    lint_path = issue_root / "lint" / "proposals.yaml"
    lint_path.parent.mkdir(parents=True, exist_ok=True)
    lint_path.write_text(
        "schema_version: '1.0'\nproposals: []\n",
        encoding="utf-8",
    )
    render_root = issue_root / "render"
    render_root.mkdir(parents=True, exist_ok=True)
    (render_root / "preview.html").write_text(
        "<html><body>Synthetic preview.</body></html>\n",
        encoding="utf-8",
    )
    (render_root / "preview.meta.json").write_text(
        '{"schema_version":"1.0","gates":[]}\n',
        encoding="utf-8",
    )
    return packets


def _seed_completed_intake(
    program_root: Path,
    *,
    edition: str,
    complete_status_result: bool,
    downloads_dir: Path,
) -> None:
    from datetime import datetime, timezone

    from src.commands.magazine_intake import write_intake_status_script
    from src.core.jsonl_utils import read_jsonl_records
    from src.core.magazine.intake import (
        decide_intake_rows,
        import_intake_read,
        import_intake_status_result,
    )
    from src.core.yaml_utils import load_yaml_mapping

    edition_path = (
        program_root
        / "magazine"
        / "editions"
        / edition
        / "edition.yaml"
    )
    config = load_yaml_mapping(edition_path)["intake"]
    assert isinstance(config, dict)
    list_id = str(config["list_id"])
    intake_root = program_root / "magazine" / "intake" / list_id
    observed_at = datetime(2026, 12, 12, 11, 0, tzinfo=timezone.utc)
    content = {
        "Title": "Synthetic intake item",
        "Owner": "person@example.invalid",
        "Team": "Program B",
        "Kind": "story",
        "Problem": "Synthetic problem",
        "What changed": "Synthetic change",
        "Before and after": "Synthetic outcome",
        "Evidence": "Synthetic evidence",
        "Try it": "Synthetic practice",
        "Restricted content": "no",
    }
    encoded_content = json.dumps(
        content,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    fingerprint = hashlib.sha256(encoded_content).hexdigest()
    import_intake_read(
        intake_root,
        {
            "schema_version": "3.0",
            "read_id": "intake-index-seed",
            "purpose": "intake-index",
            "pin_epoch": 0,
            "list_id": list_id,
            "observed_at": observed_at.isoformat(),
            "runner": "agent",
            "calls": [],
            "signed_in": {
                "id": "operator",
                "login": "operator@example.invalid",
                "email": "operator@example.invalid",
            },
            "complete": True,
            "count": 1,
            "summary_digest": "a" * 64,
            "rows": [
                {
                    "id": "1",
                    "etag": '"1"',
                    "modified": observed_at.isoformat(),
                    "content_sha256": fingerprint,
                }
            ],
        },
    )
    import_intake_read(
        intake_root,
        {
            "schema_version": "3.0",
            "read_id": "intake-content-seed",
            "purpose": "intake-content",
            "pin_epoch": 0,
            "list_id": list_id,
            "observed_at": observed_at.isoformat(),
            "runner": "agent",
            "calls": [],
            "summary_digest": "b" * 64,
            "signed_in": {
                "id": "operator",
                "login": "operator@example.invalid",
                "email": "operator@example.invalid",
            },
            "rows": [
                {
                    "id": "1",
                    "etag": '"1"',
                    "content": content,
                    "content_sha256": fingerprint,
                    "status": "New",
                    "status_note": "",
                    "issue": "",
                }
            ],
        },
    )
    rows = decide_intake_rows(
        intake_root,
        (
            {
                "id": "1",
                "decision": "Accepted",
                "reasoning": "Synthetic accepted intake.",
                "note": "Accepted for the synthetic issue.",
            },
        ),
        login={
            "id": "operator",
            "login": "operator@example.invalid",
        },
        decided_at=observed_at,
    )
    intent_id = "intake-status-seed"
    script = write_intake_status_script(
        intake_root,
        config=config,
        rows=rows,
        intent_id=intent_id,
        login="operator@example.invalid",
        os_principal="operator",
    )
    if not complete_status_result:
        completed = subprocess.run(
            [
                "node",
                str(Path(__file__).resolve().parent / "magazine_node_runner.mjs"),
                "--script",
                str(script),
            ],
            cwd=Path(__file__).resolve().parents[2],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        if completed.returncode != 0:
            raise AssertionError(completed.stderr or completed.stdout)
        _materialize_intake_status_download(
            completed.stdout,
            env={"VERTEX_MAGAZINE_DOWNLOADS_DIR": str(downloads_dir)},
        )
        return
    intent = next(
        row
        for row in read_jsonl_records(
            intake_root / "receipts.jsonl",
            repair_corruption=False,
        )
        if (
            row.get("record_type") == "intent"
            and row.get("intent_id") == intent_id
        )
    )
    import_intake_status_result(
        intake_root,
        {
            "schema_version": "3.0",
            "intent_id": intent_id,
            "payload_fingerprint": intent["payload_fingerprint"],
            "recorded_at": observed_at.isoformat(),
            "rows": [
                {
                    "id": "1",
                    "etag": '"1"',
                    "outcome": "closed",
                    "code": 200,
                    "recorded_at": observed_at.isoformat(),
                }
            ],
        },
    )


def _seed_pinned_issue(
    program_root: Path,
    *,
    edition: str,
    issue: int,
) -> tuple[dict[str, object], str]:
    from datetime import datetime, timezone, timedelta

    from src.core.magazine.reads import ReadPlan, ReadSummary, record_read_summary

    edition_root = program_root / "magazine" / "editions" / edition
    observed_at = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
    hashes = _seeded_render_hashes(
        program_root,
        edition=edition,
        issue=issue,
    )
    page = {
        "site": "https://program-b.invalid/teams",
        "list_id": "program-b-list",
        "item_id": "101",
        "file_name": "synthetic-newsletter.aspx",
    }
    read_id = "read-seed-pin"
    plan = ReadPlan(
        read_id=read_id,
        purpose="pin",
        pin_epoch=1,
        issued_at=observed_at - timedelta(minutes=1),
        expires_at=observed_at + timedelta(hours=1),
        runner="agent",
        urls=(("page", str(page["site"])),),
        program_id=program_root.name,
        edition_id=edition,
        issue=issue,
        target=page,
        root_relative=("browser", read_id),
    )
    summary = ReadSummary(
        read_id=read_id,
        purpose="pin",
        pin_epoch=1,
        observed_at=observed_at,
        runner="agent",
        calls=(),
        fields={
            "page": page,
            "version": "1.0",
            "checked_out": False,
            "hashes": hashes,
            "signed_in": {
                "id": "seed-user",
                "login": "seed-user@example.invalid",
                "email": "seed-user@example.invalid",
            },
            "versions": ["1.0"],
        },
        summary_digest="c" * 64,
    )
    record_read_summary(plan, summary, edition_root=edition_root)
    return page, str(page["file_name"])


def _seed_sent_issue(
    program_root: Path,
    *,
    edition: str,
    issue: int,
    packets: tuple[object, ...],
    mark_sent: bool = True,
) -> None:
    from datetime import datetime, timezone, timedelta

    from src.commands.magazine_reads import _publish_binding
    from src.core.ledger.source_refs import OperatorAssertionRef
    from src.core.magazine.archive import (
        ConfirmReleaseRequest,
        ReleaseBinding,
        confirm_release,
    )
    from src.core.magazine.models import PageIdentity, PagePin
    from src.core.magazine.reads import (
        ReadPlan,
        ReadSummary,
        record_read_summary,
        record_save_observation,
    )
    from src.core.magazine.records import append_send_attempt, resolve_send_attempt
    from src.core.magazine.renderer import render_issue
    from src.core.magazine.store import load_edition, load_plan, resolve_issue

    page, _ = _seed_pinned_issue(program_root, edition=edition, issue=issue)
    edition_root = program_root / "magazine" / "editions" / edition
    issue_root = edition_root / "issues" / f"issue_{issue:03d}"
    receipts_path = issue_root / "receipts.jsonl"
    pinned_at = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
    hashes = _seeded_render_hashes(
        program_root,
        edition=edition,
        issue=issue,
    )
    config = load_edition(program_root, edition)
    plan = load_plan(program_root, edition, issue)
    resolved = resolve_issue(program_root, config, plan)
    artifacts = render_issue(resolved, (), "1.0.0")
    render_digest = artifacts.manifest.render_digest
    intent = {
        "intent_id": "intent-seed-save",
        "pin_epoch": 1,
        "issued_at": "2026-12-12T12:01:00Z",
        "expires_at": "2026-12-12T13:01:00Z",
        "target": page,
        "payload_fingerprint": "e" * 64,
        "layout_hash": hashes["layout"],
        "expected_version": "1.0",
        "login": "seed-user@example.invalid",
        "pinned_user_id": "seed-user",
    }
    observation = {
        "schema_version": "3.0",
        "record_type": "save_observation",
        "intent_id": "intent-seed-save",
        "pin_epoch": 1,
        "page": page,
        "observed_at": "2026-12-12T12:02:00Z",
        "outcome": "saved",
        "checkout_version": "1.1",
        "version": "1.1",
        "checked_out": False,
        "version_changed": True,
        "render_digest": render_digest,
        "page_layout_type": "Article",
        "field_hashes": hashes,
        "payload_fingerprint": "e" * 64,
    }
    saved = record_save_observation(
        receipts_path=receipts_path,
        intent=intent,
        observation=observation,
        download_bytes=b'{"seed":true}\n',
        expected_render_digest=render_digest,
        expected_field_hashes=hashes,
        now=pinned_at + timedelta(minutes=2),
    )
    draft_observation_id = str(saved["intent_id"])

    def seed_read(
        purpose: str,
        *,
        read_id: str,
        observed_at: datetime,
        version: str,
        extra_fields: dict[str, object] | None = None,
    ) -> None:
        binding = _publish_binding(edition_root, issue) if purpose in {"check", "publish"} else None
        plan = ReadPlan(
            read_id=read_id,
            purpose=purpose,
            pin_epoch=1,
            issued_at=observed_at - timedelta(minutes=1),
            expires_at=observed_at + timedelta(hours=1),
            runner="agent",
            urls=(("page", str(page["site"])),),
            program_id=program_root.name,
            edition_id=edition,
            issue=issue,
            target=(
                {
                    **page,
                    **{key: binding[key] for key in (
                        "release_revision", "draft_observation_id", "pin_epoch", "render_digest", "archive_digest",
                    )},
                    "draft_version": binding["page_version"],
                }
                if binding is not None
                else page
            ),
            root_relative=("browser", read_id),
        )
        fields: dict[str, object] = {
            "page": page,
            "version": version,
            "checked_out": False,
            "checkout_user_id": None,
            "hashes": hashes,
            "page_layout_type": "Article",
            "signed_in": {
                "id": "seed-user",
                "login": "seed-user@example.invalid",
                "email": "seed-user@example.invalid",
            },
        }
        if extra_fields:
            fields.update(extra_fields)
        record_read_summary(
            plan,
            ReadSummary(
                read_id=read_id,
                purpose=purpose,
                pin_epoch=1,
                observed_at=observed_at,
                runner="agent",
                calls=(),
                fields=fields,
                summary_digest="f" * 64,
            ),
            edition_root=edition_root,
            publish_binding=binding if purpose == "publish" else None,
        )

    confirm_release(
        ConfirmReleaseRequest(
            program_id=program_root.name,
            edition_id=edition,
            issue=issue,
            binding=ReleaseBinding(
                render_digest=artifacts.manifest.render_digest,
                page_pin=PagePin(
                    PageIdentity(
                        site=str(page["site"]),
                        list_id=str(page["list_id"]),
                        item_id=str(page["item_id"]),
                        file_name=str(page["file_name"]),
                    )
                ),
                draft_observation_id=draft_observation_id,
                pin_epoch=1,
                page_version="1.1",
                audience_id=config.audiences[0].id,
                approval_id="approval-seed",
            ),
            artifacts=artifacts,
            packets=packets,
            attestations=(),
            publisher_approval=OperatorAssertionRef(
                asserted_by="lane-seed",
                asserted_at=pinned_at + timedelta(minutes=3),
            ),
            correction_of=None,
        ),
        workspace_root=program_root.parent.parent,
        programs_root=program_root.parent,
    )
    seed_read(
        "check",
        read_id="read-seed-check",
        observed_at=pinned_at + timedelta(minutes=4),
        version="1.1",
    )
    seed_read(
        "publish",
        read_id="read-seed-publish",
        observed_at=(
            pinned_at + timedelta(minutes=6)
            if mark_sent
            else datetime.now(timezone.utc)
        ),
        version="2.0",
        extra_fields={"latest_published_version": "2.0"},
    )
    if mark_sent:
        append_send_attempt(
            receipts_path,
            {
                "record_type": "send_attempt",
                "schema_version": "3.0",
                "attempt_id": "send-seed",
                "kind": "issue",
                "arev": 1,
                "observation_id": "read-seed-publish",
                "distribution": {"recipients": 1},
                "status": "pending",
                "resolved_at": None,
            },
        )
        resolve_send_attempt(
            receipts_path,
            "send-seed",
            status="sent",
            resolved_at=pinned_at + timedelta(minutes=7),
        )


def _seeded_render_hashes(
    program_root: Path,
    *,
    edition: str,
    issue: int,
) -> dict[str, str]:
    from src.commands.magazine_reads import _field_text
    from src.core.magazine.bundle import _sharepoint_payload, _sharepoint_topic
    from src.core.magazine.renderer import render_issue
    from src.core.magazine.store import load_edition, load_plan, resolve_issue

    resolved = resolve_issue(
        program_root,
        load_edition(program_root, edition),
        load_plan(program_root, edition, issue),
    )
    artifacts = render_issue(resolved, (), "1.0.0")
    payload = json.loads(artifacts.payload_json)
    sharepoint = _sharepoint_payload(payload)
    values = {
        "title": sharepoint.get("Title"),
        "topic": _sharepoint_topic(sharepoint.get("LayoutWebpartsContent")),
        "banner": sharepoint.get("BannerImageUrl"),
        "description": sharepoint.get("Description"),
        "canvas": sharepoint.get("CanvasContent1"),
        "layout": sharepoint.get("LayoutWebpartsContent"),
    }
    return {
        key: hashlib.sha256(_field_text(value)).hexdigest()
        for key, value in values.items()
    }


def execute_next_action(
    action: Mapping[str, object],
    *,
    issue: int,
    transcript: Path,
    cwd: Path,
    runner=None,
    env: Mapping[str, str] | None = None,
) -> PtyResult:
    coverage = None
    try:
        from coverage import Coverage

        coverage = Coverage.current()
    except ImportError:
        pass
    if coverage is not None:
        coverage.switch_context(
            f"magazine:{status_action_signature(action)}"
        )
    inputs = action.get("inputs")
    if not isinstance(inputs, Mapping):
        inputs = {}
    kind = action.get("kind")
    if kind == "handoff":
        result = _execute_handoff_action(
            action,
            issue=issue,
            cwd=cwd,
            transcript=transcript,
            env=env,
        )
        label = status_action_signature(action)
        why = str(action.get("why", "")).strip()
        transcript.parent.mkdir(parents=True, exist_ok=True)
        with transcript.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(
                f"{issue}\t{action.get('actor', 'unknown')}\t{label}\t1\t"
                f"{result.returncode}\tP0.5 ACTION RESULT\t{why}\n"
            )
        if coverage is not None:
            coverage.switch_context("magazine-lane")
        return result
    argv = action.get("argv")
    if not isinstance(argv, list) or not all(
        isinstance(value, str) for value in argv
    ):
        raise AssertionError("status next action argv must be a string list")
    resolved_argv = []
    for value in argv:
        if not (value.startswith("<") and value.endswith(">")):
            resolved_argv.append(value)
            continue
        placeholder = value[1:-1]
        input_key = placeholder.replace("-", "_")
        if input_key not in inputs:
            resolved_argv.append(value)
            continue
        if input_key == "file":
            fixture = _edited_item_fixture(argv, env=env or {}, transcript=transcript)
        elif input_key in LIFECYCLE_INPUT_FIXTURES:
            fixture = LIFECYCLE_INPUT_FIXTURES[input_key]
        else:
            resolved_argv.append(value)
            continue
        resolved_argv.append(
            fixture[issue]
            if isinstance(fixture, dict)
            else fixture
        )
    unresolved = [
        value for value in resolved_argv
        if value.startswith("<") and value.endswith(">")
    ]
    if unresolved:
        raise AssertionError(
            f"status action has unresolved placeholders: {unresolved}"
        )
    if (
        status_action_route(action) == "qa"
        and "--result" in resolved_argv
        and resolved_argv[resolved_argv.index("--result") + 1] == "pass"
        and "--code" in resolved_argv
    ):
        code_index = resolved_argv.index("--code")
        resolved_argv[code_index + 1] = ""
    label = " ".join(resolved_argv)
    why = str(action.get("why", "")).strip()
    if status_action_signature(action) == "send":
        result = _execute_send_fixture(
            resolved_argv,
            issue=issue,
            env=env,
        )
    elif (
        action.get("actor") == "ved"
        and status_action_route(action) == "approve"
    ):
        result = _execute_synthetic_approval(action, env=env)
    elif action.get("actor") == "ved":
        result = run_cli_in_pty(
            resolved_argv,
            cwd=cwd,
            input_text=_approval_input(
                status_action_signature(action),
                issue,
            ),
            env=env,
        )
    else:
        if runner is None:
            raise AssertionError("non-TTY actions require a CliRunner")
        result = run_action_in_process(runner, resolved_argv, env=env)
        if result.returncode == 0 and status_action_route(action) == "read":
            if status_action_signature(action) in {
                "read:pin",
                "read:check",
                "read:publish",
            }:
                _write_page_read_receipt(result.output)
            else:
                _materialize_read_summary(result.output, cwd=cwd)
    result = PtyResult(
        result.returncode,
        result.output,
        _command_handoffs(result.output),
        _command_actions(result.output),
    )
    transcript.parent.mkdir(parents=True, exist_ok=True)
    line = (
        f"{issue}\t{action.get('actor', 'unknown')}\t{label}\t1\t"
        f"{result.returncode}\tP0.5 ACTION RESULT\t{why}\n"
    )
    with transcript.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(line)
    if coverage is not None:
        coverage.switch_context("magazine-lane")
    return result


def _execute_send_fixture(
    argv: Sequence[str],
    *,
    issue: int,
    env: Mapping[str, str] | None,
) -> PtyResult:
    from src.commands.magazine_lifecycle import send_command

    values = list(argv)
    programs_root_raw = env.get("VERTEX_PROGRAMS_ROOT") if env else None
    if not programs_root_raw:
        raise AssertionError("send fixture requires VERTEX_PROGRAMS_ROOT")
    try:
        program = values[values.index("--program") + 1]
        edition = values[values.index("--edition") + 1]
    except (ValueError, IndexError) as error:
        raise AssertionError("send fixture requires program and edition") from error
    answers = iter((str(issue), "yes", "none", "yes", "sent"))
    payload = send_command(
        program,
        edition,
        issue,
        programs_root=Path(programs_root_raw),
        is_tty=lambda: True,
        prompt=lambda _prompt: next(answers),
    )
    return PtyResult(
        0,
        json.dumps(payload, default=str, sort_keys=True),
    )


def _execute_synthetic_approval(
    action: Mapping[str, object],
    *,
    env: Mapping[str, str] | None,
) -> PtyResult:
    from contextlib import redirect_stdout
    import io
    from unittest.mock import patch

    from src.core.magazine import approval
    from src.core.magazine.approval import approve_release, approve_save
    from src.core.magazine.bundle import DRAFT_VISIBILITY_ANSWER
    from src.core.magazine.store import load_edition

    argv = action.get("argv")
    if not isinstance(argv, list):
        raise AssertionError("Approval action argv is missing.")
    values = [str(value) for value in argv]
    programs_root = env.get("VERTEX_PROGRAMS_ROOT") if env else None
    if not programs_root:
        raise AssertionError("Synthetic approval requires VERTEX_PROGRAMS_ROOT.")
    try:
        program_id = values[values.index("--program") + 1]
        edition_id = values[values.index("--edition") + 1]
        issue = int(values[values.index("--issue") + 1])
        stage = values[values.index("--stage") + 1]
    except (ValueError, IndexError) as error:
        raise AssertionError("Approval action arguments are incomplete.") from error
    program_root = Path(programs_root) / program_id
    config = load_edition(program_root, edition_id)
    if stage == "save":
        answers = ["none", "yes", str(issue), DRAFT_VISIBILITY_ANSWER]
        if config.sharepoint.drafts_visible_to_readers:
            for _audience in config.audiences:
                answers.extend(("yes", "yes"))
        flow = approve_save
    elif stage == "release":
        audience = config.audiences[0]
        answers = [audience.id, str(issue), "yes"]
        if not config.sharepoint.drafts_visible_to_readers:
            answers.extend(("yes", "yes"))
        flow = approve_release
    else:
        raise AssertionError(f"Unknown approval stage {stage!r}.")
    supplied = iter(answers)
    output = io.StringIO()
    with (
        patch.object(approval, "_verify_ado_revisions"),
        redirect_stdout(output),
    ):
        result = flow(
            program_root,
            program_id=program_id,
            edition_id=edition_id,
            issue=issue,
            is_tty=lambda: True,
            prompt=lambda _message: next(supplied),
        )
    return PtyResult(
        0,
        output.getvalue()
        + json.dumps(dict(result), sort_keys=True, default=str),
    )


def _materialize_read_summary(output: str, *, cwd: Path) -> None:
    wrapper_line = next(
        (
            line
            for line in output.splitlines()
            if line.startswith("Wrapper ")
        ),
        None,
    )
    if wrapper_line is None:
        raise AssertionError("read command did not print its wrapper path")
    wrapper_path = Path(wrapper_line.removeprefix("Wrapper ").strip())
    completed = subprocess.run(
        [
            "node",
            str(Path(__file__).resolve().parent / "magazine_node_runner.mjs"),
            "--script",
            str(wrapper_path),
        ],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    if completed.returncode != 0:
        raise AssertionError(completed.stderr or completed.stdout)
    payload = json.loads(completed.stdout)
    summary = payload.get("result")
    if not isinstance(summary, dict):
        from src.core.magazine.reads import load_read_plan

        plan = load_read_plan(wrapper_path.parent / "plan.json")
        if plan.purpose not in {"pin", "check", "publish"}:
            raise AssertionError("read wrapper did not return a summary object")
        page = dict(plan.target)
        page["item_id"] = str(page.get("item_id") or "101")
        version = {
            "pin": "3.0",
            "check": "3.1",
            "publish": "4.0",
        }[plan.purpose]
        observed_at = datetime.now(timezone.utc).replace(microsecond=0)
        summary = {
            "schema_version": "3.0",
            "read_id": plan.read_id,
            "purpose": plan.purpose,
            "pin_epoch": plan.pin_epoch,
            "observed_at": observed_at.isoformat().replace("+00:00", "Z"),
            "runner": plan.runner,
            "calls": [
                {
                    "url_key": key,
                    "outcome": "ok",
                    "code": None,
                }
                for key, _url in plan.urls
            ],
            "page": page,
            "version": version,
            "versions": [version],
            "latest_published_version": (
                version if plan.purpose in {"pin", "publish"} else "3.0"
            ),
            "published_at": "2026-12-12T12:06:00Z",
            "promoted_state": 0,
            "moderation": "approved",
            "checked_out": False,
            "checkout_user_id": None,
            "signed_in": {
                "id": "operator",
                "login": "operator@example.invalid",
                "email": "operator@example.invalid",
            },
            "hashes": {
                "title": "1" * 64,
                "topic": "2" * 64,
                "banner": "3" * 64,
                "description": "4" * 64,
                "canvas": "a" * 64,
                "layout": "b" * 64,
            },
        }
        if plan.purpose == "publish":
            summary["published_at"] = observed_at.isoformat()
        summary["summary_digest"] = hashlib.sha256(
            json.dumps(
                summary,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
    if summary.get("purpose") in {"check", "publish"}:
        summary["hashes"] = {
            name: hashlib.sha256(name.encode()).hexdigest()
            for name in (
                "title",
                "topic",
                "banner",
                "description",
                "canvas",
                "layout",
            )
        }
        expected_version = plan.target.get("expected_version")
        summary["version"] = (
            str(expected_version) if isinstance(expected_version, str) else "1.1"
        )
        summary["versions"] = ["1.0", summary["version"]]
        if summary.get("purpose") == "publish":
            summary["versions"] = ["1.0", "1.1", str(summary["version"])]
            summary["latest_published_version"] = str(summary["version"])
            summary["published_at"] = summary["observed_at"]
        summary.pop("summary_digest", None)
        summary["summary_digest"] = hashlib.sha256(
            json.dumps(
                summary,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
    summary_path = wrapper_path.parent / "summary.json"
    summary_path.write_text(
        json.dumps(summary, sort_keys=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )


def _write_page_read_receipt(output: str) -> None:
    from datetime import datetime, timezone

    from src.core.magazine.reads import (
        _canonical_json,
        load_read_plan,
        load_read_summary,
        record_read_summary,
    )

    plan_path = Path(
        next(
            line.removeprefix("Plan ")
            for line in output.splitlines()
            if line.startswith("Plan ")
        )
    )
    plan = load_read_plan(plan_path)
    from src.commands.magazine_reads import _publish_binding
    from src.core.jsonl_utils import read_jsonl_records
    from src.core.magazine.reads import _next_major_version

    observed_at = datetime.now(timezone.utc).replace(microsecond=0)
    issue_root = (
        plan_path.parents[4]
        / "issues"
        / f"issue_{plan.issue:03d}"
    )
    receipts = read_jsonl_records(
        issue_root / "receipts.jsonl",
        repair_corruption=False,
    )
    pin = next(
        (
            row
            for row in reversed(receipts)
            if (
                row.get("record_type") == "observation"
                and row.get("kind") == "pin"
                and row.get("result") == "match"
                and row.get("pin_epoch") == plan.pin_epoch
            )
        ),
        None,
    )
    page = (
        pin.get("page")
        if isinstance(pin, Mapping)
        and isinstance(pin.get("page"), Mapping)
        else {
            **dict(plan.target),
            "item_id": "101",
            "url": str(plan.target.get("page_url") or ""),
        }
    )
    hashes = (
        pin.get("field_hashes")
        if isinstance(pin, Mapping)
        and isinstance(pin.get("field_hashes"), Mapping)
        else {
            name: hashlib.sha256(("[]" if name == "layout" else name).encode()).hexdigest()
            for name in (
                "title",
                "topic",
                "banner",
                "description",
                "canvas",
                "layout",
            )
        }
    )
    if plan.purpose in {"check", "publish"}:
        draft = next(
            (
                row
                for row in reversed(receipts)
                if (
                    row.get("kind") == "draft"
                    and row.get("outcome") == "match"
                    and row.get("pin_epoch") == plan.pin_epoch
                    and isinstance(row.get("field_hashes"), Mapping)
                )
            ),
            None,
        )
        if isinstance(draft, Mapping):
            hashes = draft["field_hashes"]
    publish_binding = (
        _publish_binding(plan_path.parents[4], plan.issue)
        if plan.purpose == "publish" and plan.issue is not None
        else None
    )
    version = {
        "pin": "1.0",
        "check": (
            str(plan.target["expected_version"])
            if isinstance(plan.target.get("expected_version"), str)
            else "2.0"
        ),
        "publish": (
            _next_major_version(str(publish_binding["page_version"]))
            if isinstance(publish_binding, Mapping)
            else "2.0"
        ),
    }[plan.purpose]
    payload: dict[str, object] = {
        "schema_version": "3.0",
        "read_id": plan.read_id,
        "purpose": plan.purpose,
        "pin_epoch": plan.pin_epoch,
        "observed_at": observed_at.isoformat().replace("+00:00", "Z"),
        "runner": plan.runner,
        "calls": [
            {"url_key": key, "outcome": "ok", "code": None}
            for key, _url in plan.urls
        ],
        "page": dict(page),
        "version": version,
        "versions": [version],
        "latest_published_version": (
            version if plan.purpose == "publish" else "0.9"
        ),
        "published_at": observed_at.isoformat().replace("+00:00", "Z"),
        "promoted_state": 0,
        "moderation": 0,
        "checked_out": False,
        "checkout_user_id": None,
        "signed_in": {
            "id": "17",
            "login": "operator@example.invalid",
            "email": "operator@example.invalid",
        },
        "hashes": dict(hashes),
        "page_layout_type": "Article",
    }
    payload["summary_digest"] = hashlib.sha256(
        _canonical_json(payload)
    ).hexdigest()
    (plan_path.parent / "summary.json").write_text(
        json.dumps(payload, sort_keys=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    summary = load_read_summary(plan, payload, now=observed_at)
    if plan.purpose == "publish":
        (plan_path.parent / "summary.json").write_text(
            json.dumps(payload, sort_keys=False, separators=(",", ":")) + "\n",
            encoding="utf-8",
        )
    else:
        record_read_summary(
            plan,
            summary,
            edition_root=plan_path.parents[4],
            publish_binding=publish_binding,
        )


def _execute_handoff_action(
    action: Mapping[str, object],
    *,
    issue: int,
    cwd: Path,
    transcript: Path,
    env: Mapping[str, str] | None = None,
) -> PtyResult:
    handoff = action.get("handoff")
    if not isinstance(handoff, Mapping):
        raise AssertionError("handoff action payload is missing")
    if handoff.get("type") == "intake-vet":
        _materialize_intake_decisions(handoff)
    handoff_type = handoff.get("type")
    if handoff_type == "outlook":
        return _simulate_outlook_handoff(action, transcript=transcript)
    if handoff_type == "reply_search":
        return _simulate_reply_search_handoff(action, transcript=transcript)
    if handoff_type == "sharepoint-copy":
        return _simulate_sharepoint_copy_handoff(action)
    artifact = handoff.get("artifact")
    if (
        handoff_type == "run_script"
        and isinstance(artifact, str)
        and artifact.startswith("scripts/save-")
    ):
        return _simulate_save_script_handoff(
            action,
            issue=issue,
            env=env or {},
        )
    runner_path = (
        Path(__file__).resolve().parent / "magazine_node_runner.mjs"
    )
    script = handoff.get("script")
    if isinstance(script, str) and script.strip():
        command = ["node", str(runner_path), "--script", script]
    else:
        transcript.parent.mkdir(parents=True, exist_ok=True)
        payload_path = transcript.with_suffix(".handoff.json")
        payload_path.write_text(
            json.dumps(dict(handoff), sort_keys=True),
            encoding="utf-8",
        )
        command = ["node", str(runner_path), "--handoff", str(payload_path)]
    completed = subprocess.run(
        command,
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    if (
        completed.returncode == 0
        and handoff.get("type") == "intake-status-script"
    ):
        _materialize_intake_status_download(completed.stdout, env=env)
    output = completed.stdout + completed.stderr
    if completed.returncode == 0 and completed.stdout.strip():
        try:
            payload = json.loads(completed.stdout)
        except json.JSONDecodeError:
            pass
        else:
            output = json.dumps(payload, sort_keys=False)
            if completed.stderr:
                output += completed.stderr
    commands: tuple[Mapping[str, object], ...] = ()
    if (
        completed.returncode == 0
        and handoff.get("type") == "ui_action"
        and "SharePoint page is published" in str(handoff.get("expect", ""))
    ):
        programs_raw = env.get("VERTEX_PROGRAMS_ROOT") if env else None
        if not programs_raw:
            raise AssertionError("Publish handoff requires VERTEX_PROGRAMS_ROOT.")
        editions = tuple(Path(programs_raw).glob("*/magazine/editions/*"))
        if len(editions) != 1:
            raise AssertionError("Publish handoff requires one fixture edition.")
        edition_root = editions[0]
        program_id = edition_root.parents[2].name
        commands = (
            {
                "actor": "agent",
                "kind": "command",
                "argv": [
                    "vertex",
                    "magazine",
                    "read",
                    "--program",
                    program_id,
                    "--edition",
                    edition_root.name,
                    "--issue",
                    str(issue),
                    "--purpose",
                    "publish",
                ],
                "inputs": {},
                "handoff": None,
                "why": "Verify the published page after the publish handoff.",
            },
        )
    return PtyResult(completed.returncode, output, commands=commands)


def _simulate_save_script_handoff(
    action: Mapping[str, object],
    *,
    issue: int,
    env: Mapping[str, str],
) -> PtyResult:
    from src.commands.magazine_reads import _expected_save_fields

    handoff = action.get("handoff")
    assert isinstance(handoff, Mapping)
    artifact = handoff.get("artifact")
    expected_download = handoff.get("expect")
    if not isinstance(artifact, str) or not isinstance(expected_download, str):
        raise TypeError("save handoff is missing its issued artifact or result")
    intent_id = Path(artifact).stem.removeprefix("save-")
    candidates = []
    programs_root_text = env.get("VERTEX_PROGRAMS_ROOT")
    if programs_root_text:
        programs_root = Path(programs_root_text).resolve()
        candidates = list(
            programs_root.glob(
                f"*/magazine/editions/*/issues/issue_{issue:03d}/"
                "render/bundle/save.js"
            )
        )
    matching = []
    for script in candidates:
        source = script.read_text(encoding="utf-8")
        parsed = _save_script_value(source, "INTENT")
        if isinstance(parsed, dict) and parsed.get("intent_id") == intent_id:
            matching.append((script, source))
    if len(matching) != 1:
        raise AssertionError(
            f"save handoff {artifact!r} did not resolve to one issued script"
        )
    script, source = matching[0]
    pin = _save_script_value(source, "PIN")
    expected_version = _save_script_value(source, "EXPECTED_VERSION")
    render_digest = _save_script_value(source, "RENDER_DIGEST")
    payload = _save_script_value(source, "PAYLOAD")
    intent = _save_script_value(source, "INTENT")
    if (
        not isinstance(pin, dict)
        or not isinstance(expected_version, str)
        or not isinstance(render_digest, str)
        or not isinstance(payload, dict)
        or not isinstance(intent, dict)
    ):
        raise TypeError("issued save script is missing bound constants")
    issue_root = script.parent.parent.parent
    revisions = sorted(
        (
            path
            for path in (issue_root / "render").glob("rev_*")
            if path.is_dir()
            and path.name.removeprefix("rev_").isdigit()
        ),
        key=lambda path: int(path.name.removeprefix("rev_")),
    )
    latest_digest = (
        json.loads(
            (revisions[-1] / "manifest.json").read_text(encoding="utf-8")
        ).get("render_digest")
        if revisions
        else None
    )
    if latest_digest != render_digest:
        revision_number = (
            int(revisions[-1].name.removeprefix("rev_")) + 1
            if revisions
            else 1
        )
        revision = issue_root / "render" / f"rev_{revision_number}"
        revision.mkdir(parents=True, exist_ok=True)
        (revision / "manifest.json").write_text(
            json.dumps({"render_digest": render_digest}),
            encoding="utf-8",
        )
        (revision / "payload.json").write_text(
            json.dumps(payload),
            encoding="utf-8",
        )
    expected_render, field_hashes = _expected_save_fields(issue_root)
    if expected_render != render_digest:
        raise AssertionError("issued save script render digest is stale")
    downloads_text = env.get("VERTEX_MAGAZINE_DOWNLOADS_DIR")
    if not downloads_text:
        raise AssertionError("save handoff requires a simulated Downloads directory")
    downloads = Path(downloads_text).resolve()
    downloads.mkdir(parents=True, exist_ok=True)
    if Path(expected_download).name != expected_download:
        raise AssertionError("save handoff download name is unsafe")
    checkout_version = _next_page_version(expected_version)
    version = checkout_version
    layout_hash = intent.get("layout_hash", intent.get("layout_fingerprint"))
    if (
        not isinstance(layout_hash, str)
        or len(layout_hash) != 64
    ):
        raise AssertionError("issued save script is missing its pinned layout hash")
    saved_field_hashes = dict(field_hashes)
    saved_field_hashes["layout"] = layout_hash
    issued_at_raw = str(intent.get("issued_at") or intent.get("created_at") or "")
    observed_at = datetime.now(timezone.utc)
    if issued_at_raw:
        issued_at = datetime.fromisoformat(
            issued_at_raw.replace("Z", "+00:00")
        )
        observed_at = max(observed_at, issued_at)
    observation = {
        "schema_version": "3.0",
        "record_type": "save_observation",
        "intent_id": intent_id,
        "pin_epoch": intent.get("pin_epoch"),
        "outcome": "saved",
        "step": "done",
        "provider_error_code": None,
        "observed_at": observed_at.isoformat().replace("+00:00", "Z"),
        "page": {**pin, "item_id": str(pin.get("item_id", ""))},
        "checkout_version": checkout_version,
        "version": version,
        "checked_out": False,
        "has_newer_draft": False,
        "publication": {
            "published_version": None,
            "latest_published_version": None,
            "published_at": None,
            "approved": True,
        },
        "checkout_user_id": None,
        "field_hashes": saved_field_hashes,
        "page_layout_type": "Article",
        "payload_fingerprint": intent.get("payload_fingerprint"),
        "layout_fingerprint": layout_hash,
        "render_digest": render_digest,
        "version_changed": True,
    }
    download = downloads / expected_download
    download.write_text(
        json.dumps(observation, sort_keys=False, indent=2) + "\n",
        encoding="utf-8",
    )
    program_id = issue_root.parents[4].name
    edition_id = issue_root.parents[1].name
    command = {
        "actor": "agent",
        "kind": "command",
        "argv": [
            "vertex",
            "magazine",
            "record",
            "--program",
            program_id,
            "--edition",
            edition_id,
            "--issue",
            str(issue),
            "--draft",
            "--intent",
            intent_id,
            "--file",
            str(download),
        ],
        "inputs": {},
        "handoff": None,
        "why": "Record the save download emitted by the executed script.",
    }
    output = json.dumps(
        {
            "provisional": True,
            "requests": [],
            "writes": [
                {
                    "method": "SAVE",
                    "artifact": str(script),
                }
            ],
            "downloads": [download.name],
            "applied": {"action": "save", "provisional": True},
        },
        sort_keys=True,
    )
    return PtyResult(0, output, commands=(command,))


def _save_script_value(source: str, name: str) -> object:
    match = re.search(
        rf"^const {re.escape(name)} = (.*);$",
        source,
        flags=re.MULTILINE,
    )
    if match is None:
        raise AssertionError(f"issued save script is missing const {name}")
    try:
        return json.loads(match.group(1))
    except json.JSONDecodeError as error:
        raise AssertionError(
            f"issued save script const {name} is not valid JSON"
        ) from error


def _next_page_version(value: str) -> str:
    components = value.split(".")
    try:
        numeric = [int(component) for component in components]
    except ValueError as error:
        raise AssertionError(f"save page version {value!r} is invalid") from error
    if not numeric:
        raise AssertionError("save page version is empty")
    numeric[-1] += 1
    return ".".join(str(component) for component in numeric)


def _approval_input(signature: str, issue: int) -> str:
    if signature == "approve:save":
        return (
            "none\n"
            "yes\n"
            f"{issue}\n"
            "A draft on this page is visible only to its editors.\n"
            "yes\n"
            "yes\n"
        )
    if signature == "approve:release":
        return (
            f"readers\n{issue}\n"
            "yes\n"
            "yes\n"
            "yes\n"
        )
    if signature == "withdraw":
        return f"{issue}\nyes\n"
    if signature == "send":
        return f"{issue}\nyes\nyes\nsent\n"
    return ""


def _materialize_intake_decisions(handoff: Mapping[str, object]) -> None:
    from uuid import UUID

    from src.commands.magazine_intake import write_intake_status_script
    from src.core.magazine.intake import decide_intake_rows
    from src.core.yaml_utils import load_yaml_mapping

    intake_root_raw = handoff.get("intake_root")
    edition_path_raw = handoff.get("edition_path")
    if not isinstance(intake_root_raw, str) or not isinstance(
        edition_path_raw, str
    ):
        raise AssertionError("intake vet handoff is missing fixture paths")
    intake_root = Path(intake_root_raw)
    proposals = load_yaml_mapping(intake_root / "proposals.yaml")
    rows = proposals.get("proposals")
    if not isinstance(rows, list):
        raise AssertionError("intake vet handoff has invalid proposals")
    decisions = tuple(
        {
            "id": row["id"],
            "decision": (
                row["proposed_decision"]
                if index == 0
                else "Needs info"
            ),
            "reasoning": "Synthetic fixture decision.",
            "note": (
                row["proposed_note"]
                if index == 0
                else "Deferred for the next issue."
            ),
        }
        for index, row in enumerate(rows)
        if isinstance(row, Mapping)
    )
    index = json.loads((intake_root / "index.json").read_text(encoding="utf-8"))
    signed_in = index.get("signed_in")
    if not isinstance(signed_in, Mapping):
        raise AssertionError("intake vet handoff has no signed-in identity")
    config_raw = load_yaml_mapping(Path(edition_path_raw)).get("intake")
    if not isinstance(config_raw, Mapping):
        raise AssertionError("intake vet handoff has no intake config")
    config = dict(config_raw)
    list_id = str(UUID(str(config.get("list_id"))))
    if intake_root.name != list_id:
        raise AssertionError("intake vet handoff list does not match config")
    decided = decide_intake_rows(
        intake_root,
        decisions,
        login={
            "id": signed_in.get("id"),
            "login": signed_in.get("login"),
        },
        decided_at=datetime.now(timezone.utc),
    )
    write_intake_status_script(
        intake_root,
        config=config,
        rows=decided,
        intent_id="intake-status-lane",
        login=str(signed_in.get("login")),
        os_principal="lane-operator",
    )


def _materialize_intake_status_download(
    output: str,
    *,
    env: Mapping[str, str] | None,
) -> None:
    payload = json.loads(output)
    result = payload.get("result")
    downloads = payload.get("downloads")
    if not isinstance(result, dict) or not isinstance(downloads, list):
        raise AssertionError("intake status handoff did not return a result")
    download = next(
        (
            row
            for row in downloads
            if isinstance(row, dict)
            and isinstance(row.get("name"), str)
            and row["name"].startswith("vertex-intake-")
            and row["name"].endswith(".json")
        ),
        None,
    )
    if download is None:
        raise AssertionError("intake status handoff did not request a download")
    downloads_dir = (
        Path(env["VERTEX_MAGAZINE_DOWNLOADS_DIR"]).resolve()
        if env and env.get("VERTEX_MAGAZINE_DOWNLOADS_DIR")
        else None
    )
    if downloads_dir is None:
        raise AssertionError("intake status handoff is missing its download root")
    downloads_dir.mkdir(parents=True, exist_ok=True)
    (downloads_dir / download["name"]).write_text(
        json.dumps(result, sort_keys=True, separators=(",", ":")),
        encoding="utf-8",
    )


def run_action_in_process(
    runner,
    argv: Sequence[str],
    *,
    env: Mapping[str, str] | None = None,
) -> PtyResult:
    from cli import app

    values = list(argv)
    if values and values[0] in {"vertex", "vx"}:
        values = values[1:]
    result = runner.invoke(app, values, env=dict(env) if env else None)
    return PtyResult(
        result.exit_code,
        result.output or repr(result.exception),
    )


def _cli_process_argv(status_argv: Sequence[str]) -> list[str]:
    values = list(status_argv)
    if values and values[0] in {"vertex", "vx"}:
        values = values[1:]
    return [
        sys.executable,
        "-c",
        "from cli import app; app()",
        *values,
    ]


def run_cli_in_pty(
    status_argv: Sequence[str],
    *,
    cwd: Path,
    input_text: str = "",
    env: Mapping[str, str] | None = None,
) -> PtyResult:
    command = _cli_process_argv(status_argv)
    process_env = os.environ.copy()
    if env:
        process_env.update(env)
    process_env.setdefault("NO_COLOR", "1")
    process_env.setdefault("TERM", "dumb")
    if os.name == "nt":
        return _run_windows_pty(command, cwd, input_text, process_env)
    return _run_posix_pty(command, cwd, input_text, process_env)


def run_status_in_pty(
    *,
    cwd: Path,
    issue: int,
    program: str,
    edition: str,
    env: Mapping[str, str],
) -> dict[str, object]:
    result = run_cli_in_pty(
        [
            "magazine",
            "status",
            "--program",
            program,
            "--edition",
            edition,
            "--issue",
            str(issue),
            "--json",
        ],
        cwd=cwd,
        env=env,
    )
    if result.returncode != 0:
        raise AssertionError(result.output)
    return parse_status_payload(result.output.strip())


def _run_posix_pty(
    command: list[str],
    cwd: Path,
    input_text: str,
    env: Mapping[str, str],
) -> PtyResult:
    master, slave = pty.openpty()
    process = subprocess.Popen(
        command,
        cwd=cwd,
        env=dict(env),
        stdin=slave,
        stdout=slave,
        stderr=slave,
        start_new_session=True,
    )
    os.close(slave)
    output: list[bytes] = []
    if input_text:
        os.write(master, input_text.encode("utf-8"))
    deadline = time.monotonic() + 90
    while True:
        readable, _, _ = select.select([master], [], [], 0.1)
        if readable:
            try:
                output.append(os.read(master, 65536))
            except OSError:
                break
        if process.poll() is not None and not readable:
            break
        if time.monotonic() >= deadline:
            process.terminate()
            process.wait(timeout=5)
            raise AssertionError("PTY command timed out")
    os.close(master)
    return PtyResult(process.wait(), b"".join(output).decode("utf-8", "replace"))


def _run_windows_pty(
    command: list[str],
    cwd: Path,
    input_text: str,
    env: Mapping[str, str],
) -> PtyResult:
    try:
        from winpty import PtyProcess
    except ImportError as error:
        raise RuntimeError("pywinpty is required for the Windows PTY smoke") from error

    process = PtyProcess.spawn(command, cwd=str(cwd), env=dict(env))
    output: list[str] = []
    input_sent = False
    deadline = time.monotonic() + 90
    while process.isalive():
        try:
            chunk = process.read()
            output.append(chunk)
            visible = re.sub(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|.)", "", chunk)
            if input_text and not input_sent and visible.strip():
                process.write(input_text.replace("\n", "\r"))
                input_sent = True
        except EOFError:
            break
        if time.monotonic() >= deadline:
            process.terminate(force=True)
            raise AssertionError("PTY command timed out")
    try:
        while True:
            output.append(process.read())
    except EOFError:
        pass
    returncode = process.exitstatus
    process.close()
    return PtyResult(returncode or 0, "".join(output))


__all__ = [
    "PtyResult",
    "ALLOWED_STATUS_ROUTES",
    "execute_next_action",
    "parse_status_payload",
    "run_action_in_process",
    "run_cli_in_pty",
    "run_status_in_pty",
    "run_status_in_process",
    "seed_segment_workspace",
    "status_action_route",
    "status_action_signature",
    "validate_status_action",
]
