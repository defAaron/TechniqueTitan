# Qwen3.5-4B Colab runbook

Use the official post-trained `Qwen/Qwen3.5-4B` checkpoint. Record the exact revision, tokenizer and chat template hash. Train the language backbone on short text messages, with the vision tower frozen or absent on a verified text-only load path. Explicitly disable thinking at generation and verify the rendered chat template. Use the same tokenizer, prompt, quantization and decode settings for paired base and adapter runs. [Qwen model card](https://huggingface.co/Qwen/Qwen3.5-4B)

## Wording contract

The primary experiment keeps the worker’s existing `{"problem":"…","fix":"…"}` interface. For each policy-approved plan, provide reviewed observation options and the exact approved correction. The target is a concise reviewed observation chosen for the context and the unchanged action in `fix`. Include examples with several credible observation choices, so success cannot be explained by copying the first string. Preserve one correction, anatomical direction and laterality. Claims about change over time require verified comparable evidence. Shuffle eligible choices reproducibly to detect position bias.

Record how often options and examples actually differ from the default. If teacher preference stays tied, use the result to decide whether the approved wording catalog needs new variants. A separate latency experiment may test an output that contains only an approved observation ID, with the worker reconstructing `problem` and `fix` from the current plan. That needs a versioned contract and equivalent validation. Compare the ID prompt on both base and adapter to isolate the format effect. [Policy wording contract](../../src/technique_titan/coach/wording.py) · [Worker protocol](../../web/src/lib/coachModelProtocol.ts)

## Colab execution

1. Create a 4B notebook from the existing Colab workflow and point it at the new grouped manifest. Record Git revision and lock exact Python, Torch, Transformers, Accelerate, PEFT and bitsandbytes versions after the first successful smoke. Preserve that environment in subsequent runs. Confirm tokenizer, hybrid attention module names and CUDA usage before training. [Existing 0.8B notebook](../../notebooks/coach_qwen_finetuning_colab.ipynb)
2. Run `nvidia-smi` and record GPU, free VRAM, driver, CUDA, BF16 support and available scratch/Drive space. Use BF16 on hardware that supports it, and test FP16 on older GPUs. Runtime availability and lifetime vary. Use private Drive for checkpoints and local runtime storage for the active training workload. [Colab runtime limits](https://research.google.com/colaboratory/faq.html)
3. Load the pinned base as NF4 4-bit with double quantization and the tested compute dtype. Prepare the language backbone for k-bit training and attach LoRA. Print trainable module names and parameter counts. Verify expected attention modules receive adapters, the base stays frozen and the smoke run fits VRAM. [Transformers bitsandbytes guide](https://huggingface.co/docs/transformers/quantization/bitsandbytes)
4. Render user and assistant messages with the production prompt. In a decoded batch, verify labels are masked with `-100` for system, user and padding tokens. The supervised suffix contains the assistant JSON and its stop token. Check token counts before training, with explicit failure for a truncated target.
5. Train 5–10 synthetic optimizer steps. Save optimizer and scheduler state, RNG state and adapter to a named checkpoint. Resume from that checkpoint and verify both optimizer progress and nonzero adapter updates. Reload the adapter into the exact base and score a known fixture with greedy non-thinking decode. Log peak VRAM, trainable parameters and step time. If memory is tight, use batch 1 and gradient checkpointing, reduce sequence length only after checking every target fits, or use a Colab runtime with more memory.
6. In full runs, save once per epoch and before a session ends. Copy completed checkpoints to private Drive and verify reload. Save adapter config and weights, tokenizer and chat template, split hashes, eval reports and the run manifest. Keep model and user artifacts private until release is approved.

## Experiments

| Run | Purpose | Controlled settings |
|---|---|---|
| R0 | Establish matched untuned 4B baseline | Same NF4 backend, template, held-out inputs, no thinking, greedy, 64 new-token cap |
| R1 | Test mixed-data supervised training | QLoRA rank 8, alpha 16, dropout 0.05. Target attention projections that exist in 4B’s full and linear attention blocks. Verify exact module names in the smoke. |
| R2 | Test whether real cases improve generalization | Compare R1 with a synthetic-only adapter at matched update/token budget and seed. Compare on the same real dev sessions. Report source-mix and sampling parameters. |
| R3 | Test concise outputs and early stopping | Use selected R1 checkpoint first with identical decode settings. Then compare shorter targets/token budget or the observation-ID contract as a separate arm. Re-check schema, evidence and preference. |

For R1 and R2, start with AdamW, learning rate `1e-4`, 5% warmup with a linear schedule, microbatch 1 with accumulation 8, maximum sequence 512 tokens, gradient checkpointing and seed 0. Run up to three epochs with a development evaluation each epoch. Select by grounded pass first, then blinded preference or action correctness, then token length among equally good checkpoints. Change one factor at a time. If development failures persist despite falling loss, add distinct reviewed cases for those failure groups or try a lower learning rate on development. Keep hold-out cases untouched.

Each run manifest records run ID, repo/model/tokenizer revisions, prompt hash, split hashes, seed, quantization and precision, LoRA target modules, hyperparameters, GPU, memory, timings, checkpoint paths and output hashes. Save per-case outputs, validation codes and token/timing metrics under opaque IDs. [Evaluation and promotion](evaluation.md)
