"""CLI entry point for `uv run minifs`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from minifs.cli.shell import Shell
from minifs.fs.errors import MiniFSError
from minifs.fs.persistence import DEFAULT_STATE_PATH, load_snapshot
from minifs.fs.vfs import VirtualFileSystem


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="minifs",
        description="MiniFS — In-Memory Linux Virtual File System & Search CLI",
    )
    parser.add_argument(
        "--cache-size",
        type=int,
        default=4,
        help="LRU cache capacity in number of files (default: 4)",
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
        help="Run purely in-memory without loading or saving a snapshot file",
    )
    parser.add_argument(
        "--cwd",
        type=str,
        default=None,
        help="Initial working directory inside MiniFS",
    )
    args = parser.parse_args()

    state_path: Path | None = None if args.ephemeral else args.state
    try:
        if state_path is not None:
            vfs = load_snapshot(state_path, cache_capacity=args.cache_size)
        else:
            vfs = VirtualFileSystem(cache_capacity=args.cache_size)
    except MiniFSError as exc:
        print(f"Error loading MiniFS state: {exc}", file=sys.stderr)
        sys.exit(1)

    if args.cwd is not None:
        try:
            vfs.cd(args.cwd)
        except MiniFSError as exc:
            print(f"Error changing directory to '{args.cwd}': {exc}", file=sys.stderr)
            sys.exit(1)

    Shell(vfs, state_path=state_path).run()


if __name__ == "__main__":
    main()
