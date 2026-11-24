"""Frozen filename-level train / hold-out split."""

from __future__ import annotations

import json
import random
from collections import defaultdict
from pathlib import Path

from .labels import load_labels


def _stratum(filename: str) -> str:
    parts = Path(filename.replace("\\", "/")).parts
    if len(parts) > 1:
        return parts[0]
    return "_unstratified"


def _holdout_count(n: int, holdout_fraction: float) -> int:
    """Keep both sides non-empty when a folder has 2+ files; singletons stay in train."""
    if n <= 1:
        return 0
    n_holdout = int(round(n * holdout_fraction))
    return min(max(n_holdout, 1), n - 1)


def _unique_filenames(labels_path: Path) -> list[str]:
    seen: set[str] = set()
    filenames: list[str] = []
    for row in load_labels(labels_path):
        name = row["filename"]
        if name not in seen:
            seen.add(name)
            filenames.append(name)
    return filenames


def _create_split(
    filenames: list[str],
    *,
    seed: int,
    holdout_fraction: float,
) -> dict:
    groups: dict[str, list[str]] = defaultdict(list)
    for name in filenames:
        groups[_stratum(name)].append(name)

    rng = random.Random(seed)
    train: list[str] = []
    holdout: list[str] = []
    for key in sorted(groups):
        items = sorted(groups[key])
        rng.shuffle(items)
        n_holdout = _holdout_count(len(items), holdout_fraction)
        holdout.extend(items[:n_holdout])
        train.extend(items[n_holdout:])

    return {
        "seed": seed,
        "holdout_fraction": holdout_fraction,
        "train": sorted(train),
        "holdout": sorted(holdout),
    }


def load_or_create_split(
    labels_path: Path,
    split_path: Path,
    *,
    seed: int = 42,
    holdout_fraction: float = 0.30,
) -> dict:
    """Return ``{"seed", "holdout_fraction", "train", "holdout"}``.

    Split by **filename** (not hand-row). Stratify by first path component
    (excellent/good/warning/critical) when present. If split_path exists, load it
    and do not reshuffle. Write it when creating. Filenames sorted in each list.
    """
    split_path = Path(split_path)
    if split_path.is_file():
        with open(split_path, encoding="utf-8") as handle:
            return json.load(handle)

    payload = _create_split(
        _unique_filenames(labels_path),
        seed=seed,
        holdout_fraction=holdout_fraction,
    )
    split_path.parent.mkdir(parents=True, exist_ok=True)
    split_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


# ---------------------------------------------------------------------------
# Split v2: grouped, frozen, v1 hold-out kept as a subset (trained-scorer TS1).
# ``load_or_create_split`` above and data/eval/holdout_split.json stay untouched.
# ---------------------------------------------------------------------------

SPLIT_V2_VERSION = "v2"


def _sha256(path: Path) -> str:
    import hashlib

    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _class_counts(label_rows: list[dict]) -> dict:
    from .constants import CRITERIA, SEVERITIES

    counts = {c: {s: 0 for s in SEVERITIES} for c in CRITERIA}
    for row in label_rows:
        for c in CRITERIA:
            sev = str(row.get(c) or "").strip().lower()
            if sev in counts[c]:
                counts[c][sev] += 1
    return counts


def _deficit(counts: dict, min_per_class: int) -> int:
    return sum(max(0, min_per_class - n) for per in counts.values() for n in per.values())


def _add_counts(total: dict, extra: dict) -> dict:
    return {c: {s: total[c][s] + extra[c][s] for s in total[c]} for c in total}


