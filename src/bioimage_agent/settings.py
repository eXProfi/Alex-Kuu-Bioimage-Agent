"""Process configuration from ``BIA_*`` environment variables.

One :class:`Settings` instance is created by the composition root and passed
down explicitly; modules never read the environment themselves.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import os
from pathlib import Path
from typing import Annotated, Literal

from platformdirs import user_data_path
from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

DEFAULT_ALLOWED_HOSTS: tuple[str, ...] = (
    # IDR public OME-Zarr (EMBL-EBI object store) and the IDR web API used to resolve image IDs.
    # livingobjects.ebi.ac.uk serves the IDR bucket now; the former Embassy S3 host stays
    # allowed so `zarr:` references saved with it still validate.
    "livingobjects.ebi.ac.uk",
    "uk1s3.embassy.ebi.ac.uk",
    "idr.openmicroscopy.org",
    # Allen Cell public OME-Zarr bucket: the documented F1-S substitute.
    "allencell.s3.amazonaws.com",
)

MIB = 1024 * 1024


def _default_home() -> Path:
    return user_data_path("bioimage-agent", "AlexKuu", roaming=False)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="BIA_", extra="ignore", frozen=True)

    home: Path = Field(default_factory=_default_home, description="Root of user-owned state")
    runs_dir: Path | None = Field(default=None, description="Run store; default <home>/runs")
    data_root: Path | None = Field(default=None, description="Readable local images; default <home>/data")
    cache_dir: Path | None = Field(
        default=None, description="Remote metadata/chunk and model cache; default <home>/cache"
    )
    models_dir: Path | None = Field(
        default=None, description="Pinned bioimage.io model files; default <cache_dir>/models"
    )

    host: str = "127.0.0.1"
    port: int = Field(default=8765, ge=1, le=65535)
    token: SecretStr | None = Field(default=None, description="Bearer token; enforced whenever it is set")
    web_dir: Path | None = Field(default=None, description="Built web client; default: packaged or repository web/dist")

    # NoDecode: the validator below receives the raw environment string (comma list or JSON list).
    allowed_hosts: Annotated[tuple[str, ...], NoDecode] = DEFAULT_ALLOWED_HOSTS
    offline: bool = Field(default=False, description="Disable every remote source")

    max_plane_side: int = Field(default=4096, ge=256)
    max_plane_bytes: int = Field(default=64 * MIB, ge=MIB, description="Analysed plane as float32")
    max_download_bytes: int = Field(default=256 * MIB, ge=MIB, description="Remote bytes per run")
    max_labels_upload_bytes: int = Field(
        default=160 * MIB, ge=MIB, description="Edited label file accepted by import-labels (int64 4096² fits)"
    )
    queue_capacity: int = Field(default=8, ge=1, le=64)
    device: Literal["cpu", "cuda", "auto"] = "cpu"
    training_python: Path | None = Field(
        default=None,
        description="Interpreter of the training worker process (Cellpose 3.1.1.3 + PyTorch, CPU or CUDA); "
        "default: the server's own Python",
    )
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    mlflow_uri: str | None = Field(
        default=None,
        description="MLflow tracking URI (e.g. sqlite:///C:/bia/mlflow.db or http://127.0.0.1:5000); unset = off",
    )
    mlflow_ui_url: str | None = Field(default=None, description="MLflow UI base URL for links from the Studio")

    # Built-in assistant (task_0009). No provider = the Studio conversation input stays disabled.
    agent_provider: Literal["ollama", "anthropic"] | None = Field(
        default=None, description="Language model provider of the Studio assistant"
    )
    agent_model: str | None = Field(default=None, min_length=1, description="Model name, e.g. qwen2.5:3b for Ollama")
    agent_ollama_url: str = Field(default="http://127.0.0.1:11434", description="Ollama HTTP API base URL")
    anthropic_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("anthropic_api_key", "BIA_ANTHROPIC_API_KEY", "ANTHROPIC_API_KEY"),
        description="Anthropic API key (ANTHROPIC_API_KEY); used only in the provider's request header",
    )
    # Deploy & CI tab (task_0008)
    github_repo: str | None = Field(
        default=None,
        pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$",
        description="owner/name whose GitHub Actions runs the Deploy & CI tab shows; read only together with a token",
    )
    github_token: SecretStr | None = Field(
        default=None, description="GitHub token with read access to Actions of github_repo; never logged or returned"
    )
    github_workflow: str = Field(
        default="ci.yml", pattern=r"^[A-Za-z0-9_.-]+\.ya?ml$", description="Workflow file in .github/workflows"
    )
    image_variant: Literal["cpu", "cuda"] | None = Field(
        default=None, description="Product image variant; set by docker/Dockerfile.cpu and Dockerfile.cuda"
    )
    telemetry_interval_s: float = Field(default=5.0, ge=1, le=60, description="Resource telemetry sampling interval")

    @field_validator("allowed_hosts", mode="before")
    @classmethod
    def _split_hosts(cls, v: object) -> object:
        if isinstance(v, str):
            if v.lstrip().startswith("["):
                v = json.loads(v)
            else:
                return tuple(h.strip().lower() for h in v.split(",") if h.strip())
        if isinstance(v, list | tuple):
            return tuple(str(h).strip().lower() for h in v if str(h).strip())
        return v

    @property
    def local_origin(self) -> str:
        """``http://<host>:<port>`` through which a client on this machine reaches the server.

        A wildcard bind is reached over loopback; IPv6 literals are bracketed.
        """
        host = self.host.strip() or "127.0.0.1"
        if host == "0.0.0.0":  # noqa: S104 - comparing against the wildcard bind, not binding to it
            host = "127.0.0.1"
        elif host == "::":
            host = "::1"
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        return f"http://{host}:{self.port}"

    @property
    def is_loopback_bind(self) -> bool:
        if self.host in ("localhost",):
            return True
        try:
            return ipaddress.ip_address(self.host).is_loopback
        except ValueError:
            return False

    @property
    def requires_token(self) -> bool:
        """A non-loopback bind must authenticate every API and MCP request.

        ``bia serve`` generates a random token and prints a one-time launch URL
        when such a bind has no ``BIA_TOKEN`` (as Jupyter does), so the server
        never listens beyond this machine without authentication.
        """
        return not self.is_loopback_bind

    @property
    def resolved_runs_dir(self) -> Path:
        return (self.runs_dir or self.home / "runs").resolve()

    @property
    def resolved_data_root(self) -> Path:
        return (self.data_root or self.home / "data").resolve()

    @property
    def store_fingerprint(self) -> str:
        """Short digest of the resolved run store and data root; equal for processes sharing both."""
        paths = [os.path.normcase(str(p)) for p in (self.resolved_runs_dir, self.resolved_data_root)]
        return hashlib.sha256(json.dumps(paths).encode("utf-8")).hexdigest()[:16]

    @property
    def resolved_cache_dir(self) -> Path:
        return (self.cache_dir or self.home / "cache").resolve()

    @property
    def resolved_models_dir(self) -> Path:
        return (self.models_dir or self.resolved_cache_dir / "models").resolve()

    def ensure_dirs(self) -> None:
        for d in (self.resolved_runs_dir, self.resolved_data_root, self.resolved_cache_dir):
            d.mkdir(parents=True, exist_ok=True)
