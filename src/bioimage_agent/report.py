"""Experiment figures and the Methods and statistics paragraph (task_0014, ``report``).

Figures are matplotlib figures drawn on the Agg canvas (no global ``pyplot``
state, safe in the server's threads) and saved twice: SVG with text kept as
text (``svg.fonttype = none``, editable in Inkscape or Illustrator, fixed hash
salt and no date, so the same input gives the same file) and PNG at
:data:`PNG_DPI` dpi (the resolution is stored in the PNG ``pHYs`` chunk).

* ``conditions`` — per-well values per condition (box and wells), significance
  against the reference above each condition;
* ``dose_response`` — per-well values against concentration (log axis), the
  fitted four-parameter curve and IC50 with its 95 % CI band, one panel per compound;
* ``heatmap`` — the plate map coloured by the per-well value, excluded wells hatched;
* ``objects`` — distribution of the per-object values per condition (cells, descriptive only).

The publication files use a light theme. ``screen_conditions``,
``screen_dose_response`` and ``screen_objects`` (SVG only) draw the same data in
the Studio's dark theme at a fixed on-screen size with larger text, for the
Results panel; they are not exports.
"""

from __future__ import annotations

import base64
import io
import math
import textwrap
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from html import escape
from pathlib import Path
from typing import Any

import numpy as np

from .domain.types import PLATE_FORMATS, Comparison, Condition, DoseResponseFit, StatsResult, WellRow

__all__ = ["FIGURE_NAMES", "PNG_DPI", "SCREEN_NAMES", "DosePoint", "render_figures"]

PNG_DPI = 300
FIGURE_NAMES: tuple[str, ...] = ("conditions", "dose_response", "heatmap", "objects")
SCREEN_NAMES: tuple[str, ...] = ("screen_conditions", "screen_dose_response", "screen_objects")
DOCUMENT_NAMES = ("report.html", "report.pdf")
DOCUMENT_VERSION = 1


@dataclass(frozen=True)
class _Theme:
    ink: str  # text, axes, medians
    grid: str
    face: str  # figure and axes background
    font: float
    title: float
    label_limit: int
    width: float | None  # fixed figure width (in) or None: grows with the condition count
    height: float


_PAPER = _Theme(ink="#1F2A37", grid="#D5DCE6", face="#FFFFFF", font=9, title=9, label_limit=32, width=None, height=3.6)
# Studio tokens: --panel #0c1328, --text #e6edf7, --border #1d3a6b
_SCREEN = _Theme(
    ink="#E6EDF7", grid="#1D3A6B", face="#0C1328", font=11, title=11, label_limit=22, width=7.2, height=4.4
)
_lock = threading.Lock()  # matplotlib's font cache and rcParams are process-global


def _document_sections(result: StatsResult) -> list[tuple[str, list[str]]]:
    analysis = [
        f"Experiment {result.experiment_id} · revision {result.revision} · batch {result.batch_id}",
        f"{result.metric_label} · unit of analysis: {result.unit_of_analysis}",
        f"Assigned wells analyzed: {result.wells_analysed} of {result.wells_total}",
    ]
    if result.omnibus:
        analysis.append(
            f"{result.omnibus.test}: statistic {result.omnibus.statistic:.4g}, p={result.omnibus.p_value:.4g}."
        )
    else:
        analysis.append("No omnibus test was calculated.")
    names = {group.condition: group.name for group in result.groups}
    for comparison in result.comparisons:
        condition = names.get(comparison.condition, comparison.condition)
        reference = names.get(comparison.reference, comparison.reference)
        analysis.append(f"{condition} vs {reference}: adjusted p={comparison.p_adjusted:.4g} ({result.correction}).")
    groups = []
    for group in result.groups:
        median = "unavailable" if group.median is None else f"{group.median:.6g}"
        groups.append(f"{group.name}: median {median}; {group.n_wells} wells, {group.n_objects} nuclei.")
    return [
        ("Results", analysis),
        ("Conditions", groups),
        ("Methods", [result.methods_text]),
        ("Notes", result.notes),
    ]


