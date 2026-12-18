"""Resolve public IDR image IDs to their NGFF 0.4 image groups; browse IDR projects and datasets."""

from __future__ import annotations

import re
import time
from collections.abc import Iterator

from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.types import ImageListItem
from bioimage_agent.settings import Settings

from .cache import load_json, save_json
from .http import get_json
from .ngff import text
from .refs import ParsedRef, allowed_host

_API = "https://idr.openmicroscopy.org"
# EMBL-EBI moved the IDR object store from uk1s3.embassy.ebi.ac.uk (TCP 443 refused since
# December 2026) to livingobjects.ebi.ac.uk under the same bucket paths.
_ZARR = "https://livingobjects.ebi.ac.uk/idr/zarr/v0.4"
_STUDY = re.compile(r"\b(idr[0-9]{4})([a-z])?(?![a-z0-9])", re.IGNORECASE)
_LETTER = re.compile(r"\b(?:experiment|screen)[ _/-]*([a-z])(?![a-z0-9])", re.IGNORECASE)


def _strings(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def derive_study_key(payload: object) -> str | None:
    """Accept joined names and separate project/dataset or screen/plate names."""
    study = letter = None
    for name in _strings(payload):
        prefix, suffix = _STUDY.search(name), _LETTER.search(name)
        if prefix:
            study = study or prefix[1]
            if prefix[2] or suffix:
                return prefix[1].lower() + (prefix[2] or suffix[1]).upper()
        if suffix:
            letter = letter or suffix[1]
    return study.lower() + letter.upper() if study and letter else None


def _annotations(value: object) -> Iterator[tuple[str, str]]:
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str) and isinstance(item, str):
                yield key, item
            else:
                yield from _annotations(item)
        key, item = value.get("key") or value.get("name"), value.get("value")
        if isinstance(key, str) and isinstance(item, str):
            yield key, item
    elif isinstance(value, list):
        if len(value) == 2 and all(isinstance(item, str) for item in value):
            yield value[0], value[1]
        else:
            for item in value:
                yield from _annotations(item)


def resolve_idr(ref: ParsedRef, settings: Settings) -> tuple[str, dict[str, str]]:
    api_url = f"{_API}/api/v0/m/images/{ref.value}/"
    allowed_host(api_url, settings)
    allowed_host(_ZARR, settings)
    if len(ref.value) > 24:
        raise BiaError(ErrorCode.SOURCE_INVALID, "No IDR image has this ID.", field="ref")
    cache_path = settings.resolved_cache_dir / "sources" / f"idr-{ref.value}.json"
    cached = load_json(cache_path) or {}
    study = cached.get("study")
    payload = cached.get("api")
    if not (isinstance(study, str) and re.fullmatch(r"idr[0-9]{4}[A-Z]", study) and isinstance(payload, dict)):
        if settings.offline:
            raise BiaError(ErrorCode.SOURCE_UNREACHABLE, "offline mode", field="ref")
        payload = get_json(api_url)
        if not isinstance(payload, dict):
            raise BiaError(ErrorCode.SOURCE_INVALID, "Invalid IDR image metadata.", field="ref")
        study = derive_study_key(payload)
        if study is None:
            # The JSON API omits container names; the webclient image record carries
            # them ("projectName": "idr0062-blin-nuclearsegmentation/experimentA").
            image_data = get_json(f"{_API}/webclient/imgData/{ref.value}/", missing_ok=True)
            if isinstance(image_data, dict):
                study = derive_study_key(image_data.get("meta"))
        if study is None:
            paths = get_json(f"{_API}/webclient/api/paths_to_object/?type=image&id={ref.value}")
            study = derive_study_key(paths)
        if study is None:
            raise BiaError(ErrorCode.SOURCE_INVALID, "Cannot determine the IDR study for this image.", field="ref")
        save_json(cache_path, {"study": study, "url": f"{_ZARR}/{study}/{ref.value}.zarr", "api": payload})

    details = {"study": study}
    record = payload.get("data", payload)
    if isinstance(record, dict):
        name = text(record.get("Name")) or text(record.get("name"))
        if name:
            details["name"] = name
    for key, item in _annotations(payload):
        normalized = key.strip().lower()
        if text(item) and normalized in {"licence", "license", "organism", "species"}:
            details.setdefault("licence" if normalized in {"license", "licence"} else "organism", item.strip())
    details.setdefault("licence", f"See IDR study {study}")
    return f"{_ZARR}/{study}/{ref.value}.zarr", details


# --------------------------------------------------------------------------- browsing (task_0007)

_PROJECT_LIST_TTL_S = 24 * 3600.0
_PROJECT_LIST_LIMIT = 1000  # the API's maxLimit; IDR has about 150 projects
_ID = re.compile(r"[0-9]{1,24}")


