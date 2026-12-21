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

### New frozen protocol: larger example set split by image (2026-12-20)

The project owner chose a larger labelled example set with a newly frozen
protocol. This section was written and committed before the one held-out
evaluation it describes. The classes, the labelling rule and the threshold
are unchanged: `single`, `merged` and `fragment` as defined in the frozen
thresholds above, and held-out accuracy ≥ **0.80**
(`CLASSIFIER_ACCURACY_THRESHOLD`). The 38-example F3 check above is
superseded and is not run again.

**Pools, split by image.** The two pools share no image.

| Pool | Ground-truth set | Images | Pin file (SHA-256) |
|---|---|---:|---|
| Building: example and model selection only | `f3b`: every name of BBBC039 `metadata/training.txt` (100) and `metadata/validation.txt` (50), then names 1-10 of `metadata/test.txt` (the F3 images) | 160 | `src/bioimage_agent/groundtruth/f3b_bbbc039.json` (`c3810ad0a74b0425e2be69b804fead4334e8b6401a4d686e921698631b15ec56`) |
| Held-out: the final evaluation only | `f3h`: names 11-50 of `metadata/test.txt` (11-30 are the b20 images) | 40 | `src/bioimage_agent/groundtruth/f3h_bbbc039.json` (`ee1c7ca0fd90579423692e91538b098d4ac8ee194b9ac067e2a8b941735d59ab`) |

The pins of the 10 F3 names and the 20 b20 names equal the earlier pin files.
`bia fixtures fetch f3b` and `bia fixtures fetch f3h` verified all 400 files
(about 148 MB). Every image was segmented through the product with Cellpose
3.1.1.3 `nuclei` and its default parameters on the CPU (`bia eval --gt f3b
--engine cellpose --segment-missing`, then the same for `f3h`). The two
evaluations supplied the run of each image. Their segmentation F1@0.5 is
0.952 (f3b) and 0.954 (f3h).

**Labels.** `scripts/classifier_examples.py build` labels every Cellpose
object from the ground-truth instance mask. An object is `merged` when it
covers at least two ground-truth nuclei by at least 50 % of each nucleus's
area (checked first). Otherwise it is `single` when one nucleus has IoU ≥ 0.5
with it, and `fragment` when neither holds.

**Original 127-object rule.** It can be established only in part. The
builder of the old CSV was never committed, and no classifier record of it
survives. On the 10 F3 images this labelling yields exactly 29 `merged` and
11 `fragment` objects, the counts of the old CSV. So the old CSV held every
`merged` and `fragment` object. How its 87 `single` objects were drawn from
about 1,000 is not recorded. The `single` sampling below is therefore newly
defined.

**Selection rule**, applied unchanged to both pools before any training.
Per image, it takes every `merged` and `fragment` object. It adds
min(singles, 2 × (merged + fragment)) `single` objects, drawn without
replacement. The generator is NumPy `default_rng`, seeded with the first 8
bytes of SHA-256(`"0:<image name>"`). The `single` share is at most 2/3, below
the required 0.685.

| Pool | Images with examples | Detected single / merged / fragment | Selected single / merged / fragment | Examples | Majority baseline |
|---|---:|---|---|---:|---:|
| Building (f3b) | 140 of 160 | 17,166 / 308 / 180 | 976 / 308 / 180 | 1,464 | 0.6667 |
| Held-out (f3h) | 33 of 40 | 4,155 / 69 / 39 | 216 / 69 / 39 | 324 | 0.6667 |

Images without a `merged` or `fragment` object contribute no example.
Example files (`run_id,label,class,image`; the run IDs belong to the run
store that produced them; committed byte for byte):

| File | Bytes | SHA-256 |
|---|---:|---|
| [`training_task_0015_examples_f3b.csv`](training_task_0015_examples_f3b.csv) | 138,179 | `e542acbc48fd6008912fb9f0653d9861cca4f7bca7156cc143d10f1c84e5601d` |
| [`training_task_0015_examples_f3h.csv`](training_task_0015_examples_f3h.csv) | 30,591 | `ef3140948f1219f8339be0306868866892e5f8fcc4cc142a803ee6d288799020` |

**What `merged` means here.** This was measured on the building pool only,
on 129 `merged` objects of its first 60 images. The smaller covered nucleus
has a median area of 31 px. The object's best IoU with one nucleus has a
median of 0.87. In 124 of the 129 objects, the small nucleus touches the
large one. Most `merged` objects are one well-segmented nucleus plus a
small adjacent annotated object, about 5 % of the object's area. This
sets a ceiling for any object classifier under this labelling rule.

