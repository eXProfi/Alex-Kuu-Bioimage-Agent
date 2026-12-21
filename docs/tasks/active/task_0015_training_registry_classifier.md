# task_0015 — Training: teach the model from corrections, active learning, model registry and object classifier

## Status
blocked

## Goal
Let a scientist adapt segmentation to a new sample type by correcting a few
images and pressing Teach the model, with automatic split, training,
comparison, a promotion gate, rollback and export; and train a small object
classifier by clicking examples, as in `docs/design/panel_training_v2.png`.

## Requirements
R-25, R-26; capability rows "Teach the segmentation model", "Choose what to
annotate next", "Manage model versions", "Classify objects by examples";
journeys J9, J10; workstation scenario W8; controls C21–C23; MCP tool
`models`; entrypoint `train.bat`. Depends on task_0011 (corrections become
training data) and task_0005 (evaluation metrics); task_0008 for sending
training to a cluster.

## Scope
Backend: `training` (Cellpose fine-tuning from the production model; GPU job;
pause and stop with checkpoint), `active` (uncertainty ranking with reasons),
`registry` (versions, statuses, revisioned `registry.json`, promotion gate,
rollback, bioimage.io package export validated by `bioimageio.spec`),
`classifier` (histogram gradient boosting on measurement features, `skops`
format), App operations `start_training`, `set_model_status`,
`train_classifier`, `apply_classifier`, `models`; CLI `bia train`, `bia models`,
`bia classify`; `train.bat`; `docs/project-entrypoints.json` `training: true`.
Web: Training tab S15. Fixture F4 chosen at activation: an image set where the
pretrained model underperforms, with a licence that allows redistribution of
corrected labels.

## Delivery Check

| Field | Value |
|---|---|
| Kind | outcome |
| Primary result | W8 on F4: corrections become a training set, a candidate trains on GPU, beats production on held-out images by the frozen margin, is promoted, later runs record it, and rollback restores the previous model |
| Why now | Pretrained models fail on new sample types; training, evaluation, versioning and deployment are named duties of the target role |
| First proof | `bia train --project F4 --epochs 5 --dry-run` prints the split, base model and job plan; then a 5-epoch run produces a candidate in the registry |
| Cycle budget | 600 focused minutes |
| Stop condition | Acceptance passes; frozen thresholds recorded before the first full training run |

## Acceptance
1. Saving corrections in the Segmentation tab adds them to the TrainingSet
   with a split by image (fixed seed); at least 3 corrected images enable
   Teach the model.
2. Training shows live train and validation loss, epoch, GPU use and ETA;
   Pause and Stop work; a stopped run leaves a `stopped` candidate.
3. Before the first full run freeze: promotion requires F1@0.5 on the
   validation images to improve by ≥ 0.03 and no validation image to drop by
   more than 0.02. Compare shows both curves and per-image deltas; a worse
   candidate cannot be promoted and shows the image link.
4. Promote changes the registry with an expected revision; new runs record
   the model version; Roll back restores the previous production model for new
   runs only; old runs keep their recorded model.
5. Active learning lists images ranked by uncertainty with reasons; opening
   one jumps to correction.
6. Export produces a bioimage.io package that `bioimageio.spec` validates
   and that the engine of task_0004 loads and runs on its test tensors.
7. Classifier: with ≥ 5 examples per class, training reports a confusion
   matrix on held-out examples with accuracy at or above the threshold frozen
   at activation; applying it adds a class column to Measurements and class
   fractions to the Experiment tab; the classifier file is `skops`, and loading
   a pickle file is refused.
8. `train.bat` from another working directory runs the same training job as
   the Training tab and writes the same registry entry.

## Contracts
`bia.model/1` (ModelVersion), `bia.registry/1`, `bia.classifier/1`, training
job events in `bia.events/1`.

## Checks
Training smoke on CPU with 2 epochs on F2 in CI; full GPU training on F4
locally with timings; registry revision tests; package validation; classifier
tests; Playwright W8 flow; screenshot compared with the concept.
UI work: original `panel_training_v2.png` viewed; regions Teach the model,
Training data, Active learning, Training run, Compare, Model registry, Object
classifier, Model lineage, Compute, Training log.

