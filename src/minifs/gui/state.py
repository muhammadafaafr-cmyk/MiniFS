"""GUI state store, multi-tab/split-pane models, clipboard, ops log, and gui_prefs.json."""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal

from PySide6.QtCore import QObject, Signal

from minifs.fs.errors import MiniFSError
from minifs.fs.vfs import VirtualFileSystem
from minifs.gui.utils import normalize_gui_path

MINIFS_PATH_MIME = "application/x-minifs-paths"

DEFAULT_TAG_COLORS: tuple[str, ...] = (
    "#4791e6",
    "#008a7c",
    "#9b6be3",
    "#d99326",
    "#ec493c",
)

VALID_VIEW_MODES: frozenset[str] = frozenset({"list", "grid"})
VALID_GRID_CARD_SIZES: frozenset[str] = frozenset({"small", "medium", "large"})
VALID_BANNER_THEMES: frozenset[str] = frozenset(
    {"crimson_mist", "midnight_slate", "teal_aurora"}
)
_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_MAX_OPERATIONS = 200


def _short_dir_name(path: str) -> str:
    norm = normalize_gui_path(path)
    if norm == "/":
        return "/"
    return norm.rsplit("/", 1)[-1]


def _clamp_cache_capacity(value: object, default: int = 4) -> int:
    try:
        cap = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return max(2, min(64, cap))


@dataclass
class PaneState:
    """Navigation, view, sort, filter, and selection state for a single file browser pane."""

    current_path: str = "/"
    back_history: list[str] = field(default_factory=list)
    forward_history: list[str] = field(default_factory=list)
    view_mode: str = "list"
    sort_by: str = "name"
    sort_desc: bool = False
    filter_text: str = ""
    selected_paths: list[str] = field(default_factory=list)


@dataclass
class TabState:
    """State for a browser tab, supporting single-pane and dual Split View modes."""

    tab_id: str
    left_pane: PaneState = field(default_factory=PaneState)
    right_pane: PaneState | None = None
    split_enabled: bool = False
    active_side: Literal["left", "right"] = "left"

    def active_pane(self) -> PaneState:
        """Return the currently focused PaneState inside this tab."""
        if self.split_enabled and self.active_side == "right" and self.right_pane is not None:
            return self.right_pane
        return self.left_pane

    def tab_label(self) -> str:
        """Return the display label for the tab (`name` or `Left ◇ Right` in Split View)."""
        left_name = _short_dir_name(self.left_pane.current_path)
        if self.split_enabled and self.right_pane is not None:
            right_name = _short_dir_name(self.right_pane.current_path)
            return f"{left_name} ◇ {right_name}"
        return left_name


@dataclass
class ClipboardState:
    """In-memory file clipboard supporting copy and cut operations."""

    mode: Literal["copy", "cut"] | None = None
    paths: list[str] = field(default_factory=list)


@dataclass
class OperationEntry:
    """Chronological operation log entry surfaced in StatusCenterPopover."""

    op_id: str
    action: str
    target: str
    success: bool
    detail: str
    timestamp: float


@dataclass
class GuiPrefs:
    """Persistent GUI preferences, favorites, and color-coded tags (`gui_prefs.json`)."""

    version: int = 1
    default_view_mode: str = "list"
    grid_card_size: str = "medium"
    show_info_panel: bool = True
    show_nav_panel: bool = True
    show_hidden: bool = False
    auto_reload: bool = True
    banner_theme: str = "crimson_mist"
    cache_capacity: int = 4
    favorites: list[str] = field(default_factory=list)
    tags: dict[str, str] = field(default_factory=dict)
    path_tags: dict[str, list[str]] = field(default_factory=dict)


