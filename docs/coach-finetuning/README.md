# Qwen3.5-4B coaching fine-tuning plan

Train a reproducible **Qwen3.5-4B** adapter in Google Colab using synthetic coaching scenarios and real practice cases contributed by Aaron. The adapter’s job is to express one correction that the Live policy has already approved. The success condition is a downloadable adapter that improves grounded coaching on unseen cases. Browser release has its own device and quality gates.

## Starting evidence

The reported runs used prompted, post-trained Qwen checkpoints before Technique Titan fine-tuning. On 25 frozen wording probes, 4B passed 24/25 and 0.8B passed 13/25. Those are validator pass rates. The checker missed at least one reversed correction. On ten stricter Live cases both models copied the displayed template. For 4B, warm Live latency was 2.46 s median and 3.49 s p95 on native Apple M5 MLX. The existing two-step adapter smoke test used 0.8B and verified the training mechanics. [Baseline results](../../data/coach/benchmark_v1/README.md)

4B is the training target because it was more reliable on the wording probes. Keep its untuned checkpoint as the matched control. Fine-tuning may improve schema compliance, choice among reviewed descriptions and consistency on unfamiliar scenarios. It can reduce total latency if the model emits fewer tokens and stops sooner. The same 4B architecture still has comparable work per decoded token at the same precision. Measure tokens, throughput and elapsed time separately. Improvements to landmark or posture accuracy belong to the scoring benchmark. [Posture audit](../../data/coach/benchmark_v1/posture.md)

## Experiment milestones

The dependency column lists prerequisite milestones by ID. Update status and link the measured evidence after each run. Rebuild the network after changing the table. The Graphify edges point from each prerequisite to the milestone it unlocks.

| ID | Milestone | Depends on | Status | Evidence to attach |
|---|---|---|---|---|
| M1 | Specify wording and output contract | — | Drafted | [Contract and experiments](colab.md) |
| M2 | Generate synthetic coaching cases | M1 | Pending | [Synthetic intake and coverage](dataset.md) |
| M3 | Collect Aaron’s real practice cases | M1 | Awaiting contributions | [Capture and privacy instructions](dataset.md#real-cases-from-aaron) |
| M4 | Review corpus and freeze grouped splits | M2, M3 | Pending | [Dataset and leakage checks](dataset.md#review-and-split) |
| M5 | Smoke-train and resume 4B in Colab | M1 | Pending | [GPU preflight and smoke run](colab.md#colab-execution) |
| M6 | Measure matched 4B and template baselines | M4, M5 | Pending | [Evaluation and comparison](evaluation.md) |
| M7 | Train and select mixed-data 4B adapter | M4, M5, M6 | Pending | [Training runs and checkpoint selection](colab.md#experiments) |
| M8 | Qualify adapter on untouched cases | M7 | Pending | [Offline qualification](evaluation.md#offline-qualification) |
| M9 | Verify export on desktop and mobile | M8 | Pending | [Browser measurements](evaluation.md#browser-measurements) |
| M10 | Decide opt-in pilot and rollback | M9 | Pending | [Pilot decision](evaluation.md#pilot-decision) |

M2, M3 and M5 can overlap. Synthetic fixtures can verify the training pipeline while Aaron collects clips. Every completed milestone needs a reproducible command or notebook revision, dataset and model revision where applicable, result, and next decision.

## Graphify network

Open the interactive graph and report under `graphify-out/qwen-4b/` in the repository. Start at “Decide opt-in pilot and rollback” and use the reverse dependency query to see what unlocks it. Regenerate after editing the milestone table with the Python interpreter from the installed Graphify environment. The rebuild uses the explicit dependency table and linked evidence documents as its source.

```sh
head -1 "$(command -v graphify)"
# Use the interpreter path printed on the first line, without its #! prefix.
<graphify-python> docs/coach-finetuning/build_graph.py
graphify affected "Decide opt-in pilot and rollback" --relation unlocks --depth 6 --graph graphify-out/qwen-4b/graph.json
graphify path "Specify wording and output contract" "Decide opt-in pilot and rollback" --graph graphify-out/qwen-4b/graph.json
```

## Deliverables

- A revisioned mixed-source corpus manifest, grouped splits and review evidence.
- A pinned Colab notebook, run manifest and best 4B PEFT adapter and tokenizer saved in private storage.
- A paired benchmark against untuned 4B and templates. The report includes grounded validator pass, instructor preference and latency.
- An export report and opt-in pilot decision for each device tier. A qualified offline adapter remains a useful experiment result if the browser export misses its budget.

The earlier implementation record documents the Live integration and 0.8B smoke test. Use this plan for the 4B work. [November implementation plan](../superpowers/plans/2026-11-18-qwen-coach-finetuning.md)
