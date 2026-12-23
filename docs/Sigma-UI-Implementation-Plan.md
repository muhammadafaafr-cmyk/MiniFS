# MiniFS × Sigma File Manager — Complete UI Redesign Implementation Plan

## 1. Goal Description

Redesign the entire **MiniFS Explorer** desktop GUI (`uv run minifs-gui`, built with **PySide6**) to faithfully replicate the **Sigma File Manager v2** layout, visual language, panels, pages, and interactive workflows — while staying **100% native to MiniFS's 8 from-scratch data structures** and keeping `src/minifs/core/`, `src/minifs/fs/`, and `state.json` completely untouched.

### Core Architectural Constraints
1. **Zero Core Changes:** `src/minifs/core/` and `src/minifs/fs/` remain untouched so the AST purity test (`tests/test_stress_and_purity.py`) and CLI (`uv run minifs`) stay 100% intact.
2. **Zero New Dependencies:** Everything is built using the existing `pyside6-essentials>=6.12.1` dependency (Qt Widgets, `QPainter`, `QSvgRenderer`, `QSplitter`, `QStackedWidget`, `QGraphicsDropShadowEffect`).
3. **CLI + GUI State Coexistence:** Filesystem mutations continue saving atomically to `~/.local/share/minifs/state.json` with live disk polling. GUI-only metadata (Favorites, Tags, Tag colors, UI settings, Home banner preset) is stored separately in `~/.local/share/minifs/gui_prefs.json` (and kept purely in-memory when `--ephemeral` is passed).
4. **No UI Emojis:** Every icon across rails, tabs, cards, buttons, and empty states is a crisp inline SVG rendered via `icons.py`.

---

## 2. User Review Required

> [!IMPORTANT]
> **Layout Replacement & Existing GUI Tests:** The current MiniFS GUI uses a Graphite Slate 3-column Miller-columns layout (`src/minifs/gui/main_window.py` + `widgets.py`). Replacing it with the full Sigma File Manager architecture (Slim Nav Rail + Top Tab Toolbar + Home / Navigator / Dashboard / Settings pages + List/Folder-Cards Grid + Split View + Info Panel + Quick View + Status Center + Global Search) will supersede the old Miller-columns widget tests in `tests/gui/test_explorer.py` and `tests/gui/test_challenger_regressions.py`.
>
> **Plan:** We will replace those GUI tests with a comprehensive headless PySide6 test suite covering every Sigma panel, tab, split view, tag, dirty-editor guard, symlink/ELOOP badge, undo stack, and disk sync regression — while preserving all core, FS, CLI, and purity tests untouched.

> [!NOTE]
> **Window Title Bar:** On Linux (Wayland/Hyprland/Omarchy), native window managers handle tiling and window controls cleanly. Rather than forcing brittle frameless OS drag hacks (`Qt.FramelessWindowHint`), we will keep native window management intact and render Sigma's **48px Top Window Toolbar** (Nav Panel toggle, Command Palette, Tabs, Split View, Info Panel, Status Center, Global Search) seamlessly at the top of the window — matching Sigma's exact aesthetic without breaking Hyprland tiling or shortcuts.

---

## 3. Sigma File Manager Design System & Exact Tokens

Derived directly from Sigma File Manager v2 (`src/styles/vars.css`) and adapted to Qt Style Sheets (`QSS`) + `QPainter`:

### 3.1 Color Palette (`SIGMA_PALETTE`)

| Token | Sigma HSL | Hex Value | Usage |
|---|---|---|---|
| `bg_base` | `225 10% 16%` | `#24262c` | Main canvas background (Navigator, Home body, Dashboard, Settings) |
| `bg_rail` | `225 12% 13%` | `#1d1f25` | Slim left navigation rail (`42px`) & recessed panels |
| `bg_toolbar` | `220 11% 19%` | `#2b2e36` | Top window toolbar (`48px`) & elevated chrome |
| `bg_surface` | `225 10% 18%` | `#282b33` | Cards (Home directories, Drives, Folder cards, Settings cards) |
| `bg_surface_hover` | `225 10% 22%` | `#323640` | Hover state for cards, list rows, buttons, inactive tabs |
| `bg_muted` | `225 10% 20%` | `#2e313a` | Input fields, segmented control tracks, badge pills |
| `bg_popover` | `225 12% 15%` | `#21232a` | Popovers (Status Center, Tag Picker, Context Menus, Command Palette) |
| `border_subtle` | `225 10% 24%` | `#363a45` | 1px hairline borders between panels, cards, and headers |
| `border_active` | `215 25% 45%` | `#566f90` | Active tab outline, focused inputs, selected folder card ring |
| `text_primary` | `0 0% 88%` | `#e0e2e6` | Headings, active file names, primary labels |
| `text_secondary` | `0 0% 72%` | `#b8bcc4` | Standard body text, metadata values |
| `text_muted` | `220 8% 54%` | `#808694` | Column headers, uppercase metadata keys, timestamps, subtle icons |
| `accent_teal` | `174 100% 27%` | `#008a7c` | Drive normal usage bar, active toggle, success checkmarks |
| `accent_teal_bg` | `174 100% 27% / 20%` | `rgba(0,138,124,0.20)` | Subtle teal highlight pill & card glow |
| `accent_blue` | `212 72% 58%` | `#4791e6` | Active tab left indicator bar, selection highlight, folder icon tint |
| `accent_danger` | `4 82% 58%` | `#ec493c` | High-usage drive bar (>80%), delete actions, `ELOOP` cycle badge |
| `accent_warning` | `38 70% 50%` | `#d99326` | Unsaved/dirty editor badge, dangling symlink badge, Favorites star |
| `accent_purple` | `268 65% 62%` | `#9b6be3` | Tagged stat card & default tag swatch |

