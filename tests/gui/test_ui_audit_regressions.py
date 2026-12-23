"""Regression tests for the 20 UI audit fixes across MiniFS Sigma GUI."""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication, QWidget

from minifs.fs.vfs import VirtualFileSystem
from minifs.gui.main_window import MiniFSWindow
from minifs.gui.modals import CommandPaletteModal, QuickViewDialog
from minifs.gui.styles import SIGMA_STYLESHEET


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    app.setStyleSheet(SIGMA_STYLESHEET)
    return app


def test_list_view_clears_cell_widgets_without_orphans(qapp: QApplication) -> None:
    """Navigating from symlink/tagged dir to smaller dir leaves zero orphan cell widgets."""
    vfs = VirtualFileSystem()
    vfs.mkdir("/sub")
    vfs.write("/a.txt", "hello")
    vfs.write("/sub/only.py", "print(1)")
    vfs.ln_s("/a.txt", "/link_a")
    vfs.ln_s("/missing", "/broken")

    win = MiniFSWindow(vfs, state_path=None)
    win.state.create_or_update_tag("Urgent", "#ec493c")
    win.state.toggle_path_tag("/a.txt", "Urgent")
    win.resize(1280, 780)
    win.show()
    win.switch_page("navigator")
    win.refresh_all()
    qapp.processEvents()
    try:
        pane = win.navigator_page.left_pane
        assert pane.list_view.rowCount() == 4
        # Navigate into /sub (only 1 regular file, no symlinks)
        win.navigate_to("/sub")
        qapp.processEvents()
        assert pane.list_view.rowCount() == 1
        assert pane.list_view.cellWidget(0, 0) is None
        # Direct children of viewport should only belong to row 0 (col 4 tags cell)
        vp_children = [
            w for w in pane.list_view.viewport().findChildren(QWidget)
            if w.parent() is pane.list_view.viewport() and w.isVisible()
        ]
        assert len(vp_children) == 1
    finally:
        win.close()


def test_command_palette_has_no_double_rendered_item_text(qapp: QApplication) -> None:
    """CommandPaletteModal items with itemWidgets must not also set item.text()."""
    cp = CommandPaletteModal()
    cp.show()
    qapp.processEvents()
    try:
        assert cp.command_list.count() >= 17
        for i in range(cp.command_list.count()):
            item = cp.command_list.item(i)
            assert item.text() == ""
            assert cp.command_list.itemWidget(item) is not None
    finally:
        cp.close()


def test_scroll_containers_and_filmstrip_tiles_use_dark_scoped_styling(
    qapp: QApplication,
) -> None:
    """All inner scroll widgets and filmstrip tiles use explicit dark styled object names."""
    vfs = VirtualFileSystem()
    vfs.write("/README.md", "# Hi")
    win = MiniFSWindow(vfs, state_path=None)
    win.show()
    qapp.processEvents()
    try:
        assert win.navigator_page.nav_panel._quick_scroll.objectName() == "railScrollArea"
        assert win.navigator_page.nav_panel._quick_container.objectName() == "railScrollContent"
        assert win.status_popover._ops_scroll.objectName() == "popoverScrollArea"
        assert win.status_popover._ops_container.objectName() == "popoverScrollContent"
        assert win.tag_popover._scroll.objectName() == "popoverScrollArea"
        assert win.tag_popover._list_box.objectName() == "popoverScrollContent"
        assert "Ctrl+Shift+Z" in win.status_popover.undo_btn.text()

        qv = QuickViewDialog(vfs, "/README.md", parent=win)
        qv.show()
        qapp.processEvents()
        try:
            assert qv.filmstrip_scroll.objectName() == "filmstripScrollArea"
            assert qv._filmstrip_box.objectName() == "filmstripScrollContent"
            tiles = qv.sibling_tiles()
            assert len(tiles) == 1
            assert tiles[0].objectName() == "filmstripTile"
            assert tiles[0].styleSheet() == ""
        finally:
            qv.close()
    finally:
        win.close()


