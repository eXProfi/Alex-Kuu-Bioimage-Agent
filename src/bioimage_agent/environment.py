"""Software environment recorded in every run manifest (``EnvironmentRecord``).

The record is computed once per process: package versions cannot change while
the interpreter runs, and reading distribution metadata for every run would be
wasted work. Versions come from installed distribution metadata only; no
package is imported here (importing torch alone costs seconds).
"""

from __future__ import annotations

import functools
import platform
from importlib import metadata

from .domain.types import EnvironmentRecord

NOT_INSTALLED = "not installed"

# (key in EnvironmentRecord.packages, distribution name)
PACKAGES: tuple[tuple[str, str], ...] = (
    ("bioimage_agent", "bioimage-agent"),
    ("numpy", "numpy"),
    ("scipy", "scipy"),
    ("scikit-image", "scikit-image"),
    ("tifffile", "tifffile"),
    ("zarr", "zarr"),
    ("cellpose", "cellpose"),
    ("torch", "torch"),
    ("pandas", "pandas"),
)


def _distribution_version(name: str) -> str:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return NOT_INSTALLED


@functools.cache
def _computed() -> EnvironmentRecord:
    return EnvironmentRecord(
        python=platform.python_version(),
        platform=platform.platform(),
        packages={key: _distribution_version(dist) for key, dist in PACKAGES},
    )


def environment_record() -> EnvironmentRecord:
    """Return the process environment record (a private copy; safe to mutate)."""
    return _computed().model_copy(deep=True)
