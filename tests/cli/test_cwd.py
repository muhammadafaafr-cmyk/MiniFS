"""Tests for the `--cwd` CLI startup flag and snapshot non-mutation guarantees."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from minifs.__main__ import main
from minifs.fs.persistence import load_snapshot, save_snapshot
from minifs.fs.vfs import VirtualFileSystem


def _build_fixture_snapshot(state_path: Path) -> None:
    vfs = VirtualFileSystem()
    vfs.mkdir("/proj/src", parents=True)
    vfs.write("/file.txt", "hello")
    vfs.ln_s("/proj/src", "/link_src")
    vfs.ln_s("/loop_b", "/loop_a")
    vfs.ln_s("/loop_a", "/loop_b")
    save_snapshot(vfs, state_path)


def _run_cli(*args: str, stdin_text: str = "pwd\nexit\n") -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "minifs", *args],
        input=stdin_text,
        text=True,
        capture_output=True,
        check=False,
        timeout=10,
    )


def test_cwd_ephemeral_valid_root_starts_shell() -> None:
    proc = _run_cli("--ephemeral", "--cwd", "/")
    assert proc.returncode == 0
    assert "minifs:/$" in proc.stdout


def test_cwd_state_valid_directory_and_non_mutation(tmp_path: Path) -> None:
    state_file = tmp_path / "state.json"
    _build_fixture_snapshot(state_file)
    original_bytes = state_file.read_bytes()

    proc = _run_cli("--state", str(state_file), "--cwd", "/proj/src")
    assert proc.returncode == 0
    assert "minifs:/proj/src$" in proc.stdout

    # Startup --cwd must not mutate state.json unless a mutating command runs
    assert state_file.read_bytes() == original_bytes
    assert load_snapshot(state_file).pwd() == "/"


def test_cwd_state_follows_valid_dir_symlink(tmp_path: Path) -> None:
    state_file = tmp_path / "state.json"
    _build_fixture_snapshot(state_file)

    proc = _run_cli("--state", str(state_file), "--cwd", "/link_src")
    assert proc.returncode == 0
    assert "minifs:/proj/src$" in proc.stdout


@pytest.mark.parametrize(
    ("cwd_arg", "expected_err"),
    [
        ("/missing", "ENOENT"),
        ("/file.txt", "ENOTDIR"),
        ("/loop_a", "ELOOP"),
        ("", "EINVAL"),
    ],
)
def test_cwd_invalid_paths_exit_one_with_error(
    tmp_path: Path, cwd_arg: str, expected_err: str
) -> None:
    state_file = tmp_path / "state.json"
    _build_fixture_snapshot(state_file)
    original_bytes = state_file.read_bytes()

    proc = _run_cli("--state", str(state_file), "--cwd", cwd_arg)
    assert proc.returncode == 1
    assert expected_err in proc.stderr
    assert state_file.read_bytes() == original_bytes


def test_cwd_ephemeral_missing_path_exits_one() -> None:
    proc = _run_cli("--ephemeral", "--cwd", "/missing")
    assert proc.returncode == 1
    assert "ENOENT" in proc.stderr


def test_cwd_main_unit_ephemeral_nested_dir(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify unit-level main() wiring with --ephemeral --cwd /proj/src."""
    captured: dict[str, object] = {}

    class SeededVFS(VirtualFileSystem):
        def __init__(self, cache_capacity: int = 4) -> None:
            super().__init__(cache_capacity=cache_capacity)
            self.mkdir("/proj/src", parents=True)

    class FakeShell:
        def __init__(self, vfs: VirtualFileSystem, state_path: Path | None = None) -> None:
            captured["pwd"] = vfs.pwd()
            captured["state_path"] = state_path

        def run(self) -> None:
            captured["ran"] = True

    monkeypatch.setattr("minifs.__main__.VirtualFileSystem", SeededVFS)
    monkeypatch.setattr("minifs.__main__.Shell", FakeShell)
    monkeypatch.setattr(sys, "argv", ["minifs", "--ephemeral", "--cwd", "/proj/src"])

    main()
    assert captured == {"pwd": "/proj/src", "state_path": None, "ran": True}
