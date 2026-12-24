from datetime import date
from pathlib import Path
from threading import Event

from typer.testing import CliRunner

from src.commands import context_refresh
from src.core.exchange import refresh


def test_registered_routes_and_outcomes(monkeypatch, tmp_path: Path) -> None:
    import cli

    monkeypatch.setattr(context_refresh, "_paths", lambda: refresh.RefreshPaths(tmp_path / "state", tmp_path / "home"))
    runner = CliRunner()
    for route, code in (("begin", 3), ("check", 3), ("finish", 3), ("status", 3), ("repair", 3), ("drop", 3)):
        args = [route, "REQ-20261223-01"] if route == "drop" else [route]
        result = runner.invoke(cli.app, ["context", "refresh", *args])
        assert result.exit_code == code, result.output
        assert "disabled" in result.output.lower()


def test_facts_route_outputs_checked_citations_and_refusals(monkeypatch, tmp_path: Path) -> None:
    import cli
    from src.core.exchange.checks import Fact
    from src.core.exchange.facts import FactRecord

    paths = refresh.RefreshPaths(tmp_path, tmp_path)
    monkeypatch.setattr(context_refresh, "_paths", lambda: paths)
    record = FactRecord(Fact("alpha-1", "alpha", "2026-12-23", "confirmed", "The source sentence.", "source-one"),
                        "REQ-20261223-01", str(tmp_path), "a" * 64)
    from src.core.exchange.facts import Citation
    checked = Citation("draft.md", 2, "alpha-1", "The draft sentence.", record.fact, None)
    refused = Citation("draft.md", 3, "alpha-2", "The proposed sentence.", None, "missing fact")
    seen = []

    def facts(*args, **kwargs):
        seen.append(kwargs["files"])
        return refresh.FactsReport(refresh.Outcome.INCOMPLETE, "Some citations were refused.", (record,), (checked, refused))

    monkeypatch.setattr(context_refresh, "facts", facts)
    result = CliRunner().invoke(cli.app, ["context", "refresh", "facts", "--program", "alpha",
                                         "--check", "draft.md", "second.md", "--check", "third.md"])
    assert result.exit_code == 1
    assert seen == [(Path("draft.md"), Path("third.md"), Path("second.md"))]
    assert "alpha-1 | 2026-12-23 | confirmed | The source sentence. | source: source-one" in result.output
    assert "draft.md:2" in result.output and "The draft sentence." in result.output
    assert "draft.md:3" in result.output and "missing fact" in result.output


def test_facts_route_lists_real_checked_fields_and_reports_no_accepted_citations(monkeypatch, tmp_path: Path) -> None:
    import cli
    from tests.unit.test_exchange_refresh import published_alpha_fact

    paths = published_alpha_fact(tmp_path)
    monkeypatch.setattr(context_refresh, "_paths", lambda: paths)
    runner = CliRunner()
    result = runner.invoke(cli.app, ["context", "refresh", "facts", "--program", "alpha"])
    assert result.exit_code == 0
    assert "alpha-1 | 2026-12-23 | confirmed | The deployment finished. | source: https://dev.azure.com/example/1" in result.output
    blank = tmp_path / "blank.md"
    blank.write_text("No citation here.\n", encoding="utf-8")
    missing = tmp_path / "missing.md"
    missing.write_text("Not supported. <!-- fact: alpha-9 -->\n", encoding="utf-8")
    result = runner.invoke(cli.app, ["context", "refresh", "facts", "--program", "alpha",
                                     "--check", str(blank), str(missing)])
    assert result.exit_code == 1
    assert f"{blank}: no checked citations found" in result.output
    assert f"{missing}: no checked citations found" in result.output
    assert "alpha-9: missing fact" in result.output


