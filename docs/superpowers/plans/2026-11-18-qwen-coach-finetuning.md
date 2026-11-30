# Qwen coaching implementation plan

> The [Qwen3.5-4B Colab experiment plan](../../coach-finetuning/README.md) supersedes this document’s 0.8B training target. The completed Live and baseline work below is the implementation record.

**Branch** `feat/qwen-coach-finetuning`  
**Status** Phase 0 measured. Live v2 and local training smoke implemented. Instructor review and release criteria pending.  
**Implementation agent** Astra, supervised by Aaron Dutta.

Implement a live coaching flow that selects one observed issue, explains one approved correction, and uses Qwen when it improves the feedback. Run posture scoring experiments against their own expert-labeled benchmark. The first product milestone is a replayable live coaching benchmark that compares reviewed templates with prompted Qwen on identical scenarios.

Sources: [architecture blueprint](../../../TechniqueTitan_Architecture_Implementation_Blueprint.pdf), [personalized coach design](../../PERSONALIZED_COACH.md), [coach implementation](../../../src/technique_titan/coach/README.md), [training runbook](../../../data/coach/TRAIN.md), and [ML upgrade plan](../../ML_UPGRADE.md). The blueprint PDF is currently local to this checkout. This plan contains the implementation decisions needed to proceed if that PDF is unavailable.

## How Astra should run the work

- Read [AGENTS.md](../../../AGENTS.md) and the [error history](../../errors.md) before making changes. Verify the feature branch and working tree. Preserve user files and existing in-progress work.
- Own implementation, fixtures, tests, experiments, measurement, and documentation. Start with the first open phase and update its checklist as evidence becomes available. Use Aaron’s review for product direction and milestone decisions. Continue independent work during instructor review or other external dependencies.
- Post the measured result, changed files, and unresolved decisions at each milestone. Aaron supervises scope, any change to data collection or hosting, and release. Instructors provide the expert labels and blinded ratings.
- Use the repo’s Python and frontend environments for application checks. Keep MLX in `.venv-coach`. Run focused pytest and Vitest checks for affected behavior and `npm run build` from `web/` for web changes.
- Follow the repo’s Git instructions. When commits are requested, use reviewable slices for replay/evaluation, policy, browser integration, training, and pilot. Record significant fixes in the error log.

## Baseline and model selection

| Area | Starting point |
|---|---|
| Posture scoring | YAML default. Cached batch reproduced 68.9% macro agreement and κ 0.103 on nine matched hold-out images. The tenth, `critical/5.png`, has a laterality disagreement. Always predicting `good` scored 77.8% on the same matched subset. |
| Coaching policy | Existing `CoachPlan`, 1.2-second dwell, and weekly focus. Live currently sends empty history. |
| Wording | Reviewed YAML templates, optional WebGPU worker, and existing tip validator. The current worker rewrites a five-field plan and uses a 2.5-second request timeout. |
| Training | 30 template seed rows, zero development rows under the current split, and 25 frozen probes. The existing MLX config targets `mlx-community/Qwen3.5-0.8B-4bit`. |

Use **Qwen3.5-0.8B** as the first LoRA target. Benchmark its prompted base and prompted **Qwen3.5-4B** before training. Use text-only chat with thinking disabled for short JSON responses. Treat 4B as an offline comparison initially. Run the first full training experiment in **Google Colab** when a suitable GPU is available, with local Apple Silicon MLX as the fallback. Record the exact model revision, tokenizer and prompt format, quantization, license, runtime, and device for each run. The initial deployment design uses the existing opt-in browser worker and template fallback.

## Phase 0 — Establish reproducible baselines

- [x] Map the current flow from the Live page and scoring API through `CoachPlan`, `coachModelProtocol.ts`, the worker, and Python/TypeScript validators. Record what Photo, Video, and Progress consume before changing shared types.
- [x] Create a small versioned replay fixture set from synthetic observations and reviewed scenarios. Cover first correction, recurrence, competing issues, both hands, low quality, recovery, insufficient history, and delayed responses. Store expected issue, direction, allowed action, and whether an intervention should occur.
- [x] Add a replay command with template and prompted-model modes. Capture model/config revision, eligible and suppressed cases, validation errors, fallback rate, and generation latency. Report browser cold start and warm generation separately when testing browser builds.
- [x] Rebuild the raw-image batch in a fresh output directory and account for all ten original hold-out IDs. Review the `critical/5.png` mismatch against the source and expert label. Include matched coverage, per-class recall, confusion matrices, and a majority-class baseline. Record any discrepancy between fresh and cached results.

