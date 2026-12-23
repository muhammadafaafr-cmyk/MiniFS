"""Sigma File Manager tab bar supporting single and split-view (`A ◇ B`) tabs."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtGui import QMouseEvent, QPainter, QPaintEvent, QWheelEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QWidget,
)

from minifs.gui.icons import make_icon
from minifs.gui.state import TabState
from minifs.gui.styles import SIGMA_PALETTE


class _ElidedTabLabel(QLabel):
    """QLabel painting elided text without mutating layout geometry during resize."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__("", parent)
        self._full_text = text
        self.setMinimumWidth(16)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def set_full_text(self, text: str) -> None:
        self._full_text = text
        self.updateGeometry()
        self.update()

    def full_text(self) -> str:
        return self._full_text

    def text(self) -> str:  # type: ignore[override]
        return self._full_text

    def sizeHint(self) -> QSize:
        fm = self.fontMetrics()
        w = min(150, max(24, fm.horizontalAdvance(self._full_text) + 4))
        return QSize(w, max(18, fm.height()))

    def minimumSizeHint(self) -> QSize:
        return QSize(16, max(18, self.fontMetrics().height()))

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        painter = QPainter(self)
        painter.setFont(self.font())
        painter.setPen(self.palette().color(self.foregroundRole()))
        avail = max(8, self.width())
        elided = self.fontMetrics().elidedText(
            self._full_text,
            Qt.TextElideMode.ElideRight,
            avail,
        )
        painter.drawText(
            self.rect(),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            elided,
        )
        painter.end()


class SigmaTabButton(QFrame):
    """Individual 32px Sigma tab pill with 2px active accent bar, icon, label, and close."""

    clicked = Signal(int)
    closeRequested = Signal(int)
    middleClicked = Signal(int)
    contextRequested = Signal(int, QPoint)

    def __init__(
        self,
        index: int,
        tab: TabState,
        active: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("sigmaTab")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(36)
        self.setMinimumWidth(104)
        self.setMaximumWidth(240)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._index = index
        self._active = active
        self._full_label = tab.tab_label()

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 2, 6, 2)
        layout.setSpacing(7)

        self._icon_name = "split_view" if tab.split_enabled else "folder"
        icon_color = SIGMA_PALETTE["accent_blue"] if active else SIGMA_PALETTE["text_muted"]
        self.icon_label = QLabel(self)
        self.icon_label.setPixmap(make_icon(self._icon_name, icon_color, 16).pixmap(16, 16))
        self.icon_label.setFixedSize(16, 16)
        layout.addWidget(self.icon_label)

        self.label = _ElidedTabLabel(self._full_label, self)
        self.label.setObjectName("sigmaTabLabel")
        layout.addWidget(self.label, 1)

        self.close_btn = QToolButton(self)
        self.close_btn.setObjectName("tabCloseBtn")
        self.close_btn.setFixedSize(20, 20)
        self.close_btn.setIcon(make_icon("close", SIGMA_PALETTE["text_muted"], 12))
        self.close_btn.setIconSize(QSize(12, 12))
        self.close_btn.setToolTip("Close Tab")
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.clicked.connect(lambda: self.closeRequested.emit(self._index))
        layout.addWidget(self.close_btn)

        if tab.split_enabled and tab.right_pane is not None:
            self.setToolTip(
                f"{tab.left_pane.current_path} | {tab.right_pane.current_path}"
            )
        else:
            self.setToolTip(tab.left_pane.current_path)

        self.set_active(active)

    def label_text(self) -> str:
        return self._full_label

    def set_active(self, active: bool) -> None:
        self._active = active
        self.setProperty("active", "true" if active else "false")
        icon_color = SIGMA_PALETTE["accent_blue"] if active else SIGMA_PALETTE["text_muted"]
        self.icon_label.setPixmap(make_icon(self._icon_name, icon_color, 16).pixmap(16, 16))
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self._index)
            event.accept()
            return
        if event.button() == Qt.MouseButton.MiddleButton:
            self.middleClicked.emit(self._index)
            event.accept()
            return
        if event.button() == Qt.MouseButton.RightButton:
            self.contextRequested.emit(self._index, event.globalPosition().toPoint())
            event.accept()
            return
        super().mousePressEvent(event)


