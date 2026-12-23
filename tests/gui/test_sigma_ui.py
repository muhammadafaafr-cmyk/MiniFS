"""Headless Qt acceptance & regression tests for the MiniFS Sigma File Manager GUI."""

from __future__ import annotations

import ast
import json
import os
from datetime import datetime
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QMimeData, QPoint, QPointF, QSize, Qt
from PySide6.QtGui import QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QStyleOptionViewItem,
    QToolBar,
    QToolButton,
    QWidget,
)

import minifs.gui.app as gui_app
from minifs.fs.inode import InodeType
from minifs.fs.persistence import load_snapshot, save_snapshot
from minifs.fs.vfs import VirtualFileSystem
from minifs.gui.dashboard_page import DashboardPage
from minifs.gui.file_browser_pane import FileBrowserPane
from minifs.gui.folder_card_delegate import (
    ROLE_INODE_TYPE,
    ROLE_IS_FAVORITE,
    ROLE_ITEMS,
    ROLE_NAME,
    ROLE_PATH,
    ROLE_SIZE,
    ROLE_SYMLINK_STATUS,
    ROLE_TAG_COLORS,
    SigmaFolderCardDelegate,
)
from minifs.gui.home_page import HomePage
from minifs.gui.icons import available_icons, icon_name_for_path, make_icon, make_pixmap
from minifs.gui.info_panel import InfoPanel
from minifs.gui.main_window import MiniFSWindow
from minifs.gui.modals import CommandPaletteModal, GlobalSearchModal, QuickViewDialog
from minifs.gui.nav_rail import NavRail
from minifs.gui.navigation_panel import NavigationPanel
from minifs.gui.navigator_page import NavigatorPage
from minifs.gui.popovers import StatusCenterPopover, TagPickerPopover
from minifs.gui.settings_page import SettingsPage
from minifs.gui.state import MINIFS_PATH_MIME, GuiStateStore, PaneState, TabState
from minifs.gui.styles import SIGMA_PALETTE, SIGMA_STYLESHEET
from minifs.gui.tab_bar import SigmaTabBar
from minifs.gui.utils import (
    compute_dir_stats,
    format_bytes,
    format_modified,
    is_hidden_name,
    join_vfs_path,
    normalize_gui_path,
    parent_vfs_path,
    resolve_symlink_status,
    resolve_terminal_command,
)
from minifs.gui.window_toolbar import WindowToolbar

GUI_SRC_DIR = Path(__file__).resolve().parents[2] / "src" / "minifs" / "gui"

_ALLOWED_TYPOGRAPHIC_GLYPHS: frozenset[str] = frozenset(
    {
        "\u25c7",  # ◇ split-tab separator
        "\u00d7",  # × multiplication/close glyph
        "\u00b7",  # · middle dot
        "\u2014",  # — em dash
        "\u203a",  # › single right-pointing angle quotation mark
    }
)


def _is_forbidden_emoji_or_pictograph(ch: str) -> bool:
    if ch in _ALLOWED_TYPOGRAPHIC_GLYPHS:
        return False
    cp = ord(ch)
    return (
        0x1F300 <= cp <= 0x1FAFF
        or 0x2600 <= cp <= 0x26FF
        or 0x2700 <= cp <= 0x27BF
        or 0x2300 <= cp <= 0x23FF
        or cp in {0xFE0E, 0xFE0F, 0x200D}
    )


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    app.setStyleSheet(SIGMA_STYLESHEET)
    return app


# =====================================================================
# Phase 1: Foundation (styles.py, icons.py, utils.py, state.py)
# =====================================================================


def test_sigma_palette_stylesheet_and_zero_ui_emojis() -> None:
    expected_tokens = {
        "bg_base": "#24262c",
        "bg_rail": "#1d1f25",
        "bg_toolbar": "#2b2e36",
        "bg_surface": "#282b33",
        "bg_surface_hover": "#323640",
        "bg_muted": "#2e313a",
        "bg_popover": "#21232a",
        "border_subtle": "#363a45",
        "border_active": "#566f90",
        "text_primary": "#e0e2e6",
        "text_secondary": "#b8bcc4",
        "text_muted": "#808694",
        "accent_teal": "#008a7c",
        "accent_teal_bg": "rgba(0,138,124,0.20)",
        "accent_blue": "#4791e6",
        "accent_danger": "#ec493c",
        "accent_warning": "#d99326",
        "accent_purple": "#9b6be3",
    }
    for key, hex_val in expected_tokens.items():
        assert SIGMA_PALETTE.get(key) == hex_val

    assert isinstance(SIGMA_STYLESHEET, str) and len(SIGMA_STYLESHEET) > 500
    for selector in (
        "QWidget#navRail",
        "QWidget#windowToolbar",
        "QFrame#sigmaTab",
        "QWidget#homePage",
        "QWidget#navigatorPage",
        "QWidget#dashboardPage",
        "QWidget#settingsPage",
        "QFrame#fileBrowserPane",
        "QWidget#infoPanel",
        "QFrame#floatingClipboardBar",
        "QFrame#statusCenterPopover",
        "QFrame#tagPickerPopover",
        "QDialog#quickViewDialog",
        "QDialog#globalSearchModal",
        "QDialog#commandPaletteModal",
    ):
        assert selector in SIGMA_STYLESHEET

    py_files = sorted(GUI_SRC_DIR.glob("*.py"))
    assert py_files
    for path in py_files:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                bad = [ch for ch in node.value if _is_forbidden_emoji_or_pictograph(ch)]
                assert not bad, f"Forbidden emoji/symbol in {path.name} string literal: {bad!r}"
        bad_raw = [ch for ch in source if _is_forbidden_emoji_or_pictograph(ch)]
        assert not bad_raw, f"Forbidden emoji/symbol in {path.name}: {bad_raw!r}"


def test_icons_render_non_null_and_map_paths(qapp: QApplication) -> None:
    expected_keys = {
        # Existing keys
        "folder",
        "file",
        "symlink",
        "chevron_left",
        "chevron_right",
        "chevron_dir",
        "clock",
        "undo",
        "drive",
        "terminal",
        "save",
        "edit",
        "trash",
        "folder_plus",
        "file_plus",
        # Sigma UI keys
        "sigma_logo",
        "home",
        "bookmark",
        "settings",
        "search",
        "command",
        "sidebar_left",
        "sidebar_right",
        "split_view",
        "pulse",
        "list_view",
        "grid_view",
        "sort",
        "tag",
        "star",
        "star_filled",
        "expand",
        "refresh",
        "plus",
        "close",
        "check",
        "alert",
        "copy",
        "cut",
        "paste",
        "chevron_up",
        "chevron_down",
        "code_file",
        "md_file",
        "link_plus",
        "arrow_up",
        "diamond",
        "filter",
        "eye",
        "folder_open",
    }
    registered = set(available_icons())
    missing = expected_keys - registered
    assert not missing, f"Missing SVG icon keys: {sorted(missing)}"

    for name in available_icons():
        pixmap = make_pixmap(name, size=18)
        assert not pixmap.isNull(), f"Null pixmap for icon {name!r}"
        assert pixmap.width() == 18 and pixmap.height() == 18

        icon = make_icon(name, color="#4791e6", size=16)
        assert not icon.isNull(), f"Null QIcon for icon {name!r}"
        assert not icon.pixmap(16, 16).isNull()


@pytest.mark.parametrize(
    ("name", "inode_type", "expected"),
    [
        ("docs", InodeType.DIR, "folder"),
        ("pkg.py", InodeType.DIR, "folder"),
        ("link.md", InodeType.SYMLINK, "symlink"),
        ("README.md", InodeType.FILE, "md_file"),
        ("guide.markdown", InodeType.FILE, "md_file"),
        ("NOTES.MD", InodeType.FILE, "md_file"),
        ("main.py", InodeType.FILE, "code_file"),
        ("config.json", InodeType.FILE, "code_file"),
        ("Cargo.toml", InodeType.FILE, "code_file"),
        ("index.ts", InodeType.FILE, "code_file"),
        ("notes.txt", InodeType.FILE, "file"),
        ("Makefile", InodeType.FILE, "file"),
    ],
)
def test_icon_name_for_path(name: str, inode_type: InodeType, expected: str) -> None:
    assert icon_name_for_path(name, inode_type) == expected


@pytest.mark.parametrize(
    ("size", "expected"),
    [
        (0, "0 B"),
        (512, "512 B"),
        (1023, "1023 B"),
        (1024, "1.0 KB"),
        (1536, "1.5 KB"),
        (1024 * 1024, "1.0 MB"),
        (int(2.5 * 1024 * 1024), "2.5 MB"),
    ],
)
def test_format_bytes(size: int, expected: str) -> None:
    assert format_bytes(size) == expected


def test_format_modified_and_path_helpers() -> None:
    assert format_modified(0) == "—"
    assert format_modified(-10.0) == "—"
    ts = 1_700_000_000.0
    assert format_modified(ts) == datetime.fromtimestamp(ts).strftime("%m/%d/%Y, %H:%M")

    assert normalize_gui_path("") == "/"
    assert normalize_gui_path("   ") == "/"
    assert normalize_gui_path("/") == "/"
    assert normalize_gui_path("///docs//sub/") == "/docs/sub"
    assert normalize_gui_path("/a/./b/../c") == "/a/c"
    assert normalize_gui_path("../../root") == "/root"
    assert normalize_gui_path("rel/file.txt") == "/rel/file.txt"

    assert join_vfs_path("/", "docs") == "/docs"
    assert join_vfs_path("/docs", "a.txt") == "/docs/a.txt"
    assert join_vfs_path("/docs/", "/sub/") == "/docs/sub"
    assert join_vfs_path("/docs", "") == "/docs"

    assert parent_vfs_path("/") == "/"
    assert parent_vfs_path("/docs") == "/"
    assert parent_vfs_path("/docs/sub/file.txt") == "/docs/sub"

    assert is_hidden_name(".gitignore")
    assert is_hidden_name(".hidden_dir")
    assert not is_hidden_name(".")
    assert not is_hidden_name("..")
    assert not is_hidden_name("visible.txt")


