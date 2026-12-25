"""Doctor check registry exports."""

from pathlib import Path


def doctor_command_roots() -> tuple[Path, Path, Path, Path]:
    from src.commands import doctor
    repo = doctor.REPO_ROOT
    programs = doctor.PROGRAMS_ROOT
    if doctor.REPORTS_ROOT != repo / "reports" and programs == repo / "programs":
        programs = doctor.REPORTS_ROOT.parent / "programs"
    reports = doctor.REPORTS_ROOT if doctor.REPORTS_ROOT != repo / "reports" else programs.parent / "reports"
    archive = doctor.ARCHIVE_ROOT if doctor.ARCHIVE_ROOT != repo / "archive" else programs.parent / "archive"
    editions = doctor.EDITIONS_ROOT if doctor.EDITIONS_ROOT != repo / "editions" else programs.parent / "editions"
    return programs, reports, archive, editions

from src.commands.doctor_checks.magazine_checks import (
    MAGAZINE_DOCTOR_CHECKS,
    MAGAZINE_DOCTOR_REGISTRY_ENTRY,
    run_magazine_doctor,
)


__all__ = [
    "MAGAZINE_DOCTOR_CHECKS",
    "MAGAZINE_DOCTOR_REGISTRY_ENTRY",
    "run_magazine_doctor",
]
