import pytest

from minifs.core.heap import MaxHeap


def test_max_heap_push_pop_and_duplicates() -> None:
    heap: MaxHeap[int] = MaxHeap()
    for val in [3, 10, 1, 10, 7, 25, 4]:
        heap.push(val)

    assert len(heap) == 7
    assert heap.peek() == 25

    extracted = [heap.pop() for _ in range(len(heap))]
    assert extracted == [25, 10, 10, 7, 4, 3, 1]
    assert heap.is_empty()


def test_max_heap_custom_key_and_top_k() -> None:
    files = [("a.txt", 100), ("b.txt", 500), ("c.txt", 250), ("d.txt", 50)]
    heap: MaxHeap[tuple[str, int]] = MaxHeap(key=lambda item: item[1])
    for f in files:
        heap.push(f)

    assert heap.top_k(2) == [("b.txt", 500), ("c.txt", 250)]
    assert heap.top_k(0) == []

    # Oversized K returns remaining elements safely without crashing
    heap2: MaxHeap[tuple[str, int]] = MaxHeap(key=lambda item: item[1])
    heap2.push(("only.txt", 42))
    assert heap2.top_k(10) == [("only.txt", 42)]


def test_max_heap_empty_errors() -> None:
    heap: MaxHeap[int] = MaxHeap()
    with pytest.raises(IndexError):
        heap.pop()
    with pytest.raises(IndexError):
        heap.peek()