def test_selection_strip_summary_visible_at_wide_width(qapp: QApplication) -> None:
    """At 1280px wide, selection strip summary_label must have positive width and text."""
    vfs = VirtualFileSystem()
    vfs.write("/a.txt", "hello")
    win = MiniFSWindow(vfs, state_path=None)
    win.resize(1280, 780)
    win.show()
    win.switch_page("navigator")
    win.refresh_all()
    qapp.processEvents()
    try:
        pane = win.navigator_page.left_pane
        assert pane.summary_label.isVisible()
        assert pane.summary_label.width() > 30
        assert "1 item" in pane.summary_label.text()
    finally:
        win.close()


def test_split_view_back_forward_navigates_clicked_pane(qapp: QApplication) -> None:
    """Clicking Back/Forward on the inactive split pane navigates that pane, not the active one."""
    vfs = VirtualFileSystem()
    vfs.mkdir("/a/sub", parents=True)
    vfs.mkdir("/b/sub", parents=True)

    win = MiniFSWindow(vfs, state_path=None)
    win.resize(1280, 780)
    win.show()
    win.switch_page("navigator")
    win._toggle_split_view()
    win.navigate_to("/a", pane_side="left")
    win.navigate_to("/a/sub", pane_side="left")
    win.navigate_to("/b", pane_side="right")
    win.navigate_to("/b/sub", pane_side="right")
    # Make left pane active, then click right pane's Back button
    win.navigator_page.set_active_side("left")
    qapp.processEvents()
    try:
        assert win.state.active_tab().left_pane.current_path == "/a/sub"
        assert win.state.active_tab().right_pane.current_path == "/b/sub"

        win.navigator_page.right_pane.back_btn.click()
        qapp.processEvents()
        assert win.state.active_tab().left_pane.current_path == "/a/sub"
        assert win.state.active_tab().right_pane.current_path == "/b"

        win.navigator_page.right_pane.forward_btn.click()
        qapp.processEvents()
        assert win.state.active_tab().right_pane.current_path == "/b/sub"
    finally:
        win.close()


def test_home_hidden_filter_pluralization_toolbar_state_and_error_toast(
    qapp: QApplication,
) -> None:
    """Home respects show_hidden, pluralizes hits, toolbar dims on Home, and toast fires."""
    vfs = VirtualFileSystem(cache_capacity=2)
    vfs.mkdir("/visible")
    vfs.mkdir("/.secret_dir")
    vfs.write("/visible/f1.txt", "a")
    vfs.write("/visible/f2.txt", "b")
    vfs.write("/visible/f3.txt", "c")  # evicts f1 (1 eviction)
    vfs.cat("/visible/f3.txt")  # 1 hit
    vfs.cat("/visible/f1.txt")  # 1 miss (evicts f2 -> 2 evictions)

    win = MiniFSWindow(vfs, state_path=None)
    win.resize(1280, 780)
    win.show()
    win.refresh_all()
    qapp.processEvents()
    try:
        # Hidden dir excluded by default on Home
        titles = [c.title_label.text() for c in win.home_page.dir_cards()]
        assert "visible" in titles
        assert ".secret_dir" not in titles

        # Singular hit/miss wording
        cache_card = win.home_page.drive_cards()[1]
        assert "1 hit · 1 miss · 2 evictions" in cache_card.secondary_label.text()

        # Toolbar nav/info toggles not lit blue while on Home page
        assert win.toolbar.nav_toggle_btn.property("active") == "false"
        assert win.toolbar.info_btn.property("active") == "false"

        # Status button expands for 3-digit badge counts
        win.toolbar.set_status_count(125, has_error=False)
        assert win.toolbar.status_btn.width() >= 62

        # Enabling show_hidden surfaces .secret_dir on Home
        win.state.update_pref("show_hidden", True)
        qapp.processEvents()
        titles_hidden_on = [c.title_label.text() for c in win.home_page.dir_cards()]
        assert ".secret_dir" in titles_hidden_on

        # Failed operation surfaces inline error toast
        win.navigate_to("/nonexistent_dir_xyz")
        qapp.processEvents()
        assert win.error_toast.isVisible() is True
        assert "Navigate failed" in win.error_toast_label.text()
        assert win.error_toast.y() > 100
    finally:
        win.close()


