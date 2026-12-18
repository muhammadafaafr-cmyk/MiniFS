"""From-scratch N-ary TreeNode for the filesystem namespace hierarchy."""

from __future__ import annotations

from minifs.core.hashmap import HashMap


class TreeNode:
    """Node in the N-ary directory/file tree with O(1) HashMap child lookup."""

    def __init__(self, name: str, inode_id: int, parent: TreeNode | None = None) -> None:
        self.name = name
        self.inode_id = inode_id
        self.parent = parent
        self.children: HashMap[str, TreeNode] = HashMap(initial_capacity=8)

    def add_child(self, node: TreeNode) -> None:
        if self.children.contains(node.name):
            raise ValueError(f"Child '{node.name}' already exists under '{self.full_path()}'")
        node.parent = self
        self.children.put(node.name, node)

    def get_child(self, name: str) -> TreeNode | None:
        return self.children.get(name)

    def remove_child(self, name: str) -> TreeNode:
        removed = self.children.delete(name)
        removed.parent = None
        return removed

    def list_children(self) -> list[TreeNode]:
        return self.children.values()

    def is_empty(self) -> bool:
        return len(self.children) == 0

    def full_path(self) -> str:
        if self.parent is None:
            return "/"
        parts: list[str] = []
        curr: TreeNode | None = self
        while curr is not None and curr.parent is not None:
            parts.append(curr.name)
            curr = curr.parent
        parts.reverse()
        return "/" + "/".join(parts)
