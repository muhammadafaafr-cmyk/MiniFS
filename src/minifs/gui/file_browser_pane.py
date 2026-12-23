"""Self-contained Sigma file browser pane with Address bar, List/Grid views, and DnD."""

from __future__ import annotations

import json

from PySide6.QtCore import QEvent, QMimeData, QPoint, QSize, QStringListModel, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QDragEnterEvent,
    QDragMoveEvent,
    QDropEvent,
    QFocusEvent,
    QFont,
    QKeyEvent,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QResizeEvent,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCompleter,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from minifs.fs.errors import MiniFSError
from minifs.fs.inode import InodeType
from minifs.fs.vfs import VirtualFileSystem
from minifs.gui.folder_card_delegate import (
    ROLE_INODE_TYPE,
    ROLE_IS_CUT,
    ROLE_IS_FAVORITE,
    ROLE_IS_HIDDEN,
    ROLE_ITEMS,
    ROLE_MODIFIED,
    ROLE_NAME,
    ROLE_PATH,
    ROLE_PREVIEW_SNIPPET,
    ROLE_SIZE,
    ROLE_SYMLINK_STATUS,
    ROLE_SYMLINK_TARGET,
    ROLE_TAG_COLORS,
    ROLE_TAGS,
    SigmaFolderCardDelegate,
)
from minifs.gui.icons import icon_name_for_path, make_icon
from minifs.gui.state import MINIFS_PATH_MIME, GuiStateStore, PaneState
from minifs.gui.styles import SIGMA_PALETTE
from minifs.gui.utils import (
    compute_dir_stats,
    format_bytes,
    format_modified,
    is_hidden_name,
    join_vfs_path,
    normalize_gui_path,
    parent_vfs_path,
    resolve_symlink_status,
)


def _decode_minifs_mime(mime: QMimeData) -> list[str]:
    if not mime.hasFormat(MINIFS_PATH_MIME):
        return []
    raw = bytes(mime.data(MINIFS_PATH_MIME)).decode("utf-8", errors="ignore")
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []
    return [normalize_gui_path(str(p)) for p in parsed if isinstance(p, str)]


def _encode_minifs_mime(paths: list[str]) -> QMimeData:
    mime = QMimeData()
    payload = json.dumps([normalize_gui_path(p) for p in paths]).encode("utf-8")
    mime.setData(MINIFS_PATH_MIME, payload)
    return mime


class _ElidedLabel(QLabel):
    """QLabel subclass that keeps full text() while painting cleanly elided text."""

    def __init__(self, text: str = "", parent: QWidget | None = None, min_w: int = 40) -> None:
        super().__init__(text, parent)
        self._min_w = min_w

    def minimumSizeHint(self) -> QSize:
        hint = super().sizeHint()
        return QSize(min(self._min_w, hint.width()), hint.height())

    def paintEvent(self, event: QPaintEvent) -> None:
        QFrame.paintEvent(self, event)
        painter = QPainter(self)
        cr = self.contentsRect()
        fm = self.fontMetrics()
        elided = fm.elidedText(self.text(), Qt.TextElideMode.ElideRight, max(4, cr.width()))
        painter.setPen(self.palette().color(self.foregroundRole()))
        painter.drawText(
            cr,
            int(self.alignment() or (Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)),
            elided,
        )
        painter.end()


class _DraggableTableWidget(QTableWidget):
    """QTableWidget supporting MINIFS_PATH_MIME drag-and-drop onto folders or viewport."""

    moveRequested = Signal(list, str)

    def __init__(self, get_current_dir: callable, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._get_current_dir = get_current_dir
        self.setObjectName("browserListView")
        self.setColumnCount(5)
        self.setHorizontalHeaderLabels(["NAME", "MODIFIED", "ITEMS", "SIZE", "TAGS"])
        self.verticalHeader().setVisible(False)
        self.setShowGrid(False)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setAlternatingRowColors(False)
        self.setMouseTracking(True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)

        hdr = self.horizontalHeader()
        hdr.setFixedHeight(40)
        hdr.setSectionsClickable(True)
        hdr.setSortIndicatorShown(True)
        hdr.setHighlightSections(False)
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Interactive)
        self.setColumnWidth(4, 150)

    def mimeTypes(self) -> list[str]:
        return [MINIFS_PATH_MIME]

    def mimeData(self, items: list[QTableWidgetItem]) -> QMimeData:
        seen: set[str] = set()
        paths: list[str] = []
        for item in items:
            row_item = self.item(item.row(), 0)
            if row_item is None:
                continue
            path = row_item.data(ROLE_PATH)
            if isinstance(path, str) and path not in seen:
                seen.add(path)
                paths.append(path)
        return _encode_minifs_mime(paths)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasFormat(MINIFS_PATH_MIME):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if event.mimeData().hasFormat(MINIFS_PATH_MIME):
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        src_paths = _decode_minifs_mime(event.mimeData())
        if not src_paths:
            super().dropEvent(event)
            return

        dest_dir = str(self._get_current_dir())
        item = self.itemAt(event.position().toPoint())
        if item is not None:
            row_item = self.item(item.row(), 0)
            if row_item is not None:
                itype = row_item.data(ROLE_INODE_TYPE)
                target_path = row_item.data(ROLE_PATH)
                if itype is InodeType.DIR and isinstance(target_path, str):
                    dest_dir = target_path

        self.moveRequested.emit(src_paths, normalize_gui_path(dest_dir))
        event.acceptProposedAction()


class _DraggableListWidget(QListWidget):
    """IconMode QListWidget with SigmaFolderCardDelegate and MINIFS_PATH_MIME DnD."""

    moveRequested = Signal(list, str)

    def __init__(self, get_current_dir: callable, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._get_current_dir = get_current_dir
        self.setObjectName("browserGridView")
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setFlow(QListView.Flow.LeftToRight)
        self.setWrapping(True)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self._card_delegate = SigmaFolderCardDelegate(self)
        self.setItemDelegate(self._card_delegate)
        self.setGridSize(self._card_delegate.grid_size())
        self.setSpacing(6)
        self.setMouseTracking(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)

    def mimeTypes(self) -> list[str]:
        return [MINIFS_PATH_MIME]

    def mimeData(self, items: list[QListWidgetItem]) -> QMimeData:
        paths: list[str] = []
        seen: set[str] = set()
        for item in items:
            path = item.data(ROLE_PATH)
            if isinstance(path, str) and path not in seen:
                seen.add(path)
                paths.append(path)
        return _encode_minifs_mime(paths)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasFormat(MINIFS_PATH_MIME):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if event.mimeData().hasFormat(MINIFS_PATH_MIME):
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        src_paths = _decode_minifs_mime(event.mimeData())
        if not src_paths:
            super().dropEvent(event)
            return

        dest_dir = str(self._get_current_dir())
        item = self.itemAt(event.position().toPoint())
        if item is not None:
            itype = item.data(ROLE_INODE_TYPE)
            target_path = item.data(ROLE_PATH)
            if itype is InodeType.DIR and isinstance(target_path, str):
                dest_dir = target_path

        self.moveRequested.emit(src_paths, normalize_gui_path(dest_dir))
        event.acceptProposedAction()


class _DroppableEmptyState(QWidget):
    """Actionable empty-folder / zero-match-filter overlay that still accepts DnD drops."""

    moveRequested = Signal(list, str)
    createFileClicked = Signal()
    createFolderClicked = Signal()
    clearFilterClicked = Signal()

    def __init__(self, get_current_dir: callable, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._get_current_dir = get_current_dir
        self.setObjectName("paneEmptyState")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAcceptDrops(True)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 24, 24, 24)
        lay.setSpacing(10)
        lay.addStretch(1)

        self.icon_label = QLabel(self)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.icon_label)

        self.title_label = QLabel("This folder is empty", self)
        self.title_label.setObjectName("emptyStateTitle")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.title_label)

        self.hint_label = QLabel("Create a file or folder, or drag items here.", self)
        self.hint_label.setObjectName("emptyStateHint")
        self.hint_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint_label.setWordWrap(True)
        lay.addWidget(self.hint_label)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch(1)

        self.new_file_btn = QPushButton(
            make_icon("file_plus", "#ffffff", 14),
            " New File",
            self,
        )
        self.new_file_btn.setObjectName("primaryBtn")
        self.new_file_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_file_btn.clicked.connect(self.createFileClicked.emit)
        btn_row.addWidget(self.new_file_btn)

        self.new_folder_btn = QPushButton(
            make_icon("folder_plus", SIGMA_PALETTE["text_primary"], 14),
            " New Folder",
            self,
        )
        self.new_folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_folder_btn.clicked.connect(self.createFolderClicked.emit)
        btn_row.addWidget(self.new_folder_btn)

        self.clear_filter_btn = QPushButton("Clear filter", self)
        self.clear_filter_btn.setObjectName("primaryBtn")
        self.clear_filter_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_filter_btn.clicked.connect(self.clearFilterClicked.emit)
        btn_row.addWidget(self.clear_filter_btn)

        btn_row.addStretch(1)
        lay.addLayout(btn_row)
        lay.addStretch(1)

    def set_mode(self, filter_text: str) -> None:
        is_filtered = bool(filter_text.strip())
        if is_filtered:
            pm = make_icon("filter", SIGMA_PALETTE["accent_blue"], 32).pixmap(32, 32)
            self.icon_label.setPixmap(pm)
            self.title_label.setText(f'No items match "{filter_text.strip()}"')
            self.hint_label.setText("Try another search term or clear the active filter.")
            self.new_file_btn.setVisible(False)
            self.new_folder_btn.setVisible(False)
            self.clear_filter_btn.setVisible(True)
        else:
            pm = make_icon("folder_open", SIGMA_PALETTE["text_muted"], 34).pixmap(34, 34)
            self.icon_label.setPixmap(pm)
            self.title_label.setText("This folder is empty")
            self.hint_label.setText("Create a file or folder, or drag items here.")
            self.new_file_btn.setVisible(True)
            self.new_folder_btn.setVisible(True)
            self.clear_filter_btn.setVisible(False)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasFormat(MINIFS_PATH_MIME):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if event.mimeData().hasFormat(MINIFS_PATH_MIME):
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        src_paths = _decode_minifs_mime(event.mimeData())
        if src_paths:
            self.moveRequested.emit(src_paths, normalize_gui_path(str(self._get_current_dir())))
            event.acceptProposedAction()
            return
        super().dropEvent(event)


