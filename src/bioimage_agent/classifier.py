"""Object classifier (task_0015): histogram gradient boosting on measurement features, ``skops`` files.

Training (:func:`fit`) holds out a stratified share of the clicked examples
(:data:`HELD_OUT_FRACTION`, at least one per class, fixed seed), fits scikit-learn's
``HistGradientBoostingClassifier`` on the rest and reports the confusion matrix,
accuracy and permutation feature importance on the held-out examples. The
evaluated model is the one stored, so the reported accuracy is the stored
model's. Fewer than :data:`~bioimage_agent.domain.types.CLASSIFIER_MIN_EXAMPLES`
examples in any class is refused with the class named.

Features. A feature is a measurement column or one of :data:`DESCRIPTORS`.
:data:`TABLE_DESCRIPTORS` come from the run's measurement table: area and mean
intensity relative to the run's median object, and the bounding-box extent.
:data:`IMAGE_DESCRIPTORS` are measured on the run's label image and raw analysis
plane: inscribed-disc ratio, concavity depth, intensity variation, rim ratio and
contrast to the surrounding background. They separate merged and fragmented
objects from single ones better than size alone. They are computed when a
classifier is trained or applied, so runs measured before them classify too;
image descriptors need the run's analysed image. :data:`DEFAULT_FEATURES`
combines the measurement features and every descriptor.

Files. The model is written with ``skops.io.dump`` (a zip of JSON and arrays, no
pickle). :func:`load` first checks the SHA-256 recorded at training, refuses
anything that is not a skops zip (a pickle file is refused before any byte is
interpreted), and trusts only the types listed in :data:`TRUSTED_TYPES`.
"""

from __future__ import annotations

import hashlib
import math
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from .domain.errors import BiaError, ErrorCode
from .domain.types import CLASSIFIER_MIN_EXAMPLES, FeatureImportance

MEASUREMENT_FEATURES: tuple[str, ...] = (
    "area_px",
    "perimeter_px",
    "equivalent_diameter_px",
    "major_axis_px",
    "minor_axis_px",
    "eccentricity",
    "solidity",
    "circularity",
    "mean_intensity",
    "min_intensity",
    "max_intensity",
    "integrated_intensity",
    "touches_border",
)
# Object descriptors computed for the classifier from the run's measurement table (``TABLE_DESCRIPTORS``)
# or from its label image and raw analysis plane (``IMAGE_DESCRIPTORS``); they are not measurement columns.
TABLE_DESCRIPTORS: dict[str, str] = {
    "area_to_median": "area_px divided by the median area_px of the run's objects",
    "intensity_to_median": "mean_intensity divided by the median mean_intensity of the run's objects",
    "extent": "area_px divided by the area of the bounding box",
}
IMAGE_DESCRIPTORS: dict[str, str] = {
    "inscribed_ratio": "radius of the largest inscribed disc divided by the equivalent radius",
    "concavity_depth": "depth of the deepest concavity (convex hull minus object) divided by the equivalent diameter",
    "intensity_cv": "standard deviation of the object's raw intensities divided by their mean",
    "rim_ratio": "mean raw intensity of the object's one-pixel inner rim divided by the object's mean",
    "contrast_ratio": "object mean divided by the mean of the background within two pixels around it",
}
DESCRIPTORS: dict[str, str] = {**TABLE_DESCRIPTORS, **IMAGE_DESCRIPTORS}
DEFAULT_FEATURES: tuple[str, ...] = (*MEASUREMENT_FEATURES, *DESCRIPTORS)
HELD_OUT_FRACTION = 0.3
SEED = 0
# Boosting schedule chosen by stratified cross-validation inside the F3 training share (task_0015 evidence).
MAX_ITER = 100
LEARNING_RATE = 0.05
# Types a classifier file may contain besides skops' always-trusted builtins and NumPy arrays.
TRUSTED_TYPES: frozenset[str] = frozenset({"sklearn.ensemble._hist_gradient_boosting.predictor.TreePredictor"})


@dataclass(frozen=True)
class FitResult:
    model: Any
    held_out: int
    confusion: list[list[int]]
    accuracy: float
    importance: list[FeatureImportance]