def render_document(path: Path, title: str, result: StatsResult) -> bytes:
    """Render a standalone report from an existing, revision-keyed statistics result."""
    sections = _document_sections(result)
    figures = [
        (name.replace("_", " ").capitalize(), path.with_name(f"{name}.png"))
        for name in FIGURE_NAMES
        if f"{name}.png" in result.files.figures
    ]
    footer = f"Bioimage Agent Studio · report template v{DOCUMENT_VERSION}"
    if path.suffix == ".html":
        head = (
            '<!doctype html><html lang="en"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>{escape(title)}</title>"
            "<style>body{font:16px/1.5 system-ui,sans-serif;max-width:70rem;margin:2rem auto;"
            "padding:0 1rem;color:#1f2937}img{width:100%;height:auto}figure{margin:2rem 0}"
            "footer{margin-top:2rem;border-top:1px solid #d5dce6;padding-top:1rem}</style>"
            f"<main><h1>{escape(title)}</h1>"
        )
        content = [
            f"<section><h2>{escape(heading)}</h2>" + "".join(f"<p>{escape(line)}</p>" for line in lines) + "</section>"
            for heading, lines in sections
            if lines
        ]
        for label, image in figures:
            data = base64.b64encode(image.read_bytes()).decode("ascii")
            content.append(
                f'<figure><img alt="{escape(label)}" src="data:image/png;base64,{data}">'
                f"<figcaption>{escape(label)}</figcaption></figure>"
            )
        return (head + "".join(content) + f"<footer>{escape(footer)}</footer></main></html>").encode("utf-8")
    return _pdf_document(title, footer, sections, figures)


def _pdf_document(
    title: str, footer: str, sections: Sequence[tuple[str, list[str]]], figures: Sequence[tuple[str, Path]]
) -> bytes:
    from matplotlib.backends.backend_pdf import PdfPages
    from matplotlib.figure import Figure
    from matplotlib.image import imread

    def page() -> Figure:
        figure = Figure(figsize=(8.27, 11.69))
        figure.text(0.08, 0.045, footer, fontsize=9, color=_PAPER.ink, parse_math=False)
        return figure

    lines: list[str] = []
    for heading, paragraphs in sections:
        if paragraphs:
            lines.extend(("", heading))
            for paragraph in paragraphs:
                lines.extend(textwrap.wrap(paragraph, width=88))
    out = io.BytesIO()
    with _lock, PdfPages(out, metadata={"Title": title, "CreationDate": None}) as pdf:
        for start in range(0, len(lines), 44):
            figure = page()
            figure.text(0.08, 0.95, "\n".join(textwrap.wrap(title, width=60)), va="top", fontsize=15, parse_math=False)
            for index, line in enumerate(lines[start : start + 44]):
                figure.text(0.08, 0.87 - index * 0.018, line, fontsize=9, family="monospace", parse_math=False)
            pdf.savefig(figure)
        for label, image in figures:
            figure = page()
            figure.text(0.08, 0.95, label, fontsize=15, parse_math=False)
            axes = figure.add_axes((0.08, 0.10, 0.84, 0.80))
            axes.imshow(imread(image))
            axes.set_axis_off()
            pdf.savefig(figure)
    return out.getvalue()


@dataclass(frozen=True)
class DosePoint:
    compound: str
    concentration: float
    value: float


def _rc(theme: _Theme) -> dict[str, object]:
    return {
        "svg.fonttype": "none",
        "svg.hashsalt": "bioimage-agent",
        "font.family": "DejaVu Sans",
        "font.size": theme.font,
        "axes.edgecolor": theme.ink,
        "axes.labelcolor": theme.ink,
        "axes.titlecolor": theme.ink,
        "axes.facecolor": theme.face,
        "figure.facecolor": theme.face,
        "savefig.facecolor": theme.face,
        "text.color": theme.ink,
        "xtick.color": theme.ink,
        "ytick.color": theme.ink,
        "axes.spines.top": False,
        "axes.spines.right": False,
    }


