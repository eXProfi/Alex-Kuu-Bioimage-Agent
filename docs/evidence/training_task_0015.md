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