def test_ux_empty_states_filter_recovery_and_cut_dimming(qapp: QApplication) -> None:
    """Empty folder, zero-match filter, and cut clipboard state render proper UX feedback."""
    vfs = VirtualFileSystem()
    vfs.mkdir("/empty")
    vfs.write("/alpha.txt", "hello")
    vfs.write("/beta.txt", "world")

    win = MiniFSWindow(vfs, state_path=None)
    win.resize(1280, 780)
    win.show()
    win.switch_page("navigator")
    qapp.processEvents()
    try:
        pane = win.navigator_page.left_pane
        # 1. Empty folder -> actionable empty state & Select all hidden
        win.navigate_to("/empty")
        qapp.processEvents()
        assert pane.view_stack.currentWidget() is pane.empty_state
        assert pane.empty_state.title_label.text() == "This folder is empty"
        assert pane.empty_state.new_file_btn.isVisible()
        assert pane.select_all_btn.isVisible() is False
        # InfoPanel inspects current directory when selection is empty
        assert win.info_panel.displayed_path() == "/empty"

        # 2. Zero-match filter -> Clear filter button & "0 of 3 items" strip summary
        win.navigate_to("/")
        pane.filter_input.setText("nonexistent_needle")
        qapp.processEvents()
        assert pane.view_stack.currentWidget() is pane.empty_state
        assert pane.empty_state.clear_filter_btn.isVisible()
        assert pane.filter_input.property("active") == "true"
        assert "0 of 3 items" in pane.summary_label.text()
        pane.empty_state.clear_filter_btn.click()
        qapp.processEvents()
        assert pane.filter_input.text() == ""
        assert pane.view_stack.currentWidget() is pane.list_view

        # 3. Cut clipboard dims the cut item in both list and grid views
        pane.set_selected_paths(["/alpha.txt"])
        win.cut_selected()
        qapp.processEvents()
        alpha_entry = next(e for e in pane._row_entries if e["path"] == "/alpha.txt")
        assert alpha_entry["is_cut"] is True
    finally:
        win.close()


def test_ux_delete_toast_inline_undo_and_unified_modals(qapp: QApplication) -> None:
    """Delete surfaces toast with inline Undo button; CreateItem/Symlink modals validate live."""
    from minifs.gui.modals import CreateItemDialog, CreateSymlinkDialog

    vfs = VirtualFileSystem()
    vfs.write("/existing.txt", "data")

    win = MiniFSWindow(vfs, state_path=None)
    win.resize(1280, 780)
    win.show()
    win.switch_page("navigator")
    qapp.processEvents()
    try:
        # Unified CreateItemDialog rejects duplicate names live
        create_dlg = CreateItemDialog(
            vfs, title="New File", prompt="File name", parent_dir="/", parent=win
        )
        create_dlg.show()
        create_dlg.name_input.setText("existing.txt")
        qapp.processEvents()
        assert create_dlg.confirm_btn.isEnabled() is False
        assert create_dlg.error_label.isVisible() is True
        create_dlg.name_input.setText("brand_new.txt")
        assert create_dlg.confirm_btn.isEnabled() is True
        create_dlg.close()

        # Unified CreateSymlinkDialog captures both target & link name in one step
        sym_dlg = CreateSymlinkDialog(vfs, parent_dir="/", parent=win)
        sym_dlg.target_input.setText("/existing.txt")
        sym_dlg.link_input.setText("existing.txt")
        assert sym_dlg.create_btn.isEnabled() is False
        sym_dlg.link_input.setText("my_link")
        assert sym_dlg.create_btn.isEnabled() is True
        assert sym_dlg.values() == ("/existing.txt", "my_link")
        sym_dlg.close()

        # Delete -> Toast with inline Undo restores the deleted file
        win.delete_paths(["/existing.txt"])
        qapp.processEvents()
        assert win.error_toast.isVisible() is True
        assert win.toast_action_btn.isVisible() is True
        assert win.error_toast.property("variant") == "info"
        win.toast_action_btn.click()
        qapp.processEvents()
        assert vfs.stat("/existing.txt")["type"] == "file"
    finally:
        win.close()


