"""Collapsible left Navigation Panel with live N-ary Directory Tree and Quick Access."""

from __future__ import annotations

import json
from typing import Literal

from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QDragEnterEvent,
    QDragMoveEvent,
    QDropEvent,
    QIcon,
    QPainter,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from minifs.fs.errors import MiniFSError
from minifs.fs.inode import InodeType
from minifs.fs.vfs import VirtualFileSystem
from minifs.gui.icons import icon_name_for_path, make_icon
from minifs.gui.state import MINIFS_PATH_MIME, GuiStateStore
from minifs.gui.styles import SIGMA_PALETTE
from minifs.gui.utils import is_hidden_name, join_vfs_path, normalize_gui_path

_ROLE_DIR_PATH = Qt.ItemDataRole.UserRole


def _color_dot_icon(hex_color: str, size: int = 12) -> QIcon:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(hex_color))
    painter.drawEllipse(2, 2, size - 4, size - 4)
    painter.end()
    return QIcon(pm)


class _NavTreeWidget(QTreeWidget):
    """Directory QTreeWidget accepting MINIFS_PATH_MIME drops onto folder items."""

    moveRequested = Signal(list, str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("navTree")
        self.setHeaderHidden(True)
        self.setIndentation(16)
        self.setAnimated(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DropOnly)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasFormat(MINIFS_PATH_MIME):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if event.mimeData().hasFormat(MINIFS_PATH_MIME):
            item = self.itemAt(event.position().toPoint())
            if item is not None:
                self.setCurrentItem(item)
                event.acceptProposedAction()
                return
            event.ignore()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        if event.mimeData().hasFormat(MINIFS_PATH_MIME):
            target_item = self.itemAt(event.position().toPoint())
            if target_item is None:
                event.ignore()
                return
            target_dir = target_item.data(0, _ROLE_DIR_PATH)
            if not isinstance(target_dir, str):
                event.ignore()
                return
            raw = bytes(event.mimeData().data(MINIFS_PATH_MIME)).decode("utf-8", errors="ignore")
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError:
                event.ignore()
                return
            if not isinstance(parsed, list):
                event.ignore()
                return
            src_paths = [normalize_gui_path(str(p)) for p in parsed if isinstance(p, str)]
            if src_paths:
                self.moveRequested.emit(src_paths, normalize_gui_path(target_dir))
                event.acceptProposedAction()
                return
        super().dropEvent(event)


class NavigationPanel(QWidget):
    """Collapsible 260px left panel switching between Directory Tree and Quick Access."""

    navigateRequested = Signal(str)
    moveRequested = Signal(list, str)
    contextMenuRequested = Signal(str, QPoint)
    tagFilterSelected = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("navigationPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setMinimumWidth(190)
        self.setMaximumWidth(380)
        self.resize(272, 600)

        self._mode: Literal["tree", "quick"] = "tree"
        self._fav_expanded = True
        self._tag_expanded = True
        self._expanded_paths: set[str] = {"/"}
        self._favorite_buttons: list[QPushButton] = []
        self._tag_buttons: list[QPushButton] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(10)

        # Top Segmented Switcher (40px)
        track = QFrame(self)
        track.setObjectName("segmentedTrack")
        track.setFixedHeight(40)
        track_lay = QHBoxLayout(track)
        track_lay.setContentsMargins(3, 3, 3, 3)
        track_lay.setSpacing(4)

        self.tree_tab_btn = QPushButton("Tree", track)
        self.tree_tab_btn.setObjectName("segmentedBtn")
        self.tree_tab_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tree_tab_btn.clicked.connect(lambda: self.set_mode("tree"))
        track_lay.addWidget(self.tree_tab_btn, 1)

        self.quick_tab_btn = QPushButton("Quick Access", track)
        self.quick_tab_btn.setObjectName("segmentedBtn")
        self.quick_tab_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.quick_tab_btn.clicked.connect(lambda: self.set_mode("quick"))
        track_lay.addWidget(self.quick_tab_btn, 1)

        root.addWidget(track)

        # Stacked content
        self.stack = QStackedWidget(self)
        root.addWidget(self.stack, 1)

        # Page 0: Directory Tree
        self.tree = _NavTreeWidget(self.stack)
        self.tree.itemClicked.connect(self._on_tree_item_clicked)
        self.tree.itemExpanded.connect(self._on_item_expanded)
        self.tree.itemCollapsed.connect(self._on_item_collapsed)
        self.tree.moveRequested.connect(self.moveRequested.emit)
        self.tree.customContextMenuRequested.connect(self._on_tree_context_menu)
        self.stack.addWidget(self.tree)

        # Page 1: Quick Access (Favorites + Tagged)
        self._quick_scroll = QScrollArea(self.stack)
        self._quick_scroll.setObjectName("railScrollArea")
        self._quick_scroll.setWidgetResizable(True)
        self._quick_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._quick_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self._quick_container = QWidget(self._quick_scroll)
        self._quick_container.setObjectName("railScrollContent")
        quick_lay = QVBoxLayout(self._quick_container)
        quick_lay.setContentsMargins(0, 2, 0, 8)
        quick_lay.setSpacing(6)

        self.fav_section_btn = QPushButton("FAVORITES (0)", self._quick_container)
        self.fav_section_btn.setObjectName("quickAccessSectionBtn")
        self.fav_section_btn.setIcon(make_icon("chevron_down", SIGMA_PALETTE["text_muted"], 12))
        self.fav_section_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fav_section_btn.clicked.connect(self._toggle_favorites_section)
        quick_lay.addWidget(self.fav_section_btn)

        self._fav_list_box = QWidget(self._quick_container)
        self._fav_list_lay = QVBoxLayout(self._fav_list_box)
        self._fav_list_lay.setContentsMargins(4, 0, 0, 4)
        self._fav_list_lay.setSpacing(2)
        quick_lay.addWidget(self._fav_list_box)

        self.tag_section_btn = QPushButton("TAGGED (0)", self._quick_container)
        self.tag_section_btn.setObjectName("quickAccessSectionBtn")
        self.tag_section_btn.setIcon(make_icon("chevron_down", SIGMA_PALETTE["text_muted"], 12))
        self.tag_section_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tag_section_btn.clicked.connect(self._toggle_tagged_section)
        quick_lay.addWidget(self.tag_section_btn)

        self._tag_list_box = QWidget(self._quick_container)
        self._tag_list_lay = QVBoxLayout(self._tag_list_box)
        self._tag_list_lay.setContentsMargins(4, 0, 0, 4)
        self._tag_list_lay.setSpacing(2)
        quick_lay.addWidget(self._tag_list_box)

        quick_lay.addStretch(1)
        self._quick_scroll.setWidget(self._quick_container)
        self.stack.addWidget(self._quick_scroll)

        self.set_mode("tree")

    def mode(self) -> Literal["tree", "quick"]:
        return self._mode

    def set_mode(self, mode: Literal["tree", "quick"]) -> None:
        self._mode = mode
        self.stack.setCurrentIndex(0 if mode == "tree" else 1)
        self._set_active_prop(self.tree_tab_btn, mode == "tree")
        self._set_active_prop(self.quick_tab_btn, mode == "quick")

    def _set_active_prop(self, btn: QPushButton, active: bool) -> None:
        btn.setProperty("active", "true" if active else "false")
        btn.style().unpolish(btn)
        btn.style().polish(btn)

    def _toggle_favorites_section(self) -> None:
        self._fav_expanded = not self._fav_expanded
        self._fav_list_box.setVisible(self._fav_expanded)
        icon_name = "chevron_down" if self._fav_expanded else "chevron_right"
        self.fav_section_btn.setIcon(make_icon(icon_name, SIGMA_PALETTE["text_muted"], 12))

    def _toggle_tagged_section(self) -> None:
        self._tag_expanded = not self._tag_expanded
        self._tag_list_box.setVisible(self._tag_expanded)
        icon_name = "chevron_down" if self._tag_expanded else "chevron_right"
        self.tag_section_btn.setIcon(make_icon(icon_name, SIGMA_PALETTE["text_muted"], 12))

    def refresh(
        self,
        vfs: VirtualFileSystem,
        state: GuiStateStore,
        active_path: str,
    ) -> None:
        """Rebuild Directory Tree and Quick Access sections from live `vfs` and `state`."""
        norm_active = normalize_gui_path(active_path)
        show_hidden = state.prefs.show_hidden
        self._refresh_tree(vfs, norm_active, show_hidden)
        self._refresh_quick_access(vfs, state, norm_active)

    def _refresh_tree(
        self,
        vfs: VirtualFileSystem,
        active_path: str,
        show_hidden: bool,
    ) -> None:
        self.tree.blockSignals(True)
        try:
            self.tree.clear()

            root_item = QTreeWidgetItem(["/"])
            root_item.setData(0, _ROLE_DIR_PATH, "/")
            root_item.setIcon(0, make_icon("drive", SIGMA_PALETTE["accent_teal"], 15))
            self.tree.addTopLevelItem(root_item)

            target_item: QTreeWidgetItem | None = root_item if active_path == "/" else None
            visited: set[str] = {"/"}

            def _populate(parent_item: QTreeWidgetItem, dir_path: str) -> None:
                nonlocal target_item
                try:
                    entries = vfs.ls_detailed(dir_path)
                except MiniFSError:
                    return
                for name, inode in entries:
                    if inode.inode_type is not InodeType.DIR:
                        continue
                    if not show_hidden and is_hidden_name(name):
                        continue
                    child_path = join_vfs_path(dir_path, name)
                    if child_path in visited:
                        continue
                    visited.add(child_path)

                    child_item = QTreeWidgetItem([name])
                    child_item.setData(0, _ROLE_DIR_PATH, child_path)
                    child_item.setIcon(
                        0,
                        make_icon("folder", SIGMA_PALETTE["accent_blue"], 15),
                    )
                    parent_item.addChild(child_item)
                    if child_path == active_path:
                        target_item = child_item

                    _populate(child_item, child_path)
                    if child_path in self._expanded_paths or active_path.startswith(
                        f"{child_path}/"
                    ):
                        child_item.setExpanded(True)

            _populate(root_item, "/")
            root_item.setExpanded(True)
            if target_item is not None:
                self.tree.setCurrentItem(target_item)
        finally:
            self.tree.blockSignals(False)

    def _refresh_quick_access(
        self,
        vfs: VirtualFileSystem,
        state: GuiStateStore,
        active_path: str,
    ) -> None:
        self._clear_layout(self._fav_list_lay)
        self._favorite_buttons.clear()

        visible_favs = state.visible_favorites(vfs)
        self.fav_section_btn.setText(f"FAVORITES ({len(visible_favs)})")
        if not visible_favs:
            empty_fav = QLabel("No favorites yet", self._fav_list_box)
            empty_fav.setObjectName("pageSubtitle")
            self._fav_list_lay.addWidget(empty_fav)
        else:
            for fav_path in visible_favs:
                try:
                    info = vfs.stat(fav_path)
                    itype = InodeType(str(info.get("type", "file")))
                except (MiniFSError, ValueError):
                    itype = InodeType.FILE
                label = "/" if fav_path == "/" else fav_path.rsplit("/", 1)[-1]
                icon_name = icon_name_for_path(label, itype)
                btn = QPushButton(
                    make_icon(icon_name, None, 14),
                    f" {label}",
                    self._fav_list_box,
                )
                btn.setObjectName("quickAccessItemBtn")
                btn.setToolTip(fav_path)
                btn.setProperty("active", "true" if fav_path == active_path else "false")
                btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.clicked.connect(
                    lambda _checked=False, p=fav_path: self.navigateRequested.emit(p)
                )
                self._fav_list_lay.addWidget(btn)
                self._favorite_buttons.append(btn)

        self._clear_layout(self._tag_list_lay)
        self._tag_buttons.clear()

        tags = state.all_tags()
        visible_tagged = state.visible_tagged_paths(vfs)
        self.tag_section_btn.setText(f"TAGGED ({len(visible_tagged)})")
        if not tags:
            empty_tag = QLabel("No tags defined", self._tag_list_box)
            empty_tag.setObjectName("pageSubtitle")
            self._tag_list_lay.addWidget(empty_tag)
        else:
            for tag_name, tag_color in tags.items():
                count = len(state.visible_tagged_paths(vfs, tag_filter=tag_name))
                btn = QPushButton(
                    _color_dot_icon(tag_color, 12),
                    f" {tag_name} ({count})",
                    self._tag_list_box,
                )
                btn.setObjectName("quickAccessItemBtn")
                btn.setIconSize(QSize(12, 12))
                btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.clicked.connect(
                    lambda _checked=False, t=tag_name: self.tagFilterSelected.emit(t)
                )
                self._tag_list_lay.addWidget(btn)
                self._tag_buttons.append(btn)

    def favorite_buttons(self) -> list[QPushButton]:
        return list(self._favorite_buttons)

    def tag_buttons(self) -> list[QPushButton]:
        return list(self._tag_buttons)

    def _clear_layout(self, layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

    def _on_tree_item_clicked(self, item: QTreeWidgetItem, _col: int) -> None:
        path = item.data(0, _ROLE_DIR_PATH)
        if isinstance(path, str):
            self.navigateRequested.emit(path)

    def _on_item_expanded(self, item: QTreeWidgetItem) -> None:
        path = item.data(0, _ROLE_DIR_PATH)
        if isinstance(path, str):
            self._expanded_paths.add(path)

    def _on_item_collapsed(self, item: QTreeWidgetItem) -> None:
        path = item.data(0, _ROLE_DIR_PATH)
        if isinstance(path, str) and path != "/":
            self._expanded_paths.discard(path)

    def _on_tree_context_menu(self, pos: QPoint) -> None:
        item = self.tree.itemAt(pos)
        if item is None:
            return
        path = item.data(0, _ROLE_DIR_PATH)
        if isinstance(path, str):
            self.contextMenuRequested.emit(path, self.tree.viewport().mapToGlobal(pos))
