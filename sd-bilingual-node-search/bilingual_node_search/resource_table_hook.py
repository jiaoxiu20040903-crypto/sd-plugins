# -*- coding: utf-8 -*-
"""
Substance 3D Designer 全局 ResourceTableWidget 统一双语钩子 (v3.0)

自动识别并增强 Designer 中全部三类基于 Pfx::DataBase::ResourceTableWidget 的节点搜索界面：
1. browser_popup (BrowserWidgetShelf): 节点图按 Space / Tab / 拖线松手弹出的添加节点列表
2. shelf_library (Shelf::ComponentWidget): 主界面「库」面板（自适应 IconMode 网格与 ListMode 列表，支持拖拽入图）
3. shortcuts (ShortcutsSettingsWidget / SettingsEditor): 首选项 -> 快捷键设置中的节点搜索

核心原则：
- 严格仅映射官方 substance_zh.qm 存在中文的 111 个原子节点，库节点保持原生英文绝不强译；
- 无悬浮框、无叠加双层卡片：将跨语言/拼音命中的官方原子节点与原生当前过滤结果合并为同一条连续视图；
- 搜不到跨语言项或原生已直接命中时，插件视图完全隐藏，100% 原生体验。
"""

from __future__ import annotations

import datetime
import logging
import weakref
from collections import deque
from pathlib import Path
from typing import Deque, Dict, List, Optional, Set, Tuple

import shiboken6
from PySide6 import QtCore, QtGui, QtWidgets

from .matcher import BilingualHit, OfficialSnapshotItem, search_cross_language_hits
from .official_dict import OfficialBilingualDictionary, normalize_key
from .unified_view import UnifiedBilingualListView, UnifiedRowItem

logger = logging.getLogger("bilingual_node_search")

UNIFIED_VIEW_OBJECT_NAME = "OfficialBilingualUnifiedListView"


def _is_alive(obj: Optional[QtCore.QObject]) -> bool:
    if obj is None:
        return False
    try:
        return bool(shiboken6.isValid(obj))
    except Exception:
        return False


def _detect_display_column(model: QtCore.QAbstractItemModel, view: QtWidgets.QAbstractItemView) -> int:
    col = 0
    if isinstance(view, QtWidgets.QListView):
        try:
            col = max(0, view.modelColumn())
        except Exception:
            col = 0
    if model.rowCount() <= 0:
        return col
    try:
        if model.index(0, col).data(QtCore.Qt.DisplayRole):
            return col
        for c in range(min(model.columnCount(), 8)):
            val = model.index(0, c).data(QtCore.Qt.DisplayRole)
            if isinstance(val, str) and val.strip():
                return c
    except Exception:
        pass
    return col


def _extract_name_from_index(idx: QtCore.QModelIndex) -> str:
    for role in (QtCore.Qt.DisplayRole, QtCore.Qt.EditRole):
        try:
            val = idx.data(role)
        except Exception:
            continue
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def _extract_url_from_index(idx: QtCore.QModelIndex) -> str:
    for offset in range(0, 12):
        role = int(QtCore.Qt.UserRole) + offset
        try:
            val = idx.data(role)
        except Exception:
            continue
        if isinstance(val, str) and (
            "://" in val or "::" in val or val.startswith("file:") or val.startswith("pkg:")
        ):
            return val
        if isinstance(val, QtCore.QUrl) and val.isValid():
            return val.toString()
    return ""


def _iter_model_indices(
    model: QtCore.QAbstractItemModel,
    col: int,
    parent: Optional[QtCore.QModelIndex] = None,
    depth: int = 0,
    max_depth: int = 3,
):
    """遍历扁平列表或嵌套树形模型的所有有效条目，返回 (row, col0_index, display_index, name)。"""
    p_idx = parent if parent is not None else QtCore.QModelIndex()
    try:
        row_count = model.rowCount(p_idx)
    except Exception:
        return
    for row in range(row_count):
        col0_idx = model.index(row, 0, p_idx)
        disp_idx = model.index(row, col, p_idx) if col != 0 else col0_idx
        if disp_idx.isValid():
            name = _extract_name_from_index(disp_idx)
            if name:
                yield (row, col0_idx, disp_idx, name)
        if depth < max_depth and col0_idx.isValid():
            try:
                if model.hasChildren(col0_idx):
                    yield from _iter_model_indices(model, col, col0_idx, depth + 1, max_depth)
            except Exception:
                pass


def _extract_icon_from_index(idx: QtCore.QModelIndex) -> QtGui.QIcon:
    try:
        dec = idx.data(QtCore.Qt.DecorationRole)
    except Exception:
        return QtGui.QIcon()
    if isinstance(dec, QtGui.QIcon):
        return dec
    if isinstance(dec, QtGui.QPixmap) and not dec.isNull():
        return QtGui.QIcon(dec)
    if isinstance(dec, QtGui.QImage) and not dec.isNull():
        return QtGui.QIcon(QtGui.QPixmap.fromImage(dec))
    return QtGui.QIcon()


def _clone_mime_payload(model: QtCore.QAbstractItemModel, idx: QtCore.QModelIndex) -> Dict[str, bytes]:
    """在空搜索快照阶段提取节点完整的 Qt 拖拽 MIME 数据（用于库面板跨语言拖拽入图）。"""
    payload: Dict[str, bytes] = {}
    try:
        md = model.mimeData([idx])
        if md is None:
            return payload
        for fmt in md.formats():
            try:
                raw = md.data(fmt)
                if raw is not None and not raw.isEmpty():
                    payload[fmt] = bytes(raw.data())
            except Exception:
                continue
    except Exception:
        pass
    return payload


def _build_mime_data_from_payload(payload: Dict[str, bytes]) -> Optional[QtCore.QMimeData]:
    if not payload:
        return None
    md = QtCore.QMimeData()
    for fmt, raw_bytes in payload.items():
        md.setData(fmt, QtCore.QByteArray(raw_bytes))
    return md


def _is_shortcut_toggle_button(btn: QtWidgets.QAbstractButton) -> bool:
    if not _is_alive(btn) or not btn.isCheckable():
        return False
    haystack = " ".join([
        btn.objectName() or "",
        btn.toolTip() or "",
        btn.accessibleName() or "",
        btn.text() or "",
    ]).lower()
    return any(k in haystack for k in ("shortcut", "快捷键", "keyboard", "keybind"))


