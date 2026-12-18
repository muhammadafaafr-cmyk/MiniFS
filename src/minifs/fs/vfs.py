"""VirtualFileSystem engine composing MiniFS's from-scratch core data structures."""

from __future__ import annotations

from dataclasses import dataclass

from minifs.core.hashmap import HashMap
from minifs.core.linked_list import LRUCache
from minifs.core.stack import Stack
from minifs.core.tree import TreeNode
from minifs.fs.errors import (
    AlreadyExistsError,
    DirectoryNotEmptyError,
    InvalidOperationError,
    IsADirectoryError,
    NotADirectoryError,
    NotFoundError,
)
from minifs.fs.inode import Inode, InodeType


@dataclass
class _UndoRecord:
    """Atomic snapshot of a deleted node/subtree stored on the Undo Stack."""

    parent_path: str
    root_node: TreeNode
    entries: list[tuple[TreeNode, Inode]]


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
        self._cache: LRUCache[int, str] = LRUCache(capacity=cache_capacity)
        self._cd_history: Stack[str] = Stack()
        self._undo_stack: Stack[_UndoRecord] = Stack()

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

    def _collect_subtree(self, node: TreeNode) -> list[tuple[TreeNode, Inode]]:
        collected: list[tuple[TreeNode, Inode]] = []
        stack: Stack[TreeNode] = Stack()
        stack.push(node)
        while not stack.is_empty():
            curr = stack.pop()
            collected.append((curr, self._get_inode(curr)))
            for child in curr.list_children():
                stack.push(child)
        return collected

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

    def write(self, path: str, text: str) -> Inode:
        abs_path = self.normalize_path(path)
        parent, name = self._resolve_parent(abs_path)
        existing = parent.get_child(name)
        if existing is not None:
            inode = self._get_inode(existing)
            if inode.inode_type is InodeType.DIR:
                raise IsADirectoryError(f"'{abs_path}' is a directory")
            inode.content = text
            inode.size = len(text.encode("utf-8"))
            inode.mtime = self._tick()
            self._cache.put(inode.inode_id, text)
            return inode

        inode = self._alloc_inode(InodeType.FILE, content=text)
        node = TreeNode(name=name, inode_id=inode.inode_id)
        parent.add_child(node)
        self._node_by_inode.put(inode.inode_id, node)
        self._cache.put(inode.inode_id, text)
        return inode

    def cat(self, path: str) -> str:
        abs_path = self.normalize_path(path)
        node = self._walk(abs_path)
        inode = self._get_inode(node)
        if inode.inode_type is InodeType.DIR:
            raise IsADirectoryError(f"'{abs_path}' is a directory")
        cached = self._cache.get(inode.inode_id)
        if cached is not None:
            return cached
        self._cache.put(inode.inode_id, inode.content)
        return inode.content

    def ls(self, path: str = ".") -> list[str]:
        abs_path = self.normalize_path(path)
        node = self._walk(abs_path)
        inode = self._get_inode(node)
        if inode.inode_type is not InodeType.DIR:
            return [node.name]
        return sorted(child.name for child in node.list_children())

    def cd(self, path: str) -> str:
        if path == "-":
            if self._cd_history.is_empty():
                raise InvalidOperationError("No previous directory in history")
            prev_path = self._cd_history.pop()
            target = self._walk(prev_path)
            if self._get_inode(target).inode_type is not InodeType.DIR:
                raise NotADirectoryError(f"'{prev_path}' is not a directory")
            self._cwd = target
            return self._cwd.full_path()

        abs_path = self.normalize_path(path)
        node = self._walk(abs_path)
        inode = self._get_inode(node)
        if inode.inode_type is not InodeType.DIR:
            raise NotADirectoryError(f"'{abs_path}' is not a directory")
        old_path = self._cwd.full_path()
        if old_path != node.full_path():
            self._cd_history.push(old_path)
        self._cwd = node
        return self._cwd.full_path()

    def rm(self, path: str, recursive: bool = False) -> None:
        abs_path = self.normalize_path(path)
        if abs_path == "/":
            raise InvalidOperationError("Cannot remove root directory '/'")

        parent, name = self._resolve_parent(abs_path)
        target = parent.get_child(name)
        if target is None:
            raise NotFoundError(f"No such file or directory: '{abs_path}'")

        inode = self._get_inode(target)
        if inode.inode_type is InodeType.DIR and not target.is_empty() and not recursive:
            raise DirectoryNotEmptyError(f"Directory '{abs_path}' is not empty (use rm -r)")

        entries = self._collect_subtree(target)
        removed_ids = {entry_inode.inode_id for _, entry_inode in entries}

        parent_path = parent.full_path()
        parent.remove_child(name)

        for _, entry_inode in entries:
            self._inodes.delete(entry_inode.inode_id)
            self._node_by_inode.delete(entry_inode.inode_id)
            self._cache.invalidate(entry_inode.inode_id)

        if self._cwd.inode_id in removed_ids:
            self._cwd = parent

        self._undo_stack.push(
            _UndoRecord(parent_path=parent_path, root_node=target, entries=entries)
        )

    def undo(self) -> str:
        if self._undo_stack.is_empty():
            raise InvalidOperationError("Nothing to undo")

        record = self._undo_stack.peek()
        parent = self._walk(record.parent_path)
        if self._get_inode(parent).inode_type is not InodeType.DIR:
            raise NotADirectoryError(f"Restore parent '{record.parent_path}' is not a directory")
        if parent.get_child(record.root_node.name) is not None:
            restored = (
                f"/{record.root_node.name}"
                if record.parent_path == "/"
                else f"{record.parent_path}/{record.root_node.name}"
            )
            raise AlreadyExistsError(
                f"Cannot undo: '{restored}' already exists (refusing to overwrite)"
            )

        self._undo_stack.pop()
        parent.add_child(record.root_node)
        for node, inode in record.entries:
            self._inodes.put(inode.inode_id, inode)
            self._node_by_inode.put(inode.inode_id, node)
        return record.root_node.full_path()

    def stats(self) -> dict[str, object]:
        files = 0
        dirs = 0
        symlinks = 0
        for inode in self._inodes.values():
            if inode.inode_type is InodeType.FILE:
                files += 1
            elif inode.inode_type is InodeType.DIR:
                dirs += 1
            else:
                symlinks += 1

        cached_paths: list[str] = []
        for inode_id in self._cache.order():
            node = self._node_by_inode.get(inode_id)
            cached_paths.append(node.full_path() if node is not None else f"inode:{inode_id}")

        return {
            "total_inodes": len(self._inodes),
            "files": files,
            "dirs": dirs,
            "symlinks": symlinks,
            "undo_depth": len(self._undo_stack),
            "cd_history_depth": len(self._cd_history),
            "cache_capacity": self._cache.capacity,
            "cache_size": len(self._cache),
            "cache_hits": self._cache.hits,
            "cache_misses": self._cache.misses,
            "cache_evictions": self._cache.evictions,
            "cache_mru_to_lru": cached_paths,
        }
