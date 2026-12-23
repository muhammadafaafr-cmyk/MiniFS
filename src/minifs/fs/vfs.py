"""VirtualFileSystem engine composing MiniFS's from-scratch core data structures."""

from __future__ import annotations

import time
from dataclasses import dataclass
from fnmatch import fnmatch

from minifs.core.graph import DirectedGraph
from minifs.core.hashmap import HashMap
from minifs.core.heap import MaxHeap
from minifs.core.linked_list import LRUCache
from minifs.core.queue import Queue
from minifs.core.stack import Stack
from minifs.core.tree import TreeNode
from minifs.core.trie import PrefixTrie
from minifs.fs.errors import (
    AlreadyExistsError,
    DirectoryNotEmptyError,
    InvalidOperationError,
    IsADirectoryError,
    NotADirectoryError,
    NotFoundError,
    SymlinkLoopError,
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
        self.reset()

    def reset(self) -> None:
        """Clear all state and reinitialize a clean empty filesystem rooted at '/'."""
        self._next_inode_id = 1
        self._clock = 0

        self._inodes: HashMap[int, Inode] = HashMap(initial_capacity=32)
        self._node_by_inode: HashMap[int, TreeNode] = HashMap(initial_capacity=32)
        self._cache: LRUCache[int, str] = LRUCache(capacity=self._cache_capacity)
        self._cd_history: Stack[str] = Stack()
        self._undo_stack: Stack[_UndoRecord] = Stack()
        self._symlink_graph: DirectedGraph = DirectedGraph()
        self._trie: PrefixTrie = PrefixTrie()

        root_inode = self._alloc_inode(InodeType.DIR)
        self._root = TreeNode(name="/", inode_id=root_inode.inode_id)
        self._node_by_inode.put(root_inode.inode_id, self._root)
        self._cwd: TreeNode = self._root

    def to_snapshot(self) -> dict[str, object]:
        """Serialize the filesystem tree, inodes, clock, and cwd into a plain JSON-safe dict."""

        def _dump_node(node: TreeNode) -> dict[str, object]:
            inode = self._get_inode(node)
            return {
                "name": node.name,
                "inode_id": inode.inode_id,
                "type": inode.inode_type.value,
                "content": inode.content,
                "target": inode.target,
                "mtime": inode.mtime,
                "modified_at": inode.modified_at,
                "children": [
                    _dump_node(child)
                    for child in sorted(node.list_children(), key=lambda c: c.name)
                ],
            }

        return {
            "version": 1,
            "next_inode_id": self._next_inode_id,
            "clock": self._clock,
            "cwd": self._cwd.full_path(),
            "root": _dump_node(self._root),
        }

    @classmethod
    def from_snapshot(
        cls,
        data: dict[str, object],
        cache_capacity: int = 4,
    ) -> VirtualFileSystem:
        """Reconstruct a VirtualFileSystem and rebuild all in-memory indexes from a snapshot."""
        vfs = cls(cache_capacity=cache_capacity)
        vfs._inodes.clear()
        vfs._node_by_inode.clear()
        vfs._symlink_graph = DirectedGraph()
        vfs._trie = PrefixTrie()

        root_raw = data.get("root")
        if not isinstance(root_raw, dict):
            raise InvalidOperationError("Corrupt snapshot: missing 'root' object")

        max_inode_id = 0

        def _restore_node(raw: dict[str, object], parent: TreeNode | None) -> TreeNode:
            nonlocal max_inode_id
            inode_id = int(raw["inode_id"])  # type: ignore[arg-type]
            max_inode_id = max(max_inode_id, inode_id)
            inode_type = InodeType(str(raw["type"]))
            content = str(raw.get("content", ""))
            raw_target = raw.get("target")
            target = str(raw_target) if raw_target is not None else None
            mtime = int(raw.get("mtime", 0))  # type: ignore[arg-type]
            raw_mod = raw.get("modified_at")
            modified_at = float(raw_mod) if raw_mod is not None else time.time()

            inode = Inode(
                inode_id=inode_id,
                inode_type=inode_type,
                content=content,
                size=len(content.encode("utf-8")),
                target=target,
                mtime=mtime,
                modified_at=modified_at,
            )
            vfs._inodes.put(inode_id, inode)

            name = str(raw["name"])
            node = TreeNode(name=name, inode_id=inode_id)
            if parent is not None:
                parent.add_child(node)
                vfs._trie.insert(name, inode_id)
            vfs._node_by_inode.put(inode_id, node)

            if inode_type is InodeType.SYMLINK and target is not None:
                vfs._symlink_graph.add_edge(node.full_path(), target)

            children_raw = raw.get("children", [])
            if isinstance(children_raw, list):
                for child_raw in children_raw:
                    if isinstance(child_raw, dict):
                        _restore_node(child_raw, node)
            return node

        try:
            vfs._root = _restore_node(root_raw, None)
            vfs._next_inode_id = max(
                int(data.get("next_inode_id", max_inode_id + 1)),  # type: ignore[arg-type]
                max_inode_id + 1,
            )
            vfs._clock = int(data.get("clock", 0))  # type: ignore[arg-type]
            cwd_path = str(data.get("cwd", "/"))
            try:
                cwd_node = vfs._walk(cwd_path)
                vfs._cwd = (
                    cwd_node
                    if vfs._get_inode(cwd_node).inode_type is InodeType.DIR
                    else vfs._root
                )
            except Exception:
                vfs._cwd = vfs._root
        except InvalidOperationError:
            raise
        except Exception as exc:
            raise InvalidOperationError(f"Corrupt snapshot: {exc}") from exc

        return vfs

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
            modified_at=time.time(),
        )
        self._inodes.put(inode_id, inode)
        return inode

    def _get_inode(self, node: TreeNode) -> Inode:
        inode = self._inodes.get(node.inode_id)
        if inode is None:
            raise NotFoundError(f"Inode {node.inode_id} missing for '{node.full_path()}'")
        return inode

    def _normalize_from_base(self, base: str, path: str) -> str:
        if not path:
            raise InvalidOperationError("Path cannot be empty")
        raw = path if path.startswith("/") else f"{base}/{path}"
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

    def normalize_path(self, path: str) -> str:
        """Resolve '.', '..', redundant slashes, and relative paths into canonical POSIX form."""
        return self._normalize_from_base(self._cwd.full_path(), path)

    def _resolve_terminal(self, node: TreeNode) -> TreeNode:
        """Follow terminal symlink chains via DirectedGraph DFS, raising ELOOP on cycles."""
        inode = self._get_inode(node)
        if inode.inode_type is not InodeType.SYMLINK:
            return node
        final_target, cycle = self._symlink_graph.resolve_chain(node.full_path())
        if cycle is not None:
            raise SymlinkLoopError(" -> ".join(cycle))
        return self._walk(final_target)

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
                    self._trie.insert(node.name, inode.inode_id)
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
        self._trie.insert(node.name, inode.inode_id)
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
            inode.modified_at = time.time()
            return inode

        inode = self._alloc_inode(InodeType.FILE)
        node = TreeNode(name=name, inode_id=inode.inode_id)
        parent.add_child(node)
        self._node_by_inode.put(inode.inode_id, node)
        self._trie.insert(node.name, inode.inode_id)
        return inode

    def write(self, path: str, text: str) -> Inode:
        abs_path = self.normalize_path(path)
        parent, name = self._resolve_parent(abs_path)
        existing = parent.get_child(name)
        if existing is not None:
            target_node = self._resolve_terminal(existing)
            inode = self._get_inode(target_node)
            if inode.inode_type is InodeType.DIR:
                raise IsADirectoryError(f"'{target_node.full_path()}' is a directory")
            inode.content = text
            inode.size = len(text.encode("utf-8"))
            inode.mtime = self._tick()
            inode.modified_at = time.time()
            self._cache.put(inode.inode_id, text)
            return inode

        inode = self._alloc_inode(InodeType.FILE, content=text)
        node = TreeNode(name=name, inode_id=inode.inode_id)
        parent.add_child(node)
        self._node_by_inode.put(inode.inode_id, node)
        self._trie.insert(node.name, inode.inode_id)
        self._cache.put(inode.inode_id, text)
        return inode

    def cat(self, path: str) -> str:
        abs_path = self.normalize_path(path)
        node = self._resolve_terminal(self._walk(abs_path))
        inode = self._get_inode(node)
        if inode.inode_type is InodeType.DIR:
            raise IsADirectoryError(f"'{node.full_path()}' is a directory")
        cached = self._cache.get(inode.inode_id)
        if cached is not None:
            return cached
        self._cache.put(inode.inode_id, inode.content)
        return inode.content

    def ln_s(self, target: str, link_path: str) -> Inode:
        """Create a symbolic link at `link_path` pointing to `target` (allows dangling/cyclic)."""
        abs_link = self.normalize_path(link_path)
        parent, name = self._resolve_parent(abs_link)
        if parent.get_child(name) is not None:
            raise AlreadyExistsError(f"'{abs_link}' already exists")
        abs_target = self._normalize_from_base(parent.full_path(), target)
        inode = self._alloc_inode(InodeType.SYMLINK, target=abs_target)
        node = TreeNode(name=name, inode_id=inode.inode_id)
        parent.add_child(node)
        self._node_by_inode.put(inode.inode_id, node)
        self._trie.insert(node.name, inode.inode_id)
        self._symlink_graph.add_edge(abs_link, abs_target)
        return inode

    def ls(self, path: str = ".") -> list[str]:
        abs_path = self.normalize_path(path)
        node = self._resolve_terminal(self._walk(abs_path))
        inode = self._get_inode(node)
        if inode.inode_type is not InodeType.DIR:
            return [node.name]
        return sorted(child.name for child in node.list_children())

    def ls_detailed(self, path: str = ".") -> list[tuple[str, Inode]]:
        abs_path = self.normalize_path(path)
        node = self._resolve_terminal(self._walk(abs_path))
        inode = self._get_inode(node)
        if inode.inode_type is not InodeType.DIR:
            return [(node.name, inode)]
        children = sorted(node.list_children(), key=lambda c: c.name)
        return [(child.name, self._get_inode(child)) for child in children]

    def cd(self, path: str) -> str:
        if path == "-":
            if self._cd_history.is_empty():
                raise InvalidOperationError("No previous directory in history")
            prev_path = self._cd_history.pop()
            target = self._resolve_terminal(self._walk(prev_path))
            if self._get_inode(target).inode_type is not InodeType.DIR:
                raise NotADirectoryError(f"'{prev_path}' is not a directory")
            self._cwd = target
            return self._cwd.full_path()

        abs_path = self.normalize_path(path)
        node = self._resolve_terminal(self._walk(abs_path))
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
        symlink_paths = [
            entry_node.full_path()
            for entry_node, entry_inode in entries
            if entry_inode.inode_type is InodeType.SYMLINK
        ]

        parent_path = parent.full_path()
        parent.remove_child(name)

        for sym_path in symlink_paths:
            self._symlink_graph.remove_node(sym_path)

        for entry_node, entry_inode in entries:
            self._inodes.delete(entry_inode.inode_id)
            self._node_by_inode.delete(entry_inode.inode_id)
            self._trie.delete(entry_node.name, entry_inode.inode_id)
            self._cache.invalidate(entry_inode.inode_id)

        if self._cwd.inode_id in removed_ids:
            self._cwd = parent

        self._undo_stack.push(
            _UndoRecord(parent_path=parent_path, root_node=target, entries=entries)
        )

    def peek_undo(self) -> dict[str, object] | None:
        """Return metadata about the top restorable Undo Stack entry, or None if empty."""
        if self._undo_stack.is_empty():
            return None

        record = self._undo_stack.peek()
        restored_path = (
            f"/{record.root_node.name}"
            if record.parent_path == "/"
            else f"{record.parent_path}/{record.root_node.name}"
        )
        root_inode = next(
            e_inode for e_node, e_inode in record.entries if e_node is record.root_node
        )
        return {
            "path": restored_path,
            "parent_path": record.parent_path,
            "name": record.root_node.name,
            "type": root_inode.inode_type.value,
            "item_count": len(record.entries),
            "total_size": sum(
                e_inode.size
                for _, e_inode in record.entries
                if e_inode.inode_type is InodeType.FILE
            ),
        }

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
            self._trie.insert(node.name, inode.inode_id)
            if inode.inode_type is InodeType.SYMLINK and inode.target is not None:
                self._symlink_graph.add_edge(node.full_path(), inode.target)
        return record.root_node.full_path()

    def find(self, pattern: str, path: str = ".") -> list[str]:
        """Level-order BFS traversal using custom FIFO Queue matching substring or glob."""
        abs_path = self.normalize_path(path)
        start = self._resolve_terminal(self._walk(abs_path))
        is_glob = any(ch in pattern for ch in ("*", "?", "["))

        matches: list[str] = []
        queue: Queue[TreeNode] = Queue()
        queue.enqueue(start)

        while not queue.is_empty():
            curr = queue.dequeue()
            if curr is not start:
                matched = fnmatch(curr.name, pattern) if is_glob else (pattern in curr.name)
                if matched:
                    matches.append(curr.full_path())

            if self._get_inode(curr).inode_type is InodeType.DIR:
                for child in sorted(curr.list_children(), key=lambda c: c.name):
                    queue.enqueue(child)
        return matches

    def autocomplete(self, prefix: str) -> list[str]:
        """Prefix search via global PrefixTrie returning sorted full paths."""
        paths: list[str] = []
        for _, inode_ids in self._trie.search_prefix(prefix):
            for inode_id in inode_ids:
                node = self._node_by_inode.get(inode_id)
                if node is not None:
                    paths.append(node.full_path())
        return sorted(paths)

    def du(self, path: str = "/", top: int = 5, by: str = "size") -> list[tuple[str, int, int]]:
        """Rank top-K files under `path` by 'size' or 'mtime' using custom Binary MaxHeap."""
        if by not in ("size", "mtime"):
            raise InvalidOperationError("du --by must be 'size' or 'mtime'")
        if top < 0:
            raise InvalidOperationError("du --top must be >= 0")

        abs_path = self.normalize_path(path)
        start = self._resolve_terminal(self._walk(abs_path))

        key_fn = (lambda item: (item[1], item[2])) if by == "size" else (lambda item: item[2])
        heap: MaxHeap[tuple[str, int, int]] = MaxHeap(key=key_fn)

        queue: Queue[TreeNode] = Queue()
        queue.enqueue(start)
        while not queue.is_empty():
            curr = queue.dequeue()
            inode = self._get_inode(curr)
            if inode.inode_type is InodeType.FILE:
                heap.push((curr.full_path(), inode.size, inode.mtime))
            elif inode.inode_type is InodeType.DIR:
                for child in curr.list_children():
                    queue.enqueue(child)

        return heap.top_k(top)

    def append(self, path: str, text: str) -> Inode:
        """Append text (with newline separator if non-empty) to a file, creating if missing."""
        abs_path = self.normalize_path(path)
        parent, name = self._resolve_parent(abs_path)
        existing = parent.get_child(name)
        if existing is None:
            return self.write(abs_path, text)
        target_node = self._resolve_terminal(existing)
        inode = self._get_inode(target_node)
        if inode.inode_type is InodeType.DIR:
            raise IsADirectoryError(f"'{target_node.full_path()}' is a directory")
        new_content = f"{inode.content}\n{text}" if inode.content else text
        return self.write(target_node.full_path(), new_content)

    def stat(self, path: str) -> dict[str, object]:
        """Inspect inode metadata for `path` (does not follow terminal symlinks)."""
        abs_path = self.normalize_path(path)
        node = self._walk(abs_path)
        inode = self._get_inode(node)
        return {
            "path": node.full_path(),
            "inode_id": inode.inode_id,
            "type": inode.inode_type.value,
            "size": inode.size,
            "mtime": inode.mtime,
            "modified_at": inode.modified_at,
            "target": inode.target,
            "cached": inode.inode_id in self._cache.order(),
        }

    def tree(self, path: str = ".") -> list[str]:
        """Render the N-ary directory hierarchy starting at `path`."""
        abs_path = self.normalize_path(path)
        start = self._resolve_terminal(self._walk(abs_path))
        start_inode = self._get_inode(start)
        header = start.full_path()
        if start_inode.inode_type is InodeType.DIR and not header.endswith("/"):
            header += "/"
        lines = [header]

        def _render(node: TreeNode, prefix: str) -> None:
            children = sorted(node.list_children(), key=lambda c: c.name)
            for idx, child in enumerate(children):
                is_last = idx == len(children) - 1
                branch = "└── " if is_last else "├── "
                child_inode = self._get_inode(child)
                label = child.name
                if child_inode.inode_type is InodeType.DIR:
                    label += "/"
                elif child_inode.inode_type is InodeType.SYMLINK and child_inode.target is not None:
                    label += f" -> {child_inode.target}"
                lines.append(f"{prefix}{branch}{label}")
                if child_inode.inode_type is InodeType.DIR:
                    _render(child, prefix + ("    " if is_last else "│   "))

        if start_inode.inode_type is InodeType.DIR:
            _render(start, "")
        return lines

    def _is_descendant(self, ancestor: TreeNode, candidate: TreeNode) -> bool:
        curr: TreeNode | None = candidate
        while curr is not None:
            if curr is ancestor:
                return True
            curr = curr.parent
        return False

    def mv(self, src: str, dst: str) -> str:
        """Move or rename a node, keeping Tree, PrefixTrie, and DirectedGraph synchronized."""
        abs_src = self.normalize_path(src)
        if abs_src == "/":
            raise InvalidOperationError("Cannot move root directory '/'")
        src_parent, src_name = self._resolve_parent(abs_src)
        src_node = src_parent.get_child(src_name)
        if src_node is None:
            raise NotFoundError(f"No such file or directory: '{abs_src}'")

        abs_dst = self.normalize_path(dst)
        dst_existing: TreeNode | None = None
        try:
            dst_existing = self._walk(abs_dst)
        except NotFoundError:
            dst_existing = None

        if dst_existing is not None:
            if self._get_inode(dst_existing).inode_type is InodeType.DIR:
                dst_parent = dst_existing
                new_name = src_node.name
            else:
                raise AlreadyExistsError(f"'{abs_dst}' already exists")
        else:
            dst_parent, new_name = self._resolve_parent(abs_dst)

        if self._is_descendant(src_node, dst_parent):
            raise InvalidOperationError(f"Cannot move '{abs_src}' into its own descendant")
        if dst_parent.get_child(new_name) is not None:
            target_path = (
                f"/{new_name}"
                if dst_parent is self._root
                else f"{dst_parent.full_path()}/{new_name}"
            )
            raise AlreadyExistsError(f"'{target_path}' already exists")

        # Record old symlink paths before detaching
        entries = self._collect_subtree(src_node)
        old_symlinks = [
            (entry_node, entry_node.full_path(), entry_inode.target)
            for entry_node, entry_inode in entries
            if entry_inode.inode_type is InodeType.SYMLINK and entry_inode.target is not None
        ]

        src_parent.remove_child(src_name)
        if src_name != new_name:
            self._trie.delete(src_name, src_node.inode_id)
            src_node.name = new_name
            self._trie.insert(new_name, src_node.inode_id)
        dst_parent.add_child(src_node)

        for sym_node, old_path, target in old_symlinks:
            self._symlink_graph.remove_node(old_path)
            self._symlink_graph.add_edge(sym_node.full_path(), target)

        return src_node.full_path()

    def cp(self, src: str, dst: str, recursive: bool = False) -> Inode:
        """Copy a file, symlink, or directory (-r) with fresh inodes and synchronized indexes."""
        abs_src = self.normalize_path(src)
        src_node = self._walk(abs_src)
        src_inode = self._get_inode(src_node)
        if src_inode.inode_type is InodeType.DIR and not recursive:
            raise IsADirectoryError(f"'{abs_src}' is a directory (use cp -r)")

        abs_dst = self.normalize_path(dst)
        dst_existing: TreeNode | None = None
        try:
            dst_existing = self._walk(abs_dst)
        except NotFoundError:
            dst_existing = None

        if dst_existing is not None:
            if self._get_inode(dst_existing).inode_type is InodeType.DIR:
                dst_parent = dst_existing
                new_name = src_node.name
            else:
                raise AlreadyExistsError(f"'{abs_dst}' already exists")
        else:
            dst_parent, new_name = self._resolve_parent(abs_dst)

        if src_inode.inode_type is InodeType.DIR and self._is_descendant(src_node, dst_parent):
            raise InvalidOperationError(f"Cannot copy '{abs_src}' into its own descendant")
        if dst_parent.get_child(new_name) is not None:
            raise AlreadyExistsError(f"Destination '{new_name}' already exists")

        def _clone(node: TreeNode, parent: TreeNode, name: str) -> Inode:
            orig_inode = self._get_inode(node)
            cloned_inode = self._alloc_inode(
                orig_inode.inode_type,
                content=orig_inode.content,
                target=orig_inode.target,
            )
            cloned_node = TreeNode(name=name, inode_id=cloned_inode.inode_id)
            parent.add_child(cloned_node)
            self._node_by_inode.put(cloned_inode.inode_id, cloned_node)
            self._trie.insert(name, cloned_inode.inode_id)
            if cloned_inode.inode_type is InodeType.SYMLINK and cloned_inode.target is not None:
                self._symlink_graph.add_edge(cloned_node.full_path(), cloned_inode.target)
            elif cloned_inode.inode_type is InodeType.DIR:
                for child in sorted(node.list_children(), key=lambda c: c.name):
                    _clone(child, cloned_node, child.name)
            return cloned_inode

        return _clone(src_node, dst_parent, new_name)

    def grep(self, pattern: str, path: str = ".") -> list[tuple[str, int, str]]:
        """BFS file content search using custom FIFO Queue returning (path, line_no, line)."""
        abs_path = self.normalize_path(path)
        start = self._resolve_terminal(self._walk(abs_path))
        results: list[tuple[str, int, str]] = []
        queue: Queue[TreeNode] = Queue()
        queue.enqueue(start)

        while not queue.is_empty():
            curr = queue.dequeue()
            inode = self._get_inode(curr)
            if inode.inode_type is InodeType.FILE:
                for lineno, line in enumerate(inode.content.splitlines(), start=1):
                    if pattern in line:
                        results.append((curr.full_path(), lineno, line))
            elif inode.inode_type is InodeType.DIR:
                for child in sorted(curr.list_children(), key=lambda c: c.name):
                    queue.enqueue(child)
        return results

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
