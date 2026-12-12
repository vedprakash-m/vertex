from __future__ import annotations

import ast
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

from typer.testing import CliRunner
import pytest
import yaml

import cli
from src.commands import magazine
from src.core.magazine import store
from src.core.operator_identity import OperatorIdentity
from src.core.people_entity_schema import AliasStatus, CanonicalEntity, EntityAlias


FIXTURE_ROOT = (
    Path(__file__).resolve().parents[1] / "fixtures" / "magazine"
)
runner = CliRunner()


def test_magazine_cli_exposes_v35_newsletter_surface() -> None:
    help_result = runner.invoke(magazine.app, ["--help"])

    assert help_result.exit_code == 0, help_result.output
    assert {"approve", "send", "lint", "status"} <= {
        command
        for command in ("approve", "send", "lint", "status")
        if command in help_result.output
    }

    option_contracts = {
        "approve": {"--issue", "--stage", "save", "release"},
        "send": {"--issue"},
        "lint": {"--issue"},
        "status": {"--issue"},
        "render": {"--issue", "--preview", "--check"},
        "record": {"--issue", "--check", "--readback"},
    }
    for command, expected in option_contracts.items():
        result = runner.invoke(magazine.app, [command, "--help"])
        assert result.exit_code == 0, result.output
        assert all(token in result.output for token in expected)

    record_help = runner.invoke(magazine.app, ["record", "--help"])
    assert record_help.exit_code == 0, record_help.output
    assert "--sent" not in record_help.output


@pytest.mark.parametrize(
    ("command", "extra"),
    [
        ("approve", ("--stage", "save")),
        ("send", ()),
        ("confirm", ("--audience", "engineering")),
        ("withdraw", ("--arev", "1", "--reason", "Correction.")),
    ],
)
def test_magazine_human_only_commands_refuse_non_tty(
    monkeypatch,
    command: str,
    extra: tuple[str, ...],
) -> None:
    monkeypatch.setattr(magazine.sys, "stdin", type("Stdin", (), {"isatty": lambda self: False})())
    result = runner.invoke(
        magazine.app,
        [
            command,
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            *(("--issue", "1") if command != "attest" else ()),
            *extra,
        ],
    )

    assert result.exit_code != 0
    assert "interactive terminal" in result.output


@pytest.mark.parametrize(
    ("mode", "command", "extra"),
    [
        ("piped-stdin", "approve", ("--stage", "save")),
        ("redirected-stdout", "send", ()),
    ],
)
def test_real_magazine_cli_refuses_non_process_tty(
    tmp_path: Path,
    mode: str,
    command: str,
    extra: tuple[str, ...],
) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    args = [
        sys.executable,
        "-c",
        "from cli import app; app()",
        "magazine",
        command,
        "--program",
        "acme",
        "--edition",
        "acme_wins",
        "--issue",
        "1",
        *extra,
    ]
    if mode == "piped-stdin":
        completed = subprocess.run(
            args,
            cwd=repo_root,
            input="",
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
        )
        output = completed.stdout
    else:
        output_path = tmp_path / "redirected-output.txt"
        with output_path.open("w", encoding="utf-8") as redirected:
            completed = subprocess.run(
                args,
                cwd=repo_root,
                stdin=subprocess.DEVNULL,
                stdout=redirected,
                stderr=subprocess.STDOUT,
                text=True,
                check=False,
            )
        output = output_path.read_text(encoding="utf-8")

    assert completed.returncode != 0
    assert "interactive terminal" in output


def test_record_sent_route_is_removed() -> None:
    result = runner.invoke(
        magazine.app,
        [
            "record",
            "--program",
            "acme",
            "--edition",
            "acme_wins",
            "--issue",
            "1",
            "--sent",
            "sent",
        ],
    )

    assert result.exit_code != 0
    assert "No such option: --sent" in result.output


