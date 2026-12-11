"""Structured product errors shared by the App, REST API, MCP server and CLI.

Every failure that crosses a public boundary is a :class:`BiaError` carrying a
stable :class:`ErrorCode`. Interfaces translate it mechanically: REST uses
:data:`HTTP_STATUS`, the CLI uses :data:`EXIT_CODE`, MCP returns the payload as
the tool-error content. The JSON shape ``{"code","message","field","recovery"}``
is part of the public contract (specification, "Delivery and MCP coverage").
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class ErrorCode(StrEnum):
    INVALID_ARGUMENT = "INVALID_ARGUMENT"
    SOURCE_FORBIDDEN = "SOURCE_FORBIDDEN"
    SOURCE_UNREACHABLE = "SOURCE_UNREACHABLE"
    SOURCE_INVALID = "SOURCE_INVALID"
    INPUT_TOO_LARGE = "INPUT_TOO_LARGE"
    UNITS_UNAVAILABLE = "UNITS_UNAVAILABLE"
    MODEL_UNAVAILABLE = "MODEL_UNAVAILABLE"
    MODEL_INVALID = "MODEL_INVALID"
    BUSY = "BUSY"
    JOB_NOT_FOUND = "JOB_NOT_FOUND"
    RUN_NOT_FOUND = "RUN_NOT_FOUND"
    CURSOR_EXPIRED = "CURSOR_EXPIRED"
    CANCELLED = "CANCELLED"
    UNAUTHORIZED = "UNAUTHORIZED"
    REVISION_CONFLICT = "REVISION_CONFLICT"
    READER_UNAVAILABLE = "READER_UNAVAILABLE"
    INTERNAL = "INTERNAL"


HTTP_STATUS: dict[ErrorCode, int] = {
    ErrorCode.INVALID_ARGUMENT: 422,
    ErrorCode.SOURCE_FORBIDDEN: 403,
    ErrorCode.SOURCE_UNREACHABLE: 502,
    ErrorCode.SOURCE_INVALID: 422,
    ErrorCode.INPUT_TOO_LARGE: 413,
    ErrorCode.UNITS_UNAVAILABLE: 409,
    ErrorCode.MODEL_UNAVAILABLE: 503,
    ErrorCode.MODEL_INVALID: 422,
    ErrorCode.BUSY: 429,
    ErrorCode.JOB_NOT_FOUND: 404,
    ErrorCode.RUN_NOT_FOUND: 404,
    ErrorCode.CURSOR_EXPIRED: 409,
    ErrorCode.CANCELLED: 409,
    ErrorCode.UNAUTHORIZED: 401,
    ErrorCode.REVISION_CONFLICT: 409,
    ErrorCode.READER_UNAVAILABLE: 503,
    ErrorCode.INTERNAL: 500,
}

# CLI exit codes from the specification: 0 ok, 2 usage, 3 input, 4 engine, 5 busy/cancelled.
EXIT_CODE: dict[ErrorCode, int] = {
    ErrorCode.INVALID_ARGUMENT: 2,
    ErrorCode.CURSOR_EXPIRED: 2,
    ErrorCode.SOURCE_FORBIDDEN: 3,
    ErrorCode.SOURCE_UNREACHABLE: 3,
    ErrorCode.SOURCE_INVALID: 3,
    ErrorCode.INPUT_TOO_LARGE: 3,
    ErrorCode.UNITS_UNAVAILABLE: 3,
    ErrorCode.JOB_NOT_FOUND: 3,
    ErrorCode.RUN_NOT_FOUND: 3,
    ErrorCode.UNAUTHORIZED: 3,
    ErrorCode.REVISION_CONFLICT: 3,
    ErrorCode.READER_UNAVAILABLE: 3,
    ErrorCode.MODEL_UNAVAILABLE: 4,
    ErrorCode.MODEL_INVALID: 4,
    ErrorCode.INTERNAL: 4,
    ErrorCode.BUSY: 5,
    ErrorCode.CANCELLED: 5,
}

DEFAULT_RECOVERY: dict[ErrorCode, str] = {
    ErrorCode.INVALID_ARGUMENT: "Correct the named field and repeat the call.",
    ErrorCode.SOURCE_FORBIDDEN: (
        "Use idr:<image id>, a zarr: URL on an allow-listed host, or file:<path> inside the data root."
    ),
    ErrorCode.SOURCE_UNREACHABLE: "Retry later; the remote source did not answer.",
    ErrorCode.SOURCE_INVALID: "Check that the reference points to a readable OME-Zarr, TIFF or PNG image.",
    ErrorCode.INPUT_TOO_LARGE: "Choose a coarser pyramid level or a smaller plane.",
    ErrorCode.UNITS_UNAVAILABLE: "Use the *_px columns or set the pixel size.",
    ErrorCode.MODEL_UNAVAILABLE: "Connect to the network once to cache the model weights, or use engine=baseline.",
    ErrorCode.MODEL_INVALID: "Use a pinned model whose self-test passes.",
    ErrorCode.BUSY: "Wait for queued jobs to finish and retry after the suggested delay.",
    ErrorCode.JOB_NOT_FOUND: "List jobs and use an existing job_id.",
    ErrorCode.RUN_NOT_FOUND: "Call overview for recent run IDs.",
    ErrorCode.CURSOR_EXPIRED: "Repeat the call without cursor.",
    ErrorCode.CANCELLED: "Start a new job if the result is still needed.",
    ErrorCode.UNAUTHORIZED: "Open the Studio through run.bat or send the bearer token from BIA_TOKEN.",
    ErrorCode.REVISION_CONFLICT: "Reload the document and repeat the edit on its current revision.",
    ErrorCode.READER_UNAVAILABLE: "Install the microscope extra (uv sync --extra microscope); "
    "Olympus OIR and VSI also need a Java runtime 11 or newer.",
    ErrorCode.INTERNAL: "Inspect the server log; report the error if it repeats.",
}


class ErrorPayload(BaseModel):
    """Public JSON form of an error (REST body, MCP tool-error text, job/run error field)."""

    model_config = ConfigDict(frozen=True)

    code: ErrorCode
    message: str
    field: str | None = None
    recovery: str | None = None
    retry_after_s: float | None = None


class BiaError(Exception):
    """A structured, user-presentable failure with a stable code."""

    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        field: str | None = None,
        recovery: str | None = None,
        retry_after_s: float | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.field = field
        self.recovery = recovery if recovery is not None else DEFAULT_RECOVERY.get(code)
        self.retry_after_s = retry_after_s

    @property
    def http_status(self) -> int:
        return HTTP_STATUS[self.code]

    @property
    def exit_code(self) -> int:
        return EXIT_CODE[self.code]

    def payload(self) -> ErrorPayload:
        return ErrorPayload(
            code=self.code,
            message=self.message,
            field=self.field,
            recovery=self.recovery,
            retry_after_s=self.retry_after_s,
        )

    @classmethod
    def from_payload(cls, payload: ErrorPayload) -> BiaError:
        return cls(
            payload.code,
            payload.message,
            field=payload.field,
            recovery=payload.recovery,
            retry_after_s=payload.retry_after_s,
        )

    def __repr__(self) -> str:
        return f"BiaError({self.code.value}, {self.message!r}, field={self.field!r})"


def label_file_too_large(size: int | None, limit: int) -> BiaError:
    """``INPUT_TOO_LARGE`` (field ``file``) for an edited label file above the upload limit (App, CLI and REST)."""
    held = f"has {size} bytes" if size is not None else "exceeds the upload limit"
    return BiaError(
        ErrorCode.INPUT_TOO_LARGE,
        f"The label file {held}; the limit is {limit} bytes.",
        field="file",
        recovery="Save the labels compressed (OME-TIFF with zlib) or as uint16/uint32.",
    )


def invalid_value_message(error_type: str, path: str | None, detail: str) -> str:
    """Message of a rejected request value, identical over REST, MCP and the CLI.

    ``path`` is the field path (``params.diameter_px`` or ``diameter_px``); the
    message names its last named part, the parameter. ``detail`` is pydantic's
    message (``must be between 3 and 300 px, got 0``). Only the ``field`` of the
    error stays transport-specific (REST ``params.diameter_px``, MCP ``diameter_px``).
    """
    name = next((part for part in reversed(path.split(".")) if part and not part.isdigit()), path) if path else None
    if error_type == "extra_forbidden":
        return f"Unknown argument {name!r}."
    if error_type == "missing":
        return f"Missing required argument {name!r}."
    return f"Invalid {name or 'arguments'}: {detail.rstrip('.')}."
