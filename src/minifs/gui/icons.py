"""Crisp inline SVG icon renderer for the MiniFS Sigma File Manager GUI."""

from __future__ import annotations

from pathlib import PurePosixPath

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer

from minifs.fs.inode import InodeType

_CODE_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".py",
        ".js",
        ".ts",
        ".rs",
        ".c",
        ".cpp",
        ".h",
        ".json",
        ".toml",
        ".yaml",
        ".yml",
        ".sh",
        ".css",
        ".html",
    }
)

_MD_EXTENSIONS: frozenset[str] = frozenset({".md", ".markdown"})

_SVGS: dict[str, tuple[str, str]] = {
    "folder": (
        "#4791e6",
        '<path d="M3 6.5A1.5 1.5 0 0 1 4.5 5h4.17a1.5 1.5 0 0 1 1.06.44l1.33 1.33'
        'c.28.28.66.44 1.06.44H19.5A1.5 1.5 0 0 1 21 8.71V17.5A1.5 1.5 0 0 1 19.5 19'
        'h-15A1.5 1.5 0 0 1 3 17.5V6.5z" fill="none" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round" stroke-linejoin="round"/>',
    ),
    "folder_open": (
        "#4791e6",
        '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v1H5.5a2 2 0 0 0-1.94 1.52'
        'L2.5 16V7z" fill="none" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M4 19h14.5a2 2 0 0 0 1.94-1.52L22 11H6.5a2 2 0 0 0-1.94 1.52L3 18'
        'a1 1 0 0 0 1 1z" fill="none" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round" stroke-linejoin="round"/>',
    ),
    "file": (
        "#b8bcc4",
        '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"'
        ' fill="none" stroke="COLOR" stroke-width="1.75" stroke-linecap="round"'
        ' stroke-linejoin="round"/>'
        '<polyline points="14 3 14 8 19 8" fill="none" stroke="COLOR"'
        ' stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>',
    ),
    "code_file": (
        "#4791e6",
        '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"'
        ' fill="none" stroke="COLOR" stroke-width="1.75" stroke-linecap="round"'
        ' stroke-linejoin="round"/>'
        '<polyline points="14 3 14 8 19 8" fill="none" stroke="COLOR"'
        ' stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>'
        '<polyline points="10 13 8 15 10 17" fill="none" stroke="COLOR"'
        ' stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>'
        '<polyline points="14 13 16 15 14 17" fill="none" stroke="COLOR"'
        ' stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>',
    ),
    "md_file": (
        "#008a7c",
        '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"'
        ' fill="none" stroke="COLOR" stroke-width="1.75" stroke-linecap="round"'
        ' stroke-linejoin="round"/>'
        '<polyline points="14 3 14 8 19 8" fill="none" stroke="COLOR"'
        ' stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M8.5 17v-4l2 2.2 2-2.2v4" fill="none" stroke="COLOR"'
        ' stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>'
        '<polyline points="15.5 13 15.5 17 17 15.5" fill="none" stroke="COLOR"'
        ' stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>',
    ),
    "symlink": (
        "#008a7c",
        '<path d="M10 13a5 5 0 0 0 7.54.54l2-2a5 5 0 0 0-7.07-7.07l-1.15 1.15"'
        ' fill="none" stroke="COLOR" stroke-width="1.75" stroke-linecap="round"'
        ' stroke-linejoin="round"/>'
        '<path d="M14 11a5 5 0 0 0-7.54-.54l-2 2a5 5 0 0 0 7.07 7.07l1.15-1.15"'
        ' fill="none" stroke="COLOR" stroke-width="1.75" stroke-linecap="round"'
        ' stroke-linejoin="round"/>',
    ),
    "sigma_logo": (
        "#e0e2e6",
        '<path d="M18 5.5H7.5L13.5 12l-6 6.5H18" fill="none" stroke="COLOR"'
        ' stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"/>',
    ),
    "home": (
        "#b8bcc4",
        '<path d="M3 10.5L12 3l9 7.5V20a1 1 0 0 1-1 1h-5.5v-6h-5v6H4a1 1 0 0 1-1-1z"'
        ' fill="none" stroke="COLOR" stroke-width="1.75" stroke-linecap="round"'
        ' stroke-linejoin="round"/>',
    ),
    "bookmark": (
        "#b8bcc4",
        '<path d="M6 4a1.5 1.5 0 0 1 1.5-1.5h9A1.5 1.5 0 0 1 18 4v17l-6-4-6 4V4z"'
        ' fill="none" stroke="COLOR" stroke-width="1.75" stroke-linecap="round"'
        ' stroke-linejoin="round"/>',
    ),
    "settings": (
        "#b8bcc4",
        '<circle cx="12" cy="12" r="3" fill="none" stroke="COLOR" stroke-width="1.75"/>'
        '<path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83'
        'l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0'
        'v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83'
        '-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4'
        'h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83'
        '-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0'
        'v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83'
        ' 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1'
        ' 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" fill="none" stroke="COLOR"'
        ' stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>',
    ),
    "search": (
        "#b8bcc4",
        '<circle cx="11" cy="11" r="7" fill="none" stroke="COLOR" stroke-width="1.75"/>'
        '<line x1="16.5" y1="16.5" x2="21" y2="21" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round"/>',
    ),
    "command": (
        "#b8bcc4",
        '<path d="M18 3a3 3 0 0 0-3 3v12a3 3 0 0 0 3 3 3 3 0 0 0 3-3 3 3 0 0 0-3-3H6'
        'a3 3 0 0 0-3 3 3 3 0 0 0 3 3 3 3 0 0 0 3-3V6a3 3 0 0 0-3-3 3 3 0 0 0-3 3'
        ' 3 3 0 0 0 3 3h12a3 3 0 0 0 3-3 3 3 0 0 0-3-3z" fill="none" stroke="COLOR"'
        ' stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>',
    ),
    "sidebar_left": (
        "#b8bcc4",
        '<rect x="3" y="4" width="18" height="16" rx="2" fill="none" stroke="COLOR"'
        ' stroke-width="1.75"/>'
        '<line x1="9" y1="4" x2="9" y2="20" stroke="COLOR" stroke-width="1.75"/>',
    ),
    "sidebar_right": (
        "#b8bcc4",
        '<rect x="3" y="4" width="18" height="16" rx="2" fill="none" stroke="COLOR"'
        ' stroke-width="1.75"/>'
        '<line x1="15" y1="4" x2="15" y2="20" stroke="COLOR" stroke-width="1.75"/>',
    ),
    "split_view": (
        "#b8bcc4",
        '<rect x="3" y="4" width="18" height="16" rx="2" fill="none" stroke="COLOR"'
        ' stroke-width="1.75"/>'
        '<line x1="12" y1="4" x2="12" y2="20" stroke="COLOR" stroke-width="1.75"/>',
    ),
    "pulse": (
        "#b8bcc4",
        '<polyline points="22 12 18 12 15 20 9 4 6 12 2 12" fill="none" stroke="COLOR"'
        ' stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>',
    ),
    "list_view": (
        "#b8bcc4",
        '<line x1="8" y1="6" x2="21" y2="6" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round"/>'
        '<line x1="8" y1="12" x2="21" y2="12" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round"/>'
        '<line x1="8" y1="18" x2="21" y2="18" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round"/>'
        '<circle cx="4" cy="6" r="1" fill="COLOR"/>'
        '<circle cx="4" cy="12" r="1" fill="COLOR"/>'
        '<circle cx="4" cy="18" r="1" fill="COLOR"/>',
    ),
    "grid_view": (
        "#b8bcc4",
        '<rect x="3" y="3" width="7" height="7" rx="1.5" fill="none" stroke="COLOR"'
        ' stroke-width="1.75"/>'
        '<rect x="14" y="3" width="7" height="7" rx="1.5" fill="none" stroke="COLOR"'
        ' stroke-width="1.75"/>'
        '<rect x="3" y="14" width="7" height="7" rx="1.5" fill="none" stroke="COLOR"'
        ' stroke-width="1.75"/>'
        '<rect x="14" y="14" width="7" height="7" rx="1.5" fill="none" stroke="COLOR"'
        ' stroke-width="1.75"/>',
    ),
    "sort": (
        "#b8bcc4",
        '<polyline points="7 7 10 4 13 7" fill="none" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round" stroke-linejoin="round"/>'
        '<line x1="10" y1="4" x2="10" y2="16" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round"/>'
        '<polyline points="11 17 14 20 17 17" fill="none" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round" stroke-linejoin="round"/>'
        '<line x1="14" y1="8" x2="14" y2="20" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round"/>',
    ),
    "tag": (
        "#9b6be3",
        '<path d="M20.59 13.41l-7.17 7.17a2 2 0 0 1-2.83 0L2 12V2h10l8.59 8.59'
        'a2 2 0 0 1 0 2.82z" fill="none" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round" stroke-linejoin="round"/>'
        '<circle cx="7.5" cy="7.5" r="1.25" fill="COLOR"/>',
    ),
    "star": (
        "#808694",
        '<polygon points="12 2.5 14.9 8.4 21.4 9.3 16.7 13.9 17.8 20.4 12 17.3'
        ' 6.2 20.4 7.3 13.9 2.6 9.3 9.1 8.4 12 2.5" fill="none" stroke="COLOR"'
        ' stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>',
    ),
    "star_filled": (
        "#d99326",
        '<polygon points="12 2.5 14.9 8.4 21.4 9.3 16.7 13.9 17.8 20.4 12 17.3'
        ' 6.2 20.4 7.3 13.9 2.6 9.3 9.1 8.4 12 2.5" fill="COLOR" stroke="COLOR"'
        ' stroke-width="1.5" stroke-linejoin="round"/>',
    ),
    "expand": (
        "#b8bcc4",
        '<polyline points="15 3 21 3 21 9" fill="none" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round" stroke-linejoin="round"/>'
        '<polyline points="9 21 3 21 3 15" fill="none" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round" stroke-linejoin="round"/>'
        '<line x1="21" y1="3" x2="14" y2="10" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round"/>'
        '<line x1="3" y1="21" x2="10" y2="14" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round"/>',
    ),
    "refresh": (
        "#b8bcc4",
        '<polyline points="23 4 23 10 17 10" fill="none" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10" fill="none" stroke="COLOR"'
        ' stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>',
    ),
    "plus": (
        "#e0e2e6",
        '<line x1="12" y1="5" x2="12" y2="19" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round"/>'
        '<line x1="5" y1="12" x2="19" y2="12" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round"/>',
    ),
    "close": (
        "#808694",
        '<line x1="6" y1="6" x2="18" y2="18" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round"/>'
        '<line x1="18" y1="6" x2="6" y2="18" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round"/>',
    ),
    "check": (
        "#008a7c",
        '<polyline points="20 6 9 17 4 12" fill="none" stroke="COLOR" stroke-width="2"'
        ' stroke-linecap="round" stroke-linejoin="round"/>',
    ),
    "alert": (
        "#ec493c",
        '<circle cx="12" cy="12" r="9" fill="none" stroke="COLOR" stroke-width="1.75"/>'
        '<line x1="12" y1="8" x2="12" y2="12.5" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round"/>'
        '<circle cx="12" cy="16" r="1" fill="COLOR"/>',
    ),
    "copy": (
        "#b8bcc4",
        '<rect x="9" y="9" width="12" height="12" rx="2" fill="none" stroke="COLOR"'
        ' stroke-width="1.75"/>'
        '<path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"'
        ' fill="none" stroke="COLOR" stroke-width="1.75" stroke-linecap="round"/>',
    ),
    "cut": (
        "#b8bcc4",
        '<circle cx="6" cy="6" r="3" fill="none" stroke="COLOR" stroke-width="1.75"/>'
        '<circle cx="6" cy="18" r="3" fill="none" stroke="COLOR" stroke-width="1.75"/>'
        '<line x1="20" y1="4" x2="8.12" y2="15.88" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round"/>'
        '<line x1="14.47" y1="14.48" x2="20" y2="20" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round"/>'
        '<line x1="8.12" y1="8.12" x2="12" y2="12" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round"/>',
    ),
    "paste": (
        "#b8bcc4",
        '<path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6'
        'a2 2 0 0 1 2-2h2" fill="none" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round" stroke-linejoin="round"/>'
        '<rect x="8" y="2" width="8" height="4" rx="1" fill="none" stroke="COLOR"'
        ' stroke-width="1.75"/>',
    ),
    "chevron_left": (
        "#808694",
        '<polyline points="15 18 9 12 15 6" fill="none" stroke="COLOR"'
        ' stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>',
    ),
    "chevron_right": (
        "#808694",
        '<polyline points="9 18 15 12 9 6" fill="none" stroke="COLOR"'
        ' stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>',
    ),
    "chevron_dir": (
        "#808694",
        '<polyline points="9 18 15 12 9 6" fill="none" stroke="COLOR"'
        ' stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>',
    ),
    "chevron_up": (
        "#808694",
        '<polyline points="18 15 12 9 6 15" fill="none" stroke="COLOR"'
        ' stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>',
    ),
    "chevron_down": (
        "#808694",
        '<polyline points="6 9 12 15 18 9" fill="none" stroke="COLOR"'
        ' stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>',
    ),
    "arrow_up": (
        "#b8bcc4",
        '<line x1="12" y1="19" x2="12" y2="5" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round"/>'
        '<polyline points="6 11 12 5 18 11" fill="none" stroke="COLOR"'
        ' stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>',
    ),
    "diamond": (
        "#808694",
        '<polygon points="12 4 20 12 12 20 4 12" fill="none" stroke="COLOR"'
        ' stroke-width="1.75" stroke-linejoin="round"/>',
    ),
    "filter": (
        "#808694",
        '<polygon points="3 5 21 5 14 13.5 14 19 10 21 10 13.5 3 5" fill="none"'
        ' stroke="COLOR" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>',
    ),
    "eye": (
        "#b8bcc4",
        '<path d="M1 12s4-7 11-7 11 7 11 7-4 7-11 7-11-7-11-7z" fill="none"'
        ' stroke="COLOR" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>'
        '<circle cx="12" cy="12" r="3" fill="none" stroke="COLOR" stroke-width="1.75"/>',
    ),
    "clock": (
        "#808694",
        '<circle cx="12" cy="12" r="9" fill="none" stroke="COLOR" stroke-width="1.75"/>'
        '<polyline points="12 7 12 12 15.5 14" fill="none" stroke="COLOR"'
        ' stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>',
    ),
    "undo": (
        "#b8bcc4",
        '<polyline points="9 14 4 9 9 4" fill="none" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M20 20v-7a4 4 0 0 0-4-4H4" fill="none" stroke="COLOR"'
        ' stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>',
    ),
    "drive": (
        "#808694",
        '<rect x="3" y="4" width="18" height="16" rx="2" fill="none" stroke="COLOR"'
        ' stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>'
        '<line x1="3" y1="14" x2="21" y2="14" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round"/>'
        '<circle cx="17" cy="17" r="1" fill="COLOR"/>',
    ),
    "terminal": (
        "#e0e2e6",
        '<polyline points="4 17 10 11 4 5" fill="none" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round" stroke-linejoin="round"/>'
        '<line x1="12" y1="19" x2="20" y2="19" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round"/>',
    ),
    "save": (
        "#ffffff",
        '<path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"'
        ' fill="none" stroke="COLOR" stroke-width="1.75" stroke-linecap="round"'
        ' stroke-linejoin="round"/>'
        '<polyline points="17 21 17 13 7 13 7 21" fill="none" stroke="COLOR"'
        ' stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>'
        '<polyline points="7 3 7 8 15 8" fill="none" stroke="COLOR"'
        ' stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>',
    ),
    "edit": (
        "#e0e2e6",
        '<path d="M12 20h9" stroke="COLOR" stroke-width="1.75" stroke-linecap="round"/>'
        '<path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z" fill="none"'
        ' stroke="COLOR" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>',
    ),
    "trash": (
        "#ec493c",
        '<polyline points="3 6 5 6 21 6" fill="none" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" fill="none"'
        ' stroke="COLOR" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M10 11v6M14 11v6M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2" fill="none"'
        ' stroke="COLOR" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>',
    ),
    "folder_plus": (
        "#e0e2e6",
        '<path d="M3 6.5A1.5 1.5 0 0 1 4.5 5h4.17a1.5 1.5 0 0 1 1.06.44l1.33 1.33'
        'c.28.28.66.44 1.06.44H19.5A1.5 1.5 0 0 1 21 8.71V17.5A1.5 1.5 0 0 1 19.5 19'
        'h-15A1.5 1.5 0 0 1 3 17.5V6.5z" fill="none" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round" stroke-linejoin="round"/>'
        '<line x1="12" y1="10.5" x2="12" y2="15.5" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round"/>'
        '<line x1="9.5" y1="13" x2="14.5" y2="13" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round"/>',
    ),
    "file_plus": (
        "#e0e2e6",
        '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"'
        ' fill="none" stroke="COLOR" stroke-width="1.75" stroke-linecap="round"'
        ' stroke-linejoin="round"/>'
        '<polyline points="14 3 14 8 19 8" fill="none" stroke="COLOR"'
        ' stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>'
        '<line x1="12" y1="11.5" x2="12" y2="16.5" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round"/>'
        '<line x1="9.5" y1="14" x2="14.5" y2="14" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round"/>',
    ),
    "link_plus": (
        "#008a7c",
        '<path d="M9 13a4 4 0 0 0 6 .5l2-2a4 4 0 0 0-5.66-5.66l-.84.84"'
        ' fill="none" stroke="COLOR" stroke-width="1.75" stroke-linecap="round"'
        ' stroke-linejoin="round"/>'
        '<path d="M12.5 11.5a4 4 0 0 0-6-.5l-2 2a4 4 0 0 0 5.66 5.66l.84-.84"'
        ' fill="none" stroke="COLOR" stroke-width="1.75" stroke-linecap="round"'
        ' stroke-linejoin="round"/>'
        '<line x1="18" y1="15" x2="18" y2="21" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round"/>'
        '<line x1="15" y1="18" x2="21" y2="18" stroke="COLOR" stroke-width="1.75"'
        ' stroke-linecap="round"/>',
    ),
}


