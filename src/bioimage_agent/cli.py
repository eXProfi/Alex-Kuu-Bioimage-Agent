"""``bia`` command line (connection packet §6).

Every command except ``serve``, ``mcp``, ``export-schemas`` and the read-only ``quick`` preview embeds its own
``App`` for the duration of the call (commands that run jobs start the compute
worker); a running server picks the new runs up by watching the run store.

Output: human-readable text by default; ``--json`` prints the domain model
(ASCII-escaped JSON on stdout). Failures print the ``ErrorPayload`` (JSON on
stdout with ``--json``, text on stderr otherwise) and exit with ``EXIT_CODE``:
0 ok, 2 usage, 3 input, 4 engine/internal, 5 busy or cancelled. ``reproduce``
exits 1 when the new labels differ from the original. Logs are JSON lines on
stderr.
"""

from __future__ import annotations

import csv
import dataclasses
import json
import logging
import secrets
import signal
import sys
import threading
import time
import webbrowser
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any
from urllib.parse import quote

import typer
from pydantic import BaseModel, SecretStr, ValidationError
from typer.exceptions import TyperException

from bioimage_agent import __version__
from bioimage_agent.domain.errors import (
    EXIT_CODE,
    BiaError,
    ErrorCode,
    ErrorPayload,
    invalid_value_message,
    label_file_too_large,
)
from bioimage_agent.domain.types import (
    MAX_LAYOUT_CSV_BYTES,
    AnalyzeExperimentRequest,
    BatchInfo,
    BatchRequest,
    BatchSummary,
    ClassFractions,
    ClassifierApplyRequest,
    ClassifierTrainRequest,
    ClassifierVersion,
    CompareReport,
    ConfirmQuickDetection,
    CreateExperimentRequest,
    CustomQuickSettings,
    DiameterEstimate,
    DiameterRequest,
    EvalReport,
    EvalSummary,
    EvaluateRequest,
    Experiment,
    ExperimentEdit,
    ExperimentSummary,
    GroundTruthInfo,
    ImageMetadata,
    ImagePage,
    JobInfo,
    MeasurementsPage,
    ModelExportInfo,
    ModelPullReport,
    ModelsPage,
    ModelStatusRequest,
    ModelVersion,
    Overview,
    PinnedModelInfo,
    PlateFixtureInfo,
    PlateImportPreview,
    PruneReport,
    PruneRequest,
    QuickAnalysisPlan,
    QuickAnalysisResult,
    RegistryState,
    ReproduceReport,
    RunManifest,
    RunPage,
    SegmentRequest,
    StatsResult,
    TrainingJob,
    TrainingPlan,
    TrainingRequest,
    WatchFolderRequest,
    WellImage,
    WellTable,
)
from bioimage_agent.logging_setup import configure_logging
from bioimage_agent.settings import Settings

if TYPE_CHECKING:
    from bioimage_agent.app import App

__all__ = ["EXIT_NOT_IDENTICAL", "cli", "launch_url", "main", "parse_z", "run_server"]

EXIT_NOT_IDENTICAL = 1
TERMINAL_STATES = frozenset({"succeeded", "failed", "cancelled"})
PROGRESS_WAIT_S = 2.0  # wait slice while printing stage progress
QUIET_WAIT_S = 30.0
READY_TIMEOUT_S = 120.0
SHOW_DEFAULT_COLUMNS = (
    "label",
    "area_px",
    "area_um2",
    "centroid_x_px",
    "centroid_y_px",
    "equivalent_diameter_um",
    "circularity",
    "mean_intensity",
    "touches_border",
)
SUMMARY_PREFERENCE = ("area_um2", "area_px", "equivalent_diameter_um", "equivalent_diameter_px", "mean_intensity")

logger = logging.getLogger("bioimage_agent.cli")

cli = typer.Typer(
    name="bia",
    help="Bioimage Agent Studio: segment and measure open microscopy images.",
    no_args_is_help=True,
    add_completion=False,
    pretty_exceptions_enable=False,
    context_settings={"help_option_names": ["-h", "--help"]},
)

JsonFlag = Annotated[bool, typer.Option("--json", help="Print the result as JSON (the domain model).")]


class Transport(StrEnum):
    stdio = "stdio"
    http = "http"


class EngineChoice(StrEnum):
    cellpose = "cellpose"
    bioimageio = "bioimageio"
    baseline = "baseline"


# ====================================================================== plumbing


def _build_app(settings: Settings, *, start_worker: bool, watch_store: bool = False) -> App:
    """Composition root for CLI processes (patched in tests)."""
    from bioimage_agent.app import build_app

    return build_app(settings, start_worker=start_worker, watch_store=watch_store)


def _load_settings(**overrides: Any) -> Settings:
    try:
        settings = Settings()
    except ValidationError as exc:
        first = exc.errors()[0]
        name = ".".join(str(p) for p in first.get("loc", ())) or "settings"
        raise BiaError(
            ErrorCode.INVALID_ARGUMENT,
            f"Invalid configuration BIA_{name.upper()}: {first.get('msg', 'invalid value')}",
            field=f"BIA_{name.upper()}",
            recovery="Fix or unset the environment variable.",
        ) from exc
    updates = {key: value for key, value in overrides.items() if value is not None}
    return settings.model_copy(update=updates) if updates else settings


def _configure_command_logging(settings: Settings) -> None:
    # One-shot commands stay quiet unless BIA_LOG_LEVEL is set explicitly.
    explicit = "log_level" in settings.model_fields_set
    configure_logging(settings.log_level if explicit else "WARNING")


