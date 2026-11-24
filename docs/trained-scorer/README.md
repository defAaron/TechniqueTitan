---
title: "TechniqueTitan v2: Trained Posture Scorer"
subtitle: "Implementation spec for the coding agent"
date: "2026-11-23"
---

# 0. How to read this spec

This spec is written for the coding agent working in the TechniqueTitan repository. It extends the existing ML track described in `docs/ML_UPGRADE.md` and `docs/ML_LOGISTIC_REGRESSION.md`, and both of those docs stay authoritative for what they cover. When this spec and the code disagree, the code and the folder READMEs describe current behavior (that is the rule in `docs/README.md`); fix the spec or ask Aaron.

Milestone IDs use the prefix **TS** (trained scorer) so they never collide with the coach plan's M1 to M10 in `docs/coach-finetuning/README.md`.

Every number in Section 2 comes from a doc or file in the repo and is cited. Every number elsewhere labeled **target** is a goal to be confirmed by Aaron, and nothing labeled a target has been measured.

Before writing any code, follow `AGENTS.md`: read `docs/errors.md` and its quick checklist, use the repo `.venv` (Python 3.11), keep MediaPipe `0.10.21` and NumPy `<2`, and commit only when Aaron asks, in staggered 3 to 8 commit slices.

# 1. Goal and why

**Goal.** Replace hand-tuned 1-D YAML severity bands with a learned per-criterion severity model that is trained on versioned, leakage-safe expert labels, beats the YAML scorer on a frozen hold-out under the repo's existing promotion rule, is served behind the API with a model version on every response and a YAML fallback, and is monitored after release.

**Why.**

- **Product.** The PRD bar NFR-ACC-2 is at least 85% agreement with expert severity labels. The current measured heuristic hold-out macro accuracy is 0.689. Section 2 shows the gap is mostly a data problem, which is why data work comes first in this plan.
- **Architecture.** `docs/ML_UPGRADE.md` Phase 2 ("Learned scoring") is "offline shipped, production gate open". This project is the work that closes that gate, plus the serving and monitoring that the gate currently lacks.
- **Coach.** The Qwen3.5-4B LoRA coach (`docs/coach-finetuning/`) only phrases a correction the scorer has already selected. A wrong severity upstream produces a well-worded wrong tip. A better scorer raises the ceiling on every coach output.
- **Career.** The strongest matching job requirement (Google SWE III, AI/ML GenAI) asks for training, evaluating, deploying and monitoring ML models. This project exercises all four on a real product with real users.

# 2. Current state (what the repo already has)

## 2.1 Scoring path in production

- Image or video goes through MediaPipe Hands `0.10.21` on the API. Live mode runs `@mediapipe/tasks-vision` in the browser and posts 21 landmarks per hand to `POST /v1/score/landmarks`. Frames never leave the device in Live.
- Landmarks are normalized (wrist at origin, palm span from index MCP 5 to pinky MCP 17 equal to 1; world landmarks preferred). Five metrics are computed (`docs/SCORING_METHODS.md`): `wrist_height_delta`, `mean_finger_curvature`, `thumb_index_angle`, `wrist_lateral_deviation_deg`, `hand_arch_ratio`.
- `config/scoring.yaml` (version `2026-09-19-calibrated`) maps each metric to 0 to 100 with piecewise-linear `ideal`/`limit` bands. A score of 80 or more is good, 50 or more is warning, below 50 is critical. Composite weights are 0.25, 0.25, 0.20, 0.15, 0.15.
- Live smooths with an EMA (alpha 0.35) and a 1200 ms dwell before severity or direction changes. `CoachPlan` picks one sentence.

## 2.2 ML that already exists

| Piece | Where | State |
|---|---|---|
| Eval harness | `src/technique_titan/eval/` (`evaluate.py`, `labels.py`, `metrics.py`, `split.py`) | Shipped. Hand-aware join, per-criterion accuracy, unweighted Cohen's kappa, 3x3 confusion, macro over criteria, `all`/`train`/`holdout` slices. |
| Compare CLI | `python -m technique_titan.eval --scorer {heuristic,ml,compare}` | Shipped. Prints YAML vs ML side by side; writes `agreement.json`, `agreement.md`, `agreement_ml.json`, confusion CSVs to `data/eval/reports/` (gitignored). |
| Frozen split | `data/eval/holdout_split.json` | Tracked. 10 real image ids, split by **filename**, stratified by severity folder, seed 42. `eval/README.md`: "Do not regenerate it to make a number look better." |
| Synthetic rows | `python -m technique_titan.ml.synthetic` writes `data/synthetic/feature_rows.csv` | Shipped. Generates rows for the 82 `f*` label paths. |
| Learned scorer | `src/technique_titan/ml/` (`features.py`, `train.py`, `predict.py`) | Shipped offline. One `SimpleImputer` + `StandardScaler` + multinomial `LogisticRegression` (`C=1.0`, `class_weight="balanced"`, `lbfgs`) per criterion; `DummyClassifier` when a criterion has one class. 37 frozen features (`FEATURE_NAMES`). |
| Artifacts | `config/models/<criterion>.joblib`, `config/models/manifest.json` | Gitignored joblib. Manifest records algorithm, feature names, sklearn version 1.9.1, trained_at 2026-09-20, 138 train rows from 103 files. |
| Serving flag | `api/scorer.py`, `SCORER=yaml` (default) or `ml_with_fallback` | Wired. ML replaces **severities only**; 0 to 100 scores stay YAML. Per-criterion YAML fallback on missing file, predict error, or `unknown`. `resolve_models_dir` only accepts the repo `config/models` path (pickle safety). Tests: `tests/api/test_scorer_flag.py`, `tests/engine/test_ml.py`. |
| Reference geometry | `src/technique_titan/eval/wrist_reference.py` | Offline prototype measuring wrist height against a keyboard normal and lateral deviation against an elbow-to-wrist forearm axis. 0/10 hold-out coverage because the photos lack those references. |

