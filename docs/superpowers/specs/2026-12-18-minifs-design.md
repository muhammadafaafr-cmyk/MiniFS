# MiniFS — Design Specification

**Date:** 2026-12-18  
**Author:** Muhammad Afaaf Rana (co-designed with Antigravity)  
**Context:** BS CS 3rd-Semester Data Structures & Algorithms (DSA) Final Project (UET Lahore)  
**Target Size:** ~700–1,000 lines of clean, readable, viva-defensible Python 3.12

---

## 1. Intent & Why

MiniFS is an in-memory Linux-style Virtual File System (VFS) and interactive search CLI built to demonstrate **eight foundational data structures implemented 100% from scratch** working together inside one cohesive, realistic systems application—rather than disconnected textbook scripts.

Every data structure solves a real filesystem problem that would fail or degrade without it:
- **HashMap** → `O(1)` inode lookup, directory child lookup, Trie edge lookup, and Graph adjacency lists (zero Python `dict` inside `src/minifs/core/`).
- **N-ary Tree** → Hierarchical directory & file namespace (`/home/user/docs/...`).
- **Doubly-Linked List (+ HashMap)** → `O(1)` LRU cache for recently read/written files.
- **Stack (LIFO)** → `cd -` previous directory history and atomic `undo` for `rm` / `rm -r`.
- **Directed Graph + DFS** → Symbolic links (`ln -s`) and Linux-faithful circular symlink (`ELOOP`) detection with exact cycle path reporting.
- **Queue (FIFO)** → Level-order BFS traversal for `find`.
- **Prefix Trie** → `O(L + M)` global filename prefix search & `autocomplete`, storing inode IDs per terminal node so duplicate filenames across directories never collide.
- **Binary Heap (Max-Heap)** → `O(N + K log N)` top-K file ranking for `du --top K [--by size|mtime]`.

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals
- **100% From-Scratch Core DSA:** Zero use of `dict`, `heapq`, `collections.deque`, `OrderedDict`, `networkx`, or external tree/trie libraries anywhere in `src/minifs/core/`.
- **Linux-Faithful Semantics:** Normalized absolute & relative paths (`.`, `..`, `/`), symlink creation allowing dangling/cyclic links with `ELOOP` raised on resolution, `rm` on a symlink deleting only the link, and `rm -r` deleting subtrees atomically.
- **Interactive Shell & Testable Engine:** Clean `VirtualFileSystem` Python API wrapped by a `shlex`-based interactive REPL (`uv run minifs`) with `Shell.execute(line) -> str` for deterministic testing.
- **Production Engineering & Viva Readiness:** TDD (`pytest`), lint cleanliness (`ruff`), break-it stress tests, and per-milestone Obsidian study/viva notes in `/data/Self-Learn/Notes/04-DSA-MiniFS/`.

### Non-Goals
- No disk persistence / serialization (pure in-memory VFS).
- No multi-user permissions (`chmod`/`chown`), hard links, or concurrent locking.
- No heavy CLI/TUI frameworks (no `click`, `typer`, `rich`, or `textual`—stdlib only at runtime).

### Anti-Goals (What Would Make This a Failure)
- Sneaking Python `dict` or `collections.deque` into `src/minifs/core/`.
- Silently corrupting or desynchronizing auxiliary indexes (Trie, Inode HashMap, Symlink Graph, LRU Cache) on `rm` or `undo`.
- Bloated boilerplate pushing the codebase past ~1,000 lines or making any single DSA hard to explain in 2 minutes during a viva.

---

## 3. Global Constraints

- **Python:** `>=3.12`, managed strictly with `uv` (`pyproject.toml` + tracked `uv.lock`).
- **Runtime Dependencies:** None (Python 3.12 standard library only).
- **Dev Dependencies:** `pytest`, `ruff` (via `uv add --dev pytest ruff`).
- **Core Purity Rule:** Inside `src/minifs/core/`, no Python `dict`, `heapq`, `collections.deque`, `OrderedDict`, or third-party packages. Custom `HashMap` is used for all key-value mappings inside `core/`.
- **Error Handling:** Custom typed exceptions in `src/minifs/fs/errors.py` mapping cleanly to POSIX-style error names (`ENOENT`, `EEXIST`, `ENOTDIR`, `EISDIR`, `ENOTEMPTY`, `ELOOP`, `EINVAL`).

---

## 4. Approaches Considered

