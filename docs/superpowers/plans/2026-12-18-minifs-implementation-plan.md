# MiniFS Implementation Plan

> **Execution Mode:** Guided Coding Tutor (`guided-coding-tutor` + `test-driven-development` + `verification-before-completion`). The agent writes each focused module incrementally in-session using TDD (Red → Green → Refactor), explains every design/DSA decision and under-the-hood trace, runs break-it verification, and syncs milestone study/viva notes to `/data/Self-Learn/Notes/04-DSA-MiniFS/`.

**Goal:** Build MiniFS—a lean (~700–1,000 lines), in-memory Linux virtual file system and interactive search CLI in Python 3.12 (`uv`) integrating 8 from-scratch data structures.

**Architecture:** Layered 3-tier architecture: `src/minifs/core/` holds 8 pure, filesystem-agnostic DSAs (using custom `HashMap` everywhere, zero Python `dict`/`heapq`/`deque`/`OrderedDict`); `src/minifs/fs/` composes them into `VirtualFileSystem`; `src/minifs/cli/` provides a thin `shlex`-based interactive shell.

**Tech Stack:** Python 3.12+, `uv` (`uv.lock` tracked), stdlib only at runtime, `pytest` + `ruff` for dev verification.

**Spec:** `docs/superpowers/specs/2026-12-18-minifs-design.md`

---

## Global Constraints

- Python `>=3.12`, managed strictly with `uv` (`pyproject.toml` + tracked `uv.lock`, `.venv/` gitignored).
- Zero runtime third-party dependencies (stdlib only); dev dependencies limited to `pytest` and `ruff`.
- Core Purity Rule: zero Python `dict`, `heapq`, `collections.deque`, `OrderedDict`, or external DSA packages inside `src/minifs/core/`.
- Custom `HashMap` powers all key-value lookups inside `core/` (inode table, LRU index, Tree children, Trie edges, Graph adjacency).
- All typed VFS errors live in `src/minifs/fs/errors.py` with POSIX-like names (`ENOENT`, `EEXIST`, `ENOTDIR`, `EISDIR`, `ENOTEMPTY`, `ELOOP`, `EINVAL`).
- Every milestone ends with `uv run ruff check .`, `uv run pytest`, a break-it stress check, and a synced Obsidian note in `/data/Self-Learn/Notes/04-DSA-MiniFS/` + `/data/Self-Learn/Notes/Home.md`.

## Review Focus

1. **HashMap resize & collision integrity:** Triggering dynamic resizing (load factor > 0.75) with colliding keys must preserve all existing entries, handle updates to existing keys without duplicating entries, and delete mid-chain nodes cleanly. (Pinned in M1 Task 2)
2. **Path normalization edge cases:** Redundant slashes (`///a//b/`), trailing slashes, `.` and `..` climbing past `/` (must clamp at `/`), and relative paths from nested working directories must resolve identically to POSIX. (Pinned in M1 Task 4)
3. **Undo conflict & index synchronization:** `undo` after `rm` / `rm -r` must refuse safely (leaving the undo stack intact) if the original parent was deleted or a colliding name was created; when it succeeds, Tree, Inode `HashMap`, Prefix `Trie`, and Symlink `Graph` must all stay in sync. (Pinned in M2 Task 7 & M4 Task 12)
4. **Symlink multi-hop, self-loop & dangling chains:** Resolving `a -> b -> c -> real` succeeds; `a -> a` and `a -> b -> c -> a` raise `SymlinkLoopError` with the exact cycle path; `cat`/`write` on a dangling link raises `FileNotFoundError` (`ENOENT`); `rm <symlink>` deletes only the link, never the target. (Pinned in M3 Task 9)
5. **Duplicate filenames in Prefix Trie & empty/oversized `du --top K`:** Creating `/a/main.py` and `/b/main.py`, then deleting `/a/main.py`, must still return `/b/main.py` from `autocomplete main`; `du --top K` when `K > file_count` or on an empty directory must return available files without crashing. (Pinned in M4 Task 11 & Task 12)

---

## File Map