The promotion rule, stated in `docs/ML_UPGRADE.md`, `src/technique_titan/ml/README.md` and `src/technique_titan/eval/README.md`: production stays on YAML until `--scorer compare` shows ML hold-out macro accuracy **greater than or equal to** YAML's on **real-image** hold-out rows. A person runs the compare and decides to set the env var; the flag never flips itself. Joblib files are not copied into the Docker image until the gate passes.

## 2.3 Measured numbers (all from repo docs)

| Measurement | Value | Source |
|---|---|---|
| YAML hold-out macro accuracy / kappa | 0.689 / 0.103 | `docs/ML_UPGRADE.md`, `scoring.yaml` header |
| YAML before 2026-09-19 promotion | 0.622 / 0.064 | `config/scoring.yaml` header |
| Logistic regression hold-out macro accuracy / kappa | 0.622 / 0.204 | `docs/ML_UPGRADE.md`, `data/coach/benchmark_v1/posture.md` |
| Always predict `good` on the same matched subset | 35/45 = 0.778 | `posture.md`, 2026-11-18 Qwen plan |
| Hold-out coverage | 9 of 10 frozen images matched an expert hand; `critical/5.png` has a laterality disagreement awaiting instructor adjudication | `posture.md` |
| Labels | 33 real photos plus 82 synthetic `f*` companion rows (115 rows total) | `AGENTS.md`, `PRD.md` |
| PRD target | NFR-ACC-2 at least 85% | `docs/PRD.md` |

## 2.4 What the bundle changes about the original idea

These findings shape the milestones below.

1. **There are 33 real labeled photos, and 23 of them are available for training.** The "about 115 labeled images" figure counts 82 `f*` rows that are synthetic. `ml/synthetic.py` samples each `f*` row's metrics from inside the **current YAML bands** for a severity that is itself generated by a fixed rule (`_good_severities`, `_warning_severities`, and so on). Those rows teach the model to imitate YAML. They cannot teach it where expert judgment departs from YAML, which is the only way to beat YAML. Growing **real** labels is the critical path (ML_UPGRADE already sets a target of 80 to 100 real photos).
2. **The current hold-out cannot resolve the differences we care about.** It has 45 criterion labels from 9 images. A 95% Wilson interval around 31/45 (0.689) spans roughly 0.54 to 0.80, and around 28/45 (0.622) roughly 0.48 to 0.75. YAML and logistic regression are statistically indistinguishable on it.
3. **Accuracy alone is a weak gate on this data.** The hold-out is dominated by `good`; always predicting `good` (0.778) beats both scorers on accuracy. Logistic regression has the higher kappa (0.204 vs 0.103) while having the lower accuracy. The report must add class-aware metrics (Section 6).
4. **The split cannot grow as it is.** `split.py` loads the frozen file and never reshuffles. `train.py` trains only on filenames listed under `train`, and `evaluate.py` sets `split=None` for anything else. A newly labeled photo is therefore silently excluded from both training and evaluation until a new split exists. The split is also by filename only. Two photos from the same session can land on opposite sides, which leaks.
5. **Derived features are coupled to `scoring.yaml`.** `features.derived_from_row` computes `*_outside_ideal` and `*_abs_center_dev` from the YAML `ideal` bands loaded at predict time. Any future YAML promotion silently changes the model's inputs. The model manifest must pin the YAML version, and the loader must refuse a mismatch.
6. **The serving flag exists, but serving is incomplete.** There is no model version in responses, no probabilities, no shadow mode, no per-criterion enable list, and no monitoring. That is the serving work in this spec.
7. **Privacy policy limits "input logging".** The repo never stores landmarks ("Progress stores scores and tips only... No photo, video, or landmarks are stored"; the coach plan endpoint says "Do not log the raw body"; NFR-SEC-1 requires minimum retention). Production logging in this spec therefore records **outputs and derived summary values only**. Logging raw landmarks in production would be a policy change for Aaron to approve and document in the PRD first.
8. **The repo already asks for a pianist-grouped benchmark.** The "Posture accuracy track" in `docs/superpowers/plans/2026-11-18-qwen-coach-finetuning.md` says to collect instructor-labeled photos and clips with angle, hand, task, pianist and session metadata, keep the original split for historical comparison, create a new benchmark grouped by pianist, and report coverage and warning/critical recall. TS1 implements exactly that.
9. **Budget constraints apply.** The personalized coach plan's global constraints are $0 (no paid GPU or inference), Python 3.11 on the serving path, and `SCORER=yaml` as the default. All candidates in this spec train on a laptop CPU with scikit-learn. PyTorch is unnecessary.

# 3. Scope and non-goals

**In scope (MVP).**

- Grouping metadata, a second grouped hold-out, a leakage checker and a dataset manifest.
- A small local labeling tool that feeds the existing Notion table and handles frames from practice clips.
- A training harness that compares several candidate models per criterion with grouped cross-validation on train, then a single hold-out comparison against YAML, the existing logistic regression and a majority baseline.
- Versioned model artifacts, a serving contract that reports scorer and model version on every response, a per-criterion enable list, privacy-safe output logging, a shadow mode and a monitoring summary CLI.