def test_notice_wraps_and_never_changes_result(monkeypatch) -> None:
    calls = []
    monkeypatch.setattr(context_refresh, "notify_open_requests", lambda: calls.append(1))
    @context_refresh.with_open_request_notice
    def sample(value: int) -> int:
        return value
    assert sample(7) == 7 and calls == [1]
    @context_refresh.with_open_request_notice
    def failure() -> None:
        raise ValueError("original")
    try:
        failure()
    except ValueError as error:
        assert str(error) == "original"
    assert calls == [1, 1]
    def raising() -> None:
        raise RuntimeError("notice failed")
    monkeypatch.setattr(context_refresh, "notify_open_requests", raising)
    assert sample(9) == 9


def test_notice_bounds_wait_and_prints_once(monkeypatch) -> None:
    import src.commands.context_refresh as module
    event = Event()
    emitted = []
    monkeypatch.setattr(module, "quick_notice", lambda *args, **kwargs: (event.wait(1), refresh.Notice(1, 0, False))[1])
    monkeypatch.setattr(module.typer, "echo", lambda message, **kwargs: emitted.append(message))
    module.notify_open_requests(timeout_seconds=0.01)
    assert emitted == []
    event.set()
    module.notify_open_requests(timeout_seconds=1)
    assert emitted == ["1 exchange request open"]


