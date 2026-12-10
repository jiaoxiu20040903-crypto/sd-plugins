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
import traceback
import weakref
from collections import deque
from pathlib import Path
from typing import TYPE_CHECKING, Deque, Dict, List, Optional, Set, Tuple

import shiboken6
from PySide6 import QtCore, QtGui, QtWidgets

from .matcher import BilingualHit, OfficialSnapshotItem, search_cross_language_hits
from .official_dict import OfficialBilingualDictionary, normalize_key
from .qt_utils import is_qt_valid as _is_alive
from .unified_view import UnifiedBilingualListView, UnifiedRowItem

if TYPE_CHECKING:
    from .library_keywords import LibraryKeywordDictionary
    from .user_config import PluginUserStore

logger = logging.getLogger("bilingual_node_search")

UNIFIED_VIEW_OBJECT_NAME = "OfficialBilingualUnifiedListView"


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


def _extract_icon_and_url(
    idx: QtCore.QModelIndex,
    col0_idx: QtCore.QModelIndex,
    col: int,
) -> Tuple[QtGui.QIcon, str]:
    """统一提取模型项图标与资源 URL，非第 0 列缺失时自动回退第 0 列。"""
    icon = _extract_icon_from_index(idx)
    if icon.isNull() and col != 0 and col0_idx.isValid():
        icon = _extract_icon_from_index(col0_idx)
    url = _extract_url_from_index(idx)
    if not url and col != 0 and col0_idx.isValid():
        url = _extract_url_from_index(col0_idx)
    return icon, url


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
    if item.entry is None:
        return False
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
        self._connected_edit_ptrs: Set[int] = set()
        self._connected_btn_ptr: Optional[int] = None
        self._logged_widget_tree: bool = False

        # 按目录路径隔离快照（对库面板尤为重要：保证搜“纹理生成器”时不会漏出“混合”）
        self._snapshots_by_folder: Dict[str, List[OfficialSnapshotItem]] = {}
        self._popup_graph_hint: Optional[str] = None
        self._merged_lib_pool_cache: Optional[Tuple[int, int, Optional[str], List[OfficialSnapshotItem]]] = None
        self._known_mime_formats: List[str] = []
        self._current_cross_hits: List[BilingualHit] = []
        self._last_processed_text: Optional[str] = None
        self._last_rendered_signature: Optional[Tuple[Tuple[str, str, bool, int], ...]] = None
        self._ime_composing: bool = False
        self._activating: bool = False
        self._cleaned_up: bool = False
        self._invisible_ticks: int = 0
        self._logged_first_watch: bool = False
        self._container_recovered_logged: bool = False
        self._wired_container_ptrs: Set[int] = set()

        self._pending_poll_timer: Optional[QtCore.QTimer] = None
        self._snapshot_timer = QtCore.QTimer(self)
        self._snapshot_timer.setSingleShot(True)
        self._snapshot_timer.timeout.connect(self._capture_snapshot)

        self._merge_timer = QtCore.QTimer(self)
        self._merge_timer.setSingleShot(True)
        self._merge_timer.timeout.connect(self._rebuild_unified_list)

        self._popup_watch_timer: Optional[QtCore.QTimer] = None
        if host_kind == "browser_popup":
            self._popup_watch_timer = QtCore.QTimer(self)
            self._popup_watch_timer.setInterval(80)
            self._popup_watch_timer.timeout.connect(self._sync_from_live_edit_if_needed)

        self._wire_container_lifecycle(container_widget)

    def _wire_container_lifecycle(self, container: QtWidgets.QWidget) -> None:
        try:
            ptr = int(shiboken6.getCppPointer(container)[0])
        except Exception:
            ptr = id(container)
        if ptr in self._wired_container_ptrs:
            return
        self._wired_container_ptrs.add(ptr)
        try:
            container.destroyed.connect(self._on_container_destroyed)
            container.installEventFilter(self)
        except Exception as exc:
            self._hook_mgr.log_diag(f"绑定容器生命周期失败 [{self._host_kind}]: {exc}")

    def _get_live_container(self) -> Optional[QtWidgets.QWidget]:
        """返回存活的宿主容器；若 shiboken6 提前失效旧包装句柄，则从活跃子控件热恢复。"""
        if self._cleaned_up:
            return None
        if _is_alive(self._container):
            return self._container

        seed: Optional[QtWidgets.QWidget] = None
        if _is_alive(self._search_edit):
            seed = self._search_edit
        elif _is_alive(self._native_view):
            seed = self._native_view
        elif _is_alive(self._unified_view):
            seed = self._unified_view
        if seed is None:
            return None

        shelf_cand: Optional[QtWidgets.QWidget] = None
        rtw_cand: Optional[QtWidgets.QWidget] = None
        cur: Optional[QtWidgets.QWidget] = seed.parentWidget()
        while _is_alive(cur):
            try:
                cls = cur.metaObject().className()  # type: ignore[union-attr]
            except Exception:
                break
            if "BrowserWidgetShelf" in cls:
                shelf_cand = cur
                break
            if "ResourceTableWidget" in cls and "CustomListView" not in cls:
                rtw_cand = cur
            if "Shelf::ComponentWidget" in cls or "MainWindow" in cls:
                break
            cur = cur.parentWidget()  # type: ignore[union-attr]

        recovered: Optional[QtWidgets.QWidget] = None
        if self._host_kind == "browser_popup":
            if _is_alive(shelf_cand):
                recovered = shelf_cand
            elif _is_alive(rtw_cand):
                recovered = rtw_cand
        else:
            if _is_alive(rtw_cand):
                recovered = rtw_cand
            elif _is_alive(shelf_cand):
                recovered = shelf_cand

        if not _is_alive(recovered):
            fallback = seed.parentWidget()
            if _is_alive(fallback):
                recovered = fallback
        if not _is_alive(recovered):
            return None

        assert recovered is not None
        self._container = recovered
        self._wire_container_lifecycle(recovered)
        self._hook_mgr.register_controller_alias(recovered, self)
        if not self._container_recovered_logged:
            self._container_recovered_logged = True
            try:
                rcls = recovered.metaObject().className()
            except Exception:
                rcls = type(recovered).__name__
            self._hook_mgr.log_diag(
                f"[{self._host_kind}] 原宿主 Python 句柄在 shiboken6 失效，已从活跃子控件热恢复容器: {rcls}"
            )
        return self._container

    def _on_container_destroyed(self, *_args) -> None:
        if self._cleaned_up:
            return
        self._hook_mgr.log_diag(f"宿主销毁 [{self._host_kind}]，清理控制器")
        self._container = None
        self.cleanup()
        self._hook_mgr.remove_controller(self)

    def _log_widget_tree_once(self) -> None:
        container = self._get_live_container()
        if self._logged_widget_tree or container is None:
            return
        self._logged_widget_tree = True
        edits = [
            f"{e.metaObject().className()}({e.objectName()!r}, ph={e.placeholderText()!r})"
            for e in container.findChildren(QtWidgets.QLineEdit)
            if _is_alive(e)
        ]
        views = [
            f"{v.metaObject().className()}({v.objectName()!r}, vis={v.isVisible()}, rows={v.model().rowCount() if v.model() else -1})"
            for v in container.findChildren(QtWidgets.QAbstractItemView)
            if _is_alive(v) and v.objectName() != UNIFIED_VIEW_OBJECT_NAME
        ]
        self._hook_mgr.log_diag(
            f"挂载 [{self._host_kind}] {container.metaObject().className()}: edits=[{', '.join(edits)}], views=[{', '.join(views)}]"
        )

    def _get_live_search_edit(self) -> Optional[QtWidgets.QLineEdit]:
        if _is_alive(self._search_edit):
            return self._search_edit
        self._search_edit = None
        container = self._get_live_container()
        if container is None:
            return None

        edits = [e for e in container.findChildren(QtWidgets.QLineEdit) if _is_alive(e)]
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
            try:
                c_ptr = int(shiboken6.getCppPointer(chosen)[0])
            except Exception:
                c_ptr = id(chosen)
            if c_ptr not in self._connected_edit_ptrs:
                self._connected_edit_ptrs.add(c_ptr)
                chosen.installEventFilter(self)
                for sig_name, sig in (("textChanged", chosen.textChanged), ("textEdited", chosen.textEdited)):
                    try:
                        sig.connect(self._on_search_text_changed)
                    except Exception as exc:
                        self._hook_mgr.log_diag(f"连接 {sig_name} 失败: {exc}")
        return self._search_edit

    def _get_live_native_view(self) -> Optional[QtWidgets.QAbstractItemView]:
        if _is_alive(self._native_view):
            try:
                if self._native_view.isVisible() or not self._is_container_visible():
                    return self._native_view
            except RuntimeError:
                self._native_view = None
        else:
            self._native_view = None

        container = self._get_live_container()
        if container is None:
            return None

        all_views: List[QtWidgets.QAbstractItemView] = []
        for v in container.findChildren(QtWidgets.QAbstractItemView):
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
        if self._host_kind != "shelf_library":
            return
        container = self._get_live_container()
        if container is None or _is_alive(self._explorer_tree):
            return

        cur: Optional[QtWidgets.QWidget] = container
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
                    except Exception as exc:
                        self._hook_mgr.log_diag(f"连接目录树 selectionChanged 失败: {exc}")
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
            QtCore.QTimer.singleShot(40, self._refresh_search_after_folder_change)

    def _refresh_search_after_folder_change(self) -> None:
        if self._cleaned_up or self._activating:
            return
        edit = self._get_live_search_edit()
        if edit is not None:
            self._on_search_text_changed(edit.text())

    def _bind_shortcut_button(self) -> None:
        container = self._get_live_container()
        if container is None or _is_alive(self._shortcut_btn):
            return
        self._shortcut_btn = None
        for btn in container.findChildren(QtWidgets.QAbstractButton):
            if _is_shortcut_toggle_button(btn):
                self._shortcut_btn = btn
                b_ptr = id(btn)
                if self._connected_btn_ptr != b_ptr:
                    self._connected_btn_ptr = b_ptr
                    try:
                        btn.toggled.connect(self._on_shortcut_mode_toggled)
                    except Exception as exc:
                        self._hook_mgr.log_diag(f"连接快捷键按钮 toggled 失败: {exc}")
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
                            if self._hook_mgr.user_store is not None:
                                self._hook_mgr.user_store.record_usage(row_item.native_name)
                            return md
                except Exception:
                    pass

        # 2. 跨语言原子节点：回放空搜索快照时保存的原生 MIME 数据
        if row_item.snapshot_item is not None and row_item.snapshot_item.mime_payload:
            if self._hook_mgr.user_store is not None:
                self._hook_mgr.user_store.record_usage(row_item.native_name)
            return _build_mime_data_from_payload(row_item.snapshot_item.mime_payload)
        return None

    def _ensure_unified_view(self) -> Optional[UnifiedBilingualListView]:
        if _is_alive(self._unified_view):
            return self._unified_view
        self._unified_view = None
        container = self._get_live_container()
        if container is None:
            return None

        is_shelf = self._host_kind == "shelf_library"
        self._unified_view = UnifiedBilingualListView(
            container,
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
        except Exception as exc:
            self._hook_mgr.log_diag(f"连接模型信号失败: {exc}")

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
        if self._cleaned_up or self._get_live_container() is None:
            return
        self._activating = False
        self._ime_composing = False
        self._invisible_ticks = 0
        self._logged_first_watch = False
        if self._host_kind == "browser_popup":
            self._current_cross_hits = []
            self._last_processed_text = None
            if _is_alive(self._unified_view):
                assert self._unified_view is not None
                self._last_rendered_signature = None
                self._unified_view.hide()
                self._unified_view.reset_navigation_state()
        self._stop_poll_timer()

        self._get_live_search_edit()
        self._bind_shortcut_button()
        self._bind_shelf_explorer_tree()
        self._ensure_unified_view()
        if _is_alive(self._popup_watch_timer):
            assert self._popup_watch_timer is not None
            self._popup_watch_timer.start()

        QtCore.QTimer.singleShot(0, self._on_after_shown)
        QtCore.QTimer.singleShot(60, self._capture_snapshot)
        QtCore.QTimer.singleShot(200, self._capture_snapshot)

    def _on_after_shown(self) -> None:
        if self._cleaned_up or self._get_live_container() is None:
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
        try:
            if self._cleaned_up or self._activating or self._get_live_container() is None:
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
        except Exception:
            self._hook_mgr.log_diag(
                f"[{self._host_kind}] _capture_snapshot 前置异常:\n{traceback.format_exc()}"
            )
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
        if self._host_kind == "browser_popup":
            self._popup_graph_hint = graph_hint
        capture_mime = self._host_kind == "shelf_library"

        lib_dict = self._hook_mgr.lib_dict
        official_items: List[OfficialSnapshotItem] = []
        atomic_cnt = 0
        lib_cnt = 0
        for row, col0_idx, idx, name in raw_rows:
            entry = self._dict.lookup_by_native_name(name, graph_type_hint=graph_hint)
            lib_entry = lib_dict.lookup_by_native_name(name) if (entry is None and lib_dict is not None) else None
            if entry is None and lib_entry is None:
                continue
            if entry is not None:
                atomic_cnt += 1
            else:
                lib_cnt += 1
            icon, url = _extract_icon_and_url(idx, col0_idx, col)
            tooltip = str(idx.data(QtCore.Qt.ToolTipRole) or "")
            mime_payload = _clone_mime_payload(model, idx) if capture_mime else {}
            for fmt in mime_payload:
                if fmt not in self._known_mime_formats:
                    self._known_mime_formats.append(fmt)

            official_items.append(
                OfficialSnapshotItem(
                    native_name=name,
                    entry=entry,
                    lib_entry=lib_entry,
                    icon=icon,
                    tooltip=tooltip,
                    url=url,
                    source_row=row,
                    mime_payload=mime_payload,
                )
            )

        folder_key = self._get_folder_key()
        self._snapshots_by_folder[folder_key] = official_items
        self._merged_lib_pool_cache = None
        if self._host_kind == "browser_popup" and official_items:
            self._hook_mgr.update_cached_popup_snapshot(official_items)
        elif self._host_kind == "shelf_library" and official_items:
            self._hook_mgr.update_cached_shelf_snapshot(official_items)

        self._hook_mgr.log_diag(
            f"[{self._host_kind}] 快照目录={folder_key!r}: 总 {row_count} 项, 原子 {atomic_cnt} / 库关键词 {lib_cnt}"
            + (f" (含MIME={len(self._known_mime_formats)}种格式)" if capture_mime else "")
        )

    def _merge_builtin_library_entries(
        self,
        base_pool: List[OfficialSnapshotItem],
        hint_key: Optional[str],
    ) -> List[OfficialSnapshotItem]:
        """将未出现在首屏缩略快照中的内置 506 个 .sbs 库节点合入检索池，确保倒角/Bevel 等可随时搜出。"""
        lib_dict = self._hook_mgr.lib_dict
        if lib_dict is None:
            return base_pool
        cache = self._merged_lib_pool_cache
        if cache is not None and cache[0] == id(base_pool) and cache[1] == len(base_pool) and cache[2] == hint_key:
            return cache[3]

        existing_norms = {normalize_key(x.native_name) for x in base_pool}
        merged = list(base_pool)
        for le in lib_dict.entries:
            if le.en_norm not in existing_norms:
                existing_norms.add(le.en_norm)
                merged.append(OfficialSnapshotItem(native_name=le.en_name, lib_entry=le))
        self._merged_lib_pool_cache = (id(base_pool), len(base_pool), hint_key, merged)
        return merged

    def _get_active_snapshot_pool(self) -> List[OfficialSnapshotItem]:
        folder_key = self._get_folder_key()
        if self._host_kind == "shelf_library":
            low = folder_key.lower()
            is_root = folder_key == "__shelf_root__" or low in ("库", "library")
            if folder_key in self._snapshots_by_folder:
                base = self._snapshots_by_folder[folder_key]
                return self._merge_builtin_library_entries(base, folder_key) if is_root else base

            # 若用户直接带着搜索词切进「原子节点 / FxMap 节点 / 函数节点」或尚未做过空搜索快照的「库」根目录
            global_pool = self._hook_mgr.get_cached_shelf_snapshot()
            if not global_pool:
                # 使用官方原子词典 + 内置 .sbs 关键词索引构造兜底候选池，确保无需先清空搜索框也能在库/原子目录搜到节点
                global_pool = [
                    OfficialSnapshotItem(native_name=e.zh_name, entry=e)
                    for e in self._dict.entries
                ]
            if any(k in low for k in ("原子", "atomic")):
                return [x for x in global_pool if x.entry is not None and x.entry.graph_type == "Compositing"]
            if any(k in low for k in ("fxmap", "fx-map")):
                return [x for x in global_pool if x.entry is not None and x.entry.graph_type == "FX-Map"]
            if any(k in low for k in ("函数", "function")):
                return [x for x in global_pool if x.entry is not None and x.entry.graph_type == "Function"]
            if is_root:
                return self._merge_builtin_library_entries(global_pool, folder_key)
            return []

        if self._host_kind == "browser_popup":
            base_popup = self._snapshots_by_folder.get(folder_key) or self._hook_mgr.get_cached_popup_snapshot()
            if self._popup_graph_hint in (None, "Compositing"):
                return self._merge_builtin_library_entries(base_popup, self._popup_graph_hint)
            return base_popup

        if folder_key in self._snapshots_by_folder:
            return self._snapshots_by_folder[folder_key]
        return self._hook_mgr.get_cached_popup_snapshot()

    def _is_shortcut_mode_active(self) -> bool:
        if not _is_alive(self._shortcut_btn):
            self._shortcut_btn = None
            return False
        assert self._shortcut_btn is not None
        return bool(self._shortcut_btn.isChecked())

    def _sync_unified_geometry(self) -> None:
        container = self._get_live_container()
        if container is None:
            return
        uview = self._ensure_unified_view()
        if uview is None:
            return

        coord_parent = uview.parentWidget()
        if not _is_alive(coord_parent):
            try:
                uview.setParent(container)
                coord_parent = container
            except RuntimeError:
                self._unified_view = None
                uview = self._ensure_unified_view()
                if uview is None:
                    return
                coord_parent = container
        assert coord_parent is not None

        nview = self._get_live_native_view()
        if nview is not None:
            try:
                uview.sync_layout_from(nview)
                top_left = nview.mapTo(coord_parent, QtCore.QPoint(0, 0))
                rect = QtCore.QRect(top_left, nview.size())
                if rect.width() > 20 and rect.height() > 20:
                    uview.setGeometry(rect)
                    if uview.isVisible():
                        uview.raise_()
                    return
            except RuntimeError:
                self._native_view = None

        edit = self._get_live_search_edit()
        top_y = (edit.mapTo(coord_parent, QtCore.QPoint(0, edit.height())).y() + 4) if edit else 32
        uview.setGeometry(
            QtCore.QRect(2, top_y, max(120, coord_parent.width() - 4), max(80, coord_parent.height() - top_y - 4))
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

    def _sync_from_live_edit_if_needed(self) -> None:
        try:
            if self._cleaned_up or self._activating or self._get_live_container() is None:
                return
            if self._host_kind == "browser_popup" and not self._is_container_visible():
                self._invisible_ticks += 1
                if self._invisible_ticks >= 6 and _is_alive(self._popup_watch_timer):
                    assert self._popup_watch_timer is not None
                    self._popup_watch_timer.stop()
                    self._hook_mgr.log_diag("[browser_popup] 连续不可见，停止 watch 定时器")
                return
            self._invisible_ticks = 0
            edit = self._get_live_search_edit()
            if edit is None:
                # 若原先缓存的 QLineEdit 已被替换为新实例，允许重新搜寻
                self._search_edit = None
                self._connected_edit_ptrs.clear()
                edit = self._get_live_search_edit()
                if edit is None:
                    return
            txt = edit.text()
            if not self._logged_first_watch and self._host_kind == "browser_popup":
                self._logged_first_watch = True
                self._hook_mgr.log_diag(
                    f"[browser_popup] watch_timer 首次检查: vis={self._is_container_visible()}, "
                    f"edit={edit.objectName()!r}, text={txt!r}, last={self._last_processed_text!r}"
                )
            if txt != self._last_processed_text:
                self._on_search_text_changed(txt)
        except Exception:
            self._hook_mgr.log_diag(
                f"[{self._host_kind}] _sync_from_live_edit_if_needed 异常:\n{traceback.format_exc()}"
            )

    def _on_search_text_changed(self, text: str) -> None:
        try:
            self._last_processed_text = text
            stripped = text.strip()
            live_container = self._get_live_container()
            if self._cleaned_up or self._activating or live_container is None:
                if stripped and not self._activating:
                    self._hook_mgr.log_diag(
                        f"[{self._host_kind}] _on_search_text_changed({stripped!r}) 早退: "
                        f"cleaned={self._cleaned_up}, activating={self._activating}, "
                        f"raw_alive={_is_alive(self._container)}, live_container={live_container is not None}"
                    )
                return
            uview = self._ensure_unified_view()
            if uview is None:
                if stripped:
                    self._hook_mgr.log_diag(f"[{self._host_kind}] 搜索 {stripped!r} 早退: uview is None")
                return
            user_store = self._hook_mgr.user_store
            shelf_disabled = (
                self._host_kind == "shelf_library"
                and user_store is not None
                and not user_store.settings.enable_shelf_hook
            )
            if not self._hook_mgr.enabled or shelf_disabled or self._is_shortcut_mode_active():
                self._current_cross_hits = []
                self._last_rendered_signature = None
                uview.hide()
                if stripped:
                    self._hook_mgr.log_diag(
                        f"[{self._host_kind}] 搜索 {stripped!r} 已跳过: enabled={self._hook_mgr.enabled}, "
                        f"shelf_disabled={shelf_disabled}, shortcut_mode={self._is_shortcut_mode_active()}"
                    )
                return

            query = stripped
            if not query:
                self._current_cross_hits = []
                self._last_rendered_signature = None
                uview.hide()
                uview.reset_navigation_state()
                self._schedule_snapshot()
                return

            pool = self._get_active_snapshot_pool()
            cross_hits = (
                search_cross_language_hits(query, pool, limit=30, user_store=user_store)
                if pool
                else []
            )
            self._current_cross_hits = cross_hits

            if not cross_hits:
                self._last_rendered_signature = None
                uview.hide()
                uview.reset_navigation_state()
                self._hook_mgr.log_diag(
                    f"[{self._host_kind}] 搜索 {query!r}: 候选池={len(pool)} 项, 无跨语言命中 (走原生过滤)"
                )
                return

            uview.reset_navigation_state()
            self._rebuild_unified_list()
            self._hook_mgr.log_diag(
                f"[{self._host_kind}] 搜索 {query!r}: cross_hits={[h.item.native_name for h in cross_hits[:5]]}, "
                f"uview_vis={uview.isVisible()}, uview_geom={uview.geometry().getRect()}"
            )
            QtCore.QTimer.singleShot(35, self._rebuild_unified_list_if_active)
            QtCore.QTimer.singleShot(110, self._rebuild_unified_list_if_active)
        except Exception:
            self._hook_mgr.log_diag(
                f"[{self._host_kind}] _on_search_text_changed({text!r}) 异常:\n{traceback.format_exc()}"
            )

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
            icon, url = _extract_icon_and_url(idx, col0_idx, col)
            tooltip = str(idx.data(QtCore.Qt.ToolTipRole) or "")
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
        if self._cleaned_up or self._activating or self._get_live_container() is None:
            return
        uview = self._ensure_unified_view()
        if uview is None:
            return
        if not self._current_cross_hits or not self._hook_mgr.enabled or self._is_shortcut_mode_active():
            self._last_rendered_signature = None
            uview.hide()
            return

        native_rows = self._read_current_native_rows()
        native_by_key = {r.identity_key(): r for r in native_rows}
        native_by_name = {}
        for r in native_rows:
            native_by_name.setdefault(normalize_key(r.native_name), r)

        unified: List[UnifiedRowItem] = []
        added_keys: Set[Tuple[str, str]] = set()

        user_store = self._hook_mgr.user_store
        show_sec = user_store.settings.show_secondary_label if user_store is not None else True

        for hit in self._current_cross_hits:
            snap = hit.item
            matched_native = native_by_key.get((normalize_key(snap.native_name), snap.url))
            if matched_native is None:
                matched_native = native_by_name.get(normalize_key(snap.native_name))
            row_item = UnifiedRowItem(
                native_name=snap.native_name,
                secondary_name=snap.secondary_name if show_sec else "",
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

        sig = tuple((r.native_name, r.url, r.is_cross_hit, r.native_row) for r in unified)
        self._sync_unified_geometry()
        if sig != self._last_rendered_signature:
            self._last_rendered_signature = sig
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
        container = self._get_live_container()
        if container is None:
            return False
        try:
            return bool(container.isVisible())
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
        container = self._get_live_container()
        if view is None or edit is None or container is None:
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

            if self._host_kind == "browser_popup" and url:
                container = self._get_live_container()
                if container is not None:
                    win = container.window()
                    targets = [container] + ([win] if _is_alive(win) and win is not container else [])
                    for inv_target in targets:
                        try:
                            ok = QtCore.QMetaObject.invokeMethod(
                                inv_target,
                                "urlSelected",
                                QtCore.Qt.DirectConnection,
                                QtCore.Q_ARG(str, url),
                            )
                            if ok:
                                if _is_alive(inv_target):
                                    inv_target.close()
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
        if self._hook_mgr.user_store is not None:
            canon = row_item.snapshot_item.canonical_en_name if row_item.snapshot_item else ""
            self._hook_mgr.user_store.record_usage(row_item.native_name, canon)
        if _is_alive(self._unified_view):
            assert self._unified_view is not None
            self._last_rendered_signature = None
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
            # 仅原子节点清空搜索框可露出全量默认列表；内置 .sbs 库节点（如 Bevel）需保留英文名以便异步加载命中
            is_lib_only = (
                row_item.snapshot_item is not None
                and row_item.snapshot_item.entry is None
                and row_item.snapshot_item.lib_entry is not None
            )
            if not is_lib_only:
                self._set_native_search_text("")

        if attempt >= 35:
            if self._host_kind == "browser_popup":
                ok = False
                if row_item.snapshot_item is not None:
                    ok = _create_atomic_node_fallback_via_sd_api(row_item.snapshot_item)
                self._hook_mgr.log_diag(
                    f"原生轮询超时，sd.api 兜底创建 {row_item.native_name}: {'成功' if ok else '失败'}"
                )
                if ok:
                    container = self._get_live_container()
                    if container is not None:
                        win = container.window()
                        target_close = win if _is_alive(win) else container
                        target_close.close()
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
            self._hook_mgr.log_diag("[browser_popup] 收到 QEvent.Hide")
            self._activating = False
            self._ime_composing = False
            self._current_cross_hits = []
            self._last_processed_text = None
            self._stop_poll_timer()
            if _is_alive(self._popup_watch_timer):
                assert self._popup_watch_timer is not None
                self._popup_watch_timer.stop()
            if _is_alive(self._unified_view):
                assert self._unified_view is not None
                self._last_rendered_signature = None
                self._unified_view.hide()
                self._unified_view.reset_navigation_state()
            return False

        if _is_alive(self._search_edit) and watched is self._search_edit:
            if ev_type == QtCore.QEvent.InputMethod:
                im_ev = event  # type: ignore[assignment]
                if hasattr(im_ev, "preeditString"):
                    self._ime_composing = bool(im_ev.preeditString())
                QtCore.QTimer.singleShot(10, self._sync_from_live_edit_if_needed)
                return False

            if ev_type == QtCore.QEvent.KeyRelease:
                QtCore.QTimer.singleShot(5, self._sync_from_live_edit_if_needed)
                return False

            if ev_type == QtCore.QEvent.KeyPress:
                QtCore.QTimer.singleShot(15, self._sync_from_live_edit_if_needed)
                if _is_alive(self._unified_view) and self._unified_view.isVisible():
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
                        self._last_rendered_signature = None
                        self._unified_view.hide()
                        return False

        return False

    def cleanup(self) -> None:
        if self._cleaned_up:
            return
        self._cleaned_up = True
        self._stop_poll_timer()
        for t in (self._snapshot_timer, self._merge_timer, self._popup_watch_timer):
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
            assert self._search_edit is not None
            for sig in (self._search_edit.textChanged, self._search_edit.textEdited):
                try:
                    sig.disconnect(self._on_search_text_changed)
                except Exception:
                    pass
        self._connected_edit_ptrs.clear()
        self._merged_lib_pool_cache = None
        self._connected_btn_ptr = None
        self._last_processed_text = None
        if _is_alive(self._shortcut_btn):
            try:
                assert self._shortcut_btn is not None
                self._shortcut_btn.toggled.disconnect(self._on_shortcut_mode_toggled)
            except Exception:
                pass
        if _is_alive(self._connected_tree_sel):
            try:
                assert self._connected_tree_sel is not None
                self._connected_tree_sel.selectionChanged.disconnect(self._on_shelf_folder_changed)
            except Exception:
                pass
        if _is_alive(self._connected_model):
            assert self._connected_model is not None
            for sig, slot in (
                (self._connected_model.modelReset, self._on_native_model_reset),
                (self._connected_model.layoutChanged, self._on_native_model_reset),
                (self._connected_model.rowsInserted, self._on_native_model_changed),
                (self._connected_model.rowsRemoved, self._on_native_model_changed),
            ):
                try:
                    sig.disconnect(slot)
                except Exception:
                    pass
        if _is_alive(self._unified_view):
            try:
                assert self._unified_view is not None
                self._unified_view.hide()
                self._unified_view.deleteLater()
            except Exception:
                pass
        self._snapshots_by_folder.clear()
        self._current_cross_hits.clear()
        self._last_rendered_signature = None
        self._container = None
        self._search_edit = None
        self._native_view = None
        self._shortcut_btn = None
        self._explorer_tree = None
        self._unified_view = None
        self._connected_model = None
        self._connected_tree_sel = None


class UnifiedResourceHookManager(QtCore.QObject):
    """全局管理所有 ResourceTableWidget 搜索框（弹窗 + 库面板 + 快捷键面板）。"""

    def __init__(
        self,
        dictionary: OfficialBilingualDictionary,
        lib_dict: Optional["LibraryKeywordDictionary"] = None,
        user_store: Optional["PluginUserStore"] = None,
        parent: Optional[QtCore.QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._dict = dictionary
        self._lib_dict = lib_dict
        self._user_store = user_store
        self._enabled: bool = True
        self._controllers: "weakref.WeakKeyDictionary[QtWidgets.QWidget, ResourceTableController]" = (
            weakref.WeakKeyDictionary()
        )
        self._controllers_by_ptr: Dict[int, ResourceTableController] = {}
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
    def lib_dict(self) -> Optional["LibraryKeywordDictionary"]:
        return self._lib_dict

    @property
    def user_store(self) -> Optional["PluginUserStore"]:
        return self._user_store

    def register_controller_alias(self, target: QtWidgets.QWidget, ctrl: ResourceTableController) -> None:
        if not _is_alive(target):
            return
        self._controllers[target] = ctrl
        try:
            ptr = int(shiboken6.getCppPointer(target)[0])
        except Exception:
            ptr = id(target)
        self._controllers_by_ptr[ptr] = ctrl

    def refresh_active_views(self) -> None:
        """设置页保存后即时刷新当前已打开面板的搜索结果与显示选项。"""
        for ctrl in list(set(self._controllers_by_ptr.values())):
            if not ctrl._cleaned_up:
                ed = ctrl._get_live_search_edit()
                if ed is not None and ed.text().strip():
                    ctrl._last_rendered_signature = None
                    ctrl._on_search_text_changed(ed.text())

    def inspect_widget_under_cursor(self) -> str:
        """抓取当前鼠标所在控件及其从内到外的完整 Qt 层级树，用于实机排查停靠面板类名。"""
        pos = QtGui.QCursor.pos()
        w = QtWidgets.QApplication.widgetAt(pos)
        if not _is_alive(w):
            return f"鼠标坐标 ({pos.x()}, {pos.y()}) 处未命中 Qt 控件（可能位于非本应用窗口）。"
        lines: List[str] = [f"=== 控件探针快照 @ ({pos.x()}, {pos.y()}) ==="]
        cur: Optional[QtWidgets.QWidget] = w
        depth = 0
        while _is_alive(cur) and depth < 16:
            assert cur is not None
            try:
                cls = cur.metaObject().className()
            except Exception:
                cls = "<unknown>"
            extra = ""
            if isinstance(cur, QtWidgets.QLineEdit):
                extra = f" text={cur.text()!r} ph={cur.placeholderText()!r}"
            elif isinstance(cur, QtWidgets.QAbstractItemView):
                m = cur.model()
                extra = f" rows={m.rowCount() if _is_alive(m) else -1}"
            lines.append(
                f"  [{depth}] {cls} | objName={cur.objectName()!r} | vis={cur.isVisible()} | size={cur.width()}x{cur.height()}{extra}"
            )
            cur = cur.parentWidget()
            depth += 1
        snap = "\n".join(lines)
        self.log_diag(snap)
        return snap

    @property
    def enabled(self) -> bool:
        return self._enabled

    @enabled.setter
    def enabled(self, value: bool) -> None:
        self._enabled = bool(value)
        if not self._enabled:
            for ctrl in list(set(self._controllers_by_ptr.values())):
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
        for ptr, v in list(self._controllers_by_ptr.items()):
            if v is ctrl:
                self._controllers_by_ptr.pop(ptr, None)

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
        self.log_diag("v3.1.0 已安装全局 ResourceTableWidget 监听器（添加节点弹窗 + 库面板 + 快捷键）。")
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
        try:
            ptr = int(shiboken6.getCppPointer(target)[0])
        except Exception:
            ptr = id(target)
        ctrl = self._controllers_by_ptr.get(ptr) or self._controllers.get(target)
        if ctrl is None or ctrl._cleaned_up:
            ctrl = ResourceTableController(target, host_kind, self._dict, self)
            self._controllers[target] = ctrl
            self._controllers_by_ptr[ptr] = ctrl
            ctrl.on_shown_or_attached()
        elif host_kind == "browser_popup":
            self._controllers[target] = ctrl
            self._controllers_by_ptr[ptr] = ctrl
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
        try:
            ev_type = event.type()
            if ev_type == QtCore.QEvent.Show:
                for target, host_kind in self._find_targets_in_widget(watched):
                    self._attach_target(target, host_kind)
            elif ev_type in (QtCore.QEvent.FocusIn, QtCore.QEvent.KeyRelease) and isinstance(watched, QtWidgets.QLineEdit):
                found = self._find_host_for_focused_line_edit(watched)
                if found is not None:
                    target, host_kind = found
                    try:
                        ptr = int(shiboken6.getCppPointer(target)[0])
                    except Exception:
                        ptr = id(target)
                    ctrl = self._controllers_by_ptr.get(ptr) or self._controllers.get(target)
                    if ctrl is None or ctrl._cleaned_up:
                        self._attach_target(target, host_kind)
                    else:
                        if not _is_alive(ctrl._container) and _is_alive(target):
                            ctrl._container = target
                            ctrl._wire_container_lifecycle(target)
                            self.register_controller_alias(target, ctrl)
                        try:
                            w_ptr = int(shiboken6.getCppPointer(watched)[0])
                        except Exception:
                            w_ptr = id(watched)
                        try:
                            e_ptr = int(shiboken6.getCppPointer(ctrl._search_edit)[0]) if _is_alive(ctrl._search_edit) else -1
                        except Exception:
                            e_ptr = id(ctrl._search_edit) if ctrl._search_edit is not None else -1
                        if w_ptr != e_ptr:
                            ctrl._search_edit = watched
                            ctrl._get_live_search_edit()
                        else:
                            ctrl._search_edit = watched
                        ctrl._sync_from_live_edit_if_needed()
        except Exception:
            self.log_diag(f"[HookManager] eventFilter 异常:\n{traceback.format_exc()}")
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
        for ctrl in list(self._controllers_by_ptr.values()):
            try:
                ctrl.cleanup()
            except Exception:
                pass
        self._controllers.clear()
        self._controllers_by_ptr.clear()
        self.log_diag("已卸载全局 ResourceTableWidget 监听器。")
