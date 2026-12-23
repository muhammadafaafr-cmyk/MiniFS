"""Custom QPainter delegate rendering Sigma Folder-Cards and File/Symlink cards."""

from __future__ import annotations

import math
from pathlib import PurePosixPath

from PySide6.QtCore import QModelIndex, QObject, QPersistentModelIndex, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem

from minifs.fs.inode import InodeType
from minifs.gui.icons import icon_name_for_path, make_badge_pixmap, make_pixmap
from minifs.gui.styles import SIGMA_PALETTE
from minifs.gui.utils import format_bytes

ROLE_PATH = Qt.ItemDataRole.UserRole
ROLE_NAME = Qt.ItemDataRole.UserRole + 1
ROLE_INODE_TYPE = Qt.ItemDataRole.UserRole + 2
ROLE_SIZE = Qt.ItemDataRole.UserRole + 3
ROLE_ITEMS = Qt.ItemDataRole.UserRole + 4
ROLE_MODIFIED = Qt.ItemDataRole.UserRole + 5
ROLE_TAGS = Qt.ItemDataRole.UserRole + 6
ROLE_TAG_COLORS = Qt.ItemDataRole.UserRole + 7
ROLE_SYMLINK_TARGET = Qt.ItemDataRole.UserRole + 8
ROLE_SYMLINK_STATUS = Qt.ItemDataRole.UserRole + 9
ROLE_IS_FAVORITE = Qt.ItemDataRole.UserRole + 10
ROLE_IS_CUT = Qt.ItemDataRole.UserRole + 11
ROLE_IS_HIDDEN = Qt.ItemDataRole.UserRole + 12
ROLE_PREVIEW_SNIPPET = Qt.ItemDataRole.UserRole + 13

CARD_DIMENSIONS: dict[str, tuple[int, int]] = {
    "small": (204, 126),
    "medium": (244, 148),
    "large": (284, 172),
}