def _infer_graph_type_hint(raw_names: List[str]) -> Optional[str]:
    norms = {normalize_key(n) for n in raw_names}
    if any(k in norms for k in ("gradient map", "渐变映射", "uniform color", "均一颜色", "blend", "混合")):
        return "Compositing"
    if any(k in norms for k in ("quadrant", "象限", "iterate", "迭代")):
        return "FX-Map"
    if any(k in norms for k in ("linear interpolation", "线性插值", "while loop", "当型循环", "float", "浮点")):
        return "Function"
    return None


def _detect_host_kind(widget: QtWidgets.QWidget) -> str:
    """向上遍历父链识别 ResourceTableWidget 所在的宿主场景类型。"""
    cur: Optional[QtWidgets.QWidget] = widget
    while _is_alive(cur):
        try:
            cls = cur.metaObject().className()  # type: ignore[union-attr]
        except Exception:
            break
        if "BrowserWidgetShelf" in cls:
            return "browser_popup"
        if "Shelf::ComponentWidget" in cls:
            return "shelf_library"
        if "ShortcutsSettingsWidget" in cls or "SettingsEditor" in cls:
            return "shortcuts"
        cur = cur.parentWidget()  # type: ignore[union-attr]
    return "browser_popup"


def _create_atomic_node_fallback_via_sd_api(item: OfficialSnapshotItem) -> bool:
    def_id = item.entry.definition_id
    if not def_id:
        return False
    try:
        import sd  # type: ignore
        from sd.api import SDHistoryUtils  # type: ignore
        from sd.api.sdbasetypes import float2  # type: ignore

        ctx = sd.getContext()
        app = ctx.getSDApplication()
        ui_mgr = app.getQtForPythonUIMgr()
        graph = ui_mgr.getCurrentGraph() if ui_mgr else None
        if graph is None:
            return False

        target_x, target_y = 0.0, 0.0
        selected = ui_mgr.getCurrentGraphSelectedNodes()
        if selected and selected.getSize() > 0:
            xs = [selected.getItem(i).getPosition().x for i in range(selected.getSize())]
            ys = [selected.getItem(i).getPosition().y for i in range(selected.getSize())]
            target_x = max(xs) + 192.0
            target_y = sum(ys) / len(ys)

        with SDHistoryUtils.UndoGroup(f"Add Node: {item.native_name}"):
            node = graph.newNode(def_id)
            if node is None:
                return False
            node.setPosition(float2(target_x, target_y))
        return True
    except Exception as exc:
        logger.warning("sd.api 兜底创建原子节点失败: %s", exc)
        return False