def test_symlink_status_and_dir_stats_preserve_lru_cache() -> None:
    vfs = VirtualFileSystem(cache_capacity=3)
    vfs.mkdir("/real/sub", parents=True)
    vfs.write("/real/a.txt", "12345")  # 5 bytes, puts in cache
    vfs.write("/real/sub/b.txt", "1234567")  # 7 bytes, puts in cache
    vfs.mkdir("/target_dir")
    vfs.write("/target_dir/big.bin", "x" * 100)  # 100 bytes, puts in cache
    # Promote /real/a.txt so MRU order is deterministic:
    # /real/a.txt, /target_dir/big.bin, /real/sub/b.txt
    assert vfs.cat("/real/a.txt") == "12345"

    vfs.ln_s("/real/a.txt", "/real/file_link")
    vfs.ln_s("/real/file_link", "/real/chained_file_link")
    vfs.ln_s("/target_dir", "/real/dir_link")
    vfs.ln_s("sub/b.txt", "/real/rel_file_link")
    vfs.ln_s("/does/not/exist", "/real/dangling_link")
    vfs.ln_s("/real/loop_b", "/real/loop_a")
    vfs.ln_s("/real/loop_a", "/real/loop_b")

    stats_before = vfs.stats()

    assert resolve_symlink_status(vfs, "/real/file_link") == ("valid_file", "/real/a.txt", None)
    assert resolve_symlink_status(vfs, "/real/chained_file_link") == (
        "valid_file",
        "/real/a.txt",
        None,
    )
    assert resolve_symlink_status(vfs, "/real/rel_file_link") == (
        "valid_file",
        "/real/sub/b.txt",
        None,
    )
    assert resolve_symlink_status(vfs, "/real/dir_link") == ("valid_dir", "/target_dir", None)

    d_status, d_target, d_err = resolve_symlink_status(vfs, "/real/dangling_link")
    assert d_status == "dangling"
    assert d_target is None
    assert d_err is not None and "ENOENT" in d_err

    l_status, l_target, l_err = resolve_symlink_status(vfs, "/real/loop_a")
    assert l_status == "loop"
    assert l_target is None
    assert l_err is not None and "ELOOP" in l_err and " -> " in l_err

    # /real has 8 direct entries (sub, a.txt, file_link, chained_file_link, dir_link,
    # rel_file_link, dangling_link, loop_a, loop_b -> 9 direct entries) and 5 + 7 = 12 direct/nested
    # file bytes (dir_link to /target_dir must NOT be double-counted).
    assert compute_dir_stats(vfs, "/real") == (9, 12)
    assert compute_dir_stats(vfs, "/real/dir_link") == (1, 100)
    assert compute_dir_stats(vfs, "/real/dangling_link") == (0, 0)
    assert compute_dir_stats(vfs, "/real/loop_a") == (0, 0)
    assert compute_dir_stats(vfs, "/real/a.txt") == (0, 0)
    assert compute_dir_stats(vfs, "/missing") == (0, 0)

    # Verify ZERO LRU cache mutations across all symlink/stat operations
    stats_after = vfs.stats()
    assert stats_after["cache_hits"] == stats_before["cache_hits"]
    assert stats_after["cache_misses"] == stats_before["cache_misses"]
    assert stats_after["cache_evictions"] == stats_before["cache_evictions"]
    assert stats_after["cache_size"] == stats_before["cache_size"]
    assert stats_after["cache_mru_to_lru"] == stats_before["cache_mru_to_lru"]


