"""Sigma modal dialogs: QuickViewDialog, GlobalSearchModal, and CommandPaletteModal."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import PurePosixPath
from typing import Literal

from PySide6.QtCore import QEvent, QObject, QSize, QStringListModel, Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QKeyEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCompleter,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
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
from minifs.gui.icons import icon_name_for_path, make_icon
from minifs.gui.styles import SIGMA_PALETTE
from minifs.gui.syntax import MiniFSSyntaxHighlighter
from minifs.gui.utils import (
    compute_dir_stats,
    format_bytes,
    join_vfs_path,
    normalize_gui_path,
    parent_vfs_path,
    resolve_symlink_status,
)

_ROLE_COMMAND_ID = Qt.ItemDataRole.UserRole
_ROLE_RESULT_PATH = Qt.ItemDataRole.UserRole


class _FilmstripTile(QFrame):
    """64x64px sibling thumbnail tile in QuickViewDialog's bottom filmstrip."""

    clicked = Signal(str)

    def __init__(
        self,
        path: str,
        name: str,
        inode_type: InodeType,
        active: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.path = path
        self.setObjectName("filmstripTile")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setProperty("active", "false")
        self.setFixedSize(64, 64)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 6, 4, 4)
        lay.setSpacing(4)

        icon_lbl = QLabel(self)
        icon_lbl.setObjectName("filmstripTileIcon")
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_lbl.setPixmap(
            make_icon(icon_name_for_path(name, inode_type), None, 22).pixmap(22, 22)
        )
        icon_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        lay.addWidget(icon_lbl)

        name_lbl = QLabel(name, self)
        name_lbl.setObjectName("filmstripTileName")
        name_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        elided = name_lbl.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, 54)
        name_lbl.setText(elided)
        name_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        lay.addWidget(name_lbl)

        self.setToolTip(path)
        self.set_active(active)

    def set_active(self, active: bool) -> None:
        self.setProperty("active", "true" if active else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def mouseReleaseEvent(self, event: object) -> None:
        if hasattr(event, "button") and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.path)
            return
        super().mouseReleaseEvent(event)  # type: ignore[arg-type]