| Approach | Summary | Tradeoffs | Decision |
|---|---|---|---|
| **A: Layered 3-Tier (`core/` → `fs/` → `cli/`)** | 8 pure DSA modules in `core/`, composed by `VirtualFileSystem` in `fs/`, wrapped by thin `shlex` shell in `cli/`. | ~13 small files; every DSA is isolated, independently unit-testable, and trivially explainable in a viva. | **Selected** |
| **B: Domain-Embedded Structures** | Mix DSA internals directly into `DirectoryNode` / `InodeCache` classes. | Fewer files (~5–6), but harder to unit-test DSAs in isolation and noisier to defend in a viva. | Rejected |
| **C: Command-Pattern / Event-Sourced VFS** | Every command is a reversible `Command` object on a universal undo/redo stack. | Undoes every command, but adds ~250–300 lines of abstraction overhead and dilutes DSA focus. | Rejected |

---

## 5. Architecture & Module Map

```text
src/minifs/
├── __init__.py
├── __main__.py              # Entry point: `uv run minifs [--cache-size N]`
├── core/                    # 100% from-scratch DSAs (NO dict, heapq, deque, OrderedDict)
│   ├── __init__.py
│   ├── hashmap.py           # Separate-chaining HashMap with dynamic resize (load > 0.75)
│   ├── linked_list.py       # DoublyLinkedList + Node + LRUCache (DLL + HashMap)
│   ├── stack.py             # Array-backed LIFO Stack
│   ├── queue.py             # Singly-linked FIFO Queue (O(1) enqueue & dequeue)
│   ├── heap.py              # Array-backed Binary Max-Heap with custom key function
│   ├── trie.py              # Prefix Trie (children via HashMap, terminal inode ID list)
│   ├── graph.py             # Directed Graph (adjacency via HashMap) + DFS cycle detector
│   └── tree.py              # N-ary TreeNode (children via HashMap, parent pointer)
├── fs/                      # VFS domain layer composing core/ structures
│   ├── __init__.py
│   ├── errors.py            # MiniFSError + POSIX-like subclasses (ENOENT, ELOOP, etc.)
│   ├── inode.py             # InodeType enum (FILE, DIR, SYMLINK) & Inode dataclass
│   └── vfs.py               # VirtualFileSystem engine
└── cli/                     # Thin interactive REPL
    ├── __init__.py
    └── shell.py             # shlex command parser, dispatcher, and formatter
```

---

## 6. Key Behavioral Contracts (Agreed Decisions)

1. **Custom `HashMap` Everywhere in `core/`:**
   - Separate chaining using singly-linked bucket nodes (or small bucket lists), polynomial/built-in hash masked to bucket capacity, dynamic doubling at load factor `> 0.75`.
   - Used for: VFS inode table (`inode_id -> Inode`), `LRUCache` key index, `TreeNode.children` (`name -> TreeNode`), `TrieNode.children` (`char -> TrieNode`), and `DirectedGraph` adjacency (`src -> target`).

2. **File Content, Timestamps & LRU Cache:**
   - `touch <path>` creates an empty file (0 bytes) or updates `mtime` if it already exists.
   - `write <path> <text>` writes UTF-8 text to a file (creating it if missing), updates `size = len(content.encode("utf-8"))` and monotonic `mtime`, and inserts/updates the file in the LRU cache.
   - `cat <path>` resolves symlinks, reads the file via the LRU cache (recording hit/miss and promoting to MRU head), and returns its text content.
   - Default LRU capacity is `4` (configurable via `VirtualFileSystem(cache_capacity=4)` and CLI `--cache-size N`) so hits, misses, and evictions are effortless to demo live.
   - `stats` displays total inodes, file/dir/symlink counts, undo stack depth, and LRU cache metrics (`capacity`, `size`, `hits`, `misses`, `evictions`, and current MRU→LRU order).

3. **Symlinks (`ln -s`) & `ELOOP` Cycle Detection (Graph + DFS):**
   - `ln -s <target> <link_path>` creates a `SYMLINK` inode at `link_path` pointing to `target` and records a directed edge `link_path -> target` in the `DirectedGraph`.
   - Creation allows dangling targets and circular links (Linux-faithful).
   - Resolution (`cat`, `cd`, `ls`, `write`) resolves **terminal** symlinks by traversing the symlink chain in `DirectedGraph` using DFS with a `visiting` path trace; if a cycle is detected, it raises `SymlinkLoopError` (`ELOOP`) containing the exact cycle chain (e.g., `ELOOP: /a -> /b -> /a`). Intermediate directory symlink segments (e.g., `/dir_link/sub/file`) are intentionally out of scope so `DirectedGraph` DFS cleanly owns cycle detection and M1's path walker stays lean.
   - Following a dangling symlink (including `write` or `cat` on a broken link) raises `FileNotFoundError` (`ENOENT`).
   - `rm <link_path>` removes the symlink node and its graph edge without touching the target.

