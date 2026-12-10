"""qc: each rule fires on a constructed case and nowhere else; boxes are level-0 pixels."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from skimage.draw import disk, rectangle

from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.measure import measure
from bioimage_agent.qc import FLAG_ORDER, object_flags, qc_findings

BACKGROUND = 100
BRIGHT = 1000
FAINT = 112

NORMAL = [1, 2, 3, 4, 5, 6]
TINY = 7
SPLIT = (8, 9)
MERGED = 10
BORDER = 11
DIM = 12


def _scene() -> tuple[np.ndarray, np.ndarray]:
    labels = np.zeros((200, 240), dtype=np.uint16)
    for label, center in zip(NORMAL, [(30, 30), (30, 70), (30, 110), (70, 30), (70, 70), (70, 110)], strict=True):
        labels[disk(center, 8, shape=labels.shape)] = label
    labels[disk((110, 30), 2, shape=labels.shape)] = TINY
    # One round nucleus cut into two halves: an over-split candidate.
    rr, cc = disk((110, 80), 8, shape=labels.shape)
    labels[rr, cc] = np.where(cc < 80, SPLIT[0], SPLIT[1])
    # Two large disks joined by a thin bar: an under-merge candidate.
    labels[disk((160, 40), 12, shape=labels.shape)] = MERGED
    labels[disk((160, 80), 12, shape=labels.shape)] = MERGED
    labels[rectangle((159, 40), end=(160, 80), shape=labels.shape)] = MERGED
    labels[disk((100, 239), 8, shape=labels.shape)] = BORDER
    labels[disk((150, 170), 8, shape=labels.shape)] = DIM

    intensity = np.full(labels.shape, BACKGROUND, dtype=np.uint16)
    intensity[labels > 0] = BRIGHT
    intensity[labels == DIM] = FAINT
    return labels, intensity


def _by_flag(findings):
    out: dict[str, list[list[int]]] = {}
    for f in findings:
        out.setdefault(f.flag, []).append(f.labels)
    return out


def test_each_rule_fires_on_its_case():
    labels, intensity = _scene()
    table = measure(labels, intensity, None)
    findings = qc_findings(labels, table, downsample=1.0, intensity=intensity)
    flags = _by_flag(findings)

    assert flags["over_split_candidate"] == [list(SPLIT)]
    assert flags["under_merge_candidate"] == [[MERGED]]
    assert flags["tiny"] == [[TINY]]
    assert flags["low_contrast"] == [[DIM]]
    assert flags["border"] == [[BORDER]]
    assert set(flags) == set(FLAG_ORDER)

    severities = {f.flag: f.severity for f in findings}
    assert severities["border"] == "info"
    assert {severities[f] for f in FLAG_ORDER if f != "border"} == {"warning"}
    for finding in findings:
        assert finding.message.endswith(".")
        assert finding.suggestion.endswith(".")
    split = next(f for f in findings if f.flag == "over_split_candidate")
    assert "#8, #9" in split.message


def test_findings_are_ordered_by_flag_then_label():
    labels, intensity = _scene()
    findings = qc_findings(labels, measure(labels, intensity, None), downsample=1.0, intensity=intensity)
    order = [(FLAG_ORDER.index(f.flag), f.labels[0]) for f in findings]
    assert order == sorted(order)


def test_low_contrast_needs_the_intensity_plane():
    labels, intensity = _scene()
    findings = qc_findings(labels, measure(labels, intensity, None), downsample=1.0)
    assert "low_contrast" not in {f.flag for f in findings}


def test_bbox_is_scaled_to_level0():
    labels, intensity = _scene()
    table = measure(labels, intensity, None)
    findings = qc_findings(labels, table, downsample=2.0, intensity=intensity)
    tiny = next(f for f in findings if f.flag == "tiny")
    row = table.set_index("label").loc[TINY]
    expected = tuple(2.0 * row[c] for c in ("bbox_min_x_px", "bbox_min_y_px", "bbox_max_x_px", "bbox_max_y_px"))
    assert tiny.bbox == expected

    split = next(f for f in findings if f.flag == "over_split_candidate")
    rows = table.set_index("label").loc[list(SPLIT)]
    assert split.bbox == (
        2.0 * rows["bbox_min_x_px"].min(),
        2.0 * rows["bbox_min_y_px"].min(),
        2.0 * rows["bbox_max_x_px"].max(),
        2.0 * rows["bbox_max_y_px"].max(),
    )


def test_object_flags_groups_by_label():
    labels, intensity = _scene()
    findings = qc_findings(labels, measure(labels, intensity, None), downsample=1.0, intensity=intensity)
    flags = object_flags(findings)
    assert flags[SPLIT[0]] == ["over_split_candidate"]
    assert flags[SPLIT[1]] == ["over_split_candidate"]
    assert flags[DIM] == ["low_contrast"]
    assert all(label not in flags for label in NORMAL)


def test_clean_run_and_empty_run_have_no_findings():
    labels = np.zeros((60, 60), dtype=np.uint16)
    labels[disk((15, 15), 6)] = 1
    labels[disk((15, 45), 6)] = 2
    labels[disk((45, 30), 6)] = 3
    intensity = np.where(labels > 0, BRIGHT, BACKGROUND).astype(np.uint16)
    assert qc_findings(labels, measure(labels, intensity, None), downsample=1.0, intensity=intensity) == []

    empty = np.zeros((10, 10), dtype=np.uint16)
    assert qc_findings(empty, measure(empty, empty, None), downsample=1.0) == []


@pytest.mark.parametrize(
    ("kwargs", "field"),
    [
        ({"downsample": 0.5}, "downsample"),
        ({"downsample": float("nan")}, "downsample"),
        ({"downsample": 1.0, "intensity": np.zeros((3, 3))}, "intensity"),
    ],
)
def test_invalid_arguments(kwargs, field):
    labels, intensity = _scene()
    with pytest.raises(BiaError) as err:
        qc_findings(labels, measure(labels, intensity, None), **kwargs)
    assert err.value.code is ErrorCode.INVALID_ARGUMENT
    assert err.value.field == field


def test_table_without_required_columns_is_rejected():
    labels, _ = _scene()
    with pytest.raises(BiaError) as err:
        qc_findings(labels, pd.DataFrame({"label": [1]}), downsample=1.0)
    assert err.value.code is ErrorCode.INVALID_ARGUMENT
    assert err.value.field == "table"


def _normal_disks(shape: tuple[int, int]) -> np.ndarray:
    labels = np.zeros(shape, dtype=np.uint16)
    for label, center in zip(NORMAL, [(30, 30), (30, 70), (30, 110), (70, 30), (70, 70), (70, 110)], strict=True):
        labels[disk(center, 8, shape=shape)] = label
    return labels


def test_fragment_inside_an_over_split_cluster_is_merged_not_deleted():
    """A thin middle band of a cut nucleus is tiny, but deleting it would cut a gap through the nucleus."""
    labels = _normal_disks((200, 240))
    rr, cc = disk((130, 80), 8, shape=labels.shape)
    labels[rr, cc] = np.select([cc < 79, cc < 81], [20, 21], 22)
    table = measure(labels, labels, None)
    area = table.set_index("label")["area_px"]
    assert area[21] < 0.25 * np.median(table["area_px"])  # the band alone would be a tiny finding

    findings = qc_findings(labels, table, downsample=1.0)
    assert _by_flag(findings)["over_split_candidate"] == [[20, 21, 22]]
    assert not [f for f in findings if f.action == "delete" and set(f.labels) & {20, 21, 22}]
    assert object_flags(findings)[21] == ["over_split_candidate"]


def test_chain_of_convex_pairs_that_bends_is_not_one_convex_cluster():
    """An L of three squares: each neighbouring pair is a rectangle, the whole L has solidity about 0.86."""
    labels = _normal_disks((200, 240))
    labels[100:110, 100:110] = 30
    labels[100:110, 110:120] = 31
    labels[110:120, 110:120] = 32
    findings = qc_findings(labels, measure(labels, labels, None), downsample=1.0)
    clusters = [f for f in findings if f.flag == "over_split_candidate"]
    assert [f.labels for f in clusters] == [[30, 31]]
    for finding in clusters:
        solidity = float(finding.message.rsplit("solidity ", 1)[1].rstrip(").").strip())
        assert solidity >= 0.9
