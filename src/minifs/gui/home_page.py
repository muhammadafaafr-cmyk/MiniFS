"""Sigma File Manager Home Page with atmospheric banner, user directories, and virtual drives."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QRadialGradient,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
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
from minifs.gui.state import GuiStateStore
from minifs.gui.styles import SIGMA_PALETTE
from minifs.gui.utils import (
    compute_dir_stats,
    format_bytes,
    is_hidden_name,
    parent_vfs_path,
)


class AtmosphericBanner(QWidget):
    """220px custom-painted hero banner fading seamlessly into bg_base (#24262c)."""

    refreshClicked = Signal()
    themeClicked = Signal()
    browseClicked = Signal()
    newFolderClicked = Signal()
    searchClicked = Signal()

    def __init__(self, theme: str = "crimson_mist", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("homeBanner")
        self.setFixedHeight(220)
        self._theme = theme

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 20, 28, 22)
        layout.setSpacing(0)
        layout.addStretch(1)

        bottom_row = QHBoxLayout()
        bottom_row.setContentsMargins(0, 0, 0, 0)
        bottom_row.setSpacing(8)

        self.title_label = QLabel("Home", self)
        self.title_label.setObjectName("homeBannerTitle")
        bottom_row.addWidget(self.title_label)

        self.refresh_btn = QToolButton(self)
        self.refresh_btn.setObjectName("bannerActionBtn")
        self.refresh_btn.setFixedSize(30, 30)
        self.refresh_btn.setIcon(make_icon("refresh", SIGMA_PALETTE["text_primary"], 15))
        self.refresh_btn.setIconSize(QSize(15, 15))
        self.refresh_btn.setToolTip("Refresh Home")
        self.refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_btn.clicked.connect(self.refreshClicked.emit)
        bottom_row.addWidget(self.refresh_btn)

        self.theme_btn = QToolButton(self)
        self.theme_btn.setObjectName("bannerActionBtn")
        self.theme_btn.setFixedSize(30, 30)
        self.theme_btn.setIcon(make_icon("settings", SIGMA_PALETTE["text_primary"], 15))
        self.theme_btn.setIconSize(QSize(15, 15))
        self.theme_btn.setToolTip("Banner & Appearance Settings")
        self.theme_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.theme_btn.clicked.connect(self.themeClicked.emit)
        bottom_row.addWidget(self.theme_btn)

        bottom_row.addStretch(1)

        self.new_folder_btn = QPushButton(
            make_icon("folder_plus", SIGMA_PALETTE["text_primary"], 14),
            " New Folder",
            self,
        )
        self.new_folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_folder_btn.clicked.connect(self.newFolderClicked.emit)
        bottom_row.addWidget(self.new_folder_btn)

        self.search_btn = QPushButton(
            make_icon("search", SIGMA_PALETTE["text_primary"], 14),
            " Search",
            self,
        )
        self.search_btn.setToolTip("Global Search (Ctrl+K)")
        self.search_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.search_btn.clicked.connect(self.searchClicked.emit)
        bottom_row.addWidget(self.search_btn)

        self.browse_btn = QPushButton(
            make_icon("folder", "#ffffff", 14),
            " Browse Files",
            self,
        )
        self.browse_btn.setObjectName("primaryBtn")
        self.browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.browse_btn.clicked.connect(self.browseClicked.emit)
        bottom_row.addWidget(self.browse_btn)

        layout.addLayout(bottom_row)

    def theme(self) -> str:
        return self._theme

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        h = float(self.height())
        rect = QRectF(0.0, 0.0, w, h)

        if self._theme == "midnight_slate":
            top_left = QColor("#182032")
            mid_color = QColor("#24334d")
            glow_a = QColor(71, 145, 230, 95)
            glow_b = QColor(155, 107, 227, 55)
            ridge_near = QColor(24, 29, 38, 175)
            ridge_far = QColor(28, 35, 48, 130)
        elif self._theme == "teal_aurora":
            top_left = QColor("#132729")
            mid_color = QColor("#1d3b42")
            glow_a = QColor(0, 138, 124, 115)
            glow_b = QColor(71, 145, 230, 70)
            ridge_near = QColor(22, 30, 34, 175)
            ridge_far = QColor(24, 38, 42, 130)
        else:
            # crimson_mist default
            top_left = QColor("#261a24")
            mid_color = QColor("#3a222b")
            glow_a = QColor(186, 68, 72, 105)
            glow_b = QColor(94, 65, 112, 70)
            ridge_near = QColor(30, 25, 31, 180)
            ridge_far = QColor(42, 29, 36, 135)

        bg_grad = QLinearGradient(0.0, 0.0, w, h * 0.78)
        bg_grad.setColorAt(0.0, top_left)
        bg_grad.setColorAt(0.55, mid_color)
        bg_grad.setColorAt(1.0, QColor(SIGMA_PALETTE["bg_base"]))
        painter.fillRect(rect, bg_grad)

        rad1 = QRadialGradient(QPointF(w * 0.28, h * 0.26), max(w, h) * 0.45)
        rad1.setColorAt(0.0, glow_a)
        rad1.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillRect(rect, rad1)

        rad2 = QRadialGradient(QPointF(w * 0.76, h * 0.34), max(w, h) * 0.40)
        rad2.setColorAt(0.0, glow_b)
        rad2.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillRect(rect, rad2)

        # Distant atmospheric ridge silhouettes
        far_ridge = QPainterPath()
        far_ridge.moveTo(0.0, h * 0.72)
        far_ridge.cubicTo(w * 0.22, h * 0.46, w * 0.42, h * 0.64, w * 0.64, h * 0.48)
        far_ridge.cubicTo(w * 0.80, h * 0.37, w * 0.92, h * 0.54, w, h * 0.46)
        far_ridge.lineTo(w, h)
        far_ridge.lineTo(0.0, h)
        far_ridge.closeSubpath()
        painter.fillPath(far_ridge, ridge_far)

        near_ridge = QPainterPath()
        near_ridge.moveTo(0.0, h * 0.82)
        near_ridge.cubicTo(w * 0.18, h * 0.64, w * 0.38, h * 0.78, w * 0.58, h * 0.62)
        near_ridge.cubicTo(w * 0.78, h * 0.50, w * 0.90, h * 0.68, w, h * 0.60)
        near_ridge.lineTo(w, h)
        near_ridge.lineTo(0.0, h)
        near_ridge.closeSubpath()
        painter.fillPath(near_ridge, ridge_near)

        # Smooth vertical alpha fade into bg_base (#24262c) at bottom edge
        base_color = QColor(SIGMA_PALETTE["bg_base"])
        fade = QLinearGradient(0.0, h * 0.38, 0.0, h)
        fade.setColorAt(0.0, QColor(base_color.red(), base_color.green(), base_color.blue(), 0))
        fade.setColorAt(0.68, QColor(base_color.red(), base_color.green(), base_color.blue(), 190))
        fade.setColorAt(1.0, base_color)
        painter.fillRect(rect, fade)
        painter.end()


class _HomeDirCard(QFrame):
    """80px Sigma directory shortcut card with tinted icon badge."""

    clicked = Signal()

    def __init__(
        self,
        title: str,
        subtitle: str,
        icon_name: str = "folder",
        icon_color: str | None = None,
        target_path: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("homeDirCard")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(80)
        self.setMinimumWidth(185)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.target_path = target_path

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(14)

        icon_lbl = QLabel(self)
        color = icon_color or SIGMA_PALETTE["accent_blue"]
        icon_lbl.setPixmap(make_badge_pixmap(icon_name, color, box_size=42, icon_size=21))
        icon_lbl.setFixedSize(42, 42)
        layout.addWidget(icon_lbl)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(3)

        self.title_label = QLabel(title, self)
        self.title_label.setObjectName("cardTitle")
        self.title_label.setMinimumWidth(0)
        self.title_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.title_label.setToolTip(title)
        text_col.addWidget(self.title_label)

        self.subtitle_label = QLabel(subtitle, self)
        self.subtitle_label.setObjectName("cardMeta")
        self.subtitle_label.setMinimumWidth(0)
        self.subtitle_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        text_col.addWidget(self.subtitle_label)

        layout.addLayout(text_col, 1)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self.rect().contains(event.position().toPoint())
        ):
            self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class _HomeDriveCard(QFrame):
    """112px Sigma virtual volume / telemetry card with tinted badge and progress bar."""

    clicked = Signal()

    def __init__(
        self,
        title: str,
        primary_meta: str,
        secondary_meta: str,
        usage_ratio: float,
        icon_name: str,
        icon_color: str,
        badge_text: str | None = None,
        bar_color: str | None = None,
        danger_threshold: float | None = 0.80,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("homeDriveCard")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(112)
        self.setMinimumWidth(200)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._ratio = max(0.0, min(1.0, usage_ratio))
        self._bar_color = bar_color or SIGMA_PALETTE["accent_teal"]
        self._danger_threshold = danger_threshold

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 20)
        layout.setSpacing(14)

        icon_lbl = QLabel(self)
        icon_lbl.setPixmap(make_badge_pixmap(icon_name, icon_color, box_size=44, icon_size=22))
        icon_lbl.setFixedSize(44, 44)
        layout.addWidget(icon_lbl, 0, Qt.AlignmentFlag.AlignTop)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(4)

        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(8)

        self.title_label = QLabel(title, self)
        self.title_label.setObjectName("cardTitle")
        self.title_label.setMinimumWidth(0)
        self.title_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        title_row.addWidget(self.title_label, 1)

        if badge_text:
            pill = QLabel(badge_text, self)
            pill.setObjectName("drivePercentPill")
            title_row.addWidget(pill, 0, Qt.AlignmentFlag.AlignRight)

        text_col.addLayout(title_row)

        self.primary_label = QLabel(primary_meta, self)
        self.primary_label.setObjectName("cardMeta")
        self.primary_label.setMinimumWidth(0)
        self.primary_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.primary_label.setToolTip(primary_meta)
        text_col.addWidget(self.primary_label)

        self.secondary_label = QLabel(secondary_meta, self)
        self.secondary_label.setObjectName("cardMeta")
        self.secondary_label.setMinimumWidth(0)
        self.secondary_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.secondary_label.setToolTip(secondary_meta)
        text_col.addWidget(self.secondary_label)

        layout.addLayout(text_col, 1)

    def usage_ratio(self) -> float:
        return self._ratio

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        bar_h = 5.0
        margin_x = 16.0
        bar_y = float(self.height()) - bar_h - 8.0
        track_w = max(12.0, float(self.width()) - 2.0 * margin_x)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(SIGMA_PALETTE["bg_muted"]))
        painter.drawRoundedRect(QRectF(margin_x, bar_y, track_w, bar_h), 2.5, 2.5)

        fill_color = (
            SIGMA_PALETTE["accent_danger"]
            if self._danger_threshold is not None and self._ratio >= self._danger_threshold
            else self._bar_color
        )
        fill_w = max(6.0, track_w * self._ratio) if self._ratio > 0 else 0.0
        if fill_w > 0:
            painter.setBrush(QColor(fill_color))
            painter.drawRoundedRect(QRectF(margin_x, bar_y, fill_w, bar_h), 2.5, 2.5)

        painter.end()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self.rect().contains(event.position().toPoint())
        ):
            self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class _HomeRecentCard(QFrame):
    """76px quick-jump card for Starred & Recently Viewed items on Home."""

    clicked = Signal()

    def __init__(
        self,
        path: str,
        name: str,
        meta_text: str,
        inode_type: InodeType,
        badge_label: str,
        badge_color: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("homeRecentCard")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(76)
        self.setMinimumWidth(200)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.path = path

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(12)

        icon_name = icon_name_for_path(name, inode_type)
        icon_lbl = QLabel(self)
        icon_lbl.setPixmap(make_badge_pixmap(icon_name, None, box_size=38, icon_size=19))
        icon_lbl.setFixedSize(38, 38)
        layout.addWidget(icon_lbl)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(3)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(8)

        title_lbl = QLabel(name, self)
        title_lbl.setObjectName("cardTitle")
        title_lbl.setMinimumWidth(0)
        title_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        title_lbl.setToolTip(path)
        top_row.addWidget(title_lbl, 1)

        pill = QLabel(badge_label, self)
        pill.setObjectName("tagChip")
        pill.setStyleSheet(f"border-color: {badge_color}; color: {badge_color};")
        top_row.addWidget(pill, 0, Qt.AlignmentFlag.AlignRight)

        text_col.addLayout(top_row)

        meta_lbl = QLabel(meta_text, self)
        meta_lbl.setObjectName("cardMeta")
        meta_lbl.setMinimumWidth(0)
        meta_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        meta_lbl.setToolTip(meta_text)
        text_col.addWidget(meta_lbl)

        layout.addLayout(text_col, 1)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self.rect().contains(event.position().toPoint())
        ):
            self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class HomePage(QWidget):
    """Default landing page showing banner, user directories, virtual drives, and recent items."""

    directoryActivated = Signal(str)
    itemActivated = Signal(str)
    createFolderRequested = Signal()
    openDashboardRecentRequested = Signal()
    openStatusCenterRequested = Signal()
    openSettingsRequested = Signal()
    openSearchRequested = Signal()
    refreshRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("homePage")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._dir_cards: list[_HomeDirCard] = []
        self._drive_cards: list[_HomeDriveCard] = []
        self._recent_cards: list[_HomeRecentCard] = []
        self._dir_cols = 4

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
        content_layout = QVBoxLayout(self._content)
        content_layout.setContentsMargins(0, 0, 0, 28)
        content_layout.setSpacing(0)

        self.banner = AtmosphericBanner(parent=self._content)
        self.banner.refreshClicked.connect(self.refreshRequested.emit)
        self.banner.themeClicked.connect(self.openSettingsRequested.emit)
        self.banner.browseClicked.connect(lambda: self.directoryActivated.emit("/"))
        self.banner.newFolderClicked.connect(self.createFolderRequested.emit)
        self.banner.searchClicked.connect(self.openSearchRequested.emit)
        content_layout.addWidget(self.banner)

        body = QWidget(self._content)
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(28, 16, 28, 16)
        body_layout.setSpacing(14)

        dirs_header = QLabel("USER DIRECTORIES", body)
        dirs_header.setObjectName("sectionHeader")
        body_layout.addWidget(dirs_header)

        self._dirs_container = QWidget(body)
        self._dirs_grid = QGridLayout(self._dirs_container)
        self._dirs_grid.setContentsMargins(0, 0, 0, 0)
        self._dirs_grid.setHorizontalSpacing(14)
        self._dirs_grid.setVerticalSpacing(14)
        body_layout.addWidget(self._dirs_container)

        body_layout.addSpacing(14)

        drives_header = QLabel("DRIVES & VIRTUAL VOLUMES", body)
        drives_header.setObjectName("sectionHeader")
        body_layout.addWidget(drives_header)

        self._drives_container = QWidget(body)
        self._drives_grid = QGridLayout(self._drives_container)
        self._drives_grid.setContentsMargins(0, 0, 0, 0)
        self._drives_grid.setHorizontalSpacing(14)
        self._drives_grid.setVerticalSpacing(14)
        body_layout.addWidget(self._drives_container)

        body_layout.addSpacing(14)

        self._recent_header = QLabel("RECENT & STARRED", body)
        self._recent_header.setObjectName("sectionHeader")
        body_layout.addWidget(self._recent_header)

        self._recent_container = QWidget(body)
        self._recent_grid = QGridLayout(self._recent_container)
        self._recent_grid.setContentsMargins(0, 0, 0, 0)
        self._recent_grid.setHorizontalSpacing(14)
        self._recent_grid.setVerticalSpacing(14)
        body_layout.addWidget(self._recent_container)

        body_layout.addStretch(1)
        content_layout.addWidget(body, 1)

        self._scroll.setWidget(self._content)
        root.addWidget(self._scroll)

    def _compute_dir_columns(self, width: int) -> int:
        if width >= 1100:
            return 4
        if width >= 780:
            return 3
        return 2

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        new_cols = self._compute_dir_columns(event.size().width())
        if new_cols != self._dir_cols:
            self._dir_cols = new_cols
            self._relayout_dir_cards()
        self._relayout_drive_cards(event.size().width())
        self._relayout_recent_cards(event.size().width())

    def set_banner_theme(self, theme: str) -> None:
        self.banner.set_theme(theme)

    def dir_cards(self) -> list[_HomeDirCard]:
        return list(self._dir_cards)

    def drive_cards(self) -> list[_HomeDriveCard]:
        return list(self._drive_cards)

    def recent_cards(self) -> list[_HomeRecentCard]:
        return list(self._recent_cards)

    def dir_column_count(self) -> int:
        return self._dir_cols

    def refresh(
        self,
        vfs: VirtualFileSystem,
        banner_theme: str,
        state_path: Path | None,
        show_hidden: bool = False,
        state: GuiStateStore | None = None,
    ) -> None:
        """Populate User Directories, Virtual Volumes, and Recent & Starred cards from `vfs`."""
        self.banner.set_theme(banner_theme)
        self._dir_cols = self._compute_dir_columns(self.width())

        self._clear_grid(self._dirs_grid)
        self._dir_cards.clear()

        root_items, total_bytes = compute_dir_stats(vfs, "/")
        root_card = _HomeDirCard(
            title="Root (/)",
            subtitle=self._format_item_count(root_items),
            icon_name="drive",
            icon_color=SIGMA_PALETTE["accent_teal"],
            target_path="/",
            parent=self._dirs_container,
        )
        root_card.clicked.connect(lambda: self.directoryActivated.emit("/"))
        self._dir_cards.append(root_card)

        try:
            top_entries = vfs.ls_detailed("/")
        except MiniFSError:
            top_entries = []

        top_dirs = [
            name
            for name, inode in top_entries
            if inode.inode_type is InodeType.DIR
            and (show_hidden or not is_hidden_name(name))
        ]
        for dir_name in top_dirs:
            dir_path = f"/{dir_name}"
            item_count, _ = compute_dir_stats(vfs, dir_path)
            card = _HomeDirCard(
                title=dir_name,
                subtitle=self._format_item_count(item_count),
                icon_name="folder",
                icon_color=SIGMA_PALETTE["accent_blue"],
                target_path=dir_path,
                parent=self._dirs_container,
            )
            card.clicked.connect(
                lambda p=dir_path: self.directoryActivated.emit(p)
            )
            self._dir_cards.append(card)

        if not top_dirs:
            new_card = _HomeDirCard(
                title="New Folder",
                subtitle="Create folder in /",
                icon_name="folder_plus",
                icon_color=SIGMA_PALETTE["text_primary"],
                target_path=None,
                parent=self._dirs_container,
            )
            new_card.clicked.connect(self.createFolderRequested.emit)
            self._dir_cards.append(new_card)

        self._relayout_dir_cards()

        # Drives & Virtual Volumes
        self._clear_grid(self._drives_grid)
        self._drive_cards.clear()

        stats = vfs.stats()
        total_inodes = int(stats["total_inodes"])
        files_count = int(stats["files"])
        dirs_count = int(stats["dirs"])
        sym_count = int(stats["symlinks"])

        state_desc = str(state_path) if state_path is not None else "In-Memory Ephemeral"
        volume_ratio = min(0.75, max(0.08, total_inodes / 200.0))
        volume_card = _HomeDriveCard(
            title="MiniFS Virtual Volume (/)",
            primary_meta=(
                f"{total_inodes} inodes ({dirs_count}d / {files_count}f / {sym_count}l)"
                f" · {format_bytes(total_bytes)}"
            ),
            secondary_meta=state_desc,
            usage_ratio=volume_ratio,
            icon_name="drive",
            icon_color=SIGMA_PALETTE["accent_teal"],
            badge_text=format_bytes(total_bytes),
            parent=self._drives_container,
        )
        volume_card.clicked.connect(lambda: self.directoryActivated.emit("/"))
        self._drive_cards.append(volume_card)

        cache_size = int(stats["cache_size"])
        cache_cap = int(stats["cache_capacity"])
        hits = int(stats["cache_hits"])
        misses = int(stats["cache_misses"])
        evictions = int(stats["cache_evictions"])
        total_lookups = hits + misses
        hit_rate = round((hits / total_lookups) * 100) if total_lookups > 0 else 0
        cache_ratio = (cache_size / cache_cap) if cache_cap > 0 else 0.0

        hit_word = "hit" if hits == 1 else "hits"
        miss_word = "miss" if misses == 1 else "misses"
        evict_word = "eviction" if evictions == 1 else "evictions"

        cache_card = _HomeDriveCard(
            title="LRU File Cache",
            primary_meta=f"{cache_size} / {cache_cap} slots · Hit rate {hit_rate}%",
            secondary_meta=f"{hits} {hit_word} · {misses} {miss_word} · {evictions} {evict_word}",
            usage_ratio=cache_ratio,
            icon_name="clock",
            icon_color=SIGMA_PALETTE["accent_blue"],
            badge_text=f"{round(cache_ratio * 100)}%",
            bar_color=SIGMA_PALETTE["accent_blue"],
            danger_threshold=None,
            parent=self._drives_container,
        )
        cache_card.clicked.connect(self.openDashboardRecentRequested.emit)
        self._drive_cards.append(cache_card)

        undo_depth = int(stats["undo_depth"])
        snap_word = "snapshot" if undo_depth == 1 else "snapshots"
        undo_ratio = min(0.75, undo_depth / 10.0) if undo_depth > 0 else 0.04
        undo_card = _HomeDriveCard(
            title="Undo Stack (LIFO Trash)",
            primary_meta=f"{undo_depth} {snap_word} ready",
            secondary_meta="Click to inspect Status Center",
            usage_ratio=undo_ratio,
            icon_name="undo",
            icon_color=SIGMA_PALETTE["accent_warning"],
            badge_text=f"{undo_depth} ready",
            bar_color=SIGMA_PALETTE["accent_warning"],
            danger_threshold=None,
            parent=self._drives_container,
        )
        undo_card.clicked.connect(self.openStatusCenterRequested.emit)
        self._drive_cards.append(undo_card)

        self._relayout_drive_cards(self.width())

        # Recent & Starred shelf
        self._clear_grid(self._recent_grid)
        self._recent_cards.clear()

        seen_paths: set[str] = set()
        recent_entries: list[tuple[str, str, str]] = []
        if state is not None:
            for fav_path in state.visible_favorites(vfs):
                if fav_path not in seen_paths:
                    seen_paths.add(fav_path)
                    recent_entries.append((fav_path, "Starred", SIGMA_PALETTE["accent_warning"]))

        mru_raw = stats.get("cache_mru_to_lru", [])
        if isinstance(mru_raw, list):
            for entry in mru_raw:
                p = str(entry)
                if p and p not in seen_paths:
                    seen_paths.add(p)
                    recent_entries.append((p, "Cached", SIGMA_PALETTE["accent_teal"]))

        for path, badge_label, badge_color in recent_entries[:6]:
            try:
                info = vfs.stat(path)
                itype = InodeType(str(info.get("type", "file")))
            except (MiniFSError, ValueError):
                continue
            name = "/" if path == "/" else path.rsplit("/", 1)[-1]
            parent_dir = parent_vfs_path(path)
            if itype is InodeType.DIR:
                cnt, sz = compute_dir_stats(vfs, path)
                meta = f"{parent_dir} · {self._format_item_count(cnt)} · {format_bytes(sz)}"
            else:
                sz = int(info.get("size", 0))
                meta = f"{parent_dir} · {format_bytes(sz)}"

            rc = _HomeRecentCard(
                path=path,
                name=name,
                meta_text=meta,
                inode_type=itype,
                badge_label=badge_label,
                badge_color=badge_color,
                parent=self._recent_container,
            )
            if itype is InodeType.DIR:
                rc.clicked.connect(lambda p=path: self.directoryActivated.emit(p))
            else:
                rc.clicked.connect(lambda p=path: self.itemActivated.emit(p))
            self._recent_cards.append(rc)

        has_recent = len(self._recent_cards) > 0
        self._recent_header.setVisible(has_recent)
        self._recent_container.setVisible(has_recent)
        self._relayout_recent_cards(self.width())

    def _format_item_count(self, count: int) -> str:
        noun = "item" if count == 1 else "items"
        return f"{count} {noun}"

    def _clear_grid(self, grid: QGridLayout) -> None:
        while grid.count():
            item = grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

    def _relayout_dir_cards(self) -> None:
        while self._dirs_grid.count():
            self._dirs_grid.takeAt(0)
        cols = max(1, self._dir_cols)
        for i in range(4):
            self._dirs_grid.setColumnStretch(i, 1 if i < cols else 0)
        for idx, card in enumerate(self._dir_cards):
            row = idx // cols
            col = idx % cols
            self._dirs_grid.addWidget(card, row, col)
        num_rows = (len(self._dir_cards) + cols - 1) // cols if self._dir_cards else 0
        total_h = num_rows * 80 + max(0, num_rows - 1) * 14
        self._dirs_container.setFixedHeight(max(0, total_h))
        self._dirs_grid.invalidate()
        self._content.updateGeometry()

    def _relayout_drive_cards(self, width: int) -> None:
        while self._drives_grid.count():
            self._drives_grid.takeAt(0)
        cols = 3 if width >= 980 else 1
        for i in range(3):
            self._drives_grid.setColumnStretch(i, 1 if i < cols else 0)
        for idx, card in enumerate(self._drive_cards):
            row = idx // cols
            col = idx % cols
            self._drives_grid.addWidget(card, row, col)
        num_rows = (len(self._drive_cards) + cols - 1) // cols if self._drive_cards else 0
        total_h = num_rows * 112 + max(0, num_rows - 1) * 14
        self._drives_container.setFixedHeight(max(0, total_h))
        self._drives_grid.invalidate()
        self._content.updateGeometry()

    def _relayout_recent_cards(self, width: int) -> None:
        while self._recent_grid.count():
            self._recent_grid.takeAt(0)
        cols = 3 if width >= 1040 else (2 if width >= 720 else 1)
        for i in range(3):
            self._recent_grid.setColumnStretch(i, 1 if i < cols else 0)
        for idx, card in enumerate(self._recent_cards):
            row = idx // cols
            col = idx % cols
            self._recent_grid.addWidget(card, row, col)
        num_rows = (len(self._recent_cards) + cols - 1) // cols if self._recent_cards else 0
        total_h = num_rows * 76 + max(0, num_rows - 1) * 14
        self._recent_container.setFixedHeight(max(0, total_h))
        self._recent_grid.invalidate()
        self._content.updateGeometry()