| Layer | File | Responsibility |
|---|---|---|
| Config | `pyproject.toml`, `.gitignore` | `uv` project metadata, `minifs` CLI entry point, `pytest`/`ruff` config |
| Core | `src/minifs/core/hashmap.py` | Separate-chaining `HashMap[K, V]` with dynamic resize |
| Core | `src/minifs/core/tree.py` | N-ary `TreeNode` (children via `HashMap`, `parent` pointer) |
| Core | `src/minifs/core/stack.py` | LIFO `Stack[T]` |
| Core | `src/minifs/core/linked_list.py` | `DoublyLinkedList` + `LRUCache[K, V]` (DLL + `HashMap`) |
| Core | `src/minifs/core/graph.py` | `DirectedGraph` (adjacency via `HashMap`) + DFS cycle detector |
| Core | `src/minifs/core/queue.py` | Singly-linked FIFO `Queue[T]` (`O(1)` enqueue/dequeue) |
| Core | `src/minifs/core/trie.py` | `PrefixTrie` (edges via `HashMap`, terminal inode ID list) |
| Core | `src/minifs/core/heap.py` | Binary `MaxHeap[T]` with custom key function |
| FS | `src/minifs/fs/errors.py` | `MiniFSError` hierarchy (`ENOENT`, `EEXIST`, `ENOTDIR`, `EISDIR`, `ENOTEMPTY`, `ELOOP`, `EINVAL`) |
| FS | `src/minifs/fs/inode.py` | `InodeType` enum & `Inode` dataclass |
| FS | `src/minifs/fs/vfs.py` | `VirtualFileSystem` composing all 8 core DSAs |
| CLI | `src/minifs/cli/shell.py` | `Shell` (`shlex` parser, command dispatcher, output formatter) |
| CLI | `src/minifs/__main__.py` | `main()` CLI entry point (`--cache-size`) |

---

## Milestone 1: Foundation, Custom HashMap, Inodes & N-ary Tree (`mkdir`, `touch`, `ls`, `cd`, `pwd`)

### Task 1: Project Scaffold & Git Hygiene
**Files:**
- Create: `pyproject.toml`, `.gitignore`, `src/minifs/__init__.py`, `src/minifs/core/__init__.py`, `src/minifs/fs/__init__.py`, `src/minifs/cli/__init__.py`

- [ ] **Step 1:** Initialize `uv` project (`uv init --lib --python 3.12`) or write clean `pyproject.toml` with `src/` layout, `[project.scripts] minifs = "minifs.__main__:main"`, and `uv add --dev pytest ruff`.
- [ ] **Step 2:** Create `.gitignore` excluding `.venv/`, `__pycache__/`, `*.pyc`, `.pytest_cache/`, `.ruff_cache/`, `.env`, while tracking `uv.lock`.
- [ ] **Step 3:** Initialize git repo (`git init`), verify `uv run ruff check .` and `uv run pytest` run cleanly (0 lint errors).
- [ ] **Step 4:** Commit scaffold + design spec + plan.

### Task 2: Custom Separate-Chaining `HashMap`
**Files:**
- Create: `src/minifs/core/hashmap.py`
- Test: `tests/core/test_hashmap.py`

**Interfaces:**
- Produces:
  - `class HashMap[K, V]:`
    - `__init__(self, initial_capacity: int = 16, load_factor: float = 0.75) -> None`
    - `put(self, key: K, value: V) -> None`
    - `get(self, key: K, default: V | None = None) -> V | None`
    - `delete(self, key: K) -> V` (raises `KeyError` if missing)
    - `contains(self, key: K) -> bool` / `__contains__`
    - `__len__(self) -> int`, `keys(self) -> list[K]`, `values(self) -> list[V]`, `items(self) -> list[tuple[K, V]]`, `clear(self) -> None`

- [ ] **Step 1 (RED):** Write `tests/core/test_hashmap.py` asserting: put/get/overwrite, `KeyError` on missing delete, mid-chain collision deletion (using custom keys with identical `__hash__`), dynamic resizing across 200+ keys preserving all pairs and growing `_capacity`, and `keys()`/`items()`/`clear()`.
- [ ] **Step 2 (Verify RED):** Run `uv run pytest tests/core/test_hashmap.py -v` → FAIL (`ModuleNotFoundError`).
- [ ] **Step 3 (GREEN):** Implement `HashMap` in `src/minifs/core/hashmap.py` using singly-linked `_BucketNode(key, value, next)` chains in a Python `list` of buckets, doubling capacity when `(size + 1) / capacity > load_factor`. Zero `dict` usage.
- [ ] **Step 4 (Verify GREEN):** Run `uv run pytest tests/core/test_hashmap.py -v` and `uv run ruff check .` → PASS.
- [ ] **Step 5:** Commit `feat(core): implement separate-chaining HashMap with dynamic resizing`.

