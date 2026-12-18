import pytest

from minifs.core.hashmap import HashMap


class _CollidingKey:
    """Test helper that forces all instances into the same hash bucket."""

    def __init__(self, label: str) -> None:
        self.label = label

    def __hash__(self) -> int:
        return 42

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _CollidingKey) and self.label == other.label


def test_put_get_and_overwrite() -> None:
    hm: HashMap[str, int] = HashMap()
    hm.put("alpha", 1)
    hm.put("beta", 2)
    assert hm.get("alpha") == 1
    assert hm.get("beta") == 2
    assert hm.get("missing") is None
    assert hm.get("missing", -1) == -1
    assert len(hm) == 2

    hm.put("alpha", 99)
    assert hm.get("alpha") == 99
    assert len(hm) == 2


def test_contains_and_delete() -> None:
    hm: HashMap[str, str] = HashMap()
    hm.put("k", "v")
    assert "k" in hm
    assert hm.contains("k")
    assert "missing" not in hm

    removed = hm.delete("k")
    assert removed == "v"
    assert "k" not in hm
    assert len(hm) == 0

    with pytest.raises(KeyError):
        hm.delete("k")


def test_collision_chain_insert_lookup_and_mid_chain_delete() -> None:
    hm: HashMap[_CollidingKey, int] = HashMap(initial_capacity=8)
    k1, k2, k3 = _CollidingKey("a"), _CollidingKey("b"), _CollidingKey("c")
    hm.put(k1, 10)
    hm.put(k2, 20)
    hm.put(k3, 30)
    assert len(hm) == 3

    # Delete middle node in the collision chain
    assert hm.delete(k2) == 20
    assert len(hm) == 2
    assert hm.get(k1) == 10
    assert hm.get(k2) is None
    assert hm.get(k3) == 30

    # Delete head & tail
    assert hm.delete(k3) == 30
    assert hm.delete(k1) == 10
    assert len(hm) == 0


def test_dynamic_resizing_preserves_all_entries() -> None:
    hm: HashMap[int, str] = HashMap(initial_capacity=4, load_factor=0.75)
    for i in range(250):
        hm.put(i, f"val-{i}")

    assert len(hm) == 250
    assert hm.capacity >= 256
    for i in range(250):
        assert hm.get(i) == f"val-{i}"


def test_keys_values_items_and_clear() -> None:
    hm: HashMap[str, int] = HashMap()
    hm.put("x", 1)
    hm.put("y", 2)
    assert sorted(hm.keys()) == ["x", "y"]
    assert sorted(hm.values()) == [1, 2]
    assert sorted(hm.items()) == [("x", 1), ("y", 2)]

    hm.clear()
    assert len(hm) == 0
    assert hm.keys() == []
