"""Main Sigma File Manager window orchestrating pages, tabs, VFS, and persistence."""

from __future__ import annotations

import contextlib
import tempfile
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, Qt, QTimer
from PySide6.QtGui import (
    QAction,
    QCloseEvent,
    QKeySequence,
    QResizeEvent,
    QShortcut,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from minifs.fs.errors import MiniFSError
from minifs.fs.inode import InodeType
from minifs.fs.persistence import load_snapshot, save_snapshot
from minifs.fs.vfs import VirtualFileSystem
from minifs.gui.dashboard_page import DashboardPage
from minifs.gui.file_browser_pane import FileBrowserPane
from minifs.gui.home_page import HomePage
from minifs.gui.icons import make_icon
from minifs.gui.info_panel import InfoPanel
from minifs.gui.modals import (
    CommandPaletteModal,
    CreateItemDialog,
    CreateSymlinkDialog,
    GlobalSearchModal,
    QuickViewDialog,
    RenameDialog,
)
from minifs.gui.nav_rail import NavRail
from minifs.gui.navigator_page import NavigatorPage
from minifs.gui.popovers import StatusCenterPopover, TagPickerPopover
from minifs.gui.settings_page import SettingsPage
from minifs.gui.state import GuiStateStore, PaneState
from minifs.gui.utils import (
    join_vfs_path,
    launch_terminal,
    normalize_gui_path,
    parent_vfs_path,
    resolve_symlink_status,
)
from minifs.gui.window_toolbar import WindowToolbar


class MiniFSWindow(QMainWindow):
    """Native Linux Sigma File Manager shell backed by MiniFS VirtualFileSystem."""

    def __init__(
        self,
        vfs: VirtualFileSystem,
        state_path: Path | None = None,
        prefs_path: Path | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.vfs = vfs
        self.state_path = state_path

        effective_prefs_path = (
            prefs_path
            if prefs_path is not None
            else (state_path.parent / "gui_prefs.json" if state_path is not None else None)
        )
        self.state = GuiStateStore(prefs_path=effective_prefs_path, parent=self)

        self._active_page: str = "home"
        self._ephemeral_sync_path: Path | None = None
        self._last_state_mtime_ns: int | None = None
        self._dirty_reload_warned_mtime: int | None = None
        self._app_state_connected = False

        if self.state_path is not None and self.state_path.exists():
            try:
                self._last_state_mtime_ns = self.state_path.stat().st_mtime_ns
            except OSError:
                self._last_state_mtime_ns = None

        self.setWindowTitle("MiniFS Explorer")
        self.setMinimumSize(860, 540)
        self.resize(1280, 780)

        self._build_ui()
        self._connect_signals()
        self._build_shortcuts()
        self._setup_auto_reload()

        self._dirty_pages: set[str] = {"home", "navigator", "dashboard", "settings"}
        self.navigator_page.set_nav_panel_visible(self.state.prefs.show_nav_panel)
        self.navigator_page.set_info_panel_visible(self.state.prefs.show_info_panel)
        self.switch_page("home")
        self.refresh_all()

    # ------------------------------------------------------------------
    # UI Construction & Signal Wiring
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        central = QWidget(self)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.toolbar = WindowToolbar(central)
        root.addWidget(self.toolbar)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        self.nav_rail = NavRail(central)
        body.addWidget(self.nav_rail)

        self.page_stack = QStackedWidget(central)
        self.home_page = HomePage(self.page_stack)
        self.navigator_page = NavigatorPage(self.page_stack)
        self.dashboard_page = DashboardPage(self.page_stack)
        self.settings_page = SettingsPage(self.page_stack)

        self.info_panel = InfoPanel(self.navigator_page)
        self.navigator_page.set_info_panel_widget(self.info_panel)

        self.page_stack.addWidget(self.home_page)
        self.page_stack.addWidget(self.navigator_page)
        self.page_stack.addWidget(self.dashboard_page)
        self.page_stack.addWidget(self.settings_page)

        self._pages: dict[str, QWidget] = {
            "home": self.home_page,
            "navigator": self.navigator_page,
            "dashboard": self.dashboard_page,
            "settings": self.settings_page,
        }

        body.addWidget(self.page_stack, 1)
        root.addLayout(body, 1)
        self.setCentralWidget(central)

        self.status_popover = StatusCenterPopover(self)
        self.tag_popover = TagPickerPopover(self)

        # Inline non-intrusive unified action toast overlay (error / success / info + optional Undo)
        self._last_toasted_op_id: str | None = None
        self.error_toast = QFrame(central)
        self.error_toast.setObjectName("errorToastBar")
        self.error_toast.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.error_toast.setProperty("variant", "error")
        toast_lay = QHBoxLayout(self.error_toast)
        toast_lay.setContentsMargins(12, 8, 8, 8)
        toast_lay.setSpacing(8)

        self._toast_icon = QLabel(self.error_toast)
        self._toast_icon.setPixmap(make_icon("alert", "#ec493c", 15).pixmap(15, 15))
        self._toast_icon.setFixedSize(15, 15)
        toast_lay.addWidget(self._toast_icon)

        self.error_toast_label = QLabel("", self.error_toast)
        self.error_toast_label.setObjectName("errorToastText")
        self.error_toast_label.setWordWrap(True)
        toast_lay.addWidget(self.error_toast_label, 1)

        self.toast_action_btn = QPushButton("Undo", self.error_toast)
        self.toast_action_btn.setObjectName("stripActionBtn")
        self.toast_action_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toast_action_btn.setVisible(False)
        self.toast_action_btn.clicked.connect(self._on_toast_undo_clicked)
        toast_lay.addWidget(self.toast_action_btn)

        toast_close = QToolButton(self.error_toast)
        toast_close.setObjectName("tabCloseBtn")
        toast_close.setFixedSize(20, 20)
        toast_close.setIcon(make_icon("close", "#b8bcc4", 11))
        toast_close.setCursor(Qt.CursorShape.PointingHandCursor)
        toast_close.clicked.connect(self.error_toast.hide)
        toast_lay.addWidget(toast_close)

        self.error_toast.setVisible(False)
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.setInterval(4200)
        self._toast_timer.timeout.connect(self.error_toast.hide)

    def _connect_signals(self) -> None:
        # NavRail
        self.nav_rail.pageSelected.connect(self.switch_page)
        self.nav_rail.rootJumpRequested.connect(lambda: self._jump_to_navigator_path("/"))
        self.nav_rail.terminalRequested.connect(lambda: self.open_in_terminal())

        # WindowToolbar & TabBar
        self.toolbar.toggleNavPanelRequested.connect(self._toggle_nav_panel)
        self.toolbar.commandPaletteRequested.connect(self.open_command_palette)
        self.toolbar.toggleSplitViewRequested.connect(self._toggle_split_view)
        self.toolbar.toggleInfoPanelRequested.connect(self._toggle_info_panel)
        self.toolbar.statusCenterRequested.connect(self._open_status_center)
        self.toolbar.globalSearchRequested.connect(self.open_global_search)

        tb = self.toolbar.tab_bar
        tb.tabSelected.connect(self._on_tab_selected)
        tb.tabClosed.connect(self._on_tab_closed)
        tb.newTabRequested.connect(self._on_new_tab)
        tb.duplicateTabRequested.connect(self._on_duplicate_tab)
        tb.toggleSplitRequested.connect(self._on_toggle_tab_split)
        tb.closeOthersRequested.connect(self._on_close_other_tabs)
        tb.closeRightRequested.connect(self._on_close_tabs_right)

        # HomePage
        self.home_page.directoryActivated.connect(self._jump_to_navigator_path)
        self.home_page.itemActivated.connect(self._open_file_in_navigator)
        self.home_page.createFolderRequested.connect(lambda: self.prompt_new_folder("/"))
        self.home_page.openDashboardRecentRequested.connect(self._open_dashboard_recent)
        self.home_page.openStatusCenterRequested.connect(self._open_status_center)
        self.home_page.openSettingsRequested.connect(lambda: self.switch_page("settings"))
        self.home_page.openSearchRequested.connect(self.open_global_search)
        self.home_page.refreshRequested.connect(self.refresh_all)

        # SettingsPage
        self.settings_page.prefChanged.connect(self._on_pref_changed)
        self.settings_page.cacheCapacityRequested.connect(
            lambda cap: self.set_cache_capacity(cap, confirm=True)
        )
        self.settings_page.reloadFromDiskRequested.connect(
            lambda: self.reload_from_disk(force=True)
        )
        self.settings_page.resetVfsRequested.connect(lambda: self.reset_vfs(confirm=True))

        # DashboardPage
        self.dashboard_page.openInNavigatorRequested.connect(self._reveal_in_navigator)
        self.dashboard_page.openFileRequested.connect(self._open_file_in_navigator)
        self.dashboard_page.openNavigatorRequested.connect(lambda: self.switch_page("navigator"))
        self.dashboard_page.favoriteToggled.connect(lambda p: self._toggle_favorite_paths([p]))
        self.dashboard_page.tagCreated.connect(self._on_tag_created)
        self.dashboard_page.tagRenamed.connect(self._on_tag_renamed)
        self.dashboard_page.tagDeleted.connect(self._on_tag_deleted)

        # NavigatorPage & NavigationPanel
        self.navigator_page.activeSideChanged.connect(self._on_active_side_changed)
        self.navigator_page.nav_panel.navigateRequested.connect(self._on_nav_panel_navigate)
        self.navigator_page.nav_panel.moveRequested.connect(self.move_paths)
        self.navigator_page.nav_panel.contextMenuRequested.connect(
            self._show_nav_tree_context_menu
        )
        self.navigator_page.nav_panel.tagFilterSelected.connect(self._open_dashboard_for_tag)
        self.navigator_page.clipboard_bar.pasteRequested.connect(self.paste_clipboard)
        self.navigator_page.clipboard_bar.clearRequested.connect(self.state.clear_clipboard)

        for pane in (self.navigator_page.left_pane, self.navigator_page.right_pane):
            pane.pathChanged.connect(self._on_pane_path_changed)
            pane.selectionChanged.connect(self._on_pane_selection_changed)
            pane.itemActivated.connect(self._on_pane_item_activated)
            pane.quickViewRequested.connect(self.open_quick_view)
            pane.createRequested.connect(self._on_pane_create_requested)
            pane.contextMenuRequested.connect(self._show_pane_context_menu)
            pane.moveRequested.connect(self.move_paths)
            pane.tagPopoverRequested.connect(self._open_tag_picker_for_path)
            pane.undoRequested.connect(self.undo_delete)
            pane.deleteSelectedRequested.connect(self.prompt_delete_paths)
            pane.favoriteSelectedRequested.connect(self._toggle_favorite_paths)
            pane.tagSelectedRequested.connect(self._open_tag_picker_for_paths)
            pane.backRequested.connect(self.go_back)
            pane.forwardRequested.connect(self.go_forward)
            pane.refreshRequested.connect(lambda _pid: self.refresh_all())
            pane.viewModeChanged.connect(lambda _pid, _mode: self._sync_toolbar_and_tabs())
            pane.gridCardSizeChanged.connect(
                lambda sz: self._on_pref_changed("grid_card_size", sz)
            )
            pane.toggleHiddenRequested.connect(self.toggle_hidden_files)
            pane.renameRequested.connect(self.prompt_rename_path)

        # InfoPanel
        self.info_panel.saveRequested.connect(self.save_open_file)
        self.info_panel.quickViewRequested.connect(self.open_quick_view)
        self.info_panel.favoriteToggled.connect(lambda p: self._toggle_favorite_paths([p]))
        self.info_panel.tagPickerRequested.connect(self._open_tag_picker_for_path)
        self.info_panel.terminalRequested.connect(self.open_in_terminal)
        self.info_panel.multiFavoriteRequested.connect(self._toggle_favorite_paths)
        self.info_panel.multiTagRequested.connect(self._open_tag_picker_for_paths)
        self.info_panel.multiCopyRequested.connect(
            lambda paths: self.state.set_clipboard("copy", paths)
        )
        self.info_panel.multiDeleteRequested.connect(self.prompt_delete_paths)

        # Popovers
        self.status_popover.undoRequested.connect(self._on_status_undo)
        self.status_popover.clearCompletedRequested.connect(self._on_clear_operations)
        self.status_popover.dismissOperationRequested.connect(self._on_dismiss_operation)

        self.tag_popover.tagToggled.connect(self._on_popover_tag_toggled)
        self.tag_popover.tagCreated.connect(self._on_popover_tag_created)

        # GuiStateStore
        self.state.tabsChanged.connect(self._sync_toolbar_and_tabs)
        self.state.clipboardChanged.connect(self._on_clipboard_changed)
        self.state.operationsChanged.connect(self._on_operations_changed)
        self.state.metadataChanged.connect(self._on_metadata_changed)
        self.state.prefsChanged.connect(self._on_prefs_changed_in_store)

    def _build_shortcuts(self) -> None:
        def _win_action(text: str, seq: str, slot: callable) -> QAction:
            act = QAction(text, self)
            act.setShortcut(QKeySequence(seq))
            act.triggered.connect(lambda _checked=False: slot())
            self.addAction(act)
            return act

        _win_action("Home", "Alt+1", lambda: self.switch_page("home"))
        _win_action("Navigator", "Alt+2", lambda: self.switch_page("navigator"))
        _win_action("Dashboard", "Alt+3", lambda: self.switch_page("dashboard"))
        _win_action("Settings", "Alt+4", lambda: self.switch_page("settings"))

        _win_action("Toggle Nav Panel", "Ctrl+B", self._toggle_nav_panel)
        _win_action("Toggle Info Panel", "Ctrl+I", self._toggle_info_panel)
        _win_action("Toggle Split View", "Ctrl+Shift+S", self._toggle_split_view)
        _win_action("Command Palette", "Ctrl+Shift+P", self.open_command_palette)
        _win_action("Global Search", "Ctrl+K", self.open_global_search)
        _win_action("Global Search Alt", "Ctrl+Shift+F", self.open_global_search)
        _win_action("Focus Address Bar", "Ctrl+L", self._focus_address_edit)
        _win_action("Quick Filter", "Ctrl+F", self._focus_quick_filter)
        _win_action("New File", "Ctrl+N", self.prompt_new_file)
        _win_action("New Folder", "Ctrl+Shift+N", self.prompt_new_folder)
        _win_action("New Symlink", "Ctrl+Shift+L", self.prompt_new_symlink)
        _win_action("Toggle View Mode", "Ctrl+G", self._toggle_active_pane_view_mode)
        _win_action("Toggle Hidden", "Ctrl+H", self.toggle_hidden_files)
        _win_action("Save", "Ctrl+S", self.save_open_file)
        _win_action("Undo Delete Global", "Ctrl+Shift+Z", self.undo_delete)
        _win_action("Open Terminal", "Ctrl+Shift+T", lambda: self.open_in_terminal())
        _win_action("Reload Disk", "F5", lambda: self.reload_from_disk(force=True))
        _win_action("Back", "Alt+Left", self.go_back)
        _win_action("Forward", "Alt+Right", self.go_forward)
        _win_action("Up", "Alt+Up", self.go_up)
        _win_action("New Tab", "Ctrl+T", self._on_new_tab)
        _win_action(
            "Close Tab",
            "Ctrl+W",
            lambda: self._on_tab_closed(self.state.active_tab_index()),
        )
        _win_action("Next Tab", "Ctrl+Tab", lambda: self._cycle_tab(1))
        _win_action("Previous Tab", "Ctrl+Shift+Tab", lambda: self._cycle_tab(-1))

        # Focus-safe browser-canvas shortcuts (never hijack text inputs)
        canvas = self.navigator_page._center_container

        def _browser_sc(seq: str, slot: callable) -> None:
            sc = QShortcut(QKeySequence(seq), canvas)
            sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc.activated.connect(slot)

        _browser_sc("Ctrl+C", lambda: self._guard_browser_shortcut(self.copy_selected))
        _browser_sc("Ctrl+X", lambda: self._guard_browser_shortcut(self.cut_selected))
        _browser_sc("Ctrl+V", lambda: self._guard_browser_shortcut(self.paste_clipboard))
        _browser_sc("Ctrl+Z", lambda: self._guard_browser_shortcut(self.undo_delete))
        _browser_sc(
            "Shift+F5",
            lambda: self._guard_browser_shortcut(self.copy_selected_to_other_pane),
        )
        _browser_sc(
            "F6",
            lambda: self._guard_browser_shortcut(self.move_selected_to_other_pane),
        )
        _browser_sc("Escape", self._handle_browser_escape)

    def _handle_browser_escape(self) -> None:
        fw = QApplication.focusWidget()
        for pane in (self.navigator_page.left_pane, self.navigator_page.right_pane):
            if fw is pane.path_edit:
                pane.exit_path_edit()
                pane.view_stack.currentWidget().setFocus()
                return
            if fw is pane.filter_input:
                pane.view_stack.currentWidget().setFocus()
                return
        if self._is_text_input_focused():
            return
        self.state.clear_clipboard()

    def _is_text_input_focused(self) -> bool:
        fw = QApplication.focusWidget()
        return isinstance(fw, (QLineEdit, QPlainTextEdit, QTextEdit))

    def _guard_browser_shortcut(self, fn: callable) -> None:
        if self._is_text_input_focused():
            return
        fn()

    def _setup_auto_reload(self) -> None:
        self._reload_timer = QTimer(self)
        self._reload_timer.setInterval(1000)
        self._reload_timer.timeout.connect(self._poll_disk_changes)
        self._reload_timer.start()

        app = QApplication.instance()
        if app is not None:
            app.applicationStateChanged.connect(self._on_app_state_changed)
            self._app_state_connected = True

    # ------------------------------------------------------------------
    # Persistence & Auto-Reload
    # ------------------------------------------------------------------

    def _active_sync_path(self) -> Path | None:
        return self.state_path if self.state_path is not None else self._ephemeral_sync_path

    def _persist(self) -> None:
        sync_path = self._active_sync_path()
        if sync_path is not None:
            try:
                save_snapshot(self.vfs, sync_path)
                self._last_state_mtime_ns = sync_path.stat().st_mtime_ns
            except OSError as exc:
                self.state.record_operation(
                    "Save", str(sync_path), success=False, detail=str(exc)
                )

    def _poll_disk_changes(self) -> None:
        if self.state.prefs.auto_reload:
            self.reload_from_disk(force=False)

    def _on_app_state_changed(self, app_state: Qt.ApplicationState) -> None:
        if app_state == Qt.ApplicationState.ApplicationActive and self.state.prefs.auto_reload:
            self.reload_from_disk(force=False)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if (
            event.type() in (QEvent.Type.ActivationChange, QEvent.Type.WindowActivate)
            and self.isActiveWindow()
            and self.state.prefs.auto_reload
        ):
            self.reload_from_disk(force=False)

    def reload_from_disk(self, force: bool = False) -> bool:
        """Reload VFS snapshot from `state_path` if changed externally, guarding dirty edits."""
        sync_path = self._active_sync_path()
        if sync_path is None or not sync_path.exists():
            return False

        try:
            mtime_ns = sync_path.stat().st_mtime_ns
        except OSError:
            return False

        if (
            not force
            and self._last_state_mtime_ns is not None
            and mtime_ns == self._last_state_mtime_ns
        ):
            return False

        if self.info_panel.is_dirty():
            if force or self._dirty_reload_warned_mtime != mtime_ns:
                self._dirty_reload_warned_mtime = mtime_ns
                self.state.record_operation(
                    "Reload",
                    str(sync_path),
                    success=False,
                    detail="External changes detected; save or discard edits to reload",
                )
            return False

        cache_cap = int(self.vfs.stats()["cache_capacity"])
        try:
            loaded = load_snapshot(sync_path, cache_capacity=cache_cap)
        except MiniFSError as exc:
            self.state.record_operation(
                "Reload", str(sync_path), success=False, detail=str(exc)
            )
            return False

        self.vfs = loaded
        self._last_state_mtime_ns = mtime_ns
        self._dirty_reload_warned_mtime = None
        self._sync_vfs_cwd()
        self.state.record_operation("Reload", str(sync_path), success=True, detail="Disk synced")
        self.refresh_all()
        return True

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.info_panel.is_dirty() and not self._confirm_discard_unsaved():
            event.ignore()
            return
        self._reload_timer.stop()
        if self._app_state_connected:
            app = QApplication.instance()
            if app is not None:
                with contextlib.suppress(RuntimeError, TypeError):
                    app.applicationStateChanged.disconnect(self._on_app_state_changed)
            self._app_state_connected = False
        if self._ephemeral_sync_path is not None:
            with contextlib.suppress(OSError):
                self._ephemeral_sync_path.unlink(missing_ok=True)
            self._ephemeral_sync_path = None
        event.accept()

    # ------------------------------------------------------------------
    # Refresh & Multi-Pane CWD Sync
    # ------------------------------------------------------------------

    def _active_pane_state(self) -> PaneState:
        return self.state.active_tab().active_pane()

    def _pane_by_id(self, pane_id: str) -> FileBrowserPane:
        if pane_id == "right" and self.state.active_tab().split_enabled:
            return self.navigator_page.right_pane
        return self.navigator_page.left_pane

    def _sync_vfs_cwd(self) -> None:
        target = self._active_pane_state().current_path
        with contextlib.suppress(MiniFSError):
            self.vfs.cd(target)

    def _refresh_home_page(self) -> None:
        self.home_page.refresh(
            self.vfs,
            self.state.prefs.banner_theme,
            self.state_path,
            show_hidden=self.state.prefs.show_hidden,
            state=self.state,
        )
        self._dirty_pages.discard("home")

    def _refresh_dashboard_page(self) -> None:
        self.dashboard_page.refresh(self.vfs, self.state)
        self._dirty_pages.discard("dashboard")

    def _refresh_settings_page(self) -> None:
        self.settings_page.sync_from_state(self.state.prefs, self.vfs.stats(), self.state_path)
        self._dirty_pages.discard("settings")

    def refresh_all(self) -> None:
        """Synchronize active page, navigator/inspector, toolbar, and status popover."""
        self._sync_vfs_cwd()
        self._sync_toolbar_and_tabs()

        self._dirty_pages.update({"home", "dashboard", "settings"})

        if self._active_page == "home":
            self._refresh_home_page()
        elif self._active_page == "dashboard":
            self._refresh_dashboard_page()
        elif self._active_page == "settings":
            self._refresh_settings_page()

        self.navigator_page.refresh(self.vfs, self.state)

        active_pane = self.navigator_page.active_pane()
        sel = active_pane.selected_paths()
        if len(sel) > 1 and not self.info_panel.is_dirty():
            self.info_panel.inspect_selection(self.vfs, self.state, sel)
        else:
            target_inspect = sel[0] if sel else None
            if target_inspect is None and self.info_panel.is_dirty():
                target_inspect = self.info_panel.open_file_path()
            if target_inspect is None:
                target_inspect = self._active_pane_state().current_path
            self.info_panel.inspect_path(self.vfs, self.state, target_inspect)

        self.status_popover.refresh(self.vfs, self.state)

    def _sync_toolbar_and_tabs(self) -> None:
        tabs = self.state.tabs()
        active_idx = self.state.active_tab_index()
        self.toolbar.tab_bar.set_tabs(tabs, active_idx)
        active_tab = self.state.active_tab()
        is_nav = self._active_page == "navigator"
        self.toolbar.set_panel_states(
            nav_open=(is_nav and self.navigator_page.nav_panel.isVisible()),
            split_on=(is_nav and active_tab.split_enabled),
            info_open=(is_nav and self.navigator_page._info_slot.isVisible()),
        )
        self._update_status_badge()

    def _update_status_badge(self) -> None:
        undo_depth = int(self.vfs.stats()["undo_depth"])
        ops = self.state.operations()
        has_err = any(not op.success for op in ops)
        self.toolbar.set_status_count(undo_depth + len(ops), has_error=has_err)

    # ------------------------------------------------------------------
    # Page, Tab & Pane Navigation
    # ------------------------------------------------------------------

    def active_page_id(self) -> str:
        return self._active_page

    def switch_page(self, page_id: str) -> None:
        if page_id not in self._pages:
            return
        if (
            self._active_page == "navigator"
            and page_id != "navigator"
            and not self._confirm_discard_unsaved()
        ):
            self.nav_rail.set_active_page("navigator")
            return
        self._active_page = page_id
        self.page_stack.setCurrentWidget(self._pages[page_id])
        self.nav_rail.set_active_page(page_id)
        self._sync_toolbar_and_tabs()
        if page_id == "home":
            self._refresh_home_page()
        elif page_id == "dashboard":
            self._refresh_dashboard_page()
        elif page_id == "settings":
            self._refresh_settings_page()

    def _confirm_discard_unsaved(self) -> bool:
        return self.info_panel.confirm_discard_unsaved(self, self.save_open_file)

    def navigate_to(self, path: str, pane_side: str | None = None) -> None:
        tab = self.state.active_tab()
        target_side = pane_side if pane_side in ("left", "right") else tab.active_side
        if target_side == "right" and tab.right_pane is not None:
            target_pane_state = tab.right_pane
        else:
            target_pane_state = tab.left_pane

        norm = normalize_gui_path(path)
        if norm == target_pane_state.current_path and target_side == tab.active_side:
            return

        if not self._confirm_discard_unsaved():
            return

        if pane_side in ("left", "right"):
            if pane_side == "right" and not tab.split_enabled:
                self.state.toggle_split()
            tab.active_side = pane_side  # type: ignore[assignment]
            self.navigator_page.set_active_side(tab.active_side)

        pane_state = tab.active_pane()
        if norm == pane_state.current_path:
            self._sync_vfs_cwd()
            self.refresh_all()
            return

        # Verify directory existence (following symlinks via resolve_symlink_status / ls)
        try:
            info = self.vfs.stat(norm)
        except MiniFSError as exc:
            self.state.record_operation("Navigate", norm, success=False, detail=str(exc))
            return

        target_dir = norm
        if info["type"] == InodeType.SYMLINK.value:
            status, resolved, err = resolve_symlink_status(self.vfs, norm)
            if status != "valid_dir" or resolved is None:
                self.state.record_operation(
                    "Navigate", norm, success=False, detail=err or "Not a directory"
                )
                return
            target_dir = resolved
        elif info["type"] != InodeType.DIR.value:
            self.state.record_operation(
                "Navigate", norm, success=False, detail="ENOTDIR: Not a directory"
            )
            return

        pane_state.back_history.append(pane_state.current_path)
        pane_state.forward_history.clear()
        pane_state.current_path = target_dir
        pane_state.selected_paths = []
        self._sync_vfs_cwd()
        self.info_panel.show_empty()
        self._persist()
        self.refresh_all()

    def _pane_state_for_side(self, pane_side: str | None) -> PaneState:
        tab = self.state.active_tab()
        if pane_side in ("left", "right"):
            if pane_side == "right" and tab.split_enabled and tab.right_pane is not None:
                tab.active_side = "right"
                self.navigator_page.set_active_side("right")
                return tab.right_pane
            tab.active_side = "left"
            self.navigator_page.set_active_side("left")
            return tab.left_pane
        return tab.active_pane()

    def go_back(self, pane_side: str | None = None) -> None:
        pane_state = self._pane_state_for_side(pane_side)
        if not pane_state.back_history:
            return
        if not self._confirm_discard_unsaved():
            return
        prev = pane_state.back_history.pop()
        pane_state.forward_history.append(pane_state.current_path)
        pane_state.current_path = prev
        pane_state.selected_paths = []
        self._sync_vfs_cwd()
        self.info_panel.show_empty()
        self.refresh_all()

    def go_forward(self, pane_side: str | None = None) -> None:
        pane_state = self._pane_state_for_side(pane_side)
        if not pane_state.forward_history:
            return
        if not self._confirm_discard_unsaved():
            return
        nxt = pane_state.forward_history.pop()
        pane_state.back_history.append(pane_state.current_path)
        pane_state.current_path = nxt
        pane_state.selected_paths = []
        self._sync_vfs_cwd()
        self.info_panel.show_empty()
        self.refresh_all()

    def go_up(self) -> None:
        cur = self._active_pane_state().current_path
        if cur != "/":
            self.navigate_to(parent_vfs_path(cur))

    def _jump_to_navigator_path(self, path: str) -> None:
        self.switch_page("navigator")
        self.navigate_to(path)

    def _reveal_in_navigator(self, path: str) -> None:
        norm = normalize_gui_path(path)
        try:
            info = self.vfs.stat(norm)
        except MiniFSError:
            return
        self.switch_page("navigator")
        if info["type"] == InodeType.DIR.value:
            self.navigate_to(norm)
        else:
            parent_dir = parent_vfs_path(norm)
            if self._active_pane_state().current_path != parent_dir:
                self.navigate_to(parent_dir)
            self._active_pane_state().selected_paths = [norm]
            self.navigator_page.active_pane().set_selected_paths([norm])
            self.info_panel.inspect_path(self.vfs, self.state, norm)

    def _open_file_in_navigator(self, path: str) -> None:
        self._reveal_in_navigator(path)
        if self._active_page == "navigator":
            self.info_panel.editor.setFocus()

    def _on_nav_panel_navigate(self, path: str) -> None:
        norm = normalize_gui_path(path)
        try:
            info = self.vfs.stat(norm)
        except MiniFSError:
            return
        if info["type"] == InodeType.DIR.value:
            self.navigate_to(norm)
        else:
            self._reveal_in_navigator(norm)

    def _on_pane_path_changed(self, pane_id: str, new_path: str) -> None:
        self.navigate_to(new_path, pane_side=pane_id)

    def _on_pane_selection_changed(self, pane_id: str, selected_paths: list[str]) -> None:
        tab = self.state.active_tab()
        prev_side = tab.active_side
        target = selected_paths[0] if selected_paths else None

        if self.info_panel.is_dirty():
            open_path = self.info_panel.open_file_path()
            if target == open_path and pane_id == prev_side:
                self.info_panel.inspect_path(self.vfs, self.state, target)
                return
            if not self._confirm_discard_unsaved():
                pane = self._pane_by_id(pane_id)
                if pane_id == prev_side:
                    pane.set_selected_paths([open_path] if open_path else [])
                else:
                    pane.restore_previous_selection()
                tab.active_side = prev_side
                self.navigator_page.set_active_side(prev_side)
                self._sync_vfs_cwd()
                return

        if pane_id in ("left", "right"):
            tab.active_side = pane_id  # type: ignore[assignment]
            self.navigator_page.set_active_side(tab.active_side)
            self._sync_vfs_cwd()

        if len(selected_paths) > 1:
            self.info_panel.inspect_selection(self.vfs, self.state, selected_paths)
        else:
            self.info_panel.inspect_path(
                self.vfs,
                self.state,
                target if target is not None else self._active_pane_state().current_path,
            )

    def _on_pane_item_activated(self, pane_id: str, path: str) -> None:
        norm = normalize_gui_path(path)
        try:
            info = self.vfs.stat(norm)
        except MiniFSError as exc:
            self.state.record_operation("Open", norm, success=False, detail=str(exc))
            return

        itype = info["type"]
        if itype == InodeType.DIR.value:
            self.navigate_to(norm, pane_side=pane_id)
        elif itype == InodeType.SYMLINK.value:
            status, resolved, _err = resolve_symlink_status(self.vfs, norm)
            if status == "valid_dir" and resolved is not None:
                self.navigate_to(resolved, pane_side=pane_id)
            else:
                self.open_quick_view(norm)
        else:
            self.open_quick_view(norm)

    def _on_active_side_changed(self, side: str) -> None:
        tab = self.state.active_tab()
        if side in ("left", "right"):
            tab.active_side = side  # type: ignore[assignment]
        self._sync_vfs_cwd()
        sel = self.navigator_page.active_pane().selected_paths()
        target = sel[0] if sel else None
        if self.info_panel.is_dirty():
            if target == self.info_panel.open_file_path():
                self.info_panel.inspect_path(self.vfs, self.state, target)
            return
        if len(sel) > 1:
            self.info_panel.inspect_selection(self.vfs, self.state, sel)
        else:
            self.info_panel.inspect_path(
                self.vfs,
                self.state,
                target if target is not None else self._active_pane_state().current_path,
            )

    def _cycle_tab(self, delta: int) -> None:
        tabs = self.state.tabs()
        if len(tabs) <= 1:
            return
        nxt = (self.state.active_tab_index() + delta) % len(tabs)
        self._on_tab_selected(nxt)

    # ------------------------------------------------------------------
    # Tabs & Panel Toggles
    # ------------------------------------------------------------------

    def _on_tab_selected(self, index: int) -> None:
        if index == self.state.active_tab_index():
            return
        if not self._confirm_discard_unsaved():
            return
        self.state.set_active_tab(index)
        self.refresh_all()

    def _on_tab_closed(self, index: int) -> None:
        if index == self.state.active_tab_index() and not self._confirm_discard_unsaved():
            return
        self.state.close_tab(index)
        self.refresh_all()

    def _on_new_tab(self) -> None:
        if not self._confirm_discard_unsaved():
            return
        self.state.new_tab("/")
        self.switch_page("navigator")
        self.refresh_all()

    def _on_duplicate_tab(self, index: int) -> None:
        if not self._confirm_discard_unsaved():
            return
        self.state.duplicate_tab(index)
        self.refresh_all()

    def _on_toggle_tab_split(self, index: int) -> None:
        self.state.toggle_split(index)
        self.refresh_all()

    def _on_close_other_tabs(self, index: int) -> None:
        if index != self.state.active_tab_index() and not self._confirm_discard_unsaved():
            return
        self.state.close_other_tabs(index)
        self.refresh_all()

    def _on_close_tabs_right(self, index: int) -> None:
        if self.state.active_tab_index() > index and not self._confirm_discard_unsaved():
            return
        self.state.close_tabs_right(index)
        self.refresh_all()

    def _toggle_split_view(self) -> None:
        if self._active_page != "navigator":
            self.switch_page("navigator")
        self.state.toggle_split()
        self.refresh_all()

    def _toggle_nav_panel(self) -> None:
        if self._active_page != "navigator":
            self.switch_page("navigator")
        visible = not self.navigator_page.nav_panel.isVisible()
        self.navigator_page.set_nav_panel_visible(visible)
        self.state.update_pref("show_nav_panel", visible)
        self._sync_toolbar_and_tabs()

    def _toggle_info_panel(self) -> None:
        if self._active_page != "navigator":
            self.switch_page("navigator")
        visible = not self.navigator_page._info_slot.isVisible()
        self.navigator_page.set_info_panel_visible(visible)
        self.state.update_pref("show_info_panel", visible)
        self._sync_toolbar_and_tabs()

    def _toggle_active_pane_view_mode(self) -> None:
        if self._active_page != "navigator":
            return
        pane_state = self._active_pane_state()
        pane_state.view_mode = "grid" if pane_state.view_mode == "list" else "list"
        self.refresh_all()

    def toggle_hidden_files(self) -> None:
        self.state.update_pref("show_hidden", not self.state.prefs.show_hidden)
        self.refresh_all()

    def _focus_address_edit(self) -> None:
        if self._active_page != "navigator":
            self.switch_page("navigator")
        self.navigator_page.active_pane().enter_path_edit()

    def _focus_quick_filter(self) -> None:
        if self._active_page != "navigator":
            self.switch_page("navigator")
        self.navigator_page.active_pane().focus_filter()

    # ------------------------------------------------------------------
    # CRUD, Clipboard, Undo, Save, Reset & Settings
    # ------------------------------------------------------------------

    def create_folder(self, name: str, parent_dir: str | None = None) -> bool:
        cleaned = name.strip()
        if not cleaned:
            return False
        base = parent_dir or self._active_pane_state().current_path
        target = cleaned if cleaned.startswith("/") else join_vfs_path(base, cleaned)
        norm_target = normalize_gui_path(target)
        try:
            self.vfs.mkdir(norm_target, parents="/" in cleaned)
        except MiniFSError as exc:
            self.state.record_operation("Create", norm_target, success=False, detail=str(exc))
            return False

        self.state.record_operation("Create", norm_target, success=True, detail="Folder created")
        self._persist()
        self.refresh_all()
        return True

    def create_file(self, name: str, parent_dir: str | None = None) -> bool:
        cleaned = name.strip()
        if not cleaned:
            return False
        base = parent_dir or self._active_pane_state().current_path
        target = cleaned if cleaned.startswith("/") else join_vfs_path(base, cleaned)
        norm_target = normalize_gui_path(target)
        try:
            self.vfs.touch(norm_target)
        except MiniFSError as exc:
            self.state.record_operation("Create", norm_target, success=False, detail=str(exc))
            return False

        self.state.record_operation("Create", norm_target, success=True, detail="File created")
        self._persist()
        if parent_vfs_path(norm_target) == self._active_pane_state().current_path:
            self._active_pane_state().selected_paths = [norm_target]
        self.refresh_all()
        return True

    def create_symlink(
        self,
        target: str,
        link_path: str,
        parent_dir: str | None = None,
    ) -> bool:
        t_clean = target.strip()
        l_clean = link_path.strip()
        if not t_clean or not l_clean:
            return False
        base = parent_dir or self._active_pane_state().current_path
        full_link = l_clean if l_clean.startswith("/") else join_vfs_path(base, l_clean)
        norm_link = normalize_gui_path(full_link)
        try:
            self.vfs.ln_s(t_clean, norm_link)
        except MiniFSError as exc:
            self.state.record_operation("Symlink", norm_link, success=False, detail=str(exc))
            return False

        self.state.record_operation(
            "Symlink", norm_link, success=True, detail=f"-> {t_clean}"
        )
        self._persist()
        self.refresh_all()
        return True

    def rename_path(self, src_path: str, new_name: str) -> bool:
        cleaned = new_name.strip()
        norm_src = normalize_gui_path(src_path)
        if not cleaned or cleaned == norm_src.rsplit("/", 1)[-1]:
            return False
        parent = parent_vfs_path(norm_src)
        dst = (
            normalize_gui_path(cleaned)
            if cleaned.startswith("/")
            else join_vfs_path(parent, cleaned)
        )
        try:
            final_path = self.vfs.mv(norm_src, dst)
        except MiniFSError as exc:
            self.state.record_operation("Rename", norm_src, success=False, detail=str(exc))
            return False

        self.state.remap_path_prefix(norm_src, final_path)
        self._remap_open_paths(norm_src, final_path)
        self.state.record_operation(
            "Rename", final_path, success=True, detail=f"from {norm_src}"
        )
        self._persist()
        self.refresh_all()
        return True

    def move_paths(self, src_paths: list[str], dest_dir: str) -> bool:
        dest_norm = normalize_gui_path(dest_dir)
        moved_any = False
        for raw_src in src_paths:
            src_norm = normalize_gui_path(raw_src)
            if parent_vfs_path(src_norm) == dest_norm or src_norm == dest_norm:
                continue
            try:
                final_path = self.vfs.mv(src_norm, dest_norm)
            except MiniFSError as exc:
                self.state.record_operation("Move", src_norm, success=False, detail=str(exc))
                continue
            self.state.remap_path_prefix(src_norm, final_path)
            self._remap_open_paths(src_norm, final_path)
            self.state.record_operation(
                "Move", final_path, success=True, detail=f"from {src_norm}"
            )
            moved_any = True

        if moved_any:
            self._persist()
            self.refresh_all()
        return moved_any

    def copy_paths(self, src_paths: list[str], dest_dir: str) -> bool:
        dest_norm = normalize_gui_path(dest_dir)
        copied_any = False
        for raw_src in src_paths:
            src_norm = normalize_gui_path(raw_src)
            try:
                self.vfs.cp(src_norm, dest_norm, recursive=True)
            except MiniFSError as exc:
                self.state.record_operation("Copy", src_norm, success=False, detail=str(exc))
                continue
            copied_any = True
            target = join_vfs_path(dest_norm, src_norm.rsplit("/", 1)[-1])
            self.state.record_operation("Copy", target, success=True, detail=f"from {src_norm}")

        if copied_any:
            self._persist()
            self.refresh_all()
        return copied_any

    def _other_pane_dir(self) -> str | None:
        tab = self.state.active_tab()
        if not tab.split_enabled or tab.right_pane is None:
            return None
        other = tab.right_pane if tab.active_side == "left" else tab.left_pane
        return normalize_gui_path(other.current_path)

    def copy_selected_to_other_pane(self) -> bool:
        """Copy selected items from the active split pane into the opposite pane."""
        dest = self._other_pane_dir()
        if dest is None:
            return False
        sel = self.navigator_page.active_pane().selected_paths()
        if not sel:
            return False
        ok = self.copy_paths(sel, dest)
        if ok:
            noun = "item" if len(sel) == 1 else "items"
            self._show_toast(f"Copied {len(sel)} {noun} to {dest}", variant="success")
        return ok

    def move_selected_to_other_pane(self) -> bool:
        """Move selected items from the active split pane into the opposite pane."""
        dest = self._other_pane_dir()
        if dest is None:
            return False
        sel = self.navigator_page.active_pane().selected_paths()
        if not sel:
            return False
        ok = self.move_paths(sel, dest)
        if ok:
            noun = "item" if len(sel) == 1 else "items"
            self._show_toast(f"Moved {len(sel)} {noun} to {dest}", variant="success")
        return ok

    def delete_paths(self, target_paths: list[str], recursive: bool = True) -> bool:
        deleted_any = False
        for raw_target in target_paths:
            norm = normalize_gui_path(raw_target)
            try:
                self.vfs.rm(norm, recursive=recursive)
            except MiniFSError as exc:
                self.state.record_operation("Delete", norm, success=False, detail=str(exc))
                continue

            deleted_any = True
            # Keep favorites and path_tags intact; UI hides missing paths so Undo restores them.
            open_p = self.info_panel.open_file_path()
            if open_p == norm or (open_p is not None and open_p.startswith(f"{norm}/")):
                self.info_panel.show_empty()
            self._reset_tabs_in_deleted_subtree(norm)
            self.state.record_operation(
                "Delete", norm, success=True, detail="Undo available (Ctrl+Shift+Z)"
            )

        if deleted_any:
            self._persist()
            self.refresh_all()
        return deleted_any

    def undo_delete(self) -> bool:
        try:
            restored = self.vfs.undo()
        except MiniFSError as exc:
            self.state.record_operation("Undo", "/", success=False, detail=str(exc))
            return False

        self.state.record_operation("Undo", restored, success=True, detail="Restored")
        self._persist()
        self.refresh_all()
        return True

    def save_open_file(self) -> bool:
        file_path = self.info_panel.open_file_path()
        if file_path is None:
            return False
        text = self.info_panel.current_text()
        try:
            inode = self.vfs.write(file_path, text)
        except MiniFSError as exc:
            self.state.record_operation("Save", file_path, success=False, detail=str(exc))
            return False

        self.info_panel.mark_saved(text)
        self.state.record_operation(
            "Save", file_path, success=True, detail=f"{inode.size} B"
        )
        self._persist()
        self.refresh_all()
        return True

    def reset_vfs(self, confirm: bool = True) -> bool:
        if confirm:
            reply = QMessageBox.question(
                self,
                "Reset Virtual Filesystem",
                "Reset the entire Virtual Filesystem and clear path-bound Favorites and Tags? "
                "Appearance and layout settings will be preserved.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return False

        self.vfs.reset()
        self.state.clear_path_metadata()
        self.state.clear_clipboard()

        # Reset open tabs to a single '/' tab
        tabs = self.state.tabs()
        for idx in range(len(tabs) - 1, 0, -1):
            self.state.close_tab(idx)
        self.state.close_tab(0)

        self.info_panel.show_empty()
        self.state.record_operation("Reset", "/", success=True, detail="VFS reset to /")
        self._persist()
        self.refresh_all()
        return True

    def set_cache_capacity(self, capacity: int, confirm: bool = True) -> bool:
        new_cap = max(2, min(64, int(capacity)))
        current_cap = int(self.vfs.stats()["cache_capacity"])
        if new_cap == current_cap:
            return True

        undo_depth = int(self.vfs.stats()["undo_depth"])
        if confirm and undo_depth > 0:
            reply = QMessageBox.question(
                self,
                "Resize LRU Cache",
                f"Changing LRU capacity to {new_cap} rebuilds the VFS from a snapshot and "
                f"clears {undo_depth} Undo snapshot(s) and cache counters. Continue?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if reply != QMessageBox.StandardButton.Yes:
                self.settings_page.set_cache_capacity_silently(current_cap)
                return False

        self.vfs = VirtualFileSystem.from_snapshot(
            self.vfs.to_snapshot(),
            cache_capacity=new_cap,
        )
        self.state.update_pref("cache_capacity", new_cap)
        self.state.record_operation(
            "Reload", "/", success=True, detail=f"LRU cache capacity set to {new_cap}"
        )
        self.refresh_all()
        return True

    def copy_selected(self) -> None:
        sel = self.navigator_page.active_pane().selected_paths()
        if sel:
            self.state.set_clipboard("copy", sel)

    def cut_selected(self) -> None:
        sel = self.navigator_page.active_pane().selected_paths()
        if sel:
            self.state.set_clipboard("cut", sel)

    def paste_clipboard(self) -> bool:
        clip = self.state.clipboard()
        if clip.mode is None or not clip.paths:
            return False
        dest_dir = self._active_pane_state().current_path
        if clip.mode == "copy":
            return self.copy_paths(clip.paths, dest_dir)
        moved = self.move_paths(clip.paths, dest_dir)
        if moved:
            self.state.clear_clipboard()
        return moved

    def _remap_open_paths(self, old_path: str, new_path: str) -> None:
        prefix = f"{old_path}/"

        def _remap(p: str) -> str:
            if p == old_path:
                return new_path
            if p.startswith(prefix):
                return f"{new_path}{p[len(old_path):]}"
            return p

        for tab in self.state.tabs():
            for pane in (tab.left_pane, tab.right_pane):
                if pane is None:
                    continue
                pane.current_path = _remap(pane.current_path)
                pane.selected_paths = [_remap(sp) for sp in pane.selected_paths]

        open_p = self.info_panel.open_file_path()
        if open_p is not None:
            mapped_open = _remap(open_p)
            if mapped_open != open_p:
                self.info_panel._open_file_path = mapped_open

    def _reset_tabs_in_deleted_subtree(self, deleted_path: str) -> None:
        prefix = f"{deleted_path}/"
        for tab in self.state.tabs():
            for pane in (tab.left_pane, tab.right_pane):
                if pane is None:
                    continue
                if pane.current_path == deleted_path or pane.current_path.startswith(prefix):
                    pane.current_path = parent_vfs_path(deleted_path)
                    pane.selected_paths = []

    # ------------------------------------------------------------------
    # Prompts, Context Menus, Popovers & Modals
    # ------------------------------------------------------------------

    def prompt_new_folder(self, parent_dir: str | None = None) -> None:
        base = parent_dir or self._active_pane_state().current_path
        dlg = CreateItemDialog(
            self.vfs,
            title="New Folder",
            prompt="Folder name",
            parent_dir=base,
            confirm_label="Create Folder",
            parent=self,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.create_folder(dlg.value(), parent_dir=base)

    def prompt_new_file(self, parent_dir: str | None = None) -> None:
        base = parent_dir or self._active_pane_state().current_path
        dlg = CreateItemDialog(
            self.vfs,
            title="New File",
            prompt="File name",
            parent_dir=base,
            confirm_label="Create File",
            parent=self,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.create_file(dlg.value(), parent_dir=base)

    def prompt_new_symlink(self, parent_dir: str | None = None) -> None:
        base = parent_dir or self._active_pane_state().current_path
        dlg = CreateSymlinkDialog(self.vfs, parent_dir=base, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            target, link_name = dlg.values()
            if target and link_name:
                self.create_symlink(target, link_name, parent_dir=base)

    def prompt_rename_path(self, src_path: str) -> None:
        norm = normalize_gui_path(src_path)
        current_name = norm.rsplit("/", 1)[-1]
        base = parent_vfs_path(norm)

        def _validate(candidate: str) -> str | None:
            full = (
                normalize_gui_path(candidate)
                if candidate.startswith("/")
                else join_vfs_path(base, candidate)
            )
            if full == norm:
                return None
            try:
                self.vfs.stat(full)
                return f"'{full}' already exists."
            except MiniFSError:
                return None

        new_name, ok = RenameDialog.get_text(
            self,
            title="Rename Item",
            prompt=f"New name for '{current_name}' ({base})",
            initial_text=current_name,
            confirm_label="Rename",
            select_stem=True,
            validator=_validate,
        )
        if ok and new_name:
            self.rename_path(src_path, new_name)

    def prompt_delete_paths(self, paths: list[str]) -> None:
        if not paths:
            return
        if len(paths) == 1:
            try:
                info = self.vfs.stat(paths[0])
            except MiniFSError as exc:
                self.state.record_operation("Delete", paths[0], success=False, detail=str(exc))
                return
            if info["type"] == InodeType.DIR.value:
                reply = QMessageBox.question(
                    self,
                    "Delete Folder",
                    f"Delete folder '{paths[0]}' and all of its contents?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if reply != QMessageBox.StandardButton.Yes:
                    return
        else:
            reply = QMessageBox.question(
                self,
                "Delete Items",
                f"Delete {len(paths)} selected items?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
        self.delete_paths(paths, recursive=True)

    def _on_pane_create_requested(self, kind: str, parent_dir: str) -> None:
        if kind == "folder":
            self.prompt_new_folder(parent_dir)
        elif kind == "file":
            self.prompt_new_file(parent_dir)
        elif kind == "symlink":
            self.prompt_new_symlink(parent_dir)

    def _show_pane_context_menu(
        self,
        pane_id: str,
        dir_path: str,
        selected_paths: list[str],
        global_pos: QPoint,
    ) -> None:
        tab = self.state.active_tab()
        if pane_id in ("left", "right"):
            tab.active_side = pane_id  # type: ignore[assignment]
            self.navigator_page.set_active_side(tab.active_side)

        menu = QMenu(self)
        if selected_paths:
            first = selected_paths[0]
            open_act = menu.addAction(make_icon("eye", None, 15), "Quick View (Space)")
            open_act.triggered.connect(lambda: self.open_quick_view(first))
            menu.addSeparator()

            copy_act = menu.addAction(make_icon("copy", None, 15), "Copy (Ctrl+C)")
            copy_act.triggered.connect(lambda: self.state.set_clipboard("copy", selected_paths))
            cut_act = menu.addAction(make_icon("cut", None, 15), "Cut (Ctrl+X)")
            cut_act.triggered.connect(lambda: self.state.set_clipboard("cut", selected_paths))

            other_dir = self._other_pane_dir()
            if other_dir is not None:
                cp_other = menu.addAction(
                    make_icon("copy", None, 15),
                    f"Copy to Other Pane ({other_dir})  Shift+F5",
                )
                cp_other.triggered.connect(self.copy_selected_to_other_pane)
                mv_other = menu.addAction(
                    make_icon("cut", None, 15),
                    f"Move to Other Pane ({other_dir})  F6",
                )
                mv_other.triggered.connect(self.move_selected_to_other_pane)

            if len(selected_paths) == 1:
                ren_act = menu.addAction(make_icon("edit", None, 15), "Rename (F2)")
                ren_act.triggered.connect(lambda: self.prompt_rename_path(first))

            fav_act = menu.addAction(make_icon("star", None, 15), "Toggle Favorite")
            fav_act.triggered.connect(lambda: self._toggle_favorite_paths(selected_paths))

            tag_act = menu.addAction(make_icon("tag", None, 15), "Tags...")
            tag_act.triggered.connect(
                lambda: self._open_tag_picker_for_paths(selected_paths, global_pos)
            )

            del_act = menu.addAction(make_icon("trash", None, 15), "Delete")
            del_act.triggered.connect(lambda: self.prompt_delete_paths(selected_paths))
            menu.addSeparator()

        clip = self.state.clipboard()
        if clip.mode is not None and clip.paths:
            paste_act = menu.addAction(make_icon("paste", None, 15), "Paste Here (Ctrl+V)")
            paste_act.triggered.connect(self.paste_clipboard)
            menu.addSeparator()

        nf_act = menu.addAction(make_icon("file_plus", None, 15), "New File")
        nf_act.triggered.connect(lambda: self.prompt_new_file(dir_path))
        nd_act = menu.addAction(make_icon("folder_plus", None, 15), "New Folder")
        nd_act.triggered.connect(lambda: self.prompt_new_folder(dir_path))
        nl_act = menu.addAction(make_icon("link_plus", None, 15), "New Symlink")
        nl_act.triggered.connect(lambda: self.prompt_new_symlink(dir_path))

        menu.addSeparator()
        term_target = (
            selected_paths[0]
            if len(selected_paths) == 1
            else dir_path
        )
        term_act = menu.addAction(make_icon("terminal", None, 15), "Open in Terminal")
        term_act.triggered.connect(lambda: self.open_in_terminal(term_target))
        menu.exec(global_pos)

    def _show_nav_tree_context_menu(self, dir_path: str, global_pos: QPoint) -> None:
        menu = QMenu(self)
        nf_act = menu.addAction(make_icon("file_plus", None, 15), "New File")
        nf_act.triggered.connect(lambda: self.prompt_new_file(dir_path))
        nd_act = menu.addAction(make_icon("folder_plus", None, 15), "New Folder")
        nd_act.triggered.connect(lambda: self.prompt_new_folder(dir_path))
        if dir_path != "/":
            menu.addSeparator()
            ren_act = menu.addAction(make_icon("edit", None, 15), "Rename")
            ren_act.triggered.connect(lambda: self.prompt_rename_path(dir_path))
            del_act = menu.addAction(make_icon("trash", None, 15), "Delete")
            del_act.triggered.connect(lambda: self.prompt_delete_paths([dir_path]))
        menu.addSeparator()
        term_act = menu.addAction(make_icon("terminal", None, 15), "Open in Terminal")
        term_act.triggered.connect(lambda: self.open_in_terminal(dir_path))
        menu.exec(global_pos)

    def open_quick_view(self, path: str | None = None) -> None:
        target = path
        if target is None:
            sel = self.navigator_page.active_pane().selected_paths()
            target = sel[0] if sel else self.info_panel.displayed_path()
        if target is None:
            return
        siblings = self.navigator_page.active_pane().visible_paths()
        dlg = QuickViewDialog(self.vfs, target, sibling_paths=siblings or None, parent=self)
        dlg.fileSaved.connect(self._on_quick_view_saved)
        dlg.exec()

    def _on_quick_view_saved(self, path: str, content: str) -> None:
        if self.info_panel.open_file_path() == path:
            self.info_panel._load_editor_content(path, content)
        self.state.record_operation(
            "Save", path, success=True, detail=f"{len(content.encode('utf-8'))} B"
        )
        self._persist()
        self.refresh_all()

    def open_global_search(self) -> None:
        dlg = GlobalSearchModal(self.vfs, parent=self)
        dlg.resultSelected.connect(self._reveal_in_navigator)
        dlg.exec()

    def open_command_palette(self) -> None:
        dlg = CommandPaletteModal(parent=self)
        dlg.commandTriggered.connect(self._execute_command)
        dlg.exec()

    def _execute_command(self, cmd_id: str) -> None:
        dispatch = {
            "go_home": lambda: self.switch_page("home"),
            "go_navigator": lambda: self.switch_page("navigator"),
            "go_dashboard": lambda: self.switch_page("dashboard"),
            "go_settings": lambda: self.switch_page("settings"),
            "new_folder": self.prompt_new_folder,
            "new_file": self.prompt_new_file,
            "new_symlink": self.prompt_new_symlink,
            "undo_delete": self.undo_delete,
            "open_terminal": lambda: self.open_in_terminal(),
            "toggle_split": self._toggle_split_view,
            "toggle_info_panel": self._toggle_info_panel,
            "toggle_nav_panel": self._toggle_nav_panel,
            "toggle_view_mode": self._toggle_active_pane_view_mode,
            "toggle_hidden": self.toggle_hidden_files,
            "global_search": self.open_global_search,
            "reload_disk": lambda: self.reload_from_disk(force=True),
            "reset_vfs": lambda: self.reset_vfs(confirm=True),
        }
        fn = dispatch.get(cmd_id)
        if fn is not None:
            fn()

    def _open_status_center(self) -> None:
        self.status_popover.refresh(self.vfs, self.state)
        self.status_popover.show_anchored_below(self.toolbar.status_btn)

    def _on_status_undo(self) -> None:
        self.undo_delete()
        self.status_popover.refresh(self.vfs, self.state)

    def _on_clear_operations(self) -> None:
        self.state.clear_completed_operations()
        self.status_popover.refresh(self.vfs, self.state)

    def _on_dismiss_operation(self, op_id: str) -> None:
        self.state.dismiss_operation(op_id)
        self.status_popover.refresh(self.vfs, self.state)

    def _open_tag_picker_for_path(self, path: str, pos: QPoint) -> None:
        self.tag_popover.open_for_paths([path], self.state, pos)

    def _open_tag_picker_for_paths(self, paths: list[str], pos: QPoint) -> None:
        if paths:
            self.tag_popover.open_for_paths(paths, self.state, pos)

    def _on_popover_tag_toggled(self, paths: list[str], tag_name: str) -> None:
        for p in paths:
            with contextlib.suppress(KeyError):
                self.state.toggle_path_tag(p, tag_name)
        self.tag_popover.refresh()

    def _on_popover_tag_created(self, tag_name: str, hex_color: str) -> None:
        with contextlib.suppress(ValueError):
            self.state.create_or_update_tag(tag_name, hex_color)
        for p in list(self.tag_popover._target_paths):
            with contextlib.suppress(KeyError):
                self.state.toggle_path_tag(p, tag_name)
        self.tag_popover.refresh()

    # ------------------------------------------------------------------
    # State Store & Page Sync Handlers
    # ------------------------------------------------------------------

    def _toggle_favorite_paths(self, paths: list[str]) -> None:
        for p in paths:
            self.state.toggle_favorite(p)

    def _on_tag_created(self, name: str, color: str) -> None:
        with contextlib.suppress(ValueError):
            self.state.create_or_update_tag(name, color)

    def _on_tag_renamed(self, old_name: str, new_name: str) -> None:
        try:
            self.state.rename_tag(old_name, new_name)
        except (KeyError, ValueError) as exc:
            QMessageBox.warning(self, "Rename Tag", str(exc))

    def _on_tag_deleted(self, name: str) -> None:
        self.state.delete_tag(name)

    def _open_dashboard_recent(self) -> None:
        self.dashboard_page.set_active_category("recent")
        self.switch_page("dashboard")

    def _open_dashboard_for_tag(self, tag_name: str) -> None:
        self.dashboard_page._tag_filter = tag_name
        self.dashboard_page.set_active_category("tagged")
        self.switch_page("dashboard")

    def _on_pref_changed(self, key: str, value: object) -> None:
        with contextlib.suppress(KeyError, ValueError):
            self.state.update_pref(key, value)

    def _on_prefs_changed_in_store(self) -> None:
        self.navigator_page.set_nav_panel_visible(self.state.prefs.show_nav_panel)
        self.navigator_page.set_info_panel_visible(self.state.prefs.show_info_panel)
        self._sync_toolbar_and_tabs()
        self._dirty_pages.update({"home", "settings"})
        if self._active_page == "home":
            self._refresh_home_page()
        elif self._active_page == "settings":
            self._refresh_settings_page()
        self.navigator_page.refresh(self.vfs, self.state)

    def _on_clipboard_changed(self) -> None:
        self.navigator_page.clipboard_bar.update_clipboard(self.state.clipboard())
        self.navigator_page._position_clipboard_bar()
        for pane in (self.navigator_page.left_pane, self.navigator_page.right_pane):
            pane.refresh_cut_state(self.state)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._position_error_toast()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._position_error_toast()

    def _position_error_toast(self) -> None:
        if not self.error_toast.isVisible():
            return
        central = self.centralWidget()
        if central is None or central.width() <= 0 or central.height() <= 0:
            return
        cw = central.width()
        ch = central.height()
        tw = min(440, max(240, cw - 64))
        self.error_toast.setFixedWidth(tw)
        self.error_toast.adjustSize()
        th = self.error_toast.sizeHint().height()
        bottom_pad = 54 if self._active_page == "navigator" else 18
        x = max(56, cw - tw - 18)
        y = max(62, ch - th - bottom_pad)
        self.error_toast.setGeometry(x, y, tw, th)
        self.error_toast.raise_()

    def _show_toast(
        self,
        message: str,
        variant: str = "error",
        show_undo: bool = False,
    ) -> None:
        self.error_toast.setProperty("variant", variant)
        self.error_toast.style().unpolish(self.error_toast)
        self.error_toast.style().polish(self.error_toast)

        if variant == "success":
            icon_name, icon_color = "check", "#008a7c"
        elif variant == "info":
            icon_name, icon_color = "pulse", "#4791e6"
        else:
            icon_name, icon_color = "alert", "#ec493c"
        self._toast_icon.setPixmap(make_icon(icon_name, icon_color, 15).pixmap(15, 15))
        self.toast_action_btn.setVisible(show_undo)
        self.error_toast_label.setText(message)
        if not self.isVisible():
            return
        self.error_toast.setVisible(True)
        self._position_error_toast()
        self._toast_timer.start()

    def _show_error_toast(self, message: str) -> None:
        self._show_toast(message, variant="error", show_undo=False)

    def _on_toast_undo_clicked(self) -> None:
        self.error_toast.hide()
        self.undo_delete()

    def _on_operations_changed(self) -> None:
        self._update_status_badge()
        if self.status_popover.isVisible():
            self.status_popover.refresh(self.vfs, self.state)
        ops = self.state.operations()
        if ops:
            latest = ops[-1]
            if latest.op_id != self._last_toasted_op_id:
                self._last_toasted_op_id = latest.op_id
                if not latest.success:
                    msg = (
                        f"{latest.action} failed: {latest.detail}"
                        if latest.detail
                        else f"{latest.action} failed on {latest.target}"
                    )
                    self._show_toast(msg, variant="error", show_undo=False)
                elif latest.action == "Delete":
                    self._show_toast(
                        f"Deleted {latest.target}",
                        variant="info",
                        show_undo=True,
                    )
                elif latest.action in ("Save", "Undo", "Rename", "Move", "Copy", "Reset"):
                    detail_suffix = f" ({latest.detail})" if latest.detail else ""
                    self._show_toast(
                        f"{latest.action}: {latest.target}{detail_suffix}",
                        variant="success",
                        show_undo=False,
                    )

    def _on_metadata_changed(self) -> None:
        self.navigator_page.refresh(self.vfs, self.state)
        target = self.info_panel.displayed_path()
        if target is not None:
            self.info_panel.inspect_path(self.vfs, self.state, target)
        self._dirty_pages.update({"home", "dashboard"})
        if self._active_page == "home":
            self._refresh_home_page()
        elif self._active_page == "dashboard":
            self._refresh_dashboard_page()

    # ------------------------------------------------------------------
    # Open in Terminal CLI Integration
    # ------------------------------------------------------------------

    def _resolve_terminal_target_dir(self, target_dir: str | None) -> str:
        candidate = target_dir
        if candidate is None:
            sel = self.navigator_page.active_pane().selected_paths()
            if sel:
                candidate = sel[0]
        if candidate is None:
            return self._active_pane_state().current_path

        norm = normalize_gui_path(candidate)
        try:
            info = self.vfs.stat(norm)
        except MiniFSError:
            return self._active_pane_state().current_path

        itype = info["type"]
        if itype == InodeType.DIR.value:
            return norm
        if itype == InodeType.SYMLINK.value:
            status, resolved, _ = resolve_symlink_status(self.vfs, norm)
            if status == "valid_dir" and resolved is not None:
                return resolved
            if status == "valid_file" and resolved is not None:
                return parent_vfs_path(resolved)
            return parent_vfs_path(norm)
        return parent_vfs_path(norm)

    def open_in_terminal(self, target_dir: str | None = None) -> bool:
        """Flush snapshot and spawn an external terminal running `minifs --state ... --cwd ...`."""
        resolved_dir = self._resolve_terminal_target_dir(target_dir)
        sync_path = self._active_sync_path()
        if sync_path is None:
            with tempfile.NamedTemporaryFile(
                prefix="minifs_ephemeral_", suffix=".json", delete=False
            ) as tmp:
                self._ephemeral_sync_path = Path(tmp.name)
            sync_path = self._ephemeral_sync_path

        try:
            save_snapshot(self.vfs, sync_path)
            self._last_state_mtime_ns = sync_path.stat().st_mtime_ns
        except OSError as exc:
            self.state.record_operation(
                "Terminal", resolved_dir, success=False, detail=str(exc)
            )
            return False

        try:
            launch_terminal(resolved_dir, sync_path)
        except (OSError, FileNotFoundError) as exc:
            self.state.record_operation(
                "Terminal", resolved_dir, success=False, detail=str(exc)
            )
            return False

        self.state.record_operation("Terminal", resolved_dir, success=True, detail="Launched CLI")
        return True
