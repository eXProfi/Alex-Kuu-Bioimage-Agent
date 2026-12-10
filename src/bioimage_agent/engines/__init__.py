"""Segmentation engines behind the ``SegmentationEngine`` port.

Only the App composes engines (through :func:`create_engines`); interfaces never
import this package. Importing it loads neither PyTorch, Cellpose nor bioimageio,
so server start stays fast; each model loads on its first segmentation.
"""

from __future__ import annotations

from ..domain.ports import SegmentationEngine
from ..domain.types import EngineName
from ..settings import Settings
from .baseline import BaselineEngine
from .bioimageio import BioimageioEngine
from .cellpose import CellposeEngine

__all__ = ["BaselineEngine", "BioimageioEngine", "CellposeEngine", "create_engines"]


def create_engines(settings: Settings) -> dict[EngineName, SegmentationEngine]:
    """One instance per engine name; each instance owns its (lazily loaded) model.

    The order is the order clients list the engines in.
    """
    return {
        "cellpose": CellposeEngine(settings),
        "bioimageio": BioimageioEngine(settings),
        "baseline": BaselineEngine(),
    }
