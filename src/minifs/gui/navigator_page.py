"""Navigator page assembling NavigationPanel, Dual Split FileBrowserPanes, and Info slot."""

from __future__ import annotations

from typing import Literal

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from minifs.fs.vfs import VirtualFileSystem
from minifs.gui.file_browser_pane import FileBrowserPane
from minifs.gui.icons import make_icon
from minifs.gui.navigation_panel import NavigationPanel
from minifs.gui.state import ClipboardState, GuiStateStore
from minifs.gui.styles import SIGMA_PALETTE


class FloatingClipboardToolbar(QFrame):
    """Bottom-center floating clipboard bar surfaced when Copy or Cut items are staged."""

    pasteRequested = Signal()
    clearRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("floatingClipboardBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(46)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 5, 10, 5)
        layout.setSpacing(10)

        self.badge_label = QLabel("Copy · 0 items", self)
        self.badge_label.setObjectName("clipboardBadge")
        layout.addWidget(self.badge_label)

        self.paste_btn = QPushButton(
            make_icon("paste", "#ffffff", 14),
            " Paste here (Ctrl+V)",
            self,
        )
        self.paste_btn.setObjectName("primaryBtn")
        self.paste_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.paste_btn.clicked.connect(self.pasteRequested.emit)
        layout.addWidget(self.paste_btn)

        self.clear_btn = QPushButton(
            make_icon("close", SIGMA_PALETTE["text_secondary"], 12),
            " Clear (Esc)",
            self,
        )
        self.clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_btn.clicked.connect(self.clearRequested.emit)
        layout.addWidget(self.clear_btn)

        self.setVisible(False)

    def update_clipboard(self, clip: ClipboardState) -> None:
        has_items = clip.mode is not None and len(clip.paths) > 0
        if not has_items:
            self.setVisible(False)
            return

        verb = "Move" if clip.mode == "cut" else "Copy"
        count = len(clip.paths)
        noun = "item" if count == 1 else "items"
        self.badge_label.setText(f"{verb} · {count} {noun}")
        self.adjustSize()
        self.setVisible(True)
        self.raise_()


class NavigatorPage(QWidget):
    """3-region Navigator workspace: NavigationPanel | Split FileBrowserPanes | InfoPanel."""

    activeSideChanged = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("navigatorPage")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._active_side: Literal["left", "right"] = "left"
        self._split_enabled = False
        self._info_widget: QWidget | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.main_splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.main_splitter.setChildrenCollapsible(False)

        # 1. Left Navigation Panel
        self.nav_panel = NavigationPanel(self.main_splitter)
        self.main_splitter.addWidget(self.nav_panel)

        # 2. Center Split Canvas + Floating Clipboard Toolbar
        self._center_container = QWidget(self.main_splitter)
        self._center_container.setMinimumWidth(260)
        center_lay = QVBoxLayout(self._center_container)
        center_lay.setContentsMargins(0, 0, 0, 0)
        center_lay.setSpacing(0)

        self.pane_splitter = QSplitter(Qt.Orientation.Horizontal, self._center_container)
        self.pane_splitter.setChildrenCollapsible(False)

        self.left_pane = FileBrowserPane(pane_id="left", parent=self.pane_splitter)
        self.right_pane = FileBrowserPane(pane_id="right", parent=self.pane_splitter)
        self.right_pane.setVisible(False)

        self.left_pane.paneFocused.connect(lambda _pid: self.set_active_side("left"))
        self.right_pane.paneFocused.connect(lambda _pid: self.set_active_side("right"))

        self.pane_splitter.addWidget(self.left_pane)
        self.pane_splitter.addWidget(self.right_pane)
        self.pane_splitter.setStretchFactor(0, 1)
        self.pane_splitter.setStretchFactor(1, 1)

        center_lay.addWidget(self.pane_splitter, 1)
        self._center_container.installEventFilter(self)

        self.clipboard_bar = FloatingClipboardToolbar(self._center_container)

        self.main_splitter.addWidget(self._center_container)

        # 3. Right Info Panel Slot
        self._info_slot = QWidget(self.main_splitter)
        self._info_slot.setMinimumWidth(240)
        self._info_slot.setMaximumWidth(480)
        self._info_slot_lay = QVBoxLayout(self._info_slot)
        self._info_slot_lay.setContentsMargins(0, 0, 0, 0)
        self._info_slot_lay.setSpacing(0)
        self.main_splitter.addWidget(self._info_slot)

        self.main_splitter.setStretchFactor(0, 0)
        self.main_splitter.setStretchFactor(1, 1)
        self.main_splitter.setStretchFactor(2, 0)
        self.main_splitter.setSizes([264, 620, 310])

        root.addWidget(self.main_splitter, 1)
        self.set_active_side("left")

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._center_container and event.type() == QEvent.Type.Resize:
            self._position_clipboard_bar()
        return super().eventFilter(watched, event)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self._split_enabled:
            self._rebalance_for_split()
        self._position_clipboard_bar()

    def _rebalance_for_split(self) -> None:
        """Ensure dual split panes get maximum canvas space on narrow viewports."""
        total_w = self.main_splitter.width() or self.width()
        if total_w <= 0 or total_w >= 1160:
            return
        nav_w = 190 if self.nav_panel.isVisible() else 0
        info_w = 240 if self._info_slot.isVisible() else 0
        center_w = max(260, total_w - nav_w - info_w - 2)
        self.main_splitter.setSizes([nav_w, center_w, info_w])
        half = max(100, center_w // 2)
        self.pane_splitter.setSizes([half, max(100, center_w - half)])

    def _position_clipboard_bar(self) -> None:
        visible = self.clipboard_bar.isVisible()
        bottom_margin = 58 if visible else 0
        for pane in (self.left_pane, self.right_pane):
            pane.list_view.setViewportMargins(0, 0, 0, bottom_margin)
            pane.grid_view.setViewportMargins(0, 0, 0, bottom_margin)
        if not visible:
            return
        cw = self._center_container.width()
        ch = self._center_container.height()
        narrow = cw < 360
        self.clipboard_bar.paste_btn.setText(" Paste" if narrow else " Paste here (Ctrl+V)")
        self.clipboard_bar.clear_btn.setText(" Clear" if narrow else " Clear (Esc)")
        self.clipboard_bar.adjustSize()
        max_w = max(180, cw - 16)
        bw = min(self.clipboard_bar.sizeHint().width(), max_w)
        bh = self.clipboard_bar.height()
        x = max(8, (cw - bw) // 2)
        y = max(8, ch - bh - 50)
        self.clipboard_bar.setGeometry(x, y, bw, bh)
        self.clipboard_bar.raise_()

    def active_pane(self) -> FileBrowserPane:
        if self._split_enabled and self._active_side == "right":
            return self.right_pane
        return self.left_pane

    def active_side(self) -> Literal["left", "right"]:
        return self._active_side

    def set_active_side(self, side: Literal["left", "right"]) -> None:
        effective: Literal["left", "right"] = (
            side if (side == "right" and self._split_enabled) else "left"
        )
        changed = effective != self._active_side
        self._active_side = effective
        self.left_pane.set_active(effective == "left")
        self.right_pane.set_active(self._split_enabled and effective == "right")
        if changed:
            self.activeSideChanged.emit(effective)

    def set_nav_panel_visible(self, visible: bool) -> None:
        self.nav_panel.setVisible(visible)

    def set_info_panel_visible(self, visible: bool) -> None:
        self._info_slot.setVisible(visible)

    def set_split_enabled(self, enabled: bool) -> None:
        self._split_enabled = enabled
        self.right_pane.setVisible(enabled)
        if enabled:
            self._rebalance_for_split()
            total = max(200, self.pane_splitter.width())
            half = total // 2
            self.pane_splitter.setSizes([half, total - half])
        else:
            self.set_active_side("left")
        self.left_pane.set_active(self._active_side == "left")
        self.right_pane.set_active(enabled and self._active_side == "right")

    def set_info_panel_widget(self, panel: QWidget) -> None:
        """Plug InfoPanel cleanly into the right splitter slot."""
        while self._info_slot_lay.count():
            item = self._info_slot_lay.takeAt(0)
            old = item.widget()
            if old is not None and old is not panel:
                old.setParent(None)
        self._info_widget = panel
        self._info_slot_lay.addWidget(panel)

    def refresh(self, vfs: VirtualFileSystem, state: GuiStateStore) -> None:
        """Refresh active tab panes, navigation panel, and floating clipboard toolbar."""
        tab = state.active_tab()
        self.left_pane.set_pane_state(tab.left_pane)
        self.left_pane.refresh(vfs, state)

        if tab.split_enabled and tab.right_pane is not None:
            was_split = self._split_enabled
            if not was_split:
                self.set_split_enabled(True)
            else:
                self._split_enabled = True
                self.right_pane.setVisible(True)
            self.right_pane.set_pane_state(tab.right_pane)
            self.right_pane.refresh(vfs, state)
            self.set_active_side(tab.active_side)
        else:
            if self._split_enabled:
                self.set_split_enabled(False)
            else:
                self._split_enabled = False
                self.right_pane.setVisible(False)
                self.set_active_side("left")

        active_path = tab.active_pane().current_path
        self.nav_panel.refresh(vfs, state, active_path)

        self.clipboard_bar.update_clipboard(state.clipboard())
        self._position_clipboard_bar()
