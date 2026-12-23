"""Top 54px Sigma window toolbar integrating SigmaTabBar and shell utility controls."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QToolButton, QWidget

from minifs.gui.icons import make_icon
from minifs.gui.styles import SIGMA_PALETTE
from minifs.gui.tab_bar import SigmaTabBar


class WindowToolbar(QWidget):
    """Fixed 54px top chrome widget (not a QToolBar) housing tabs and utility triggers."""

    toggleNavPanelRequested = Signal()
    commandPaletteRequested = Signal()
    toggleSplitViewRequested = Signal()
    toggleInfoPanelRequested = Signal()
    statusCenterRequested = Signal()
    globalSearchRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("windowToolbar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(54)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 12, 6)
        layout.setSpacing(7)

        self.nav_toggle_btn = self._make_icon_btn(
            "sidebar_left",
            "Toggle Navigation Panel (Ctrl+B)",
        )
        self.nav_toggle_btn.clicked.connect(self.toggleNavPanelRequested.emit)
        layout.addWidget(self.nav_toggle_btn)

        self.cmd_palette_btn = self._make_icon_btn(
            "command",
            "Command Palette (Ctrl+Shift+P)",
        )
        self.cmd_palette_btn.clicked.connect(self.commandPaletteRequested.emit)
        layout.addWidget(self.cmd_palette_btn)

        self.tab_bar = SigmaTabBar(self)
        layout.addWidget(self.tab_bar, 1)

        self.split_btn = self._make_icon_btn(
            "split_view",
            "Toggle Split View (Ctrl+Shift+S)",
        )
        self.split_btn.clicked.connect(self.toggleSplitViewRequested.emit)
        layout.addWidget(self.split_btn)

        self.info_btn = self._make_icon_btn(
            "sidebar_right",
            "Toggle Info Panel (Ctrl+I)",
        )
        self.info_btn.clicked.connect(self.toggleInfoPanelRequested.emit)
        layout.addWidget(self.info_btn)

        self.status_btn = QPushButton(self)
        self.status_btn.setObjectName("toolbarStatusBtn")
        self.status_btn.setFixedHeight(36)
        self.status_btn.setToolTip("Status Center")
        self.status_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.status_btn.clicked.connect(self.statusCenterRequested.emit)

        self._status_layout = QHBoxLayout(self.status_btn)
        self._status_layout.setContentsMargins(9, 2, 9, 2)
        self._status_layout.setSpacing(7)

        self._status_icon_lbl = QLabel(self.status_btn)
        self._status_icon_lbl.setPixmap(
            make_icon("pulse", SIGMA_PALETTE["text_secondary"], 16).pixmap(16, 16)
        )
        self._status_icon_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._status_layout.addWidget(self._status_icon_lbl)

        self.status_badge = QLabel("0", self.status_btn)
        self.status_badge.setObjectName("statusBadge")
        self.status_badge.setProperty("error", "false")
        self.status_badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._status_layout.addWidget(self.status_badge)

        self.status_btn.setFixedWidth(68)
        layout.addWidget(self.status_btn)

        self.search_btn = self._make_icon_btn(
            "search",
            "Global Search (Ctrl+K)",
        )
        self.search_btn.clicked.connect(self.globalSearchRequested.emit)
        layout.addWidget(self.search_btn)

        self.set_panel_states(nav_open=True, split_on=False, info_open=True)
        self.set_status_count(0, has_error=False)

    def _make_icon_btn(self, icon_name: str, tooltip: str) -> QToolButton:
        btn = QToolButton(self)
        btn.setObjectName("toolbarIconBtn")
        btn.setFixedSize(36, 36)
        btn.setProperty("active", "false")
        btn.setIcon(make_icon(icon_name, SIGMA_PALETTE["text_secondary"], 18))
        btn.setIconSize(QSize(18, 18))
        btn.setToolTip(tooltip)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        return btn

    def _apply_toggle_visual(self, btn: QToolButton, icon_name: str, active: bool) -> None:
        btn.setProperty("active", "true" if active else "false")
        color = SIGMA_PALETTE["accent_blue"] if active else SIGMA_PALETTE["text_secondary"]
        btn.setIcon(make_icon(icon_name, color, 18))
        btn.style().unpolish(btn)
        btn.style().polish(btn)

    def set_panel_states(self, nav_open: bool, split_on: bool, info_open: bool) -> None:
        """Update active visual state on Nav, Split, and Info toggle buttons."""
        self._apply_toggle_visual(self.nav_toggle_btn, "sidebar_left", nav_open)
        self._apply_toggle_visual(self.split_btn, "split_view", split_on)
        self._apply_toggle_visual(self.info_btn, "sidebar_right", info_open)

    def set_status_count(self, count: int, has_error: bool = False) -> None:
        """Update Status Center badge count and error indicator."""
        clamped = max(0, count)
        self.status_badge.setText(str(clamped))
        self.status_badge.setProperty("error", "true" if has_error else "false")
        self.status_badge.style().unpolish(self.status_badge)
        self.status_badge.style().polish(self.status_badge)
        self.status_badge.adjustSize()
        needed_w = max(68, self._status_layout.sizeHint().width() + 8)
        self.status_btn.setFixedWidth(needed_w)
