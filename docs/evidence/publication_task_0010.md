# Publication evidence — task_0010

Recorded 2026-12-14/15 (UTC 2026-12-14 23:10 to 2026-12-15) on the development
workstation (Windows 10 Pro 10.0.19042, CPU, Docker Desktop with server
24.0.5). The goal: follow the README as a newcomer would, as far as this host
allows. No public action was taken: no repository, push, tag, release, GHCR
push or DOI. The commands ran outside the repository, with a disposable
`BIA_HOME` and disposable Docker volumes, all removed afterwards. The only
durable outputs are this page,
[the F1-S overlay](publication_task_0010_f1s_overlay.png) and
[its run manifest](publication_task_0010_f1s_manifest.json).

## 1. Clean clone

| Step | Command | Result |
|---|---|---|
| Clone | `git clone --local <worktree> clone` | **Failed**: `fatal: failed to create link … Improper link`. The worktree's object store is on drive F: and the scratch directory is on C:, and hard links cannot cross volumes. This is a property of the host, not of the README. |
| Clone | `git clone --local --no-hardlinks <worktree> clone` | 677 files in 5.4 s, branch `card/task_0010` at `32fe01a`, 96 MB working tree, 45 MB of loose objects |
| Edited files | The task_0010 edits were not committed, so the clone had the old README. Edited files were copied over as each step needed them (`scripts/mcp_smoke.py` for section 4). | — |

The clone has no `.venv` and no `web/dist`, like a fresh checkout from GitHub.

Commit IDs in this file were recorded before the history was rewritten for
publication (author identity, local paths, redacted screenshots), so they
no longer resolve; the dates and subjects identify the commits.

## 2. Docker demo with the existing CPU image

**Image identity.** `bioimage-agent:cpu`, ID `dbfeebdf0e54`, 2.18 GB, created
`2026-12-10T01:59:47Z`, labels `org.opencontainers.image.version=0.1.0` and
`licenses=MIT`. The last commit before that time is `3301588` (01:15Z), and
task_0004 was committed at 02:37Z, so the image was built from the task_0004
working tree. It has the Images workspace, the CLI, 6 MCP tools and the
`cellpose`, `bioimageio` and `baseline` engines. It lacks everything from
task_0005 onwards: evaluation, napari import, batches, the workbench,
measurements, the assistant, deploy, experiments, training and Home. The
README's `docker build` step was **not** run, for two reasons: the Docker VM
had about 2.2 GB of free disk (`docker system df`: 21.46 GB of build cache is
reclaimable, shared with other projects), and the task forbids building
images. The steps below therefore prove that the commands are correct and
that the image segments correctly; they do not prove the current code inside
a container. CI builds that from the tag.

Docker Desktop was not running at the start. It was started for this
walkthrough, and its processes were stopped at the end. The Hyper-V worker
process is owned by the system and was left to the Docker service.

| Step | Command (README form, volumes renamed `bia0010-*`) | Result |
|---|---|---|
| Demo data | `docker run --rm --network none -v bia0010-data:/data -v bia0010-runs:/runs bioimage-agent:cpu demo-data` | exit 0, `file:demo/f2_synthetic.ome.tif` |
| Cellpose offline | `… segment file:demo/f2_synthetic.ome.tif --engine cellpose --json` | `succeeded`, 36 objects, 31.5 s wall including container start |
| bioimage.io offline | `… segment file:demo/f2_synthetic.ome.tif --engine bioimageio --json` | `succeeded`, 36 objects, 16.7 s wall |
| Studio in the container | `docker run -d -p 127.0.0.1:8871:8765 -v bia0010-runs:/runs -v bia0010-data:/data bioimage-agent:cpu` | `/health/ready` 200 after 5 s. `/api/runs` without a token: 401. With `Authorization: Bearer`: 200, listing both runs. The launch link answered 303 with `Set-Cookie: bia_session=…; HttpOnly; Path=/; SameSite=strict`. The printed link names port 8765, the container port; with another host port the user has to edit it (README defect 5). |
| One-command demo (new in the README) | `docker run --rm --network none --entrypoint sh bioimage-agent:cpu -c "bia demo-data && bia segment file:demo/f2_synthetic.ome.tif --engine cellpose"` | exit 0 in 47.4 s: `objects: 36`, `area_um2: median 35.88  mean 40.99  min 13.25  max 89.25`, the same summary as the native CLI run in section 3. The anonymous volumes were removed with the container (volume count unchanged). |
| F1-S in the container (network on, default allow-list) | `docker run --rm --entrypoint sh bioimage-agent:cpu -c "bia segment zarr:https://allencell.s3.amazonaws.com/…/20230414_01/raw.ome.zarr --t 0 --channel 1 --z mid --level 2 --json && python -c '<labels_sha256 of the run>'"` | exit 0 in 41.8 s: `succeeded`, **167 objects**, plane SHA-256 `7de2e13f…d5f`, labels SHA-256 `f1066c9ef40447b068d5e3379f7ab828bc4cb5a904c0c3a23d772360eded4e5f`, engine `cellpose 3.1.1.3, torch 2.15.0+cpu`, platform `Linux-5.15.49-linuxkit…-glibc2.36`. The label hash is identical to the native Windows run in section 3 and to the task_0002 record, so the result does not depend on the operating system. |
| MCP over Docker stdio (the Claude Desktop form) | `python scripts/mcp_smoke.py --offline --stdio-cmd "docker run --rm -i --network none -v …:/runs -v …:/data bioimage-agent:cpu mcp --transport stdio"` | 17 of 23 steps passed: initialize, overview, inspect, segment, job wait, measurements, the three resources, the child run, the three failure cases, cancel and paging. 6 failed because the image predates the newer tools: `tools_list` (6 tools), `compare_runs` and the four `segment_batch` steps (`Unknown tool`). The current code passes all 23 (section 4). |

