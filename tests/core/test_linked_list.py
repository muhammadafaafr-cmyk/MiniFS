import pytest

from minifs.core.linked_list import DLLNode, DoublyLinkedList, LRUCache


def test_doubly_linked_list_pointer_operations() -> None:
    dll: DoublyLinkedList[str, int] = DoublyLinkedList()
    assert len(dll) == 0
    assert dll.pop_tail() is None

    n1 = DLLNode("a", 1)
    n2 = DLLNode("b", 2)
    n3 = DLLNode("c", 3)

    dll.prepend_node(n1)
    dll.prepend_node(n2)
    dll.prepend_node(n3)
    assert dll.to_list() == [("c", 3), ("b", 2), ("a", 1)]
    assert len(dll) == 3

    dll.move_to_front(n1)
    assert dll.to_list() == [("a", 1), ("c", 3), ("b", 2)]

    dll.remove_node(n3)
    assert dll.to_list() == [("a", 1), ("b", 2)]
    assert len(dll) == 2

    evicted = dll.pop_tail()
    assert evicted is n2
    assert dll.to_list() == [("a", 1)]
    assert len(dll) == 1


def test_lru_cache_hits_misses_evictions_and_invalidation() -> None:
    with pytest.raises(ValueError):
        LRUCache(capacity=0)

    cache: LRUCache[int, str] = LRUCache(capacity=2)
    assert cache.get(1) is None
    assert cache.misses == 1
    assert cache.hits == 0

    assert cache.put(1, "one") is None
    assert cache.put(2, "two") is None
    assert cache.order() == [2, 1]

    # Accessing 1 promotes it to MRU -> 2 becomes LRU
    assert cache.get(1) == "one"
    assert cache.hits == 1
    assert cache.order() == [1, 2]

    # Inserting 3 evicts 2
    evicted_key = cache.put(3, "three")
    assert evicted_key == 2
    assert cache.evictions == 1
    assert cache.order() == [3, 1]
    assert cache.get(2) is None

    # Updating existing key does not evict
    assert cache.put(1, "ONE") is None
    assert cache.order() == [1, 3]
    assert cache.get(1) == "ONE"

    # Invalidate removes key cleanly
    assert cache.invalidate(3) is True
    assert cache.invalidate(999) is False
    assert cache.order() == [1]
    assert len(cache) == 1
