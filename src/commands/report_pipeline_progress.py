"""Progress reporting for the report pipeline."""

from __future__ import annotations

import typer

from src.commands.report_output import format_report_pipeline_progress_detail
from src.core.observability import RunLoggerAdapter
from src.core.pipeline import StageContext


def _emit_report_pipeline_progress(
    stage,
    index: int,
    total: int,
    before_ctx: StageContext,
    after_ctx: StageContext,
    elapsed_seconds: float,
) -> None:
    from src.commands import report as report_module

    del before_ctx
    detail = report_module._format_report_pipeline_progress_detail(stage.name(), after_ctx)
    suffix = f" | {detail}" if detail else ""
    typer.echo(f"[{index}/{total}] {stage.name():<10} {elapsed_seconds:0.2f}s{suffix}")


def _build_report_pipeline_progress_callback(
    *,
    show_progress: bool,
    trace_logger: RunLoggerAdapter | None,
):
    if not show_progress and trace_logger is None:
        return None

    def _progress(
        stage,
        index: int,
        total: int,
        before_ctx: StageContext,
        after_ctx: StageContext,
        elapsed_seconds: float,
    ) -> None:
        from src.commands import report as report_module

        if show_progress:
            report_module._emit_report_pipeline_progress(
                stage,
                index,
                total,
                before_ctx,
                after_ctx,
                elapsed_seconds,
            )
        if trace_logger is not None:
            detail = report_module._format_report_pipeline_progress_detail(stage.name(), after_ctx)
            trace_logger.info(
                "report stage completed",
                extra={
                    "stage": stage.name(),
                    "step_index": index,
                    "step_count": total,
                    "elapsed_seconds": round(elapsed_seconds, 3),
                    "detail": detail,
                },
            )

    return _progress


def _format_report_pipeline_progress_detail(stage_name: str, ctx: StageContext) -> str:
    from src.commands import report as report_module

    return format_report_pipeline_progress_detail(
        stage_name,
        ctx,
        safe_length=report_module._safe_length,
    )


def _safe_length(value: object) -> int | None:
    if value is None:
        return None
    try:
        return len(value)  # type: ignore[arg-type]
    except TypeError:
        return None