def _save(fig: Any, directory: Path, name: str) -> list[str]:
    directory.mkdir(parents=True, exist_ok=True)
    svg = io.BytesIO()
    fig.savefig(svg, format="svg", metadata={"Date": None})
    (directory / f"{name}.svg").write_bytes(svg.getvalue())
    png = io.BytesIO()
    fig.savefig(png, format="png", dpi=PNG_DPI, metadata={"Software": "Bioimage Agent Studio"})
    (directory / f"{name}.png").write_bytes(png.getvalue())
    return [f"{name}.svg", f"{name}.png"]


def _save_screen(fig: Any, directory: Path, name: str) -> list[str]:
    svg = io.BytesIO()
    fig.savefig(svg, format="svg", metadata={"Date": None})
    (directory / f"{name}.svg").write_bytes(svg.getvalue())
    return [f"{name}.svg"]


def _figure(width: float, height: float) -> object:
    from matplotlib.figure import Figure

    return Figure(figsize=(width, height), layout="constrained")


def _labels(names: Sequence[str], limit: int = 32) -> list[str]:
    """Tick labels: names longer than ``limit`` lose their middle, so the end (concentration and unit) stays;
    if two shortened labels would be equal, the full names are used."""
    head = limit // 2 - 1
    tail = limit - head - 1
    short = [name if len(name) <= limit else f"{name[:head]}…{name[-tail:]}" for name in names]
    return short if len(set(short)) == len(set(names)) else list(names)


def _conditions_figure(
    conditions: Sequence[Condition],
    values: Mapping[str, np.ndarray],
    comparisons: Mapping[str, Comparison],
    reference: str | None,
    metric_label: str,
    theme: _Theme = _PAPER,
) -> object:
    shown = [c for c in conditions if values.get(c.id) is not None and len(values[c.id])]
    fig = _figure(theme.width or max(4.0, 0.55 * len(shown) + 1.5), theme.height)
    ax = fig.add_subplot()
    rng = np.random.default_rng(0)
    data = [values[c.id] for c in shown]
    if data:
        boxes = ax.boxplot(data, positions=range(len(shown)), widths=0.55, showfliers=False, patch_artist=True)
        for patch, condition in zip(boxes["boxes"], shown, strict=True):
            patch.set_facecolor(condition.color + "55")
            patch.set_edgecolor(condition.color)
        for key in ("medians", "whiskers", "caps"):
            for line in boxes[key]:
                line.set_color(theme.ink)
        for index, (condition, points) in enumerate(zip(shown, data, strict=True)):
            jitter = rng.uniform(-0.15, 0.15, size=len(points))
            ax.scatter(
                index + jitter, points, s=12, color=condition.color, edgecolor=theme.ink, linewidth=0.3, zorder=3
            )
        top = max(float(np.nanmax(points)) for points in data)
        bottom = min(float(np.nanmin(points)) for points in data)
        span = (top - bottom) or 1.0
        for index, condition in enumerate(shown):
            comparison = comparisons.get(condition.id)
            label = "ref" if condition.id == reference else (comparison.significance if comparison else "")
            if label:
                ax.text(
                    index, top + 0.06 * span, label, ha="center", va="bottom", fontsize=theme.font - 1, color=theme.ink
                )
        ax.set_ylim(bottom - 0.05 * span, top + 0.16 * span)
    _condition_ticks(ax, shown, theme)
    ax.set_ylabel(metric_label)
    ax.set_title(f"{metric_label} per well (unit of analysis: well)", fontsize=theme.title, loc="left")
    ax.yaxis.grid(True, color=theme.grid, linewidth=0.6)
    ax.set_axisbelow(True)
    return fig


def _condition_ticks(ax: Any, shown: Sequence[Condition], theme: _Theme) -> None:
    rotate = len(shown) > 5
    ax.set_xticks(
        range(len(shown)),
        _labels([c.name for c in shown], theme.label_limit),
        rotation=45 if rotate else 0,
        ha="right" if rotate else "center",
        rotation_mode="anchor",
        fontsize=theme.font - (2 if len(shown) > 12 else 1),
    )