4. **Deletion (`rm` / `rm -r`) & Atomic `undo` (Stack):**
   - `rm <path>` deletes a file, symlink, or empty directory; deleting a non-empty directory without `-r` raises `DirectoryNotEmptyError` (`ENOTEMPTY`).
   - `rm -r <path>` recursively detaches the entire subtree (cannot delete `/`).
   - Every successful `rm` / `rm -r` pushes an atomic `UndoRecord` (parent path, detached `TreeNode` subtree, and snapshot of all removed `Inode`s + symlink edges) onto the Undo `Stack`, and removes all detached entries from the Inode `HashMap`, Prefix `Trie`, Symlink `Graph`, and `LRUCache`.
   - `undo` peeks/checks before mutating: if the original parent directory no longer exists or a child with the same name already exists in that parent, `undo` refuses safely with an error (leaving the stack untouched) instead of overwriting. Otherwise, it pops and re-indexes the entire subtree across Tree, Inode HashMap, Trie, and Symlink Graph.
   - `cd -` uses a separate `Stack` of previous working directory paths (with graceful error if empty).

5. **Search (`find`, `autocomplete`) & Analytics (`du`):**
   - `find [path] <pattern>`: starts at `path` (default: cwd), uses custom FIFO `Queue` for level-order BFS traversal (does not follow symlink loops), and returns full paths whose filename matches `pattern` (case-sensitive substring or glob via `fnmatch`).
   - `autocomplete <prefix>`: queries the global Prefix `Trie` in `O(L + M)` time. Each terminal Trie node stores a list of `inode_id`s (preventing duplicate-filename collisions across directories). Returns sorted full paths for every matching inode.
   - `du [path] --top K [--by size|mtime]`: traverses files under `path` (default: `/`), loads them into our custom Binary `MaxHeap` keyed by `size` (default) or `mtime`, and pops the top `K` entries with formatted size/timestamp and full path.

---

## 7. Vertical Milestones (5 Milestones)

| Milestone | Scope | Core DSAs Built | Commands Unlocked |
|---|---|---|---|
| **M1** | Project setup (`uv`, `pytest`, `ruff`), `HashMap`, `Inode`, `N-ary Tree`, path resolver | `HashMap`, `N-ary Tree` | `mkdir`, `touch`, `ls`, `cd`, `pwd` |
| **M2** | `Stack`, `DoublyLinkedList` + `LRUCache`, file content, `cd -`, atomic `rm`/`rm -r` + `undo`, `stats` | `Stack`, `Doubly-Linked List` | `write`, `cat`, `rm`, `rm -r`, `undo`, `cd -`, `stats` |
| **M3** | `DirectedGraph` + DFS cycle detection, `ln -s`, symlink resolution & `ELOOP` | `Graph (DFS)` | `ln -s` (+ symlink-aware `cat`, `cd`, `ls`, `rm`) |
| **M4** | `Queue` (BFS `find`), `PrefixTrie` (`autocomplete`), `BinaryHeap` (`du --top K`) | `Queue`, `Prefix Trie`, `Binary Heap` | `find`, `autocomplete`, `du` |
| **M5** | Interactive `shlex` REPL (`__main__.py`), break-it stress tests, final Obsidian viva guide | Integration & Stress Tests | Full interactive `minifs` CLI |

---

## 8. Builder-Level Decisions (Defaults We'll Follow Unless Changed)

- **Monotonic `mtime`:** Use an integer logical clock (`self._clock += 1`) inside `VirtualFileSystem` alongside or instead of `time.time()` for `mtime` ordering so rapid operations in the same millisecond (and deterministic unit tests) always have strict, reproducible `mtime` order.
- **Root protection:** `rm /` and `rm -r /` always raise `InvalidOperationError` (`EINVAL`).
- **Symlink relative targets:** Resolve relative symlink targets against the symlink's parent directory (matching POSIX).
- **Obsidian Vault Notes:** Saved under `/data/Self-Learn/Notes/04-DSA-MiniFS/` (one detailed milestone note per milestone + viva cheat sheet), and linked from `/data/Self-Learn/Notes/Home.md`.