Cleanup: the server container was stopped and removed, and the volumes
`bia0010-data` and `bia0010-runs` were deleted.

## 3. CLI path on the clone

Interpreter: the project's shared Python 3.12.9 environment, with
`PYTHONPATH=<clone>/src`, `BIA_HOME` and `BIA_MODELS_DIR` in scratch, working
directory outside the clone. The README's literal path, `build.bat` and then
`.venv\Scripts\bia`, was not run (section 6). `bia` below stands for
`python -m bioimage_agent`.

| Step | Command (as in the README) | Exit | Result |
|---|---|---|---|
| 1 | `bia demo-data` | 0 | `file:demo/f2_synthetic.ome.tif` |
| 2 | `bia segment file:demo/f2_synthetic.ome.tif --engine cellpose` | 0 | run `run_20261214T231530Z_5ed4d798`, 36 objects, area_um2 median 35.88, mean 40.99 |
| 3 | `bia models pull` (empty models directory) | 0 | 48.7 s. Downloaded `rdf.yaml`, `weights-torchscript.pt`, `test_input_0.npy` and `test_output_0.npy` and verified them against their SHA-256 pins. Self-test on CPU: 0 of 131072 elements outside rtol/atol 0.001, max \|diff\| 1.37e-06 |
| 4 | `bia segment … --engine bioimageio` | 0 | 36 objects, 13.5 s job time |
| 5 | `bia models list` | 0 | `affable-shark 1.2 bioimageio CC-BY-4.0 torchscript 841095050865 yes` |
| 6 | `bia runs --limit 5` | 0 | 2 runs listed |
| 7 | `bia show RUN --filter "area_um2 > 30 and solidity >= 0.9" --sort area_um2 --desc` | 0 | `36 objects, 25 match` |
| 8 | `bia reproduce RUN` | 0 | `labels identical`, SHA-256 `19321f9a27c69e158f49dfc13069af6457f6bd5b38d942b72cd549233b39fa6c`. This is the F2 Cellpose hash recorded by task_0002 on 2026-12-09 (`19321f9a…fa6c`). |
| 9 | `bia inspect idr:6001240 --json` | 3 | `SOURCE_UNREACHABLE` "Could not reach uk1s3.embassy.ebi.ac.uk." after 12.1 s. F1 is still blocked. |
| 10 | `bia segment zarr:https://allencell.s3.amazonaws.com/…/20230414_01/raw.ome.zarr --t 0 --channel 1 --z mid --level 2 --json` (without setting `BIA_ALLOWED_HOSTS`: the host is in the default allow-list) | 0 | run `run_20261214T231832Z_e9ccc9ea`, **167 objects**, 42.2 s wall (fetch 1.34 s, segment 28.9 s on 6 tiles). Plane SHA-256 `7de2e13fbc4f3d6eb6cdf14755d8928f3888005f06eebec3ca6da89d4cb5d95f`, equal to the F1-S register. Labels SHA-256 `f1066c9ef40447b068d5e3379f7ab828bc4cb5a904c0c3a23d772360eded4e5f`, equal to the task_0002 record (`f1066c9e…e4e5f`) from 2026-12-09. Diameter from the size model: 25.58 px. pandas on `measurements.csv`: 167 rows, 167 with `area_um2 > 30`, 71 with `area_um2 > 200` and `touches_border == 0`, median 187.35 µm². These are the numbers of the [NL session](nl_session_task_0002.md). |

