# Training, registry and classifier evidence — task_0015

## Frozen thresholds (recorded 2026-12-10, before any training run)

These rules were written into this file, and into the code constants named in
the last column, before the first training run of any kind (dry runs
excluded). They are not changed after the numbers are known.

| Item | Frozen value | Where in code |
|---|---|---|
| Fixture F4 | BBBC038 v1 (Data Science Bowl 2018, stage 1 train, CC0 1.0): the 20 bright-field H&E tissue images of size 256 × 320, pinned image by image and mask by mask by SHA-256 | `src/bioimage_agent/groundtruth/f4_bbbc038.json` |
| Why F4 | The production Cellpose `nuclei` model is not trained for dark nuclei on a bright H&E background; its F1@0.5 on these images is the number to beat | — |
| Corrections | Ground-truth masks of F4 imported through the manual-edit path (`import_labels` on a Cellpose run of the image), so each correction is an ordinary `manual-edit` run with a parent | `App.import_labels` |
| Training set | Latest manual-edit correction of each image in the project; at least **3** corrected images | `TRAINING_MIN_IMAGES = 3` |
| Split | By image, never by object: images ordered by SHA-256 of `"0:<image key>"` (seed 0), the first `max(1, round(0.2 · n))` go to validation, so an image's place in the order depends only on its key | `TRAINING_SEED = 0`, `TRAINING_VAL_FRACTION = 0.2` |
| Base model | The production model at the start of the run (Cellpose 3.1.1.3 `nuclei` for the first run) | `CELLPOSE_PIN = "3.1.1.3"` |
| Default hyperparameters | 100 epochs, learning rate 0.005, weight decay 1e-5, batch size 8, AdamW, Cellpose `train_seg` schedule | `TrainingHyperparameters` |
| Metric | F1 at IoU 0.5 (task_0005 matching: one-to-one Hungarian assignment, all objects counted), summed over the validation images | `evaluation.score_image` |
| **Promotion gate** | Candidate F1@0.5 on the validation images − production F1@0.5 on the same images **≥ 0.03**, and **no** validation image whose F1@0.5 drops by **more than 0.02** | `GATE_MIN_IMPROVEMENT = 0.03`, `GATE_MAX_IMAGE_DROP = 0.02` |
| Promotion effect | New runs only; every run records the model version it used; rollback restores the previous production model for new runs; old runs keep their recorded version | `ModelRegistry` |
| Classifier | Histogram gradient boosting on measurement features; ≥ **5** examples per class; 30 % of each class held out (seed 0); held-out accuracy must be **≥ 0.80** for the classifier to pass | `CLASSIFIER_MIN_EXAMPLES = 5`, `CLASSIFIER_ACCURACY_THRESHOLD = 0.8` |
| Classifier proof data | F3 (BBBC039, CC0) Cellpose objects labelled from the ground truth: `single` (one GT nucleus, IoU ≥ 0.5), `merged` (covers ≥ 2 GT nuclei by ≥ 50 % each) and `fragment` (no GT nucleus with IoU ≥ 0.5 and none merged) | — |

## F4 segmentation and registry

The original Studio W8 run used 14 corrected F4 images (11 train, 3 validation). CUDA job
`train_67af5f5b0331` on an NVIDIA GeForce RTX 3090 completed 100 epochs in 40.6 s
of recorded training time. Candidate `v1` improved F1@0.5 from 0.0000 to 0.5045.
The validation image deltas were +0.3741 (`0121d6759c5a.png`), +0.7458
(`1631352dbafb.png`) and +0.6667 (`1e488c42eb1a.png`). Pause and resume are
recorded in the job log. Studio promoted `v1`, then stopped job
`train_4175dcad30d1` at epoch 3. Its checkpoint `v2` improved overall by
0.0088 and regressed `1e488c42eb1a.png` by 0.0580. Promotion was refused
and Studio rejected `v2`. Studio exported `v1` as a valid bioimage.io package
and rolled back to `base` at registry revision 5.
[Compare passing model](training_task_0015_w8__compare_v1.png) ·
[Compare stopped model](training_task_0015_w8__compare_v2.png) ·
[Registry](training_task_0015_w8__registry.png)

