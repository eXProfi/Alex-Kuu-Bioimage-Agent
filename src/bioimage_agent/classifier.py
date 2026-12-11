"""Object classifier (task_0015): histogram gradient boosting on measurement features, ``skops`` files.

Training (:func:`fit`) holds out a stratified share of the clicked examples
(:data:`HELD_OUT_FRACTION`, at least one per class, fixed seed), fits scikit-learn's
``HistGradientBoostingClassifier`` on the rest and reports the confusion matrix,
accuracy and permutation feature importance on the held-out examples. The
evaluated model is the one stored, so the reported accuracy is the stored
model's. Fewer than :data:`~bioimage_agent.domain.types.CLASSIFIER_MIN_EXAMPLES`
examples in any class is refused with the class named.

Files. The model is written with ``skops.io.dump`` (a zip of JSON and arrays, no
pickle). :func:`load` first checks the SHA-256 recorded at training, refuses
anything that is not a skops zip (a pickle file is refused before any byte is
interpreted), and trusts only the types listed in :data:`TRUSTED_TYPES`.
"""

from __future__ import annotations

import hashlib
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from .domain.errors import BiaError, ErrorCode
from .domain.types import CLASSIFIER_MIN_EXAMPLES, FeatureImportance

DEFAULT_FEATURES: tuple[str, ...] = (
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
)
HELD_OUT_FRACTION = 0.3
SEED = 0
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
        max_iter=200,
        learning_rate=0.1,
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


def feature_matrix(table: Any, names: Sequence[str]) -> np.ndarray:
    """Feature rows of a measurements table (NaN stays NaN; histogram gradient boosting handles it)."""
    return np.asarray(table[list(names)].to_numpy(dtype=np.float64), dtype=np.float64)


def versions() -> tuple[str, str]:
    from importlib.metadata import version

    return version("scikit-learn"), version("skops")