class QuickViewDialog(QDialog):
    """880x600 floating Quick View modal with editor, Markdown split, and sibling filmstrip."""

    fileSaved = Signal(str, str)
    navigateSiblingRequested = Signal(str)

    def __init__(
        self,
        vfs: VirtualFileSystem,
        path: str,
        sibling_paths: list[str] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("quickViewDialog")
        self.resize(880, 600)
        self.setMinimumSize(640, 440)
        self.setModal(True)

        self._vfs = vfs
        self._current_path = normalize_gui_path(path)
        self._editable = False
        self._original_content = ""
        self._dirty = False
        self._suppress_dirty = False
        self._markdown_split = False
        self._tiles: list[_FilmstripTile] = []

        if sibling_paths:
            self._siblings = [normalize_gui_path(p) for p in sibling_paths]
        else:
            self._siblings = self._discover_siblings(self._current_path)
        if self._current_path not in self._siblings:
            self._siblings.insert(0, self._current_path)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 12)
        root.setSpacing(10)

        # 1. Top Action Bar
        top_bar = QHBoxLayout()
        top_bar.setContentsMargins(0, 0, 0, 0)
        top_bar.setSpacing(8)

        self.title_label = QLabel("Quick View", self)
        self.title_label.setObjectName("infoTitle")
        top_bar.addWidget(self.title_label, 1)

        self.dirty_badge = QLabel("Unsaved", self)
        self.dirty_badge.setObjectName("dirtyBadge")
        self.dirty_badge.setVisible(False)
        top_bar.addWidget(self.dirty_badge)

        self.split_preview_btn = QPushButton("Edit / Split Preview", self)
        self.split_preview_btn.setObjectName("infoPreviewModeBtn")
        self.split_preview_btn.setCheckable(True)
        self.split_preview_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.split_preview_btn.clicked.connect(self.toggle_markdown_preview)
        top_bar.addWidget(self.split_preview_btn)

        self.revert_btn = QPushButton("Revert", self)
        self.revert_btn.setEnabled(False)
        self.revert_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.revert_btn.clicked.connect(self.revert)
        top_bar.addWidget(self.revert_btn)

        self.save_btn = QPushButton("Save (Ctrl+S)", self)
        self.save_btn.setObjectName("primaryBtn")
        self.save_btn.setEnabled(False)
        self.save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_btn.clicked.connect(self.save_current_file)
        top_bar.addWidget(self.save_btn)

        self.close_btn = QToolButton(self)
        self.close_btn.setObjectName("paneNavBtn")
        self.close_btn.setFixedSize(28, 28)
        self.close_btn.setIcon(make_icon("close", SIGMA_PALETTE["text_secondary"], 14))
        self.close_btn.setToolTip("Close (Esc)")
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.clicked.connect(self.close)
        top_bar.addWidget(self.close_btn)

        root.addLayout(top_bar)

        # 2. Main Content Stack
        self.content_stack = QStackedWidget(self)

        self.editor_splitter = QSplitter(Qt.Orientation.Horizontal, self.content_stack)
        self.editor = QPlainTextEdit(self.editor_splitter)
        self.editor.setObjectName("quickViewEditor")
        self.editor.textChanged.connect(self._on_editor_changed)
        self._highlighter = MiniFSSyntaxHighlighter(self.editor.document())

        self.markdown_preview = QTextBrowser(self.editor_splitter)
        self.markdown_preview.setObjectName("quickViewMarkdown")
        self.markdown_preview.setVisible(False)

        self.editor_splitter.addWidget(self.editor)
        self.editor_splitter.addWidget(self.markdown_preview)
        self.editor_splitter.setStretchFactor(0, 1)
        self.editor_splitter.setStretchFactor(1, 1)
        self.content_stack.addWidget(self.editor_splitter)

        self.summary_label = QLabel("", self.content_stack)
        self.summary_label.setObjectName("previewPlaceholder")
        self.summary_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.summary_label.setWordWrap(True)
        self.content_stack.addWidget(self.summary_label)

        root.addWidget(self.content_stack, 1)

        # 3. Bottom Sibling Filmstrip (78px height)
        self.filmstrip_scroll = QScrollArea(self)
        self.filmstrip_scroll.setObjectName("filmstripScrollArea")
        self.filmstrip_scroll.setFixedHeight(78)
        self.filmstrip_scroll.setWidgetResizable(True)
        self.filmstrip_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.filmstrip_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.filmstrip_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        self._filmstrip_box = QWidget(self.filmstrip_scroll)
        self._filmstrip_box.setObjectName("filmstripScrollContent")
        self._filmstrip_lay = QHBoxLayout(self._filmstrip_box)
        self._filmstrip_lay.setContentsMargins(2, 4, 2, 4)
        self._filmstrip_lay.setSpacing(8)
        self.filmstrip_scroll.setWidget(self._filmstrip_box)
        root.addWidget(self.filmstrip_scroll)

        # 4. Footer Hint
        hint = QLabel(
            "Press Space or Esc to close · Left/Right: previous or next file",
            self,
        )
        hint.setObjectName("pageSubtitle")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(hint)

        save_sc = QShortcut(QKeySequence("Ctrl+S"), self)
        save_sc.activated.connect(self.save_current_file)

        self._build_filmstrip()
        self._load_path(self._current_path)

    def _discover_siblings(self, path: str) -> list[str]:
        parent_dir = parent_vfs_path(path)
        try:
            entries = self._vfs.ls_detailed(parent_dir)
        except MiniFSError:
            return [path]
        return [join_vfs_path(parent_dir, name) for name, _inode in entries]

    def _build_filmstrip(self) -> None:
        while self._filmstrip_lay.count():
            item = self._filmstrip_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self._tiles.clear()

        for sib in self._siblings:
            try:
                info = self._vfs.stat(sib)
                itype = InodeType(str(info.get("type", "file")))
            except (MiniFSError, ValueError):
                itype = InodeType.FILE
            name = "/" if sib == "/" else sib.rsplit("/", 1)[-1]
            tile = _FilmstripTile(
                path=sib,
                name=name,
                inode_type=itype,
                active=(sib == self._current_path),
                parent=self._filmstrip_box,
            )
            tile.clicked.connect(self.switch_to_path)
            self._filmstrip_lay.addWidget(tile)
            self._tiles.append(tile)
        self._filmstrip_lay.addStretch(1)

    def sibling_tiles(self) -> list[_FilmstripTile]:
        return list(self._tiles)

    def open_path(self) -> str:
        return self._current_path

    def is_dirty(self) -> bool:
        return self._dirty

    def _load_path(self, path: str) -> None:
        norm = normalize_gui_path(path)
        self._current_path = norm
        name = "/" if norm == "/" else norm.rsplit("/", 1)[-1]
        self.setWindowTitle(f"Quick View — {name}")
        self.title_label.setText(f"Quick View — {name}")

        for tile in self._tiles:
            is_act = tile.path == norm
            tile.set_active(is_act)
            if is_act:
                self.filmstrip_scroll.ensureWidgetVisible(tile, 20, 0)

        try:
            info = self._vfs.stat(norm)
            itype = InodeType(str(info.get("type", "file")))
        except (MiniFSError, ValueError):
            self._show_summary(f"Unavailable: {norm}", is_markdown=False)
            return

        if itype is InodeType.FILE:
            try:
                content = self._vfs.cat(norm)
            except MiniFSError as exc:
                self._show_summary(str(exc), is_markdown=False)
                return
            is_md = PurePosixPath(name).suffix.lower() in (".md", ".markdown")
            self._highlighter.set_language_for_path(name)
            self._show_editor(content, is_markdown=is_md)

        elif itype is InodeType.DIR:
            items, total_bytes = compute_dir_stats(self._vfs, norm)
            self._show_summary(
                f"Directory: {norm}\n"
                f"{items} {'item' if items == 1 else 'items'} · {format_bytes(total_bytes)}",
                is_markdown=False,
            )

        else:
            status, resolved, err = resolve_symlink_status(self._vfs, norm)
            if status == "valid_file" and resolved is not None:
                try:
                    content = self._vfs.cat(norm)
                except MiniFSError as exc:
                    self._show_summary(str(exc), is_markdown=False)
                    return
                is_md = PurePosixPath(resolved).suffix.lower() in (".md", ".markdown")
                self._highlighter.set_language_for_path(resolved)
                self._show_editor(content, is_markdown=is_md)
            elif status == "valid_dir" and resolved is not None:
                items, total_bytes = compute_dir_stats(self._vfs, resolved)
                self._show_summary(
                    f"Symbolic link to directory\n{norm} -> {resolved}\n"
                    f"{items} {'item' if items == 1 else 'items'} · {format_bytes(total_bytes)}",
                    is_markdown=False,
                )
            elif status == "dangling":
                self._show_summary(
                    f"Dangling Symbolic Link\n{err or 'ENOENT: Target missing'}",
                    is_markdown=False,
                )
            else:
                self._show_summary(
                    f"Symlink Loop Detected\n{err or 'ELOOP: Symbolic link cycle'}",
                    is_markdown=False,
                )

    def _show_editor(self, content: str, is_markdown: bool) -> None:
        self._editable = True
        self._original_content = content
        self._suppress_dirty = True
        try:
            self.editor.setPlainText(content)
            self.markdown_preview.setMarkdown(content)
        finally:
            self._suppress_dirty = False
        self._set_dirty(False)

        self.split_preview_btn.setVisible(is_markdown)
        self.split_preview_btn.setEnabled(is_markdown)
        self.revert_btn.setVisible(True)
        self.save_btn.setVisible(True)
        self._markdown_split = is_markdown
        self.split_preview_btn.setChecked(is_markdown)
        self.markdown_preview.setVisible(is_markdown)
        if is_markdown:
            self.editor_splitter.setSizes([420, 420])
        self.content_stack.setCurrentWidget(self.editor_splitter)

    def _show_summary(self, text: str, is_markdown: bool) -> None:
        del is_markdown
        self._editable = False
        self._original_content = ""
        self._set_dirty(False)
        self.split_preview_btn.setVisible(False)
        self.revert_btn.setVisible(False)
        self.save_btn.setVisible(False)
        self.summary_label.setText(text)
        self.content_stack.setCurrentWidget(self.summary_label)

    def toggle_markdown_preview(self) -> None:
        if not self._editable:
            return
        self._markdown_split = not self._markdown_split
        self.split_preview_btn.setChecked(self._markdown_split)
        self.markdown_preview.setVisible(self._markdown_split)
        if self._markdown_split:
            self.markdown_preview.setMarkdown(self.editor.toPlainText())
            self.editor_splitter.setSizes([420, 420])

    def _set_dirty(self, dirty: bool) -> None:
        self._dirty = dirty
        self.dirty_badge.setVisible(dirty)
        self.save_btn.setEnabled(dirty and self._editable)
        self.revert_btn.setEnabled(dirty and self._editable)

    def _on_editor_changed(self) -> None:
        if self._markdown_split:
            self.markdown_preview.setMarkdown(self.editor.toPlainText())
        if self._suppress_dirty or not self._editable:
            return
        self._set_dirty(self.editor.toPlainText() != self._original_content)

    def save_current_file(self) -> bool:
        if not self._editable or not self._dirty:
            return True
        text = self.editor.toPlainText()
        try:
            self._vfs.write(self._current_path, text)
        except MiniFSError as exc:
            QMessageBox.warning(self, "Save Failed", str(exc))
            return False
        self._original_content = text
        self._set_dirty(False)
        self.fileSaved.emit(self._current_path, text)
        return True

    def revert(self) -> None:
        if not self._editable:
            return
        self._suppress_dirty = True
        try:
            self.editor.setPlainText(self._original_content)
            if self._markdown_split:
                self.markdown_preview.setMarkdown(self._original_content)
        finally:
            self._suppress_dirty = False
        self._set_dirty(False)

    def _confirm_discard(self) -> bool:
        if not self._dirty:
            return True
        name = self._current_path.rsplit("/", 1)[-1]
        choice = QMessageBox.question(
            self,
            "Unsaved Changes",
            f"Save changes to '{name}' before switching?",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if choice == QMessageBox.StandardButton.Save:
            return self.save_current_file()
        if choice == QMessageBox.StandardButton.Discard:
            self.revert()
            return True
        return False

    def switch_to_path(self, target_path: str) -> bool:
        norm = normalize_gui_path(target_path)
        if norm == self._current_path:
            return True
        if not self._confirm_discard():
            return False
        self._load_path(norm)
        self.navigateSiblingRequested.emit(norm)
        return True

    def prev_sibling(self) -> bool:
        if not self._siblings:
            return False
        idx = (
            self._siblings.index(self._current_path)
            if self._current_path in self._siblings
            else 0
        )
        new_idx = (idx - 1) % len(self._siblings)
        return self.switch_to_path(self._siblings[new_idx])

    def next_sibling(self) -> bool:
        if not self._siblings:
            return False
        idx = (
            self._siblings.index(self._current_path)
            if self._current_path in self._siblings
            else 0
        )
        new_idx = (idx + 1) % len(self._siblings)
        return self.switch_to_path(self._siblings[new_idx])

    def keyPressEvent(self, event: QKeyEvent) -> None:
        fw = QApplication.focusWidget()
        in_editor = fw is self.editor
        key = event.key()

        if key == Qt.Key.Key_Escape:
            self.close()
            event.accept()
            return
        if key == Qt.Key.Key_Space and not in_editor:
            self.close()
            event.accept()
            return
        if key == Qt.Key.Key_Left and not in_editor:
            self.prev_sibling()
            event.accept()
            return
        if key == Qt.Key.Key_Right and not in_editor:
            self.next_sibling()
            event.accept()
            return
        super().keyPressEvent(event)

    def reject(self) -> None:
        if not self._confirm_discard():
            return
        super().reject()

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._confirm_discard():
            event.ignore()
            return
        super().closeEvent(event)


class GlobalSearchModal(QDialog):
    """Centered 620px search overlay wired to Trie autocomplete, BFS find, and BFS grep."""

    resultSelected = Signal(str)

    def __init__(self, vfs: VirtualFileSystem, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("globalSearchModal")
        self.resize(620, 440)
        self.setMinimumWidth(500)
        self.setModal(True)
        self.setWindowTitle("Global Search")

        self._vfs = vfs
        self._mode: Literal["prefix", "find", "grep"] = "prefix"
        self._activated = False

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(120)
        self._debounce.timeout.connect(self.run_search_now)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        self.search_input = QLineEdit(self)
        self.search_input.setPlaceholderText("Search MiniFS across Trie, BFS find, or grep...")
        self.search_input.textChanged.connect(lambda _t: self._debounce.start())
        self.search_input.returnPressed.connect(self._activate_current_or_search)
        self.search_input.installEventFilter(self)
        root.addWidget(self.search_input)

        # Mode pills
        track = QFrame(self)
        track.setObjectName("segmentedTrack")
        tlay = QHBoxLayout(track)
        tlay.setContentsMargins(3, 3, 3, 3)
        tlay.setSpacing(4)

        self.prefix_btn = self._make_mode_btn("Prefix (Trie)", "prefix", track)
        self.find_btn = self._make_mode_btn("Find Name (BFS)", "find", track)
        self.grep_btn = self._make_mode_btn("Grep Content (BFS)", "grep", track)
        tlay.addWidget(self.prefix_btn, 1)
        tlay.addWidget(self.find_btn, 1)
        tlay.addWidget(self.grep_btn, 1)
        root.addWidget(track)

        self.results_list = QListWidget(self)
        self.results_list.setObjectName("modalResultList")
        self.results_list.itemActivated.connect(self._on_item_activated)
        self.results_list.itemClicked.connect(self._on_item_activated)
        root.addWidget(self.results_list, 1)

        self.empty_label = QLabel("", self)
        self.empty_label.setObjectName("emptyStateHint")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setWordWrap(True)
        self.empty_label.setVisible(False)
        root.addWidget(self.empty_label, 1)

        self.status_label = QLabel("Type to search MiniFS", self)
        self.status_label.setObjectName("pageSubtitle")
        root.addWidget(self.status_label)

        self.set_mode("prefix")
        self.search_input.setFocus()

    def _make_mode_btn(
        self,
        label: str,
        mode: Literal["prefix", "find", "grep"],
        parent: QWidget,
    ) -> QPushButton:
        btn = QPushButton(label, parent)
        btn.setObjectName("segmentedBtn")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(lambda: self.set_mode(mode))
        return btn

    def set_mode(self, mode: Literal["prefix", "find", "grep"]) -> None:
        self._mode = mode
        mapping = {
            "prefix": self.prefix_btn,
            "find": self.find_btn,
            "grep": self.grep_btn,
        }
        for key, btn in mapping.items():
            btn.setProperty("active", "true" if key == mode else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        self.run_search_now()

    def mode(self) -> Literal["prefix", "find", "grep"]:
        return self._mode

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if (
            watched is self.search_input
            and event.type() == QEvent.Type.KeyPress
            and isinstance(event, QKeyEvent)
        ):
            if event.key() == Qt.Key.Key_Down and self.results_list.count() > 0:
                cur = self.results_list.currentRow()
                nxt = min(self.results_list.count() - 1, cur + 1)
                self.results_list.setCurrentRow(nxt)
                return True
            if event.key() == Qt.Key.Key_Up and self.results_list.count() > 0:
                cur = self.results_list.currentRow()
                prv = max(0, cur - 1)
                self.results_list.setCurrentRow(prv)
                return True
        return super().eventFilter(watched, event)

    def run_search_now(self) -> None:
        self._debounce.stop()
        query = self.search_input.text().strip()
        self.results_list.clear()
        if not query:
            self.results_list.setVisible(True)
            self.empty_label.setVisible(False)
            self.status_label.setText("Type to search MiniFS")
            return

        if self._mode == "prefix":
            if "/" in query:
                base_prefix = query.rsplit("/", 1)[-1]
                raw = self._vfs.autocomplete(base_prefix)
                matches = [p for p in raw if p.startswith(query)]
            else:
                matches = self._vfs.autocomplete(query)
            for path in matches[:100]:
                self._add_path_row(path, parent_vfs_path(path))
            self.status_label.setText(f"{len(matches)} Trie matches")

        elif self._mode == "find":
            matches = self._vfs.find(query, "/")
            for path in matches[:100]:
                self._add_path_row(path, parent_vfs_path(path))
            self.status_label.setText(f"{len(matches)} BFS name matches")

        else:
            hits = self._vfs.grep(query, "/")
            for path, lineno, line_text in hits[:100]:
                self._add_path_row(path, f"L{lineno}: {line_text.strip()}")
            self.status_label.setText(f"{len(hits)} BFS grep matches")

        if self.results_list.count() > 0:
            self.empty_label.setVisible(False)
            self.results_list.setVisible(True)
            self.results_list.setCurrentRow(0)
        else:
            self.results_list.setVisible(False)
            self.empty_label.setText(f"No matches for '{query}'")
            self.empty_label.setVisible(True)

    def _add_path_row(self, full_path: str, subtext: str) -> None:
        name = "/" if full_path == "/" else full_path.rsplit("/", 1)[-1]
        try:
            info = self._vfs.stat(full_path)
            itype = InodeType(str(info.get("type", "file")))
        except (MiniFSError, ValueError):
            itype = InodeType.FILE

        item = QListWidgetItem()
        item.setSizeHint(QSize(0, 42))
        item.setData(_ROLE_RESULT_PATH, full_path)
        item.setToolTip(full_path)

        row = QWidget()
        row.setStyleSheet("background-color: transparent;")
        row.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        rlay = QHBoxLayout(row)
        rlay.setContentsMargins(10, 4, 10, 4)
        rlay.setSpacing(10)

        icon_lbl = QLabel(row)
        icon_lbl.setStyleSheet("background-color: transparent;")
        icon_lbl.setPixmap(make_icon(icon_name_for_path(name, itype), None, 16).pixmap(16, 16))
        icon_lbl.setFixedSize(16, 16)
        rlay.addWidget(icon_lbl)

        name_lbl = QLabel(name, row)
        name_lbl.setObjectName("cardTitle")
        name_lbl.setStyleSheet("background-color: transparent;")
        rlay.addWidget(name_lbl)

        sub_lbl = QLabel(subtext, row)
        sub_lbl.setObjectName("cardMeta")
        sub_lbl.setStyleSheet("background-color: transparent;")
        sub_lbl.setMinimumWidth(0)
        rlay.addWidget(sub_lbl, 1)

        self.results_list.addItem(item)
        self.results_list.setItemWidget(item, row)

    def _activate_current_or_search(self) -> None:
        if self._debounce.isActive():
            self.run_search_now()
        item = self.results_list.currentItem()
        if item is not None:
            self._on_item_activated(item)

    def _on_item_activated(self, item: QListWidgetItem) -> None:
        if self._activated:
            return
        path = item.data(_ROLE_RESULT_PATH)
        if isinstance(path, str):
            self._activated = True
            self.resultSelected.emit(path)
            self.accept()


_COMMAND_ENTRIES: tuple[tuple[str, str, str, str], ...] = (
    ("go_home", "Go to Home", "Alt+1", "Navigation"),
    ("go_navigator", "Go to Navigator", "Alt+2", "Navigation"),
    ("go_dashboard", "Go to Dashboard", "Alt+3", "Navigation"),
    ("go_settings", "Go to Settings", "Alt+4", "Navigation"),
    ("new_folder", "New Folder", "Ctrl+Shift+N", "File Ops"),
    ("new_file", "New File", "Ctrl+N", "File Ops"),
    ("new_symlink", "New Symlink", "Ctrl+Shift+L", "File Ops"),
    ("undo_delete", "Undo Last Delete", "Ctrl+Shift+Z", "File Ops"),
    ("open_terminal", "Open in Terminal", "Ctrl+Shift+T", "File Ops"),
    ("toggle_split", "Toggle Split View", "Ctrl+Shift+S", "View"),
    ("toggle_info_panel", "Toggle Info Panel", "Ctrl+I", "View"),
    ("toggle_nav_panel", "Toggle Navigation Panel", "Ctrl+B", "View"),
    ("toggle_view_mode", "Switch List / Grid View", "Ctrl+G", "View"),
    ("toggle_hidden", "Toggle Hidden Files", "Ctrl+H", "View"),
    ("global_search", "Global Search", "Ctrl+K", "Tools"),
    ("reload_disk", "Reload from Disk", "F5", "Tools"),
    ("reset_vfs", "Reset Virtual Filesystem", "", "Tools"),
)


class CommandPaletteModal(QDialog):
    """Centered 540px keyboard-first Command Palette modal."""

    commandTriggered = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("commandPaletteModal")
        self.resize(540, 420)
        self.setMinimumWidth(420)
        self.setModal(True)
        self.setWindowTitle("Command Palette")
        self._activated = False

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        self.filter_input = QLineEdit(self)
        self.filter_input.setPlaceholderText("Type a command...")
        self.filter_input.textChanged.connect(self.filter_commands)
        self.filter_input.returnPressed.connect(self._activate_selected)
        self.filter_input.installEventFilter(self)
        root.addWidget(self.filter_input)

        self.command_list = QListWidget(self)
        self.command_list.setObjectName("modalResultList")
        self.command_list.itemActivated.connect(self._on_item_activated)
        self.command_list.itemClicked.connect(self._on_item_activated)
        root.addWidget(self.command_list, 1)

        self.empty_label = QLabel("", self)
        self.empty_label.setObjectName("emptyStateHint")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setWordWrap(True)
        self.empty_label.setVisible(False)
        root.addWidget(self.empty_label, 1)

        self.filter_commands("")
        self.filter_input.setFocus()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if (
            watched is self.filter_input
            and event.type() == QEvent.Type.KeyPress
            and isinstance(event, QKeyEvent)
        ):
            if event.key() == Qt.Key.Key_Down and self.command_list.count() > 0:
                cur = self.command_list.currentRow()
                self.command_list.setCurrentRow(min(self.command_list.count() - 1, cur + 1))
                return True
            if event.key() == Qt.Key.Key_Up and self.command_list.count() > 0:
                cur = self.command_list.currentRow()
                self.command_list.setCurrentRow(max(0, cur - 1))
                return True
        return super().eventFilter(watched, event)

    def filter_commands(self, query: str) -> None:
        needle = query.strip().lower()
        self.command_list.clear()

        for cmd_id, label, shortcut, category in _COMMAND_ENTRIES:
            blob = f"{label} {category} {cmd_id} {shortcut}".lower()
            if needle and needle not in blob:
                continue

            item = QListWidgetItem()
            item.setData(_ROLE_COMMAND_ID, cmd_id)
            item.setSizeHint(QSize(0, 38))

            row = QWidget()
            row.setStyleSheet("background-color: transparent;")
            row.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            rlay = QHBoxLayout(row)
            rlay.setContentsMargins(10, 4, 10, 4)
            rlay.setSpacing(10)

            cat_lbl = QLabel(category, row)
            cat_lbl.setObjectName("cardMeta")
            cat_lbl.setFixedWidth(74)
            cat_lbl.setStyleSheet("background-color: transparent;")
            rlay.addWidget(cat_lbl)

            title_lbl = QLabel(label, row)
            title_lbl.setObjectName("cardTitle")
            title_lbl.setStyleSheet("background-color: transparent;")
            rlay.addWidget(title_lbl, 1)

            if shortcut:
                sc_lbl = QLabel(shortcut, row)
                sc_lbl.setObjectName("shortcutBadge")
                rlay.addWidget(sc_lbl)

            self.command_list.addItem(item)
            self.command_list.setItemWidget(item, row)

        if self.command_list.count() > 0:
            self.empty_label.setVisible(False)
            self.command_list.setVisible(True)
            self.command_list.setCurrentRow(0)
        else:
            self.command_list.setVisible(False)
            self.empty_label.setText(f"No commands matching '{query.strip()}'")
            self.empty_label.setVisible(True)

    def _activate_selected(self) -> None:
        item = self.command_list.currentItem()
        if item is not None:
            self._on_item_activated(item)

    def _on_item_activated(self, item: QListWidgetItem) -> None:
        if self._activated:
            return
        cmd_id = item.data(_ROLE_COMMAND_ID)
        if isinstance(cmd_id, str):
            self._activated = True
            self.commandTriggered.emit(cmd_id)
            self.accept()


class CreateItemDialog(QDialog):
    """Styled Sigma single-field modal for New File, New Folder, or Rename with live validation."""

    def __init__(
        self,
        vfs: VirtualFileSystem,
        title: str,
        prompt: str,
        parent_dir: str,
        confirm_label: str = "Create",
        initial_text: str = "",
        allow_same_name: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("createItemDialog")
        self.setModal(True)
        self.setWindowTitle(title)
        self.setFixedWidth(420)

        self._vfs = vfs
        self._parent_dir = normalize_gui_path(parent_dir)
        self._allow_same = allow_same_name

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(10)

        hdr = QLabel(title, self)
        hdr.setObjectName("infoTitle")
        root.addWidget(hdr)

        sub = QLabel(f"{prompt}  ({self._parent_dir})", self)
        sub.setObjectName("pageSubtitle")
        root.addWidget(sub)

        self.name_input = QLineEdit(initial_text, self)
        self.name_input.setPlaceholderText("Enter name...")
        self.name_input.textChanged.connect(self._validate)
        self.name_input.returnPressed.connect(self._try_accept)
        root.addWidget(self.name_input)

        self.error_label = QLabel("", self)
        self.error_label.setObjectName("dialogValidationError")
        self.error_label.setVisible(False)
        root.addWidget(self.error_label)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)

        cancel_btn = QPushButton("Cancel", self)
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)

        self.confirm_btn = QPushButton(confirm_label, self)
        self.confirm_btn.setObjectName("primaryBtn")
        self.confirm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.confirm_btn.clicked.connect(self._try_accept)
        btn_row.addWidget(self.confirm_btn)

        root.addLayout(btn_row)

        self._validate(initial_text)
        self.name_input.setFocus()
        self.name_input.selectAll()

    def value(self) -> str:
        return self.name_input.text().strip()

    def _validate(self, text: str) -> None:
        cleaned = text.strip()
        if not cleaned:
            self.error_label.setVisible(False)
            self.confirm_btn.setEnabled(False)
            return
        if self._allow_same is not None and cleaned == self._allow_same:
            self.error_label.setVisible(False)
            self.confirm_btn.setEnabled(False)
            return

        candidate = (
            normalize_gui_path(cleaned)
            if cleaned.startswith("/")
            else join_vfs_path(self._parent_dir, cleaned)
        )
        try:
            self._vfs.stat(candidate)
            exists = True
        except MiniFSError:
            exists = False

        if exists:
            self.error_label.setText(f"'{candidate}' already exists.")
            self.error_label.setVisible(True)
            self.confirm_btn.setEnabled(False)
            return

        self.error_label.setVisible(False)
        self.confirm_btn.setEnabled(True)

    def _try_accept(self) -> None:
        if self.confirm_btn.isEnabled():
            self.accept()


class CreateSymlinkDialog(QDialog):
    """Unified Sigma modal for creating a symbolic link with Trie target autocomplete."""

    def __init__(
        self,
        vfs: VirtualFileSystem,
        parent_dir: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("createItemDialog")
        self.setModal(True)
        self.setWindowTitle("New Symbolic Link")
        self.setFixedWidth(460)

        self._vfs = vfs
        self._parent_dir = normalize_gui_path(parent_dir)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(10)

        hdr = QLabel("New Symbolic Link", self)
        hdr.setObjectName("infoTitle")
        root.addWidget(hdr)

        target_lbl = QLabel("TARGET PATH", self)
        target_lbl.setObjectName("metaKey")
        root.addWidget(target_lbl)

        self.target_input = QLineEdit(self)
        self.target_input.setPlaceholderText("/path/to/target or relative path")
        self.target_input.textEdited.connect(self._update_completions)
        self.target_input.textChanged.connect(self._validate)
        root.addWidget(self.target_input)

        self._comp_model = QStringListModel(self)
        self._completer = QCompleter(self._comp_model, self.target_input)
        self._completer.setCaseSensitivity(Qt.CaseSensitivity.CaseSensitive)
        self.target_input.setCompleter(self._completer)

        name_lbl = QLabel(f"SYMLINK NAME (in {self._parent_dir})", self)
        name_lbl.setObjectName("metaKey")
        root.addWidget(name_lbl)

        self.link_input = QLineEdit(self)
        self.link_input.setPlaceholderText("link_name")
        self.link_input.textChanged.connect(self._validate)
        self.link_input.returnPressed.connect(self._try_accept)
        root.addWidget(self.link_input)

        self.error_label = QLabel("", self)
        self.error_label.setObjectName("dialogValidationError")
        self.error_label.setVisible(False)
        root.addWidget(self.error_label)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)

        cancel_btn = QPushButton("Cancel", self)
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)

        self.create_btn = QPushButton("Create Symlink", self)
        self.create_btn.setObjectName("primaryBtn")
        self.create_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.create_btn.clicked.connect(self._try_accept)
        btn_row.addWidget(self.create_btn)

        root.addLayout(btn_row)
        self._validate()
        self.target_input.setFocus()

    def values(self) -> tuple[str, str]:
        return (self.target_input.text().strip(), self.link_input.text().strip())

    def _update_completions(self, text: str) -> None:
        prefix = text.rsplit("/", 1)[-1]
        matches = self._vfs.autocomplete(prefix)
        if text:
            matches = [p for p in matches if p.startswith(text)]
        self._comp_model.setStringList(matches)

    def _validate(self) -> None:
        target, link_name = self.values()
        if not target or not link_name:
            self.error_label.setVisible(False)
            self.create_btn.setEnabled(False)
            return

        candidate = (
            normalize_gui_path(link_name)
            if link_name.startswith("/")
            else join_vfs_path(self._parent_dir, link_name)
        )
        try:
            self._vfs.stat(candidate)
            exists = True
        except MiniFSError:
            exists = False

        if exists:
            self.error_label.setText(f"'{candidate}' already exists.")
            self.error_label.setVisible(True)
            self.create_btn.setEnabled(False)
            return

        self.error_label.setVisible(False)
        self.create_btn.setEnabled(True)

    def _try_accept(self) -> None:
        if self.create_btn.isEnabled():
            self.accept()


class RenameDialog(QDialog):
    """Styled Sigma rename modal with stem-only pre-selection and live validation."""

    def __init__(
        self,
        title: str,
        prompt: str,
        initial_text: str,
        confirm_label: str = "Rename",
        select_stem: bool = True,
        validator: Callable[[str], str | None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("createItemDialog")
        self.setModal(True)
        self.setWindowTitle(title)
        self.setFixedWidth(430)

        self._initial = initial_text
        self._validator = validator

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(10)

        hdr = QLabel(title, self)
        hdr.setObjectName("infoTitle")
        root.addWidget(hdr)

        sub = QLabel(prompt, self)
        sub.setObjectName("pageSubtitle")
        sub.setWordWrap(True)
        root.addWidget(sub)

        self.name_input = QLineEdit(initial_text, self)
        self.name_input.setPlaceholderText("Enter new name...")
        self.name_input.textChanged.connect(self._validate)
        self.name_input.returnPressed.connect(self._try_accept)
        root.addWidget(self.name_input)

        self.error_label = QLabel("", self)
        self.error_label.setObjectName("dialogValidationError")
        self.error_label.setVisible(False)
        root.addWidget(self.error_label)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)

        cancel_btn = QPushButton("Cancel", self)
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)

        self.confirm_btn = QPushButton(confirm_label, self)
        self.confirm_btn.setObjectName("primaryBtn")
        self.confirm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.confirm_btn.clicked.connect(self._try_accept)
        btn_row.addWidget(self.confirm_btn)

        root.addLayout(btn_row)
        self._validate(initial_text)
        self.name_input.setFocus()
        if select_stem and "." in initial_text and not initial_text.startswith("."):
            stem_end = initial_text.rfind(".")
            self.name_input.setSelection(0, stem_end)
        else:
            self.name_input.selectAll()

    def value(self) -> str:
        return self.name_input.text().strip()

    def _validate(self, text: str) -> None:
        cleaned = text.strip()
        if not cleaned or cleaned == self._initial:
            self.error_label.setVisible(False)
            self.confirm_btn.setEnabled(False)
            return
        if self._validator is not None:
            err = self._validator(cleaned)
            if err:
                self.error_label.setText(err)
                self.error_label.setVisible(True)
                self.confirm_btn.setEnabled(False)
                return
        self.error_label.setVisible(False)
        self.confirm_btn.setEnabled(True)

    def _try_accept(self) -> None:
        if self.confirm_btn.isEnabled():
            self.accept()

    @classmethod
    def get_text(
        cls,
        parent: QWidget | None,
        title: str,
        prompt: str,
        initial_text: str,
        confirm_label: str = "Rename",
        select_stem: bool = True,
        validator: Callable[[str], str | None] | None = None,
    ) -> tuple[str, bool]:
        dlg = cls(
            title=title,
            prompt=prompt,
            initial_text=initial_text,
            confirm_label=confirm_label,
            select_stem=select_stem,
            validator=validator,
            parent=parent,
        )
        ok = dlg.exec() == QDialog.DialogCode.Accepted
        return (dlg.value(), ok)