class _HorizontalTabScrollArea(QScrollArea):
    """QScrollArea converting vertical wheel gestures into smooth horizontal tab scrolling."""

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y() or event.angleDelta().x()
        if delta != 0:
            hbar = self.horizontalScrollBar()
            hbar.setValue(hbar.value() - delta // 2)
            event.accept()
            return
        super().wheelEvent(event)


class SigmaTabBar(QWidget):
    """Horizontally scrollable Sigma tab strip with inline `+` button and context menu."""

    tabSelected = Signal(int)
    tabClosed = Signal(int)
    newTabRequested = Signal()
    duplicateTabRequested = Signal(int)
    toggleSplitRequested = Signal(int)
    closeOthersRequested = Signal(int)
    closeRightRequested = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("sigmaTabBar")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(0)
        self.setFixedHeight(42)

        self._tab_buttons: list[SigmaTabButton] = []
        self._tabs_snapshot: list[TabState] = []

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._scroll = _HorizontalTabScrollArea(self)
        self._scroll.setObjectName("tabScrollArea")
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setMinimumWidth(0)
        self._scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self._container = QWidget(self._scroll)
        self._container.setObjectName("tabScrollContent")
        self._layout = QHBoxLayout(self._container)
        self._layout.setContentsMargins(0, 3, 0, 3)
        self._layout.setSpacing(6)

        self.new_tab_btn = QToolButton(self._container)
        self.new_tab_btn.setObjectName("newTabBtn")
        self.new_tab_btn.setFixedSize(32, 32)
        self.new_tab_btn.setIcon(make_icon("plus", SIGMA_PALETTE["text_secondary"], 16))
        self.new_tab_btn.setIconSize(QSize(16, 16))
        self.new_tab_btn.setToolTip("New Tab")
        self.new_tab_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_tab_btn.clicked.connect(self.newTabRequested.emit)

        self._layout.addWidget(self.new_tab_btn)
        self._layout.addStretch(1)

        self._scroll.setWidget(self._container)
        root.addWidget(self._scroll, 1)

    def set_tabs(self, tabs: list[TabState], active_index: int) -> None:
        """Rebuild tab pills from `tabs` while keeping overflow scrollable without widening."""
        self._tabs_snapshot = list(tabs)
        self._layout.removeWidget(self.new_tab_btn)

        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None and widget is not self.new_tab_btn:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

        self._tab_buttons.clear()

        for idx, tab in enumerate(tabs):
            btn = SigmaTabButton(
                index=idx,
                tab=tab,
                active=(idx == active_index),
                parent=self._container,
            )
            btn.clicked.connect(self.tabSelected.emit)
            btn.closeRequested.connect(self.tabClosed.emit)
            btn.middleClicked.connect(self.tabClosed.emit)
            btn.contextRequested.connect(self._open_tab_context_menu)
            self._layout.addWidget(btn)
            self._tab_buttons.append(btn)

        self._layout.addWidget(self.new_tab_btn)
        self._layout.addStretch(1)

        self._layout.activate()
        vp = self._scroll.viewport()
        target_w = max(vp.width(), self._container.minimumSizeHint().width())
        target_h = max(32, vp.height())
        self._container.resize(target_w, target_h)

        if 0 <= active_index < len(self._tab_buttons):
            self._scroll.ensureWidgetVisible(self._tab_buttons[active_index], 24, 0)

    def tab_labels(self) -> list[str]:
        return [btn.label_text() for btn in self._tab_buttons]

    def tab_buttons(self) -> list[SigmaTabButton]:
        return list(self._tab_buttons)

    def _open_tab_context_menu(self, index: int, global_pos: QPoint) -> None:
        menu = QMenu(self)
        dup_act = menu.addAction("Duplicate Tab")
        split_act = menu.addAction("Toggle Split View")
        menu.addSeparator()
        close_others_act = menu.addAction("Close Other Tabs")
        close_right_act = menu.addAction("Close Tabs to Right")

        total = len(self._tab_buttons)
        close_others_act.setEnabled(total > 1)
        close_right_act.setEnabled(index < total - 1)

        chosen = menu.exec(global_pos)
        if chosen is dup_act:
            self.duplicateTabRequested.emit(index)
        elif chosen is split_act:
            self.toggleSplitRequested.emit(index)
        elif chosen is close_others_act:
            self.closeOthersRequested.emit(index)
        elif chosen is close_right_act:
            self.closeRightRequested.emit(index)