### Task 3: N-ary `TreeNode`, `Inode`, and POSIX `errors.py`
**Files:**
- Create: `src/minifs/core/tree.py`, `src/minifs/fs/errors.py`, `src/minifs/fs/inode.py`
- Test: `tests/core/test_tree.py`

**Interfaces:**
- Consumes: `HashMap` from `minifs.core.hashmap`
- Produces:
  - `class TreeNode:` (`name: str`, `inode_id: int`, `parent: TreeNode | None`, `children: HashMap[str, TreeNode]`, `add_child(node)`, `get_child(name)`, `remove_child(name)`, `list_children() -> list[TreeNode]`, `is_empty() -> bool`, `full_path() -> str`)
  - `class InodeType(Enum): FILE, DIR, SYMLINK`
  - `@dataclass class Inode:` (`inode_id: int`, `inode_type: InodeType`, `content: str = ""`, `size: int = 0`, `target: str | None = None`, `mtime: int = 0`)
  - `MiniFSError(code: str, message: str)` + subclasses: `NotFoundError` (`ENOENT`), `AlreadyExistsError` (`EEXIST`), `NotADirectoryError` (`ENOTDIR`), `IsADirectoryError` (`EISDIR`), `DirectoryNotEmptyError` (`ENOTEMPTY`), `SymlinkLoopError` (`ELOOP`), `InvalidOperationError` (`EINVAL`).

- [ ] **Step 1 (RED):** Write `tests/core/test_tree.py` testing child add/get/remove, duplicate child rejection, `full_path()` from root `/` and nested `/a/b/c`, and `is_empty()`.
- [ ] **Step 2 (Verify RED):** Run `uv run pytest tests/core/test_tree.py -v` → FAIL.
- [ ] **Step 3 (GREEN):** Implement `TreeNode`, `errors.py`, and `inode.py`.
- [ ] **Step 4 (Verify GREEN):** Run `uv run pytest` and `uv run ruff check .` → PASS.
- [ ] **Step 5:** Commit `feat(core,fs): add N-ary TreeNode, Inode model, and POSIX errors`.

### Task 4: `VirtualFileSystem` M1 Core (`mkdir`, `touch`, `ls`, `cd`, `pwd`) + M1 Obsidian Note
**Files:**
- Create: `src/minifs/fs/vfs.py`
- Test: `tests/fs/test_vfs_m1.py`
- Obsidian: `/data/Self-Learn/Notes/04-DSA-MiniFS/M1-HashMap-Inodes-and-Nary-Tree.md` & update `/data/Self-Learn/Notes/Home.md`

**Interfaces:**
- Consumes: `HashMap`, `TreeNode`, `Inode`, `InodeType`, `errors`
- Produces:
  - `class VirtualFileSystem:`
    - `__init__(self, cache_capacity: int = 4) -> None`
    - `normalize_path(self, path: str) -> str`
    - `pwd(self) -> str`
    - `mkdir(self, path: str, parents: bool = False) -> Inode`
    - `touch(self, path: str) -> Inode`
    - `ls(self, path: str = ".") -> list[str]`
    - `cd(self, path: str) -> str`

- [ ] **Step 1 (RED):** Write `tests/fs/test_vfs_m1.py` covering: root initialization (`pwd() == "/"`), `normalize_path` edge cases (`///a//b/`, `..` above `/`, `.`, relative paths), `mkdir` (including `EEXIST`, missing parent `ENOENT`, `parents=True`), `touch` (creates 0-byte file, updates `mtime` on existing file, rejects directory), `ls` (sorted names, `ENOTDIR` on file or single-file listing), `cd` (relative/absolute, `ENOTDIR` on file, `ENOENT` on missing).
- [ ] **Step 2 (Verify RED):** Run `uv run pytest tests/fs/test_vfs_m1.py -v` → FAIL.
- [ ] **Step 3 (GREEN):** Implement `VirtualFileSystem` M1 methods in `src/minifs/fs/vfs.py`.
- [ ] **Step 4 (Verify GREEN + Break-It):** Run `uv run pytest` and `uv run ruff check .`. Run a quick break-it check (1,000 files in one dir verifying `HashMap` resize + `O(1)` lookup).
- [ ] **Step 5:** Commit `feat(fs): implement VFS M1 (mkdir, touch, ls, cd, pwd)` and sync M1 Obsidian note + `Home.md`.

