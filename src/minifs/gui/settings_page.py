"""Searchable Sigma Settings page with appearance toggles, live LRU capacity, and shortcuts."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from minifs.gui.icons import make_icon
from minifs.gui.state import GuiPrefs
from minifs.gui.styles import SIGMA_PALETTE

_SHORTCUTS: tuple[tuple[str, str, str], ...] = (
    ("Go to Home", "Alt+1", "Global"),
    ("Go to Navigator", "Alt+2", "Global"),
    ("Go to Dashboard", "Alt+3", "Global"),
    ("Go to Settings", "Alt+4", "Global"),
    ("Toggle Navigation Panel", "Ctrl+B", "Global"),
    ("Command Palette", "Ctrl+Shift+P", "Global"),
    ("Toggle Split View", "Ctrl+Shift+S", "Navigator"),
    ("Toggle Info Panel", "Ctrl+I", "Navigator"),
    ("Global Search", "Ctrl+K", "Global"),
    ("Focus Address Bar", "Ctrl+L", "Navigator"),
    ("Quick Filter", "Ctrl+F", "Navigator"),
    ("New File", "Ctrl+N", "Navigator"),
    ("New Folder", "Ctrl+Shift+N", "Navigator"),
    ("New Symlink", "Ctrl+Shift+L", "Navigator"),
    ("Toggle List / Grid View", "Ctrl+G", "Navigator"),
    ("Toggle Hidden Dotfiles", "Ctrl+H", "Navigator"),
    ("Save File", "Ctrl+S", "Editor"),
    ("Copy Selected", "Ctrl+C", "Browser"),
    ("Cut Selected", "Ctrl+X", "Browser"),
    ("Paste Items", "Ctrl+V", "Browser"),
    ("Undo Delete", "Ctrl+Z", "Browser"),
    ("Global Undo Delete", "Ctrl+Shift+Z", "Global"),
    ("Open CLI Terminal", "Ctrl+Shift+T", "Global"),
    ("Quick View", "Space", "Browser"),
    ("Open Selected Item", "Enter", "Browser"),
    ("Parent Directory", "Backspace / Alt+Up", "Browser"),
    ("Select All Items", "Ctrl+A", "Browser"),
    ("Rename Item", "F2", "Browser"),
    ("Delete Selected", "Delete", "Browser"),
    ("New Tab / Close Tab", "Ctrl+T / Ctrl+W", "Global"),
    ("Cycle Tabs", "Ctrl+Tab / Ctrl+Shift+Tab", "Global"),
    ("Copy to Other Pane", "Shift+F5", "Split View"),
    ("Move to Other Pane", "F6", "Split View"),
    ("Reload from Disk", "F5", "Global"),
    ("Navigate Back / Forward / Up", "Alt+Left / Alt+Right / Alt+Up", "Navigator"),
)


class _SigmaToggleSwitch(QCheckBox):
    """Custom-painted toggle switch with pill track, sliding thumb, and On/Off text."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Off", parent)
        self.setObjectName("sigmaToggle")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(68, 24)
        self.toggled.connect(self._sync_label)

    def _sync_label(self, checked: bool) -> None:
        self.setText("On" if checked else "Off")
        self.update()

    def setChecked(self, checked: bool) -> None:  # type: ignore[override]
        super().setChecked(checked)
        self.setText("On" if checked else "Off")
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(68, 24)

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        checked = self.isChecked()
        track_w, track_h = 36.0, 20.0
        track_y = (self.height() - track_h) / 2.0
        track_rect = QRectF(0.0, track_y, track_w, track_h)

        track_color = QColor(SIGMA_PALETTE["accent_teal"] if checked else SIGMA_PALETTE["bg_muted"])
        border_color = QColor(
            SIGMA_PALETTE["accent_teal"] if checked else SIGMA_PALETTE["border_subtle"]
        )
        painter.setBrush(track_color)
        painter.setPen(border_color)
        painter.drawRoundedRect(track_rect, track_h / 2.0, track_h / 2.0)

        knob_d = 14.0
        knob_x = (track_w - knob_d - 3.0) if checked else 3.0
        knob_y = track_y + (track_h - knob_d) / 2.0
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#ffffff" if checked else SIGMA_PALETTE["text_secondary"]))
        painter.drawEllipse(QRectF(knob_x, knob_y, knob_d, knob_d))

        painter.setFont(self.font())
        painter.setPen(
            QColor(SIGMA_PALETTE["text_primary"] if checked else SIGMA_PALETTE["text_muted"])
        )
        text_rect = QRectF(track_w + 8.0, 0.0, self.width() - track_w - 8.0, float(self.height()))
        painter.drawText(
            text_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            "On" if checked else "Off",
        )
        painter.end()


