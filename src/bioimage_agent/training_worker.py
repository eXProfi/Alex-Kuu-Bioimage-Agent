"""Cellpose fine-tuning worker: a standalone script run as its own process.

The server (:mod:`bioimage_agent.training`) starts it as
``<python> -I training_worker.py <job_dir>`` where ``<python>`` is
``BIA_TRAINING_PYTHON`` (default: the server's interpreter). The script imports
only the standard library, NumPy, PyTorch and Cellpose, so any interpreter with
the pinned Cellpose and a CPU or CUDA PyTorch can run it; it never imports
``bioimage_agent``. It opens no sockets.

Protocol (files and standard output only):

* ``<job_dir>/spec.json`` (written by the server): base weights, pinned Cellpose
  version, device, seed, hyperparameters, and the train and validation items,
  each an ``image`` (float32 ``.npy``, the normalised analysis plane) and
  ``labels`` (int32 ``.npy``, the corrected labels).
* ``<job_dir>/control.json`` (written by the server, polled between batches):
  ``{"command": "run" | "pause" | "stop"}``. Pause blocks at the next batch
  boundary until the command changes; stop saves a checkpoint and finishes the
  run as ``stopped``.
* Standard output: one event per line, ``BIA-EVENT {json}``; every other line
  is log text. Events: ``started``, ``epoch``, ``paused``, ``resumed``,
  ``checkpoint``, ``evaluating``, ``finished`` (with ``status`` ``completed`` or
  ``stopped``) and ``error``. A closed standard output (the server is gone)
  stops the worker.
* Results in ``<job_dir>``: ``weights.pt`` (Cellpose state dict of the
  candidate), ``checkpoint.pt`` (newest checkpoint) and, for every validation
  item, ``pred/<index>.candidate.npy`` and ``pred/<index>.production.npy``
  (labels of the candidate and of the base model, each at the diameter it uses
  in production: the candidate at its ``diam_labels``; the base model at
  ``production_diameter`` when it is a trained version, otherwise at the
  item's diameter, which its source run estimated).

Training mirrors ``cellpose.train.train_seg`` of the pinned Cellpose 3.1
(AdamW, the same learning-rate warm-up and decay, random rotation and resize
augmentation, the same loss), with an epoch loop of its own for live losses,
pause and stop.
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
import time
import traceback
from pathlib import Path
from typing import Any

EVENT_PREFIX = "BIA-EVENT "
CHECKPOINT_EVERY = 10  # epochs between periodic checkpoints
PAUSE_POLL_S = 0.5


class _Stop(Exception):
    """Raised at a batch boundary when the control file says stop."""


class _ServerGone(Exception):
    """Standard output is closed: nobody reads the events any more."""


def emit(event: str, **data: Any) -> None:
    line = EVENT_PREFIX + json.dumps({"event": event, **data}, separators=(",", ":"))
    try:
        sys.stdout.write(line + "\n")
        sys.stdout.flush()
    except (OSError, ValueError) as exc:
        raise _ServerGone() from exc


class Control:
    """Reads ``control.json`` at batch boundaries; blocks while paused."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._mtime: int | None = None
        self._command = "run"
        self.paused_s = 0.0

    def command(self) -> str:
        try:
            mtime = self._path.stat().st_mtime_ns
        except OSError:
            return self._command
        if mtime != self._mtime:
            try:
                value = json.loads(self._path.read_text(encoding="utf-8")).get("command", "run")
            except (OSError, ValueError):
                return self._command  # partially written; read again at the next boundary
            self._mtime = mtime
            self._command = value if value in ("run", "pause", "stop") else "run"
        return self._command

    def checkpoint(self, on_pause: Any) -> None:
        command = self.command()
        if command == "stop":
            raise _Stop()
        if command != "pause":
            return
        started = time.perf_counter()
        emit("paused")
        on_pause()
        while True:
            time.sleep(PAUSE_POLL_S)
            command = self.command()
            if command == "stop":
                self.paused_s += time.perf_counter() - started
                raise _Stop()
            if command == "run":
                break
        self.paused_s += time.perf_counter() - started
        emit("resumed")


def _gpu_sample(torch: Any, device: Any) -> dict[str, float | None]:
    if device.type != "cuda":
        return {"gpu_utilization": None, "gpu_memory_mb": None}
    utilization: float | None
    try:
        utilization = float(torch.cuda.utilization(device))
    except Exception:  # needs NVML bindings (nvidia-ml-py); the driver's nvidia-smi reads the same counter
        utilization = _nvidia_smi_utilization(device.index or 0)
    return {
        "gpu_utilization": utilization,
        "gpu_memory_mb": round(torch.cuda.max_memory_allocated(device) / 2**20, 1),
    }


