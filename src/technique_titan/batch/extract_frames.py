"""Sample labelable frames from a practice clip (trained-scorer spec TS2).

    python -m technique_titan.batch.extract_frames --clip data/clips/c01.mp4 \\
        --clip-id c01 --session-id s01 --pianist-id p01

Adjacent frames are near-copies, so frames are not taken on a fixed timer:

1. a candidate every ``--every-ms`` (default 500 ms);
2. keep candidates where MediaPipe finds a hand (same detector settings as the
   batch CLI; clips are treated as unmirrored camera video);
3. pick frames greedily by *pose diversity* (farthest-point sampling on
   palm-normalized 3D landmarks), at least ``--min-gap-ms`` apart, until
   ``--max-frames`` or until the next best frame is closer than
   ``--min-distance`` to one already picked.

Frames go to ``data/raw/frames/<clip_id>/<frame_ms>.jpg`` so the labeling tool,
batch and eval pick them up unchanged; grouping metadata goes to
``data/eval/groups.csv``. Clips and frames stay gitignored.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np

from ..eval.groups import upsert_group_rows
from ..eval.leakage import normalized_landmarks
from ..eval.paths import find_repo_root

CODE_CHARS = set("abcdefghijklmnopqrstuvwxyz0123456789-_")
NO_SHARED_HAND = 10.0  # distance when two frames share no detected hand side


@dataclass
class Candidate:
    ms: int
    sharpness: float
    hands: dict[str, np.ndarray] = field(default_factory=dict)  # side -> normalized landmarks


def pose_distance(a: Candidate, b: Candidate) -> float:
    shared = set(a.hands) & set(b.hands)
    if not shared:
        return NO_SHARED_HAND
    return float(
        np.mean([np.mean(np.linalg.norm(a.hands[s] - b.hands[s], axis=1)) for s in shared])
    )


def select_frames(
    candidates: list[Candidate],
    *,
    max_frames: int,
    min_gap_ms: int,
    min_distance: float,
) -> list[Candidate]:
    """Farthest-point sampling over detected candidates; deterministic."""
    pool = [c for c in candidates if c.hands]
    if not pool or max_frames <= 0:
        return []
    first = max(pool, key=lambda c: (c.sharpness, -c.ms))
    chosen = [first]
    while len(chosen) < max_frames:
        best, best_d = None, -1.0
        for c in pool:
            if any(abs(c.ms - s.ms) < min_gap_ms for s in chosen):
                continue
            d = min(pose_distance(c, s) for s in chosen)
            if d > best_d or (d == best_d and best is not None and c.ms < best.ms):
                best, best_d = c, d
        if best is None or best_d < min_distance:
            break
        chosen.append(best)
    return sorted(chosen, key=lambda c: c.ms)


def _check_code(value: str, name: str) -> str:
    value = value.strip().lower()
    if not value or not set(value) <= CODE_CHARS or len(value) > 32:
        raise ValueError(f"{name} must be an opaque code of letters, digits, '-' or '_'")
    return value


Detector = Callable[[np.ndarray], list[tuple[str, np.ndarray]]]


def mediapipe_detector() -> tuple[Detector, Callable[[], None]]:
    from ..analysis import resolve_labels
    from ..detection import HandDetector

    det = HandDetector(static_image_mode=True)

    def detect(frame: np.ndarray) -> list[tuple[str, np.ndarray]]:
        found = det.detect(frame)
        if not found.found:
            return []
        out = []
        for hand, label in zip(found.hands, resolve_labels(found.hands)):
            pts = hand.world_landmarks if hand.world_landmarks is not None else hand.landmarks
            out.append((label.lower(), pts))
        return out

    return detect, det.close


def _frames(clip: Path, every_ms: int, wanted: set[int] | None = None):
    """Yield ``(ms, frame)`` for one frame per ``every_ms`` (or only ``wanted`` ms)."""
    import cv2

    cap = cv2.VideoCapture(str(clip))
    if not cap.isOpened():
        raise ValueError(f"cannot open clip: {clip}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    index, next_ms = 0, 0
    try:
        while True:
            if not cap.grab():
                break
            ms = int(round(index * 1000.0 / fps))
            index += 1
            if ms < next_ms:
                continue
            next_ms = ms + every_ms
            if wanted is not None and ms not in wanted:
                continue
            ok, frame = cap.retrieve()
            if ok:
                yield ms, frame
    finally:
        cap.release()


def scan_clip(clip: Path, detect: Detector, every_ms: int) -> list[Candidate]:
    """Analyse one frame per ``every_ms``; keeps landmarks only, not pixels."""
    import cv2

    candidates: list[Candidate] = []
    for ms, frame in _frames(clip, every_ms):
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        cand = Candidate(ms=ms, sharpness=float(cv2.Laplacian(gray, cv2.CV_64F).var()))
        for side, pts in detect(frame):
            vec = normalized_landmarks(pts, side)
            if vec is not None and side not in cand.hands:
                cand.hands[side] = vec
        candidates.append(cand)
    return candidates


def main(argv: list[str] | None = None, detector: tuple[Detector, Callable[[], None]] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extract diverse labelable frames from a clip.")
    parser.add_argument("--clip", type=Path, required=True)
    parser.add_argument("--clip-id", required=True, help="Opaque clip code, e.g. c01")
    parser.add_argument("--session-id", required=True, help="Opaque session code, e.g. s01")
    parser.add_argument("--pianist-id", default="", help="Opaque pianist code, e.g. p01")
    parser.add_argument("--raw-root", type=Path, default=None, help="default: data/raw")
    parser.add_argument("--groups", type=Path, default=None, help="default: data/eval/groups.csv")
    parser.add_argument("--every-ms", type=int, default=500)
    parser.add_argument("--max-frames", type=int, default=15)
    parser.add_argument("--min-gap-ms", type=int, default=3000)
    parser.add_argument("--min-distance", type=float, default=0.15)
    args = parser.parse_args(argv)

    try:
        clip_id = _check_code(args.clip_id, "clip-id")
        session_id = _check_code(args.session_id, "session-id")
        pianist_id = _check_code(args.pianist_id, "pianist-id") if args.pianist_id else ""
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if not args.clip.is_file():
        print(f"error: clip not found: {args.clip}", file=sys.stderr)
        return 1

    import cv2

    root = find_repo_root()
    raw_root = args.raw_root or root / "data" / "raw"
    groups = args.groups or root / "data" / "eval" / "groups.csv"
    out_dir = raw_root / "frames" / clip_id
    if out_dir.exists() and any(out_dir.iterdir()):
        print(f"error: {out_dir} already has frames; use a new clip id", file=sys.stderr)
        return 1

    detect, close = detector or mediapipe_detector()
    try:
        candidates = scan_clip(args.clip, detect, args.every_ms)
    finally:
        close()
    chosen = select_frames(
        candidates,
        max_frames=args.max_frames,
        min_gap_ms=args.min_gap_ms,
        min_distance=args.min_distance,
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    pixels = dict(_frames(args.clip, args.every_ms, {c.ms for c in chosen}))
    rows = []
    for c in chosen:
        name = f"{c.ms:07d}.jpg"
        cv2.imwrite(str(out_dir / name), pixels[c.ms], [cv2.IMWRITE_JPEG_QUALITY, 95])
        rows.append(
            {
                "filename": f"frames/{clip_id}/{name}",
                "pianist_id": pianist_id,
                "session_id": session_id,
                "clip_id": clip_id,
                "frame_ms": str(c.ms),
                "source_kind": "clip_frame",
            }
        )
    if rows:
        upsert_group_rows(groups, rows)
    detected = sum(1 for c in candidates if c.hands)
    print(
        f"{args.clip.name}: {len(candidates)} candidate(s), {detected} with a hand, "
        f"{len(chosen)} frame(s) -> {out_dir}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