### 3.2 Exact Dimensions & Geometry

| Element | Dimension | Notes |
|---|---|---|
| Left Nav Rail (`NavRail`) | `42px` fixed width | Vertical icon rail with `42×42` logo header at top |
| Top Window Toolbar (`WindowToolbar`) | `48px` fixed height | Houses Nav Toggle, `⌘`, Tab Bar, Split/Info/Status/Search buttons |
| Tab Height | `32px` | Rounded `6px`, icon + elided label + `×`, `2px` active left indicator |
| Collapsible Navigation Panel | `260px` default (`180–360px` resizable) | Segmented `Tree` / `Quick Access` header (`36px`) |
| Navigator Action / Address Bar | `42px` fixed height | Back/Forward/Up/Home/Refresh + Breadcrumb/Filter + `+` / View / Sort |
| List View Header | `36px` height | Uppercase muted labels (`NAME`, `MODIFIED`, `ITEMS`, `SIZE`, `TAGS`) |
| List View Row | `42px` height | Generous vertical breathing room with crisp icon + metadata columns |
| Folder Card (Grid View) | `210×118px` | Custom-painted folder-tabbed rounded card (`8px` radius) + dot-matrix bar |
| File Card (Grid View) | `156×118px` | Rounded card with large centered type icon, filename, extension + size |
| Right Info Panel | `280px` default (`220–460px` resizable) | `180px+` top preview/editor + title row + uppercase key-value metadata |
| Bottom Selection Bar | `34px` height | Item count, selection summary, `Select all`, `Deselect all`, `Undo` |

### 3.3 Typography
- **UI Sans:** `"Inter", "Segoe UI", "Noto Sans", sans-serif` (`13px` base, `24px` page titles, `11px` uppercase section headers with `0.8px` letter-spacing)
- **Monospace:** `"JetBrains Mono", "Fira Code", "Cascadia Mono", monospace` (`12px` for paths, inode IDs, sizes, code editor, Quick View, and CLI output)

---

## 4. Complete Application Layout & Architecture

### 4.1 Visual Blueprint

```text
┌────┬──────────────────────────────────────────────────────────────────────────┐
│ Σ  │ [◧] [⌘] │ [📁 Home ×] [📂 /docs ◇ /src ×] [+] │    [⋮] [◫] [◨] [∿] [🔍] │  <- 48px WindowToolbar
├────┼──────────────────────────────────────────────────────────────────────────┤
│ ⌂  │ ┌────────────────────┐ ┌─────────────────────────────────┐ ┌───────────┐ │
│    │ │ [ Tree | 🔖 Quick ] │ │ ← → ↑ ⌂ ↻ │ / › docs › notes  │ │ ┌───────┐ │ │
│ 📂 │ ├────────────────────┤ │ [Filter…] [+] [☰/⊞] [⇅]       │ │ │Preview│ │ │
│    │ │ ▾ /                │ ├─────────────────────────────────┤ │ │Editor │ │ │
│ 🔖 │ │   ▸ docs           │ │ NAME      MODIFIED  ITEMS  SIZE │ │ │Save/  │ │ │
│    │ │   ▾ projects       │ │ 📂 src    12:04     3     4 KB  │ │ │Revert │ │ │
│ ⚙  │ │     📄 main.py     │ │ 📄 app.py 12:10     —    1.2 KB │ │ └───────┘ │ │
│    │ │   ▸ logs           │ │ 🔗 link   12:11  → /src   0 B   │ │ 📄 app.py │ │
│    │ │                    │ │    [Work] [Important]           │ │ SIZE 1.2K │ │
│    │ │                    │ │                                 │ │ TYPE File │ │
│ ── │ │                    │ │    [ Floating Clipboard Bar ]   │ │ INODE #14 │ │
│ 🖴  │ │                    │ ├─────────────────────────────────┤ │ LRU  HIT  │ │
│ >_ │ │                    │ │ 14 items · 1 selected · 1.2 KB  │ │ TAGS [+]  │ │
└────┴─┴────────────────────┴─┴─────────────────────────────────┴─┴───────────┘
 42px     260px (collapsible)     Flexible Center (Single/Split)    280px (toggle)
```

### 4.2 Component & Signal Architecture