**Stretch.** Slice error analysis by camera distance, lighting and view; ONNX export with parity tests and latency on laptop and phone.

**Non-goals** (consistent with "Do not do these yet" in `docs/ML_UPGRADE.md`):

- Replacing or fine-tuning MediaPipe, or any pixel-to-score CNN.
- An LLM as the scorer.
- Changing the 0 to 100 score math. The learned model predicts **severity**; scores stay YAML, as the existing flag already does. A learned 0 to 100 score can be a later project.
- Temporal or habit models, the viewpoint rejector and keyboard-plane perception. Those are ML_UPGRADE Phases 3 and 4. This spec records the metadata they will need.
- Changing the coach LoRA training itself. TS10 only defines the interface between the two.

# 4. Milestones

| ID | Milestone | Depends on | Kind |
|---|---|---|---|
| TS0 | Reproduce baselines and upgrade the eval report | none | MVP |
| TS1 | Grouping metadata, split v2 and leakage checks | TS0 | MVP |
| TS2 | Labeling tool, clip frame intake and dataset manifest | TS1 | MVP |
| TS3 | Grow real labels to the data gate | TS2 (ongoing) | MVP |
| TS4 | Training harness with candidates and grouped CV | TS0, TS1 | MVP |
| TS5 | Hold-out comparison and per-criterion promotion decision | TS3, TS4 | MVP |
| TS6 | Serving contract: versions, enable list, abstain, logging | TS4 (code), TS5 (to enable) | MVP |
| TS7 | Shadow deployment, monitoring and switch-over | TS5, TS6 | MVP |
| TS8 | Slice error analysis by distance, lighting and view | TS5 | Stretch |
| TS9 | ONNX export, parity and laptop/phone latency | TS5, TS6 | Stretch |
| TS10 | Connect the scorer to the coach plan | TS6, coach M3/M4 | Integration |

TS4 and TS6 code can be built and tested on fixtures while TS3 labeling is underway. Only TS5 needs the data gate.

## TS0. Reproduce baselines and upgrade the eval report

**Work.**

- Reproduce the current numbers with the commands in `docs/ML_UPGRADE.md` ("End-to-end offline loop"). Confirm YAML 0.689 / 0.103 and logistic regression 0.622 on the v1 split, with 9 of 10 hold-out images matched. Record any difference in `docs/ML_UPGRADE.md`.
- Extend `src/technique_titan/eval/` so every report (heuristic, ml, compare) also contains:
  - a majority-class baseline per criterion (most frequent class in **train**, applied to hold-out);
  - per-class recall and support, and macro-F1 over the three classes, per criterion;
  - coverage: frozen hold-out ids matched versus total, with the unmatched ids listed;
  - quadratic-weighted kappa next to the existing unweighted kappa (severities are ordered);
  - 95% bootstrap confidence intervals for macro accuracy, macro kappa and per-criterion accuracy, resampling **images** (v1) or **groups** (v2), 2000 resamples, fixed seed;
  - for `compare`, the paired difference (candidate minus YAML) with its own clustered bootstrap CI and a count of rows where each one is right and the other wrong.
- Keep the existing fields and file names unchanged so old consumers keep working. New fields are additive.

**Acceptance.**

- The YAML and logistic regression point estimates match the documented 0.689 and 0.622 on v1 (or the difference is explained and documented).
- The report shows the majority baseline at 0.778 on the matched v1 subset.
- Unit tests in `tests/engine/test_eval.py` cover each new metric on tiny hand-computed fixtures in `tests/fixtures/eval/`, including empty and single-class cases. CI still never reads `data/raw/`.

## TS1. Grouping metadata, split v2 and leakage checks

**Work.**

- Add grouping and capture columns (decision 2026-11-23: in a tracked `data/eval/groups.csv` keyed by `filename`, not in Notion; the code also reads them from label columns): `pianist_id`, `session_id`, `clip_id` (blank for photos), `frame_ms` (blank for photos), `view` (`side`, `top`, `front_oblique`, `other`), `lighting` (`bright`, `normal`, `dim`), `mirrored` (`yes`, `no`, `unknown`), `source_kind` (`photo`, `clip_frame`, `synthetic`). Use opaque codes. Real names, dates tied to identity and account ids never go into these columns. Use the same session and clip codes that `docs/coach-finetuning/dataset.md` asks Aaron to record for coach M3, so both datasets share one grouping. `load_labels` already keeps extra columns, so the join is unaffected.
- Backfill the 33 existing real photos as well as possible. Unknown values stay blank and count as their own group (each unknown image is its own group, which is the conservative choice).
- Create `data/eval/holdout_split_v2.json` with a new function in `split.py` (leave `load_or_create_split` and the v1 file untouched). Rules:
  - Split by **group**, where group = `pianist_id` if the hold-out is meant to test new pianists, otherwise `session_id`. Default to `session_id` while there is only one pianist (Aaron), and record the choice in the file.
  - All frames from one clip and all photos from one session go to the same side.
  - Every v1 hold-out image goes to the v2 hold-out, so v1 stays a subset and remains reportable.
  - `f*` synthetic rows are train-only, as today.
  - Target size: about 30% of groups, with every class of every criterion present at least 5 times in the hold-out where the data allows (target). Record achieved counts in the file.
  - Store `version`, `group_key`, `seed`, `created_at`, the SHA-256 of the labels file used, and per-class counts.
  - Freeze it. New labels after the freeze go to train only, unless Aaron approves a v3 split, which is then frozen the same way. Never move an id from hold-out to train. Exception (implementation note, 2026-11-23): a file labeled after the freeze whose group is already a hold-out group is **excluded** from both sides, because sending it to train would put one group on both sides.
