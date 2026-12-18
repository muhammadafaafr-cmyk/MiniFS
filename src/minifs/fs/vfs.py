"""VirtualFileSystem engine composing MiniFS's from-scratch core data structures."""

from __future__ import annotations

from minifs.core.hashmap import HashMap
from minifs.core.tree import TreeNode
from minifs.fs.errors import (
    AlreadyExistsError,
    InvalidOperationError,
    IsADirectoryError,
    NotADirectoryError,
    NotFoundError,
)
from minifs.fs.inode import Inode, InodeType


class VirtualFileSystem:
    """In-memory Linux-style Virtual File System."""

    def __init__(self, cache_capacity: int = 4) -> None:
        if cache_capacity < 1:
            raise InvalidOperationError("cache_capacity must be >= 1")
        self._cache_capacity = cache_capacity
        self._next_inode_id = 1
        self._clock = 0

        self._inodes: HashMap[int, Inode] = HashMap(initial_capacity=32)
        self._node_by_inode: HashMap[int, TreeNode] = HashMap(initial_capacity=32)

        root_inode = self._alloc_inode(InodeType.DIR)
        self._root = TreeNode(name="/", inode_id=root_inode.inode_id)
        self._node_by_inode.put(root_inode.inode_id, self._root)
        self._cwd: TreeNode = self._root

    def _tick(self) -> int:
        self._clock += 1
        return self._clock

    def _alloc_inode(
        self,
        inode_type: InodeType,
        content: str = "",
        target: str | None = None,
    ) -> Inode:
        inode_id = self._next_inode_id
        self._next_inode_id += 1
        inode = Inode(
            inode_id=inode_id,
            inode_type=inode_type,
            content=content,
            size=len(content.encode("utf-8")),
            target=target,
            mtime=self._tick(),
        )
        self._inodes.put(inode_id, inode)
        return inode

    def _get_inode(self, node: TreeNode) -> Inode:
        inode = self._inodes.get(node.inode_id)
        if inode is None:
            raise NotFoundError(f"Inode {node.inode_id} missing for '{node.full_path()}'")
        return inode

    def normalize_path(self, path: str) -> str:
        """Resolve '.', '..', redundant slashes, and relative paths into canonical POSIX form."""
        if not path:
            raise InvalidOperationError("Path cannot be empty")
        raw = path if path.startswith("/") else f"{self._cwd.full_path()}/{path}"
        parts: list[str] = []
        for segment in raw.split("/"):
            if not segment or segment == ".":
                continue
            if segment == "..":
                if parts:
                    parts.pop()
            else:
                parts.append(segment)
        return "/" + "/".join(parts)

    def _walk(self, abs_path: str) -> TreeNode:
        """Walk the N-ary tree to an exact normalized path without following terminal symlinks."""
        if abs_path == "/":
            return self._root
        curr = self._root
        for segment in abs_path.strip("/").split("/"):
            curr_inode = self._get_inode(curr)
            if curr_inode.inode_type is not InodeType.DIR:
                raise NotADirectoryError(f"'{curr.full_path()}' is not a directory")
            nxt = curr.get_child(segment)
            if nxt is None:
                raise NotFoundError(f"No such file or directory: '{abs_path}'")
            curr = nxt
        return curr

    def _resolve_parent(self, abs_path: str) -> tuple[TreeNode, str]:
        if abs_path == "/":
            raise InvalidOperationError("Cannot perform this operation on root '/'")
        parent_path, _, name = abs_path.rpartition("/")
        parent_node = self._walk(parent_path or "/")
        parent_inode = self._get_inode(parent_node)
        if parent_inode.inode_type is not InodeType.DIR:
            raise NotADirectoryError(f"'{parent_node.full_path()}' is not a directory")
        return parent_node, name

    def pwd(self) -> str:
        return self._cwd.full_path()

    def mkdir(self, path: str, parents: bool = False) -> Inode:
        abs_path = self.normalize_path(path)
        if abs_path == "/":
            raise InvalidOperationError("Root directory '/' already exists")

        if parents:
            curr = self._root
            last_inode = self._get_inode(self._root)
            for segment in abs_path.strip("/").split("/"):
                existing = curr.get_child(segment)
                if existing is not None:
                    existing_inode = self._get_inode(existing)
                    if existing_inode.inode_type is not InodeType.DIR:
                        raise NotADirectoryError(f"'{existing.full_path()}' is not a directory")
                    curr = existing
                    last_inode = existing_inode
                else:
                    inode = self._alloc_inode(InodeType.DIR)
                    node = TreeNode(name=segment, inode_id=inode.inode_id)
                    curr.add_child(node)
                    self._node_by_inode.put(inode.inode_id, node)
                    curr = node
                    last_inode = inode
            return last_inode

        parent, name = self._resolve_parent(abs_path)
        if parent.get_child(name) is not None:
            raise AlreadyExistsError(f"'{abs_path}' already exists")
        inode = self._alloc_inode(InodeType.DIR)
        node = TreeNode(name=name, inode_id=inode.inode_id)
        parent.add_child(node)
        self._node_by_inode.put(inode.inode_id, node)
        return inode

    def touch(self, path: str) -> Inode:
        abs_path = self.normalize_path(path)
        parent, name = self._resolve_parent(abs_path)
        existing = parent.get_child(name)
        if existing is not None:
            inode = self._get_inode(existing)
            if inode.inode_type is InodeType.DIR:
                raise IsADirectoryError(f"'{abs_path}' is a directory")
            inode.mtime = self._tick()
            return inode

        inode = self._alloc_inode(InodeType.FILE)
        node = TreeNode(name=name, inode_id=inode.inode_id)
        parent.add_child(node)
        self._node_by_inode.put(inode.inode_id, node)
        return inode

    def ls(self, path: str = ".") -> list[str]:
        abs_path = self.normalize_path(path)
        node = self._walk(abs_path)
        inode = self._get_inode(node)
        if inode.inode_type is not InodeType.DIR:
            return [node.name]
        return sorted(child.name for child in node.list_children())

    def cd(self, path: str) -> str:
        abs_path = self.normalize_path(path)
        node = self._walk(abs_path)
        inode = self._get_inode(node)
        if inode.inode_type is not InodeType.DIR:
            raise NotADirectoryError(f"'{abs_path}' is not a directory")
        self._cwd = node
        return self._cwd.full_path()
