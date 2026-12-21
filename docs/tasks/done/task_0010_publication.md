# task_0010 — Publish the portfolio case study

## Status
done

## Goal
Make the project publicly reviewable in ten minutes: repository, README case
study, release with images and evidence, and an application-ready summary.

## Requirements
R-16; depends on task_0003 to task_0006 at minimum.

## Scope
README (problem, architecture diagram, one-command Docker demo, MCP setup for
Claude Code and Claude Desktop, results on F1 with overlay, evaluation table,
limitations), `THIRD_PARTY.md`, `CITATION.cff`, licence file, GitHub release,
GHCR tags. Optional RO-Crate of an example run and a Zenodo DOI. Every public
action requires the owner's explicit approval at that moment.

## Acceptance
A person on a clean machine follows the README, runs the CPU image on F2 and
F1 and gets the documented outputs; links to CI artifacts and evidence files
resolve; licences of code, models and data are stated.

## Contracts
Release tag `v0.1.0`; image tags match.

## Checks
Clean-machine walkthrough recorded; link check.

## Risks
Data licence wording per IDR study; quote it exactly from the study page.

## Result
Local material prepared 2026-12-15
([publication evidence](../../evidence/publication_task_0010.md)):
- README rewritten as a ten-minute case study. Every number links to its
  evidence file. It has a Mermaid architecture diagram following the
  connection-packet layers, a verified one-command offline Docker demo, MCP
  setup for Claude Code and Claude Desktop, a results section and a plain
  limitations list.
- `CITATION.cff`: CFF 1.2.0, validated against the schema.
- `THIRD_PARTY.md`: all runtime packages, models and fixtures F1 to F6 with
  licences quoted from their sources.
- `docs/release/v0.1.0.md` and `docs/release/OWNER_PUBLISH_CHECKLIST.md`.
- Link check: 0 broken relative links in 83 files. Of 43 external URLs, 28
  answer; the other 15 are loopback examples, placeholders, directory roots or
  the unreachable IDR pixel host.

Clean-clone walkthrough: the CPU image and the CLI ran F2 (36 objects) and
F1-S (167 objects). The label hashes are identical on Windows and in the Linux
container and match task_0002. The walkthrough found 15 README defects and
one CI defect (`mcp_smoke.py` expected nine tools, not ten); all are fixed.
Not doable on this host:
- a fresh venv (Dr.Web blocks loopback sockets for new interpreters);
- a rebuilt image (the Docker VM disk has 2.2 GB free);
- IDR F1 pixels.

Blocked 2026-12-15 on the owner. Every public step needs the owner's explicit
approval: repository creation, push, CI run, tag `v0.1.0`, GHCR images, the
release and the optional Zenodo DOI. Decisions needed before the first push:
- commit author e-mail (rewrite or keep);
- local paths in 9 tracked evidence files;
- the repository name;
- whether a CUDA image is published.

Retry signal: the owner's approval. Then follow
`docs/release/OWNER_PUBLISH_CHECKLIST.md` and record the CI run, the release
URL and the link check against the tag.
2026-12-21, published with the owner's approval. Before the first push, the
history of `main` was rewritten once more: 13 evidence screenshots that showed
local paths or the local model tag were redacted, and the tag was neutralised
in the text evidence. The public repository
https://github.com/eXProfi/Alex-Kuu-Bioimage-Agent got a rewritten README with
9 screenshots and 7 animated clips of the running Studio (`docs/media/`), topics
and Discussions. The CI run on the tag `v0.1.0` passed every job and
published `ghcr.io/exprofi/alex-kuu-bioimage-agent:0.1.0` and `:latest`
(manifest `sha256:3700971bc62991a925741da5a787f4109edd50922b4f0c439a85eb9c92d06651`).
The release https://github.com/eXProfi/Alex-Kuu-Bioimage-Agent/releases/tag/v0.1.0
attaches a 2-minute Studio tour (MP4), the F1-S overlay and the CycloneDX SBOM.
2026-12-21. Anonymous pull succeeded. Fresh containers reproduced the
documented F2 and F1 counts of 36 and 11. See the
[release verification](../../evidence/publication_task_0010.md#published-cpu-image).

NO_PRIMARY_PROGRESS_CYCLES: 0
