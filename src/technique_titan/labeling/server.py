"""Local HTTP server for the keyboard-first labeling page.

Standard library only (no FastAPI) so it stays out of the product API. Binds to
127.0.0.1. Images never leave the machine; nothing is written outside the
staging CSV and its skip list.
"""

from __future__ import annotations

import json
import mimetypes
import re
import threading
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qs, urlparse

from ..eval.constants import CRITERIA, SEVERITIES
from ..eval.labels import load_labels
from .store import LIGHTING, VIEWS, LabelError, LabelStore

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
SEVERITY_FOLDERS = {"excellent", "good", "warning", "critical"}
STATIC_DIR = Path(__file__).resolve().parent / "static"
MAX_BODY = 16 * 1024

# analyzer(image_path) -> list of hand dicts:
#   {"side", "confidence", "landmarks": [[x, y], ...21], "metrics", "scores", "severities"}
Analyzer = Callable[[Path], list]


def mediapipe_analyzer() -> Analyzer:
    """Same detection + laterality path as ``technique_titan.batch.process_folder``."""
    import cv2

    from ..analysis import analyze_hands
    from ..detection import HandDetector
    from ..scoring import load_config

    config = load_config()
    metric_of = {c: cfg["metric"] for c, cfg in config["criteria"].items()}
    detector = HandDetector(static_image_mode=True)
    lock = threading.Lock()

    def analyze(path: Path) -> list:
        image = cv2.imread(str(path))
        if image is None:
            raise ValueError("unreadable image file")
        with lock:  # MediaPipe graphs are not thread-safe
            results = analyze_hands(image, detector, config)
        return [
            {
                "side": r.label.lower(),
                "confidence": round(float(r.hand.confidence), 4),
                "landmarks": [[round(float(x), 5), round(float(y), 5)] for x, y, *_ in r.hand.landmarks],
                "metrics": {k: _num(v) for k, v in r.criterion_metrics.items()},
                "scores": {k: _num(v) for k, v in r.scores.items()},
                "severities": dict(r.severities),
                "metric_by_criterion": {
                    c: _num(r.criterion_metrics.get(m)) for c, m in metric_of.items()
                },
            }
            for r in results
        ]

    return analyze


def _num(value: object) -> float | None:
    try:
        f = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return None if f != f else round(f, 4)


def default_session(filename: str, metadata: dict | None = None) -> str:
    """``groups.csv`` session if known; else one group per source folder."""
    known = ((metadata or {}).get(filename) or {}).get("session_id", "")
    if known:
        return known
    parts = filename.split("/")
    if len(parts) > 1 and parts[0] not in SEVERITY_FOLDERS:
        return parts[0].lower()
    return ""