class FileBrowserPane(QFrame):
    """Independent Sigma browser pane with Address bar, List/Grid views, and selection strip."""

    paneFocused = Signal(str)
    pathChanged = Signal(str, str)
    selectionChanged = Signal(str, list)
    itemActivated = Signal(str, str)
    quickViewRequested = Signal(str)
    createRequested = Signal(str, str)
    contextMenuRequested = Signal(str, str, list, QPoint)
    moveRequested = Signal(list, str)
    tagPopoverRequested = Signal(str, QPoint)
    undoRequested = Signal()
    deleteSelectedRequested = Signal(list)
    favoriteSelectedRequested = Signal(list)
    tagSelectedRequested = Signal(list, QPoint)

    backRequested = Signal(str)
    forwardRequested = Signal(str)
    refreshRequested = Signal(str)
    viewModeChanged = Signal(str, str)
    gridCardSizeChanged = Signal(str)
    sortChanged = Signal(str, str, bool)
    toggleHiddenRequested = Signal()
    renameRequested = Signal(str)

    def __init__(self, pane_id: str = "left", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("fileBrowserPane")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setProperty("active", "false")

        self._pane_id = pane_id
        self._pane_state = PaneState()
        self._vfs: VirtualFileSystem | None = None
        self._state_store: GuiStateStore | None = None
        self._row_entries: list[dict[str, object]] = []
        self._syncing_selection = False
        self._prev_selected_paths: list[str] = []
        self._addr_mode: str | None = None
        self._addr_compact: bool = False
        self._strip_compact: bool | None = None
        self._grid_card_size: str = "medium"
        self.setMinimumWidth(0)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 1. Per-Pane Action & Address Bar (responsive: 48px wide / 68px compact 2-row)
        self.addr_bar = QWidget(self)
        self.addr_bar.setObjectName("paneAddressBar")
        self.addr_bar.setMinimumWidth(0)
        self._addr_vbox = QVBoxLayout(self.addr_bar)
        self._addr_vbox.setContentsMargins(8, 5, 8, 5)
        self._addr_vbox.setSpacing(4)
        self._addr_row0 = QHBoxLayout()
        self._addr_row0.setContentsMargins(0, 0, 0, 0)
        self._addr_row0.setSpacing(4)
        self._addr_row1 = QHBoxLayout()
        self._addr_row1.setContentsMargins(0, 0, 0, 0)
        self._addr_row1.setSpacing(4)
        self._addr_vbox.addLayout(self._addr_row0)
        self._addr_vbox.addLayout(self._addr_row1)

        self.back_btn = self._make_nav_btn("chevron_left", "Back (Alt+Left)", self.addr_bar)
        self.back_btn.clicked.connect(self._on_back_clicked)

        self.forward_btn = self._make_nav_btn("chevron_right", "Forward (Alt+Right)", self.addr_bar)
        self.forward_btn.clicked.connect(self._on_forward_clicked)

        self.up_btn = self._make_nav_btn("arrow_up", "Parent Directory (Alt+Up)", self.addr_bar)
        self.up_btn.clicked.connect(self._on_up_clicked)

        self.home_btn = self._make_nav_btn("home", "Root (/)", self.addr_bar)
        self.home_btn.clicked.connect(lambda: self._emit_path_change("/"))

        self.refresh_btn = self._make_nav_btn("refresh", "Refresh", self.addr_bar)
        self.refresh_btn.clicked.connect(self._on_refresh_clicked)

        # Breadcrumb / Path Edit Stack
        self._addr_stack = QStackedWidget(self.addr_bar)
        self._addr_stack.setMinimumWidth(32)
        self._addr_stack.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )

        self.breadcrumbs_widget = QWidget(self._addr_stack)
        self.breadcrumbs_widget.setObjectName("paneBreadcrumbs")
        self.breadcrumbs_widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.breadcrumbs_widget.setMinimumWidth(0)
        self.breadcrumbs_widget.setToolTip("Double-click or press Ctrl+L to type a path")
        self._crumbs_lay = QHBoxLayout(self.breadcrumbs_widget)
        self._crumbs_lay.setContentsMargins(6, 0, 4, 0)
        self._crumbs_lay.setSpacing(2)
        self.breadcrumbs_widget.installEventFilter(self)

        self.path_edit = QLineEdit(self._addr_stack)
        self.path_edit.setObjectName("pathBar")
        self.path_edit.setMinimumWidth(32)
        self.path_edit.setPlaceholderText("/path/to/directory")
        self.path_edit.returnPressed.connect(self._on_path_submitted)
        self.path_edit.textEdited.connect(self._update_path_completions)
        self.path_edit.installEventFilter(self)

        self._completer_model = QStringListModel(self)
        self._completer = QCompleter(self._completer_model, self.path_edit)
        self._completer.setCaseSensitivity(Qt.CaseSensitivity.CaseSensitive)
        self._completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self._completer.activated.connect(self._on_completion_activated)
        self.path_edit.setCompleter(self._completer)

        self._addr_stack.addWidget(self.breadcrumbs_widget)
        self._addr_stack.addWidget(self.path_edit)

        # Inline Quick Filter
        self.filter_input = QLineEdit(self.addr_bar)
        self.filter_input.setObjectName("quickFilterInput")
        self.filter_input.setPlaceholderText("Filter...")
        self.filter_input.setClearButtonEnabled(True)
        self.filter_input.setMinimumWidth(50)
        self.filter_input.setMaximumWidth(180)
        self.filter_input.textChanged.connect(self._on_filter_changed)

        # Right Pane Actions
        self.create_btn = self._make_nav_btn("plus", "New Item", self.addr_bar)
        self.create_btn.clicked.connect(self._open_create_menu)

        self.view_toggle_btn = self._make_nav_btn(
            "grid_view", "Switch List / Grid View (Ctrl+G)", self.addr_bar
        )
        self.view_toggle_btn.clicked.connect(self._on_toggle_view_mode)

        self.grid_size_btn = QPushButton("M", self.addr_bar)
        self.grid_size_btn.setObjectName("gridSizePillBtn")
        self.grid_size_btn.setFixedSize(28, 28)
        self.grid_size_btn.setToolTip("Cycle Grid Card Size (Small / Medium / Large)")
        self.grid_size_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.grid_size_btn.clicked.connect(self._on_cycle_grid_size)
        self.grid_size_btn.setVisible(False)

        self.sort_btn = self._make_nav_btn("sort", "Sort & View Options", self.addr_bar)
        self.sort_btn.clicked.connect(self._open_sort_menu)

        self._apply_addr_bar_layout("wide")
        root.addWidget(self.addr_bar)

        # 2. Dual Browser Views Stack (List / Grid)
        self.view_stack = QStackedWidget(self)

        self.list_view = _DraggableTableWidget(self._current_dir, self.view_stack)
        self.list_view.horizontalHeader().sectionClicked.connect(self._on_header_clicked)
        self.list_view.itemSelectionChanged.connect(self._on_list_selection_changed)
        self.list_view.itemDoubleClicked.connect(self._on_list_double_clicked)
        self.list_view.customContextMenuRequested.connect(self._on_list_context_menu)
        self.list_view.moveRequested.connect(self.moveRequested.emit)
        self.list_view.installEventFilter(self)
        self.list_view.viewport().installEventFilter(self)

        self.grid_view = _DraggableListWidget(self._current_dir, self.view_stack)
        self.grid_view.itemSelectionChanged.connect(self._on_grid_selection_changed)
        self.grid_view.itemDoubleClicked.connect(self._on_grid_double_clicked)
        self.grid_view.customContextMenuRequested.connect(self._on_grid_context_menu)
        self.grid_view.moveRequested.connect(self.moveRequested.emit)
        self.grid_view.installEventFilter(self)
        self.grid_view.viewport().installEventFilter(self)

        self.empty_state = _DroppableEmptyState(self._current_dir, self.view_stack)
        self.empty_state.moveRequested.connect(self.moveRequested.emit)
        self.empty_state.createFileClicked.connect(
            lambda: self.createRequested.emit("file", self._pane_state.current_path)
        )
        self.empty_state.createFolderClicked.connect(
            lambda: self.createRequested.emit("folder", self._pane_state.current_path)
        )
        self.empty_state.clearFilterClicked.connect(self.filter_input.clear)
        self.empty_state.installEventFilter(self)

        self.view_stack.addWidget(self.list_view)
        self.view_stack.addWidget(self.grid_view)
        self.view_stack.addWidget(self.empty_state)
        root.addWidget(self.view_stack, 1)

        # 3. Bottom Selection & Status Strip (responsive: 40px wide / 56px compact)
        self.strip = QWidget(self)
        self.strip.setObjectName("selectionStrip")
        self.strip.setMinimumWidth(0)
        self._strip_vbox = QVBoxLayout(self.strip)
        self._strip_vbox.setContentsMargins(8, 3, 8, 3)
        self._strip_vbox.setSpacing(2)
        self._strip_row0 = QHBoxLayout()
        self._strip_row0.setContentsMargins(0, 0, 0, 0)
        self._strip_row0.setSpacing(4)
        self._strip_row1 = QHBoxLayout()
        self._strip_row1.setContentsMargins(0, 0, 0, 0)
        self._strip_row1.setSpacing(2)
        self._strip_vbox.addLayout(self._strip_row0)
        self._strip_vbox.addLayout(self._strip_row1)

        self.summary_label = QLabel("0 items", self.strip)
        self.summary_label.setObjectName("selectionSummaryLabel")
        self.summary_label.setMinimumWidth(0)
        self.summary_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )

        self.select_all_btn = self._make_strip_btn("Select all", self.select_all, self.strip)
        self.deselect_btn = self._make_strip_btn(
            "Deselect all", self.clear_selection, self.strip
        )
        self.fav_btn = self._make_strip_btn(
            "Favorite",
            lambda: self.favoriteSelectedRequested.emit(self.selected_paths()),
            self.strip,
        )
        self.tag_btn = self._make_strip_btn("Tag", self._on_strip_tag_clicked, self.strip)
        self.delete_btn = self._make_strip_btn(
            "Delete",
            lambda: self.deleteSelectedRequested.emit(self.selected_paths()),
            self.strip,
        )
        self.undo_btn = self._make_strip_btn("Undo", self.undoRequested.emit, self.strip)

        self._apply_strip_layout(compact=False)
        root.addWidget(self.strip)

        self._addr_stack.installEventFilter(self)

        # Focus-safe pane shortcuts
        self._install_shortcuts()
        self._rebuild_breadcrumbs("/")
        self._update_strip(0, 0, 0)

    def pane_id(self) -> str:
        return self._pane_id

    def _current_dir(self) -> str:
        return self._pane_state.current_path

    def _make_nav_btn(
        self, icon_name: str, tooltip: str, parent: QWidget | None = None
    ) -> QToolButton:
        btn = QToolButton(parent or self)
        btn.setObjectName("paneNavBtn")
        btn.setFixedSize(28, 28)
        btn.setIcon(make_icon(icon_name, SIGMA_PALETTE["text_secondary"], 15))
        btn.setIconSize(QSize(15, 15))
        btn.setToolTip(tooltip)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        return btn

    def _make_strip_btn(
        self, text: str, callback: callable, parent: QWidget | None = None
    ) -> QPushButton:
        btn = QPushButton(text, parent or self)
        btn.setObjectName("stripActionBtn")
        btn.setMinimumWidth(0)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(callback)
        return btn

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        w = event.size().width()
        addr_mode = "narrow" if w < 280 else "compact" if w < 540 else "wide"
        self._apply_addr_bar_layout(addr_mode)
        self._apply_strip_layout(compact=(w < 430))
        self._rebuild_breadcrumbs(self._pane_state.current_path)

    def _clear_hbox(self, lay: QHBoxLayout) -> None:
        while lay.count():
            lay.takeAt(0)

    def _apply_addr_bar_layout(self, mode: str) -> None:
        if self._addr_mode == mode:
            return
        self._addr_mode = mode
        compact = mode != "wide"
        narrow = mode == "narrow"
        self._addr_compact = compact

        self._clear_hbox(self._addr_row0)
        self._clear_hbox(self._addr_row1)

        nav_btns = (
            self.back_btn,
            self.forward_btn,
            self.up_btn,
            self.home_btn,
            self.refresh_btn,
            self.create_btn,
            self.view_toggle_btn,
            self.sort_btn,
        )
        btn_size = 22 if compact else 32
        icon_px = 12 if compact else 17
        for b in nav_btns:
            b.setFixedSize(btn_size, btn_size)
            b.setIconSize(QSize(icon_px, icon_px))

        self.home_btn.setVisible(not narrow)
        self.refresh_btn.setVisible(not narrow)

        if compact:
            self.addr_bar.setFixedHeight(68)
            self._addr_stack.setFixedHeight(26)
            self._addr_vbox.setContentsMargins(6, 4, 6, 4)
            self._addr_vbox.setSpacing(4)
            self._addr_row0.setSpacing(2)
            self._addr_row1.setSpacing(2)
            self.filter_input.setMinimumWidth(40)
            self.filter_input.setMaximumWidth(16777215)
            self.grid_size_btn.setVisible(False)

            self._addr_row0.addWidget(self.back_btn)
            self._addr_row0.addWidget(self.forward_btn)
            self._addr_row0.addWidget(self.up_btn)
            if not narrow:
                self._addr_row0.addWidget(self.home_btn)
                self._addr_row0.addWidget(self.refresh_btn)
            self._addr_row0.addWidget(self._addr_stack, 1)

            self._addr_row1.addWidget(self.filter_input, 1)
            self._addr_row1.addWidget(self.create_btn)
            self._addr_row1.addWidget(self.view_toggle_btn)
            self._addr_row1.addWidget(self.sort_btn)
        else:
            self.addr_bar.setFixedHeight(48)
            self._addr_stack.setFixedHeight(32)
            self._addr_vbox.setContentsMargins(10, 6, 10, 6)
            self._addr_vbox.setSpacing(0)
            self._addr_row0.setSpacing(5)
            self.filter_input.setMinimumWidth(110)
            self.filter_input.setMaximumWidth(200)
            self.grid_size_btn.setFixedSize(30, 30)
            self.grid_size_btn.setVisible(self._pane_state.view_mode == "grid")

            self._addr_row0.addWidget(self.back_btn)
            self._addr_row0.addWidget(self.forward_btn)
            self._addr_row0.addWidget(self.up_btn)
            self._addr_row0.addWidget(self.home_btn)
            self._addr_row0.addWidget(self.refresh_btn)
            self._addr_row0.addWidget(self._addr_stack, 2)
            self._addr_row0.addWidget(self.filter_input, 1)
            self._addr_row0.addWidget(self.create_btn)
            self._addr_row0.addWidget(self.view_toggle_btn)
            self._addr_row0.addWidget(self.grid_size_btn)
            self._addr_row0.addWidget(self.sort_btn)

    def _apply_strip_layout(self, compact: bool) -> None:
        if self._strip_compact is compact:
            return
        self._strip_compact = compact

        self._clear_hbox(self._strip_row0)
        self._clear_hbox(self._strip_row1)

        strip_btns = (
            self.select_all_btn,
            self.deselect_btn,
            self.fav_btn,
            self.tag_btn,
            self.delete_btn,
            self.undo_btn,
        )
        if compact:
            self.strip.setFixedHeight(56)
            self._strip_vbox.setContentsMargins(6, 3, 6, 3)
            self._strip_vbox.setSpacing(2)
            self._strip_row0.setSpacing(2)
            self._strip_row1.setSpacing(2)
            self.select_all_btn.setText("All")
            self.deselect_btn.setText("None")
            self.fav_btn.setText("Fav")
            self.tag_btn.setText("Tag")
            self.delete_btn.setText("Del")
            self.undo_btn.setText("Undo")
            for b in strip_btns:
                b.setStyleSheet("padding: 2px 4px; font-size: 11px;")

            self._strip_row0.addWidget(self.summary_label, 1)
            self._strip_row1.addStretch(1)
            for b in strip_btns:
                self._strip_row1.addWidget(b)
        else:
            self.strip.setFixedHeight(40)
            self._strip_vbox.setContentsMargins(14, 3, 12, 3)
            self._strip_vbox.setSpacing(0)
            self._strip_row0.setSpacing(6)
            self.select_all_btn.setText("Select all")
            self.deselect_btn.setText("Deselect all")
            self.fav_btn.setText("Favorite")
            self.tag_btn.setText("Tag")
            self.delete_btn.setText("Delete")
            self.undo_btn.setText("Undo")
            for b in strip_btns:
                b.setStyleSheet("")

            self._strip_row0.addWidget(self.summary_label, 1)
            for b in strip_btns:
                self._strip_row0.addWidget(b)

    def _install_shortcuts(self) -> None:
        def _bind(seq: str, slot: callable) -> None:
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc.activated.connect(slot)

        _bind("Space", self._on_space_shortcut)
        _bind("F2", self._on_f2_shortcut)
        _bind("Delete", self._on_delete_shortcut)
        _bind("/", self._on_slash_shortcut)
        _bind("Return", self._on_enter_shortcut)
        _bind("Enter", self._on_enter_shortcut)
        _bind("Backspace", self._on_backspace_shortcut)
        _bind("Ctrl+A", self._on_select_all_shortcut)

    def _is_text_input_focused(self) -> bool:
        fw = QApplication.focusWidget()
        return isinstance(fw, (QLineEdit, QPlainTextEdit, QTextEdit))

    def _on_space_shortcut(self) -> None:
        if self._is_text_input_focused():
            return
        sel = self.selected_paths()
        if sel:
            self.quickViewRequested.emit(sel[0])

    def _on_f2_shortcut(self) -> None:
        if self._is_text_input_focused():
            return
        sel = self.selected_paths()
        if sel:
            self.renameRequested.emit(sel[0])

    def _on_delete_shortcut(self) -> None:
        if self._is_text_input_focused():
            return
        sel = self.selected_paths()
        if sel:
            self.deleteSelectedRequested.emit(sel)

    def _on_slash_shortcut(self) -> None:
        if self._is_text_input_focused():
            return
        self.focus_filter()

    def _on_enter_shortcut(self) -> None:
        if self._is_text_input_focused():
            return
        sel = self.selected_paths()
        if sel:
            self.itemActivated.emit(self._pane_id, sel[0])

    def _on_backspace_shortcut(self) -> None:
        if self._is_text_input_focused():
            return
        self._on_up_clicked()

    def _on_select_all_shortcut(self) -> None:
        if self._is_text_input_focused():
            return
        self.select_all()

    def eventFilter(self, watched: object, event: object) -> bool:
        if (
            watched is self._addr_stack
            and hasattr(event, "type")
            and event.type() == QEvent.Type.Resize
        ):
            self._rebuild_breadcrumbs(self._pane_state.current_path)

        if (
            hasattr(event, "type")
            and event.type() == QMouseEvent.Type.MouseButtonPress
            and watched in (
                self.list_view,
                self.list_view.viewport(),
                self.grid_view,
                self.grid_view.viewport(),
                self.empty_state,
                self.breadcrumbs_widget,
            )
        ):
            self.paneFocused.emit(self._pane_id)

        if (
            watched is self.breadcrumbs_widget
            and hasattr(event, "type")
            and event.type() == QMouseEvent.Type.MouseButtonDblClick
        ):
            self.enter_path_edit()
            return True

        if watched is self.path_edit and hasattr(event, "type"):
            if (
                event.type() == QKeyEvent.Type.KeyPress
                and isinstance(event, QKeyEvent)
                and event.key() == Qt.Key.Key_Escape
            ):
                self.exit_path_edit()
                return True
            if (
                event.type() == QFocusEvent.Type.FocusOut
                and self._addr_stack.currentWidget() is self.path_edit
            ):
                if (
                    isinstance(event, QFocusEvent)
                    and event.reason() == Qt.FocusReason.PopupFocusReason
                ):
                    return False
                popup = self._completer.popup()
                if popup is not None and popup.isVisible():
                    return False
                self.exit_path_edit()
        return super().eventFilter(watched, event)  # type: ignore[arg-type]

    def set_active(self, active: bool) -> None:
        self.setProperty("active", "true" if active else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def set_pane_state(self, pane: PaneState) -> None:
        self._pane_state = pane
        self.back_btn.setEnabled(bool(pane.back_history))
        self.forward_btn.setEnabled(bool(pane.forward_history))
        self.up_btn.setEnabled(pane.current_path != "/")

        self.filter_input.blockSignals(True)
        self.filter_input.setText(pane.filter_text)
        self.filter_input.blockSignals(False)
        self._update_filter_visual(pane.filter_text)

        self.path_edit.setText(pane.current_path)
        self._rebuild_breadcrumbs(pane.current_path)

        is_grid = pane.view_mode == "grid"
        self.view_stack.setCurrentWidget(self.grid_view if is_grid else self.list_view)
        self.grid_size_btn.setVisible(is_grid and not bool(self._addr_compact))
        self.view_toggle_btn.setIcon(
            make_icon(
                "list_view" if is_grid else "grid_view",
                SIGMA_PALETTE["text_secondary"],
                17 if not self._addr_compact else 12,
            )
        )

    def set_grid_card_size(self, size: str) -> None:
        """Apply Small / Medium / Large card dimensions to Grid View."""
        if size not in ("small", "medium", "large"):
            return
        self._grid_card_size = size
        label_map = {"small": "S", "medium": "M", "large": "L"}
        self.grid_size_btn.setText(label_map[size])
        self.grid_view._card_delegate.set_card_size(size)
        self.grid_view.setGridSize(self.grid_view._card_delegate.grid_size())
        self.grid_view.doItemsLayout()
        self.grid_view.viewport().update()

    def _on_cycle_grid_size(self) -> None:
        order = ("small", "medium", "large")
        idx = order.index(self._grid_card_size) if self._grid_card_size in order else 1
        nxt = order[(idx + 1) % len(order)]
        self.set_grid_card_size(nxt)
        self.gridCardSizeChanged.emit(nxt)

    def compute_path_completions(self, text: str) -> list[str]:
        """Compute full-path Trie completions matching typed `text`."""
        if self._vfs is None:
            return []
        prefix = text.rsplit("/", 1)[-1]
        matches = self._vfs.autocomplete(prefix)
        if not text:
            return matches
        return [p for p in matches if p.startswith(text)]

    def _update_path_completions(self, text: str) -> None:
        self._completer_model.setStringList(self.compute_path_completions(text))

    def enter_path_edit(self) -> None:
        self.paneFocused.emit(self._pane_id)
        self.path_edit.setText(self._pane_state.current_path)
        self._update_path_completions(self._pane_state.current_path)
        self._addr_stack.setCurrentWidget(self.path_edit)
        self.path_edit.setFocus()
        self.path_edit.selectAll()

    def exit_path_edit(self) -> None:
        self.path_edit.setText(self._pane_state.current_path)
        self._addr_stack.setCurrentWidget(self.breadcrumbs_widget)

    def focus_filter(self) -> None:
        self.paneFocused.emit(self._pane_id)
        self.filter_input.setFocus()
        self.filter_input.selectAll()

    def _on_completion_activated(self, text: str) -> None:
        self.path_edit.setText(text)
        self._on_path_submitted()

    def _on_path_submitted(self) -> None:
        raw = self.path_edit.text().strip()
        self.exit_path_edit()
        if raw:
            self._emit_path_change(normalize_gui_path(raw))

    def _on_back_clicked(self) -> None:
        self.paneFocused.emit(self._pane_id)
        self.backRequested.emit(self._pane_id)

    def _on_forward_clicked(self) -> None:
        self.paneFocused.emit(self._pane_id)
        self.forwardRequested.emit(self._pane_id)

    def _on_refresh_clicked(self) -> None:
        self.paneFocused.emit(self._pane_id)
        self.refreshRequested.emit(self._pane_id)

    def _on_up_clicked(self) -> None:
        parent = parent_vfs_path(self._pane_state.current_path)
        if parent != self._pane_state.current_path:
            self._emit_path_change(parent)

    def _emit_path_change(self, path: str) -> None:
        self.paneFocused.emit(self._pane_id)
        self.pathChanged.emit(self._pane_id, normalize_gui_path(path))

    def _rebuild_breadcrumbs(self, path: str) -> None:
        while self._crumbs_lay.count():
            item = self._crumbs_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        norm = normalize_gui_path(path)
        parts = [seg for seg in norm.strip("/").split("/") if seg]

        # Build full (label, target_path) segments
        segments: list[tuple[str, str]] = [("/", "/")]
        acc = ""
        for seg in parts:
            acc = f"{acc}/{seg}"
            segments.append((seg, acc))

        # Collapse intermediate segments into '…' when horizontal space is tight
        avail_w = self._addr_stack.width() - 32
        if avail_w <= 40:
            avail_w = max(100, self.width() - (190 if self._addr_compact else 410))

        fm = self.breadcrumbs_widget.fontMetrics()

        def _est_width(items: list[tuple[str, str]]) -> int:
            total = 0
            for i, (lbl, _p) in enumerate(items):
                if i > 0:
                    total += 16  # separator + spacing
                total += fm.horizontalAdvance(lbl) + 16
            return total

        visible_segments = list(segments)
        collapsed_ancestors: list[tuple[str, str]] = []
        while len(visible_segments) > 2 and _est_width(visible_segments) > avail_w:
            if len(visible_segments) == 3 and collapsed_ancestors:
                # Only root + ellipsis + current left; stop dropping
                break
            drop_idx = 2 if collapsed_ancestors else 1
            if drop_idx >= len(visible_segments) - 1:
                break
            removed = visible_segments.pop(drop_idx)
            collapsed_ancestors.append(removed)
            if len(collapsed_ancestors) == 1:
                visible_segments.insert(1, ("…", removed[1]))
            else:
                visible_segments[1] = ("…", collapsed_ancestors[-1][1])

        # On extremely narrow panes, keep only the final segment with tooltip showing full path
        if len(visible_segments) > 1 and _est_width(visible_segments) > avail_w:
            visible_segments = [visible_segments[-1]]

        max_seg_w = max(48, avail_w - 20)
        for idx, (lbl, target_path) in enumerate(visible_segments):
            if idx > 0:
                sep = QLabel(">", self.breadcrumbs_widget)
                sep.setObjectName("breadcrumbSeparator")
                self._crumbs_lay.addWidget(sep)
                sep.show()
            is_active = idx == len(visible_segments) - 1 and lbl != "…"
            display_lbl = (
                fm.elidedText(lbl, Qt.TextElideMode.ElideRight, max_seg_w)
                if lbl not in ("/", "…")
                else lbl
            )
            btn = self._make_crumb_btn(
                display_lbl,
                target_path,
                is_active=is_active,
                tooltip=norm if is_active else target_path,
            )
            self._crumbs_lay.addWidget(btn)
            btn.show()

        self._crumbs_lay.addStretch(1)

        if avail_w >= 85:
            edit_btn = QToolButton(self.breadcrumbs_widget)
            edit_btn.setObjectName("paneNavBtn")
            edit_btn.setFixedSize(20, 20)
            edit_btn.setIcon(make_icon("edit", SIGMA_PALETTE["text_muted"], 11))
            edit_btn.setIconSize(QSize(11, 11))
            edit_btn.setToolTip("Edit Path (Ctrl+L)")
            edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            edit_btn.clicked.connect(self.enter_path_edit)
            self._crumbs_lay.addWidget(edit_btn)
            edit_btn.show()
        self._crumbs_lay.activate()
        self.breadcrumbs_widget.updateGeometry()

    def _make_crumb_btn(
        self,
        label: str,
        target_path: str,
        is_active: bool,
        tooltip: str = "",
    ) -> QPushButton:
        btn = QPushButton(label, self.breadcrumbs_widget)
        btn.setObjectName("breadcrumbSegment")
        btn.setFlat(True)
        btn.setMinimumWidth(0)
        btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        btn.setProperty("active", "true" if is_active else "false")
        btn.setToolTip(tooltip or target_path)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(lambda _checked=False, p=target_path: self._emit_path_change(p))
        return btn

    def refresh(self, vfs: VirtualFileSystem, state: GuiStateStore) -> None:
        """Load directory entries from `vfs`, apply filter/sort, and populate active view."""
        self._vfs = vfs
        self._state_store = state
        dir_path = normalize_gui_path(self._pane_state.current_path)
        show_hidden = state.prefs.show_hidden
        if state.prefs.grid_card_size != self._grid_card_size:
            self.set_grid_card_size(state.prefs.grid_card_size)
        all_tags = state.all_tags()

        try:
            raw_entries = vfs.ls_detailed(dir_path)
        except MiniFSError:
            raw_entries = []

        clip = state.clipboard()
        cut_paths = set(clip.paths) if clip.mode == "cut" else set()

        rows: list[dict[str, object]] = []
        for name, inode in raw_entries:
            if not show_hidden and is_hidden_name(name):
                continue
            full_path = join_vfs_path(dir_path, name)
            item_count = 0
            size_bytes = inode.size
            sym_status: str | None = None
            sym_err: str | None = None

            if inode.inode_type is InodeType.DIR:
                item_count, size_bytes = compute_dir_stats(vfs, full_path)
            elif inode.inode_type is InodeType.SYMLINK:
                sym_status, _, sym_err = resolve_symlink_status(vfs, full_path)

            tags = state.tags_for_path(full_path)
            tag_colors = [all_tags[t] for t in tags if t in all_tags]
            rows.append(
                {
                    "path": full_path,
                    "name": name,
                    "inode_type": inode.inode_type,
                    "size": size_bytes,
                    "items": item_count,
                    "modified_at": inode.modified_at,
                    "mtime": inode.mtime,
                    "tags": tags,
                    "tag_colors": tag_colors,
                    "symlink_target": inode.target,
                    "symlink_status": sym_status,
                    "symlink_error": sym_err,
                    "is_favorite": state.is_favorite(full_path),
                    "is_cut": full_path in cut_paths,
                    "is_hidden": is_hidden_name(name),
                    "preview_snippet": (
                        inode.content[:280]
                        if inode.inode_type is InodeType.FILE and inode.content
                        else ""
                    ),
                }
            )

        self._row_entries = rows
        self._render_entries()

    def _filtered_sorted_rows(self) -> list[dict[str, object]]:
        needle = self._pane_state.filter_text.strip().lower()
        rows = [
            r
            for r in self._row_entries
            if not needle or needle in str(r["name"]).lower()
        ]

        sort_by = self._pane_state.sort_by
        desc = self._pane_state.sort_desc

        def _type_rank(entry: dict[str, object]) -> int:
            itype = entry["inode_type"]
            if itype is InodeType.DIR:
                return 0
            if itype is InodeType.SYMLINK:
                return 1
            return 2

        if sort_by == "modified":
            rows.sort(
                key=lambda r: (
                    float(r["modified_at"]),  # type: ignore[arg-type]
                    int(r["mtime"]),  # type: ignore[arg-type]
                    str(r["name"]).lower(),
                ),
                reverse=desc,
            )
        elif sort_by == "size":
            rows.sort(
                key=lambda r: (
                    int(r["size"]),  # type: ignore[arg-type]
                    str(r["name"]).lower(),
                ),
                reverse=desc,
            )
        elif sort_by == "type":
            rows.sort(
                key=lambda r: (_type_rank(r), str(r["name"]).lower()),
                reverse=desc,
            )
        elif sort_by == "items":
            rows.sort(
                key=lambda r: (
                    int(r["items"]),  # type: ignore[arg-type]
                    str(r["name"]).lower(),
                ),
                reverse=desc,
            )
        else:
            # Default "name": folders first in ascending, or alphabetical
            rows.sort(
                key=lambda r: (
                    0 if r["inode_type"] is InodeType.DIR else 1,
                    str(r["name"]).lower(),
                ),
                reverse=desc,
            )
        return rows

    def _sync_sort_indicator(self) -> None:
        col_map = {"name": 0, "modified": 1, "items": 2, "size": 3}
        hdr = self.list_view.horizontalHeader()
        col = col_map.get(self._pane_state.sort_by)
        if col is None:
            hdr.setSortIndicatorShown(False)
        else:
            hdr.setSortIndicatorShown(True)
            order = (
                Qt.SortOrder.DescendingOrder
                if self._pane_state.sort_desc
                else Qt.SortOrder.AscendingOrder
            )
            hdr.setSortIndicator(col, order)

    def _render_entries(self) -> None:
        self._sync_sort_indicator()
        rows = self._filtered_sorted_rows()
        wanted_sel = set(self._pane_state.selected_paths)

        self._syncing_selection = True
        self.list_view.blockSignals(True)
        self.grid_view.blockSignals(True)
        try:
            self._populate_list_view(rows, wanted_sel)
            self._populate_grid_view(rows, wanted_sel)
        finally:
            self.list_view.blockSignals(False)
            self.grid_view.blockSignals(False)
            self._syncing_selection = False

        if not rows:
            self.empty_state.set_mode(self._pane_state.filter_text)
            self.view_stack.setCurrentWidget(self.empty_state)
        else:
            is_grid = self._pane_state.view_mode == "grid"
            self.view_stack.setCurrentWidget(self.grid_view if is_grid else self.list_view)

        self._refresh_strip_summary()

    def refresh_cut_state(self, state: GuiStateStore) -> None:
        """Update dimmed visual styling for cut clipboard items without refetching VFS."""
        clip = state.clipboard()
        cut_paths = set(clip.paths) if clip.mode == "cut" else set()
        for entry in self._row_entries:
            entry["is_cut"] = str(entry["path"]) in cut_paths
        self._render_entries()

    def _populate_list_view(self, rows: list[dict[str, object]], wanted_sel: set[str]) -> None:
        for r in range(self.list_view.rowCount()):
            for c in (0, 4):
                old_w = self.list_view.cellWidget(r, c)
                if old_w is not None:
                    self.list_view.removeCellWidget(r, c)
                    old_w.hide()
                    old_w.deleteLater()
        self.list_view.clearContents()
        self.list_view.setRowCount(0)
        self.list_view.setRowCount(len(rows))
        for row_idx, entry in enumerate(rows):
            self.list_view.setRowHeight(row_idx, 46)
            path = str(entry["path"])
            name = str(entry["name"])
            itype = entry["inode_type"]
            assert isinstance(itype, InodeType)
            sym_status = entry["symlink_status"]
            sym_target = entry["symlink_target"]

            icon_name = icon_name_for_path(name, itype)
            icon_color: str | None = None
            if itype is InodeType.SYMLINK:
                if sym_status == "loop":
                    icon_color = SIGMA_PALETTE["accent_danger"]
                elif sym_status == "dangling":
                    icon_color = SIGMA_PALETTE["accent_warning"]
                else:
                    icon_color = SIGMA_PALETTE["accent_teal"]

            is_cut = bool(entry.get("is_cut", False))
            is_hidden = bool(entry.get("is_hidden", False))
            mono_font = QFont("JetBrains Mono")
            mono_font.setPointSize(10)

            name_item = QTableWidgetItem("" if itype is InodeType.SYMLINK else name)
            if itype is not InodeType.SYMLINK:
                name_item.setIcon(make_icon(icon_name, icon_color, 20))
            if is_cut:
                name_item.setForeground(QColor("#697080"))
                f = name_item.font()
                f.setItalic(True)
                name_item.setFont(f)
            elif is_hidden:
                name_item.setForeground(QColor("#8b92a1"))
            name_item.setData(ROLE_PATH, path)
            name_item.setData(ROLE_NAME, name)
            name_item.setData(ROLE_INODE_TYPE, itype)
            name_item.setData(ROLE_SIZE, entry["size"])
            name_item.setData(ROLE_ITEMS, entry["items"])
            name_item.setData(ROLE_SYMLINK_STATUS, sym_status)
            name_item.setData(ROLE_SYMLINK_TARGET, sym_target)
            self.list_view.setItem(row_idx, 0, name_item)

            if itype is InodeType.SYMLINK:
                self.list_view.setCellWidget(
                    row_idx,
                    0,
                    self._make_symlink_name_cell(
                        name=name,
                        icon_name=icon_name,
                        icon_color=icon_color,
                        sym_status=str(sym_status or ""),
                        sym_target=str(sym_target or ""),
                        sym_error=str(entry["symlink_error"] or ""),
                        is_cut=is_cut,
                    ),
                )

            mod_text = format_modified(float(entry["modified_at"]))  # type: ignore[arg-type]
            mod_item = QTableWidgetItem(mod_text)
            mod_item.setFont(mono_font)
            mod_item.setForeground(QColor("#697080" if is_cut else SIGMA_PALETTE["text_muted"]))
            self.list_view.setItem(row_idx, 1, mod_item)

            if itype is InodeType.DIR:
                cnt = int(entry["items"])  # type: ignore[arg-type]
                items_text = f"{cnt} {'item' if cnt == 1 else 'items'}"
            else:
                items_text = "—"
            items_item = QTableWidgetItem(items_text)
            items_item.setFont(mono_font)
            items_item.setTextAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            items_item.setForeground(QColor("#697080" if is_cut else SIGMA_PALETTE["text_muted"]))
            self.list_view.setItem(row_idx, 2, items_item)

            size_text = (
                "—"
                if itype is InodeType.SYMLINK
                else format_bytes(int(entry["size"]))  # type: ignore[arg-type]
            )
            size_item = QTableWidgetItem(size_text)
            size_item.setFont(mono_font)
            size_item.setTextAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            size_item.setForeground(
                QColor(
                    "#697080"
                    if is_cut
                    else "#8b92a1"
                    if is_hidden
                    else SIGMA_PALETTE["text_secondary"]
                )
            )
            self.list_view.setItem(row_idx, 3, size_item)

            tags_item = QTableWidgetItem("")
            self.list_view.setItem(row_idx, 4, tags_item)
            self.list_view.setCellWidget(
                row_idx,
                4,
                self._make_tags_cell(
                    path=path,
                    tags=list(entry["tags"]),  # type: ignore[arg-type]
                    colors=list(entry["tag_colors"]),  # type: ignore[arg-type]
                ),
            )

            if path in wanted_sel:
                self.list_view.selectRow(row_idx)

    def _make_symlink_name_cell(
        self,
        name: str,
        icon_name: str,
        icon_color: str | None,
        sym_status: str,
        sym_target: str,
        sym_error: str,
        is_cut: bool = False,
    ) -> QWidget:
        cell = QWidget()
        cell.setStyleSheet("background-color: transparent;")
        cell.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        lay = QHBoxLayout(cell)
        lay.setContentsMargins(6, 2, 6, 2)
        lay.setSpacing(6)

        icon_lbl = QLabel(cell)
        icon_lbl.setStyleSheet("background-color: transparent;")
        icon_lbl.setPixmap(make_icon(icon_name, icon_color, 20).pixmap(20, 20))
        icon_lbl.setFixedSize(20, 20)
        lay.addWidget(icon_lbl)

        name_lbl = _ElidedLabel(name, cell, min_w=56)
        name_lbl.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        name_lbl.setToolTip(name)
        if is_cut:
            name_lbl.setStyleSheet(
                "background-color: transparent; color: #697080; font-style: italic;"
            )
        else:
            name_lbl.setStyleSheet("background-color: transparent;")
        lay.addWidget(name_lbl, 0)

        if sym_status == "loop":
            badge_obj = "eloopBadge"
            full_badge = sym_error or "ELOOP: cycle"
        elif sym_status == "dangling":
            badge_obj = "danglingBadge"
            full_badge = f"Dangling -> {sym_target}" if sym_target else "Dangling"
        else:
            badge_obj = "symlinkPill"
            full_badge = f"Symbolic link: {sym_target}"

        badge = _ElidedLabel(full_badge, cell, min_w=48)
        badge.setObjectName(badge_obj)
        badge.setToolTip(full_badge)
        badge.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        badge_nat_w = badge.fontMetrics().horizontalAdvance(full_badge) + 20
        badge.setMaximumWidth(min(220, max(56, badge_nat_w)))
        lay.addWidget(badge, 1)
        lay.addStretch(0)
        return cell

    def _make_tags_cell(self, path: str, tags: list[str], colors: list[str]) -> QWidget:
        cell = QWidget()
        cell.setStyleSheet("background-color: transparent;")
        lay = QHBoxLayout(cell)
        lay.setContentsMargins(4, 2, 4, 2)
        lay.setSpacing(4)

        col_w = max(120, self.list_view.columnWidth(4))
        budget = col_w - 42  # reserve space for tag button + padding
        shown = 0
        fm = self.list_view.fontMetrics()

        for idx, tag_name in enumerate(tags):
            remaining_after = len(tags) - (idx + 1)
            reserve_more = 26 if remaining_after > 0 else 0
            chip_text = fm.elidedText(tag_name, Qt.TextElideMode.ElideRight, 76)
            needed = fm.horizontalAdvance(chip_text) + 20
            if shown > 0 and (needed + reserve_more > budget or shown >= 2):
                break
            color = colors[idx] if idx < len(colors) else SIGMA_PALETTE["accent_blue"]
            chip = QLabel(chip_text, cell)
            chip.setObjectName("tagChip")
            chip.setToolTip(tag_name)
            chip.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            chip.setStyleSheet(
                f"border-color: {color}; color: {SIGMA_PALETTE['text_primary']};"
            )
            chip.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            lay.addWidget(chip)
            budget -= needed + 4
            shown += 1

        hidden_count = len(tags) - shown
        if hidden_count > 0:
            more = QLabel(f"+{hidden_count}", cell)
            more.setObjectName("cardMeta")
            more.setToolTip(", ".join(tags))
            more.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            lay.addWidget(more)

        lay.addStretch(1)
        add_btn = QToolButton(cell)
        add_btn.setObjectName("paneNavBtn")
        add_btn.setFixedSize(22, 22)
        add_btn.setIcon(make_icon("tag", SIGMA_PALETTE["text_muted"], 12))
        add_btn.setToolTip("Edit Tags")
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_btn.clicked.connect(
            lambda _checked=False, p=path, b=add_btn: self.tagPopoverRequested.emit(
                p, b.mapToGlobal(QPoint(0, b.height()))
            )
        )
        lay.addWidget(add_btn)
        return cell

    def _populate_grid_view(self, rows: list[dict[str, object]], wanted_sel: set[str]) -> None:
        self.grid_view.clear()
        for entry in rows:
            path = str(entry["path"])
            name = str(entry["name"])
            item = QListWidgetItem(name)
            item.setData(ROLE_PATH, path)
            item.setData(ROLE_NAME, name)
            item.setData(ROLE_INODE_TYPE, entry["inode_type"])
            item.setData(ROLE_SIZE, entry["size"])
            item.setData(ROLE_ITEMS, entry["items"])
            item.setData(ROLE_MODIFIED, entry["modified_at"])
            item.setData(ROLE_TAGS, entry["tags"])
            item.setData(ROLE_TAG_COLORS, entry["tag_colors"])
            item.setData(ROLE_SYMLINK_TARGET, entry["symlink_target"])
            item.setData(ROLE_SYMLINK_STATUS, entry["symlink_status"])
            item.setData(ROLE_IS_FAVORITE, entry["is_favorite"])
            item.setData(ROLE_IS_CUT, bool(entry.get("is_cut", False)))
            item.setData(ROLE_IS_HIDDEN, bool(entry.get("is_hidden", False)))
            item.setData(ROLE_PREVIEW_SNIPPET, str(entry.get("preview_snippet", "")))
            self.grid_view.addItem(item)
            if path in wanted_sel:
                item.setSelected(True)

    def visible_paths(self) -> list[str]:
        return [str(r["path"]) for r in self._filtered_sorted_rows()]

    def selected_paths(self) -> list[str]:
        if self._pane_state.view_mode == "grid":
            return [
                str(item.data(ROLE_PATH))
                for item in self.grid_view.selectedItems()
                if isinstance(item.data(ROLE_PATH), str)
            ]
        paths: list[str] = []
        seen: set[int] = set()
        for idx in self.list_view.selectionModel().selectedRows():
            r = idx.row()
            if r in seen:
                continue
            seen.add(r)
            item = self.list_view.item(r, 0)
            if item is not None and isinstance(item.data(ROLE_PATH), str):
                paths.append(str(item.data(ROLE_PATH)))
        return paths

    def set_selected_paths(self, paths: list[str]) -> None:
        """Programmatically select `paths` with selection signals blocked."""
        target_set = {normalize_gui_path(p) for p in paths}
        self._pane_state.selected_paths = [p for p in paths]
        self._prev_selected_paths = [p for p in paths]

        self._syncing_selection = True
        self.list_view.blockSignals(True)
        self.grid_view.blockSignals(True)
        try:
            self.list_view.clearSelection()
            for r in range(self.list_view.rowCount()):
                item = self.list_view.item(r, 0)
                if item is not None and item.data(ROLE_PATH) in target_set:
                    self.list_view.selectRow(r)

            self.grid_view.clearSelection()
            for i in range(self.grid_view.count()):
                item = self.grid_view.item(i)
                if item is not None and item.data(ROLE_PATH) in target_set:
                    item.setSelected(True)
        finally:
            self.list_view.blockSignals(False)
            self.grid_view.blockSignals(False)
            self._syncing_selection = False

        self._refresh_strip_summary()

    def select_all(self) -> None:
        if self._pane_state.view_mode == "grid":
            self.grid_view.selectAll()
        else:
            self.list_view.selectAll()

    def clear_selection(self) -> None:
        self.list_view.clearSelection()
        self.grid_view.clearSelection()

    def restore_previous_selection(self) -> None:
        """Restore the selection prior to the last selectionChanged event."""
        self.set_selected_paths(self._prev_selected_paths)

    def _on_list_selection_changed(self) -> None:
        if self._syncing_selection or self._pane_state.view_mode != "list":
            return
        sel = self.selected_paths()
        self._prev_selected_paths = list(self._pane_state.selected_paths)
        self._pane_state.selected_paths = list(sel)
        self._refresh_strip_summary()
        self.selectionChanged.emit(self._pane_id, sel)

    def _on_grid_selection_changed(self) -> None:
        if self._syncing_selection or self._pane_state.view_mode != "grid":
            return
        sel = self.selected_paths()
        self._prev_selected_paths = list(self._pane_state.selected_paths)
        self._pane_state.selected_paths = list(sel)
        self._refresh_strip_summary()
        self.selectionChanged.emit(self._pane_id, sel)

    def _refresh_strip_summary(self) -> None:
        visible_count = self.list_view.rowCount()
        total_unfiltered = len(self._row_entries)
        sel_paths = set(self.selected_paths())
        sel_bytes = sum(
            int(r["size"])  # type: ignore[arg-type]
            for r in self._row_entries
            if str(r["path"]) in sel_paths
        )
        undo_depth = int(self._vfs.stats()["undo_depth"]) if self._vfs is not None else 0
        self._update_strip(
            visible_count,
            len(sel_paths),
            sel_bytes,
            undo_depth,
            total_unfiltered=total_unfiltered,
        )

    def _update_strip(
        self,
        total_items: int,
        selected_count: int,
        selected_bytes: int,
        undo_depth: int = 0,
        total_unfiltered: int | None = None,
    ) -> None:
        if selected_count > 0:
            noun = "item" if selected_count == 1 else "items"
            self.summary_label.setText(
                f"{selected_count} {noun} selected · {format_bytes(selected_bytes)}"
            )
        elif total_unfiltered is not None and total_unfiltered > total_items:
            noun = "item" if total_unfiltered == 1 else "items"
            self.summary_label.setText(f"{total_items} of {total_unfiltered} {noun}")
        else:
            noun = "item" if total_items == 1 else "items"
            self.summary_label.setText(f"{total_items} {noun}")

        has_sel = selected_count > 0
        self.select_all_btn.setVisible(total_items > 0)
        self.deselect_btn.setVisible(has_sel)
        self.fav_btn.setVisible(has_sel)
        self.tag_btn.setVisible(has_sel)
        self.delete_btn.setVisible(has_sel)
        self.undo_btn.setVisible(undo_depth > 0)

    def _on_list_double_clicked(self, item: QTableWidgetItem) -> None:
        row_item = self.list_view.item(item.row(), 0)
        if row_item is None:
            return
        path = row_item.data(ROLE_PATH)
        if isinstance(path, str):
            self.itemActivated.emit(self._pane_id, path)

    def _on_grid_double_clicked(self, item: QListWidgetItem) -> None:
        path = item.data(ROLE_PATH)
        if isinstance(path, str):
            self.itemActivated.emit(self._pane_id, path)

    def _on_list_context_menu(self, pos: QPoint) -> None:
        item = self.list_view.itemAt(pos)
        if item is not None:
            row_item = self.list_view.item(item.row(), 0)
            if row_item is not None and not row_item.isSelected():
                self.set_selected_paths([str(row_item.data(ROLE_PATH))])
        global_pos = self.list_view.viewport().mapToGlobal(pos)
        self.contextMenuRequested.emit(
            self._pane_id,
            self._pane_state.current_path,
            self.selected_paths(),
            global_pos,
        )

    def _on_grid_context_menu(self, pos: QPoint) -> None:
        item = self.grid_view.itemAt(pos)
        if item is not None and not item.isSelected():
            self.set_selected_paths([str(item.data(ROLE_PATH))])
        global_pos = self.grid_view.viewport().mapToGlobal(pos)
        self.contextMenuRequested.emit(
            self._pane_id,
            self._pane_state.current_path,
            self.selected_paths(),
            global_pos,
        )

    def _update_filter_visual(self, text: str) -> None:
        is_active = bool(text.strip())
        self.filter_input.setProperty("active", "true" if is_active else "false")
        self.filter_input.style().unpolish(self.filter_input)
        self.filter_input.style().polish(self.filter_input)

    def _on_filter_changed(self, text: str) -> None:
        self._pane_state.filter_text = text
        self._update_filter_visual(text)
        self._render_entries()

    def _on_toggle_view_mode(self) -> None:
        self.paneFocused.emit(self._pane_id)
        new_mode = "grid" if self._pane_state.view_mode == "list" else "list"
        self._pane_state.view_mode = new_mode
        self.set_pane_state(self._pane_state)
        self._render_entries()
        self.viewModeChanged.emit(self._pane_id, new_mode)

    def _on_header_clicked(self, col: int) -> None:
        col_map = {0: "name", 1: "modified", 2: "items", 3: "size"}
        field = col_map.get(col)
        if field is None:
            return
        if self._pane_state.sort_by == field:
            self._pane_state.sort_desc = not self._pane_state.sort_desc
        else:
            self._pane_state.sort_by = field
            self._pane_state.sort_desc = False
        self._render_entries()
        self.sortChanged.emit(self._pane_id, field, self._pane_state.sort_desc)

    def _open_create_menu(self) -> None:
        self.paneFocused.emit(self._pane_id)
        menu = QMenu(self)
        act_folder = menu.addAction(
            make_icon("folder_plus", None, 15),
            "New Folder (Ctrl+Shift+N)",
        )
        act_file = menu.addAction(
            make_icon("file_plus", None, 15),
            "New File (Ctrl+N)",
        )
        act_link = menu.addAction(
            make_icon("link_plus", None, 15),
            "New Symlink (Ctrl+Shift+L)",
        )
        chosen = menu.exec(self.create_btn.mapToGlobal(QPoint(0, self.create_btn.height())))
        cur = self._pane_state.current_path
        if chosen is act_folder:
            self.createRequested.emit("folder", cur)
        elif chosen is act_file:
            self.createRequested.emit("file", cur)
        elif chosen is act_link:
            self.createRequested.emit("symlink", cur)

    def _open_sort_menu(self) -> None:
        self.paneFocused.emit(self._pane_id)
        menu = QMenu(self)
        for key, label in (
            ("name", "Sort by Name"),
            ("modified", "Sort by Modified"),
            ("size", "Sort by Size"),
            ("type", "Sort by Type"),
        ):
            act = menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(self._pane_state.sort_by == key)
            act.triggered.connect(
                lambda _checked=False, k=key: self._apply_sort(k, self._pane_state.sort_desc)
            )
        menu.addSeparator()
        asc_act = menu.addAction("Ascending")
        asc_act.setCheckable(True)
        asc_act.setChecked(not self._pane_state.sort_desc)
        asc_act.triggered.connect(
            lambda: self._apply_sort(self._pane_state.sort_by, False)
        )
        desc_act = menu.addAction("Descending")
        desc_act.setCheckable(True)
        desc_act.setChecked(self._pane_state.sort_desc)
        desc_act.triggered.connect(
            lambda: self._apply_sort(self._pane_state.sort_by, True)
        )
        menu.addSeparator()
        size_menu = menu.addMenu("Grid Card Size")
        for sz_key, sz_label in (("small", "Small"), ("medium", "Medium"), ("large", "Large")):
            sz_act = size_menu.addAction(sz_label)
            sz_act.setCheckable(True)
            sz_act.setChecked(self._grid_card_size == sz_key)
            sz_act.triggered.connect(
                lambda _checked=False, s=sz_key: self._select_grid_card_size(s)
            )
        menu.addSeparator()
        hidden_act = menu.addAction("Show Hidden Files (Ctrl+H)")
        hidden_act.setCheckable(True)
        hidden_act.setChecked(
            self._state_store.prefs.show_hidden if self._state_store is not None else False
        )
        hidden_act.triggered.connect(self.toggleHiddenRequested.emit)
        refresh_act = menu.addAction("Refresh (F5)")
        refresh_act.triggered.connect(self._on_refresh_clicked)
        menu.exec(self.sort_btn.mapToGlobal(QPoint(0, self.sort_btn.height())))

    def _select_grid_card_size(self, size: str) -> None:
        self.set_grid_card_size(size)
        self.gridCardSizeChanged.emit(size)

    def _apply_sort(self, sort_by: str, sort_desc: bool) -> None:
        self._pane_state.sort_by = sort_by
        self._pane_state.sort_desc = sort_desc
        self._render_entries()
        self.sortChanged.emit(self._pane_id, sort_by, sort_desc)

    def _on_strip_tag_clicked(self) -> None:
        sel = self.selected_paths()
        if sel:
            pos = self.tag_btn.mapToGlobal(QPoint(0, 0))
            self.tagSelectedRequested.emit(sel, pos)