```mermaid
flowchart TD
    App["minifs.gui.app (Entry Point)"] --> MainWindow["SigmaMainWindow"]
    MainWindow --> State["GuiStateStore (gui_prefs.json + Tabs + Clipboard + Ops Log)"]
    MainWindow --> VFS["VirtualFileSystem (Core 8 DSAs + state.json)"]

    MainWindow --> TopBar["WindowToolbar (48px)"]
    MainWindow --> NavRail["NavRail (42px)"]
    MainWindow --> PageStack["QStackedWidget (Pages)"]

    TopBar --> TabBar["SigmaTabBar (Single & Split Tabs)"]
    TopBar --> StatusBtn["StatusCenterPopover (Ops + LIFO Undo)"]
    TopBar --> SearchBtn["GlobalSearchModal (Trie + BFS find/grep)"]
    TopBar --> CmdBtn["CommandPaletteModal (Ctrl+Shift+P)"]

    PageStack --> HomePage["HomePage (Banner + User Dirs + Virtual Drives)"]
    PageStack --> NavPage["NavigatorPage"]
    PageStack --> DashPage["DashboardPage (Favorites / Tagged / Top-K du / LRU)"]
    PageStack --> SettingsPage["SettingsPage (Searchable Settings + Shortcuts)"]

    NavPage --> NavPanel["NavigationPanel (N-ary Tree / Quick Access)"]
    NavPage --> SplitCanvas["SplitPaneContainer (1 or 2 FileBrowserPanes)"]
    NavPage --> InfoPanel["InfoPanel (Inline Preview/Editor + Metadata + Tags)"]
    NavPage --> ClipBar["FloatingClipboardToolbar"]

    SplitCanvas --> QuickView["QuickViewDialog (Spacebar Preview + Markdown + Filmstrip)"]
```

---

## 5. Detailed Specification of Every Panel, Page, and Window

### 5.1 Slim Left Navigation Rail (`nav_rail.py` — `42px` fixed width)
- **Top Logo Slot (`42×42px`):** Stylized MiniFS `Σ` / folder emblem in a subtle rounded square (`#3a4a5e` fill, crisp white glyph). Clicking returns to Home.
- **Primary Page Switchers (vertical stack, `34×34px` buttons, `6px` radius):**
  1. **Home (`Alt+1`):** House icon. Active state gets `#2c3747` pill background + `#4791e6` icon stroke.
  2. **Navigator (`Alt+2`):** Folder icon.
  3. **Dashboard (`Alt+3`):** Bookmark icon.
  4. **Settings (`Alt+4`):** Gear icon.
- **Spacer** pushes bottom utilities to the foot of the rail.
- **Bottom Pinned Actions:**
  1. **Root Volume (`/`) quick jump:** Drive icon — switches to Navigator at `/`.
  2. **Open MiniFS CLI Terminal (`Ctrl+Shift+T`):** Terminal icon — launches interactive `uv run minifs` shell targeting the current VFS directory.
- **Tooltips:** Every rail button displays its label + shortcut (`Navigator (Alt+2)`).

---

### 5.2 Top Window Toolbar (`window_toolbar.py` — `48px` fixed height)
Exact Sigma v2 layout from left to right:
1. **Navigation Panel Toggle (`Ctrl+B`):** Sidebar icon button (active highlight when left Navigation Panel is open in Navigator).
2. **Command Palette Trigger (`⌘` / `Ctrl+Shift+P`):** Command icon button opening the floating Command Palette.
3. **Sigma Tab Bar (`tab_bar.py`, stretches horizontally):**
   - Each tab is a `32px`-tall pill (`max-width: 210px`, `min-width: 96px`) containing:
     - `2px` vertical accent bar on the left edge when active.
     - Crisp folder/home/drive icon.
     - Elided directory name (e.g., `docs` or `/`).
     - **Split View Tab Mode:** When a tab has Split View enabled, the tab renders **both pane names** separated by a diamond divider icon (`docs ◇ projects ×`), matching Sigma's v2.3.0 tab redesign!
     - Subtle `×` close button (hidden or muted until hover/active; closing last tab resets to `/`).
   - `+` button immediately after the last tab opens a new tab at `/` (or configured default directory).
   - Middle-click closes a tab; right-click tab context menu offers: *Duplicate Tab*, *Toggle Split View*, *Close Other Tabs*, *Close Tabs to Right*.
   - **Horizontal Scroll:** Overflowing tabs scroll smoothly without stretching the window width.
4. **Right Utility Cluster:**
   - **Split View Toggle (`Ctrl+Shift+S`):** Split-pane icon — toggles dual-pane mode inside the active Navigator tab.
   - **Info Panel Toggle (`Ctrl+I`):** Right-sidebar icon — toggles the resizable right Info Panel.
   - **Status Center Button (`∿`):** Activity pulse icon with a subtle badge showing Undo stack depth / recent ops count. Clicking opens the anchored `StatusCenterPopover`.
   - **Global Search Button (`🔍`, `Ctrl+K`):** Opens the centered `GlobalSearchModal`.

---

