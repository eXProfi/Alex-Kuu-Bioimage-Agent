"""Process-local decoded chunk cache and atomic JSON metadata storage."""

from __future__ import annotations

import json
from collections import OrderedDict
from collections.abc import Hashable
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock

import numpy as np


class ArrayCache:
    def __init__(self, budget: int) -> None:
        self._budget = budget
        self._used = 0
        self._arrays: OrderedDict[Hashable, np.ndarray] = OrderedDict()
        self._lock = Lock()

    def get(self, key: Hashable) -> np.ndarray | None:
        with self._lock:
            array = self._arrays.get(key)
            if array is not None:
                self._arrays.move_to_end(key)
            return array

    def put(self, key: Hashable, array: np.ndarray) -> None:
        if array.nbytes > self._budget:
            return
        array.setflags(write=False)
        with self._lock:
            old = self._arrays.pop(key, None)
            if old is not None:
                self._used -= old.nbytes
            while self._used + array.nbytes > self._budget:
                self._used -= self._arrays.popitem(last=False)[1].nbytes
            self._arrays[key] = array
            self._used += array.nbytes


DECODED = ArrayCache(256 * 1024**2)


def load_json(path: Path) -> dict[str, object] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def save_json(path: Path, data: dict[str, object]) -> None:
    """Cache failures must not invalidate an otherwise available remote source."""
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(data, handle, ensure_ascii=False)
        temporary.replace(path)
    except (OSError, ValueError):
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                return
