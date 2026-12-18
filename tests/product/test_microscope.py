"""Vendor microscope readers (task_0014, ``sources.microscope``) on the F5 samples.

The samples are real files (``bia fixtures fetch f5``); point
``BIA_TEST_F5_HOME`` at the BIA home that holds them (``<home>/data/f5``).
Without it the reader tests are skipped. Every check runs in a subprocess: the
Bio-Formats JVM can start only once per process, and the missing-Java check
needs a process whose environment has no Java at all.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from bioimage_agent.sources.microscope import find_java_home

F5_HOME = os.environ.get("BIA_TEST_F5_HOME")
SRC = Path(__file__).resolve().parents[2] / "src"

SAMPLES: dict[str, dict[str, Any]] = {
    "czi": {
        "ref": "file:f5/vendor/czi/Plate1-Blue-A-02-Scene-1-P2-E1-01.czi",
        "tczyx": [1, 3, 21],
        "channels": ["TagYFP", "mRFP1.2", "TL DIC"],
        "pixel": 0.2048,
        "z": 0.35,
        "well": "E01",
    },
    "nd2": {
        "ref": "file:f5/vendor/nd2/MeOh_high_fluo_003.nd2",
        "tczyx": [13, 1, 1],
        "channels": ["pdt-405"],
        "pixel": 0.37,
        "z": None,
    },
    "lif": {
        "ref": "file:f5/vendor/lif/PR2729_frameOrderCombinedScanTypes.lif",
        "tczyx": [2, 2, 3],
        "channels": ["Green", "Red"],
        "pixel": 3.968,
        "z": 6.228,
    },
    "oir": {
        "ref": "file:f5/vendor/oir/amy slice z stack_0001.oir",
        "tczyx": [32, 1, 1],
        "channels": ["CH3"],
        "pixel": 1.243,
        "z": None,
    },
    "vsi": {
        "ref": "file:f5/vendor/vsi/metadataTest_01.vsi",
        "tczyx": [5, 2, 18],
        "channels": None,
        "pixel": 0.065,
        "z": 0.2,
    },
}

_OPEN = """
import json, sys
from bioimage_agent.domain.errors import BiaError
from bioimage_agent.settings import Settings
from bioimage_agent.sources import resolve_source
settings = Settings(home=sys.argv[1])
out = {}
for ref in sys.argv[2:]:
    try:
        source = resolve_source(ref, settings)
        md = source.metadata()
        out[ref] = {
            "tczyx": [md.size_t, md.size_c, md.size_z],
            "channels": [c.name for c in md.channels],
            "pixel": md.pixel_size.x if md.pixel_size else None,
            "z": md.pixel_size.z if md.pixel_size else None,
            "well": md.well,
            "reader": md.reader,
            "format": md.format,
        }
    except BiaError as exc:
        out[ref] = {"error": exc.code.value, "message": exc.message, "recovery": exc.recovery}
print("RESULT" + json.dumps(out))
"""


def _run(home: Path, refs: list[str], env: dict[str, str]) -> dict[str, Any]:
    proc = subprocess.run(
        [sys.executable, "-c", _OPEN, str(home), *refs],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=600,
        check=False,
    )
    line = next((ln for ln in proc.stdout.splitlines() if ln.startswith("RESULT")), None)
    assert line is not None, proc.stdout + proc.stderr
    data: dict[str, Any] = json.loads(line[len("RESULT") :])
    return data


def _base_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("BIA_")}
    env["PYTHONPATH"] = str(SRC)
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _f5_home() -> Path:
    if not F5_HOME or not (Path(F5_HOME) / "data" / "f5" / "vendor").is_dir():
        pytest.skip("F5 samples absent: run `bia fixtures fetch f5` and set BIA_TEST_F5_HOME")
    return Path(F5_HOME)


def test_every_vendor_format_opens_with_channels_pixel_size_and_z() -> None:
    home = _f5_home()
    if find_java_home() is None:
        pytest.skip("no Java runtime for the Bio-Formats readers (OIR, VSI)")
    result = _run(home, [s["ref"] for s in SAMPLES.values()], _base_env())
    for fmt, expected in SAMPLES.items():
        got = result[expected["ref"]]
        assert "error" not in got, (fmt, got)
        assert got["format"] == fmt
        assert got["tczyx"] == expected["tczyx"], fmt
        if expected["channels"] is not None:
            assert got["channels"] == expected["channels"], fmt
        assert got["pixel"] == pytest.approx(expected["pixel"], rel=1e-3), fmt
        if expected["z"] is None:
            assert got["z"] is None, fmt
        else:
            assert got["z"] == pytest.approx(expected["z"], rel=1e-3), fmt
        if "well" in expected:
            assert got["well"] == expected["well"]
        assert got["reader"], fmt
    assert "Bio-Formats 8.5.0" in result[SAMPLES["oir"]["ref"]]["reader"]
    assert result[SAMPLES["czi"]["ref"]]["reader"].startswith("bioio-czi")


def _path_without_java(path: str) -> str:
    kept = []
    for entry in path.split(os.pathsep):
        if entry and shutil.which("java", path=entry) is None and "java" not in entry.lower():
            kept.append(entry)
    return os.pathsep.join(kept)


def test_missing_java_is_reader_unavailable_and_other_formats_continue(tmp_path: Path) -> None:
    home = Path(F5_HOME) if F5_HOME and (Path(F5_HOME) / "data" / "f5").is_dir() else tmp_path / "home"
    fake = home / "data" / "nojava"
    fake.mkdir(parents=True, exist_ok=True)
    (fake / "sample.oir").write_bytes(b"not read: Java is checked first")
    env = _base_env()
    env.pop("JAVA_HOME", None)
    env["PATH"] = _path_without_java(env.get("PATH", ""))
    assert find_java_home(env) is None
    refs = ["file:nojava/sample.oir"]
    native = [s["ref"] for f, s in SAMPLES.items() if f in ("czi", "nd2", "lif")]
    have_native = all((home / "data" / ref.removeprefix("file:")).is_file() for ref in native)
    if have_native:
        refs += native
    result = _run(home, refs, env)
    oir = result["file:nojava/sample.oir"]
    assert oir["error"] == "READER_UNAVAILABLE"
    if importlib.util.find_spec("bioio_bioformats") is None:
        # Without the `microscope` extra (CI's test job) the reader itself is reported missing.
        assert "not installed" in oir["message"]
    else:
        assert "Java" in oir["message"] and "JAVA_HOME" in (oir["recovery"] or "")
    if have_native:
        for ref in native:
            assert "error" not in result[ref], result[ref]
            assert result[ref]["tczyx"][1] >= 1
