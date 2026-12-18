import pytest

from minifs.fs.errors import AlreadyExistsError, NotFoundError, SymlinkLoopError
from minifs.fs.inode import InodeType
from minifs.fs.vfs import VirtualFileSystem


def test_ln_s_file_and_directory_resolution() -> None:
    vfs = VirtualFileSystem()
    vfs.mkdir("/docs")
    vfs.write("/docs/readme.txt", "v1")

    # Symlink to file (relative target resolved against link's parent)
    link_inode = vfs.ln_s("readme.txt", "/docs/latest")
    assert link_inode.inode_type is InodeType.SYMLINK
    assert vfs.cat("/docs/latest") == "v1"

    # Writing through symlink updates the target file
    vfs.write("/docs/latest", "v2")
    assert vfs.cat("/docs/readme.txt") == "v2"

    # Symlink to directory
    vfs.ln_s("/docs", "/dlink")
    assert vfs.ls("/dlink") == ["latest", "readme.txt"]
    assert vfs.cd("/dlink") == "/docs"

    with pytest.raises(AlreadyExistsError):
        vfs.ln_s("/docs", "/dlink")


def test_dangling_symlink_allowed_on_create_and_enoent_on_follow() -> None:
    vfs = VirtualFileSystem()
    vfs.ln_s("/does/not/exist.txt", "/broken")
    assert "broken" in vfs.ls("/")

    with pytest.raises(NotFoundError):
        vfs.cat("/broken")
    with pytest.raises(NotFoundError):
        vfs.write("/broken", "nope")


def test_circular_symlink_raises_eloop_with_cycle_path() -> None:
    vfs = VirtualFileSystem()
    vfs.ln_s("/b", "/a")
    vfs.ln_s("/c", "/b")
    vfs.ln_s("/a", "/c")

    with pytest.raises(SymlinkLoopError, match=r"/a -> /b -> /c -> /a"):
        vfs.cat("/a")

    with pytest.raises(SymlinkLoopError, match=r"/a -> /b -> /c -> /a"):
        vfs.cd("/a")


def test_rm_symlink_preserves_target_and_undo_restores_graph_edge() -> None:
    vfs = VirtualFileSystem()
    vfs.write("/real.txt", "keep me")
    vfs.ln_s("/real.txt", "/alias")
    assert vfs.cat("/alias") == "keep me"

    vfs.rm("/alias")
    assert vfs.cat("/real.txt") == "keep me"
    with pytest.raises(NotFoundError):
        vfs.cat("/alias")

    assert vfs.undo() == "/alias"
    assert vfs.cat("/alias") == "keep me"
