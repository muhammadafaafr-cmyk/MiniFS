"""Crash-safe atomic JSON snapshot persistence (write .tmp -> fsync -> os.replace)."""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
from pathlib import Path

from minifs.fs.errors import InvalidOperationError
from minifs.fs.vfs import VirtualFileSystem

DEFAULT_STATE_PATH = Path.home() / ".local" / "share" / "minifs" / "state.json"


def save_snapshot(vfs: VirtualFileSystem, path: Path) -> None:
    """Persist VFS state atomically using a unique staged .tmp file, fsync, and os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(vfs.to_snapshot(), indent=2)
    fd, tmp_name = tempfile.mkstemp(
        dir=path.parent,
        prefix=f".{path.name}.{os.getpid()}.",
        suffix=".tmp",
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp_path.unlink(missing_ok=True)
        raise


def load_snapshot(path: Path, cache_capacity: int = 4) -> VirtualFileSystem:
    """Load VFS state from `path`, or return a fresh VirtualFileSystem if missing."""
    if not path.exists():
        return VirtualFileSystem(cache_capacity=cache_capacity)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise InvalidOperationError(f"Corrupt snapshot '{path}': {exc}") from exc
    if not isinstance(raw, dict):
        raise InvalidOperationError(f"Corrupt snapshot '{path}': root JSON must be an object")
    return VirtualFileSystem.from_snapshot(raw, cache_capacity=cache_capacity)