**Model selection.** Only the 1,464 building examples were used. The method
is `StratifiedGroupKFold` with 5 folds and image groups, repeated with
seeds 0-9 (50 folds). The score is mean accuracy ± standard error over the
folds. Features come from the product's own feature path. Declared rule:
take the best mean. Among configurations within one standard error of it,
take the one with the fewest changes to the classifier as it stood when
selection began. A change is a feature added or removed, or a boosting
setting changed; a tie goes to the higher mean.

That starting classifier was 21 features, 100 iterations, learning rate
0.05 and the support-based leaf size. Eleven candidate image descriptors
were added to the product for this selection, in four exploratory rounds
(39 scorings): opening loss, opened parts, protrusion ratio and protrusion
count at an opening of 0.35 equivalent radii; opening loss and protrusion
ratio at 0.5 radii; concavity count; intensity peaks; bright-spot ratio; dim
share; and neighbour contact. The definitive grid below rescored every
configuration in one run with the final code. Exploratory scores of the same
configuration were identical. The two exploratory "every candidate" rows,
with 5 and 8 candidates, scored 0.7757 and 0.7857. Reproduce it with
`python scripts/classifier_examples.py cv <repo>/docs/evidence/training_task_0015_examples_f3b.csv`
against a store that holds the runs.

| # | Configuration (changes to the starting classifier) | Changes | CV accuracy |
|---:|---|---:|---:|
| 1 | starting classifier (production on 2026-12-20) | 0 | 0.7528 ± 0.0032 |
| 2 | + opening_loss | 1 | 0.7735 ± 0.0027 |
| 3 | + opened_parts | 1 | 0.7528 ± 0.0032 |
| 4 | + defect_count | 1 | 0.7610 ± 0.0027 |
| 5 | + peak_count | 1 | 0.7534 ± 0.0025 |
| 6 | + bright_spot_ratio | 1 | 0.7499 ± 0.0027 |
| 7 | + neighbour_contact | 1 | 0.7558 ± 0.0027 |
| 8 | + protrusion_ratio | 1 | 0.7828 ± 0.0025 |
| 9 | + opening_loss_wide | 1 | 0.7506 ± 0.0027 |
| 10 | + protrusion_ratio_wide | 1 | 0.7547 ± 0.0025 |
| 11 | + protrusion_count | 1 | 0.7770 ± 0.0027 |
| 12 | + dim_share | 1 | 0.7538 ± 0.0028 |
| 13 | + opening and concavity candidates | 3 | 0.7751 ± 0.0029 |
| 14 | + intensity candidates | 2 | 0.7498 ± 0.0026 |
| 15 | + every candidate | 11 | 0.7877 ± 0.0026 |
| 16 | + neighbour contact and opening candidates | 4 | 0.7774 ± 0.0029 |
| 17 | + opening_loss, defect_count | 2 | 0.7751 ± 0.0029 |
| 18 | + opening_loss, opening_loss_wide, protrusion_ratio | 3 | 0.7794 ± 0.0026 |
| 19 | + protrusion_ratio, protrusion_ratio_wide | 2 | 0.7828 ± 0.0024 |
| 20 | + protrusion_ratio, protrusion_count | 2 | 0.7803 ± 0.0026 |
| 21 | + protrusion_ratio, dim_share | 2 | 0.7814 ± 0.0027 |
| 22 | + protrusion_ratio, opening_loss | 2 | 0.7782 ± 0.0025 |
| 23 | + protrusion_ratio, defect_count | 2 | 0.7872 ± 0.0027 |
| 24 | + protrusion and opening family | 5 | 0.7816 ± 0.0025 |
| 25 | + four candidates (opening_loss, protrusion_ratio, defect_count, neighbour_contact) | 4 | 0.7856 ± 0.0027 |
| 26 | + four candidates, 200 iterations | 5 | 0.7846 ± 0.0027 |
| 27 | + four candidates, leaf 40 | 5 | 0.7823 ± 0.0027 |
| 28 | + four candidates, learning rate 0.1 | 5 | 0.7851 ± 0.0026 |
| 29 | + every candidate, 200 iterations | 12 | 0.7888 ± 0.0031 |
| 30 | + every candidate, leaf 40 | 12 | 0.7866 ± 0.0026 |
| 31 | **+ every candidate, learning rate 0.1 (chosen)** | 12 | 0.7903 ± 0.0025 |
| 32 | + four candidates, protrusion_count | 5 | 0.7861 ± 0.0031 |
| 33 | + four candidates, dim_share | 5 | 0.7831 ± 0.0028 |
| 34 | measurement features only | 8 | 0.7258 ± 0.0032 |
| 35 | measurement and table descriptors | 5 | 0.7435 ± 0.0033 |
| 36 | learning rate 0.1 | 1 | 0.7495 ± 0.0027 |
| 37 | 200 iterations | 1 | 0.7526 ± 0.0029 |
| 38 | 300 iterations | 1 | 0.7489 ± 0.0029 |
| 39 | 200 iterations, learning rate 0.1 | 2 | 0.7493 ± 0.0025 |
| 40 | leaf 10 | 1 | 0.7500 ± 0.0028 |
| 41 | leaf 40 | 1 | 0.7530 ± 0.0026 |
| 42 | max depth 4 | 1 | 0.7517 ± 0.0028 |
| 43 | L2 1.0 | 1 | 0.7511 ± 0.0029 |
| 44 | balanced class weights | 1 | 0.7503 ± 0.0034 |
| 45 | max leaf nodes 15 | 1 | 0.7531 ± 0.0026 |

