"""Anchored Sigma popovers: StatusCenterPopover and TagPickerPopover."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from minifs.fs.vfs import VirtualFileSystem
from minifs.gui.icons import make_icon
from minifs.gui.state import DEFAULT_TAG_COLORS, GuiStateStore
from minifs.gui.styles import SIGMA_PALETTE
from minifs.gui.utils import format_bytes


def _color_dot_pixmap(hex_color: str, size: int = 10) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(hex_color))
    painter.drawEllipse(1, 1, size - 2, size - 2)
    painter.end()
    return pm


class StatusCenterPopover(QFrame):
    """Anchored 360px popup surfacing LIFO Undo stack and recent GUI operations."""

    undoRequested = Signal()
    clearCompletedRequested = Signal()
    dismissOperationRequested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup)
        self.setObjectName("statusCenterPopover")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(360)
        self.setMaximumHeight(440)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        # Header
        hdr_row = QHBoxLayout()
        hdr_row.setContentsMargins(0, 0, 0, 0)
        hdr = QLabel("STATUS CENTER", self)
        hdr.setObjectName("sectionHeader")
        hdr_row.addWidget(hdr)
        hdr_row.addStretch(1)

        self.clear_btn = QPushButton("Clear completed", self)
        self.clear_btn.setObjectName("stripActionBtn")
        self.clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_btn.clicked.connect(self.clearCompletedRequested.emit)
        hdr_row.addWidget(self.clear_btn)
        root.addLayout(hdr_row)

        # Section 1: UNDO STACK (LIFO)
        undo_card = QFrame(self)
        undo_card.setObjectName("settingsCard")
        undo_lay = QVBoxLayout(undo_card)
        undo_lay.setContentsMargins(10, 10, 10, 10)
        undo_lay.setSpacing(6)

        undo_hdr = QLabel("UNDO STACK (LIFO)", undo_card)
        undo_hdr.setObjectName("sectionHeader")
        undo_lay.addWidget(undo_hdr)

        self.undo_info_label = QLabel("Undo stack is empty", undo_card)
        self.undo_info_label.setObjectName("cardMeta")
        self.undo_info_label.setWordWrap(True)
        undo_lay.addWidget(self.undo_info_label)

        self.undo_btn = QPushButton(
            make_icon("undo", "#ffffff", 14),
            " Undo Restore (Ctrl+Shift+Z)",
            undo_card,
        )
        self.undo_btn.setObjectName("primaryBtn")
        self.undo_btn.setEnabled(False)
        self.undo_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.undo_btn.clicked.connect(self.undoRequested.emit)
        undo_lay.addWidget(self.undo_btn)

        root.addWidget(undo_card)

        # Section 2: RECENT OPERATIONS
        ops_hdr = QLabel("RECENT OPERATIONS", self)
        ops_hdr.setObjectName("sectionHeader")
        root.addWidget(ops_hdr)

        self._ops_scroll = QScrollArea(self)
        self._ops_scroll.setObjectName("popoverScrollArea")
        self._ops_scroll.setWidgetResizable(True)
        self._ops_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._ops_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._ops_scroll.setMaximumHeight(220)

        self._ops_container = QWidget(self._ops_scroll)
        self._ops_container.setObjectName("popoverScrollContent")
        self._ops_lay = QVBoxLayout(self._ops_container)
        self._ops_lay.setContentsMargins(0, 0, 0, 0)
        self._ops_lay.setSpacing(6)
        self._ops_scroll.setWidget(self._ops_container)

        root.addWidget(self._ops_scroll, 1)

        self._op_rows: list[QWidget] = []

    def op_row_count(self) -> int:
        return len(self._op_rows)

    def refresh(self, vfs: VirtualFileSystem, state: GuiStateStore) -> None:
        """Populate LIFO undo summary and chronological operations list."""
        undo_info = vfs.peek_undo()
        if undo_info is None:
            self.undo_info_label.setText("Undo stack is empty")
            self.undo_btn.setEnabled(False)
        else:
            count = int(undo_info["item_count"])  # type: ignore[arg-type]
            total_size = int(undo_info["total_size"])  # type: ignore[arg-type]
            noun = "item" if count == 1 else "items"
            self.undo_info_label.setText(
                f"{undo_info['path']} ({undo_info['type']}, "
                f"{count} {noun}, {format_bytes(total_size)})"
            )
            self.undo_btn.setEnabled(True)

        while self._ops_lay.count():
            item = self._ops_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self._op_rows.clear()

        ops = state.operations()
        self.clear_btn.setEnabled(len(ops) > 0)
        if not ops:
            empty = QLabel("No recent operations recorded.", self._ops_container)
            empty.setObjectName("pageSubtitle")
            self._ops_lay.addWidget(empty)
            self._ops_lay.addStretch(1)
            return

        for entry in reversed(ops):
            row = QFrame(self._ops_container)
            row.setObjectName("settingsCard")
            rlay = QHBoxLayout(row)
            rlay.setContentsMargins(8, 6, 6, 6)
            rlay.setSpacing(8)

            icon_lbl = QLabel(row)
            icon_name = "check" if entry.success else "alert"
            icon_color = (
                SIGMA_PALETTE["accent_teal"]
                if entry.success
                else SIGMA_PALETTE["accent_danger"]
            )
            icon_lbl.setPixmap(make_icon(icon_name, icon_color, 14).pixmap(14, 14))
            icon_lbl.setFixedSize(14, 14)
            rlay.addWidget(icon_lbl, 0, Qt.AlignmentFlag.AlignTop)

            text_col = QVBoxLayout()
            text_col.setContentsMargins(0, 0, 0, 0)
            text_col.setSpacing(1)

            title = QLabel(f"{entry.action} · {entry.target}", row)
            title.setObjectName("cardTitle")
            title.setWordWrap(True)
            text_col.addWidget(title)

            ts_str = datetime.fromtimestamp(entry.timestamp).strftime("%H:%M:%S")
            sub_str = f"{ts_str} · {entry.detail}" if entry.detail else ts_str
            sub = QLabel(sub_str, row)
            sub.setObjectName("cardMeta")
            sub.setWordWrap(True)
            text_col.addWidget(sub)

            rlay.addLayout(text_col, 1)

            dismiss_btn = QToolButton(row)
            dismiss_btn.setObjectName("tabCloseBtn")
            dismiss_btn.setFixedSize(20, 20)
            dismiss_btn.setIcon(make_icon("close", SIGMA_PALETTE["text_muted"], 11))
            dismiss_btn.setToolTip("Dismiss")
            dismiss_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            dismiss_btn.clicked.connect(
                lambda _checked=False, oid=entry.op_id: self.dismissOperationRequested.emit(oid)
            )
            rlay.addWidget(dismiss_btn, 0, Qt.AlignmentFlag.AlignTop)

            self._ops_lay.addWidget(row)
            self._op_rows.append(row)

        self._ops_lay.addStretch(1)

    def show_anchored_below(self, anchor: QWidget) -> None:
        """Position and show the popover neatly anchored beneath `anchor`."""
        self.adjustSize()
        global_bottom_right = anchor.mapToGlobal(QPoint(anchor.width(), anchor.height() + 4))
        target_x = global_bottom_right.x() - self.width()
        target_y = global_bottom_right.y()

        screen = QApplication.screenAt(global_bottom_right)
        if screen is not None:
            avail = screen.availableGeometry()
            target_x = max(avail.left() + 8, min(target_x, avail.right() - self.width() - 8))
            target_y = max(avail.top() + 8, min(target_y, avail.bottom() - self.height() - 8))

        self.move(target_x, target_y)
        self.show()
        self.raise_()


class TagPickerPopover(QFrame):
    """280px popup for searching, creating, and assigning colored tags to target paths."""

    tagToggled = Signal(list, str)
    tagCreated = Signal(str, str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup)
        self.setObjectName("tagPickerPopover")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(280)
        self.setMaximumHeight(380)

        self._target_paths: list[str] = []
        self._state: GuiStateStore | None = None
        self._selected_color: str = DEFAULT_TAG_COLORS[0]
        self._swatch_buttons: list[tuple[str, QToolButton]] = []
        self._tag_checks: dict[str, QCheckBox] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        hdr = QLabel("TAGS", self)
        hdr.setObjectName("sectionHeader")
        root.addWidget(hdr)

        self.search_input = QLineEdit(self)
        self.search_input.setPlaceholderText("Search or create tag...")
        self.search_input.textChanged.connect(self._rebuild_list)
        self.search_input.returnPressed.connect(self._on_return_pressed)
        root.addWidget(self.search_input)

        # Color swatch selector pills
        swatch_row = QHBoxLayout()
        swatch_row.setContentsMargins(0, 0, 0, 0)
        swatch_row.setSpacing(6)
        for color in DEFAULT_TAG_COLORS:
            btn = QToolButton(self)
            btn.setFixedSize(20, 20)
            btn.setIconSize(QSize(10, 10))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, c=color: self._select_color(c))
            swatch_row.addWidget(btn)
            self._swatch_buttons.append((color, btn))
        swatch_row.addStretch(1)
        root.addLayout(swatch_row)

        self.create_btn = QPushButton("Create tag", self)
        self.create_btn.setObjectName("primaryBtn")
        self.create_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.create_btn.setVisible(False)
        self.create_btn.clicked.connect(self._on_create_clicked)
        root.addWidget(self.create_btn)

        self._scroll = QScrollArea(self)
        self._scroll.setObjectName("popoverScrollArea")
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setMaximumHeight(210)

        self._list_box = QWidget(self._scroll)
        self._list_box.setObjectName("popoverScrollContent")
        self._list_lay = QVBoxLayout(self._list_box)
        self._list_lay.setContentsMargins(0, 2, 0, 2)
        self._list_lay.setSpacing(4)
        self._scroll.setWidget(self._list_box)
        root.addWidget(self._scroll, 1)

        self._select_color(DEFAULT_TAG_COLORS[0])

    def _select_color(self, hex_color: str) -> None:
        self._selected_color = hex_color
        for color, btn in self._swatch_buttons:
            is_sel = color == hex_color
            border = "#ffffff" if is_sel else SIGMA_PALETTE["border_subtle"]
            btn.setStyleSheet(
                f"background-color: {color}; border: 2px solid {border}; border-radius: 10px;"
            )
            btn.setIcon(
                make_icon("check", "#ffffff", 10)
                if is_sel
                else make_icon("check", color, 1)
            )

    def open_for_paths(
        self,
        paths: list[str],
        state: GuiStateStore,
        anchor_pos: QPoint,
    ) -> None:
        """Open the tag picker for `paths` anchored at `anchor_pos`."""
        self._target_paths = list(paths)
        self._state = state
        self.search_input.clear()
        self._rebuild_list()

        self.adjustSize()
        tx, ty = anchor_pos.x(), anchor_pos.y()
        screen = QApplication.screenAt(anchor_pos)
        if screen is not None:
            avail = screen.availableGeometry()
            tx = max(avail.left() + 8, min(tx, avail.right() - self.width() - 8))
            ty = max(avail.top() + 8, min(ty, avail.bottom() - self.height() - 8))
        self.move(tx, ty)
        self.show()
        self.raise_()
        self.search_input.setFocus()

    def refresh(self) -> None:
        self._rebuild_list()

    def tag_checkboxes(self) -> dict[str, QCheckBox]:
        return dict(self._tag_checks)

    def _rebuild_list(self) -> None:
        while self._list_lay.count():
            item = self._list_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self._tag_checks.clear()

        if self._state is None:
            return

        query = self.search_input.text().strip()
        needle = query.lower()
        all_tags = self._state.all_tags()

        exact_exists = query in all_tags
        if query and not exact_exists:
            self.create_btn.setText(f"Create '{query}'")
            self.create_btn.setVisible(True)
        else:
            self.create_btn.setVisible(False)

        matched_any = False
        for tag_name, tag_color in all_tags.items():
            if needle and needle not in tag_name.lower():
                continue
            matched_any = True

            row = QWidget(self._list_box)
            rlay = QHBoxLayout(row)
            rlay.setContentsMargins(2, 2, 2, 2)
            rlay.setSpacing(8)

            dot = QLabel(row)
            dot.setPixmap(_color_dot_pixmap(tag_color, 10))
            dot.setFixedSize(12, 12)
            rlay.addWidget(dot)

            chk = QCheckBox(tag_name, row)
            chk.setCursor(Qt.CursorShape.PointingHandCursor)

            assigned_count = sum(
                1 for p in self._target_paths if tag_name in self._state.tags_for_path(p)
            )
            if self._target_paths and assigned_count == len(self._target_paths):
                chk.setCheckState(Qt.CheckState.Checked)
            elif assigned_count > 0:
                chk.setTristate(True)
                chk.setCheckState(Qt.CheckState.PartiallyChecked)
            else:
                chk.setCheckState(Qt.CheckState.Unchecked)

            chk.clicked.connect(
                lambda _checked=False, t=tag_name: self.tagToggled.emit(
                    list(self._target_paths), t
                )
            )
            rlay.addWidget(chk, 1)
            self._list_lay.addWidget(row)
            self._tag_checks[tag_name] = chk

        if not matched_any and not query:
            empty = QLabel("Type above to create a tag", self._list_box)
            empty.setObjectName("pageSubtitle")
            self._list_lay.addWidget(empty)

        self._list_lay.addStretch(1)

        row_count = len(self._tag_checks) if matched_any else (1 if not query else 0)
        desired_h = min(210, max(32, row_count * 30 + 10)) if row_count > 0 else 8
        self._scroll.setFixedHeight(desired_h)
        self.adjustSize()

    def _on_create_clicked(self) -> None:
        name = self.search_input.text().strip()
        if not name:
            return
        self.search_input.clear()
        self.tagCreated.emit(name, self._selected_color)

    def _on_return_pressed(self) -> None:
        query = self.search_input.text().strip()
        if not query or self._state is None:
            return
        if query not in self._state.all_tags():
            self._on_create_clicked()
        else:
            self.tagToggled.emit(list(self._target_paths), query)