---

## Milestone 2: Navigation History, Safe Undo & LRU Cache (`write`, `cat`, `rm`, `rm -r`, `undo`, `cd -`, `stats`)

### Task 5: Custom `Stack`
**Files:**
- Create: `src/minifs/core/stack.py`
- Test: `tests/core/test_stack.py`

**Interfaces:**
- Produces: `class Stack[T]:` (`push(item)`, `pop() -> T`, `peek() -> T`, `is_empty() -> bool`, `__len__() -> int`) — raises `IndexError` on pop/peek when empty.

- [ ] **Step 1 (RED):** Write `tests/core/test_stack.py` asserting LIFO order, `peek` non-destructive, `IndexError` on empty pop/peek, `len`.
- [ ] **Step 2 (Verify RED):** Run `uv run pytest tests/core/test_stack.py -v` → FAIL.
- [ ] **Step 3 (GREEN):** Implement `Stack` in `src/minifs/core/stack.py`.
- [ ] **Step 4 (Verify GREEN):** Run `uv run pytest` and `uv run ruff check .` → PASS.
- [ ] **Step 5:** Commit `feat(core): implement LIFO Stack`.

### Task 6: Custom `DoublyLinkedList` & `LRUCache`
**Files:**
- Create: `src/minifs/core/linked_list.py`
- Test: `tests/core/test_linked_list.py`

**Interfaces:**
- Consumes: `HashMap`
- Produces:
  - `class DLLNode[K, V]:` (`key`, `value`, `prev`, `next`)
  - `class DoublyLinkedList[K, V]:` (`prepend_node(node)`, `remove_node(node)`, `move_to_front(node)`, `pop_tail() -> DLLNode | None`, `to_list() -> list[tuple[K, V]]`, `__len__()`)
  - `class LRUCache[K, V]:` (`__init__(capacity: int)`, `get(key) -> V | None`, `put(key, value) -> K | None` [returns evicted key or None], `invalidate(key) -> bool`, `stats() -> tuple[int, int, int, int, int]` / properties `hits`, `misses`, `evictions`, `capacity`, `order() -> list[K]`)

- [ ] **Step 1 (RED):** Write `tests/core/test_linked_list.py` testing DLL sentinel pointers (head/tail prepend, mid-list remove, `move_to_front`, `pop_tail`) and `LRUCache` (capacity validation `>= 1`, hit promotes to MRU, eviction removes LRU tail, `invalidate` removes entry, hit/miss/eviction counters).
- [ ] **Step 2 (Verify RED):** Run `uv run pytest tests/core/test_linked_list.py -v` → FAIL.
- [ ] **Step 3 (GREEN):** Implement `DoublyLinkedList` (with dummy head/tail sentinels so pointer surgery has zero `None` branch bugs) and `LRUCache` (backed by our custom `HashMap`) in `src/minifs/core/linked_list.py`.
- [ ] **Step 4 (Verify GREEN):** Run `uv run pytest` and `uv run ruff check .` → PASS.
- [ ] **Step 5:** Commit `feat(core): implement DoublyLinkedList and O(1) LRUCache`.

### Task 7: Wire `write`, `cat`, `cd -`, `rm`/`rm -r`, `undo`, and `stats` into `VirtualFileSystem` + M2 Obsidian Note
**Files:**
- Modify: `src/minifs/fs/vfs.py`
- Test: `tests/fs/test_vfs_m2.py`
- Obsidian: `/data/Self-Learn/Notes/04-DSA-MiniFS/M2-Stack-DLL-LRU-and-Undo.md` & update `/data/Self-Learn/Notes/Home.md`

**Interfaces:**
- Consumes: `Stack`, `LRUCache`
- Produces (on `VirtualFileSystem`):
  - `write(self, path: str, text: str) -> Inode`
  - `cat(self, path: str) -> str`
  - `cd(self, path: str) -> str` (now supports `cd("-")` via `cd_history: Stack[str]`)
  - `rm(self, path: str, recursive: bool = False) -> None`
  - `undo(self) -> str` (returns restored path)
  - `stats(self) -> dict[str, object]` (note: `fs/` layer return summary for CLI formatting)

