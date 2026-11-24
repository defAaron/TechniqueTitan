# Trained scorer: measurements log

Measured numbers for the trained-scorer project, newest first. Each entry says
what data it used, so later numbers can be compared or discounted. This file,
the code and `docs/trained-scorer/README.md` are current; `docs/ML_UPGRADE.md`
predates this project and may disagree.

## 2026-11-23: v2 split frozen; first v2 comparison

`data/eval/holdout_split_v2.json` created (seed 42, 30% of groups, 5 per class,
train floor 5, counts on detected rows). Hold-out = `src-a` (the 33 original
photos, forced because they contain every v1 hold-out id) + `s01` (practice-room
session: 13 clip frames, 2 undetected photos). Train = the three mosaics, `s02`
(home clip), `s03`, and synthetic rows. The four other groups were kept in train
by the floor: holding any of them out would leave a train class under 5. The
leakage checker passes all six rules.

Logistic regression retrained on v2 train (167 rows from 129 files; 56 real
detected rows) into a scratch directory; `config/models` is unchanged. The old
bundle is not compared on v2 because it trained on `src-a` photos. Hold-out:
49 hand rows from 43 images. Intervals resample images (2000, seed 0); with
only two hold-out groups a group bootstrap is not meaningful yet.

| | Macro accuracy | 95% CI | Warning+critical recall (n=64) |
|---|---|---|---|
| YAML | 0.706 | 0.646 to 0.770 | 0.47 |
| Logistic regression (v2 train) | 0.604 | 0.532 to 0.676 | 0.58 |
| Always `good` | 0.739 | 0.629 to 0.846 | 0.00 |
| LR minus YAML | -0.102 | -0.167 to -0.037 | |

Per criterion (YAML / LR): wrist_height 0.694 / 0.510, finger_curvature
0.755 / 0.551, thumb_position 0.898 / 0.735, wrist_lateral 0.592 / 0.796,
hand_arch 0.592 / 0.429. Per session: `src-a` (n=36) YAML 0.711, LR 0.578;
`s01` (n=13, 97% good) YAML 0.692, LR 0.677.

Nothing was tuned on this hold-out, so it is not spent.

## 2026-11-23: real practice clips and grouping

New media (local only, gitignored): two photos and a 215 s clip from one
practice-room session (`s01`, clip `c01`), a 77 s home clip (`s02`, `c02`), and
one desk photo (`s03`). Frame extraction: `c01` 431 candidates, 336 with a hand;
`c02` 155 candidates, 154 with a hand; 15 diverse frames kept from each.

Grouping decision: the 33 original photos share one source (`src-a`). Because
every v1 hold-out id is in that group and v1 must stay a subset of v2, all 33
originals go to the v2 hold-out. Preview with current labels (detected rows):
hold-out 36 rows from `src-a`; real train 40 rows, all from the mosaics, before
the new frames are labeled.

## 2026-11-23: TS1 leakage thresholds

Calibrated on `data/raw/` (95 images with a detection) to set the defaults in
`src/technique_titan/eval/leakage.py`. "Resaved" means the same photo resized
to 0.8x and JPEG-recompressed at quality 70, then re-detected.

| Signal | Distinct photos (closest pair) | Resaved copies |
|---|---|---|
| 3D landmark distance (palm-span units) | 0.123 | median 0.20, p90 0.70, max 4.77 |
| dHash, 256 bits | 53 bits | median 6, max 21 bits |

The hash separates resaved copies cleanly, so it catches "same photo saved
twice" (threshold 32 bits). Landmarks overlap and only catch near-identical
poses such as adjacent clip frames (threshold 0.10). The v1 split passes every
rule; its closest landmark pair across sides is 0.133 (`warning/2.png` and
`good/7.png`).

Side finding: `data/processed/landmarks/` keeps stale JSON for renamed files
(`excellent/Gemini_Generated_Image_…-06.png`, now `excellent/5.png`). At least
some of the original photo set is AI-generated.

## 2026-11-23: v2 split preview (not created)

Preview only, using session codes for the three mosaic folders and no session
for the 33 original photos (each its own group). Default settings: 30% of
groups, at least 5 per class, seed 42.

- Hold-out: 11 groups, 29 labeled files: the 10 v1 ids plus the whole
  `mosaic-hands-across` session (19 files).
- Below 5 in hold-out: thumb_position warning (2), finger_curvature critical
  (4), thumb_position critical (4).
- `mosaic-hands-across` has a MediaPipe detection in 7 of its 19 files, so the
  rows the scorers can actually be compared on are far fewer than 29.
- The leakage checker passes on the preview.

## 2026-11-23: fresh comparison on the 53 new mosaic labels

Labels: 53 blind labels (YAML never revealed) from three image collages, added
to `data/labels.csv`. 40 hand rows from 31 images have a detection. Neither
scorer saw these rows: they are outside the v1 split, and the ML model was
trained 2026-09-20. 95% intervals are bootstrap over images (2000 resamples,
seed 0). Labeler: one person; no view tags.

| | Macro accuracy | 95% CI |
|---|---|---|
| YAML (`2026-09-19-calibrated`) | 0.520 | 0.405 to 0.637 |
| Logistic regression (current bundle) | 0.460 | 0.376 to 0.549 |
| Always `good` | 0.650 | 0.537 to 0.754 |
| ML minus YAML | -0.060 | -0.149 to 0.015 |

| Criterion | YAML | ML | Always good | Warning+critical recall (YAML / ML) | n not good |
|---|---|---|---|---|---|
| wrist_height | 0.350 | 0.375 | 0.500 | 0.60 / 0.75 | 20 |
| finger_curvature | 0.775 | 0.700 | 0.750 | 0.10 / 0.10 | 10 |
| thumb_position | 0.725 | 0.275 | 0.875 | 0.20 / 0.80 | 5 |
| wrist_lateral | 0.350 | 0.300 | 0.675 | 0.77 / 0.77 | 13 |
| hand_arch | 0.400 | 0.650 | 0.450 | 0.23 / 0.77 | 22 |

Detection coverage on the 62 new images: 33 with a hand at
`min_detection_confidence=0.5`. A lower threshold plus padding recovers 15 more,
but about half of those skeletons are visibly wrong, so recovery needs a
plausibility check before use. Failed images have about half the sharpness
(median Laplacian variance 151 vs 314).

## 2026-11-23: TS0 baseline reproduction

The documented offline loop reproduces exactly on the v1 split, both from a
fresh retrain and from the existing `config/models` bundle:

| | Hold-out macro accuracy | Macro κ |
|---|---|---|
| YAML | 0.689 | 0.103 |
| Logistic regression | 0.622 | 0.204 |
| Always `good` | 0.778 | n/a |

9 of 10 frozen hold-out images match an expert hand (45 criterion labels).
The regenerated synthetic CSV is byte-identical to the tracked copy. Adding the
53 new labels does not move these numbers, because v1 assigns no side to files
it does not list.