def test_magazine_cli_has_one_ado_network_seam() -> None:
    source_path = (
        Path(__file__).resolve().parents[2]
        / "src"
        / "commands"
        / "magazine.py"
    )
    tree = ast.parse(source_path.read_text(encoding="utf-8"))
    forbidden = {
        "httpx",
        "requests",
        "socket",
        "urllib",
        "urllib3",
        "aiohttp",
        "subprocess",
    }
    imports = {
        alias.name.split(".", 1)[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    } | {
        node.module.split(".", 1)[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module
    }
    assert imports.isdisjoint(forbidden)

    functions = {
        node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)
    }
    ado_constructors = [
        name
        for name, function in functions.items()
        if any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "ADOClient"
            for node in ast.walk(function)
        )
    ]
    assert ado_constructors == ["_verify_ado_revisions"]
    verifier_calls = [
        name
        for name, function in functions.items()
        if any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "_verify_ado_revisions"
            for node in ast.walk(function)
        )
    ]
    assert verifier_calls == ["confirm_command"]


def _snapshot(program_root: Path) -> dict[Path, str]:
    return {
        path.relative_to(program_root): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in program_root.rglob("*")
        if path.is_file()
    }


def _invoke_isolated(
    args: list[str],
    *,
    program_root: Path,
    expect_changed: bool = True,
) -> object:
    before = _snapshot(program_root)
    result = runner.invoke(cli.app, ["magazine", *args])
    after = _snapshot(program_root)
    changed = {
        path
        for path in before.keys() | after.keys()
        if before.get(path) != after.get(path)
    }
    assert result.exit_code == 0, result.output
    lease_paths = {
        Path("ledger/workspace_lease.sqlite3"),
        Path("ledger.capture.lock"),
    }
    domain_changed = changed - lease_paths
    assert bool(domain_changed) is expect_changed, (
        f"Unexpected file mutation state for magazine {' '.join(args)}: "
        f"{sorted(path.as_posix() for path in domain_changed)}"
    )
    assert all(
        (path.parts and path.parts[0] == "magazine")
        or path.as_posix() == "ledger/workspace_lease.sqlite3"
        or path.as_posix() == "ledger.capture.lock"
        for path in changed
    ), (
        "Magazine CLI changed files outside the magazine path: "
        f"{sorted(path.as_posix() for path in changed)}"
    )
    return result


def _copy_item(
    source: str,
    target_root: Path,
    *,
    kind_fields: dict[str, object] | None = None,
) -> None:
    payload = yaml.safe_load(
        (
            FIXTURE_ROOT
            / "acme"
            / "magazine"
            / "items"
            / f"{source}.yaml"
        ).read_text(encoding="utf-8")
    )
    payload["program_id"] = "program_b"
    payload["owner"] = "person:person_c"
    payload["group"] = "group-b"
    if "contact" in payload:
        payload["contact"]["person"] = "person:person_c"
    help_config = payload.get("help")
    if isinstance(help_config, dict):
        help_config["contact"] = "person:person_c"
    if payload.get("facts"):
        payload["facts"][0]["sources"][0].update(
            org="program-b",
            project="notes",
            work_item_id=1,
            revision=1,
            url="https://program-b.invalid/work-items/1",
        )
    if kind_fields is not None:
        payload["kind_fields"] = kind_fields
    target = target_root / "magazine" / "items" / f"{source}.yaml"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")


def _program_b_root(tmp_path: Path) -> Path:
    programs_root = tmp_path / "programs"
    program_root = programs_root / "program_b"
    shutil.copytree(FIXTURE_ROOT / "program_b", program_root)
    _copy_item("itm-local", program_root)
    _copy_item("itm-practice", program_root)
    _copy_item("itm-update", program_root)
    plan = (
        {
            "schema_version": "1.0",
            "edition_id": "program_b_notes",
            "issue": 1,
            "target_send_date": "2026-11-17",
            "slots": {
                "spotlight": ["itm-local"],
                "how-to": ["itm-practice"],
                "changes": ["itm-update"],
            },
            "about_latest": {"group-b": "itm-local"},
            "scope_labels": {},
        }
    )
    plan_path = (
        program_root
        / "magazine"
        / "editions"
        / "program_b_notes"
        / "issues"
        / "issue_001"
        / "plan.yaml"
    )
    plan_path.parent.mkdir(parents=True, exist_ok=True)
    plan_path.write_text(yaml.safe_dump(plan, sort_keys=False), encoding="utf-8")
    return program_root


