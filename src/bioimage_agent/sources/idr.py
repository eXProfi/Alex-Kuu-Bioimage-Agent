"""Resolve public IDR image IDs to their NGFF 0.4 image groups."""

from __future__ import annotations

import re
from collections.abc import Iterator

from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.settings import Settings

from .cache import load_json, save_json
from .http import get_json
from .ngff import text
from .refs import ParsedRef, allowed_host

_API = "https://idr.openmicroscopy.org"
_ZARR = "https://uk1s3.embassy.ebi.ac.uk/idr/zarr/v0.4"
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