## Risks
Overfitting on few images: split by image, report per-image deltas, keep the
gate strict. Training on CPU is slow: show the estimate and offer the cluster
target. Cellpose training API differences between versions: pin the version
and record it in each ModelVersion.

## Result
Integrated the Training workspace, model registry, active learning and
skops object classifier. Application results add a class column to
Measurements and object fractions by condition to Experiment. Experiment
aggregates counts separately per classifier, skips excluded wells and
reports classified-run coverage.

W8 passed end to end on the RTX 3090, including export, rollback,
Measurements and the keyboard-accessible training log. The Experiment
rows and exclusion behavior matched the classifier API in Chrome.

The frozen F3 classifier check remains open. The candidate before
2026-12-15 scored 29/38 (76.32%) with the original split, seed and 0.80
threshold, which requires at least 31/38. The minimum leaf size now
respects minority class support, with a regression test that fails under
the original sizing rule.

2026-12-15 feature revision. Nine object descriptors were added: run-relative
size and intensity, extent, inscribed-circle ratio, concavity depth, intensity
CV, rim ratio, contrast ratio and border contact. Boosting now uses 100
iterations at learning rate 0.05. Every change was chosen only by stratified
5-fold cross-validation repeated 10 times on the 89 training examples. CV
accuracy rose from 0.698 ± 0.011 to 0.749 ± 0.014; the majority-class baseline
is 0.685. The choice was recorded before the one final held-out evaluation,
which scored 28/38 (0.737). With 38 examples one standard error is about 0.07,
so 28 and 29 are not distinguishable. Image descriptors re-read the run's
analysed plane with its SHA-256 checked; when the image is unavailable the
error names the features and suggests a measurement-only classifier.
Classifiers trained earlier still apply. W8 in Chrome passed again (Studio
classifier 6/6); the gate passed with pytest 538.

Blocked 2026-12-15. Cause: under the frozen protocol the cross-validated
accuracy estimate is about 0.75, so reaching 31/38 honestly is not expected.
Attempts: the original classifier, the minority-aware leaf size and the
cross-validated feature revision above. Owner: the project owner decides on a
protocol change, such as a larger labelled example set with a newly frozen
split. Retry signal: an approved new example set; then freeze it, train once
and evaluate once.
See [Training evidence](../../evidence/training_task_0015.md) for the frozen
protocol, the CV log summary, the confusion matrices and the recorded GPU
model gate results.

2026-12-20 image-split protocol, the owner's choice of a larger labelled set.
Building pool `f3b` (160 BBBC039 images: training and validation splits plus
F3) and held-out pool `f3h` (test images 11-50), pinned and documented as
fixtures. One selection rule applied to both pools: every `merged` and
`fragment` object plus a seeded sample of at most twice as many `single`
objects per image. That gave 1,464 building examples (976/308/180) and 324
held-out examples (216/69/39; majority baseline 0.667). Image-grouped 5-fold
CV, repeated 10 times on the building pool, scored 45 configurations. It
chose 11 new image descriptors (protrusions after an opening, concavity
count and others) and learning rate 0.1. CV accuracy rose from 0.753 to
0.790 ± 0.003. The protocol was committed in `d740c51` (`958a9b2` before the
history was redacted for publication) before the
evaluation. `bia classify train` with the new `--held-out` option
(additive `held_out_examples` in `bia.classifier/1`) ran the one held-out
evaluation. It scored **256/324 = 0.790** (Wilson 95 % 0.743-0.831), four
correct short of the 260 that 0.80 needs. Recall: single 0.894, merged
0.609, fragment 0.538. Applying the classifier still fills the Measurements
class column and the Experiment class fractions.

Blocked 2026-12-20. Cause: under the frozen labelling rule, both CV and
the held-out set measure about 0.79. Most `merged` objects are one
well-segmented nucleus plus a small adjacent annotated object, with a
median of 31 px and about 5 % of the object. They are hard to tell apart
from `single` by object features. More examples of the same kind are not
expected to close the gap. Attempts: the 38-example F3 check (29/38, 28/38)
and the image-split protocol above. Owner: the project owner decides
whether the classifier acceptance changes. Options include a labelling rule
that ignores tiny second nuclei, or another threshold or example set,
followed by a new freeze and one evaluation. Retry signal: an approved
change to the classes, labelling rule or threshold.

NO_PRIMARY_PROGRESS_CYCLES: 0