class ResourceTableController(QtCore.QObject):
    """绑定单个 ResourceTableWidget（或 BrowserWidgetShelf）实例的双语控制器。"""

    def __init__(
        self,
        container_widget: QtWidgets.QWidget,
        host_kind: str,
        dictionary: OfficialBilingualDictionary,
        hook_manager: "UnifiedResourceHookManager",
    ) -> None:
        super().__init__(hook_manager)
        self._container: Optional[QtWidgets.QWidget] = container_widget
        self._host_kind = host_kind
        self._dict = dictionary
        self._hook_mgr = hook_manager

        self._search_edit: Optional[QtWidgets.QLineEdit] = None
        self._native_view: Optional[QtWidgets.QAbstractItemView] = None
        self._shortcut_btn: Optional[QtWidgets.QAbstractButton] = None
        self._explorer_tree: Optional[QtWidgets.QTreeView] = None
        self._unified_view: Optional[UnifiedBilingualListView] = None

        self._connected_model: Optional[QtCore.QAbstractItemModel] = None
        self._connected_tree_sel: Optional[QtCore.QItemSelectionModel] = None
        self._logged_widget_tree: bool = False

        # 按目录路径隔离快照（对库面板尤为重要：保证搜“纹理生成器”时不会漏出“混合”）
        self._snapshots_by_folder: Dict[str, List[OfficialSnapshotItem]] = {}
        self._known_mime_formats: List[str] = []
        self._current_cross_hits: List[BilingualHit] = []
        self._ime_composing: bool = False
        self._activating: bool = False
        self._cleaned_up: bool = False

        self._pending_poll_timer: Optional[QtCore.QTimer] = None
        self._snapshot_timer = QtCore.QTimer(self)
        self._snapshot_timer.setSingleShot(True)
        self._snapshot_timer.timeout.connect(self._capture_snapshot)

        self._merge_timer = QtCore.QTimer(self)
        self._merge_timer.setSingleShot(True)
        self._merge_timer.timeout.connect(self._rebuild_unified_list)

        try:
            container_widget.destroyed.connect(self._on_container_destroyed)
            container_widget.installEventFilter(self)
        except Exception:
            pass

    def _on_container_destroyed(self, *_args) -> None:
        self._container = None
        self.cleanup()
        self._hook_mgr.remove_controller(self)

    def _log_widget_tree_once(self) -> None:
        if self._logged_widget_tree or not _is_alive(self._container):
            return
        self._logged_widget_tree = True
        assert self._container is not None
        edits = [
            f"{e.metaObject().className()}({e.objectName()!r}, ph={e.placeholderText()!r})"
            for e in self._container.findChildren(QtWidgets.QLineEdit)
            if _is_alive(e)
        ]
        views = [
            f"{v.metaObject().className()}({v.objectName()!r}, vis={v.isVisible()}, rows={v.model().rowCount() if v.model() else -1})"
            for v in self._container.findChildren(QtWidgets.QAbstractItemView)
            if _is_alive(v) and v.objectName() != UNIFIED_VIEW_OBJECT_NAME
        ]
        self._hook_mgr.log_diag(
            f"挂载 [{self._host_kind}] {self._container.metaObject().className()}: edits=[{', '.join(edits)}], views=[{', '.join(views)}]"
        )

    def _get_live_search_edit(self) -> Optional[QtWidgets.QLineEdit]:
        if _is_alive(self._search_edit):
            return self._search_edit
        self._search_edit = None
        if not _is_alive(self._container):
            return None
        assert self._container is not None

        edits = [e for e in self._container.findChildren(QtWidgets.QLineEdit) if _is_alive(e)]
        chosen: Optional[QtWidgets.QLineEdit] = None
        for ed in edits:
            obj_name = (ed.objectName() or "").lower()
            ph = (ed.placeholderText() or "").lower()
            if "searchbyshortcut" in obj_name or "shortcut" in obj_name:
                continue
            if "globalsearch" in obj_name or any(k in obj_name for k in ("search", "filter")) or any(
                k in ph for k in ("搜索", "search", "filter")
            ):
                chosen = ed
                break
        if chosen is None and edits:
            vis = [e for e in edits if e.isVisible()]
            chosen = vis[0] if vis else edits[0]

        if chosen is not None:
            self._search_edit = chosen
            chosen.installEventFilter(self)
            try:
                chosen.textChanged.connect(self._on_search_text_changed)
            except Exception:
                pass
        return self._search_edit

    def _get_live_native_view(self) -> Optional[QtWidgets.QAbstractItemView]:
        if _is_alive(self._native_view):
            try:
                if self._native_view.isVisible():
                    return self._native_view
            except RuntimeError:
                self._native_view = None
        else:
            self._native_view = None

        if not _is_alive(self._container):
            return None
        assert self._container is not None

        all_views: List[QtWidgets.QAbstractItemView] = []
        for v in self._container.findChildren(QtWidgets.QAbstractItemView):
            if not _is_alive(v):
                continue
            if v.objectName() == UNIFIED_VIEW_OBJECT_NAME:
                continue
            cls = v.metaObject().className()
            if "ComboBox" in cls:
                continue
            # 库面板中排除左侧 QueryExplorerWidget 的 QTreeView
            if self._host_kind == "shelf_library" and isinstance(v, QtWidgets.QTreeView):
                if "CustomListView" not in cls:
                    continue
            all_views.append(v)

        if not all_views:
            return self._native_view if _is_alive(self._native_view) else None

        def _rank(v: QtWidgets.QAbstractItemView) -> tuple:
            cls = v.metaObject().className()
            is_custom = "CustomListView" in cls
            is_vis = v.isVisible()
            has_rows = bool(v.model() is not None and v.model().rowCount() > 0)
            is_list = isinstance(v, QtWidgets.QListView)
            area = v.width() * v.height()
            return (int(is_custom), int(is_vis), int(has_rows), int(is_list), area)

        best = max(all_views, key=_rank)
        if best is not self._native_view:
            self._native_view = best
            self._connected_model = None
            try:
                best.installEventFilter(self)
            except Exception:
                pass
            self._hook_model_signals()
        return self._native_view

    def _bind_shelf_explorer_tree(self) -> None:
        """在库面板中监听左侧分类树切换，实现按分类精准隔离快照。"""
        if self._host_kind != "shelf_library" or not _is_alive(self._container):
            return
        if _is_alive(self._explorer_tree):
            return
        assert self._container is not None

        cur: Optional[QtWidgets.QWidget] = self._container
        shelf_root: Optional[QtWidgets.QWidget] = None
        while _is_alive(cur):
            if "Shelf::ComponentWidget" in cur.metaObject().className():  # type: ignore[union-attr]
                shelf_root = cur
                break
            cur = cur.parentWidget()  # type: ignore[union-attr]

        if shelf_root is None:
            return

        for tv in shelf_root.findChildren(QtWidgets.QTreeView):
            if _is_alive(tv):
                self._explorer_tree = tv
                sel_model = tv.selectionModel()
                if _is_alive(sel_model) and sel_model is not self._connected_tree_sel:
                    self._connected_tree_sel = sel_model
                    try:
                        sel_model.selectionChanged.connect(self._on_shelf_folder_changed)
                    except Exception:
                        pass
                break

    def _get_folder_key(self) -> str:
        if self._host_kind != "shelf_library":
            return "__default__"
        if not _is_alive(self._explorer_tree):
            return "__shelf_root__"
        assert self._explorer_tree is not None
        idx = self._explorer_tree.currentIndex()
        if not idx.isValid():
            return "__shelf_root__"
        parts: List[str] = []
        cur = idx
        while cur.isValid():
            txt = str(cur.data(QtCore.Qt.DisplayRole) or "").strip()
            if txt:
                parts.append(txt)
            cur = cur.parent()
        parts.reverse()
        return "/".join(parts) if parts else "__shelf_root__"

    def _on_shelf_folder_changed(self, *_args) -> None:
        if self._cleaned_up or self._activating:
            return
        edit = self._get_live_search_edit()
        if edit is None:
            return
        if not edit.text().strip():
            self._schedule_snapshot()
        else:
            QtCore.QTimer.singleShot(40, lambda: self._on_search_text_changed(edit.text()))

    def _bind_shortcut_button(self) -> None:
        if not _is_alive(self._container) or _is_alive(self._shortcut_btn):
            return
        self._shortcut_btn = None
        assert self._container is not None
        for btn in self._container.findChildren(QtWidgets.QAbstractButton):
            if _is_shortcut_toggle_button(btn):
                self._shortcut_btn = btn
                try:
                    btn.toggled.connect(self._on_shortcut_mode_toggled)
                except Exception:
                    pass
                break

    def _provide_mime_types(self) -> List[str]:
        view = self._get_live_native_view()
        if view is not None:
            try:
                model = view.model()
                if _is_alive(model):
                    types = list(model.mimeTypes())
                    if types:
                        return types
            except Exception:
                pass
        return list(self._known_mime_formats)

    def _provide_mime_data(self, row_item: UnifiedRowItem) -> Optional[QtCore.QMimeData]:
        # 1. 如果该项存在于当前存活的原生模型里，优先取实时原生 mimeData
        idx = self._find_exact_index_in_native_model(
            row_item.native_name,
            row_item.url,
            hint_row=row_item.native_row,
        )
        if idx is not None:
            view = self._get_live_native_view()
            if view is not None:
                try:
                    model = view.model()
                    if _is_alive(model):
                        md = model.mimeData([idx])
                        if md is not None:
                            return md
                except Exception:
                    pass

        # 2. 跨语言原子节点：回放空搜索快照时保存的原生 MIME 数据
        if row_item.snapshot_item is not None and row_item.snapshot_item.mime_payload:
            return _build_mime_data_from_payload(row_item.snapshot_item.mime_payload)
        return None

    def _ensure_unified_view(self) -> Optional[UnifiedBilingualListView]:
        if _is_alive(self._unified_view):
            return self._unified_view
        self._unified_view = None
        if not _is_alive(self._container):
            return None
        assert self._container is not None

        is_shelf = self._host_kind == "shelf_library"
        self._unified_view = UnifiedBilingualListView(
            self._container,
            single_click_activate=not is_shelf,
            drag_enabled=is_shelf,
            mime_provider=self._provide_mime_data if is_shelf else None,
            mime_types_provider=self._provide_mime_types if is_shelf else None,
        )
        self._unified_view.hide()
        self._unified_view.rowActivated.connect(self._on_unified_row_activated)
        return self._unified_view

    def _hook_model_signals(self) -> None:
        view = self._native_view if _is_alive(self._native_view) else None
        if view is None:
            return
        try:
            model = view.model()
        except RuntimeError:
            self._native_view = None
            return
        if not _is_alive(model) or model is self._connected_model:
            return
        self._connected_model = model
        try:
            model.modelReset.connect(self._on_native_model_reset)
            model.layoutChanged.connect(self._on_native_model_reset)
            model.rowsInserted.connect(self._on_native_model_changed)
            model.rowsRemoved.connect(self._on_native_model_changed)
        except Exception:
            pass

    def _on_native_model_reset(self, *_args) -> None:
        if self._cleaned_up or self._activating:
            return
        edit = self._get_live_search_edit()
        if edit is None:
            return
        if not edit.text().strip():
            self._schedule_snapshot()
        elif self._current_cross_hits:
            self._rebuild_unified_list()

    def _on_native_model_changed(self, *_args) -> None:
        if self._cleaned_up or self._activating:
            return
        edit = self._get_live_search_edit()
        if edit is None:
            return
        if not edit.text().strip():
            self._schedule_snapshot()
        elif self._current_cross_hits and _is_alive(self._merge_timer):
            self._merge_timer.start(10)

    def on_shown_or_attached(self) -> None:
        if self._cleaned_up or not _is_alive(self._container):
            return
        self._activating = False
        self._ime_composing = False
        if self._host_kind == "browser_popup":
            self._current_cross_hits = []
            if _is_alive(self._unified_view):
                assert self._unified_view is not None
                self._unified_view.hide()
                self._unified_view.reset_navigation_state()
        self._stop_poll_timer()

        self._get_live_search_edit()
        self._bind_shortcut_button()
        self._bind_shelf_explorer_tree()
        self._ensure_unified_view()

        QtCore.QTimer.singleShot(0, self._on_after_shown)
        QtCore.QTimer.singleShot(60, self._capture_snapshot)
        QtCore.QTimer.singleShot(200, self._capture_snapshot)

    def _on_after_shown(self) -> None:
        if self._cleaned_up or not _is_alive(self._container):
            return
        self._log_widget_tree_once()
        edit = self._get_live_search_edit()
        self._bind_shortcut_button()
        self._bind_shelf_explorer_tree()
        self._get_live_native_view()
        self._ensure_unified_view()
        if edit is not None and edit.text().strip() and self._host_kind != "browser_popup":
            self._on_search_text_changed(edit.text())
        else:
            self._capture_snapshot()

    def _schedule_snapshot(self, *_args) -> None:
        if self._cleaned_up or self._activating or not _is_alive(self._snapshot_timer):
            return
        edit = self._get_live_search_edit()
        if edit is not None and not edit.text().strip():
            self._snapshot_timer.start(25)

    def _capture_snapshot(self) -> None:
        if self._cleaned_up or self._activating or not _is_alive(self._container):
            return
        edit = self._get_live_search_edit()
        if edit is None or edit.text().strip() or self._is_shortcut_mode_active():
            return

        view = self._get_live_native_view()
        if view is None:
            return
        try:
            model = view.model()
        except RuntimeError:
            self._native_view = None
            return
        if not _is_alive(model):
            return

        row_count = model.rowCount()
        if row_count <= 0:
            return

        col = _detect_display_column(model, view)
        raw_rows = []
        raw_names: List[str] = []
        max_d = 3 if isinstance(view, QtWidgets.QTreeView) else 0
        for row, col0_idx, idx, name in _iter_model_indices(model, col, max_depth=max_d):
            raw_names.append(name)
            raw_rows.append((row, col0_idx, idx, name))

        # 库根目录/全库模式下同时存在 Compositing / FX-Map / Function 三类节点，
        # 不要用 Compositing 强行覆盖 Function 的同名节点（如 Dot）
        graph_hint = _infer_graph_type_hint(raw_names) if self._host_kind == "browser_popup" else None
        capture_mime = self._host_kind == "shelf_library"

        official_items: List[OfficialSnapshotItem] = []
        for row, col0_idx, idx, name in raw_rows:
            entry = self._dict.lookup_by_native_name(name, graph_type_hint=graph_hint)
            if entry is None:
                continue
            icon = _extract_icon_from_index(idx)
            if icon.isNull() and col != 0 and col0_idx.isValid():
                icon = _extract_icon_from_index(col0_idx)
            tooltip = str(idx.data(QtCore.Qt.ToolTipRole) or "")
            url = _extract_url_from_index(idx)
            if not url and col != 0 and col0_idx.isValid():
                url = _extract_url_from_index(col0_idx)
            mime_payload = _clone_mime_payload(model, idx) if capture_mime else {}
            for fmt in mime_payload:
                if fmt not in self._known_mime_formats:
                    self._known_mime_formats.append(fmt)

            official_items.append(
                OfficialSnapshotItem(
                    native_name=name,
                    entry=entry,
                    icon=icon,
                    tooltip=tooltip,
                    url=url,
                    source_row=row,
                    mime_payload=mime_payload,
                )
            )

        folder_key = self._get_folder_key()
        self._snapshots_by_folder[folder_key] = official_items
        if self._host_kind == "browser_popup" and official_items:
            self._hook_mgr.update_cached_popup_snapshot(official_items)
        elif self._host_kind == "shelf_library" and official_items:
            self._hook_mgr.update_cached_shelf_snapshot(official_items)

        self._hook_mgr.log_diag(
            f"[{self._host_kind}] 快照目录={folder_key!r}: 总 {row_count} 项, 识别 {len(official_items)} 个官方双语原子节点"
            + (f" (含MIME={len(self._known_mime_formats)}种格式)" if capture_mime else "")
        )

    def _get_active_snapshot_pool(self) -> List[OfficialSnapshotItem]:
        folder_key = self._get_folder_key()
        if folder_key in self._snapshots_by_folder:
            return self._snapshots_by_folder[folder_key]

        if self._host_kind == "shelf_library":
            # 若用户直接带着搜索词切进「原子节点 / FxMap 节点 / 函数节点」或尚未做过空搜索快照的「库」根目录
            global_pool = self._hook_mgr.get_cached_shelf_snapshot()
            if not global_pool:
                # 使用官方原子词典构造兜底候选池，确保无需先清空搜索框也能在库/原子目录搜到节点
                global_pool = [
                    OfficialSnapshotItem(native_name=e.zh_name, entry=e)
                    for e in self._dict.entries
                ]
            low = folder_key.lower()
            if any(k in low for k in ("原子", "atomic")):
                return [x for x in global_pool if x.entry.graph_type == "Compositing"]
            if any(k in low for k in ("fxmap", "fx-map")):
                return [x for x in global_pool if x.entry.graph_type == "FX-Map"]
            if any(k in low for k in ("函数", "function")):
                return [x for x in global_pool if x.entry.graph_type == "Function"]
            if folder_key == "__shelf_root__" or low in ("库", "library"):
                return global_pool
            return []

        return self._hook_mgr.get_cached_popup_snapshot()

    def _is_shortcut_mode_active(self) -> bool:
        if not _is_alive(self._shortcut_btn):
            self._shortcut_btn = None
            return False
        assert self._shortcut_btn is not None
        return bool(self._shortcut_btn.isChecked())

    def _sync_unified_geometry(self) -> None:
        if not _is_alive(self._container):
            return
        uview = self._ensure_unified_view()
        if uview is None:
            return
        assert self._container is not None

        nview = self._get_live_native_view()
        if nview is not None:
            try:
                uview.sync_layout_from(nview)
                top_left = nview.mapTo(self._container, QtCore.QPoint(0, 0))
                rect = QtCore.QRect(top_left, nview.size())
                if rect.width() > 20 and rect.height() > 20:
                    uview.setGeometry(rect)
                    if uview.isVisible():
                        uview.raise_()
                    return
            except RuntimeError:
                self._native_view = None

        edit = self._get_live_search_edit()
        top_y = (edit.mapTo(self._container, QtCore.QPoint(0, edit.height())).y() + 4) if edit else 32
        uview.setGeometry(
            QtCore.QRect(2, top_y, max(120, self._container.width() - 4), max(80, self._container.height() - top_y - 4))
        )
        if uview.isVisible():
            uview.raise_()

    def _on_shortcut_mode_toggled(self, checked: bool) -> None:
        if checked and _is_alive(self._unified_view):
            assert self._unified_view is not None
            self._unified_view.hide()
        elif not checked:
            edit = self._get_live_search_edit()
            if edit is not None:
                self._on_search_text_changed(edit.text())

    def _on_search_text_changed(self, text: str) -> None:
        if self._cleaned_up or self._activating or not _is_alive(self._container):
            return
        uview = self._ensure_unified_view()
        if uview is None:
            return
        if not self._hook_mgr.enabled or self._is_shortcut_mode_active():
            self._current_cross_hits = []
            uview.hide()
            return

        query = text.strip()
        if not query:
            self._current_cross_hits = []
            uview.hide()
            uview.reset_navigation_state()
            self._schedule_snapshot()
            return

        pool = self._get_active_snapshot_pool()
        cross_hits = search_cross_language_hits(query, pool, limit=30) if pool else []
        self._current_cross_hits = cross_hits

        if not cross_hits:
            uview.hide()
            uview.reset_navigation_state()
            return

        uview.reset_navigation_state()
        self._rebuild_unified_list()
        self._hook_mgr.log_diag(
            f"[{self._host_kind}] 搜索 {query!r}: cross_hits={[h.item.native_name for h in cross_hits[:5]]}, "
            f"uview_vis={uview.isVisible()}, uview_geom={uview.geometry().getRect()}"
        )
        QtCore.QTimer.singleShot(35, self._rebuild_unified_list_if_active)
        QtCore.QTimer.singleShot(110, self._rebuild_unified_list_if_active)

    def _rebuild_unified_list_if_active(self) -> None:
        if self._cleaned_up or self._activating or not self._current_cross_hits:
            return
        edit = self._get_live_search_edit()
        if edit is None or not edit.text().strip():
            return
        self._rebuild_unified_list()

    def _read_current_native_rows(self) -> List[UnifiedRowItem]:
        view = self._get_live_native_view()
        if view is None:
            return []
        try:
            model = view.model()
        except RuntimeError:
            self._native_view = None
            return []
        if not _is_alive(model):
            return []

        col = _detect_display_column(model, view)
        rows: List[UnifiedRowItem] = []
        max_d = 3 if isinstance(view, QtWidgets.QTreeView) else 0
        for row, col0_idx, idx, name in _iter_model_indices(model, col, max_depth=max_d):
            icon = _extract_icon_from_index(idx)
            if icon.isNull() and col != 0 and col0_idx.isValid():
                icon = _extract_icon_from_index(col0_idx)
            tooltip = str(idx.data(QtCore.Qt.ToolTipRole) or "")
            url = _extract_url_from_index(idx)
            if not url and col != 0 and col0_idx.isValid():
                url = _extract_url_from_index(col0_idx)
            rows.append(
                UnifiedRowItem(
                    native_name=name,
                    secondary_name="",
                    icon=icon,
                    tooltip=tooltip,
                    url=url,
                    native_row=row,
                    is_cross_hit=False,
                )
            )
        return rows

    def _rebuild_unified_list(self) -> None:
        if self._cleaned_up or self._activating or not _is_alive(self._container):
            return
        uview = self._ensure_unified_view()
        if uview is None:
            return
        if not self._current_cross_hits or not self._hook_mgr.enabled or self._is_shortcut_mode_active():
            uview.hide()
            return

        native_rows = self._read_current_native_rows()
        native_by_key = {r.identity_key(): r for r in native_rows}
        native_by_name = {}
        for r in native_rows:
            native_by_name.setdefault(normalize_key(r.native_name), r)

        unified: List[UnifiedRowItem] = []
        added_keys: Set[Tuple[str, str]] = set()

        for hit in self._current_cross_hits:
            snap = hit.item
            matched_native = native_by_key.get((normalize_key(snap.native_name), snap.url))
            if matched_native is None:
                matched_native = native_by_name.get(normalize_key(snap.native_name))
            row_item = UnifiedRowItem(
                native_name=snap.native_name,
                secondary_name=snap.secondary_name,
                icon=snap.icon,
                tooltip=snap.tooltip,
                url=snap.url,
                native_row=matched_native.native_row if matched_native else -1,
                snapshot_item=snap,
                is_cross_hit=True,
            )
            key = row_item.identity_key()
            if key not in added_keys:
                added_keys.add(key)
                unified.append(row_item)

        for n_item in native_rows:
            key = n_item.identity_key()
            if key in added_keys:
                continue
            added_keys.add(key)
            unified.append(n_item)

        self._sync_unified_geometry()
        uview.set_rows(unified)
        uview.show()
        uview.raise_()

    def _stop_poll_timer(self) -> None:
        if _is_alive(self._pending_poll_timer):
            try:
                assert self._pending_poll_timer is not None
                self._pending_poll_timer.stop()
                self._pending_poll_timer.deleteLater()
            except Exception:
                pass
        self._pending_poll_timer = None

    def _is_container_visible(self) -> bool:
        if not _is_alive(self._container):
            return False
        assert self._container is not None
        try:
            return bool(self._container.isVisible())
        except RuntimeError:
            return False

    def _find_exact_index_in_native_model(
        self,
        target_name: str,
        target_url: str = "",
        hint_row: int = -1,
    ) -> Optional[QtCore.QModelIndex]:
        view = self._get_live_native_view()
        if view is None:
            return None
        try:
            model = view.model()
        except RuntimeError:
            self._native_view = None
            return None
        if not _is_alive(model):
            return None

        col = _detect_display_column(model, view)
        target_norm = normalize_key(target_name)

        if 0 <= hint_row < model.rowCount():
            idx = model.index(hint_row, col)
            if idx.isValid() and normalize_key(_extract_name_from_index(idx)) == target_norm:
                return idx

        fallback_exact: Optional[QtCore.QModelIndex] = None
        max_d = 3 if isinstance(view, QtWidgets.QTreeView) else 0
        for _row, col0_idx, idx, disp in _iter_model_indices(model, col, max_depth=max_d):
            if disp == target_name or normalize_key(disp) == target_norm:
                if target_url:
                    url = _extract_url_from_index(idx)
                    if not url and col != 0 and col0_idx.isValid():
                        url = _extract_url_from_index(col0_idx)
                    if url == target_url:
                        return idx
                if fallback_exact is None:
                    fallback_exact = idx
        return fallback_exact

    def _trigger_native_activation(
        self,
        idx: QtCore.QModelIndex,
        display_name: str,
        url: str = "",
    ) -> bool:
        view = self._get_live_native_view()
        edit = self._get_live_search_edit()
        if view is None or edit is None or not _is_alive(self._container):
            return False

        try:
            view.scrollTo(idx, QtWidgets.QAbstractItemView.PositionAtCenter)
            view.setCurrentIndex(idx)
            sel = view.selectionModel()
            if _is_alive(sel):
                sel.setCurrentIndex(
                    idx,
                    QtCore.QItemSelectionModel.ClearAndSelect | QtCore.QItemSelectionModel.Rows,
                )

            QtWidgets.QApplication.processEvents(QtCore.QEventLoop.ExcludeUserInputEvents)
            if not _is_alive(view):
                return self._host_kind != "browser_popup" or not self._is_container_visible()

            rect = view.visualRect(idx)
            viewport = view.viewport()
            if _is_alive(viewport) and rect.isValid() and not rect.isEmpty():
                center = QtCore.QPointF(rect.center())
                global_pos = QtCore.QPointF(viewport.mapToGlobal(rect.center()))
                ev_type_end = (
                    QtCore.QEvent.MouseButtonDblClick
                    if self._host_kind == "shelf_library"
                    else QtCore.QEvent.MouseButtonRelease
                )
                QtWidgets.QApplication.sendEvent(
                    viewport,
                    QtGui.QMouseEvent(
                        QtCore.QEvent.MouseButtonPress,
                        center,
                        global_pos,
                        QtCore.Qt.LeftButton,
                        QtCore.Qt.LeftButton,
                        QtCore.Qt.NoModifier,
                    ),
                )
                QtWidgets.QApplication.sendEvent(
                    viewport,
                    QtGui.QMouseEvent(
                        ev_type_end,
                        center,
                        global_pos,
                        QtCore.Qt.LeftButton,
                        QtCore.Qt.NoButton if ev_type_end == QtCore.QEvent.MouseButtonRelease else QtCore.Qt.LeftButton,
                        QtCore.Qt.NoModifier,
                    ),
                )
                if ev_type_end == QtCore.QEvent.MouseButtonDblClick:
                    QtWidgets.QApplication.sendEvent(
                        viewport,
                        QtGui.QMouseEvent(
                            QtCore.QEvent.MouseButtonRelease,
                            center,
                            global_pos,
                            QtCore.Qt.LeftButton,
                            QtCore.Qt.NoButton,
                            QtCore.Qt.NoModifier,
                        ),
                    )
                    return True

            if self._host_kind == "browser_popup" and not self._is_container_visible():
                self._hook_mgr.log_diag(f"原生激活成功 (ViewportClick): {display_name}")
                return True

            for target_w in (view, edit):
                if (self._host_kind == "browser_popup" and not self._is_container_visible()) or not _is_alive(target_w):
                    break
                QtWidgets.QApplication.sendEvent(
                    target_w,
                    QtGui.QKeyEvent(QtCore.QEvent.KeyPress, QtCore.Qt.Key_Return, QtCore.Qt.NoModifier, "\r"),
                )
                QtWidgets.QApplication.sendEvent(
                    target_w,
                    QtGui.QKeyEvent(QtCore.QEvent.KeyRelease, QtCore.Qt.Key_Return, QtCore.Qt.NoModifier, "\r"),
                )

            if self._host_kind == "browser_popup" and not self._is_container_visible():
                self._hook_mgr.log_diag(f"原生激活成功 (KeyReturn): {display_name}")
                return True

            if self._host_kind == "browser_popup" and url and _is_alive(self._container):
                try:
                    ok = QtCore.QMetaObject.invokeMethod(
                        self._container,
                        "urlSelected",
                        QtCore.Qt.DirectConnection,
                        QtCore.Q_ARG(str, url),
                    )
                    if ok and _is_alive(self._container):
                        self._container.close()
                        self._hook_mgr.log_diag(f"原生激活成功 (urlSelected): {display_name}")
                        return True
                except Exception:
                    pass
        except RuntimeError as exc:
            self._hook_mgr.log_diag(f"激活期间 Qt 对象已销毁: {exc}")

        return self._host_kind == "browser_popup" and not self._is_container_visible()

    def _set_native_search_text(self, text: str) -> None:
        edit = self._get_live_search_edit()
        if edit is None:
            return
        edit.setText(text)
        try:
            edit.textEdited.emit(text)
        except Exception:
            pass

    def _on_unified_row_activated(self, row_item: UnifiedRowItem) -> None:
        if self._cleaned_up or self._activating:
            return
        self._activating = True
        self._stop_poll_timer()
        if _is_alive(self._unified_view):
            assert self._unified_view is not None
            self._unified_view.hide()

        # 首选项快捷键页面：填入原生名称并把完整原生快捷键录入界面交还用户
        if self._host_kind == "shortcuts":
            self._current_cross_hits = []
            self._set_native_search_text(row_item.native_name)
            self._activating = False
            return

        direct_idx = self._find_exact_index_in_native_model(
            row_item.native_name,
            row_item.url,
            hint_row=row_item.native_row,
        )
        if direct_idx is not None and self._trigger_native_activation(
            direct_idx, row_item.native_name, row_item.url
        ):
            self._activating = False
            return

        self._set_native_search_text(row_item.native_name)
        if self._host_kind == "shelf_library":
            # 库面板跨语言双击：等待原生列表过滤到目标行后触发原生双击（或由用户直接从统一列表拖拽）
            self._poll_and_confirm(row_item, attempt=0)
        else:
            self._poll_and_confirm(row_item, attempt=0)

    def _poll_and_confirm(self, row_item: UnifiedRowItem, attempt: int) -> None:
        if self._cleaned_up or not self._is_container_visible():
            self._activating = False
            return

        idx = self._find_exact_index_in_native_model(row_item.native_name, row_item.url)
        if idx is not None and self._trigger_native_activation(
            idx, row_item.native_name, row_item.url
        ):
            self._activating = False
            return

        if attempt == 12:
            self._set_native_search_text("")

        if attempt >= 35:
            if self._host_kind == "browser_popup":
                ok = False
                if row_item.snapshot_item is not None:
                    ok = _create_atomic_node_fallback_via_sd_api(row_item.snapshot_item)
                self._hook_mgr.log_diag(
                    f"原生轮询超时，sd.api 兜底创建 {row_item.native_name}: {'成功' if ok else '失败'}"
                )
                if ok and _is_alive(self._container):
                    assert self._container is not None
                    self._container.close()
            self._activating = False
            return

        self._pending_poll_timer = QtCore.QTimer(self)
        self._pending_poll_timer.setSingleShot(True)
        self._pending_poll_timer.timeout.connect(lambda: self._poll_and_confirm(row_item, attempt + 1))
        self._pending_poll_timer.start(20)

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        if self._cleaned_up:
            return False
        ev_type = event.type()

        if (
            (_is_alive(self._native_view) and watched is self._native_view)
            or (_is_alive(self._container) and watched is self._container)
        ) and ev_type in (QtCore.QEvent.Resize, QtCore.QEvent.Move, QtCore.QEvent.LayoutRequest, QtCore.QEvent.Show):
            if _is_alive(self._unified_view) and self._unified_view.isVisible():
                self._sync_unified_geometry()
            return False

        if self._host_kind == "browser_popup" and _is_alive(self._container) and watched is self._container and ev_type == QtCore.QEvent.Hide:
            self._activating = False
            self._ime_composing = False
            self._current_cross_hits = []
            self._stop_poll_timer()
            if _is_alive(self._unified_view):
                assert self._unified_view is not None
                self._unified_view.hide()
                self._unified_view.reset_navigation_state()
            return False

        if _is_alive(self._search_edit) and watched is self._search_edit:
            if ev_type == QtCore.QEvent.InputMethod:
                im_ev = event  # type: ignore[assignment]
                if hasattr(im_ev, "preeditString"):
                    self._ime_composing = bool(im_ev.preeditString())
                return False

            if ev_type == QtCore.QEvent.KeyPress and _is_alive(self._unified_view) and self._unified_view.isVisible():
                if self._ime_composing:
                    return False
                key_ev = event  # type: ignore[assignment]
                key = key_ev.key()
                if key == QtCore.Qt.Key_Down:
                    self._unified_view.move_selection(1)
                    return True
                if key == QtCore.Qt.Key_Up:
                    self._unified_view.move_selection(-1)
                    return True
                if key == QtCore.Qt.Key_PageDown:
                    self._unified_view.move_selection(10)
                    return True
                if key == QtCore.Qt.Key_PageUp:
                    self._unified_view.move_selection(-10)
                    return True
                if key in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter):
                    item = self._unified_view.current_row_item()
                    if item is not None:
                        self._on_unified_row_activated(item)
                        return True
                if key == QtCore.Qt.Key_Escape:
                    self._unified_view.hide()
                    return False

        return False

    def cleanup(self) -> None:
        if self._cleaned_up:
            return
        self._cleaned_up = True
        self._stop_poll_timer()
        for t in (self._snapshot_timer, self._merge_timer):
            if _is_alive(t):
                try:
                    t.stop()
                except Exception:
                    pass
        for w in (self._container, self._search_edit, self._native_view):
            if _is_alive(w):
                try:
                    w.removeEventFilter(self)  # type: ignore[union-attr]
                except Exception:
                    pass
        if _is_alive(self._search_edit):
            try:
                assert self._search_edit is not None
                self._search_edit.textChanged.disconnect(self._on_search_text_changed)
            except Exception:
                pass
        if _is_alive(self._unified_view):
            try:
                assert self._unified_view is not None
                self._unified_view.hide()
                self._unified_view.deleteLater()
            except Exception:
                pass
        self._container = None
        self._search_edit = None
        self._native_view = None
        self._unified_view = None
        self._connected_model = None
        self._connected_tree_sel = None