def test_resolve_terminal_command_priority(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state_file = tmp_path / "state.json"

    # 1. $TERMINAL takes highest priority
    monkeypatch.setenv("TERMINAL", "alacritty")
    monkeypatch.setattr(
        "minifs.gui.utils.shutil.which",
        lambda name: (
            f"/usr/bin/{name}" if name in {"alacritty", "xdg-terminal-exec", "kitty"} else None
        ),
    )
    assert resolve_terminal_command("/docs", state_file) == [
        "/usr/bin/alacritty",
        "-e",
        "uv",
        "run",
        "minifs",
        "--state",
        str(state_file),
        "--cwd",
        "/docs",
    ]

    # 2. xdg-terminal-exec (inserts "--")
    monkeypatch.delenv("TERMINAL", raising=False)
    monkeypatch.setattr(
        "minifs.gui.utils.shutil.which",
        lambda name: f"/usr/bin/{name}" if name in {"xdg-terminal-exec", "kitty", "foot"} else None,
    )
    assert resolve_terminal_command("/proj", state_file) == [
        "/usr/bin/xdg-terminal-exec",
        "--",
        "uv",
        "run",
        "minifs",
        "--state",
        str(state_file),
        "--cwd",
        "/proj",
    ]

    # 3. kitty
    monkeypatch.setattr(
        "minifs.gui.utils.shutil.which",
        lambda name: "/usr/bin/kitty" if name in {"kitty", "foot"} else None,
    )
    assert resolve_terminal_command("/", state_file) == [
        "/usr/bin/kitty",
        "uv",
        "run",
        "minifs",
        "--state",
        str(state_file),
        "--cwd",
        "/",
    ]

    # 4. foot
    monkeypatch.setattr(
        "minifs.gui.utils.shutil.which",
        lambda name: "/usr/bin/foot" if name == "foot" else None,
    )
    assert resolve_terminal_command("/", state_file) == [
        "/usr/bin/foot",
        "uv",
        "run",
        "minifs",
        "--state",
        str(state_file),
        "--cwd",
        "/",
    ]

    # 5. None when no terminal binary resolves
    monkeypatch.setattr("minifs.gui.utils.shutil.which", lambda _name: None)
    assert resolve_terminal_command("/", state_file) is None


def test_gui_state_store_persistence_corrupt_and_ephemeral(
    qapp: QApplication, tmp_path: Path
) -> None:
    prefs_file = tmp_path / "nested" / "gui_prefs.json"
    store = GuiStateStore(prefs_path=prefs_file)

    store.update_pref("default_view_mode", "grid")
    store.update_pref("show_info_panel", False)
    store.update_pref("show_nav_panel", False)
    store.update_pref("show_hidden", True)
    store.update_pref("auto_reload", False)
    store.update_pref("banner_theme", "teal_aurora")
    store.update_pref("cache_capacity", 128)  # Clamped to 64
    store.toggle_favorite("/docs/")
    store.create_or_update_tag("Work", "#4791E6")
    store.toggle_path_tag("/docs/readme.md", "Work")

    assert prefs_file.is_file()
    leftover_tmps = [p for p in prefs_file.parent.iterdir() if p.name.endswith(".tmp")]
    assert leftover_tmps == []

    payload = json.loads(prefs_file.read_text(encoding="utf-8"))
    assert payload["version"] == 1
    assert payload["cache_capacity"] == 64

    reloaded = GuiStateStore(prefs_path=prefs_file)
    assert reloaded.prefs.default_view_mode == "grid"
    assert reloaded.prefs.show_info_panel is False
    assert reloaded.prefs.show_nav_panel is False
    assert reloaded.prefs.show_hidden is True
    assert reloaded.prefs.auto_reload is False
    assert reloaded.prefs.banner_theme == "teal_aurora"
    assert reloaded.prefs.cache_capacity == 64
    assert reloaded.prefs.favorites == ["/docs"]
    assert reloaded.prefs.tags == {"Work": "#4791e6"}
    assert reloaded.tags_for_path("/docs/readme.md") == ["Work"]

    # Corrupt JSON & non-dict JSON fall back cleanly to defaults
    corrupt_file = tmp_path / "corrupt_prefs.json"
    corrupt_file.write_text("{broken json!!!", encoding="utf-8")
    corrupt_store = GuiStateStore(prefs_path=corrupt_file)
    assert corrupt_store.prefs.default_view_mode == "list"
    assert corrupt_store.prefs.cache_capacity == 4
    assert corrupt_store.prefs.favorites == []

    list_file = tmp_path / "list_prefs.json"
    list_file.write_text("[1, 2, 3]", encoding="utf-8")
    list_store = GuiStateStore(prefs_path=list_file)
    assert list_store.prefs.banner_theme == "crimson_mist"

    # Ephemeral mode (prefs_path=None): strictly in-memory, zero disk writes
    eph_store = GuiStateStore(prefs_path=None)
    assert eph_store.prefs_path is None
    eph_store.update_pref("default_view_mode", "grid")
    eph_store.toggle_favorite("/ephemeral")
    eph_store.create_or_update_tag("Temp", "#008a7c")
    eph_store.toggle_path_tag("/ephemeral", "Temp")
    eph_store.save_prefs()
    assert eph_store.is_favorite("/ephemeral")
    assert eph_store.tags_for_path("/ephemeral") == ["Temp"]


def test_gui_state_store_tabs_and_split_view(qapp: QApplication) -> None:
    store = GuiStateStore(prefs_path=None)
    assert len(store.tabs()) == 1
    assert store.active_tab_index() == 0
    assert store.active_tab().tab_label() == "/"

    idx1 = store.new_tab("/docs")
    assert idx1 == 1
    assert store.active_tab_index() == 1
    assert store.active_tab().tab_label() == "docs"

    # Split view produces "Left ◇ Right" label
    assert store.toggle_split(idx1) is True
    tab1 = store.active_tab()
    assert tab1.right_pane is not None
    tab1.right_pane.current_path = "/projects"
    assert tab1.tab_label() == "docs ◇ projects"

    # Duplicate tab clones state independently
    dup_idx = store.duplicate_tab(idx1)
    assert dup_idx == 2
    assert len(store.tabs()) == 3
    dup_tab = store.tabs()[dup_idx]
    assert dup_tab.split_enabled is True
    assert dup_tab.right_pane is not None
    dup_tab.right_pane.current_path = "/other"
    assert store.tabs()[idx1].right_pane.current_path == "/projects"

    # Add a 4th tab and test close_tabs_right / close_other_tabs / close last tab
    store.new_tab("/tmp")
    assert len(store.tabs()) == 4
    store.close_tabs_right(2)
    assert [t.left_pane.current_path for t in store.tabs()] == ["/", "/docs", "/docs"]

    store.close_other_tabs(1)
    assert len(store.tabs()) == 1
    assert store.active_tab_index() == 0
    assert store.active_tab().left_pane.current_path == "/docs"

    # Closing the last remaining tab resets it cleanly to "/"
    store.close_tab(0)
    assert len(store.tabs()) == 1
    assert store.active_tab().left_pane.current_path == "/"
    assert store.active_tab().split_enabled is False


def test_gui_state_store_favorites_tags_lifecycle(
    qapp: QApplication, tmp_path: Path
) -> None:
    prefs_file = tmp_path / "gui_prefs.json"
    store = GuiStateStore(prefs_path=prefs_file)
    vfs = VirtualFileSystem()
    vfs.mkdir("/docs/sub", parents=True)
    vfs.mkdir("/docs_other")
    vfs.write("/docs/sub/spec.md", "spec")
    vfs.write("/docs/root.txt", "root")
    vfs.write("/docs_other/keep.txt", "keep")

    # Tag validation
    with pytest.raises(ValueError):
        store.create_or_update_tag("   ", "#4791e6")
    with pytest.raises(ValueError):
        store.create_or_update_tag("BadColor", "blue")

    store.create_or_update_tag("Work", "#4791e6")
    store.create_or_update_tag("Urgent", "#ec493c")
    with pytest.raises(ValueError):
        store.rename_tag("Work", "")
    with pytest.raises(ValueError):
        store.rename_tag("Work", "Urgent")

    store.toggle_favorite("/docs")
    store.toggle_favorite("/docs/sub/spec.md")
    store.toggle_favorite("/docs_other/keep.txt")
    store.set_path_tags("/docs", ["Work"])
    store.set_path_tags("/docs/sub/spec.md", ["Work", "Urgent"])
    store.set_path_tags("/docs_other/keep.txt", ["Urgent"])

    # Rename /docs -> /archive: remaps exact + nested descendants, leaves /docs_other untouched
    store.remap_path_prefix("/docs", "/archive")
    assert store.prefs.favorites == ["/archive", "/archive/sub/spec.md", "/docs_other/keep.txt"]
    assert store.tags_for_path("/archive") == ["Work"]
    assert store.tags_for_path("/archive/sub/spec.md") == ["Work", "Urgent"]
    assert store.tags_for_path("/docs") == []
    assert store.tags_for_path("/docs_other/keep.txt") == ["Urgent"]

    # Reflect the mv in VFS, then delete /archive -> hidden in visible_* without purging prefs
    vfs.mv("/docs", "/archive")
    assert store.visible_favorites(vfs) == [
        "/archive",
        "/archive/sub/spec.md",
        "/docs_other/keep.txt",
    ]
    vfs.rm("/archive", recursive=True)
    assert store.visible_favorites(vfs) == ["/docs_other/keep.txt"]
    assert store.visible_tagged_paths(vfs) == [("/docs_other/keep.txt", ["Urgent"])]
    # Persisted favorites & tags remain intact for undo
    assert "/archive" in store.prefs.favorites
    assert "/archive/sub/spec.md" in store.prefs.path_tags

    # VFS undo restores /archive subtree -> favorites & tags reappear automatically
    assert vfs.undo() == "/archive"
    assert store.visible_favorites(vfs) == [
        "/archive",
        "/archive/sub/spec.md",
        "/docs_other/keep.txt",
    ]
    assert dict(store.visible_tagged_paths(vfs)) == {
        "/archive": ["Work"],
        "/archive/sub/spec.md": ["Work", "Urgent"],
        "/docs_other/keep.txt": ["Urgent"],
    }

    # delete_tag prunes path_tags cleanly
    store.delete_tag("Work")
    assert "Work" not in store.all_tags()
    assert store.tags_for_path("/archive") == []
    assert store.tags_for_path("/archive/sub/spec.md") == ["Urgent"]

    # clear_path_metadata wipes favorites & path_tags while preserving prefs and tag definitions
    store.update_pref("banner_theme", "midnight_slate")
    store.clear_path_metadata()
    assert store.prefs.favorites == []
    assert store.prefs.path_tags == {}
    assert store.all_tags() == {"Urgent": "#ec493c"}
    assert store.prefs.banner_theme == "midnight_slate"


def test_gui_state_store_clipboard_and_ops_log(qapp: QApplication) -> None:
    assert MINIFS_PATH_MIME == "application/x-minifs-paths"
    store = GuiStateStore(prefs_path=None)

    store.set_clipboard("copy", ["/a.txt", "//a.txt", "/b.txt"])
    clip = store.clipboard()
    assert clip.mode == "copy"
    assert clip.paths == ["/a.txt", "/b.txt"]

    store.set_clipboard("cut", [])
    assert store.clipboard().mode is None
    assert store.clipboard().paths == []

    e1 = store.record_operation("Create", "/a.txt", success=True, detail="ok")
    e2 = store.record_operation("Delete", "/missing", success=False, detail="ENOENT")
    assert [op.op_id for op in store.operations()] == [e1.op_id, e2.op_id]

    store.dismiss_operation(e1.op_id)
    assert [op.op_id for op in store.operations()] == [e2.op_id]

    store.clear_completed_operations()
    assert store.operations() == []


# =====================================================================
# Phase 2: Shell Chrome (nav_rail.py, tab_bar.py, window_toolbar.py)
# =====================================================================


def test_nav_rail_geometry_signals_and_active_state(qapp: QApplication) -> None:
    rail = NavRail()
    try:
        assert rail.width() == 48
        assert rail.logo_btn.width() == 48
        assert rail.logo_btn.height() == 48
        assert rail.active_page() == "home"
        assert rail.home_btn.property("active") == "true"

        pages: list[str] = []
        roots: list[bool] = []
        terms: list[bool] = []
        rail.pageSelected.connect(pages.append)
        rail.rootJumpRequested.connect(lambda: roots.append(True))
        rail.terminalRequested.connect(lambda: terms.append(True))

        rail.logo_btn.click()
        rail.home_btn.click()
        rail.navigator_btn.click()
        rail.dashboard_btn.click()
        rail.settings_btn.click()
        assert pages == ["home", "home", "navigator", "dashboard", "settings"]

        rail.root_btn.click()
        rail.terminal_btn.click()
        assert len(roots) == 1
        assert len(terms) == 1

        rail.set_active_page("dashboard")
        assert rail.active_page() == "dashboard"
        assert rail.dashboard_btn.property("active") == "true"
        assert rail.home_btn.property("active") == "false"
        assert rail.navigator_btn.property("active") == "false"
        assert rail.settings_btn.property("active") == "false"
    finally:
        rail.close()


def test_sigma_tab_bar_labels_signals_context_menu_and_overflow(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    bar = SigmaTabBar()
    container = QWidget()
    container.setFixedSize(480, 48)
    bar.setParent(container)
    bar.setGeometry(0, 0, 480, 38)
    container.show()
    qapp.processEvents()

    try:
        tabs = [
            TabState(tab_id="t0", left_pane=PaneState(current_path="/docs")),
            TabState(
                tab_id="t1",
                left_pane=PaneState(current_path="/alpha"),
                right_pane=PaneState(current_path="/beta"),
                split_enabled=True,
                active_side="right",
            ),
        ]
        bar.set_tabs(tabs, active_index=1)
        qapp.processEvents()
        assert bar.tab_labels() == ["docs", "alpha ◇ beta"]
        assert bar.tab_buttons()[0].property("active") == "false"
        assert bar.tab_buttons()[1].property("active") == "true"

        selected: list[int] = []
        closed: list[int] = []
        new_tabs: list[bool] = []
        duplicated: list[int] = []
        toggled_split: list[int] = []
        closed_others: list[int] = []
        closed_right: list[int] = []

        bar.tabSelected.connect(selected.append)
        bar.tabClosed.connect(closed.append)
        bar.newTabRequested.connect(lambda: new_tabs.append(True))
        bar.duplicateTabRequested.connect(duplicated.append)
        bar.toggleSplitRequested.connect(toggled_split.append)
        bar.closeOthersRequested.connect(closed_others.append)
        bar.closeRightRequested.connect(closed_right.append)

        # Left-click select, close button, middle-click close, '+' button
        QTest.mouseClick(bar.tab_buttons()[0], Qt.MouseButton.LeftButton)
        bar.tab_buttons()[1].close_btn.click()
        QTest.mouseClick(bar.tab_buttons()[0], Qt.MouseButton.MiddleButton)
        bar.new_tab_btn.click()

        assert selected == [0]
        assert closed == [1, 0]
        assert len(new_tabs) == 1

        # Context menu actions (patch minifs.gui.tab_bar.QMenu so exec() never blocks offscreen)
        for label, bucket in [
            ("Duplicate Tab", duplicated),
            ("Toggle Split View", toggled_split),
            ("Close Other Tabs", closed_others),
            ("Close Tabs to Right", closed_right),
        ]:
            class _FakeSelectMenu(QMenu):
                _target = label

                def exec(self, *_args: object, **_kwargs: object) -> object:
                    return next(a for a in self.actions() if a.text() == self._target)

            monkeypatch.setattr("minifs.gui.tab_bar.QMenu", _FakeSelectMenu)
            QTest.mouseClick(bar.tab_buttons()[0], Qt.MouseButton.RightButton)
            assert bucket == [0]

        # Rightmost tab disables "Close Tabs to Right"
        seen_enabled: dict[str, bool] = {}

        class _InspectRightmostMenu(QMenu):
            def exec(self, *_args: object, **_kwargs: object) -> None:
                for act in self.actions():
                    if act.text():
                        seen_enabled[act.text()] = act.isEnabled()
                return None

        monkeypatch.setattr("minifs.gui.tab_bar.QMenu", _InspectRightmostMenu)
        QTest.mouseClick(bar.tab_buttons()[1], Qt.MouseButton.RightButton)
        assert seen_enabled["Close Other Tabs"] is True
        assert seen_enabled["Close Tabs to Right"] is False

        # Overflow with 12 tabs: tab bar remains <= 480px wide and becomes scrollable
        many_tabs = [
            TabState(tab_id=f"tab{i}", left_pane=PaneState(current_path=f"/folder_{i:02d}"))
            for i in range(12)
        ]
        bar.set_tabs(many_tabs, active_index=11)
        qapp.processEvents()
        qapp.processEvents()
        assert len(bar.tab_buttons()) == 12
        assert bar.width() <= 480
        assert bar._container.width() > 480
        assert bar._scroll.horizontalScrollBar().maximum() > 0
    finally:
        container.close()


@pytest.mark.parametrize("win_width", [960, 1440])
def test_window_toolbar_chrome_signals_states_and_layout(
    qapp: QApplication, win_width: int
) -> None:
    tb = WindowToolbar()
    tb.resize(win_width, 54)
    tabs_list = [
        TabState(tab_id=f"t{i}", left_pane=PaneState(current_path=f"/dir_{i}"))
        for i in range(12)
    ]
    tb.tab_bar.set_tabs(tabs_list, active_index=2)
    tb.show()
    qapp.processEvents()

    try:
        assert tb.height() == 54
        assert not isinstance(tb, QToolBar)
        assert tb.findChildren(QToolBar) == []

        fired: list[str] = []
        tb.toggleNavPanelRequested.connect(lambda: fired.append("nav"))
        tb.commandPaletteRequested.connect(lambda: fired.append("cmd"))
        tb.toggleSplitViewRequested.connect(lambda: fired.append("split"))
        tb.toggleInfoPanelRequested.connect(lambda: fired.append("info"))
        tb.statusCenterRequested.connect(lambda: fired.append("status"))
        tb.globalSearchRequested.connect(lambda: fired.append("search"))

        tb.nav_toggle_btn.click()
        tb.cmd_palette_btn.click()
        tb.split_btn.click()
        tb.info_btn.click()
        tb.status_btn.click()
        tb.search_btn.click()
        assert fired == ["nav", "cmd", "split", "info", "status", "search"]

        tb.set_panel_states(nav_open=False, split_on=True, info_open=False)
        assert tb.nav_toggle_btn.property("active") == "false"
        assert tb.split_btn.property("active") == "true"
        assert tb.info_btn.property("active") == "false"

        tb.set_status_count(7, has_error=False)
        assert tb.status_badge.text() == "7"
        assert tb.status_badge.property("error") == "false"

        tb.set_status_count(3, has_error=True)
        assert tb.status_badge.text() == "3"
        assert tb.status_badge.property("error") == "true"

        tb.set_status_count(-4, has_error=False)
        assert tb.status_badge.text() == "0"

        # Verify all direct toolbar controls fit cleanly within [0, win_width]
        for child in (
            tb.nav_toggle_btn,
            tb.cmd_palette_btn,
            tb.tab_bar,
            tb.split_btn,
            tb.info_btn,
            tb.status_btn,
            tb.search_btn,
        ):
            geom = child.geometry()
            assert geom.width() > 0 and geom.height() > 0
            assert geom.x() >= 0
            assert geom.right() <= win_width
    finally:
        tb.close()


# =====================================================================
# Phase 3: Home & Settings Pages (home_page.py, settings_page.py)
# =====================================================================


def test_home_page_responsive_dirs_virtual_drives_and_banners(
    qapp: QApplication, tmp_path: Path
) -> None:
    vfs = VirtualFileSystem(cache_capacity=5)
    page = HomePage()
    page.resize(1440, 900)
    page.show()
    qapp.processEvents()

    try:
        # 1. Empty VFS: Root (/) + New Folder card, 0% hit-rate guard, Ephemeral label
        page.refresh(vfs, "crimson_mist", state_path=None)
        qapp.processEvents()
        assert [c.title_label.text() for c in page.dir_cards()] == ["Root (/)", "New Folder"]
        assert len(page.drive_cards()) == 3
        vol_card, cache_card, undo_card = page.drive_cards()
        assert "In-Memory Ephemeral" in vol_card.secondary_label.text()
        assert "0 / 5 slots · Hit rate 0%" in cache_card.primary_label.text()
        assert "0 snapshots ready" in undo_card.primary_label.text()

        activated: list[str] = []
        new_folder_clicks: list[bool] = []
        recent_clicks: list[bool] = []
        status_clicks: list[bool] = []
        page.directoryActivated.connect(activated.append)
        page.createFolderRequested.connect(lambda: new_folder_clicks.append(True))
        page.openDashboardRecentRequested.connect(lambda: recent_clicks.append(True))
        page.openStatusCenterRequested.connect(lambda: status_clicks.append(True))

        QTest.mouseClick(page.dir_cards()[0], Qt.MouseButton.LeftButton)
        QTest.mouseClick(page.dir_cards()[1], Qt.MouseButton.LeftButton)
        QTest.mouseClick(cache_card, Qt.MouseButton.LeftButton)
        QTest.mouseClick(undo_card, Qt.MouseButton.LeftButton)
        assert activated == ["/"]
        assert len(new_folder_clicks) == 1
        assert len(recent_clicks) == 1
        assert len(status_clicks) == 1

        # 2. Populated VFS with >= 80% cache usage + undo item + persistent state_path
        for name in ("alpha", "beta", "gamma", "delta", "epsilon"):
            vfs.mkdir(f"/{name}")
        for idx in range(4):
            vfs.write(f"/alpha/f{idx}.txt", f"data-{idx}")
        vfs.cat("/alpha/f0.txt")  # hit
        vfs.write("/alpha/temp.txt", "bye")
        vfs.rm("/alpha/temp.txt")  # undo_depth == 1

        state_file = tmp_path / "state.json"
        page.refresh(vfs, "crimson_mist", state_path=state_file)
        qapp.processEvents()
        assert page.dir_column_count() == 4
        titles = [c.title_label.text() for c in page.dir_cards()]
        assert titles == ["Root (/)", "alpha", "beta", "delta", "epsilon", "gamma"]
        assert "New Folder" not in titles

        vol_card, cache_card, undo_card = page.drive_cards()
        assert str(state_file) in vol_card.secondary_label.text()
        assert cache_card.usage_ratio() >= 0.80
        assert "4 / 5 slots" in cache_card.primary_label.text()
        assert "1 snapshot ready" in undo_card.primary_label.text()

        # 3. Responsive 960px reflow drops directory grid from 4 columns to 3
        page.resize(960, 640)
        qapp.processEvents()
        assert page.dir_column_count() == 3

        # 4. All 3 banner themes render non-null, visually distinct pixmaps
        rendered: list[bytes] = []
        for theme in ("crimson_mist", "midnight_slate", "teal_aurora"):
            page.set_banner_theme(theme)
            qapp.processEvents()
            pm = page.banner.grab()
            assert not pm.isNull()
            img = pm.toImage()
            rendered.append(bytes(img.constBits())[:4096])
        assert len(set(rendered)) == 3
    finally:
        page.close()


def test_settings_page_sync_silent_capacity_and_live_filter(
    qapp: QApplication, tmp_path: Path
) -> None:
    vfs = VirtualFileSystem(cache_capacity=6)
    vfs.write("/a.txt", "hello")
    vfs.cat("/a.txt")

    state_file = tmp_path / "state.json"
    store = GuiStateStore(prefs_path=None)
    store.update_pref("default_view_mode", "grid")
    store.update_pref("show_hidden", True)
    store.update_pref("banner_theme", "midnight_slate")

    page = SettingsPage()
    page.resize(1100, 760)
    page.show()
    qapp.processEvents()

    try:
        cap_requests: list[int] = []
        pref_changes: list[tuple[str, object]] = []
        reloads: list[bool] = []
        page.cacheCapacityRequested.connect(cap_requests.append)
        page.prefChanged.connect(lambda k, v: pref_changes.append((k, v)))
        page.reloadFromDiskRequested.connect(lambda: reloads.append(True))

        # sync_from_state populates controls cleanly without emitting signals
        page.sync_from_state(store.prefs, vfs.stats(), state_file)
        assert page.view_mode_combo.currentData() == "grid"
        assert page.show_hidden_check.isChecked() is True
        assert page.banner_theme_combo.currentData() == "midnight_slate"
        assert page.cache_spinbox.value() == 6
        assert "1/6 slots" in page.cache_stats_label.text()
        assert page.state_path_label.text() == str(state_file)
        assert page.reload_btn.isEnabled() is True
        assert cap_requests == []
        assert pref_changes == []

        # set_cache_capacity_silently emits ZERO cacheCapacityRequested signals
        page.set_cache_capacity_silently(16)
        assert page.cache_spinbox.value() == 16
        assert cap_requests == []

        # User spinbox edit emits cacheCapacityRequested
        page.cache_spinbox.setValue(24)
        assert cap_requests == [24]

        # Pref toggles emit prefChanged
        page.show_hidden_check.toggle()
        assert ("show_hidden", False) in pref_changes

        page.reload_btn.click()
        assert len(reloads) == 1

        # Live filter: "Ctrl+K" narrows shortcuts_table to Global Search & hides unrelated cards
        page.search_input.setText("Ctrl+K")
        qapp.processEvents()
        visible_shortcut_cmds = [
            page.shortcuts_table.item(r, 0).text()
            for r in range(page.shortcuts_table.rowCount())
            if not page.shortcuts_table.isRowHidden(r)
        ]
        assert visible_shortcut_cmds == ["Global Search"]
        assert page._shortcuts_card.isVisible() is True
        assert page._appearance_card.isVisible() is False
        assert page._engine_card.isVisible() is False
        assert page.empty_hint_label.isVisible() is False

        # No-match query shows empty_hint_label
        page.search_input.setText("zzzz_no_such_setting")
        qapp.processEvents()
        assert page._shortcuts_card.isVisible() is False
        assert page.empty_hint_label.isVisible() is True

        # Clear button restores all cards and shortcut rows
        page.clear_search_btn.click()
        qapp.processEvents()
        assert page.empty_hint_label.isVisible() is False
        assert page._appearance_card.isVisible() is True
        assert page._engine_card.isVisible() is True
        assert page._shortcuts_card.isVisible() is True
    finally:
        page.close()


# =====================================================================
# Phase 4: Navigator Core (navigation_panel.py, folder_card_delegate.py,
#          file_browser_pane.py, navigator_page.py)
# =====================================================================


def test_navigation_panel_tree_dnd_and_quick_access(qapp: QApplication) -> None:
    vfs = VirtualFileSystem()
    vfs.mkdir("/docs/specs", parents=True)
    vfs.mkdir("/.hidden_dir")
    vfs.write("/a.txt", "hello")
    vfs.write("/docs/specs/v1.md", "spec")

    store = GuiStateStore(prefs_path=None)
    store.toggle_favorite("/docs")
    store.toggle_favorite("/docs/specs/v1.md")
    store.create_or_update_tag("Work", "#4791e6")
    store.toggle_path_tag("/docs/specs/v1.md", "Work")

    panel = NavigationPanel()
    panel.resize(260, 560)
    panel.show()
    qapp.processEvents()

    try:
        panel.refresh(vfs, store, "/docs")
        qapp.processEvents()

        # Tree hides .hidden_dir when show_hidden=False
        root_item = panel.tree.topLevelItem(0)
        assert root_item is not None
        assert [root_item.child(i).text(0) for i in range(root_item.childCount())] == ["docs"]

        # Clicking tree item emits navigateRequested
        nav_targets: list[str] = []
        moved: list[tuple[list[str], str]] = []
        panel.navigateRequested.connect(nav_targets.append)
        panel.moveRequested.connect(lambda srcs, dst: moved.append((list(srcs), dst)))

        docs_item = root_item.child(0)
        panel.tree.itemClicked.emit(docs_item, 0)
        assert nav_targets == ["/docs"]

        # Drop MINIFS_PATH_MIME onto /docs tree item emits moveRequested
        mime = QMimeData()
        mime.setData(MINIFS_PATH_MIME, json.dumps(["/a.txt"]).encode("utf-8"))
        drop_pos = QPointF(panel.tree.visualItemRect(docs_item).center())
        drop_ev = QDropEvent(
            drop_pos,
            Qt.DropAction.MoveAction,
            mime,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        panel.tree.dropEvent(drop_ev)
        assert moved == [(["/a.txt"], "/docs")]

        # Quick Access hides deleted favorites/tags without purging GuiStateStore
        panel.set_mode("quick")
        assert len(panel.favorite_buttons()) == 2
        assert "FAVORITES (2)" in panel.fav_section_btn.text()
        assert "TAGGED (1)" in panel.tag_section_btn.text()

        vfs.rm("/docs/specs/v1.md")
        panel.refresh(vfs, store, "/")
        assert len(panel.favorite_buttons()) == 1
        assert "FAVORITES (1)" in panel.fav_section_btn.text()
        assert "TAGGED (0)" in panel.tag_section_btn.text()
        assert "/docs/specs/v1.md" in store.prefs.favorites
        assert store.tags_for_path("/docs/specs/v1.md") == ["Work"]
    finally:
        panel.close()


def test_folder_card_delegate_sizes_and_paint(qapp: QApplication) -> None:
    lw = QListWidget()
    lw.setViewMode(QListWidget.ViewMode.IconMode)
    lw.setSpacing(12)
    delegate = SigmaFolderCardDelegate(lw)
    lw.setItemDelegate(delegate)

    dir_item = QListWidgetItem("projects")
    dir_item.setData(ROLE_NAME, "projects")
    dir_item.setData(ROLE_INODE_TYPE, InodeType.DIR)
    dir_item.setData(ROLE_ITEMS, 4)
    dir_item.setData(ROLE_SIZE, 24_576)
    dir_item.setData(ROLE_TAG_COLORS, ["#4791e6", "#008a7c"])
    dir_item.setData(ROLE_IS_FAVORITE, True)
    lw.addItem(dir_item)

    file_item = QListWidgetItem("main.py")
    file_item.setData(ROLE_NAME, "main.py")
    file_item.setData(ROLE_INODE_TYPE, InodeType.FILE)
    file_item.setData(ROLE_SIZE, 1280)
    lw.addItem(file_item)

    loop_item = QListWidgetItem("loop_a")
    loop_item.setData(ROLE_NAME, "loop_a")
    loop_item.setData(ROLE_INODE_TYPE, InodeType.SYMLINK)
    loop_item.setData(ROLE_SYMLINK_STATUS, "loop")
    lw.addItem(loop_item)

    lw.resize(640, 320)
    lw.show()
    qapp.processEvents()
    try:
        opt = QStyleOptionViewItem()
        model = lw.model()
        assert delegate.sizeHint(opt, model.index(0, 0)) == QSize(244, 148)
        assert delegate.sizeHint(opt, model.index(1, 0)) == QSize(244, 148)
        assert delegate.sizeHint(opt, model.index(2, 0)) == QSize(244, 148)

        pm = lw.grab()
        assert not pm.isNull()
    finally:
        lw.close()


def test_file_browser_pane_views_sort_filter_trie_symlinks_and_dnd(
    qapp: QApplication,
) -> None:
    vfs = VirtualFileSystem(cache_capacity=3)
    vfs.mkdir("/proj/src", parents=True)
    vfs.write("/proj/small.txt", "a")
    vfs.write("/proj/large.py", "x" * 200)
    vfs.write("/proj/.secret", "hidden")
    vfs.ln_s("/proj/small.txt", "/proj/ok_link")
    vfs.ln_s("/proj/missing.txt", "/proj/bad_link")
    vfs.ln_s("/proj/loop_b", "/proj/loop_a")
    vfs.ln_s("/proj/loop_a", "/proj/loop_b")

    store = GuiStateStore(prefs_path=None)
    pane = FileBrowserPane(pane_id="left")
    pane_state = PaneState(current_path="/proj")
    pane.set_pane_state(pane_state)
    pane.resize(820, 520)
    pane.show()
    qapp.processEvents()

    try:
        # Refreshing directory with valid/dangling/cyclic symlinks MUST NOT mutate LRU cache
        stats_before = vfs.stats()
        pane.refresh(vfs, store)
        stats_after = vfs.stats()
        assert stats_after["cache_hits"] == stats_before["cache_hits"]
        assert stats_after["cache_misses"] == stats_before["cache_misses"]
        assert stats_after["cache_evictions"] == stats_before["cache_evictions"]
        assert stats_after["cache_mru_to_lru"] == stats_before["cache_mru_to_lru"]

        # Hidden dotfile excluded by default
        assert "/proj/.secret" not in pane.visible_paths()
        assert "/proj/src" in pane.visible_paths()

        # Verify symlink cell badges in list_view
        badge_texts: list[str] = []
        for r in range(pane.list_view.rowCount()):
            w = pane.list_view.cellWidget(r, 0)
            if w is not None:
                badge_texts.extend(lbl.text() for lbl in w.findChildren(type(pane.summary_label)))
        assert any("Symbolic link: /proj/small.txt" in t for t in badge_texts)
        assert any("Dangling -> /proj/missing.txt" in t for t in badge_texts)
        assert any("ELOOP" in t for t in badge_texts)

        # Toggle hidden dotfiles on
        store.update_pref("show_hidden", True)
        pane.refresh(vfs, store)
        assert "/proj/.secret" in pane.visible_paths()

        # Quick filter narrows visible rows
        pane.filter_input.setText("loop")
        assert set(pane.visible_paths()) == {"/proj/loop_a", "/proj/loop_b"}
        pane.filter_input.clear()

        # Header click sorts by SIZE (column 3)
        pane.list_view.horizontalHeader().sectionClicked.emit(3)
        assert pane_state.sort_by == "size"
        assert pane_state.sort_desc is False
        pane.list_view.horizontalHeader().sectionClicked.emit(3)
        assert pane_state.sort_desc is True

        # Switch to Folder-Cards Grid View
        view_modes: list[tuple[str, str]] = []
        pane.viewModeChanged.connect(lambda pid, mode: view_modes.append((pid, mode)))
        pane.view_toggle_btn.click()
        assert pane.view_stack.currentWidget() is pane.grid_view
        assert view_modes == [("left", "grid")]
        assert pane.grid_view.count() == pane.list_view.rowCount()

        # Address bar Trie QCompleter extracts basename prefix via vfs.autocomplete()
        completions = pane.compute_path_completions("/proj/la")
        assert completions == ["/proj/large.py"]
        assert "/proj/src" in pane.compute_path_completions("/proj/")

        # set_selected_paths blocks selectionChanged signals
        sel_events: list[list[str]] = []
        pane.selectionChanged.connect(lambda _pid, paths: sel_events.append(list(paths)))
        pane.set_selected_paths(["/proj/large.py"])
        assert pane.selected_paths() == ["/proj/large.py"]
        assert sel_events == []

        # Drag-and-drop onto /proj/src row in list_view emits moveRequested(..., "/proj/src")
        pane.view_toggle_btn.click()  # back to list
        moved: list[tuple[list[str], str]] = []
        pane.moveRequested.connect(lambda srcs, dst: moved.append((list(srcs), dst)))
        src_row = next(
            r
            for r in range(pane.list_view.rowCount())
            if pane.list_view.item(r, 0).data(ROLE_PATH) == "/proj/src"
        )
        mime = QMimeData()
        mime.setData(MINIFS_PATH_MIME, json.dumps(["/proj/small.txt"]).encode("utf-8"))
        row_rect = pane.list_view.visualItemRect(pane.list_view.item(src_row, 0))
        drop_ev = QDropEvent(
            QPointF(row_rect.center()),
            Qt.DropAction.MoveAction,
            mime,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        pane.list_view.dropEvent(drop_ev)
        assert moved == [(["/proj/small.txt"], "/proj/src")]
    finally:
        pane.close()


@pytest.mark.parametrize("win_width,win_height", [(1440, 900), (960, 640)])
def test_navigator_page_split_clipboard_and_layout(
    qapp: QApplication, win_width: int, win_height: int
) -> None:
    vfs = VirtualFileSystem()
    vfs.mkdir("/left_dir")
    vfs.mkdir("/right_dir")
    vfs.write("/left_dir/one.txt", "1")
    vfs.write("/right_dir/two.txt", "2")

    store = GuiStateStore(prefs_path=None)
    tab = store.active_tab()
    tab.left_pane.current_path = "/left_dir"
    store.toggle_split(0)
    assert tab.right_pane is not None
    tab.right_pane.current_path = "/right_dir"
    store.set_clipboard("copy", ["/left_dir/one.txt", "/right_dir/two.txt"])

    nav = NavigatorPage()
    info = InfoPanel()
    nav.set_info_panel_widget(info)
    nav.resize(win_width, win_height)
    nav.show()
    nav.refresh(vfs, store)
    qapp.processEvents()

    try:
        assert nav.left_pane._pane_state.current_path == "/left_dir"
        assert nav.right_pane.isVisible() is True
        assert nav.right_pane._pane_state.current_path == "/right_dir"
        assert nav.active_pane() is nav.left_pane
        assert nav.left_pane.property("active") == "true"

        nav.set_active_side("right")
        assert nav.active_pane() is nav.right_pane
        assert nav.right_pane.property("active") == "true"
        assert nav.left_pane.property("active") == "false"

        assert nav.clipboard_bar.isVisible() is True
        assert nav.clipboard_bar.badge_label.text() == "Copy · 2 items"
        store.clear_clipboard()
        nav.clipboard_bar.update_clipboard(store.clipboard())
        assert nav.clipboard_bar.isVisible() is False

        # Clean 3-region splitter bounds at 1440px and 960px
        for region in (nav.nav_panel, nav._center_container, nav._info_slot):
            assert region.width() > 0 and region.height() > 0
            assert region.geometry().right() <= win_width
        assert nav.left_pane.width() > 0 and nav.right_pane.width() > 0
    finally:
        nav.close()


# =====================================================================
# Phase 5: Info Panel & Dashboard (info_panel.py, dashboard_page.py)
# =====================================================================


def test_info_panel_editor_dirty_guard_lru_and_symlinks(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    vfs = VirtualFileSystem(cache_capacity=2)
    vfs.mkdir("/docs")
    vfs.write("/docs/a.txt", "alpha")
    vfs.write("/docs/b.txt", "beta")
    vfs.write("/docs/c.txt", "gamma")  # Evicts /docs/a.txt from capacity=2 LRU cache
    vfs.ln_s("/docs/c.txt", "/docs/ok_link")
    vfs.ln_s("/docs/missing.txt", "/docs/dangling")
    vfs.ln_s("/docs/loop_b", "/docs/loop_a")
    vfs.ln_s("/docs/loop_a", "/docs/loop_b")

    store = GuiStateStore(prefs_path=None)
    panel = InfoPanel()
    panel.resize(300, 660)
    panel.show()
    qapp.processEvents()

    try:
        # Inspect /docs/c.txt -> MRU Rank #1
        panel.inspect_path(vfs, store, "/docs/c.txt")
        assert panel.preview_stack.currentWidget() is panel.editor
        assert panel.editor.toPlainText() == "gamma"
        assert panel.lru_val.text() == "Cached (Rank #1)"
        assert panel.is_dirty() is False

        # Make dirty edits -> re-inspecting same path MUST NOT clobber unsaved edits
        panel.editor.setPlainText("unsaved edit")
        assert panel.is_dirty() is True
        assert panel.dirty_badge.isVisible() is True
        assert panel.save_btn.isEnabled() is True
        assert panel.revert_btn.isEnabled() is True

        panel.inspect_path(vfs, store, "/docs/c.txt")
        assert panel.editor.toPlainText() == "unsaved edit"
        assert panel.is_dirty() is True

        # confirm_discard_unsaved: Cancel returns False and preserves edits; Discard reverts
        monkeypatch.setattr(
            QMessageBox, "question", lambda *_a, **_kw: QMessageBox.StandardButton.Cancel
        )
        assert panel.confirm_discard_unsaved(panel, lambda: True) is False
        assert panel.editor.toPlainText() == "unsaved edit"

        monkeypatch.setattr(
            QMessageBox, "question", lambda *_a, **_kw: QMessageBox.StandardButton.Discard
        )
        assert panel.confirm_discard_unsaved(panel, lambda: True) is True
        assert panel.editor.toPlainText() == "gamma"
        assert panel.is_dirty() is False

        # Inspect directory -> terminal button visible and emits terminalRequested("/docs")
        term_targets: list[str] = []
        panel.terminalRequested.connect(term_targets.append)
        panel.inspect_path(vfs, store, "/docs")
        assert panel.preview_stack.currentWidget() is panel._placeholder_box
        assert panel.terminal_btn.isVisible() is True
        panel.terminal_btn.click()
        assert term_targets == ["/docs"]

        # Dangling & ELOOP symlinks display errors WITHOUT mutating LRU cache
        stats_before = vfs.stats()
        panel.inspect_path(vfs, store, "/docs/dangling")
        assert "ENOENT" in panel.link_status_val.text()
        panel.inspect_path(vfs, store, "/docs/loop_a")
        assert "ELOOP" in panel.link_status_val.text()
        assert " -> " in panel.link_status_val.text()
        stats_after = vfs.stats()
        assert stats_after["cache_mru_to_lru"] == stats_before["cache_mru_to_lru"]
        assert stats_after["cache_hits"] == stats_before["cache_hits"]
        assert stats_after["cache_misses"] == stats_before["cache_misses"]
    finally:
        panel.close()


def test_dashboard_page_categories_filters_and_tag_manager(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    vfs = VirtualFileSystem(cache_capacity=3)
    vfs.mkdir("/work")
    vfs.write("/work/small.txt", "hi")
    vfs.write("/work/big.bin", "z" * 500)
    vfs.write("/work/mid.py", "m" * 50)
    vfs.cat("/work/small.txt")  # MRU order: small.txt, mid.py, big.bin

    store = GuiStateStore(prefs_path=None)
    store.create_or_update_tag("Backend", "#4791e6")
    store.create_or_update_tag("Review", "#9b6be3")
    store.toggle_favorite("/work")
    store.toggle_favorite("/work/big.bin")
    store.set_path_tags("/work/big.bin", ["Backend"])
    store.set_path_tags("/work/mid.py", ["Review"])

    dash = DashboardPage()
    dash.resize(1200, 760)
    dash.show()
    dash.refresh(vfs, store)
    qapp.processEvents()

    try:
        assert dash.favorites_card.count_label.text() == "2"
        assert dash.tagged_card.count_label.text() == "2"
        assert dash.largest_card.count_label.text() == "3"
        assert dash.recent_card.count_label.text() == "3"

        # Favorites + type filter pills (Folders / Files / All)
        assert [c.path for c in dash.item_cards()] == ["/work", "/work/big.bin"]
        dash.filter_folders_btn.click()
        assert [c.path for c in dash.item_cards()] == ["/work"]
        dash.filter_files_btn.click()
        assert [c.path for c in dash.item_cards()] == ["/work/big.bin"]
        dash.filter_all_btn.click()

        # Sort dropdown (Name A-Z) & List/Grid toggle
        dash.sort_combo.setCurrentIndex(1)
        assert [c.path for c in dash.item_cards()] == ["/work/big.bin", "/work"]
        dash.view_toggle_btn.click()
        assert dash._layout_mode == "grid"
        dash.sort_combo.setCurrentIndex(0)

        # Largest Files uses vfs.du("/", top=20, by="size")
        dash.set_active_category("largest")
        assert [c.path for c in dash.item_cards()] == [
            "/work/big.bin",
            "/work/mid.py",
            "/work/small.txt",
        ]

        # Recently Viewed uses vfs.stats()["cache_mru_to_lru"]
        dash.set_active_category("recent")
        assert [c.path for c in dash.item_cards()] == [
            "/work/small.txt",
            "/work/mid.py",
            "/work/big.bin",
        ]

        # Tagged category + Tag Manager create/rename/delete/filter
        created: list[tuple[str, str]] = []
        renamed: list[tuple[str, str]] = []
        deleted: list[str] = []
        dash.tagCreated.connect(lambda n, c: created.append((n, c)))
        dash.tagRenamed.connect(lambda o, n: renamed.append((o, n)))
        dash.tagDeleted.connect(deleted.append)

        dash.set_active_category("tagged")
        assert dash.tag_manager_card.isVisible() is True
        assert len(dash.item_cards()) == 2

        # Filter to "Backend" tag
        backend_btn = next(
            b
            for b in dash._tag_rows_box.findChildren(type(dash.all_tags_filter_btn))
            if b.text().startswith("Backend ")
        )
        backend_btn.click()
        assert [c.path for c in dash.item_cards()] == ["/work/big.bin"]
        dash.all_tags_filter_btn.click()
        assert len(dash.item_cards()) == 2

        # Create tag
        dash.tag_input.setText("Infra")
        dash.create_tag_btn.click()
        assert len(created) == 1 and created[0][0] == "Infra"

        # Rename & Delete tag buttons
        monkeypatch.setattr(
            "minifs.gui.dashboard_page.RenameDialog.get_text",
            lambda *_a, **_kw: ("API", True),
        )
        rename_btn = next(
            b
            for b in dash._tag_rows_box.findChildren(type(dash.view_toggle_btn))
            if b.toolTip() == "Rename 'Backend'"
        )
        rename_btn.click()
        assert renamed == [("Backend", "API")]

        del_btn = next(
            b
            for b in dash._tag_rows_box.findChildren(type(dash.view_toggle_btn))
            if b.toolTip() == "Delete 'Review'"
        )
        del_btn.click()
        assert deleted == ["Review"]
    finally:
        dash.close()


# =====================================================================
# Phase 6: Popovers & Modals (popovers.py, modals.py)
# =====================================================================


def test_status_center_and_tag_picker_popovers(qapp: QApplication) -> None:
    vfs = VirtualFileSystem()
    vfs.mkdir("/docs")
    vfs.write("/docs/a.txt", "hello")
    vfs.write("/docs/b.txt", "world")

    store = GuiStateStore(prefs_path=None)
    store.create_or_update_tag("Work", "#4791e6")
    store.create_or_update_tag("Review", "#9b6be3")
    store.set_path_tags("/docs/a.txt", ["Work", "Review"])
    store.set_path_tags("/docs/b.txt", ["Work"])

    # 1. StatusCenterPopover
    status_pop = StatusCenterPopover()
    try:
        status_pop.refresh(vfs, store)
        assert status_pop.undo_info_label.text() == "Undo stack is empty"
        assert status_pop.undo_btn.isEnabled() is False
        assert status_pop.op_row_count() == 0

        vfs.rm("/docs/a.txt")
        op1 = store.record_operation("Delete", "/docs/a.txt", success=True, detail="Undo ready")
        store.record_operation("Save", "/docs/b.txt", success=False, detail="EIO")
        status_pop.refresh(vfs, store)

        assert "/docs/a.txt" in status_pop.undo_info_label.text()
        assert status_pop.undo_btn.isEnabled() is True
        assert status_pop.op_row_count() == 2

        undo_hits: list[bool] = []
        dismissed: list[str] = []
        cleared: list[bool] = []
        status_pop.undoRequested.connect(lambda: undo_hits.append(True))
        status_pop.dismissOperationRequested.connect(dismissed.append)
        status_pop.clearCompletedRequested.connect(lambda: cleared.append(True))

        status_pop.undo_btn.click()
        assert len(undo_hits) == 1

        # Click dismiss button on op1 row (reversed order -> op1 is index 1)
        btn_op1 = status_pop._op_rows[1].findChild(QToolButton, "tabCloseBtn")
        assert btn_op1 is not None
        btn_op1.click()
        assert dismissed == [op1.op_id]

        status_pop.clear_btn.click()
        assert len(cleared) == 1
    finally:
        status_pop.close()

    # 2. TagPickerPopover
    tag_pop = TagPickerPopover()
    try:
        tag_pop.open_for_paths(["/docs/a.txt", "/docs/b.txt"], store, QPoint(100, 100))
        checks = tag_pop.tag_checkboxes()
        assert checks["Work"].checkState() == Qt.CheckState.Checked
        assert checks["Review"].checkState() == Qt.CheckState.PartiallyChecked

        toggled: list[tuple[list[str], str]] = []
        created: list[tuple[str, str]] = []
        tag_pop.tagToggled.connect(lambda paths, t: toggled.append((list(paths), t)))
        tag_pop.tagCreated.connect(lambda n, c: created.append((n, c)))

        checks["Work"].click()
        assert toggled == [(["/docs/a.txt", "/docs/b.txt"], "Work")]

        tag_pop.search_input.setText("Deploy")
        assert tag_pop.create_btn.isVisible() is True
        assert tag_pop.create_btn.text() == "Create 'Deploy'"
        tag_pop.create_btn.click()
        assert len(created) == 1 and created[0][0] == "Deploy"
    finally:
        tag_pop.close()


def test_quick_view_global_search_and_command_palette_modals(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    vfs = VirtualFileSystem()
    vfs.mkdir("/docs")
    vfs.write("/docs/readme.md", "# Title\n\nneedle inside markdown")
    vfs.write("/docs/notes.txt", "plain text")

    # 1. QuickViewDialog: Markdown split preview, sibling navigation, dirty guard, save
    qv = QuickViewDialog(
        vfs,
        "/docs/readme.md",
        sibling_paths=["/docs/readme.md", "/docs/notes.txt"],
    )
    qv.show()
    qapp.processEvents()
    try:
        assert qv.open_path() == "/docs/readme.md"
        assert qv.markdown_preview.isVisible() is True
        assert qv.split_preview_btn.isChecked() is True
        assert "Title" in qv.markdown_preview.toPlainText()
        assert len(qv.sibling_tiles()) == 2

        saved: list[tuple[str, str]] = []
        qv.fileSaved.connect(lambda p, txt: saved.append((p, txt)))

        qv.editor.setPlainText("# Updated\n\nneedle inside markdown")
        assert qv.is_dirty() is True
        assert qv.save_btn.isEnabled() is True

        # Dirty guard Cancel stays on readme.md; Save persists and switches to notes.txt
        monkeypatch.setattr(
            QMessageBox, "question", lambda *_a, **_kw: QMessageBox.StandardButton.Cancel
        )
        assert qv.switch_to_path("/docs/notes.txt") is False
        assert qv.open_path() == "/docs/readme.md"

        monkeypatch.setattr(
            QMessageBox, "question", lambda *_a, **_kw: QMessageBox.StandardButton.Save
        )
        qv.filmstrip_scroll.setFocus()
        QTest.keyClick(qv, Qt.Key.Key_Right)
        assert saved == [("/docs/readme.md", "# Updated\n\nneedle inside markdown")]
        assert qv.open_path() == "/docs/notes.txt"
        assert qv.is_dirty() is False
        assert vfs.cat("/docs/readme.md") == "# Updated\n\nneedle inside markdown"

        QTest.keyClick(qv, Qt.Key.Key_Left)
        assert qv.open_path() == "/docs/readme.md"
    finally:
        qv.close()

    # 2. GlobalSearchModal: Prefix (Trie), Find Name (BFS), Grep Content (BFS)
    gs = GlobalSearchModal(vfs)
    gs.show()
    qapp.processEvents()
    try:
        chosen: list[str] = []
        gs.resultSelected.connect(chosen.append)

        gs.search_input.setText("read")
        gs.run_search_now()
        assert gs.results_list.count() >= 1
        assert gs.results_list.item(0).data(Qt.ItemDataRole.UserRole) == "/docs/readme.md"

        gs.set_mode("find")
        gs.search_input.setText("*.txt")
        gs.run_search_now()
        assert gs.results_list.count() == 1
        assert gs.results_list.item(0).data(Qt.ItemDataRole.UserRole) == "/docs/notes.txt"

        gs.set_mode("grep")
        gs.search_input.setText("needle")
        gs.run_search_now()
        assert gs.results_list.count() == 1
        assert gs.results_list.item(0).data(Qt.ItemDataRole.UserRole) == "/docs/readme.md"

        QTest.keyClick(gs.search_input, Qt.Key.Key_Return)
        assert chosen == ["/docs/readme.md"]
    finally:
        gs.close()

    # 3. CommandPaletteModal: filtering + commandTriggered
    cp = CommandPaletteModal()
    cp.show()
    qapp.processEvents()
    try:
        cmds: list[str] = []
        cp.commandTriggered.connect(cmds.append)
        assert cp.command_list.count() >= 17

        cp.filter_input.setText("split")
        assert cp.command_list.count() == 1
        QTest.keyClick(cp.filter_input, Qt.Key.Key_Return)
        assert cmds == ["toggle_split"]
    finally:
        cp.close()


# =====================================================================
# Phase 7: End-to-End MiniFSWindow, App CLI & Offscreen Layout
# =====================================================================


def test_main_window_navigation_tabs_split_and_dnd(qapp: QApplication) -> None:
    vfs = VirtualFileSystem()
    vfs.mkdir("/alpha/nested", parents=True)
    vfs.mkdir("/beta")
    vfs.write("/alpha/item.txt", "payload")

    win = MiniFSWindow(vfs, state_path=None)
    win.show()
    qapp.processEvents()

    try:
        assert win.findChildren(QToolBar) == []
        assert win.active_page_id() == "home"

        # Clicking User Directory card -> switches to NavigatorPage at /alpha
        alpha_card = next(
            c for c in win.home_page.dir_cards() if c.title_label.text() == "alpha"
        )
        QTest.mouseClick(alpha_card, Qt.MouseButton.LeftButton)
        assert win.active_page_id() == "navigator"
        assert vfs.pwd() == "/alpha"

        # Page switching (Home / Navigator / Dashboard / Settings)
        win.switch_page("dashboard")
        assert win.active_page_id() == "dashboard"
        win.switch_page("settings")
        assert win.active_page_id() == "settings"
        win.switch_page("navigator")
        assert win.active_page_id() == "navigator"

        # Tabs & Split View: "alpha ◇ beta"
        win.toolbar.tab_bar.new_tab_btn.click()
        assert len(win.state.tabs()) == 2
        win.navigate_to("/alpha")
        win._toggle_split_view()
        assert win.state.active_tab().split_enabled is True
        win.navigate_to("/beta", pane_side="right")
        assert win.toolbar.tab_bar.tab_labels()[1] == "alpha ◇ beta"
        assert win.navigator_page.left_pane._pane_state.current_path == "/alpha"
        assert win.navigator_page.right_pane._pane_state.current_path == "/beta"

        # DnD move between Split View panes (left /alpha/item.txt -> right /beta)
        mime = QMimeData()
        mime.setData(MINIFS_PATH_MIME, json.dumps(["/alpha/item.txt"]).encode("utf-8"))
        drop_ev = QDropEvent(
            QPointF(10, 10),
            Qt.DropAction.MoveAction,
            mime,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        win.navigator_page.right_pane.list_view.dropEvent(drop_ev)
        assert "item.txt" in vfs.ls("/beta")
        assert "item.txt" not in vfs.ls("/alpha")

        # Same-folder drop/move is a clean no-op
        assert win.move_paths(["/beta/item.txt"], "/beta") is False
        assert "item.txt" in vfs.ls("/beta")

        # DnD move onto NavigationPanel tree folder (/alpha/nested)
        root_tree = win.navigator_page.nav_panel.tree.topLevelItem(0)
        assert root_tree is not None
        alpha_tree = next(
            root_tree.child(i)
            for i in range(root_tree.childCount())
            if root_tree.child(i).text(0) == "alpha"
        )
        alpha_tree.setExpanded(True)
        nested_tree = alpha_tree.child(0)
        qapp.processEvents()
        mime2 = QMimeData()
        mime2.setData(MINIFS_PATH_MIME, json.dumps(["/beta/item.txt"]).encode("utf-8"))
        tree_drop = QDropEvent(
            QPointF(win.navigator_page.nav_panel.tree.visualItemRect(nested_tree).center()),
            Qt.DropAction.MoveAction,
            mime2,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        win.navigator_page.nav_panel.tree.dropEvent(tree_drop)
        assert "item.txt" in vfs.ls("/alpha/nested")

        # Closing all tabs resets the last remaining tab to "/"
        win._on_tab_closed(1)
        win._on_tab_closed(0)
        assert len(win.state.tabs()) == 1
        assert win.state.active_tab().left_pane.current_path == "/"
    finally:
        win.close()


def test_main_window_crud_clipboard_metadata_reset_and_lru_rebuild(
    qapp: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state_file = tmp_path / "state.json"
    prefs_file = tmp_path / "gui_prefs.json"
    vfs = VirtualFileSystem(cache_capacity=4)
    save_snapshot(vfs, state_file)

    win = MiniFSWindow(vfs, state_path=state_file, prefs_path=prefs_file)
    win.show()
    qapp.processEvents()

    try:
        win.switch_page("navigator")
        assert win.create_folder("proj")
        assert win.create_folder("sub", parent_dir="/proj")
        assert win.create_file("spec.md", parent_dir="/proj/sub")
        assert win.create_symlink("/proj/sub/spec.md", "spec_link", parent_dir="/proj")

        # Attach Favorite + Tag + appearance pref
        win.state.update_pref("banner_theme", "teal_aurora")
        win.state.create_or_update_tag("Core", "#4791e6")
        win.state.toggle_favorite("/proj")
        win.state.toggle_favorite("/proj/sub/spec.md")
        win.state.toggle_path_tag("/proj/sub/spec.md", "Core")

        # Rename /proj -> /repo remaps exact & nested Favorites/Tags
        assert win.rename_path("/proj", "repo")
        assert win.state.prefs.favorites == ["/repo", "/repo/sub/spec.md"]
        assert win.state.tags_for_path("/repo/sub/spec.md") == ["Core"]

        # Clipboard Copy & Paste into /dest
        assert win.create_folder("dest")
        win.navigate_to("/repo/sub")
        win.navigator_page.active_pane().set_selected_paths(["/repo/sub/spec.md"])
        win.copy_selected()
        assert win.navigator_page.clipboard_bar.isVisible() is True
        win.navigate_to("/dest")
        assert win.paste_clipboard() is True
        assert "spec.md" in win.vfs.ls("/dest")

        # Delete /repo hides favorites/tags without purging, and Undo restores them
        assert win.delete_paths(["/repo"])
        assert win.state.visible_favorites(win.vfs) == []
        assert win.state.visible_tagged_paths(win.vfs) == []
        assert "/repo" in win.state.prefs.favorites

        assert win.undo_delete()
        assert win.state.visible_favorites(win.vfs) == ["/repo", "/repo/sub/spec.md"]
        assert win.state.visible_tagged_paths(win.vfs) == [("/repo/sub/spec.md", ["Core"])]

        # Live LRU cache capacity rebuild with non-empty undo stack
        win.delete_paths(["/dest/spec.md"])  # undo_depth == 1
        assert int(win.vfs.stats()["undo_depth"]) == 1

        monkeypatch.setattr(
            QMessageBox, "question", lambda *_a, **_kw: QMessageBox.StandardButton.Cancel
        )
        assert win.set_cache_capacity(12, confirm=True) is False
        assert int(win.vfs.stats()["cache_capacity"]) == 4
        assert win.settings_page.cache_spinbox.value() == 4

        monkeypatch.setattr(
            QMessageBox, "question", lambda *_a, **_kw: QMessageBox.StandardButton.Yes
        )
        assert win.set_cache_capacity(12, confirm=True) is True
        assert int(win.vfs.stats()["cache_capacity"]) == 12
        assert int(win.vfs.stats()["undo_depth"]) == 0
        assert win.state.prefs.cache_capacity == 12
        assert "repo" in win.vfs.ls("/")

        # Confirmed Reset wipes VFS & path metadata while preserving appearance & tag definitions
        assert win.reset_vfs(confirm=True) is True
        assert win.vfs.ls("/") == []
        assert win.state.prefs.favorites == []
        assert win.state.prefs.path_tags == {}
        assert win.state.all_tags() == {"Core": "#4791e6"}
        assert win.state.prefs.banner_theme == "teal_aurora"
        assert load_snapshot(state_file).ls("/") == []
    finally:
        win.close()


def test_app_cli_parsing_and_ephemeral_mode(
    qapp: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, object] = {}

    class _DummyApp:
        def __init__(self, _argv: list[str]) -> None:
            pass

        def setApplicationName(self, _name: str) -> None:
            pass

        def setStyleSheet(self, _qss: str) -> None:
            pass

        def exec(self) -> int:
            return 0

    class _DummyWindow:
        def __init__(
            self,
            vfs: VirtualFileSystem,
            state_path: Path | None = None,
            prefs_path: Path | None = None,
        ) -> None:
            captured["cache_capacity"] = vfs.stats()["cache_capacity"]
            captured["state_path"] = state_path
            captured["prefs_path"] = prefs_path

        def show(self) -> None:
            captured["shown"] = True

    monkeypatch.setattr(gui_app, "QApplication", _DummyApp)
    monkeypatch.setattr(gui_app, "MiniFSWindow", _DummyWindow)

    def _fake_exit(code: int = 0) -> None:
        raise SystemExit(code)

    monkeypatch.setattr(gui_app.sys, "exit", _fake_exit)

    custom_state = tmp_path / "custom" / "state.json"
    with pytest.raises(SystemExit) as exc1:
        gui_app.main(["--state", str(custom_state), "--cache-size", "12"])
    assert exc1.value.code == 0
    assert captured["state_path"] == custom_state
    assert captured["prefs_path"] == custom_state.parent / "gui_prefs.json"
    assert captured["cache_capacity"] == 12
    assert captured["shown"] is True

    captured.clear()
    with pytest.raises(SystemExit) as exc2:
        gui_app.main(["--ephemeral"])
    assert exc2.value.code == 0
    assert captured["state_path"] is None
    assert captured["prefs_path"] is None
    assert captured["cache_capacity"] == 4


@pytest.mark.parametrize("win_width,win_height", [(1440, 900), (960, 640)])
def test_main_window_offscreen_layout_at_1440_and_960(
    qapp: QApplication, win_width: int, win_height: int
) -> None:
    vfs = VirtualFileSystem()
    vfs.mkdir("/docs")
    vfs.mkdir("/projects")
    vfs.write("/docs/readme.md", "# MiniFS\n\nSigma UI")
    vfs.write("/projects/app.py", "print('ok')")

    win = MiniFSWindow(vfs, state_path=None)
    win.resize(win_width, win_height)
    win.show()
    qapp.processEvents()

    try:
        assert win.findChildren(QToolBar) == []
        assert win.toolbar.height() == 54
        assert win.nav_rail.width() == 48

        for page_id in ("home", "navigator", "dashboard", "settings"):
            win.switch_page(page_id)
            if page_id == "navigator":
                win.state.toggle_split(0)
                win.state.set_clipboard("copy", ["/docs/readme.md"])
                win.refresh_all()
            qapp.processEvents()

            pm = win.grab()
            assert not pm.isNull()
            assert win.toolbar.geometry().right() <= win_width
            assert win.page_stack.width() > 0
            assert win.page_stack.geometry().right() <= win_width
    finally:
        win.close()
