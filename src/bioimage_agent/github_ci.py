"""Latest GitHub Actions run of the CI workflow, for the CI pipeline panel (task_0008).

Read only when both ``BIA_GITHUB_REPO`` and ``BIA_GITHUB_TOKEN`` are set and the
server is not offline; otherwise the status says why (``not_configured`` or
``offline``) and no request is made. Three REST calls build one status: the
newest run of the workflow file, its jobs and its artifacts
(``https://api.github.com``, API version 2022-11-28, TLS verified against the
operating system's trust store). Results are cached for ``ttl_s`` seconds so
the Studio's polling does not spend the token's rate limit. The token is sent
only in the ``Authorization`` header and never appears in a status, an error
or a log line.
"""

from __future__ import annotations

import logging
import ssl
import threading
import time
from datetime import UTC, datetime
from typing import Any

import httpx

from .domain.types import CiArtifact, CiJob, CiRun, CiStatus

logger = logging.getLogger(__name__)

API_URL = "https://api.github.com"
API_VERSION = "2022-11-28"
TIMEOUT_S = 10.0
CACHE_TTL_S = 60.0
ERROR_TTL_S = 15.0


class _ApiError(Exception):
    pass


def _time(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _job(raw: dict[str, Any]) -> CiJob:
    started, completed = _time(raw.get("started_at")), _time(raw.get("completed_at"))
    duration = (completed - started).total_seconds() if started and completed else None
    return CiJob(
        name=str(raw.get("name", "")),
        status=str(raw.get("status", "")),
        conclusion=raw.get("conclusion"),
        started_at=started,
        completed_at=completed,
        duration_s=None if duration is None else max(0.0, duration),
        html_url=raw.get("html_url"),
    )


def parse_run(run: dict[str, Any], jobs: dict[str, Any], artifacts: dict[str, Any]) -> CiRun:
    """A :class:`CiRun` from the run, ``/jobs`` and ``/artifacts`` responses of the REST API."""
    created, updated = _time(run.get("created_at")), _time(run.get("updated_at"))
    if created is None or updated is None:
        raise _ApiError("the workflow run has no timestamps")
    job_items = sorted(
        (_job(j) for j in jobs.get("jobs", []) if isinstance(j, dict)),
        key=lambda j: (j.started_at or datetime.max.replace(tzinfo=UTC), j.name),
    )
    return CiRun(
        id=int(run["id"]),
        number=int(run.get("run_number", 0)),
        workflow=str(run.get("name") or run.get("path") or ""),
        branch=run.get("head_branch"),
        sha=str(run.get("head_sha", "")),
        event=str(run.get("event", "")),
        status=str(run.get("status", "")),
        conclusion=run.get("conclusion"),
        html_url=str(run.get("html_url", "")),
        created_at=created,
        updated_at=updated,
        jobs=job_items,
        artifacts=[
            CiArtifact(
                name=str(a.get("name", "")), size_bytes=int(a.get("size_in_bytes", 0)), expired=bool(a.get("expired"))
            )
            for a in artifacts.get("artifacts", [])
            if isinstance(a, dict)
        ],
    )


class GitHubCi:
    """Cached reader of the newest workflow run of one repository."""

    def __init__(
        self,
        repo: str | None,
        token: str | None,
        workflow: str,
        *,
        offline: bool,
        transport: httpx.BaseTransport | None = None,
        ttl_s: float = CACHE_TTL_S,
    ) -> None:
        self._repo = repo
        self._token = token
        self._workflow = workflow
        self._offline = offline
        self._transport = transport
        self._ttl_s = ttl_s
        self._lock = threading.Lock()
        self._cached: tuple[float, CiStatus] | None = None

    @property
    def configured(self) -> bool:
        return bool(self._repo and self._token)

    def status(self, *, refresh: bool = False) -> CiStatus:
        if not self.configured:
            missing = [
                name
                for name, value in (("BIA_GITHUB_REPO", self._repo), ("BIA_GITHUB_TOKEN", self._token))
                if not value
            ]
            return CiStatus(
                state="not_configured",
                repository=self._repo,
                workflow=self._workflow,
                message="Set " + " and ".join(missing) + " to show the latest GitHub Actions run.",
            )
        if self._offline:
            return CiStatus(
                state="offline",
                repository=self._repo,
                workflow=self._workflow,
                message="Offline mode (BIA_OFFLINE): GitHub is not contacted.",
            )
        with self._lock:
            now = time.monotonic()
            if not refresh and self._cached is not None:
                at, cached = self._cached
                ttl = self._ttl_s if cached.state == "ok" else ERROR_TTL_S
                if now - at < ttl:
                    return cached
            status = self._fetch()
            self._cached = (time.monotonic(), status)
            return status

    def _client(self) -> httpx.Client:
        import truststore  # same TLS policy as the image sources

        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": API_VERSION,
            "User-Agent": "bioimage-agent-studio",
            "Authorization": f"Bearer {self._token}",
        }
        if self._transport is not None:
            return httpx.Client(base_url=API_URL, headers=headers, timeout=TIMEOUT_S, transport=self._transport)
        tls = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        return httpx.Client(base_url=API_URL, headers=headers, timeout=TIMEOUT_S, verify=tls)

    def _get(self, client: httpx.Client, path: str, params: dict[str, Any]) -> dict[str, Any]:
        response = client.get(path, params=params)
        if response.status_code in (401, 403):
            raise _ApiError(f"GitHub refused the token (HTTP {response.status_code}); it needs read access to Actions.")
        if response.status_code == 404:
            raise _ApiError(f"GitHub has no repository {self._repo} or no workflow {self._workflow} (HTTP 404).")
        if response.status_code != 200:
            raise _ApiError(f"GitHub answered HTTP {response.status_code}.")
        body = response.json()
        if not isinstance(body, dict):
            raise _ApiError("GitHub returned an unexpected response.")
        return body

    def _fetch(self) -> CiStatus:
        base = CiStatus(state="ok", repository=self._repo, workflow=self._workflow, fetched_at=datetime.now(UTC))
        try:
            with self._client() as client:
                runs = self._get(
                    client,
                    f"/repos/{self._repo}/actions/workflows/{self._workflow}/runs",
                    {"per_page": 1, "exclude_pull_requests": "true"},
                )
                items = [r for r in runs.get("workflow_runs", []) if isinstance(r, dict)]
                if not items:
                    return base.model_copy(update={"message": "The workflow has no runs yet."})
                run_id = int(items[0]["id"])
                jobs = self._get(client, f"/repos/{self._repo}/actions/runs/{run_id}/jobs", {"per_page": 100})
                artifacts = self._get(client, f"/repos/{self._repo}/actions/runs/{run_id}/artifacts", {"per_page": 100})
                return base.model_copy(update={"run": parse_run(items[0], jobs, artifacts)})
        except _ApiError as exc:
            return base.model_copy(update={"state": "error", "message": str(exc)})
        except (httpx.HTTPError, ssl.SSLError, ValueError, KeyError, TypeError) as exc:
            logger.warning("GitHub Actions status failed: %s", type(exc).__name__)
            return base.model_copy(
                update={"state": "error", "message": f"GitHub is unreachable ({type(exc).__name__})."}
            )
