# Evidence: GPU, Kubernetes and HPC deployment (task_0008)

Recorded on 2026-12-10 on the development machine:

- Windows 10 Pro 10.0.19042, 28 threads, 128 GB RAM.
- NVIDIA GeForce RTX 3090 24 GB with driver 591.86 (reports CUDA 13.1).
- Docker Desktop with its Linux VM: 14 CPUs, 2 GB RAM, a 63 GB disk with
  2.2 GB free.

The commands ran from the task worktree with the shared product interpreter
(Python 3.12.9). The tables below give the measured values. Raw outputs stayed
in the task's scratch directory, and the durable copies are the files named
here.

## Acceptance overview

| Card acceptance | Result | Proof |
|---|---|---|
| CUDA image segments F1 in ≤ 5 s on the RTX 3090 (hypothesis) | **Partly met.** In a warm process the F1-S acceptance plane (level 2, 512 × 583) takes 2.2 s per job (Cellpose 1.5 s). A fresh process needs 27–34 s, because CUDA initialisation and model loading dominate. The timing uses the same pinned versions (Windows wheels) as the image's Linux layer. The CUDA *image* was built on 2026-12-18 and segments F2 on the CPU with labels identical to the CPU image; a GPU run inside a container is deferred to a later version by owner decision (Docker Desktop has no GPU backend here). | Sections 1 and 8, `deploy_task_0008_gpu_timing.json` |
| kind in CI runs the Kubernetes Job; the job log shows a succeeded run | **Wired, not run here.** The CI job `kubernetes` exists, and its log check was exercised on a real pod-equivalent log. A kind cluster cannot run on this machine's Docker VM, and the workflow has never run on GitHub (the project has no GitHub remote). The Job's container contract was proven by running the same command under the same security settings in Docker. | Section 2 |
| `apptainer build` from the CPU image gives a SIF that runs `bia segment` on F2 | **Met.** A 755 MB SIF was built from `bioimage-agent:cpu`; `segment` on F2 succeeded with 36 objects. | Section 3 |
| sbatch script syntax-checked | **Met.** `bash -n` returns 0, and shellcheck v0.11.0 reports no findings. | Section 4 |
| Image tags `cpu`, `cuda`; volumes `/runs`, `/data`, `/models` | **Met in the Dockerfiles.** Both declare `VOLUME ["/runs", "/data", "/models"]`. The tag names are fixed in the Dockerfile headers, the CI and the contract. | `docker/Dockerfile.cpu`, `docker/Dockerfile.cuda` |
| Deploy & CI tab, telemetry, prune, logs, CI panel | **Met.** Tested against a live server, with screenshots, keyboard and axe checks. | Sections 5–6 |
| Optional Cellpose-SAM evaluation | Not done (optional; no time budget left in this slice). | — |

## 1. GPU timing (F1-S, Cellpose `nuclei`)

### Method

- **Image.** The F1 IDR endpoint is still unreachable (`tests/fixtures/README.md`),
  so the run used its documented substitute F1-S: Allen Cell nuc-morph
  `20230414_01`, t 0, channel 1 (DNA dye), z mid.
- **Pipeline.** The product pipeline App → JobManager → Pipeline →
  CellposeEngine ran with default parameters.
- **torch build.** torch 2.15.0+cu132 and its NVIDIA wheels were installed with
  `uv pip install --target <scratch> --no-deps` from the same pins as
  `docker/cuda/requirements-cu132.txt`. The install went to a scratch directory
  that was put first on `PYTHONPATH`, so the shared environment was not
  changed. These are the Windows wheels of the same pinned versions; the
  image installs the manylinux_2_28 x86_64 files of those versions.
- **CPU rows.** The `cpu` rows below ran with that same torch 2.15.0+cu132
  build on device `cpu` (`BIA_DEVICE=cpu`), not with the `uv.lock` 2.15.0+cpu
  build; their manifests record `torch 2.15.0+cu132`. A review re-run with the
  real 2.15.0+cpu build gave the same objects and estimated diameters (167 at
  25.58 px on level 2, 160 at 64.99 px on level 0), so the CPU/GPU findings
  hold.
- **CUDA check.** `torch.cuda.is_available()` returned true with cuDNN 92600
  and architectures sm_75–sm_120. This shows that the cu132 build runs on the
  591.86 driver through CUDA minor-version compatibility.
