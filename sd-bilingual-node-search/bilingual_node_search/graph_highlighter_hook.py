# -*- coding: utf-8 -*-
"""
Substance 3D Designer 节点图工具栏搜索框 (HighlighterToolBar) 双语高亮钩子 (v3.0)

对应 UI：节点图顶部工具栏「搜索文本、节点类型、变量、UID」输入框。
功能：
1. 自动挂载到所有已打开及新建的图形视图 (Compositing / Function / FX-Map)；
2. 输入英文节点名、官方中文名、缩写或拼音（如 blend / gradient / jbys / jyys / ar）时，
   通过官方 sd.api 遍历当前图内所有 SDNode 的 definitionId，匹配出官方双语原子节点；
3. 直接在图形画布 (QGraphicsScene) 上为命中的跨语言节点绘制无遮挡、缩放等宽 (Cosmetic Pen) 的亮蓝高亮框，
   绝不弹出额外悬浮框，也不干扰原生对库节点/变量/UID/注释的高亮；
4. 按 Enter / Shift+Enter 时，通过 SDUIMgr.focusGraphNode 顺次将画布居中聚焦到各个命中节点。
"""

from __future__ import annotations

import logging
import weakref
from typing import TYPE_CHECKING, Callable, List, Optional, Tuple

import shiboken6
from PySide6 import QtCore, QtGui, QtWidgets

from .matcher import score_cross_language_entry
from .official_dict import OfficialBilingualDictionary, normalize_key
from .qt_utils import is_graphics_item_valid as _is_alive_graphics_item
from .qt_utils import is_qt_valid as _is_alive

if TYPE_CHECKING:
    from .library_keywords import LibraryKeywordDictionary
    from .user_config import PluginUserStore

logger = logging.getLogger("bilingual_node_search")

_HIGHLIGHT_PEN = QtGui.QPen(QtGui.QColor("#29a3ff"), 3.0)
_HIGHLIGHT_PEN.setCosmetic(True)
_HIGHLIGHT_BRUSH = QtGui.QBrush(QtGui.QColor(41, 163, 255, 42))


def _find_highlighter_line_edit(graph_widget: QtWidgets.QWidget) -> Optional[QtWidgets.QLineEdit]:
    """在图形视图中定位 HighlighterToolBar 内的搜索输入框。"""
    if not _is_alive(graph_widget):
        return None
    for child in graph_widget.findChildren(QtWidgets.QWidget):
        if not _is_alive(child):
            continue
        cls = child.metaObject().className()
        if "HighlighterToolBar" in cls:
            for ed in child.findChildren(QtWidgets.QLineEdit):
                if _is_alive(ed):
                    return ed

    # 兜底：通过占位提示语识别
    for ed in graph_widget.findChildren(QtWidgets.QLineEdit):
        if not _is_alive(ed):
            continue
        ph = (ed.placeholderText() or "").lower()
        if any(k in ph for k in ("节点类型", "uid", "node type", "搜索文本")):
            return ed
    return None


def _find_main_graphics_view(graph_widget: QtWidgets.QWidget) -> Optional[QtWidgets.QGraphicsView]:
    """定位图形视图的主画布 QGraphicsView（排除缩略图小地图等辅助视图）。"""
    if not _is_alive(graph_widget):
        return None
    views = [v for v in graph_widget.findChildren(QtWidgets.QGraphicsView) if _is_alive(v)]
    if not views:
        return None

    def _rank(v: QtWidgets.QGraphicsView) -> tuple:
        has_scene = int(v.scene() is not None)
        is_vis = int(v.isVisible())
        area = v.width() * v.height()
        return (has_scene, is_vis, area)

    return max(views, key=_rank)


