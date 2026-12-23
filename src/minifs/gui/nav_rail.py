"""Slim 48px left vertical navigation rail for the MiniFS Sigma UI."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QFrame, QToolButton, QVBoxLayout, QWidget

from minifs.gui.icons import make_icon
from minifs.gui.styles import SIGMA_PALETTE


class NavRail(QWidget):
    """Fixed 48px left navigation rail matching Sigma File Manager v2."""

    pageSelected = Signal(str)
    rootJumpRequested = Signal()
    terminalRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("navRail")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(48)

        self._active_page = "home"

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 10)
        layout.setSpacing(6)

        self.logo_btn = QToolButton(self)
        self.logo_btn.setObjectName("railLogoBtn")
        self.logo_btn.setFixedSize(48, 48)
        self.logo_btn.setIcon(make_icon("sigma_logo", SIGMA_PALETTE["text_primary"], 22))
        self.logo_btn.setIconSize(QSize(22, 22))
        self.logo_btn.setToolTip("MiniFS Home (Alt+1)")
        self.logo_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.logo_btn.clicked.connect(lambda: self.pageSelected.emit("home"))
        layout.addWidget(self.logo_btn, 0, Qt.AlignmentFlag.AlignHCenter)

        layout.addSpacing(4)

        self.home_btn = self._make_rail_button("home", "Home (Alt+1)", "home")
        self.navigator_btn = self._make_rail_button("folder", "Navigator (Alt+2)", "navigator")
        self.dashboard_btn = self._make_rail_button("bookmark", "Dashboard (Alt+3)", "dashboard")
        self.settings_btn = self._make_rail_button("settings", "Settings (Alt+4)", "settings")

        self._page_buttons: dict[str, tuple[QToolButton, str]] = {
            "home": (self.home_btn, "home"),
            "navigator": (self.navigator_btn, "folder"),
            "dashboard": (self.dashboard_btn, "bookmark"),
            "settings": (self.settings_btn, "settings"),
        }

        for btn, _ in self._page_buttons.values():
            layout.addWidget(btn, 0, Qt.AlignmentFlag.AlignHCenter)

        layout.addStretch(1)

        sep = QFrame(self)
        sep.setObjectName("railSeparator")
        sep.setFixedSize(28, 1)
        layout.addWidget(sep, 0, Qt.AlignmentFlag.AlignHCenter)

        layout.addSpacing(2)

        self.root_btn = QToolButton(self)
        self.root_btn.setObjectName("railNavBtn")
        self.root_btn.setFixedSize(38, 38)
        self.root_btn.setIcon(make_icon("drive", SIGMA_PALETTE["text_muted"], 19))
        self.root_btn.setIconSize(QSize(19, 19))
        self.root_btn.setToolTip("Root Volume (/)")
        self.root_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.root_btn.clicked.connect(self.rootJumpRequested.emit)
        layout.addWidget(self.root_btn, 0, Qt.AlignmentFlag.AlignHCenter)

        self.terminal_btn = QToolButton(self)
        self.terminal_btn.setObjectName("railNavBtn")
        self.terminal_btn.setFixedSize(38, 38)
        self.terminal_btn.setIcon(make_icon("terminal", SIGMA_PALETTE["text_secondary"], 19))
        self.terminal_btn.setIconSize(QSize(19, 19))
        self.terminal_btn.setToolTip("Open MiniFS CLI Terminal (Ctrl+Shift+T)")
        self.terminal_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.terminal_btn.clicked.connect(self.terminalRequested.emit)
        layout.addWidget(self.terminal_btn, 0, Qt.AlignmentFlag.AlignHCenter)

        self.set_active_page("home")

    def _make_rail_button(self, icon_name: str, tooltip: str, page_id: str) -> QToolButton:
        btn = QToolButton(self)
        btn.setObjectName("railNavBtn")
        btn.setFixedSize(38, 38)
        btn.setProperty("data-page", page_id)
        btn.setProperty("active", "false")
        btn.setIcon(make_icon(icon_name, SIGMA_PALETTE["text_secondary"], 20))
        btn.setIconSize(QSize(20, 20))
        btn.setToolTip(tooltip)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(lambda _checked=False, pid=page_id: self.pageSelected.emit(pid))
        return btn

    def set_active_page(self, page_id: str) -> None:
        """Highlight the active navigation button via dynamic property and icon accent."""
        self._active_page = page_id
        for pid, (btn, icon_name) in self._page_buttons.items():
            is_active = pid == page_id
            btn.setProperty("active", "true" if is_active else "false")
            color = SIGMA_PALETTE["accent_blue"] if is_active else SIGMA_PALETTE["text_secondary"]
            btn.setIcon(make_icon(icon_name, color, 20))
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def active_page(self) -> str:
        return self._active_page
