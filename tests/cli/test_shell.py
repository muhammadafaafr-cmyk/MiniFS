import os
import pty
import re
import select
import subprocess
import sys
import time
from pathlib import Path

from minifs.cli.shell import Shell
from minifs.fs.persistence import load_snapshot
from minifs.fs.vfs import VirtualFileSystem


def test_shell_end_to_end_commands() -> None:
    shell = Shell(VirtualFileSystem(cache_capacity=2))

    assert shell.execute("pwd") == "/"
    assert shell.execute("mkdir -p /proj/src") == ""
    assert shell.execute('write /proj/src/main.py "print(\'hello world\')"') == ""
    assert shell.execute("cat /proj/src/main.py") == "print('hello world')"
    assert shell.execute("cd /proj") == "/proj"
    assert shell.execute("ls") == "src"
    assert shell.execute("cd -") == "/"

    # Symlink + ELOOP formatting
    assert shell.execute("ln -s /b /a") == ""
    assert shell.execute("ln -s /a /b") == ""
    out = shell.execute("cat /a")
    assert "ELOOP:" in out and "/a -> /b -> /a" in out

    # Search, autocomplete, du, rm, undo, stats
    assert shell.execute("find /proj *.py") == "/proj/src/main.py"
    assert shell.execute("autocomplete main") == "/proj/src/main.py"
    du_out = shell.execute("du /proj --top 3 --by size")
    assert "/proj/src/main.py" in du_out

    assert shell.execute("rm /proj/src/main.py") == ""
    assert "Restored: /proj/src/main.py" in shell.execute("undo")

    stats_out = shell.execute("stats")
    assert "Inodes:" in stats_out
    assert "LRU Cache:" in stats_out


def test_shell_error_and_unknown_command_handling() -> None:
    shell = Shell()
    assert "Unknown command" in shell.execute("foobar")
    assert "Usage:" in shell.execute("mkdir")
    assert "Usage:" in shell.execute("ln /a /b")
    assert "ENOENT:" in shell.execute("cat /nope.txt")
    assert "Invalid syntax" in shell.execute('write /a.txt "unterminated')
    assert shell.execute("") == ""
    assert "MiniFS commands:" in shell.execute("help")


def test_shell_tab_completion_uses_prefix_trie_and_commands() -> None:
    shell = Shell()
    shell.execute("mkdir Downloads Documents Projects")
    shell.execute("write /Documents/notes.txt hello")

    # Command completion
    assert shell.complete_candidates("au", is_command=True) == ["autocomplete"]
    assert "mkdir" in shell.complete_candidates("m", is_command=True)

    # Path completion in cwd via PrefixTrie (cd Dow<Tab> -> Downloads)
    assert shell.complete_candidates("Dow", is_command=False) == ["Downloads"]
    assert shell.complete_candidates("Do", is_command=False) == ["Documents", "Downloads"]

    # Absolute path completion
    assert shell.complete_candidates("/Documents/no", is_command=False) == ["/Documents/notes.txt"]

    # readline completer state protocol
    assert shell.complete("Dow", 0) == "Downloads"
    assert shell.complete("Dow", 1) is None


def test_shell_multi_mkdir_and_ls_long_flag() -> None:
    shell = Shell()
    assert shell.execute("mkdir Pictures Games Music") == ""
    assert shell.execute("ls") == "Games\nMusic\nPictures"

    shell.execute("write /Games/score.txt 100")
    shell.execute("ln -s /Games/score.txt /top_score")
    out = shell.execute("ls -la")
    assert "Date Modified" in out
    assert "Games/" in out
    assert "top_score -> /Games/score.txt" in out

    # Verify formatted date pattern like "19 Dec 01:19" or " 7 Dec 19:51"
    assert re.search(r"[ \d]\d [A-Z][a-z]{2} \d{2}:\d{2}", out)

    stat_out = shell.execute("stat /Games/score.txt")
    assert "Modified:" in stat_out
    assert re.search(r"[ \d]\d [A-Z][a-z]{2} \d{2}:\d{2}:\d{2} \(seq #\d+\)", stat_out)

    du_out = shell.execute("du /Games --top 2")
    assert re.search(r"[ \d]\d [A-Z][a-z]{2} \d{2}:\d{2}", du_out)


def test_shell_live_pty_tab_autocompletion() -> None:
    """End-to-end PTY test proving real <Tab> keystrokes complete paths & commands."""
    master_fd, slave_fd = pty.openpty()
    proc = subprocess.Popen(
        [sys.executable, "-m", "minifs", "--ephemeral"],
        stdin=slave_fd,
        stdout=slave_fd,
        stderr=slave_fd,
        close_fds=True,
    )
    os.close(slave_fd)

    def read_available(timeout: float = 0.4) -> str:
        chunks: list[bytes] = []
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            r, _, _ = select.select([master_fd], [], [], remaining)
            if not r:
                break
            try:
                data = os.read(master_fd, 4096)
                if not data:
                    break
                chunks.append(data)
            except OSError:
                break
        return b"".join(chunks).decode("utf-8", errors="replace")

    try:
        read_available(0.6)
        os.write(master_fd, b"mkdir Documents Downloads Pictures Games\n")
        read_available(0.3)

        # Type `cd Pic<Tab><Enter>` -> must complete to `cd Pictures` and change dir!
        os.write(master_fd, b"cd Pic\t")
        time.sleep(0.2)
        os.write(master_fd, b"\n")
        out_cd = read_available(0.4)

        os.write(master_fd, b"pwd\n")
        out_pwd = read_available(0.3)

        os.write(master_fd, b"exit\n")
        proc.wait(timeout=3)
    finally:
        os.close(master_fd)
        if proc.poll() is None:
            proc.kill()

    assert "ENOENT" not in out_cd, f"Tab completion failed; output was:\n{out_cd}"
    assert "/Pictures" in out_pwd, f"Expected cwd /Pictures; got:\n{out_pwd}"


def test_shell_extended_commands_and_autosave_persistence(tmp_path: Path) -> None:
    snap = tmp_path / "minifs_state.json"

    s1 = Shell(load_snapshot(snap), state_path=snap)
    assert s1.execute("mkdir -p /notes/dsa") == ""
    assert s1.execute('write /notes/dsa/plan.txt "learn trees"') == ""
    assert s1.execute('append /notes/dsa/plan.txt "learn graphs"') == ""
    assert s1.execute("cp /notes/dsa/plan.txt /notes/plan_copy.txt") == ""
    assert s1.execute("mv /notes/plan_copy.txt /notes/backup.txt") == "/notes/backup.txt"

    tree_out = s1.execute("tree /notes")
    assert "/notes/" in tree_out and "backup.txt" in tree_out

    stat_out = s1.execute("stat /notes/dsa/plan.txt")
    assert "Inode:" in stat_out and "Type:" in stat_out

    grep_out = s1.execute("grep graphs /notes")
    assert "/notes/dsa/plan.txt:2: learn graphs" in grep_out

    # Start brand-new Shell from disk snapshot (simulating restart after Ctrl+C)
    s2 = Shell(load_snapshot(snap), state_path=snap)
    assert s2.execute("cat /notes/dsa/plan.txt") == "learn trees\nlearn graphs"
    assert s2.execute("cat /notes/backup.txt") == "learn trees\nlearn graphs"

    # Reset clears both memory and persisted state
    assert "reset" in s2.execute("reset").lower()
    s3 = Shell(load_snapshot(snap), state_path=snap)
    assert s3.execute("ls /") == ""