**Exit criterion** The same versioned fixtures run against every coaching candidate, templates have a recorded baseline, and the posture report accounts for every frozen ID.

## Phase 1 — Extend the coaching policy and wording contract

- [x] Add a versioned extension to the existing plan. Carry the selected hand, criterion and direction, severity, a permitted action ID, and an optional verified trend. Keep tracking quality distinct from issue confidence. Preserve compatibility for existing callers during rollout.
- [x] Apply per-criterion quality and evidence gates before selection. Build on the existing dwell, add a per-hand/per-issue cooldown, and choose one intervention deterministically. Test both-hands behavior, reacquisition after tracking loss, and a new actionable issue during cooldown.
- [x] Pass Live a bounded history summary from opt-in saved sessions. Represent insufficient evidence explicitly. Make current-error claims depend on current observations and progress claims depend on comparable measurements.
- [x] Update the browser worker and validators for the versioned contract. Keep the approved action owned by the policy. Request wording asynchronously when a new intervention is selected, discard responses for stale plans, and keep the template visible through timeout, validation failure, and unsupported WebGPU.
- [x] Add accessible text for capture and scoring status. Replay unsuitable wrist-height views, unsupported trends, wrong-hand advice, and reversed directions through the normal Live entry point.

**Exit criterion** Live reliably selects one evidence-backed intervention, and the template path works independently of generation. Photo, Video, and Progress pass their compatibility checks.

## Phase 2 — Collect examples and measure prompted Qwen

- [ ] Ask instructors to review the scenario taxonomy and a rubric for correctness, evidence, actionability, and tone. Use distinct scenarios across five criteria, both hands, supported trends, and first versus repeated corrections.
- [ ] Grow the accepted set toward the existing pilot target of **200 instructor-reviewed examples**, with at least **8 per applicable criterion/direction pair**. Record provenance and consent for contributed examples. Preserve the frozen 25 probes and group rewritten or related scenarios, and real pianist/session examples, into the same split.
- [ ] Run templates, prompted 0.8B, and prompted 4B on identical held-out inputs. Have teachers score outputs blind to the generator. Use the results to propose the minimum useful improvement and latency/fallback budgets with Aaron. Freeze the rubric and release criteria before tuning.

**Exit criterion** A versioned training and evaluation manifest, completed blinded baseline ratings, and enough reviewed examples to train and evaluate the adapter.

## Phase 3 — Train and evaluate the Qwen adapter

- [ ] Build and smoke-test the Colab notebook described below. Run the full experiment after the data gate. If GPU access or session limits prevent completion, run locally with the pinned MLX toolchain and existing [LoRA config](../../../data/coach/lora_config.yaml). Log the backend, data revision, model revision, seed, hyperparameters, duration, and measured results for either route.
- [ ] Compare the tuned adapter with the identical prompted 0.8B base using the same decoding settings and held-out inputs. Keep the existing **≥95% validator-pass gate on both development and frozen probes**, and report blinded teacher preference, unsupported claims, and results by scenario type.
- [ ] Review grounding failures explicitly, including claims of improvement without evidence and an action that conflicts with the selected issue. If the adapter misses the gate, classify the errors and revise coverage or prompting using development cases. Keep the frozen probes out of training and tuning.

**Exit criterion** The adapter clears validation, meets the pre-agreed teacher-rated improvement over templates and prompted 0.8B, and has reproducible evaluation evidence.

### Colab training workflow

