import ast
from pathlib import Path

import pytest

from minifs.fs.errors import SymlinkLoopError
from minifs.fs.vfs import VirtualFileSystem

CORE_DIR = Path(__file__).resolve().parents[1] / "src" / "minifs" / "core"
FORBIDDEN_IMPORTS = {"heapq", "collections", "networkx"}


def test_core_ast_purity_zero_dict_or_forbidden_stdlib_dsas() -> None:
    """Prove mechanically via AST that src/minifs/core/ has zero dict or stdlib DSA shortcuts."""
    core_files = sorted(CORE_DIR.glob("*.py"))
    assert len(core_files) >= 9  # __init__.py + 8 core DSA modules

    for path in core_files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            assert not isinstance(node, ast.Dict), f"dict literal found in {path.name}"
            assert not isinstance(node, ast.DictComp), f"dict comprehension in {path.name}"
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                assert node.func.id != "dict", f"dict() call found in {path.name}"
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    assert top not in FORBIDDEN_IMPORTS, (
                        f"Forbidden import '{alias.name}' in {path.name}"
                    )
            if isinstance(node, ast.ImportFrom) and node.module:
                # Allow typing-only `collections.abc` (Callable), forbid `collections` DSAs
                if node.module == "collections.abc":
                    continue
                top = node.module.split(".")[0]
                assert top not in FORBIDDEN_IMPORTS, (
                    f"Forbidden import from '{node.module}' in {path.name}"
                )


def test_break_it_scale_500_files_symlink_chain_and_bulk_undo() -> None:
    vfs = VirtualFileSystem(cache_capacity=4)

    # Create 25 directories x 20 files = 500 files + 25 dirs
    for d in range(25):
        vfs.mkdir(f"/cluster/d{d:02d}", parents=True)
        for f in range(20):
            size = (d * 20 + f + 1) * 3
            vfs.write(f"/cluster/d{d:02d}/log_{f:02d}.dat", "x" * size)

    # BFS find matches all 25 log_00.dat files
    assert len(vfs.find("log_00.dat", path="/cluster")) == 25

    # PrefixTrie autocomplete matches all 500 log_* files
    assert len(vfs.autocomplete("log_")) == 500

    # Binary MaxHeap du --top 10 returns strictly descending sizes
    top10 = vfs.du("/cluster", top=10, by="size")
    assert len(top10) == 10
    sizes = [sz for _, sz, _ in top10]
    assert sizes == sorted(sizes, reverse=True)
    assert sizes[0] == 500 * 3

    # 50-hop circular symlink chain raises ELOOP cleanly without RecursionError
    vfs.mkdir("/loops")
    for i in range(50):
        nxt = (i + 1) % 50
        vfs.ln_s(f"/loops/n{nxt}", f"/loops/n{i}")
    with pytest.raises(SymlinkLoopError, match=r"/loops/n0 -> /loops/n1"):
        vfs.cat("/loops/n0")

    # Bulk rm -r + atomic undo restores all 500 files and Trie/Inode indexes
    vfs.rm("/cluster", recursive=True)
    assert vfs.autocomplete("log_") == []
    assert vfs.undo() == "/cluster"
    assert len(vfs.autocomplete("log_")) == 500
    assert vfs.du("/cluster", top=1, by="size")[0][1] == 500 * 3