def test_doctor_advisory_is_default_only(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(context_refresh, "quick_notice", lambda *args, **kwargs: refresh.Notice(1, 4, False))
    assert "4 days" in context_refresh.exchange_doctor_advisory(programs_root=tmp_path, today=date(2026, 12, 23))
    monkeypatch.setattr(context_refresh, "quick_notice", lambda *args, **kwargs: refresh.Notice(1, 3, False))
    assert "3 days" not in context_refresh.exchange_doctor_advisory(programs_root=tmp_path, today=date(2026, 12, 23))


def test_registered_gather_is_wrapped() -> None:
    from inspect import unwrap

    from typer.main import get_command

    import cli

    wrapped = unwrap(get_command(cli.app).commands["gather"].callback)
    assert wrapped.__code__.co_filename == cli.gather_command.__code__.co_filename
    assert wrapped.__code__.co_firstlineno == cli.gather_command.__code__.co_firstlineno


def test_doctor_default_human_only(monkeypatch, tmp_path: Path) -> None:
    import cli
    from src.commands import doctor

    monkeypatch.setattr(doctor, "run_doctor", lambda **kwargs: doctor.DoctorReport("fixture", ()))
    monkeypatch.setattr(doctor, "discover_report_editions", lambda **kwargs: ())
    monkeypatch.setattr(doctor, "exchange_doctor_advisory", lambda **kwargs: "Exchange: fixture.")
    runner = CliRunner()
    human = runner.invoke(cli.app, ["doctor"])
    assert human.exit_code == 0 and human.output.count("Exchange: fixture.") == 1
    structured = runner.invoke(cli.app, ["doctor", "--format", "json"])
    assert structured.exit_code == 0 and "Exchange:" not in structured.output


def test_command_prints_work_order_and_findings(monkeypatch, tmp_path: Path) -> None:
    import cli
    from src.core.exchange.requests import Question

    paths = refresh.RefreshPaths(tmp_path, tmp_path)
    monkeypatch.setattr(context_refresh, "_paths", lambda: paths)
    order = refresh.WorkOrder("REQ-20261223-01", "a" * 64, "map_check",
                              (Question(1, "First\nContinuation"),), tmp_path, ("REQ-20261223-01.md",),
                              "REQ-20261223-02", tmp_path / "work-map.yaml", "2026-11-23T10:00:00+00:00", True)
    monkeypatch.setattr(context_refresh, "begin", lambda *args, **kwargs: refresh.RefreshReport(
        refresh.Outcome.INCOMPLETE, "fixture", work_orders=(order,), answered=("old",), later=("new",)))
    output = CliRunner().invoke(cli.app, ["context", "refresh", "begin"]).output
    assert "Continuation" in output and "Since: 2026-11-23T10:00:00+00:00 (provisional default)" in output
    from src.core.exchange.checks import Finding

    monkeypatch.setattr(context_refresh, "check", lambda *args, **kwargs: refresh.CheckReport(
        refresh.Outcome.INCOMPLETE, "fixture", (refresh.DraftResult("REQ-20261223-01", "file", (Finding("x", "bad", 1),)),)))
    result = CliRunner().invoke(cli.app, ["context", "refresh", "check"])
    assert result.exit_code == 1 and "bad" in result.output


def test_command_prints_explicit_since_without_default_marker(monkeypatch, tmp_path: Path) -> None:
    import cli

    paths = refresh.RefreshPaths(tmp_path, tmp_path)
    monkeypatch.setattr(context_refresh, "_paths", lambda: paths)
    order = refresh.WorkOrder("REQ-20261223-01", "a" * 64, "custom", (), tmp_path, (), None, None, "2026-12-01")
    monkeypatch.setattr(context_refresh, "begin", lambda *args, **kwargs: refresh.RefreshReport(
        refresh.Outcome.INCOMPLETE, "fixture", work_orders=(order,)))
    output = CliRunner().invoke(cli.app, ["context", "refresh", "begin"]).output
    assert "Since: 2026-12-01" in output and "provisional default" not in output


def test_command_prints_previous_guidance_and_next_fact_ids(monkeypatch, tmp_path: Path) -> None:
    import cli

    paths = refresh.RefreshPaths(tmp_path, tmp_path)
    monkeypatch.setattr(context_refresh, "_paths", lambda: paths)
    order = refresh.WorkOrder("REQ-20261223-01", "a" * 64, "custom", (), tmp_path, (), None, None,
                              previous_path=tmp_path / "previous.md", previous_sha256="a" * 64,
                              fact_numbers=(("alpha", 3),))
    monkeypatch.setattr(context_refresh, "begin", lambda *args, **kwargs: refresh.RefreshReport(
        refresh.Outcome.INCOMPLETE, "fixture", work_orders=(order,)))
    output = CliRunner().invoke(cli.app, ["context", "refresh", "begin"]).output
    assert "reference only, not proof or approval" in output
    assert "Change only what changed" in output and "update the header" in output
    assert "Next fact ID: alpha-3" in output and "[F:<program-id>-<number>]" in output


def test_notice_failures_and_unfinished(monkeypatch) -> None:
    calls = []
    monkeypatch.setattr(context_refresh.typer, "echo", lambda message, **kwargs: calls.append(message))
    monkeypatch.setattr(context_refresh, "quick_notice", lambda *args, **kwargs: refresh.Notice(0, None, True))
    context_refresh.notify_open_requests()
    assert calls == ["1 unfinished exchange refresh"]
    monkeypatch.setattr(context_refresh, "quick_notice", lambda *args, **kwargs: (_ for _ in ()).throw(ValueError("bad")))
    context_refresh.notify_open_requests()
    assert calls == ["1 unfinished exchange refresh"]
    monkeypatch.setattr(context_refresh, "_paths", lambda: (_ for _ in ()).throw(ValueError("bad")))
    context_refresh.notify_open_requests()
    assert calls == ["1 unfinished exchange refresh"]


def test_doctor_unavailable_and_no_open(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(context_refresh, "quick_notice", lambda *args, **kwargs: (_ for _ in ()).throw(OSError("offline")))
    assert "cannot be read" in context_refresh.exchange_doctor_advisory(programs_root=tmp_path, today=date(2026, 12, 23))
    monkeypatch.setattr(context_refresh, "quick_notice", lambda *args, **kwargs: None)
    assert context_refresh.exchange_doctor_advisory(programs_root=tmp_path, today=date(2026, 12, 23)) is None
    monkeypatch.setattr(context_refresh, "quick_notice", lambda *args, **kwargs: refresh.Notice(0, None, True))
    assert "unfinished" in context_refresh.exchange_doctor_advisory(programs_root=tmp_path, today=date(2026, 12, 23))