- **What the times cover.** *Job wall* runs from submit until the job reaches a
  terminal state. It includes fetching the plane from S3 (about 1.2–1.6 s on
  the first read of a level), measurement and writing the run.

### Results

| Run | Device | Level | Job wall (s) | Cellpose segment (s) | Objects |
|---|---|---|---|---|---|
| `bia segment … --json`, fresh process | cuda | 2 | 33.8 | 23.5 | 164 |
| `bia segment … --json`, fresh process | cpu | 2 | 39.8 | 29.9 | 167 |
| warm App, 1st job (CUDA init + model load) | cuda | 2 | 26.8 | 22.0 | 164 |
| warm App, 2nd / 3rd job | cuda | 2 | **2.23 / 2.17** | 1.50 / 1.47 | 164 |
| warm App | cuda | 1 (1024 × 1166) | 4.69 / 2.88 | 1.83 / 1.64 | 165 |
| warm App | cuda | 0 (2048 × 2332) | 7.54 / 5.87 | 3.86 / 3.78 | 126 |
| warm App, 2nd job | cpu | 2 | 13.7 | 12.9 | 167 |
| warm App | cpu | 1 | 24.9 | 22.0 | 166 |
| warm App | cpu | 0 | 121.9 | 116.9 | 160 |

### Findings

- **Verdict on the ≤ 5 s hypothesis.** It holds for a warm process on the
  acceptance plane. The GPU is about 6× faster than the CPU on level 2, and
  about 31× faster on level 0. It does not hold for a one-shot CLI process,
  where CUDA context creation and model loading take about 20 s.
- **What to use in practice.** Interactive use should go through `bia serve`
  (one warm process). Batch jobs on a GPU node should process many images per
  process (`bia batch`), not one image per `bia segment`.
- **Object counts differ between devices (open question).** On level 0 the GPU
  gives 126 objects and the CPU 160. On level 2 they give 164 and 167. The
  difference comes from Cellpose's size model, which estimates a different
  diameter per device:
  - level 0: 49.3 px on CUDA, 65.0 px on CPU;
  - level 2: 26.4 px on CUDA, 25.6 px on CPU.

  Turning TF32 off on CUDA changes nothing (164 objects at level 2, 126 at
  level 0, same diameters). Each device is deterministic across repeats. The
  product records `device` and `diameter_px` in every manifest, so runs on
  different devices can be told apart. Passing a fixed `--diameter` removes the
  difference from the size model.
- **CPU fallback with the CUDA build.** Running `CUDA_VISIBLE_DEVICES=-1
  BIA_DEVICE=cuda bia segment file:demo/f2_synthetic.ome.tif --engine cellpose
  --json` with torch 2.15.0+cu132 gives:
  - run `run_20261210T122743Z_914a391f`, status succeeded, 36 objects;
  - `engine.device` = `cpu`;
  - `device_fallback` = `{"from": "cuda", "to": "cpu", "reason": "CUDA is not available to PyTorch."}`.

  36 is the same count the CPU image produced on F2 in section 2. On Windows an
  empty `CUDA_VISIBLE_DEVICES=""` does not hide the GPU; `-1` does.

## 2. Kubernetes

### Manifests

`deploy/k8s/` (Job, PVC, kustomization) and the overlay `deploy/overlays/kind`
(namespace `bia` with Pod Security `restricted`, image tag `ci`,
`imagePullPolicy: Never`, `BIA_OFFLINE=true`) were checked three ways:

- `kubectl kustomize` (kubectl v1.27.2 from Docker Desktop) renders both.
- `kubeconform v0.7.0 -strict -kubernetes-version 1.33.0` reports:
  `Summary: 5 resources found in 2 files - Valid: 5, Invalid: 0, Errors: 0, Skipped: 0`.
- An earlier attempt to put the overlay inside the base directory made
  kustomize report a cycle, which is why the overlay lives under
  `deploy/overlays/kind` and refers to `../../k8s`.

### Pod-equivalent run

The Job's two containers ran in Docker with the existing `bioimage-agent:cpu`
image (built 2026-12-10T01:59:47Z, id `sha256:dbfeebdf…`). The settings
matched the Pod's security context:

- `--read-only`, `--user 10001:10001`, `--cap-drop ALL`,
  `--security-opt no-new-privileges`, `--network none`;
