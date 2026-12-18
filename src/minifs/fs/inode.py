"""Inode metadata model decoupling identity/storage from tree paths."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class InodeType(Enum):
    FILE = "file"
    DIR = "dir"
    SYMLINK = "symlink"


@dataclass
class Inode:
    """In-memory inode storing type, payload, size, symlink target, and logical mtime."""

    inode_id: int
    inode_type: InodeType
    content: str = ""
    size: int = 0
    target: str | None = None
    mtime: int = 0
    modified_at: float = 0.0