def _determined(fit: DoseResponseFit | None) -> bool:
    """An IC50 is reported (drawn, stated) only with a bounded 95 % CI."""
    return (
        fit is not None
        and fit.ic50 is not None
        and fit.hill is not None
        and fit.top is not None
        and fit.bottom is not None
        and fit.ci_low is not None
        and fit.ci_high is not None
    )


def _dose_figure(
    points: Sequence[DosePoint],
    fits: Sequence[DoseResponseFit],
    metric_label: str,
    colors: Mapping[str, str],
    theme: _Theme = _PAPER,
) -> object:
    from .stats import four_parameter

    compounds = [fit.compound for fit in fits] or sorted({p.compound for p in points})
    panels = max(1, len(compounds))
    width = theme.width if theme.width is not None else 3.4 * panels + 0.4
    fig = _figure(width, theme.height if theme.width is not None else 3.2)
    axes = fig.subplots(1, panels, squeeze=False)[0]
    for ax, compound in zip(axes, compounds, strict=False):
        mine = [p for p in points if p.compound == compound and p.concentration > 0]
        fit = next((f for f in fits if f.compound == compound), None)
        determined = _determined(fit)
        color = colors.get(compound, "#9C4DF4")
        if mine:
            x = np.array([p.concentration for p in mine])
            y = np.array([p.value for p in mine])
            ax.scatter(x, y, s=14, color=color, edgecolor=theme.ink, linewidth=0.3, zorder=3, label="wells")
            if determined and fit is not None:
                grid = np.linspace(math.log10(x.min()) - 0.3, math.log10(x.max()) + 0.3, 200)
                curve = four_parameter(grid, fit.bottom, fit.top, math.log10(fit.ic50), fit.hill)
                ax.plot(10**grid, curve, color=color, linewidth=1.6)
                ax.axvspan(fit.ci_low, fit.ci_high, color=color, alpha=0.15, linewidth=0)
                ax.axvline(fit.ic50, color=color, linestyle="--", linewidth=0.9)
            ax.set_xscale("log")
        unit = fit.unit if fit and fit.unit else ""
        ax.set_xlabel(f"{compound} ({unit}, log scale)" if unit else f"{compound} (log scale)")
        ax.set_ylabel(metric_label)
        title = compound
        if determined and fit is not None:
            gap = "\n" if theme.width is not None and panels > 1 else " "
            title = f"{compound}: IC50 = {fit.ic50:#.3g} {unit}{gap}(95% CI {fit.ci_low:#.3g}–{fit.ci_high:#.3g})"
        elif fit is not None:
            # an IC50 without a bounded CI is not determined; it is neither drawn nor stated
            title = f"{compound}: IC50 not determined"
            if fit.message:
                title += "\n" + textwrap.fill(fit.message, 52 if theme.width is None else 40)
        ax.set_title(title, fontsize=theme.title - 0.5, loc="left")
        ax.yaxis.grid(True, color=theme.grid, linewidth=0.6)
        ax.set_axisbelow(True)
    return fig


def _heatmap_figure(rows: Sequence[WellRow], metric: str, metric_label: str, plate_format: int) -> object:
    from matplotlib.patches import Rectangle

    n_rows, n_cols = PLATE_FORMATS[plate_format]
    grid = np.full((n_rows, n_cols), np.nan)
    excluded: list[tuple[int, int]] = []
    for row in rows:
        r, c = ord(row.well[0]) - ord("A"), int(row.well[1:]) - 1
        value = getattr(row, metric)
        if row.excluded:
            excluded.append((r, c))
        elif value is not None:
            grid[r, c] = value
    fig = _figure(0.42 * n_cols + 1.6, 0.42 * n_rows + 0.9)
    ax = fig.add_subplot()
    image = ax.imshow(np.ma.masked_invalid(grid), cmap="cool_r", aspect="equal")
    ax.set_facecolor("#E4E8EE")
    for r, c in excluded:
        ax.add_patch(
            Rectangle((c - 0.5, r - 0.5), 1, 1, facecolor="#F2B90C", edgecolor=_PAPER.ink, hatch="////", linewidth=0.4)
        )
    ax.set_xticks(range(n_cols), [str(c + 1) for c in range(n_cols)])
    ax.set_yticks(range(n_rows), [chr(ord("A") + r) for r in range(n_rows)])
    ax.tick_params(length=0)
    for spine in ax.spines.values():
        spine.set_visible(False)
    bar = fig.colorbar(image, ax=ax, shrink=0.9)
    bar.set_label(metric_label)
    ax.set_title(f"{metric_label} per well; hatched = excluded", fontsize=9, loc="left")
    return fig


