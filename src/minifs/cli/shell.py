"""Thin interactive shlex-based Linux shell wrapping VirtualFileSystem."""

from __future__ import annotations

import shlex

from minifs.fs.errors import MiniFSError
from minifs.fs.vfs import VirtualFileSystem

_HELP_TEXT = """MiniFS commands:
  mkdir [-p] <path>              Create directory
  touch <path>                   Create empty file or update mtime
  write <path> <text>            Write text content to file
  cat <path>                     Print file content (uses LRU cache)
  ls [path]                      List directory entries
  cd <path | ->                  Change directory (or '-' for previous)
  pwd                            Print current working directory
  rm [-r] <path>                 Remove file, symlink, or directory (-r)
  ln -s <target> <link>          Create symbolic link
  find [path] <pattern>          BFS search by substring or glob (*.py)
  autocomplete <prefix>          Prefix Trie filename lookup
  du [path] [--top K] [--by size|mtime]
                                 Binary Max-Heap top-K file ranking
  undo                           Restore last deleted file/subtree
  stats                          Show inode, stack, and LRU cache stats
  help                           Show this help
  exit | quit                    Exit MiniFS shell"""


class Shell:
    """Command parser, dispatcher, and interactive REPL for MiniFS."""

    def __init__(self, vfs: VirtualFileSystem | None = None) -> None:
        self.vfs = vfs if vfs is not None else VirtualFileSystem()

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
            return self._dispatch(cmd, args)
        except MiniFSError as exc:
            return str(exc)

    def _dispatch(self, cmd: str, args: list[str]) -> str:
        if cmd == "help":
            return _HELP_TEXT
        if cmd == "pwd":
            return self.vfs.pwd()
        if cmd == "ls":
            target = args[0] if args else "."
            return "\n".join(self.vfs.ls(target))
        if cmd == "cd":
            if len(args) != 1:
                return "Usage: cd <path | ->"
            return self.vfs.cd(args[0])
        if cmd == "mkdir":
            if not args:
                return "Usage: mkdir [-p] <path>"
            parents = False
            if args[0] == "-p":
                parents = True
                args = args[1:]
            if len(args) != 1:
                return "Usage: mkdir [-p] <path>"
            self.vfs.mkdir(args[0], parents=parents)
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
        if cmd == "cat":
            if len(args) != 1:
                return "Usage: cat <path>"
            return self.vfs.cat(args[0])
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
        if cmd == "autocomplete":
            if len(args) != 1:
                return "Usage: autocomplete <prefix>"
            return "\n".join(self.vfs.autocomplete(args[0]))
        if cmd == "du":
            return self._handle_du(args)
        if cmd == "undo":
            restored = self.vfs.undo()
            return f"Restored: {restored}"
        if cmd == "stats":
            return self._format_stats()
        return f"Unknown command: '{cmd}' (type 'help' for commands)"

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
        return "\n".join(f"{size:>8} B  mtime={mtime:<4}  {fpath}" for fpath, size, mtime in rows)

    def _format_stats(self) -> str:
        s = self.vfs.stats()
        order = s["cache_mru_to_lru"]
        order_str = " -> ".join(order) if isinstance(order, list) and order else "(empty)"
        return (
            f"Inodes:    {s['total_inodes']} "
            f"(dirs={s['dirs']}, files={s['files']}, symlinks={s['symlinks']})\n"
            f"Stacks:    undo_depth={s['undo_depth']}, cd_history={s['cd_history_depth']}\n"
            f"LRU Cache: {s['cache_size']}/{s['cache_capacity']} "
            f"(hits={s['cache_hits']}, misses={s['cache_misses']}, "
            f"evictions={s['cache_evictions']})\n"
            f"MRU->LRU:  {order_str}"
        )

    def run(self) -> None:
        print("MiniFS Interactive Shell (type 'help' for commands, 'exit' to quit)")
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
                print(output)