def _nvidia_smi_utilization(index: int) -> float | None:
    """GPU utilisation in percent from the driver's ``nvidia-smi``; ``None`` when it is not available."""
    import shutil
    import subprocess

    executable = shutil.which("nvidia-smi")
    if executable is None:
        return None
    try:
        result = subprocess.run(  # noqa: S603 - the driver's own tool with fixed arguments
            [executable, f"--id={index}", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=2.0,
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return float(result.stdout.strip().splitlines()[0])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def _learning_rates(learning_rate: float, epochs: int) -> Any:
    """The learning-rate schedule of ``cellpose.train.train_seg`` (3.1)."""
    import numpy as np

    rates = np.linspace(0, learning_rate, 10)
    rates = np.append(rates, learning_rate * np.ones(max(0, epochs - 10)))
    if epochs > 300:
        rates = rates[:-100]
        for _ in range(10):
            rates = np.append(rates, rates[-1] / 2 * np.ones(10))
    elif epochs > 100:
        rates = rates[:-50]
        for _ in range(10):
            rates = np.append(rates, rates[-1] / 2 * np.ones(5))
    return rates[:epochs]


def _two_channel(image: Any) -> Any:
    import numpy as np

    return np.stack([image, np.zeros_like(image)]).astype(np.float32)


def run(job_dir: Path) -> int:
    spec = json.loads((job_dir / "spec.json").read_text(encoding="utf-8"))
    control = Control(job_dir / "control.json")

    import numpy as np
    import torch

    try:
        from cellpose import version as cellpose_version
    except ImportError:  # pragma: no cover - very old Cellpose
        cellpose_version = "unknown"
    if cellpose_version != spec["cellpose_version"]:
        emit(
            "error",
            code="MODEL_UNAVAILABLE",
            message=f"The training interpreter has Cellpose {cellpose_version}; this release pins "
            f"{spec['cellpose_version']}.",
        )
        return 3
    from cellpose import models, train, transforms

    requested = spec["device"]
    use_cuda = requested in ("cuda", "auto") and torch.cuda.is_available()
    if requested == "cuda" and not use_cuda:
        emit("error", code="MODEL_UNAVAILABLE", message="CUDA was requested but PyTorch sees no CUDA device.")
        return 3
    device = torch.device("cuda" if use_cuda else "cpu")
    seed = int(spec["seed"])
    np.random.seed(seed)
    torch.manual_seed(seed)
    if use_cuda:
        torch.cuda.manual_seed_all(seed)

    hp = spec["hyperparameters"]
    epochs = int(hp["epochs"])
    batch_size = int(hp["batch_size"])
    diam_mean = float(spec["diam_mean"])
    model = models.CellposeModel(
        gpu=use_cuda,
        pretrained_model=spec["base_weights"],
        model_type=None,
        diam_mean=diam_mean,
        device=device,
        nchan=2,
    )
    net = model.net
    emit(
        "started",
        device=device.type,
        gpu_name=torch.cuda.get_device_name(device) if use_cuda else None,
        torch=str(torch.__version__),
        cellpose=cellpose_version,
        python=sys.version.split()[0],
        pid=os.getpid(),
    )

    def load(items: list[dict[str, Any]]) -> tuple[list[Any], list[Any]]:
        images = [_two_channel(np.load(item["image"], allow_pickle=False)) for item in items]
        labels = [np.load(item["labels"], allow_pickle=False).astype(np.int32) for item in items]
        return images, labels

    train_x, train_y = load(spec["train"])
    val_x, val_y = load(spec["val"])
    print(f"[data] {len(train_x)} train and {len(val_x)} validation images", flush=True)
    out = train._process_train_test(
        train_data=train_x,
        train_labels=train_y,
        test_data=val_x,
        test_labels=val_y,
        min_train_masks=int(hp["min_train_masks"]),
        normalize_params={"normalize": False},
        device=device,
    )
    (train_x, train_flows, _, _, _, diam_train, val_x, val_flows, _, _, _, diam_val, _) = out
    if not train_x:
        emit("error", code="INVALID_ARGUMENT", message="No training image has enough labelled objects.")
        return 2
    diam_labels = float(np.mean(diam_train))
    net.diam_labels.data = torch.Tensor([diam_labels]).to(device)
    rates = _learning_rates(float(hp["learning_rate"]), epochs)
    optimizer = torch.optim.AdamW(
        net.parameters(), lr=float(hp["learning_rate"]), weight_decay=float(hp["weight_decay"])
    )
    weights_path = job_dir / "weights.pt"
    checkpoint_path = job_dir / "checkpoint.pt"
    started = time.perf_counter()
    status = "completed"
    done = 0

    def save(path: Path) -> None:
        partial = path.with_suffix(".partial")
        net.save_model(str(partial))
        os.replace(partial, path)

    def on_pause() -> None:
        save(checkpoint_path)
        emit("checkpoint", epoch=done, path=checkpoint_path.name)

    def batches(count: int, rng: Any) -> list[Any]:
        order = rng.permutation(np.arange(count))
        return [order[k : k + batch_size] for k in range(0, count, batch_size)]

    def augment(indices: Any, data: list[Any], flows: list[Any], diams: Any) -> tuple[Any, Any]:
        imgs = [data[i] for i in indices]
        lbls = [flows[i][1:] for i in indices]
        rescale = np.array([diams[i] for i in indices]) / net.diam_mean.item()
        return transforms.random_rotate_and_resize(imgs, Y=lbls, rescale=rescale, scale_range=0.5, xy=(224, 224))[:2]

    try:
        for epoch in range(epochs):
            epoch_started = time.perf_counter()
            paused_before = control.paused_s
            np.random.seed(epoch)
            for group in optimizer.param_groups:
                group["lr"] = float(rates[epoch])
            net.train()
            total, count = 0.0, 0
            for indices in batches(len(train_x), np.random):
                control.checkpoint(on_pause)
                imgi, lbl = augment(indices, train_x, train_flows, diam_train)
                prediction = net(torch.from_numpy(imgi).to(device))[0]
                loss = train._loss_fn_seg(lbl, prediction, device)
                optimizer.zero_grad()
                loss.backward()
                optimizer.step()
                total += loss.item() * len(imgi)
                count += len(imgi)
            val_loss: float | None = None
            if val_x:
                np.random.seed(42)
                net.eval()
                vtotal, vcount = 0.0, 0
                with torch.no_grad():
                    for indices in batches(len(val_x), np.random):
                        imgi, lbl = augment(indices, val_x, val_flows, diam_val)
                        prediction = net(torch.from_numpy(imgi).to(device))[0]
                        vtotal += train._loss_fn_seg(lbl, prediction, device).item() * len(imgi)
                        vcount += len(imgi)
                val_loss = vtotal / max(vcount, 1)
            done = epoch + 1
            emit(
                "epoch",
                epoch=done,
                epochs=epochs,
                train_loss=total / max(count, 1),
                val_loss=val_loss,
                learning_rate=float(rates[epoch]),
                seconds=round(time.perf_counter() - epoch_started - (control.paused_s - paused_before), 3),
                **_gpu_sample(torch, device),
            )
            if done % CHECKPOINT_EVERY == 0 and done < epochs:
                save(checkpoint_path)
                emit("checkpoint", epoch=done, path=checkpoint_path.name)
    except _Stop:
        status = "stopped"
        print(f"[train] stopped by request after epoch {done}", flush=True)
    save(checkpoint_path)
    save(weights_path)
    emit("checkpoint", epoch=done, path=checkpoint_path.name)
    train_seconds = time.perf_counter() - started - control.paused_s

    # Validation predictions of the candidate and of the base (production) model, each at the diameter
    # the App would use for a run with default parameters.
    emit("evaluating", images=len(spec["val"]))
    pred_dir = job_dir / "pred"
    pred_dir.mkdir(exist_ok=True)
    candidate = models.CellposeModel(
        gpu=use_cuda, pretrained_model=str(weights_path), model_type=None, diam_mean=diam_mean, device=device, nchan=2
    )
    production = models.CellposeModel(
        gpu=use_cuda,
        pretrained_model=spec["base_weights"],
        model_type=None,
        diam_mean=diam_mean,
        device=device,
        nchan=2,
    )
    eval_params = spec["eval"]
    for index, item in enumerate(spec["val"]):
        image = np.load(item["image"], allow_pickle=False).astype(np.float32)
        production_diameter = spec.get("production_diameter") or item.get("diameter") or diam_mean
        for name, net_model, diameter in (
            ("candidate", candidate, diam_labels),
            ("production", production, production_diameter),
        ):
            np.random.seed(seed)
            torch.manual_seed(seed)
            masks = net_model.eval(
                image,
                channels=[0, 0],
                normalize=False,
                diameter=float(diameter),
                flow_threshold=float(eval_params["flow_threshold"]),
                cellprob_threshold=float(eval_params["cellprob_threshold"]),
                min_size=int(eval_params["min_size_px"]),
                augment=False,
                resample=True,
            )[0]
            np.save(pred_dir / f"{index}.{name}.npy", np.asarray(masks, dtype=np.int32), allow_pickle=False)
    emit(
        "finished",
        status=status,
        epochs_done=done,
        diam_labels=diam_labels,
        weights=weights_path.name,
        seconds=round(train_seconds, 3),
        torch=str(torch.__version__),
    )
    return 0


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: training_worker.py <job_dir>", file=sys.stderr)
        return 2
    job_dir = Path(argv[1])
    try:
        return run(job_dir)
    except _ServerGone:
        return 5
    except Exception as exc:
        traceback.print_exc()
        with contextlib.suppress(_ServerGone):
            emit("error", code="INTERNAL", message=f"{type(exc).__name__}: {exc}"[:1000])
        return 4


if __name__ == "__main__":
    sys.exit(main(sys.argv))
