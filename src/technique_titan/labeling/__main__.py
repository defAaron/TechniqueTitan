"""CLI: ``python -m technique_titan.labeling``."""

from __future__ import annotations

import argparse
import sys
import webbrowser
from pathlib import Path

from ..eval.paths import find_repo_root
from .server import LabelingApp, make_server, mediapipe_analyzer
from .store import LabelStore


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Keyboard-first local labeling page.")
    parser.add_argument("--root", type=Path, default=None, help="Image root (default: data/raw)")
    parser.add_argument("--labels", type=Path, default=None, help="Existing labels (default: data/labels.csv)")
    parser.add_argument("--staging", type=Path, default=None, help="Output (default: data/labels_staging.csv)")
    parser.add_argument("--include-labeled", action="store_true", help="Also list files already in labels.csv")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args(argv)

    repo = find_repo_root()
    root = args.root or repo / "data" / "raw"
    if not root.is_dir():
        print(f"error: image root not found: {root}", file=sys.stderr)
        return 1
    app = LabelingApp(
        root=root,
        store=LabelStore(args.staging or repo / "data" / "labels_staging.csv"),
        analyzer=mediapipe_analyzer(),
        labels_path=args.labels or repo / "data" / "labels.csv",
        groups_path=repo / "data" / "eval" / "groups.csv",
        include_labeled=args.include_labeled,
    )
    server = make_server(app, port=args.port)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"labeling {len(app.items()['items'])} image(s) from {root}")
    print(f"writing {app.store.staging_path}")
    print(f"open {url}  (Ctrl+C to stop)")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