def _jsonable(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json", by_alias=True)
    if isinstance(value, list | tuple):
        return [_jsonable(item) for item in value]
    return value


def _print_json(value: Any) -> None:
    typer.echo(json.dumps(_jsonable(value), indent=2, ensure_ascii=True))


def _err(text: str) -> None:
    typer.echo(text, err=True)


def _fail(payload: ErrorPayload, as_json: bool) -> None:
    if as_json:
        _print_json(payload)
    else:
        _err(f"error {payload.code.value}: {payload.message}")
        if payload.field:
            _err(f"  field: {payload.field}")
        if payload.recovery:
            _err(f"  recovery: {payload.recovery}")
        if payload.retry_after_s is not None:
            _err(f"  retry after: {payload.retry_after_s:g} s")
    raise typer.Exit(EXIT_CODE[payload.code])


@contextmanager
def _cli_errors(as_json: bool) -> Iterator[None]:
    """Map failures to an ``ErrorPayload`` print and the matching exit code."""
    try:
        yield
    except (typer.Exit, typer.Abort, TyperException):
        # Exit codes and usage errors are already decided (Typer vendors its own Click).
        raise
    except BiaError as exc:
        _fail(exc.payload(), as_json)
    except ValidationError as exc:
        first = exc.errors()[0]
        name = ".".join(str(p) for p in first.get("loc", ())) or None
        message = invalid_value_message(str(first.get("type", "")), name, str(first.get("msg")))
        _fail(BiaError(ErrorCode.INVALID_ARGUMENT, message, field=name).payload(), as_json)
    except Exception as exc:
        logger.exception("command failed")
        payload = BiaError(ErrorCode.INTERNAL, f"Unexpected error: {type(exc).__name__}: {exc}").payload()
        _fail(payload, as_json)


@contextmanager
def _embedded_app(as_json: bool, *, start_worker: bool = False) -> Iterator[App]:
    with _cli_errors(as_json):
        settings = _load_settings()
        _configure_command_logging(settings)
        bia = _build_app(settings, start_worker=start_worker)
        try:
            yield bia
        finally:
            bia.close()


def _table(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    cells = [[_cell(value) for value in row] for row in rows]
    widths = [max([len(h), *(len(r[i]) for r in cells)]) for i, h in enumerate(headers)]
    lines = ["  ".join(h.ljust(w) for h, w in zip(headers, widths, strict=True)).rstrip()]
    lines += ["  ".join(c.ljust(w) for c, w in zip(row, widths, strict=True)).rstrip() for row in cells]
    return "\n".join(lines)


def _cell(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:.4g}"
    if hasattr(value, "strftime"):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return str(value)


def _output(value: Any, as_json: bool, human: Callable[[Any], None]) -> None:
    if as_json:
        _print_json(value)
    else:
        human(value)


def parse_z(value: str) -> int | str | None:
    """``--z`` value: an index, ``max`` (projection) or ``mid`` (middle plane → ``None``)."""
    text = value.strip().lower()
    if text == "mid":
        return None
    if text == "max":
        return "max"
    if text.isdigit():
        return int(text)
    raise typer.BadParameter("expected an integer ≥ 0, 'mid' or 'max'", param_hint="--z")


def _job_exit_code(job: JobInfo) -> int:
    if job.state == "succeeded":
        return 0
    if job.state == "cancelled":
        return EXIT_CODE[ErrorCode.CANCELLED]
    if job.error is not None:
        return EXIT_CODE.get(job.error.code, EXIT_CODE[ErrorCode.INTERNAL])
    return EXIT_CODE[ErrorCode.INTERNAL]


def _wait_for(bia: App, job: JobInfo, *, progress: bool) -> JobInfo:
    """Block until ``job`` is terminal; Ctrl+C requests cancellation and exits with the CANCELLED code."""
    shown: tuple[str, str | None] | None = None
    try:
        while job.state not in TERMINAL_STATES:
            if progress and (job.state, job.stage) != shown:
                shown = (job.state, job.stage)
                position = f" (queue position {job.queue_position})" if job.queue_position else ""
                _err(f"{job.job_id}: {job.state}{' / ' + job.stage if job.stage else ''}{position}")
            job = bia.job(job.job_id, "wait", PROGRESS_WAIT_S if progress else QUIET_WAIT_S)
    except KeyboardInterrupt:
        bia.job(job.job_id, "cancel")
        _err(f"{job.job_id}: cancellation requested; it takes effect at the next stage boundary")
        raise typer.Exit(EXIT_CODE[ErrorCode.CANCELLED]) from None
    return job


def _report_job_failure(job: JobInfo) -> None:
    if job.state == "cancelled":
        _err(f"{job.job_id}: cancelled")
    elif job.error is not None:
        _err(f"{job.job_id}: failed with {job.error.code.value}: {job.error.message}")
        if job.error.recovery:
            _err(f"  recovery: {job.error.recovery}")


# ====================================================================== human formatting


def _print_overview(ov: Overview) -> None:
    typer.echo(f"{ov.product} {ov.version}")
    typer.echo(f"data root: {ov.data_root}")
    typer.echo(f"queue: {ov.queue.running} running, {ov.queue.queued} queued (capacity {ov.queue.capacity})")
    typer.echo("engines:")
    for engine in ov.engines:
        state = "available" if engine.available else f"unavailable ({engine.reason or 'no reason given'})"
        typer.echo(f"  {engine.name} {engine.version} [{', '.join(engine.models)}]: {state}")
    typer.echo("sources: " + "; ".join(ov.sources))
    if ov.recent_runs:
        typer.echo("recent runs:")
        rows = [(r.run_id, r.status, r.image_name, r.engine, r.object_count, r.client) for r in ov.recent_runs]
        typer.echo(_table(("run", "status", "image", "engine", "objects", "client"), rows))
    typer.echo(f"next: {ov.next}")


def _print_images(page: ImagePage) -> None:
    rows = [
        (
            i.ref,
            i.name,
            i.kind,
            i.format,
            i.children,
            "x".join(str(v) for v in i.shape) if i.shape else None,
            i.size_bytes,
            i.modified,
        )
        for i in page.items
    ]
    typer.echo(_table(("ref", "name", "kind", "format", "children", "tczyx", "bytes", "modified"), rows))
    if page.total is not None:
        typer.echo(f"{len(page.items)} of {page.total}")
    if page.next_cursor:
        typer.echo(f"next page: --cursor {page.next_cursor}")


def _print_metadata(md: ImageMetadata) -> None:
    typer.echo(f"{md.name}  ({md.ref})")
    typer.echo(f"source: {md.source}  format: {md.format}  axes on disk: {md.original_axes}  dtype: {md.dtype}")
    typer.echo(f"size: t={md.size_t} c={md.size_c} z={md.size_z} y={md.size_y} x={md.size_x}")
    if md.pixel_size is not None:
        z = f" × {md.pixel_size.z:g}" if md.pixel_size.z is not None else ""
        typer.echo(f"pixel size: {md.pixel_size.x:g} × {md.pixel_size.y:g}{z} µm")
    else:
        typer.echo("pixel size: unknown (µm columns will be empty)")
    rows = [(lv.level, lv.size_x, lv.size_y, lv.size_z, lv.downsample) for lv in md.levels]
    typer.echo(_table(("level", "x", "y", "z", "downsample"), rows))
    rows = [(ch.index, ch.name, ch.color, ch.window) for ch in md.channels]
    typer.echo(_table(("channel", "name", "color", "window"), rows))
    for label, value in (("url", md.url), ("study", md.study), ("organism", md.organism), ("licence", md.licence)):
        if value:
            typer.echo(f"{label}: {value}")


def _print_job(job: JobInfo) -> None:
    stage = f" / {job.stage} {job.progress:.0%}" if job.state == "running" and job.stage else ""
    typer.echo(f"job {job.job_id}: {job.state}{stage}")
    typer.echo(f"run: {job.run_id}  ref: {job.ref}  engine: {job.engine}  client: {job.client or '-'}")
    if job.object_count is not None:
        typer.echo(f"objects: {job.object_count}")
    if job.queue_position:
        typer.echo(f"queue position: {job.queue_position}")


def _print_summary(page: MeasurementsPage) -> None:
    units = "µm and px" if page.units_available else "px only (no pixel size)"
    typer.echo(f"measurements: {page.total} objects, units {units}")
    by_column = {s.column: s for s in page.summary}
    shown = [c for c in SUMMARY_PREFERENCE if c in by_column][:3] or list(by_column)[:3]
    for column in shown:
        s = by_column[column]
        typer.echo(
            f"  {column}: median {_cell(s.median)}  mean {_cell(s.mean)}  min {_cell(s.min)}  max {_cell(s.max)}"
        )


def _print_jobs(jobs: list[JobInfo]) -> None:
    if not jobs:
        typer.echo("no jobs")
        return
    rows = [(j.job_id, j.state, j.stage, f"{j.progress:.0%}", j.ref, j.engine, j.run_id, j.client) for j in jobs]
    typer.echo(_table(("job", "state", "stage", "progress", "ref", "engine", "run", "client"), rows))


def _print_runs(page: RunPage) -> None:
    rows = [
        (r.run_id, r.status, r.image_name, r.z_resolved, r.engine, r.object_count, f"{r.duration_s:.1f}", r.client)
        for r in page.items
    ]
    typer.echo(_table(("run", "status", "image", "z", "engine", "objects", "seconds", "client"), rows))
    typer.echo(f"{len(page.items)} of {page.total}")
    if page.next_cursor:
        typer.echo(f"next page: --cursor {page.next_cursor}")


def _print_measurements(page: MeasurementsPage, manifest: RunManifest | None = None) -> None:
    if manifest is not None:
        typer.echo(f"run {manifest.run_id}: {manifest.status}, {manifest.input.name} ({manifest.input.ref})")
        engine = manifest.engine.model_id if manifest.engine else manifest.params.model
        typer.echo(f"engine: {manifest.params.engine} / {engine}  objects: {manifest.object_count}")
        if manifest.error is not None:
            typer.echo(f"error: {manifest.error.code.value}: {manifest.error.message}")
    matched = f", {page.matched} match '{page.filter}'" if page.filter else ""
    typer.echo(f"{page.total} objects{matched}")
    if page.rows and page.classes is not None:
        # Class column of the newest classifier applied to the run (bia classify apply).
        names = page.classes.class_names
        cells = [names[v] if v is not None else None for v in page.classes.values]
        typer.echo(f"classes: {page.classes.name} ({page.classes.classifier_id})")
        typer.echo(_table([*page.columns, "class"], [[*row, c] for row, c in zip(page.rows, cells, strict=True)]))
    elif page.rows:
        typer.echo(_table(page.columns, page.rows))
    if page.next_cursor:
        typer.echo(f"next page: --cursor {page.next_cursor}")


def _print_report(report: ReproduceReport) -> None:
    verdict = "identical" if report.identical else "DIFFERENT"
    typer.echo(f"reproduce {report.original_run} -> {report.new_run}: labels {verdict}")
    typer.echo(f"  original sha256: {report.original_labels_sha256}")
    typer.echo(f"  new sha256:      {report.new_labels_sha256}")


# ====================================================================== commands


@cli.command()
def serve(
    host: Annotated[str | None, typer.Option(help="Bind address (default BIA_HOST, 127.0.0.1).")] = None,
    port: Annotated[int | None, typer.Option(min=1, max=65535, help="Port (default BIA_PORT, 8765).")] = None,
    open_browser: Annotated[
        bool, typer.Option("--open-browser/--no-browser", help="Open the Studio once the server is ready.")
    ] = True,
) -> None:
    """Serve the Studio, REST API and MCP endpoint (/mcp) in one process."""
    with _cli_errors(False):
        settings = _load_settings(host=host, port=port)
        configure_logging(settings.log_level)
        if settings.token is None and settings.requires_token:
            settings = settings.model_copy(update={"token": SecretStr(secrets.token_urlsafe(32))})
        code = run_server(settings, open_browser=open_browser)
    raise typer.Exit(code)


@cli.command("mcp")
def mcp_command(
    transport: Annotated[Transport, typer.Option(help="MCP transport; HTTP is served by `bia serve` at /mcp.")] = (
        Transport.stdio
    ),
    server_url: Annotated[
        str | None, typer.Option(help="Running server to bridge to (default http://127.0.0.1:<BIA_PORT>).")
    ] = None,
) -> None:
    """Product MCP over stdio: bridges to a running server, otherwise embeds an App."""
    if transport is Transport.http:
        raise typer.BadParameter(
            "MCP over HTTP is served by `bia serve` at /mcp; this command supports stdio only.",
            param_hint="--transport",
        )
    with _cli_errors(False):
        settings = _load_settings()
        configure_logging(settings.log_level)
        from bioimage_agent.mcp_server import run_stdio

        code = run_stdio(settings, server_url)
    raise typer.Exit(code)


@cli.command()
def overview(json_out: JsonFlag = False) -> None:
    """Scope, engines, queue and recent runs."""
    with _embedded_app(json_out) as bia:
        _output(bia.overview(), json_out, _print_overview)


@cli.command()
def find(
    query: Annotated[
        str | None,
        typer.Argument(
            help="Text to match in image names, or an IDR browse query: idr-study:<text>, idr-project:<id>, "
            "idr-dataset:<id>."
        ),
    ] = None,
    folder: Annotated[str | None, typer.Option(help="Folder under the data root.")] = None,
    limit: Annotated[int, typer.Option(min=1, max=200)] = 25,
    cursor: Annotated[str | None, typer.Option(help="Cursor from the previous page.")] = None,
    json_out: JsonFlag = False,
) -> None:
    """List images under the data root, or browse IDR studies, datasets and their images."""
    with _embedded_app(json_out) as bia:
        _output(bia.find_images(query=query, folder=folder, limit=limit, cursor=cursor), json_out, _print_images)


@cli.command()
def inspect(
    ref: Annotated[str, typer.Argument(help="idr:<id>, zarr:https://<host>/<path> or file:<path>.")],
    json_out: JsonFlag = False,
) -> None:
    """Axes, sizes, pyramid levels, channels and pixel size of an image."""
    with _embedded_app(json_out) as bia:
        _output(bia.inspect_image(ref), json_out, _print_metadata)


def _print_quick(plan: QuickAnalysisPlan) -> None:
    report = plan.detection
    typer.echo(f"DetectionReport ({report.schema_}) for {report.folder}")
    typer.echo(f"{len(report.fields)} readable fields, {len(report.skipped)} skipped")
    typer.echo("Formats: " + ", ".join(f"{name} ({count})" for name, count in report.formats.items()))
    if report.plate_format:
        typer.echo(f"Plate: {report.plate_format} wells mapped")
    else:
        typer.echo("Plate: size undetermined")
    channel_layouts = Counter(
        tuple((c.index, c.name, c.role, c.confidence, c.reason) for c in field.channels) for field in report.fields
    )
    for channels, count in channel_layouts.items():
        typer.echo(f"Channel mapping ({count} fields):")
        for index, name, role, confidence, reason in channels:
            typer.echo(f"  {index}  {name} → {role} ({confidence}) — {reason}")
    typer.echo(
        _table(
            ("image", "well", "field", "well source", "Z", "pixel size"),
            [
                (
                    f.name,
                    f.well,
                    f.field,
                    f.well_source,
                    f.size_z,
                    f"{f.pixel_size.x:g} × {f.pixel_size.y:g} µm/px" if f.pixel_size else "unknown",
                )
                for f in report.fields
            ],
        )
    )
    for item in report.skipped:
        typer.echo(f"Skipped {item.path}: {item.reason}")
    for warning in report.warnings:
        typer.echo(f"Warning: {warning.message}")

    plane, params = plan.batch.plane, plan.batch.params
    z = "middle plane" if plane.z is None else f"Z={plane.z}"
    if plan.batch.best_focus:
        z = "best focus per field"
    typer.echo(f"Job plan ({plan.preset} v{plan.preset_version}, dry-run)")
    typer.echo(
        f"  Segment {len(report.fields)} fields with {params.engine}/{params.model} on {params.device}, "
        f"channel {plane.c}, T={plane.t}, {z}, level {plane.level}."
    )
    if plan.analysis.marker_channel is not None:
        typer.echo(f"  Measure marker channel {plan.analysis.marker_channel}.")
    if plan.analysis.second_marker_channel is not None:
        typer.echo(f"  Compare with second marker channel {plan.analysis.second_marker_channel}.")
    typer.echo(f"  Aggregate {plan.metric} per well.")
    estimate = plan.estimate
    if estimate is not None and estimate.seconds is not None:
        typer.echo(
            f"  Estimated time: about {_minutes(estimate.seconds)} "
            f"(median {estimate.per_field_seconds:g} s per field from your last {estimate.runs} runs "
            f"on {'GPU' if estimate.device == 'cuda' else 'CPU'})."
        )
    else:
        typer.echo("  Estimated time: no estimate yet (no comparable finished runs in this store).")
    if plan.metric == "positive_pct":
        typer.echo(
            "  Confirm the reference wells to use their 95th-percentile marker intensity as the positivity threshold."
        )


def _minutes(seconds: float) -> str:
    """Whole minutes, at least one: the precision of an estimate from earlier runs."""
    return f"{max(1, round(seconds / 60))} min"


def _print_quick_result(result: QuickAnalysisResult) -> None:
    _print_experiment(result.experiment)
    _print_batch(result.batch)
    preset = result.experiment.analysis.preset
    metric = preset.metric if preset else "positive_pct"
    typer.echo(
        _table(
            ("well", "condition", "fields analyzed", metric),
            [(row.well, row.condition, row.analysed_images, getattr(row, metric)) for row in result.wells.rows],
        )
    )


@cli.command()
def quick(
    folder: Annotated[str, typer.Argument(help="Microscopy folder inside BIA_DATA_ROOT.")],
    preset: Annotated[str, typer.Option(help="Named analysis recipe.")] = "marker-positive",
    metric: Annotated[MetricChoice | None, typer.Option(help="Metric for the custom preset.")] = None,
    diameter: Annotated[float | None, typer.Option(help="Custom nuclear diameter in pixels.")] = None,
    ring: Annotated[int | None, typer.Option(help="Custom ring width in pixels.")] = None,
    threshold: Annotated[float | None, typer.Option(help="Custom positive threshold.")] = None,
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="Print metadata and the plan without writing state.")
    ] = False,
    plate_format: Annotated[int | None, typer.Option(help="Plate size when detection cannot determine it.")] = None,
    layout: Annotated[Path | None, typer.Option(help="Well-to-condition layout CSV.")] = None,
    out: Annotated[Path | None, typer.Option(help="Export the analysis report and tables to this directory.")] = None,
    json_out: JsonFlag = False,
) -> None:
    """Analyze a local microscopy folder or preview the plan."""
    from bioimage_agent.app import check_layout_csv, detection_digest, plan_quick_analysis

    with _cli_errors(json_out):
        settings = _load_settings()
        _configure_command_logging(settings)
        custom = None
        if preset == "custom" or any(value is not None for value in (metric, diameter, ring, threshold)):
            custom = CustomQuickSettings.model_validate(
                {
                    "metric": metric.value if metric else "count",
                    "diameter_px": diameter,
                    "ring_px": ring if ring is not None else 5,
                    "positive_threshold": threshold,
                }
            )
        plan = plan_quick_analysis(settings, folder, preset, custom)
        if dry_run:
            _output(plan, json_out, _print_quick)
            return
        confirm = ConfirmQuickDetection.model_validate(
            {
                "folder": plan.detection.folder,
                "name": Path(plan.detection.folder).name[:120] or "Experiment",
                "preview_digest": detection_digest(plan.detection),
                "nuclear_channel": plan.analysis.nuclear_channel,
                "marker_channel": plan.analysis.marker_channel,
                "second_marker_channel": plan.analysis.second_marker_channel,
                "plate_format": plate_format if plate_format is not None else plan.detection.plate_format,
                "preset": plan.preset,
                "custom": custom,
            }
        )
        csv_text = None
        if layout is not None:
            if confirm.plate_format is None:
                raise BiaError(
                    ErrorCode.INVALID_ARGUMENT, "Specify --plate-format to import a layout.", field="plate_format"
                )
            try:
                with layout.open("rb") as file:
                    data = file.read(MAX_LAYOUT_CSV_BYTES + 1)
                if len(data) > MAX_LAYOUT_CSV_BYTES:
                    raise BiaError(ErrorCode.INPUT_TOO_LARGE, "The layout CSV is larger than 256 KiB.", field="layout")
                csv_text = data.decode("utf-8-sig")
            except (OSError, UnicodeError) as exc:
                raise BiaError(
                    ErrorCode.INVALID_ARGUMENT, "Cannot read the layout as UTF-8 CSV.", field="layout"
                ) from exc
            check_layout_csv(csv_text, confirm.plate_format)
        with _embedded_app(json_out, start_worker=True) as bia:
            doc = bia.confirm_quick_detection(confirm, client="cli")
            if csv_text is not None:
                doc = _edit(bia, doc.experiment_id, doc.revision, [{"op": "import_layout", "csv": csv_text}])
            request = AnalyzeExperimentRequest(
                expected_revision=doc.revision,
                z=doc.analysis.z,
                best_focus=doc.analysis.best_focus,
                params=doc.analysis.params,
            )
            batch = _follow_batch(
                bia, bia.analyze_experiment(doc.experiment_id, request, client="cli"), progress=not json_out
            )
            result = QuickAnalysisResult(
                experiment=bia.get_experiment(doc.experiment_id),
                batch=batch,
                wells=bia.experiment_wells(doc.experiment_id),
            )
            if out is not None and batch.counts.succeeded:
                report_metric = plan.metric
                if report_metric == "positive_pct" and result.wells.positive_threshold is None:
                    report_metric = "marker_mean"
                stats = bia.experiment_stats(doc.experiment_id, report_metric, "kruskal_dunn")
                _write_experiment_exports(bia, stats, out, progress=not json_out)
            _output(result, json_out, _print_quick_result)
            raise typer.Exit(_batch_exit_code(batch))


