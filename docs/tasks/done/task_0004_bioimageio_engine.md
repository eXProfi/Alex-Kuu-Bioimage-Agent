# task_0004 — Run a pinned bioimage.io model as a second engine

## Status
done

## Goal
Segment with a published BioImage Model Zoo model selected by RDF ID and
version, after the model passes its own packaged test, producing the same run
artifacts as Cellpose.

## Requirements
R-10; capability row "Run a bioimage.io model"; depends on task_0002.

## Scope
`src/bioimage_agent/engines/bioimageio.py`, `bia models pull`, model cache
under the ignored `.cache/models`, Docker image bakes the pinned model.

## Acceptance
At activation choose a 2D nuclei instance-segmentation model in the
bioimage.io collection with a permissive licence and torchscript or
pytorch_state_dict weights; record ID, version, licence and SHA-256 in
`docs/VERSIONS.md`. `bia models pull` verifies the checksum and runs the
model's test tensors within the declared tolerance; a tampered file returns
`MODEL_INVALID`. `bia segment F2 --engine bioimageio` produces labels, CSV,
overlay and manifest with the model identity; MCP `segment` accepts the engine.

## Contracts
Engine name `bioimageio`; manifest `engine.model` block with RDF ID, version,
weights format and SHA-256.

## Checks
Model self-test, F2 run through CLI and MCP, checksum tamper test.

## Risks
Some models need post-processing (for example StarDist polygon NMS) outside
the RDF; prefer a model whose output is directly an instance or semantic mask,
and document the choice.

## Result
Done 2026-12-10. Model chosen at activation: `affable-shark` 1.2
(NucleiSegmentationBoundaryModel, CC-BY-4.0, TorchScript); foreground and
boundary maps become instances by a seeded watershed recorded in
`effective_params.postprocessing`. Rejected: naked-rabbit (SAM licence),
happy-elephant (non-commercial), sneaky-panda (3D), merry-gorilla (needs
Cellpose architecture code). Pins (size and SHA-256 of `rdf.yaml`, weights and
test tensors) live in `engines/bioimageio.py` and are repeated in
`docs/VERSIONS.md`; TorchScript only, so no package Python code is imported.
Runtime: `bioimageio.core` 0.12 for RDF validation, declared preprocessing and
halo tiling; the self-test replays the packaged test tensors with the RDF
tolerance.

Evidence (`docs/evidence/bioimageio_task_0004.md`): `bia models pull` 4 files
verified, self-test 0/131072 elements out of tolerance (max |diff| 1.37e-6);
F2 through CLI 36 objects, F1@0.5 = 1.0 against ground truth, `reproduce`
identical; MCP smoke `--offline --engine bioimageio` 16/16 over stdio and
against `docker run -i` (`mcp_smoke_task_0004_bioimageio*.json`); one flipped
weights byte gives `MODEL_INVALID` (exit 4) from pull and segment; Docker image
bakes the model through `bia models pull`, `--network none` run gives labels
byte-identical to Windows; Studio engine selector and Inspector model identity
(`engine_bioimageio_task_0004.png`, viewed). Independent verifiers found five
defects, all fixed: CUDA failures now fall back to CPU like Cellpose, engine
parameters this model ignores are listed in `effective_params.ignored_params`
and documented in CLI/MCP/schema text, interrupted downloads leave no partial
files, tests use the ignored `.cache/models`. Gate: `build_product.py` 9/9
(pytest 290, vitest 96), architecture and entrypoint tests, schemas current.
Not provable here: CUDA execution (CPU-only host) and the CI cache step on
GitHub (task_0003 owner gate).
NO_PRIMARY_PROGRESS_CYCLES: 0
