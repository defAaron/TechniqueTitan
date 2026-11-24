"""Staging label store for the local labeling tool.

Rows land in ``data/labels_staging.csv`` in ``data/labels_template.csv`` column
order, followed by the trained-scorer grouping columns (spec TS1). The file is
gitignored; staged rows are synced to the Notion table and exported to
``data/labels.csv`` as usual.

Hand semantics match :func:`technique_titan.eval.labels.merge_predictions_and_labels`:
a ``both`` row applies to every detected hand of that image, so it replaces any
``left``/``right`` rows for the same file, and vice versa.
"""

from __future__ import annotations

import csv
import io
import json
import os
import tempfile
import threading
from pathlib import Path

from ..eval.constants import CRITERIA, SEVERITIES

HANDS = ("left", "right", "both")
VIEWS = ("side", "top", "front_oblique", "other")
LIGHTING = ("bright", "normal", "dim")
SOURCE_KINDS = ("photo", "clip_frame")
NOTES_MAX = 500

BASE_COLUMNS = ("filename", "hand", *CRITERIA, "notes")
GROUP_COLUMNS = ("session_id", "view", "lighting", "source_kind", "yaml_seen")
STAGING_COLUMNS = BASE_COLUMNS + GROUP_COLUMNS


class LabelError(ValueError):
    """A submitted label row failed validation."""


def _clean_code(value: object, field: str) -> str:
    """Opaque grouping codes: lowercase letters, digits, ``._-`` only."""
    text = str(value or "").strip().lower()
    if not text:
        return ""
    if len(text) > 64 or any(not (c.isalnum() or c in "._-") for c in text):
        raise LabelError(f"{field} must use letters, digits, '.', '_' or '-'")
    return text


def _choice(value: object, allowed: tuple[str, ...], field: str, *, required: bool) -> str:
    text = str(value or "").strip().lower()
    if not text and not required:
        return ""
    if text not in allowed:
        raise LabelError(f"{field} must be one of {', '.join(allowed)}")
    return text


def validate_row(raw: dict) -> dict:
    """Return a normalized staging row or raise :class:`LabelError`."""
    filename = str(raw.get("filename") or "").strip().replace("\\", "/")
    if not filename:
        raise LabelError("filename is required")
    row = {
        "filename": filename,
        "hand": _choice(raw.get("hand"), HANDS, "hand", required=True),
    }
    for criterion in CRITERIA:
        row[criterion] = _choice(raw.get(criterion), SEVERITIES, criterion, required=True)
    notes = " ".join(str(raw.get("notes") or "").split())
    if len(notes) > NOTES_MAX:
        raise LabelError(f"notes must be at most {NOTES_MAX} characters")
    row["notes"] = notes
    row["session_id"] = _clean_code(raw.get("session_id"), "session_id")
    row["view"] = _choice(raw.get("view"), VIEWS, "view", required=False)
    row["lighting"] = _choice(raw.get("lighting"), LIGHTING, "lighting", required=False)
    row["source_kind"] = _choice(
        raw.get("source_kind") or "photo", SOURCE_KINDS, "source_kind", required=True
    )
    row["yaml_seen"] = "yes" if raw.get("yaml_seen") in (True, "yes") else "no"
    return row


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


class LabelStore:
    """Thread-safe upsert store over the staging CSV and a skip list."""

    def __init__(self, staging_path: Path, skips_path: Path | None = None) -> None:
        self.staging_path = Path(staging_path)
        self.skips_path = Path(skips_path) if skips_path else self.staging_path.with_suffix(
            ".skipped.json"
        )
        self._lock = threading.Lock()

    # -- reads -------------------------------------------------------------
    def rows(self) -> list[dict]:
        with self._lock:
            return self._read_rows()

    def skipped(self) -> set[str]:
        with self._lock:
            return self._read_skips()

    def _read_rows(self) -> list[dict]:
        if not self.staging_path.is_file():
            return []
        with open(self.staging_path, newline="", encoding="utf-8-sig") as handle:
            return [
                {col: (raw.get(col) or "").strip() for col in STAGING_COLUMNS}
                for raw in csv.DictReader(handle)
                if (raw.get("filename") or "").strip()
            ]

    def _read_skips(self) -> set[str]:
        if not self.skips_path.is_file():
            return set()
        data = json.loads(self.skips_path.read_text(encoding="utf-8") or "[]")
        return {str(x) for x in data}

    # -- writes ------------------------------------------------------------
    def _write_rows(self, rows: list[dict]) -> None:
        rows = sorted(rows, key=lambda r: (r["filename"], r["hand"]))
        lines: list[list[str]] = [list(STAGING_COLUMNS)]
        lines.extend([[row.get(col, "") for col in STAGING_COLUMNS] for row in rows])
        buffer = io.StringIO()
        csv.writer(buffer, lineterminator="\n").writerows(lines)
        _atomic_write(self.staging_path, buffer.getvalue())

    def _write_skips(self, skips: set[str]) -> None:
        _atomic_write(self.skips_path, json.dumps(sorted(skips), indent=2) + "\n")

    def upsert(self, raw: dict) -> dict:
        """Validate and store one row. Returns the stored row."""
        row = validate_row(raw)
        with self._lock:
            rows = self._read_rows()
            if row["hand"] == "both":
                rows = [r for r in rows if r["filename"] != row["filename"]]
            else:
                rows = [
                    r
                    for r in rows
                    if not (
                        r["filename"] == row["filename"]
                        and r["hand"] in (row["hand"], "both")
                    )
                ]
            rows.append(row)
            self._write_rows(rows)
            skips = self._read_skips()
            if row["filename"] in skips:
                skips.discard(row["filename"])
                self._write_skips(skips)
        return row

    def delete(self, filename: str, hand: str | None = None) -> int:
        """Remove staged rows for a file (one hand, or all). Returns rows removed."""
        with self._lock:
            rows = self._read_rows()
            keep = [
                r
                for r in rows
                if not (r["filename"] == filename and (hand is None or r["hand"] == hand))
            ]
            removed = len(rows) - len(keep)
            if removed:
                self._write_rows(keep)
            return removed

    def set_skipped(self, filename: str, skipped: bool) -> None:
        with self._lock:
            skips = self._read_skips()
            if skipped:
                skips.add(filename)
                rows = self._read_rows()
                keep = [r for r in rows if r["filename"] != filename]
                if len(keep) != len(rows):
                    self._write_rows(keep)
            else:
                skips.discard(filename)
            self._write_skips(skips)