@cli.command()
def watch(
    experiment_id: Annotated[str, typer.Argument(help="Confirmed experiment ID.")],
    folder: Annotated[str, typer.Argument(help="Microscope output folder inside BIA_DATA_ROOT.")],
    settle_seconds: Annotated[float, typer.Option(min=1, max=600, help="Required time without file changes.")] = 30,
) -> None:
    """Watch a local folder until Ctrl+C; finish any analysis already queued."""
    with _embedded_app(False, start_worker=True) as bia:
        status = bia.watch_folder(experiment_id, WatchFolderRequest(folder=folder, settle_seconds=settle_seconds))
        typer.echo(f"Watching {status.folder} for {experiment_id}. Press Ctrl+C to stop.")
        last_batch: str | None = None
        last_status = None
        try:
            while status.active:
                status = bia.watch_folder(experiment_id)
                batch_id = bia.get_experiment(experiment_id).analysis.batch_id
                if batch_id and batch_id != last_batch:
                    typer.echo(f"Batch {batch_id}")
                    last_batch = batch_id
                signature = (status.pending, status.error, [(item.path, item.reason) for item in status.skipped])
                if signature != last_status:
                    typer.echo(f"Waiting for {status.pending} file(s).")
                    if status.error:
                        _err(status.error)
                    for item in status.skipped:
                        _err(f"{item.path}: {item.reason}")
                    last_status = signature
                if status.active:
                    time.sleep(1)
            if status.error:
                raise BiaError(ErrorCode.SOURCE_INVALID, status.error, field="folder")
        except KeyboardInterrupt:
            bia.watch_folder(experiment_id, stop=True)
            batch_id = bia.get_experiment(experiment_id).analysis.batch_id
            if batch_id:
                _follow_batch(bia, bia.batch(batch_id), progress=True)


@cli.command()
def segment(
    ref: Annotated[str, typer.Argument(help="Image reference.")],
    channel: Annotated[int, typer.Option(min=0, help="Channel to segment.")] = 0,
    z: Annotated[str, typer.Option(help="Z index, 'mid' (middle plane) or 'max' (projection).")] = "mid",
    t: Annotated[int, typer.Option(min=0)] = 0,
    level: Annotated[int, typer.Option(min=0, help="Pyramid level to analyse.")] = 0,
    engine: Annotated[EngineChoice | None, typer.Option(help="Segmentation engine (default cellpose).")] = None,
    diameter: Annotated[
        float | None,
        typer.Option(
            help="Expected object diameter in analysis pixels (cellpose and baseline; "
            "ignored by bioimageio, which runs at native scale)."
        ),
    ] = None,
    flow_threshold: Annotated[float | None, typer.Option(help="Cellpose flow threshold (cellpose only).")] = None,
    cellprob_threshold: Annotated[
        float | None, typer.Option(help="Cellpose cell-probability threshold (cellpose only).")
    ] = None,
    min_size: Annotated[int | None, typer.Option(help="Remove objects smaller than this many pixels.")] = None,
    parent_run: Annotated[str | None, typer.Option(help="Record the run as a revision of this run.")] = None,
    idempotency_key: Annotated[str | None, typer.Option(help="Repeat-safe key for this request.")] = None,
    json_out: JsonFlag = False,
) -> None:
    """Segment one plane; waits for the result and prints a measurement summary.

    The command embeds its own App, whose worker stops when the command exits, so it
    always waits; submit without waiting through a running server (Studio, REST or MCP).
    """
    plane_z = parse_z(z)
    with _embedded_app(json_out, start_worker=True) as bia:
        params: dict[str, Any] = {
            "engine": engine.value if engine is not None else None,
            "diameter_px": diameter,
            "flow_threshold": flow_threshold,
            "cellprob_threshold": cellprob_threshold,
            "min_size_px": min_size,
        }
        # One nested validation so errors name the same field paths as REST and MCP (params.diameter_px).
        request = SegmentRequest.model_validate(
            {
                "ref": ref,
                "plane": {"t": t, "c": channel, "z": plane_z, "level": level},
                "params": {k: v for k, v in params.items() if v is not None},
                "parent_run": parent_run,
                "idempotency_key": idempotency_key,
            }
        )
        job = _wait_for(bia, bia.start_segmentation(request, client="cli"), progress=not json_out)
        _output(job, json_out, _print_job)
        if job.state == "succeeded" and not json_out:
            try:
                _print_summary(bia.measurements(job.run_id, limit=1))
            except BiaError as exc:
                _err(f"measurement summary unavailable: {exc.code.value}: {exc.message}")
        elif not json_out:
            _report_job_failure(job)
    raise typer.Exit(_job_exit_code(job))


def _print_diameter(estimate: DiameterEstimate) -> None:
    um = f" ({estimate.diameter_um:g} µm)" if estimate.diameter_um is not None else ""
    typer.echo(f"diameter: {estimate.diameter_px:g} px{um} by {estimate.method}")
    y0, x0, y1, x1 = estimate.region
    size = f"{estimate.shape[1]} × {estimate.shape[0]} px"
    typer.echo(f"plane: z {estimate.z_resolved}, {size}; window y {y0}:{y1}, x {x0}:{x1}")
    typer.echo(f"suggested --diameter {estimate.suggested_px:g}  ({estimate.seconds:g} s)")


@cli.command("estimate-diameter")
def estimate_diameter(
    ref: Annotated[str, typer.Argument(help="Image reference.")],
    channel: Annotated[int, typer.Option(min=0, help="Channel (nuclear stain).")] = 0,
    z: Annotated[str, typer.Option(help="Z index, 'mid' (middle plane) or 'max' (projection).")] = "mid",
    t: Annotated[int, typer.Option(min=0)] = 0,
    level: Annotated[int, typer.Option(min=0, help="Pyramid level to analyse.")] = 0,
    json_out: JsonFlag = False,
) -> None:
    """Estimate the object diameter of one plane (Cellpose size model; Otsu components without Cellpose)."""
    with _embedded_app(json_out) as bia:
        request = DiameterRequest.model_validate(
            {"ref": ref, "plane": {"t": t, "c": channel, "z": parse_z(z), "level": level}}
        )
        _output(bia.estimate_diameter(request), json_out, _print_diameter)


runs_cli = typer.Typer(
    help="Stored runs, newest first (bia runs); prune old runs (bia runs prune).",
    invoke_without_command=True,
)
cli.add_typer(runs_cli, name="runs")


@runs_cli.callback()
def runs(
    ctx: typer.Context,
    limit: Annotated[int, typer.Option(min=1, max=500)] = 50,
    cursor: Annotated[str | None, typer.Option(help="Cursor from the previous page.")] = None,
    ref: Annotated[str | None, typer.Option(help="Only runs of this image reference.")] = None,
    json_out: JsonFlag = False,
) -> None:
    """Stored runs, newest first."""
    if ctx.invoked_subcommand is not None:
        return
    with _embedded_app(json_out) as bia:
        _output(bia.list_runs(limit=limit, cursor=cursor, ref=ref), json_out, _print_runs)


def _mib(value: int) -> str:
    return f"{value / (1024 * 1024):.1f} MiB"


def _print_prune(report: PruneReport) -> None:
    verb = "would delete" if report.dry_run else "deleted"
    count = report.would_delete_count if report.dry_run else len(report.deleted)
    typer.echo(
        f"{report.candidates} run(s) in {report.runs_dir} created before {report.cutoff:%Y-%m-%d %H:%M}Z; "
        f"{verb} {count} ({_mib(report.bytes_freed)}), kept {len(report.kept_parents)} as parents, "
        f"{len(report.kept_active)} for active jobs"
    )
    deleted = set(report.deleted)
    listed = [c for c in report.would_delete if report.dry_run or c.run_id in deleted]
    rows = [(c.run_id, f"{c.created_at:%Y-%m-%d}", c.status, _mib(c.bytes)) for c in listed]
    if rows:
        typer.echo(_table(("run", "created", "status", "size"), rows))
    for kept in report.kept_parents:
        typer.echo(f"kept {kept.run_id}: parent of {', '.join(kept.children)} (--force deletes it)")
    for kept in report.kept_active:
        typer.echo(f"kept {kept.run_id}: parent of a queued or running job")
    for error in report.errors:
        _err(f"not deleted: {error}")
    if report.dry_run and count:
        typer.echo("dry run: nothing was deleted; repeat with --apply to delete")


@runs_cli.command("prune")
def runs_prune(
    older_than: Annotated[
        float, typer.Option("--older-than", min=0, help="Prune runs created more than this many days ago.")
    ],
    apply: Annotated[bool, typer.Option("--apply", help="Delete (the default is a dry run that only lists).")] = False,
    force: Annotated[
        bool, typer.Option("--force", help="Also delete runs that newer runs name as parent_run.")
    ] = False,
    json_out: JsonFlag = False,
) -> None:
    """Delete old runs from BIA_RUNS_DIR; a dry run unless --apply.

    Only run directories inside the run store are deleted. A run that a newer run
    names as its parent is kept unless --force. Exit 0 also when nothing matches.
    """
    with _embedded_app(json_out) as bia:
        request = PruneRequest(older_than_days=older_than, dry_run=not apply, force=force)
        report = bia.prune_runs(request)
        _output(report, json_out, _print_prune)
        if report.errors:
            raise typer.Exit(EXIT_CODE[ErrorCode.INTERNAL])


