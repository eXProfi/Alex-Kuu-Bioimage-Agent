# Design sets v1 and v2 — Alex-Kuu Bioimage Agent Studio

Generated on 2026-12-09 with the native Codex image tool through the owner's
Codex MCP Dispatcher (project `proj_a2305179-c6bd-4ab0-a1e2-e7a08d3615bd`,
codex-cli 0.155.1). Style references, imported into the dispatcher registry:
Molecular Research Studio concepts `example_01.png`
(asset_4456e4c8-99de-4358-8e10-abc38581aad7) and the 2026-09-24 13:17:41
concept (asset_247ae8d2-cdac-41db-a65a-36e447416978). Panel concepts used the
approved overview as their first reference for continuity.

| File | Screen | Registry asset | SHA-256 |
|---|---|---|---|
| `workspace_overview_v1.png` | Overview tab: viewer, inspector, plane and channel, measurements, MCP mini console, lineage, manifest, jobs, telemetry, exports, activity | asset_758b12f5-219d-45de-8ac5-8e9e3cdf9b90 | 2e1d6364097f79ba7583edcaa5ef3b22e8409bdb77101956646d03ee58f2a0d2 |
| `panel_segmentation_v1.png` | Segmentation tab: engine cards, parameters, compare runs, QC findings, manual correction, undo history, tiles, stage timings, log | asset_e95a74cb-ea27-434c-a765-ca9c1f74d397 | e450feb1b2b65176c47bd699d46004babc6da75128f34a614a17e2d16d08fb22 |
| `panel_agent_mcp_v1.png` | Agent / MCP tab: conversation, tool call inspector, cold start receipt, clients, errors, security, byte budgets, transcript export | asset_5d2d0a6c-9520-4136-bb4e-afffc29baec8 | 8c6c59c1459f088cdabad96907b1297f166ab5296960749f02764a0e3ca78ac1 |
| `panel_runs_evaluation_v1.png` | Runs & Provenance with Evaluation: history, lineage, manifest diff, reproducibility, F1 vs IoU, per-image F1, error overlay, MLflow, drift, area comparison | asset_8f7c841c-db49-4bd7-8882-973082bdec8e | 6236be4c1eb4a45b926f4d40f3129710c4b089a56311c3d1a63a88f7ebc39ceb |
| `panel_batch_deploy_v1.png` | Batch with Deploy: IDR browser, OME-Zarr metadata, batch grid, summary, compute targets, CI pipeline, telemetry, queue, run store, logs | asset_a3679ac1-ef83-4150-a581-2a47da31887a | 656a20752223a7fbba389def9ca4219890b67612d7dad7d886a0bd9cbddffa06 |

The first Segmentation attempt failed with `NATIVE_TOOL_NOT_USED` and was
regenerated once with the same prompt.

Concept corrections decided in the specification ("Visual baseline, layout and
behavior"): Cellpose model labels read `nuclei`; `omero-ml / unet` reads
`bioimage.io / unet`; the `engie` typo is an artefact; the queue reads
"1 running / 8 queued"; all IDs, counts and timings are illustrative until task
evidence replaces them.

## Design set v2 (2026-12-09)

Requested by the owner after the usability review: engineering panels move to
their own tab group, scientist tabs and project management come first, plus
three new screens. References: the v1 overview and one v1 panel each.

| File | Screen | Registry asset | SHA-256 |
|---|---|---|---|
| `panel_home_wizard_v2.png` | Home: quick analysis stepper, drop zone, auto-detection, preset cards, results summary, auto report, recent projects, watch folder, help | asset_37860b18-36c4-4665-b094-e3d23ca7ab16 | 7e8c4c2f548cd3606b8982e1e64f8da4a910d12023f302e21a2586222fdf78f7 |
| `panel_experiment_stats_v2.png` | Experiment: plate layout, conditions, import, results by condition, statistics, per-well heatmap, QC, figures, methods text, data export, sample gallery | asset_3847b0ee-42d0-4bde-baef-944c861e11d1 | ef46c57c59928991cfe511513ae8f30a34c9cf444255b04ab6e8470e721ead9b |
| `panel_training_v2.png` | Training: teach the model, training data, active learning, training run, compare and gate, model registry, object classifier, lineage, compute, log | asset_f71fd7fd-f6d6-4faf-8c77-1c7c95cfec32 | 0ff0d74f420345d36388fed31f4be680d5ba38a1f1c997706b9094cff870e466 |

The v2 concepts show navigation v2 (scientist tabs first, an "Engineering"
group after a divider). The v1 concepts keep their content and density
authority; their tab rows are superseded. Corrections to v2 are listed in the
specification.