- Add `--split-version {v1,v2}` (default `v1` until Aaron switches) to `technique_titan.eval` and `technique_titan.ml.train`, and teach both CLIs to train on **every labeled file that is not in the hold-out** under v2, which fixes finding 4 in Section 2.4.
- Add a leakage checker, `python -m technique_titan.eval.leakage --labels data/labels.csv --split data/eval/holdout_split_v2.json`, that fails (exit code 1) when:
  - a group appears on both sides;
  - an image appears on both sides after normalizing path and basename (the label join has a basename fallback);
  - a near-duplicate crosses sides: two rows whose normalized landmark vectors are within a small distance threshold, which catches adjacent clip frames. Implementation note (2026-11-23): landmarks do **not** reliably catch the same photo saved twice (a resized, recompressed copy re-detects up to 4.8 palm-spans away, while distinct photos can be 0.12 apart), so the checker also compares identical bytes and a 256-bit perceptual hash (dHash, threshold 32 bits). Calibration is in `docs/trained-scorer/measurements.md`;
  - any `f*` row is in the hold-out.

**Acceptance.** The leakage checker passes on v2 and fails on deliberately broken fixtures for each rule. The v1 report is byte-for-byte unchanged in its existing fields. The split file is tracked; reports stay gitignored.

## TS2. Labeling tool, clip frame intake and dataset manifest

The Notion table stays the source of truth for labels (`AGENTS.md`). The tool exists to make labeling faster and more consistent, and it writes into the existing flow.

**Work.**

- Add a local labeling page. Building it as a Streamlit page (Streamlit is already a dependency and `app.py` is the research UI) keeps it out of the product. It must:
  - list unlabeled items under `data/raw/` and frames under a new gitignored `data/frames/`;
  - show the image with the landmark overlay (`draw_all_overlays`) and the detected hand side;
  - show the five metric values and the current YAML severities as a reference, with a toggle to hide them for blind labeling (hidden by default, so labels are not anchored to YAML);
  - capture the five severities, `hand`, the TS1 metadata columns and `notes`;
  - write to a staging file `data/labels_staging.csv` (gitignored) in the `labels_template.csv` column order.
- Sync the staged rows into Notion with the Notion MCP workflow in `AGENTS.md`, then export to `data/labels.csv` as today. The agent does the sync; Aaron reviews it.
- Add `python -m technique_titan.batch.extract_frames --clip <path> --clip-id <code> --session-id <code> --every-ms 1000 --max-frames 5 --output data/frames/` to sample frames from Aaron's practice clips. Cap frames per clip (target at most 5) so one clip cannot dominate the counts. Clips and frames stay local and gitignored, consistent with `docs/coach-finetuning/dataset.md`. Implementation note (2026-11-23): frames are written to `data/raw/frames/<clip_id>/` (still gitignored) so the labeling tool, batch and eval read them without a second root; clips live in `data/clips/`. Frames are chosen by pose diversity among detected candidates rather than a fixed timer, with a default cap of 15 per clip; the group rule keeps a clip on one side, and TS4 should weight by group so long clips do not dominate.
- Add `data/eval/dataset_manifest.json` (tracked), written by `python -m technique_titan.eval.manifest`: SHA-256 of `labels.csv`, of the split file and of `batch_summary.csv`; counts per `source_kind`, per class per criterion, per split; number of groups; `scoring.yaml` version; git commit. Every training run and report records the manifest hash it used, which gives a dataset version without a new tool.
- Keep a short labeling guide in `data/README.md`: one paragraph per criterion with what good, warning and critical look like, plus the rule that labels describe the anatomical hand.

**Acceptance.** A new photo goes from `data/raw/` through the tool, Notion, `labels.csv`, batch and eval with no manual CSV editing. The manifest hash changes when and only when the labels or split change (tested). No media or landmarks are written to any tracked path (tested by a check over `git ls-files`).

## TS3. Grow real labels to the data gate

**Work.** Label real photos and clip frames with TS2, prioritizing what the confusion matrices say is missing. `posture.md` shows the hold-out has no expert `critical` for four of five criteria and few `warning` labels, so deliberate deviations matter more than more good posture. `ML_UPGRADE.md` names `hand_arch` and `wrist_lateral` as the weakest criteria. Get instructor adjudication of `critical/5.png` (already requested in `benchmark_v1/README.md`).

**Data gate (targets, for Aaron to confirm).**

- At least 80 to 100 real labeled images or frames in total, the range already in `ML_UPGRADE.md`, from at least 8 independent sessions.
- At least 15 real train examples of each of `warning` and `critical` for every criterion where that class occurs in practice.
- A v2 hold-out of at least 25 real images or frames from at least 3 sessions that were never seen in training.

**Acceptance.** The dataset manifest shows the gate counts, and the leakage checker passes.

## TS4. Training harness with candidates and grouped CV

**Work.**