def _objects_figure(
    conditions: Sequence[Condition], objects: Mapping[str, np.ndarray], label: str, theme: _Theme = _PAPER
) -> object:
    shown = [c for c in conditions if objects.get(c.id) is not None and len(objects[c.id]) > 1]
    fig = _figure(theme.width or max(4.0, 0.55 * len(shown) + 1.5), theme.height if theme.width else 3.4)
    ax = fig.add_subplot()
    if shown:
        parts = ax.violinplot([objects[c.id] for c in shown], positions=range(len(shown)), showmedians=True, widths=0.8)
        for body, condition in zip(parts["bodies"], shown, strict=True):
            body.set_facecolor(condition.color)
            body.set_edgecolor(theme.ink)
            body.set_alpha(0.65)
        for key in ("cmedians", "cmins", "cmaxes", "cbars"):
            if key in parts:
                parts[key].set_color(theme.ink)
                parts[key].set_linewidth(0.7)
    _condition_ticks(ax, shown, theme)
    ax.set_ylabel(label)
    ax.set_title(f"{label} per cell (descriptive; not used for tests)", fontsize=theme.title, loc="left")
    ax.yaxis.grid(True, color=theme.grid, linewidth=0.6)
    ax.set_axisbelow(True)
    return fig


def render_figures(
    directory: Path,
    *,
    conditions: Sequence[Condition],
    well_values: Mapping[str, np.ndarray],
    comparisons: Sequence[Comparison],
    reference: str | None,
    rows: Sequence[WellRow],
    metric: str,
    metric_label: str,
    plate_format: int,
    dose_points: Sequence[DosePoint],
    fits: Sequence[DoseResponseFit],
    object_values: Mapping[str, np.ndarray],
    object_label: str,
) -> list[str]:
    """Write every figure as SVG and PNG, and the dark on-screen SVGs, into ``directory``; returns the names."""
    import matplotlib

    compound_colors: dict[str, str] = {}
    for condition in sorted(conditions, key=lambda c: c.concentration or 0):
        if condition.compound:
            compound_colors[condition.compound] = condition.color  # the highest concentration's shade
    by_condition = {comparison.condition: comparison for comparison in comparisons}
    written: list[str] = []
    with _lock:
        with matplotlib.rc_context(_rc(_PAPER)):
            written += _save(
                _conditions_figure(conditions, well_values, by_condition, reference, metric_label),
                directory,
                "conditions",
            )
            written += _save(_dose_figure(dose_points, fits, metric_label, compound_colors), directory, "dose_response")
            written += _save(_heatmap_figure(rows, metric, metric_label, plate_format), directory, "heatmap")
            written += _save(_objects_figure(conditions, object_values, object_label), directory, "objects")
        with matplotlib.rc_context(_rc(_SCREEN)):
            figure = _conditions_figure(conditions, well_values, by_condition, reference, metric_label, _SCREEN)
            written += _save_screen(figure, directory, "screen_conditions")
            figure = _dose_figure(dose_points, fits, metric_label, compound_colors, _SCREEN)
            written += _save_screen(figure, directory, "screen_dose_response")
            figure = _objects_figure(conditions, object_values, object_label, _SCREEN)
            written += _save_screen(figure, directory, "screen_objects")
    return written