### 5.3 Home Page (`home_page.py` — `Alt+1`)
Faithful recreation of Sigma's signature atmospheric Home Page:
1. **Atmospheric Hero Banner (`220px` height):**
   - Custom-painted (`QPainter`) rich atmospheric dark gradient artwork (3 selectable built-in themes in Settings: *Crimson Mist Forest* matching Sigma's default mood, *Deep Midnight Slate*, and *Teal Aurora*) with a smooth vertical alpha fade seamlessly blending into `#24262c` at the bottom edge so there is **no harsh horizontal seam**.
   - Bottom-left overlay inside the banner: `Home page` (`24px` SemiBold) + inline Refresh (`↻`) and Banner Style (`⚙`) icon buttons.
2. **`USER DIRECTORIES` Section:**
   - Uppercase muted header (`USER DIRECTORIES`, `11px` bold, `0.8px` tracking).
   - Responsive 4-column card grid (`min-width: 180px`, `56px` height, `#282b33` surface, `1px solid #363a45`, `8px` radius, hover `#323640`).
   - Automatically populates from top-level directories in MiniFS (`/home`, `/docs`, `/projects`, etc.), plus a permanent **`Root (/)`** card and a **`+ New Folder`** quick card if the VFS is empty.
   - Clicking any card switches to the **Navigator** page in the active tab at that path.
3. **`DRIVES & VIRTUAL VOLUMES` Section:**
   - Uppercase muted header (`DRIVES & VIRTUAL VOLUMES`).
   - 3-column row of Sigma-style storage cards (`76px` height) with a **bottom/left progress accent bar** (teal `#008a7c` normally, red `#ec493c` when >= 80%):
     1. **MiniFS Virtual Volume (`/`):** Total inodes (dirs + files + symlinks), total bytes stored, active state file path (or `In-Memory Ephemeral`).
     2. **LRU File Cache:** Live `used / capacity` slots (e.g., `3 / 4 slots · 75%`), hit rate percentage, clicking jumps to Dashboard → *Recently Viewed*.
     3. **Undo Stack (LIFO Trash):** Pending undoable delete batches count (e.g., `2 snapshots ready`), clicking opens Status Center or triggers `Undo`.

---

### 5.4 Navigator Page (`navigator_page.py` — `Alt+2`)
The heart of the application — a 3-region `QSplitter` layout (`NavigationPanel` | `SplitPaneContainer` | `InfoPanel`):

#### A. Collapsible Left Navigation Panel (`navigation_panel.py` — `260px` default)
- **Top Segmented Switcher (`36px`):** Two equal-width pill buttons:
  - **`Tree`** (live collapsible **N-ary Tree** of MiniFS directories, showing folder icons, expand chevrons, and highlighting the active directory; clicking navigates, right-click opens folder context menu).
  - **`Quick Access`** (two collapsible sections with item count badges, matching Sigma's `quick-access-and-tags.webp`):
    - `★ Favorites` (starred paths from `GuiStateStore`)
    - `🏷 Tagged` (grouped by tag with colored dot + count badge)

#### B. Per-Pane Action & Address Bar (`address_bar.py` — `42px` height)
Each pane (Left or Right in Split View) has its own compact, self-contained navigation strip:
- **Nav Buttons (`28×28px`):** Back (`←`), Forward (`→`), Up (`↑`), Home (`⌂`), Refresh (`↻`).
- **Breadcrumb & Address Editor:**
  - Clickable path segments (`/` › `docs` › `notes`) with subtle hover pills.
  - Clicking empty space in the bar or pressing `Ctrl+L` switches to an inline monospace `QLineEdit` with **Prefix Trie autocomplete** (`QCompleter`) for instant path jumping.
- **Inline Quick Filter (`/` or `Ctrl+F`):**
  - Compact rounded filter input right beside the address bar (matching Sigma's `quick-search.webp`) that filters entries in the current directory in real time as you type, with a clear `×` button.
- **Right Pane Actions:**
  - **`+` Create Menu:** New Folder (`Ctrl+Shift+N`), New File (`Ctrl+N`), New Symlink (`Ctrl+Shift+L`).
  - **View Mode Toggle:** Switches between **List View** (`☰`) and **Sigma Folder-Cards Grid View** (`⊞`).
  - **Sort & Group Menu (`⇅`):** Sort by `Name`, `Modified`, `Size`, `Type` (Asc/Desc) + Toggle `Show Hidden Files (Ctrl+H)`.

#### C. File Browser Canvas (`file_browser_pane.py` + `folder_card_delegate.py`)
Supports both **List View** and **Sigma Folder-Cards Grid View** inside each pane:

1. **List View (`QTreeView` / `QTableWidget` with custom delegate):**
   - **Sortable Column Header (`36px`):** `NAME`, `MODIFIED`, `ITEMS`, `SIZE`, `TAGS`.
   - **Rows (`42px` height, `6px` rounded hover/selection highlight):**
     - Column 1 (`NAME`): Crisp SVG icon (folder, file by extension, symlink) + filename + inline muted pill for symlinks (`🔗 Symbolic link: /target` or red `ELOOP: cycle` badge!).
     - Column 2 (`MODIFIED`): Formatted timestamp (`MM/DD/YYYY, HH:MM`).
     - Column 3 (`ITEMS`): Child count for directories (`3 items`), `—` for files.
     - Column 4 (`SIZE`): Tabular formatted bytes (`16.9 KB`, recursive size for folders via `du`).
     - Column 5 (`TAGS`): Inline colored tag pills (`Work`, `Important`) + subtle tag icon button on hover that opens the **Tag Picker Popover** (`Search / create tag`, colored checkboxes, instant create!).
   - **Selection:** Single-click selects & updates Info Panel; double-click enters folder or opens file in Quick View; `Space` toggles Quick View; `F2` renames; `Delete` deletes; `Ctrl+C`/`Ctrl+X`/`Ctrl+V` uses Sigma Clipboard!

2. **Sigma Folder-Cards Grid View (`QListView` in IconMode + Custom `QPainter` Delegate):**
   - Faithfully replicates Sigma's iconic **`folder-cards.webp`** aesthetic:
     - **Directory Cards (`210×118px`):** Custom-drawn folder silhouette (subtle top-left tab notch + rounded body `#282b33`, subtle border `#363a45`, blue accent ring `#4791e6` when selected), bold folder name, muted subtitle (`5 items · 201 KB`), and Sigma's signature **dot-matrix size scale** along the bottom (`B · KB · MB` with lit dots proportional to logarithmic folder size!).
     - **File Cards (`156×118px`):** Rounded card with large crisp file-type SVG icon, bold filename, muted extension + size (`TXT · 554 B`), and subtle tag dots in the top-right corner.

3. **Dual Split View (`split_pane_container.py`):**
   - Toggled per tab via `Ctrl+Shift+S` or toolbar button.
   - Splits the Navigator canvas 50/50 using a horizontal `QSplitter` with two independent `FileBrowserPane` instances (each with its own path, history, view mode, and filter).
   - Active pane displays a subtle `2px` top accent line (`#4791e6`) so keyboard shortcuts, Info Panel, and Paste always target the active pane unmistakably.
   - Tab header updates automatically to `LeftName ◇ RightName`.

4. **Bottom Selection & Status Strip (`34px`):**
   - Left: `29 items` (or `2 items selected · 18.4 KB`).
   - Right: Subtle inline text buttons when items are selected: `Select all`, `Deselect all`, `Favorite`, `Tag`, `Delete`, plus always-available `Undo` (when LIFO undo stack is non-empty).

5. **Floating Clipboard Toolbar (`clipboard_toolbar.py`):**
   - Appears anchored at the bottom-center of the Navigator canvas whenever items are copied (`Ctrl+C`) or cut (`Ctrl+X`).
   - Shows operation badge (`Copy · 2 items` or `Move · 1 item`), **`Paste here (Ctrl+V)`** primary button, and **`Clear (Esc)`** button.
   - Backed directly by `vfs.cp(..., recursive=True)` and `vfs.mv(...)`!

#### D. Right Resizable Info Panel (`info_panel.py` — `280px` default)
Faithful recreation of Sigma's `resizable-info-panel.webp`:
- **Top Preview / Inline Editor Card (`200px` min height, resizable via vertical splitter):**
  - **For Text/Code Files:** Live monospace `QPlainTextEdit` showing the file contents directly inside the panel (just like Sigma's JSON preview!), with a subtle top mini-bar: `Unsaved` amber badge (when dirty), **`Save (Ctrl+S)`**, **`Revert`**, and **`↗ Quick View`** expand button.
  - **Dirty-Edit Protection:** Preserves the exact regression guard from `test_challenger_regressions.py` — re-clicking the already-open dirty file never clobbers unsaved edits; switching to another file prompts cleanly to Save / Discard / Cancel.
  - **For Directories:** Clean folder icon illustration + recursive item/size summary + `Open in Terminal` button.
  - **For Symlinks:** Symlink chain visualization (target path, resolved target, or explicit `Dangling` / `ELOOP Cycle` warning card with exact cycle path!).
- **Title Strip:** File/folder icon + bold filename + `★` Favorite toggle button + `↗` Quick View button.
- **Metadata Rows (scrollable, uppercase muted keys `#808694` over crisp values `#e0e2e6`):**
  - `SIZE` (formatted bytes)
  - `TYPE` (`File`, `Directory`, `Symbolic Link`)
  - `INODE` (`#14` — real MiniFS HashMap inode ID!)
  - `PATH` (full normalized path with click-to-copy)
  - `ITEMS` (for directories)
  - `MODIFIED` (formatted timestamp)
  - `LRU CACHE` (`Cached (Rank #1)` in teal or `Not Cached` in muted gray — live from MiniFS's Doubly-Linked List LRU Cache!)
  - `LINK TARGET` & `LINK STATUS` (for symlinks: `Valid → /target`, `Dangling`, or `Cycle (ELOOP)`)
  - `TAGS` (inline colored tag chips + `+ Add tag` button opening the Tag Picker Popover)

---

### 5.5 Dashboard Page (`dashboard_page.py` — `Alt+3`)
Faithful recreation of Sigma's `dashboard-tagged.webp`, supercharged with MiniFS's DSA engines:
1. **Header Banner:** Subtle dark gradient header with `Dashboard` (`24px` bold) and subtitle *"Quick access to your favorite, tagged, largest, and recently viewed items"*.
2. **4 Interactive Stat Filter Cards (equal-width row):**
   - **Favorites (`★` Amber):** Count of starred paths from `GuiStateStore`.
   - **Tagged (`🏷` Purple):** Count of tagged paths from `GuiStateStore`.
   - **Largest Files (`↗` Blue):** Powered live by MiniFS's **Binary Max-Heap (`vfs.du("/", top=20, by="size")`)**!
   - **Recently Viewed (`🕒` Teal):** Powered live by MiniFS's **$O(1)$ Doubly-Linked List LRU Cache (`vfs.stats()["lru_keys"]`)**!
3. **Sub-Header & Controls:** Section title (matching selected card), filter segmented pills (`All` | `Folders` | `Files`), List/Grid toggle, Sort dropdown.
4. **Content Area:**
   - When **Tagged** is active: 2-column layout with left **Tag Manager Card** (`Search / create tag` input + tag list with colored dots, item counts, and delete/rename menu) and right **Tagged Item Cards** (icon, name, full path, colored tag pills, size, click to reveal in Navigator).
   - When **Favorites / Largest / Recently Viewed** is active: Full-width rich item cards showing name, path, size, LRU rank or heap rank badge, and quick actions (Open, Reveal in Navigator, Unfavorite).

---

### 5.6 Quick View Modal (`quick_view_dialog.py` — `Space`)
Faithful recreation of Sigma's `quick-view.jpg`:
- **Floating Dark Modal (`880×600px`, rounded `10px`, subtle border `#363a45`):**
  - **Top Action Bar:** `Quick View — <filename>` title, **`Revert`**, **`Save (Ctrl+S)`**, **`Edit / Split Preview`** toggle (for `.md` files: side-by-side raw Markdown editor on left + rendered `QTextBrowser` preview on right!), and close `×`.
  - **Main Content Area:** Monospace code/text editor (or directory/symlink summary if opened on a folder/symlink).
  - **Bottom Sibling Filmstrip (`76px` height):** Horizontal scrollable row of rounded thumbnail tiles (`64×64px`) for every file in the same directory, with the active tile highlighted by a crisp `#e0e2e6` border. Clicking any tile or pressing `Left`/`Right` arrows cycles files smoothly!
  - **Footer Hint:** Centered muted text: `Press Space or Esc to close · Left/Right: previous or next file`.

---

### 5.7 Status Center Popover (`status_center_popover.py`)
Faithful recreation of Sigma's `status-center.webp`:
- Anchored frameless popup (`360px` wide, max `440px` tall) below the top-right `∿` Status Center button.
- **Header:** `STATUS CENTER` + **`Clear completed`** button.
- **Section 1 — `UNDO STACK (LIFO)`:**
  - Displays the top undoable deletion from MiniFS's **LIFO Stack** (`vfs.peek_undo()`), with path + subtree count + one-click **`Undo Restore (Ctrl+Z)`** button.
- **Section 2 — `RECENT OPERATIONS`:**
  - Chronological log of GUI operations (`Create`, `Save`, `Copy`, `Move`, `Rename`, `Delete`, `Symlink`, `Undo`) with teal success checkmark or red error icon, target path, timestamp, and individual dismiss `×`.

---

### 5.8 Global Search Overlay (`global_search_modal.py` — `Ctrl+K` / `Ctrl+Shift+F`)
Centered command-style search modal (`620px` wide) directly wired to MiniFS's 3 search engines:
- **Search Input:** Large monospace/sans input with instant live results (`120ms` debounce).
- **Mode Pills:**
  1. **Prefix (`Trie`):** Calls `vfs.autocomplete(prefix)` — $O(L + M)$ Prefix Trie global filename lookup!
  2. **Find Name (`BFS`):** Calls `vfs.find(pattern, "/")` — $O(V)$ BFS level-order filename search!
  3. **Grep Content (`BFS`):** Calls `vfs.grep(pattern, "/")` — $O(V)$ full-text content search with matched line snippets!
- **Results List:** Clean `44px` rows with icon, filename, muted parent path (or matched line snippet for `grep`), and Enter-to-jump directly to the file in Navigator (highlighting it and opening it in the Info Panel).

---

### 5.9 Command Palette Modal (`command_palette_modal.py` — `Ctrl+Shift+P` / `⌘`)
Keyboard-first floating palette (`540px` wide) listing all actions with fuzzy substring filtering and right-aligned keyboard shortcut badges:
- Navigation: *Go to Home (`Alt+1`)*, *Go to Navigator (`Alt+2`)*, *Go to Dashboard (`Alt+3`)*, *Go to Settings (`Alt+4`)*
- File Ops: *New Folder (`Ctrl+Shift+N`)*, *New File (`Ctrl+N`)*, *New Symlink (`Ctrl+Shift+L`)*, *Undo Last Delete (`Ctrl+Z`)*, *Open in Terminal (`Ctrl+Shift+T`)*
- View Controls: *Toggle Split View (`Ctrl+Shift+S`)*, *Toggle Info Panel (`Ctrl+I`)*, *Toggle Navigation Panel (`Ctrl+B`)*, *Switch List / Grid View (`Ctrl+G`)*, *Toggle Hidden Files (`Ctrl+H`)*
- Tools: *Global Search (`Ctrl+K`)*, *Reload from Disk (`F5`)*, *Reset Virtual Filesystem*

---

### 5.10 Settings Page (`settings_page.py` — `Alt+4`)
Faithful recreation of Sigma's `settings-search.webp`:
- **Top Header:** `Settings` (`24px` bold) + top-right search bar (`Search settings...`) + `Clear search field` button.
- **Appearance & Layout Cards (rounded `#282b33` cards with custom toggle switches / dropdowns):**
  - *Default View Mode* (`List` / `Folder Cards Grid`)
  - *Show Info Panel by Default* (Toggle)
  - *Show Navigation Panel by Default* (Toggle)
  - *Show Hidden Dotfiles* (Toggle)
  - *Home Banner Theme* (`Crimson Mist`, `Midnight Slate`, `Teal Aurora`)
  - *Auto-Reload External CLI Changes* (Toggle)
- **MiniFS Engine Card:**
  - *LRU Cache Capacity* (Spinbox: `2` to `64`, live display of current hit/miss stats)
  - *Active State File Path* (Read-only path badge + `Reload Now` button)
- **Keyboard Shortcuts Card:**
  - Searchable 3-column table (`COMMAND`, `KEYBINDING` pill, `SCOPE`) matching Sigma's exact shortcuts table layout, with live filtering when the user types in the Settings search bar!

---

## 6. Proposed Modular File Structure

Instead of cramming everything into a single 1,500-line `main_window.py`, we will cleanly modularize `src/minifs/gui/` into focused, maintainable modules:

### Core Styling, Icons & State
- **[MODIFY] `src/minifs/gui/styles.py`** — Replace Graphite Slate QSS with `SIGMA_PALETTE` and `SIGMA_STYLESHEET` covering every panel, tab, card, popover, toggle switch, and scrollbar.
- **[MODIFY] `src/minifs/gui/icons.py`** — Expand crisp inline SVG library to cover all Sigma icons (`sigma_logo`, `home`, `folder`, `file`, `code_file`, `md_file`, `symlink`, `bookmark`, `settings`, `search`, `command`, `sidebar_left`, `sidebar_right`, `split_view`, `pulse`, `list_view`, `grid_view`, `sort`, `tag`, `star`, `star_filled`, `expand`, `refresh`, `plus`, `close`, `check`, `alert`, `undo`, `trash`, `copy`, `cut`, `paste`, `drive`, `terminal`, `chevron_left/right/up/down`).
- **[NEW] `src/minifs/gui/state.py`** — `GuiStateStore`: manages `gui_prefs.json` (favorites, tags, path-to-tag assignments, settings), multi-tab state (`TabState` with single/split `PaneState` + per-pane back/forward history), clipboard state (`copy`/`cut` + paths), and in-memory operations history log.

### Shell Chrome & Overlays
- **[NEW] `src/minifs/gui/nav_rail.py`** — `NavRail` (`42px` slim vertical icon rail).
- **[NEW] `src/minifs/gui/tab_bar.py`** — `SigmaTabBar` (icon tabs, active accent bar, split-view `A ◇ B` tabs, `+` button, context menu).
- **[NEW] `src/minifs/gui/window_toolbar.py`** — `WindowToolbar` (`48px` top chrome integrating `SigmaTabBar` and right utility buttons).
- **[NEW] `src/minifs/gui/popovers.py`** — `StatusCenterPopover` (LIFO Undo + Ops log) and `TagPickerPopover` (search/create/assign colored tags).
- **[NEW] `src/minifs/gui/modals.py`** — `QuickViewDialog` (Spacebar preview/editor/markdown split + sibling filmstrip), `GlobalSearchModal` (Trie/BFS find/BFS grep), and `CommandPaletteModal` (`Ctrl+Shift+P`).

### Pages & Navigator Components
- **[NEW] `src/minifs/gui/home_page.py`** — `HomePage` (custom-painted atmospheric fade banner, User Directories cards, Virtual Drives cards with teal/red progress bars).
- **[NEW] `src/minifs/gui/navigation_panel.py`** — `NavigationPanel` (collapsible `260px` panel with `Tree` N-ary view & `Quick Access` Favorites/Tagged view).
- **[NEW] `src/minifs/gui/folder_card_delegate.py`** — Custom `QStyledItemDelegate` painting Sigma's signature folder-tabbed cards with dot-matrix size bars + crisp file cards.
- **[NEW] `src/minifs/gui/file_browser_pane.py`** — `FileBrowserPane` (per-pane Address/Breadcrumb bar, inline Quick Filter, List View + Folder-Cards Grid View, context menus, selection bar).
- **[NEW] `src/minifs/gui/info_panel.py`** — `InfoPanel` (resizable `280px` right inspector with inline preview/editor, dirty guard, Save/Revert, uppercase metadata rows, LRU/Inode/Symlink telemetry, inline tags).
- **[NEW] `src/minifs/gui/navigator_page.py`** — `NavigatorPage` (assembles `NavigationPanel`, 1-or-2 `FileBrowserPane` Split View, `InfoPanel`, and `FloatingClipboardToolbar`).
- **[NEW] `src/minifs/gui/dashboard_page.py`** — `DashboardPage` (4 stat cards: Favorites, Tagged, Top-K `du` Max-Heap, Recently Viewed LRU Cache + Tag manager + rich item cards).
- **[NEW] `src/minifs/gui/settings_page.py`** — `SettingsPage` (searchable settings cards, toggle switches, Home banner selector, Shortcuts reference table).

### Main Window & Entry Point
- **[MODIFY] `src/minifs/gui/main_window.py`** — Refactor `MiniFSWindow` into the clean Sigma shell orchestrator connecting `NavRail`, `WindowToolbar`, `QStackedWidget` (4 pages), overlays, global keyboard shortcuts, atomic VFS persistence (`state.json`), and live disk auto-reload.
- **[MODIFY] `src/minifs/gui/app.py`** — Load `SIGMA_STYLESHEET` and pass `--ephemeral` / `state_path` cleanly to `MiniFSWindow`.
- **[DELETE] `src/minifs/gui/widgets.py`** — Cleanly superseded by the modular Sigma components above (keeping `format_bytes`, `format_modified`, `resolve_terminal_command`, `launch_terminal` in `src/minifs/gui/utils.py`).
- **[NEW] `src/minifs/gui/utils.py`** — Shared formatting helpers (`format_bytes`, `format_modified`, path helpers) and cross-platform terminal launcher (`resolve_terminal_command`, `launch_terminal`).

---

## 7. Phased Implementation Roadmap

| Phase | Scope | Deliverables |
|---|---|---|
| **Phase 1: Foundation** | Design tokens, icons, utilities, state store | `styles.py`, `icons.py`, `utils.py`, `state.py` |
| **Phase 2: Shell Chrome** | Slim Nav Rail, Top Window Toolbar, Sigma Tab Bar | `nav_rail.py`, `tab_bar.py`, `window_toolbar.py` |
| **Phase 3: Home & Settings Pages** | Atmospheric Home dashboard + Searchable Settings & Shortcuts | `home_page.py`, `settings_page.py` |
| **Phase 4: Navigator Core** | Navigation Panel (Tree/Quick Access), Address Bar, List View, Sigma Folder-Cards Grid View, Dual Split View, Floating Clipboard Toolbar | `navigation_panel.py`, `folder_card_delegate.py`, `file_browser_pane.py`, `navigator_page.py` |
| **Phase 5: Info Panel & Dashboard** | Resizable Info Panel (inline editor + dirty guard + LRU/Inode/Symlink metadata + Tags) + Dashboard Page (Favorites, Tagged, Top-K `du`, LRU) | `info_panel.py`, `dashboard_page.py` |
| **Phase 6: Modals & Popovers** | Quick View (`Space` + Markdown split + filmstrip), Global Search (`Ctrl+K` Trie/BFS/Grep), Command Palette (`Ctrl+Shift+P`), Status Center Popover (LIFO Undo + Ops), Tag Picker Popover | `popovers.py`, `modals.py` |
| **Phase 7: Shell Wiring & Cleanup** | Wire `main_window.py` + `app.py`, live disk sync, remove obsolete `widgets.py`, write comprehensive headless PySide6 tests, run `pytest` + `ruff` | `main_window.py`, `app.py`, `tests/gui/test_sigma_ui.py` |

---

## 8. Verification Plan

### 8.1 Automated Tests
Run the full test suite and linter with zero errors:
```bash
# 1. Core DSA purity, VFS, CLI, and headless PySide6 Sigma GUI tests
QT_QPA_PLATFORM=offscreen uv run pytest -v

# 2. Static lint & formatting verification
uv run ruff check .
```

The new headless GUI test suite (`tests/gui/test_sigma_ui.py` + `tests/gui/test_challenger_regressions.py`) will verify:
1. **Shell & Page Switching:** `Alt+1..4` switches cleanly between Home, Navigator, Dashboard, and Settings; zero `QToolBar` regressions.
2. **Tabs & Split View:** Creating/closing/duplicating tabs, toggling Split View (`Ctrl+Shift+S`), verifying `A ◇ B` split tab label, independent navigation in left vs. right panes.
3. **List & Folder-Cards Grid Views:** Switching views, sorting columns, inline Quick Filter, symlink & `ELOOP` cycle badge rendering.
4. **Info Panel & Dirty-Edit Protection:** Single-clicking a file opens inline editor, editing sets dirty state, re-clicking the same file does **not** clobber unsaved edits, `Ctrl+S` persists to VFS & `state.json`.
5. **Clipboard & File Ops:** `mkdir`, `touch`, `ln -s`, `mv` (Cut+Paste), `cp` (Copy+Paste), `rm`, and `undo` via LIFO Stack + Status Center log updates.
6. **Dashboard & DSA Wiring:** Favorites & Tag creation/filtering, Largest Files backed by Binary Max-Heap `du`, Recently Viewed backed by LRU Cache.
7. **Modals:** Quick View (`Space`, Markdown preview split, Left/Right filmstrip), Global Search (`Ctrl+K` across Trie `autocomplete`, BFS `find`, BFS `grep`), Command Palette (`Ctrl+Shift+P`), and Settings live search filtering.
8. **Disk Sync & Persistence:** External CLI writes to `state.json` reload cleanly without corrupting GUI prefs (`gui_prefs.json`).

### 8.2 Manual Visual Verification
Launch the live desktop app and visually inspect every panel:
```bash
uv run minifs-gui
```
Verify:
- Home page atmospheric banner fades smoothly into `#24262c` with zero harsh seam; User Directory cards and Virtual Drive progress bars render crisply.
- Navigator List View, Folder-Cards Grid View (with dot-matrix size bars), Dual Split View, Navigation Panel (`Tree` vs `Quick Access`), and Resizable Info Panel all resize smoothly at both wide (`1440px`) and narrow (`960px`) widths.
- `Space` opens Quick View with smooth sibling filmstrip navigation; `Ctrl+K` opens Global Search; `Ctrl+Shift+P` opens Command Palette; top-right `∿` opens Status Center popover.
- Zero UI emojis anywhere; crisp contrast and alignment across all panels.
