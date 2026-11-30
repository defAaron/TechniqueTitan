# Coach LoRA training (local, Apple Silicon)

> The [Qwen3.5-4B Colab runbook](../../docs/coach-finetuning/colab.md) defines the next training experiment. The commands below reproduce the earlier 0.8B MLX workflow.

Spec: [`docs/PERSONALIZED_COACH.md`](../../docs/PERSONALIZED_COACH.md) §1.1, §5.4, §6.
Everything here runs on the developer Mac. Nothing is installed in the API
image, and adapters / merged weights stay gitignored.

## Status on November 18, 2026

The first adapter target is Qwen3.5-0.8B. The 30 historical template seeds and 25 frozen probes remain available for replay. The full experiment needs 200 instructor-reviewed examples, at least eight per applicable criterion/direction pair, and agreed teacher-rating and browser budgets. The current manifest has zero instructor-reviewed examples.

Run the [Colab notebook](../../notebooks/coach_qwen_finetuning_colab.ipynb) for supervised GPU training. The local commands below use MLX. See the [benchmark packet](benchmark_v1/README.md) for the prompted comparison and review instructions.

## Environment

Pinned: `mlx-lm==0.31.3` (`requirements-coach.txt`). Use the isolated arm64 Python 3.11 environment for the Qwen3.5 text workload.

```sh
python3.11 -m venv .venv-coach
.venv-coach/bin/pip install -r requirements-coach.txt
.venv-coach/bin/pip install -e . --no-deps
.venv-coach/bin/pip install opencv-python-headless==4.10.0.84
```

The last two lines let the drafter and eval import `technique_titan`
(`coaching.py` imports OpenCV). `mlx-lm` pulls NumPy 2 into this venv; that
is fine because the coach venv never loads MediaPipe. Keep the API `.venv`
on NumPy `<2`.

## 1. Drafts → review

Keep drafts and synthetic examples outside the reviewed manifest. Add approved, de-identified text to `review_manifest_v1.json`. Each record needs a stable scenario `id`, a `group`, the assigned `split` (train or valid), a reviewer code, provenance, explicit `cloud_cleared: true`, and the three chat `messages`. Retain consent records locally. Use training plans with the same wording contract and chat instruction as the reviewed product scenario.

Assign related rewrites, and examples from a common pianist or session, to one group before assigning splits. Use an opaque group code. Reserve `probe-01` through `probe-25` for the frozen probe families. Aim for roughly 10% development data while keeping whole groups together.

## 2. Validate and materialize the split

```sh
.venv-coach/bin/python -m technique_titan.coach.reviewed
```

This command validates the frozen probe checksum, review metadata, group isolation, unique cases and cell coverage, then writes the versioned experiment's MLX train and validation files to the ignored split directory.

## 3. Train

The MLX config sets the trainable layer count, rank, alpha,
dropout and projection targets. The config
[`lora_config.yaml`](lora_config.yaml) holds the spec values:

| Spec | `lora_config.yaml` |
|---|---|
| `q_proj`, `k_proj`, `v_proj`, `o_proj` | `lora_parameters.keys: [self_attn.q_proj, …]` |
| `r=8`, `alpha=16`, `dropout=0.05` | `rank: 8`, `scale: 2.0` (alpha / r), `dropout: 0.05` |
| AdamW, lr `1e-4`, 600 iters, batch 4, max seq 512, seed 0 | same keys |
| "every attention block" | `num_layers: -1` across both attention types |
| assistant message is the only target | `mask_prompt: true` |

Exact command:

```sh
.venv-coach/bin/mlx_lm.lora -c data/coach/lora_config.yaml
```

## 4. Gate

```sh
.venv-coach/bin/python -m technique_titan.coach.eval_adapter eval \
  --adapter-path data/coach/adapters --dev data/coach/split/reviewed-v1/valid.jsonl
```

Prints validator pass rate and exact-match rate (variety; lower is fine) for
dev and `probe.jsonl`. Exit 0 only when the validator pass rate is
**≥ 0.95 on both**. If it fails: add reviewed lines and train again. Do not
fuse or upload.

Record each run here:

| Date | Accepted lines | Dev pass | Probe pass | Dev exact | Gate |
|---|---|---|---|---|---|
| — | 30 (seed only) | not run | not run | not run | not trained |

## 5. Fuse (only after the gate passes)

```sh
.venv-coach/bin/mlx_lm.fuse \
  --model mlx-community/Qwen3.5-0.8B-4bit \
  --adapter-path data/coach/adapters \
  --save-path data/coach/merged
```

Export only after the development and frozen validation gates and the blinded preference target pass. Verify the exported browser build on reference devices, then obtain release approval. To roll back, clear both `VITE_COACH_MODEL_*` settings and rebuild the frontend. The local wording toggle also returns an individual browser to templates.
