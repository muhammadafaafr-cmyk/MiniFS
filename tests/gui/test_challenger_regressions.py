"""Adversarial regression tests for MiniFS Sigma UI edge cases."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from unittest.mock import MagicMock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from minifs.fs.persistence import load_snapshot, save_snapshot
from minifs.fs.vfs import VirtualFileSystem
from minifs.gui.main_window import MiniFSWindow
from minifs.gui.styles import SIGMA_STYLESHEET


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    app.setStyleSheet(SIGMA_STYLESHEET)
    return app


def test_reselecting_dirty_open_file_does_not_clobber_edits(qapp: QApplication) -> None:
    """Re-selecting the already-open dirty file must not silently overwrite unsaved edits."""
    vfs = VirtualFileSystem()
    vfs.mkdir("/docs")
    vfs.write("/docs/notes.txt", "original disk text")

    win = MiniFSWindow(vfs, state_path=None)
    win.show()
    qapp.processEvents()
    try:
        win.switch_page("navigator")
        win.navigate_to("/docs")
        pane = win.navigator_page.active_pane()

        row_notes = next(
            r
            for r in range(pane.list_view.rowCount())
            if pane.list_view.item(r, 0).data(Qt.ItemDataRole.UserRole) == "/docs/notes.txt"
        )
        pane.list_view.selectRow(row_notes)
        assert win.info_panel.open_file_path() == "/docs/notes.txt"
        assert win.info_panel.editor.toPlainText() == "original disk text"

        win.info_panel.editor.setPlainText("unsaved user edits")
        assert win.info_panel.is_dirty() is True

        # Re-emit selection change for the same open file
        win._on_pane_selection_changed("left", ["/docs/notes.txt"])
        assert win.info_panel.editor.toPlainText() == "unsaved user edits"
        assert win.info_panel.is_dirty() is True
    finally:
        win.info_panel.revert()
        win.close()


def test_symlink_selection_preserves_detailed_info_panel_notices(
    qapp: QApplication,
) -> None:
    """Selecting folder, dangling, or cyclic symlinks preserves detailed InfoPanel notices."""
    vfs = VirtualFileSystem(cache_capacity=3)
    vfs.mkdir("/real_dir")
    vfs.write("/real_dir/seed.txt", "seed")
    vfs.ln_s("/real_dir", "/dir_link")
    vfs.ln_s("/missing", "/dangling_link")
    vfs.ln_s("/loop_b", "/loop_a")
    vfs.ln_s("/loop_a", "/loop_b")

    win = MiniFSWindow(vfs, state_path=None)
    try:
        win.switch_page("navigator")
        stats_before = vfs.stats()

        win._on_pane_selection_changed("left", ["/dir_link"])
        assert vfs.pwd() == "/"
        assert win.info_panel.preview_stack.currentWidget() is win.info_panel._placeholder_box
        assert "/real_dir" in win.info_panel.preview_placeholder.text()
        assert win.info_panel.link_target_val.text() == "/real_dir"
        assert "Valid -> /real_dir" in win.info_panel.link_status_val.text()

        win._on_pane_selection_changed("left", ["/dangling_link"])
        assert "ENOENT" in win.info_panel.preview_placeholder.text()
        assert "ENOENT" in win.info_panel.link_status_val.text()
        assert win.info_panel.link_target_val.text() == "/missing"

        win._on_pane_selection_changed("left", ["/loop_a"])
        assert "ELOOP" in win.info_panel.preview_placeholder.text()
        assert "ELOOP" in win.info_panel.link_status_val.text()
        assert " -> " in win.info_panel.link_status_val.text()
        assert win.info_panel.link_target_val.text() == "/loop_b"

        # Inspecting symlinks above must not pollute LRU cache
        stats_after = vfs.stats()
        assert stats_after["cache_mru_to_lru"] == stats_before["cache_mru_to_lru"]
        assert stats_after["cache_hits"] == stats_before["cache_hits"]
        assert stats_after["cache_misses"] == stats_before["cache_misses"]
    finally:
        win.close()


def test_dirty_guard_prompts_once_on_discard_and_restores_selection_on_cancel(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dirty guard prompts once on Discard and restores prior selection cleanly on Cancel."""
    vfs = VirtualFileSystem()
    vfs.mkdir("/proj")
    vfs.write("/proj/one.txt", "first")
    vfs.write("/proj/two.txt", "second")

    win = MiniFSWindow(vfs, state_path=None)
    win.show()
    qapp.processEvents()
    try:
        win.switch_page("navigator")
        win.navigate_to("/proj")
        pane = win.navigator_page.active_pane()

        row_one = next(
            r
            for r in range(pane.list_view.rowCount())
            if pane.list_view.item(r, 0).data(Qt.ItemDataRole.UserRole) == "/proj/one.txt"
        )
        row_two = next(
            r
            for r in range(pane.list_view.rowCount())
            if pane.list_view.item(r, 0).data(Qt.ItemDataRole.UserRole) == "/proj/two.txt"
        )

        pane.list_view.selectRow(row_one)
        assert win.info_panel.open_file_path() == "/proj/one.txt"
        win.info_panel.editor.setPlainText("dirty edit")
        assert win.info_panel.is_dirty() is True

        # 1. Cancel switching to two.txt -> restores pane selection to one.txt & keeps dirty edits
        monkeypatch.setattr(
            QMessageBox,
            "question",
            lambda *_a, **_kw: QMessageBox.StandardButton.Cancel,
        )
        pane.list_view.selectRow(row_two)
        assert win.info_panel.open_file_path() == "/proj/one.txt"
        assert win.info_panel.editor.toPlainText() == "dirty edit"
        assert pane.selected_paths() == ["/proj/one.txt"]

        # Cancel switching tab or page -> stays on Navigator with dirty edits intact
        win.state.new_tab("/")
        win.state.set_active_tab(0)
        win._on_tab_selected(1)
        assert win.state.active_tab_index() == 0

        win.switch_page("home")
        assert win.active_page_id() == "navigator"
        assert win.info_panel.is_dirty() is True

        # 2. Discard when switching page -> prompts ONCE and clears dirty state
        calls = 0

        def _discard(*_a: object, **_kw: object) -> QMessageBox.StandardButton:
            nonlocal calls
            calls += 1
            return QMessageBox.StandardButton.Discard

        monkeypatch.setattr(QMessageBox, "question", _discard)
        win.switch_page("home")
        assert calls == 1
        assert win.active_page_id() == "home"
        assert win.info_panel.is_dirty() is False
    finally:
        win.close()


