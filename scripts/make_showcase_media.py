"""Regenerate the README showcase media (docs/media/) from the real running product.

Three steps, each repeatable::

    python scripts/make_showcase_media.py prepare --home HOME          # populate a showcase BIA_HOME
    python scripts/make_showcase_media.py record  --home HOME --out OUT # serve it, run web/e2e/showcase.spec.ts
    python scripts/make_showcase_media.py convert --out OUT             # videos -> WebP clips, MP4 tour

``prepare`` uses only the product's own operations (``bia demo-data``, ``bia
fixtures fetch``, ``bia segment``, ``bia eval``, ``bia import-labels``, ``bia
experiment``), so every screenshot shows real runs on public data. It needs the
network once for the pinned fixture hosts (BBBC), IDR (livingobjects.ebi.ac.uk)
and the Allen Cell bucket; the F5 plate analysis takes about an hour on a CPU.
Finished steps are recorded in ``HOME/showcase_prepare.json`` and skipped on a
second call.

``record`` starts ``bia serve`` on HOME, runs the showcase spec against the
installed Chrome (``BIA_E2E_CHANNEL=chrome``, no Playwright browser download)
and stops the server. Screenshots go to ``docs/media/`` and raw videos to
``OUT/videos``.

``convert`` turns each clip video into an animated WebP (metadata stripped, waits
sped up as the spec marked them, cropped to the region the clip is about) in
``docs/media/`` and concatenates the clips into ``OUT/showcase_tour.mp4``
(H.264), which is meant for the release page, not for the repository.
``FFMPEG`` names the ffmpeg executable (default ``ffmpeg`` on PATH).

Keep HOME and OUT outside the repository. Inspect every PNG and several clip
frames before committing: no local path, user name or token may be visible.
"""

from __future__ import annotations

import argparse
import csv
import itertools
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
MEDIA = ROOT / "docs" / "media"
PORT = 8790

# The Allen Cell nuc-morph field of the README (F1-S): public OME-Zarr, streamed.
F1S = (
    "zarr:https://allencell.s3.amazonaws.com/aics/nuc-morph-dataset/hipsc_fov_nuclei_timelapse_dataset/"
    "hipsc_fov_nuclei_timelapse_data_used_for_analysis/pcna_dna_dye_fov_timelapse_dataset/20230414_01/raw.ome.zarr"
)
F4_CORRECTED = 14  # F4 images whose ground truth is imported as a manual correction (the rest stay uncorrected)

# Clips recorded by web/e2e/showcase.spec.ts, in the order of the MP4 tour.
CLIPS = (
    "clip_quick_analysis",
    "clip_deep_zoom",
    "clip_linked_views",
    "clip_plate_statistics",
    "clip_teach_model",
    "clip_mcp_agent",
    "clip_reproduce",
)
HOLD_S = 1.5  # the last frame stays on screen before a clip loops
QUALITY = 70  # libwebp quality of the animated clips


def bia(home: Path, *args: str) -> str:
    """Runs one ``bia`` command of this interpreter on HOME and returns its standard output."""
    env = {**os.environ, "BIA_HOME": str(home), "PYTHONUTF8": "1"}
    print("+ bia", " ".join(args), flush=True)
    done = subprocess.run(
        [sys.executable, "-m", "bioimage_agent", *args], env=env, text=True, capture_output=True, encoding="utf-8"
    )
    if done.returncode != 0:
        raise SystemExit(f"bia {' '.join(args)} failed ({done.returncode}):\n{done.stdout}\n{done.stderr}")
    return done.stdout


def bia_json(home: Path, *args: str) -> dict[str, Any]:
    return json.loads(bia(home, *args, "--json"))


