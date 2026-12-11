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

Results follow below this section once the runs exist.