def test_multihop_dir_symlink_resolves_for_open_in_terminal_and_cleans_ephemeral_sync(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Multi-hop directory symlink resolves for Open in Terminal, and ephemeral sync cleans up."""
    vfs = VirtualFileSystem()
    vfs.mkdir("/deep/real/dir", parents=True)
    vfs.ln_s("/deep/real/dir", "/m_dir2")
    vfs.ln_s("/m_dir2", "/m_dir1")

    popen_mock = MagicMock()
    monkeypatch.setattr(
        "minifs.gui.utils.shutil.which",
        lambda name: "/usr/bin/kitty" if name == "kitty" else None,
    )
    monkeypatch.setattr(subprocess, "Popen", popen_mock)

    win = MiniFSWindow(vfs, state_path=None)
    try:
        win.switch_page("navigator")
        win.navigator_page.active_pane().set_selected_paths(["/m_dir1"])
        assert win._resolve_terminal_target_dir(None) == "/deep/real/dir"
        assert win.open_in_terminal(None) is True

        sync_path = win._ephemeral_sync_path
        assert sync_path is not None and sync_path.exists()
        cmd = popen_mock.call_args.args[0]
        assert cmd == [
            "/usr/bin/kitty",
            "uv",
            "run",
            "minifs",
            "--state",
            str(sync_path),
            "--cwd",
            "/deep/real/dir",
        ]
        assert popen_mock.call_args.kwargs["start_new_session"] is True

        # Subsequent GUI mutation syncs to temp snapshot; close() unlinks it
        assert win.create_file("note.txt", parent_dir="/deep/real/dir")
        assert "note.txt" in load_snapshot(sync_path).ls("/deep/real/dir")
        win.close()
        assert not sync_path.exists()
    finally:
        win.close()


def test_external_auto_reload_preserves_dirty_edits_and_gui_prefs(
    qapp: QApplication, tmp_path: Path
) -> None:
    """External state.json reload syncs VFS without clobbering dirty edits or gui_prefs.json."""
    state_file = tmp_path / "state.json"
    prefs_file = tmp_path / "gui_prefs.json"

    p_vfs = VirtualFileSystem()
    p_vfs.mkdir("/proj")
    p_vfs.write("/proj/app.py", "v1")
    save_snapshot(p_vfs, state_file)

    win = MiniFSWindow(load_snapshot(state_file), state_path=state_file, prefs_path=prefs_file)
    try:
        win.switch_page("navigator")
        win.navigate_to("/proj")
        win.state.create_or_update_tag("Keep", "#008a7c")
        win.state.toggle_favorite("/proj")
        win.state.toggle_path_tag("/proj/app.py", "Keep")

        win.navigator_page.active_pane().set_selected_paths(["/proj/app.py"])
        win._on_pane_selection_changed("left", ["/proj/app.py"])
        assert win.info_panel.editor.toPlainText() == "v1"

        # External CLI edits to state.json + mtime bump
        ext_vfs = load_snapshot(state_file)
        ext_vfs.write("/proj/app.py", "v2 from cli")
        ext_vfs.touch("/proj/cli_created.txt")
        save_snapshot(ext_vfs, state_file)
        bumped = state_file.stat().st_mtime_ns + 1_000_000_000
        os.utime(state_file, ns=(bumped, bumped))

        win._on_app_state_changed(Qt.ApplicationState.ApplicationActive)
        assert win.info_panel.editor.toPlainText() == "v2 from cli"
        assert "cli_created.txt" in win.vfs.ls("/proj")
        assert json.loads(prefs_file.read_text(encoding="utf-8"))["favorites"] == ["/proj"]

        # Dirty-editor protection: external reload MUST NOT overwrite unsaved edits
        win.info_panel.editor.setPlainText("unsaved local edit")
        assert win.info_panel.is_dirty() is True

        ext_vfs2 = load_snapshot(state_file)
        ext_vfs2.write("/proj/app.py", "v3 external")
        save_snapshot(ext_vfs2, state_file)
        bumped2 = state_file.stat().st_mtime_ns + 2_000_000_000
        os.utime(state_file, ns=(bumped2, bumped2))

        assert win.reload_from_disk(force=False) is False
        assert win.info_panel.editor.toPlainText() == "unsaved local edit"
        ops = win.state.operations()
        assert any("External changes detected" in op.detail for op in ops)
        assert json.loads(prefs_file.read_text(encoding="utf-8"))["path_tags"] == {
            "/proj/app.py": ["Keep"]
        }
    finally:
        win.info_panel.revert()
        win.close()


def test_three_hop_eloop_and_browsing_cache_purity(qapp: QApplication) -> None:
    """Browsing List/Grid views and 3-hop cyclic symlinks must not pollute LRU cache stats."""
    vfs = VirtualFileSystem(cache_capacity=3)
    vfs.mkdir("/real")
    vfs.write("/real/target.txt", "target")
    vfs.write("/seeded.txt", "seed")
    vfs.cat("/seeded.txt")

    vfs.ln_s("/real", "/dir_hop1")
    vfs.ln_s("/dir_hop1", "/dir_hop2")
    vfs.ln_s("/cyc_b", "/cyc_a")
    vfs.ln_s("/cyc_c", "/cyc_b")
    vfs.ln_s("/cyc_a", "/cyc_c")

    before = vfs.stats()
    win = MiniFSWindow(vfs, state_path=None)
    win.show()
    qapp.processEvents()
    try:
        win.switch_page("navigator")
        win.navigate_to("/")
        qapp.processEvents()
        win._toggle_active_pane_view_mode()  # Grid view
        qapp.processEvents()
        win._toggle_active_pane_view_mode()  # Back to List view
        qapp.processEvents()

        win._on_pane_selection_changed("left", ["/cyc_a"])
        assert "ELOOP" in win.info_panel.link_status_val.text()
        assert "/cyc_a -> /cyc_b -> /cyc_c -> /cyc_a" in win.info_panel.link_status_val.text()

        after = vfs.stats()
        assert after["cache_hits"] == before["cache_hits"]
        assert after["cache_misses"] == before["cache_misses"]
        assert after["cache_mru_to_lru"] == before["cache_mru_to_lru"]
    finally:
        win.close()


def test_focus_safety_shortcuts_do_not_hijack_text_inputs(qapp: QApplication) -> None:
    """Space, Delete, /, Ctrl+Z, Ctrl+C in text inputs must not trigger VFS/QuickView."""
    vfs = VirtualFileSystem()
    vfs.mkdir("/docs")
    vfs.write("/a.txt", "alpha")
    vfs.write("/deleted.txt", "gone")
    vfs.rm("/deleted.txt")

    win = MiniFSWindow(vfs, state_path=None)
    win.show()
    win.activateWindow()
    qapp.processEvents()
    try:
        win.switch_page("navigator")
        pane = win.navigator_page.active_pane()
        pane.list_view.selectRow(1)  # /a.txt
        qapp.processEvents()
        assert win.info_panel.open_file_path() == "/a.txt"

        quick_views: list[str] = []
        pane.quickViewRequested.connect(quick_views.append)
        wh = win.windowHandle()

        # 1. InfoPanel.editor
        win.info_panel.editor.setFocus()
        qapp.processEvents()
        assert qapp.focusWidget() is win.info_panel.editor
        win.info_panel.editor.setPlainText("abc")
        win.info_panel.editor.moveCursor(win.info_panel.editor.textCursor().MoveOperation.End)
        for key, mod in (
            (Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier),
            (Qt.Key.Key_Slash, Qt.KeyboardModifier.NoModifier),
            (Qt.Key.Key_X, Qt.KeyboardModifier.NoModifier),
            (Qt.Key.Key_Left, Qt.KeyboardModifier.NoModifier),
            (Qt.Key.Key_Delete, Qt.KeyboardModifier.NoModifier),
            (Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier),
            (Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier),
        ):
            QTest.keyClick(wh, key, mod)
        qapp.processEvents()
        assert win.info_panel.editor.toPlainText() == "abc /x"
        assert vfs.stats()["undo_depth"] == 1
        assert vfs.stat("/a.txt")["inode_id"] > 0
        assert quick_views == []

        # 2. filter_input
        pane.focus_filter()
        pane.filter_input.clear()
        qapp.processEvents()
        assert qapp.focusWidget() is pane.filter_input
        for key, mod in (
            (Qt.Key.Key_A, Qt.KeyboardModifier.NoModifier),
            (Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier),
            (Qt.Key.Key_Slash, Qt.KeyboardModifier.NoModifier),
            (Qt.Key.Key_B, Qt.KeyboardModifier.NoModifier),
            (Qt.Key.Key_Left, Qt.KeyboardModifier.NoModifier),
            (Qt.Key.Key_Delete, Qt.KeyboardModifier.NoModifier),
            (Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier),
            (Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier),
        ):
            QTest.keyClick(wh, key, mod)
        qapp.processEvents()
        assert pane.filter_input.text() == "a /b"
        assert vfs.stats()["undo_depth"] == 1
        assert quick_views == []

        # 3. path_edit
        pane.enter_path_edit()
        pane.path_edit.clear()
        qapp.processEvents()
        assert qapp.focusWidget() is pane.path_edit
        for key, mod in (
            (Qt.Key.Key_Slash, Qt.KeyboardModifier.NoModifier),
            (Qt.Key.Key_D, Qt.KeyboardModifier.NoModifier),
            (Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier),
        ):
            QTest.keyClick(wh, key, mod)
        qapp.processEvents()
        assert pane.path_edit.text() == "/d "
        assert vfs.stats()["undo_depth"] == 1
        assert quick_views == []
    finally:
        win.info_panel.revert()
        win.close()


def test_cross_pane_dirty_edit_cancel_preserves_active_side_and_selection(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cancelling dirty-edit switch across Split panes keeps active_side and selection."""
    vfs = VirtualFileSystem()
    vfs.mkdir("/left_dir")
    vfs.mkdir("/right_dir")
    vfs.write("/left_dir/doc1.txt", "left original")
    vfs.write("/right_dir/r1.txt", "right file")
    vfs.write("/right_dir/r2.txt", "right file 2")

    win = MiniFSWindow(vfs, state_path=None)
    win.show()
    qapp.processEvents()
    try:
        win.switch_page("navigator")
        win._toggle_split_view()
        win.navigate_to("/left_dir", pane_side="left")
        win.navigate_to("/right_dir", pane_side="right")
        qapp.processEvents()

        left_pane = win.navigator_page.left_pane
        right_pane = win.navigator_page.right_pane

        # Keep a pre-existing selection in right_pane, then focus & edit in left_pane
        right_pane.set_selected_paths(["/right_dir/r1.txt"])
        win.navigator_page.set_active_side("left")
        win._on_active_side_changed("left")
        left_pane.list_view.selectRow(0)
        qapp.processEvents()
        assert win.info_panel.open_file_path() == "/left_dir/doc1.txt"

        win.info_panel.editor.setPlainText("unsaved left edit")
        assert win.info_panel.is_dirty() is True
        assert win.state.active_tab().active_side == "left"

        monkeypatch.setattr(
            QMessageBox,
            "question",
            lambda *_a, **_kw: QMessageBox.StandardButton.Cancel,
        )

        # Selecting an item in right_pane and cancelling must NOT flip active_side
        right_pane.list_view.selectRow(1)
        qapp.processEvents()
        assert win.state.active_tab().active_side == "left"
        assert win.navigator_page.active_side() == "left"
        assert win.vfs.pwd() == "/left_dir"
        assert win.info_panel.open_file_path() == "/left_dir/doc1.txt"
        assert win.info_panel.current_text() == "unsaved left edit"
        assert left_pane.selected_paths() == ["/left_dir/doc1.txt"]

        # Navigating right_pane and cancelling must NOT flip active_side either
        win.navigate_to("/", pane_side="right")
        assert win.state.active_tab().active_side == "left"
        assert win.navigator_page.active_side() == "left"
        assert win.state.active_tab().right_pane is not None
        assert win.state.active_tab().right_pane.current_path == "/right_dir"
    finally:
        win.info_panel.revert()
        win.close()


def test_navigator_960x640_layout_has_no_crushed_overlapping_controls_or_overflow(
    qapp: QApplication,
) -> None:
    """At 960x640 offscreen, Navigator controls must not overlap or clip outside pane bounds."""
    vfs = VirtualFileSystem()
    vfs.mkdir("/docs")
    vfs.mkdir("/projects")
    vfs.write("/docs/readme.md", "# Title")

    win = MiniFSWindow(vfs, state_path=None)
    win.resize(960, 640)
    win.show()
    qapp.processEvents()
    try:
        win.switch_page("navigator")
        qapp.processEvents()

        def _layout_overlaps(root_widget: QWidget) -> list[tuple[str, str, str]]:
            hits: list[tuple[str, str, str]] = []
            for parent_w in [root_widget, *root_widget.findChildren(QWidget)]:
                lay = parent_w.layout()
                if lay is None or not parent_w.isVisibleTo(win):
                    continue
                boxes: list[tuple[str, object]] = []
                for idx in range(lay.count()):
                    item = lay.itemAt(idx)
                    cw = item.widget() if item is not None else None
                    if cw is not None and cw.isVisibleTo(win):
                        boxes.append((cw.objectName() or type(cw).__name__, cw.geometry()))
                for i in range(len(boxes)):
                    for j in range(i + 1, len(boxes)):
                        n1, r1 = boxes[i]
                        n2, r2 = boxes[j]
                        inter = r1.intersected(r2)  # type: ignore[attr-defined]
                        if inter.width() > 2 and inter.height() > 2:
                            hits.append((parent_w.objectName() or type(parent_w).__name__, n1, n2))
            return hits

        assert _layout_overlaps(win.navigator_page) == []

        # Also check with Split View enabled at 960x640
        win._toggle_split_view()
        qapp.processEvents()
        assert _layout_overlaps(win.navigator_page) == []
        for pane in (win.navigator_page.left_pane, win.navigator_page.right_pane):
            addr_bar = pane.findChild(QWidget, "paneAddressBar")
            assert addr_bar is not None
            for child in addr_bar.findChildren(QWidget):
                if child.isVisibleTo(win) and child.parent() is addr_bar:
                    assert child.geometry().right() <= addr_bar.width()
    finally:
        win.close()


def test_focusing_unselected_split_pane_preserves_dirty_edits(qapp: QApplication) -> None:
    """Focusing an unselected Split View pane when InfoPanel is dirty preserves unsaved edits."""
    vfs = VirtualFileSystem()
    vfs.mkdir("/left")
    vfs.mkdir("/right")
    vfs.write("/left/edit.txt", "original")
    vfs.write("/right/other.txt", "other")

    win = MiniFSWindow(vfs, state_path=None)
    win.show()
    qapp.processEvents()
    try:
        win.switch_page("navigator")
        win._toggle_split_view()
        win.navigate_to("/left", pane_side="left")
        win.navigate_to("/right", pane_side="right")
        win.navigator_page.set_active_side("left")
        win._on_active_side_changed("left")

        left_pane = win.navigator_page.left_pane
        right_pane = win.navigator_page.right_pane
        left_pane.list_view.selectRow(0)
        qapp.processEvents()
        assert win.info_panel.open_file_path() == "/left/edit.txt"

        win.info_panel.editor.setPlainText("unsaved split edit")
        assert win.info_panel.is_dirty() is True
        assert right_pane.selected_paths() == []

        # Focus empty viewport on right pane -> activeSideChanged("right")
        QTest.mouseClick(right_pane.list_view.viewport(), Qt.MouseButton.LeftButton)
        qapp.processEvents()
        assert win.navigator_page.active_side() == "right"
        assert win.info_panel.is_dirty() is True
        assert win.info_panel.open_file_path() == "/left/edit.txt"
        assert win.info_panel.editor.toPlainText() == "unsaved split edit"
    finally:
        win.info_panel.revert()
        win.close()


def test_escape_in_path_edit_exits_to_breadcrumbs_inside_window(qapp: QApplication) -> None:
    """Pressing Escape while path_edit has focus inside MiniFSWindow returns to breadcrumbs."""
    vfs = VirtualFileSystem()
    vfs.mkdir("/docs")

    win = MiniFSWindow(vfs, state_path=None)
    win.show()
    win.activateWindow()
    qapp.processEvents()
    try:
        win.switch_page("navigator")
        win.navigate_to("/docs")
        pane = win.navigator_page.active_pane()
        pane.enter_path_edit()
        qapp.processEvents()
        assert pane._addr_stack.currentWidget() is pane.path_edit
        assert qapp.focusWidget() is pane.path_edit

        pane.path_edit.setText("/should/not/commit")
        QTest.keyClick(pane.path_edit, Qt.Key.Key_Escape)
        qapp.processEvents()
        assert pane._addr_stack.currentWidget() is pane.breadcrumbs_widget
        assert pane.path_edit.text() == "/docs"
        assert vfs.pwd() == "/docs"
    finally:
        win.close()


def test_dashboard_tag_filter_resets_on_delete_and_remaps_on_rename(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dashboard tag filter remaps cleanly on tag rename and resets to All on tag deletion."""
    vfs = VirtualFileSystem()
    vfs.mkdir("/work")
    vfs.write("/work/a.py", "a")
    vfs.write("/work/b.py", "b")

    win = MiniFSWindow(vfs, state_path=None)
    win.show()
    qapp.processEvents()
    try:
        win.state.create_or_update_tag("Backend", "#4791e6")
        win.state.create_or_update_tag("Review", "#9b6be3")
        win.state.set_path_tags("/work/a.py", ["Backend"])
        win.state.set_path_tags("/work/b.py", ["Review"])

        dash = win.dashboard_page
        win.switch_page("dashboard")
        dash.set_active_category("tagged")
        qapp.processEvents()
        assert len(dash.item_cards()) == 2

        # Filter by "Backend"
        backend_btn = next(
            b
            for b in dash._tag_rows_box.findChildren(type(dash.all_tags_filter_btn))
            if b.text().startswith("Backend ")
        )
        backend_btn.click()
        assert dash._tag_filter == "Backend"
        assert [c.path for c in dash.item_cards()] == ["/work/a.py"]

        # Rename active filtered tag "Backend" -> "API" -> filter remaps, card remains visible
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
        qapp.processEvents()
        assert dash._tag_filter == "API"
        assert [c.path for c in dash.item_cards()] == ["/work/a.py"]

        # Delete active filtered tag "API" -> filter resets to None, remaining tagged items appear
        del_btn = next(
            b
            for b in dash._tag_rows_box.findChildren(type(dash.view_toggle_btn))
            if b.toolTip() == "Delete 'API'"
        )
        del_btn.click()
        qapp.processEvents()
        assert dash._tag_filter is None
        assert [c.path for c in dash.item_cards()] == ["/work/b.py"]
    finally:
        win.close()


def test_home_and_settings_960x640_long_state_path_no_horizontal_overflow(
    qapp: QApplication, tmp_path: Path
) -> None:
    """At 960x640 with a very long state_path, Home & Settings cards stay within viewport."""
    deep_dir = tmp_path / ("very_long_segment_" * 4) / "nested_state_directory"
    deep_dir.mkdir(parents=True, exist_ok=True)
    long_state = deep_dir / "state.json"

    vfs = VirtualFileSystem()
    vfs.mkdir("/docs")
    vfs.write("/docs/file.txt", "data")
    save_snapshot(vfs, long_state)

    win = MiniFSWindow(vfs, state_path=long_state)
    win.resize(960, 640)
    win.show()
    qapp.processEvents()
    try:
        # 1. HomePage at 960x640
        win.switch_page("home")
        qapp.processEvents()
        hp = win.home_page
        hp_vp_w = hp._scroll.viewport().width()
        assert hp._content.width() <= hp_vp_w
        for card in [*hp.dir_cards(), *hp.drive_cards()]:
            assert card.width() > 0
            assert card.mapTo(hp, card.rect().topRight()).x() <= hp.width()

        # 2. SettingsPage at 960x640
        win.switch_page("settings")
        qapp.processEvents()
        sp = win.settings_page
        sp_vp_w = sp._scroll.viewport().width()
        assert sp._content.width() <= sp_vp_w
        for card in (sp._appearance_card, sp._engine_card, sp._shortcuts_card):
            assert card.width() > 0
            assert card.mapTo(sp, card.rect().topRight()).x() <= sp.width()
        assert sp.state_path_label.mapTo(sp, sp.state_path_label.rect().topRight()).x() <= (
            sp.width()
        )
    finally:
        win.close()