def create_grouped_split(
    labels_path: Path,
    v1_split_path: Path,
    *,
    metadata_path: Path | None = None,
    group_key: str = "session_id",
    seed: int = 42,
    holdout_fraction: float = 0.30,
    min_per_class: int = 5,
    created_at: str | None = None,
    summary_path: Path | None = None,
    train_floor: int | None = None,
) -> dict:
    """Build (but do not write) a grouped split.

    Unit = group (:func:`groups.group_of`). Every group touching a v1 hold-out
    file is forced into hold-out, so v1 stays a subset. Synthetic rows are
    train-only. Further groups are added greedily, in seeded order, preferring
    the group that most reduces the shortfall against ``min_per_class`` for
    every (criterion, class), until about ``holdout_fraction`` of real groups
    are held out. Deterministic for fixed inputs and seed.

    With ``summary_path`` (a batch summary), class counts use only label rows
    that join to a detected hand, i.e. rows a scorer can be compared on.
    Undetected files still follow their group.

    ``train_floor`` (default ``min_per_class``) protects training data: an
    optional group is skipped when holding it out would push any
    (criterion, class) train count below the floor. Forced v1 groups ignore it.
    """
    from datetime import datetime, timezone

    from .groups import group_of, is_synthetic, load_group_metadata

    labels = load_labels(labels_path)
    metadata = load_group_metadata(labels, metadata_path)
    v1_split = json.loads(Path(v1_split_path).read_text(encoding="utf-8"))
    rows_by_file: dict[str, list[dict]] = defaultdict(list)
    for row in labels:
        rows_by_file[row["filename"]].append(row)

    real_files = sorted(f for f in rows_by_file if not is_synthetic(f))
    synthetic_files = sorted(f for f in rows_by_file if is_synthetic(f))
    files_by_group: dict[str, list[str]] = defaultdict(list)
    for name in real_files:
        files_by_group[group_of(name, metadata, group_key)].append(name)

    count_rows = rows_by_file
    if summary_path is not None:
        from .labels import load_csv_rows, merge_predictions_and_labels
        from .constants import CRITERIA

        count_rows = defaultdict(list)
        matched = merge_predictions_and_labels(load_csv_rows(Path(summary_path)), labels)
        for m in matched:
            count_rows[m["filename"]].append({c: m.get(f"true_{c}") for c in CRITERIA})

    group_counts = {
        g: _class_counts([r for f in files for r in count_rows.get(f, [])])
        for g, files in files_by_group.items()
    }
    v1_holdout = set(v1_split.get("holdout") or [])
    forced = sorted(
        g for g, files in files_by_group.items() if any(f in v1_holdout for f in files)
    )
    missing_v1 = sorted(v1_holdout - set(real_files))

    rng = random.Random(seed)
    remaining = sorted(set(files_by_group) - set(forced))
    rng.shuffle(remaining)

    floor = min_per_class if train_floor is None else train_floor
    target = max(len(forced), int(round(len(files_by_group) * holdout_fraction)))
    holdout_groups = list(forced)
    counts = _class_counts([])
    for g in holdout_groups:
        counts = _add_counts(counts, group_counts[g])
    train_counts = _class_counts([])
    for g in files_by_group:
        if g not in holdout_groups:
            train_counts = _add_counts(train_counts, group_counts[g])

    def starves_train(g: str) -> bool:
        return any(
            group_counts[g][c][s] > 0 and train_counts[c][s] - group_counts[g][c][s] < floor
            for c in train_counts
            for s in train_counts[c]
        )

    skipped_for_floor: list[str] = []
    while len(holdout_groups) < target and remaining:
        allowed = [g for g in remaining if not starves_train(g)]
        skipped_for_floor = sorted(set(remaining) - set(allowed))
        if not allowed:
            break
        current = _deficit(counts, min_per_class)
        best, best_gain = allowed[0], 0
        for g in allowed:
            gain = current - _deficit(_add_counts(counts, group_counts[g]), min_per_class)
            if gain > best_gain:
                best, best_gain = g, gain
        remaining.remove(best)
        holdout_groups.append(best)
        counts = _add_counts(counts, group_counts[best])
        train_counts = {
            c: {s: train_counts[c][s] - group_counts[best][c][s] for s in train_counts[c]}
            for c in train_counts
        }

    holdout_set = {f for g in holdout_groups for f in files_by_group[g]}
    train = sorted([f for f in real_files if f not in holdout_set] + synthetic_files)
    train_real_rows = [r for f in real_files if f not in holdout_set for r in count_rows.get(f, [])]
    holdout_rows = [r for f in sorted(holdout_set) for r in count_rows.get(f, [])]
    return {
        "version": SPLIT_V2_VERSION,
        "group_key": group_key,
        "seed": seed,
        "holdout_fraction": holdout_fraction,
        "min_per_class": min_per_class,
        "train_floor": floor,
        "groups_skipped_for_train_floor": skipped_for_floor,
        "created_at": created_at
        or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "labels_sha256": _sha256(labels_path),
        "metadata_sha256": _sha256(metadata_path)
        if metadata_path is not None and Path(metadata_path).is_file()
        else None,
        "v1_split_sha256": _sha256(v1_split_path),
        "v1_holdout_missing_labels": missing_v1,
        "count_basis": "detected_rows" if summary_path is not None else "label_rows",
        "summary_sha256": _sha256(summary_path) if summary_path is not None else None,
        "n_count_rows": {"holdout": len(holdout_rows), "train_real": len(train_real_rows)},
        "train": train,
        "holdout": sorted(holdout_set),
        "holdout_groups": sorted(holdout_groups),
        "n_groups": {
            "holdout": len(holdout_groups),
            "train": len(files_by_group) - len(holdout_groups),
        },
        "counts": {
            "holdout": counts,
            "train_real": _class_counts(train_real_rows),
        },
    }


def load_split_v2(split_path: Path) -> dict:
    """Load a frozen v2 split. Never creates one (creation is an explicit CLI step)."""
    split_path = Path(split_path)
    if not split_path.is_file():
        raise FileNotFoundError(
            f"v2 split not found: {split_path}. Create it once with "
            "`python -m technique_titan.eval.split_v2 --create` and commit it."
        )
    payload = json.loads(split_path.read_text(encoding="utf-8"))
    if payload.get("version") != SPLIT_V2_VERSION:
        raise ValueError(f"{split_path} is not a v2 split")
    return payload


def resolve_sides(
    split: dict,
    filenames,
    *,
    metadata: dict[str, dict[str, str]] | None = None,
) -> dict[str, str | None]:
    """Map each labeled filename to ``"train"``, ``"holdout"`` or ``None``.

    v1 (no ``version``): only listed files get a side, as before.
    v2: listed hold-out files are hold-out; any other labeled file is train,
    except a file whose group is a frozen hold-out group (labeled after the
    freeze from a held-out session), which is excluded rather than leaked.
    """
    from .groups import group_of

    holdout = set(split.get("holdout") or [])
    train = set(split.get("train") or [])
    if split.get("version") != SPLIT_V2_VERSION:
        return {
            f: ("holdout" if f in holdout else "train" if f in train else None)
            for f in filenames
        }
    held_groups = set(split.get("holdout_groups") or [])
    key = split.get("group_key", "session_id")
    sides: dict[str, str | None] = {}
    for f in filenames:
        if f in holdout:
            sides[f] = "holdout"
        elif group_of(f, metadata or {}, key) in held_groups:
            sides[f] = None
        else:
            sides[f] = "train"
    return sides
