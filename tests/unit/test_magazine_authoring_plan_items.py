from __future__ import annotations

import json
import shutil
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

import src.commands.magazine_authoring as authoring
from src.core.config_loader import EditorialRules, VerbositySettings
from src.core.magazine.lint import run_lint
from src.core.magazine.store import item_to_payload, load_item, load_plan

FIXTURE_ROOT = (
    Path(__file__).resolve().parents[1] / "fixtures" / "magazine" / "acme"
)


def _program(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    programs = tmp_path / "programs"
    root = programs / "acme"
    shutil.copytree(FIXTURE_ROOT, root)
    monkeypatch.setattr(authoring, "PROGRAMS_ROOT", programs)
    return root


def _editorial_rules() -> EditorialRules:
    return EditorialRules(
        schema_version="1.0",
        stale_warn_days=14,
        stale_block_days=30,
        banned_phrases=(),
        banned_openings=(),
        verbosity=VerbositySettings(None, None, None, None, None),
    )


def test_plan_content_command_sets_only_issue_content(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _program(tmp_path, monkeypatch)
    content = tmp_path / "content.yaml"
    content.write_text(yaml.safe_dump({"tiles": [{"item_id": "itm-featured", "fact_id": "first-pass-time", "caption": "A useful result."}]}), encoding="utf-8")
    authoring.plan_content_command("acme", "acme_wins", 1, content)
    assert load_plan(root, "acme_wins", 1).tiles[0].fact_id == "first-pass-time"
    content.write_text("unknown: true", encoding="utf-8")
    with pytest.raises(ValueError, match="only"):
        authoring.plan_content_command("acme", "acme_wins", 1, content)


def test_plan_content_lease_and_validation_preserve_old_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _program(tmp_path, monkeypatch)
    path = root / "magazine/editions/acme_wins/issues/issue_001/plan.yaml"
    old = path.read_bytes()
    content = tmp_path / "content.yaml"
    content.write_text(yaml.safe_dump({"tiles": [{"item_id": "itm-unknown", "fact_id": "fact", "caption": "A result."}]}), encoding="utf-8")
    real = authoring._read_plan_payload
    acquired = []
    monkeypatch.setattr(authoring, "acquire_lease", lambda *a, **k: acquired.append(True) or "lease")
    monkeypatch.setattr(authoring, "release_lease", lambda *a, **k: None)
    monkeypatch.setattr(authoring, "_read_plan_payload", lambda path: (acquired.copy() == [True] or pytest.fail("read outside lease")) and real(path))
    with pytest.raises(ValueError, match="unknown|placed"):
        authoring.plan_content_command("acme", "acme_wins", 1, content)
    assert path.read_bytes() == old


def test_plan_content_bad_url_preserves_old_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _program(tmp_path, monkeypatch)
    path = root / "magazine/editions/acme_wins/issues/issue_001/plan.yaml"
    old = path.read_bytes()
    content = tmp_path / "content.yaml"
    content.write_text(yaml.safe_dump({"closing": {"title": "Next", "text": "Share", "link": {"label": "Team", "url": "http://acme.invalid"}, "forward": "Forward"}}), encoding="utf-8")
    with pytest.raises(ValueError, match="https"):
        authoring.plan_content_command("acme", "acme_wins", 1, content)
    assert path.read_bytes() == old


def test_plan_new_place_and_drop_persist_valid_plan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _program(tmp_path, monkeypatch)

    authoring.plan_new_command(
        "acme",
        "acme_wins",
        2,
        date(2026, 12, 15),
        publication="manual",
        intake="none",
    )
    plan = load_plan(program_root, "acme_wins", 2)
    assert plan.target_send_date == date(2026, 12, 15)
    plan_path = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_002"
        / "plan.yaml"
    )
    raw = yaml.safe_load(plan_path.read_text(encoding="utf-8"))
    assert raw["publication"] == "manual"
    assert raw["intake"] == "none"

    authoring.plan_place_command(
        "acme", "acme_wins", 2, "itm-local", "local"
    )
    authoring.plan_drop_command(
        "acme", "acme_wins", 2, "itm-local", "Source was withdrawn."
    )
    raw = yaml.safe_load(plan_path.read_text(encoding="utf-8"))
    assert raw["slots"]["local"] == []
    assert raw["dropped_items"]["itm-local"] == "Source was withdrawn."
    load_plan(program_root, "acme_wins", 2)


def test_item_new_and_revision_checked_edit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _program(tmp_path, monkeypatch)

    authoring.item_new_command(
        "acme", "acme_wins", "story", "itm-scaffold"
    )
    created = load_item(program_root, "itm-scaffold")
    assert created.revision == 1

    edit_path = tmp_path / "item.yaml"
    edit_path.write_text(
        yaml.safe_dump(item_to_payload(created), sort_keys=False),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="STALE"):
        authoring.item_edit_command(
            "acme",
            "acme_wins",
            "itm-scaffold",
            edit_path,
            expect_revision=2,
        )

    authoring.item_edit_command(
        "acme",
        "acme_wins",
        "itm-scaffold",
        edit_path,
        expect_revision=1,
    )
    assert load_item(program_root, "itm-scaffold").revision == 2


def test_item_new_scaffolds_from_accepted_intake(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _program(tmp_path, monkeypatch)
    edition_path = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "edition.yaml"
    )
    edition = yaml.safe_load(edition_path.read_text(encoding="utf-8"))
    edition["intake"] = {
        "enabled": True,
        "list_id": "11111111-1111-1111-1111-111111111111",
    }
    edition_path.write_text(
        yaml.safe_dump(edition, sort_keys=False),
        encoding="utf-8",
    )
    fingerprint = "a" * 64
    content = {
        "Title": "Release proof",
        "Owner": "person@example.test",
        "Team": "Evidence",
        "Kind": "story",
        "Problem": "Changes were hard to verify.",
        "What changed": "Release proof is now captured.",
        "Before and after": "Manual verification became deterministic.",
        "Try it": "Run the proof command.",
    }
    intake_root = (
        program_root
        / "magazine"
        / "intake"
        / "11111111-1111-1111-1111-111111111111"
        / "intake-1"
    )
    intake_root.mkdir(parents=True)
    (intake_root / f"{fingerprint}.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": "3.0",
                "id": "intake-1",
                "content_sha256": fingerprint,
                "content": content,
            }
        ),
        encoding="utf-8",
    )
    (intake_root / "decision.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": "3.0",
                "decision": "Accepted",
                "decided_fingerprint": fingerprint,
            }
        ),
        encoding="utf-8",
    )

    authoring.item_new_command(
        "acme",
        "acme_wins",
        "story",
        "itm-intake",
        from_intake="intake-1",
    )

    created = load_item(program_root, "itm-intake")
    assert created.title == "Release proof"
    assert created.summary == "Changes were hard to verify."
    assert created.team == "Evidence"
    assert created.kind_fields == {
        "before": "Manual verification became deterministic.",
        "after": "Release proof is now captured.",
        "how_it_works": "Run the proof command.",
    }


