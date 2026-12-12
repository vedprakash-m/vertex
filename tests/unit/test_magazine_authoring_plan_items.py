from __future__ import annotations

from datetime import date
from pathlib import Path
import shutil

import pytest
import yaml

import src.commands.magazine_authoring as authoring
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


def test_render_writes_preview_only_even_with_pending_owner_gate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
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
    assert not (render_root / "bundle").exists()
