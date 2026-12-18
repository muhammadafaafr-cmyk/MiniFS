from minifs.cli.shell import Shell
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
    assert "Games" in out
    assert "top_score -> /Games/score.txt" in out

