# task_0001 — Prepare requirements and the first slice

Design task: specification

## Status
done

## Goal
Turn the brief of 2026-12-09 ("a small public demo project in Python: napari or
Cellpose segmentation on open data from bioimage.io or IDR, an MCP server or
agent that runs the analysis from a natural-language request, a Docker image
and CI") into an implementable headless product specification and outcome cards.

## Requirements
Brief from the owner, 2026-12-09. Target audience: an AI-engineering role at a
research institute that asks for complete AI systems, LLM and agentic
integration, containers, CI/CD, GPU environments, observability, MLOps tools,
bioimage data and FAIR outputs. Requirement IDs R-01 to R-27 in the
specification.

## Scope
`docs/TECHNICAL_SPECIFICATION.md`, `docs/design/` and task cards task_0001 to
task_0015.
Non-product work: no code, no runtime, no downloads, no publication.

## Acceptance
The specification declares a graphical workstation with viewed workspace and
panel concepts, workstation scenarios, control contracts, an MCP
cold-to-result transcript design, failure examples, the capability map linked
to concept regions, selected file formats with their
recipients (napari, Fiji, spreadsheet tools, MLflow, container registries) and
a requirements map in which every requirement has an owning planned card.

## Contracts
Run manifest `bia.run/1`, measurement table `bia.measurements/1`, MCP tool set
and byte budgets, error codes and authorization rules are defined in the
specification sections "Architecture and connection contracts" and "Delivery
and MCP coverage". Implementation freezes their files in task_0002.

## Checks
`python scripts/validate_tasks.py --spec-ready` and `python
scripts/validate_tasks.py` were run after authoring; results are recorded in
the Result section.

## Risks
External identifiers (IDR image 6001240 in idr0062A, the Cellpose 3.x `nuclei`
model, the bioimage.io model for task_0004 and the annotated set F3) come from
public documentation and were not fetched during specification. Each owning
card re-verifies reachability, licence and checksum at activation.

## Result
Completed 2026-12-09 in two steps. First a headless specification; then, on
the owner's request for a detailed interface like Molecular Research Studio,
design set v1 was generated with Codex Image through the Codex MCP Dispatcher
(`docs/design/`, five concepts with registry asset IDs and SHA-256 in
`docs/design/README.md`), all five were viewed, and the specification was
revised to a graphical workstation with task_0011 and task_0012 added.
After the owner's usability decision, design set v2 (Home, Experiment,
Training with navigation v2) was generated and viewed, and task_0013 to
task_0015 were added.
Specification status READY; structural handoff check and task lifecycle
validation passed. Next action: activate task_0002 after verifying fixture F1
reachability and pinning dependency versions.
NO_PRIMARY_PROGRESS_CYCLES: 0
