"""Sigma File Manager v2 design tokens and QSS stylesheet for MiniFS."""

from __future__ import annotations

from pathlib import Path

_ASSETS_DIR = (Path(__file__).resolve().parent / "assets").as_posix()

SIGMA_PALETTE: dict[str, str] = {
    "bg_base": "#24262c",
    "bg_rail": "#1d1f25",
    "bg_toolbar": "#2b2e36",
    "bg_surface": "#282b33",
    "bg_surface_hover": "#323640",
    "bg_muted": "#2e313a",
    "bg_popover": "#21232a",
    "border_subtle": "#363a45",
    "border_active": "#566f90",
    "text_primary": "#e0e2e6",
    "text_secondary": "#b8bcc4",
    "text_muted": "#808694",
    "accent_teal": "#008a7c",
    "accent_teal_bg": "rgba(0,138,124,0.20)",
    "accent_blue": "#4791e6",
    "accent_danger": "#ec493c",
    "accent_warning": "#d99326",
    "accent_purple": "#9b6be3",
}

SIGMA_STYLESHEET = """
QMainWindow, QDialog {
    background-color: #24262c;
    color: #e0e2e6;
    font-family: "Inter", "Segoe UI", "Noto Sans", sans-serif;
    font-size: 14px;
}

QMessageBox {
    background-color: #21232a;
    color: #e0e2e6;
    font-size: 14px;
}

QMessageBox QLabel {
    color: #e0e2e6;
    font-size: 13.5px;
}

QWidget {
    color: #e0e2e6;
    font-family: "Inter", "Segoe UI", "Noto Sans", sans-serif;
}

/* ============================================================
   Slim Left Navigation Rail (48px)
   ============================================================ */
QWidget#navRail {
    background-color: #1d1f25;
    border-right: 1px solid #363a45;
}

QToolButton#railLogoBtn {
    background-color: #242b38;
    border: none;
    border-bottom: 1px solid #363a45;
    border-radius: 0px;
    padding: 0px;
}

QToolButton#railLogoBtn:hover {
    background-color: #2f3a4d;
}

QToolButton#railNavBtn {
    background-color: transparent;
    border: none;
    border-radius: 6px;
    padding: 0px;
}

QToolButton#railNavBtn:hover {
    background-color: #323640;
}

QToolButton#railNavBtn[active="true"] {
    background-color: #2c3747;
    border: 1px solid #4791e6;
}

QFrame#railSeparator {
    background-color: #363a45;
    max-height: 1px;
    min-height: 1px;
}

/* ============================================================
   Top Window Toolbar (48px) & Sigma Tab Bar
   ============================================================ */
QWidget#windowToolbar {
    background-color: #2b2e36;
    border-bottom: 1px solid #363a45;
}

QToolButton#toolbarIconBtn {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 4px;
}

QToolButton#toolbarIconBtn:hover {
    background-color: #323640;
    border-color: #363a45;
}

QToolButton#toolbarIconBtn[active="true"] {
    background-color: #2c3747;
    border-color: #566f90;
}

QPushButton#toolbarStatusBtn {
    background-color: #2e313a;
    border: 1px solid #363a45;
    border-radius: 7px;
    padding: 4px 10px;
    color: #b8bcc4;
    font-size: 13px;
    font-weight: 600;
}

QPushButton#toolbarStatusBtn:hover {
    background-color: #323640;
    border-color: #566f90;
    color: #e0e2e6;
}

QLabel#statusBadge {
    background-color: #008a7c;
    color: #ffffff;
    border-radius: 9px;
    padding: 1px 7px;
    font-size: 12px;
    font-weight: 700;
}

QLabel#statusBadge[error="true"] {
    background-color: #ec493c;
}

QWidget#sigmaTabBar {
    background-color: transparent;
}

QScrollArea#tabScrollArea {
    background-color: transparent;
    border: none;
}

QWidget#tabScrollContent {
    background-color: transparent;
}

QFrame#sigmaTab {
    background-color: #24262c;
    border: 1px solid #363a45;
    border-radius: 6px;
}

QFrame#sigmaTab:hover {
    background-color: #323640;
}

QFrame#sigmaTab[active="true"] {
    background-color: #282b33;
    border: 1px solid #566f90;
    border-left: 2px solid #4791e6;
}

QLabel#sigmaTabLabel {
    color: #b8bcc4;
    font-size: 13px;
    font-weight: 500;
}

QFrame#sigmaTab[active="true"] QLabel#sigmaTabLabel {
    color: #e0e2e6;
    font-weight: 600;
}

QToolButton#tabCloseBtn {
    background-color: transparent;
    border: none;
    border-radius: 4px;
    padding: 2px;
}

QToolButton#tabCloseBtn:hover {
    background-color: #363a45;
}

QToolButton#newTabBtn {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 2px;
}

QToolButton#newTabBtn:hover {
    background-color: #323640;
    border-color: #363a45;
}

/* ============================================================
   Pages & Section Headers
   ============================================================ */
QWidget#homePage,
QWidget#navigatorPage,
QWidget#dashboardPage,
QWidget#settingsPage {
    background-color: #24262c;
}

QScrollArea#pageScrollArea {
    background-color: #24262c;
    border: none;
}

QScrollArea#pageScrollArea > QWidget > QWidget,
QWidget#pageScrollContent {
    background-color: #24262c;
}

QScrollArea#railScrollArea {
    background-color: #1d1f25;
    border: none;
}

QScrollArea#railScrollArea > QWidget > QWidget,
QWidget#railScrollContent {
    background-color: #1d1f25;
}

QScrollArea#popoverScrollArea {
    background-color: #21232a;
    border: none;
}

QScrollArea#popoverScrollArea > QWidget > QWidget,
QWidget#popoverScrollContent {
    background-color: #21232a;
}

QScrollArea#filmstripScrollArea {
    background-color: #1a1c22;
    border: 1px solid #363a45;
    border-radius: 6px;
}

QScrollArea#filmstripScrollArea > QWidget > QWidget,
QWidget#filmstripScrollContent {
    background-color: #1a1c22;
}

QLabel#pageTitle {
    color: #e0e2e6;
    font-size: 26px;
    font-weight: 700;
}

QLabel#pageSubtitle {
    color: #808694;
    font-size: 13.5px;
}

QLabel#sectionHeader {
    color: #808694;
    font-size: 11.5px;
    font-weight: 700;
    letter-spacing: 0.9px;
}

/* ============================================================
   Home Page Cards & Banner
   ============================================================ */
QWidget#homeBanner {
    background-color: #24262c;
}

QLabel#homeBannerTitle {
    color: #e0e2e6;
    font-size: 27px;
    font-weight: 700;
}

QToolButton#bannerActionBtn {
    background-color: rgba(40, 43, 51, 0.78);
    border: 1px solid #363a45;
    border-radius: 7px;
    padding: 4px;
}

QToolButton#bannerActionBtn:hover {
    background-color: #323640;
    border-color: #566f90;
}

QFrame#homeDirCard,
QFrame#homeDriveCard,
QFrame#homeRecentCard {
    background-color: #282b33;
    border: 1px solid #363a45;
    border-radius: 10px;
}

QFrame#homeDirCard:hover,
QFrame#homeDriveCard:hover,
QFrame#homeRecentCard:hover {
    background-color: #30343e;
    border-color: #566f90;
}

QLabel#cardTitle {
    color: #e0e2e6;
    font-size: 14.5px;
    font-weight: 600;
}

QLabel#cardMeta {
    color: #808694;
    font-family: "JetBrains Mono", "Fira Code", "Cascadia Mono", monospace;
    font-size: 12px;
}

QLabel#dashStatCount {
    color: #e0e2e6;
    font-family: "JetBrains Mono", "Fira Code", "Cascadia Mono", monospace;
    font-size: 23px;
    font-weight: 700;
}

QLabel#drivePercentPill {
    background-color: #21232a;
    border: 1px solid #363a45;
    border-radius: 10px;
    padding: 2px 8px;
    color: #b8bcc4;
    font-family: "JetBrains Mono", "Fira Code", "Cascadia Mono", monospace;
    font-size: 11.5px;
    font-weight: 600;
}

/* ============================================================
   Navigator Left Panel (Tree / Quick Access)
   ============================================================ */
QWidget#navigationPanel {
    background-color: #1d1f25;
    border-right: 1px solid #363a45;
}

QFrame#segmentedTrack {
    background-color: #2e313a;
    border: 1px solid #363a45;
    border-radius: 7px;
}

QPushButton#segmentedBtn {
    background-color: transparent;
    border: none;
    border-radius: 5px;
    padding: 5px 10px;
    color: #808694;
    font-size: 13px;
    font-weight: 600;
}

QPushButton#segmentedBtn:hover {
    color: #e0e2e6;
}

QPushButton#segmentedBtn[active="true"] {
    background-color: #282b33;
    color: #e0e2e6;
    border: 1px solid #566f90;
}

QTreeWidget#navTree {
    background-color: #1d1f25;
    border: none;
    outline: none;
    padding: 4px;
    color: #b8bcc4;
    font-size: 13.5px;
    show-decoration-selected: 0;
}

QTreeWidget#navTree::item {
    height: 36px;
    padding: 2px 8px;
    border-radius: 6px;
}

QTreeWidget#navTree::item:hover {
    background-color: #323640;
    color: #e0e2e6;
}

QTreeWidget#navTree::branch:selected,
QTreeWidget#navTree::branch:hover {
    background-color: #1d1f25;
}

QTreeWidget#navTree::item:selected {
    background-color: #2c3747;
    color: #e0e2e6;
}

QPushButton#quickAccessSectionBtn {
    background-color: transparent;
    border: none;
    border-radius: 6px;
    padding: 7px 8px;
    text-align: left;
    color: #808694;
    font-size: 11.5px;
    font-weight: 700;
    letter-spacing: 0.7px;
}

QPushButton#quickAccessSectionBtn:hover {
    background-color: #282b33;
    color: #e0e2e6;
}

QPushButton#quickAccessItemBtn {
    background-color: transparent;
    border: none;
    border-radius: 6px;
    padding: 8px 10px;
    text-align: left;
    color: #b8bcc4;
    font-size: 13.5px;
}

QPushButton#quickAccessItemBtn:hover {
    background-color: #323640;
    color: #e0e2e6;
}

QPushButton#quickAccessItemBtn[active="true"] {
    background-color: #2c3747;
    color: #e0e2e6;
    font-weight: 600;
}

/* ============================================================
   File Browser Pane, Address Bar, Views & Selection Strip
   ============================================================ */
QFrame#fileBrowserPane {
    background-color: #24262c;
    border: none;
    border-top: 2px solid transparent;
}

QFrame#fileBrowserPane[active="true"] {
    border-top: 2px solid #4791e6;
}

QWidget#paneAddressBar {
    background-color: #282b33;
    border-bottom: 1px solid #363a45;
}

QFrame#fileBrowserPane[active="true"] QWidget#paneAddressBar {
    background-color: #2c313d;
    border-bottom: 1px solid #485b75;
}

QPushButton#gridSizePillBtn {
    background-color: #24262c;
    border: 1px solid #363a45;
    border-radius: 5px;
    padding: 2px 7px;
    color: #b8bcc4;
    font-family: "JetBrains Mono", "Fira Code", "Cascadia Mono", monospace;
    font-size: 11.5px;
    font-weight: 700;
}

QPushButton#gridSizePillBtn:hover {
    background-color: #323640;
    border-color: #566f90;
    color: #e0e2e6;
}

QWidget#paneBreadcrumbs {
    background-color: #24262c;
    border: 1px solid #363a45;
    border-radius: 6px;
}

QWidget#paneBreadcrumbs:hover {
    border-color: #566f90;
}

QPushButton#breadcrumbSegment {
    background-color: transparent;
    border: none;
    border-radius: 4px;
    padding: 2px 6px;
    color: #808694;
    font-family: "JetBrains Mono", "Fira Code", "Cascadia Mono", monospace;
    font-size: 13px;
    font-weight: 500;
}

QPushButton#breadcrumbSegment:hover {
    background-color: #323640;
    color: #e0e2e6;
}

QPushButton#breadcrumbSegment[active="true"] {
    color: #e0e2e6;
    font-weight: 700;
}

QLabel#breadcrumbSeparator {
    color: #808694;
    font-family: "JetBrains Mono", "Fira Code", "Cascadia Mono", monospace;
    font-size: 12.5px;
    padding: 0 1px;
}

QToolButton#paneNavBtn {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 0px;
}

QToolButton#paneNavBtn:hover {
    background-color: #323640;
    border-color: #363a45;
}

QToolButton#paneNavBtn:disabled {
    color: #555966;
    background-color: transparent;
    border-color: transparent;
}

QLineEdit,
QSpinBox,
QComboBox {
    background-color: #2e313a;
    border: 1px solid #363a45;
    border-radius: 6px;
    padding: 5px 10px;
    color: #e0e2e6;
    selection-background-color: #2c3747;
    selection-color: #e0e2e6;
}

QLineEdit:focus,
QSpinBox:focus,
QComboBox:focus {
    border-color: #566f90;
}

QLineEdit#pathBar {
    font-family: "JetBrains Mono", "Fira Code", "Cascadia Mono", monospace;
    font-size: 13px;
    min-height: 26px;
    padding: 3px 9px;
}

QLineEdit#quickFilterInput {
    font-size: 13px;
    min-height: 26px;
    padding: 3px 9px;
}

QLineEdit#quickFilterInput[active="true"] {
    border-color: #4791e6;
    background-color: #263040;
}

QComboBox {
    padding-right: 26px;
}

QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 24px;
    border-left: 1px solid #363a45;
    border-top-right-radius: 6px;
    border-bottom-right-radius: 6px;
    background-color: transparent;
}

QComboBox::down-arrow {
    image: url("__ASSETS__/chevron_down.svg");
    width: 11px;
    height: 11px;
}

QComboBox::down-arrow:disabled {
    opacity: 0.4;
}

QComboBox QAbstractItemView {
    background-color: #21232a;
    border: 1px solid #363a45;
    selection-background-color: #2c3747;
    color: #e0e2e6;
    outline: none;
    padding: 4px;
}

QSpinBox {
    padding-right: 22px;
}

QSpinBox::up-button,
QSpinBox::down-button {
    subcontrol-origin: border;
    width: 20px;
    background-color: #282b33;
    border-left: 1px solid #363a45;
}

QSpinBox::up-button {
    subcontrol-position: top right;
    border-top-right-radius: 5px;
    border-bottom: 1px solid #363a45;
}

QSpinBox::down-button {
    subcontrol-position: bottom right;
    border-bottom-right-radius: 5px;
}

QSpinBox::up-button:hover,
QSpinBox::down-button:hover {
    background-color: #323640;
}

QSpinBox::up-arrow {
    image: url("__ASSETS__/chevron_up.svg");
    width: 9px;
    height: 9px;
}

QSpinBox::down-arrow {
    image: url("__ASSETS__/chevron_down.svg");
    width: 9px;
    height: 9px;
}

QCheckBox {
    spacing: 8px;
    color: #e0e2e6;
    background-color: transparent;
}

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    background-color: #2e313a;
    border: 1px solid #4a5060;
}

QCheckBox::indicator:hover {
    border-color: #566f90;
}

QCheckBox::indicator:checked {
    background-color: #008a7c;
    border-color: #008a7c;
    image: url("__ASSETS__/check.svg");
}

QCheckBox::indicator:indeterminate {
    background-color: #4791e6;
    border-color: #4791e6;
    image: url("__ASSETS__/minus.svg");
}

QTableWidget#browserListView {
    background-color: #24262c;
    border: none;
    outline: none;
    gridline-color: transparent;
    font-size: 13.5px;
    selection-background-color: #2c3747;
    selection-color: #e0e2e6;
}

QTableWidget#browserListView::item {
    padding: 5px 10px;
    border-bottom: 1px solid rgba(54, 58, 69, 0.45);
}

QTableWidget#browserListView::item:hover {
    background-color: #323640;
}

QTableWidget#browserListView::item:selected {
    background-color: #2c3747;
    color: #e0e2e6;
}

QHeaderView::section {
    background-color: #24262c;
    color: #808694;
    border: none;
    border-bottom: 1px solid #363a45;
    padding: 9px 10px;
    font-size: 11.5px;
    font-weight: 700;
    letter-spacing: 0.7px;
    text-align: left;
}

QHeaderView::section:hover {
    color: #e0e2e6;
}

QListWidget#browserGridView {
    background-color: #24262c;
    border: none;
    outline: none;
    padding: 14px;
}

QWidget#selectionStrip {
    background-color: #1d1f25;
    border-top: 1px solid #363a45;
}

QLabel#selectionSummaryLabel {
    color: #808694;
    font-size: 12.5px;
}

QPushButton#stripActionBtn {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 5px;
    padding: 4px 9px;
    color: #b8bcc4;
    font-size: 12.5px;
    font-weight: 500;
}

QPushButton#stripActionBtn:hover {
    background-color: #323640;
    border-color: #363a45;
    color: #e0e2e6;
}

/* ============================================================
   Floating Clipboard Toolbar
   ============================================================ */
QFrame#floatingClipboardBar {
    background-color: #21232a;
    border: 1px solid #566f90;
    border-radius: 10px;
}

QLabel#clipboardBadge {
    color: #e0e2e6;
    font-size: 12.5px;
    font-weight: 600;
}

/* ============================================================
   Right Resizable Info Panel
   ============================================================ */
QWidget#infoPanel {
    background-color: #1d1f25;
    border-left: 1px solid #363a45;
}

QFrame#previewFrame {
    background-color: #24262c;
    border: 1px solid #363a45;
    border-radius: 8px;
}

QFrame#previewFrame[dirty="true"] {
    border-color: rgba(217, 147, 38, 0.75);
}

QPlainTextEdit#infoEditor,
QTextBrowser#infoMarkdownPreview {
    background-color: #24262c;
    border: none;
    padding: 10px 12px;
    color: #e0e2e6;
    font-family: "JetBrains Mono", "Fira Code", "Cascadia Mono", monospace;
    font-size: 13px;
    selection-background-color: #2c3747;
    selection-color: #e0e2e6;
}

QTextBrowser#infoMarkdownPreview {
    font-family: "Inter", "Segoe UI", "Noto Sans", sans-serif;
    font-size: 13.5px;
}

QPushButton#infoPreviewModeBtn {
    background-color: #2e313a;
    border: 1px solid #363a45;
    border-radius: 5px;
    padding: 3px 8px;
    color: #b8bcc4;
    font-size: 11.5px;
    font-weight: 600;
}

QPushButton#infoPreviewModeBtn:hover {
    background-color: #323640;
    border-color: #566f90;
    color: #e0e2e6;
}

QPushButton#infoPreviewModeBtn:checked {
    background-color: #2c3747;
    border-color: #4791e6;
    color: #e0e2e6;
}

QLabel#previewPlaceholder {
    color: #808694;
    font-family: "JetBrains Mono", "Fira Code", "Cascadia Mono", monospace;
    font-size: 12.5px;
    padding: 14px;
}

QLabel#infoTitle {
    color: #e0e2e6;
    font-size: 16px;
    font-weight: 700;
}

QLabel#metaKey {
    color: #808694;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.7px;
}

QLabel#metaValue {
    color: #e0e2e6;
    font-family: "JetBrains Mono", "Fira Code", "Cascadia Mono", monospace;
    font-size: 13px;
}

QLabel#dirtyBadge {
    color: #d99326;
    background-color: rgba(217, 147, 38, 0.16);
    border: 1px solid rgba(217, 147, 38, 0.45);
    border-radius: 4px;
    padding: 2px 7px;
    font-size: 11px;
    font-weight: 600;
}

QLabel#eloopBadge {
    color: #ec493c;
    background-color: rgba(236, 73, 60, 0.16);
    border: 1px solid rgba(236, 73, 60, 0.45);
    border-radius: 4px;
    padding: 2px 7px;
    font-size: 11px;
    font-weight: 600;
}

QLabel#danglingBadge {
    color: #d99326;
    background-color: rgba(217, 147, 38, 0.16);
    border: 1px solid rgba(217, 147, 38, 0.45);
    border-radius: 4px;
    padding: 2px 7px;
    font-size: 11px;
    font-weight: 600;
}

QLabel#symlinkPill {
    color: #b8bcc4;
    background-color: #2e313a;
    border: 1px solid #363a45;
    border-radius: 4px;
    padding: 1px 6px;
    font-family: "JetBrains Mono", "Fira Code", "Cascadia Mono", monospace;
    font-size: 11px;
}

QLabel#tagChip {
    background-color: #2e313a;
    border: 1px solid #363a45;
    border-radius: 10px;
    padding: 2px 9px;
    color: #e0e2e6;
    font-size: 12px;
    font-weight: 600;
}

/* ============================================================
   Dashboard & Settings Cards
   ============================================================ */
QFrame#dashStatCard,
QFrame#dashItemCard,
QFrame#settingsCard {
    background-color: #282b33;
    border: 1px solid #363a45;
    border-radius: 10px;
}

QFrame#dashStatCard:hover,
QFrame#dashItemCard:hover {
    background-color: #323640;
    border-color: #566f90;
}

QFrame#dashStatCard[active="true"] {
    background-color: #2c3747;
    border: 1px solid #4791e6;
}

QTableWidget#shortcutsTable {
    background-color: #24262c;
    border: 1px solid #363a45;
    border-radius: 6px;
    gridline-color: transparent;
    outline: none;
}

QTableWidget#shortcutsTable::item {
    padding: 4px 10px;
    border-bottom: 1px solid rgba(54, 58, 69, 0.55);
}

QLabel#shortcutBadge {
    background-color: #2e313a;
    border: 1px solid #363a45;
    border-radius: 4px;
    padding: 2px 7px;
    color: #e0e2e6;
    font-family: "JetBrains Mono", "Fira Code", "Cascadia Mono", monospace;
    font-size: 11px;
}

/* Sigma Toggle Switch via QCheckBox */
QCheckBox#sigmaToggle {
    spacing: 8px;
    color: #e0e2e6;
}

QCheckBox#sigmaToggle::indicator {
    width: 34px;
    height: 18px;
    border-radius: 9px;
    background-color: #2e313a;
    border: 1px solid #363a45;
}

QCheckBox#sigmaToggle::indicator:checked {
    background-color: #008a7c;
    border-color: #008a7c;
}

/* ============================================================
   Buttons
   ============================================================ */
QPushButton {
    background-color: #282b33;
    border: 1px solid #363a45;
    border-radius: 7px;
    padding: 7px 14px;
    color: #e0e2e6;
    font-size: 13.5px;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #323640;
    border-color: #566f90;
}

QPushButton:pressed {
    background-color: #21232a;
}

QPushButton:disabled {
    background-color: #1d1f25;
    color: #808694;
    border-color: #363a45;
}

QPushButton:focus,
QToolButton:focus {
    border-color: #566f90;
}

QPushButton#activeTagFilterChip {
    background-color: #2c3747;
    border: 1px solid #4791e6;
    border-radius: 11px;
    padding: 3px 10px;
    color: #e0e2e6;
    font-size: 12px;
    font-weight: 600;
}

QPushButton#activeTagFilterChip:hover {
    background-color: #344358;
    border-color: #64a6f2;
}

QPushButton#primaryBtn {
    background-color: #008a7c;
    border: 1px solid #008a7c;
    border-radius: 6px;
    padding: 6px 14px;
    color: #ffffff;
    font-weight: 600;
}

QPushButton#primaryBtn:hover {
    background-color: #00a191;
    border-color: #00a191;
}

QPushButton#primaryBtn:disabled {
    background-color: #242930;
    border-color: #363a45;
    color: #6c7382;
}

QPushButton#dangerBtn {
    background-color: rgba(236, 73, 60, 0.16);
    border: 1px solid #ec493c;
    border-radius: 6px;
    padding: 6px 12px;
    color: #ec493c;
    font-weight: 600;
}

QPushButton#dangerBtn:hover {
    background-color: #ec493c;
    color: #ffffff;
}

QPushButton#dangerBtn:disabled {
    background-color: #1d1f25;
    border-color: #363a45;
    color: #6c7382;
}

/* ============================================================
   Filmstrip Tiles & Inline Error Toast
   ============================================================ */
QFrame#filmstripTile {
    background-color: #282b33;
    border: 1px solid #363a45;
    border-radius: 8px;
}

QFrame#filmstripTile:hover {
    background-color: #323640;
    border-color: #566f90;
}

QFrame#filmstripTile[active="true"] {
    background-color: #2c3747;
    border: 2px solid #4791e6;
}

QLabel#filmstripTileIcon,
QLabel#filmstripTileName {
    background-color: transparent;
    border: none;
}

QLabel#filmstripTileName {
    color: #b8bcc4;
    font-size: 10px;
}

QFrame#filmstripTile[active="true"] QLabel#filmstripTileName {
    color: #e0e2e6;
    font-weight: 600;
}

QFrame#errorToastBar {
    background-color: #2b2126;
    border: 1px solid #ec493c;
    border-radius: 8px;
}

QFrame#errorToastBar[variant="success"] {
    background-color: #1c2c2a;
    border-color: #008a7c;
}

QFrame#errorToastBar[variant="info"] {
    background-color: #212834;
    border-color: #4791e6;
}

QLabel#errorToastText {
    color: #f4b6b2;
    font-size: 12px;
    font-weight: 500;
}

QFrame#errorToastBar[variant="success"] QLabel#errorToastText {
    color: #b7efe8;
}

QFrame#errorToastBar[variant="info"] QLabel#errorToastText {
    color: #cfe3fb;
}

QWidget#paneEmptyState {
    background-color: #24262c;
}

QLabel#emptyStateTitle {
    color: #e0e2e6;
    font-size: 16.5px;
    font-weight: 600;
}

QLabel#emptyStateHint {
    color: #808694;
    font-size: 13.5px;
}

QDialog#createItemDialog {
    background-color: #21232a;
    border: 1px solid #363a45;
    border-radius: 10px;
}

QLabel#dialogValidationError {
    color: #ec493c;
    font-size: 11.5px;
}

/* ============================================================
   Popovers, Context Menus & Modals
   ============================================================ */
QFrame#statusCenterPopover,
QFrame#tagPickerPopover {
    background-color: #21232a;
    border: 1px solid #363a45;
    border-radius: 10px;
}

QDialog#quickViewDialog,
QDialog#globalSearchModal,
QDialog#commandPaletteModal {
    background-color: #21232a;
    border: 1px solid #363a45;
    border-radius: 10px;
}

QPlainTextEdit#quickViewEditor,
QTextBrowser#quickViewMarkdown {
    background-color: #24262c;
    border: 1px solid #363a45;
    border-radius: 6px;
    padding: 10px 12px;
    color: #e0e2e6;
    font-family: "JetBrains Mono", "Fira Code", "Cascadia Mono", monospace;
    font-size: 12.5px;
}

QTextBrowser#quickViewMarkdown {
    font-family: "Inter", "Segoe UI", "Noto Sans", sans-serif;
    font-size: 13.5px;
}

QListWidget#modalResultList {
    background-color: #21232a;
    border: none;
    outline: none;
}

QListWidget#modalResultList::item {
    padding: 8px 12px;
    border-radius: 6px;
    color: #e0e2e6;
}

QListWidget#modalResultList::item:hover {
    background-color: #323640;
}

QListWidget#modalResultList::item:selected {
    background-color: #2c3747;
    color: #e0e2e6;
}

QMenu {
    background-color: #21232a;
    border: 1px solid #363a45;
    border-radius: 8px;
    padding: 5px;
}

QMenu::item {
    padding: 6px 24px 6px 12px;
    border-radius: 5px;
    color: #e0e2e6;
}

QMenu::item:selected {
    background-color: #2c3747;
    color: #e0e2e6;
}

QMenu::item:disabled {
    color: #808694;
}

QMenu::separator {
    height: 1px;
    background-color: #363a45;
    margin: 4px 8px;
}

/* ============================================================
   Splitters & Scrollbars
   ============================================================ */
QSplitter::handle {
    background-color: #363a45;
    width: 1px;
    height: 1px;
}

QSplitter::handle:hover {
    background-color: #4791e6;
}

QScrollBar:vertical {
    background: transparent;
    width: 8px;
    margin: 0;
}

QScrollBar::handle:vertical {
    background: #363a45;
    min-height: 24px;
    border-radius: 4px;
    margin: 2px;
}

QScrollBar::handle:vertical:hover {
    background: #566f90;
}

QScrollBar::add-line:vertical,
QScrollBar::sub-line:vertical {
    height: 0;
}

QScrollBar:horizontal {
    background: transparent;
    height: 8px;
    margin: 0;
}

QScrollBar::handle:horizontal {
    background: #363a45;
    min-width: 24px;
    border-radius: 4px;
    margin: 2px;
}

QScrollBar::handle:horizontal:hover {
    background: #566f90;
}

QScrollBar::add-line:horizontal,
QScrollBar::sub-line:horizontal {
    width: 0;
}
""".replace("__ASSETS__", _ASSETS_DIR)