def test_render_writes_preview_only_even_with_pending_owner_gate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    program_root = _program(tmp_path, monkeypatch)
    authoring.render_command("acme", "acme_wins", 1)

    render_root = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
        / "render"
    )
    assert (render_root / "preview.html").is_file()
    meta = yaml.safe_load(
        (render_root / "preview.meta.json").read_text(encoding="utf-8")
    )
    assert len(meta["render_digest"]) == 64
    assert "QG-4" in {
        result["gate_id"]
        for result in meta["gates"]
    }
    assert not (render_root / "bundle").exists()
    handoffs = [
        json.loads(line.removeprefix("HANDOFF "))
        for line in capsys.readouterr().out.splitlines()
        if line.startswith("HANDOFF ")
    ]
    assert len(handoffs) == 1
    assert handoffs[0]["handoff"] == {
        "type": "preview-review",
        "artifact": str(render_root / "preview.html"),
        "expect": "the operator's preview review decision",
    }


def test_render_check_failed_gate_exits_nonzero_but_pending_owner_does_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import typer
    program_root = _program(tmp_path, monkeypatch)
    path = program_root / "magazine/items/itm-featured.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    raw["status_line"] = "Live with 99 users"
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(typer.Exit) as error:
        authoring.render_command("acme", "acme_wins", 1, check=True)
    assert error.value.exit_code == 1
    raw.pop("status_line")
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    authoring.render_command("acme", "acme_wins", 1, check=True)


