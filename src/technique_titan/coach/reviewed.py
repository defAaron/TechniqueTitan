"""Validate the instructor-reviewed manifest and materialize its grouped MLX split."""
import hashlib
import json
from collections import Counter
from pathlib import Path

from .draft_paraphrases import CRITERIA, DIRECTIONS, plan_from_row, tip_errors, tip_from_row
from .eval_adapter import COACH_DIR, PROBE, SPLIT_DIR, read_jsonl, write_jsonl


def grouped_rows(manifest: Path, probes: Path = PROBE):
    data = json.loads(manifest.read_text())
    if data["version"] != 1 or data["probe_sha256"] != hashlib.sha256(probes.read_bytes()).hexdigest():
        raise ValueError("Frozen probe revision mismatch")
    rows = data["examples"]
    if len(rows) < 200:
        raise ValueError(f"Need 200 instructor-reviewed examples, found {len(rows)}")
    groups = {f"probe-{i:02}": "probe" for i in range(1, len(read_jsonl(probes)) + 1)}
    partitions = {"train": [], "valid": []}
    prompts = {}
    for row in read_jsonl(probes):
        prompts[json.dumps(plan_from_row(row), sort_keys=True)] = "probe"
    cells = Counter()
    ids = set()
    for row in rows:
        partition = row["split"]
        if partition not in partitions:
            raise ValueError("Unknown split")
        group = row["group"]
        if (not group or groups.setdefault(group, partition) != partition
                or not row["reviewer"] or not row["provenance"] or row["cloud_cleared"] is not True):
            raise ValueError("Review, consent or group assignment missing or inconsistent")
        if not row["id"] or row["id"] in ids:
            raise ValueError("Missing or duplicate scenario ID")
        ids.add(row["id"])
        plan = plan_from_row(row)
        tip = tip_from_row(row)
        if tip is None or tip_errors(tip, plan):
            raise ValueError(f"Invalid tip for {row['id']}")
        key = json.dumps(plan, sort_keys=True)
        if prompts.setdefault(key, partition) != partition:
            raise ValueError("Prompt shared across partitions")
        cells[plan["criterion"], plan["direction"]] += 1
        partitions[partition].append({"id": row["id"], "messages": row["messages"]})
    if any(cells[c, d] < 8 for c in CRITERIA for d in DIRECTIONS) or not all(partitions.values()):
        raise ValueError("Incomplete cell coverage or empty split")
    return partitions


if __name__ == "__main__":
    for split, rows in grouped_rows(COACH_DIR / "review_manifest_v1.json").items():
        write_jsonl(rows, SPLIT_DIR / "reviewed-v1" / f"{split}.jsonl")