def test_ux_keyboard_tab_cycling_home_actions_and_settings_reset_btn(
    qapp: QApplication,
) -> None:
    """Ctrl+Tab cycling, Home hero actions, Dashboard empty CTA, and Settings Reset VFS exist."""
    vfs = VirtualFileSystem()
    vfs.mkdir("/docs")

    win = MiniFSWindow(vfs, state_path=None)
    win.resize(1280, 780)
    win.show()
    qapp.processEvents()
    try:
        # Home hero Browse Files jumps to Navigator
        win.home_page.banner.browse_btn.click()
        qapp.processEvents()
        assert win.active_page_id() == "navigator"

        # Tab cycling
        win._on_new_tab()
        assert len(win.state.tabs()) == 2
        assert win.state.active_tab_index() == 1
        win._cycle_tab(1)
        assert win.state.active_tab_index() == 0

        # Settings exposes Reset VFS button
        win.switch_page("settings")
        qapp.processEvents()
        assert win.settings_page.reset_vfs_btn.isVisible()
    finally:
        win.close()


def test_home_preserves_starred_items_and_settings_syncs_panels(qapp: QApplication) -> None:
    """Switching back to Home keeps Starred items; Settings toggles sync Navigator panels."""
    vfs = VirtualFileSystem()
    vfs.mkdir("/docs")
    vfs.write("/docs/plan.md", "# Plan")

    win = MiniFSWindow(vfs, state_path=None)
    win.resize(1280, 780)
    win.show()
    qapp.processEvents()
    try:
        win.state.toggle_favorite("/docs/plan.md")
        win.switch_page("navigator")
        win.switch_page("home")
        qapp.processEvents()
        recent_paths = [c.path for c in win.home_page.recent_cards()]
        assert "/docs/plan.md" in recent_paths

        # Settings preference changes apply live to Navigator panels
        win.switch_page("navigator")
        qapp.processEvents()
        win.state.update_pref("show_nav_panel", False)
        win.state.update_pref("show_info_panel", False)
        qapp.processEvents()
        assert win.navigator_page.nav_panel.isVisible() is False
        assert win.navigator_page._info_slot.isVisible() is False

        # Toggling back via toolbar actions persists into prefs
        win._toggle_nav_panel()
        win._toggle_info_panel()
        qapp.processEvents()
        assert win.state.prefs.show_nav_panel is True
        assert win.state.prefs.show_info_panel is True
        assert win.navigator_page.nav_panel.isVisible() is True
        assert win.navigator_page._info_slot.isVisible() is True
    finally:
        win.close()