class GraphHighlighterController(QtCore.QObject):
    """管理单个图形视图内的 HighlighterToolBar 双语/拼音画布高亮与回车跳转。"""

    def __init__(
        self,
        graph_view_id: int,
        graph_widget: QtWidgets.QWidget,
        dictionary: OfficialBilingualDictionary,
        hook_manager: "GraphHighlighterHookManager",
        ui_mgr_qt=None,
        ui_mgr_sd=None,
    ) -> None:
        super().__init__(hook_manager)
        self._graph_view_id = graph_view_id
        self._graph_widget: Optional[QtWidgets.QWidget] = graph_widget
        self._dict = dictionary
        self._hook_mgr = hook_manager
        self._ui_mgr_qt = ui_mgr_qt
        self._ui_mgr_sd = ui_mgr_sd

        self._search_edit: Optional[QtWidgets.QLineEdit] = None
        self._connected_edit_ptr: Optional[int] = None
        self._graphics_view: Optional[QtWidgets.QGraphicsView] = None
        self._scene: Optional[QtWidgets.QGraphicsScene] = None
        self._highlight_items: List[QtWidgets.QGraphicsRectItem] = []
        self._matched_nodes: List[Tuple[object, QtCore.QRectF]] = []  # (sd_node, rect)
        self._focus_cursor: int = -1
        self._status_badge: Optional[QtWidgets.QLabel] = None
        self._ime_composing: bool = False
        self._cleaned_up: bool = False

        try:
            graph_widget.destroyed.connect(self._on_graph_widget_destroyed)
        except Exception:
            pass

        self._bind_widgets()
        QtCore.QTimer.singleShot(50, self._bind_widgets)

    def _on_graph_widget_destroyed(self, *_args) -> None:
        if _is_alive(self._status_badge):
            try:
                assert self._status_badge is not None
                self._status_badge.hide()
                self._status_badge.deleteLater()
            except Exception:
                pass
        self._status_badge = None
        self._graph_widget = None
        self.cleanup()
        self._hook_mgr.remove_controller(self)

    def _on_scene_destroyed(self, *_args) -> None:
        self._highlight_items.clear()
        self._scene = None

    def _bind_widgets(self) -> None:
        if self._cleaned_up or not _is_alive(self._graph_widget):
            return
        assert self._graph_widget is not None

        if not _is_alive(self._search_edit):
            ed = _find_highlighter_line_edit(self._graph_widget)
            if ed is not None:
                self._search_edit = ed
                if self._connected_edit_ptr != id(ed):
                    self._connected_edit_ptr = id(ed)
                    ed.installEventFilter(self)
                    for sig_name, sig in (("textChanged", ed.textChanged), ("textEdited", ed.textEdited)):
                        try:
                            sig.connect(self._on_search_text_changed)
                        except Exception as exc:
                            self._hook_mgr.log_diag(f"[graph_highlighter] 连接 {sig_name} 失败: {exc}")
                self._hook_mgr.log_diag(
                    f"[graph_highlighter] 已绑定图形搜索框 (graphViewID={self._graph_view_id}, ph={ed.placeholderText()!r})"
                )

        if not _is_alive(self._graphics_view):
            gv = _find_main_graphics_view(self._graph_widget)
            if gv is not None:
                self._graphics_view = gv
                sc = gv.scene()
                if _is_alive(sc) and sc is not self._scene:
                    self._scene = sc
                    try:
                        sc.destroyed.connect(self._on_scene_destroyed)
                    except Exception:
                        pass

    def _ensure_status_badge(self) -> Optional[QtWidgets.QLabel]:
        if _is_alive(self._status_badge):
            return self._status_badge
        gv = self._graphics_view if _is_alive(self._graphics_view) else None
        if gv is None:
            return None
        badge = QtWidgets.QLabel(gv)
        badge.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents, True)
        badge.setStyleSheet(
            """
            QLabel {
                background-color: rgba(24, 34, 46, 215);
                color: #cfe6ff;
                border: 1px solid rgba(41, 163, 255, 160);
                border-radius: 4px;
                padding: 3px 8px;
                font-size: 11px;
            }
            """
        )
        badge.hide()
        self._status_badge = badge
        return badge

    def _update_status_badge(self, extra_note: str = "") -> None:
        badge = self._ensure_status_badge()
        if badge is None:
            return
        total = len(self._matched_nodes)
        if total <= 0:
            badge.hide()
            return
        cur_txt = f"{self._focus_cursor + 1}/{total}" if self._focus_cursor >= 0 else f"共 {total} 个"
        msg = f"双语命中 {cur_txt}  ·  Enter 跳转  ·  Ctrl+Enter 全选"
        if extra_note:
            msg = f"{msg}  ({extra_note})"
        badge.setText(msg)
        badge.adjustSize()
        gv = self._graphics_view
        if _is_alive(gv):
            assert gv is not None
            x = max(8, gv.width() - badge.width() - 14)
            badge.move(x, 10)
        badge.show()
        badge.raise_()

    def _clear_highlights(self) -> None:
        scene = self._scene if _is_alive(self._scene) else None
        for item in self._highlight_items:
            if not _is_alive_graphics_item(item):
                continue
            try:
                if scene is not None and item.scene() is scene:
                    scene.removeItem(item)
            except Exception:
                pass
        self._highlight_items.clear()
        self._matched_nodes.clear()
        self._focus_cursor = -1
        if _is_alive(self._status_badge):
            assert self._status_badge is not None
            self._status_badge.hide()

    def _resolve_graph_and_bbox_fn(self) -> Tuple[Optional[object], Optional[Callable]]:
        if self._ui_mgr_qt is None or self._ui_mgr_sd is None:
            return None, None
        try:
            graph = self._ui_mgr_qt.getGraphFromGraphViewID(self._graph_view_id)
            if graph is None:
                graph = self._ui_mgr_qt.getCurrentGraph()
            return graph, self._ui_mgr_sd.getGraphNodeBBox
        except Exception:
            return None, None

    def _on_search_text_changed(self, text: str) -> None:
        if self._cleaned_up:
            return
        if not (_is_alive(self._search_edit) and _is_alive(self._graphics_view) and _is_alive(self._scene)):
            self._bind_widgets()
        self._clear_highlights()

        user_store = self._hook_mgr.user_store
        if not self._hook_mgr.enabled or (user_store is not None and not user_store.settings.enable_highlighter_hook):
            return

        query = text.strip()
        if not query:
            return

        graph, get_bbox_fn = self._resolve_graph_and_bbox_fn()
        if graph is None or get_bbox_fn is None:
            return

        if not _is_alive(self._scene):
            gv = self._graphics_view if _is_alive(self._graphics_view) else None
            if gv is not None:
                sc = gv.scene()
                if _is_alive(sc):
                    self._scene = sc

        try:
            nodes = graph.getNodes()
        except Exception:
            return
        if nodes is None:
            return

        cross_hits: List[Tuple[object, QtCore.QRectF]] = []
        native_hits: List[Tuple[object, QtCore.QRectF]] = []
        q_low = normalize_key(query)
        q_tokens = [t for t in q_low.split(" ") if t]
        lib_dict = self._hook_mgr.lib_dict

        for i in range(nodes.getSize()):
            sd_node = nodes.getItem(i)
            if sd_node is None:
                continue
            try:
                defn = sd_node.getDefinition()
            except Exception:
                continue
            if defn is None:
                continue
            def_id = defn.getId() or ""
            label = defn.getLabel() or ""
            entry = self._dict.lookup_by_definition_id(def_id) or self._dict.lookup_by_native_name(label)
            lib_entry = (
                lib_dict.lookup_by_native_name(label)
                if (entry is None and lib_dict is not None)
                else None
            )

            rect = self._get_node_rect(sd_node, get_bbox_fn)
            if rect is None:
                continue

            # 若节点属于官方双语原子节点或内置 .sbs 库节点，支持中文/英文/关键词/别名/拼音匹配
            if entry is not None or lib_entry is not None or (user_store is not None and user_store.settings.enable_custom_aliases):
                sc = score_cross_language_entry(
                    query,
                    entry=entry,
                    native_label="" if entry is not None else label,
                    lib_entry=lib_entry,
                    user_store=user_store,
                )
                if sc > 0.0:
                    cross_hits.append((sd_node, rect))
                    continue

            label_low = normalize_key(label)
            if bool(q_tokens) and all(t in label_low for t in q_tokens):
                native_hits.append((sd_node, rect))

        if not cross_hits:
            return

        scene = self._scene if _is_alive(self._scene) else None
        if scene is not None:
            for sd_node, rect in cross_hits:
                box = QtWidgets.QGraphicsRectItem(rect.adjusted(-6.0, -6.0, 6.0, 6.0))
                box.setPen(_HIGHLIGHT_PEN)
                box.setBrush(_HIGHLIGHT_BRUSH)
                box.setZValue(9999.0)
                box.setAcceptedMouseButtons(QtCore.Qt.NoButton)
                scene.addItem(box)
                self._highlight_items.append(box)

        combined = cross_hits + native_hits
        combined.sort(key=lambda pair: (pair[1].top(), pair[1].left()))
        self._matched_nodes = list(combined)
        self._focus_cursor = -1
        self._update_status_badge()
        self._hook_mgr.log_diag(
            f"[graph_highlighter] 搜索 {query!r}: 高亮 {len(cross_hits)} 个节点 (scene={'ok' if scene is not None else 'none'})"
        )

    def _get_node_rect(self, sd_node: object, get_bbox_fn: Callable) -> Optional[QtCore.QRectF]:
        try:
            bbox = get_bbox_fn(self._graph_view_id, sd_node)
            if bbox is not None and bbox.z > 0 and bbox.w > 0:
                return QtCore.QRectF(float(bbox.x), float(bbox.y), float(bbox.z), float(bbox.w))
        except Exception:
            pass
        try:
            pos = sd_node.getPosition()  # type: ignore[attr-defined]
            return QtCore.QRectF(float(pos.x) - 48.0, float(pos.y) - 48.0, 96.0, 96.0)
        except Exception:
            return None

    def _focus_next_match(self, reverse: bool = False) -> None:
        if not self._matched_nodes or self._ui_mgr_sd is None:
            return
        total = len(self._matched_nodes)
        if self._focus_cursor < 0:
            self._focus_cursor = total - 1 if reverse else 0
        else:
            step = -1 if reverse else 1
            self._focus_cursor = (self._focus_cursor + step) % total
        sd_node = self._matched_nodes[self._focus_cursor][0]
        self._update_status_badge()
        try:
            self._ui_mgr_sd.focusGraphNode(self._graph_view_id, sd_node)
        except Exception as exc:
            self._hook_mgr.log_diag(f"focusGraphNode 调用失败: {exc}")

    def _select_all_matches(self) -> int:
        """通过画布 QGraphicsScene 为全部高亮命中节点设置选中状态，并聚焦首个命中节点。"""
        if not self._matched_nodes:
            return 0
        scene = self._scene if _is_alive(self._scene) else None
        selected_count = 0
        if scene is not None:
            overlay_set = set(id(it) for it in self._highlight_items if _is_alive_graphics_item(it))
            try:
                scene.clearSelection()
            except Exception:
                pass
            for _sd_node, rect in self._matched_nodes:
                probe_rect = rect.adjusted(4.0, 4.0, -4.0, -4.0)
                if probe_rect.width() <= 2.0 or probe_rect.height() <= 2.0:
                    probe_rect = rect
                hit_any = False
                for item in scene.items(probe_rect, QtCore.Qt.IntersectsItemBoundingRect):
                    if not _is_alive_graphics_item(item) or id(item) in overlay_set:
                        continue
                    try:
                        if item.flags() & QtWidgets.QGraphicsItem.ItemIsSelectable:
                            item.setSelected(True)
                            hit_any = True
                    except Exception:
                        continue
                if hit_any:
                    selected_count += 1

        if self._ui_mgr_sd is not None:
            try:
                self._focus_cursor = 0
                self._ui_mgr_sd.focusGraphNode(self._graph_view_id, self._matched_nodes[0][0])
            except Exception:
                pass
        self._update_status_badge(extra_note=f"已选中 {selected_count} 个")
        self._hook_mgr.log_diag(f"[graph_highlighter] Ctrl+Enter 批量选中 {selected_count}/{len(self._matched_nodes)} 个节点")
        return selected_count

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        if self._cleaned_up:
            return False
        if _is_alive(self._search_edit) and watched is self._search_edit:
            ev_type = event.type()
            if ev_type == QtCore.QEvent.InputMethod:
                im_ev = event  # type: ignore[assignment]
                if hasattr(im_ev, "preeditString"):
                    self._ime_composing = bool(im_ev.preeditString())
                return False
            if ev_type == QtCore.QEvent.KeyPress and not self._ime_composing and self._matched_nodes:
                key_ev = event  # type: ignore[assignment]
                key = key_ev.key()
                mods = key_ev.modifiers()
                if key in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter) and (mods & QtCore.Qt.ControlModifier):
                    self._select_all_matches()
                    return True
                if key in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter, QtCore.Qt.Key_F3):
                    reverse = bool(mods & QtCore.Qt.ShiftModifier)
                    self._focus_next_match(reverse=reverse)
                    return True
                if key == QtCore.Qt.Key_Escape:
                    self._clear_highlights()
                    return False
        return False

    def cleanup(self) -> None:
        if self._cleaned_up:
            return
        self._cleaned_up = True
        self._clear_highlights()
        self._matched_nodes.clear()
        self._focus_cursor = -1
        if _is_alive(self._search_edit):
            assert self._search_edit is not None
            try:
                self._search_edit.removeEventFilter(self)
            except Exception:
                pass
            for sig in (self._search_edit.textChanged, self._search_edit.textEdited):
                try:
                    sig.disconnect(self._on_search_text_changed)
                except Exception:
                    pass
        self._connected_edit_ptr = None
        if _is_alive(self._status_badge):
            try:
                assert self._status_badge is not None
                self._status_badge.hide()
                self._status_badge.deleteLater()
            except Exception:
                pass
        self._status_badge = None
        self._graph_widget = None
        self._search_edit = None
        self._graphics_view = None
        self._scene = None
        self._ui_mgr_qt = None
        self._ui_mgr_sd = None