def _synthetic_registry(monkeypatch) -> None:
    stamp = datetime(2020, 1, 1, tzinfo=timezone.utc)
    alias = EntityAlias(
        "person_c",
        "legacy",
        AliasStatus.ACTIVE,
        None,
        None,
        "synthetic",
        None,
        stamp,
        stamp,
        "synthetic",
    )
    entity = CanonicalEntity(
        "synthetic",
        "person_c",
        "person",
        "Person C",
        (alias,),
        "org",
        stamp,
    )
    monkeypatch.setattr(
        store,
        "_registry_documents",
        lambda _root: (
            (entity,),
            (),
            {"person_c": "Person C"},
            Path("synthetic-people-directory.yaml"),
        ),
    )


def test_program_b_full_real_cli_is_second_program_and_path_isolated(
    tmp_path: Path,
    monkeypatch,
) -> None:
    program_root = _program_b_root(tmp_path)
    programs_root = program_root.parent
    monkeypatch.setattr(magazine, "PROGRAMS_ROOT", programs_root)
    _synthetic_registry(monkeypatch)
    monkeypatch.setattr(magazine, "_require_interactive", lambda action: None)
    monkeypatch.setattr(
        magazine,
        "capture_operator_identity",
        lambda *args, **kwargs: OperatorIdentity(
            "magazine", "operator", "host", "session"
        ),
    )

    ado_calls: list[dict[str, object]] = []

    class StubADOClient:
        def __init__(self, *, organization: str, project: str) -> None:
            ado_calls.append({"operation": "init", "org": organization, "project": project})

        def list_work_item_revisions(
            self,
            work_item_id: int,
            **kwargs: object,
        ) -> list[dict[str, int]]:
            ado_calls.append(
                {"operation": "read", "id": work_item_id, **kwargs}
            )
            return [{"id": work_item_id, "rev": 1}]

    monkeypatch.setattr(magazine, "ADOClient", StubADOClient)

    def prompt(message: str) -> str:
        if "Type packet ID to attest:" in message:
            return message.split(": ", 1)[1]
        if "Type issue number" in message:
            return "1"
        return "yes"

    monkeypatch.setattr(magazine.typer, "prompt", prompt)
    base = ["--program", "program_b", "--edition", "program_b_notes"]

    new_payload = yaml.safe_load(
        (
            program_root / "magazine" / "items" / "itm-update.yaml"
        ).read_text(encoding="utf-8")
    )
    new_payload["id"] = "itm-cli-new"
    new_item_path = tmp_path / "new-item.yaml"
    new_item_path.write_text(
        yaml.safe_dump(new_payload, sort_keys=False),
        encoding="utf-8",
    )
    _invoke_isolated(
        ["item", "new", *base, "--file", str(new_item_path)],
        program_root=program_root,
    )
    edited = yaml.safe_load(
        (
            program_root / "magazine" / "items" / "itm-update.yaml"
        ).read_text(encoding="utf-8")
    )
    edited["summary"] = "A synthetic update revised through the real CLI."
    edited_path = tmp_path / "edited-item.yaml"
    edited_path.write_text(
        yaml.safe_dump(edited, sort_keys=False),
        encoding="utf-8",
    )
    _invoke_isolated(
        [
            "item",
            "edit",
            *base,
            "--item",
            "itm-update",
            "--file",
            str(edited_path),
        ],
        program_root=program_root,
    )

    _invoke_isolated(
        ["packets", *base, "--issue", "1"],
        program_root=program_root,
    )
    issue_root = (
        program_root
        / "magazine"
        / "editions"
        / "program_b_notes"
        / "issues"
        / "issue_001"
    )
    packets = [
        json.loads(line)
        for line in (issue_root / "packets.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    for packet in packets:
        _invoke_isolated(
            [
                "attest",
                *base,
                "--packet",
                packet["packet_id"],
                "--verdict",
                "yes",
                "--note",
                "Synthetic owner approved.",
            ],
            program_root=program_root,
        )
    _invoke_isolated(
        ["render", *base, "--issue", "1"],
        program_root=program_root,
    )
    assert not ado_calls

    render_root = issue_root / "render" / "rev_1"
    payload = json.loads((render_root / "payload.json").read_text(encoding="utf-8"))
    render_digest = json.loads(
        (render_root / "manifest.json").read_text(encoding="utf-8")
    )["render_digest"]
    page = {
        "site": "https://program-b.invalid/teams/notes",
        "list_id": "00000000-0000-0000-0000-000000000002",
        "item_id": "7",
        "file_name": "Program-B-1.aspx",
    }

    def readback(
        name: str,
        version: str,
        *,
        published: bool,
    ) -> Path:
        path = tmp_path / name
        path.write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "observation_id": name,
                    "observed_at": "2026-11-17T18:00:00Z",
                    "page": page,
                    "page_version": version,
                    "has_newer_draft": False,
                    "publication": {
                        "published_version": version if published else None,
                        "latest_published_version": version if published else None,
                        "published_at": "2026-11-17T17:00:00Z" if published else None,
                        "approved": True if published else None,
                        "render_digest": render_digest,
                    },
                    "checkout": None,
                    "payload": payload,
                    "analytics": {},
                }
            ),
            encoding="utf-8",
        )
        return path

    pin = readback("program-b-pin.json", "1.0", published=False)
    _invoke_isolated(
        [
            "record",
            *base,
            "--issue",
            "1",
            "--pin",
            "--item-id",
            "7",
            "--file-name",
            "Program-B-1.aspx",
            "--readback",
            str(pin),
        ],
        program_root=program_root,
    )
    _invoke_isolated(
        ["render", *base, "--issue", "1"],
        program_root=program_root,
        expect_changed=False,
    )
    draft = readback("program-b-draft.json", "2.0", published=False)
    _invoke_isolated(
        ["record", *base, "--issue", "1", "--draft", "--readback", str(draft)],
        program_root=program_root,
    )
    assert not ado_calls

    _invoke_isolated(
        [
            "confirm",
            *base,
            "--issue",
            "1",
            "--audience",
            "readers",
        ],
        program_root=program_root,
    )
    assert ado_calls == [
        {"operation": "init", "org": "program-b", "project": "notes"},
        {
            "operation": "read",
            "id": 1,
            "start_after_revision": 0,
            "page_size": 1,
            "max_pages": 1,
        },
    ]
    publish = readback("program-b-publish.json", "3.0", published=True)
    _invoke_isolated(
        ["record", *base, "--issue", "1", "--publish", "--readback", str(publish)],
        program_root=program_root,
    )
    monkeypatch.setattr(
        magazine,
        "_send_flow",
        lambda *args, **kwargs: {"outcome": "sent"},
    )
    monkeypatch.setattr(
        magazine, "_resolve_program_root", lambda program: program_root
    )
    sent = runner.invoke(cli.app, ["magazine", "send", *base, "--issue", "1"])
    assert sent.exit_code == 0, sent.output
    assert '"outcome": "sent"' in sent.output
    _invoke_isolated(
        [
            "withdraw",
            *base,
            "--issue",
            "1",
            "--arev",
            "1",
            "--reason",
            "Synthetic privacy request.",
        ],
        program_root=program_root,
    )
    assert len(ado_calls) == 2
    assert not any(
        path.name in {"narratives", "overrides", "archive"}
        for path in program_root.iterdir()
        if path.is_dir()
    )
    assert (
        program_root
        / "magazine"
        / "archive"
        / "program_b_notes"
        / "issue_001"
        / "arev_1"
        / "tombstone.json"
    ).is_file()