@cli.command()
def show(
    run_id: Annotated[str, typer.Argument(help="Run ID.")],
    filter_expr: Annotated[
        str | None, typer.Option("--filter", help="e.g. 'area_um2 > 30 and solidity >= 0.9'.")
    ] = None,
    sort: Annotated[str | None, typer.Option(help="Column to sort by.")] = None,
    desc: Annotated[bool, typer.Option("--desc", help="Sort descending.")] = False,
    columns: Annotated[str | None, typer.Option(help="Comma-separated columns (default: a compact set).")] = None,
    limit: Annotated[int, typer.Option(min=1, max=5000)] = 50,
    cursor: Annotated[str | None, typer.Option(help="Cursor from the previous page.")] = None,
    json_out: JsonFlag = False,
) -> None:
    """Measurements of a run (filter, sort, page)."""
    with _embedded_app(json_out) as bia:
        selected = [c.strip() for c in columns.split(",") if c.strip()] if columns else None
        manifest = None
        if not json_out:
            manifest = bia.get_run(run_id)
            if selected is None:
                has_units = manifest.input.pixel_size is not None
                selected = [c for c in SHOW_DEFAULT_COLUMNS if has_units or not c.endswith(("_um", "_um2"))]
        page = bia.measurements(
            run_id, filter=filter_expr, sort=sort, descending=desc, columns=selected, limit=limit, cursor=cursor
        )
        _output(page, json_out, lambda p: _print_measurements(p, manifest))


@cli.command()
def reproduce(
    run_id: Annotated[str, typer.Argument(help="Run to recompute.")],
    json_out: JsonFlag = False,
) -> None:
    """Recompute a run with its recorded inputs; exit 0 only when the labels are identical."""
    with _embedded_app(json_out, start_worker=True) as bia:
        job = _wait_for(bia, bia.reproduce(run_id, client="cli"), progress=not json_out)
        if job.state != "succeeded":
            if job.error is not None:
                _fail(job.error, json_out)
            _report_job_failure(job)
            raise typer.Exit(_job_exit_code(job))
        report = bia.reproduce_report(run_id, job.run_id)
        _output(report, json_out, _print_report)
    raise typer.Exit(0 if report.identical else EXIT_NOT_IDENTICAL)


@cli.command()
def jobs(json_out: JsonFlag = False) -> None:
    """Known jobs and their states."""
    with _embedded_app(json_out) as bia:
        _output(bia.list_jobs(), json_out, _print_jobs)


BATCH_TERMINAL = frozenset({"succeeded", "partial", "failed", "cancelled"})


