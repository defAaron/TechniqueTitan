"""Grouping metadata for leakage-safe splits (trained-scorer spec TS1).

A *group* is the unit that must never straddle train and hold-out: every
photo from one session, every frame from one clip. Metadata columns can live on
the label rows themselves or in a separate CSV keyed by ``filename``; a
non-empty value in the metadata CSV wins.

Unknown grouping is treated as its own group per file, as the spec asks. That
assumes such files are independent, so backfill ``session_id`` wherever photos
share a shoot.
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

from .labels import load_csv_rows

GROUP_COLUMNS = (
    "pianist_id",
    "session_id",
    "clip_id",
    "frame_ms",
    "view",
    "lighting",
    "mirrored",
    "source_kind",
)
GROUP_KEYS = ("session_id", "pianist_id")

# Kept in sync with ``technique_titan.ml.synthetic.SYNTHETIC_FOLDERS`` (tested);
# duplicated here so eval does not import ml.
SYNTHETIC_FOLDERS = ("fexcellent", "fgood", "fwarning", "fcritical")
SYNTHETIC_GROUP = "synthetic"


def norm_path(name: str) -> str:
    """Path key used for duplicate checks: forward slashes, no ``./``, lowercase."""
    text = str(name or "").strip().replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    return text.lower()


def is_synthetic(filename: str) -> bool:
    parts = Path(str(filename).replace("\\", "/")).parts
    return bool(parts) and parts[0] in SYNTHETIC_FOLDERS


def load_group_metadata(
    labels: Iterable[dict],
    metadata_path: Path | None = None,
) -> dict[str, dict[str, str]]:
    """``filename -> {column: value}`` for :data:`GROUP_COLUMNS`."""
    meta: dict[str, dict[str, str]] = {}
    for row in labels:
        name = str(row.get("filename") or "").strip()
        if not name:
            continue
        entry = meta.setdefault(name, {})
        for col in GROUP_COLUMNS:
            value = str(row.get(col) or "").strip()
            if value and not entry.get(col):
                entry[col] = value
    if metadata_path is not None and Path(metadata_path).is_file():
        for row in load_csv_rows(Path(metadata_path)):
            name = str(row.get("filename") or "").strip().replace("\\", "/")
            if not name:
                continue
            entry = meta.setdefault(name, {})
            for col in GROUP_COLUMNS:
                value = str(row.get(col) or "").strip()
                if value:
                    entry[col] = value
    return meta


def group_of(
    filename: str,
    metadata: dict[str, dict[str, str]],
    group_key: str = "session_id",
) -> str:
    """Stable group id. Synthetic rows share one train-only group."""
    if group_key not in GROUP_KEYS:
        raise ValueError(f"group_key must be one of {GROUP_KEYS}")
    if is_synthetic(filename):
        return SYNTHETIC_GROUP
    value = (metadata.get(filename) or {}).get(group_key, "").strip()
    if value:
        return f"{group_key}:{value}"
    return f"file:{filename}"


def upsert_group_rows(path: Path, rows: Iterable[dict]) -> int:
    """Insert or replace rows (by ``filename``) in a grouping metadata CSV.

    Keeps other rows, writes ``filename`` + :data:`GROUP_COLUMNS` sorted by
    filename. Returns the number of rows written.
    """
    import csv

    path = Path(path)
    existing: dict[str, dict] = {}
    if path.is_file():
        for row in load_csv_rows(path):
            name = str(row.get("filename") or "").strip()
            if name:
                existing[name] = {c: str(row.get(c) or "").strip() for c in GROUP_COLUMNS}
    for row in rows:
        name = str(row.get("filename") or "").strip().replace("\\", "/")
        if not name:
            raise ValueError("group rows need a filename")
        existing[name] = {c: str(row.get(c) or "").strip() for c in GROUP_COLUMNS}
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["filename", *GROUP_COLUMNS])
        for name in sorted(existing):
            writer.writerow([name, *(existing[name][c] for c in GROUP_COLUMNS)])
    return len(existing)
