"""From-scratch singly-linked FIFO Queue with O(1) enqueue and dequeue."""

from __future__ import annotations


class _QueueNode[T]:
    __slots__ = ("value", "next")

    def __init__(self, value: T) -> None:
        self.value = value
        self.next: _QueueNode[T] | None = None


class Queue[T]:
    """First-In, First-Out (FIFO) queue avoiding O(N) list.pop(0) shifts."""

    def __init__(self) -> None:
        self._head: _QueueNode[T] | None = None
        self._tail: _QueueNode[T] | None = None
        self._size = 0

    def enqueue(self, item: T) -> None:
        node = _QueueNode(item)
        if self._tail is None:
            self._head = node
            self._tail = node
        else:
            self._tail.next = node
            self._tail = node
        self._size += 1

    def dequeue(self) -> T:
        if self._head is None:
            raise IndexError("dequeue from empty Queue")
        value = self._head.value
        self._head = self._head.next
        if self._head is None:
            self._tail = None
        self._size -= 1
        return value

    def peek(self) -> T:
        if self._head is None:
            raise IndexError("peek from empty Queue")
        return self._head.value

    def is_empty(self) -> bool:
        return self._size == 0

    def __len__(self) -> int:
        return self._size
