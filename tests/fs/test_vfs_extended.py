import pytest

from minifs.fs.errors import AlreadyExistsError, InvalidOperationError, IsADirectoryError
from minifs.fs.vfs import VirtualFileSystem


def test_tree_renders_hierarchy_with_symlinks() -> None:
    vfs = VirtualFileSystem()
    vfs.mkdir("/proj/src", parents=True)
    vfs.write("/proj/src/main.py", "print(1)")
    vfs.ln_s("/proj/src/main.py", "/proj/entry")

    lines = vfs.tree("/proj")
    assert lines[0] == "/proj/"
    assert any("entry -> /proj/src/main.py" in line for line in lines)
    assert any("src/" in line for line in lines)
    assert any("main.py" in line for line in lines)


def test_stat_returns_inode_metadata_and_cache_status() -> None:
    vfs = VirtualFileSystem(cache_capacity=2)
    vfs.write("/a.txt", "hello")
    info = vfs.stat("/a.txt")
    assert info["path"] == "/a.txt"
    assert info["type"] == "file"
    assert info["size"] == 5
    assert info["cached"] is True

    # Symlink stat inspects the symlink itself without following
    vfs.ln_s("/a.txt", "/link")
    link_info = vfs.stat("/link")
    assert link_info["type"] == "symlink"
    assert link_info["target"] == "/a.txt"


def test_append_updates_content_size_mtime_and_cache() -> None:
    vfs = VirtualFileSystem()
    vfs.append("/log.txt", "line 1")
    assert vfs.cat("/log.txt") == "line 1"
    m1 = vfs.stat("/log.txt")["mtime"]

    vfs.append("/log.txt", "line 2")
    assert vfs.cat("/log.txt") == "line 1\nline 2"
    assert vfs.stat("/log.txt")["size"] == len("line 1\nline 2")
    assert int(vfs.stat("/log.txt")["mtime"]) > int(m1)


def test_mv_rename_move_into_dir_and_sync_trie_and_graph() -> None:
    vfs = VirtualFileSystem()
    vfs.mkdir("/docs")
    vfs.mkdir("/archive")
    vfs.write("/docs/draft.txt", "v1")
    vfs.ln_s("/docs/draft.txt", "/docs/ref")

    # Rename file in place -> Trie must drop old name and index new name
    assert vfs.mv("/docs/draft.txt", "/docs/final.txt") == "/docs/final.txt"
    assert vfs.autocomplete("draft") == []
    assert vfs.autocomplete("final") == ["/docs/final.txt"]
    assert vfs.cat("/docs/final.txt") == "v1"

    # Move file into existing directory -> keeps basename
    assert vfs.mv("/docs/final.txt", "/archive") == "/archive/final.txt"
    assert vfs.cat("/archive/final.txt") == "v1"

    # Move symlink -> DirectedGraph edge moves to new path
    vfs.ln_s("/archive/final.txt", "/docs/live")
    assert vfs.mv("/docs/live", "/archive/live_link") == "/archive/live_link"
    assert vfs.cat("/archive/live_link") == "v1"

    # Safety guards: root move, self-descendant move, collision
    with pytest.raises(InvalidOperationError):
        vfs.mv("/", "/elsewhere")
    vfs.mkdir("/a/b", parents=True)
    with pytest.raises(InvalidOperationError):
        vfs.mv("/a", "/a/b/sub")
    vfs.write("/archive/other.txt", "x")
    with pytest.raises(AlreadyExistsError):
        vfs.mv("/archive/other.txt", "/archive/final.txt")


def test_cp_file_and_recursive_directory() -> None:
    vfs = VirtualFileSystem()
    vfs.mkdir("/src/sub", parents=True)
    vfs.write("/src/sub/app.py", "print('ok')")

    # Copying directory without -r fails
    with pytest.raises(IsADirectoryError):
        vfs.cp("/src", "/backup", recursive=False)

    # Recursive copy creates independent inodes and updates Trie
    vfs.cp("/src", "/backup", recursive=True)
    assert vfs.cat("/backup/sub/app.py") == "print('ok')"
    assert vfs.stat("/backup/sub/app.py")["inode_id"] != vfs.stat("/src/sub/app.py")["inode_id"]
    assert vfs.autocomplete("app") == ["/backup/sub/app.py", "/src/sub/app.py"]

    # Mutating original does not affect copy
    vfs.write("/src/sub/app.py", "changed")
    assert vfs.cat("/backup/sub/app.py") == "print('ok')"

    # Prevent copying directory into its own descendant
    with pytest.raises(InvalidOperationError):
        vfs.cp("/src", "/src/sub/loop", recursive=True)


def test_grep_bfs_searches_file_contents() -> None:
    vfs = VirtualFileSystem()
    vfs.mkdir("/notes/sub", parents=True)
    vfs.write("/notes/a.txt", "hello world\nsecond line\nhello dsa")
    vfs.write("/notes/sub/b.txt", "nothing here\nHELLO case\nhello nested")

    hits = vfs.grep("hello", path="/notes")
    assert hits == [
        ("/notes/a.txt", 1, "hello world"),
        ("/notes/a.txt", 3, "hello dsa"),
        ("/notes/sub/b.txt", 3, "hello nested"),
    ]
