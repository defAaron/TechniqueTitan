from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from technique_titan.eval import CRITERIA, load_labels, merge_predictions_and_labels
from technique_titan.labeling.server import LabelingApp, default_session, make_server
from technique_titan.labeling.store import (
    BASE_COLUMNS,
    STAGING_COLUMNS,
    LabelError,
    LabelStore,
    validate_row,
)

GOOD = {c: "good" for c in CRITERIA}


def _row(filename: str, hand: str, **over) -> dict:
    return {"filename": filename, "hand": hand, **GOOD, **over}


# -- store -------------------------------------------------------------------


def test_validate_row_normalizes_and_rejects_bad_values():
    row = validate_row(_row("a/1.png", "LEFT", notes="  wrist\n high  ", session_id="Mosaic-A"))
    assert row["hand"] == "left"
    assert row["notes"] == "wrist high"
    assert row["session_id"] == "mosaic-a"
    assert row["source_kind"] == "photo"
    assert row["yaml_seen"] == "no"

    with pytest.raises(LabelError):
        validate_row(_row("a/1.png", "left", wrist_height="excellent"))
    with pytest.raises(LabelError):
        validate_row({k: v for k, v in _row("a/1.png", "left").items() if k != "hand_arch"})
    with pytest.raises(LabelError):
        validate_row(_row("a/1.png", "middle"))
    with pytest.raises(LabelError):
        validate_row(_row("a/1.png", "left", session_id="Aaron Dutta"))
    with pytest.raises(LabelError):
        validate_row(_row("a/1.png", "left", view="sideways"))


def test_staging_columns_start_with_labels_template_order():
    template = Path(__file__).resolve().parents[2] / "data" / "labels_template.csv"
    header = template.read_text(encoding="utf-8").splitlines()[0].split(",")
    assert list(BASE_COLUMNS) == header
    assert list(STAGING_COLUMNS[: len(header)]) == header


def test_upsert_hand_semantics(tmp_path):
    store = LabelStore(tmp_path / "staging.csv")
    store.upsert(_row("a/1.png", "left"))
    store.upsert(_row("a/1.png", "right", wrist_height="warning"))
    assert {r["hand"] for r in store.rows()} == {"left", "right"}

    # Re-labeling a hand replaces it rather than duplicating it.
    store.upsert(_row("a/1.png", "right", wrist_height="critical"))
    rights = [r for r in store.rows() if r["hand"] == "right"]
    assert len(rights) == 1 and rights[0]["wrist_height"] == "critical"

    # "both" replaces per-hand rows, and a per-hand row replaces "both".
    store.upsert(_row("a/1.png", "both"))
    assert [(r["filename"], r["hand"]) for r in store.rows()] == [("a/1.png", "both")]
    store.upsert(_row("a/1.png", "left"))
    assert [(r["filename"], r["hand"]) for r in store.rows()] == [("a/1.png", "left")]


def test_skip_removes_staged_rows_and_label_unskips(tmp_path):
    store = LabelStore(tmp_path / "staging.csv")
    store.upsert(_row("a/1.png", "left"))
    store.set_skipped("a/1.png", True)
    assert store.rows() == [] and store.skipped() == {"a/1.png"}
    store.upsert(_row("a/1.png", "both"))
    assert store.skipped() == set()
    assert store.delete("a/1.png") == 1


def test_staged_csv_joins_like_labels_csv(tmp_path):
    """Staged rows feed the existing eval join unchanged (extra columns are kept)."""
    store = LabelStore(tmp_path / "staging.csv")
    store.upsert(_row("m/1.png", "left", hand_arch="critical", session_id="m"))
    store.upsert(_row("m/2.png", "both"))
    labels = load_labels(store.staging_path)
    summary = [
        {"source": "m/1.png", "hand": "left", **{f"severity_{c}": "good" for c in CRITERIA}},
        {"source": "m/1.png", "hand": "right", **{f"severity_{c}": "good" for c in CRITERIA}},
        {"source": "m/2.png", "hand": "right", **{f"severity_{c}": "good" for c in CRITERIA}},
    ]
    matched = merge_predictions_and_labels(summary, labels, match_hand=True)
    assert [(r["filename"], r.get("hand")) for r in matched] == [
        ("m/1.png", "left"),
        ("m/2.png", "right"),
    ]
    assert matched[0]["true_hand_arch"] == "critical"
    assert labels[0]["session_id"] == "m"