def _browse_invalid(message: str) -> BiaError:
    return BiaError(
        ErrorCode.INVALID_ARGUMENT,
        message,
        field="query",
        recovery="Use idr-study:<text> (e.g. idr-study:idr0062), idr-project:<id> or idr-dataset:<id>.",
    )


def _api_json(path: str, settings: Settings) -> dict[str, object]:
    allowed_host(f"{_API}/api/v0", settings)
    url = f"{_API}{path}"
    if settings.offline:
        raise BiaError(ErrorCode.SOURCE_UNREACHABLE, "offline mode", field="query")
    payload = get_json(url)
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise BiaError(ErrorCode.SOURCE_INVALID, "Unexpected IDR API response.", field="query")
    return payload


def _total(payload: dict[str, object], fallback: int) -> int:
    meta = payload.get("meta")
    count = meta.get("totalCount") if isinstance(meta, dict) else None
    return count if isinstance(count, int) and count >= 0 else fallback


def _records(payload: dict[str, object]) -> list[dict[str, object]]:
    data = payload.get("data")
    return [r for r in data if isinstance(r, dict) and isinstance(r.get("@id"), int)] if isinstance(data, list) else []


def _child_count(record: dict[str, object]) -> int | None:
    count = record.get("omero:childCount")
    return count if isinstance(count, int) and count >= 0 else None


def _projects(settings: Settings) -> list[dict[str, object]]:
    """Every IDR project as ``{id, name, children}``, cached for a day (one ~0.4 MB API call)."""
    cache_path = settings.resolved_cache_dir / "sources" / "idr-projects.json"
    cached = load_json(cache_path) or {}
    fetched, projects = cached.get("fetched"), cached.get("projects")
    if isinstance(fetched, (int, float)) and isinstance(projects, list) and time.time() - fetched < _PROJECT_LIST_TTL_S:
        return [p for p in projects if isinstance(p, dict)]
    payload = _api_json(f"/api/v0/m/projects/?limit={_PROJECT_LIST_LIMIT}&childCount=true", settings)
    projects = [
        {"id": r["@id"], "name": text(r.get("Name")) or str(r["@id"]), "children": _child_count(r)}
        for r in _records(payload)
    ]
    save_json(cache_path, {"fetched": time.time(), "projects": projects})
    return projects


def _shape(pixels: object) -> tuple[int, int, int, int, int] | None:
    if not isinstance(pixels, dict):
        return None
    sizes = [pixels.get(key) for key in ("SizeT", "SizeC", "SizeZ", "SizeY", "SizeX")]
    if not all(isinstance(v, int) and v > 0 for v in sizes):
        return None
    t, c, z, y, x = (int(v) for v in sizes)  # type: ignore[arg-type]
    return t, c, z, y, x


def browse_idr(query: str, settings: Settings, *, offset: int, limit: int) -> tuple[list[ImageListItem], int]:
    """One page of an IDR container listing: projects of a study, datasets of a project, images of a dataset.

    Paging is passed through to the IDR JSON API (``offset``/``limit``), so a
    dataset of any size costs one request per page; the total is the API's
    ``totalCount``.
    """
    kind, _, value = query.partition(":")
    value = value.strip()
    if kind == "idr-study":
        needle = value.casefold()
        matches = sorted(
            (p for p in _projects(settings) if needle in str(p.get("name", "")).casefold()),
            key=lambda p: str(p.get("name", "")).casefold(),
        )
        items = [
            ImageListItem(
                ref=f"idr-project:{p['id']}",
                name=str(p["name"]),
                kind="project",
                children=p["children"] if isinstance(p.get("children"), int) else None,
            )
            for p in matches[offset : offset + limit]
        ]
        return items, len(matches)
    if not _ID.fullmatch(value):
        raise _browse_invalid(f"{kind}: expects a numeric IDR ID.")
    limit_arg = max(limit, 1)  # the API needs a positive limit; with limit 0 only the total is used
    if kind == "idr-project":
        payload = _api_json(
            f"/api/v0/m/projects/{value}/datasets/?offset={offset}&limit={limit_arg}&childCount=true", settings
        )
        records = _records(payload)[:limit]
        items = [
            ImageListItem(
                ref=f"idr-dataset:{r['@id']}",
                name=text(r.get("Name")) or str(r["@id"]),
                kind="dataset",
                children=_child_count(r),
            )
            for r in records
        ]
        return items, _total(payload, offset + len(records))
    if kind == "idr-dataset":
        payload = _api_json(f"/api/v0/m/datasets/{value}/images/?offset={offset}&limit={limit_arg}", settings)
        records = _records(payload)[:limit]
        items = [
            ImageListItem(
                ref=f"idr:{r['@id']}",
                name=text(r.get("Name")) or str(r["@id"]),
                kind="image",
                format="ome-zarr",
                shape=_shape(r.get("Pixels")),
            )
            for r in records
        ]
        return items, _total(payload, offset + len(records))
    raise _browse_invalid(f"Unknown IDR listing {kind!r}.")
