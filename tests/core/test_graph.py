from minifs.core.graph import DirectedGraph


def test_graph_single_and_multihop_resolution() -> None:
    g = DirectedGraph()
    g.add_edge("/a", "/b")
    g.add_edge("/b", "/c")
    g.add_edge("/c", "/real.txt")

    target, cycle = g.resolve_chain("/a")
    assert target == "/real.txt"
    assert cycle is None
    assert g.get_target("/a") == "/b"
    assert g.get_target("/real.txt") is None


def test_graph_dfs_detects_self_loop_and_multi_node_cycles() -> None:
    g = DirectedGraph()
    g.add_edge("/self", "/self")
    target, cycle = g.resolve_chain("/self")
    assert target == ""
    assert cycle == ["/self", "/self"]

    # Tail entering a cycle: /x -> /a -> /b -> /a
    g.add_edge("/x", "/a")
    g.add_edge("/a", "/b")
    g.add_edge("/b", "/a")
    target2, cycle2 = g.resolve_chain("/x")
    assert target2 == ""
    assert cycle2 == ["/x", "/a", "/b", "/a"]


def test_graph_remove_node_breaks_cycle() -> None:
    g = DirectedGraph()
    g.add_edge("/a", "/b")
    g.add_edge("/b", "/a")
    _, cycle = g.resolve_chain("/a")
    assert cycle == ["/a", "/b", "/a"]

    g.remove_node("/b")
    target, cycle_after = g.resolve_chain("/a")
    assert target == "/b"
    assert cycle_after is None
