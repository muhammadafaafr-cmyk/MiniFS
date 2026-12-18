"""From-scratch DoublyLinkedList (with sentinels) and O(1) LRUCache."""

from __future__ import annotations

from minifs.core.hashmap import HashMap


class DLLNode[K, V]:
    """Node in a doubly-linked list."""

    __slots__ = ("key", "value", "prev", "next")

    def __init__(self, key: K, value: V) -> None:
        self.key = key
        self.value = value
        self.prev: DLLNode[K, V] | None = None
        self.next: DLLNode[K, V] | None = None


class DoublyLinkedList[K, V]:
    """Doubly-linked list using dummy head/tail sentinels for branchless O(1) splicing."""

    def __init__(self) -> None:
        self._head: DLLNode[K, V] = DLLNode(None, None)  # type: ignore[arg-type]
        self._tail: DLLNode[K, V] = DLLNode(None, None)  # type: ignore[arg-type]
        self._head.next = self._tail
        self._tail.prev = self._head
        self._size = 0

    def prepend_node(self, node: DLLNode[K, V]) -> None:
        first = self._head.next
        assert first is not None
        node.prev = self._head
        node.next = first
        self._head.next = node
        first.prev = node
        self._size += 1

    def remove_node(self, node: DLLNode[K, V]) -> None:
        prev_node = node.prev
        next_node = node.next
        if prev_node is None or next_node is None:
            return
        prev_node.next = next_node
        next_node.prev = prev_node
        node.prev = None
        node.next = None
        self._size -= 1

    def move_to_front(self, node: DLLNode[K, V]) -> None:
        self.remove_node(node)
        self.prepend_node(node)

    def pop_tail(self) -> DLLNode[K, V] | None:
        if self._size == 0:
            return None
        lru = self._tail.prev
        assert lru is not None and lru is not self._head
        self.remove_node(lru)
        return lru

    def to_list(self) -> list[tuple[K, V]]:
        result: list[tuple[K, V]] = []
        curr = self._head.next
        while curr is not None and curr is not self._tail:
            result.append((curr.key, curr.value))
            curr = curr.next
        return result

    def __len__(self) -> int:
        return self._size


class LRUCache[K, V]:
    """O(1) Least Recently Used cache combining custom HashMap + DoublyLinkedList."""

    def __init__(self, capacity: int = 4) -> None:
        if capacity < 1:
            raise ValueError("capacity must be >= 1")
        self._capacity = capacity
        self._list: DoublyLinkedList[K, V] = DoublyLinkedList()
        self._index: HashMap[K, DLLNode[K, V]] = HashMap(initial_capacity=max(8, capacity * 2))
        self._hits = 0
        self._misses = 0
        self._evictions = 0

    @property
    def capacity(self) -> int:
        return self._capacity

    @property
    def hits(self) -> int:
        return self._hits

    @property
    def misses(self) -> int:
        return self._misses

    @property
    def evictions(self) -> int:
        return self._evictions

    def get(self, key: K) -> V | None:
        node = self._index.get(key)
        if node is None:
            self._misses += 1
            return None
        self._hits += 1
        self._list.move_to_front(node)
        return node.value

    def put(self, key: K, value: V) -> K | None:
        existing = self._index.get(key)
        if existing is not None:
            existing.value = value
            self._list.move_to_front(existing)
            return None

        evicted_key: K | None = None
        if len(self._list) >= self._capacity:
            tail = self._list.pop_tail()
            if tail is not None:
                self._index.delete(tail.key)
                self._evictions += 1
                evicted_key = tail.key

        node = DLLNode(key, value)
        self._list.prepend_node(node)
        self._index.put(key, node)
        return evicted_key

    def invalidate(self, key: K) -> bool:
        node = self._index.get(key)
        if node is None:
            return False
        self._index.delete(key)
        self._list.remove_node(node)
        return True

    def order(self) -> list[K]:
        return [key for key, _ in self._list.to_list()]

    def __len__(self) -> int:
        return len(self._list)