class GraphHighlighterHookManager(QtCore.QObject):
    """全局管理所有打开图形视图中的 HighlighterToolBar 双语高亮控制器。"""

    def __init__(
        self,
        dictionary: OfficialBilingualDictionary,
        lib_dict: Optional["LibraryKeywordDictionary"] = None,
        user_store: Optional["PluginUserStore"] = None,
        log_fn: Optional[Callable[[str], None]] = None,
        parent: Optional[QtCore.QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._dict = dictionary
        self._lib_dict = lib_dict
        self._user_store = user_store
        self._log_fn = log_fn
        self._enabled: bool = True
        self._controllers: "weakref.WeakKeyDictionary[QtWidgets.QWidget, GraphHighlighterController]" = (
            weakref.WeakKeyDictionary()
        )
        self._callback_id: Optional[int] = None
        self._ui_mgr_qt = None
        self._ui_mgr_sd = None

    @property
    def lib_dict(self) -> Optional["LibraryKeywordDictionary"]:
        return self._lib_dict

    @property
    def user_store(self) -> Optional["PluginUserStore"]:
        return self._user_store

    def refresh_active_views(self) -> None:
        for ctrl in list(self._controllers.values()):
            if not ctrl._cleaned_up and _is_alive(ctrl._search_edit):
                assert ctrl._search_edit is not None
                if ctrl._search_edit.text().strip():
                    ctrl._on_search_text_changed(ctrl._search_edit.text())

    @property
    def enabled(self) -> bool:
        return self._enabled

    @enabled.setter
    def enabled(self, value: bool) -> None:
        self._enabled = bool(value)
        if not self._enabled:
            for ctrl in list(self._controllers.values()):
                ctrl._clear_highlights()

    def log_diag(self, message: str) -> None:
        if self._log_fn is not None:
            self._log_fn(message)
        else:
            logger.info("[BilingualSearch] %s", message)

    def remove_controller(self, ctrl: GraphHighlighterController) -> None:
        for k, v in list(self._controllers.items()):
            if v is ctrl:
                self._controllers.pop(k, None)

    def install(self, ui_mgr_qt=None, ui_mgr_sd=None) -> None:
        self._ui_mgr_qt = ui_mgr_qt
        self._ui_mgr_sd = ui_mgr_sd

        if ui_mgr_qt is not None and ui_mgr_sd is not None:
            try:
                count = ui_mgr_sd.getGraphViewIDCount()
                for idx in range(count):
                    gv_id = ui_mgr_sd.getGraphViewIDAt(idx)
                    self.attach_graph_view(gv_id)
            except Exception as exc:
                self.log_diag(f"扫描现有图形视图失败: {exc}")

            try:
                self._callback_id = ui_mgr_qt.registerGraphViewCreatedCallback(self.attach_graph_view)
            except Exception as exc:
                self.log_diag(f"注册 GraphViewCreated 回调失败: {exc}")

    def attach_graph_view(self, graph_view_id: int) -> None:
        if self._ui_mgr_qt is None:
            return
        try:
            widget = self._ui_mgr_qt.getGraphView(graph_view_id)
        except Exception:
            return
        if not _is_alive(widget):
            return
        ctrl = self._controllers.get(widget)
        if ctrl is None or ctrl._cleaned_up:
            ctrl = GraphHighlighterController(
                graph_view_id=graph_view_id,
                graph_widget=widget,
                dictionary=self._dict,
                hook_manager=self,
                ui_mgr_qt=self._ui_mgr_qt,
                ui_mgr_sd=self._ui_mgr_sd,
            )
            self._controllers[widget] = ctrl
        else:
            ctrl._bind_widgets()

    def uninstall(self) -> None:
        if self._callback_id is not None and self._ui_mgr_qt is not None:
            try:
                self._ui_mgr_qt.unregisterCallback(self._callback_id)
            except Exception:
                pass
            self._callback_id = None

        for ctrl in list(self._controllers.values()):
            try:
                ctrl.cleanup()
            except Exception:
                pass
        self._controllers.clear()
