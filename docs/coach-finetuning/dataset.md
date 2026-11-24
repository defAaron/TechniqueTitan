# Coaching dataset

Each row describes one versioned Live plan and its reviewed short reply. Train on text derived from policy-selected observations. The recording itself stays in Aaron’s local collection.

## Synthetic cases

Generate from the replay fixtures, criterion/direction taxonomy and reviewed coaching catalog. Produce distinct situations rather than counting paraphrases of one fixture as independent coverage. Vary the selected hand, observed direction, severity, first versus repeated correction, and whether comparable history exists. Include tempting contradictions in development guardrail tests. Low quality, occluded hands, ambiguous camera angles, stale plans and insufficient evidence for an intervention belong in end-to-end suppression fixtures. They exercise the policy before a model request.

Review each target against the evidence and correction. A generation model may draft new cases, with a human checking the direction, relevance and naturalness before acceptance. Give difficult cases explicit coverage tags, including raised versus dropped wrist, left versus right, thumb direction and repeated feedback. Preserve the original probe families for evaluation. [Live fixtures](../../data/coach/live_replay_v1.json) · [Coaching catalog](../../config/coaching.yaml)

## Real cases from Aaron

1. Record short practice segments with the existing camera workflow across independent sessions. Capture clean technique, deliberate deviations, recovery, both hands and challenging angles. Record session code, clip code, timestamp, camera angle, mirroring and anatomical hand locally.
2. Run the normal Live analyser. Save the selected plan and enough local evidence to review it. Check the source clip to confirm the chosen hand, direction and correction. Send wrong or ambiguous selections to the posture or policy backlog.
3. Create a de-identified text example from confirmed plan fields. Aaron can supply his own footage and proposed wording. Use trained instructor review for anatomical direction and correction safety, especially for uncertain examples. Remove timestamps tied to identity, file paths, names and account identifiers from the cloud bundle. Use opaque local references to recover source frames when needed.
4. Mark the text cleared for Colab processing. Include only cleared rows in the private Colab input package. Keep raw footage, identity mapping and any uncleared notes local.

## Review and split

Start with the project’s **200 reviewed examples** target and at least **8 per applicable criterion/direction pair**. Aim for roughly equal synthetic and real examples in the first run, and publish the actual counts and distributions. Sample new evidence for sparse cases before generating more rewrites. Treat 200 as a pilot dataset. Grow through distinct sessions and targeted failure cases when development results show gaps.

Use opaque stable IDs and group descendants of the same scenario, take, clip, session and synthetic seed together. Freeze train/development/hold-out at approximately 70/15/15 by independent groups, with real session coverage in all three. Aaron’s real clips test generalization across his sessions. A cross-pianist claim needs a separate pianist-disjoint hold-out. The original 25 probes stay as historical regression coverage. Keep related source or generated cases out of train when their family touches evaluation. Deduplicate normalized inputs, outputs and near matches before freezing.

| Manifest field | Contents |
|---|---|
| Schema and IDs | Contract version, scenario ID, group ID, partition, source kind |
| Provenance | Synthetic seed or opaque source case, reviewer, review outcome, cloud-clearance flag |
| Input | Selected hand, criterion, direction, severity, approved action and observations, verified trend only where supported |
| Output | One reviewed `problem` and `fix` pair, plus scenario tags for analysis |
| Versioning | SHA-256 of the corpus and each split, prompt version, frozen probe checksum |

Add a versioned 4B manifest and materializer. The existing v1 validator and one-development-split manifest are references. The 4B materializer must reject overlap, unknown fields or actions, unsupported claims, missing review, and uncleared real rows. Export reviewable JSONL and record per-source/criterion/direction counts by split. Keep raw examples and checkpoints outside Git. [Existing manifest](../../data/coach/review_manifest_v1.json) · [Existing manifest checks](../../src/technique_titan/coach/reviewed.py)