class GuiStateStore(QObject):
    """Centralized observable store for GUI preferences, tabs, clipboard, and ops log."""

    prefsChanged = Signal()
    tabsChanged = Signal()
    clipboardChanged = Signal()
    operationsChanged = Signal()
    metadataChanged = Signal()

    def __init__(self, prefs_path: Path | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._prefs_path = prefs_path
        self._prefs = self._load_prefs()

        initial_pane = PaneState(
            current_path="/",
            view_mode=self._prefs.default_view_mode,
        )
        self._tabs: list[TabState] = [
            TabState(tab_id=uuid.uuid4().hex[:8], left_pane=initial_pane)
        ]
        self._active_tab_index: int = 0
        self._clipboard = ClipboardState()
        self._operations: list[OperationEntry] = []

    @property
    def prefs(self) -> GuiPrefs:
        return self._prefs

    @property
    def prefs_path(self) -> Path | None:
        return self._prefs_path

    def _load_prefs(self) -> GuiPrefs:
        if self._prefs_path is None or not self._prefs_path.is_file():
            return GuiPrefs()

        try:
            raw_text = self._prefs_path.read_text(encoding="utf-8")
            raw = json.loads(raw_text)
        except (OSError, json.JSONDecodeError, ValueError):
            return GuiPrefs()

        if not isinstance(raw, dict):
            return GuiPrefs()

        prefs = GuiPrefs()
        view_mode = raw.get("default_view_mode", "list")
        if isinstance(view_mode, str) and view_mode in VALID_VIEW_MODES:
            prefs.default_view_mode = view_mode

        card_size = raw.get("grid_card_size", "medium")
        if isinstance(card_size, str) and card_size in VALID_GRID_CARD_SIZES:
            prefs.grid_card_size = card_size

        for bool_key in ("show_info_panel", "show_nav_panel", "show_hidden", "auto_reload"):
            val = raw.get(bool_key)
            if isinstance(val, bool):
                setattr(prefs, bool_key, val)

        banner = raw.get("banner_theme", "crimson_mist")
        if isinstance(banner, str) and banner in VALID_BANNER_THEMES:
            prefs.banner_theme = banner

        prefs.cache_capacity = _clamp_cache_capacity(raw.get("cache_capacity", 4))

        raw_favs = raw.get("favorites", [])
        if isinstance(raw_favs, list):
            seen_favs: set[str] = set()
            for item in raw_favs:
                if isinstance(item, str) and item.strip():
                    norm = normalize_gui_path(item)
                    if norm not in seen_favs:
                        seen_favs.add(norm)
                        prefs.favorites.append(norm)

        raw_tags = raw.get("tags", {})
        if isinstance(raw_tags, dict):
            for tag_name, tag_color in raw_tags.items():
                if isinstance(tag_name, str) and tag_name.strip() and isinstance(tag_color, str):
                    clean_name = tag_name.strip()
                    color = tag_color.strip()
                    if _HEX_COLOR_RE.match(color):
                        prefs.tags[clean_name] = color.lower()

        raw_path_tags = raw.get("path_tags", {})
        if isinstance(raw_path_tags, dict):
            for raw_path, tag_list in raw_path_tags.items():
                if not isinstance(raw_path, str) or not raw_path.strip():
                    continue
                if not isinstance(tag_list, list):
                    continue
                norm_path = normalize_gui_path(raw_path)
                cleaned_tags: list[str] = []
                for t in tag_list:
                    if isinstance(t, str):
                        ct = t.strip()
                        if ct in prefs.tags and ct not in cleaned_tags:
                            cleaned_tags.append(ct)
                if cleaned_tags:
                    prefs.path_tags[norm_path] = cleaned_tags

        return prefs

    def save_prefs(self) -> None:
        """Atomically persist `gui_prefs.json`, or no-op when running ephemerally."""
        if self._prefs_path is None:
            return

        self._prefs_path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(asdict(self._prefs), indent=2, sort_keys=False)
        tmp_path = self._prefs_path.with_name(f".{self._prefs_path.name}.{os.getpid()}.tmp")
        try:
            with tmp_path.open("w", encoding="utf-8") as fh:
                fh.write(payload)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_path, self._prefs_path)
        finally:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

    def update_pref(self, key: str, value: object) -> None:
        """Update a preference key, persist atomically, and emit `prefsChanged`."""
        if key == "default_view_mode":
            val = str(value)
            if val not in VALID_VIEW_MODES:
                raise ValueError(f"Invalid view mode: {val}")
            self._prefs.default_view_mode = val
        elif key == "grid_card_size":
            val = str(value)
            if val not in VALID_GRID_CARD_SIZES:
                raise ValueError(f"Invalid grid card size: {val}")
            self._prefs.grid_card_size = val
        elif key in ("show_info_panel", "show_nav_panel", "show_hidden", "auto_reload"):
            setattr(self._prefs, key, bool(value))
        elif key == "banner_theme":
            val = str(value)
            if val not in VALID_BANNER_THEMES:
                raise ValueError(f"Invalid banner theme: {val}")
            self._prefs.banner_theme = val
        elif key == "cache_capacity":
            self._prefs.cache_capacity = _clamp_cache_capacity(value, self._prefs.cache_capacity)
        else:
            raise KeyError(f"Unknown preference key: {key}")

        self.save_prefs()
        self.prefsChanged.emit()

    # ------------------------------------------------------------------
    # Tab & Split-Pane Management
    # ------------------------------------------------------------------

    def tabs(self) -> list[TabState]:
        return list(self._tabs)

    def active_tab_index(self) -> int:
        return self._active_tab_index

    def active_tab(self) -> TabState:
        return self._tabs[self._active_tab_index]

    def set_active_tab(self, index: int) -> None:
        if 0 <= index < len(self._tabs) and index != self._active_tab_index:
            self._active_tab_index = index
            self.tabsChanged.emit()

    def new_tab(self, path: str = "/") -> int:
        norm = normalize_gui_path(path)
        tab = TabState(
            tab_id=uuid.uuid4().hex[:8],
            left_pane=PaneState(current_path=norm, view_mode=self._prefs.default_view_mode),
        )
        self._tabs.append(tab)
        self._active_tab_index = len(self._tabs) - 1
        self.tabsChanged.emit()
        return self._active_tab_index

    def close_tab(self, index: int) -> None:
        if not (0 <= index < len(self._tabs)):
            return
        if len(self._tabs) == 1:
            self._tabs[0] = TabState(
                tab_id=self._tabs[0].tab_id,
                left_pane=PaneState(current_path="/", view_mode=self._prefs.default_view_mode),
            )
            self._active_tab_index = 0
            self.tabsChanged.emit()
            return

        self._tabs.pop(index)
        if self._active_tab_index > index:
            self._active_tab_index -= 1
        elif self._active_tab_index >= len(self._tabs):
            self._active_tab_index = len(self._tabs) - 1
        self.tabsChanged.emit()

    def duplicate_tab(self, index: int) -> int:
        if not (0 <= index < len(self._tabs)):
            index = self._active_tab_index
        src = self._tabs[index]
        left_copy = PaneState(
            current_path=src.left_pane.current_path,
            back_history=list(src.left_pane.back_history),
            forward_history=list(src.left_pane.forward_history),
            view_mode=src.left_pane.view_mode,
            sort_by=src.left_pane.sort_by,
            sort_desc=src.left_pane.sort_desc,
            filter_text=src.left_pane.filter_text,
            selected_paths=list(src.left_pane.selected_paths),
        )
        right_copy: PaneState | None = None
        if src.right_pane is not None:
            right_copy = PaneState(
                current_path=src.right_pane.current_path,
                back_history=list(src.right_pane.back_history),
                forward_history=list(src.right_pane.forward_history),
                view_mode=src.right_pane.view_mode,
                sort_by=src.right_pane.sort_by,
                sort_desc=src.right_pane.sort_desc,
                filter_text=src.right_pane.filter_text,
                selected_paths=list(src.right_pane.selected_paths),
            )
        dup = TabState(
            tab_id=uuid.uuid4().hex[:8],
            left_pane=left_copy,
            right_pane=right_copy,
            split_enabled=src.split_enabled,
            active_side=src.active_side,
        )
        insert_idx = index + 1
        self._tabs.insert(insert_idx, dup)
        self._active_tab_index = insert_idx
        self.tabsChanged.emit()
        return insert_idx

    def toggle_split(self, index: int | None = None) -> bool:
        target_idx = self._active_tab_index if index is None else index
        if not (0 <= target_idx < len(self._tabs)):
            target_idx = self._active_tab_index
        tab = self._tabs[target_idx]
        if tab.split_enabled:
            tab.split_enabled = False
            tab.active_side = "left"
        else:
            if tab.right_pane is None:
                tab.right_pane = PaneState(
                    current_path=tab.left_pane.current_path,
                    view_mode=tab.left_pane.view_mode,
                    sort_by=tab.left_pane.sort_by,
                    sort_desc=tab.left_pane.sort_desc,
                )
            tab.split_enabled = True
        self.tabsChanged.emit()
        return tab.split_enabled

    def close_other_tabs(self, index: int) -> None:
        if not (0 <= index < len(self._tabs)):
            return
        self._tabs = [self._tabs[index]]
        self._active_tab_index = 0
        self.tabsChanged.emit()

    def close_tabs_right(self, index: int) -> None:
        if not (0 <= index < len(self._tabs)):
            return
        self._tabs = self._tabs[: index + 1]
        self._active_tab_index = min(self._active_tab_index, len(self._tabs) - 1)
        self.tabsChanged.emit()

    # ------------------------------------------------------------------
    # Favorites & Tags Lifecycle
    # ------------------------------------------------------------------

    def is_favorite(self, path: str) -> bool:
        return normalize_gui_path(path) in self._prefs.favorites

    def toggle_favorite(self, path: str) -> bool:
        norm = normalize_gui_path(path)
        if norm in self._prefs.favorites:
            self._prefs.favorites = [p for p in self._prefs.favorites if p != norm]
            added = False
        else:
            self._prefs.favorites.append(norm)
            added = True
        self.save_prefs()
        self.metadataChanged.emit()
        return added

    def visible_favorites(self, vfs: VirtualFileSystem) -> list[str]:
        """Return favorites currently present in `vfs` without deleting missing ones."""
        visible: list[str] = []
        for path in self._prefs.favorites:
            try:
                vfs.stat(path)
            except MiniFSError:
                continue
            visible.append(path)
        return visible

    def all_tags(self) -> dict[str, str]:
        return dict(self._prefs.tags)

    def create_or_update_tag(self, name: str, color: str) -> None:
        clean = name.strip()
        if not clean:
            raise ValueError("Tag name cannot be empty")
        clean_color = color.strip().lower()
        if not _HEX_COLOR_RE.match(clean_color):
            raise ValueError(f"Invalid hex color: {color!r}")
        self._prefs.tags[clean] = clean_color
        self.save_prefs()
        self.metadataChanged.emit()

    def rename_tag(self, old_name: str, new_name: str) -> None:
        old_clean = old_name.strip()
        new_clean = new_name.strip()
        if not new_clean:
            raise ValueError("Tag name cannot be empty")
        if old_clean not in self._prefs.tags:
            raise KeyError(f"Tag '{old_clean}' does not exist")
        if old_clean == new_clean:
            return
        if new_clean in self._prefs.tags:
            raise ValueError(f"Tag '{new_clean}' already exists")

        rebuilt_tags: dict[str, str] = {}
        for k, v in self._prefs.tags.items():
            rebuilt_tags[new_clean if k == old_clean else k] = v
        self._prefs.tags = rebuilt_tags

        for path, assigned in list(self._prefs.path_tags.items()):
            updated: list[str] = []
            for t in assigned:
                mapped = new_clean if t == old_clean else t
                if mapped not in updated:
                    updated.append(mapped)
            self._prefs.path_tags[path] = updated

        self.save_prefs()
        self.metadataChanged.emit()

    def delete_tag(self, name: str) -> None:
        clean = name.strip()
        if clean not in self._prefs.tags:
            return
        del self._prefs.tags[clean]
        for path in list(self._prefs.path_tags.keys()):
            remaining = [t for t in self._prefs.path_tags[path] if t != clean]
            if remaining:
                self._prefs.path_tags[path] = remaining
            else:
                del self._prefs.path_tags[path]
        self.save_prefs()
        self.metadataChanged.emit()

    def tags_for_path(self, path: str) -> list[str]:
        norm = normalize_gui_path(path)
        assigned = self._prefs.path_tags.get(norm, [])
        return [t for t in assigned if t in self._prefs.tags]

    def toggle_path_tag(self, path: str, tag_name: str) -> bool:
        norm = normalize_gui_path(path)
        clean = tag_name.strip()
        if clean not in self._prefs.tags:
            raise KeyError(f"Tag '{clean}' does not exist")
        current = list(self._prefs.path_tags.get(norm, []))
        if clean in current:
            remaining = [t for t in current if t != clean]
            if remaining:
                self._prefs.path_tags[norm] = remaining
            else:
                self._prefs.path_tags.pop(norm, None)
            added = False
        else:
            current.append(clean)
            self._prefs.path_tags[norm] = current
            added = True
        self.save_prefs()
        self.metadataChanged.emit()
        return added

    def set_path_tags(self, path: str, tag_names: list[str]) -> None:
        norm = normalize_gui_path(path)
        deduped: list[str] = []
        for raw_name in tag_names:
            clean = raw_name.strip()
            if clean in self._prefs.tags and clean not in deduped:
                deduped.append(clean)
        if deduped:
            self._prefs.path_tags[norm] = deduped
        else:
            self._prefs.path_tags.pop(norm, None)
        self.save_prefs()
        self.metadataChanged.emit()

    def visible_tagged_paths(
        self,
        vfs: VirtualFileSystem,
        tag_filter: str | None = None,
    ) -> list[tuple[str, list[str]]]:
        """Return `(path, tags)` for paths existing in `vfs` without deleting missing ones."""
        results: list[tuple[str, list[str]]] = []
        for path, assigned in self._prefs.path_tags.items():
            valid = [t for t in assigned if t in self._prefs.tags]
            if not valid:
                continue
            if tag_filter is not None and tag_filter not in valid:
                continue
            try:
                vfs.stat(path)
            except MiniFSError:
                continue
            results.append((path, valid))
        return results

    def remap_path_prefix(self, old_path: str, new_path: str) -> None:
        """Remap exact path and nested descendants across favorites and path_tags on mv/rename."""
        old_norm = normalize_gui_path(old_path)
        new_norm = normalize_gui_path(new_path)
        if old_norm == new_norm or old_norm == "/":
            return

        prefix = f"{old_norm}/"

        def _remap(candidate: str) -> str:
            if candidate == old_norm:
                return new_norm
            if candidate.startswith(prefix):
                return f"{new_norm}{candidate[len(old_norm):]}"
            return candidate

        changed = False

        new_favs: list[str] = []
        seen_favs: set[str] = set()
        for fav in self._prefs.favorites:
            mapped = _remap(fav)
            if mapped != fav:
                changed = True
            if mapped not in seen_favs:
                seen_favs.add(mapped)
                new_favs.append(mapped)
        if len(new_favs) != len(self._prefs.favorites) or new_favs != self._prefs.favorites:
            self._prefs.favorites = new_favs
            changed = True

        new_path_tags: dict[str, list[str]] = {}
        for path, tag_list in self._prefs.path_tags.items():
            mapped = _remap(path)
            if mapped != path:
                changed = True
            existing = new_path_tags.get(mapped, [])
            for t in tag_list:
                if t in self._prefs.tags and t not in existing:
                    existing.append(t)
            if existing:
                new_path_tags[mapped] = existing
        if new_path_tags != self._prefs.path_tags:
            self._prefs.path_tags = new_path_tags
            changed = True

        if changed:
            self.save_prefs()
            self.metadataChanged.emit()

    def clear_path_metadata(self) -> None:
        """Wipe path-bound favorites and path_tags on confirmed VFS reset."""
        self._prefs.favorites = []
        self._prefs.path_tags = {}
        self.save_prefs()
        self.metadataChanged.emit()

    # ------------------------------------------------------------------
    # Clipboard & Operations Log
    # ------------------------------------------------------------------

    def set_clipboard(self, mode: Literal["copy", "cut"], paths: list[str]) -> None:
        deduped: list[str] = []
        for raw_path in paths:
            norm = normalize_gui_path(raw_path)
            if norm not in deduped:
                deduped.append(norm)
        if not deduped:
            self.clear_clipboard()
            return
        self._clipboard = ClipboardState(mode=mode, paths=deduped)
        self.clipboardChanged.emit()

    def clear_clipboard(self) -> None:
        self._clipboard = ClipboardState(mode=None, paths=[])
        self.clipboardChanged.emit()

    def clipboard(self) -> ClipboardState:
        return ClipboardState(mode=self._clipboard.mode, paths=list(self._clipboard.paths))

    def record_operation(
        self,
        action: str,
        target: str,
        success: bool = True,
        detail: str = "",
    ) -> OperationEntry:
        entry = OperationEntry(
            op_id=uuid.uuid4().hex[:10],
            action=action,
            target=target,
            success=success,
            detail=detail,
            timestamp=time.time(),
        )
        self._operations.append(entry)
        if len(self._operations) > _MAX_OPERATIONS:
            self._operations = self._operations[-_MAX_OPERATIONS:]
        self.operationsChanged.emit()
        return entry

    def operations(self) -> list[OperationEntry]:
        return list(self._operations)

    def dismiss_operation(self, op_id: str) -> None:
        before = len(self._operations)
        self._operations = [op for op in self._operations if op.op_id != op_id]
        if len(self._operations) != before:
            self.operationsChanged.emit()

    def clear_completed_operations(self) -> None:
        if self._operations:
            self._operations.clear()
            self.operationsChanged.emit()
