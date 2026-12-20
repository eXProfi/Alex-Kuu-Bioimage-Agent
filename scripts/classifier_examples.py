"""Build the object-classifier example sets of task_0015 from BBBC039 ground truth.

Three steps, each reproducible from committed inputs::

    python scripts/classifier_examples.py pin [--save <data_root>]
    bia fixtures fetch f3b && bia fixtures fetch f3h             # verifies or downloads every pinned file
    bia eval --gt f3b --engine cellpose --segment-missing      # Cellpose runs with default parameters
    bia eval --gt f3h --engine cellpose --segment-missing
    python scripts/classifier_examples.py build EVAL_ID OUT.csv  # once per set (BIA_HOME as above)
    python scripts/classifier_examples.py cv BUILDING.csv [--log cv.jsonl]

``pin`` reads the BBBC039 split lists from ``metadata.zip`` and writes the pin
files of the building set ``f3b`` (every name of ``training.txt`` and
``validation.txt`` plus names 1-10 of ``test.txt``) and the held-out set ``f3h``
(names 11-50 of ``test.txt``) into ``src/bioimage_agent/groundtruth/``. Members
are read with the product's HTTP range reader, TLS verified by the system trust
store.

``build`` labels every object of the Cellpose runs of an evaluation from the
ground truth and writes the selected examples as ``run_id,label,class,image``:

* ``merged``: the object covers at least two ground-truth nuclei by at least 50 %
  of each nucleus's area (checked first);
* ``single``: otherwise, one ground-truth nucleus has IoU >= 0.5 with it;
* ``fragment``: neither.

Selection rule (``SELECTION_RULE``), applied per image to both sets: every
``merged`` and ``fragment`` object, plus ``min(singles, 2 x (merged + fragment))``
``single`` objects drawn without replacement with a generator seeded by the
first 8 bytes of SHA-256(``"0:<image name>"``). The share of ``single`` is
therefore at most 2/3.

``cv`` scores classifier configurations by image-grouped cross-validation on the
building CSV only: ``StratifiedGroupKFold`` with 5 folds, repeated with seeds
0-9 (50 folds); the score is the mean accuracy +- the standard error over the
folds. Features come from the product's own feature path, so the CSV's runs must
be in the store ``BIA_HOME`` points to. The declared choice: the best mean; among
configurations within one standard error of it, the one with the fewest changes
to the baseline classifier (configuration ``production``: the classifier when the selection
started, pinned in ``BASELINE_FEATURES`` and ``BASELINE_BOOSTING``). ``--only "current production
code"`` scores the classifier as the product defines it now, to check that it equals the choice.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import ssl
import sys
import time
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
PIN_DIR = ROOT / "src" / "bioimage_agent" / "groundtruth"
BASE = "https://data.broadinstitute.org/bbbc/BBBC039"
CLASSES = ("single", "merged", "fragment")
SINGLE_PER_ERROR = 2
SELECTION_RULE = (
    "Per image: every merged and fragment object, plus min(singles, 2 x (merged + fragment)) single objects "
    "drawn without replacement (numpy default_rng seeded by the first 8 bytes of SHA-256('0:<image name>'))."
)
COMMON = {
    "schema": "bia.groundtruth/1",
    "description": "U2OS nuclei, Hoechst, fluorescence, 520 x 696 px 16-bit TIFF with manually annotated instance "
    "masks (sample of the BBBC022 chemical screen)",
    "licence": "CC0 1.0 (BBBC039 page: 'Copyright: CC0')",
    "citation": "We used image set BBBC039v1 Caicedo et al. 2018, available from the Broad Bioimage Benchmark "
    "Collection [Ljosa et al., Nature Methods, 2012].",
    "page": "https://bbbc.broadinstitute.org/BBBC039",
    "image_archive": f"{BASE}/images.zip",
    "mask_archive": f"{BASE}/masks.zip",
}
MASK_ENCODING = (
    "PNG; red channel holds small non-zero values so that touching nuclei differ; instances are the "
    "8-connected components of equal non-zero value"
)
SETS = {
    "f3b": {
        "file": "f3b_bbbc039.json",
        "name": "BBBC039 v1 nuclei, classifier building set (160 images)",
        "selection": "Every file name of metadata/training.txt and metadata/validation.txt, then file names 1 to 10 "
        f"of metadata/test.txt (the f3 images), in {BASE}/metadata.zip. Building pool of the task_0015 object "
        "classifier: example selection and model selection only",
    },
    "f3h": {
        "file": "f3h_bbbc039.json",
        "name": "BBBC039 v1 nuclei, classifier held-out set (40 images)",
        "selection": f"File names 11 to 50 of metadata/test.txt in {BASE}/metadata.zip (11 to 30 are the b20 "
        "images). Held-out pool of the task_0015 object classifier: used once, for its final evaluation",
    },
}


# ------------------------------------------------------------------------------------------------ pin


@contextmanager
def _archive(client: Any, url: str) -> Iterator[zipfile.ZipFile]:
    from bioimage_agent.groundtruth import _RangeFile  # the product's verified range reader

    with zipfile.ZipFile(io.BufferedReader(_RangeFile(client, url), 2 * 1024 * 1024)) as bundle:
        yield bundle


def _names(bundle: zipfile.ZipFile, member: str) -> list[str]:
    lines = bundle.read(member).decode("ascii").split()
    return [Path(line).stem for line in lines]


def pin(save: Path | None) -> None:
    import httpx
    import truststore

    context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    with httpx.Client(verify=context, timeout=60.0, follow_redirects=False) as client:
        with _archive(client, f"{BASE}/metadata.zip") as meta:
            test = _names(meta, "metadata/test.txt")
            training = _names(meta, "metadata/training.txt")
            validation = _names(meta, "metadata/validation.txt")
        print(f"metadata: training {len(training)}, validation {len(validation)}, test {len(test)}")
        members = {"f3b": [*training, *validation, *test[:10]], "f3h": test[10:50]}
        entries: dict[str, dict[str, Any]] = {}
        for kind, archive, suffix in (("image", "images.zip", ".tif"), ("mask", "masks.zip", ".png")):
            with _archive(client, f"{BASE}/{archive}") as bundle:
                for set_id, names in members.items():
                    for index, name in enumerate(names, start=1):
                        member = f"{kind}s/{name}{suffix}"
                        data = bundle.read(member)
                        entry = entries.setdefault(name, {"name": name})
                        entry[f"{kind}_member"] = member
                        entry[f"{kind}_bytes"] = len(data)
                        entry[f"{kind}_sha256"] = hashlib.sha256(data).hexdigest()
                        if save is not None:  # the data-root layout; bia fixtures fetch then verifies it
                            folder = save / set_id / ("images" if kind == "image" else "ground_truth")
                            folder.mkdir(parents=True, exist_ok=True)
                            (folder / f"{name}{suffix}").write_bytes(data)
                        print(f"{set_id} {kind} {index}/{len(names)} {name}", flush=True)
    for set_id, names in members.items():
        spec = SETS[set_id]
        document = {
            "schema": COMMON["schema"],
            "id": set_id,
            "name": spec["name"],
            **{k: v for k, v in COMMON.items() if k != "schema"},
            "directory": set_id,
            "selection": spec["selection"],
            "mask_encoding": MASK_ENCODING,
            "pixel_size_um": None,
            "items": [entries[name] for name in names],
        }
        path = PIN_DIR / spec["file"]
        path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {path.relative_to(ROOT).as_posix()} ({len(names)} items)")


# ------------------------------------------------------------------------------------------------ build


def _app() -> Any:
    from bioimage_agent.app import build_app
    from bioimage_agent.settings import Settings

    return build_app(Settings(), start_worker=False)


def label_objects(truth: np.ndarray, labels: np.ndarray) -> dict[int, str]:
    """Class of every predicted object from the ground-truth instance mask (rules in the module notes)."""
    pred_ids, pred_index = np.unique(labels, return_inverse=True)
    gt_ids, gt_index = np.unique(truth, return_inverse=True)
    joint = np.zeros((len(pred_ids), len(gt_ids)), dtype=np.int64)
    np.add.at(joint, (pred_index.ravel(), gt_index.ravel()), 1)
    pred_area = joint.sum(axis=1)
    gt_area = joint.sum(axis=0)
    out: dict[int, str] = {}
    for row, pred in enumerate(pred_ids):
        if pred == 0:
            continue
        found = "fragment"
        overlaps = [(col, int(joint[row, col])) for col in np.flatnonzero(joint[row]) if gt_ids[col] != 0]
        covered = sum(1 for col, inter in overlaps if inter >= 0.5 * gt_area[col])
        best_iou = max((inter / (pred_area[row] + gt_area[col] - inter) for col, inter in overlaps), default=0.0)
        if covered >= 2:
            found = "merged"
        elif best_iou >= 0.5:
            found = "single"
        out[int(pred)] = found
    return out


def select(image: str, classes: dict[int, str]) -> list[tuple[int, str]]:
    """The selection rule (``SELECTION_RULE``) for one image: ``(label, class)`` in label order."""
    errors = [label for label, name in classes.items() if name != "single"]
    singles = sorted(label for label, name in classes.items() if name == "single")
    seed = int.from_bytes(hashlib.sha256(f"0:{image}".encode()).digest()[:8], "big")
    take = min(len(singles), SINGLE_PER_ERROR * len(errors))
    picked = set(np.random.default_rng(seed).choice(singles, size=take, replace=False).tolist()) if take else set()
    return [(label, classes[label]) for label in sorted(classes) if label in picked or label in errors]


def build(eval_id: str, out: Path) -> None:
    from bioimage_agent import groundtruth

    app = _app()
    try:
        report = app.get_evaluation(eval_id)
        gt = groundtruth.load_set(report.ground_truth)
        items = {item.name: item for item in gt.items}
        runs = {i.image: i.run_id for i in report.images if i.engine == "cellpose"}
        if sorted(runs) != sorted(items):
            raise SystemExit(f"{eval_id} has Cellpose runs for {len(runs)} of the {len(items)} images of {gt.id}")
        rows: list[tuple[str, int, str, str]] = []
        totals = dict.fromkeys(CLASSES, 0)
        for item in gt.items:  # pin order
            _, mask_path = groundtruth.verify_item(gt, item, app.settings)
            truth = groundtruth.read_mask(mask_path)
            labels = np.load(io.BytesIO(app.labels_npy(runs[item.name])), allow_pickle=False)
            classes = label_objects(truth, labels)
            for name in classes.values():
                totals[name] += 1
            rows += [(runs[item.name], label, name, item.name) for label, name in select(item.name, classes)]
    finally:
        app.close()
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(("run_id", "label", "class", "image"))
        writer.writerows(rows)
    picked = {name: sum(1 for r in rows if r[2] == name) for name in CLASSES}
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    print(f"{gt.id}: {len(items)} images; detected objects {totals}")
    print(f"selected {len(rows)}: {picked}; single share {picked['single'] / max(1, len(rows)):.4f}")
    print(f"{out.name}: {out.stat().st_size} bytes, sha256 {digest}")


# ------------------------------------------------------------------------------------------------ cv


# The production classifier when the 2026-12-20 selection started (``production`` below): 21 features,
# 100 iterations at learning rate 0.05 and the support-based leaf size of ``classifier.build_model``.
BASELINE_FEATURES: tuple[str, ...] = (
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
    "area_to_median",
    "intensity_to_median",
    "extent",
    "inscribed_ratio",
    "concavity_depth",
    "intensity_cv",
    "rim_ratio",
    "contrast_ratio",
)
BASELINE_BOOSTING = {"max_iter": 100, "learning_rate": 0.05}
# Image descriptors added to the product as candidates during the selection.
CANDIDATES: tuple[str, ...] = (
    "opening_loss",
    "opened_parts",
    "defect_count",
    "peak_count",
    "bright_spot_ratio",
    "neighbour_contact",
    "protrusion_ratio",
    "opening_loss_wide",
    "protrusion_ratio_wide",
    "protrusion_count",
    "dim_share",
)
CURRENT = "current production code"


def configurations() -> dict[str, dict[str, Any]]:
    """Configurations scored by ``cv``: overrides of the baseline classifier (empty = baseline).

    ``current production code`` (scored only when named with ``--only``) is the classifier as
    ``classifier.build_model`` and ``classifier.DEFAULT_FEATURES`` define it now.
    """
    from bioimage_agent import classifier

    measurement = list(classifier.MEASUREMENT_FEATURES)
    table = [*measurement, *classifier.TABLE_DESCRIPTORS]
    default = list(BASELINE_FEATURES)
    added = {f"+ {name}": {"features": [*default, name]} for name in CANDIDATES}
    shape = ["opening_loss", "opened_parts", "defect_count"]
    four = [*default, "opening_loss", "protrusion_ratio", "defect_count", "neighbour_contact"]
    every = [*default, *CANDIDATES]
    variants: dict[str, dict[str, Any]] = {
        "": {},
        ", 200 iterations": {"max_iter": 200},
        ", leaf 40": {"min_samples_leaf": 40},
        ", learning rate 0.1": {"learning_rate": 0.1},
    }
    return {
        "production": {},
        **added,
        "+ opening and concavity candidates": {"features": [*default, *shape]},
        "+ intensity candidates": {"features": [*default, "peak_count", "bright_spot_ratio"]},
        "+ every candidate": {"features": every},
        "+ neighbour contact and opening candidates": {"features": [*default, "neighbour_contact", *shape]},
        "+ opening_loss, defect_count": {"features": [*default, "opening_loss", "defect_count"]},
        "+ opening_loss, opening_loss_wide, protrusion_ratio": {
            "features": [*default, "opening_loss", "opening_loss_wide", "protrusion_ratio"]
        },
        "+ protrusion_ratio, protrusion_ratio_wide": {
            "features": [*default, "protrusion_ratio", "protrusion_ratio_wide"]
        },
        "+ protrusion_ratio, protrusion_count": {"features": [*default, "protrusion_ratio", "protrusion_count"]},
        "+ protrusion_ratio, dim_share": {"features": [*default, "protrusion_ratio", "dim_share"]},
        "+ protrusion_ratio, opening_loss": {"features": [*default, "protrusion_ratio", "opening_loss"]},
        "+ protrusion_ratio, defect_count": {"features": [*default, "protrusion_ratio", "defect_count"]},
        "+ protrusion and opening family": {
            "features": [
                *default,
                "opening_loss",
                "opening_loss_wide",
                "protrusion_ratio",
                "protrusion_ratio_wide",
                "protrusion_count",
            ]
        },
        **{f"+ four candidates{suffix}": {"features": four, **extra} for suffix, extra in variants.items()},
        **{f"+ every candidate{suffix}": {"features": every, **extra} for suffix, extra in variants.items() if extra},
        "+ four candidates, protrusion_count": {"features": [*four, "protrusion_count"]},
        "+ four candidates, dim_share": {"features": [*four, "dim_share"]},
        "measurement features only": {"features": measurement},
        "measurement and table descriptors": {"features": table},
        "learning rate 0.1": {"learning_rate": 0.1},
        "200 iterations": {"max_iter": 200},
        "300 iterations": {"max_iter": 300},
        "200 iterations, learning rate 0.1": {"max_iter": 200, "learning_rate": 0.1},
        "leaf 10": {"min_samples_leaf": 10},
        "leaf 40": {"min_samples_leaf": 40},
        "max depth 4": {"max_depth": 4},
        "L2 1.0": {"l2_regularization": 1.0},
        "balanced class weights": {"class_weight": "balanced"},
        "max leaf nodes 15": {"max_leaf_nodes": 15},
    }


def changes(overrides: dict[str, Any]) -> int:
    """Changes to the baseline classifier: features added or removed plus boosting settings changed."""
    features = set(overrides.get("features", BASELINE_FEATURES))
    return len(features ^ set(BASELINE_FEATURES)) + sum(1 for k in overrides if k != "features")


def _model(train_y: np.ndarray, overrides: dict[str, Any] | None) -> Any:
    """The classifier of a configuration; ``None`` is the current production code unchanged."""
    from bioimage_agent import classifier

    model = classifier.build_model(train_y)
    if overrides is None:
        return model
    params = {**BASELINE_BOOSTING, **{k: v for k, v in overrides.items() if k != "features"}}
    return model.set_params(**params)


def cv(examples: Path, log: Path | None, only: list[str] | None) -> None:
    from sklearn.model_selection import StratifiedGroupKFold

    from bioimage_agent import classifier

    with examples.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    y = np.asarray([CLASSES.index(r["class"]) for r in rows])
    groups = np.asarray([r["run_id"] for r in rows])
    names = [*classifier.MEASUREMENT_FEATURES, *classifier.DESCRIPTORS]
    app = _app()
    try:  # the product's feature path, as App.train_classifier computes it
        blocks = []
        for run_id in dict.fromkeys(groups.tolist()):
            labels = [int(r["label"]) for r in rows if r["run_id"] == run_id]
            blocks.append(app._classifier_features(app.get_run(run_id), app._table(run_id), names, rows=labels))
    finally:
        app.close()
    order = {run_id: i for i, run_id in enumerate(dict.fromkeys(groups.tolist()))}
    if list(groups) != sorted(groups, key=order.__getitem__):
        raise SystemExit("the CSV rows must be grouped by run")
    x_all = np.concatenate(blocks)
    print(f"{len(rows)} examples, {len(order)} images, classes {np.bincount(y, minlength=3).tolist()}")
    print(f"majority baseline {np.bincount(y).max() / len(y):.4f}")
    results = []
    items: list[tuple[str, dict[str, Any] | None]] = list(configurations().items())
    if only and CURRENT in only:
        items.append((CURRENT, None))
    for name, overrides in items:
        if only and name not in only:
            continue
        features = classifier.DEFAULT_FEATURES if overrides is None else overrides.get("features", BASELINE_FEATURES)
        columns = [names.index(f) for f in features]
        x = x_all[:, columns]
        scores = []
        started = time.perf_counter()
        for repeat in range(10):
            folds = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=repeat)
            for train, test in folds.split(x, y, groups):
                model = _model(y[train], overrides).fit(x[train], y[train])
                scores.append(float(np.mean(model.predict(x[test]) == y[test])))
        mean, se = float(np.mean(scores)), float(np.std(scores, ddof=1) / np.sqrt(len(scores)))
        entry = {
            "configuration": name,
            "overrides": overrides,
            "changes": None if overrides is None else changes(overrides),
            "mean": round(mean, 4),
            "se": round(se, 4),
        }
        if overrides is not None:
            results.append(entry)
        print(f"{mean:.4f} +- {se:.4f}  {name}  ({time.perf_counter() - started:.0f} s)", flush=True)
        if log is not None:
            with log.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry) + "\n")
    if not results:
        return
    best = max(results, key=lambda r: r["mean"])
    print(f"best: {best['configuration']} {best['mean']:.4f} +- {best['se']:.4f}")
    # The declared rule: within one standard error of the best, the fewest changes to the baseline
    # (features added or removed plus boosting settings changed); a tie goes to the higher mean.
    close = [r for r in results if r["mean"] >= best["mean"] - best["se"]]
    chosen = min(close, key=lambda r: (changes(r["overrides"]), -r["mean"]))
    print(f"chosen: {chosen['configuration']} {chosen['mean']:.4f} +- {chosen['se']:.4f}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p_pin = sub.add_parser("pin", help="write the f3b and f3h pin files (network)")
    p_pin.add_argument("--save", type=Path, help="also write the files under this data root (fetch verifies them)")
    p_build = sub.add_parser("build", help="label and select the examples of an evaluation's runs")
    p_build.add_argument("eval_id")
    p_build.add_argument("out", type=Path)
    p_cv = sub.add_parser("cv", help="image-grouped cross-validation on the building CSV")
    p_cv.add_argument("examples", type=Path)
    p_cv.add_argument("--log", type=Path)
    p_cv.add_argument("--only", action="append", help="score only this configuration (repeatable)")
    args = parser.parse_args()
    if args.command == "pin":
        pin(args.save)
    elif args.command == "build":
        build(args.eval_id, args.out)
    else:
        cv(args.examples, args.log, args.only)
    sys.stdout.flush()


if __name__ == "__main__":
    main()