- [ ] **Step 1 (RED):** Write `tests/fs/test_vfs_m2.py` testing: `write` + `cat` + LRU cache hits/misses/evictions (capacity 2), `cd -` multi-step back history & empty-history error, `rm` file / empty dir / `ENOTEMPTY` on non-empty dir / `EINVAL` on `/`, `rm -r` subtree removal invalidating LRU cache & inode table, atomic `undo` restoring full subtree, and `undo` safely refusing on missing parent or name collision without losing the stack entry.
- [ ] **Step 2 (Verify RED):** Run `uv run pytest tests/fs/test_vfs_m2.py -v` → FAIL.
- [ ] **Step 3 (GREEN):** Implement M2 methods + `UndoRecord` dataclass in `src/minifs/fs/vfs.py`.
- [ ] **Step 4 (Verify GREEN + Break-It):** Run `uv run pytest` and `uv run ruff check .`. Verify cache eviction under sequential reads and safe rollback on conflict.
- [ ] **Step 5:** Commit `feat(fs): add write, cat, LRU cache, cd -, rm/rm -r, undo, stats` and sync M2 Obsidian note + `Home.md`.

---

## Milestone 3: Symlinks & Circular Link Detection (`ln -s`, `ELOOP`)

### Task 8: Custom `DirectedGraph` + DFS Cycle Detector
**Files:**
- Create: `src/minifs/core/graph.py`
- Test: `tests/core/test_graph.py`

**Interfaces:**
- Consumes: `HashMap`
- Produces:
  - `class DirectedGraph:`
    - `add_edge(self, src: str, dst: str) -> None`
    - `remove_node(self, src: str) -> None`
    - `get_target(self, src: str) -> str | None`
    - `resolve_chain(self, start: str) -> tuple[str, list[str] | None]` (DFS walk: returns `(final_target, None)` if acyclic, or `("", cycle_path)` e.g. `["/a", "/b", "/a"]` if a cycle is detected)

- [ ] **Step 1 (RED):** Write `tests/core/test_graph.py` testing single hop (`a -> b`), multi-hop (`a -> b -> c -> d`), self-loop (`a -> a`), 3-node cycle (`a -> b -> c -> a`), cycle entered from a tail (`x -> a -> b -> a`), and `remove_node` breaking a cycle.
- [ ] **Step 2 (Verify RED):** Run `uv run pytest tests/core/test_graph.py -v` → FAIL.
- [ ] **Step 3 (GREEN):** Implement `DirectedGraph` using custom `HashMap` for adjacency and `visiting` state in `src/minifs/core/graph.py`.
- [ ] **Step 4 (Verify GREEN):** Run `uv run pytest` and `uv run ruff check .` → PASS.
- [ ] **Step 5:** Commit `feat(core): implement DirectedGraph with DFS cycle detection`.

### Task 9: Wire `ln -s` and Symlink Resolution into `VirtualFileSystem` + M3 Obsidian Note
**Files:**
- Modify: `src/minifs/fs/vfs.py`
- Test: `tests/fs/test_vfs_m3.py`
- Obsidian: `/data/Self-Learn/Notes/04-DSA-MiniFS/M3-Graph-DFS-and-Symlinks.md` & update `/data/Self-Learn/Notes/Home.md`

**Interfaces:**
- Consumes: `DirectedGraph`
- Produces (on `VirtualFileSystem`):
  - `ln_s(self, target: str, link_path: str) -> Inode`
  - Terminal symlink resolution integrated into `cat`, `write`, `cd`, `ls`; `rm` deletes symlink node + graph edge only; `undo` restores symlink edges in `DirectedGraph`.

- [ ] **Step 1 (RED):** Write `tests/fs/test_vfs_m3.py` testing: `ln -s` to file (`cat`/`write` follow link), `ln -s` to directory (`cd`/`ls` follow link), relative symlink target resolution, dangling symlink (`ln -s` succeeds, `cat`/`write` raise `NotFoundError`), circular symlink (`ln -s /b /a`, `ln -s /a /b` → `cat /a` raises `SymlinkLoopError` containing `/a -> /b -> /a`), `rm /a` removes only link (target survives), and `undo` restores the link and its graph edge.
- [ ] **Step 2 (Verify RED):** Run `uv run pytest tests/fs/test_vfs_m3.py -v` → FAIL.
- [ ] **Step 3 (GREEN):** Wire `DirectedGraph` into `VirtualFileSystem`.
- [ ] **Step 4 (Verify GREEN + Break-It):** Run `uv run pytest` and `uv run ruff check .`.
- [ ] **Step 5:** Commit `feat(fs): add ln -s symlinks and DFS ELOOP cycle detection` and sync M3 Obsidian note + `Home.md`.