class _ElidedMetaLabel(QLabel):
    """Single-line label painting middle-elided text while `.text()` returns the full value."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__("", parent)
        self._full_text = text
        self.setMinimumWidth(0)
        self.setMaximumWidth(280)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

    def setText(self, text: str) -> None:  # type: ignore[override]
        self._full_text = text
        self.updateGeometry()
        self.update()

    def text(self) -> str:  # type: ignore[override]
        return self._full_text

    def sizeHint(self) -> QSize:
        fm = self.fontMetrics()
        w = min(280, max(40, fm.horizontalAdvance(self._full_text) + 4))
        return QSize(w, max(18, fm.height()))

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        painter = QPainter(self)
        painter.setFont(self.font())
        painter.setPen(self.palette().color(self.foregroundRole()))
        elided = self.fontMetrics().elidedText(
            self._full_text,
            Qt.TextElideMode.ElideMiddle,
            max(16, self.width()),
        )
        painter.drawText(
            self.rect(),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            elided,
        )
        painter.end()


@dataclass
class _SettingRowEntry:
    row_widget: QWidget
    search_blob: str


class SettingsPage(QWidget):
    """Searchable Settings page covering appearance, MiniFS engine, and keyboard shortcuts."""

    prefChanged = Signal(str, object)
    cacheCapacityRequested = Signal(int)
    reloadFromDiskRequested = Signal()
    resetVfsRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("settingsPage")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._suppress_signals = False
        self._last_synced_capacity = 4
        self._appearance_rows: list[_SettingRowEntry] = []
        self._engine_rows: list[_SettingRowEntry] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._scroll = QScrollArea(self)
        self._scroll.setObjectName("pageScrollArea")
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self._content = QWidget(self._scroll)
        self._content.setObjectName("pageScrollContent")
        layout = QVBoxLayout(self._content)
        layout.setContentsMargins(28, 24, 28, 28)
        layout.setSpacing(18)

        # Header row
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(12)

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(2)
        title = QLabel("Settings", self._content)
        title.setObjectName("pageTitle")
        title_col.addWidget(title)
        subtitle = QLabel(
            "Configure appearance, MiniFS LRU engine, and keyboard shortcuts",
            self._content,
        )
        subtitle.setObjectName("pageSubtitle")
        subtitle.setWordWrap(True)
        title_col.addWidget(subtitle)
        header_row.addLayout(title_col, 1)

        self.search_input = QLineEdit(self._content)
        self.search_input.setPlaceholderText("Search settings...")
        self.search_input.setMinimumWidth(180)
        self.search_input.setMaximumWidth(280)
        self.search_input.textChanged.connect(self.filter_settings)
        header_row.addWidget(self.search_input)

        self.clear_search_btn = QPushButton("Clear", self._content)
        self.clear_search_btn.setToolTip("Clear search field")
        self.clear_search_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_search_btn.clicked.connect(self.search_input.clear)
        header_row.addWidget(self.clear_search_btn)

        layout.addLayout(header_row)

        # Card 1: Appearance & Layout
        self._appearance_card = self._make_card("APPEARANCE & LAYOUT")
        app_layout = self._appearance_card.layout()
        assert isinstance(app_layout, QVBoxLayout)

        self.view_mode_combo = QComboBox(self._appearance_card)
        self.view_mode_combo.addItem("List View", "list")
        self.view_mode_combo.addItem("Folder Cards Grid", "grid")
        self.view_mode_combo.currentIndexChanged.connect(self._on_view_mode_changed)
        self._add_setting_row(
            app_layout,
            self._appearance_rows,
            "Default View Mode",
            "Choose List View or Sigma Folder Cards Grid for new tabs",
            self.view_mode_combo,
            "view mode list grid folder cards appearance",
        )

        self.grid_size_combo = QComboBox(self._appearance_card)
        self.grid_size_combo.addItem("Small (Compact)", "small")
        self.grid_size_combo.addItem("Medium (Comfortable)", "medium")
        self.grid_size_combo.addItem("Large (Spacious)", "large")
        self.grid_size_combo.currentIndexChanged.connect(self._on_grid_size_changed)
        self._add_setting_row(
            app_layout,
            self._appearance_rows,
            "Grid Card Size",
            "Scale Sigma Folder Cards and file preview tiles in Navigator Grid View",
            self.grid_size_combo,
            "grid card size scale density small medium large zoom",
        )

        self.show_info_check = self._make_toggle("Enabled")
        self.show_info_check.toggled.connect(
            lambda checked: self._emit_pref("show_info_panel", checked)
        )
        self._add_setting_row(
            app_layout,
            self._appearance_rows,
            "Show Info Panel by Default",
            "Display the resizable right preview and metadata panel in Navigator",
            self.show_info_check,
            "info panel sidebar right preview metadata layout",
        )

        self.show_nav_check = self._make_toggle("Enabled")
        self.show_nav_check.toggled.connect(
            lambda checked: self._emit_pref("show_nav_panel", checked)
        )
        self._add_setting_row(
            app_layout,
            self._appearance_rows,
            "Show Navigation Panel by Default",
            "Display the left directory tree and Quick Access panel in Navigator",
            self.show_nav_check,
            "navigation panel tree quick access sidebar left layout",
        )

        self.show_hidden_check = self._make_toggle("Enabled")
        self.show_hidden_check.toggled.connect(
            lambda checked: self._emit_pref("show_hidden", checked)
        )
        self._add_setting_row(
            app_layout,
            self._appearance_rows,
            "Show Hidden Dotfiles",
            "Include entries starting with '.' in browser panes and tree",
            self.show_hidden_check,
            "hidden dotfiles dot entries visibility",
        )

        self.banner_theme_combo = QComboBox(self._appearance_card)
        self.banner_theme_combo.addItem("Crimson Mist", "crimson_mist")
        self.banner_theme_combo.addItem("Midnight Slate", "midnight_slate")
        self.banner_theme_combo.addItem("Teal Aurora", "teal_aurora")
        self.banner_theme_combo.currentIndexChanged.connect(self._on_banner_theme_changed)
        self._add_setting_row(
            app_layout,
            self._appearance_rows,
            "Home Banner Theme",
            "Select the atmospheric gradient preset for the Home page hero banner",
            self.banner_theme_combo,
            "home banner theme crimson mist midnight slate teal aurora",
        )

        self.auto_reload_check = self._make_toggle("Enabled")
        self.auto_reload_check.toggled.connect(
            lambda checked: self._emit_pref("auto_reload", checked)
        )
        self._add_setting_row(
            app_layout,
            self._appearance_rows,
            "Auto-Reload External CLI Changes",
            "Poll state.json for external CLI updates without overwriting dirty edits",
            self.auto_reload_check,
            "auto reload cli state.json sync polling",
        )

        layout.addWidget(self._appearance_card)

        # Card 2: MiniFS Engine
        self._engine_card = self._make_card("MINIFS ENGINE")
        eng_layout = self._engine_card.layout()
        assert isinstance(eng_layout, QVBoxLayout)

        cache_ctrl = QWidget(self._engine_card)
        cache_ctrl_lay = QHBoxLayout(cache_ctrl)
        cache_ctrl_lay.setContentsMargins(0, 0, 0, 0)
        cache_ctrl_lay.setSpacing(10)

        self.cache_stats_label = QLabel("0/4 slots · 0 hits · 0 misses", cache_ctrl)
        self.cache_stats_label.setObjectName("cardMeta")
        cache_ctrl_lay.addWidget(self.cache_stats_label)

        self.cache_spinbox = QSpinBox(cache_ctrl)
        self.cache_spinbox.setRange(2, 64)
        self.cache_spinbox.setFixedWidth(74)
        self.cache_spinbox.valueChanged.connect(self._on_cache_spinbox_changed)
        cache_ctrl_lay.addWidget(self.cache_spinbox)

        self._add_setting_row(
            eng_layout,
            self._engine_rows,
            "LRU Cache Capacity",
            "Number of cached file bodies (2 to 64); resizes live from VFS snapshot",
            cache_ctrl,
            "lru cache capacity spinbox slots hits misses evictions memory",
        )

        state_ctrl = QWidget(self._engine_card)
        state_ctrl.setMinimumWidth(0)
        state_ctrl_lay = QHBoxLayout(state_ctrl)
        state_ctrl_lay.setContentsMargins(0, 0, 0, 0)
        state_ctrl_lay.setSpacing(10)

        self.state_path_label = _ElidedMetaLabel("In-Memory Ephemeral", state_ctrl)
        self.state_path_label.setObjectName("cardMeta")
        state_ctrl_lay.addWidget(self.state_path_label)

        self.reload_btn = QPushButton(
            make_icon("refresh", SIGMA_PALETTE["text_primary"], 14),
            " Reload Now",
            state_ctrl,
        )
        self.reload_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reload_btn.clicked.connect(self.reloadFromDiskRequested.emit)
        state_ctrl_lay.addWidget(self.reload_btn)

        self._add_setting_row(
            eng_layout,
            self._engine_rows,
            "Active State File Path",
            "Snapshot persistence file shared with the MiniFS CLI",
            state_ctrl,
            "state path file json reload ephemeral disk snapshot",
        )

        self.reset_vfs_btn = QPushButton(
            make_icon("trash", SIGMA_PALETTE["accent_danger"], 14),
            " Reset VFS...",
            self._engine_card,
        )
        self.reset_vfs_btn.setObjectName("dangerBtn")
        self.reset_vfs_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset_vfs_btn.clicked.connect(self.resetVfsRequested.emit)
        self._add_setting_row(
            eng_layout,
            self._engine_rows,
            "Reset Virtual Filesystem",
            "Clear all files, folders, symlinks, and path-bound favorites/tags (keeps preferences)",
            self.reset_vfs_btn,
            "reset vfs wipe clear danger filesystem",
        )

        layout.addWidget(self._engine_card)

        # Card 3: Keyboard Shortcuts
        self._shortcuts_card = self._make_card("KEYBOARD SHORTCUTS")
        sc_layout = self._shortcuts_card.layout()
        assert isinstance(sc_layout, QVBoxLayout)

        self.shortcuts_table = QTableWidget(len(_SHORTCUTS), 3, self._shortcuts_card)
        self.shortcuts_table.setObjectName("shortcutsTable")
        self.shortcuts_table.setHorizontalHeaderLabels(["COMMAND", "KEYBINDING", "SCOPE"])
        self.shortcuts_table.verticalHeader().setVisible(False)
        self.shortcuts_table.setShowGrid(False)
        self.shortcuts_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.shortcuts_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.shortcuts_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.shortcuts_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.shortcuts_table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        header = self.shortcuts_table.horizontalHeader()
        header.setFixedHeight(38)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.shortcuts_table.setColumnWidth(1, 260)

        for row_idx, (cmd, keys, scope) in enumerate(_SHORTCUTS):
            self.shortcuts_table.setItem(row_idx, 0, QTableWidgetItem(cmd))
            key_item = QTableWidgetItem(keys)
            key_item.setForeground(QColor(0, 0, 0, 0))
            self.shortcuts_table.setItem(row_idx, 1, key_item)

            pill_host = QWidget()
            pill_host.setStyleSheet("background-color: transparent;")
            pill_lay = QHBoxLayout(pill_host)
            pill_lay.setContentsMargins(6, 4, 6, 4)
            pill_lay.setSpacing(0)
            badge = QLabel(keys, pill_host)
            badge.setObjectName("shortcutBadge")
            pill_lay.addWidget(badge)
            pill_lay.addStretch(1)
            self.shortcuts_table.setCellWidget(row_idx, 1, pill_host)

            scope_item = QTableWidgetItem(scope)
            scope_item.setForeground(QColor(SIGMA_PALETTE["text_muted"]))
            self.shortcuts_table.setItem(row_idx, 2, scope_item)
            self.shortcuts_table.setRowHeight(row_idx, 38)

        self._update_shortcuts_table_height()
        sc_layout.addWidget(self.shortcuts_table)
        layout.addWidget(self._shortcuts_card)

        self.empty_hint_label = QLabel("No matching settings or shortcuts found.", self._content)
        self.empty_hint_label.setObjectName("pageSubtitle")
        self.empty_hint_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_hint_label.setVisible(False)
        layout.addWidget(self.empty_hint_label)

        layout.addStretch(1)
        self._scroll.setWidget(self._content)
        root.addWidget(self._scroll)

    def _make_card(self, title_text: str) -> QFrame:
        card = QFrame(self._content)
        card.setObjectName("settingsCard")
        card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(12)

        hdr = QLabel(title_text, card)
        hdr.setObjectName("sectionHeader")
        lay.addWidget(hdr)
        return card

    def _make_toggle(self, _text: str = "") -> QCheckBox:
        return _SigmaToggleSwitch()

    def _add_setting_row(
        self,
        parent_layout: QVBoxLayout,
        registry: list[_SettingRowEntry],
        label_text: str,
        description: str,
        control: QWidget,
        keywords: str,
    ) -> None:
        row = QWidget(parent_layout.parentWidget())
        row_lay = QHBoxLayout(row)
        row_lay.setContentsMargins(0, 4, 0, 4)
        row_lay.setSpacing(14)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(2)

        title_lbl = QLabel(label_text, row)
        title_lbl.setObjectName("cardTitle")
        text_col.addWidget(title_lbl)

        desc_lbl = QLabel(description, row)
        desc_lbl.setObjectName("pageSubtitle")
        desc_lbl.setWordWrap(True)
        text_col.addWidget(desc_lbl)

        row_lay.addLayout(text_col, 1)
        row_lay.addWidget(control, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        parent_layout.addWidget(row)
        blob = f"{label_text} {description} {keywords}".lower()
        registry.append(_SettingRowEntry(row_widget=row, search_blob=blob))

    def _emit_pref(self, key: str, value: object) -> None:
        if not self._suppress_signals:
            self.prefChanged.emit(key, value)

    def _on_view_mode_changed(self, _index: int) -> None:
        if self._suppress_signals:
            return
        data = self.view_mode_combo.currentData()
        if isinstance(data, str):
            self.prefChanged.emit("default_view_mode", data)

    def _on_grid_size_changed(self, _index: int) -> None:
        if self._suppress_signals:
            return
        data = self.grid_size_combo.currentData()
        if isinstance(data, str):
            self.prefChanged.emit("grid_card_size", data)

    def _on_banner_theme_changed(self, _index: int) -> None:
        if self._suppress_signals:
            return
        data = self.banner_theme_combo.currentData()
        if isinstance(data, str):
            self.prefChanged.emit("banner_theme", data)

    def _on_cache_spinbox_changed(self, value: int) -> None:
        if self._suppress_signals or value == self._last_synced_capacity:
            return
        self.cacheCapacityRequested.emit(value)

    def set_cache_capacity_silently(self, cap: int) -> None:
        """Update `cache_spinbox` programmatically without emitting `cacheCapacityRequested`."""
        clamped = max(2, min(64, int(cap)))
        self._suppress_signals = True
        self.cache_spinbox.blockSignals(True)
        try:
            self._last_synced_capacity = clamped
            self.cache_spinbox.setValue(clamped)
        finally:
            self.cache_spinbox.blockSignals(False)
            self._suppress_signals = False

    def sync_from_state(
        self,
        prefs: GuiPrefs,
        vfs_stats: dict[str, object],
        state_path: Path | None,
    ) -> None:
        """Synchronize all controls from `prefs`, live `vfs_stats`, and `state_path`."""
        self._suppress_signals = True
        controls = (
            self.view_mode_combo,
            self.grid_size_combo,
            self.show_info_check,
            self.show_nav_check,
            self.show_hidden_check,
            self.banner_theme_combo,
            self.auto_reload_check,
            self.cache_spinbox,
        )
        for ctrl in controls:
            ctrl.blockSignals(True)
        try:
            vm_idx = self.view_mode_combo.findData(prefs.default_view_mode)
            if vm_idx >= 0:
                self.view_mode_combo.setCurrentIndex(vm_idx)

            gs_idx = self.grid_size_combo.findData(prefs.grid_card_size)
            if gs_idx >= 0:
                self.grid_size_combo.setCurrentIndex(gs_idx)

            self.show_info_check.setChecked(prefs.show_info_panel)
            self.show_nav_check.setChecked(prefs.show_nav_panel)
            self.show_hidden_check.setChecked(prefs.show_hidden)
            self.auto_reload_check.setChecked(prefs.auto_reload)

            bt_idx = self.banner_theme_combo.findData(prefs.banner_theme)
            if bt_idx >= 0:
                self.banner_theme_combo.setCurrentIndex(bt_idx)

            active_cap = int(vfs_stats.get("cache_capacity", prefs.cache_capacity))
            clamped = max(2, min(64, active_cap))
            self._last_synced_capacity = clamped
            self.cache_spinbox.setValue(clamped)

            cache_size = int(vfs_stats.get("cache_size", 0))
            hits = int(vfs_stats.get("cache_hits", 0))
            misses = int(vfs_stats.get("cache_misses", 0))
            evictions = int(vfs_stats.get("cache_evictions", 0))
            hit_word = "hit" if hits == 1 else "hits"
            miss_word = "miss" if misses == 1 else "misses"
            evict_word = "eviction" if evictions == 1 else "evictions"
            self.cache_stats_label.setText(
                f"{cache_size}/{active_cap} slots · {hits} {hit_word} · "
                f"{misses} {miss_word} · {evictions} {evict_word}"
            )

            state_text = (
                str(state_path) if state_path is not None else "In-Memory Ephemeral"
            )
            self.state_path_label.setText(state_text)
            self.state_path_label.setToolTip(state_text)
            self.reload_btn.setEnabled(state_path is not None)
        finally:
            for ctrl in controls:
                ctrl.blockSignals(False)
            self._suppress_signals = False

    def filter_settings(self, query: str) -> None:
        """Filter setting rows, cards, and shortcuts table rows in real time."""
        needle = query.strip().lower()

        app_visible = 0
        for entry in self._appearance_rows:
            match = (not needle) or (needle in entry.search_blob)
            entry.row_widget.setVisible(match)
            if match:
                app_visible += 1
        self._appearance_card.setVisible(app_visible > 0)

        eng_visible = 0
        for entry in self._engine_rows:
            match = (not needle) or (needle in entry.search_blob)
            entry.row_widget.setVisible(match)
            if match:
                eng_visible += 1
        self._engine_card.setVisible(eng_visible > 0)

        sc_visible = 0
        for row_idx in range(self.shortcuts_table.rowCount()):
            cmd_item = self.shortcuts_table.item(row_idx, 0)
            key_item = self.shortcuts_table.item(row_idx, 1)
            scope_item = self.shortcuts_table.item(row_idx, 2)
            row_blob = " ".join(
                [
                    cmd_item.text() if cmd_item else "",
                    key_item.text() if key_item else "",
                    scope_item.text() if scope_item else "",
                ]
            ).lower()
            match = (not needle) or (needle in row_blob)
            self.shortcuts_table.setRowHidden(row_idx, not match)
            if match:
                sc_visible += 1
        self._shortcuts_card.setVisible(sc_visible > 0)
        self._update_shortcuts_table_height()

        any_visible = (app_visible + eng_visible + sc_visible) > 0
        self.empty_hint_label.setVisible(not any_visible)

    def _update_shortcuts_table_height(self) -> None:
        visible_rows = sum(
            1
            for r in range(self.shortcuts_table.rowCount())
            if not self.shortcuts_table.isRowHidden(r)
        )
        header_h = max(38, self.shortcuts_table.horizontalHeader().height())
        self.shortcuts_table.setFixedHeight(max(76, header_h + visible_rows * 38 + 6))