def check_examples(classes: Sequence[str], counts: dict[str, int]) -> None:
    short = [f"{name} ({counts.get(name, 0)})" for name in classes if counts.get(name, 0) < CLASSIFIER_MIN_EXAMPLES]
    if short:
        raise BiaError(
            ErrorCode.INVALID_ARGUMENT,
            f"Every class needs at least {CLASSIFIER_MIN_EXAMPLES} examples; too few: {', '.join(short)}.",
            field="examples",
            recovery="Click more example objects of those classes in the viewer (keys 1-3 choose the class).",
        )


def fit(features: np.ndarray, labels: np.ndarray, classes: Sequence[str], feature_names: Sequence[str]) -> FitResult:
    """Fit on a stratified training share and score on the held-out share (``labels`` are class indices)."""
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.inspection import permutation_importance

    rng = np.random.default_rng(SEED)
    held: list[int] = []
    for index in range(len(classes)):
        members = np.flatnonzero(labels == index)
        rng.shuffle(members)
        take = max(1, round(HELD_OUT_FRACTION * len(members)))
        held.extend(int(m) for m in members[:take])
    test = np.zeros(len(labels), dtype=bool)
    test[held] = True
    train_x, train_y = features[~test], labels[~test]
    # The rarest training class needs enough examples for more than one leaf.
    smallest_class = int(np.bincount(train_y).min())
    model = HistGradientBoostingClassifier(
        max_iter=MAX_ITER,
        learning_rate=LEARNING_RATE,
        min_samples_leaf=max(1, min(20, len(train_y) // 10, smallest_class // 3)),
        early_stopping=False,
        random_state=SEED,
    )
    model.fit(train_x, train_y)
    predicted = model.predict(features[test])
    truth = labels[test]
    confusion = np.zeros((len(classes), len(classes)), dtype=int)
    for t, p in zip(truth, predicted, strict=True):
        confusion[int(t), int(p)] += 1
    accuracy = float(np.mean(predicted == truth)) if truth.size else 0.0
    result = permutation_importance(model, features[test], truth, n_repeats=10, random_state=SEED)
    raw = np.clip(np.asarray(result.importances_mean, dtype=float), 0, None)
    total = float(raw.sum())
    shares = raw / total if total > 0 else raw
    importance = sorted(
        (
            FeatureImportance(feature=name, importance=round(float(v), 4))
            for name, v in zip(feature_names, shares, strict=True)
        ),
        key=lambda f: (-f.importance, f.feature),
    )
    return FitResult(
        model=model,
        held_out=int(truth.size),
        confusion=confusion.tolist(),
        accuracy=round(accuracy, 6),
        importance=importance,
    )


def save(model: Any, path: Path) -> tuple[int, str]:
    """Write ``model`` in the skops format; return its size and SHA-256."""
    import skops.io as sio

    sio.dump(model, path)
    data = path.read_bytes()
    return len(data), hashlib.sha256(data).hexdigest()


def load(path: Path, sha256: str) -> Any:
    """Load a classifier file written by :func:`save`: SHA-256 checked, skops only, trusted types only."""
    import skops.io as sio

    try:
        data = path.read_bytes()
    except OSError as exc:
        raise BiaError(ErrorCode.MODEL_UNAVAILABLE, f"Classifier file {path} cannot be read: {exc}") from exc
    if hashlib.sha256(data).hexdigest() != sha256:
        raise BiaError(
            ErrorCode.MODEL_INVALID,
            f"Classifier file {path.name} does not match the SHA-256 recorded at training.",
            recovery="Train the classifier again.",
        )
    if not zipfile.is_zipfile(path):
        raise BiaError(
            ErrorCode.MODEL_INVALID,
            f"{path.name} is not a skops classifier file; pickle and other formats are refused.",
            recovery="Only classifiers trained by this product (skops format) can be loaded.",
        )
    untrusted = set(sio.get_untrusted_types(file=path))
    unknown = sorted(untrusted - TRUSTED_TYPES)
    if unknown:
        raise BiaError(
            ErrorCode.MODEL_INVALID,
            f"Classifier file {path.name} contains untrusted types: {', '.join(unknown)}.",
        )
    return sio.load(path, trusted=sorted(untrusted))


def predict(model: Any, features: np.ndarray) -> np.ndarray:
    return np.asarray(model.predict(features), dtype=int)


def needs_image(names: Sequence[str]) -> bool:
    """Whether ``names`` include a descriptor computed from the label image and the raw analysis plane."""
    return any(name in IMAGE_DESCRIPTORS for name in names)


def feature_matrix(
    table: Any,
    names: Sequence[str],
    *,
    rows: Sequence[int] | None = None,
    labels: np.ndarray | None = None,
    plane: np.ndarray | None = None,
) -> np.ndarray:
    """Feature rows of a run's objects (NaN stays NaN; histogram gradient boosting handles it).

    ``table`` is the run's whole measurement table: the ``*_to_median`` descriptors
    use the medians of all its objects. ``rows`` picks the objects by label in that
    order (default: every row of ``table``). Image descriptors need the run's label
    image ``labels`` and the raw analysis plane ``plane`` it was measured on.
    """
    picked = table if rows is None else table.set_index("label", drop=False).loc[list(rows)]
    columns: list[np.ndarray] = []
    image: dict[str, np.ndarray] = {}
    if needs_image(names):
        if labels is None or plane is None:
            raise ValueError("image descriptors need the label image and the analysis plane")
        image = _image_descriptors(picked, labels, plane)
    for name in names:
        if name in IMAGE_DESCRIPTORS:
            columns.append(image[name])
        elif name in TABLE_DESCRIPTORS:
            columns.append(_table_descriptor(name, table, picked))
        else:
            columns.append(picked[name].to_numpy(dtype=np.float64))
    if not columns:
        return np.zeros((len(picked), 0), dtype=np.float64)
    return np.column_stack(columns).astype(np.float64, copy=False)


def _ratio(numerator: np.ndarray, denominator: np.ndarray | float) -> np.ndarray:
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.asarray(numerator, dtype=np.float64) / denominator
    return np.where(np.isfinite(out), out, np.nan)


def _table_descriptor(name: str, table: Any, picked: Any) -> np.ndarray:
    if name == "extent":
        box = (picked["bbox_max_x_px"] - picked["bbox_min_x_px"]) * (picked["bbox_max_y_px"] - picked["bbox_min_y_px"])
        return _ratio(picked["area_px"].to_numpy(), box.to_numpy(dtype=np.float64))
    column = {"area_to_median": "area_px", "intensity_to_median": "mean_intensity"}[name]
    median = float(np.nanmedian(table[column].to_numpy(dtype=np.float64))) if len(table) else float("nan")
    return _ratio(picked[column].to_numpy(), median if median > 0 else float("nan"))


def _image_descriptors(picked: Any, labels: np.ndarray, plane: np.ndarray) -> dict[str, np.ndarray]:
    """Per-object shape and intensity descriptors measured in a padded crop around each bounding box."""
    from scipy import ndimage as ndi
    from skimage.morphology import convex_hull_image

    if labels.shape != plane.shape:
        raise ValueError("the label image and the analysis plane differ in shape")
    out = {name: np.full(len(picked), np.nan) for name in IMAGE_DESCRIPTORS}
    height, width = labels.shape
    boxes = picked[["label", "bbox_min_y_px", "bbox_max_y_px", "bbox_min_x_px", "bbox_max_x_px"]].to_numpy(np.int64)
    for i, (label, y0, y1, x0, x1) in enumerate(boxes):
        y0, x0 = max(0, int(y0) - 3), max(0, int(x0) - 3)
        y1, x1 = min(height, int(y1) + 3), min(width, int(x1) + 3)
        crop = labels[y0:y1, x0:x1]
        obj = crop == label
        area = int(obj.sum())
        if area == 0:
            continue
        radius = math.sqrt(area / math.pi)
        inscribed = float(ndi.distance_transform_edt(np.pad(obj, 1)).max())
        hull = convex_hull_image(obj) | obj
        defect = hull & ~obj
        depth = float(ndi.distance_transform_edt(np.pad(hull, 1))[1:-1, 1:-1][defect].max()) if defect.any() else 0.0
        values = plane[y0:y1, x0:x1].astype(np.float64)
        inside = values[obj]
        mean = float(inside.mean())
        rim = obj & ~ndi.binary_erosion(obj)
        ring = ndi.binary_dilation(obj, iterations=2) & ~obj & (crop == 0)
        ring_mean = float(values[ring].mean()) if ring.any() else float("nan")
        out["inscribed_ratio"][i] = inscribed / radius
        out["concavity_depth"][i] = depth / (2.0 * radius)
        if mean > 0:
            out["intensity_cv"][i] = float(inside.std()) / mean
            out["rim_ratio"][i] = float(values[rim].mean()) / mean
        if ring_mean > 0:
            out["contrast_ratio"][i] = mean / ring_mean
    return out


def versions() -> tuple[str, str]:
    from importlib.metadata import version

    return version("scikit-learn"), version("skops")
