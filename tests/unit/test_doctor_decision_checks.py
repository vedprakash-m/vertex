from __future__ import annotations

from pathlib import Path

import yaml

from src.commands.doctor_checks.decision_checks import run_decision_doctor


def test_run_decision_doctor_fails_when_edition_is_missing(tmp_path) -> None:
    report = run_decision_doctor(
        edition_name="missing_weekly",
        editions_root=tmp_path / "editions",
        programs_root=tmp_path / "programs",
        load_milestone_owner_aliases_fn=lambda program_id: (),
    )

    assert report.checks[0].label == "Decisions"
    assert report.checks[0].status == "fail"


def test_decision_doctor_accepts_registry_lanes_but_still_rejects_unknown(tmp_path: Path) -> None:
    editions = tmp_path / "editions"
    programs = tmp_path / "programs"
    program = programs / "demo"
    editions.mkdir()
    program.mkdir(parents=True)

    def write(path: Path, content: dict) -> None:
        path.write_text(yaml.safe_dump(content), encoding="utf-8")

    write(editions / "demo_weekly.yaml", {
        "schema_version": "2.0", "id": "demo_weekly", "program_id": "demo", "name": "Demo",
        "type": "detailed", "altitude": "helicopter", "cadence": "weekly",
    })
    write(program / "program.yaml", {"schema_version": "2.0", "id": "demo", "name": "Demo"})
    write(program / "workstreams.yaml", {"schema_version": "2.0", "workstreams": [
        {"id": "authored", "name": "Authored"},
    ]})
    write(program / "scorecards.yaml", {"schema_version": "2.0", "scorecards": []})
    write(program / "workstream_registry.yaml", {"schema_version": "1.0", "workstreams": [
        {"id": "registry", "name": "Registry", "lifecycle_state": "active"},
    ]})
    decisions = {"schema_version": "1.0", "decisions": [
        {"id": lane, "title": lane, "context": "Synthetic", "decision": "Synthetic",
         "status": "proposed", "workstream_id": lane}
        for lane in ("authored", "registry")
    ]}
    write(program / "decisions.yaml", decisions)

    def report():
        return run_decision_doctor(
            edition_name="demo_weekly", editions_root=editions, programs_root=programs,
            load_milestone_owner_aliases_fn=lambda program_id: (),
        ).checks[0]

    assert report().status == "ok"
    decisions["decisions"][1]["workstream_id"] = "unknown"
    write(program / "decisions.yaml", decisions)
    check = report()
    assert check.status == "fail"
    assert "Unknown workstream_id 'unknown'" in check.detail