The best mean is 0.7903 ± 0.0025 (#31), so the one-standard-error band
starts at 0.7878. Only #29 (0.7888) and #31 are inside it, both with 12
changes. The tie goes to #31. The narrowest feature sets, #23 (0.7872) and
#15 (0.7877), miss the band. The chosen configuration is now production.
`DEFAULT_FEATURES` holds the 32 features: 12 measurement columns,
`touches_border`, 3 table descriptors and 16 image descriptors. Boosting
uses 100 iterations at **learning rate 0.1** with the support-based leaf
size. The script's `current production code` line scores the product code
itself at 0.7903 ± 0.0025, identical to #31.

**Expectation, written before the evaluation.** The cross-validated estimate,
0.790, is below 0.80. With 324 held-out examples one standard error is about
0.023, so a pass is possible but not expected.

**The one held-out evaluation** goes through the product path. It trains on
every building example and scores the held-out set with the `--held-out`
option added for this protocol (`ClassifierTrainRequest.held_out_examples`;
the runs of the two sets must differ):

    bia classify train <repo>/docs/evidence/training_task_0015_examples_f3b.csv \
        --held-out <repo>/docs/evidence/training_task_0015_examples_f3h.csv --name f3-split --json

It passes when held-out accuracy ≥ 0.80, which needs at least 260 of the 324
examples. The report gives the count, a Wilson 95 % interval, per-class
recall and the confusion matrix. There is no retuning and no second
evaluation.

### Held-out result of the image-split protocol (2026-12-20)

The one evaluation ran after the freeze commit `d740c51` (`958a9b2` before the
history was redacted for publication), exactly as
written above. It used the committed CSVs, whose SHA-256 values match, and
the store that holds the 200 runs. It produced `clf_a3386ceab089`
(`model.skops`, 2,217,118 bytes, SHA-256 `b99b78ce1dd8…`, scikit-learn 1.10.0,
skops 0.16.0). It trained on all 1,464 building examples and scored the 324
held-out examples.

**256 of 324 correct: accuracy 0.7901.** The Wilson 95 % interval is
0.743-0.831. The threshold of 0.80 needs 260, so the check **did not pass**,
four correct predictions short. The majority-class baseline of the held-out
set is 0.667. The held-out accuracy matches the cross-validated estimate of
0.790 ± 0.003. Per-class recall: `single` 193/216 = 0.894, `merged`
42/69 = 0.609 and `fragment` 21/39 = 0.538.

| Held-out actual class | Predicted single | Predicted merged | Predicted fragment |
|---|---:|---:|---:|
| single | 193 | 15 | 8 |
| merged | 25 | 42 | 2 |
| fragment | 16 | 2 | 21 |

The CLI orders classes by their first appearance in the CSV (`merged`,
`single`, `fragment`); the table above is reordered. Permutation importance
on the held-out set ranked `protrusion_ratio` (0.257) and `defect_count`
(0.241) first, then `contrast_ratio`, `concavity_depth`, `touches_border`
and `solidity`. There was no retuning and no second evaluation.

The failure is a measured ceiling, not noise around a passing model.
Cross-validation and the held-out set agree at 0.79. Most `merged` errors
are a nucleus plus a small adjacent annotated object (see above), and
they are predicted `single`. Acceptance item 7 stays open.

Applying the classifier still works end to end. `bia classify apply
clf_a3386ceab089` on held-out run `run_20261220T130020Z_66a53347` (94
objects) gave 9 `merged`, 84 `single` and 1 `fragment` (9.6 %, 89.4 %,
1.1 %). `bia show` listed the `class` column of the f3-split classifier.
The REST routes behind the Measurements and Experiment tabs returned the
same classifier's class column (`GET /api/runs/{run}/measurements`) and
the same counts and fractions (`GET /api/class-fractions`).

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
