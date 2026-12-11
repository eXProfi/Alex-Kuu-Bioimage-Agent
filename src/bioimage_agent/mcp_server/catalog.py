"""The cold MCP catalog: nine typed tools, their argument models, resource templates and instructions.

The JSON Schemas are written by hand so the complete ``tools/list`` stays well
inside its 8 KiB budget (generated pydantic schemas carry titles and ``$defs``
noise). Each schema has a pydantic argument model with the same properties,
bounds and defaults; ``tests/product/test_mcp.py`` checks that the two agree
and that the segmentation bounds equal the domain models'.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Any, Final, Literal

import mcp_types as types
from pydantic import BaseModel, ConfigDict, Field, model_validator

from bioimage_agent.domain.types import DIAMETER_MAX_PX, DIAMETER_MIN_PX, MEASUREMENT_COLUMNS, DiameterPx

__all__ = [
    "INSTRUCTIONS",
    "RESOURCE_TEMPLATES",
    "SERVER_NAME",
    "SERVER_TITLE",
    "TOOLS",
    "TOOL_NAMES",
    "CompareRunsArgs",
    "ExperimentStatsArgs",
    "FindImagesArgs",
    "InspectImageArgs",
    "JobArgs",
    "MeasurementsArgs",
    "ModelsArgs",
    "OverviewArgs",
    "SegmentArgs",
    "SegmentBatchArgs",
    "ToolSpec",
]

SERVER_NAME: Final = "bioimage-agent"
SERVER_TITLE: Final = "Bioimage Agent Studio"

INSTRUCTIONS: Final = (
    "Bioimage Agent Studio segments and measures cell nuclei in microscopy images. "
    "Call overview first: it lists engines, accepted image references, recent runs and the next call. "
    "Typical flow: inspect_image, segment, job with action=wait until succeeded, then measurements "
    "with a filter such as area_um2 > 30; compare_runs compares a parent and a child run; "
    "segment_batch runs a folder or an IDR dataset (find_images query idr-dataset:<id>); "
    "experiment_stats gives per-well statistics of a plate experiment. "
    "Failed calls return JSON {code,message,field,recovery}; follow recovery."
)

MEASUREMENTS_DEFAULT_LIMIT: Final = 20
FIND_IMAGES_MAX_LIMIT: Final = 25
MEASUREMENTS_MAX_LIMIT: Final = 50
JOB_MAX_TIMEOUT_S: Final = 30.0
BATCH_MAX_REFS: Final = 200
BATCH_PAGE_DEFAULT: Final = 50


# --------------------------------------------------------------------------- argument models


class _Args(BaseModel):
    """Tool arguments: unknown names are rejected; an explicit ``null`` means "use the default"."""

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def _drop_nulls(cls, data: Any) -> Any:
        if isinstance(data, dict):
            return {key: value for key, value in data.items() if value is not None}
        return data


class OverviewArgs(_Args):
    pass


class FindImagesArgs(_Args):
    query: str | None = None
    folder: str | None = None
    limit: int = Field(default=FIND_IMAGES_MAX_LIMIT, ge=1, le=FIND_IMAGES_MAX_LIMIT)
    cursor: str | None = None


class InspectImageArgs(_Args):
    ref: str = Field(min_length=1)


class SegmentArgs(_Args):
    ref: str = Field(min_length=1)
    channel: int = Field(default=0, ge=0)
    z: Annotated[int, Field(ge=0)] | Literal["max"] | None = None
    t: int = Field(default=0, ge=0)
    level: int = Field(default=0, ge=0)
    engine: Literal["cellpose", "bioimageio", "baseline"] = "cellpose"
    diameter_px: DiameterPx | None = None
    flow_threshold: float = Field(default=0.4, ge=0, le=3)
    cellprob_threshold: float = Field(default=0.0, ge=-6, le=6)
    min_size_px: int = Field(default=15, ge=0, le=100_000)
    parent_run: str | None = Field(default=None, min_length=1)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


class JobArgs(_Args):
    job_id: str = Field(min_length=1)
    action: Literal["status", "wait", "cancel"] = "status"
    timeout_s: float = Field(default=JOB_MAX_TIMEOUT_S, ge=0, le=JOB_MAX_TIMEOUT_S)


class MeasurementsArgs(_Args):
    run_id: str = Field(min_length=1)
    filter: str | None = None
    sort: str | None = None
    descending: bool = False
    columns: list[str] | None = Field(default=None, min_length=1)
    limit: int = Field(default=MEASUREMENTS_DEFAULT_LIMIT, ge=1, le=MEASUREMENTS_MAX_LIMIT)
    cursor: str | None = None
    include_overlay: bool = False


class SegmentBatchArgs(_Args):
    refs: list[Annotated[str, Field(min_length=1)]] | None = Field(
        default=None, min_length=1, max_length=BATCH_MAX_REFS
    )
    query: str | None = Field(default=None, min_length=1)
    folder: str | None = Field(default=None, min_length=1)
    channel: int = Field(default=0, ge=0)
    z: Annotated[int, Field(ge=0)] | Literal["max"] | None = None
    level: int = Field(default=0, ge=0)
    engine: Literal["cellpose", "bioimageio", "baseline"] = "cellpose"
    diameter_px: DiameterPx | None = None
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)
    batch_id: str | None = Field(default=None, min_length=1)
    action: Literal["status", "wait", "cancel"] = "status"
    timeout_s: float = Field(default=JOB_MAX_TIMEOUT_S, ge=0, le=JOB_MAX_TIMEOUT_S)
    limit: int = Field(default=BATCH_PAGE_DEFAULT, ge=1, le=BATCH_PAGE_DEFAULT)
    cursor: str | None = None


class CompareRunsArgs(_Args):
    run_a: str = Field(min_length=1)
    run_b: str = Field(min_length=1)


STATS_METRICS: Final = ("marker_ratio", "marker_mean", "positive_pct", "count", "area")
STATS_TESTS: Final = ("kruskal_dunn", "welch_games_howell")


class ExperimentStatsArgs(_Args):
    experiment_id: str = Field(min_length=1)
    metric: Literal["marker_ratio", "marker_mean", "positive_pct", "count", "area"] | None = None
    test_family: Literal["kruskal_dunn", "welch_games_howell"] = "kruskal_dunn"


class ModelsArgs(_Args):
    action: Literal["list", "describe"] = "list"
    version: str | None = Field(default=None, min_length=1)


# --------------------------------------------------------------------------- hand-written schemas


def _object(properties: dict[str, dict[str, Any]], required: tuple[str, ...] = ()) -> dict[str, Any]:
    schema: dict[str, Any] = {"type": "object", "properties": properties}
    if required:
        schema["required"] = list(required)
    schema["additionalProperties"] = False
    return schema


_STRING: Final = {"type": "string"}

_REF: Final = {
    "type": "string",
    "minLength": 1,
    "description": "idr:<image id>, zarr:https://<allowed host>/<path>.zarr or file:<path in data root>; "
    "e.g. idr:6001240",
}

_OVERVIEW_SCHEMA = _object({})

_FIND_IMAGES_SCHEMA = _object(
    {
        "query": {"type": "string", "description": "Name substring, or idr-study:/idr-project:/idr-dataset:"},
        "folder": {"type": "string", "description": "Sub-folder of the data root (POSIX separators)"},
        "limit": {"type": "integer", "minimum": 1, "maximum": FIND_IMAGES_MAX_LIMIT, "default": FIND_IMAGES_MAX_LIMIT},
        "cursor": {"type": "string", "description": "next_cursor of the previous page"},
    }
)

_INSPECT_IMAGE_SCHEMA = _object({"ref": _REF}, ("ref",))

_SEGMENT_SCHEMA = _object(
    {
        "ref": {"type": "string", "minLength": 1, "description": "Image reference, e.g. idr:6001240"},
        "channel": {"type": "integer", "minimum": 0, "default": 0, "description": "Channel index (nuclear stain)"},
        "z": {
            "anyOf": [{"type": "integer", "minimum": 0}, {"type": "string", "enum": ["max"]}],
            "description": "Z index or max (projection); default middle plane",
        },
        "t": {"type": "integer", "minimum": 0, "default": 0},
        "level": {
            "type": "integer",
            "minimum": 0,
            "default": 0,
            "description": "Pyramid level from inspect_image; coarser levels for large planes",
        },
        "engine": {
            "type": "string",
            "enum": ["cellpose", "bioimageio", "baseline"],
            "default": "cellpose",
            "description": "bioimageio: pinned U-Net (affable-shark), self-tested; baseline: Otsu + watershed",
        },
        "diameter_px": {
            "type": "number",
            "minimum": DIAMETER_MIN_PX,
            "maximum": DIAMETER_MAX_PX,
            "description": "Nucleus diameter in analysis pixels; default estimated; bioimageio ignores it",
        },
        "flow_threshold": {
            "type": "number",
            "minimum": 0,
            "maximum": 3,
            "default": 0.4,
            "description": "cellpose only",
        },
        "cellprob_threshold": {
            "type": "number",
            "minimum": -6,
            "maximum": 6,
            "default": 0.0,
            "description": "cellpose only",
        },
        "min_size_px": {
            "type": "integer",
            "minimum": 0,
            "maximum": 100_000,
            "default": 15,
            "description": "Remove smaller objects (area in pixels)",
        },
        "parent_run": {"type": "string", "minLength": 1, "description": "Run this one revises"},
        "idempotency_key": {
            "type": "string",
            "minLength": 1,
            "maxLength": 128,
            "description": "Retry-safe: same key and arguments return the same job",
        },
    },
    ("ref",),
)

_JOB_SCHEMA = _object(
    {
        "job_id": {"type": "string", "minLength": 1},
        "action": {"type": "string", "enum": ["status", "wait", "cancel"], "default": "status"},
        "timeout_s": {
            "type": "number",
            "minimum": 0,
            "maximum": JOB_MAX_TIMEOUT_S,
            "default": JOB_MAX_TIMEOUT_S,
            "description": "Longest wait for action=wait",
        },
    },
    ("job_id",),
)

_MEASUREMENTS_SCHEMA = _object(
    {
        "run_id": {"type": "string", "minLength": 1, "description": "From segment, job or overview"},
        "filter": {"type": "string", "description": "e.g. area_um2 > 30 and solidity >= 0.9"},
        "sort": {"type": "string", "description": "Column to sort by"},
        "descending": {"type": "boolean", "default": False},
        "columns": {"type": "array", "items": _STRING, "minItems": 1, "description": "Columns to return; default all"},
        "limit": {
            "type": "integer",
            "minimum": 1,
            "maximum": MEASUREMENTS_MAX_LIMIT,
            "default": MEASUREMENTS_DEFAULT_LIMIT,
        },
        "cursor": {"type": "string", "description": "next_cursor of the previous page"},
        "include_overlay": {
            "type": "boolean",
            "default": False,
            "description": "Also return the overlay PNG (labels over the image)",
        },
    },
    ("run_id",),
)

_SEGMENT_BATCH_SCHEMA = _object(
    {
        "refs": {"type": "array", "items": {"type": "string", "minLength": 1}, "minItems": 1, "maxItems": 200},
        "query": {"type": "string", "minLength": 1, "description": "find_images query, e.g. idr-dataset:7754"},
        "folder": {"type": "string", "minLength": 1, "description": "Data-root folder"},
        "channel": {"type": "integer", "minimum": 0, "default": 0},
        "z": {"anyOf": [{"type": "integer", "minimum": 0}, {"type": "string", "enum": ["max"]}]},
        "level": {"type": "integer", "minimum": 0, "default": 0},
        "engine": {"type": "string", "enum": ["cellpose", "bioimageio", "baseline"], "default": "cellpose"},
        "diameter_px": {"type": "number", "minimum": DIAMETER_MIN_PX, "maximum": DIAMETER_MAX_PX},
        "idempotency_key": {"type": "string", "minLength": 1, "maxLength": 128},
        "batch_id": {"type": "string", "minLength": 1, "description": "Existing batch: status, wait or cancel"},
        "action": {"type": "string", "enum": ["status", "wait", "cancel"], "default": "status"},
        "timeout_s": {"type": "number", "minimum": 0, "maximum": JOB_MAX_TIMEOUT_S, "default": JOB_MAX_TIMEOUT_S},
        "limit": {"type": "integer", "minimum": 1, "maximum": BATCH_PAGE_DEFAULT, "default": BATCH_PAGE_DEFAULT},
        "cursor": {"type": "string", "description": "next_cursor of the item page"},
    }
)

_COMPARE_RUNS_SCHEMA = _object(
    {
        "run_a": {"type": "string", "minLength": 1, "description": "Reference run, e.g. the parent"},
        "run_b": {"type": "string", "minLength": 1, "description": "Compared run, e.g. the child"},
    },
    ("run_a", "run_b"),
)

_MODELS_SCHEMA = _object(
    {
        "action": {"type": "string", "enum": ["list", "describe"]},
        "version": {"type": "string", "minLength": 1},
    }
)


_EXPERIMENT_STATS_SCHEMA = _object(
    {
        "experiment_id": {"type": "string", "minLength": 1},
        "metric": {"type": "string", "enum": list(STATS_METRICS)},
        "test_family": {"type": "string", "enum": list(STATS_TESTS), "default": "kruskal_dunn"},
    },
    ("experiment_id",),
)


# --------------------------------------------------------------------------- tools


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]
    args_model: type[_Args]
    annotations: types.ToolAnnotations

    def tool(self) -> types.Tool:
        return types.Tool(
            name=self.name,
            description=self.description,
            input_schema=self.input_schema,
            annotations=self.annotations,
        )


_READ_ONLY = types.ToolAnnotations(read_only_hint=True)
_ADDITIVE = types.ToolAnnotations(read_only_hint=False, destructive_hint=False)

TOOLS: Final[dict[str, ToolSpec]] = {
    spec.name: spec
    for spec in (
        ToolSpec(
            "overview",
            "Call first. Scope, engines, sources, allowed hosts, recent runs, queue, next call.",
            _OVERVIEW_SCHEMA,
            OverviewArgs,
            _READ_ONLY,
        ),
        ToolSpec(
            "find_images",
            "Search local images or browse IDR via idr-study:<text>, idr-project:<id>, idr-dataset:<id>. "
            "Pass next_cursor as cursor.",
            _FIND_IMAGES_SCHEMA,
            FindImagesArgs,
            _READ_ONLY,
        ),
        ToolSpec(
            "inspect_image",
            "Image sizes, axes, dtype, channels and pixel size in µm. Choose channel, z and pyramid level.",
            _INSPECT_IMAGE_SCHEMA,
            InspectImageArgs,
            _READ_ONLY,
        ),
        ToolSpec(
            "segment",
            "Start nuclei segmentation of one 2-D plane as a background job. Returns "
            "{job_id,run_id,state,queue_position}; then call job with action=wait.",
            _SEGMENT_SCHEMA,
            SegmentArgs,
            _ADDITIVE,
        ),
        ToolSpec(
            "job",
            "Job status, wait (up to timeout_s; repeat while queued or running) or cancel. Terminal: "
            "succeeded (then measurements with run_id), failed (see error), cancelled.",
            _JOB_SCHEMA,
            JobArgs,
            _ADDITIVE,
        ),
        ToolSpec(
            "measurements",
            "Per-object measurements of a succeeded run: total, matched, column summary and a page of "
            "rows (next_cursor continues). filter: <column> <op> <number> clauses joined by and (> >= < <= "
            "== !=). *_um/*_um2 need a pixel size (else UNITS_UNAVAILABLE). Full table: resource "
            "bia://runs/{run_id}/measurements.csv. Columns: " + ", ".join(MEASUREMENT_COLUMNS) + ".",
            _MEASUREMENTS_SCHEMA,
            MeasurementsArgs,
            _READ_ONLY,
        ),
        ToolSpec(
            "segment_batch",
            "Segment up to 200 images (refs, or query/folder as find_images) one at a time; a failed image "
            "fails only its item. Same idempotency_key and arguments = resume (only failed or missing items). "
            "With batch_id: action status, wait or cancel (at the next item); cursor pages items.",
            _SEGMENT_BATCH_SCHEMA,
            SegmentBatchArgs,
            _ADDITIVE,
        ),
        ToolSpec(
            "compare_runs",
            "Compare two runs (bia.compare/1): relation, object_count_delta (b-a), area distributions "
            "(Wasserstein), objects matched at IoU 0.5 on the same plane, changed manifest keys.",
            _COMPARE_RUNS_SCHEMA,
            CompareRunsArgs,
            _READ_ONLY,
        ),
        ToolSpec(
            "experiment_stats",
            "Per-well stats: effects, IC50 95% CI, QC, methods. Figures/CSVs at files.uri + name.",
            _EXPERIMENT_STATS_SCHEMA,
            ExperimentStatsArgs,
            _READ_ONLY,
        ),
        ToolSpec(
            "models",
            "List models and training, or describe a version and its gate. Use job for train_ IDs.",
            _MODELS_SCHEMA,
            ModelsArgs,
            _READ_ONLY,
        ),
    )
}

TOOL_NAMES: Final[tuple[str, ...]] = tuple(TOOLS)


# --------------------------------------------------------------------------- resources

RUN_ARTIFACTS: Final[dict[str, str]] = {
    "measurements.csv": "text/csv",
    "overlay.png": "image/png",
    "manifest.json": "application/json",
}

RESOURCE_TEMPLATES: Final[tuple[types.ResourceTemplate, ...]] = (
    types.ResourceTemplate(
        name="measurements",
        uri_template="bia://runs/{run_id}/measurements.csv",
        description="Full per-object table of a run (bia.measurements/1)",
        mime_type="text/csv",
    ),
    types.ResourceTemplate(
        name="overlay",
        uri_template="bia://runs/{run_id}/overlay.png",
        description="Labels over the analysed plane, PNG up to 512 KiB",
        mime_type="image/png",
    ),
    types.ResourceTemplate(
        name="manifest",
        uri_template="bia://runs/{run_id}/manifest.json",
        description="Provenance record of a run (bia.run/1)",
        mime_type="application/json",
    ),
    types.ResourceTemplate(
        name="experiment_file",
        uri_template="bia://experiments/{experiment_id}/files/{key}/{name}",
        description="Figure (SVG, PNG 300 dpi) or export (CSV, Methods) of an experiment_stats result",
    ),
)