- Generalize `train.py` behind a `--model` option while keeping today's behavior as the default (`logistic_regression`) so existing commands and tests keep working. Add the candidates in Section 7.
- Model selection uses only the train side: `GroupKFold` (5 folds, or leave-one-group-out when there are fewer than 5 groups) by the TS1 group key. Report the same metrics as TS0 on out-of-fold predictions. The hold-out is not read during selection.
- Synthetic data becomes an explicit factor: `--synthetic-weight {0, 0.25, 1.0}`. Out-of-fold metrics are computed on **real** rows only. Pick the weight by CV.
- Write versioned artifacts to `config/models/<model_version>/` with `<criterion>.joblib` and an extended `manifest.json`. Add these fields to what the manifest already records: `model_version` (for example `ts-2026-12-05-hgb-a1b2c3`), `algorithm` per criterion, hyperparameters, `scoring_config_version` from `scoring.yaml`, `dataset_manifest_sha256`, `split_version` and split SHA-256, `synthetic_weight`, git commit, seed, `feature_names`, label class order, and the CV metrics. Keep a top-level `config/models/manifest.json` plus joblib files as the "current" bundle so `api/scorer.py` and `load_bundle` keep working unchanged until TS6.
- Make `load_bundle` refuse a bundle whose `scoring_config_version` differs from the loaded `scoring.yaml` version, raising a clear error. In the API this triggers the existing YAML fallback.
- Append one line per run to `data/eval/experiments.jsonl` (gitignored) with the model version, candidate, CV metrics and manifest hash.

**Acceptance.** Training is deterministic: the same data, seed and options give identical predictions (tested). The default command still reproduces the current logistic regression. CV reports exist for every candidate. Tests cover the YAML version check and the per-criterion single-class `DummyClassifier` path for each new candidate.

## TS5. Hold-out comparison and per-criterion promotion decision

**Work.** For the CV-selected candidate per criterion, run the compare once on the hold-out against YAML, the current logistic regression and the majority baseline, on both v1 and v2. Write `docs/ml/scorer-report-<date>.md` with the TS0 metrics, confusion matrices, CIs and a decision per criterion. If a hold-out result is used to change the model, that hold-out has been spent: record it, and new evidence is needed before the next claim (the same discipline as `docs/coach-finetuning/evaluation.md`).

**Promotion rule.**

- **Required (existing rule, unchanged).** On the gate split, the candidate's hold-out macro accuracy over real-image rows is at least YAML's. The gate split is v1 today; Aaron decides when v2 becomes the gate and records it in `docs/ML_UPGRADE.md`.
- **Per criterion (extension).** Because the API already falls back per criterion, a criterion may be enabled on its own when its candidate's hold-out accuracy is at least YAML's for that criterion **and** its warning-plus-critical recall is not lower than YAML's.
- **Proposed additional conditions (Aaron to approve before they apply).** Macro kappa at least YAML's; the paired-difference CI is reported and its lower bound does not fall below an agreed margin (for example minus 0.05); the candidate beats the majority baseline on macro-F1.
- Always report the result against NFR-ACC-2 (85%) as a separate line. Passing the promotion rule does not mean NFR-ACC-2 is met.

**Acceptance.** The report exists, covers every frozen hold-out id or lists the unmatched ones, and states for each criterion: enable, keep YAML, or need more data. `docs/ML_UPGRADE.md` "Definition of done" and the roadmap baseline are updated with the measured numbers.

## TS6. Serving contract

All changes are additive and default-off. Read `api/scorer.py`, `api/service.py`, the response models under `api/` and `web/src/lib/` before changing anything; those files are outside the bundle this spec was written from.

**Response.** Add to each per-hand result of `POST /v1/score/landmarks` and the analyze responses:

```json
"scorer": {
  "mode": "yaml | ml_with_fallback | yaml_shadow",
  "scoring_config_version": "2026-09-19-calibrated",
  "model_version": "ts-2026-12-05-hgb-a1b2c3 or null",
  "severity_source": {"wrist_height": "ml", "finger_curvature": "yaml", "...": "..."},
  "ml_confidence": {"wrist_height": 0.82, "...": null}
}
```

- `scoring_config_version` is present even in YAML mode, so every prediction can be traced to a version.
- `severity_source` says which scorer produced each criterion's displayed severity, including fallbacks.
- `ml_confidence` is the predicted class probability, or null when YAML was used.
- Add the matching optional TypeScript type in `web/src/lib/`. The UI needs no visible change in the MVP.

**Configuration** (environment variables on Render, set by Aaron; this project never edits Render settings):

- `SCORER`: `yaml` (default), `ml_with_fallback`, and a new `yaml_shadow` (serve YAML, run ML, log both).
- `SCORER_ML_CRITERIA`: comma-separated allowlist for per-criterion promotion. Empty means all five, to match current behavior.
- `SCORER_MODEL_VERSION`: selects `config/models/<version>/`. Extend `resolve_models_dir` to accept only a direct child of the repo `config/models` whose name matches `^[a-z0-9._-]+$`. Any other path is still refused, keeping the pickle protection.
- `SCORER_MIN_CONFIDENCE` (optional): below this probability, that criterion falls back to YAML and `severity_source` says `yaml_abstain`. Choose the threshold from train CV only. Unset means no abstain, as today.

**Known interaction to check first.** Live re-derives displayed state with an EMA on **scores** and a dwell (`createScoreSmoother()` in `web/src/pages/LivePractice.tsx`). If the browser recomputes severity from the smoothed YAML score with the 80/50 bands, server ML severities would never reach Live. Confirm this in `web/src/lib/` before TS7. If it is the case, smooth the server severity (or ML probabilities) in the browser instead, with Python and TypeScript tests on the same fixtures, as the repo already does for its smoothing math.

**Score and severity mismatch.** With ML severities and YAML scores, a hand can show a score of 92 with a warning. Keep the scores (FR-SC-5 transparency), and keep `coaching.metric_direction` working from the metric: when ML flags a metric that sits inside the YAML ideal band, direction is `generic`, which the template catalog already supports. Add a test for that case.

**Logging (privacy-safe).** Emit one JSON line per scored hand to stdout under the logger `technique_titan.scorer` when `SCORER_LOG=1`:

- included: UTC timestamp rounded to the minute, endpoint, `mode`, `model_version`, `scoring_config_version`, hand side, per-criterion YAML severity, per-criterion ML severity and probability (in `ml_with_fallback` and `yaml_shadow`), fallback reason codes, scoring latency in ms, and landmark detection confidence;
- excluded: landmarks, image data, request bodies, IP addresses, user ids, session ids and any free text.

This matches current policy (`README.md`, NFR-SEC-1, "Do not log the raw body"). Input-level capture for debugging happens offline through the batch CLI on Aaron's own labeled data. If Aaron later wants per-request metric values or landmarks logged in production, that needs a PRD privacy update, user notice and a retention limit first.

**Acceptance.**

- Every response carries `scorer` with a non-null `scoring_config_version`, in every mode (tested).
- `SCORER=yaml` never loads joblib (existing test still passes).
- Allowlist, abstain, version-mismatch fallback and the model directory rule each have tests using fake pipelines in a temp directory, following `tests/api/test_scorer_flag.py`.
- A test asserts that log records contain none of the excluded fields.
- Scoring with ML adds at most 30 ms per frame (NFR-PERF-3) on Aaron's laptop, measured with a benchmark script over fixture landmarks and reported as p50/p95.
- `npm run build` passes in `web/`.

## TS7. Shadow deployment, monitoring and switch-over

**Work.**

- Add `python -m technique_titan.ml.monitor --log <file>` that summarizes scorer log lines: request counts per mode and model version; per-criterion severity distribution for YAML and ML; YAML-versus-ML disagreement rate per criterion; abstain and fallback rates by reason; latency p50/p95; and a confidence histogram. Compare distributions against the train-set class mix and flag a criterion whose predicted class mix moves by more than a threshold (target: 15 percentage points).
- Rollout steps, each a Render env change made by Aaron:
  1. Ship the TS6 code with `SCORER=yaml`. Verify `/v1/health` and scoring are unchanged.
  2. Copy the promoted bundle into the image (only now, per the existing Dockerfile rule) and set `SCORER=yaml_shadow`, `SCORER_LOG=1`. Run for at least 7 days or 500 scored hands, whichever comes later (target).
  3. Review the monitor summary with Aaron. Proceed if the disagreement rate matches what the hold-out predicts, fallback is under 5% (target) and latency meets TS6.
  4. Set `SCORER=ml_with_fallback` with `SCORER_ML_CRITERIA` limited to the criteria promoted in TS5.
- **Artifact delivery decision (Aaron).** Joblib files are gitignored and the Render build comes from git, so the promoted bundle needs a path into the image. Options: commit only the promoted bundle under a non-ignored path after the gate; or export coefficients and trees to a non-pickle format (JSON for logistic regression, or ONNX from TS9), which also removes the pickle risk. The agent should present both and wait for the decision.
- **Rollback.** Set `SCORER=yaml` on Render and restart. That restores today's behavior with no code change. Document this in `api/README.md` and `docs/DEPLOY.md`.

**Acceptance.** The shadow run summary is attached to the TS5 report, the switch is recorded in `docs/ML_UPGRADE.md` with the date and model version, and the rollback was exercised once in a local run.

## TS8 (stretch). Slice error analysis

**Work.** Add `--slice-by {view,lighting,distance,hand,source_kind}` to the eval report, computing TS0 metrics per slice with group-clustered CIs and suppressing slices under 10 rows (target) with a "too few" marker.

- `view` and `lighting` come from the TS1 columns.
- Camera distance has no label; compute a proxy in batch from the **image-normalized** landmarks before palm normalization: palm span (index MCP to pinky MCP) as a fraction of image width, bucketed into terciles on train. A small palm span means a distant camera.
- Optionally compute mean frame luminance in the batch CLI (offline only) to check the `lighting` tags.

**Acceptance.** A slice table is in the TS5 report, with the largest gap between slices called out. Each finding becomes either a data request for TS3 or an input to the viewpoint rejector already listed in `ML_UPGRADE.md` (`view` labels are exactly what that rejector needs; `SCORING_METHODS.md` warns that wrist height reads poorly from the top).

## TS9 (stretch). ONNX export and latency

**Work.**

- Export each promoted per-criterion pipeline to ONNX with `skl2onnx` in an optional extra (`pip install -e ".[ml-export]"`). Keep it out of the API requirements unless serving moves to ONNX.
- Add a parity test that runs fixture rows through sklearn and through `onnxruntime`; it requires identical class labels and probabilities within 1e-5, and skips cleanly when the extra is missing.
- Measure scoring latency (features in, severities out, excluding MediaPipe) in three settings: the Python API in process; `onnxruntime-web` in the browser on Aaron's laptop; and the same page on a phone. Report p50/p95 over at least 1000 calls after warm-up, plus artifact size. Record device, OS, browser and backend, as `docs/coach-finetuning/evaluation.md` does for the coach worker.
- The feature code (the five metrics and derived terms) would need a TypeScript port for browser scoring. Scope the port in the report; it is required only if Aaron chooses on-device scoring, which `ROADMAP.md` Phase 5 already prefers for live.

**Acceptance.** Parity tests pass, and a latency table is in the report against NFR-PERF-3 (30 ms or less).

## TS10. Connect the scorer to the coach plan

The scorer chooses what is wrong; the coach plan picks one correction; the LoRA coach only phrases it.

**Work.**

