# task_0003 — Continuous integration with in-container smoke tests

## Status
planned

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
`scripts/mcp_smoke.py --offline` against `docker run -i`), `artifacts`
(upload run directory, smoke JSON and SBOM). Network tests against F1 run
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
Planned.
NO_PRIMARY_PROGRESS_CYCLES: 0
