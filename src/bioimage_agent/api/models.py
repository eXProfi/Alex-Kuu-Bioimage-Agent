"""Small response shapes that exist only at the HTTP boundary (everything else is a domain type)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

__all__ = ["DetectFolderRequest", "HealthLive", "HealthReady", "LabelAt"]


class HealthLive(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"] = "ok"


class HealthReady(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ready", "starting"]
    version: str
    store: str | None = Field(
        default=None,
        description="Fingerprint of the served run store and data root (Settings.store_fingerprint), once ready",
    )


class LabelAt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: int = Field(ge=0, description="Label under the point; 0 = background")


class DetectFolderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    folder: str = Field(min_length=1, max_length=1024, description="Folder under the configured data root")