- Carry `scorer.model_version`, `scoring_config_version` and `severity_source` for the selected criterion into the coach plan's versioned extension (`POST /v1/coach/plan` and the Live v2 plan), as optional fields. The server keeps owning the approved action.
- Record the scorer version in the coach replay fixtures (`data/coach/live_replay_v1.json` successors) and in every row of the coach 4B manifest (`docs/coach-finetuning/dataset.md` lists Provenance fields; add `scorer_version` there).
- Use one capture session for both datasets. When Aaron records coach M3 clips, the same clip and session codes go into the TS1 columns. Frames sampled by TS2 become scorer labels, and plans selected from those clips become coach examples. Keep the groups aligned: a session in the coach hold-out also goes in the scorer v2 hold-out where possible, so neither model is evaluated on a session the other trained on.
- `dataset.md` step 2 already says to send wrong or ambiguous selections to the "posture or policy backlog". Make that concrete: a wrong-severity selection becomes a labeled frame in TS2 with `notes` set to `from-coach-review`.
- After any scorer promotion, re-run the coach replay (`python -m technique_titan.coach.replay`) so coach evaluations use plans from the serving scorer.

**Acceptance.** Coach manifests and replay outputs show the scorer version for every row. A promoted scorer change triggers a recorded coach replay, and tests show that the plan contract is unchanged for callers that omit the new fields.

# 5. Dependencies

- **People.** Aaron supplies photos and clips, sets Render env vars and approves promotion, the artifact path and target thresholds. An instructor adjudicates `critical/5.png` and ideally reviews labels for at least the hold-out.
- **Code.** `technique_titan.batch.process_folder`, `technique_titan.eval`, `technique_titan.ml`, `api/scorer.py`, `web/src/pages/LivePractice.tsx`, `web/src/lib/`.
- **Tools.** scikit-learn and joblib (`.[ml]`); optional `skl2onnx`, `onnxruntime` (TS9); Notion MCP for label sync. No paid services.
- **Docs to keep in sync.** `docs/ML_UPGRADE.md`, `docs/ML_LOGISTIC_REGRESSION.md` (if the default model changes), `src/technique_titan/ml/README.md`, `src/technique_titan/eval/README.md`, `data/README.md`, `data/eval/README.md`, `docs/ROADMAP.md` baseline, root `README.md` numbers, `api/README.md`, `docs/DEPLOY.md`, and `docs/errors.md` for any significant failure.

# 6. Metrics and statistics

**Per criterion, on every slice:** n and support per class, accuracy, unweighted kappa (existing), quadratic-weighted kappa, macro-F1, per-class recall (warning and critical recall are the safety-relevant numbers), and the confusion matrix.

**Macro:** the unweighted mean over criteria with n greater than 0, as `evaluate._macro` does today.

**Baselines in every table:** YAML, current logistic regression, majority class.

**Uncertainty.** Hold-outs are tiny, so every hold-out number carries a 95% CI from a cluster bootstrap that resamples whole images (v1) or groups (v2), 2000 resamples, seed 0. Paired candidate-minus-YAML differences use the same resampled clusters for both scorers. Report per-criterion n next to every per-criterion number, and print a "low n" marker where n is under 10. Kappa with n under 10 or a single class is reported but never used as a gate.

**Coverage.** Frozen ids matched versus total, with unmatched ids listed and the reason (no detection, laterality mismatch).

# 7. Model candidates

All candidates are per-criterion classifiers over `good`, `warning`, `critical`, trained with scikit-learn on CPU. Start simple, and add complexity only when CV shows a gain on real rows.

| ID | Candidate | Inputs | Notes |
|---|---|---|---|
| B0 | YAML | one metric | Baseline, unchanged. |
| B1 | Majority class | none | Baseline. |
| C1 | Logistic regression (current) | 37 `FEATURE_NAMES` | Existing default. Retrain on the new data with `synthetic_weight` in {0, 0.25, 1}. |
| C2 | Ordinal logistic | same features | Severities are ordered. Two cumulative binary logistic models (good versus worse, and critical versus better) combined with a monotonic constraint, which can help at small n. |
| C3 | Gradient boosting | same features | `HistGradientBoostingClassifier` with `max_depth` 2 to 3, `min_samples_leaf` at least 5, `class_weight="balanced"`, early stopping off at small n. Handles NaN natively. |
| C4 | Small MLP on landmarks | 63 values: palm-normalized 21x3 landmarks, left hands mirrored to a right-hand frame, plus `hand_right` | `MLPClassifier` with one hidden layer of 16 to 32 units, L2 `alpha` tuned by CV. Train-time augmentation within train groups only: small rotation about the palm normal, scale jitter, Gaussian landmark noise. Expected to need more data than C1 to C3, and included to measure that. |

**Selection order:** best CV macro-F1 on real rows, then warning-plus-critical recall, then the simpler model when results are within the CV noise.

**Explainability (FR-SC-6).** C1 to C3 work on documented geometric features, and C1/C2 coefficients can be printed per criterion. C4 has no per-feature story, so if C4 is promoted the response must still show the geometric measurement and YAML score (which the contract already does), and the report must include permutation importance per landmark group.

**Feature hygiene.** Scores, severities and labels never enter X (existing rule in `features.py`). Fit imputers and scalers inside the pipeline. For C1 to C3, pin the YAML version that derived features used (TS4).

# 8. Data plan and leakage rules

