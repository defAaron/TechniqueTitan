"""Frame extraction from practice clips (trained-scorer spec TS2)."""

from __future__ import annotations

import csv

import numpy as np
import pytest

from technique_titan.batch import extract_frames as ef


def _cand(ms: int, sharp: float = 1.0, pose: float | None = 0.0) -> ef.Candidate:
    c = ef.Candidate(ms=ms, sharpness=sharp)
    if pose is not None:
        pts = np.zeros((21, 3))
        pts[:, 0] = np.linspace(0, 1, 21) * (1 + pose)
        pts[17] = [0, 1, 0]
        pts[5] = [0, 0, 0.0]
        pts[5, 2] = 1.0
        c.hands["right"] = pts
    return c


def test_select_frames_prefers_diverse_poses_and_stops_when_similar():
    cands = [_cand(0, 5.0, 0.0), _cand(5000, 1.0, 0.0), _cand(10000, 1.0, 3.0), _cand(15000, 1.0, None)]
    chosen = ef.select_frames(cands, max_frames=10, min_gap_ms=1000, min_distance=0.5)
    assert [c.ms for c in chosen] == [0, 10000]  # 5000 duplicates 0; 15000 has no hand


def test_select_frames_respects_gap_and_cap():
    cands = [_cand(ms, 1.0, ms / 1000.0) for ms in range(0, 10000, 500)]
    chosen = ef.select_frames(cands, max_frames=3, min_gap_ms=2000, min_distance=0.0)
    assert len(chosen) == 3
    gaps = np.diff([c.ms for c in chosen])
    assert (gaps >= 2000).all()
    assert ef.select_frames([], max_frames=3, min_gap_ms=0, min_distance=0) == []
    assert ef.select_frames(cands, max_frames=3, min_gap_ms=0, min_distance=0) == ef.select_frames(
        cands, max_frames=3, min_gap_ms=0, min_distance=0
    )


def test_pose_distance_without_shared_hand():
    a, b = _cand(0), _cand(1)
    b.hands = {"left": b.hands["right"]}
    assert ef.pose_distance(a, b) == ef.NO_SHARED_HAND


def test_main_writes_frames_and_group_rows(tmp_path):
    cv2 = pytest.importorskip("cv2")
    clip = tmp_path / "clip.avi"
    writer = cv2.VideoWriter(str(clip), cv2.VideoWriter_fourcc(*"MJPG"), 10, (64, 48))
    for i in range(60):  # 6 s at 10 fps; brightness encodes time
        writer.write(np.full((48, 64, 3), i * 4, dtype=np.uint8))
    writer.release()

    def fake_detect(frame):
        level = float(frame.mean())
        pts = np.zeros((21, 3))
        pts[:, 0] = np.linspace(0, 1, 21) * (1 + level / 10.0)
        pts[5] = [0, 0, 1.0]
        pts[17] = [0, 1, 0]
        return [("right", pts)]

    raw, groups = tmp_path / "raw", tmp_path / "groups.csv"
    args = ["--clip", str(clip), "--clip-id", "c09", "--session-id", "s09", "--pianist-id", "p01",
            "--raw-root", str(raw), "--groups", str(groups), "--every-ms", "500",
            "--max-frames", "4", "--min-gap-ms", "1000", "--min-distance", "0.0"]
    assert ef.main(args, detector=(fake_detect, lambda: None)) == 0
    frames = sorted((raw / "frames" / "c09").glob("*.jpg"))
    assert len(frames) == 4
    rows = list(csv.DictReader(open(groups, encoding="utf-8")))
    assert {r["filename"] for r in rows} == {f"frames/c09/{f.name}" for f in frames}
    assert {(r["session_id"], r["clip_id"], r["source_kind"], r["pianist_id"]) for r in rows} == {
        ("s09", "c09", "clip_frame", "p01")
    }
    assert all(r["frame_ms"] == str(int(r["filename"].split("/")[-1][:-4])) for r in rows)

    # Same clip id again is refused rather than mixing two extractions.
    assert ef.main(args, detector=(fake_detect, lambda: None)) == 1


@pytest.mark.parametrize("bad", ["Aaron Dutta", "c/../x", ""])
def test_main_rejects_non_opaque_codes(tmp_path, bad):
    args = ["--clip", str(tmp_path / "x.mp4"), "--clip-id", bad, "--session-id", "s1"]
    assert ef.main(args, detector=(lambda f: [], lambda: None)) == 1