@pytest.mark.parametrize("with_packet", [False, True])
def test_render_check_names_unknown_tile_caption_fact_without_traceback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], with_packet: bool) -> None:
    import typer
    root = _program(tmp_path, monkeypatch)
    if with_packet:
        directory = root / "people_directory.yaml"
        people = yaml.safe_load(directory.read_text(encoding="utf-8"))
        for person in people["people"]:
            person["email"] = person["entity_id"] + "@example.invalid"
        directory.write_text(yaml.safe_dump(people), encoding="utf-8")
        authoring.packets_command("acme", "acme_wins", 1)
    path = root / "magazine/editions/acme_wins/issues/issue_001/plan.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    raw["tiles"] = [{"item_id": "itm-featured", "fact_id": "first-pass-time", "caption": "A {{fact:missing}} caption"}]
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(typer.Exit) as error:
        authoring.render_command("acme", "acme_wins", 1, check=True)
    assert error.value.exit_code == 1
    output = capsys.readouterr().out
    assert "MG-3: plan.tiles.0.caption: references missing fact 'missing'." in output
    assert "Traceback" not in output


def test_lint_fact_proposals_are_stable_and_preserve_source_fidelity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _program(tmp_path, monkeypatch)
    item_path = program_root / "magazine" / "items" / "itm-featured.yaml"
    item_path.write_text(
        item_path.read_text(encoding="utf-8").replace(
            "A review workflow now produces a useful starting point.",
            "A review workflow now produces a useful starting point for 3 workflows.",
        ),
        encoding="utf-8",
    )

    report = run_lint(
        program_root=program_root,
        edition_id="acme_wins",
        issue=1,
        editorial_rules=_editorial_rules(),
        registry_names=(),
    )
    serialized = yaml.safe_load(report.proposals_path.read_text(encoding="utf-8"))
    fact_proposals = [
        proposal
        for proposal in serialized["proposals"]
        if "sourced fact" in proposal["reason"]
    ]

    assert fact_proposals[0]["proposal_id"] == "itm-featured-f1"
    assert "{{fact:itm-featured-f1}}" in fact_proposals[0]["replacement"]
    assert fact_proposals[0]["replacement"].endswith(
        "{{fact:itm-featured-f1}} workflows."
    )
    repeated = run_lint(
        program_root=program_root,
        edition_id="acme_wins",
        issue=1,
        editorial_rules=_editorial_rules(),
        registry_names=(),
    )
    assert repeated.proposals == report.proposals


def test_lint_does_not_propose_exempt_identifier_digits(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _program(tmp_path, monkeypatch)
    item_path = program_root / "magazine" / "items" / "itm-featured.yaml"
    item_path.write_text(
        item_path.read_text(encoding="utf-8").replace(
            "A review workflow now produces a useful starting point.",
            "ADO 123 delayed 5 workflows.",
        ),
        encoding="utf-8",
    )

    report = run_lint(
        program_root=program_root,
        edition_id="acme_wins",
        issue=1,
        editorial_rules=_editorial_rules(),
        registry_names=(),
    )

    replacements = [
        proposal.replacement
        for proposal in report.proposals
        if "sourced fact" in proposal.reason
    ]
    assert replacements
    assert all("ADO 123" in replacement for replacement in replacements)
    assert any("{{fact:itm-featured-f1}}" in replacement for replacement in replacements)


def test_qa_records_v3_issue_codes_after_verified_draft(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = _program(tmp_path, monkeypatch)
    draft = SimpleNamespace(
        result="match",
        observation_id="draft-1",
        render_digest="a" * 64,
    )
    monkeypatch.setattr(authoring, "load_receipts", lambda *_args, **_kwargs: ())
    monkeypatch.setattr(
        authoring,
        "readiness",
        lambda *_args, **_kwargs: SimpleNamespace(
            latest_draft=draft,
            pin_epoch=1,
        ),
    )

    authoring.qa_command(
        "acme",
        "acme_wins",
        1,
        "issues",
        "link, text_mismatch",
        "Two structural fixes.",
    )

    path = (
        program_root
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
        / "receipts.jsonl"
    )
    record = json.loads(path.read_text(encoding="utf-8").splitlines()[-1])
    assert record["schema_version"] == "3.0"
    assert record["codes"] == ["link", "text_mismatch"]
    assert record["draft_observation_id"] == "draft-1"