The overlay of step 10 is [publication_task_0010_f1s_overlay.png](publication_task_0010_f1s_overlay.png)
(583 × 512 px, SHA-256 `477f5402…e47`, equal to the manifest entry). The run
manifest is [publication_task_0010_f1s_manifest.json](publication_task_0010_f1s_manifest.json).
Data: Allen Institute for Cell Science nuc-morph dataset (Dixon et al. 2024,
doi:10.1101/2024.06.28.601071), Allen Institute for Cell Science Terms of Use.

**Studio from the clone.** `bia serve --no-browser` on port 8873 became ready
in 3 s, and `/api/runs` listed the runs above. `/` answered **503** with the
page "Web client not built", because a fresh clone has no `web/dist` until
`build.bat` or `pnpm --dir web build` runs. The README now says so
(defect 7).

## 4. Product MCP over stdio

`scripts/mcp_smoke.py --offline --stdio-cmd "python -m bioimage_agent mcp
--transport stdio"` ran with `BIA_PORT=8873` while the clone's server was
running. The stdio process logged `stdio MCP bridges to
http://127.0.0.1:8873/mcp`, so the bridge described in the README was used.

- First run: 22 of 23 steps passed. `tools_list` **failed** its check
  "exactly the nine product tools", because the server lists ten: task_0015
  added `models`, and the smoke's expected list was not updated. The CI
  `docker` job runs this script, so the first GitHub run would have failed.
  Fixed in `scripts/mcp_smoke.py` (`EXPECTED_TOOLS` gains `models`, check
  text "ten product tools").
- Second run, with the fix: **23 of 23 passed**. Sizes: `initialize` 848 B;
  `tools/list` 8096 B, against a budget of 8192 B, leaving 96 B; `overview`
  3394 B; overlay resource 80 781 B. `compare_runs` and the four
  `segment_batch` steps passed.

`run-mcp.bat` itself was not started: it needs the `.venv` that `build.bat`
creates (section 6). `claude mcp add` and the Claude Desktop configuration
were not executed, because they change the user's host configuration. The
command they launch, `bia mcp --transport stdio`, is the one proven above.
The Docker form is proven in section 2.

## 5. Link check

The check is a scratch script, kept outside the repository. It parses every
Markdown link, image and HTML `src`/`href` in `README.md`, `THIRD_PARTY.md` and
`docs/**/*.md`, ignoring code blocks and inline code. Relative targets must
exist, and `#fragment`s must match a GitHub-style heading slug of the target
file. External URLs are collected and probed with httpx (OS trust store,
HEAD, then GET on an error status).

| Scope | Result |
|---|---|
| Before the edits (79 files) | 0 broken relative links or anchors |
| After the edits (82 files, including this page and `docs/release/`) | **0 broken** relative links, images or anchors. The README's 11 embedded images and every evidence link resolve. |
| External URLs | 43 unique. 28 answered 200, including the BBBC039/038/013 pages, `hypha.aicell.io/.../affable-shark`, both pinned Cellpose weight files, the IDR idr0062 annotations, the Allen Cell terms (after one transient DNS failure) and `zenodo.org` (after one transient certificate-name error). The other 15 are expected: 6 loopback examples of local servers (`127.0.0.1:8765`, `:5088`, ...), 2 placeholders (`example.org/a.zarr`, `host/a/b.zarr`), the F1-S OME-Zarr root (404 for the directory itself; it is read key by key, see section 3 step 10), the `cellpose.org/models` directory (404 for the listing; both pinned files answer 200), `api.anthropic.com/v1/messages` (405 for GET; the endpoint takes POST), the IDR image listing `api/v0/m/images/` (read timeout of 30 s), and `uk1s3.embassy.ebi.ac.uk` (TCP refused, the F1 blocker). |

Placeholder URLs inside fenced code blocks of the owner checklist (`$OWNER`,
`$REPO`) are not checked; they resolve only after step 1 of the checklist.

## 6. What this host cannot prove

| Item | Reason | Who can prove it |
|---|---|---|
| `build.bat` / `build.sh` on a clean machine (`uv sync`, `pnpm install`, web build) | A fresh virtual environment on this host is blocked: Dr.Web blocks loopback sockets of new interpreters, and the task forbids `uv sync` and `scripts/build_product.py`. The same build passed in earlier cards on the existing environment (task_0002: 333 s). | CI `test` and `web` jobs after the first push |
| `run.bat`, `run-mcp.bat` exactly as written | Both prefer `.venv`, which only `build.bat` creates. `run.bat` from a path with spaces and Cyrillic characters was proven in task_0002. | CI and the owner |
| `docker build` of the current code (CPU and CUDA) | 2.2 GB free in the Docker VM, and the task forbids image builds | CI `docker` and `publish` jobs; the owner after freeing disk |
| Studio UI in a browser from the clone | No `web/dist` without the pnpm build | CI `web` job (Overview screenshot artifact) |
| F1 (`idr:6001240`) | `uk1s3.embassy.ebi.ac.uk:443` refuses TCP (step 9) | EMBL-EBI. Retry signal: TCP 443 accepted |
| GPU in a container, kind Job | Docker Desktop has no GPU backend; the VM has 2 GB RAM | Owner settings, CI `kubernetes` |
| GitHub CI, release, GHCR, Zenodo | Public actions need the owner's approval | [Owner checklist](../release/OWNER_PUBLISH_CHECKLIST.md) |

