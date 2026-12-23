"""Shared formatting, VFS path/symlink helpers, and terminal launcher for MiniFS GUI."""

from __future__ import annotations

import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from minifs.fs.errors import MiniFSError
from minifs.fs.inode import InodeType
from minifs.fs.vfs import VirtualFileSystem


def format_bytes(size: int) -> str:
    """Format a byte count concisely for UI labels."""
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def format_modified(ts: float) -> str:
    """Format a POSIX timestamp as MM/DD/YYYY, HH:MM for Sigma UI columns."""
    if ts <= 0:
        return "—"
    return datetime.fromtimestamp(ts).strftime("%m/%d/%Y, %H:%M")


def normalize_gui_path(path: str) -> str:
    """Canonicalize a VFS path into clean POSIX form without requiring a VFS instance."""
    stripped = path.strip()
    if not stripped:
        return "/"
    parts: list[str] = []
    for segment in stripped.split("/"):
        if not segment or segment == ".":
            continue
        if segment == "..":
            if parts:
                parts.pop()
        else:
            parts.append(segment)
    return "/" + "/".join(parts)


def join_vfs_path(directory: str, name: str) -> str:
    """Join a directory path and child name into a canonical normalized VFS path."""
    norm_dir = normalize_gui_path(directory)
    clean_name = name.strip("/")
    if not clean_name:
        return norm_dir
    if norm_dir == "/":
        return normalize_gui_path(f"/{clean_name}")
    return normalize_gui_path(f"{norm_dir}/{clean_name}")


def parent_vfs_path(path: str) -> str:
    """Return the canonical parent directory of `path` (`'/'` for `'/'`)."""
    norm = normalize_gui_path(path)
    if norm == "/":
        return "/"
    parent, _, _ = norm.rpartition("/")
    return parent or "/"


def is_hidden_name(name: str) -> bool:
    """Return True if `name` is a POSIX hidden dotfile/dotdir."""
    return name.startswith(".") and name not in (".", "..")


def resolve_symlink_status(
    vfs: VirtualFileSystem,
    path: str,
) -> tuple[str, str | None, str | None]:
    """Walk a symlink chain purely via `vfs.stat()` without touching `vfs.cat()` / LRU cache.

    Returns `(status, resolved_target_or_none, error_message_or_none)` where `status`
    is one of `"valid_file"`, `"valid_dir"`, `"dangling"`, or `"loop"`.
    """
    curr = normalize_gui_path(path)
    chain: list[str] = []
    seen: set[str] = set()

    while True:
        if curr in seen:
            cycle_str = " -> ".join([*chain, curr])
            return ("loop", None, f"ELOOP: {cycle_str}")
        seen.add(curr)
        chain.append(curr)

        try:
            info = vfs.stat(curr)
        except MiniFSError as exc:
            return ("dangling", None, str(exc))

        node_type = info.get("type")
        if node_type == InodeType.FILE.value:
            return ("valid_file", curr, None)
        if node_type == InodeType.DIR.value:
            return ("valid_dir", curr, None)
        if node_type == InodeType.SYMLINK.value:
            raw_target = info.get("target")
            if not isinstance(raw_target, str) or not raw_target:
                return ("dangling", None, f"ENOENT: Broken symlink target at '{curr}'")
            if raw_target.startswith("/"):
                curr = normalize_gui_path(raw_target)
            else:
                curr = join_vfs_path(parent_vfs_path(curr), raw_target)
            continue

        return ("dangling", None, f"ENOENT: Unknown entry type at '{curr}'")


def compute_dir_stats(vfs: VirtualFileSystem, dir_path: str) -> tuple[int, int]:
    """Return `(direct_item_count, recursive_file_bytes)` for `dir_path` safely.

    Traverses `InodeType.DIR` children via `vfs.ls_detailed()` with cycle protection,
    never follows child symlinks, and never raises on dangling or cyclic symlinks.
    """
    norm_dir = normalize_gui_path(dir_path)
    try:
        info = vfs.stat(norm_dir)
    except MiniFSError:
        return (0, 0)

    node_type = info.get("type")
    start_dir = norm_dir
    if node_type == InodeType.SYMLINK.value:
        status, resolved, _ = resolve_symlink_status(vfs, norm_dir)
        if status != "valid_dir" or resolved is None:
            return (0, 0)
        start_dir = resolved
    elif node_type != InodeType.DIR.value:
        return (0, 0)

    try:
        direct_entries = vfs.ls_detailed(start_dir)
    except MiniFSError:
        return (0, 0)

    direct_count = len(direct_entries)
    total_bytes = 0
    seen_dirs: set[str] = {start_dir}
    stack: list[tuple[str, list[tuple[str, object]]]] = [(start_dir, list(direct_entries))]

    while stack:
        curr_dir, entries = stack.pop()
        for child_name, child_inode in entries:
            inode_type = getattr(child_inode, "inode_type", None)
            if inode_type is InodeType.FILE:
                total_bytes += int(getattr(child_inode, "size", 0))
            elif inode_type is InodeType.DIR:
                child_path = join_vfs_path(curr_dir, child_name)
                if child_path in seen_dirs:
                    continue
                seen_dirs.add(child_path)
                try:
                    sub_entries = vfs.ls_detailed(child_path)
                except MiniFSError:
                    continue
                stack.append((child_path, list(sub_entries)))

    return (direct_count, total_bytes)


def resolve_terminal_command(target_dir: str, state_path: Path) -> list[str] | None:
    """Resolve the terminal launch command for `uv run minifs --state ... --cwd ...`."""
    candidates: list[str] = []
    env_term = os.environ.get("TERMINAL")
    if env_term:
        candidates.append(env_term)
    candidates.extend(["xdg-terminal-exec", "kitty", "foot"])

    term_bin: str | None = None
    for candidate in candidates:
        resolved = shutil.which(candidate)
        if resolved is not None:
            term_bin = resolved
            break

    if term_bin is None:
        return None

    minifs_args = ["uv", "run", "minifs", "--state", str(state_path), "--cwd", target_dir]
    term_name = Path(term_bin).name
    if term_name == "xdg-terminal-exec":
        return [term_bin, "--", *minifs_args]
    if term_name in {
        "alacritty",
        "ghostty",
        "xterm",
        "konsole",
        "xfce4-terminal",
        "st",
        "urxvt",
    }:
        return [term_bin, "-e", *minifs_args]
    return [term_bin, *minifs_args]


def _find_project_root() -> Path:
    here = Path(__file__).resolve().parent
    for parent in (here, *here.parents):
        if (parent / "pyproject.toml").is_file():
            return parent
    return Path.cwd()


def launch_terminal(
    target_dir: str,
    state_path: Path,
    project_root: Path | None = None,
) -> subprocess.Popen[bytes]:
    """Spawn a detached terminal session running the MiniFS CLI at `target_dir`."""
    cmd = resolve_terminal_command(target_dir, state_path)
    if cmd is None:
        raise FileNotFoundError(
            "No terminal emulator found (checked TERMINAL, xdg-terminal-exec, kitty, foot)"
        )
    cwd = project_root if project_root is not None else _find_project_root()
    return subprocess.Popen(cmd, cwd=str(cwd), start_new_session=True)
