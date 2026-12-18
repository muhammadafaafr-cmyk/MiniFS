"""CLI entry point for `uv run minifs`."""

from __future__ import annotations

import argparse

from minifs.cli.shell import Shell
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
    args = parser.parse_args()
    vfs = VirtualFileSystem(cache_capacity=args.cache_size)
    Shell(vfs).run()


if __name__ == "__main__":
    main()
