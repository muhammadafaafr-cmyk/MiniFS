"""POSIX-style typed exceptions for MiniFS."""

from __future__ import annotations


class MiniFSError(Exception):
    """Base exception for all MiniFS errors."""

    code: str = "EIO"

    def __init__(self, message: str, code: str | None = None) -> None:
        if code is not None:
            self.code = code
        super().__init__(f"{self.code}: {message}")
        self.detail = message


class NotFoundError(MiniFSError):
    code = "ENOENT"


class AlreadyExistsError(MiniFSError):
    code = "EEXIST"


class NotADirectoryError(MiniFSError):
    code = "ENOTDIR"


class IsADirectoryError(MiniFSError):
    code = "EISDIR"


class DirectoryNotEmptyError(MiniFSError):
    code = "ENOTEMPTY"


class SymlinkLoopError(MiniFSError):
    code = "ELOOP"


class InvalidOperationError(MiniFSError):
    code = "EINVAL"
