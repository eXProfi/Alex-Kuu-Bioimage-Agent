# task_0003 — Continuous integration with in-container smoke tests

## Status
blocked

## Goal
Every push and pull request runs lint, tests, the CPU Docker build and an
in-container CLI and MCP smoke, and uploads the run artifacts so a reviewer can
inspect a real result without installing anything.

## Requirements
R-09; capability row "Continuous integration"; depends on task_0002.

## Scope
`.github/workflows/ci.yml`, optional `.github/workflows/nightly.yml` for
network tests against IDR, README badge. Docker layer cache through buildx
GitHub cache. Pushing images to GHCR is configured but runs only on tags and
only after the owner approves publication (task_0010).

## Delivery Check

| Field | Value |
|---|---|
| Kind | outcome |
| Primary result | A green GitHub Actions run whose artifacts contain the F2 run directory and the MCP smoke JSON |
| Why now | CI is an explicit brief requirement and guards every later card |
| First proof | `act` or a push to a private branch runs the workflow; artifacts downloaded and opened |
| Cycle budget | 120 focused minutes |
| Stop condition | Green run plus one deliberately failing commit that turns CI red, then reverted |

## Acceptance
Jobs: `lint` (ruff, eslint, catalog check), `web` (vitest, `pnpm build`,
Playwright Overview screenshot uploaded as an artifact), `test` (pytest on
Ubuntu and Windows, offline, F2 with
baseline and cellpose engines; cellpose weights cached by key), `docker`
(build `Dockerfile.cpu`, run `bia segment` on F2 inside the container, run
`scripts/mcp_smoke.py --offline` against `docker run -i`). The producing jobs
upload the artifacts themselves (run directory, smoke JSON and SBOM from
`docker`, the screenshot from `web`); a separate `artifacts` job would only
re-download and re-upload them. Network tests against F1 run
nightly and on manual dispatch, never block pull requests.

## Contracts
Workflow file; artifact names `bia-run-f2`, `mcp-smoke`, `sbom`,
`overview-screenshot`. The Studio CI pipeline panel (design
`panel_batch_deploy_v1.png`, region CI pipeline) reads the latest run via the
GitHub API when a token is configured; that panel is delivered in task_0008.

## Checks
Real workflow run on GitHub with artifacts inspected; red/green demonstration.

## Risks
Runner time with PyTorch CPU wheels; mitigate with uv cache and the CPU index
URL. GitHub access and repository creation need the owner's approval.

## Result
Active since 2026-12-10. Intent Lock: Target — every push and pull request runs
lint, web, test (Ubuntu and Windows), docker with in-container smoke, and
uploads `bia-run-f2`, `mcp-smoke`, `sbom`, `overview-screenshot`. Invariants —
least-privilege permissions, actions pinned by commit SHA, GHCR push only on
`v*` tags with repository variable `PUBLISH_IMAGES=true`, nightly IDR tests
never block pull requests.

Delivered: `.github/workflows/ci.yml`, `.github/workflows/nightly.yml`,
`scripts/mcp_smoke.py --offline` (F2 through `bia demo-data`, baseline by
default), ESLint (flat config, typescript-eslint, react-hooks) in
`build_product.py` and CI with every finding fixed in source, README section.
`bia demo-data` on a read-only data root now returns `INVALID_ARGUMENT` with a
recovery hint instead of `INTERNAL`.

Local evidence (2026-12-10, every job's commands executed as written):
`lint` 7/7 steps; `web` vitest 96, build, Overview screenshot viewed;
`test` Windows 273 passed and Linux (python:3.12-slim container, `uv sync
--frozen`, Cellpose weights downloaded and verified) 270 passed before the
three new tests; `docker` build of `bioimage-agent:ci`, `--network none`
demo-data plus cellpose segment (36 objects, manifest succeeded),
`mcp_smoke.py --offline --engine cellpose` against `docker run -i` 16/16;
pipefail proven by a forced read-only data root. All nine action SHAs verified
against their tags with `gh api`; action inputs read at each SHA. Adversarial
YAML review: no blocking defect; medium nightly reporting defect and setup-uv
cache-key collision fixed.

Blocked 2026-12-10 on an owner gate: the primary result (a green GitHub
Actions run with downloadable artifacts, then a deliberately red commit) needs
a GitHub repository and a push. The project has no remote, and the card's Risks
and the authorization record require the owner's approval for repository
creation and push. Owner: project owner. Retry signal: the owner names the
repository (private is enough) and approves the push; then push a branch, open
the run with `gh run watch`, download the four artifacts with `gh run
download`, push one commit with a ruff violation, confirm red, revert, add the
README badge. Not verifiable locally: actionlint and act (no tool installs),
`type=gha` cache, Playwright-managed Chromium, anchore SBOM output (local
`docker scout` 0.20 cannot write CycloneDX).
2026-12-21: the owner approved publication and the repository is public. The first CI run failed one Linux-only test (`test_open_in_napari_starts_the_viewer_command` faked `sys.platform` before the app was built); the test was fixed and the [second run](https://github.com/eXProfi/Alex-Kuu-Bioimage-Agent/actions/runs/50702778141) passed `lint`, `web`, `test` (ubuntu-latest, windows-latest), `docker` and `kubernetes`, with the artifacts `bia-run-f2`, `mcp-smoke`, `sbom`, `overview-screenshot` and `kind-job-log`. Still open: the deliberately red run, which needs a separate owner approval to push a temporary branch.

NO_PRIMARY_PROGRESS_CYCLES: 0
