from minifs.core.trie import PrefixTrie


def test_trie_insert_and_prefix_search() -> None:
    trie = PrefixTrie()
    trie.insert("main.py", 2)
    trie.insert("makefile", 3)
    trie.insert("notes.txt", 4)

    matches = sorted(trie.search_prefix("ma"))
    assert matches == [("main.py", [2]), ("makefile", [3])]
    assert trie.search_prefix("zzz") == []

    all_matches = sorted(trie.search_prefix(""))
    assert [w for w, _ in all_matches] == ["main.py", "makefile", "notes.txt"]


def test_trie_duplicate_filenames_and_branch_pruning() -> None:
    trie = PrefixTrie()
    trie.insert("main.py", 2)
    trie.insert("main.py", 5)

    assert trie.search_prefix("main") == [("main.py", [2, 5])]

    # Deleting inode 2 must keep inode 5 intact
    assert trie.delete("main.py", 2) is True
    assert trie.search_prefix("main") == [("main.py", [5])]

    # Deleting missing inode returns False
    assert trie.delete("main.py", 999) is False

    # Deleting last inode prunes the dead branch cleanly
    assert trie.delete("main.py", 5) is True
    assert trie.search_prefix("m") == []
    assert len(trie.root.children) == 0
