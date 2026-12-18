"""From-scratch Directed Graph with DFS cycle detection for symbolic links."""

from __future__ import annotations

from minifs.core.hashmap import HashMap


class DirectedGraph:
    """Directed graph (out-degree <= 1 per symlink) backed by custom HashMap + DFS."""

    def __init__(self) -> None:
        self._edges: HashMap[str, str] = HashMap(initial_capacity=16)

    def add_edge(self, src: str, dst: str) -> None:
        self._edges.put(src, dst)

    def remove_node(self, src: str) -> None:
        if self._edges.contains(src):
            self._edges.delete(src)

    def get_target(self, src: str) -> str | None:
        return self._edges.get(src)

    def resolve_chain(self, start: str) -> tuple[str, list[str] | None]:
        """DFS traversal from `start` returning (final_target, None) or ("", cycle_path)."""
        visiting: HashMap[str, bool] = HashMap(initial_capacity=16)
        path: list[str] = []
        curr = start

        while True:
            if visiting.contains(curr):
                path.append(curr)
                return "", path
            visiting.put(curr, True)
            path.append(curr)

            nxt = self._edges.get(curr)
            if nxt is None:
                return curr, None
            curr = nxt

    def __len__(self) -> int:
        return len(self._edges)
