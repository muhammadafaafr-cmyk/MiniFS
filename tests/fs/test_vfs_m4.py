import pytest

from minifs.fs.errors import InvalidOperationError
from minifs.fs.vfs import VirtualFileSystem


def test_find_uses_bfs_level_order_and_matches_substring_or_glob() -> None:
    vfs = VirtualFileSystem()
    vfs.mkdir("/a/deep", parents=True)
    vfs.write("/a/deep/target_deep.py", "1")
    vfs.write("/target_root.py", "2")
    vfs.write("/a/target_mid.py", "3")
    vfs.write("/a/other.txt", "4")

    # BFS level-order: depth-1 (/target_root.py) -> depth-2 (/a/target_mid.py) -> depth-3
    results = vfs.find("target", path="/")
    assert results == ["/target_root.py", "/a/target_mid.py", "/a/deep/target_deep.py"]

    # Glob pattern support
    py_files = vfs.find("*.py", path="/a")
    assert py_files == ["/a/target_mid.py", "/a/deep/target_deep.py"]


def test_autocomplete_duplicate_filenames_rm_and_undo_sync() -> None:
    vfs = VirtualFileSystem()
    vfs.mkdir("/src")
    vfs.mkdir("/tests")
    vfs.write("/src/main.py", "print(1)")
    vfs.write("/tests/main.py", "assert True")
    vfs.write("/src/makefile", "all:")

    assert vfs.autocomplete("ma") == ["/src/main.py", "/src/makefile", "/tests/main.py"]
    assert vfs.autocomplete("main") == ["/src/main.py", "/tests/main.py"]

    # Deleting /src/main.py must still keep /tests/main.py searchable
    vfs.rm("/src/main.py")
    assert vfs.autocomplete("main") == ["/tests/main.py"]

    # Undoing restores /src/main.py back into the PrefixTrie
    vfs.undo()
    assert vfs.autocomplete("main") == ["/src/main.py", "/tests/main.py"]


def test_du_top_k_by_size_and_mtime() -> None:
    vfs = VirtualFileSystem()
    vfs.mkdir("/data")
    vfs.write("/data/small.txt", "hi")  # 2 bytes, mtime earliest
    vfs.write("/data/huge.txt", "x" * 500)  # 500 bytes
    vfs.write("/data/medium.txt", "y" * 100)  # 100 bytes, mtime latest

    by_size = vfs.du("/data", top=2, by="size")
    assert [(p, sz) for p, sz, _ in by_size] == [
        ("/data/huge.txt", 500),
        ("/data/medium.txt", 100),
    ]

    by_mtime = vfs.du("/data", top=2, by="mtime")
    assert [p for p, _, _ in by_mtime] == ["/data/medium.txt", "/data/huge.txt"]

    # Oversized K & empty directory do not crash
    assert len(vfs.du("/data", top=50, by="size")) == 3
    vfs.mkdir("/empty")
    assert vfs.du("/empty", top=5, by="size") == []

    with pytest.raises(InvalidOperationError):
        vfs.du("/", top=3, by="invalid")
