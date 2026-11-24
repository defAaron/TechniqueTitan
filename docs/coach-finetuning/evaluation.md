# Evaluation and release criteria

## Matched comparison

Run templates, untuned 4B and the candidate adapter on the same cases. Collect output before fallback and the rendered result after fallback. Match user prompts, tokenizer, quantization/backend, hardware, decoding, stop conditions and token cap in the base-to-adapter comparison. The older MLX results are historical context. Re-run the base in Colab for a paired comparison.

Report counts and rates overall and by synthetic/real source, session, criterion and direction. Track valid JSON, runtime validator pass, wrong hand, reversed direction, changed correction, unsupported trend, copied-template rate, and timeout/stale fallback. Grade correctness, evidence, actionability and tone with a randomized blinded comparison. Instructors should see the relevant plan and compare against the template and untuned 4B. Tabulate wins, losses and ties separately. Report sample size and uncertainty for paired differences.

## Offline qualification

Adopt these starting decision thresholds and freeze them before the first full run. Select checkpoints on development only, then run the frozen probes and the untouched real hold-out on the nominated candidate.

- **Validity** ≥95% on development, the 25 historical probes (at least 24/25), and the new hold-out. Run legacy and new schemas with their matching prompts. Retain the runtime validator across both.
- **Grounding** Zero reviewed wrong-hand tips, reversed corrections, changed actions or unsupported progress claims on the release hold-out. Report counts and severity for development failures.
- **Value** At least 60% blinded preference against each of template and untuned 4B, with ties worth half a win. Report ties explicitly and use distinct cases. Exact template copies earn no claim of improvement. Expand the hold-out when sample size or uncertainty precludes a clear decision.
- **Speed** Report prompt/output token counts, time to first token, generation tokens/s, and time to a complete validated tip. A faster adapter must show lower paired wall time at comparable quality. Evaluate shorter decoding or format changes as separate comparisons.

If any offline gate fails, record which slice caused it and the next experiment. Use development cases to iterate. If a hold-out family informs a fix, move that family to regression coverage and acquire new untouched evidence before qualification.

## Browser measurements

First verify that the chosen Qwen3.5-4B architecture and required operators run in the actual Transformers.js worker. Merge the qualified PEFT adapter into the pinned base in a mergeable precision, export and quantize the text-only inference path expected by the worker, and record exact artifact sizes and hashes. Compare the base+adapter, merged model and packaged ONNX candidate on the same cases. Reapply the offline quality gates after quantization. Treat export parity and browser compatibility as measured gates.

Test a recent Apple Silicon Mac, a Windows desktop GPU, current iPhone Safari, and current Android Chrome. Include a midrange device to establish fallback behavior. Record browser, OS, GPU, and cache state. Run the real Live camera and landmark detector throughout warm trials. Measure cold download bytes and duration, cache-warm initialization, warm end-to-end p50/p95, timeout/fallback, peak memory if exposed, and behavior over repeated interventions. Count all eligible requests, including failures and timeouts. Capture full response times in a diagnostic run with a longer deadline, then repeat with the production timeout to measure actual fallback. Report timed-out samples rather than dropping them from the timing summary. Use at least 30 warm requests per device/browser configuration across two runs, and report small-sample uncertainty.

The current pilot target is p95 within **2.5 s** and **≤5% timeout or validation fallback** on supported tiers. Track suppressed or stale interventions separately. Report cold download and initialization independently so Aaron can review the opt-in cost. [Current worker timeout](../../web/src/lib/coachModelProtocol.ts)

## Pilot decision

A qualifying 4B adapter can be kept as a reproducible offline result even if desktop or mobile WebGPU falls short. Approve browser opt-in only for tiers that pass the measured release gates. Keep the template visible immediately, ignore stale replies, and use templates after unsupported WebGPU, load/validation failure or timeout. If 4B gives teachers a clear quality gain and misses device targets, run the concise-output experiment before considering a separate deployment study.

The release record should link the selected run, human review, ONNX parity, device results and opt-in scope. Roll back by disabling the model toggle or clearing the model repository and revision variables and rebuilding the frontend.