class UnifiedResourceHookManager(QtCore.QObject):
    """全局管理所有 ResourceTableWidget 搜索框（弹窗 + 库面板 + 快捷键面板）。"""

    def __init__(self, dictionary: OfficialBilingualDictionary, parent: Optional[QtCore.QObject] = None) -> None:
        super().__init__(parent)
        self._dict = dictionary
        self._enabled: bool = True
        self._controllers: "weakref.WeakKeyDictionary[QtWidgets.QWidget, ResourceTableController]" = (
            weakref.WeakKeyDictionary()
        )
        self._cached_popup_snapshot: List[OfficialSnapshotItem] = []
        self._cached_shelf_snapshot: List[OfficialSnapshotItem] = []
        self._diag_log: Deque[str] = deque(maxlen=300)
        self._debug_log_path: Path = Path(__file__).resolve().parent / "debug.log"
        self._installed: bool = False

        try:
            self._debug_log_path.write_text("", encoding="utf-8")
        except Exception:
            pass

    @property
    def enabled(self) -> bool:
        return self._enabled

    @enabled.setter
    def enabled(self, value: bool) -> None:
        self._enabled = bool(value)
        if not self._enabled:
            for ctrl in list(self._controllers.values()):
                if _is_alive(ctrl._unified_view):
                    ctrl._unified_view.hide()

    def log_diag(self, message: str) -> None:
        ts = datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]
        line = f"[{ts}] {message}"
        self._diag_log.append(line)
        logger.info("[BilingualSearch] %s", message)
        try:
            with self._debug_log_path.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass

    def get_diag_text(self) -> str:
        return "\n".join(self._diag_log)

    def remove_controller(self, ctrl: ResourceTableController) -> None:
        for k, v in list(self._controllers.items()):
            if v is ctrl:
                self._controllers.pop(k, None)

    def update_cached_popup_snapshot(self, items: List[OfficialSnapshotItem]) -> None:
        if items:
            self._cached_popup_snapshot = list(items)

    def get_cached_popup_snapshot(self) -> List[OfficialSnapshotItem]:
        return self._cached_popup_snapshot

    def update_cached_shelf_snapshot(self, items: List[OfficialSnapshotItem]) -> None:
        if len(items) >= len(self._cached_shelf_snapshot):
            self._cached_shelf_snapshot = list(items)

    def get_cached_shelf_snapshot(self) -> List[OfficialSnapshotItem]:
        return self._cached_shelf_snapshot

    def install(self) -> None:
        if self._installed:
            return
        app = QtWidgets.QApplication.instance()
        if app is None:
            return
        app.installEventFilter(self)
        self._installed = True
        self.log_diag("v3.0 已安装全局 ResourceTableWidget 监听器（添加节点弹窗 + 库面板 + 快捷键）。")
        # 立即扫描主界面已打开的停靠库面板 / 窗口
        self.scan_existing_widgets()

    def scan_existing_widgets(self) -> None:
        app = QtWidgets.QApplication.instance()
        if app is None:
            return
        for top in app.topLevelWidgets():
            if _is_alive(top):
                self._scan_subtree(top)
            else:
                self.log_diag("跳过已失效的顶层窗口句柄（将通过 FocusIn/Show 懒挂载库面板）。")

    def _scan_subtree(self, root: QtWidgets.QWidget) -> None:
        for target, host_kind in self._find_targets_in_widget(root):
            self._attach_target(target, host_kind)

    def _attach_target(self, target: QtWidgets.QWidget, host_kind: str) -> None:
        if not _is_alive(target):
            return
        ctrl = self._controllers.get(target)
        if ctrl is None or ctrl._cleaned_up:
            ctrl = ResourceTableController(target, host_kind, self._dict, self)
            self._controllers[target] = ctrl
            ctrl.on_shown_or_attached()
        elif host_kind == "browser_popup":
            ctrl.on_shown_or_attached()

    def _find_host_for_focused_line_edit(self, edit: QtWidgets.QLineEdit) -> Optional[Tuple[QtWidgets.QWidget, str]]:
        """当用户聚焦到任意搜索框时，向上探测其所属的 ResourceTableWidget 或 BrowserWidgetShelf。"""
        if not _is_alive(edit):
            return None
        obj_name = (edit.objectName() or "").lower()
        ph = (edit.placeholderText() or "").lower()
        if "searchbyshortcut" in obj_name:
            return None
        if not (
            "globalsearch" in obj_name
            or any(k in obj_name for k in ("search", "filter"))
            or any(k in ph for k in ("搜索", "search", "filter"))
        ):
            return None

        rtw_node: Optional[QtWidgets.QWidget] = None
        cur: Optional[QtWidgets.QWidget] = edit.parentWidget()
        while _is_alive(cur):
            try:
                cls = cur.metaObject().className()  # type: ignore[union-attr]
            except Exception:
                break
            if "BrowserWidgetShelf" in cls:
                return (cur, "browser_popup")  # type: ignore[return-value]
            if "ResourceTableWidget" in cls and "CustomListView" not in cls:
                rtw_node = cur
            if "Shelf::ComponentWidget" in cls and rtw_node is not None:
                return (rtw_node, "shelf_library")
            if ("ShortcutsSettingsWidget" in cls or "SettingsEditor" in cls) and rtw_node is not None:
                return (rtw_node, "shortcuts")
            cur = cur.parentWidget()  # type: ignore[union-attr]
        if rtw_node is not None:
            return (rtw_node, _detect_host_kind(rtw_node))
        return None

    def _find_targets_in_widget(self, obj: QtCore.QObject) -> List[Tuple[QtWidgets.QWidget, str]]:
        if not isinstance(obj, QtWidgets.QWidget) or not _is_alive(obj):
            return []
        try:
            cls_name = obj.metaObject().className()
        except Exception:
            return []

        results: List[Tuple[QtWidgets.QWidget, str]] = []
        if "BrowserWidgetShelf" in cls_name:
            results.append((obj, "browser_popup"))
            return results

        if "ResourceTableWidget" in cls_name and "CustomListView" not in cls_name:
            results.append((obj, _detect_host_kind(obj)))
            return results

        # 在弹窗、停靠库面板或设置窗口中查找内嵌的 BrowserWidgetShelf / ResourceTableWidget
        is_container_root = (
            isinstance(obj, (QtWidgets.QMenu, QtWidgets.QDialog, QtWidgets.QMainWindow, QtWidgets.QDockWidget))
            or bool(obj.windowFlags() & QtCore.Qt.Popup)
            or any(k in cls_name for k in ("Shelf::ComponentWidget", "ShortcutsSettingsWidget", "SettingsEditor"))
        )
        if is_container_root:
            for child in obj.findChildren(QtWidgets.QWidget):
                if not _is_alive(child):
                    continue
                try:
                    c_name = child.metaObject().className()
                except Exception:
                    continue
                if "BrowserWidgetShelf" in c_name:
                    results.append((child, "browser_popup"))
                elif "ResourceTableWidget" in c_name and "CustomListView" not in c_name:
                    hk = _detect_host_kind(child)
                    # 避免把 BrowserWidgetShelf 里的 ResourceTableWidget 重复注册两次
                    if hk != "browser_popup":
                        results.append((child, hk))
        return results

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        ev_type = event.type()
        if ev_type == QtCore.QEvent.Show:
            for target, host_kind in self._find_targets_in_widget(watched):
                self._attach_target(target, host_kind)
        elif ev_type == QtCore.QEvent.FocusIn and isinstance(watched, QtWidgets.QLineEdit):
            found = self._find_host_for_focused_line_edit(watched)
            if found is not None:
                target, host_kind = found
                if target not in self._controllers or self._controllers[target]._cleaned_up:
                    self._attach_target(target, host_kind)
        return False

    def uninstall(self) -> None:
        if self._installed:
            app = QtWidgets.QApplication.instance()
            if app is not None:
                try:
                    app.removeEventFilter(self)
                except Exception:
                    pass
            self._installed = False
        for ctrl in list(self._controllers.values()):
            try:
                ctrl.cleanup()
            except Exception:
                pass
        self._controllers.clear()
        self.log_diag("已卸载全局 ResourceTableWidget 监听器。")
