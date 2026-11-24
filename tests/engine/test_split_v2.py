"""Split v2, grouping metadata and leakage checker (trained-scorer spec TS1)."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
import pytest

from technique_titan.eval import CRITERIA, evaluate
from technique_titan.eval import leakage
from technique_titan.eval.groups import group_of, is_synthetic, load_group_metadata, norm_path
from technique_titan.eval.labels import load_labels
from technique_titan.eval.split import (
    create_grouped_split,
    load_or_create_split,
    load_split_v2,
    resolve_sides,
)

COLS = ["filename", "hand", *CRITERIA, "notes"]


def _write_labels(path: Path, rows: list[tuple[str, str, str]]) -> Path:
    """rows: (filename, hand, severity applied to every criterion)."""
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(COLS)
        for name, hand, sev in rows:
            writer.writerow([name, hand, *([sev] * len(CRITERIA)), ""])
    return path


def _write_groups(path: Path, mapping: dict[str, str]) -> Path:
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["filename", "session_id"])
        for name, session in mapping.items():
            writer.writerow([name, session])
    return path


@pytest.fixture()
def dataset(tmp_path):
    rows = [
        ("good/1.png", "right", "good"),
        ("good/2.png", "right", "good"),
        ("warning/1.png", "left", "warning"),
        ("critical/1.png", "right", "critical"),
        ("s1/1.png", "right", "good"),
        ("s1/2.png", "right", "critical"),
        ("s2/1.png", "left", "warning"),
        ("s2/2.png", "left", "warning"),
        ("s3/1.png", "right", "critical"),
        ("fgood/1.png", "right", "good"),
    ]
    labels = _write_labels(tmp_path / "labels.csv", rows)
    v1 = tmp_path / "v1.json"
    v1.write_text(
        json.dumps({"seed": 42, "train": ["good/2.png", "critical/1.png", "fgood/1.png"], "holdout": ["good/1.png", "s1/1.png"]}),
        encoding="utf-8",
    )
    groups = _write_groups(
        tmp_path / "groups.csv",
        {"s1/1.png": "s1", "s1/2.png": "s1", "s2/1.png": "s2", "s2/2.png": "s2", "s3/1.png": "s3"},
    )
    return labels, v1, groups


def _create(dataset, **kw):
    labels, v1, groups = dataset
    return create_grouped_split(labels, v1, metadata_path=groups, created_at="fixed", **kw)


# -- groups --------------------------------------------------------------------


def test_group_of_and_metadata_precedence(tmp_path):
    labels = [{"filename": "a/1.png", "session_id": "from-label"}, {"filename": "b/1.png"}]
    meta_csv = _write_groups(tmp_path / "g.csv", {"a/1.png": "from-csv"})
    meta = load_group_metadata(labels, meta_csv)
    assert group_of("a/1.png", meta) == "session_id:from-csv"
    assert group_of("b/1.png", meta) == "file:b/1.png"
    assert group_of("fwarning/3.png", meta) == "synthetic"
    assert load_group_metadata(labels)["a/1.png"]["session_id"] == "from-label"
    with pytest.raises(ValueError):
        group_of("a/1.png", meta, "clip_id")


def test_synthetic_folders_match_ml():
    from technique_titan.eval.groups import SYNTHETIC_FOLDERS
    from technique_titan.ml.synthetic import SYNTHETIC_FOLDERS as ML_FOLDERS

    assert tuple(SYNTHETIC_FOLDERS) == tuple(ML_FOLDERS)
    assert is_synthetic("fcritical/2.png") and not is_synthetic("critical/2.png")


def test_norm_path():
    assert norm_path(".\\Good\\1.PNG") == "good/1.png"


# -- split v2 --------------------------------------------------------------------


def test_v2_keeps_v1_holdout_and_whole_groups(dataset):
    split = _create(dataset)
    assert {"good/1.png", "s1/1.png"} <= set(split["holdout"])
    assert "s1/2.png" in split["holdout"]  # same session as a v1 hold-out file
    assert not any(is_synthetic(f) for f in split["holdout"])
    assert "fgood/1.png" in split["train"]
    assert set(split["holdout"]).isdisjoint(split["train"])
    for key in ("version", "group_key", "seed", "created_at", "labels_sha256", "counts", "holdout_groups"):
        assert key in split
    assert split["version"] == "v2" and split["group_key"] == "session_id"


def test_v2_is_deterministic(dataset):
    assert _create(dataset) == _create(dataset)
    a = _create(dataset, holdout_fraction=0.5, seed=1)
    b = _create(dataset, holdout_fraction=0.5, seed=1)
    assert a == b


def test_v2_greedy_prefers_missing_classes(dataset):
    # Forced: good/1 (good) + s1 (good, critical). Missing class: warning, which
    # only warning/1 (1 row) and s2 (2 rows) provide; s2 reduces the deficit most.
    split = _create(dataset, holdout_fraction=0.5, min_per_class=2, train_floor=0)
    assert "session_id:s2" in split["holdout_groups"]


def test_v2_counts_match_labels(dataset):
    split = _create(dataset)
    labels = {r["filename"]: r for r in load_labels(dataset[0])}
    for c in CRITERIA:
        expected = {"good": 0, "warning": 0, "critical": 0}
        for f in split["holdout"]:
            expected[labels[f][c]] += 1
        assert split["counts"]["holdout"][c] == expected


def test_resolve_sides_v2_adds_new_files_to_train_but_not_into_holdout_groups(dataset, tmp_path):
    split = _create(dataset)
    meta = {"new/1.png": {"session_id": "s1"}, "new/2.png": {"session_id": "fresh"}}
    sides = resolve_sides(split, ["new/1.png", "new/2.png", "good/1.png"], metadata=meta)
    assert sides == {"new/1.png": None, "new/2.png": "train", "good/1.png": "holdout"}


def test_resolve_sides_v1_unchanged():
    split = {"train": ["a.png"], "holdout": ["b.png"]}
    assert resolve_sides(split, ["a.png", "b.png", "c.png"]) == {
        "a.png": "train",
        "b.png": "holdout",
        "c.png": None,
    }


def test_load_split_v2_never_creates(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_split_v2(tmp_path / "missing.json")
    (tmp_path / "v1.json").write_text(json.dumps({"train": [], "holdout": []}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_split_v2(tmp_path / "v1.json")


def test_split_v2_cli_refuses_to_overwrite(dataset, tmp_path):
    from technique_titan.eval import split_v2

    labels, v1, groups = dataset
    out = tmp_path / "v2.json"
    args = ["--labels", str(labels), "--v1-split", str(v1), "--groups", str(groups), "--output", str(out),
            "--label-rows"]
    assert split_v2.main(args) == 0 and not out.exists()  # preview writes nothing
    assert split_v2.main([*args, "--create"]) == 0 and out.exists()
    frozen = out.read_text(encoding="utf-8")
    assert split_v2.main([*args, "--create"]) == 1
    assert out.read_text(encoding="utf-8") == frozen


def test_v1_loader_untouched_by_v2(dataset):
    labels, v1, _ = dataset
    before = v1.read_text(encoding="utf-8")
    assert load_or_create_split(labels, v1)["holdout"] == ["good/1.png", "s1/1.png"]
    assert v1.read_text(encoding="utf-8") == before


# -- eval / train integration -----------------------------------------------------


def _summary(path: Path, rows: list[tuple[str, str]]) -> Path:
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["source", "hand", *[f"severity_{c}" for c in CRITERIA]])
        for source, hand in rows:
            writer.writerow([source, hand, *(["good"] * len(CRITERIA))])
    return path


def test_evaluate_v2_uses_every_non_holdout_labeled_file_as_train(dataset, tmp_path):
    labels, v1, groups = dataset
    split_path = tmp_path / "v2.json"
    split_path.write_text(json.dumps(_create(dataset)), encoding="utf-8")
    summary = _summary(
        tmp_path / "summary.csv",
        [("good/1.png", "right"), ("warning/1.png", "left"), ("s2/1.png", "left"), ("s1/2.png", "right")],
    )
    report = evaluate(summary, labels, split_path, None, split_version="v2", metadata_path=groups)
    split = json.loads(split_path.read_text(encoding="utf-8"))
    n_train = sum(1 for f in ("warning/1.png", "s2/1.png") if f not in split["holdout"])
    assert report["criteria"]["wrist_height"]["train"]["n"] == n_train
    assert report["criteria"]["wrist_height"]["holdout"]["n"] == 4 - n_train
    assert report["split"]["version"] == "v2"

    v1_report = evaluate(summary, labels, v1, None)
    assert "version" not in v1_report["split"]  # v1 report shape unchanged
    assert v1_report["criteria"]["wrist_height"]["train"]["n"] == 0


def test_train_cli_v2_requires_frozen_split(dataset, tmp_path):
    pytest.importorskip("sklearn")
    from technique_titan.ml import train

    labels, _, groups = dataset
    code = train.main(
        [
            "--labels", str(labels),
            "--summary", str(_summary(tmp_path / "s.csv", [("good/2.png", "right")])),
            "--synthetic", str(tmp_path / "none.csv"),
            "--split", str(tmp_path / "missing_v2.json"),
            "--groups", str(groups),
            "--output", str(tmp_path / "models"),
            "--split-version", "v2",
        ]
    )
    assert code == 1


# -- leakage -----------------------------------------------------------------------


def _check(split, labels_path, groups, **kw):
    labels = load_labels(labels_path)
    return leakage.check(split, labels, metadata=load_group_metadata(labels, groups), **kw)


def test_leakage_passes_on_clean_v2(dataset):
    split = _create(dataset)
    assert _check(split, dataset[0], dataset[2]) == []


def test_leakage_rule_group(dataset):
    split = _create(dataset)
    split = {**split, "version": None, "train": split["train"] + ["s1/2.png"],
             "holdout": [f for f in split["holdout"] if f != "s1/2.png"]}
    rules = {f["rule"] for f in _check(split, dataset[0], dataset[2])}
    assert "group" in rules


def test_leakage_rule_synthetic(dataset):
    split = {"train": ["good/2.png"], "holdout": ["fgood/1.png"]}
    assert {f["rule"] for f in _check(split, dataset[0], dataset[2])} == {"synthetic"}


def test_leakage_rule_path(dataset):
    split = {"train": ["good/2.png"], "holdout": ["./GOOD/2.png"]}
    assert "path" in {f["rule"] for f in _check(split, dataset[0], None)}


def test_leakage_rule_bytes_and_image_hash(dataset, tmp_path):
    cv2 = pytest.importorskip("cv2")
    raw = tmp_path / "raw"
    rng = np.random.default_rng(0)
    img = (rng.random((64, 64, 3)) * 255).astype("uint8")
    other = (rng.random((64, 64, 3)) * 255).astype("uint8")
    for name, data in {"good/1.png": img, "good/2.png": img, "warning/1.png": other}.items():
        (raw / name).parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(raw / name), data)
    resaved = cv2.resize(img, (48, 48))
    (raw / "critical").mkdir(exist_ok=True)
    cv2.imwrite(str(raw / "critical/1.png"), resaved)

    split = {"train": ["good/2.png", "warning/1.png"], "holdout": ["good/1.png"]}
    rules = [f["rule"] for f in _check(split, dataset[0], None, raw_dir=raw)]
    assert "bytes" in rules and "image_near_duplicate" in rules

    split = {"train": ["critical/1.png", "warning/1.png"], "holdout": ["good/1.png"]}
    failures = _check(split, dataset[0], None, raw_dir=raw)
    assert [f["rule"] for f in failures] == ["image_near_duplicate"]
    assert failures[0]["train"] == "critical/1.png"


def _hand(seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    pts = rng.normal(size=(21, 3))
    pts[0] = 0
    return pts


def test_leakage_rule_near_duplicate_landmarks(dataset):
    base = _hand(1)
    lm = {
        "good/1.png": [leakage.normalized_landmarks(base, "right")],
        "good/2.png": [leakage.normalized_landmarks(base + 1e-4, "right")],
        "warning/1.png": [leakage.normalized_landmarks(_hand(2), "left")],
    }
    split = {"train": ["good/2.png", "warning/1.png"], "holdout": ["good/1.png"]}
    failures = _check(split, dataset[0], None, landmarks=lm)
    assert [(f["rule"], f["train"]) for f in failures] == [("near_duplicate", "good/2.png")]


def test_normalized_landmarks_mirror_and_scale():
    pts = _hand(3)
    right = leakage.normalized_landmarks(pts, "right")
    left = leakage.normalized_landmarks(pts * [-1, 1, 1] * 5.0, "left")
    assert np.allclose(right, left)
    assert np.isclose(np.linalg.norm(right[5] - right[17]), 1.0)
    assert leakage.normalized_landmarks(np.zeros((21, 3)), "right") is None
    assert leakage.normalized_landmarks(np.zeros((5, 3)), "right") is None


def test_leakage_cli_exit_codes(dataset, tmp_path):
    labels, _, groups = dataset
    clean = tmp_path / "clean.json"
    clean.write_text(json.dumps(_create(dataset)), encoding="utf-8")
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"train": ["good/2.png"], "holdout": ["fgood/1.png"]}), encoding="utf-8")
    common = ["--labels", str(labels), "--groups", str(groups),
              "--raw", str(tmp_path / "none"), "--landmarks", str(tmp_path / "none")]
    assert leakage.main([*common, "--split", str(clean)]) == 0
    assert leakage.main([*common, "--split", str(bad)]) == 1


def test_v2_detected_count_basis(dataset, tmp_path):
    summary = _summary(tmp_path / "summary.csv", [("s2/1.png", "left"), ("good/1.png", "right")])
    split = _create(dataset, summary_path=summary)
    assert split["count_basis"] == "detected_rows"
    # Only detected rows count: s2/2.png has no detection.
    assert split["n_count_rows"]["holdout"] + split["n_count_rows"]["train_real"] == 2
    assert _create(dataset)["count_basis"] == "label_rows"


def test_upsert_group_rows(tmp_path):
    from technique_titan.eval.groups import GROUP_COLUMNS, upsert_group_rows

    path = tmp_path / "groups.csv"
    upsert_group_rows(path, [{"filename": "b.png", "session_id": "s1"}, {"filename": "a.png", "session_id": "s2"}])
    upsert_group_rows(path, [{"filename": "b.png", "session_id": "s3", "clip_id": "c1"}])
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    assert [r["filename"] for r in rows] == ["a.png", "b.png"]
    assert rows[1]["session_id"] == "s3" and rows[1]["clip_id"] == "c1"
    assert list(rows[0]) == ["filename", *GROUP_COLUMNS]
    with pytest.raises(ValueError):
        upsert_group_rows(path, [{"session_id": "x"}])


def test_v2_train_floor_keeps_scarce_classes_in_train(dataset):
    # Only s3 and critical/1 hold "critical" outside the forced s1 group; with a
    # floor of 2 neither may leave train, so the extra hold-out group is s2/other.
    split = _create(dataset, holdout_fraction=0.6, min_per_class=2, train_floor=2)
    assert "session_id:s3" not in split["holdout_groups"]
    assert "file:critical/1.png" not in split["holdout_groups"]
    assert split["counts"]["train_real"]["wrist_height"]["critical"] == 2
    assert "session_id:s3" in split["groups_skipped_for_train_floor"]
    # Floor 0 restores the pure coverage-greedy behaviour.
    loose = _create(dataset, holdout_fraction=0.6, min_per_class=2, train_floor=0)
    assert loose["groups_skipped_for_train_floor"] == []
