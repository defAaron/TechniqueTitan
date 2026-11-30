# Fresh posture audit

The November 18 raw-image batch scored 41 hands in 34 images on the Apple M5. All images produced a result. Nine frozen IDs matched an expert hand. The historical and fresh batches have identical hand labels and five predicted severities for every frozen ID.

| Frozen image | Labeled | Detected | Matched |
|---|---|---|---|
| critical/4.png | both | right | yes |
| critical/5.png | right | left | no |
| excellent/11.png | left | left | yes |
| excellent/2.png | both | left | yes |
| excellent/3.png | right | right | yes |
| good/1.png | right | right | yes |
| good/2.png | left | left | yes |
| good/3.png | right | right | yes |
| warning/2.png | both | right | yes |
| warning/4.png | right | right | yes |

The source for critical/5.png shows one outstretched hand on the keys. The expert row specifies right. Both batches report left (fresh handedness confidence 0.9499). Mirror provenance is unknown. Instructor adjudication is pending. Coverage is 90%.

YAML macro accuracy was 0.689 with κ 0.103. Logistic regression on the same nine matched images scored 0.622 with κ 0.204. Predicting good for every criterion gave 35/45 correct (0.778).

Each confusion row below gives counts predicted good, warning and critical, in that order. Recall is undefined when the expert class has zero examples.

| Criterion | Expert good | Expert warning | Expert critical | Recall good / warning / critical |
|---|---|---|---|---|
| wrist_height | 5, 0, 1 | 2, 1, 0 | 0, 0, 0 | 0.83 / 0.33 / — |
| finger_curvature | 8, 1, 0 | 0, 0, 0 | 0, 0, 0 | 0.89 / — / — |
| thumb_position | 8, 0, 0 | 1, 0, 0 | 0, 0, 0 | 1.00 / 0.00 / — |
| wrist_lateral | 3, 2, 2 | 0, 1, 1 | 0, 0, 0 | 0.43 / 0.50 / — |
| hand_arch | 5, 0, 0 | 2, 0, 1 | 1, 0, 0 | 1.00 / 0.00 / 0.00 |

## Reference geometry experiment

The offline wrist prototype measures height along a calibrated keyboard normal and measures lateral deviation against an elbow-to-wrist forearm axis projected onto the keyboard plane. Synthetic left/right fixtures verify the sign and camera rotation invariance. The frozen photos have neither a calibrated keyboard normal nor a co-registered elbow measurement, giving the prototype 0/10 coverage for evaluation. Collect the missing references and pianist/session groups before fitting thresholds. Production still uses the calibrated YAML. [Prototype](../../../src/technique_titan/eval/wrist_reference.py)
