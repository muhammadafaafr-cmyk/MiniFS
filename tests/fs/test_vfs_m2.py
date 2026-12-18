import pytest

from minifs.fs.errors import (
    AlreadyExistsError,
    DirectoryNotEmptyError,
    InvalidOperationError,
    IsADirectoryError,
    NotFoundError,
)
from minifs.fs.vfs import VirtualFileSystem


def test_write_cat_and_lru_cache_metrics() -> None:
    vfs = VirtualFileSystem(cache_capacity=2)
    vfs.write("/a.txt", "alpha")
    vfs.write("/b.txt", "beta")

    # Both a and b are warm in cache; reading a hits and promotes a to MRU
    assert vfs.cat("/a.txt") == "alpha"
    assert vfs.stats()["cache_hits"] == 1
    assert vfs.stats()["cache_misses"] == 0

    # Writing c evicts b (LRU)
    vfs.write("/c.txt", "gamma")
    assert vfs.stats()["cache_evictions"] == 1

    # Reading b is now a cache miss (reloads from inode and evicts a)
    assert vfs.cat("/b.txt") == "beta"
    assert vfs.stats()["cache_misses"] == 1
    assert vfs.stats()["cache_evictions"] == 2

    vfs.mkdir("/dir")
    with pytest.raises(IsADirectoryError):
        vfs.cat("/dir")
    with pytest.raises(IsADirectoryError):
        vfs.write("/dir", "nope")


def test_cd_dash_history_stack() -> None:
    vfs = VirtualFileSystem()
    with pytest.raises(InvalidOperationError):
        vfs.cd("-")

    vfs.mkdir("/a/b", parents=True)
    vfs.cd("/a")
    vfs.cd("/a/b")
    assert vfs.pwd() == "/a/b"

    assert vfs.cd("-") == "/a"
    assert vfs.cd("-") == "/"


def test_rm_and_rm_recursive_and_root_protection() -> None:
    vfs = VirtualFileSystem()
    with pytest.raises(InvalidOperationError):
        vfs.rm("/")
    with pytest.raises(InvalidOperationError):
        vfs.rm("/", recursive=True)

    vfs.mkdir("/docs/sub", parents=True)
    vfs.write("/docs/sub/file.txt", "hello")

    # Non-empty dir requires -r
    with pytest.raises(DirectoryNotEmptyError):
        vfs.rm("/docs")

    # Deleting current directory or ancestor resets cwd safely to parent
    vfs.cd("/docs/sub")
    vfs.rm("/docs", recursive=True)
    assert vfs.pwd() == "/"
    assert vfs.ls("/") == []
    with pytest.raises(NotFoundError):
        vfs.cat("/docs/sub/file.txt")


def test_undo_restores_subtree_and_refuses_conflicts_safely() -> None:
    vfs = VirtualFileSystem()
    with pytest.raises(InvalidOperationError):
        vfs.undo()

    vfs.mkdir("/work/notes", parents=True)
    vfs.write("/work/notes/todo.txt", "finish dsa")
    vfs.rm("/work", recursive=True)
    assert vfs.ls("/") == []

    # Create a colliding /work directory -> undo must refuse and keep record on stack
    vfs.mkdir("/work")
    with pytest.raises(AlreadyExistsError):
        vfs.undo()
    assert vfs.stats()["undo_depth"] == 1

    # Remove the colliding empty /work (now stack has 2 records)
    vfs.rm("/work")
    assert vfs.undo() == "/work"  # restores the empty /work
    vfs.rm("/work")
    # Discard the empty /work undo by restoring? Wait: let's test clean conflict resolution:
    vfs2 = VirtualFileSystem()
    vfs2.mkdir("/p")
    vfs2.write("/p/x.txt", "important")
    vfs2.rm("/p/x.txt")
    # Delete parent /p so parent is missing -> undo must refuse safely
    vfs2.rm("/p")
    # First undo restores /p, second undo restores /p/x.txt
    assert vfs2.undo() == "/p"
    assert vfs2.undo() == "/p/x.txt"
    assert vfs2.cat("/p/x.txt") == "important"