- tmpfs mounts for `/tmp`, `/home/bia` and `/models` (the Job's emptyDirs);
- named volumes for `/runs` and `/data`;
- the Job's environment.

Results:

| Container | Command | Result |
|---|---|---|
| init `demo-data` | `bia demo-data --json` | exit 0, `["file:demo/f2_synthetic.ome.tif"]` |
| `segment` | `bia segment file:demo/f2_synthetic.ome.tif --engine cellpose --json` | exit 0 in 37 s; `state: succeeded`, run `run_20261210T115325Z_2f2a006a`, 36 objects |

### CI log check

The CI step "Job log shows a succeeded run" was run locally on a log that mixes
JSON log records (one containing `job_id`) with the JobInfo above. It printed
`job job_05b79077288e: succeeded, run run_20261210T115325Z_2f2a006a, 36 objects`
and exited 0.

### Workflow lint

actionlint 1.7.7 reports two findings, both style issue SC2129 in code that
was already there: `ci.yml` line 197 (test job) and `nightly.yml` line 53.
Nothing is reported in the new `kubernetes` job.

### Pinned action

`helm/kind-action` is pinned to v1.15.2 = commit
`ea822c7bf1874f08e5a491df991c228edffc3376`. This was checked with:

- `gh api repos/helm/kind-action/releases/latest`: v1.15.2, published 2026-11-04;
- `gh api repos/helm/kind-action/git/ref/tags/v1.15.2`: object type `commit`,
  "fix: validate kind checksum downloads".

The action's defaults at that commit are kind v0.33.0 and kubectl v1.37.1.

## 3. Apptainer

### Build

`deploy/apptainer.def` bootstraps from `docker-archive`:

1. `docker save bioimage-agent:cpu` wrote a 2,210,816,000-byte archive in 70 s.
2. `apptainer build bia-cpu.sif deploy/apptainer.def` ran in the official
   `ghcr.io/apptainer/apptainer:1.6.0` container (`--privileged`).

The temporary rootfs had to live on an ext4 loop file, for two reasons:

- Extracting it onto the bind-mounted Windows folder ran at about 16 MB/min.
- The Docker VM had only 2.2 GB free.

The temporary rootfs therefore went into a 7 GB ext4 file mounted through a
loop device inside the build container (scratch `build-loop.sh`).

| Step | Result |
|---|---|
| `apptainer build --force bia-cpu.sif deploy/apptainer.def` | `Build complete` in 786 s. The `%test` section ran during the build and printed `bioimage_agent 0.1.0 torch 2.15.0+cpu`; it also checks `bia --help` and the baked `nucleitorch_0` weights. |
| SIF | 755,240,960 bytes, SHA-256 `fa4ed36f8f47f224211585a19df1101a50e9ddd4d1ac6fcafe52db3ea703e8c0`. Labels from the image and the definition (`org.label-schema.usage.singularity.deffile.bootstrap: docker-archive`). |
| `apptainer run --bind runs:/runs,data:/data bia-cpu.sif demo-data --json` | `["file:demo/f2_synthetic.ome.tif"]` |
| `apptainer run --bind runs:/runs,data:/data bia-cpu.sif segment file:demo/f2_synthetic.ome.tif --engine cellpose --json` | Exit 0 after 125 s (the SIF and the binds sit on the slow Windows bind mount). Results: `state: succeeded`, run `run_20261210T123856Z_2b7a4864`, 36 objects, `engine.device` `cpu`, `cellpose 3.1.1.3, torch 2.15.0+cpu`. The input plane SHA-256 starts `709cfebd892f9350`, the same as the native run in section 1. No WARNING or ERROR log records. |

**Verdict: acceptance met.**

## 4. SLURM

`deploy/slurm/segment.sbatch` was checked as follows:

- `bash -n deploy/slurm/segment.sbatch` returns 0.
- `koalaman/shellcheck:v0.11.0 deploy/slurm/segment.sbatch` returns 0 with no
  findings.

No SLURM cluster is available. The script runs the same
`apptainer run … segment` command that section 3 proves.

## 5. Backend: telemetry, prune, logs, CI

All of the following were tested against a live `bia serve --port 8810` with a
scratch `BIA_HOME`, `BIA_IMAGE_VARIANT=cpu`, `BIA_GITHUB_REPO=fastapi/typer`,
`BIA_GITHUB_WORKFLOW=test.yml` and the developer's GitHub CLI token, used only
for these reads and passed only through the server's environment. The
project has no GitHub remote, so a public repository with a matrix pipeline and
artifacts stood in.

| Endpoint | Observed |
|---|---|
| `GET /api/deploy` | Environment `local`, torch `2.15.0+cpu`, local facts (Windows 10, Python 3.12.9, NVIDIA GeForce RTX 3090), four targets |
| `GET /api/telemetry?window_s=300` | Interval 5 s, 28 CPUs, 137,355,100,160 B memory, GPU `NVIDIA GeForce RTX 3090` / driver 591.86 / 25,769,803,776 B, series growing every 5 s |
| `GET /api/store/usage` | 7 runs, runs 560,643 B, logs 9,751 B, other 8,193 B, disk total/free |
| `GET /api/ci` | `state: ok`, run #5041 of `Test` (`fastapi/typer`), 12 jobs, 12 artifacts |
| `GET /api/logs?level=INFO` | Application records (job, pipeline stage, prune) with their `extra` fields. After the change described below, successful access records no longer appear. |
| `POST /api/runs/prune` | Driven from the Studio (section 6): a dry run first, then the deletion |

CLI dry run on the GPU-timing store:

```
bia runs prune --older-than 0.02
→ 17 run(s) … created before 2026-12-10 12:00Z; would delete 17 (8.8 MiB), kept 0 as parents
  … dry run: nothing was deleted; repeat with --apply to delete
```

The command exited 0, and all 17 run directories were still present
afterwards.

Server log of the real prune from the Studio:
`{"msg":"pruned 8 run(s) created before 2026-12-10T12:27:44.074581+00:00", …}` followed by
`{"msg":"prune: 8 run(s) deleted, 1 kept as parents, 0 error(s)", …}`.

### Log ring change

At first the Logs panel was filled with `GET /api/telemetry 200` lines from the
Studio's own polling. The ring now leaves out successful (status < 400) access
records. They still go to stderr, and error responses stay in the ring.

### Unit tests

`tests/product/test_deploy.py` has 25 tests:

- **Telemetry:** the sampler, `nvidia-smi` parsing and back-off.
- **Targets:** environment detection.
- **GitHub:** responses recorded from public repositories, stored in
  `tests/fixtures/github_actions/` (trimmed to the fields the product reads),
  covering not-configured, offline, 401/403/404/502 and network-error cases.
  None of these leaks the token.
- **Store:** usage, and prune with parents, grandparents, `--force`, protected
  runs, non-run directories and a symlinked run directory.
- **App, REST and CLI:** `/api/deploy`, `/api/telemetry`, `/api/store/usage`,
  `/api/runs/prune`, `/api/logs`, `/api/ci`, the log ring, and `bia runs prune`
  (dry run, `--apply`, `--force`).

`web/src/lib/deploy.test.ts` has 9 tests: sparklines with gaps, axis scales,
CI tones, merging of matrix legs, store shares and the log line.

## 6. Studio: Deploy & CI tab

Command:

```
BIA_URL=http://127.0.0.1:8810 BIA_E2E_CHANNEL=chrome pnpm exec playwright test e2e/deploy.spec.ts
```

Result: 3 passed (34.2 s).

Screenshots at 1920 × 1080:

- `deploy_task_0008_studio.png` (en)
- `deploy_task_0008_studio_ru.png` (ru)
- `deploy_task_0008_prune.png` (full page, prune preview)

Region-by-region comparison with `docs/design/panel_batch_deploy_v1.png`
(lower half) and the Overview concept's telemetry:

| Concept region | Delivered | Difference |
|---|---|---|
| Compute targets: four cards, Active badge, VRAM and utilization bars | Same four kinds: Local GPU marked Active, with live VRAM and utilization bars from `nvidia-smi` | Cards list the deployment artifacts and a copyable command instead of the concept's illustrative pod and image-size numbers. Nothing is shown that the server did not detect. |
| CI pipeline: stages with ticks and durations, arrows, artifacts | Stages from the newest GitHub Actions run. Matrix legs are merged ("test (10 matrix jobs)") with the worst tone and the longest leg; connectors between stages; artifact chips; link to the run | Shows not-configured or offline states when `BIA_GITHUB_*` is unset |
| Resource telemetry: GPU mem, GPU util, CPU, Disk I/O, network rows with axes and a "Last 15 min" select | Same rows plus Memory; 5/15/60 min select; axis max/0 labels; latest value per row | Network shows inbound traffic. The concept's "IDR download" is not separately measurable, so the row is labelled "Network in". |
| Queue: running/queued, bar, concurrency, average wait, estimated time to clear | Same, plus average run time and the number of jobs averaged | — |
| Run store: size, used-of-disk bar, legend, Prune… | Same. The legend is Runs / Other / Logs (run logs are `run.log.jsonl`; the concept's "Artifacts" are part of the run directories). Prune… opens a dry-run-first form. | — |
| Logs: JSON lines with level and an INFO+ select | Same compact JSON (`t`, `msg`, logger, fields); DEBUG+/INFO+/WARNING+/ERROR+ | — |
| Overview "GPU / CPU telemetry (live)" | A panel next to Compute targets with GPU and CPU sparklines and current values | Moved into this tab, as the Navigation v2 specification requires |

Keyboard and accessibility, all checked by the spec:

- The keyboard reaches the copy buttons, the time-window select (ArrowUp
  changes 15 → 5 min), Prune…, and the log-level select (ArrowDown changes
  INFO → WARNING).
- Prune works from the keyboard: Enter opens the form, Enter in the days field
  submits the dry run, Enter on Delete confirms.
- Delete stays `aria-disabled` before a preview and again when the settings
  change after a preview.
- axe-core reports no serious or critical WCAG 2.1 A/AA violation, both on the
  tab and with the prune form open. The scan with the form open first found one: the
  scrollable list of runs to delete could not be reached by keyboard
  (`scrollable-region-focusable`). Both prune lists are now focusable.

The prune walk checks the results against the API:

- The preview deleted nothing.
- The kept parent is named, together with its new child.
- After Delete, the parent and the child remain and every other old run is
  gone.

## 8. Live image builds (2026-12-18)

The owner freed 28.7 GB of Docker build cache and raised the Docker Desktop VM
to 16 GB RAM (14 CPUs, Hyper-V backend, engine 24.0.5). The owner also
decided that a containerised GPU run (a GPU backend for Docker, the server
variant) is deferred to a later version.

### Builds

| Image | Command | Result |
|---|---|---|
| `bioimage-agent:cpu` | `docker build -f docker/Dockerfile.cpu -t bioimage-agent:cpu .` | built, 2.32 GB (dependency layers cached: 118 s) |
| `bioimage-agent:cuda` | `docker build -f docker/Dockerfile.cuda -t bioimage-agent:cuda .` | built, 6.99 GB, 627 s from a cold cache; torch 2.15.0+cu132, `torch.version.cuda` 13.2 |

**Defect found and fixed.** The CUDA build had never run, and it could not
succeed: `.dockerignore` allow-lists only `src/`, `web/` and the project files,
so `COPY docker/cuda/requirements-cu132.txt` failed with "not found". The
allow-list now includes that lock file; the CPU image does not copy it.

**Disk.** The CUDA build needs about 22 GB at its peak (the uv wheel cache,
the CUDA virtual environment in the build stage and its copy in the runtime
stage). The VM disk is 63 GB and shares space with other projects' images
and volumes. A first attempt ran out of space. After this project's stale
images and its own build cache were removed, the build passed and never had
less than 9 GB free. The disk cannot grow at present: the VM disk file is on
a host drive with 18 GB free.

### The Job's containers in both images

The same pod-equivalent run as in section 2, with each image and its own
named volumes: `--read-only`, `--user 10001:10001`, `--cap-drop ALL`,
`--security-opt no-new-privileges`, `--network none`, tmpfs for `/tmp`,
`/home/bia` and `/models`, and the Job environment with `BIA_OFFLINE=true`
and `BIA_DEVICE=auto`.

| Image | init `demo-data` | `segment file:demo/f2_synthetic.ome.tif --engine cellpose` | Labels SHA-256 |
|---|---|---|---|
| `cpu` | exit 0 | exit 0 in 32 s, succeeded, 36 objects, torch 2.15.0+cpu | `099f3227ffa3cf80…` |
| `cuda` | exit 0 | exit 0 in 32 s, succeeded, 36 objects, torch 2.15.0+cu132 on the CPU (no GPU in the VM) | `099f3227ffa3cf80…` |

Both images give the same labels byte for byte. The count equals the native,
SIF and earlier image runs on F2.

### Privacy scan of both images

Published images must not carry personal data. For both images, the image
metadata (`docker image inspect`), the layer history (`docker history
--no-trunc`) and the whole file system (every text file except `/proc`,
`/sys` and `/dev`) were searched case-insensitively for the development
machine's user-profile path, its workspace folder names, the clean-desk
scratch folder, the owner's personal e-mail address and the owner's account
name. Metadata: 0 hits. History: 0 hits. File system: one file in each image,
`pygments/lexers/apdlexer.py`, where the ANSYS keyword `EXPROFILE` matches
the account name case-insensitively. That is a false positive. The build
context allow-list keeps agent state, caches and local paths out of the
images.

### Still open

- The kind cluster run needs the `kind` binary and the `kindest/node` image,
  two downloads from the official kubernetes-sigs release. They wait for the
  owner's approval. The Job's containers are proven above.
- The CI `docker` and `kubernetes` jobs run on the first GitHub push (task_0003
  and task_0010 publication gate).
- A GPU run inside a container is deferred to a later version (owner decision,
  2026-12-18).

## Not provable here (external reasons)

As recorded on 2026-12-10. Section 8 resolves the CUDA build and the
`Dockerfile.cpu` rebuild.

- **CUDA image build** (`docker build -f docker/Dockerfile.cuda`). The Docker
  Desktop VM has a 63 GB disk with 2.2 GB free, and its build cache holds
  about 22.6 GB that can be reclaimed. The CUDA layer alone is about 3 GB of
  wheels (cuDNN, cuBLAS, NCCL and others), and unpacking it needs several
  times that. Pruning the build cache would remove other projects' caches, so
  that decision belongs to the owner. What was proven instead:
  - the same pinned versions (Windows wheels) run on this GPU (section 1);
  - the requirements file is complete and consistent with `uv.lock`
    (`scripts/lock_cuda_layer.py --check`);
  - the image's own install of the layer resolves for linux x86_64 /
    CPython 3.12 (`scripts/lock_cuda_layer.py --check --resolve`, section 7;
    the first version of the Dockerfile did not name the PyTorch cu132 index
    and could not have built);
  - the Dockerfile uses the same stages as the CPU image, which is built and
    tested.

  Retry signal: at least 15 GB free in the Docker VM.
- **kind cluster run.** It needs the same VM resources: a kind node image is
  about 1 GB, plus the 2.2 GB CPU image loaded into it. It also needs GitHub
  Actions, which the project does not use yet because it has no remote. The
  first push to GitHub runs the `kubernetes` job, and its `kind-job-log`
  artifact is the proof.
- **Dockerfile.cpu changes** (`/models` volume, `BIA_CACHE_DIR=/models`,
  `BIA_IMAGE_VARIANT=cpu`). These were not rebuilt locally, for the same disk
  reason. The CI `docker` and `kubernetes` jobs build them.
- **SLURM.** No cluster is available; the syntax, shellcheck and the
  container command lines (with a stub `apptainer`, under bash 4.2 and 5.2)
  are proven.

## 7. Review fixes and re-runs (2026-12-10)

Three verifiers re-ran the proofs and found defects; each was fixed and the
failed check re-run. Raw outputs stayed in the task's scratch directory.

| Defect | Fix | Re-run result |
|---|---|---|
| `docker/Dockerfile.cuda` installed the CUDA layer without the PyTorch cu132 index, so `torch==2.15.0+cu132` could not resolve and the image could not build | The install names `--extra-index-url https://download.pytorch.org/whl/cu132 --index-strategy unsafe-best-match` (the hashes still pin every file). `scripts/lock_cuda_layer.py --check` asserts that exact command in the Dockerfile; `--resolve` dry-runs it; the CI lint job runs `--check --resolve` | The old command, dry-run for linux x86_64 / CPython 3.12 with uv 0.11.26: "there is no version of torch==2.15.0+cu132". The fixed one: "Resolved 20 packages … Would install 20 packages". `--check` on the old Dockerfile fails with the missing command; on the new one it passes. Regenerating the layer changed only its header comment |
| CI `kubernetes`: the server-side dry run ran before namespace `bia` existed | The step applies `deploy/overlays/kind/namespace.yaml` first | On a fresh k3s v1.37.3 API server (in Docker, removed afterwards): the old step gives `namespaces "bia" not found` twice, rc 1; the fixed step gives the PVC and Job "created (server dry run)", rc 0, and the next step's real apply succeeds |
| `segment.sbatch` and `apptainer.def` had no `eol=lf` rule (CRLF under `core.autocrlf=true`) | `.gitattributes`: `*.sbatch text eol=lf`, `*.def text eol=lf` | A clone with `core.autocrlf=true`: `i/lf w/lf attr/text eol=lf` for both (without the rules: `w/crlf`) |
| `segment.sbatch` aborted under bash < 4.4 with an empty array and `set -u` | `${arr[@]+"${arr[@]}"}` for `gpu_flag` and `extra_args` | bash 4.2.53 with a stub `apptainer`: the old script fails with `gpu_flag[@]: unbound variable`, rc 1; the fixed script prints the expected `apptainer run` lines on a CPU node without extra args and on a GPU node with `--nv` and extra args, rc 0. shellcheck v0.11.0: no findings |
| A CLI prune did not see the server's queued jobs and deleted their parent | The protected set is read from the job records in `.jobs/` (any live owner) under the store lock `.prune.lock`, which a job submission naming a `parent_run` also holds while it re-checks the parent on disk and writes its record | Live server on port 8810 with a child job queued behind three Cellpose jobs: `bia runs prune --older-than 0 --apply` deleted the 3 other runs, kept the parent (`kept_active`), the child job then succeeded with an existing parent (GET 200). A child job submitted for a parent that a CLI prune had just deleted is refused: 404 `RUN_NOT_FOUND`, field `parent_run` |
| Delete was not bound to the preview | `PruneRequest.run_ids`: only those runs can be deleted, every other run counts as kept; the Studio sends the preview's `would_delete` | Over HTTP: the preview listed 5 runs, a job finished afterwards, the apply with `run_ids` deleted exactly the 5 and the new run stayed (GET 200). The e2e prune walk no longer waits 100 s: it previews, waits until the new child also passes the age line (the server's own dry run then lists the child and its parent), deletes, and checks that only the previewed runs went |
| A prune published no event; other windows and processes kept showing deleted runs | `run.deleted` (`RunsDeleted {run_ids}`) from the pruning process and from every store watcher that sees runs vanish; the Studio drops every cached query keyed by those runs and refetches the run lists | A WebSocket client on `/api/events` received `run.deleted` for the CLI prune (through the server's watcher) and for the HTTP prune, with the exact IDs. In Chrome, the Runs & Provenance tab dropped all 3 rows deleted by a CLI prune within 0.13 s, with no console error and no failed request (the first attempt showed a 404 for the selected run's lineage, fixed by removing those queries before the refetch) |
| A CUDA manifest did not say which GPU, driver and CUDA libraries ran | `effective_params.gpu = {name, compute_capability, driver_version, cuda_runtime, cudnn}` on CUDA runs; the driver comes from `nvidia-smi` through the composition root, read once | A real CUDA run (torch 2.15.0+cu132 in scratch, RTX 3090) of F2: 36 objects, `effective_params.gpu` = `{"name":"NVIDIA GeForce RTX 3090","compute_capability":"8.6","driver_version":"591.86","cuda_runtime":"13.2","cudnn":92600}`, matching `nvidia-smi` |
| CLI prune output and audit | After `--apply` the table lists only deleted runs and errors go to stderr; link directories (symlinks and junctions) are left out of the preview; runs kept for active jobs are reported (`kept_active`, CLI line, Studio list); every deleted run is logged at WARNING (`run <id> deleted by prune`) and the summary too, so one-shot CLI prunes keep the audit trail | The live CLI apply above wrote 3 per-run records and the summary to stderr. A junction named like a run is neither previewed nor deleted (unit test); the Studio preview lists "kept: parent of a queued or running job" for a parent with a queued child |
| Russian copy buttons: accessible name did not start with the visible "Копировать" | `deploy.copyCommand` (ru) = "Копировать команду: {{target}}"; the Russian e2e runs axe | `web/e2e/deploy.spec.ts` against the live server in Chrome: 3 passed (1.0 min), axe serious/critical = 0 in en and ru |
| Evidence: CPU rows labelled `+cpu`, "same wheels the image installs" | Corrected in section 1, the acceptance table and the timing JSON | — |

Tests: `pytest tests/product` 406 passed, 2 skipped (the stub-`apptainer`
sbatch runs need a POSIX bash and run in CI on Linux); `tests/product/test_deploy.py`
adds two-App (two-process) prune protection, the refused child of a pruned
parent, `run_ids` binding, `run.deleted` here and through the watcher, the
junction case, the GPU record, the lock-script install check, the LF rules and
the sbatch array guard. Web: vitest 158 passed, ESLint and `tsc -b` clean,
catalogs in sync.

