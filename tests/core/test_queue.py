import pytest

from minifs.core.queue import Queue


def test_queue_fifo_enqueue_dequeue_peek() -> None:
    q: Queue[str] = Queue()
    assert q.is_empty()
    assert len(q) == 0

    q.enqueue("first")
    q.enqueue("second")
    q.enqueue("third")
    assert len(q) == 3
    assert q.peek() == "first"

    assert q.dequeue() == "first"
    assert q.dequeue() == "second"
    q.enqueue("fourth")
    assert q.dequeue() == "third"
    assert q.dequeue() == "fourth"
    assert q.is_empty()
    assert len(q) == 0


def test_queue_empty_errors() -> None:
    q: Queue[int] = Queue()
    with pytest.raises(IndexError):
        q.dequeue()
    with pytest.raises(IndexError):
        q.peek()
