# task_0004 — Run a pinned bioimage.io model as a second engine

## Status
planned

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
Planned.
NO_PRIMARY_PROGRESS_CYCLES: 0