class SigmaFolderCardDelegate(QStyledItemDelegate):
    """QPainter delegate for unified-grid Sigma Folder-Cards and snippet-rich File Cards."""

    def __init__(self, parent: QObject | None = None, card_size: str = "medium") -> None:
        super().__init__(parent)
        self._card_size = card_size if card_size in CARD_DIMENSIONS else "medium"

    def card_size(self) -> str:
        return self._card_size

    def set_card_size(self, size: str) -> None:
        if size in CARD_DIMENSIONS:
            self._card_size = size

    def grid_size(self) -> QSize:
        w, h = CARD_DIMENSIONS[self._card_size]
        return QSize(w + 14, h + 14)

    def sizeHint(
        self,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> QSize:
        del option, index
        w, h = CARD_DIMENSIONS[self._card_size]
        return QSize(w, h)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        inode_type = index.data(ROLE_INODE_TYPE)
        if not isinstance(inode_type, InodeType):
            inode_type = InodeType.FILE

        is_selected = bool(option.state & QStyle.StateFlag.State_Selected)
        is_hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        is_cut = bool(index.data(ROLE_IS_CUT))
        is_hidden = bool(index.data(ROLE_IS_HIDDEN))

        if is_cut:
            painter.setOpacity(0.48)
        elif is_hidden:
            painter.setOpacity(0.76)

        if inode_type is InodeType.DIR:
            self._paint_folder_card(painter, option, index, is_selected, is_hovered)
        else:
            self._paint_file_card(painter, option, index, inode_type, is_selected, is_hovered)

        painter.restore()

    def _paint_folder_card(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
        is_selected: bool,
        is_hovered: bool,
    ) -> None:
        outer = QRectF(option.rect).adjusted(5.0, 5.0, -5.0, -5.0)
        x, y, w, h = outer.x(), outer.y(), outer.width(), outer.height()
        tab_w = min(92.0, w * 0.42)
        tab_h = 14.0 if self._card_size != "small" else 12.0
        r = 10.0

        # Folder-tabbed silhouette path
        path = QPainterPath()
        path.moveTo(x + r, y)
        path.lineTo(x + tab_w - 8.0, y)
        path.lineTo(x + tab_w + 5.0, y + tab_h)
        path.lineTo(x + w - r, y + tab_h)
        path.arcTo(x + w - 2 * r, y + tab_h, 2 * r, 2 * r, 90.0, -90.0)
        path.lineTo(x + w, y + h - r)
        path.arcTo(x + w - 2 * r, y + h - 2 * r, 2 * r, 2 * r, 0.0, -90.0)
        path.lineTo(x + r, y + h)
        path.arcTo(x, y + h - 2 * r, 2 * r, 2 * r, -90.0, -90.0)
        path.lineTo(x, y + r)
        path.arcTo(x, y, 2 * r, 2 * r, 180.0, -90.0)
        path.closeSubpath()

        fill = (
            QColor("#2c3747")
            if is_selected
            else QColor(SIGMA_PALETTE["bg_surface_hover"])
            if is_hovered
            else QColor(SIGMA_PALETTE["bg_surface"])
        )
        painter.fillPath(path, fill)

        border_color = (
            QColor(SIGMA_PALETTE["accent_blue"])
            if is_selected
            else QColor(SIGMA_PALETTE["border_active"])
            if is_hovered
            else QColor(SIGMA_PALETTE["border_subtle"])
        )
        border_w = 1.6 if is_selected else 1.0
        painter.setPen(QPen(border_color, border_w))
        painter.drawPath(path)

        badge_box = 32 if self._card_size == "small" else 38 if self._card_size == "medium" else 44
        icon_px = 17 if self._card_size == "small" else 20 if self._card_size == "medium" else 23
        badge_pm = make_badge_pixmap(
            "folder", SIGMA_PALETTE["accent_blue"], box_size=badge_box, icon_size=icon_px
        )
        pad_x = 14.0
        icon_y = y + tab_h + 10.0
        painter.drawPixmap(int(x + pad_x), int(icon_y), badge_pm)

        self._paint_badges(painter, outer, index, top_offset=tab_h + 12.0)

        # Folder Name
        name = str(index.data(ROLE_NAME) or index.data(Qt.ItemDataRole.DisplayRole) or "")
        name_font = QFont(option.font)
        name_font.setPointSize(
            10 if self._card_size == "small" else 11 if self._card_size == "medium" else 12
        )
        name_font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(name_font)
        painter.setPen(QColor(SIGMA_PALETTE["text_primary"]))
        name_y = icon_y + badge_box + 8.0
        name_rect = QRectF(x + pad_x, name_y, w - 2.0 * pad_x, 22.0)
        elided_name = painter.fontMetrics().elidedText(
            name, Qt.TextElideMode.ElideRight, int(name_rect.width())
        )
        painter.drawText(
            name_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            elided_name,
        )

        # Subtitle: items + size
        item_count = int(index.data(ROLE_ITEMS) or 0)
        byte_size = int(index.data(ROLE_SIZE) or 0)
        noun = "item" if item_count == 1 else "items"
        sub_text = f"{item_count} {noun} · {format_bytes(byte_size)}"
        sub_font = QFont(option.font)
        sub_font.setPointSize(
            8 if self._card_size == "small" else 9 if self._card_size == "medium" else 9
        )
        painter.setFont(sub_font)
        painter.setPen(QColor(SIGMA_PALETTE["text_muted"]))
        sub_rect = QRectF(x + pad_x, name_y + 21.0, w - 2.0 * pad_x, 18.0)
        elided_sub = painter.fontMetrics().elidedText(
            sub_text, Qt.TextElideMode.ElideRight, int(sub_rect.width())
        )
        painter.drawText(
            sub_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            elided_sub,
        )

        # Bottom dot-matrix size scale (B · KB · MB)
        scale_y = y + h - 18.0
        scale_font = QFont(option.font)
        scale_font.setPointSize(7 if self._card_size == "small" else 8)
        painter.setFont(scale_font)
        painter.setPen(QColor(SIGMA_PALETTE["text_muted"]))
        painter.drawText(
            QRectF(x + pad_x, scale_y - 4.0, 52.0, 14.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            "B·KB·MB",
        )

        total_dots = 12
        if byte_size <= 0:
            lit_dots = 0
        else:
            log_val = math.log10(max(1, byte_size))
            lit_dots = max(1, min(total_dots, round((log_val / 6.5) * total_dots)))

        dots_x0 = x + pad_x + 58.0
        avail_dots_w = max(60.0, w - (pad_x * 2.0) - 62.0)
        dot_step = avail_dots_w / max(1, total_dots - 1) if total_dots > 1 else 6.0
        dot_step = min(dot_step, 12.0)
        dot_d = 4.5 if self._card_size != "small" else 4.0
        painter.setPen(Qt.PenStyle.NoPen)
        for idx in range(total_dots):
            dx = dots_x0 + idx * dot_step
            if idx < lit_dots:
                color = (
                    QColor(SIGMA_PALETTE["accent_teal"])
                    if idx < 8
                    else QColor(SIGMA_PALETTE["accent_blue"])
                )
            else:
                color = QColor(SIGMA_PALETTE["border_subtle"])
            painter.setBrush(color)
            painter.drawEllipse(QRectF(dx, scale_y, dot_d, dot_d))

    def _paint_file_card(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
        inode_type: InodeType,
        is_selected: bool,
        is_hovered: bool,
    ) -> None:
        outer = QRectF(option.rect).adjusted(5.0, 5.0, -5.0, -5.0)
        x, y, w = outer.x(), outer.y(), outer.width()

        fill = (
            QColor("#2c3747")
            if is_selected
            else QColor(SIGMA_PALETTE["bg_surface_hover"])
            if is_hovered
            else QColor(SIGMA_PALETTE["bg_surface"])
        )
        border_color = (
            QColor(SIGMA_PALETTE["accent_blue"])
            if is_selected
            else QColor(SIGMA_PALETTE["border_active"])
            if is_hovered
            else QColor(SIGMA_PALETTE["border_subtle"])
        )
        painter.setBrush(fill)
        painter.setPen(QPen(border_color, 1.6 if is_selected else 1.0))
        painter.drawRoundedRect(outer, 10.0, 10.0)

        name = str(index.data(ROLE_NAME) or index.data(Qt.ItemDataRole.DisplayRole) or "")
        icon_name = icon_name_for_path(name, inode_type)
        sym_status = index.data(ROLE_SYMLINK_STATUS)
        raw_snippet = index.data(ROLE_PREVIEW_SNIPPET)
        snippet = raw_snippet.strip() if isinstance(raw_snippet, str) else ""

        icon_color: str | None = None
        if inode_type is InodeType.SYMLINK:
            if sym_status == "loop":
                icon_color = SIGMA_PALETTE["accent_danger"]
            elif sym_status == "dangling":
                icon_color = SIGMA_PALETTE["accent_warning"]
            else:
                icon_color = SIGMA_PALETTE["accent_teal"]

        byte_size = int(index.data(ROLE_SIZE) or 0)
        if inode_type is InodeType.SYMLINK:
            if sym_status == "loop":
                sub_text = "LINK · ELOOP"
                sub_color = QColor(SIGMA_PALETTE["accent_danger"])
            elif sym_status == "dangling":
                sub_text = "LINK · Dangling"
                sub_color = QColor(SIGMA_PALETTE["accent_warning"])
            else:
                sub_text = "LINK · Valid"
                sub_color = QColor(SIGMA_PALETTE["accent_teal"])
        else:
            ext = PurePosixPath(name).suffix.lstrip(".").upper() or "FILE"
            sub_text = f"{ext} · {format_bytes(byte_size)}"
            sub_color = QColor(SIGMA_PALETTE["text_muted"])

        if inode_type is InodeType.FILE and snippet:
            self._paint_snippet_file_card(
                painter,
                option,
                outer,
                index,
                name,
                icon_name,
                sub_text,
                sub_color,
                snippet,
            )
            return

        # Centered icon-badge card for empty files and symlinks
        self._paint_badges(painter, outer, index, top_offset=10.0)

        badge_box = 40 if self._card_size == "small" else 48 if self._card_size == "medium" else 56
        icon_px = 20 if self._card_size == "small" else 24 if self._card_size == "medium" else 28
        badge_pm = make_badge_pixmap(
            icon_name, icon_color, box_size=badge_box, icon_size=icon_px, radius=11.0
        )
        icon_y = y + (16.0 if self._card_size == "small" else 20.0)
        painter.drawPixmap(int(x + (w - badge_box) / 2.0), int(icon_y), badge_pm)

        name_font = QFont(option.font)
        name_font.setPointSize(
            10 if self._card_size == "small" else 10 if self._card_size == "medium" else 11
        )
        name_font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(name_font)
        painter.setPen(QColor(SIGMA_PALETTE["text_primary"]))
        name_y = icon_y + badge_box + 10.0
        name_rect = QRectF(x + 12.0, name_y, w - 24.0, 22.0)
        elided_name = painter.fontMetrics().elidedText(
            name, Qt.TextElideMode.ElideRight, int(name_rect.width())
        )
        painter.drawText(
            name_rect,
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
            elided_name,
        )

        sub_font = QFont(option.font)
        sub_font.setPointSize(8 if self._card_size == "small" else 9)
        painter.setFont(sub_font)
        painter.setPen(sub_color)
        sub_rect = QRectF(x + 12.0, name_y + 22.0, w - 24.0, 18.0)
        elided_sub = painter.fontMetrics().elidedText(
            sub_text, Qt.TextElideMode.ElideRight, int(sub_rect.width())
        )
        painter.drawText(
            sub_rect,
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
            elided_sub,
        )

    def _paint_snippet_file_card(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        outer: QRectF,
        index: QModelIndex | QPersistentModelIndex,
        name: str,
        icon_name: str,
        sub_text: str,
        sub_color: QColor,
        snippet: str,
    ) -> None:
        x, y, w, h = outer.x(), outer.y(), outer.width(), outer.height()
        footer_h = 46.0 if self._card_size != "small" else 42.0
        preview_rect = QRectF(x + 10.0, y + 10.0, w - 20.0, max(36.0, h - footer_h - 16.0))

        # Recessed code/text preview well
        painter.setBrush(QColor("#1c1f26"))
        painter.setPen(QPen(QColor("#313540"), 1.0))
        painter.drawRoundedRect(preview_rect, 6.0, 6.0)

        code_font = QFont("JetBrains Mono")
        code_font.setStyleHint(QFont.StyleHint.Monospace)
        code_font.setPointSize(7 if self._card_size == "small" else 8)
        painter.setFont(code_font)

        max_lines = 3 if self._card_size == "small" else 4 if self._card_size == "medium" else 5
        lines = [ln.rstrip() for ln in snippet.splitlines()][:max_lines]
        fm = painter.fontMetrics()
        line_h = max(12.0, float(fm.height()) + 1.0)
        text_x = preview_rect.x() + 8.0
        text_w = max(20.0, preview_rect.width() - 16.0)
        text_y = preview_rect.y() + 6.0

        for idx, line in enumerate(lines):
            if text_y + line_h > preview_rect.bottom() - 4.0:
                break
            alpha = 210 if idx < len(lines) - 1 or len(lines) < max_lines else 135
            painter.setPen(QColor(184, 188, 196, alpha))
            elided_ln = fm.elidedText(line, Qt.TextElideMode.ElideRight, int(text_w))
            painter.drawText(
                QRectF(text_x, text_y, text_w, line_h),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                elided_ln,
            )
            text_y += line_h

        # Top-right tag dots / favorite star over preview corner
        self._paint_badges(painter, outer, index, top_offset=14.0, right_inset=15.0)

        # Bottom metadata strip
        foot_y = preview_rect.bottom() + 7.0
        icon_px = 18 if self._card_size == "small" else 20
        icon_pm = make_pixmap(icon_name, None, icon_px)
        painter.drawPixmap(int(x + 12.0), int(foot_y + 7.0), icon_pm)

        text_left = x + 12.0 + icon_px + 8.0
        avail_text_w = max(40.0, w - (text_left - x) - 12.0)

        name_font = QFont(option.font)
        name_font.setPointSize(9 if self._card_size == "small" else 10)
        name_font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(name_font)
        painter.setPen(QColor(SIGMA_PALETTE["text_primary"]))
        name_rect = QRectF(text_left, foot_y, avail_text_w, 19.0)
        elided_name = painter.fontMetrics().elidedText(
            name, Qt.TextElideMode.ElideRight, int(name_rect.width())
        )
        painter.drawText(
            name_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            elided_name,
        )

        sub_font = QFont(option.font)
        sub_font.setPointSize(8)
        painter.setFont(sub_font)
        painter.setPen(sub_color)
        sub_rect = QRectF(text_left, foot_y + 18.0, avail_text_w, 16.0)
        elided_sub = painter.fontMetrics().elidedText(
            sub_text, Qt.TextElideMode.ElideRight, int(sub_rect.width())
        )
        painter.drawText(
            sub_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            elided_sub,
        )

    def _paint_badges(
        self,
        painter: QPainter,
        outer: QRectF,
        index: QModelIndex | QPersistentModelIndex,
        top_offset: float,
        right_inset: float = 12.0,
    ) -> None:
        cursor_x = outer.right() - right_inset
        top_y = outer.top() + top_offset

        is_fav = bool(index.data(ROLE_IS_FAVORITE))
        if is_fav:
            star_pm = make_pixmap("star_filled", SIGMA_PALETTE["accent_warning"], 13)
            cursor_x -= 13.0
            painter.drawPixmap(int(cursor_x), int(top_y), star_pm)
            cursor_x -= 5.0

        tag_colors = index.data(ROLE_TAG_COLORS)
        if isinstance(tag_colors, (list, tuple)):
            painter.setPen(Qt.PenStyle.NoPen)
            for raw_color in list(tag_colors)[:3]:
                if isinstance(raw_color, str):
                    cursor_x -= 7.5
                    painter.setBrush(QColor(raw_color))
                    painter.drawEllipse(QRectF(cursor_x, top_y + 2.5, 7.5, 7.5))
                    cursor_x -= 3.5
