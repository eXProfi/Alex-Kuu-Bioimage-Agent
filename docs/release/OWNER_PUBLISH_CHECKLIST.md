# Owner publish checklist — v0.1.0

Everything below makes the project public or changes something outside this
machine. No agent has run any of it. Every step marked
**requires owner approval** runs only after the owner approves that step at
that moment (task_0010 card, "Every public action requires the owner's
explicit approval at that moment"). The local preparation is recorded in
[publication_task_0010.md](../evidence/publication_task_0010.md).

The commands use a POSIX shell (Git Bash on Windows) from the repository root,
with the GitHub CLI (`gh` 2.106 was used to check the flags) logged in as the
owner. Replace the placeholders first:

```sh
OWNER=<github-user-or-organisation>       # for example the owner's GitHub login
REPO=Alex-Kuu-Bioimage-Agent              # repository name
IMAGE=ghcr.io/$(echo "$OWNER/$REPO" | tr '[:upper:]' '[:lower:]')   # what the CI publish job pushes
```

## 0. Decide before anything is public (local, no public effect)

These are decisions, not commands to run blindly.

1. **Commit author identity.** All 27 commits carry the same author name and a
   personal e-mail address (`git log --format='%an <%ae>' | sort -u`). Pushing
   publishes both. Choose one:
   - accept it;
   - or rewrite the history before the first push with a mailmap
     (`git filter-repo --mailmap my.mailmap`, a separate tool; this rewrites
     every commit ID and needs the owner's decision);
   - and for future commits use the GitHub no-reply address
     (`git config user.email <id>+<login>@users.noreply.github.com`).
2. **Local paths in evidence.** Eight evidence JSON files and one task card
   contain absolute Windows paths of the development machine, which show the
   Windows user name and the folder layout:
   `git grep -l -i -E 'C:(\\\\|\\|/)Users|f:(\\\\|\\|/)workspace'`. No secret was
   found; the only key-like string is the test dummy
   `sk-ant-test-not-a-real-key-…` in `tests/product/test_agent.py`. Keep the
   paths, or redact them in a commit before the push.
3. **Repository contents.** The engineering tooling (`.agents/`, `.claude/`,
   `rules/`, `tools/deepseek-worker/` with its wheel, `third_party/caveman/`)
   becomes public too. Its licences are listed in
   [THIRD_PARTY.md](../../THIRD_PARTY.md#repository-tooling-not-part-of-the-product).
4. **README placeholders.** Once the repository name is fixed, replace
   `OWNER` in the README's clone URL and image name, then commit:
   `sed -i -e "s#github.com/OWNER/Alex-Kuu-Bioimage-Agent#github.com/$OWNER/$REPO#" -e "s#ghcr.io/OWNER/alex-kuu-bioimage-agent#$IMAGE#" README.md`.
5. **Optional local rebuild.** The local `bioimage-agent:cpu` image predates
   tasks 0005–0015. Rebuilding it, and building the CUDA image, needs at least
   15 GB free in the Docker VM. `docker builder prune` would reclaim about
   21 GB of build cache, but it also removes other projects' caches, so that
   is the owner's decision. CI builds the published image from the tag either
   way.

## 1. Create the repository — **requires owner approval**

```sh
gh auth status
gh repo create "$OWNER/$REPO" --public \
  --description "Reproducible nuclei segmentation and measurement on open microscopy data: Studio, CLI and product MCP server" \
  --source . --remote origin --disable-wiki
```

No `--push`: the push is the next, separate step. Use `--private` instead of
`--public` if the owner wants a private CI run first; task_0003 accepts a
private repository.

## 2. Push `main` and run CI — **requires owner approval**

Before this step, `main` must contain the task_0010 commit (README, CITATION,
release notes, the `mcp_smoke.py` fix) and any decisions from step 0.

```sh
git checkout main
git push -u origin main
RUN_ID=$(gh run list --workflow ci.yml --branch main --limit 1 --json databaseId --jq '.[0].databaseId')
gh run watch "$RUN_ID" --exit-status
gh run download "$RUN_ID" -D ci-artifacts \
  -n bia-run-f2 -n mcp-smoke -n sbom -n overview-screenshot -n kind-job-log
```

Expected: `lint`, `web`, `test` (Ubuntu and Windows), `docker` and
`kubernetes` pass, and the five artifacts download. The `publish` job is
skipped, because this is not a tag. Keep `ci-artifacts/` outside the
repository, or attach the files to the release in step 5.

The deliberately red run that task_0003 requires — **requires owner
approval**:

```sh
git switch -c ci-red-check
printf 'x=1\n' >> src/bioimage_agent/measure.py             # fails `ruff format --check`
git commit -am "CI red check (to be deleted)"
git push -u origin ci-red-check
RED_ID=$(gh run list --workflow ci.yml --branch ci-red-check --limit 1 --json databaseId --jq '.[0].databaseId')
gh run watch "$RED_ID" --exit-status; echo "exit $? (expected non-zero, lint job red)"
git switch main && git branch -D ci-red-check && git push origin --delete ci-red-check
```

Then add the CI badge under the README title and push it — **requires owner
approval**:

```sh
BADGE="[![CI](https://github.com/$OWNER/$REPO/actions/workflows/ci.yml/badge.svg)](https://github.com/$OWNER/$REPO/actions/workflows/ci.yml)"
sed -i "1a\\
\\
$BADGE" README.md
git commit -am "README: CI badge" && git push
```

## 3. Optional: connect Zenodo before the release — **requires owner approval**

Zenodo archives a GitHub release only if its GitHub integration is enabled
for the repository *before* the release is published. This is a web action:
log in at https://zenodo.org, open *Account → GitHub*, sync, and switch the
repository on. Skip this step if no DOI is wanted.

## 4. Tag `v0.1.0` and publish the CPU image to GHCR — **requires owner approval**

```sh
gh variable set PUBLISH_IMAGES --body true --repo "$OWNER/$REPO"
git tag -a v0.1.0 -m "Bioimage Agent Studio 0.1.0"
git push origin v0.1.0
TAG_RUN=$(gh run list --workflow ci.yml --branch v0.1.0 --limit 1 --json databaseId --jq '.[0].databaseId')
gh run watch "$TAG_RUN" --exit-status
```

The tag run repeats every job and then runs `publish`, which pushes
`$IMAGE:0.1.0` and `$IMAGE:latest` with an SBOM and provenance. The image tag
`0.1.0` matches the release tag `v0.1.0` (card contract). GHCR creates the
package as private. To make it public, open *Packages →
alex-kuu-bioimage-agent → Package settings → Change visibility → Public* on
GitHub. This web action also **requires owner approval**. Afterwards, check
from a machine that is not logged in to GHCR:

```sh
docker run --rm --network none --entrypoint sh "$IMAGE:0.1.0" \
  -c "bia demo-data && bia segment file:demo/f2_synthetic.ome.tif --engine cellpose"
# expected: objects: 36, area_um2 median 35.88, mean 40.99
```

To stop further image pushes, run `gh variable set PUBLISH_IMAGES --body false
--repo "$OWNER/$REPO"`.

## 5. Create the GitHub release — **requires owner approval**

The release notes use repository-relative links, which do not resolve in a
release body. Rewrite them to the tagged blob URLs, then create the release
with the F1-S overlay attached:

```sh
BASE="https://github.com/$OWNER/$REPO/blob/v0.1.0"
sed -e "s#](\.\./\.\./#]($BASE/#g" \
    -e "s#](\.\./#]($BASE/docs/#g" \
    -e "s#](OWNER_PUBLISH_CHECKLIST\.md#]($BASE/docs/release/OWNER_PUBLISH_CHECKLIST.md#g" \
    docs/release/v0.1.0.md > ../release-notes-v0.1.0.md
gh release create v0.1.0 --verify-tag \
  --title "Bioimage Agent Studio 0.1.0" \
  --notes-file ../release-notes-v0.1.0.md \
  docs/evidence/publication_task_0010_f1s_overlay.png
```

Optionally also attach the CI artifacts from step 2, for example the SBOM:
`gh release upload v0.1.0 ci-artifacts/sbom/*`.

## 6. Optional: record the Zenodo DOI — **requires owner approval**

When step 3 was done, Zenodo mints a DOI for the release within minutes; it
appears on the Zenodo upload page. Add it to `CITATION.cff` and the README,
then push:

```sh
DOI=10.5281/zenodo.<number>
printf 'doi: %s\ndate-released: %s\n' "$DOI" "$(date +%F)" >> CITATION.cff
git commit -am "Citation: Zenodo DOI for v0.1.0" && git push
```

## 7. After publication (local bookkeeping)

- Re-run the link check and the README Docker demo against `$IMAGE:0.1.0` and
  record the results in the task_0010 card.
- Record the CI run URL, the artifact names, the GHCR digest
  (`docker buildx imagetools inspect "$IMAGE:0.1.0"`) and, if made, the DOI in
  the card. Then move the card to `done/` and update the task index and R-16
  in the specification.
- Unblock task_0003 (green and red runs exist) and the GitHub parts of
  task_0008 (`kind-job-log`).
