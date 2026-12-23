"""Sigma Dashboard Page wired to Favorites, Tags, Top-K Max-Heap du, and LRU Cache."""

from __future__ import annotations

from typing import Literal

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPixmap, QResizeEvent
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from minifs.fs.errors import MiniFSError
from minifs.fs.inode import InodeType
from minifs.fs.vfs import VirtualFileSystem
from minifs.gui.icons import icon_name_for_path, make_badge_pixmap, make_icon
from minifs.gui.modals import RenameDialog
from minifs.gui.state import DEFAULT_TAG_COLORS, GuiStateStore
from minifs.gui.styles import SIGMA_PALETTE
from minifs.gui.utils import compute_dir_stats, format_bytes

DashboardCategory = Literal["favorites", "tagged", "largest", "recent"]


def _dot_pixmap(hex_color: str, size: int = 10) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(hex_color))
    painter.drawEllipse(1, 1, size - 2, size - 2)
    painter.end()
    return pm


class _DashStatCard(QFrame):
    """Clickable category stat card (Favorites, Tagged, Largest Files, Recently Viewed)."""

    clicked = Signal()

    def __init__(
        self,
        category: DashboardCategory,
        title: str,
        subtitle: str,
        icon_name: str,
        icon_color: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("dashStatCard")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setProperty("active", "false")
        self.setFixedHeight(104)
        self.setMinimumWidth(175)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.category = category

        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(14)

        icon_lbl = QLabel(self)
        icon_lbl.setPixmap(make_badge_pixmap(icon_name, icon_color, box_size=44, icon_size=22))
        icon_lbl.setFixedSize(44, 44)
        lay.addWidget(icon_lbl, 0, Qt.AlignmentFlag.AlignVCenter)

        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(4)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        self.title_label = QLabel(title, self)
        self.title_label.setObjectName("cardTitle")
        self.title_label.setMinimumWidth(0)
        top_row.addWidget(self.title_label)
        top_row.addStretch(1)
        self.count_label = QLabel("0", self)
        self.count_label.setObjectName("dashStatCount")
        top_row.addWidget(self.count_label)
        col.addLayout(top_row)

        self.sub_label = QLabel(subtitle, self)
        self.sub_label.setObjectName("cardMeta")
        self.sub_label.setMinimumWidth(0)
        self.sub_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.sub_label.setToolTip(subtitle)
        col.addWidget(self.sub_label)
        lay.addLayout(col, 1)

    def set_active(self, active: bool) -> None:
        self.setProperty("active", "true" if active else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def set_count(self, count: int) -> None:
        self.count_label.setText(str(count))

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self.rect().contains(event.position().toPoint())
        ):
            self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class _DashItemCard(QFrame):
    """Rich Dashboard item card with icon, path, size, rank/tags, and quick actions."""

    openRequested = Signal(str)
    revealRequested = Signal(str)
    favoriteRequested = Signal(str)

    def __init__(
        self,
        path: str,
        name: str,
        inode_type: InodeType,
        size_bytes: int,
        is_favorite: bool,
        rank_badge: str | None = None,
        tags: list[tuple[str, str]] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("dashItemCard")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setMinimumHeight(74)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.path = path

        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(14)

        icon_name = icon_name_for_path(name, inode_type)
        icon_lbl = QLabel(self)
        icon_lbl.setPixmap(make_badge_pixmap(icon_name, None, box_size=40, icon_size=20))
        icon_lbl.setFixedSize(40, 40)
        lay.addWidget(icon_lbl)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(2)

        top_line = QHBoxLayout()
        top_line.setContentsMargins(0, 0, 0, 0)
        top_line.setSpacing(6)

        name_lbl = QLabel(name, self)
        name_lbl.setObjectName("cardTitle")
        name_lbl.setMinimumWidth(0)
        name_lbl.setToolTip(name)
        top_line.addWidget(name_lbl)

        if rank_badge:
            rb = QLabel(rank_badge, self)
            rb.setObjectName("tagChip")
            rb.setStyleSheet(
                f"border-color: {SIGMA_PALETTE['accent_teal']}; "
                f"color: {SIGMA_PALETTE['accent_teal']};"
            )
            top_line.addWidget(rb)

        for tname, tcolor in (tags or [])[:3]:
            chip = QLabel(tname, self)
            chip.setObjectName("tagChip")
            chip.setStyleSheet(f"border-color: {tcolor};")
            top_line.addWidget(chip)

        top_line.addStretch(1)
        text_col.addLayout(top_line)

        meta_text = f"{path} · {format_bytes(size_bytes)}"
        meta_lbl = QLabel(meta_text, self)
        meta_lbl.setObjectName("cardMeta")
        meta_lbl.setMinimumWidth(0)
        meta_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        meta_lbl.setToolTip(meta_text)
        text_col.addWidget(meta_lbl)
        lay.addLayout(text_col, 1)

        open_btn = QPushButton("Open", self)
        open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_btn.clicked.connect(lambda: self.openRequested.emit(path))
        lay.addWidget(open_btn)

        reveal_btn = QPushButton("Reveal", self)
        reveal_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        reveal_btn.clicked.connect(lambda: self.revealRequested.emit(path))
        lay.addWidget(reveal_btn)

        fav_btn = QToolButton(self)
        fav_btn.setObjectName("paneNavBtn")
        fav_btn.setFixedSize(28, 28)
        fav_btn.setIcon(
            make_icon(
                "star_filled" if is_favorite else "star",
                SIGMA_PALETTE["accent_warning"] if is_favorite else SIGMA_PALETTE["text_muted"],
                15,
            )
        )
        fav_btn.setToolTip("Toggle Favorite")
        fav_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        fav_btn.clicked.connect(lambda: self.favoriteRequested.emit(path))
        lay.addWidget(fav_btn)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.openRequested.emit(self.path)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class DashboardPage(QWidget):
    """Dashboard page surfacing Favorites, Tagged items + Tag Manager, Top-K du, and LRU."""

    openInNavigatorRequested = Signal(str)
    openFileRequested = Signal(str)
    openNavigatorRequested = Signal()
    favoriteToggled = Signal(str)
    tagCreated = Signal(str, str)
    tagRenamed = Signal(str, str)
    tagDeleted = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("dashboardPage")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._active_category: DashboardCategory = "favorites"
        self._type_filter: Literal["all", "folders", "files"] = "all"
        self._layout_mode: Literal["list", "grid"] = "list"
        self._sort_mode: str = "default"
        self._tag_filter: str | None = None
        self._selected_swatch: str = DEFAULT_TAG_COLORS[0]
        self._vfs: VirtualFileSystem | None = None
        self._state: GuiStateStore | None = None

        self._item_cards: list[_DashItemCard] = []
        self._swatch_buttons: list[tuple[str, QToolButton]] = []
        self._stat_cols: int = 4
        self._item_cols: int = 1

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

        # 1. Header Banner
        title = QLabel("Dashboard", self._content)
        title.setObjectName("pageTitle")
        layout.addWidget(title)

        subtitle = QLabel(
            "Quick access to your favorite, tagged, largest, and recently viewed items",
            self._content,
        )
        subtitle.setObjectName("pageSubtitle")
        layout.addWidget(subtitle)

        # 2. 4 Stat Filter Cards (reflows 4x1 wide / 2x2 narrow)
        self._stat_grid = QGridLayout()
        self._stat_grid.setContentsMargins(0, 0, 0, 0)
        self._stat_grid.setHorizontalSpacing(12)
        self._stat_grid.setVerticalSpacing(12)

        self.favorites_card = _DashStatCard(
            "favorites",
            "Favorites",
            "Starred paths",
            "star_filled",
            SIGMA_PALETTE["accent_warning"],
            self._content,
        )
        self.tagged_card = _DashStatCard(
            "tagged",
            "Tagged",
            "Color-labeled items",
            "tag",
            SIGMA_PALETTE["accent_purple"],
            self._content,
        )
        self.largest_card = _DashStatCard(
            "largest",
            "Largest Files",
            "Top-K Max-Heap du",
            "expand",
            SIGMA_PALETTE["accent_blue"],
            self._content,
        )
        self.recent_card = _DashStatCard(
            "recent",
            "Recently Viewed",
            "Live LRU Cache MRU",
            "clock",
            SIGMA_PALETTE["accent_teal"],
            self._content,
        )

        self._stat_cards: dict[DashboardCategory, _DashStatCard] = {
            "favorites": self.favorites_card,
            "tagged": self.tagged_card,
            "largest": self.largest_card,
            "recent": self.recent_card,
        }
        for cat, card in self._stat_cards.items():
            card.clicked.connect(lambda c=cat: self.set_active_category(c))
        self._relayout_stat_cards(cols=4)

        layout.addLayout(self._stat_grid)

        # 3. Sub-Header & Controls
        controls_row = QHBoxLayout()
        controls_row.setContentsMargins(0, 4, 0, 0)
        controls_row.setSpacing(10)

        self.section_title_label = QLabel("Favorites", self._content)
        self.section_title_label.setObjectName("infoTitle")
        controls_row.addWidget(self.section_title_label)

        self.active_tag_chip = QPushButton("", self._content)
        self.active_tag_chip.setObjectName("activeTagFilterChip")
        self.active_tag_chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.active_tag_chip.setToolTip("Clear tag filter")
        self.active_tag_chip.setVisible(False)
        self.active_tag_chip.clicked.connect(lambda: self._set_tag_filter(None))
        controls_row.addWidget(self.active_tag_chip)

        controls_row.addStretch(1)

        # Type Filter Pills (All | Folders | Files)
        pill_track = QFrame(self._content)
        pill_track.setObjectName("segmentedTrack")
        pill_lay = QHBoxLayout(pill_track)
        pill_lay.setContentsMargins(3, 3, 3, 3)
        pill_lay.setSpacing(3)

        self.filter_all_btn = self._make_filter_pill("All", "all", pill_track)
        self.filter_folders_btn = self._make_filter_pill("Folders", "folders", pill_track)
        self.filter_files_btn = self._make_filter_pill("Files", "files", pill_track)
        pill_lay.addWidget(self.filter_all_btn)
        pill_lay.addWidget(self.filter_folders_btn)
        pill_lay.addWidget(self.filter_files_btn)
        controls_row.addWidget(pill_track)

        self.view_toggle_btn = QToolButton(self._content)
        self.view_toggle_btn.setObjectName("toolbarIconBtn")
        self.view_toggle_btn.setFixedSize(32, 32)
        self.view_toggle_btn.setIcon(make_icon("grid_view", SIGMA_PALETTE["text_secondary"], 16))
        self.view_toggle_btn.setToolTip("Toggle List / Grid layout")
        self.view_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.view_toggle_btn.clicked.connect(self._toggle_layout_mode)
        controls_row.addWidget(self.view_toggle_btn)

        self.sort_combo = QComboBox(self._content)
        self.sort_combo.addItem("Default Order", "default")
        self.sort_combo.addItem("Name (A-Z)", "name")
        self.sort_combo.addItem("Size (Largest)", "size")
        self.sort_combo.currentIndexChanged.connect(self._on_sort_changed)
        controls_row.addWidget(self.sort_combo)

        layout.addLayout(controls_row)

        # 4. Content Area: Optional Tag Manager Card + Item Cards Grid
        body_row = QHBoxLayout()
        body_row.setContentsMargins(0, 0, 0, 0)
        body_row.setSpacing(14)

        self.tag_manager_card = QFrame(self._content)
        self.tag_manager_card.setObjectName("settingsCard")
        self.tag_manager_card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.tag_manager_card.setMinimumWidth(240)
        self.tag_manager_card.setMaximumWidth(310)
        tm_lay = QVBoxLayout(self.tag_manager_card)
        tm_lay.setContentsMargins(14, 14, 14, 14)
        tm_lay.setSpacing(10)

        tm_hdr = QLabel("TAG MANAGER", self.tag_manager_card)
        tm_hdr.setObjectName("sectionHeader")
        tm_lay.addWidget(tm_hdr)

        self.tag_input = QLineEdit(self.tag_manager_card)
        self.tag_input.setPlaceholderText("Search / create tag...")
        self.tag_input.textChanged.connect(self._rebuild_tag_manager_rows)
        self.tag_input.returnPressed.connect(self._on_create_tag_clicked)
        tm_lay.addWidget(self.tag_input)

        swatch_row = QHBoxLayout()
        swatch_row.setContentsMargins(0, 0, 0, 0)
        swatch_row.setSpacing(6)
        for color in DEFAULT_TAG_COLORS:
            sw = QToolButton(self.tag_manager_card)
            sw.setFixedSize(22, 22)
            sw.setIcon(make_icon("check", "#ffffff", 11))
            sw.setIconSize(QSize(11, 11))
            sw.setCursor(Qt.CursorShape.PointingHandCursor)
            sw.clicked.connect(lambda _checked=False, c=color: self._select_swatch(c))
            swatch_row.addWidget(sw)
            self._swatch_buttons.append((color, sw))
        swatch_row.addStretch(1)

        self.create_tag_btn = QPushButton("Create", self.tag_manager_card)
        self.create_tag_btn.setObjectName("primaryBtn")
        self.create_tag_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.create_tag_btn.clicked.connect(self._on_create_tag_clicked)
        swatch_row.addWidget(self.create_tag_btn)
        tm_lay.addLayout(swatch_row)

        self.all_tags_filter_btn = QPushButton("Show All Tagged", self.tag_manager_card)
        self.all_tags_filter_btn.setObjectName("quickAccessItemBtn")
        self.all_tags_filter_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.all_tags_filter_btn.clicked.connect(lambda: self._set_tag_filter(None))
        tm_lay.addWidget(self.all_tags_filter_btn)

        self._tag_rows_box = QWidget(self.tag_manager_card)
        self._tag_rows_lay = QVBoxLayout(self._tag_rows_box)
        self._tag_rows_lay.setContentsMargins(0, 0, 0, 0)
        self._tag_rows_lay.setSpacing(4)
        tm_lay.addWidget(self._tag_rows_box)
        tm_lay.addStretch(1)

        body_row.addWidget(self.tag_manager_card, 0, Qt.AlignmentFlag.AlignTop)

        self._items_host = QWidget(self._content)
        self._items_grid = QGridLayout(self._items_host)
        self._items_grid.setContentsMargins(0, 0, 0, 0)
        self._items_grid.setHorizontalSpacing(12)
        self._items_grid.setVerticalSpacing(10)
        body_row.addWidget(self._items_host, 1, Qt.AlignmentFlag.AlignTop)

        layout.addLayout(body_row, 1)
        self._scroll.setWidget(self._content)
        root.addWidget(self._scroll)

        self._select_swatch(DEFAULT_TAG_COLORS[0])
        self._update_filter_pills()
        self.set_active_category("favorites")

    def _relayout_stat_cards(self, cols: int) -> None:
        self._stat_cols = cols
        while self._stat_grid.count():
            self._stat_grid.takeAt(0)
        for c in range(4):
            self._stat_grid.setColumnStretch(c, 1 if c < cols else 0)
        for idx, card in enumerate(self._stat_cards.values()):
            self._stat_grid.addWidget(card, idx // cols, idx % cols)

    def _compute_item_cols(self, width: int) -> int:
        if self._layout_mode != "grid":
            return 1
        threshold = 1080 if self._active_category == "tagged" else 860
        return 2 if width >= threshold else 1

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        w = event.size().width()
        new_stat_cols = 4 if w >= 1020 else 2
        if new_stat_cols != self._stat_cols:
            self._relayout_stat_cards(new_stat_cols)
        new_item_cols = self._compute_item_cols(w)
        if new_item_cols != self._item_cols and self._item_cards:
            self._relayout_item_cards(new_item_cols)

    def _relayout_item_cards(self, cols: int) -> None:
        self._item_cols = cols
        while self._items_grid.count():
            self._items_grid.takeAt(0)
        for c in range(2):
            self._items_grid.setColumnStretch(c, 1 if c < cols else 0)
        for idx, card in enumerate(self._item_cards):
            self._items_grid.addWidget(card, idx // cols, idx % cols)

    def _make_filter_pill(
        self,
        label: str,
        key: Literal["all", "folders", "files"],
        parent: QWidget,
    ) -> QPushButton:
        btn = QPushButton(label, parent)
        btn.setObjectName("segmentedBtn")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(lambda: self._set_type_filter(key))
        return btn

    def active_category(self) -> DashboardCategory:
        return self._active_category

    def set_active_category(self, cat: DashboardCategory) -> None:
        self._active_category = cat
        for key, card in self._stat_cards.items():
            card.set_active(key == cat)

        titles = {
            "favorites": "Favorites",
            "tagged": "Tagged Items",
            "largest": "Largest Files (Top-K Max-Heap)",
            "recent": "Recently Viewed (LRU Cache)",
        }
        self.section_title_label.setText(titles[cat])
        self.tag_manager_card.setVisible(cat == "tagged")
        is_file_only = cat in ("largest", "recent")
        self.filter_folders_btn.setEnabled(not is_file_only)
        self.filter_folders_btn.setToolTip(
            "Folders are not tracked in this view" if is_file_only else "Show only folders"
        )
        if is_file_only and self._type_filter == "folders":
            self._type_filter = "all"
            self._update_filter_pills()
        self._update_active_tag_chip()
        if self._vfs is not None and self._state is not None:
            self._render_category()

    def _set_type_filter(self, key: Literal["all", "folders", "files"]) -> None:
        self._type_filter = key
        self._update_filter_pills()
        if self._vfs is not None and self._state is not None:
            self._render_category()

    def _update_filter_pills(self) -> None:
        mapping = {
            "all": self.filter_all_btn,
            "folders": self.filter_folders_btn,
            "files": self.filter_files_btn,
        }
        for key, btn in mapping.items():
            btn.setProperty("active", "true" if key == self._type_filter else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _toggle_layout_mode(self) -> None:
        self._layout_mode = "grid" if self._layout_mode == "list" else "list"
        self.view_toggle_btn.setIcon(
            make_icon(
                "list_view" if self._layout_mode == "grid" else "grid_view",
                SIGMA_PALETTE["text_secondary"],
                16,
            )
        )
        if self._vfs is not None and self._state is not None:
            self._render_category()

    def _on_sort_changed(self) -> None:
        data = self.sort_combo.currentData()
        if isinstance(data, str):
            self._sort_mode = data
            if self._vfs is not None and self._state is not None:
                self._render_category()

    def _select_swatch(self, hex_color: str) -> None:
        self._selected_swatch = hex_color
        for color, btn in self._swatch_buttons:
            is_sel = color == hex_color
            border = "#ffffff" if is_sel else SIGMA_PALETTE["border_subtle"]
            btn.setStyleSheet(
                f"background-color: {color}; border: 2px solid {border}; border-radius: 11px;"
            )
            btn.setIcon(
                make_icon("check", "#ffffff", 11)
                if is_sel
                else make_icon("check", color, 1)
            )

    def _on_create_tag_clicked(self) -> None:
        name = self.tag_input.text().strip()
        if not name:
            return
        self.tag_input.clear()
        self.tagCreated.emit(name, self._selected_swatch)

    def _set_tag_filter(self, tag_name: str | None) -> None:
        self._tag_filter = tag_name
        self._update_active_tag_chip()
        if self._vfs is not None and self._state is not None:
            self._render_category()

    def _update_active_tag_chip(self) -> None:
        show = self._active_category == "tagged" and self._tag_filter is not None
        self.active_tag_chip.setVisible(show)
        if show and self._tag_filter is not None:
            self.active_tag_chip.setText(f"Tag: {self._tag_filter} ×")

    def _reset_filters(self) -> None:
        self._type_filter = "all"
        self._tag_filter = None
        self._update_filter_pills()
        self._update_active_tag_chip()
        if self._vfs is not None and self._state is not None:
            self._render_category()

    def _prompt_rename_tag(self, old_name: str) -> None:
        existing = set(self._state.all_tags().keys()) if self._state is not None else set()

        def _validate(candidate: str) -> str | None:
            if candidate != old_name and candidate in existing:
                return f"Tag '{candidate}' already exists."
            return None

        new_name, ok = RenameDialog.get_text(
            self,
            title="Rename Tag",
            prompt=f"New name for '{old_name}':",
            initial_text=old_name,
            confirm_label="Rename Tag",
            select_stem=False,
            validator=_validate,
        )
        if ok and new_name.strip() and new_name.strip() != old_name:
            clean_new = new_name.strip()
            if self._tag_filter == old_name:
                self._tag_filter = clean_new
            self.tagRenamed.emit(old_name, clean_new)

    def refresh(self, vfs: VirtualFileSystem, state: GuiStateStore) -> None:
        """Refresh all 4 stat counts, Tag Manager, and active category item cards."""
        self._vfs = vfs
        self._state = state

        favs = state.visible_favorites(vfs)
        tagged = state.visible_tagged_paths(vfs)
        largest = vfs.du("/", top=20, by="size")
        mru = list(vfs.stats()["cache_mru_to_lru"])  # type: ignore[arg-type]

        self.favorites_card.set_count(len(favs))
        self.tagged_card.set_count(len(tagged))
        self.largest_card.set_count(len(largest))
        self.recent_card.set_count(len(mru))

        self._render_category()

    def _rebuild_tag_manager_rows(self) -> None:
        while self._tag_rows_lay.count():
            item = self._tag_rows_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        if self._state is None or self._vfs is None:
            return

        needle = self.tag_input.text().strip().lower()
        tags = self._state.all_tags()
        self.all_tags_filter_btn.setProperty(
            "active", "true" if self._tag_filter is None else "false"
        )
        self.all_tags_filter_btn.style().unpolish(self.all_tags_filter_btn)
        self.all_tags_filter_btn.style().polish(self.all_tags_filter_btn)

        for tag_name, tag_color in tags.items():
            if needle and needle not in tag_name.lower():
                continue
            count = len(self._state.visible_tagged_paths(self._vfs, tag_filter=tag_name))
            row = QWidget(self._tag_rows_box)
            rlay = QHBoxLayout(row)
            rlay.setContentsMargins(0, 0, 0, 0)
            rlay.setSpacing(4)

            dot = QLabel(row)
            dot.setPixmap(_dot_pixmap(tag_color, 10))
            dot.setFixedSize(12, 12)
            rlay.addWidget(dot)

            sel_btn = QPushButton(f"{tag_name} ({count})", row)
            sel_btn.setObjectName("quickAccessItemBtn")
            sel_btn.setProperty(
                "active", "true" if self._tag_filter == tag_name else "false"
            )
            sel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            sel_btn.clicked.connect(
                lambda _checked=False, t=tag_name: self._set_tag_filter(t)
            )
            rlay.addWidget(sel_btn, 1)

            ren_btn = QToolButton(row)
            ren_btn.setObjectName("paneNavBtn")
            ren_btn.setFixedSize(22, 22)
            ren_btn.setIcon(make_icon("edit", SIGMA_PALETTE["text_muted"], 12))
            ren_btn.setToolTip(f"Rename '{tag_name}'")
            ren_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            ren_btn.clicked.connect(
                lambda _checked=False, t=tag_name: self._prompt_rename_tag(t)
            )
            rlay.addWidget(ren_btn)

            del_btn = QToolButton(row)
            del_btn.setObjectName("paneNavBtn")
            del_btn.setFixedSize(22, 22)
            del_btn.setIcon(make_icon("trash", SIGMA_PALETTE["accent_danger"], 12))
            del_btn.setToolTip(f"Delete '{tag_name}'")
            del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            del_btn.clicked.connect(lambda _checked=False, t=tag_name: self.tagDeleted.emit(t))
            rlay.addWidget(del_btn)

            self._tag_rows_lay.addWidget(row)

    def _render_category(self) -> None:
        while self._items_grid.count():
            item = self._items_grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self._item_cards.clear()

        if self._vfs is None or self._state is None:
            return

        if (
            self._tag_filter is not None
            and self._tag_filter not in self._state.all_tags()
        ):
            self._tag_filter = None
        self._update_active_tag_chip()

        if self._active_category == "tagged":
            self._rebuild_tag_manager_rows()

        vfs = self._vfs
        state = self._state
        all_tags = state.all_tags()
        records: list[dict[str, object]] = []

        if self._active_category == "favorites":
            for path in state.visible_favorites(vfs):
                rec = self._build_record(vfs, state, all_tags, path)
                if rec is not None:
                    records.append(rec)

        elif self._active_category == "tagged":
            for path, _tag_names in state.visible_tagged_paths(vfs, tag_filter=self._tag_filter):
                rec = self._build_record(vfs, state, all_tags, path)
                if rec is not None:
                    records.append(rec)

        elif self._active_category == "largest":
            for idx, (path, size_bytes, _mtime) in enumerate(vfs.du("/", top=20, by="size")):
                rec = self._build_record(
                    vfs,
                    state,
                    all_tags,
                    path,
                    size_override=size_bytes,
                    rank_badge=f"#{idx + 1}",
                )
                if rec is not None:
                    records.append(rec)

        else:
            # "recent": live MRU list strictly via cache_mru_to_lru
            mru_keys = list(vfs.stats()["cache_mru_to_lru"])  # type: ignore[arg-type]
            for idx, raw_path in enumerate(mru_keys):
                path = str(raw_path)
                rec = self._build_record(
                    vfs,
                    state,
                    all_tags,
                    path,
                    rank_badge=f"MRU #{idx + 1}",
                )
                if rec is not None:
                    records.append(rec)

        # Apply type filter
        if self._type_filter == "folders":
            records = [r for r in records if r["inode_type"] is InodeType.DIR]
        elif self._type_filter == "files":
            records = [r for r in records if r["inode_type"] is not InodeType.DIR]

        # Apply sort
        if self._sort_mode == "name":
            records.sort(key=lambda r: str(r["name"]).lower())
        elif self._sort_mode == "size":
            records.sort(key=lambda r: int(r["size"]), reverse=True)  # type: ignore[arg-type]

        if not records:
            self._items_grid.setColumnStretch(0, 1)
            self._items_grid.setColumnStretch(1, 0)
            empty_box = QFrame(self._items_host)
            empty_box.setObjectName("settingsCard")
            empty_box.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            elay = QVBoxLayout(empty_box)
            elay.setContentsMargins(24, 28, 24, 28)
            elay.setSpacing(8)

            copy_map = {
                "favorites": (
                    "star",
                    SIGMA_PALETTE["accent_warning"],
                    "No favorites yet",
                    "Star files or folders in Navigator to pin them here for quick access.",
                ),
                "tagged": (
                    "tag",
                    SIGMA_PALETTE["accent_purple"],
                    "No tagged items match",
                    "Assign color tags from Navigator or create a tag in the Tag Manager.",
                ),
                "largest": (
                    "expand",
                    SIGMA_PALETTE["accent_blue"],
                    "No files stored yet",
                    "Create or write files in Navigator to inspect Top-K disk usage.",
                ),
                "recent": (
                    "clock",
                    SIGMA_PALETTE["accent_teal"],
                    "LRU cache is empty",
                    "Select or preview files in Navigator to populate Recently Viewed.",
                ),
            }
            icon_name, icon_color, title_text, hint_text = copy_map[self._active_category]
            has_active_filter = self._type_filter != "all" or (
                self._active_category == "tagged" and self._tag_filter is not None
            )
            if has_active_filter:
                title_text = "No items match the current filter"
                hint_text = "Try resetting your type or tag filters to view all items."

            ic = QLabel(empty_box)
            ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
            ic.setPixmap(make_icon(icon_name, icon_color, 28).pixmap(28, 28))
            elay.addWidget(ic)

            title_lbl = QLabel(title_text, empty_box)
            title_lbl.setObjectName("emptyStateTitle")
            title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            elay.addWidget(title_lbl)

            hint_lbl = QLabel(hint_text, empty_box)
            hint_lbl.setObjectName("emptyStateHint")
            hint_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            hint_lbl.setWordWrap(True)
            elay.addWidget(hint_lbl)

            cta_row = QHBoxLayout()
            cta_row.setSpacing(8)
            cta_row.addStretch(1)
            if has_active_filter:
                reset_btn = QPushButton("Reset Filters", empty_box)
                reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                reset_btn.clicked.connect(self._reset_filters)
                cta_row.addWidget(reset_btn)

            cta_btn = QPushButton(
                make_icon("folder", "#ffffff", 14),
                " Open Navigator",
                empty_box,
            )
            cta_btn.setObjectName("primaryBtn")
            cta_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            cta_btn.clicked.connect(self.openNavigatorRequested.emit)
            cta_row.addWidget(cta_btn)
            cta_row.addStretch(1)
            elay.addLayout(cta_row)

            self._items_grid.addWidget(empty_box, 0, 0)
            return

        cols = self._compute_item_cols(self.width())
        self._item_cols = cols
        for c in range(2):
            self._items_grid.setColumnStretch(c, 1 if c < cols else 0)

        for idx, rec in enumerate(records):
            path = str(rec["path"])
            itype = rec["inode_type"]
            assert isinstance(itype, InodeType)
            card = _DashItemCard(
                path=path,
                name=str(rec["name"]),
                inode_type=itype,
                size_bytes=int(rec["size"]),  # type: ignore[arg-type]
                is_favorite=bool(rec["is_favorite"]),
                rank_badge=str(rec["rank_badge"]) if rec["rank_badge"] else None,
                tags=list(rec["tag_pairs"]),  # type: ignore[arg-type]
                parent=self._items_host,
            )
            if itype is InodeType.DIR:
                card.openRequested.connect(self.openInNavigatorRequested.emit)
            else:
                card.openRequested.connect(self.openFileRequested.emit)
            card.revealRequested.connect(self.openInNavigatorRequested.emit)
            card.favoriteRequested.connect(self.favoriteToggled.emit)
            self._items_grid.addWidget(card, idx // cols, idx % cols)
            self._item_cards.append(card)

    def _build_record(
        self,
        vfs: VirtualFileSystem,
        state: GuiStateStore,
        all_tags: dict[str, str],
        path: str,
        size_override: int | None = None,
        rank_badge: str | None = None,
    ) -> dict[str, object] | None:
        try:
            info = vfs.stat(path)
        except MiniFSError:
            return None
        itype = InodeType(str(info["type"]))
        name = "/" if path == "/" else path.rsplit("/", 1)[-1]
        if size_override is not None:
            size_bytes = size_override
        elif itype is InodeType.DIR:
            _, size_bytes = compute_dir_stats(vfs, path)
        else:
            size_bytes = int(info.get("size", 0))  # type: ignore[arg-type]
        tag_pairs = [
            (t, all_tags[t]) for t in state.tags_for_path(path) if t in all_tags
        ]
        return {
            "path": path,
            "name": name,
            "inode_type": itype,
            "size": size_bytes,
            "is_favorite": state.is_favorite(path),
            "rank_badge": rank_badge,
            "tag_pairs": tag_pairs,
        }

    def item_cards(self) -> list[_DashItemCard]:
        return list(self._item_cards)
