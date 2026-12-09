"""Segmentation engines behind the ``SegmentationEngine`` port.

Only the App composes engines (through :func:`create_engines`); interfaces never
import this package. Importing it loads neither PyTorch nor Cellpose, so server
start stays fast; the Cellpose model loads on its first segmentation.
"""

from __future__ import annotations

from ..domain.ports import SegmentationEngine
from ..domain.types import EngineName
from ..settings import Settings
from .baseline import BaselineEngine
from .cellpose import CellposeEngine

__all__ = ["BaselineEngine", "CellposeEngine", "create_engines"]


def create_engines(settings: Settings) -> dict[EngineName, SegmentationEngine]:
    """One instance per engine name; each instance owns its (lazily loaded) model."""
    return {"baseline": BaselineEngine(), "cellpose": CellposeEngine(settings)}