def test_default_session_groups_by_source_folder():
    assert default_session("mosaic-piano-hands/3.png") == "mosaic-piano-hands"
    assert default_session("excellent/3.png") == ""
    assert default_session("loose.png") == ""


# -- server ------------------------------------------------------------------


def _fake_analyzer(path: Path) -> list:
    if path.name == "none.png":
        return []
    return [
        {
            "side": "left",
            "confidence": 0.9,
            "landmarks": [[0.1, 0.2]] * 21,
            "metrics": {"hand_arch_ratio": 0.5},
            "scores": {"hand_arch": 77.0},
            "severities": {"hand_arch": "warning"},
            "metric_by_criterion": {"hand_arch": 0.5},
        }
    ]


@pytest.fixture()
def server(tmp_path):
    root = tmp_path / "raw"
    for rel in ("mosaic/1.png", "mosaic/2.png", "mosaic/none.png", "excellent/1.png", "smoke_test/x.png"):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(b"\x89PNG fake")
    (tmp_path / "secret.png").write_bytes(b"secret")
    labels = tmp_path / "labels.csv"
    labels.write_text(
        "filename,hand,wrist_height,finger_curvature,thumb_position,wrist_lateral,hand_arch,notes\n"
        "excellent/1.png,both,good,good,good,good,good,\n",
        encoding="utf-8",
    )
    app = LabelingApp(
        root=root,
        store=LabelStore(tmp_path / "staging.csv"),
        analyzer=_fake_analyzer,
        labels_path=labels,
    )
    srv = make_server(app, port=0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    yield base, app
    srv.shutdown()
    srv.server_close()


def _get(url: str) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(url) as res:
            return res.status, res.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def _post(url: str, body: object, content_type: str = "application/json") -> tuple[int, dict]:
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(), headers={"Content-Type": content_type}, method="POST"
    )
    try:
        with urllib.request.urlopen(req) as res:
            return res.status, json.loads(res.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def test_items_skip_already_labeled_and_excluded_folders(server):
    base, _ = server
    status, body = _get(base + "/api/items")
    names = [i["filename"] for i in json.loads(body)["items"]]
    assert status == 200
    assert names == ["mosaic/1.png", "mosaic/2.png", "mosaic/none.png"]


def test_item_is_blind_unless_revealed(server):
    base, _ = server
    _, body = _get(base + "/api/item?f=mosaic/1.png")
    hand = json.loads(body)["hands"][0]
    assert set(hand) == {"side", "confidence", "landmarks"}
    _, body = _get(base + "/api/item?f=mosaic/1.png&reveal=1")
    assert json.loads(body)["hands"][0]["severities"] == {"hand_arch": "warning"}
    _, body = _get(base + "/api/item?f=mosaic/none.png")
    assert json.loads(body)["hands"] == []


@pytest.mark.parametrize("name", ["../secret.png", "/etc/passwd", "excellent/1.png", "smoke_test/x.png"])
def test_unknown_or_outside_files_are_refused(server, name):
    base, _ = server
    assert _get(base + "/api/image?f=" + name)[0] == 404
    assert _post(base + "/api/label", _row(name, "both"))[0] == 404


def test_label_round_trip_and_json_only(server):
    base, app = server
    status, body = _post(base + "/api/label", _row("mosaic/1.png", "left", wrist_lateral="critical"))
    assert status == 200 and body["row"]["wrist_lateral"] == "critical"
    assert _post(base + "/api/label", _row("mosaic/1.png", "left"), "text/plain")[0] == 400
    assert _post(base + "/api/label", _row("mosaic/1.png", "left", hand_arch="bad"))[0] == 400

    _, body = _get(base + "/api/items")
    statuses = {i["filename"]: i["status"] for i in json.loads(body)["items"]}
    assert statuses["mosaic/1.png"] == "labeled"
    assert _post(base + "/api/skip", {"filename": "mosaic/2.png"})[0] == 200
    _, body = _get(base + "/api/items")
    statuses = {i["filename"]: i["status"] for i in json.loads(body)["items"]}
    assert statuses["mosaic/2.png"] == "skipped"
    assert app.store.staging_path.is_file()


def test_index_page_is_served(server):
    base, _ = server
    status, body = _get(base + "/")
    assert status == 200 and b"Posture Labeler" in body


def test_default_session_prefers_groups_metadata():
    meta = {"frames/c01/0001000.jpg": {"session_id": "s01"}}
    assert default_session("frames/c01/0001000.jpg", meta) == "s01"
    assert default_session("frames/c02/0001000.jpg", meta) == "frames"
