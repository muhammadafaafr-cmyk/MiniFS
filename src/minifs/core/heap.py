"""From-scratch array-backed Binary Max-Heap with custom comparison key."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any


class MaxHeap[T]:
    """Binary Max-Heap supporting O(log N) push/pop and O(K log N) top_k extraction."""

    def __init__(self, key: Callable[[T], Any] | None = None) -> None:
        self._data: list[T] = []
        self._key: Callable[[T], Any] = key if key is not None else lambda x: x

    def _priority(self, idx: int) -> Any:
        return self._key(self._data[idx])

    def _sift_up(self, idx: int) -> None:
        while idx > 0:
            parent = (idx - 1) // 2
            if self._priority(idx) > self._priority(parent):
                self._data[idx], self._data[parent] = self._data[parent], self._data[idx]
                idx = parent
            else:
                break

    def _sift_down(self, idx: int) -> None:
        n = len(self._data)
        while True:
            left = 2 * idx + 1
            right = 2 * idx + 2
            largest = idx

            if left < n and self._priority(left) > self._priority(largest):
                largest = left
            if right < n and self._priority(right) > self._priority(largest):
                largest = right

            if largest == idx:
                break
            self._data[idx], self._data[largest] = self._data[largest], self._data[idx]
            idx = largest

    def push(self, item: T) -> None:
        self._data.append(item)
        self._sift_up(len(self._data) - 1)

    def pop(self) -> T:
        if not self._data:
            raise IndexError("pop from empty MaxHeap")
        top = self._data[0]
        last = self._data.pop()
        if self._data:
            self._data[0] = last
            self._sift_down(0)
        return top

    def peek(self) -> T:
        if not self._data:
            raise IndexError("peek from empty MaxHeap")
        return self._data[0]

    def top_k(self, k: int) -> list[T]:
        if k <= 0:
            return []
        result: list[T] = []
        limit = min(k, len(self._data))
        for _ in range(limit):
            result.append(self.pop())
        return result

    def is_empty(self) -> bool:
        return len(self._data) == 0

    def __len__(self) -> int:
        return len(self._data)
