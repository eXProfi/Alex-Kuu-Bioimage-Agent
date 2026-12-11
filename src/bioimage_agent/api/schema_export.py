"""Generate the committed public schemas from the domain models.

* ``run.schema.json`` — JSON Schema of ``manifest.json`` (``bia.run/1``).
* ``events.schema.json`` — JSON Schema of one WebSocket frame (``bia.events/1``).
* ``eval.schema.json`` — JSON Schema of an evaluation report (``bia.eval/1``).
* ``compare.schema.json`` — JSON Schema of a run comparison (``bia.compare/1``).
* ``batch.schema.json`` — JSON Schema of a batch summary (``bia.batch/1``).
* ``transcript.schema.json`` — JSON Schema of an assistant transcript receipt (``bia.transcript/1``).
* ``detection.schema.json`` — JSON Schema of a folder preview (``bia.detection/1``).
* ``experiment.schema.json`` — JSON Schema of an experiment document (``bia.experiment/1``).
* ``stats.schema.json`` — JSON Schema of a statistics result (``bia.stats/1``).
* ``model.schema.json`` — JSON Schema of a model registry version record (``bia.model/1``).
* ``registry.schema.json`` — JSON Schema of the model registry state (``bia.registry/1``).
* ``classifier.schema.json`` — JSON Schema of an object classifier record (``bia.classifier/1``).
* ``openapi.json`` — the REST API document.

Output is deterministic (sorted keys, two-space indent, LF, trailing newline) so
``--check`` can detect drift between code and committed files. The hand-written
``measurements.md`` (``bia.measurements/1``) is verified to document every
measurement column.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from bioimage_agent.domain.types import (
    BATCH_SCHEMA,
    CLASSIFIER_SCHEMA,
    COMPARE_SCHEMA,
    DETECTION_SCHEMA,
    EVAL_SCHEMA,
    EVENTS_SCHEMA,
    EXPERIMENT_SCHEMA,
    MEASUREMENT_COLUMNS,
    MODEL_SCHEMA,
    REGISTRY_SCHEMA,
    RUN_SCHEMA,
    STATS_SCHEMA,
    TRANSCRIPT_SCHEMA,
    BatchInfo,
    ClassifierVersion,
    CompareReport,
    DetectionReport,
    EvalReport,
    Event,
    Experiment,
    ModelVersion,
    RegistryState,
    RunManifest,
    StatsResult,
    Transcript,
)

__all__ = [
    "EVENTS_SCHEMA_ID",
    "MEASUREMENTS_DOC",
    "RUN_SCHEMA_ID",
    "ExportResult",
    "batch_schema",
    "classifier_schema",
    "compare_schema",
    "detection_schema",
    "eval_schema",
    "events_schema",
    "experiment_schema",
    "export_schemas",
    "generate",
    "missing_measurement_columns",
    "model_schema",
    "registry_schema",
    "render",
    "run_schema",
    "stats_schema",
    "transcript_schema",
]

JSON_SCHEMA_DIALECT = "https://json-schema.org/draft/2020-12/schema"
RUN_SCHEMA_ID = f"urn:bioimage-agent:schema:{RUN_SCHEMA}"
EVENTS_SCHEMA_ID = f"urn:bioimage-agent:schema:{EVENTS_SCHEMA}"
MEASUREMENTS_DOC = "measurements.md"


def _model_schema(model: type[BaseModel], schema_id: str, title: str) -> dict[str, Any]:
    schema = model.model_json_schema(by_alias=True)
    schema["$schema"] = JSON_SCHEMA_DIALECT
    schema["$id"] = schema_id
    schema["title"] = title
    return schema


def run_schema() -> dict[str, Any]:
    return _model_schema(RunManifest, RUN_SCHEMA_ID, RUN_SCHEMA)


def events_schema() -> dict[str, Any]:
    return _model_schema(Event, EVENTS_SCHEMA_ID, EVENTS_SCHEMA)


def eval_schema() -> dict[str, Any]:
    return _model_schema(EvalReport, f"urn:bioimage-agent:schema:{EVAL_SCHEMA}", EVAL_SCHEMA)


def compare_schema() -> dict[str, Any]:
    return _model_schema(CompareReport, f"urn:bioimage-agent:schema:{COMPARE_SCHEMA}", COMPARE_SCHEMA)


def batch_schema() -> dict[str, Any]:
    return _model_schema(BatchInfo, f"urn:bioimage-agent:schema:{BATCH_SCHEMA}", BATCH_SCHEMA)


def transcript_schema() -> dict[str, Any]:
    return _model_schema(Transcript, f"urn:bioimage-agent:schema:{TRANSCRIPT_SCHEMA}", TRANSCRIPT_SCHEMA)


def detection_schema() -> dict[str, Any]:
    return _model_schema(DetectionReport, f"urn:bioimage-agent:schema:{DETECTION_SCHEMA}", DETECTION_SCHEMA)


def experiment_schema() -> dict[str, Any]:
    return _model_schema(Experiment, f"urn:bioimage-agent:schema:{EXPERIMENT_SCHEMA}", EXPERIMENT_SCHEMA)


def stats_schema() -> dict[str, Any]:
    return _model_schema(StatsResult, f"urn:bioimage-agent:schema:{STATS_SCHEMA}", STATS_SCHEMA)


def model_schema() -> dict[str, Any]:
    return _model_schema(ModelVersion, f"urn:bioimage-agent:schema:{MODEL_SCHEMA}", MODEL_SCHEMA)


def registry_schema() -> dict[str, Any]:
    return _model_schema(RegistryState, f"urn:bioimage-agent:schema:{REGISTRY_SCHEMA}", REGISTRY_SCHEMA)


def classifier_schema() -> dict[str, Any]:
    return _model_schema(ClassifierVersion, f"urn:bioimage-agent:schema:{CLASSIFIER_SCHEMA}", CLASSIFIER_SCHEMA)


def render(document: dict[str, Any]) -> str:
    return json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def generate() -> dict[str, str]:
    """File name → exact file text for every generated schema."""
    from . import openapi_document

    return {
        "run.schema.json": render(run_schema()),
        "events.schema.json": render(events_schema()),
        "eval.schema.json": render(eval_schema()),
        "compare.schema.json": render(compare_schema()),
        "batch.schema.json": render(batch_schema()),
        "transcript.schema.json": render(transcript_schema()),
        "detection.schema.json": render(detection_schema()),
        "experiment.schema.json": render(experiment_schema()),
        "stats.schema.json": render(stats_schema()),
        "model.schema.json": render(model_schema()),
        "registry.schema.json": render(registry_schema()),
        "classifier.schema.json": render(classifier_schema()),
        "openapi.json": render(openapi_document()),
    }


def missing_measurement_columns(doc_text: str) -> list[str]:
    """Columns of ``MEASUREMENT_COLUMNS`` not documented as `` `name` `` in ``doc_text``."""
    documented = set(re.findall(r"`([a-z0-9_]+)`", doc_text))
    return [column for column in MEASUREMENT_COLUMNS if column not in documented]


@dataclass
class ExportResult:
    written: list[Path] = field(default_factory=list)
    stale: list[Path] = field(default_factory=list)
    missing_columns: list[str] = field(default_factory=list)
    measurements_doc: Path | None = None

    @property
    def ok(self) -> bool:
        return not self.stale and not self.missing_columns


def export_schemas(out_dir: Path, *, check: bool = False, require_measurements_doc: bool = False) -> ExportResult:
    """Write (or with ``check`` only compare) the generated schemas in ``out_dir``.

    ``measurements.md`` in ``out_dir`` is verified when present; with
    ``require_measurements_doc`` a missing file counts as every column missing.
    """
    result = ExportResult()
    for name, text in generate().items():
        path = out_dir / name
        if check:
            current = path.read_text(encoding="utf-8") if path.is_file() else None
            if current != text:
                result.stale.append(path)
            continue
        out_dir.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        result.written.append(path)

    doc = out_dir / MEASUREMENTS_DOC
    if doc.is_file():
        result.measurements_doc = doc
        result.missing_columns = missing_measurement_columns(doc.read_text(encoding="utf-8"))
    elif require_measurements_doc:
        result.missing_columns = list(MEASUREMENT_COLUMNS)
    return result