def available_icons() -> tuple[str, ...]:
    """Return all registered SVG icon names."""
    return tuple(_SVGS.keys())


def icon_name_for_path(name: str, inode_type: InodeType) -> str:
    """Resolve the crisp icon key for a file, directory, or symlink name."""
    if inode_type is InodeType.DIR:
        return "folder"
    if inode_type is InodeType.SYMLINK:
        return "symlink"
    suffix = PurePosixPath(name).suffix.lower()
    if suffix in _MD_EXTENSIONS:
        return "md_file"
    if suffix in _CODE_EXTENSIONS:
        return "code_file"
    return "file"


def make_pixmap(name: str, color: str | None = None, size: int = 16) -> QPixmap:
    """Render a named inline SVG icon into a crisp QPixmap."""
    default_color, body = _SVGS[name]
    stroke = color or default_color
    px_size = max(1, size)
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        f"{body.replace('COLOR', stroke)}"
        "</svg>"
    )
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pixmap = QPixmap(px_size, px_size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    return pixmap


def icon_default_color(name: str) -> str:
    """Return the default accent stroke hex color for a registered SVG icon."""
    return _SVGS[name][0]


def make_badge_pixmap(
    name: str,
    color: str | None = None,
    box_size: int = 38,
    icon_size: int = 20,
    radius: float = 9.0,
) -> QPixmap:
    """Render an icon centered inside a subtle rounded-square tinted badge."""
    stroke = color or _SVGS[name][0]
    side = max(16, box_size)
    pm = QPixmap(side, side)
    pm.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    tint = QColor(stroke)
    fill = QColor(tint.red(), tint.green(), tint.blue(), 34)
    border = QColor(tint.red(), tint.green(), tint.blue(), 72)

    rect = QRectF(0.75, 0.75, side - 1.5, side - 1.5)
    painter.setBrush(fill)
    painter.setPen(QPen(border, 1.0))
    painter.drawRoundedRect(rect, radius, radius)

    icon_pm = make_pixmap(name, color=stroke, size=icon_size)
    offset = (side - icon_size) // 2
    painter.drawPixmap(offset, offset, icon_pm)
    painter.end()
    return pm


def make_icon(name: str, color: str | None = None, size: int = 16) -> QIcon:
    """Render a named inline SVG icon into a crisp QIcon."""
    return QIcon(make_pixmap(name, color=color, size=size))