def test_close_event_guards_unsaved_edits(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Closing MiniFSWindow with dirty edits prompts and honors Cancel vs Discard."""
    from PySide6.QtWidgets import QMessageBox

    vfs = VirtualFileSystem()
    vfs.write("/note.txt", "original")
    win = MiniFSWindow(vfs, state_path=None)
    win.show()
    qapp.processEvents()
    try:
        win.switch_page("navigator")
        win.navigator_page.left_pane.list_view.selectRow(0)
        qapp.processEvents()
        win.info_panel.editor.setPlainText("unsaved changes")
        assert win.info_panel.is_dirty() is True

        # Cancel keeps window open and preserves dirty edits
        monkeypatch.setattr(
            QMessageBox, "question", lambda *_a, **_kw: QMessageBox.StandardButton.Cancel
        )
        assert win.close() is False
        assert win.isVisible() is True
        assert win.info_panel.is_dirty() is True

        # Discard closes cleanly
        monkeypatch.setattr(
            QMessageBox, "question", lambda *_a, **_kw: QMessageBox.StandardButton.Discard
        )
        assert win.close() is True
    finally:
        if win.info_panel.is_dirty():
            win.info_panel.revert()
        win.close()


def test_info_panel_visibility_and_multiselect_copy(qapp: QApplication) -> None:
    """Revert/Save hide on directories, show on files; multi-select path copy works."""
    vfs = VirtualFileSystem()
    vfs.mkdir("/sub")
    vfs.write("/a.txt", "alpha")
    vfs.write("/b.txt", "beta")

    win = MiniFSWindow(vfs, state_path=None)
    win.show()
    qapp.processEvents()
    try:
        win.switch_page("navigator")
        win.info_panel.inspect_path(vfs, win.state, "/sub")
        assert win.info_panel.revert_btn.isVisible() is False
        assert win.info_panel.save_btn.isVisible() is False

        win.info_panel.inspect_path(vfs, win.state, "/a.txt")
        assert win.info_panel.revert_btn.isVisible() is True
        assert win.info_panel.save_btn.isVisible() is True

        win.info_panel.inspect_selection(vfs, win.state, ["/a.txt", "/b.txt"])
        assert win.info_panel.revert_btn.isVisible() is False
        win.info_panel._copy_path_to_clipboard()
        cb = QApplication.clipboard()
        assert cb is not None
        assert cb.text() == "/a.txt\n/b.txt"
    finally:
        win.close()


def test_dashboard_filter_ux_and_modal_empty_states(qapp: QApplication) -> None:
    """Dashboard disables Folders on file-only tabs, shows tag chip; modals show empty states."""
    from minifs.gui.modals import GlobalSearchModal

    vfs = VirtualFileSystem()
    vfs.mkdir("/folder")
    vfs.write("/folder/doc.txt", "hello world")
    vfs.cat("/folder/doc.txt")

    win = MiniFSWindow(vfs, state_path=None)
    win.show()
    qapp.processEvents()
    try:
        win.state.create_or_update_tag("Backend", "#4791e6")
        win.state.set_path_tags("/folder/doc.txt", ["Backend"])
        win.switch_page("dashboard")

        dash = win.dashboard_page
        dash._set_type_filter("folders")
        dash.set_active_category("largest")
        assert dash.filter_folders_btn.isEnabled() is False
        assert dash._type_filter == "all"
        assert len(dash.item_cards()) == 1

        dash.set_active_category("tagged")
        dash._set_tag_filter("Backend")
        assert dash.active_tag_chip.isVisible() is True
        assert "Backend" in dash.active_tag_chip.text()
        dash.active_tag_chip.click()
        assert dash._tag_filter is None
        assert dash.active_tag_chip.isVisible() is False

        # Modal empty states without fake list items
        search = GlobalSearchModal(vfs, parent=win)
        search.show()
        search.search_input.setText("no_such_item_xyz")
        search.run_search_now()
        assert search.results_list.count() == 0
        assert search.empty_label.isVisible() is True
        search.close()

        cp = CommandPaletteModal(parent=win)
        cp.show()
        cp.filter_commands("zzz_not_a_command")
        assert cp.command_list.count() == 0
        assert cp.empty_label.isVisible() is True
        cp.close()
    finally:
        win.close()


def test_syntax_highlighter_strings_comments_and_json_arrays(qapp: QApplication) -> None:
    """Syntax highlighter keeps '#' inside strings as string color and highlights JSON arrays."""
    from PySide6.QtGui import QTextDocument

    from minifs.gui.syntax import MiniFSSyntaxHighlighter

    doc = QTextDocument()
    hl = MiniFSSyntaxHighlighter(doc)

    # Python: '#' inside string must keep string color, not comment color
    hl.set_language("python")
    doc.setPlainText('color = "#4791e6"  # real comment\n"""multi\nline"""\n')
    hl.rehighlight()
    qapp.processEvents()
    first_block = doc.begin()
    formats = first_block.layout().formats()
    hash_idx = first_block.text().index("#4791e6")
    comment_idx = first_block.text().index("# real comment")
    hash_fmt = next(r.format for r in formats if r.start <= hash_idx < r.start + r.length)
    comment_fmt = next(r.format for r in formats if r.start <= comment_idx < r.start + r.length)
    assert hash_fmt.foreground().color().name() == hl._f_string.foreground().color().name()
    assert comment_fmt.foreground().color().name() == hl._f_comment.foreground().color().name()

    # Multi-line triple-quoted string continues onto the third block
    third_block = first_block.next().next()
    assert third_block.text() == 'line"""'
    assert any(
        r.format.foreground().color().name() == hl._f_string.foreground().color().name()
        for r in third_block.layout().formats()
    )

    # JSON: strings inside arrays get string formatting, keys get key formatting
    hl.set_language("json")
    doc.setPlainText('{"tags": ["alpha", "beta"]}')
    hl.rehighlight()
    qapp.processEvents()
    jblock = doc.begin()
    jformats = jblock.layout().formats()
    key_idx = jblock.text().index('"tags"')
    arr_idx = jblock.text().index('"alpha"')
    key_fmt = next(r.format for r in jformats if r.start <= key_idx < r.start + r.length)
    arr_fmt = next(r.format for r in jformats if r.start <= arr_idx < r.start + r.length)
    assert key_fmt.foreground().color().name() == hl._f_key.foreground().color().name()
    assert arr_fmt.foreground().color().name() == hl._f_string.foreground().color().name()
