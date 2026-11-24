"""CLI: preview or create the grouped hold-out split (trained-scorer spec TS1).

    python -m technique_titan.eval.split_v2            # preview only
    python -m technique_titan.eval.split_v2 --create   # write once, then freeze

The file is never overwritten. A new split needs a new version (v3) and approval.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .constants import CRITERIA, SEVERITIES
from .paths import find_repo_root
from .split import create_grouped_split


def render_summary(split: dict) -> str:
    lines = [
        f"version={split['version']} group_key={split['group_key']} seed={split['seed']}",
        f"groups: holdout={split['n_groups']['holdout']} train={split['n_groups']['train']}",
        f"files:  holdout={len(split['holdout'])} train={len(split['train'])} "
        "(train includes synthetic)",
        f"holdout groups: {', '.join(split['holdout_groups'])}",
        f"counted {split.get('count_basis', 'label_rows')}: "
        f"holdout={split.get('n_count_rows', {}).get('holdout', '?')} "
        f"train={split.get('n_count_rows', {}).get('train_real', '?')}",
    ]
    if split.get("groups_skipped_for_train_floor"):
        lines.append(
            "kept in train (holding out would starve a class): "
            + ", ".join(split["groups_skipped_for_train_floor"])
        )
    if split.get("v1_holdout_missing_labels"):
        lines.append(f"v1 hold-out ids without labels: {split['v1_holdout_missing_labels']}")
    lines.append("")
    lines.append(f"{'criterion':18s} " + " ".join(f"{'ho_' + s[:4]:>8s}" for s in SEVERITIES)
                 + " " + " ".join(f"{'tr_' + s[:4]:>8s}" for s in SEVERITIES))
    for c in CRITERIA:
        ho = split["counts"]["holdout"][c]
        tr = split["counts"]["train_real"][c]
        lines.append(f"{c:18s} " + " ".join(f"{ho[s]:8d}" for s in SEVERITIES)
                     + " " + " ".join(f"{tr[s]:8d}" for s in SEVERITIES))
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Preview or create the grouped v2 split.")
    parser.add_argument("--labels", type=Path, default=None)
    parser.add_argument("--v1-split", type=Path, default=None)
    parser.add_argument("--groups", type=Path, default=None, help="Grouping metadata CSV")
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--group-key", choices=("session_id", "pianist_id"), default="session_id")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--holdout-fraction", type=float, default=0.30)
    parser.add_argument("--min-per-class", type=int, default=5)
    parser.add_argument("--train-floor", type=int, default=None, help="default: --min-per-class")
    parser.add_argument(
        "--summary",
        type=Path,
        default=None,
        help="Batch summary: count only detected rows (default: data/processed/batch_summary.csv if present)",
    )
    parser.add_argument("--label-rows", action="store_true", help="Count label rows, ignoring detections")
    parser.add_argument("--create", action="store_true", help="Write the split (once)")
    args = parser.parse_args(argv)

    root = find_repo_root()
    labels = args.labels or root / "data" / "labels.csv"
    v1 = args.v1_split or root / "data" / "eval" / "holdout_split.json"
    groups = args.groups or root / "data" / "eval" / "groups.csv"
    output = args.output or root / "data" / "eval" / "holdout_split_v2.json"
    summary = None if args.label_rows else (args.summary or root / "data" / "processed" / "batch_summary.csv")
    if summary is not None and not summary.is_file():
        summary = None
    for path in (labels, v1):
        if not path.is_file():
            print(f"error: not found: {path}", file=sys.stderr)
            return 1
    if args.create and output.exists():
        print(f"error: {output} exists and is frozen; never regenerate it", file=sys.stderr)
        return 1

    split = create_grouped_split(
        labels,
        v1,
        metadata_path=groups,
        group_key=args.group_key,
        seed=args.seed,
        holdout_fraction=args.holdout_fraction,
        min_per_class=args.min_per_class,
        summary_path=summary,
        train_floor=args.train_floor,
    )
    print(render_summary(split), end="")
    if args.create:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(split, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {output}")
    else:
        print("preview only; pass --create to write and freeze it")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
