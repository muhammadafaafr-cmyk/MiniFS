import pytest

from minifs.fs.errors import (
    AlreadyExistsError,
    InvalidOperationError,
    IsADirectoryError,
    NotADirectoryError,
    NotFoundError,
)
from minifs.fs.inode import InodeType
from minifs.fs.vfs import VirtualFileSystem


def test_initial_root_state() -> None:
    vfs = VirtualFileSystem()
    assert vfs.pwd() == "/"
    assert vfs.ls() == []


def test_normalize_path_edge_cases() -> None:
    vfs = VirtualFileSystem()
    vfs.mkdir("/a", parents=True)
    vfs.mkdir("/a/b")
    vfs.cd("/a/b")

    assert vfs.normalize_path("///a//b/") == "/a/b"
    assert vfs.normalize_path(".") == "/a/b"
    assert vfs.normalize_path("..") == "/a"
    assert vfs.normalize_path("../../../../../..") == "/"
    assert vfs.normalize_path(".././c//d/") == "/a/c/d"


def test_mkdir_and_parents_flag() -> None:
    vfs = VirtualFileSystem()
    inode = vfs.mkdir("/docs")
    assert inode.inode_type is InodeType.DIR

    with pytest.raises(AlreadyExistsError):
        vfs.mkdir("/docs")

    with pytest.raises(NotFoundError):
        vfs.mkdir("/missing/sub")

    nested = vfs.mkdir("/a/b/c", parents=True)
    assert nested.inode_type is InodeType.DIR
    assert vfs.ls("/a/b") == ["c"]


def test_touch_creates_and_updates_mtime() -> None:
    vfs = VirtualFileSystem()
    f1 = vfs.touch("/hello.txt")
    assert f1.inode_type is InodeType.FILE
    assert f1.size == 0
    first_mtime = f1.mtime

    f1_again = vfs.touch("/hello.txt")
    assert f1_again.inode_id == f1.inode_id
    assert f1_again.mtime > first_mtime

    vfs.mkdir("/dir")
    with pytest.raises(IsADirectoryError):
        vfs.touch("/dir")


def test_cd_and_ls_behaviors() -> None:
    vfs = VirtualFileSystem()
    vfs.mkdir("/home/afaaf", parents=True)
    vfs.touch("/home/afaaf/b.txt")
    vfs.touch("/home/afaaf/a.txt")

    assert vfs.cd("/home/afaaf") == "/home/afaaf"
    assert vfs.pwd() == "/home/afaaf"
    assert vfs.ls() == ["a.txt", "b.txt"]
    assert vfs.ls("a.txt") == ["a.txt"]

    with pytest.raises(NotADirectoryError):
        vfs.cd("a.txt")

    with pytest.raises(NotFoundError):
        vfs.cd("/does/not/exist")

    with pytest.raises(InvalidOperationError):
        vfs.mkdir("/")


def test_break_it_thousand_files_in_single_directory() -> None:
    vfs = VirtualFileSystem()
    vfs.mkdir("/bulk")
    for i in range(1000):
        vfs.touch(f"/bulk/file_{i:04d}.txt")

    entries = vfs.ls("/bulk")
    assert len(entries) == 1000
    assert entries[0] == "file_0000.txt"
    assert entries[-1] == "file_0999.txt"
