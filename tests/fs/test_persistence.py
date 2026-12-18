from pathlib import Path

import pytest

from minifs.fs.errors import InvalidOperationError, SymlinkLoopError
from minifs.fs.persistence import load_snapshot, save_snapshot
from minifs.fs.vfs import VirtualFileSystem


def test_save_and_load_preserves_tree_inodes_trie_symlinks_and_cwd(tmp_path: Path) -> None:
    snap = tmp_path / "nested" / "state.json"

    vfs = VirtualFileSystem(cache_capacity=3)
    vfs.mkdir("/proj/src", parents=True)
    vfs.write("/proj/src/main.py", "print('persisted')")
    vfs.write("/proj/notes.txt", "hello")
    vfs.ln_s("/proj/src/main.py", "/proj/entry")
    vfs.ln_s("/b", "/a")
    vfs.ln_s("/a", "/b")
    vfs.cd("/proj/src")

    save_snapshot(vfs, snap)
    assert snap.exists()
    assert not snap.with_suffix(".json.tmp").exists()

    reloaded = load_snapshot(snap, cache_capacity=3)
    assert reloaded.pwd() == "/proj/src"
    assert reloaded.cat("/proj/src/main.py") == "print('persisted')"
    assert reloaded.stat("/proj/src/main.py")["modified_at"] == pytest.approx(
        vfs.stat("/proj/src/main.py")["modified_at"]
    )
    assert reloaded.cat("/proj/entry") == "print('persisted')"
    assert reloaded.autocomplete("ma") == ["/proj/src/main.py"]
    assert reloaded.du("/proj", top=1, by="size")[0][0] == "/proj/src/main.py"

    # Symlink cycle graph must also be restored
    with pytest.raises(SymlinkLoopError, match=r"/a -> /b -> /a"):
        reloaded.cat("/a")

    # Creating new files after reload must not collide with restored inode IDs
    new_inode = reloaded.write("/proj/new.txt", "fresh")
    assert new_inode.inode_id != reloaded.stat("/proj/src/main.py")["inode_id"]


def test_load_missing_returns_empty_and_corrupt_raises(tmp_path: Path) -> None:
    missing = tmp_path / "does_not_exist.json"
    vfs = load_snapshot(missing, cache_capacity=4)
    assert vfs.pwd() == "/"
    assert vfs.ls("/") == []

    corrupt = tmp_path / "corrupt.json"
    corrupt.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(InvalidOperationError, match="Corrupt snapshot"):
        load_snapshot(corrupt)


def test_vfs_reset_clears_all_indexes() -> None:
    vfs = VirtualFileSystem()
    vfs.mkdir("/docs")
    vfs.write("/docs/a.txt", "data")
    vfs.ln_s("/docs/a.txt", "/alias")
    vfs.cd("/docs")

    vfs.reset()
    assert vfs.pwd() == "/"
    assert vfs.ls("/") == []
    assert vfs.autocomplete("") == []
    assert vfs.stats()["total_inodes"] == 1
    assert vfs.stats()["undo_depth"] == 0