def size_examples(home: Path, run_id: str, out: Path, per_class: int = 8) -> None:
    """Example objects of a run in three size classes (area tertiles), as clicked in the Training tab."""
    with (home / "runs" / run_id / "measurements.csv").open(encoding="utf-8") as handle:
        rows = sorted(csv.DictReader(handle), key=lambda row: float(row["area_px"]))
    third = len(rows) // 3
    lines = ["run_id,label,class"]
    groups = {"small": rows[:third], "medium": rows[third : 2 * third], "large": rows[2 * third :]}
    for name, group in groups.items():
        step = max(1, len(group) // per_class)
        lines += [f"{run_id},{row['label']},{name}" for row in group[::step][:per_class]]
    out.write_text("\n".join(lines) + "\n", "utf-8")


def prepare(home: Path) -> None:
    home.mkdir(parents=True, exist_ok=True)
    state_file = home / "showcase_prepare.json"
    state: dict[str, Any] = json.loads(state_file.read_text("utf-8")) if state_file.is_file() else {}

    def step(name: str, action: Callable[[], object]) -> None:
        if name in state:
            return
        started = time.monotonic()
        state[name] = action() or True
        print(f"  {name}: {time.monotonic() - started:.0f} s", flush=True)
        state_file.write_text(json.dumps(state, indent=2), "utf-8")

    def segment(*args: str) -> str:
        return str(bia_json(home, "segment", *args)["run_id"])

    step("demo_data", lambda: bia(home, "demo-data", "--plate") and None)
    for fixture in ("f3", "f4", "f5"):
        step(f"fetch_{fixture}", lambda fixture=fixture: bia(home, "fixtures", "fetch", fixture) and None)
    plane = ("--t", "0", "--channel", "1", "--z", "mid")
    step("idr", lambda: segment("idr:6001240", *plane, "--engine", "cellpose"))
    step("f1s", lambda: segment(F1S, *plane, "--level", "1", "--engine", "cellpose"))
    step("f2_cellpose", lambda: segment("file:demo/f2_synthetic.ome.tif", "--engine", "cellpose"))
    step("f2_baseline", lambda: segment("file:demo/f2_synthetic.ome.tif", "--engine", "baseline"))
    evaluate = ("eval", "--gt", "f3", "--engine", "cellpose", "--engine", "baseline", "--segment-missing")
    step("eval_f3", lambda: bia_json(home, *evaluate).get("eval_id"))

    def corrections() -> list[str]:
        """Cellpose runs of the F4 images; the ground truth of the first ones is imported as their correction."""
        images = sorted((home / "data" / "f4" / "images").glob("*.png"))
        children = []
        for index, image in enumerate(images):
            run = segment(f"file:f4/images/{image.name}", "--engine", "cellpose")
            if index < F4_CORRECTED:
                truth = home / "data" / "f4" / "ground_truth" / f"{image.stem}.npy"
                children.append(str(bia_json(home, "import-labels", run, str(truth))["run_id"]))
        return children

    step("f4_corrections", corrections)

    def plate() -> str:
        exp = str(bia_json(home, "experiment", "create", "BBBC013 FKHR-EGFP translocation")["experiment_id"])
        bia(home, "experiment", "layout", exp, "--import", str(home / "data" / "f5" / "layout.csv"))
        bia(home, "experiment", "images", exp, "--folder", "f5/plate", "--confirm")
        bia(home, "experiment", "analyze", exp, "--nuclear", "1", "--marker", "0")
        return exp

    step("f5_experiment", plate)
    # A parameter child of the F1-S run, so Compare runs and the lineage graph have two generations.
    child = (*plane, "--level", "1", "--engine", "cellpose", "--diameter", "45", "--parent-run", str(state["f1s"]))
    step("f1s_child", lambda: segment(F1S, *child))

    def classifier() -> str:
        """A size classifier from example objects of the largest F4 correction, applied to that run."""
        sizes = {
            run: sum(1 for _ in (home / "runs" / run / "measurements.csv").open(encoding="utf-8"))
            for run in state["f4_corrections"]
        }
        largest = max(sizes, key=sizes.__getitem__)
        examples = home / "showcase_size_examples.csv"
        size_examples(home, largest, examples)
        trained = bia_json(home, "classify", "train", str(examples), "--name", "nucleus size")
        bia(home, "classify", "apply", str(trained["classifier_id"]), largest)
        return str(trained["classifier_id"])

    step("size_classifier", classifier)
    print(json.dumps(state, indent=2))


def wait_ready(url: str, timeout: float = 120) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{url}/health/ready", timeout=5) as response:
                if response.status == 200:
                    return
        except OSError:
            time.sleep(1)
    raise SystemExit(f"{url} did not become ready")


def record(home: Path, out: Path, grep: str | None) -> int:
    out.mkdir(parents=True, exist_ok=True)
    MEDIA.mkdir(parents=True, exist_ok=True)
    url = f"http://127.0.0.1:{PORT}"
    env = {**os.environ, "BIA_HOME": str(home), "PYTHONUTF8": "1", "BIA_PORT": str(PORT)}
    log = (out / "server.log").open("w", encoding="utf-8")
    server = subprocess.Popen(
        [sys.executable, "-m", "bioimage_agent", "serve", "--no-browser", "--port", str(PORT)],
        env=env,
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    try:
        wait_ready(url)
        e2e_env = {
            **os.environ,
            "BIA_URL": url,
            "BIA_E2E_SHOWCASE": "1",
            "BIA_E2E_CHANNEL": os.environ.get("BIA_E2E_CHANNEL", "chrome"),
            "BIA_E2E_OUTPUT": str(out / "test-results"),
            "BIA_SHOWCASE_MEDIA": str(MEDIA),
            "BIA_SHOWCASE_VIDEOS": str(out / "videos"),
        }
        # Node runs the Playwright CLI directly: through pnpm.cmd, cmd.exe would read a `|` in --grep as a pipe.
        cli = ROOT / "web" / "node_modules" / "@playwright" / "test" / "cli.js"
        command = [shutil.which("node") or "node", str(cli), "test", "e2e/showcase.spec.ts"]
        if grep:
            command += ["--grep", grep]
        return subprocess.run(command, cwd=ROOT / "web", env=e2e_env, check=False).returncode
    finally:
        if os.name == "nt":
            server.terminate()
        else:
            server.send_signal(signal.SIGINT)
        try:
            server.wait(30)
        except subprocess.TimeoutExpired:
            server.kill()
        log.close()


def ffmpeg(*args: str) -> None:
    executable = os.environ.get("FFMPEG", "ffmpeg")
    subprocess.run([executable, "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


def segments(marks: list[dict[str, float | str]]) -> list[tuple[float, float, float]]:
    """(start, end, speed) stretches of a clip from its speed marks; the video before the first mark is dropped.

    A mark with `fit` plays its stretch in that many seconds whatever its recorded length (a training
    run of unknown duration), but never slower than its `speed`.
    """
    out = []
    for here, after in itertools.pairwise(marks):
        start, end = float(here["t"]), float(after["t"])
        if end - start > 0.05:
            speed = float(here["speed"])
            if "fit" in here:
                speed = max(speed, (end - start) / float(here["fit"]))
            out.append((start, end, speed))
    return out


def timeline(parts: list[tuple[float, float, float]], tail: str) -> tuple[str, float]:
    """An ffmpeg filter graph that plays each stretch at its speed, joins them and applies `tail`."""
    chains = [
        f"[0:v]trim=start={start:.3f}:end={end:.3f},setpts=(PTS-STARTPTS)/{speed:g}[s{i}]"
        for i, (start, end, speed) in enumerate(parts)
    ]
    joined = "".join(f"[s{i}]" for i in range(len(parts)))
    graph = (
        ";".join(chains) + f";{joined}concat=n={len(parts)}:v=1:a=0,tpad=stop_mode=clone:stop_duration={HOLD_S},{tail}"
    )
    seconds = sum((end - start) / speed for start, end, speed in parts) + HOLD_S
    return graph, seconds


def convert(out: Path, width: int, fps: int) -> None:
    videos = out / "videos"
    MEDIA.mkdir(parents=True, exist_ok=True)
    tour_parts = []
    for name in CLIPS:
        source, marks_file = videos / f"{name}.webm", videos / f"{name}.json"
        if not source.is_file() or not marks_file.is_file():
            print(f"skip {name}: not recorded")
            continue
        recorded = json.loads(marks_file.read_text("utf-8"))
        parts = segments(recorded["marks"])
        box = recorded.get("crop")
        crop = f"crop={box['width']}:{box['height']}:{box['x']}:{box['y']}," if box else ""
        # Animated WebP: about a sixth of a palette GIF's size for microscopy frames; GitHub shows it inline.
        anim_graph, seconds = timeline(parts, f"{crop}fps={fps},scale={width}:-2:flags=lanczos")
        anim = MEDIA / f"{name}.webp"
        ffmpeg(
            "-i", str(source), "-filter_complex", anim_graph, "-map_metadata", "-1",
            "-c:v", "libwebp_anim", "-lossless", "0", "-q:v", str(QUALITY), "-compression_level", "6",
            "-loop", "0", str(anim),
        )  # fmt: skip
        print(f"{anim.name}: {seconds:.1f} s, {anim.stat().st_size / 1e6:.2f} MB")
        # The tour keeps the crop too (it is published as well) on a full-size frame, so the parts concatenate.
        mp4_graph, _ = timeline(parts, f"{crop}fps=25,pad=1600:1000:(ow-iw)/2:(oh-ih)/2:color=0x0b1020,format=yuv420p")
        mp4 = out / f"{name}.mp4"
        ffmpeg(
            "-i",
            str(source),
            "-filter_complex",
            mp4_graph,
            "-map_metadata",
            "-1",
            "-c:v",
            "libx264",
            "-preset",
            "slow",
            "-crf",
            "28",
            "-an",
            str(mp4),
        )
        tour_parts.append(mp4)
    if tour_parts:
        listing = out / "tour.txt"
        listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in tour_parts), "utf-8")
        tour = out / "showcase_tour.mp4"
        ffmpeg(
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(listing),
            "-map_metadata",
            "-1",
            "-c",
            "copy",
            "-movflags",
            "+faststart",
            str(tour),
        )
        print(f"{tour}: {tour.stat().st_size / 1e6:.2f} MB")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--home", type=Path, required=True)
    r = sub.add_parser("record")
    r.add_argument("--home", type=Path, required=True)
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--grep", help="run only the showcase tests whose title matches")
    c = sub.add_parser("convert")
    c.add_argument("--out", type=Path, required=True)
    c.add_argument("--width", type=int, default=960)
    c.add_argument("--fps", type=int, default=10)
    args = parser.parse_args()
    if args.command == "prepare":
        prepare(args.home.resolve())
        return 0
    if args.command == "record":
        return record(args.home.resolve(), args.out.resolve(), args.grep)
    convert(args.out.resolve(), args.width, args.fps)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
