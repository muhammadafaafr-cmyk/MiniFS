import pytest

from minifs.core.stack import Stack


def test_stack_lifo_push_pop_peek() -> None:
    s: Stack[str] = Stack()
    assert s.is_empty()
    assert len(s) == 0

    s.push("first")
    s.push("second")
    s.push("third")
    assert len(s) == 3
    assert not s.is_empty()
    assert s.peek() == "third"
    assert len(s) == 3

    assert s.pop() == "third"
    assert s.pop() == "second"
    assert s.pop() == "first"
    assert s.is_empty()


def test_stack_empty_errors() -> None:
    s: Stack[int] = Stack()
    with pytest.raises(IndexError):
        s.pop()
    with pytest.raises(IndexError):
        s.peek()
