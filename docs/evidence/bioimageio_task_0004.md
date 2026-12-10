# Evidence: pinned bioimage.io engine (task_0004)

Recorded on 2026-12-10 on the development machine (Windows 10, CPU, project
`.venv`, PyTorch 2.15.0+cpu, bioimageio.core 0.12.0) and in the CPU image
`bioimage-agent:cpu` built from `docker/Dockerfile.cpu` (Linux, no network).
State directories are written as `<BIA_HOME>`; every run used a fresh one.
Model pins: [VERSIONS](../VERSIONS.md#pinned-bioimageio-model-engine-bioimageio-task_0004).

## 1. `bia models list` and `bia models pull` (self-test)

Fresh `<BIA_HOME>`, network on:

```text
$ bia models list
model          version  engine      licence    weights      sha256        cached
affable-shark  1.2      bioimageio  CC-BY-4.0  torchscript  841095050865  no
affable-shark: NucleiSegmentationBoundaryModel; source https://hypha.aicell.io/bioimage-io/artifacts/affable-shark (artifact version v0); cache <BIA_HOME>\cache\models\bioimageio\affable-shark\1.2

$ bia models pull
affable-shark: verifying files and running the self-test
affable-shark 1.2 (torchscript, CC-BY-4.0): 4 files verified against their SHA-256 pins in <BIA_HOME>\cache\models\bioimageio\affable-shark\1.2
  downloaded: rdf.yaml, weights-torchscript.pt, test_input_0.npy, test_output_0.npy
  self-test passed on cpu: 0 of 131072 elements of output0 outside rtol 0.001 / atol 0.001 (allowed 100 ppm); max |diff| 1.37e-06; 1.43 s
exit 0 (1 min 14 s, mostly the 116 MB weights download)
```

`BIA_OFFLINE=true bia models pull --json` afterwards: exit 0, `downloaded: []`,
self-test `passed`, `tolerance_source` "RDF config.bioimageio.reproducibility_tolerance
(bioimageio.spec defaults where not declared)".

## 2. F2 through the CLI (`--engine bioimageio`, offline)

```text
$ BIA_OFFLINE=true bia segment file:demo/f2_synthetic.ome.tif --engine bioimageio
job job_074d2ca6d399: succeeded
run: run_20261210T014303Z_17b7e2d3  ref: file:demo/f2_synthetic.ome.tif  engine: bioimageio  client: cli
objects: 36
exit 0 (23.6 s wall, including imports, model load and self-test)
```

A second run (`run_20261210T014327Z_d7154e81`) evaluated against the F2 ground
truth (`bioimage_agent.fixtures.synthetic_nuclei(7)`), one-to-one matching at
IoU > 0.5:

| Metric | Value |
|---|---|
| Ground-truth objects / predicted | 36 / 36 |
| TP / FP / FN | 36 / 0 / 0 |
| F1 at IoU 0.5 | 1.0 |
| Mean matched IoU | 0.97 |
| Segment stage | 15.6 s |
| Artifacts | `labels.ome.tif` (SHA-256 `6095c6a2…cfcb27`), `measurements.csv`, `overlay.png`, `run.log.jsonl`, `manifest.json` |

Manifest engine record of that run:

```json
{
  "name": "bioimageio",
  "version": "bioimageio.core 0.12.0, torch 2.15.0+cpu",
  "model_id": "affable-shark",
  "model_sha256": "8410950508655a300793b389c815dc30b1334062fc1dadb1e15e55a93cbb99a0",
  "model": {
    "rdf_id": "affable-shark",
    "version": "1.2",
    "weights_format": "torchscript",
    "sha256": "8410950508655a300793b389c815dc30b1334062fc1dadb1e15e55a93cbb99a0"
  },
  "device": "cpu"
}
```

`effective_params.postprocessing`: `seeded_watershed` (torch-em
`watershed_from_components`), foreground channel 0, boundary channel 1, seeds
"8-connected components of foreground - boundary > seed_threshold" with
`seed_threshold` 0.5, mask `foreground > 0.5`, `min_size_px` 15 applied by the
pipeline postprocess stage. `effective_params.self_test` repeats the self-test
result above.

`bia reproduce run_20261210T014327Z_d7154e81` → `run_20261210T014407Z_59fe677a`:
labels identical (label-array SHA-256 `80f02de2…0c0153` both), exit 0.

## 3. MCP (`scripts/mcp_smoke.py --offline --engine bioimageio`)

All 16 steps PASS against the embedded server; `segment` with
`engine: "bioimageio"`, `job_wait` succeeded, the manifest resource carries
`engine.model` with `rdf_id`, `version`, `weights_format` and `sha256`, and the
self-test passed. Budgets: `tools/list` 5,340 B (≤ 8 KiB), `overview` 3,125 B
(≤ 4 KiB), largest tool result 8.7 KiB and CSV resource 13.5 KiB (≤ 16 KiB), overlay 80 KB (≤ 512 KiB). Transcript:
[mcp_smoke_task_0004_bioimageio.json](mcp_smoke_task_0004_bioimageio.json).

## 4. Tamper test

One byte (offset 50,000,000) of the cached `weights-torchscript.pt` flipped; its
SHA-256 became `a67c4262…afb4bb5f`.

```text
$ bia models pull --json
{"code": "MODEL_INVALID", "message": "Cached file <BIA_HOME>\cache\models\bioimageio\affable-shark\1.2\weights-torchscript.pt of bioimage.io model affable-shark 1.2 does not match its pinned SHA-256 8410950508655a300793b389c815dc30b1334062fc1dadb1e15e55a93cbb99a0 (115899173 bytes).", "recovery": "Delete <BIA_HOME>\cache\models\bioimageio\affable-shark\1.2\weights-torchscript.pt; `bia models pull` downloads the pinned file again.", ...}
exit 4
$ bia segment file:demo/f2_synthetic.ome.tif --engine bioimageio --json
{"state": "failed", "error": {"code": "MODEL_INVALID", ...}}
exit 4
```

Flipping the byte back restored SHA-256 `84109505…cb99a0`; `bia models pull`
then passed (nothing downloaded, self-test passed), exit 0. The product tests
`test_bioimageio_tampered_cache_is_model_invalid`,
`test_models_list_and_pull_offline_with_the_real_app` and
`test_bioimageio_self_test_outside_tolerance_is_model_invalid` cover the same
failure boundaries.

## 5. Docker image, no network

`docker build -f docker/Dockerfile.cpu -t bioimage-agent:cpu .` (exit 0; image
2.18 GB). The build step `bia models pull` downloaded the four pinned files,
verified them and passed the self-test on Linux (0 of 131072 elements outside
tolerance, max |diff| 1.37e-06). Then, with named volumes for `/data` and `/runs`:

```text
$ docker run --rm --network none -e BIA_OFFLINE=true ... bioimage-agent:cpu models list
affable-shark  1.2  bioimageio  CC-BY-4.0  torchscript  841095050865  yes   (cache /opt/bia-models/bioimageio/affable-shark/1.2)
$ ... models pull
downloaded: nothing (all cached); self-test passed on cpu ... max |diff| 1.37e-06
$ ... segment file:demo/f2_synthetic.ome.tif --engine bioimageio --json
state succeeded, run_20261210T020103Z_cfd15012, 36 objects
```

The run directory copied out with `docker cp`: F1 at IoU 0.5 = 1.0 (36/0/0,
mean IoU 0.97); `labels.ome.tif` SHA-256 `6095c6a2…cfcb27`, byte-identical to
the Windows run in section 2. `scripts/mcp_smoke.py --offline --engine
bioimageio --stdio-cmd "docker run -i --rm --network none ... mcp --transport
stdio"`: all 16 steps PASS
([mcp_smoke_task_0004_bioimageio_docker.json](mcp_smoke_task_0004_bioimageio_docker.json)).

## 6. Studio

`web/e2e/engines.spec.ts` (Playwright, system Chrome) against `bia serve`: the
engine selector lists the engines of `/api/status` with their availability,
selecting the bioimage.io model disables the diameter field ("native scale"),
the run's Inspector shows `affable-shark 1.2 (torchscript, sha256 841095050865)`,
axe-core reports no serious or critical violation, and the Russian catalog labels the option.
Screenshot: [engine_bioimageio_task_0004.png](engine_bioimageio_task_0004.png).

## 7. Verifier follow-up

- CUDA failures: a CUDA load, self-test or inference failure now unloads the
  CUDA pipeline and retries on the CPU with `effective_params.device_fallback`,
  as Cellpose does. Verified files that cannot be loaded or self-tested on a
  device are `MODEL_UNAVAILABLE`; `MODEL_INVALID` stays for pin, RDF and
  tolerance mismatches. This host has no GPU, so
  `test_bioimageio_cuda_failure_retries_on_cpu` drives a real pipeline whose
  blocked prediction raises a CUDA error; the CPU retry reproduces the CPU labels.
- Cellpose-only parameters: every bioimage.io manifest lists
  `effective_params.ignored_params` (`diameter_px`, `flow_threshold`,
  `cellprob_threshold`, `tile_overlap`); the MCP `segment` schema, the CLI help
  and `SegmentationParams` say so. `bia segment F2 --engine bioimageio
  --diameter 30` and the run without it both give 36 objects and labels SHA-256
  `6095c6a2ab84…`. The offline MCP smoke with `--engine bioimageio` passed all steps.
- Partial downloads: `download_pinned` (both engines) removes `.<file>.*.part`
  files of the same pin untouched for 15 minutes before it downloads; a fresh
  `bia models pull` removed a planted two-hour-old 5 MB partial weights file.
- Model cache: an installed package keeps `<cache_dir>/models`; in a checkout
  the test suite uses the git-ignored `.cache/models` unless `BIA_MODELS_DIR` or
  `BIA_CACHE_DIR` is set, so it no longer fills the user cache.