- [x] Astra creates `notebooks/coach_qwen_finetuning_colab.ipynb` with setup, data validation, smoke training, full training, checkpoint resume, evaluation, and artifact download cells. Aaron supervises the interactive run in his Colab account.
- [ ] On a fresh GPU runtime, use `nvidia-smi` and a PyTorch CUDA check to record the actual GPU, memory, and supported precision. Pin and record PyTorch, Transformers, PEFT, and TRL versions after the smoke run. Load the upstream `Qwen/Qwen3.5-0.8B` checkpoint and start with plain LoRA at the GPU’s supported mixed precision. Use 4-bit QLoRA with bitsandbytes if memory calls for it. [TRL SFT](https://huggingface.co/docs/trl/sft_trainer) · [Bitsandbytes quantization](https://huggingface.co/docs/transformers/quantization/bitsandbytes)
- [ ] Load the versioned, reviewed coaching text and grouped split manifest. Use synthetic fixtures for the smoke run. Use de-identified instructor-reviewed text cleared for cloud processing for the full run. Keep raw camera data, account identifiers, and student session exports local. Verify that training loss applies only to assistant responses and that no training groups overlap evaluation.
- [ ] Train a few steps, reload the adapter, and verify structured generation before the full run. Save resumable Trainer checkpoints, including optimizer and scheduler state, to a private Google Drive folder or download them. Test resuming from a checkpoint. Free Colab GPU allocation and session duration can vary. [Google Colab FAQ](https://research.google.com/colaboratory/faq.html)
- [ ] Bring back the PEFT adapter, tokenizer and model revision metadata, run manifest, and evaluation report. Use the shared validator and scenario IDs for comparison. Compare the adapter with a prompted base running under the same backend and decode settings. Store downloaded artifacts in ignored paths.

## Phase 4 — Verify browser export and prepare an opt-in pilot

- [ ] Merge the passing adapter into its matching base with PEFT for Colab training or fuse it with MLX for local training. Export the merged model to the ONNX format the browser worker expects. Re-run the evaluation on the exported build and measure download size, time to first tip, warm p50/p95 latency, and fallback frequency on reference devices.
- [x] Verify that disabled settings, unsupported devices, and failed fetches use templates. Verify the worker discards late replies after stop, reset, or an issue change. Capture aggregate diagnostics without retaining raw camera data.
- [ ] Present the evidence and rollback instructions to Aaron before publishing weights or enabling the feature. For the pilot, track opt-in usage, teacher-rated usefulness, unsupported claims, and fallback rate against the agreed criteria.

**Exit criterion** An opt-in build meets the agreed quality and browser budgets, and the template path has been verified as the rollback.

## Posture accuracy track

Start the benchmark audit in Phase 0. Collect instructor-labeled photos and clips with angle, hand, task, pianist, and session metadata. Keep the original split for historical comparison and create a new benchmark grouped by pianist. Prototype dependable geometry for wrist lateral deviation and wrist height, then compare retuned YAML and the current logistic regression under identical coverage. Add a temporal model after collecting labeled intervals for a specific event. Report severity agreement alongside coverage and warning/critical recall, and use the existing **85% expert-agreement target** and fresh hold-out comparisons to guide promotion.

## Handoff log

| Date | Milestone | Evidence and next action |
|---|---|---|
| 2026-11-18 | Branch and plan | Start Phase 0 with the module map and a replay fixture outline. Use the cached posture figures above as historical reference for the fresh batch. |
| 2026-11-18 | Reproducible baselines | [Benchmark packet](../../../data/coach/benchmark_v1/README.md) and [fresh posture audit](../../../data/coach/benchmark_v1/posture.md). Frozen probe passes were 25/25 template, 13/25 Qwen3.5-0.8B and 24/25 Qwen3.5-4B. YAML and logistic regression reproduced 0.689 and 0.622 at 9/10 coverage. |
| 2026-11-18 | Live policy and wording | Nine shared traces cover dwell, contention, loss and recurrence. The page test exercises scoring, side-view filtering, template rendering and a delayed reply. Across ten eligible v2 interventions, both models exactly reproduced the template. Keep default templates. |
| 2026-11-18 | Review | [Blind rating sheet](../../../data/coach/benchmark_v1/blind_ratings.csv), rubric and [grouped manifest](../../../data/coach/review_manifest_v1.json) prepared. Instructor ratings, cleared examples, adjudication of critical/5.png and Aaron’s threshold decisions remain open. |
| 2026-11-18 | Training smoke | [Colab notebook](../../../notebooks/coach_qwen_finetuning_colab.ipynb) uses the pinned upstream Qwen3.5-0.8B revision. Synthetic training and checkpoint reload/resume exercised locally. Local MLX trained 2.015M adapter parameters in two steps, with 4.595 GB peak memory. The CPU PEFT test took 204 s at FP32, resumed with a nonzero learning rate, restored its optimizer and emitted structured JSON. Local smoke artifacts are under the ignored data/coach/adapters/smoke-2026-11-18 directory. Cloud GPU validation, full training, final comparison, export and pilot remain gated. |
| 2026-11-18 | Reference geometry and pilot checks | Offline calibrated wrist metrics pass mirrored/rotated synthetic tests. Frozen photos lack plane/forearm calibration (0/10 coverage). Mock-worker and Live-page checks exercise fallback and stale results. Browser budgets still require an approved export and reference devices. |
