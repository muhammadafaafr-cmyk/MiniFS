"""Lightweight QSyntaxHighlighter for Python, JSON, Markdown, and Shell/Config files."""

from __future__ import annotations

import re
from pathlib import PurePosixPath

from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat, QTextDocument

_PYTHON_KEYWORDS = (
    "and",
    "as",
    "assert",
    "async",
    "await",
    "break",
    "class",
    "continue",
    "def",
    "del",
    "elif",
    "else",
    "except",
    "False",
    "finally",
    "for",
    "from",
    "global",
    "if",
    "import",
    "in",
    "is",
    "lambda",
    "None",
    "nonlocal",
    "not",
    "or",
    "pass",
    "raise",
    "return",
    "True",
    "try",
    "while",
    "with",
    "yield",
)

_PYTHON_BUILTINS = (
    "bool",
    "bytes",
    "dict",
    "enumerate",
    "float",
    "int",
    "isinstance",
    "len",
    "list",
    "object",
    "print",
    "range",
    "set",
    "str",
    "super",
    "tuple",
    "type",
)


def _fmt(color: str, bold: bool = False, italic: bool = False) -> QTextCharFormat:
    fmt = QTextCharFormat()
    fmt.setForeground(QColor(color))
    if bold:
        fmt.setFontWeight(QFont.Weight.Bold)
    if italic:
        fmt.setFontItalic(True)
    return fmt


def detect_language(filename: str | None) -> str:
    """Return syntax language key ('python', 'json', 'markdown', 'config', or 'plain')."""
    if not filename:
        return "plain"
    name = filename.rsplit("/", 1)[-1]
    suffix = PurePosixPath(name).suffix.lower()
    if suffix == ".py":
        return "python"
    if suffix == ".json":
        return "json"
    if suffix in (".md", ".markdown"):
        return "markdown"
    if suffix in (".sh", ".bash", ".zsh", ".toml", ".yaml", ".yml", ".ini", ".cfg", ".env") or (
        name.startswith(".env")
    ):
        return "config"
    return "plain"


class MiniFSSyntaxHighlighter(QSyntaxHighlighter):
    """Restrained Sigma-palette syntax highlighter for inline editor & Quick View."""

    def __init__(self, document: QTextDocument) -> None:
        super().__init__(document)
        self._language = "plain"
        self._rules: list[tuple[re.Pattern[str], QTextCharFormat]] = []

        self._f_keyword = _fmt("#64a6f2", bold=True)
        self._f_builtin = _fmt("#b088f2")
        self._f_string = _fmt("#3cc6b5")
        self._f_number = _fmt("#e2a54a")
        self._f_comment = _fmt("#737a89", italic=True)
        self._f_heading = _fmt("#64a6f2", bold=True)
        self._f_bold = _fmt("#e8eaee", bold=True)
        self._f_code = _fmt("#3cc6b5")
        self._f_key = _fmt("#7ab3f5")

    def language(self) -> str:
        return self._language

    def set_language_for_path(self, path: str | None) -> None:
        self.set_language(detect_language(path))

    def set_language(self, language: str) -> None:
        if language == self._language:
            return
        self._language = language
        self._rules = self._build_rules(language)
        self.rehighlight()

    def _build_rules(self, lang: str) -> list[tuple[re.Pattern[str], QTextCharFormat]]:
        if lang == "python":
            kw_pat = r"\b(?:" + "|".join(_PYTHON_KEYWORDS) + r")\b"
            bi_pat = r"\b(?:" + "|".join(_PYTHON_BUILTINS) + r")\b"
            return [
                (re.compile(kw_pat), self._f_keyword),
                (re.compile(bi_pat), self._f_builtin),
                (re.compile(r"@[A-Za-z_][A-Za-z0-9_\.]*"), self._f_builtin),
                (re.compile(r"\b\d+(?:\.\d+)?\b"), self._f_number),
            ]
        if lang == "json":
            return [
                (re.compile(r'"[^"\\]*(?:\\.[^"\\]*)*"'), self._f_string),
                (re.compile(r'"[^"\\]*(?:\\.[^"\\]*)*"(?=\s*:)'), self._f_key),
                (re.compile(r"\b(?:true|false|null)\b"), self._f_keyword),
                (re.compile(r"-?\b\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\b"), self._f_number),
            ]
        if lang == "markdown":
            return [
                (re.compile(r"^#{1,6}\s+.*$"), self._f_heading),
                (re.compile(r"\*\*[^*]+\*\*"), self._f_bold),
                (re.compile(r"`[^`]+`"), self._f_code),
                (re.compile(r"^\s*[-*+]\s+"), self._f_number),
                (re.compile(r"^\s*>\s+.*$"), self._f_comment),
            ]
        if lang == "config":
            return [
                (re.compile(r"^\s*\[[^\]]+\]"), self._f_heading),
                (re.compile(r"^\s*[A-Za-z_][A-Za-z0-9_.-]*(?=\s*[:=])"), self._f_key),
                (re.compile(r"\b(?:true|false|yes|no)\b", re.IGNORECASE), self._f_keyword),
                (re.compile(r"\b\d+(?:\.\d+)?\b"), self._f_number),
            ]
        return []

    _STR_OR_COMMENT_RE = re.compile(
        r"""(?P<str>"[^"\\]*(?:\\.[^"\\]*)*"|'[^'\\]*(?:\\.[^'\\]*)*')|(?P<comment>#.*$)"""
    )

    _PY_TOKEN_RE = re.compile(
        r'(?P<triple_dq>""")'
        r"|(?P<triple_sq>''')"
        r'|(?P<str>"[^"\\]*(?:\\.[^"\\]*)*"|\'[^\'\\]*(?:\\.[^\'\\]*)*\')'
        r"|(?P<comment>#.*$)"
    )

    def _highlight_python_strings_and_comments(self, text: str) -> None:
        state = self.previousBlockState()
        pos = 0
        n = len(text)

        if state in (1, 2):
            delim = '"""' if state == 1 else "'''"
            end_idx = text.find(delim)
            if end_idx == -1:
                self.setFormat(0, n, self._f_string)
                self.setCurrentBlockState(state)
                return
            stop = end_idx + 3
            self.setFormat(0, stop, self._f_string)
            pos = stop

        self.setCurrentBlockState(0)
        while pos < n:
            m = self._PY_TOKEN_RE.search(text, pos)
            if m is None:
                break
            start, end = m.span()
            if m.lastgroup == "comment":
                self.setFormat(start, end - start, self._f_comment)
                return
            if m.lastgroup == "str":
                self.setFormat(start, end - start, self._f_string)
                pos = end
                continue
            delim = '"""' if m.lastgroup == "triple_dq" else "'''"
            next_state = 1 if m.lastgroup == "triple_dq" else 2
            close_idx = text.find(delim, end)
            if close_idx == -1:
                self.setFormat(start, n - start, self._f_string)
                self.setCurrentBlockState(next_state)
                return
            stop = close_idx + 3
            self.setFormat(start, stop - start, self._f_string)
            pos = stop

    def highlightBlock(self, text: str) -> None:
        for pattern, fmt in self._rules:
            for match in pattern.finditer(text):
                if match.lastindex:
                    start, end = match.span(1)
                else:
                    start, end = match.span()
                if end > start:
                    self.setFormat(start, end - start, fmt)

        if self._language == "python":
            self._highlight_python_strings_and_comments(text)
        elif self._language == "config":
            for match in self._STR_OR_COMMENT_RE.finditer(text):
                start, end = match.span()
                fmt = self._f_string if match.lastgroup == "str" else self._f_comment
                self.setFormat(start, end - start, fmt)