@dataclass
class LabelingApp:
    root: Path
    store: LabelStore
    analyzer: Analyzer
    labels_path: Path | None = None
    groups_path: Path | None = None
    exclude: tuple[str, ...] = ("smoke_test",)
    include_labeled: bool = False
    _cache: dict = field(default_factory=dict)
    _cache_lock: threading.Lock = field(default_factory=threading.Lock)

    def __post_init__(self) -> None:
        self.root = Path(self.root).resolve()
        from ..eval.groups import load_group_metadata

        self._meta = load_group_metadata([], self.groups_path) if self.groups_path else {}
        self._files = self._scan()

    def _scan(self) -> dict[str, Path]:
        already: set[str] = set()
        if self.labels_path and Path(self.labels_path).is_file() and not self.include_labeled:
            already = {row["filename"] for row in load_labels(Path(self.labels_path))}
        files: dict[str, Path] = {}
        for path in sorted(self.root.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in IMAGE_EXTENSIONS:
                continue
            rel = path.relative_to(self.root).as_posix()
            if rel.split("/")[0] in self.exclude or rel in already:
                continue
            files[rel] = path
        return dict(sorted(files.items(), key=lambda kv: _natural_key(kv[0])))

    def path_for(self, filename: str) -> Path:
        """Only files found by the scan are served (no path traversal)."""
        path = self._files.get(filename)
        if path is None:
            raise KeyError(filename)
        return path

    def items(self) -> dict:
        staged: dict[str, list[dict]] = {}
        for row in self.store.rows():
            staged.setdefault(row["filename"], []).append(row)
        skipped = self.store.skipped()
        items = []
        for name in self._files:
            status = "labeled" if name in staged else "skipped" if name in skipped else "todo"
            items.append(
                {
                    "filename": name,
                    "status": status,
                    "staged": staged.get(name, []),
                    "default_session": default_session(name, self._meta),
                    "default_source_kind": (self._meta.get(name) or {}).get("source_kind")
                    or "photo",
                }
            )
        return {
            "items": items,
            "criteria": list(CRITERIA),
            "severities": list(SEVERITIES),
            "views": list(VIEWS),
            "lighting": list(LIGHTING),
            "staging_path": str(self.store.staging_path),
        }

    def analysis(self, filename: str) -> dict:
        path = self.path_for(filename)
        with self._cache_lock:
            cached = self._cache.get(filename)
        if cached is None:
            try:
                cached = {"hands": self.analyzer(path), "error": None}
            except Exception as exc:  # unreadable file or detector failure
                cached = {"hands": [], "error": str(exc) or type(exc).__name__}
            with self._cache_lock:
                self._cache[filename] = cached
        return cached

    def item(self, filename: str, reveal: bool) -> dict:
        result = self.analysis(filename)
        hands = []
        for hand in result["hands"]:
            out = {k: hand[k] for k in ("side", "confidence", "landmarks")}
            if reveal:  # blind labeling: YAML reference only on request
                out.update(
                    {k: hand.get(k) for k in ("metrics", "scores", "severities", "metric_by_criterion")}
                )
            hands.append(out)
        return {"filename": filename, "hands": hands, "error": result["error"]}


def _natural_key(name: str) -> list:
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


def make_handler(app: LabelingApp) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "TechniqueTitanLabeling/1"

        def log_message(self, format: str, *args) -> None:  # quiet console
            return

        # -- helpers -------------------------------------------------------
        def _send(self, status: int, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, payload: object, status: int = HTTPStatus.OK) -> None:
            self._send(status, json.dumps(payload).encode("utf-8"), "application/json")

        def _error(self, status: int, message: str) -> None:
            self._json({"error": message}, status)

        def _body(self) -> dict:
            # JSON content type forces a CORS preflight, which this server never
            # answers, so other websites cannot post labels to localhost.
            if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
                raise LabelError("Content-Type must be application/json")
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > MAX_BODY:
                raise LabelError("request body missing or too large")
            data = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(data, dict):
                raise LabelError("request body must be a JSON object")
            return data

        def _filename(self, value: object) -> str:
            name = str(value or "")
            app.path_for(name)  # raises KeyError for unknown files
            return name

        # -- routes --------------------------------------------------------
        def do_GET(self) -> None:  # noqa: N802
            url = urlparse(self.path)
            query = parse_qs(url.query)
            try:
                if url.path in ("/", "/index.html"):
                    body = (STATIC_DIR / "index.html").read_bytes()
                    return self._send(HTTPStatus.OK, body, "text/html; charset=utf-8")
                if url.path == "/api/items":
                    return self._json(app.items())
                if url.path == "/api/item":
                    name = self._filename(query.get("f", [""])[0])
                    reveal = query.get("reveal", ["0"])[0] == "1"
                    return self._json(app.item(name, reveal))
                if url.path == "/api/image":
                    path = app.path_for(query.get("f", [""])[0])
                    ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
                    return self._send(HTTPStatus.OK, path.read_bytes(), ctype)
            except KeyError:
                return self._error(HTTPStatus.NOT_FOUND, "unknown file")
            return self._error(HTTPStatus.NOT_FOUND, "not found")

        def do_POST(self) -> None:  # noqa: N802
            url = urlparse(self.path)
            try:
                data = self._body()
                if url.path == "/api/label":
                    self._filename(data.get("filename"))
                    return self._json({"row": app.store.upsert(data)})
                if url.path == "/api/skip":
                    name = self._filename(data.get("filename"))
                    app.store.set_skipped(name, bool(data.get("skipped", True)))
                    return self._json({"ok": True})
                if url.path == "/api/delete":
                    name = self._filename(data.get("filename"))
                    hand = data.get("hand") or None
                    return self._json({"removed": app.store.delete(name, hand)})
            except KeyError:
                return self._error(HTTPStatus.NOT_FOUND, "unknown file")
            except (LabelError, json.JSONDecodeError, UnicodeDecodeError) as exc:
                return self._error(HTTPStatus.BAD_REQUEST, str(exc))
            return self._error(HTTPStatus.NOT_FOUND, "not found")

    return Handler


def make_server(app: LabelingApp, host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), make_handler(app))
