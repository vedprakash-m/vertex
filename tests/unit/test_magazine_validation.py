from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
import shutil
from typing import Any, Callable

import pytest
import yaml

from src.core.magazine import store
from src.core.magazine.digest import canonical_json_bytes, render_digest
from src.core.magazine.models import (
    ActionLink,
    ContactLine,
    GateResult,
    ItemStatus,
    RenderManifest,
    ResolvedIssue,
    TextOrigin,
)
from src.core.magazine.store import (
    item_from_payload,
    item_to_payload,
    load_edition,
    load_item,
    load_plan,
    resolve_issue,
    write_item,
)
from src.core.magazine.traversal import iter_text_spans
from src.core.exceptions import ConfigError
from src.core.people_entity_schema import CanonicalEntity, EntityStatus


FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "magazine"


@pytest.fixture
def program_root(tmp_path: Path) -> Path:
    root = tmp_path / "acme"
    shutil.copytree(FIXTURE_ROOT / "acme", root)
    return root


def _edit(path: Path, mutation: Callable[[dict[str, Any]], None]) -> None:
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    mutation(payload)
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")


@pytest.mark.parametrize(
    ("helper", "value", "message"),
    [
        (store._mapping, [], "mapping"),
        (store._list, {}, "list"),
        (store._str, "", "string"),
        (store._int, True, "integer"),
        (store._bool, 1, "boolean"),
        (store._date, 1, "date"),
        (store._date, "not-a-date", "ISO"),
    ],
)
def test_low_level_invalid_shapes_fail_loudly(helper, value, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        helper(value, "field")


def test_record_file_and_containment_failures_are_explicit(program_root: Path) -> None:
    with pytest.raises(ConfigError, match="Missing required file"):
        load_item(program_root, "itm-missing")
    with pytest.raises(ValueError, match="escapes"):
        store._safe_path(program_root, "..", "outside.yaml")

    path = program_root / "magazine" / "items" / "itm-featured.yaml"
    path.write_text("[broken", encoding="utf-8")
    with pytest.raises(ConfigError, match="Invalid YAML"):
        load_item(program_root, "itm-featured")


def _edition_mutations() -> list[tuple[str, Callable[[dict[str, Any]], None]]]:
    return [
        ("id mismatch", lambda payload: payload.update(edition_id="other")),
        ("bad primitive", lambda payload: payload["sections"][0].update(pick="unknown")),
        ("bad kinds", lambda payload: payload["sections"][0].update(kinds=["update"])),
        ("bad bounds", lambda payload: payload["sections"][0].update(min=-1)),
        ("short tone", lambda payload: payload["palette"]["status_tones"].update(gray=["x"])),
        ("duplicate section", lambda payload: payload["sections"].append(payload["sections"][0])),
        ("duplicate group", lambda payload: payload["groups"].append(payload["groups"][0])),
        ("missing evidence", lambda payload: payload["evidence_labels"].pop("reported")),
        (
            "duplicate evidence text",
            lambda payload: payload["evidence_labels"].update(reported="measured"),
        ),
    ]


@pytest.mark.parametrize(("label", "mutation"), _edition_mutations())
def test_edition_validation_rejects_invalid_inputs(
    program_root: Path, label: str, mutation: Callable[[dict[str, Any]], None]
) -> None:
    path = program_root / "magazine" / "editions" / "acme_wins" / "edition.yaml"
    _edit(path, mutation)
    with pytest.raises(ValueError):
        load_edition(program_root, "acme_wins")


def test_all_item_serializations_round_trip(program_root: Path) -> None:
    for item_id in ("itm-featured", "itm-local", "itm-practice", "itm-update"):
        item = load_item(program_root, item_id)
        assert item_from_payload(item_to_payload(item)) == item


def test_story_optional_and_practice_optional_fields_are_traversed(program_root: Path) -> None:
    edition = load_edition(program_root, "acme_wins")
    plan = load_plan(program_root, "acme_wins", 1)
    issue = resolve_issue(program_root, edition, plan)
    featured, local, practice, update = issue.items
    featured = replace(
        featured,
        item=replace(
            featured.item,
            team="Team A",
            status=ItemStatus("Pilot", "blue", "Owner checked"),
            contact=ContactLine("Ask", "person:person_b"),
            cta=ActionLink("Read", "https://acme.invalid/read"),
        ),
    )
    resolved_issue = ResolvedIssue(edition, plan, (featured, local, practice, update), issue.registry_slice)
    paths = {span.path for span in iter_text_spans(resolved_issue)}

    assert "items.itm-featured.team" in paths
    assert "items.itm-featured.status.note" in paths
    assert "items.itm-featured.cta.label" in paths
    assert "items.itm-featured.contact.label" in paths
    assert any(path.startswith("items.itm-practice.help") for path in paths)
    assert "items.itm-update.row_label" in paths
    assert "items.itm-update.cta.label" in paths


def test_fact_source_and_item_validation_edges(program_root: Path) -> None:
    featured_path = program_root / "magazine" / "items" / "itm-featured.yaml"
    featured_payload = yaml.safe_load(featured_path.read_text(encoding="utf-8"))
    cases: list[Callable[[dict[str, Any]], None]] = [
        lambda payload: payload["facts"][0].update(sources=[]),
        lambda payload: payload["facts"][0]["sources"][0].update(ref_type="manual_entry"),
        lambda payload: payload["facts"][0].update(label="measured"),
        lambda payload: payload["facts"][0].update(label="estimated"),
        lambda payload: payload.update(revision=0),
        lambda payload: payload["status"].update(tone="red"),
    ]
    for mutation in cases:
        payload = yaml.safe_load(yaml.safe_dump(featured_payload))
        mutation(payload)
        with pytest.raises(ValueError):
            item_from_payload(payload)

    practice_path = program_root / "magazine" / "items" / "itm-practice.yaml"
    _edit(practice_path, lambda payload: payload.update(steps=["Only", "Two"]))
    with pytest.raises(ValueError, match="3 to 7"):
        load_item(program_root, "itm-practice")


def test_plan_validation_edges(program_root: Path) -> None:
    path = program_root / "magazine" / "editions" / "acme_wins" / "issues" / "issue_001" / "plan.yaml"
    _edit(path, lambda payload: payload["slots"]["local"].append("itm-featured"))
    with pytest.raises(ValueError, match="more than once"):
        load_plan(program_root, "acme_wins", 1)

    with pytest.raises(ValueError, match="positive"):
        load_plan(program_root, "acme_wins", 0)

    original = yaml.safe_load(path.read_text(encoding="utf-8"))
    original["issue"] = 2
    path.write_text(yaml.safe_dump(original, sort_keys=False), encoding="utf-8")
    with pytest.raises(ValueError, match="identity"):
        load_plan(program_root, "acme_wins", 1)


def test_resolved_issue_checks_program_section_group_kind_and_latest(program_root: Path) -> None:
    edition = load_edition(program_root, "acme_wins")
    plan = load_plan(program_root, "acme_wins", 1)
    with pytest.raises(ValueError, match="program_id"):
        resolve_issue(program_root, replace(edition, program_id="other"), plan)
    with pytest.raises(ValueError, match="edition_id"):
        resolve_issue(program_root, edition, replace(plan, edition_id="other"))
    with pytest.raises(ValueError, match="unknown section"):
        resolve_issue(
            program_root, edition, replace(plan, slots={"missing": ("itm-featured",)})
        )

    bad_plan = replace(
        plan, slots={"featured": ("itm-practice",), "local": (), "practices": (), "adoption": ()}
    )
    with pytest.raises(ValueError, match="not allowed"):
        resolve_issue(program_root, edition, bad_plan)

    _edit(
        program_root / "magazine" / "items" / "itm-featured.yaml",
        lambda payload: payload.update(program_id="other_program"),
    )
    with pytest.raises(ValueError, match="program_id"):
        resolve_issue(program_root, edition, plan)

    _edit(
        program_root / "magazine" / "items" / "itm-featured.yaml",
        lambda payload: payload.update(program_id="acme", group="missing"),
    )
    with pytest.raises(ValueError, match="unknown group"):
        resolve_issue(program_root, edition, plan)

    (program_root / "magazine" / "items" / "itm-featured.yaml").write_text(
        (FIXTURE_ROOT / "acme" / "magazine" / "items" / "itm-featured.yaml").read_text(
            encoding="utf-8"
        ),
        encoding="utf-8",
    )
    for about_latest, message in (
        ({"missing": "itm-featured"}, "unknown group"),
        ({"team-a": "itm-missing"}, "unplaced item"),
    ):
        with pytest.raises(ValueError, match=message):
            resolve_issue(program_root, edition, replace(plan, about_latest=about_latest))


def test_item_dates_reject_datetime_values(program_root: Path) -> None:
    path = program_root / "magazine" / "items" / "itm-update.yaml"
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    payload["as_of"] = "2026-10-15T12:00:00Z"
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")

    with pytest.raises(ValueError, match="calendar date"):
        load_item(program_root, "itm-update")


def test_resolution_supports_registry_alias_and_aliases_in_item_text(program_root: Path) -> None:
    _edit(
        program_root / "magazine" / "items" / "itm-featured.yaml",
        lambda payload: payload["kind_fields"].update(after="Ask {{person:person_b}}."),
    )
    edition = load_edition(program_root, "acme_wins")
    plan = load_plan(program_root, "acme_wins", 1)
    issue = resolve_issue(program_root, edition, plan)
    featured = next(item for item in issue.items if item.item.id == "itm-featured")

    assert featured.references["{{person:person_b}}"] == "Person B"
    assert any(span.origin is TextOrigin.AUTHORED for span in iter_text_spans(issue))


def test_registry_files_missing_and_resolver_errors_are_explicit(
    program_root: Path,
) -> None:
    (program_root / "people_directory.yaml").unlink()
    with pytest.raises(ValueError, match="required"):
        store._registry_documents(program_root)

    entity = CanonicalEntity(
        "workspace",
        "person_a",
        "person",
        "Person A",
        (),
        "org",
        datetime(2020, 1, 1, tzinfo=timezone.utc),
        EntityStatus.TOMBSTONED,
    )
    with pytest.raises(ValueError, match="unavailable"):
        store._resolve_person(
            "person_a",
            entities=(entity,),
            redirects=(),
            display_names={"person_a": "Person A"},
        )
    active = replace(entity, status=EntityStatus.ACTIVE)
    with pytest.raises(ValueError, match="no display"):
        store._resolve_person(
            "person_a", entities=(active,), redirects=(), display_names={}
        )


def test_digest_canonicalizes_paths_and_manifest_and_rejects_other_values() -> None:
    path_digest = canonical_json_bytes(Path("x") / "y")
    assert path_digest == b'"x\\\\y"' or path_digest == b'"x/y"'
    with pytest.raises(TypeError):
        canonical_json_bytes(object())

    manifest = RenderManifest(
        "1.0",
        "acme_wins",
        1,
        1,
        "a" * 64,
        "1.0.0",
        (("canvas.json", "b" * 64),),
        "c" * 64,
    )
    assert len(render_digest(manifest)) == 64
    assert GateResult("MG-1", True).diagnostics == ()


def test_write_item_creates_new_file(program_root: Path) -> None:
    item = replace(load_item(program_root, "itm-update"), id="itm-new")
    target = write_item(program_root, item)
    assert target.is_file()
    assert load_item(program_root, "itm-new") == item