---

## Milestone 4: Search & Disk Analytics (`find`, `autocomplete`, `du`)

### Task 10: Custom FIFO `Queue` & Binary `MaxHeap`
**Files:**
- Create: `src/minifs/core/queue.py`, `src/minifs/core/heap.py`
- Test: `tests/core/test_queue.py`, `tests/core/test_heap.py`

**Interfaces:**
- Produces:
  - `class Queue[T]:` (`enqueue(item)`, `dequeue() -> T`, `peek() -> T`, `is_empty() -> bool`, `__len__()`) — singly-linked with `_head` and `_tail` pointers (`O(1)` both ends).
  - `class MaxHeap[T]:` (`__init__(key: Callable[[T], Any] | None = None)`, `push(item)`, `pop() -> T`, `peek() -> T`, `top_k(k: int) -> list[T]`, `is_empty() -> bool`, `__len__()`) — array-backed binary heap with `_sift_up` and `_sift_down`.

- [ ] **Step 1 (RED):** Write `tests/core/test_queue.py` (FIFO ordering, empty `IndexError`, interleaved enqueue/dequeue) and `tests/core/test_heap.py` (max-order extraction, custom key function, duplicate keys, `top_k` when `k > len`, `k == 0`, empty `IndexError`).
- [ ] **Step 2 (Verify RED):** Run `uv run pytest tests/core/test_queue.py tests/core/test_heap.py -v` → FAIL.
- [ ] **Step 3 (GREEN):** Implement `Queue` and `MaxHeap`.
- [ ] **Step 4 (Verify GREEN):** Run `uv run pytest` and `uv run ruff check .` → PASS.
- [ ] **Step 5:** Commit `feat(core): implement FIFO Queue and Binary MaxHeap`.

### Task 11: Custom `PrefixTrie` (Multi-Inode Tracking)
**Files:**
- Create: `src/minifs/core/trie.py`
- Test: `tests/core/test_trie.py`

**Interfaces:**
- Consumes: `HashMap`
- Produces:
  - `class PrefixTrie:`
    - `insert(self, word: str, inode_id: int) -> None`
    - `delete(self, word: str, inode_id: int) -> bool` (prunes dead branches only when no other inode IDs or children remain)
    - `search_prefix(self, prefix: str) -> list[tuple[str, list[int]]]`

- [ ] **Step 1 (RED):** Write `tests/core/test_trie.py` testing: insert & prefix match, empty prefix returns all, no-match returns `[]`, duplicate filenames with different inode IDs (`main.py` → `[2, 5]`, deleting `2` keeps `5`), and branch pruning on last delete.
- [ ] **Step 2 (Verify RED):** Run `uv run pytest tests/core/test_trie.py -v` → FAIL.
- [ ] **Step 3 (GREEN):** Implement `PrefixTrie` using custom `HashMap` for character edges in `src/minifs/core/trie.py`.
- [ ] **Step 4 (Verify GREEN):** Run `uv run pytest` and `uv run ruff check .` → PASS.
- [ ] **Step 5:** Commit `feat(core): implement PrefixTrie with multi-inode tracking`.

### Task 12: Wire `find` (BFS Queue), `autocomplete` (Trie), and `du` (MaxHeap) into `VirtualFileSystem` + M4 Obsidian Note
**Files:**
- Modify: `src/minifs/fs/vfs.py`
- Test: `tests/fs/test_vfs_m4.py`
- Obsidian: `/data/Self-Learn/Notes/04-DSA-MiniFS/M4-Queue-Trie-and-Binary-Heap.md` & update `/data/Self-Learn/Notes/Home.md`