## 7. README defects found and fixed

1. "The product MCP server has six tools": the server has ten. The tool list
   and resources are corrected.
2. No one-command demo. The verified `--entrypoint sh -c "bia demo-data && bia
   segment …"` form was added.
3. The Claude Desktop Docker entry mounted only `/runs`, so the host could not
   see the demo image written to `/data`. `-v bia-data:/data` was added.
4. The Studio container command mounted no `/data` volume, so images from the
   offline commands were invisible in the Studio. The command now uses the
   same `bia-data` volume, preceded by `demo-data`.
5. The printed launch link always names port 8765; a note now says to change
   it when publishing another host port.
6. The F1-S example began with `set BIA_ALLOWED_HOSTS=…`, which is `cmd`
   syntax inside an `sh` block and is unnecessary, because the host is in the
   default list. Step 10 ran without it. Removed, with a note that the
   variable replaces the default list.
7. Nothing said that a fresh checkout serves 503 at `/` until the web client
   is built. Added.
8. Stale status lines removed: "the first vertical slice (task_0002) is in
   progress" and "evidence screenshots … are added by task_0002". Real
   screenshots and results now replace them.
9. No clone step. Added, with an `OWNER` placeholder that the owner checklist
   replaces.
10. The MCP launchers need `.venv`; this is now stated.
11. The configuration table lacked `BIA_MLFLOW_URI` and `BIA_MLFLOW_UI_URL`.
    Added.
12. The CI section lacked the `kind-job-log` artifact and the `publish` job.
    Added.
13. The data licence table duplicated THIRD_PARTY.md in different words. It
    is condensed, and THIRD_PARTY.md is the single detailed source.
14. The project structure and roadmap were out of date (no agent, experiments,
    training or registry). Both were replaced.
15. Code defect found by the walkthrough: `scripts/mcp_smoke.py` expected nine
    tools (section 4). Fixed.

## 8. Pre-publication scan (for the owner)

- Secrets: `git grep` for Anthropic, GitHub and AWS key patterns finds only
  the test dummy `sk-ant-test-not-a-real-key-…` in
  `tests/product/test_agent.py`. No `.env`, key or credential file is tracked.
- Absolute local paths that show the Windows user name and folder layout
  appear in 9 tracked files (8 evidence JSON transcripts and the task_0002
  card). This is a decision for the owner (checklist step 0).
- All 27 commits carry one author name with a personal e-mail address; the
  first push publishes it (checklist step 0).
- The largest tracked blobs are the seven design concepts of 2.0–2.2 MB each.
  The repository has 45 MB of objects, with no large binaries other than the
  deepseek-worker wheel.

## Published CPU image

On 2026-12-21 Docker Desktop 24.0.5 pulled all 11 layers of
`ghcr.io/exprofi/alex-kuu-bioimage-agent:0.1.0` using an empty Docker
configuration. The manifest digest matched the release
(`sha256:3700971bc62991a925741da5a787f4109edd50922b4f0c439a85eb9c92d06651`).
Each test ran in a fresh disposable container on the existing workstation
without host data mounts, using the full image name.

| Input | Run | Objects | Median area (µm²) | Mean area (µm²) |
|---|---|---:|---:|---:|
| F2, offline synthetic demo | `run_20261221T080420Z_bb0b33b6` | 36 | 35.88 | 40.99 |
| F1, live `idr:6001240` | `run_20261221T080442Z_7877865b` | 11 | 89.49 | 88.42 |

The [tag workflow](https://github.com/eXProfi/Alex-Kuu-Bioimage-Agent/actions/runs/50703671298)
passed. GitHub listed the F2, MCP, SBOM, kind and screenshot artifacts as
unexpired. The revised [Studio tour](https://github.com/eXProfi/Alex-Kuu-Bioimage-Agent/releases/download/v0.1.0/bioimage-agent-studio-tour.mp4)
starts the training segment at worker startup and focuses the replay on
label comparison. The downloaded MP4 matched the uploaded file by SHA-256.
