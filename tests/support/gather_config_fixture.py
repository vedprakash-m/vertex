from collections.abc import Callable
from functools import wraps
from pathlib import Path

import pytest

from src.commands import gather
from src.commands.gather_pipeline.models import GatherArtifacts


GATHER_ADO_YAML = (
    "ado:\n  organization: example\n  project: example\n"
    "  area_paths: [example]\n  work_item_types: [Task]\n  date_window_days: 7\n"
)


def seed_gather_program(root: Path, program_id: str = "acme") -> None:
    path = root / program_id / "program.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"id: {program_id}\nname: Acme\n" + GATHER_ADO_YAML, encoding="utf-8")


def install_gather_config_fixture(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Supply config to synthetic gathers that used to mock the entire program context."""
    original: Callable[..., GatherArtifacts] = gather.gather_program

    @wraps(original)
    def gather_fixture(program_id: str, **kwargs) -> GatherArtifacts:
        root = kwargs.get("programs_root") or gather.PROGRAMS_ROOT
        if root.is_relative_to(tmp_path) and not (root / program_id / "program.yaml").exists():
            seed_gather_program(root, program_id)
        return original(program_id, **kwargs)

    monkeypatch.setattr(gather, "gather_program", gather_fixture)
