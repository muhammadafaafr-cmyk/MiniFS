# MiniFS

An **In-Memory Linux Virtual File System & Search CLI** built in Python 3.12 (`uv`) for a BS CS 3rd-Semester Data Structures & Algorithms (DSA) Final Project.

Every core data structure in `src/minifs/core/` is implemented **100% from scratch** — zero Python `dict`, `heapq`, `collections.deque`, `OrderedDict`, or external DSA libraries (enforced mechanically by an AST purity test in `tests/test_stress_and_purity.py`).

## Core Data Structures (All From Scratch)

| Data Structure | Module | Filesystem Role | Complexity |
|---|---|---|---|
| **Separate-Chaining HashMap** | `src/minifs/core/hashmap.py` | Inode table, LRU index, Tree children, Trie edges, Graph adjacency | $O(1)$ avg `put`/`get`/`delete`, $2\times$ resize at `0.75` |
| **N-ary Tree** | `src/minifs/core/tree.py` | Hierarchical directory & file namespace (`/home/user/...`) | $O(1)$ child lookup, $O(D)$ path walk |
| **LIFO Stack** | `src/minifs/core/stack.py` | `cd -` directory history & atomic `rm`/`rm -r` `undo` | $O(1)$ `push`/`pop`/`peek` |
| **Doubly-Linked List (+ HashMap)** | `src/minifs/core/linked_list.py` | Sentinel-based $O(1)$ LRU cache for recently accessed files | $O(1)$ `get`/`put`/`evict`/`invalidate` |
| **Directed Graph + DFS** | `src/minifs/core/graph.py` | Symbolic links (`ln -s`) & `ELOOP` circular link detection | $O(L)$ chain resolution with exact cycle path |
| **FIFO Queue (Linked)** | `src/minifs/core/queue.py` | `find` level-order BFS directory traversal | $O(1)$ `enqueue`/`dequeue`, $O(V)$ BFS |
| **Prefix Trie (Multi-Inode)** | `src/minifs/core/trie.py` | Global `autocomplete <prefix>` with duplicate-filename safety | $O(L)$ insert/delete, $O(L + M)$ prefix search |
| **Binary Max-Heap** | `src/minifs/core/heap.py` | `du [path] --top K [--by size\|mtime]` file ranking | $O(\log N)$ push/pop, $O(K \log N)$ top-K |

## Quick Start

```bash
# Clone and run the interactive shell
uv run minifs --cache-size 4

# Run tests (43 tests including AST core-purity gate & 500-file stress tests)
uv run pytest -v

# Run linter
uv run ruff check .
```

## Supported Shell Commands

- `mkdir [-p] <path>`, `touch <path>`, `write <path> <text>`, `cat <path>`
- `ls [path]`, `cd <path | ->`, `pwd`
- `rm [-r] <path>`, `undo` (atomic subtree restore with safe conflict refusal)
- `ln -s <target> <link>` (Linux-faithful dangling/cyclic links with DFS `ELOOP`)
- `find [path] <pattern>` (BFS substring or glob matching)
- `autocomplete <prefix>` (Prefix Trie global lookup)
- `du [path] [--top K] [--by size|mtime]` (Binary Max-Heap top-K ranking)
- `stats`, `help`, `exit` / `quit`
