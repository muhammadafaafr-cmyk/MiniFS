"""From-scratch Separate-Chaining HashMap with dynamic resizing."""

from __future__ import annotations


class _BucketNode[K, V]:
    """Singly-linked node stored inside a hash bucket chain."""

    __slots__ = ("key", "value", "next")

    def __init__(self, key: K, value: V, next_node: _BucketNode[K, V] | None = None) -> None:
        self.key = key
        self.value = value
        self.next = next_node


class HashMap[K, V]:
    """Hash table using separate chaining and 2x dynamic resizing."""

    def __init__(self, initial_capacity: int = 16, load_factor: float = 0.75) -> None:
        if initial_capacity < 1:
            raise ValueError("initial_capacity must be >= 1")
        if not (0.0 < load_factor <= 1.0):
            raise ValueError("load_factor must be in (0.0, 1.0]")
        self._capacity = initial_capacity
        self._load_factor = load_factor
        self._buckets: list[_BucketNode[K, V] | None] = [None] * self._capacity
        self._size = 0

    @property
    def capacity(self) -> int:
        return self._capacity

    def _index(self, key: K) -> int:
        return hash(key) % self._capacity

    def _resize(self, new_capacity: int) -> None:
        old_buckets = self._buckets
        self._capacity = new_capacity
        self._buckets = [None] * new_capacity
        for head in old_buckets:
            node = head
            while node is not None:
                nxt = node.next
                idx = self._index(node.key)
                node.next = self._buckets[idx]
                self._buckets[idx] = node
                node = nxt

    def put(self, key: K, value: V) -> None:
        idx = self._index(key)
        node = self._buckets[idx]
        while node is not None:
            if node.key == key:
                node.value = value
                return
            node = node.next

        if (self._size + 1) / self._capacity > self._load_factor:
            self._resize(self._capacity * 2)
            idx = self._index(key)

        self._buckets[idx] = _BucketNode(key, value, self._buckets[idx])
        self._size += 1

    def get(self, key: K, default: V | None = None) -> V | None:
        node = self._buckets[self._index(key)]
        while node is not None:
            if node.key == key:
                return node.value
            node = node.next
        return default

    def contains(self, key: K) -> bool:
        node = self._buckets[self._index(key)]
        while node is not None:
            if node.key == key:
                return True
            node = node.next
        return False

    def __contains__(self, key: K) -> bool:
        return self.contains(key)

    def delete(self, key: K) -> V:
        idx = self._index(key)
        prev: _BucketNode[K, V] | None = None
        node = self._buckets[idx]
        while node is not None:
            if node.key == key:
                if prev is None:
                    self._buckets[idx] = node.next
                else:
                    prev.next = node.next
                self._size -= 1
                return node.value
            prev = node
            node = node.next
        raise KeyError(key)

    def keys(self) -> list[K]:
        result: list[K] = []
        for head in self._buckets:
            node = head
            while node is not None:
                result.append(node.key)
                node = node.next
        return result

    def values(self) -> list[V]:
        result: list[V] = []
        for head in self._buckets:
            node = head
            while node is not None:
                result.append(node.value)
                node = node.next
        return result

    def items(self) -> list[tuple[K, V]]:
        result: list[tuple[K, V]] = []
        for head in self._buckets:
            node = head
            while node is not None:
                result.append((node.key, node.value))
                node = node.next
        return result

    def clear(self) -> None:
        self._buckets = [None] * self._capacity
        self._size = 0

    def __len__(self) -> int:
        return self._size
