"""Desktop GUI entry point for `uv run minifs-gui`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from minifs.fs.errors import MiniFSError
from minifs.fs.persistence import DEFAULT_STATE_PATH, load_snapshot
from minifs.fs.vfs import VirtualFileSystem
from minifs.gui.main_window import MiniFSWindow
from minifs.gui.state import GuiStateStore
from minifs.gui.styles import SIGMA_STYLESHEET


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="minifs-gui",
        description="MiniFS Explorer — Sigma File Manager GUI",
    )
    parser.add_argument(
        "--cache-size",
        type=int,
        default=None,
        help="LRU cache capacity in number of files (defaults to gui_prefs.json or 4)",
    )
    parser.add_argument(
        "--state",
        type=Path,
        default=DEFAULT_STATE_PATH,
        help=f"Snapshot file path for persistence (default: {DEFAULT_STATE_PATH})",
    )
    parser.add_argument(
        "--ephemeral",
        action="store_true",
        help="Run purely in-memory without loading or saving state or GUI prefs",
    )
    args = parser.parse_args(argv)

    state_path: Path | None = None if args.ephemeral else args.state
    prefs_path: Path | None = (
        None if args.ephemeral else args.state.parent / "gui_prefs.json"
    )

    app = QApplication(sys.argv[:1])
    app.setApplicationName("MiniFS Explorer")
    app.setStyleSheet(SIGMA_STYLESHEET)

    store = GuiStateStore(prefs_path=prefs_path)
    cache_capacity = (
        args.cache_size if args.cache_size is not None else store.prefs.cache_capacity
    )

    try:
        if state_path is not None:
            vfs = load_snapshot(state_path, cache_capacity=cache_capacity)
        else:
            vfs = VirtualFileSystem(cache_capacity=cache_capacity)
    except MiniFSError as exc:
        print(f"Error loading MiniFS state: {exc}", file=sys.stderr)
        sys.exit(1)

    window = MiniFSWindow(vfs, state_path=state_path, prefs_path=prefs_path)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