**Interfaces:**
- Consumes: `Queue`, `PrefixTrie`, `MaxHeap`
- Produces (on `VirtualFileSystem`):
  - `find(self, pattern: str, path: str = ".") -> list[str]` (BFS level-order via `Queue`, matches substring or `fnmatch` glob)
  - `autocomplete(self, prefix: str) -> list[str]` (sorted full paths from `PrefixTrie`, updated on `mkdir`, `touch`, `write`, `ln_s`, `rm`, `undo`)
  - `du(self, path: str = "/", top: int = 5, by: str = "size") -> list[tuple[str, int, int]]` (returns `[(full_path, size, mtime), ...]` via `MaxHeap`)

- [ ] **Step 1 (RED):** Write `tests/fs/test_vfs_m4.py` testing: `find` level-order BFS (proving depth-1 matches appear before depth-2), glob (`*.py`) and substring matching, `autocomplete` across duplicate filenames + removal + `undo` restoration, and `du --top K` by `size` and by `mtime`, plus `K > file_count` and empty directory.
- [ ] **Step 2 (Verify RED):** Run `uv run pytest tests/fs/test_vfs_m4.py -v` → FAIL.
- [ ] **Step 3 (GREEN):** Wire `Queue`, `PrefixTrie`, and `MaxHeap` into `VirtualFileSystem` (maintaining reverse `inode_id -> TreeNode` lookup in a custom `HashMap` so `autocomplete` resolves full paths in `O(depth)`).
- [ ] **Step 4 (Verify GREEN + Break-It):** Run `uv run pytest` and `uv run ruff check .`.
- [ ] **Step 5:** Commit `feat(fs): add BFS find, Trie autocomplete, and MaxHeap du` and sync M4 Obsidian note + `Home.md`.

---

## Milestone 5: Interactive Shell, Break-It Stress Tests & Viva Polish

### Task 13: Interactive `Shell` & `__main__.py` Entry Point
**Files:**
- Create: `src/minifs/cli/shell.py`, `src/minifs/__main__.py`
- Test: `tests/cli/test_shell.py`

**Interfaces:**
- Consumes: `VirtualFileSystem`, `MiniFSError`
- Produces:
  - `class Shell:` (`execute(self, line: str) -> str`, `run(self) -> None`) supporting: `mkdir [-p]`, `touch`, `write <path> <text>`, `cat <path>`, `ls [path]`, `cd <path|->`, `pwd`, `rm [-r] <path>`, `ln -s <target> <link>`, `find [path] <pattern>`, `autocomplete <prefix>`, `du [path] [--top K] [--by size|mtime]`, `undo`, `stats`, `help`, `exit`/`quit`.
  - `main()` parsing optional `--cache-size N` via `argparse`.

- [ ] **Step 1 (RED):** Write `tests/cli/test_shell.py` testing full end-to-end command flows via `Shell.execute(...)`, quoted text in `write /a.txt "hello world"`, error formatting (`ENOENT`, `ELOOP`, `ENOTEMPTY`), and malformed flag handling.
- [ ] **Step 2 (Verify RED):** Run `uv run pytest tests/cli/test_shell.py -v` → FAIL.
- [ ] **Step 3 (GREEN):** Implement `Shell` and `__main__.py`.
- [ ] **Step 4 (Verify GREEN):** Run `uv run pytest` and `uv run ruff check .` → PASS.
- [ ] **Step 5:** Commit `feat(cli): add interactive shlex Linux shell and minifs entrypoint`.

### Task 14: Core Purity Gate, Break-It Stress Suite & Final Viva Guide
**Files:**
- Create: `tests/test_stress_and_purity.py`
- Obsidian: `/data/Self-Learn/Notes/04-DSA-MiniFS/M5-Shell-Stress-Tests-and-Viva-Defense.md` & update `/data/Self-Learn/Notes/Home.md`

- [ ] **Step 1:** Write `tests/test_stress_and_purity.py`:
  - **AST Purity Audit:** Parse every `.py` file under `src/minifs/core/` with Python's `ast` module and assert **zero** `dict` literals, `dict()` calls, or forbidden imports (`heapq`, `collections`, `networkx`).
  - **Scale & Stress Test:** Create 500+ nested dirs/files, run `find`, `autocomplete`, `du --top 10`, cyclic symlink chains of length 50, bulk `rm -r` + `undo`, and verify all invariants + line count budget.
- [ ] **Step 2:** Run full verification: `uv run ruff check .`, `uv run pytest -v`, and `uv run minifs --help`.
- [ ] **Step 3:** Commit `test: add AST core-purity gate and scale stress tests` and sync final M5 & Viva Defense Obsidian note + `Home.md`.
