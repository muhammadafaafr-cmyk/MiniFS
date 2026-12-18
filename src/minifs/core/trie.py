"""From-scratch Prefix Trie with HashMap character edges and multi-inode tracking."""

from __future__ import annotations

from minifs.core.hashmap import HashMap


class TrieNode:
    """Single character node in the Prefix Trie."""

    def __init__(self) -> None:
        self.children: HashMap[str, TrieNode] = HashMap(initial_capacity=4)
        self.inode_ids: list[int] = []


class PrefixTrie:
    """Prefix Trie mapping filenames to lists of inode IDs for O(L + M) autocomplete."""

    def __init__(self) -> None:
        self.root = TrieNode()

    def insert(self, word: str, inode_id: int) -> None:
        node = self.root
        for ch in word:
            nxt = node.children.get(ch)
            if nxt is None:
                nxt = TrieNode()
                node.children.put(ch, nxt)
            node = nxt
        if inode_id not in node.inode_ids:
            node.inode_ids.append(inode_id)

    def delete(self, word: str, inode_id: int) -> bool:
        path: list[tuple[TrieNode, str, TrieNode]] = []
        node = self.root
        for ch in word:
            nxt = node.children.get(ch)
            if nxt is None:
                return False
            path.append((node, ch, nxt))
            node = nxt

        if inode_id not in node.inode_ids:
            return False
        node.inode_ids.remove(inode_id)

        # Prune dead branches bottom-up when a node has no remaining inodes or children
        for parent, ch, child in reversed(path):
            if not child.inode_ids and len(child.children) == 0:
                parent.children.delete(ch)
            else:
                break
        return True

    def search_prefix(self, prefix: str) -> list[tuple[str, list[int]]]:
        node = self.root
        for ch in prefix:
            nxt = node.children.get(ch)
            if nxt is None:
                return []
            node = nxt

        results: list[tuple[str, list[int]]] = []
        self._collect(node, prefix, results)
        return results

    def _collect(
        self,
        node: TrieNode,
        current_word: str,
        results: list[tuple[str, list[int]]],
    ) -> None:
        if node.inode_ids:
            results.append((current_word, list(node.inode_ids)))
        for ch, child in sorted(node.children.items(), key=lambda pair: pair[0]):
            self._collect(child, current_word + ch, results)
