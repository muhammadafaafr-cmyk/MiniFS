"""Thin interactive shlex-based Linux shell wrapping VirtualFileSystem."""

from __future__ import annotations

import shlex
from datetime import datetime
from pathlib import Path

try:
    import readline
except ImportError:  # pragma: no cover
    readline = None  # type: ignore[assignment]

from minifs.fs.errors import MiniFSError
from minifs.fs.inode import InodeType
from minifs.fs.persistence import save_snapshot
from minifs.fs.vfs import VirtualFileSystem

_COMMANDS = (
    "append",
    "autocomplete",
    "cat",
    "cd",
    "clear",
    "cp",
    "du",
    "exit",
    "find",
    "grep",
    "help",
    "ln",
    "ls",
    "mkdir",
    "mv",
    "pwd",
    "quit",
    "reset",
    "rm",
    "stat",
    "stats",
    "touch",
    "tree",
    "undo",
    "write",
)

_MUTATING_COMMANDS = frozenset(
    {"mkdir", "touch", "write", "append", "rm", "ln", "mv", "cp", "cd", "undo", "reset"}
)

_HELP_TEXT = """MiniFS commands:
  mkdir [-p] <path>...           Create one or more directories
  touch <path>                   Create empty file or update mtime
  write <path> <text>            Write text content to file
  append <path> <text>           Append a line of text to file
  cat <path>                     Print file content (uses LRU cache)
  ls [-l|-la] [path]             List directory entries
  tree [path]                    Visual ASCII N-ary directory tree
  stat <path>                    Inspect inode metadata and cache status
  cd <path | ->                  Change directory (or '-' for previous)
  pwd                            Print current working directory
  mv <src> <dst>                 Move or rename file/dir/symlink
  cp [-r] <src> <dst>            Copy file/symlink or directory (-r)
  rm [-r] <path>                 Remove file, symlink, or directory (-r)
  ln -s <target> <link>          Create symbolic link
  find [path] <pattern>          BFS search by filename substring or glob (*.py)
  grep <pattern> [path]          BFS search inside file contents
  autocomplete <prefix>          Prefix Trie filename lookup (also <Tab>)
  du [path] [--top K] [--by size|mtime]
                                 Binary Max-Heap top-K file ranking
  undo                           Restore last deleted file/subtree
  stats                          Show inode, stack, and LRU cache stats
  clear                          Clear terminal screen
  reset                          Wipe filesystem back to an empty '/'
  help                           Show this help
  exit | quit                    Exit MiniFS shell"""


def _format_timestamp(ts: float, include_seconds: bool = False) -> str:
    dt = datetime.fromtimestamp(ts)
    time_fmt = "%b %H:%M:%S" if include_seconds else "%b %H:%M"
    return f"{dt.day:>2} {dt.strftime(time_fmt)}"


