# Qwen3.5 coaching benchmark, 2026-11-18

The Live experiment asks whether on-device wording adds value once a correction has been selected. Both untrained Qwen3.5 checkpoints reproduced the displayed template on all ten eligible interventions. These synthetic scenarios give no evidence of a wording benefit. Keep templates as the default pending blinded review and a stronger result on distinct instructor scenarios.

| Inputs | Candidate | Validator pass | Identical to template before fallback | Local load | Generation median / p95 |
|---|---|---:|---:|---:|---:|
| 25 frozen wording probes | Template | 25/25 | 25/25 | — | — |
| 25 frozen wording probes | 0.8B | 13/25 | 0/25 | 4.03 s | 1.59 / 4.02 s |
| 25 frozen wording probes | 4B | 24/25 | 0/25 | 3.88 s | 3.30 / 4.75 s |
| 10 Live interventions | Template | 10/10 | 10/10 | — | — |
| 10 Live interventions | 0.8B | 10/10 | 10/10 | 3.25 s | 0.67 / 1.03 s |
| 10 Live interventions | 4B | 10/10 | 10/10 | 3.95 s | 2.46 / 3.49 s |

Measurements used the Apple M5, text-only MLX-LM 0.31.3, 4-bit checkpoints, snapshot tokenizers, thinking disabled, greedy decoding and 64 new tokens. Latencies include prompt processing. Weight download and browser execution require separate measurements. The nine Live traces include 21 frames with no intervention and additional frames holding the previous selection. The browser policy test checks the expected hand and issue on every frame. Python replays the resulting expected interventions across candidates. [Run metadata and checksums](runs.json)

On the legacy frozen probes the 0.8B model produced seven malformed or incomplete JSON outputs, three length violations and two number violations. A passing response to probe-01 also interpreted a low signed wrist metric as a low anatomical wrist and suggested raising it. The approved correction was to lower it. Live v2 supplies the observation, selects among reviewed descriptions of that observation, and preserves the approved fix. This bounds variation. A new wording candidate needs evidence of better feedback before promotion.

## Product flow

LivePractice receives a per-hand score response from the landmarks or frame API. Each response includes criterion metrics and ranked YAML tips. Live shows smoothed scores and evaluates current observations, using a 1.2-second dwell, confidence threshold 0.6, side-view confirmation for wrist height and an eight-second per-issue cooldown after dismissal. It presents one correction across both hands. Hands remain individually visible. A saved weekly focus breaks ties after severity. These timing settings are provisional.

Live shows the selected template immediately. Its coach-plan request includes the selected score, five schema metrics, and same-hand aggregates from up to 40 saved sessions. The server filters by date, compares two groups of three comparable sessions and records insufficient history otherwise. The v2 wording extension accompanies the existing plan. The worker receives the short plan and approved wording. The browser accepts only a matching observation and action. Tracking loss, stop, or an intervention change invalidates outstanding results.

Photo and Video use the in-process analyze payload and keep their existing plan. Progress consumes saved hand summaries, session drafts and the weekly focus lock. The model receives no account identifier, images or session rows.

## Reproduction

Use the repo Python environment for templates and the isolated coach environment for MLX.

```sh
.venv/bin/python -m technique_titan.coach.replay --output /tmp/frozen-template.json
.venv/bin/python -m technique_titan.coach.replay --probes data/coach/live_replay_v1.json --output /tmp/live-template.json
.venv-coach/bin/python -m technique_titan.coach.replay --snapshot "$MODEL_SNAPSHOT" --probes data/coach/live_replay_v1.json --output /tmp/live-candidate.json
```

Set MODEL_SNAPSHOT to the downloaded snapshot directory for the revision in runs.json. Omit the probes option for the original frozen set. Run the Live policy and page replay from web with `npm test`.

## Instructor review request

Please review the taxonomy and use the blinded worksheet to rate the **displayed** tip, including any template fallback. Each group of three anonymized candidates shares an observed issue and approved correction. Score each dimension 0 (fails), 1 (partly meets) or 2 (meets). Record a preferred letter or a tie and cite the phrase supporting your judgment. Keep the decoding key with the coordinator until ratings are locked. [Blinded worksheet](blind_ratings.csv)

| Dimension | Prompt |
|---|---|
| Correctness | Does the advice match the hand, anatomical direction and approved correction? |
| Evidence | Is every claim supported by the observation or comparable history? |
| Actionability | Can a student perform one specific correction at the keyboard? |
| Tone | Is the language brief, comprehensible and age-appropriate? |

Please identify missing cases for all five criteria and both hands, including unsuitable views, recovery, first and repeated cues, and supported or insufficient history. For contributed examples, record local provenance, consent, clearance for cloud text processing and group related scenarios before splitting. For the posture audit, please adjudicate the source orientation and hand of critical/5.png. [Posture audit](posture.md)

## Proposed pilot decision

For Aaron and instructors to decide before tuning: require at least 95% validation on development and frozen probes, zero reversed corrections or unsupported progress claims, and blinded preference over both templates and prompted 0.8B. A candidate target for discussion is at least 60% wins counting ties as half a win. Measure warm p95 against the current 2.5-second timeout and propose at most 5% fallback on supported reference devices. Initial download, device list and minimum sample size require agreement. The existing template path supplies the first tip during model loading.

The review worksheet is ready locally. No ratings, consent or final budgets have been entered. For rollback, turn off on-device wording. For a build-wide rollback, clear both model environment settings and rebuild the frontend.

## Local training smoke

MLX-LM trained the Qwen3.5-0.8B 4-bit text backbone for two steps on synthetic thumb-position rows using rank 8 and seed 0. The adapter exposed 2.015M trainable parameters. Validation loss went from 2.945 to 1.853 and peak memory was 4.595 GB. These numbers verify the trainable modules and save path.

The notebook's PyTorch/PEFT workflow was also exercised locally at FP32 on the upstream checkpoint. It masked the prompt, saved optimizer and scheduler state, resumed Trainer from step one, reloaded the PEFT adapter and generated JSON. The CUDA precision, Colab allocation and private Drive cells still need a supervised cloud run. A two-step smoke result carries no release or quality decision.

The ignored smoke artifacts include the PEFT adapter, tokenizer, both resumable checkpoints and the evaluation report under `data/coach/adapters/smoke-2026-11-18/peft`. MLX weights from the separate 4-bit experiment are in the sibling `mlx` directory. The PEFT FP32 test used PyTorch 2.8.0, Transformers 5.3.0, PEFT 0.18.1 and TRL 0.29.0 and took 204 seconds. Its JSON response still advised moving the thumb downward for a wide reach. This is a grounding failure under the original five-field prompt.