def _read_ref_list(path: Path) -> list[str]:
    """One image reference per line; blank lines and lines starting with # are skipped."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise BiaError(ErrorCode.INVALID_ARGUMENT, f"Cannot read {path}: {exc}", field="from_file") from exc
    return [line.strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]


def _batch_exit_code(info: BatchInfo) -> int:
    if info.state == "succeeded":
        return 0
    if info.state == "cancelled":
        return EXIT_CODE[ErrorCode.CANCELLED]
    errors = [item.error for item in info.items if item.error is not None]
    return EXIT_CODE.get(errors[0].code, EXIT_CODE[ErrorCode.INTERNAL]) if errors else EXIT_CODE[ErrorCode.INTERNAL]


def _print_batch(info: BatchInfo) -> None:
    c = info.counts
    typer.echo(f"batch {info.batch_id}: {info.state}  key: {info.idempotency_key}  resumes: {info.resumes}")
    if info.message:
        typer.echo(f"note: {info.message}")
    rows = [
        (
            item.index + 1,
            item.name,
            item.state,
            item.attempts,
            item.object_count,
            f"{item.area.median:.4g} {item.area.unit}" if item.area else None,
            f"{item.duration_s:.1f}" if item.duration_s is not None else None,
            item.run_id,
            item.error.code.value if item.error else None,
        )
        for item in info.items
    ]
    typer.echo(_table(("#", "image", "status", "tries", "objects", "median area", "s", "run", "error"), rows))
    typer.echo(
        f"{c.total} images: {c.succeeded} done, {c.failed} failed, {c.cancelled} cancelled, "
        f"{c.running} running, {c.queued} queued"
    )


def _print_batches(items: list[BatchSummary]) -> None:
    if not items:
        typer.echo("no batches")
        return
    rows = [
        (
            b.batch_id,
            b.state,
            b.counts.succeeded,
            b.counts.failed,
            b.counts.cancelled,
            b.counts.total,
            b.idempotency_key,
        )
        for b in items
    ]
    typer.echo(_table(("batch", "state", "done", "failed", "cancelled", "total", "key"), rows))


def _follow_batch(bia: App, info: BatchInfo, *, progress: bool) -> BatchInfo:
    """Wait until the batch stops, printing each item as it changes; Ctrl+C cancels at the next item boundary."""
    shown: dict[int, tuple[str, int]] = {}
    total = len(info.items)
    cancelling = False
    while True:
        if progress:
            for item in info.items:
                key = (item.state, item.attempts)
                if shown.get(item.index) == key or item.state == "queued":
                    continue
                shown[item.index] = key
                detail = ""
                if item.state == "succeeded":
                    detail = f" {item.object_count} objects"
                    if item.duration_s is not None:
                        detail += f" in {item.duration_s:.1f} s"
                elif item.error is not None:
                    detail = f" {item.error.code.value}: {item.error.message}"
                _err(f"[{item.index + 1}/{total}] {item.name}: {item.state}{detail}")
        if info.state in BATCH_TERMINAL:
            return info
        try:
            info = bia.batch(info.batch_id, "wait", PROGRESS_WAIT_S)
        except KeyboardInterrupt:
            if cancelling:
                raise typer.Exit(EXIT_CODE[ErrorCode.CANCELLED]) from None
            cancelling = True
            info = bia.batch(info.batch_id, "cancel")
            _err(f"{info.batch_id}: cancelling at the next item boundary (Ctrl+C again to stop at once)")


@cli.command()
def batch(
    refs: Annotated[list[str] | None, typer.Argument(help="Image references (idr:<id>, zarr:..., file:...).")] = None,
    dataset: Annotated[
        str | None, typer.Option(help="IDR dataset: idr-dataset:<id> or the numeric dataset ID.")
    ] = None,
    query: Annotated[str | None, typer.Option(help="find_images query selecting the images.")] = None,
    folder: Annotated[str | None, typer.Option(help="Folder under the data root (its images and sub-folders).")] = None,
    from_file: Annotated[Path | None, typer.Option(help="Text file with one image reference per line.")] = None,
    channel: Annotated[int, typer.Option(min=0, help="Channel to segment.")] = 0,
    z: Annotated[str, typer.Option(help="Z index, 'mid' (middle plane) or 'max' (projection).")] = "mid",
    level: Annotated[int, typer.Option(min=0, help="Pyramid level to analyse.")] = 0,
    engine: Annotated[EngineChoice | None, typer.Option(help="Segmentation engine (default cellpose).")] = None,
    diameter: Annotated[float | None, typer.Option(help="Expected object diameter in analysis pixels.")] = None,
    flow_threshold: Annotated[float | None, typer.Option(help="Cellpose flow threshold.")] = None,
    cellprob_threshold: Annotated[float | None, typer.Option(help="Cellpose cell-probability threshold.")] = None,
    min_size: Annotated[int | None, typer.Option(help="Remove objects smaller than this many pixels.")] = None,
    idempotency_key: Annotated[
        str | None, typer.Option(help="Repeat with the same key and selection to resume only the missing items.")
    ] = None,
    summary_csv: Annotated[Path | None, typer.Option(help="Write the batch summary CSV here.")] = None,
    summary_json: Annotated[Path | None, typer.Option(help="Write the bia.batch/1 summary JSON here.")] = None,
    cancel: Annotated[
        str | None, typer.Option(help="Cancel this batch at its next item boundary (also in another process).")
    ] = None,
    status: Annotated[str | None, typer.Option(help="Print this batch's status.")] = None,
    list_batches: Annotated[bool, typer.Option("--list", help="List known batches.")] = False,
    json_out: JsonFlag = False,
) -> None:
    """Segment many images as one batch: per-item status, partial failures, cancel and resume.

    The images come from REFS, --dataset, --query, --folder or --from-file. Items
    run one at a time; an unreadable image fails only its own item. Ctrl+C (or
    ``bia batch --cancel ID`` from another terminal) stops at the next item
    boundary; repeating the command with the same --idempotency-key resumes:
    only failed or cancelled items run again. Exit code: 0 when every item
    succeeded, 5 when cancelled, otherwise the code of the first item error.
    """
    if list_batches or cancel or status:
        with _embedded_app(json_out) as bia:
            if list_batches:
                _output(bia.list_batches(), json_out, _print_batches)
                return
            info = bia.batch(cancel, "cancel") if cancel else bia.batch(str(status), "status")
            _output(info, json_out, _print_batch)
        return
    plane_z = parse_z(z)
    with _embedded_app(json_out, start_worker=True) as bia:
        selection: dict[str, Any] = {}
        listed = list(refs or [])
        if from_file is not None:
            listed += _read_ref_list(from_file)
        if listed:
            selection["refs"] = listed
        if dataset is not None:
            text = dataset.strip()
            selection["query"] = f"idr-dataset:{text}" if text.isdigit() else text
        if query is not None:
            if "query" in selection:
                raise BiaError(ErrorCode.INVALID_ARGUMENT, "Give --dataset or --query, not both.", field="query")
            selection["query"] = query
        if folder is not None:
            selection["folder"] = folder
        params: dict[str, Any] = {
            "engine": engine.value if engine is not None else None,
            "diameter_px": diameter,
            "flow_threshold": flow_threshold,
            "cellprob_threshold": cellprob_threshold,
            "min_size_px": min_size,
        }
        request = BatchRequest.model_validate(
            {
                **selection,
                "plane": {"c": channel, "z": plane_z, "level": level},
                "params": {k: v for k, v in params.items() if v is not None},
                "idempotency_key": idempotency_key,
            }
        )
        info = bia.start_batch(request, client="cli")
        if not json_out:
            pending = sum(1 for item in info.items if item.state == "queued")
            _err(f"{info.batch_id}: {len(info.items)} images, {pending} to run (key {info.idempotency_key})")
        info = _follow_batch(bia, info, progress=not json_out)
        if summary_csv is not None:
            summary_csv.write_text(bia.batch_summary_csv(info.batch_id), encoding="utf-8", newline="")
        if summary_json is not None:
            summary_json.write_text(info.model_dump_json(by_alias=True, indent=2) + "\n", encoding="utf-8")
        _output(info, json_out, _print_batch)
    raise typer.Exit(_batch_exit_code(info))


@cli.command("demo-data")
def demo_data(
    plate: Annotated[
        bool,
        typer.Option(
            "--plate",
            help="Also write the synthetic 6-well example plate and its layout CSV; prints their data-root paths.",
        ),
    ] = False,
    json_out: JsonFlag = False,
) -> None:
    """Write the synthetic demo image (F2) into the data root and print its references."""
    with _embedded_app(json_out) as bia:
        refs = bia.ensure_demo_data()
        if plate:
            example = bia.prepare_quick_example("synthetic-plate")
            refs = [*refs, example.folder, example.layout_csv or ""]
        _output(refs, json_out, lambda items: [typer.echo(ref) for ref in items])


models_cli = typer.Typer(
    help="Pinned published models (list, pull) and the trained-model registry (registry, show, promote, reject, "
    "rollback, export).",
    no_args_is_help=True,
)
cli.add_typer(models_cli, name="models")


def _print_models(items: list[PinnedModelInfo]) -> None:
    rows = [
        (
            m.identity.rdf_id,
            m.identity.version,
            m.engine,
            m.licence,
            m.identity.weights_format,
            m.identity.sha256[:12],
            "yes" if m.cached else "no",
        )
        for m in items
    ]
    typer.echo(_table(("model", "version", "engine", "licence", "weights", "sha256", "cached"), rows))
    for m in items:
        typer.echo(f"{m.identity.rdf_id}: {m.name}; source {m.source}; cache {m.cache_dir}")


def _print_pull(reports: list[ModelPullReport]) -> None:
    for report in reports:
        model, test = report.model, report.self_test
        typer.echo(
            f"{model.identity.rdf_id} {model.identity.version} ({model.identity.weights_format}, {model.licence}): "
            f"{len(model.files)} files verified against their SHA-256 pins in {model.cache_dir}"
        )
        typer.echo(f"  downloaded: {', '.join(report.downloaded) or 'nothing (all cached)'}")
        typer.echo(
            f"  self-test {test.status} on {test.device}: {test.mismatched_elements} of {test.elements} elements of "
            f"{test.output} outside rtol {test.relative_tolerance:g} / atol {test.absolute_tolerance:g} "
            f"(allowed {test.allowed_mismatched_ppm:g} ppm); max |diff| {test.max_abs_diff:.3g}; {test.seconds:.2f} s"
        )


@models_cli.command("list")
def models_list(json_out: JsonFlag = False) -> None:
    """Pinned models with ID, version, licence, weights SHA-256 and cache state."""
    with _embedded_app(json_out) as bia:
        _output(bia.list_models(), json_out, _print_models)


@models_cli.command("pull")
def models_pull(
    model: Annotated[str | None, typer.Argument(help="RDF ID to pull (default: every pinned model).")] = None,
    json_out: JsonFlag = False,
) -> None:
    """Download missing model files, verify every SHA-256 pin and run the model's own test tensors.

    A file or test output that does not match exits 4 with MODEL_INVALID.
    """
    with _embedded_app(json_out) as bia:
        ids = [model] if model is not None else [m.identity.rdf_id for m in bia.list_models()]
        reports = []
        for rdf_id in ids:
            if not json_out:
                _err(f"{rdf_id}: verifying files and running the self-test")
            reports.append(bia.pull_model(rdf_id))
        _output(reports, json_out, _print_pull)


# ====================================================================== training, registry, classifier (task_0015)


class DeviceChoice(StrEnum):
    auto = "auto"
    cpu = "cpu"
    cuda = "cuda"


TRAINING_TERMINAL = frozenset({"succeeded", "stopped", "failed"})
TRAINING_POLL_S = 5.0
MAX_TRAINING_STOP_WAIT_S = 600.0  # Ctrl+C: wait for the checkpoint and the stopped candidate


def _print_plan(plan: TrainingPlan) -> None:
    ts = plan.training_set
    typer.echo(f"project: {ts.project or '(all corrections)'}  seed {ts.seed}  validation fraction {ts.val_fraction:g}")
    typer.echo(
        f"training set {ts.hash[:12]}: {len(ts.images)} corrected images ({ts.train_count} train, "
        f"{ts.val_count} validation), {ts.objects} objects; ready: {'yes' if ts.ready else 'no'}"
    )
    if ts.reason:
        typer.echo(f"  {ts.reason}")
    rows = [(i.split, i.image_name, i.objects, i.edits, i.correction_run, i.source_run) for i in ts.images]
    if rows:
        typer.echo(_table(("split", "image", "objects", "edits", "correction run", "source run"), rows))
    typer.echo(f"base model: {plan.base_version} ({plan.base_model}); Cellpose {plan.cellpose_version}")
    hp = plan.hyperparameters
    typer.echo(
        f"hyperparameters: {hp.epochs} epochs, learning rate {hp.learning_rate:g}, weight decay {hp.weight_decay:g}, "
        f"batch {hp.batch_size}; device {plan.device}; worker python {plan.worker_python}"
    )
    typer.echo("job plan:")
    for number, step in enumerate(plan.steps, start=1):
        typer.echo(f"  {number}. {step}")


def _print_training(job: TrainingJob) -> None:
    typer.echo(f"training {job.training_id}: {job.state}  epoch {job.epoch}/{job.hyperparameters.epochs}")
    typer.echo(
        f"base {job.base_version}; {job.train_images} train / {job.val_images} validation images; "
        f"device {job.device or '-'}{' (' + job.gpu_name + ')' if job.gpu_name else ''}"
    )
    if job.history:
        last = job.history[-1]
        val = f"{last.val_loss:.4g}" if last.val_loss is not None else "-"
        typer.echo(f"loss: train {last.train_loss:.4g}, validation {val}")
    if job.version:
        typer.echo(f"registered version: {job.version}")
    if job.error is not None:
        typer.echo(f"error {job.error.code.value}: {job.error.message}")


def _print_version(version: ModelVersion) -> None:
    typer.echo(f"{version.version}: {version.status}  ({_cell(version.created_at)})")
    typer.echo(f"base: {version.base_version or '-'}  {version.base_model}; Cellpose {version.cellpose_version}")
    if version.training_set is not None:
        ts = version.training_set
        typer.echo(
            f"training set {ts.hash[:12]}: {ts.train_count} train / {ts.val_count} validation images; "
            f"{version.epochs_done} epochs on {version.device or '-'} in {version.seconds:.0f} s"
        )
    if version.production_metrics and version.candidate_metrics:
        typer.echo(
            f"validation F1@0.5: production {_cell(version.production_metrics.f1_at_50)} -> "
            f"candidate {_cell(version.candidate_metrics.f1_at_50)}"
        )
        rows = [(d.image_name, d.f1_production, d.f1_candidate, d.delta, d.correction_run) for d in version.per_image]
        typer.echo(_table(("image", "production", "candidate", "delta", "correction run"), rows))
    if version.gate is not None:
        gate = version.gate
        typer.echo(f"gate: {'PASSED' if gate.passed else 'FAILED'} - {gate.rule}")
        for reason in gate.reasons:
            typer.echo(f"  {reason}")
    if version.export is not None:
        typer.echo(
            f"export: {version.export.file} ({version.export.validation}; self-test {version.export.self_test.status})"
        )


def _print_registry(page: ModelsPage) -> None:
    auto = f"after {page.auto_train_after} new corrections" if page.auto_train_after else "off"
    typer.echo(f"registry revision {page.revision}; production {page.production}; auto-train {auto}")
    rows = [
        (
            v.version,
            v.status,
            v.base_version,
            v.images,
            v.f1_at_50,
            {True: "passed", False: "failed", None: "-"}[v.gate_passed],
            v.runs,
            "yes" if v.exported else "no",
            v.created_at,
        )
        for v in page.versions
    ]
    typer.echo(_table(("version", "status", "base", "images", "F1@0.5", "gate", "runs", "exported", "created"), rows))
    if page.training is not None:
        typer.echo(f"newest training: {page.training.training_id} {page.training.state}")


def _print_state(state: RegistryState) -> None:
    typer.echo(f"registry revision {state.revision}; production {state.production}")
    if state.history:
        last = state.history[-1]
        typer.echo(
            f"last change: {last.action} {last.version or ''} ({last.production_before} -> {last.production_after})"
        )


def _follow_training(bia: App, job: TrainingJob, *, progress: bool) -> TrainingJob:
    """Print epochs until the job ends; Ctrl+C stops it (checkpoint kept: a stopped candidate)."""
    shown = (job.state, job.epoch)
    try:
        while job.state not in TRAINING_TERMINAL:
            job = bia.wait_training(job.training_id, TRAINING_POLL_S)
            if progress and (job.state, job.epoch) != shown:
                shown = (job.state, job.epoch)
                loss = ""
                if job.history:
                    last = job.history[-1]
                    val = f"{last.val_loss:.4g}" if last.val_loss is not None else "-"
                    loss = f" loss {last.train_loss:.4g} val {val}"
                eta = f" ETA {job.eta_s:.0f} s" if job.eta_s is not None else ""
                _err(f"{job.training_id}: {job.state} epoch {job.epoch}/{job.hyperparameters.epochs}{loss}{eta}")
    except KeyboardInterrupt:
        _err(f"{job.training_id}: stop requested; the checkpoint becomes a stopped candidate")
        bia.training_control(job.training_id, "stop")
        job = bia.wait_training(job.training_id, MAX_TRAINING_STOP_WAIT_S)
    return job


@cli.command()
def train(
    project: Annotated[
        str | None, typer.Option(help="Data-root folder whose corrections form the training set (default: all).")
    ] = None,
    epochs: Annotated[int, typer.Option(min=1, max=2000, help="Training epochs.")] = 100,
    learning_rate: Annotated[float, typer.Option(min=0.0, max=1.0, help="AdamW learning rate.")] = 0.005,
    weight_decay: Annotated[float, typer.Option(min=0.0, max=1.0, help="AdamW weight decay.")] = 1e-5,
    batch_size: Annotated[int, typer.Option(min=1, max=64, help="Images per batch.")] = 8,
    device: Annotated[DeviceChoice, typer.Option(help="Training device.")] = DeviceChoice.auto,
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="Print the split, base model and job plan without training.")
    ] = False,
    json_out: JsonFlag = False,
) -> None:
    """Teach the segmentation model from saved corrections (the Training tab's Teach the model).

    Fine-tunes the production Cellpose model in a worker process (interpreter BIA_TRAINING_PYTHON),
    scores the candidate on the validation images and registers it; Ctrl+C stops the run and keeps
    its checkpoint as a stopped candidate. Exit 0 when a candidate is registered.
    """
    with _embedded_app(json_out) as bia:
        request = TrainingRequest.model_validate(
            {
                "project": project,
                "device": device.value,
                "hyperparameters": {
                    "epochs": epochs,
                    "learning_rate": learning_rate,
                    "weight_decay": weight_decay,
                    "batch_size": batch_size,
                },
            }
        )
        if dry_run:
            _output(bia.plan_training(request), json_out, _print_plan)
            return
        job = bia.start_training(request, client="cli")
        if not json_out:
            _err(f"{job.training_id}: started; following progress (Ctrl+C stops with a checkpoint)")
        job = _follow_training(bia, job, progress=not json_out)
        _output(job, json_out, _print_training)
        if job.version is not None and not json_out:
            _print_version(bia.model_version(job.version))
    if job.state == "failed":
        raise typer.Exit(EXIT_CODE.get(job.error.code, 4) if job.error else 4)


@models_cli.command("registry")
def models_registry(json_out: JsonFlag = False) -> None:
    """Trained versions in the model registry with status, gate result and runs that used them."""
    with _embedded_app(json_out) as bia:
        _output(bia.models(), json_out, _print_registry)


@models_cli.command("show")
def models_show(
    version: Annotated[str, typer.Argument(help="Registry version: base, v1, v2, ...")],
    json_out: JsonFlag = False,
) -> None:
    """One registry version (bia.model/1): lineage, metrics, per-image deltas and gate."""
    with _embedded_app(json_out) as bia:
        _output(bia.model_version(version), json_out, _print_version)


def _set_status(action: str, version: str | None, expected_revision: int | None, json_out: bool) -> None:
    with _embedded_app(json_out) as bia:
        revision = expected_revision if expected_revision is not None else bia.registry_state().revision
        request = ModelStatusRequest.model_validate(
            {"action": action, "version": version, "expected_revision": revision}
        )
        _output(bia.set_model_status(request, client="cli"), json_out, _print_state)


ExpectedRevision = Annotated[
    int | None,
    typer.Option(
        min=0, help="Registry revision you inspected; a newer revision fails with REVISION_CONFLICT (default: current)."
    ),
]


@models_cli.command("promote")
def models_promote(
    version: Annotated[str, typer.Argument(help="Candidate version to make the production model.")],
    expected_revision: ExpectedRevision = None,
    json_out: JsonFlag = False,
) -> None:
    """Make a candidate that passed the frozen gate the production model for new runs."""
    _set_status("promote", version, expected_revision, json_out)


@models_cli.command("reject")
def models_reject(
    version: Annotated[str, typer.Argument(help="Candidate version to reject.")],
    expected_revision: ExpectedRevision = None,
    json_out: JsonFlag = False,
) -> None:
    """Reject a candidate; it stays in the registry for its lineage."""
    _set_status("reject", version, expected_revision, json_out)


@models_cli.command("rollback")
def models_rollback(expected_revision: ExpectedRevision = None, json_out: JsonFlag = False) -> None:
    """Restore the previous production model for new runs; existing runs keep their recorded model."""
    _set_status("rollback", None, expected_revision, json_out)


@models_cli.command("export")
def models_export(
    version: Annotated[str, typer.Argument(help="Trained version to export.")],
    json_out: JsonFlag = False,
) -> None:
    """Export a trained version as a bioimage.io package, validated and self-tested on its test tensors."""
    with _embedded_app(json_out) as bia:
        info = bia.export_model(version)

        def human(value: ModelExportInfo) -> None:
            test = value.self_test
            typer.echo(f"{value.file} ({value.bytes} bytes, sha256 {value.sha256[:12]}), format {value.format_version}")
            typer.echo(f"bioimageio.spec: {value.validation}")
            typer.echo(
                f"self-test {test.status} on {test.device}: {test.mismatched_elements} of {test.elements} elements "
                f"outside tolerance; max |diff| {test.max_abs_diff:.3g}"
            )

        _output(info, json_out, human)


classify_cli = typer.Typer(
    help="Object classifier trained from example objects: train, list and apply it.",
    no_args_is_help=True,
)
cli.add_typer(classify_cli, name="classify")


def _read_examples(path: Path) -> tuple[list[str], list[dict[str, Any]]]:
    """``run_id,label,class`` rows of a CSV file (header required) and the class names in first-seen order."""
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        missing = {"run_id", "label", "class"} - set(reader.fieldnames or ())
        if missing:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"The examples file needs the columns run_id, label and class; missing {sorted(missing)}.",
                field="examples",
            )
        examples: list[dict[str, Any]] = []
        for number, row in enumerate(reader, start=2):
            try:
                label = int(row["label"])
            except ValueError:
                raise BiaError(
                    ErrorCode.INVALID_ARGUMENT, f"Line {number}: label must be an integer.", field="examples"
                ) from None
            examples.append({"run_id": row["run_id"].strip(), "label": label, "class_name": row["class"].strip()})
    return list(dict.fromkeys(e["class_name"] for e in examples)), examples


def _print_classifier(version: ClassifierVersion) -> None:
    verdict = "passed" if version.passed else "below the threshold"
    typer.echo(f"{version.classifier_id} {version.name!r}: classes {', '.join(version.classes)}")
    counts = ", ".join(f"{k} {v}" for k, v in version.examples_per_class.items())
    split = "separate held-out set" if version.held_out_examples else "stratified share of the examples"
    typer.echo(f"examples: {counts}; held out {version.held_out} ({split})")
    typer.echo(f"held-out accuracy {version.accuracy:.3f} (threshold {version.threshold:g}): {verdict}")
    typer.echo("confusion (rows true, columns predicted):")
    rows = [(name, *row) for name, row in zip(version.classes, version.confusion, strict=True)]
    typer.echo(_table(("", *version.classes), rows))
    typer.echo(f"file: model.skops (sha256 {version.file.sha256[:12]}); scikit-learn {version.sklearn_version}")


def _print_fractions(items: list[ClassFractions]) -> None:
    rows = [(f.run_id, f.total, *(f"{n} ({p:.1%})" for n, p in zip(f.counts, f.fractions, strict=True))) for f in items]
    if items:
        typer.echo(_table(("run", "objects", *items[0].class_names), rows))


@classify_cli.command("train")
def classify_train(
    examples: Annotated[
        Path,
        typer.Argument(exists=True, dir_okay=False, readable=True, help="CSV with columns run_id,label,class."),
    ],
    name: Annotated[str, typer.Option(help="Classifier name.")] = "classifier",
    features: Annotated[
        str | None,
        typer.Option(
            help="Comma-separated measurement columns or classifier descriptors "
            "(default: size, shape, intensity and every descriptor)."
        ),
    ] = None,
    held_out: Annotated[
        Path | None,
        typer.Option(
            "--held-out",
            exists=True,
            dir_okay=False,
            readable=True,
            help="CSV (run_id,label,class) of a separate held-out set from other runs: train on every "
            "example and score on these instead of holding out 30 % of the examples.",
        ),
    ] = None,
    json_out: JsonFlag = False,
) -> None:
    """Train a classifier from at least 5 example objects per class; reports the held-out confusion matrix."""
    with _embedded_app(json_out) as bia:
        classes, rows = _read_examples(examples)
        held_rows: list[dict[str, Any]] | None = None
        if held_out is not None:
            held_classes, held_rows = _read_examples(held_out)
            classes += [c for c in held_classes if c not in classes]
        request = ClassifierTrainRequest.model_validate(
            {
                "name": name,
                "classes": classes,
                "examples": rows,
                "features": [f.strip() for f in features.split(",") if f.strip()] if features else None,
                "held_out_examples": held_rows,
            }
        )
        _output(bia.train_classifier(request, client="cli"), json_out, _print_classifier)


@classify_cli.command("list")
def classify_list(json_out: JsonFlag = False) -> None:
    """Trained classifiers, newest first."""
    with _embedded_app(json_out) as bia:
        items = bia.classifiers()

        def human(values: list[ClassifierVersion]) -> None:
            rows = [
                (c.classifier_id, c.name, ", ".join(c.classes), c.accuracy, "yes" if c.passed else "no", c.created_at)
                for c in values
            ]
            typer.echo(_table(("classifier", "name", "classes", "accuracy", "passed", "created"), rows))

        _output(items, json_out, human)


@classify_cli.command("apply")
def classify_apply(
    classifier_id: Annotated[str, typer.Argument(help="Classifier ID (clf_...).")],
    run_ids: Annotated[list[str], typer.Argument(help="Runs whose objects to classify.")],
    json_out: JsonFlag = False,
) -> None:
    """Classify every object of the runs: adds the class column to their measurements; prints class fractions."""
    with _embedded_app(json_out) as bia:
        request = ClassifierApplyRequest.model_validate({"classifier_id": classifier_id, "run_ids": run_ids})
        result = bia.apply_classifier(request, client="cli")
        _output(result, json_out, lambda value: _print_fractions(value.runs))


fixtures_cli = typer.Typer(
    help="Annotated ground-truth sets for evaluation (F3): list them and fetch their pinned files.",
    no_args_is_help=True,
)
cli.add_typer(fixtures_cli, name="fixtures")


def _print_ground_truth(items: list[GroundTruthInfo]) -> None:
    rows = [(g.id, g.name, f"{g.present}/{g.images}", "yes" if g.ready else "no", g.licence) for g in items]
    typer.echo(_table(("id", "name", "present", "ready", "licence"), rows))
    for g in items:
        typer.echo(f"{g.id}: {g.directory}; source {g.source}")
        if not g.ready:
            typer.echo(f"  attach with: {g.fetch_command}")


@fixtures_cli.command("list")
def fixtures_list(json_out: JsonFlag = False) -> None:
    """Ground-truth sets, their licence and whether their files are present under the data root."""
    with _embedded_app(json_out) as bia:
        _output(bia.ground_truth_sets(), json_out, _print_ground_truth)


@fixtures_cli.command("fetch")
def fixtures_fetch(
    set_id: Annotated[
        str, typer.Argument(help="Ground-truth set ID (e.g. f3), f5 (multiwell plate) or f6 (focus z-stacks).")
    ],
    json_out: JsonFlag = False,
) -> None:
    """Download the pinned files of a fixture into the data root; every file is SHA-256 checked.

    f5 is the experiment-statistics fixture (task_0014): a public 96-well dose-response
    plate with its layout CSV, plus one licensed sample per vendor format (CZI, ND2,
    LIF, OIR, VSI). f6 holds five public BBBC006 nuclei z-stacks (34 planes each) for the
    best-focus check of quick analysis (task_0013).
    """
    with _embedded_app(json_out) as bia:
        if set_id.strip().lower() == "f5":
            plate = bia.fetch_plate_fixture(progress=None if json_out else _err)
            _output(plate, json_out, _print_plate_fixture)
            return
        if set_id.strip().lower() == "f6":
            stacks = bia.fetch_focus_fixture(progress=None if json_out else _err)
            _output([stacks], json_out, _print_ground_truth)
            return
        info = bia.fetch_ground_truth(set_id, progress=None if json_out else _err)
        _output([info], json_out, _print_ground_truth)


def _print_plate_fixture(info: PlateFixtureInfo) -> None:
    typer.echo(f"{info.id}: {info.name} ({info.licence}); {'ready' if info.ready else 'incomplete'}")
    typer.echo(f"  plate: {info.plate_folder} ({info.plate_images}/{info.plate_expected} images)")
    typer.echo(f"  layout: {info.layout_csv}")
    rows = [(f.format, f.ref, "yes" if f.present else "no", f.licence) for f in info.samples]
    typer.echo(_table(("format", "sample", "present", "licence"), rows))
    typer.echo(f"  citation: {info.citation}")


# ====================================================================== experiments (task_0014)

experiment_cli = typer.Typer(
    help="Plate experiments: layout, conditions, exclusions, analysis and per-well statistics.",
    no_args_is_help=True,
)
cli.add_typer(experiment_cli, name="experiment")

ExperimentArg = Annotated[str, typer.Argument(help="Experiment ID (exp_...).")]
RevisionOpt = Annotated[
    int | None,
    typer.Option("--expected-revision", min=1, help="Revision the edit applies to (default: the current one)."),
]


def _print_experiments(items: list[ExperimentSummary]) -> None:
    rows = [
        (e.experiment_id, e.name, e.revision, e.plate_format, e.conditions, e.wells, e.images, e.exclusions)
        for e in items
    ]
    typer.echo(_table(("experiment", "name", "rev", "plate", "conditions", "wells", "images", "excluded"), rows))


def _print_experiment(doc: Experiment) -> None:
    typer.echo(f"{doc.experiment_id}: {doc.name} (revision {doc.revision}, {doc.plate_format}-well plate)")
    counts: dict[str, int] = {}
    for well in doc.wells:
        counts[well.condition] = counts.get(well.condition, 0) + 1
    rows = [
        (
            c.id,
            c.name,
            c.compound,
            c.concentration,
            c.unit,
            counts.get(c.id, 0),
            "yes" if c.id == doc.reference_condition else "",
        )
        for c in doc.conditions
    ]
    typer.echo(_table(("condition", "name", "compound", "conc", "unit", "wells", "reference"), rows))
    typer.echo(f"images: {len(doc.images)}; batch: {doc.analysis.batch_id or '-'}")
    for exclusion in doc.exclusions:
        typer.echo(f"excluded {exclusion.well}: {exclusion.reason}")


def _print_import_preview(preview: PlateImportPreview) -> None:
    rows = [(i.well, i.field, i.source, i.name, i.reason) for i in preview.items]
    typer.echo(_table(("well", "field", "source", "file", "reason"), rows))
    typer.echo(
        f"{preview.mapped} mapped, {preview.unmapped} unmapped; formats "
        + ", ".join(f"{k} {v}" for k, v in sorted(preview.formats.items()))
        + (f"; wells from {preview.metadata_source} metadata" if preview.metadata_source else "")
    )


def _print_wells(table: WellTable) -> None:
    rows = [
        (
            r.well,
            r.condition,
            r.replicate,
            r.analysed_images,
            r.count,
            r.area,
            r.marker_ratio,
            r.positive_pct,
            r.focus,
            r.exclusion_reason or "",
        )
        for r in table.rows
    ]
    headers = ("well", "condition", "rep", "images", "count", "area", "ratio", "pos %", "focus", "excluded")
    typer.echo(_table(headers, rows))


def _print_stats(result: StatsResult) -> None:
    typer.echo(
        f"{result.experiment_id} revision {result.revision}: {result.metric_label}"
        f"{f' ({result.metric_unit})' if result.metric_unit else ''} per well; "
        f"{result.wells_analysed} of {result.wells_total} wells analysed"
    )
    rows = [(g.name, g.n_wells, g.n_excluded, g.median, g.q1, g.q3, "yes" if g.tested else "no") for g in result.groups]
    typer.echo(_table(("condition", "wells", "excluded", "median", "q1", "q3", "tested"), rows))
    if result.omnibus is not None:
        o = result.omnibus
        typer.echo(f"{o.test}: statistic {o.statistic:.4g}, df {o.df1:g}, p {o.p_value:.3g} ({o.groups} groups)")
    rows = [
        (c.name, c.n, c.median_difference, c.cliffs_delta, c.magnitude, c.p_value, c.p_adjusted, c.significance)
        for c in result.comparisons
    ]
    if rows:
        typer.echo(f"against {result.reference} ({result.correction}):")
        typer.echo(_table(("condition", "n", "Δ median", "Cliff's δ", "effect", "p", "p adj", ""), rows))
    for fit in result.dose_response:
        if fit.ic50 is None:
            typer.echo(f"{fit.compound}: no IC50 ({fit.message})")
        else:
            typer.echo(
                f"{fit.compound}: IC50 {fit.ic50:.4g} {fit.unit or ''} "
                f"(95 % CI {fit.ci_low:.4g}–{fit.ci_high:.4g}), hill {fit.hill:.3g}, R² {fit.r_squared:.3f}"
            )
    for check in result.qc:
        flagged = f" [{', '.join(check.wells)}]" if check.wells else ""
        typer.echo(f"QC {check.id}: {check.status}; {check.detail}{flagged}")
    for note in result.notes:
        typer.echo(f"note: {note}")
    typer.echo("")
    typer.echo(result.methods_text)


def _edit(bia: App, experiment_id: str, expected: int | None, ops: list[dict[str, Any]]) -> Experiment:
    revision = expected if expected is not None else bia.get_experiment(experiment_id).revision
    edit = ExperimentEdit.model_validate({"expected_revision": revision, "ops": ops})
    return bia.edit_experiment(experiment_id, edit, client="cli")


@experiment_cli.command("list")
def experiment_list(json_out: JsonFlag = False) -> None:
    """Experiments, newest first."""
    with _embedded_app(json_out) as bia:
        _output(bia.list_experiments(), json_out, _print_experiments)


@experiment_cli.command("create")
def experiment_create(
    name: Annotated[str, typer.Argument(help="Experiment name.")],
    plate: Annotated[int, typer.Option(help="Plate format: 6, 12, 24, 48, 96 or 384 wells.")] = 96,
    json_out: JsonFlag = False,
) -> None:
    """Create an empty experiment (revision 1)."""
    with _embedded_app(json_out) as bia:
        doc = bia.create_experiment(
            CreateExperimentRequest.model_validate({"name": name, "plate_format": plate}), "cli"
        )
        _output(doc, json_out, _print_experiment)


@experiment_cli.command("show")
def experiment_show(
    experiment_id: ExperimentArg,
    revision: Annotated[int | None, typer.Option(min=1, help="An earlier revision.")] = None,
    json_out: JsonFlag = False,
) -> None:
    """The bia.experiment/1 document: conditions, wells, images, exclusions."""
    with _embedded_app(json_out) as bia:
        _output(bia.get_experiment(experiment_id, revision), json_out, _print_experiment)


@experiment_cli.command("layout")
def experiment_layout(
    experiment_id: ExperimentArg,
    import_csv: Annotated[
        Path | None, typer.Option("--import", help="Layout CSV (well,condition,compound,concentration,unit,replicate).")
    ] = None,
    export_csv: Annotated[Path | None, typer.Option("--export", help="Write the layout CSV here.")] = None,
    expected_revision: RevisionOpt = None,
    json_out: JsonFlag = False,
) -> None:
    """Replace the layout from a CSV file, or export the current layout as CSV."""
    if (import_csv is None) == (export_csv is None):
        _fail(BiaError(ErrorCode.INVALID_ARGUMENT, "Give --import or --export.", field="import").payload(), json_out)
    with _embedded_app(json_out) as bia:
        if import_csv is not None:
            try:
                text = import_csv.read_text(encoding="utf-8-sig")
            except (OSError, UnicodeDecodeError) as exc:
                raise BiaError(
                    ErrorCode.INVALID_ARGUMENT, f"Cannot read {import_csv} as UTF-8 text: {exc}", field="import"
                ) from exc
            doc = _edit(bia, experiment_id, expected_revision, [{"op": "import_layout", "csv": text}])
            _output(doc, json_out, _print_experiment)
            return
        assert export_csv is not None
        export_csv.write_text(bia.experiment_layout_csv(experiment_id), encoding="utf-8", newline="")
        _output({"path": str(export_csv)}, json_out, lambda v: typer.echo(f"wrote {v['path']}"))


@experiment_cli.command("images")
def experiment_images(
    experiment_id: ExperimentArg,
    folder: Annotated[str, typer.Option(help="Folder of the plate images under the data root, e.g. file:f5/plate.")],
    pattern: Annotated[
        str | None, typer.Option(help="File-name regex with named groups row, col (and optionally field).")
    ] = None,
    confirm: Annotated[bool, typer.Option("--confirm", help="Store the proposed mapping (otherwise preview).")] = False,
    expected_revision: RevisionOpt = None,
    json_out: JsonFlag = False,
) -> None:
    """Map the images of a folder to wells (vendor metadata first, then the file name)."""
    with _embedded_app(json_out) as bia:
        preview = bia.preview_plate_import(experiment_id, folder, pattern)
        if not confirm:
            _output(preview, json_out, _print_import_preview)
            return
        images = [
            WellImage(well=i.well, ref=i.ref, field=i.field or 1, source=i.source or "manual").model_dump(mode="json")
            for i in preview.items
            if i.well is not None
        ]
        doc = _edit(bia, experiment_id, expected_revision, [{"op": "set_images", "images": images}])
        _output(doc, json_out, _print_experiment)


@experiment_cli.command("exclude")
def experiment_exclude(
    experiment_id: ExperimentArg,
    wells: Annotated[list[str], typer.Argument(help="Wells to exclude, e.g. A01 B12.")],
    reason: Annotated[str, typer.Option(help="Why the wells are excluded (mandatory, reported in Methods).")],
    expected_revision: RevisionOpt = None,
    json_out: JsonFlag = False,
) -> None:
    """Exclude wells from the statistics; the reason appears in the exports and the Methods text."""
    with _embedded_app(json_out) as bia:
        doc = _edit(bia, experiment_id, expected_revision, [{"op": "exclude", "wells": wells, "reason": reason}])
        _output(doc, json_out, _print_experiment)


@experiment_cli.command("include")
def experiment_include(
    experiment_id: ExperimentArg,
    wells: Annotated[list[str], typer.Argument(help="Excluded wells to include again.")],
    expected_revision: RevisionOpt = None,
    json_out: JsonFlag = False,
) -> None:
    """Include previously excluded wells again."""
    with _embedded_app(json_out) as bia:
        doc = _edit(bia, experiment_id, expected_revision, [{"op": "include", "wells": wells}])
        _output(doc, json_out, _print_experiment)


@experiment_cli.command("reference")
def experiment_reference(
    experiment_id: ExperimentArg,
    condition: Annotated[str, typer.Argument(help="Condition ID every other condition is compared with.")],
    expected_revision: RevisionOpt = None,
    json_out: JsonFlag = False,
) -> None:
    """Set the reference (vehicle) condition."""
    with _embedded_app(json_out) as bia:
        doc = _edit(bia, experiment_id, expected_revision, [{"op": "set_reference", "condition": condition}])
        _output(doc, json_out, _print_experiment)


@experiment_cli.command("undo")
def experiment_undo(
    experiment_id: ExperimentArg,
    expected_revision: RevisionOpt = None,
    json_out: JsonFlag = False,
) -> None:
    """Restore the previous revision's content as a new revision."""
    with _embedded_app(json_out) as bia:
        current = bia.get_experiment(experiment_id).revision
        if current <= 1:
            raise BiaError(ErrorCode.INVALID_ARGUMENT, "Revision 1 has nothing to undo.", field="experiment_id")
        doc = _edit(bia, experiment_id, expected_revision, [{"op": "restore", "revision": current - 1}])
        _output(doc, json_out, _print_experiment)


@experiment_cli.command("analyze")
def experiment_analyze(
    experiment_id: ExperimentArg,
    nuclear: Annotated[int | None, typer.Option(min=0, help="Nuclear channel to segment.")] = None,
    marker: Annotated[int | None, typer.Option(min=0, help="Marker channel measured in nucleus and ring.")] = None,
    z: Annotated[str, typer.Option(help="Z index, 'mid' (middle plane) or 'max' (projection).")] = "mid",
    engine: Annotated[EngineChoice | None, typer.Option(help="Segmentation engine (default cellpose).")] = None,
    diameter: Annotated[float | None, typer.Option(help="Expected nucleus diameter in pixels.")] = None,
    expected_revision: RevisionOpt = None,
    json_out: JsonFlag = False,
) -> None:
    """Segment every mapped image as one batch and record it in the experiment (resumable)."""
    plane_z = parse_z(z)
    with _embedded_app(json_out, start_worker=True) as bia:
        revision = expected_revision if expected_revision is not None else bia.get_experiment(experiment_id).revision
        params: dict[str, Any] = {"engine": engine.value if engine is not None else None, "diameter_px": diameter}
        request = AnalyzeExperimentRequest.model_validate(
            {
                "expected_revision": revision,
                "nuclear_channel": nuclear,
                "marker_channel": marker,
                "z": plane_z,
                "params": {k: v for k, v in params.items() if v is not None},
            }
        )
        info = bia.analyze_experiment(experiment_id, request, client="cli")
        if not json_out:
            _err(f"{info.batch_id}: {len(info.items)} images")
        info = _follow_batch(bia, info, progress=not json_out)
        _output(info, json_out, _print_batch)
    raise typer.Exit(_batch_exit_code(info))


@experiment_cli.command("wells")
def experiment_wells(experiment_id: ExperimentArg, json_out: JsonFlag = False) -> None:
    """Per-well table: every readout of every assigned well (the unit of analysis)."""
    with _embedded_app(json_out) as bia:
        _output(bia.experiment_wells(experiment_id), json_out, _print_wells)


class TestChoice(StrEnum):
    kruskal_dunn = "kruskal_dunn"
    welch_games_howell = "welch_games_howell"


class MetricChoice(StrEnum):
    colocalization = "colocalization"
    marker_ratio = "marker_ratio"
    marker_mean = "marker_mean"
    positive_pct = "positive_pct"
    count = "count"
    area = "area"


def _write_experiment_exports(bia: App, result: StatsResult, out: Path, *, progress: bool) -> None:
    names = [*result.files.figures, *result.files.exports]
    try:
        out.mkdir(parents=True, exist_ok=True)
        for name in names:
            source = bia.experiment_file(result.experiment_id, result.files.key, name)
            (out / name).write_bytes(source.read_bytes())
        (out / "result.json").write_text(result.model_dump_json(by_alias=True, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        raise BiaError(
            ErrorCode.INVALID_ARGUMENT,
            f"Could not export experiment files to {out}: {exc.strerror or exc}.",
            field="out",
        ) from exc
    if progress:
        _err(f"wrote {len(names) + 1} files to {out}")


@experiment_cli.command("stats")
def experiment_stats(
    experiment_id: ExperimentArg,
    metric: Annotated[
        MetricChoice | None, typer.Option(help="Per-well readout (default marker_ratio or count).")
    ] = None,
    test: Annotated[TestChoice, typer.Option(help="Kruskal–Wallis + Dunn/Holm or Welch ANOVA + Games–Howell.")] = (
        TestChoice.kruskal_dunn
    ),
    out: Annotated[
        Path | None, typer.Option(help="Copy the figures and exports (CSV, Methods) to this folder.")
    ] = None,
    json_out: JsonFlag = False,
) -> None:
    """bia.stats/1: conditions against the reference, IC50 with 95 % CI, QC, figures and Methods text."""
    with _embedded_app(json_out) as bia:
        result = bia.experiment_stats(experiment_id, metric.value if metric else None, test.value)
        if out is not None:
            _write_experiment_exports(bia, result, out, progress=not json_out)
        _output(result, json_out, _print_stats)


def _print_eval(report: EvalReport) -> None:
    typer.echo(f"{report.eval_id}: {report.ground_truth_name} ({report.licence})")
    rows = [
        (
            e.engine,
            e.model_id,
            e.images,
            e.gt_objects,
            e.pred_objects,
            e.f1_at_50,
            e.ap_at_50,
            e.ap_at_75,
            e.precision_at_50,
            e.recall_at_50,
            e.mean_matched_iou,
        )
        for e in report.engines
    ]
    headers = ("engine", "model", "images", "gt", "pred", "F1@0.5", "AP@0.5", "AP@0.75", "P@0.5", "R@0.5", "mIoU")
    typer.echo(_table(headers, rows))
    gate = report.gate
    verdict = {True: "PASSED", False: "FAILED", None: "not decided"}[gate.passed]
    typer.echo(
        f"gate: {verdict}  ({gate.candidate_engine} {gate.candidate_f1} vs floor {gate.floor_engine} {gate.floor_f1})"
    )
    for item in report.missing:
        typer.echo(f"missing: {item.engine} on {item.image}: {item.reason}")
    if report.tracking is not None:
        tracked = f"MLflow run {report.tracking.mlflow_run_id}" if report.tracking.logged else report.tracking.error
        typer.echo(f"tracking: {tracked}")
    typer.echo(
        "artifacts: "
        + ", ".join(["report.json", *(a.name for a in report.artifacts if not a.name.startswith("overlay_"))])
    )


def _print_evals(items: list[EvalSummary]) -> None:
    rows = [
        (e.eval_id, e.ground_truth, e.images, ", ".join(f"{k} {v}" for k, v in e.engines.items()), e.gate_passed)
        for e in items
    ]
    typer.echo(_table(("evaluation", "ground truth", "images", "F1@0.5", "gate"), rows))


@cli.command("eval")
def eval_command(
    runs: Annotated[
        list[str] | None, typer.Argument(help="Runs to evaluate (default: newest per image and engine).")
    ] = None,
    gt: Annotated[str, typer.Option("--gt", help="Ground-truth set ID.")] = "f3",
    engine: Annotated[
        list[EngineChoice] | None,
        typer.Option(help="Engines to evaluate (repeatable; default every engine with runs)."),
    ] = None,
    segment_missing: Annotated[
        bool, typer.Option("--segment-missing", help="First segment set images that have no run with an engine.")
    ] = False,
    list_only: Annotated[bool, typer.Option("--list", help="List stored evaluations instead.")] = False,
    json_out: JsonFlag = False,
) -> None:
    """Evaluate runs against ground truth: F1 and AP at IoU 0.50-0.95, per-image scores and error overlays.

    Writes a bia.eval/1 report, a CSV and the overlays under <runs_dir>/evals/<eval_id>/ and, with
    BIA_MLFLOW_URI set, logs them to the MLflow experiment bioimage-agent.
    """
    with _embedded_app(json_out, start_worker=segment_missing) as bia:
        if list_only:
            _output(bia.list_evaluations(), json_out, _print_evals)
            return
        engines = [e.value for e in engine] if engine else None
        request = EvaluateRequest(ground_truth=gt, runs=runs or None, engines=engines)
        if segment_missing:
            pending = bia.missing_segmentations(request)
            for index, segment_request in enumerate(pending, start=1):
                if not json_out:
                    _err(f"[{index}/{len(pending)}] {segment_request.params.engine}: {segment_request.ref}")
                job = _wait_for(bia, bia.start_segmentation(segment_request, client="cli"), progress=False)
                if job.state != "succeeded":
                    _report_job_failure(job)
                    raise typer.Exit(_job_exit_code(job))
        _output(bia.evaluate(request, client="cli"), json_out, _print_eval)


def _print_compare(report: CompareReport) -> None:
    typer.echo(f"{report.run_a} -> {report.run_b}: {report.relation}, same input: {report.same_input}")
    typer.echo(
        f"objects: {report.object_count_a} -> {report.object_count_b} (delta {report.object_count_delta}); "
        f"labels identical: {report.labels_identical}"
    )
    if report.area is not None:
        area = report.area
        typer.echo(
            f"area ({area.unit}): mean {area.a.mean} -> {area.b.mean}, median {area.a.median} -> {area.b.median}; "
            f"Wasserstein distance {area.wasserstein}"
        )
    if report.matching is not None:
        m = report.matching
        typer.echo(
            f"matched at IoU {m.iou_threshold}: {m.matched}; only in A {m.only_a}; only in B {m.only_b}; "
            f"mean IoU {m.mean_iou}; F1 {m.f1}"
        )
        typer.echo(f"difference: added {m.added}, removed {m.removed}, merged {m.merged}, split {m.split}")
    if report.manifest_diff:
        typer.echo(_table(("key", "A", "B"), [(c.key, c.a, c.b) for c in report.manifest_diff]))
    typer.echo(f"unchanged keys: {report.unchanged_keys}" + ("; diff truncated" if report.diff_truncated else ""))


@cli.command()
def compare(
    run_a: Annotated[str, typer.Argument(help="Reference run (for example the parent).")],
    run_b: Annotated[str, typer.Argument(help="Run compared with it (for example the child).")],
    json_out: JsonFlag = False,
) -> None:
    """Compare two runs: object-count delta, area distributions, matched objects and the manifest diff."""
    with _embedded_app(json_out) as bia:
        _output(bia.compare_runs(run_a, run_b), json_out, _print_compare)


def _print_child(manifest: RunManifest) -> None:
    edit = manifest.edit
    typer.echo(f"{manifest.run_id}: manual-edit child of {manifest.parent_run}, {manifest.object_count} objects")
    if edit is not None:
        typer.echo(
            f"  file {edit.file_name} ({edit.file_format}, {edit.file_bytes} bytes, sha256 {edit.file_sha256[:12]})"
        )
        typer.echo(
            f"  labels added {edit.added_count}, removed {edit.removed_count}, changed {edit.changed_count}, "
            f"unchanged {edit.unchanged_count}; {edit.changed_pixels} px changed"
        )
    typer.echo("  artifacts: " + ", ".join(a.name for a in manifest.artifacts))


@cli.command("import-labels")
def import_labels(
    run_id: Annotated[str, typer.Argument(help="Run whose labels were edited (the parent).")],
    file: Annotated[
        Path,
        typer.Argument(
            exists=True, dir_okay=False, readable=True, help="Edited labels: .ome.tif, .tif, .png (16-bit) or .npy."
        ),
    ],
    json_out: JsonFlag = False,
) -> None:
    """Import edited labels as a re-measured manual-edit child run; the parent run stays unchanged."""
    with _embedded_app(json_out) as bia:
        size = file.stat().st_size
        if size > bia.settings.max_labels_upload_bytes:
            raise label_file_too_large(size, bia.settings.max_labels_upload_bytes)
        manifest = bia.import_labels(run_id, file.read_bytes(), file.name, client="cli")
        _output(manifest, json_out, _print_child)


@cli.command()
def view(
    run_id: Annotated[str, typer.Argument(help="Run to open.")],
    screenshot: Annotated[
        Path | None,
        typer.Option(
            help="Show the viewer window briefly, save a PNG of the whole window (layer list and canvas) "
            "here and exit; needs a desktop session."
        ),
    ] = None,
    json_out: JsonFlag = False,
) -> None:
    """Open a run in napari: image, labels and centroids layers at the run's physical pixel size."""
    with _embedded_app(json_out) as bia:
        data = bia.view_data(run_id)
    # The viewer runs after the App is closed: it holds no run-store lock while the window is open.
    with _cli_errors(json_out):
        from bioimage_agent import napari_viewer

        if data.plane is None and not json_out:
            _err(f"warning: image layer omitted: {data.plane_reason}")
        if screenshot is not None:
            report = napari_viewer.screenshot(data, screenshot.resolve())
        else:
            report = napari_viewer.show(data)
        if json_out:
            typer.echo(json.dumps(dataclasses.asdict(report), indent=2, ensure_ascii=True))
        else:
            typer.echo(report.title)
            for layer in report.layers:
                typer.echo(f"  {layer.name}: {layer.kind} {layer.shape} scale {layer.scale} {layer.units}")
            if report.screenshot:
                typer.echo(f"screenshot: {report.screenshot}")


@cli.command("export-schemas")
def export_schemas_command(
    out: Annotated[Path, typer.Option(help="Directory for the schema files.")] = Path("schemas"),
    check: Annotated[bool, typer.Option("--check", help="Only verify that the files are up to date.")] = False,
) -> None:
    """Write the run, events, eval and compare JSON Schemas and openapi.json; verify measurements.md."""
    with _cli_errors(False):
        from bioimage_agent.api.schema_export import export_schemas

        result = export_schemas(out, check=check)
        for path in result.written:
            typer.echo(f"wrote {path}")
        for path in result.stale:
            _err(f"out of date: {path}")
        if result.measurements_doc is None:
            _err(f"note: {out / 'measurements.md'} not found; column documentation not checked")
        elif result.missing_columns:
            _err(f"{result.measurements_doc} does not document: {', '.join(result.missing_columns)}")
    raise typer.Exit(0 if result.ok else 1)


# ====================================================================== serve


def launch_url(settings: Settings) -> str:
    """Browser URL for the server; carries ``?token=`` whenever a token is configured."""
    base = f"{settings.local_origin}/"
    if settings.token is None:
        return base
    return f"{base}?token={quote(settings.token.get_secret_value(), safe='')}"


def _open_when_ready(probe_url: str, url: str, stop: threading.Event) -> None:
    import httpx

    deadline = time.monotonic() + READY_TIMEOUT_S
    with httpx.Client(timeout=2.0, trust_env=False) as client:
        while not stop.is_set() and time.monotonic() < deadline:
            try:
                if client.get(probe_url).status_code == 200:
                    logger.info("server ready; opening the browser")
                    webbrowser.open(url)
                    return
            except httpx.HTTPError:
                pass
            stop.wait(0.25)
    if not stop.is_set():
        logger.warning("server did not become ready; open the launch URL manually")


def run_server(settings: Settings, *, open_browser: bool) -> int:
    """Run uvicorn in this thread until Ctrl+C or SIGTERM; returns the process exit code."""
    import uvicorn

    from bioimage_agent.api import create_api

    bia = _build_app(settings, start_worker=True, watch_store=True)
    stop = threading.Event()
    try:
        api = create_api(bia, settings)
        url = launch_url(settings)
        typer.echo(f"Bioimage Agent Studio {__version__}: {url}")
        if settings.token is not None:
            typer.echo("The link carries the access token; API and MCP clients send it as 'Authorization: Bearer'.")
        config = uvicorn.Config(
            api,
            host=settings.host,
            port=settings.port,
            log_config=None,
            access_log=True,
            lifespan="on",
            reload=False,
            workers=1,
            proxy_headers=False,
            server_header=False,
            timeout_graceful_shutdown=10,
        )
        server = uvicorn.Server(config)
        if open_browser:
            probe = launch_url(settings.model_copy(update={"token": None})) + "health/ready"
            threading.Thread(target=_open_when_ready, args=(probe, url, stop), name="bia-browser", daemon=True).start()
        try:
            with _stop_signals_interrupt():
                server.run()
        except KeyboardInterrupt:
            # uvicorn already shut down gracefully and re-raised the stop signal.
            logger.info("stop signal received")
        except SystemExit as exc:
            logger.error("server failed to start", extra={"host": settings.host, "port": settings.port})
            return EXIT_CODE[ErrorCode.INTERNAL] if exc.code not in (0, None) else 0
        return 0
    finally:
        stop.set()
        bia.close()
        logger.info("server stopped")


@contextmanager
def _stop_signals_interrupt() -> Iterator[None]:
    """Make SIGINT/SIGTERM (and SIGBREAK on Windows) raise ``KeyboardInterrupt`` in this thread.

    uvicorn shuts down gracefully on these signals and then re-raises the signal
    with the previous handler. With the default SIGTERM action that would kill
    the process (``docker stop``) before the App is closed; an interrupt lets
    ``run_server`` close the App and exit 0. No-op outside the main thread.
    """
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    names = ("SIGINT", "SIGTERM", "SIGBREAK")
    stop_signals = [getattr(signal, name) for name in names if hasattr(signal, name)]
    previous = {sig: signal.signal(sig, signal.default_int_handler) for sig in stop_signals}
    try:
        yield
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


# ====================================================================== entry point


def main() -> None:
    """Console-script entry point (``bia``)."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="replace")
    cli(prog_name="bia")
