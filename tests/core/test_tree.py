import pytest

from minifs.core.tree import TreeNode


def test_tree_root_and_full_path() -> None:
    root = TreeNode(name="/", inode_id=1)
    assert root.full_path() == "/"
    assert root.is_empty()

    home = TreeNode(name="home", inode_id=2)
    user = TreeNode(name="afaaf", inode_id=3)
    notes = TreeNode(name="notes.txt", inode_id=4)

    root.add_child(home)
    home.add_child(user)
    user.add_child(notes)

    assert home.parent is root
    assert home.full_path() == "/home"
    assert user.full_path() == "/home/afaaf"
    assert notes.full_path() == "/home/afaaf/notes.txt"
    assert not root.is_empty()


def test_tree_add_duplicate_and_remove_child() -> None:
    root = TreeNode(name="/", inode_id=1)
    docs = TreeNode(name="docs", inode_id=2)
    root.add_child(docs)

    with pytest.raises(ValueError, match="already exists"):
        root.add_child(TreeNode(name="docs", inode_id=3))

    assert root.get_child("docs") is docs
    assert root.get_child("missing") is None

    removed = root.remove_child("docs")
    assert removed is docs
    assert removed.parent is None
    assert root.is_empty()

    with pytest.raises(KeyError):
        root.remove_child("docs")


def test_list_children_returns_all_direct_children() -> None:
    root = TreeNode(name="/", inode_id=1)
    for idx, name in enumerate(["zeta", "alpha", "mid"], start=2):
        root.add_child(TreeNode(name=name, inode_id=idx))

    names = sorted(child.name for child in root.list_children())
    assert names == ["alpha", "mid", "zeta"]
