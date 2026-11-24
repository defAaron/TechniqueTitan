"""Leakage checker for train / hold-out splits (trained-scorer spec TS1).

    python -m technique_titan.eval.leakage --labels data/labels.csv \\
        --split data/eval/holdout_split_v2.json

Exit code 1 when any rule fails:

- ``group``: a group has files on both sides;
- ``path``: the same image appears on both sides after path normalization;
- ``bytes``: identical image bytes on both sides;
- ``image_near_duplicate``: perceptual hash within ``--hash-bits`` (the same
  photo resized, recompressed or re-exported);
- ``near_duplicate``: normalized 3D landmarks within ``--threshold`` (adjacent
  clip frames, the same pose re-shot);
- ``synthetic``: a synthetic ``f*`` row is in the hold-out.

Works on v1 (listed files only) and v2 splits (every labeled non-hold-out file
counts as train, as :func:`split.resolve_sides` decides).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

from .groups import group_of, is_synthetic, load_group_metadata, norm_path
from .labels import load_labels
from .paths import find_repo_root
from .split import resolve_sides

# Calibrated 2026-11-23 on data/raw (95 images): distinct photos are >= 0.123
# apart in landmark distance and >= 53/256 dHash bits; resaved copies
# (0.8x resize + JPEG q70) are <= 21 bits but up to 4.8 in landmark distance,
# so the hash, not landmarks, is what catches resaved photos.
DEFAULT_NEAR_DUP = 0.10
DEFAULT_HASH_BITS = 32


def dhash(path: Path, size: int = 16) -> np.ndarray | None:
    """256-bit difference hash of a grayscale thumbnail."""
    import cv2

    image = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
    if image is None:
        return None
    small = cv2.resize(image, (size + 1, size), interpolation=cv2.INTER_AREA)
    return (small[:, 1:] > small[:, :-1]).flatten()


def split_sides(split: dict, labels: list[dict], metadata: dict) -> dict[str, str]:
    """Every file with a side: listed files plus labeled files the split resolves."""
    names = {lab["filename"] for lab in labels}
    names |= set(split.get("train") or []) | set(split.get("holdout") or [])
    sides = resolve_sides(split, names, metadata=metadata)
    return {f: side for f, side in sides.items() if side is not None}


def normalized_landmarks(points, hand: str) -> np.ndarray | None:
    """Wrist at origin, 3D palm span (5-17) = 1, left hands mirrored.

    Pass MediaPipe *world* landmarks (metres, 3D): the 2D image palm span
    collapses in side views and would blow up the distance.
    """
    arr = np.asarray(points, dtype=float)
    if arr.ndim != 2 or arr.shape[0] != 21 or arr.shape[1] < 3:
        return None
    xyz = arr[:, :3] - arr[0, :3]
    span = float(np.linalg.norm(xyz[5] - xyz[17]))
    if not np.isfinite(span) or span <= 1e-9:
        return None
    xyz = xyz / span
    if hand == "left":
        xyz[:, 0] = -xyz[:, 0]
    return xyz


def load_landmarks(landmarks_dir: Path) -> dict[str, list[np.ndarray]]:
    out: dict[str, list[np.ndarray]] = defaultdict(list)
    for path in sorted(Path(landmarks_dir).glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        source = str(data.get("source") or "").replace("\\", "/")
        for hand in data.get("hands") or []:
            points = hand.get("world_landmarks") or hand.get("landmarks") or []
            vec = normalized_landmarks(points, str(hand.get("hand") or ""))
            if vec is not None:
                out[source].append(vec)
    return out


def check(
    split: dict,
    labels: list[dict],
    *,
    metadata: dict,
    raw_dir: Path | None = None,
    landmarks: dict[str, list[np.ndarray]] | None = None,
    near_dup_threshold: float = DEFAULT_NEAR_DUP,
    hash_bits: int = DEFAULT_HASH_BITS,
) -> list[dict]:
    """Return a list of failures (empty when the split is clean)."""
    failures: list[dict] = []
    sides = split_sides(split, labels, metadata)
    key = split.get("group_key", "session_id")

    for f, side in sorted(sides.items()):
        if side == "holdout" and is_synthetic(f):
            failures.append({"rule": "synthetic", "file": f})

    by_group: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for f, side in sides.items():
        by_group[group_of(f, metadata, key)][side].append(f)
    for g, per_side in sorted(by_group.items()):
        if len(per_side) > 1:
            failures.append(
                {
                    "rule": "group",
                    "group": g,
                    "train": sorted(per_side["train"]),
                    "holdout": sorted(per_side["holdout"]),
                }
            )

    by_path: dict[str, set[tuple[str, str]]] = defaultdict(set)
    for f, side in sides.items():
        by_path[norm_path(f)].add((side, f))
    for key_path, entries in sorted(by_path.items()):
        if len({side for side, _ in entries}) > 1:
            failures.append({"rule": "path", "files": sorted(f for _, f in entries)})

    real = {f: side for f, side in sides.items() if not is_synthetic(f)}
    if raw_dir is not None and Path(raw_dir).is_dir():
        by_hash: dict[str, list[tuple[str, str]]] = defaultdict(list)
        for f, side in real.items():
            path = Path(raw_dir) / f
            if path.is_file():
                by_hash[hashlib.sha256(path.read_bytes()).hexdigest()].append((side, f))
        for entries in by_hash.values():
            if len({side for side, _ in entries}) > 1:
                failures.append({"rule": "bytes", "files": sorted(f for _, f in entries)})

        hashes = {f: dhash(Path(raw_dir) / f) for f in real if (Path(raw_dir) / f).is_file()}
        hashes = {f: h for f, h in hashes.items() if h is not None}
        for fh in sorted(f for f in hashes if real[f] == "holdout"):
            for ft in sorted(f for f in hashes if real[f] == "train"):
                bits = int((hashes[fh] != hashes[ft]).sum())
                if bits <= hash_bits:
                    failures.append(
                        {"rule": "image_near_duplicate", "holdout": fh, "train": ft, "bits": bits}
                    )

    if landmarks:
        hold = [(f, v) for f, side in real.items() if side == "holdout" for v in landmarks.get(f, [])]
        train = [(f, v) for f, side in real.items() if side == "train" for v in landmarks.get(f, [])]
        seen: set[tuple[str, str]] = set()
        for fh, vh in hold:
            for ft, vt in train:
                dist = float(np.mean(np.linalg.norm(vh - vt, axis=1)))
                if dist < near_dup_threshold and (fh, ft) not in seen:
                    seen.add((fh, ft))
                    failures.append(
                        {"rule": "near_duplicate", "holdout": fh, "train": ft, "distance": round(dist, 4)}
                    )
    return failures


def nearest_cross_pairs(
    split: dict,
    labels: list[dict],
    metadata: dict,
    landmarks: dict[str, list[np.ndarray]],
    k: int = 5,
) -> list[tuple[float, str, str]]:
    """Closest hold-out/train landmark pairs, for choosing the threshold."""
    sides = {f: s for f, s in split_sides(split, labels, metadata).items() if not is_synthetic(f)}
    pairs: list[tuple[float, str, str]] = []
    for fh in (f for f, s in sides.items() if s == "holdout"):
        for ft in (f for f, s in sides.items() if s == "train"):
            for vh in landmarks.get(fh, []):
                for vt in landmarks.get(ft, []):
                    pairs.append((float(np.mean(np.linalg.norm(vh - vt, axis=1))), fh, ft))
    return sorted(pairs)[:k]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fail when train and hold-out leak.")
    parser.add_argument("--labels", type=Path, default=None)
    parser.add_argument("--split", type=Path, default=None)
    parser.add_argument("--groups", type=Path, default=None)
    parser.add_argument("--raw", type=Path, default=None, help="Image root (default: data/raw)")
    parser.add_argument(
        "--landmarks", type=Path, default=None, help="Batch landmark JSON dir (default: data/processed/landmarks)"
    )
    parser.add_argument("--threshold", type=float, default=DEFAULT_NEAR_DUP, help="Landmark distance")
    parser.add_argument("--hash-bits", type=int, default=DEFAULT_HASH_BITS, help="dHash bits (of 256)")
    args = parser.parse_args(argv)

    root = find_repo_root()
    labels_path = args.labels or root / "data" / "labels.csv"
    split_path = args.split or root / "data" / "eval" / "holdout_split_v2.json"
    for path in (labels_path, split_path):
        if not path.is_file():
            print(f"error: not found: {path}", file=sys.stderr)
            return 2
    labels = load_labels(labels_path)
    split = json.loads(split_path.read_text(encoding="utf-8"))
    metadata = load_group_metadata(labels, args.groups or root / "data" / "eval" / "groups.csv")
    raw = args.raw or root / "data" / "raw"
    lm_dir = args.landmarks or root / "data" / "processed" / "landmarks"
    landmarks = load_landmarks(lm_dir) if lm_dir.is_dir() else {}

    failures = check(
        split,
        labels,
        metadata=metadata,
        raw_dir=raw if raw.is_dir() else None,
        landmarks=landmarks,
        near_dup_threshold=args.threshold,
        hash_bits=args.hash_bits,
    )
    checked = ["synthetic", "group", "path"]
    checked += ["bytes", "image_near_duplicate"] if raw.is_dir() else []
    checked += ["near_duplicate"] if landmarks else []
    print(f"split={split_path.name} checked={','.join(checked)}")
    if landmarks:
        for dist, fh, ft in nearest_cross_pairs(split, labels, metadata, landmarks, k=3):
            print(f"  closest pair {dist:.4f}: {fh} <-> {ft}")
    for failure in failures:
        print("FAIL " + json.dumps(failure))
    print("leakage check " + ("FAILED" if failures else "passed"))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