A separate CLI run used 16 corrected F4 images (13 train, 3 validation). The
100-epoch CUDA job `train_102461ad0c2f` took 28 s of recorded training time and
improved F1@0.5 from 0.0000 to 0.5882. All three validation images improved
(+0.4476, +0.7826 and +0.7000). Registry promotion rejected a stale revision,
then succeeded at revision 3. A segmentation manifest recorded `v2` after
promotion. A new manifest recorded `base` after rollback at revision 4, while
the earlier manifest retained `v2`. The exported `v2.zip` passed
`bioimageio.spec` validation and its CPU tensor self-test with zero mismatched
elements out of 196,608 and zero maximum absolute difference. Running
`train.bat` from `C:\` exited 0 after 20 CUDA epochs and registered `v4` in
the same CLI run store. The preceding five-epoch CPU run registered a candidate
and logged a lock-release error.

The original W8 Playwright attempt reached the axe check after comparing,
promoting, stopping, rejecting, exporting, rolling back and applying a clicked
size classifier. Axe reported one serious finding, keyboard access to the
scrolling Training log. The attempt ended before the Measurements check.
The Training log now opts into the shared panel's keyboard scrolling.
[Training log](training_task_0015_w8__log.png)

## F3 object classifier

The frozen F3 example CSV contains 127 Cellpose objects across 10 runs
(87 single, 29 merged and 11 fragment). Its SHA-256 is
`17f9940614057bee022d1b8e377b3903dbb7e3d5b711c1e305915bc280b08f5e`.
The original classifier scored 29/38 (0.763158) on the held-out examples.
The balanced-weight attempt scored 28/38 (0.736842).

The smaller minimum leaf size is computed from support in the training split
and allows the model to learn distinct groups within a rare class. The frozen
acceptance attempt used the same CSV, stratified split, seed 0, and threshold
of 0.80. It produced `clf_4ae0d6a89c21` as `model.skops`. Accuracy remained
29/38 (0.763158), two correct predictions short of the gate. The original CLI
application recorded class fractions and the Measurements class column.
The separate Studio W8 clicked-size classifier scored 6/6 in its held-out
examples. F3 quality acceptance remains open.
[Studio classifier](training_task_0015_w8__classifier.png)

| F3 actual class | Predicted single | Predicted merged | Predicted fragment |
|---|---:|---:|---:|
| single | 23 | 3 | 0 |
| merged | 3 | 5 | 1 |
| fragment | 1 | 1 | 1 |

### Cross-validated feature revision (2026-12-15)

This attempt kept the frozen protocol: the same CSV (SHA-256 checked), the
classes defined from ground truth, the stratified 30 % split with seed 0,
and the 0.80 threshold. Model selection used only the 89 training examples
(61 single, 20 merged and 8 fragment). The 38 held-out rows were removed
before any feature was computed. Each configuration was scored with
stratified 5-fold cross-validation repeated 10 times (seed 0). The score is
mean accuracy ± standard error over the 50 folds. Always predicting
`single` scores 0.685. The table summarizes all 52 configurations. Numbers
in brackets are log entries.

| Configuration (HGB unless noted) | CV accuracy |
|---|---:|
| Previous model: 12 measurement features, 200 iterations, learning rate 0.1, support-based leaf size [1] | 0.698 ± 0.011 |
| One added candidate each: `touches_border`, run-relative size and intensity, extent and aspect, inscribed ratio, concavity depth, distance-transform cores, intensity peaks, intensity CV, rim ratio, contrast [2-11] | 0.694-0.725 |
| Shape group / intensity group / all 13 candidates [12-14] | 0.709 / 0.703 / 0.744 |
| Previous features with leaf 5 or 10, 50 iterations, learning rate 0.05, depth 3, L2 1.0, balanced weights and combinations [15-23] | 0.680-0.715 |
| All candidates or subsets with leaf 10/15, learning rate 0.05/0.1, 50/100/200 iterations, depth 3, L2 1.0, balanced weights [24-42] | 0.728-0.760 |
| Production code, 21 default features: previous boosting settings [47] | 0.740 ± 0.013 |
| Production code, 21 default features: leaf 4 / 6 / 8 / 10, learning rate 0.05, 100 iterations [52, 44, 49, 51] | 0.761 / 0.744 / 0.744 / 0.758 |
| Production code, 21 default features: leaf 10, learning rate 0.1, 50 iterations; support-based leaf with depth 3, L2 1.0 or 50 iterations [43, 48, 45, 46] | 0.744-0.760 |
| **Chosen**: production code, 21 default features, support-based leaf, learning rate 0.05, 100 iterations [50] | **0.749 ± 0.014** |

The features drove the cross-validation gain. Boosting settings moved scores
within about one standard error. Distance-transform core counts and
intensity peak counts added nothing: all candidates without them scored
0.758 [41], against 0.756 with them [25]. Under the declared rule, the selected
configuration is within one standard error of the best score (0.761 ± 0.014).
It also makes the fewest changes to the previous model. It keeps the
support-based leaf size and its rare-class regression test. The selection
was recorded before the final evaluation.

The classifier now uses `touches_border` and 8 descriptors in addition to
the 12 previous measurement columns. The descriptors are
`area_to_median`, `intensity_to_median`, `extent`, `inscribed_ratio`,
`concavity_depth`, `intensity_cv`, `rim_ratio` and `contrast_ratio`. The
classifier computes them during training and application from the run's
measurement table, label image and SHA-256-checked analysis plane.
`bia.measurements/1` is unchanged. Earlier runs can still be classified.
Classifiers that use image descriptors report a clear error when the image
cannot be read. Boosting uses 100 iterations at learning rate 0.05.

The single final held-out evaluation used `bia classify train` with the
frozen CSV on a copy of the F3 run store. It produced `clf_e889217cb69f`,
which scored **28/38 (0.736842)** and **did not pass** the 0.80 threshold.
That score is one fewer correct prediction than the previous 29/38. With 38
held-out examples, one standard error is about 0.07. The two results are
not statistically distinguishable. The cross-validation gain did not appear
in this held-out sample. No second evaluation was run. F3 acceptance item 7
remains open. Permutation importance on the held-out examples ranked
`solidity`, `concavity_depth`, `max_intensity`, `rim_ratio` and
`major_axis_px` first. Applying the classifier to two F3 runs measured
before this change succeeded.

The Studio W8 Playwright scenario (`web/e2e/training.spec.ts`, Chrome)
passed in 3.4 minutes on a fresh 14-image F4 store. The clicked size
classifier used the 21 default features and scored 6/6. Two earlier
attempts stopped before the classifier step for environment reasons. In the
first, CUDA PyTorch could not load its DLLs from the long venv path. In the
second, the job-status request was reset while training was paused.
Screenshots from this run stayed in scratch and did not replace the
evidence images.

| F3 actual class | Predicted single | Predicted merged | Predicted fragment |
|---|---:|---:|---:|
| single | 22 | 4 | 0 |
| merged | 4 | 5 | 0 |
| fragment | 1 | 1 | 1 |

## Combined Studio verification (2026-12-11)

The complete W8 Chrome scenario passed with the 14-image F4 workspace
(11 training, 3 validation). The RTX 3090 ran 100 epochs in 26.48 seconds
of recorded epoch time. The candidate improved F1@0.5 by 0.515556,
passed its promotion gate, and served as production until rollback. The
second candidate stopped at epoch 3 and promotion refused its 0.01076
improvement. Rollback restored base while Studio kept the inspected
version selected. The bioimage.io export validated and its CPU self-test
had zero differing values. Axe reported zero serious violations, including
the now keyboard-focusable training log. W8's size-class example scored
6/6 and appeared in Measurements; the frozen F3 result above is separate.

A live MCP client checked `models` list/describe and the CUDA job against
REST. The cold tool catalog occupied 8,079 bytes of its 8,192-byte budget.

In Experiment, two of three analyzed runs were classified with the W8
size model. Chrome matched the REST results (5 small, 1 medium, 21 large,
or 18.5%, 3.7%, 77.8%). Excluding one classified well updated the
display to one classified run out of two included runs and recomputed
the fractions from the remaining run.
[Experiment class fractions](training_task_0015_class_fractions.png).
