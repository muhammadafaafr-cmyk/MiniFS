"""Resizable Sigma right Info Panel with inline editor, dirty guard, telemetry, and tags."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import PurePosixPath

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLayoutItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTextBrowser,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from minifs.fs.errors import MiniFSError
from minifs.fs.inode import InodeType
from minifs.fs.vfs import VirtualFileSystem
from minifs.gui.icons import icon_name_for_path, make_badge_pixmap, make_icon
from minifs.gui.state import GuiStateStore
from minifs.gui.styles import SIGMA_PALETTE
from minifs.gui.syntax import MiniFSSyntaxHighlighter
from minifs.gui.utils import (
    compute_dir_stats,
    format_bytes,
    format_modified,
    normalize_gui_path,
    resolve_symlink_status,
)


class _FlowLayout(QLayout):
    """Minimal wrapping flow layout so tag chips wrap neatly inside narrow InfoPanels."""

    def __init__(self, parent: QWidget | None = None, spacing: int = 6) -> None:
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self._spacing = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item: QLayoutItem) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int) -> QLayoutItem | None:
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        size += QSize(m.left() + m.right(), m.top() + m.bottom())
        return size

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        m = self.contentsMargins()
        eff = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x = eff.x()
        y = eff.y()
        line_h = 0

        for item in self._items:
            hint = item.sizeHint()
            next_x = x + hint.width() + self._spacing
            if next_x - self._spacing > eff.right() and line_h > 0:
                x = eff.x()
                y += line_h + self._spacing
                next_x = x + hint.width() + self._spacing
                line_h = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x = next_x
            line_h = max(line_h, hint.height())

        return y + line_h - rect.y() + m.bottom()


class InfoPanel(QWidget):
    """Right resizable inspector with inline editor, dirty protection, LRU/Inode rows, and tags."""

    saveRequested = Signal()
    revertRequested = Signal()
    quickViewRequested = Signal(str)
    favoriteToggled = Signal(str)
    tagPickerRequested = Signal(str, QPoint)
    terminalRequested = Signal(str)
    dirtyChanged = Signal(bool)
    multiFavoriteRequested = Signal(list)
    multiTagRequested = Signal(list, QPoint)
    multiCopyRequested = Signal(list)
    multiDeleteRequested = Signal(list)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("infoPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setMinimumWidth(240)
        self.setMaximumWidth(480)
        self.resize(310, 640)

        self._open_file_path: str | None = None
        self._displayed_path: str | None = None
        self._multi_paths: list[str] = []
        self._terminal_target: str | None = None
        self._original_content: str = ""
        self._dirty: bool = False
        self._suppress_signal: bool = False
        self._is_markdown_file: bool = False

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        self.splitter = QSplitter(Qt.Orientation.Vertical, self)
        self.splitter.setChildrenCollapsible(False)

        # 1. Top Preview / Inline Editor Card
        self.preview_frame = QFrame(self.splitter)
        self.preview_frame.setObjectName("previewFrame")
        self.preview_frame.setMinimumHeight(230)
        pf_lay = QVBoxLayout(self.preview_frame)
        pf_lay.setContentsMargins(8, 8, 8, 8)
        pf_lay.setSpacing(6)

        mini_bar = QHBoxLayout()
        mini_bar.setContentsMargins(2, 0, 2, 0)
        mini_bar.setSpacing(6)

        self.dirty_badge = QLabel("Unsaved", self.preview_frame)
        self.dirty_badge.setObjectName("dirtyBadge")
        self.dirty_badge.setVisible(False)
        mini_bar.addWidget(self.dirty_badge)

        self.preview_mode_btn = QPushButton("Preview", self.preview_frame)
        self.preview_mode_btn.setObjectName("infoPreviewModeBtn")
        self.preview_mode_btn.setCheckable(True)
        self.preview_mode_btn.setToolTip("Toggle Rendered Markdown Preview")
        self.preview_mode_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.preview_mode_btn.setVisible(False)
        self.preview_mode_btn.toggled.connect(self._on_markdown_preview_toggled)
        mini_bar.addWidget(self.preview_mode_btn)

        mini_bar.addStretch(1)

        self.revert_btn = QPushButton("Revert", self.preview_frame)
        self.revert_btn.setEnabled(False)
        self.revert_btn.setVisible(False)
        self.revert_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.revert_btn.clicked.connect(self.revert)
        mini_bar.addWidget(self.revert_btn)

        self.save_btn = QPushButton("Save", self.preview_frame)
        self.save_btn.setObjectName("primaryBtn")
        self.save_btn.setToolTip("Save File (Ctrl+S)")
        self.save_btn.setEnabled(False)
        self.save_btn.setVisible(False)
        self.save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_btn.clicked.connect(self.saveRequested.emit)
        mini_bar.addWidget(self.save_btn)

        self.expand_btn = QToolButton(self.preview_frame)
        self.expand_btn.setObjectName("paneNavBtn")
        self.expand_btn.setFixedSize(28, 28)
        self.expand_btn.setIcon(make_icon("expand", SIGMA_PALETTE["text_secondary"], 15))
        self.expand_btn.setToolTip("Open Quick View (Space)")
        self.expand_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.expand_btn.clicked.connect(self._emit_quick_view)
        mini_bar.addWidget(self.expand_btn)

        pf_lay.addLayout(mini_bar)

        self.preview_stack = QStackedWidget(self.preview_frame)

        self.editor = QPlainTextEdit(self.preview_frame)
        self.editor.setObjectName("infoEditor")
        self.editor.setPlaceholderText("File is empty. Type here and press Ctrl+S to save.")
        self.editor.textChanged.connect(self._on_editor_text_changed)
        self._highlighter = MiniFSSyntaxHighlighter(self.editor.document())
        self.preview_stack.addWidget(self.editor)

        self.markdown_preview = QTextBrowser(self.preview_frame)
        self.markdown_preview.setObjectName("infoMarkdownPreview")
        self.markdown_preview.setOpenExternalLinks(False)
        self.preview_stack.addWidget(self.markdown_preview)

        self._placeholder_box = QWidget(self.preview_frame)
        ph_lay = QVBoxLayout(self._placeholder_box)
        ph_lay.setContentsMargins(10, 10, 10, 10)
        ph_lay.setSpacing(10)
        ph_lay.addStretch(1)

        self.preview_placeholder = QLabel("Select an item to preview", self._placeholder_box)
        self.preview_placeholder.setObjectName("previewPlaceholder")
        self.preview_placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_placeholder.setWordWrap(True)
        ph_lay.addWidget(self.preview_placeholder)

        self.terminal_btn = QPushButton(
            make_icon("terminal", SIGMA_PALETTE["text_primary"], 14),
            " Open in Terminal",
            self._placeholder_box,
        )
        self.terminal_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.terminal_btn.setVisible(False)
        self.terminal_btn.clicked.connect(self._emit_terminal)
        ph_lay.addWidget(self.terminal_btn, 0, Qt.AlignmentFlag.AlignHCenter)

        ph_lay.addStretch(1)
        self.preview_stack.addWidget(self._placeholder_box)

        # Multi-selection summary page
        self._multi_box = QWidget(self.preview_frame)
        ms_lay = QVBoxLayout(self._multi_box)
        ms_lay.setContentsMargins(12, 12, 12, 12)
        ms_lay.setSpacing(10)
        ms_lay.addStretch(1)

        self._multi_icon_lbl = QLabel(self._multi_box)
        self._multi_icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._multi_icon_lbl.setPixmap(
            make_badge_pixmap("folder", SIGMA_PALETTE["accent_blue"], box_size=46, icon_size=22)
        )
        ms_lay.addWidget(self._multi_icon_lbl, 0, Qt.AlignmentFlag.AlignHCenter)

        self.multi_summary_label = QLabel("0 items selected", self._multi_box)
        self.multi_summary_label.setObjectName("emptyStateTitle")
        self.multi_summary_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ms_lay.addWidget(self.multi_summary_label)

        self.multi_detail_label = QLabel("", self._multi_box)
        self.multi_detail_label.setObjectName("cardMeta")
        self.multi_detail_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.multi_detail_label.setWordWrap(True)
        ms_lay.addWidget(self.multi_detail_label)

        multi_row_a = QHBoxLayout()
        multi_row_a.setSpacing(6)
        multi_row_a.addStretch(1)

        self.multi_tag_btn = QPushButton("Tag All", self._multi_box)
        self.multi_tag_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.multi_tag_btn.clicked.connect(self._emit_multi_tag)
        multi_row_a.addWidget(self.multi_tag_btn)

        self.multi_fav_btn = QPushButton("Favorite", self._multi_box)
        self.multi_fav_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.multi_fav_btn.clicked.connect(
            lambda: self.multiFavoriteRequested.emit(list(self._multi_paths))
        )
        multi_row_a.addWidget(self.multi_fav_btn)
        multi_row_a.addStretch(1)
        ms_lay.addLayout(multi_row_a)

        multi_row_b = QHBoxLayout()
        multi_row_b.setSpacing(6)
        multi_row_b.addStretch(1)

        self.multi_copy_btn = QPushButton("Copy", self._multi_box)
        self.multi_copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.multi_copy_btn.clicked.connect(
            lambda: self.multiCopyRequested.emit(list(self._multi_paths))
        )
        multi_row_b.addWidget(self.multi_copy_btn)

        self.multi_del_btn = QPushButton("Delete", self._multi_box)
        self.multi_del_btn.setObjectName("dangerBtn")
        self.multi_del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.multi_del_btn.clicked.connect(
            lambda: self.multiDeleteRequested.emit(list(self._multi_paths))
        )
        multi_row_b.addWidget(self.multi_del_btn)
        multi_row_b.addStretch(1)
        ms_lay.addLayout(multi_row_b)

        ms_lay.addStretch(1)
        self.preview_stack.addWidget(self._multi_box)

        pf_lay.addWidget(self.preview_stack, 1)

        self.editor_stats_label = QLabel("", self.preview_frame)
        self.editor_stats_label.setObjectName("cardMeta")
        self.editor_stats_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self.editor_stats_label.setVisible(False)
        pf_lay.addWidget(self.editor_stats_label)

        self.splitter.addWidget(self.preview_frame)

        # 2. Title Strip + Scrollable Metadata Container
        meta_panel = QWidget(self.splitter)
        mp_lay = QVBoxLayout(meta_panel)
        mp_lay.setContentsMargins(2, 6, 2, 0)
        mp_lay.setSpacing(8)

        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(8)

        self.type_icon_lbl = QLabel(meta_panel)
        self.type_icon_lbl.setFixedSize(22, 22)
        self.type_icon_lbl.setPixmap(
            make_icon("file", SIGMA_PALETTE["text_muted"], 20).pixmap(20, 20)
        )
        title_row.addWidget(self.type_icon_lbl)

        self.title_label = QLabel("No selection", meta_panel)
        self.title_label.setObjectName("infoTitle")
        self.title_label.setWordWrap(True)
        title_row.addWidget(self.title_label, 1)

        self.favorite_btn = QToolButton(meta_panel)
        self.favorite_btn.setObjectName("paneNavBtn")
        self.favorite_btn.setFixedSize(26, 26)
        self.favorite_btn.setIcon(make_icon("star", SIGMA_PALETTE["text_muted"], 15))
        self.favorite_btn.setToolTip("Toggle Favorite")
        self.favorite_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.favorite_btn.clicked.connect(self._emit_favorite)
        title_row.addWidget(self.favorite_btn)

        # Keep quick_view_btn attribute aliased to expand_btn (no duplicate icon button)
        self.quick_view_btn = self.expand_btn

        mp_lay.addLayout(title_row)

        scroll = QScrollArea(meta_panel)
        scroll.setObjectName("railScrollArea")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        scroll_content = QWidget(scroll)
        scroll_content.setObjectName("railScrollContent")
        scroll_lay = QVBoxLayout(scroll_content)
        scroll_lay.setContentsMargins(0, 4, 0, 8)
        scroll_lay.setSpacing(10)

        self.size_val = self._add_meta_row(scroll_lay, "SIZE")
        self.type_val = self._add_meta_row(scroll_lay, "TYPE")
        self.inode_val = self._add_meta_row(scroll_lay, "INODE")

        # Clickable PATH row
        path_box = QWidget(scroll_content)
        path_lay = QVBoxLayout(path_box)
        path_lay.setContentsMargins(0, 0, 0, 0)
        path_lay.setSpacing(2)
        path_key = QLabel("PATH", path_box)
        path_key.setObjectName("metaKey")
        path_lay.addWidget(path_key)
        self.path_btn = QPushButton("—", path_box)
        self.path_btn.setObjectName("stripActionBtn")
        self.path_btn.setMinimumWidth(0)
        self.path_btn.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.path_btn.setStyleSheet(
            "text-align: left; padding: 2px 4px; font-family: 'JetBrains Mono', monospace;"
        )
        self.path_btn.setToolTip("Click to copy full path")
        self.path_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.path_btn.clicked.connect(self._copy_path_to_clipboard)
        path_lay.addWidget(self.path_btn)
        scroll_lay.addWidget(path_box)

        self.items_row, self.items_val = self._add_meta_row_pair(scroll_lay, "ITEMS")
        self.items_row.setVisible(False)

        self.modified_val = self._add_meta_row(scroll_lay, "MODIFIED")
        self.lru_val = self._add_meta_row(scroll_lay, "LRU CACHE")

        self.link_target_row, self.link_target_val = self._add_meta_row_pair(
            scroll_lay, "LINK TARGET"
        )
        self.link_target_row.setVisible(False)

        self.link_status_row, self.link_status_val = self._add_meta_row_pair(
            scroll_lay, "LINK STATUS"
        )
        self.link_status_row.setVisible(False)

        # Tags section
        tags_section = QWidget(scroll_content)
        tags_sec_lay = QVBoxLayout(tags_section)
        tags_sec_lay.setContentsMargins(0, 2, 0, 0)
        tags_sec_lay.setSpacing(6)

        tags_hdr_row = QHBoxLayout()
        tags_hdr_row.setContentsMargins(0, 0, 0, 0)
        tags_key = QLabel("TAGS", tags_section)
        tags_key.setObjectName("metaKey")
        tags_hdr_row.addWidget(tags_key)
        tags_hdr_row.addStretch(1)

        self.add_tag_btn = QPushButton("+ Add tag", tags_section)
        self.add_tag_btn.setObjectName("stripActionBtn")
        self.add_tag_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_tag_btn.clicked.connect(self._emit_tag_picker)
        tags_hdr_row.addWidget(self.add_tag_btn)
        tags_sec_lay.addLayout(tags_hdr_row)

        self._tags_flow_box = QWidget(tags_section)
        self._tags_flow_lay = _FlowLayout(self._tags_flow_box, spacing=6)
        tags_sec_lay.addWidget(self._tags_flow_box)

        scroll_lay.addWidget(tags_section)
        scroll_lay.addStretch(1)
        scroll.setWidget(scroll_content)
        mp_lay.addWidget(scroll, 1)

        self.splitter.addWidget(meta_panel)
        self.splitter.setSizes([260, 380])
        root.addWidget(self.splitter, 1)

        self.show_empty()

    def _add_meta_row(self, parent_layout: QVBoxLayout, key: str) -> QLabel:
        _, val_lbl = self._add_meta_row_pair(parent_layout, key)
        return val_lbl

    def _add_meta_row_pair(
        self, parent_layout: QVBoxLayout, key: str
    ) -> tuple[QWidget, QLabel]:
        box = QWidget(parent_layout.parentWidget())
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)

        key_lbl = QLabel(key, box)
        key_lbl.setObjectName("metaKey")
        lay.addWidget(key_lbl)

        val_lbl = QLabel("—", box)
        val_lbl.setObjectName("metaValue")
        val_lbl.setWordWrap(True)
        val_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        val_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        lay.addWidget(val_lbl)

        parent_layout.addWidget(box)
        return box, val_lbl

    def is_dirty(self) -> bool:
        return self._dirty

    def open_file_path(self) -> str | None:
        return self._open_file_path

    def displayed_path(self) -> str | None:
        return self._displayed_path

    def current_text(self) -> str:
        return self.editor.toPlainText()

    def _set_dirty(self, dirty: bool) -> None:
        self.preview_frame.setProperty("dirty", "true" if dirty else "false")
        self.preview_frame.style().unpolish(self.preview_frame)
        self.preview_frame.style().polish(self.preview_frame)
        if self._dirty == dirty:
            self.dirty_badge.setVisible(dirty)
            self.save_btn.setEnabled(dirty and self._open_file_path is not None)
            self.revert_btn.setEnabled(dirty and self._open_file_path is not None)
            return
        self._dirty = dirty
        self.dirty_badge.setVisible(dirty)
        self.save_btn.setEnabled(dirty and self._open_file_path is not None)
        self.revert_btn.setEnabled(dirty and self._open_file_path is not None)
        self.dirtyChanged.emit(dirty)

    def _update_editor_stats(self) -> None:
        if self._open_file_path is None:
            self.editor_stats_label.setVisible(False)
            return
        text = self.editor.toPlainText()
        line_count = text.count("\n") + 1 if text else 0
        byte_count = len(text.encode("utf-8"))
        line_word = "line" if line_count == 1 else "lines"
        self.editor_stats_label.setText(f"{line_count} {line_word} · {format_bytes(byte_count)}")
        self.editor_stats_label.setVisible(True)

    def _on_editor_text_changed(self) -> None:
        if self._open_file_path is not None:
            self._update_editor_stats()
            if self._is_markdown_file and self.preview_mode_btn.isChecked():
                self.markdown_preview.setMarkdown(self.editor.toPlainText())
        if self._suppress_signal or self._open_file_path is None:
            return
        is_modified = self.editor.toPlainText() != self._original_content
        self._set_dirty(is_modified)

    def _on_markdown_preview_toggled(self, checked: bool) -> None:
        if not self._is_markdown_file or self._open_file_path is None:
            return
        self.preview_mode_btn.setText("Edit" if checked else "Preview")
        if checked:
            self.markdown_preview.setMarkdown(self.editor.toPlainText())
            self.preview_stack.setCurrentWidget(self.markdown_preview)
        else:
            self.preview_stack.setCurrentWidget(self.editor)

    def mark_saved(self, content: str) -> None:
        """Reset dirty state after persisting `content` for the active open file."""
        self._original_content = content
        self._set_dirty(False)

    def revert(self) -> None:
        """Restore `_original_content` in the editor and clear dirty state."""
        if self._open_file_path is None:
            return
        self._suppress_signal = True
        try:
            self.editor.setPlainText(self._original_content)
        finally:
            self._suppress_signal = False
        self._set_dirty(False)
        self.revertRequested.emit()

    def confirm_discard_unsaved(
        self,
        parent: QWidget,
        save_callback: Callable[[], bool],
    ) -> bool:
        """Prompt user when dirty edits exist; returns True if safe to proceed."""
        if not self._dirty:
            return True
        name = (self._open_file_path or "file").rsplit("/", 1)[-1]
        choice = QMessageBox.question(
            parent,
            "Unsaved Changes",
            f"Save changes to '{name}' before continuing?",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if choice == QMessageBox.StandardButton.Save:
            return bool(save_callback())
        if choice == QMessageBox.StandardButton.Discard:
            self.revert()
            return True
        return False

    def show_empty(self) -> None:
        self._open_file_path = None
        self._displayed_path = None
        self._multi_paths = []
        self._terminal_target = None
        self._is_markdown_file = False
        self._original_content = ""
        self._suppress_signal = True
        try:
            self.editor.clear()
        finally:
            self._suppress_signal = False
        self._highlighter.set_language("plain")
        self.preview_mode_btn.blockSignals(True)
        self.preview_mode_btn.setChecked(False)
        self.preview_mode_btn.setText("Preview")
        self.preview_mode_btn.setVisible(False)
        self.preview_mode_btn.blockSignals(False)
        self.revert_btn.setVisible(False)
        self.save_btn.setVisible(False)
        self._set_dirty(False)

        self.preview_placeholder.setText("Select an item to preview")
        self.terminal_btn.setVisible(False)
        self.preview_stack.setCurrentWidget(self._placeholder_box)

        self.type_icon_lbl.setPixmap(
            make_icon("file", SIGMA_PALETTE["text_muted"], 20).pixmap(20, 20)
        )
        self.title_label.setText("No selection")
        self.size_val.setText("—")
        self.type_val.setText("—")
        self.inode_val.setText("—")
        self.path_btn.setText("—")
        self.items_row.setVisible(False)
        self.modified_val.setText("—")
        self.lru_val.setText("Not Cached")
        self.lru_val.setStyleSheet(f"color: {SIGMA_PALETTE['text_muted']};")
        self.link_target_row.setVisible(False)
        self.link_status_row.setVisible(False)
        self._render_tags([], {})
        self.favorite_btn.setEnabled(False)
        self.quick_view_btn.setEnabled(False)
        self.expand_btn.setEnabled(False)
        self.add_tag_btn.setEnabled(False)

    def inspect_selection(
        self,
        vfs: VirtualFileSystem,
        state: GuiStateStore,
        paths: list[str],
    ) -> None:
        """Inspect 0, 1, or multiple selected items cleanly."""
        if not paths:
            self.show_empty()
            return
        if len(paths) == 1:
            self.inspect_path(vfs, state, paths[0])
            return

        self._clear_editor_state()
        self._displayed_path = None
        self._terminal_target = None
        self._multi_paths = [normalize_gui_path(p) for p in paths]

        files_n = 0
        dirs_n = 0
        links_n = 0
        total_bytes = 0
        names: list[str] = []

        for norm in self._multi_paths:
            names.append("/" if norm == "/" else norm.rsplit("/", 1)[-1])
            try:
                info = vfs.stat(norm)
                itype = InodeType(str(info.get("type", "file")))
            except (MiniFSError, ValueError):
                continue
            if itype is InodeType.DIR:
                dirs_n += 1
                _, d_bytes = compute_dir_stats(vfs, norm)
                total_bytes += d_bytes
            elif itype is InodeType.SYMLINK:
                links_n += 1
            else:
                files_n += 1
                total_bytes += int(info.get("size", 0))  # type: ignore[arg-type]

        parts: list[str] = []
        if dirs_n:
            parts.append(f"{dirs_n} {'folder' if dirs_n == 1 else 'folders'}")
        if files_n:
            parts.append(f"{files_n} {'file' if files_n == 1 else 'files'}")
        if links_n:
            parts.append(f"{links_n} {'link' if links_n == 1 else 'links'}")
        breakdown = " · ".join(parts) if parts else "Mixed items"

        count = len(self._multi_paths)
        self.multi_summary_label.setText(f"{count} items selected")
        self.multi_detail_label.setText(f"{breakdown}\n{format_bytes(total_bytes)} total")
        self.preview_stack.setCurrentWidget(self._multi_box)

        self.type_icon_lbl.setPixmap(
            make_icon("folder", SIGMA_PALETTE["accent_blue"], 20).pixmap(20, 20)
        )
        self.title_label.setText(f"{count} items selected")
        self.size_val.setText(format_bytes(total_bytes))
        self.type_val.setText(breakdown)
        self.inode_val.setText("Multiple")
        preview_list = ", ".join(names[:6])
        if len(names) > 6:
            preview_list += f" (+{len(names) - 6} more)"
        self.path_btn.setText(preview_list)
        self.path_btn.setToolTip("\n".join(self._multi_paths))
        self.items_row.setVisible(True)
        self.items_val.setText(f"{count} selected")
        self.modified_val.setText("—")
        self.lru_val.setText("—")
        self.lru_val.setStyleSheet(f"color: {SIGMA_PALETTE['text_muted']};")
        self.link_target_row.setVisible(False)
        self.link_status_row.setVisible(False)

        # Show tags shared by any selected item
        union_tags: list[str] = []
        for p in self._multi_paths:
            for t in state.tags_for_path(p):
                if t not in union_tags:
                    union_tags.append(t)
        self._render_tags(union_tags, state.all_tags())

        self.favorite_btn.setEnabled(False)
        self.quick_view_btn.setEnabled(False)
        self.expand_btn.setEnabled(False)
        self.add_tag_btn.setEnabled(True)

    def inspect_path(
        self,
        vfs: VirtualFileSystem,
        state: GuiStateStore,
        path: str | None,
    ) -> None:
        """Inspect `path` cleanly, preserving dirty edits if re-selecting the same open file."""
        if path is None:
            self.show_empty()
            return

        norm = normalize_gui_path(path)
        try:
            info = vfs.stat(norm)
        except MiniFSError:
            self.show_empty()
            return

        self._displayed_path = norm
        self._multi_paths = []
        self.favorite_btn.setEnabled(True)
        self.quick_view_btn.setEnabled(True)
        self.expand_btn.setEnabled(True)
        self.add_tag_btn.setEnabled(True)

        inode_id = int(info["inode_id"])  # type: ignore[arg-type]
        raw_type = str(info["type"])
        inode_type = InodeType(raw_type)
        size = int(info["size"])  # type: ignore[arg-type]
        modified_at = float(info.get("modified_at", 0.0))  # type: ignore[arg-type]
        raw_target = info.get("target")
        target = str(raw_target) if isinstance(raw_target, str) else None

        name = "/" if norm == "/" else norm.rsplit("/", 1)[-1]
        preserving_dirty = self._dirty and self._open_file_path == norm

        sym_status: str | None = None
        sym_resolved: str | None = None
        sym_error: str | None = None
        dir_items = 0
        dir_bytes = size

        if inode_type is InodeType.FILE:
            if not preserving_dirty:
                try:
                    content = vfs.cat(norm)
                except MiniFSError:
                    content = ""
                self._load_editor_content(norm, content)
            self.items_row.setVisible(False)
            self.link_target_row.setVisible(False)
            self.link_status_row.setVisible(False)
            self._terminal_target = None
            self.type_val.setText("File")
            self.size_val.setText(format_bytes(size))

        elif inode_type is InodeType.DIR:
            self._clear_editor_state()
            dir_items, dir_bytes = compute_dir_stats(vfs, norm)
            self._terminal_target = norm
            self.preview_placeholder.setText(
                f"Directory: {norm}\n"
                f"{dir_items} {'item' if dir_items == 1 else 'items'} · {format_bytes(dir_bytes)}"
            )
            self.terminal_btn.setVisible(True)
            self.preview_stack.setCurrentWidget(self._placeholder_box)

            self.items_row.setVisible(True)
            self.items_val.setText(f"{dir_items} {'item' if dir_items == 1 else 'items'}")
            self.link_target_row.setVisible(False)
            self.link_status_row.setVisible(False)
            self.type_val.setText("Directory")
            self.size_val.setText(format_bytes(dir_bytes))

        else:
            # SYMLINK: inspect via resolve_symlink_status() before calling vfs.cat()
            sym_status, sym_resolved, sym_error = resolve_symlink_status(vfs, norm)
            self.link_target_row.setVisible(True)
            self.link_target_val.setText(target or "—")
            self.link_status_row.setVisible(True)
            self.type_val.setText("Symbolic Link")

            if sym_status == "valid_file" and sym_resolved is not None:
                if not preserving_dirty:
                    try:
                        content = vfs.cat(norm)
                    except MiniFSError:
                        content = ""
                    self._load_editor_content(norm, content)
                self._terminal_target = None
                self.items_row.setVisible(False)
                self.link_status_val.setText(f"Valid -> {sym_resolved}")
                self.link_status_val.setStyleSheet(f"color: {SIGMA_PALETTE['accent_teal']};")
                try:
                    t_stat = vfs.stat(sym_resolved)
                    self.size_val.setText(format_bytes(int(t_stat.get("size", 0))))  # type: ignore[arg-type]
                except MiniFSError:
                    self.size_val.setText("—")

            elif sym_status == "valid_dir" and sym_resolved is not None:
                self._clear_editor_state()
                dir_items, dir_bytes = compute_dir_stats(vfs, sym_resolved)
                self._terminal_target = sym_resolved
                self.preview_placeholder.setText(
                    f"Symbolic link to directory\n{norm} -> {sym_resolved}\n"
                    f"{dir_items} {'item' if dir_items == 1 else 'items'} · "
                    f"{format_bytes(dir_bytes)}"
                )
                self.terminal_btn.setVisible(True)
                self.preview_stack.setCurrentWidget(self._placeholder_box)
                self.items_row.setVisible(True)
                self.items_val.setText(f"{dir_items} {'item' if dir_items == 1 else 'items'}")
                self.link_status_val.setText(f"Valid -> {sym_resolved}")
                self.link_status_val.setStyleSheet(f"color: {SIGMA_PALETTE['accent_teal']};")
                self.size_val.setText(format_bytes(dir_bytes))

            elif sym_status == "dangling":
                self._clear_editor_state()
                self._terminal_target = None
                self.items_row.setVisible(False)
                self.preview_placeholder.setText(
                    f"Dangling Symbolic Link\nTarget: {target or '—'}\n"
                    f"{sym_error or 'ENOENT: Target does not exist'}"
                )
                self.terminal_btn.setVisible(False)
                self.preview_stack.setCurrentWidget(self._placeholder_box)
                self.link_status_val.setText(sym_error or "Dangling (ENOENT)")
                self.link_status_val.setStyleSheet(f"color: {SIGMA_PALETTE['accent_warning']};")
                self.size_val.setText("—")

            else:
                self._clear_editor_state()
                self._terminal_target = None
                self.items_row.setVisible(False)
                self.preview_placeholder.setText(
                    f"Symlink Loop Detected\nTarget: {target or '—'}\n"
                    f"{sym_error or 'ELOOP: Symbolic link cycle'}"
                )
                self.terminal_btn.setVisible(False)
                self.preview_stack.setCurrentWidget(self._placeholder_box)
                self.link_status_val.setText(sym_error or "Cycle (ELOOP)")
                self.link_status_val.setStyleSheet(f"color: {SIGMA_PALETTE['accent_danger']};")
                self.size_val.setText("—")

        # Title, Icon, Favorite
        icon_name = icon_name_for_path(name, inode_type)
        icon_color: str | None = None
        if inode_type is InodeType.SYMLINK:
            if sym_status == "loop":
                icon_color = SIGMA_PALETTE["accent_danger"]
            elif sym_status == "dangling":
                icon_color = SIGMA_PALETTE["accent_warning"]
            else:
                icon_color = SIGMA_PALETTE["accent_teal"]
        self.type_icon_lbl.setPixmap(make_icon(icon_name, icon_color, 20).pixmap(20, 20))
        self.title_label.setText(name)

        is_fav = state.is_favorite(norm)
        self.favorite_btn.setIcon(
            make_icon(
                "star_filled" if is_fav else "star",
                SIGMA_PALETTE["accent_warning"] if is_fav else SIGMA_PALETTE["text_muted"],
                15,
            )
        )

        # Inode, Path, Modified
        self.inode_val.setText(f"#{inode_id}")
        self._update_path_button_text(norm)
        self.modified_val.setText(format_modified(modified_at))

        # LRU Cache telemetry strictly via cache_mru_to_lru
        stats = vfs.stats()
        mru_keys = list(stats.get("cache_mru_to_lru", []))  # type: ignore[arg-type]
        lookup_path = sym_resolved if sym_status == "valid_file" and sym_resolved else norm
        if lookup_path in mru_keys:
            rank = mru_keys.index(lookup_path) + 1
            self.lru_val.setText(f"Cached (Rank #{rank})")
            self.lru_val.setStyleSheet(f"color: {SIGMA_PALETTE['accent_teal']}; font-weight: 600;")
        else:
            self.lru_val.setText("Not Cached")
            self.lru_val.setStyleSheet(f"color: {SIGMA_PALETTE['text_muted']};")

        # Tags
        self._render_tags(state.tags_for_path(norm), state.all_tags())

    def _load_editor_content(self, file_path: str, content: str) -> None:
        self._open_file_path = file_path
        self._original_content = content
        self._is_markdown_file = PurePosixPath(file_path).suffix.lower() in (".md", ".markdown")
        self._highlighter.set_language_for_path(file_path)

        self.preview_mode_btn.blockSignals(True)
        self.preview_mode_btn.setVisible(self._is_markdown_file)
        if not self._is_markdown_file:
            self.preview_mode_btn.setChecked(False)
            self.preview_mode_btn.setText("Preview")
        self.preview_mode_btn.blockSignals(False)
        self.revert_btn.setVisible(True)
        self.save_btn.setVisible(True)

        self._suppress_signal = True
        try:
            self.editor.setPlainText(content)
            if self._is_markdown_file:
                self.markdown_preview.setMarkdown(content)
        finally:
            self._suppress_signal = False
        self._set_dirty(False)
        self._update_editor_stats()
        if self._is_markdown_file and self.preview_mode_btn.isChecked():
            self.preview_stack.setCurrentWidget(self.markdown_preview)
        else:
            self.preview_stack.setCurrentWidget(self.editor)

    def _clear_editor_state(self) -> None:
        self._open_file_path = None
        self._original_content = ""
        self._is_markdown_file = False
        self._highlighter.set_language("plain")
        self.preview_mode_btn.blockSignals(True)
        self.preview_mode_btn.setChecked(False)
        self.preview_mode_btn.setText("Preview")
        self.preview_mode_btn.setVisible(False)
        self.preview_mode_btn.blockSignals(False)
        self.revert_btn.setVisible(False)
        self.save_btn.setVisible(False)
        self._suppress_signal = True
        try:
            self.editor.clear()
        finally:
            self._suppress_signal = False
        self._set_dirty(False)
        self.editor_stats_label.setVisible(False)

    def _render_tags(self, tag_names: list[str], all_tags: dict[str, str]) -> None:
        while self._tags_flow_lay.count():
            item = self._tags_flow_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        if not tag_names:
            empty_lbl = QLabel("None", self._tags_flow_box)
            empty_lbl.setObjectName("cardMeta")
            self._tags_flow_lay.addWidget(empty_lbl)
        else:
            for tname in tag_names:
                color = all_tags.get(tname, SIGMA_PALETTE["accent_blue"])
                chip = QLabel(tname, self._tags_flow_box)
                chip.setObjectName("tagChip")
                chip.setStyleSheet(
                    f"border-color: {color}; color: {SIGMA_PALETTE['text_primary']};"
                )
                self._tags_flow_lay.addWidget(chip)
        self._tags_flow_box.updateGeometry()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self._displayed_path:
            self._update_path_button_text(self._displayed_path)

    def _update_path_button_text(self, full_path: str) -> None:
        raw_w = self.path_btn.width() - 12 if self.path_btn.width() > 24 else self.width() - 36
        avail = max(120, raw_w)
        elided = self.path_btn.fontMetrics().elidedText(
            full_path, Qt.TextElideMode.ElideMiddle, avail
        )
        self.path_btn.setText(elided)
        self.path_btn.setToolTip(f"{full_path} (click to copy)")

    def _copy_path_to_clipboard(self) -> None:
        if self._displayed_path:
            copied_path = self._displayed_path
            cb = QApplication.clipboard()
            if cb is not None:
                cb.setText(copied_path)
            self.path_btn.setText("Copied!")
            QTimer.singleShot(
                1200,
                lambda p=copied_path: self._restore_path_label(p),
            )
            return
        if self._multi_paths:
            copied_paths = list(self._multi_paths)
            cb = QApplication.clipboard()
            if cb is not None:
                cb.setText("\n".join(copied_paths))
            prev_text = self.path_btn.text()
            self.path_btn.setText("Copied!")
            QTimer.singleShot(
                1200,
                lambda ps=copied_paths, label=prev_text: self._restore_multi_path_label(
                    ps, label
                ),
            )

    def _restore_path_label(self, expected_path: str) -> None:
        if self._displayed_path == expected_path:
            self._update_path_button_text(expected_path)

    def _restore_multi_path_label(self, expected_paths: list[str], label: str) -> None:
        if self._multi_paths == expected_paths:
            self.path_btn.setText(label)

    def _emit_quick_view(self) -> None:
        if self._displayed_path:
            self.quickViewRequested.emit(self._displayed_path)

    def _emit_favorite(self) -> None:
        if self._displayed_path:
            self.favoriteToggled.emit(self._displayed_path)

    def _emit_tag_picker(self) -> None:
        pos = self.add_tag_btn.mapToGlobal(QPoint(0, self.add_tag_btn.height()))
        if self._multi_paths:
            self.multiTagRequested.emit(list(self._multi_paths), pos)
        elif self._displayed_path:
            self.tagPickerRequested.emit(self._displayed_path, pos)

    def _emit_multi_tag(self) -> None:
        if self._multi_paths:
            pos = self.multi_tag_btn.mapToGlobal(QPoint(0, self.multi_tag_btn.height()))
            self.multiTagRequested.emit(list(self._multi_paths), pos)

    def _emit_terminal(self) -> None:
        target = self._terminal_target or self._displayed_path or "/"
        self.terminalRequested.emit(target)