class Shell:
    """Command parser, dispatcher, and interactive REPL with PrefixTrie Tab completion."""

    def __init__(
        self,
        vfs: VirtualFileSystem | None = None,
        state_path: Path | None = None,
    ) -> None:
        self.vfs = vfs if vfs is not None else VirtualFileSystem()
        self.state_path = state_path
        self._completion_cache: list[str] = []

    def complete_candidates(self, text: str, is_command: bool) -> list[str]:
        """Compute Tab-completion matches for commands or VFS paths via PrefixTrie."""
        if is_command:
            return [cmd for cmd in _COMMANDS if cmd.startswith(text)]

        prefix = text.rsplit("/", 1)[-1]
        all_paths = self.vfs.autocomplete(prefix)

        if text.startswith("/"):
            return [p for p in all_paths if p.startswith(text)]

        cwd = self.vfs.pwd()
        cwd_prefix = "/" if cwd == "/" else f"{cwd}/"
        local_matches = [
            p[len(cwd_prefix) :]
            for p in all_paths
            if p.startswith(cwd_prefix) and p[len(cwd_prefix) :].startswith(text)
        ]
        if local_matches:
            return sorted(local_matches)
        return [p for p in all_paths if p.rsplit("/", 1)[-1].startswith(prefix)]

    def complete(self, text: str, state: int) -> str | None:
        """Readline completer callback backed by MiniFS's PrefixTrie."""
        if state == 0:
            is_cmd = False
            if readline is not None:
                buf = readline.get_line_buffer()
                begidx = readline.get_begidx()
                is_cmd = bool(buf.strip()) and begidx == len(buf) - len(buf.lstrip())
            self._completion_cache = self.complete_candidates(text, is_command=is_cmd)
        if state < len(self._completion_cache):
            return self._completion_cache[state]
        return None

    def _setup_readline(self) -> None:
        if readline is None:
            return
        readline.set_completer_delims(" \t\n")
        readline.set_completer(self.complete)
        if "libedit" in (readline.__doc__ or ""):
            readline.parse_and_bind("bind ^I rl_complete")
        else:
            readline.parse_and_bind("tab: complete")

    def execute(self, line: str) -> str:
        stripped = line.strip()
        if not stripped:
            return ""
        try:
            tokens = shlex.split(stripped)
        except ValueError as exc:
            return f"Invalid syntax: {exc}"

        cmd, args = tokens[0], tokens[1:]
        try:
            result = self._dispatch(cmd, args)
        except MiniFSError as exc:
            return str(exc)

        if self.state_path is not None and cmd in _MUTATING_COMMANDS:
            save_snapshot(self.vfs, self.state_path)
        return result

    def _dispatch(self, cmd: str, args: list[str]) -> str:
        if cmd == "help":
            return _HELP_TEXT
        if cmd == "clear":
            return "\033[2J\033[H"
        if cmd == "pwd":
            return self.vfs.pwd()
        if cmd == "ls":
            return self._handle_ls(args)
        if cmd == "tree":
            target = args[0] if args else "."
            return "\n".join(self.vfs.tree(target))
        if cmd == "stat":
            if len(args) != 1:
                return "Usage: stat <path>"
            return self._format_stat(args[0])
        if cmd == "cd":
            if len(args) != 1:
                return "Usage: cd <path | ->"
            return self.vfs.cd(args[0])
        if cmd == "mkdir":
            if not args:
                return "Usage: mkdir [-p] <path>..."
            parents = False
            if args[0] == "-p":
                parents = True
                args = args[1:]
            if not args:
                return "Usage: mkdir [-p] <path>..."
            for path in args:
                self.vfs.mkdir(path, parents=parents)
            return ""
        if cmd == "touch":
            if len(args) != 1:
                return "Usage: touch <path>"
            self.vfs.touch(args[0])
            return ""
        if cmd == "write":
            if len(args) < 2:
                return "Usage: write <path> <text>"
            self.vfs.write(args[0], " ".join(args[1:]))
            return ""
        if cmd == "append":
            if len(args) < 2:
                return "Usage: append <path> <text>"
            self.vfs.append(args[0], " ".join(args[1:]))
            return ""
        if cmd == "cat":
            if len(args) != 1:
                return "Usage: cat <path>"
            return self.vfs.cat(args[0])
        if cmd == "mv":
            if len(args) != 2:
                return "Usage: mv <src> <dst>"
            return self.vfs.mv(args[0], args[1])
        if cmd == "cp":
            if not args:
                return "Usage: cp [-r] <src> <dst>"
            recursive = False
            if args[0] == "-r":
                recursive = True
                args = args[1:]
            if len(args) != 2:
                return "Usage: cp [-r] <src> <dst>"
            self.vfs.cp(args[0], args[1], recursive=recursive)
            return ""
        if cmd == "rm":
            if not args:
                return "Usage: rm [-r] <path>"
            recursive = False
            if args[0] == "-r":
                recursive = True
                args = args[1:]
            if len(args) != 1:
                return "Usage: rm [-r] <path>"
            self.vfs.rm(args[0], recursive=recursive)
            return ""
        if cmd == "ln":
            if len(args) != 3 or args[0] != "-s":
                return "Usage: ln -s <target> <link>"
            self.vfs.ln_s(args[1], args[2])
            return ""
        if cmd == "find":
            if len(args) == 1:
                return "\n".join(self.vfs.find(args[0], path="."))
            if len(args) == 2:
                return "\n".join(self.vfs.find(args[1], path=args[0]))
            return "Usage: find [path] <pattern>"
        if cmd == "grep":
            if len(args) == 1:
                hits = self.vfs.grep(args[0], path=".")
            elif len(args) == 2:
                hits = self.vfs.grep(args[0], path=args[1])
            else:
                return "Usage: grep <pattern> [path]"
            return "\n".join(f"{fpath}:{lineno}: {line}" for fpath, lineno, line in hits)
        if cmd == "autocomplete":
            if len(args) != 1:
                return "Usage: autocomplete <prefix>"
            return "\n".join(self.vfs.autocomplete(args[0]))
        if cmd == "du":
            return self._handle_du(args)
        if cmd == "undo":
            restored = self.vfs.undo()
            return f"Restored: {restored}"
        if cmd == "reset":
            self.vfs.reset()
            return "Filesystem reset to empty '/'"
        if cmd == "stats":
            return self._format_stats()
        return f"Unknown command: '{cmd}' (type 'help' for commands)"

    def _format_stat(self, path: str) -> str:
        info = self.vfs.stat(path)
        mod_ts = float(info["modified_at"])  # type: ignore[arg-type]
        formatted_mod = _format_timestamp(mod_ts, include_seconds=True)
        lines = [
            f"Path:     {info['path']}",
            f"Inode:    {info['inode_id']}",
            f"Type:     {info['type']}",
            f"Size:     {info['size']} B",
            f"Modified: {formatted_mod} (seq #{info['mtime']})",
            f"Cached:   {info['cached']}",
        ]
        if info["target"] is not None:
            lines.append(f"Target:   {info['target']}")
        return "\n".join(lines)

    def _handle_ls(self, args: list[str]) -> str:
        long_fmt = False
        target = "."
        for tok in args:
            if tok in ("-l", "-la", "-al", "-a"):
                long_fmt = long_fmt or ("l" in tok)
            else:
                target = tok
        if not long_fmt:
            return "\n".join(self.vfs.ls(target))

        entries = self.vfs.ls_detailed(target)
        if not entries:
            return ""
        lines = ["Type       Size  Date Modified  Name"]
        for name, inode in entries:
            if inode.inode_type is InodeType.DIR:
                kind = "d"
                size_str = "-"
                display_name = f"{name}/"
            elif inode.inode_type is InodeType.SYMLINK:
                kind = "l"
                size_str = "-"
                suffix = f" -> {inode.target}" if inode.target is not None else ""
                display_name = f"{name}{suffix}"
            else:
                kind = "-"
                size_str = f"{inode.size} B"
                display_name = name
            date_str = _format_timestamp(inode.modified_at)
            lines.append(f"{kind:<4} {size_str:>10}  {date_str:<13}  {display_name}")
        return "\n".join(lines)

    def _handle_du(self, args: list[str]) -> str:
        path = "/"
        top = 5
        by = "size"
        i = 0
        while i < len(args):
            tok = args[i]
            if tok == "--top" and i + 1 < len(args):
                try:
                    top = int(args[i + 1])
                except ValueError:
                    return "Usage: du [path] [--top K] [--by size|mtime]"
                i += 2
            elif tok == "--by" and i + 1 < len(args):
                by = args[i + 1]
                i += 2
            elif not tok.startswith("-"):
                path = tok
                i += 1
            else:
                return "Usage: du [path] [--top K] [--by size|mtime]"

        rows = self.vfs.du(path=path, top=top, by=by)
        if not rows:
            return "(no files)"
        lines = ["      Size  Date Modified  Path"]
        for fpath, size, _ in rows:
            mod_ts = float(self.vfs.stat(fpath)["modified_at"])  # type: ignore[arg-type]
            date_str = _format_timestamp(mod_ts)
            lines.append(f"{size:>8} B  {date_str:<13}  {fpath}")
        return "\n".join(lines)

    def _format_stats(self) -> str:
        s = self.vfs.stats()
        order = s["cache_mru_to_lru"]
        order_str = " -> ".join(order) if isinstance(order, list) and order else "(empty)"
        state_str = str(self.state_path) if self.state_path is not None else "ephemeral (in-memory)"
        return (
            f"Inodes:    {s['total_inodes']} "
            f"(dirs={s['dirs']}, files={s['files']}, symlinks={s['symlinks']})\n"
            f"Stacks:    undo_depth={s['undo_depth']}, cd_history={s['cd_history_depth']}\n"
            f"LRU Cache: {s['cache_size']}/{s['cache_capacity']} "
            f"(hits={s['cache_hits']}, misses={s['cache_misses']}, "
            f"evictions={s['cache_evictions']})\n"
            f"MRU->LRU:  {order_str}\n"
            f"State:     {state_str}"
        )

    def run(self) -> None:
        self._setup_readline()
        mode = f"persistent: {self.state_path}" if self.state_path is not None else "ephemeral"
        print(f"MiniFS Interactive Shell ({mode}; 'help' for commands, <Tab> to autocomplete)")
        while True:
            try:
                line = input(f"minifs:{self.vfs.pwd()}$ ")
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if line.strip() in ("exit", "quit"):
                break
            output = self.execute(line)
            if output:
                if output == "\033[2J\033[H":
                    print(output, end="", flush=True)
                else:
                    print(output)