- **Sources.** Real photos (`data/raw/`), frames sampled from Aaron's practice clips (`data/frames/`), synthetic `f*` rows (train only, weighted). Production traffic is never a label source in this project (NFR-SEC-1).
- **Grouping.** The group key is `session_id` (or `pianist_id` once there is more than one pianist). Every derivative of one capture shares its group: frames of one clip, mirrored copies and re-exports.
- **Rules.**
  1. Split by group, so all rows and hands from one group land on the same side.
  2. Freeze each split version once created; never move ids out of a hold-out.
  3. Synthetic rows never enter evaluation.
  4. Model selection, abstain thresholds and synthetic weight are chosen on train CV only.
  5. Augmentation happens inside the training fold after the split.
  6. Near-duplicates are checked across the split boundary by the TS1 leakage checker.
  7. When a hold-out result informs a change, record it and collect new untouched evidence before the next promotion claim.
- **Versioning.** `data/eval/dataset_manifest.json` (tracked) carries hashes and counts. Raw media, frames, staging labels, batch outputs, reports and model files stay gitignored, as today.
- **Label quality.** Hidden-YAML blind labeling by default. Instructor review of the hold-out where possible. Disagreements are recorded in `notes` and adjudicated before freezing.

# 9. Testing

- **Unit (CI, no `data/raw/`).** New eval metrics and bootstrap on hand-computed fixtures; split v2 creation and frozen reload; leakage checker positive and negative cases; dataset manifest hashing; each candidate's train/predict on `tests/fixtures/ml/` including single-class criteria; determinism; YAML version mismatch.
- **API.** Contract fields in every mode; allowlist; abstain; model directory rule; per-criterion fallback; logging redaction; existing `tests/api/test_scorer_flag.py` unchanged and passing.
- **Web.** TypeScript type for the optional `scorer` field; Live smoothing behavior with ML severities, on fixtures shared with Python.
- **Offline (local only).** End-to-end loop from `docs/ML_UPGRADE.md` plus `--split-version v2`, producing the TS5 report.
- **Commands.** `pytest`, then `cd web && npm run lint && npm test && npm run build`.

# 10. Rollout and rollback

| Stage | Setting | Exit condition |
|---|---|---|
| 0 | `SCORER=yaml` with TS6 code | Responses unchanged except the added `scorer` block |
| 1 | `SCORER=yaml_shadow`, `SCORER_LOG=1` | TS7 shadow targets met and reviewed with Aaron |
| 2 | `SCORER=ml_with_fallback`, `SCORER_ML_CRITERIA` = promoted criteria | Monitor summary stable for 7 days (target) |
| 3 | Add criteria as each passes TS5 | Same |

Rollback at any stage: set `SCORER=yaml` and restart the Render service. A bad model version can also be replaced by pointing `SCORER_MODEL_VERSION` at the previous bundle.

# 11. How this connects to the coach plan

- **Order.** Scorer first. The coach's real-case milestone (M3) is still collecting clips, and those same clips feed TS2/TS3, so recording sessions advances both.
- **Interface.** The coach consumes a plan with hand, criterion, direction, severity and an approved action. This project changes who decides severity and adds provenance fields. The plan's meaning and the coach contract stay as they are.
- **Evaluation.** The coach's grounding gate (zero wrong-hand or reversed corrections) assumes the plan is right. Scorer errors show up there as "correct wording of a wrong correction", so coach reviews should tag which failures came from the scorer, and those go back into TS3.
- **Together.** Once both ship: camera, MediaPipe, learned severity per criterion, the policy picks one correction, the LoRA coach phrases it, and both models carry version tags in one response.

# 12. Open decisions for Aaron

1. Confirm or change the targets in TS3, TS5, TS7 and TS8.
2. Approve the proposed additional promotion conditions in TS5, and choose when v2 becomes the gate split.
3. Choose the artifact delivery path for Render (commit the promoted bundle, or a non-pickle export).
4. Confirm the production logging scope in TS6 (outputs only).
5. Arrange instructor adjudication of `critical/5.png` and, if possible, review of the v2 hold-out labels.

# 13. How to start (agent checklist)

1. Read `AGENTS.md`, `docs/errors.md` (quick checklist first), `docs/ML_UPGRADE.md`, `docs/ML_LOGISTIC_REGRESSION.md`, `src/technique_titan/ml/README.md`, `src/technique_titan/eval/README.md`, `data/README.md`, `data/eval/README.md`, `data/synthetic/README.md`, `api/README.md`, `api/scorer.py` and `docs/coach-finetuning/README.md`.
2. Create a branch, for example `feat/trained-scorer`. Verify a clean working tree and keep any of Aaron's in-progress files untouched.
3. Set up: `source .venv/bin/activate && pip install -e ".[api,ml]" && pip install -r requirements-dev.txt && pytest`.
4. Check that local data exists: `data/raw/`, `data/labels.csv`, `data/eval/holdout_split.json`. If `data/raw/` is missing, do TS0's code and tests on fixtures and tell Aaron the reproduction is blocked on data.
5. Run the four-step offline loop from `docs/ML_UPGRADE.md` and save the output. This is the TS0 reproduction.
6. Implement TS0 (report upgrade) with tests. Stop and post the reproduced numbers, the new baseline table and any discrepancy to Aaron.
7. Implement TS1 code (metadata columns, split v2 function, leakage checker) on fixtures. Do not create the real v2 split until Aaron confirms the group key and backfilled metadata.
8. Build TS2 and TS4 in parallel while Aaron labels (TS3). Build TS6 on fake pipelines.
9. At the TS3 data gate, run TS5 once and write the report. Do not tune against the hold-out.
10. Update the docs listed in Section 5 with every measured number, and record significant failures in `docs/errors.md`.
11. Commit only when Aaron asks, in staggered slices (fixtures, engine and tests, integration, web, docs). Never commit media, landmarks, joblib files or secrets.
