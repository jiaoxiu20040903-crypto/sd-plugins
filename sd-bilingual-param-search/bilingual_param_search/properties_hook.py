# -*- coding: utf-8 -*-
"""
Substance 3D Designer 14.1.0 原生属性面板（Properties）顶部常态置顶双语搜索钩子
机制：
1. 自动发现主窗口及浮动窗口内的 Pfx::Editor::Components::Properties::ComponentWidget；
2. 在其主布局第 0 位（滚动区域上方）固定插入中文双语搜索栏，滚动参数列表时始终置顶不跟随滚动；
3. 实时解析 Alg::Gui::WidgetGroup / PropertyWidgetContainer / PropertyWidget 层级，按中英双语、同义词与乱序词汇过滤；
4. 严格保护 Designer 原生条件隐藏（visibleIf）属性：仅记录并恢复被本插件隐藏/自动展开的控件；
5. 卸载插件（uninitializeSDPlugin）时自动恢复所有参数可见性并移除搜索栏。
"""

from __future__ import annotations

import logging
import os
import time
import traceback
import weakref
from typing import Dict, List, Optional, Set, Tuple

import shiboken6
from PySide6 import QtCore, QtGui, QtWidgets

from .param_matcher import match_parameter_label

logger = logging.getLogger("bilingual_param_search")
_DIAG_LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bilingual_param_search.log")
_BASE_SCROLL_MARGINS: Dict[int, QtCore.QMargins] = {}


def _setup_runtime_logger() -> None:
    logger.setLevel(logging.INFO)
    if not any(type(h).__name__ == "SDRuntimeLogHandler" or "RuntimeLog" in type(h).__name__ for h in logger.handlers):
        try:
            import sd  # type: ignore

            ctx = sd.getContext()
            if hasattr(ctx, "createRuntimeLogHandler"):
                logger.addHandler(ctx.createRuntimeLogHandler())
        except Exception:
            pass


def _diag_log(msg: str) -> None:
    """将详细诊断日志同时写入本地文件并刷新，确保实机行为完全可追踪。"""
    try:
        if os.path.exists(_DIAG_LOG_PATH) and os.path.getsize(_DIAG_LOG_PATH) > 131072:
            with open(_DIAG_LOG_PATH, "r", encoding="utf-8", errors="ignore") as f:
                tail = f.readlines()[-400:]
            with open(_DIAG_LOG_PATH, "w", encoding="utf-8") as f:
                f.writelines(tail)
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        with open(_DIAG_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"[{ts}] {msg}\n")
            f.flush()
    except Exception:
        pass


_setup_runtime_logger()

CLASS_PROPERTIES_COMPONENT = "Pfx::Editor::Components::Properties::ComponentWidget"
CLASS_WIDGET_GROUP = "Alg::Gui::WidgetGroup"
CLASS_WIDGET_GROUP_TOOLBAR = "Alg::Gui::WidgetGroupToolBar"
CLASS_PROPERTY_WIDGET = "Pfx::Editor::Components::Properties::PropertyWidget"
CLASS_PROPERTY_CONTAINER = "Pfx::Editor::Components::Properties::PropertyWidgetContainer"
CLASS_BASE_EDITOR = "Pfx::Editor::Components::Properties::BaseEditor"
MINIMIZE_BTN_OBJECT_NAME = "WidgetGroupMinimizeButton"
SEARCH_BAR_OBJECT_NAME = "jiaoxiu_bilingual_param_search_bar"
_PROP_HIDDEN_BY_US = "_jiaoxiu_hidden_by_us"
_PROP_AUTO_EXPANDED = "_jiaoxiu_auto_expanded"


def _is_alive(obj: Optional[QtCore.QObject]) -> bool:
    if obj is None:
        return False
    try:
        return bool(shiboken6.isValid(obj))
    except Exception:
        return False


def _cpp_class_name(widget: QtCore.QObject) -> str:
    try:
        return str(widget.metaObject().className())
    except Exception:
        return ""


def _is_class_or_match(widget: QtCore.QObject, expected_cpp_cls: str, prop_tag: str = "") -> bool:
    cls_name = _cpp_class_name(widget)
    if cls_name == expected_cpp_cls:
        return True
    # 兼容离线 Mock 控件通过 dynamic property 模拟 Designer C++ 类名
    if prop_tag:
        try:
            if widget.property("sd_mock_class") == expected_cpp_cls:
                return True
        except Exception:
            pass
    return False


def _extract_group_title(group_widget: QtWidgets.QWidget) -> Tuple[str, Optional[QtWidgets.QWidget], Optional[QtWidgets.QToolButton]]:
    """提取 WidgetGroup 标题、可折叠内容体和折叠按钮。"""
    toolbar: Optional[QtWidgets.QWidget] = None
    non_toolbar_children: List[QtWidgets.QWidget] = []
    min_btn: Optional[QtWidgets.QToolButton] = None
    title = ""

    for child in group_widget.findChildren(QtWidgets.QWidget, options=QtCore.Qt.FindDirectChildrenOnly):
        if not _is_alive(child):
            continue
        if _is_class_or_match(child, CLASS_WIDGET_GROUP_TOOLBAR, "toolbar"):
            toolbar = child
        else:
            non_toolbar_children.append(child)

    body: Optional[QtWidgets.QWidget] = None
    for cand in non_toolbar_children:
        if cand.layout() is not None or cand.findChildren(QtWidgets.QWidget):
            body = cand
            break
    if body is None and non_toolbar_children:
        body = non_toolbar_children[0]

    if toolbar is not None:
        for lbl in toolbar.findChildren(QtWidgets.QLabel, options=QtCore.Qt.FindDirectChildrenOnly):
            if _is_alive(lbl) and lbl.text().strip():
                title = lbl.text().strip()
                break
        if not title:
            for lbl in toolbar.findChildren(QtWidgets.QLabel):
                if _is_alive(lbl) and lbl.text().strip():
                    title = lbl.text().strip()
                    break
        btn = toolbar.findChild(QtWidgets.QToolButton, MINIMIZE_BTN_OBJECT_NAME)
        if _is_alive(btn):
            min_btn = btn

    return title, body, min_btn


def _extract_property_label(pw_widget: QtWidgets.QWidget) -> str:
    """提取 PropertyWidget 自身展示的参数名标签。"""
    for lbl in pw_widget.findChildren(QtWidgets.QLabel, options=QtCore.Qt.FindDirectChildrenOnly):
        if _is_alive(lbl) and lbl.text().strip():
            return lbl.text().strip()

    # 若标签包在中间容器 widget 内，排除右侧 BaseEditor / 嵌套 PropertyWidget 后取首个 QLabel
    for lbl in pw_widget.findChildren(QtWidgets.QLabel):
        if not _is_alive(lbl):
            continue
        txt = lbl.text().strip()
        if not txt:
            continue
        cur = lbl.parentWidget()
        skip = False
        while cur is not None and cur is not pw_widget:
            if (
                _is_class_or_match(cur, CLASS_PROPERTY_WIDGET)
                or _is_class_or_match(cur, CLASS_PROPERTY_CONTAINER)
                or _is_class_or_match(cur, CLASS_BASE_EDITOR)
            ):
                skip = True
                break
            cur = cur.parentWidget()
        if not skip:
            return txt
    return ""


class _PinnedParamSearchBar(QtWidgets.QWidget):
    """固定置顶在属性面板顶部的双语参数搜索条。"""

    queryChanged = QtCore.Signal(str)

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName(SEARCH_BAR_OBJECT_NAME)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)

        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(6, 5, 6, 5)
        layout.setSpacing(6)

        self.search_edit = QtWidgets.QLineEdit(self)
        self.search_edit.setPlaceholderText("搜索参数（中/英/拼音，如：随机缩放 / scale）")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMinimumHeight(24)
        self.search_edit.setStyleSheet(
            "QLineEdit {"
            "  background-color: #1f1f1f;"
            "  color: #e6e6e6;"
            "  border: 1px solid #444444;"
            "  border-radius: 3px;"
            "  padding: 2px 6px;"
            "  font-size: 12px;"
            "}"
            "QLineEdit:focus {"
            "  border: 1px solid #3a8ee6;"
            "}"
        )
        self.search_edit.textChanged.connect(self.queryChanged.emit)
        layout.addWidget(self.search_edit, 1)

        self.count_label = QtWidgets.QLabel("", self)
        self.count_label.setStyleSheet("color: #98a6b8; font-size: 11px;")
        self.count_label.setVisible(False)
        layout.addWidget(self.count_label)

        self.setStyleSheet(
            f"QWidget#{SEARCH_BAR_OBJECT_NAME} {{"
            "  background-color: #2c2c2c;"
            "  border-bottom: 1px solid #1e1e1e;"
            "}"
        )

    def set_match_stats(self, matched: int, total: int, has_query: bool) -> None:
        if not has_query:
            self.count_label.setVisible(False)
            self.count_label.setText("")
            return
        self.count_label.setVisible(True)
        if matched == 0 and total > 0:
            self.count_label.setStyleSheet("color: #e68a6a; font-size: 11px;")
        else:
            self.count_label.setStyleSheet("color: #8fd19e; font-size: 11px;")
        self.count_label.setText(f"{matched}/{total}")


class _AttachedPropertiesPanel(QtCore.QObject):
    """绑定单个 Properties ComponentWidget，负责置顶栏保活、树变化监听与过滤执行。"""

    BAR_HEIGHT = 34

    def __init__(self, component: QtWidgets.QWidget, cpp_ptr: int = 0, parent: Optional[QtCore.QObject] = None) -> None:
        super().__init__(parent)
        self._ptr = cpp_ptr or (int(shiboken6.getCppPointer(component)[0]) if _is_alive(component) else 0)
        self.component: Optional[QtWidgets.QWidget] = component
        comp_before_bar = _is_alive(self.component)
        # 先以 parent=None 构造再挂入，避免部分 Designer C++ 包装对象作 parent 触发 RuntimeError
        self.bar = _PinnedParamSearchBar(None)
        self.bar.queryChanged.connect(self._on_query_changed)
        comp_after_bar = _is_alive(self.component)
        if not comp_after_bar and self._ptr:
            try:
                self.component = shiboken6.wrapInstance(self._ptr, QtWidgets.QWidget)
            except Exception:
                pass
        self._diag_state = (
            f"before_bar={comp_before_bar}, after_bar={comp_after_bar}, "
            f"rewrapped={_is_alive(self.component)}, bar={_is_alive(self.bar)}"
        )
        _diag_log(f"__init__ ptr={hex(self._ptr)}: {self._diag_state}; {self._describe_component()}")

        self._observed_objects: "weakref.WeakSet[QtCore.QObject]" = weakref.WeakSet()
        self._cleaned_up = False
        self._is_filtering = False
        self._logged_rebind = False
        self._pin_mode: str = ""
        self._pin_host: Optional[QtWidgets.QWidget] = None
        self._dock_host: Optional[QtWidgets.QWidget] = None
        self._orig_scroll_margins: Optional[QtCore.QMargins] = None
        self._orig_comp_margins: Optional[QtCore.QMargins] = None

        self._debounce_timer = QtCore.QTimer(self)
        self._debounce_timer.setSingleShot(True)
        self._debounce_timer.setInterval(45)
        self._debounce_timer.timeout.connect(self.apply_filter)

        ok, detail = self._ensure_bar_pinned()
        if not ok:
            if _is_alive(self.bar):
                self.bar.deleteLater()
            raise RuntimeError(detail or "未能将搜索栏挂入属性面板布局")
        logger.info("已挂载属性面板搜索栏: %s", detail)
        _diag_log(f"ATTACH_OK ptr={hex(self._ptr)}: {detail}")
        self._setup_event_watchers()

    def _describe_component(self) -> str:
        if not _is_alive(self.component):
            return "comp=DEAD"
        c = self.component
        assert c is not None
        lay = c.layout()
        lay_desc = f"{_cpp_class_name(lay)}(dir={lay.direction()})" if isinstance(lay, QtWidgets.QBoxLayout) else (_cpp_class_name(lay) if lay is not None else "None")
        parents: List[str] = []
        p = c.parentWidget()
        depth = 0
        while _is_alive(p) and depth < 4:
            p_lay = p.layout()
            parents.append(f"{_cpp_class_name(p)}[{p.objectName()!r},vis={p.isVisible()},lay={_cpp_class_name(p_lay) if p_lay else None}]")
            p = p.parentWidget()
            depth += 1
        sas = [
            f"{_cpp_class_name(sa)}(vis={sa.isVisible()},sz={sa.width()}x{sa.height()},parent={_cpp_class_name(sa.parentWidget()) if sa.parentWidget() else None})"
            for sa in c.findChildren(QtWidgets.QAbstractScrollArea)
            if _is_alive(sa)
        ]
        direct_kids = [
            f"{_cpp_class_name(k)}(vis={k.isVisible()},sz={k.width()}x{k.height()})"
            for k in c.findChildren(QtWidgets.QWidget, options=QtCore.Qt.FindDirectChildrenOnly)
            if _is_alive(k)
        ][:8]
        return (
            f"vis={c.isVisible()}, sz={c.width()}x{c.height()}, lay={lay_desc}, "
            f"parents={' -> '.join(parents)}, sas={sas}, direct_kids={direct_kids}"
        )

    def _watch_object(self, obj: Optional[QtCore.QObject]) -> None:
        if self._cleaned_up or not _is_alive(obj):
            return
        if obj is self.bar or (isinstance(obj, QtWidgets.QWidget) and _is_alive(self.bar) and self.bar.isAncestorOf(obj)):
            return
        if obj not in self._observed_objects:
            try:
                obj.installEventFilter(self)
                self._observed_objects.add(obj)
            except Exception:
                pass

    def _setup_event_watchers(self) -> None:
        if self._cleaned_up:
            return
        if _is_alive(self._dock_host):
            self._watch_object(self._dock_host)
        if _is_alive(self._pin_host):
            self._watch_object(self._pin_host)
            if isinstance(self._pin_host, QtWidgets.QAbstractScrollArea):
                vp = self._pin_host.viewport()
                self._watch_object(vp)
                if isinstance(self._pin_host, QtWidgets.QScrollArea):
                    self._install_watchers_recursively(self._pin_host.widget())
                return
        if _is_alive(self.component) and self._pin_mode not in ("dock_scroll_overlay", "dock_comp_overlay"):
            self._install_watchers_recursively(self.component)

    def _install_watchers_recursively(self, root: Optional[QtCore.QObject]) -> None:
        if self._cleaned_up or not _is_alive(root):
            return
        assert root is not None
        if root is self.bar or (isinstance(root, QtWidgets.QWidget) and _is_alive(self.bar) and self.bar.isAncestorOf(root)):
            return
        self._watch_object(root)
        for child in root.children():
            if _is_alive(child) and isinstance(child, QtWidgets.QWidget):
                self._install_watchers_recursively(child)

    def _ensure_live_component(self) -> bool:
        """确保 self.component 持有有效的 Shiboken 包装对象；若已失效则按 C++ 指针即时恢复。"""
        if _is_alive(self.component):
            return True
        if not self._ptr:
            return False
        try:
            cand = shiboken6.wrapInstance(self._ptr, QtWidgets.QWidget)
            if _is_alive(cand):
                self.rebind_wrappers(cand)
                return _is_alive(self.component)
        except Exception:
            pass
        app = QtWidgets.QApplication.instance()
        if app is not None:
            for tl in app.topLevelWidgets():
                if not _is_alive(tl):
                    continue
                for w in [tl] + list(tl.findChildren(QtWidgets.QWidget)):
                    if not _is_alive(w):
                        continue
                    try:
                        if int(shiboken6.getCppPointer(w)[0]) == self._ptr:
                            self.rebind_wrappers(w)
                            return _is_alive(self.component)
                    except Exception:
                        continue
        return False

    def rebind_wrappers(self, live_component: QtWidgets.QWidget) -> None:
        """当 Shiboken 包装对象失效但底层 C++ 面板仍存活时，无损刷新包装引用而不重建搜索栏。"""
        if self._cleaned_up or not _is_alive(live_component):
            return
        self.component = live_component
        if self._pin_mode in ("dock_scroll_overlay", "scroll_viewport_margin", "scroll_overlay_sibling"):
            sa = self._find_main_scroll_area()
            if _is_alive(sa):
                self._pin_host = sa
        elif self._pin_mode in ("comp_contents_margin", "dock_comp_overlay", "box_layout"):
            self._pin_host = live_component
        dock_host = live_component.parentWidget()
        if _is_alive(dock_host) and self._pin_mode in ("dock_scroll_overlay", "dock_comp_overlay"):
            self._dock_host = dock_host
        self._setup_event_watchers()

    def ensure_pinned(self) -> None:
        if self._cleaned_up or not _is_alive(self.component) or not _is_alive(self.bar):
            return
        self._ensure_bar_pinned()
        if self._pin_mode == "dock_scroll_overlay" and isinstance(self._pin_host, QtWidgets.QScrollArea):
            w = self._pin_host.widget()
            if _is_alive(w):
                self._install_watchers_recursively(w)

    def _resolve_base_scroll_margins(self, sa: QtWidgets.QAbstractScrollArea) -> QtCore.QMargins:
        """幂等地获取并记录滚动区的原始 viewportMargins，绝不重复叠加 BAR_HEIGHT。"""
        sa_ptr = int(shiboken6.getCppPointer(sa)[0])
        if sa_ptr in _BASE_SCROLL_MARGINS:
            return QtCore.QMargins(_BASE_SCROLL_MARGINS[sa_ptr])
        cur = sa.viewportMargins()
        saved_top = sa.property("_jiaoxiu_orig_top_margin")
        if saved_top is not None:
            try:
                base_top = int(saved_top)
            except Exception:
                base_top = cur.top()
        elif cur.top() >= self.BAR_HEIGHT * 2 and cur.top() % self.BAR_HEIGHT == 0:
            # 自愈：清理之前因重复挂载而累加出来的多层 34px 顶部留白
            base_top = 0
        else:
            base_top = cur.top()
        base = QtCore.QMargins(cur.left(), base_top, cur.right(), cur.bottom())
        try:
            sa.setProperty("_jiaoxiu_orig_top_margin", base_top)
        except Exception:
            pass
        _BASE_SCROLL_MARGINS[sa_ptr] = QtCore.QMargins(base)
        return base

    def _sync_overlay_bar_geometry(self) -> None:
        if not _is_alive(self._pin_host) or not _is_alive(self.bar) or not _is_alive(self.component):
            return
        assert self._pin_host is not None and self.component is not None
        w = max(100, self._pin_host.width())
        if self._pin_mode in ("scroll_overlay_sibling", "dock_scroll_overlay", "dock_comp_overlay"):
            parent_w = self.bar.parentWidget()
            if _is_alive(parent_w):
                assert parent_w is not None
                pos = self._pin_host.mapTo(parent_w, QtCore.QPoint(0, 0))
                self.bar.setGeometry(pos.x(), pos.y(), w, self.BAR_HEIGHT)
                self.bar.setVisible(self.component.isVisible() and self._pin_host.isVisible())
                self.bar.raise_()
                return
        self.bar.setGeometry(0, 0, w, self.BAR_HEIGHT)
        self.bar.setVisible(self.component.isVisible())
        self.bar.raise_()

    def _find_main_scroll_area(self) -> Optional[QtWidgets.QAbstractScrollArea]:
        if not _is_alive(self.component):
            return None
        assert self.component is not None
        direct_qsa = [
            sa
            for sa in self.component.findChildren(QtWidgets.QScrollArea, options=QtCore.Qt.FindDirectChildrenOnly)
            if _is_alive(sa)
        ]
        if direct_qsa:
            return max(direct_qsa, key=lambda x: max(1, x.width()) * max(1, x.height()))
        all_qsa = [sa for sa in self.component.findChildren(QtWidgets.QScrollArea) if _is_alive(sa)]
        if all_qsa:
            return max(all_qsa, key=lambda x: max(1, x.width()) * max(1, x.height()))
        # 仅当没有 QScrollArea 时才回退到直接子 QAbstractScrollArea（排除 QComboBoxListView / QTextBrowser）
        direct_asa = [
            sa
            for sa in self.component.findChildren(QtWidgets.QAbstractScrollArea, options=QtCore.Qt.FindDirectChildrenOnly)
            if _is_alive(sa)
        ]
        if direct_asa:
            return max(direct_asa, key=lambda x: max(1, x.width()) * max(1, x.height()))
        return None

    def _ensure_bar_pinned(self) -> Tuple[bool, str]:
        if not _is_alive(self.component) or not _is_alive(self.bar):
            diag = getattr(self, "_diag_state", "")
            return False, f"组件或搜索栏已失效 ({diag})"
        assert self.component is not None
        try:
            main_sa = self._find_main_scroll_area()
            dock_host = self.component.parentWidget() if _is_alive(self.component.parentWidget()) else None

            # 模式 1（Designer 14.1 首选）：在主 QScrollArea 顶部预留 viewportMargins，将搜索栏挂在外层 DockWidget 上对齐置顶
            # 既不修改 ComponentWidget 内部结构/触发其子控件事件，也不会在切换节点重建子控件时被误删
            if main_sa is not None and _is_alive(dock_host):
                assert dock_host is not None
                om = self._resolve_base_scroll_margins(main_sa)
                self._orig_scroll_margins = om
                target_top = om.top() + self.BAR_HEIGHT
                if main_sa.viewportMargins().top() != target_top:
                    main_sa.setViewportMargins(om.left(), target_top, om.right(), om.bottom())
                if self.bar.parentWidget() is not dock_host:
                    self.bar.setParent(dock_host)
                if not _is_alive(self.bar):
                    _diag_log(f"BAR_DIED_IN_DOCK_HOST ptr={hex(self._ptr)}, dock={_cpp_class_name(dock_host)}")
                    win_host = self.component.window()
                    if _is_alive(win_host) and win_host is not dock_host and win_host is not self.component:
                        self.bar = _PinnedParamSearchBar(win_host)
                        self.bar.queryChanged.connect(self._on_query_changed)
                        dock_host = win_host
                    else:
                        return False, f"mode=dock_scroll_overlay setParent({ _cpp_class_name(dock_host) }) 后搜索栏失效"
                self._pin_mode = "dock_scroll_overlay"
                self._pin_host = main_sa
                self._dock_host = dock_host
                self._sync_overlay_bar_geometry()
                return True, f"mode=dock_scroll_overlay, sa={_cpp_class_name(main_sa)}, host={_cpp_class_name(dock_host)}"

            # 模式 2：无外层 DockWidget 时的独立 QBoxLayout 属性面板（常见于独立测试窗口）
            layout = self.component.layout()
            if isinstance(layout, QtWidgets.QBoxLayout) and layout.direction() in (
                QtWidgets.QBoxLayout.TopToBottom,
                QtWidgets.QBoxLayout.BottomToTop,
            ):
                idx = layout.indexOf(self.bar)
                if idx != 0:
                    if idx > 0:
                        layout.removeWidget(self.bar)
                    layout.insertWidget(0, self.bar)
                self._pin_mode = "box_layout"
                self._pin_host = self.component
                if not _is_alive(self.bar):
                    _diag_log(f"BAR_DIED_IN_MODE1A ptr={hex(self._ptr)}")
                    return False, "mode=box_layout 后搜索栏失效"
                self.bar.show()
                return True, f"mode=box_layout, layout={_cpp_class_name(layout)}"

            # 模式 3：无外层 DockWidget 但存在 QScrollArea -> 直接作为滚动区顶部视口外覆盖层
            if main_sa is not None:
                om = self._resolve_base_scroll_margins(main_sa)
                self._orig_scroll_margins = om
                target_top = om.top() + self.BAR_HEIGHT
                if main_sa.viewportMargins().top() != target_top:
                    main_sa.setViewportMargins(om.left(), target_top, om.right(), om.bottom())
                if self.bar.parentWidget() is not main_sa:
                    self.bar.setParent(main_sa)
                if not _is_alive(self.bar):
                    _diag_log(f"BAR_DIED_IN_MODE2_SETPARENT ptr={hex(self._ptr)}, sa={_cpp_class_name(main_sa)}")
                    return False, f"mode=scroll_viewport_margin setParent(sa) 后搜索栏失效 ({_cpp_class_name(main_sa)})"
                self._pin_mode = "scroll_viewport_margin"
                self._pin_host = main_sa
                self._sync_overlay_bar_geometry()
                return True, f"mode=scroll_viewport_margin, sa={_cpp_class_name(main_sa)}"

            # 模式 4：无滚动区且非空组件时，预留顶部边距并覆盖置顶
            if not self.component.findChildren(QtWidgets.QWidget) and layout is None:
                return False, "属性面板尚未填充子控件，等待后续扫描"
            if self._orig_comp_margins is None:
                self._orig_comp_margins = self.component.contentsMargins()
            cm = self._orig_comp_margins
            if self.component.contentsMargins().top() < cm.top() + self.BAR_HEIGHT:
                self.component.setContentsMargins(cm.left(), cm.top() + self.BAR_HEIGHT, cm.right(), cm.bottom())
            host_w = dock_host if _is_alive(dock_host) else self.component
            assert host_w is not None
            if self.bar.parentWidget() is not host_w:
                self.bar.setParent(host_w)
            if not _is_alive(self.bar):
                _diag_log(f"BAR_DIED_IN_MODE3 ptr={hex(self._ptr)}")
                return False, "mode=comp_contents_margin setParent 后搜索栏失效"
            self._pin_mode = "dock_comp_overlay" if host_w is dock_host else "comp_contents_margin"
            self._pin_host = self.component
            self._dock_host = dock_host if host_w is dock_host else None
            self._sync_overlay_bar_geometry()
            lay_cls = _cpp_class_name(layout) if layout is not None else "None"
            return True, f"mode={self._pin_mode}, orig_layout={lay_cls}"
        except RuntimeError as exc:
            tb = traceback.format_exc()
            _diag_log(f"PIN_RUNTIME_ERROR ptr={hex(self._ptr)}: {exc}\n{tb}")
            return False, f"RuntimeError: {exc}"
        except Exception as exc:
            tb = traceback.format_exc()
            _diag_log(f"PIN_EXC ptr={hex(self._ptr)}: {type(exc).__name__}: {exc}\n{tb}")
            return False, f"{type(exc).__name__}: {exc}"

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        if self._cleaned_up or not _is_alive(self.bar) or not _is_alive(self.bar.search_edit):
            return False
        ev_type = event.type()
        if ev_type in (QtCore.QEvent.Resize, QtCore.QEvent.Show, QtCore.QEvent.Hide, QtCore.QEvent.Move, QtCore.QEvent.LayoutRequest):
            if watched is self._pin_host or watched is self._dock_host or watched is self.component:
                if self._pin_mode in ("scroll_viewport_margin", "comp_contents_margin", "scroll_overlay_sibling", "dock_scroll_overlay", "dock_comp_overlay"):
                    self._sync_overlay_bar_geometry()
        if not self._is_filtering and ev_type in (QtCore.QEvent.ChildAdded, QtCore.QEvent.ChildRemoved):
            if ev_type == QtCore.QEvent.ChildAdded and hasattr(event, "child"):
                child = event.child()  # type: ignore[attr-defined]
                if _is_alive(child) and isinstance(child, QtWidgets.QWidget):
                    if child is not self.bar and not self.bar.isAncestorOf(child):
                        # 仅当事件来自滚动区内容区或非 dock_overlay 模式时递归挂监听，避免把事件过滤器挂到外层 DockWidget 其余子项
                        if watched is not self._dock_host:
                            self._install_watchers_recursively(child)
            try:
                if _is_alive(self.bar) and _is_alive(self.bar.search_edit) and self.bar.search_edit.text().strip():
                    self._debounce_timer.start()
            except RuntimeError:
                return False
        return False

    def _on_query_changed(self, _text: str) -> None:
        self.apply_filter()

    def _is_marked_hidden_by_us(self, widget: QtWidgets.QWidget) -> bool:
        try:
            return bool(widget.property(_PROP_HIDDEN_BY_US))
        except Exception:
            return False

    def _set_hidden_by_us(self, widget: QtWidgets.QWidget, hide: bool) -> None:
        if not _is_alive(widget):
            return
        if hide:
            if not widget.isHidden():
                try:
                    widget.setProperty(_PROP_HIDDEN_BY_US, True)
                except Exception:
                    pass
                widget.setVisible(False)
        else:
            if self._is_marked_hidden_by_us(widget):
                try:
                    widget.setProperty(_PROP_HIDDEN_BY_US, None)
                except Exception:
                    pass
                widget.setVisible(True)

    def _restore_all(self) -> None:
        if not self._ensure_live_component():
            return
        assert self.component is not None
        all_widgets = list(self.component.findChildren(QtWidgets.QWidget))
        for w in all_widgets:
            if not _is_alive(w):
                continue
            try:
                if bool(w.property(_PROP_AUTO_EXPANDED)):
                    w.setProperty(_PROP_AUTO_EXPANDED, None)
                    _, body, min_btn = _extract_group_title(w)
                    if body is not None and min_btn is not None and not body.isHidden():
                        try:
                            min_btn.click()
                        except Exception:
                            pass
            except Exception:
                pass
        for w in all_widgets:
            if not _is_alive(w):
                continue
            if self._is_marked_hidden_by_us(w):
                try:
                    w.setProperty(_PROP_HIDDEN_BY_US, None)
                except Exception:
                    pass
                w.setVisible(True)

    def _should_skip_natively_hidden(self, w: QtWidgets.QWidget) -> bool:
        return w.isHidden() and not self._is_marked_hidden_by_us(w)

    def _filter_subtree(
        self,
        container: QtWidgets.QWidget,
        query: str,
        ancestor_matched: bool,
    ) -> Tuple[bool, int, int]:
        """
        递归评估并更新容器内 WidgetGroup / PropertyWidget / PropertyWidgetContainer 的可见性。
        返回: (当前子树内是否存在命中项, 命中叶子参数数, 可见叶子参数总数)
        """
        any_match = False
        matched_cnt = 0
        total_cnt = 0

        # 按直接子控件向下遍历（若中间有匿名 QWidget 布局包装层则透传）
        for child in container.findChildren(QtWidgets.QWidget, options=QtCore.Qt.FindDirectChildrenOnly):
            if not _is_alive(child) or child is self.bar:
                continue

            if _is_class_or_match(child, CLASS_WIDGET_GROUP, "group"):
                if self._should_skip_natively_hidden(child):
                    continue
                grp_title, grp_body, min_btn = _extract_group_title(child)
                grp_self_match = ancestor_matched or match_parameter_label(query, grp_title)
                if grp_body is not None and _is_alive(grp_body):
                    was_collapsed = grp_body.isHidden()
                    sub_match, sub_m, sub_t = self._filter_subtree(grp_body, query, grp_self_match)
                    matched_cnt += sub_m
                    total_cnt += sub_t
                    show_group = grp_self_match or sub_match
                    self._set_hidden_by_us(child, not show_group)
                    if show_group:
                        any_match = True
                        if (grp_self_match or sub_match) and was_collapsed and min_btn is not None:
                            try:
                                min_btn.click()
                                child.setProperty(_PROP_AUTO_EXPANDED, True)
                            except Exception:
                                pass
                else:
                    self._set_hidden_by_us(child, not grp_self_match)
                    if grp_self_match:
                        any_match = True
                continue

            if _is_class_or_match(child, CLASS_PROPERTY_WIDGET, "prop"):
                if self._should_skip_natively_hidden(child):
                    continue
                pw_label = _extract_property_label(child)
                pw_self_match = ancestor_matched or match_parameter_label(query, pw_label)

                # 检查是否还有嵌套的 PropertyWidgetContainer
                nested_containers = [
                    nc
                    for nc in child.findChildren(QtWidgets.QWidget, options=QtCore.Qt.FindDirectChildrenOnly)
                    if _is_alive(nc) and _is_class_or_match(nc, CLASS_PROPERTY_CONTAINER, "container")
                ]
                sub_match = False
                if nested_containers:
                    for nc in nested_containers:
                        if self._should_skip_natively_hidden(nc):
                            continue
                        nm, n_m, n_t = self._filter_subtree(nc, query, pw_self_match)
                        matched_cnt += n_m
                        total_cnt += n_t
                        self._set_hidden_by_us(nc, not (pw_self_match or nm))
                        if nm:
                            sub_match = True
                else:
                    total_cnt += 1
                    if pw_self_match:
                        matched_cnt += 1

                show_pw = pw_self_match or sub_match
                self._set_hidden_by_us(child, not show_pw)
                if show_pw:
                    any_match = True
                continue

            if _is_class_or_match(child, CLASS_PROPERTY_CONTAINER, "container"):
                if self._should_skip_natively_hidden(child):
                    continue
                sub_m_flag, sub_m, sub_t = self._filter_subtree(child, query, ancestor_matched)
                matched_cnt += sub_m
                total_cnt += sub_t
                self._set_hidden_by_us(child, not sub_m_flag)
                if sub_m_flag:
                    any_match = True
                continue

            # 普通布局包装容器（例如 QScrollArea、viewport 等）继续递归往下找
            sub_m_flag, sub_m, sub_t = self._filter_subtree(child, query, ancestor_matched)
            matched_cnt += sub_m
            total_cnt += sub_t
            if sub_m_flag:
                any_match = True

        return any_match, matched_cnt, total_cnt

    def apply_filter(self) -> None:
        if self._cleaned_up or not _is_alive(self.bar):
            return
        if not self._ensure_live_component():
            return
        assert self.component is not None
        query = self.bar.search_edit.text().strip()
        self._is_filtering = True
        try:
            if not query:
                self._restore_all()
                self.bar.set_match_stats(0, 0, has_query=False)
                return

            _, matched, total = self._filter_subtree(self.component, query, ancestor_matched=False)
            self.bar.set_match_stats(matched, total, has_query=True)
        finally:
            self._is_filtering = False

    def cleanup(self) -> None:
        self._cleaned_up = True
        try:
            self._debounce_timer.stop()
        except Exception:
            pass
        self._is_filtering = True
        try:
            self._restore_all()
        except Exception:
            pass
        finally:
            self._is_filtering = False

        for obj in list(self._observed_objects):
            if _is_alive(obj):
                try:
                    obj.removeEventFilter(self)
                except Exception:
                    pass
        self._observed_objects.clear()

        if self._pin_mode in ("scroll_viewport_margin", "scroll_overlay_sibling", "dock_scroll_overlay") and _is_alive(self._pin_host) and self._orig_scroll_margins is not None:
            try:
                sa = self._pin_host
                assert sa is not None
                sa.setViewportMargins(self._orig_scroll_margins)  # type: ignore[union-attr]
                sa_ptr = int(shiboken6.getCppPointer(sa)[0])
                _BASE_SCROLL_MARGINS.pop(sa_ptr, None)
                sa.setProperty("_jiaoxiu_orig_top_margin", None)
            except Exception:
                pass
        elif self._pin_mode in ("comp_contents_margin", "dock_comp_overlay") and _is_alive(self.component) and self._orig_comp_margins is not None:
            try:
                self.component.setContentsMargins(self._orig_comp_margins)
            except Exception:
                pass
        self._pin_host = None
        self._dock_host = None

        if _is_alive(self.bar):
            try:
                self.bar.hide()
                self.bar.setParent(None)
                self.bar.deleteLater()
            except Exception:
                pass
        self.component = None


class PropertiesSearchController(QtCore.QObject):
    """全局属性面板监听器：为所有已存在及后续打开/浮动的 Properties 面板注入置顶双语搜索栏。"""

    def __init__(self, ui_mgr, parent: Optional[QtCore.QObject] = None) -> None:
        super().__init__(parent)
        self._ui_mgr = ui_mgr
        self._panels: Dict[int, _AttachedPropertiesPanel] = {}
        self._logged_failures: Set[int] = set()
        self._scan_timer = QtCore.QTimer(self)
        self._scan_timer.setInterval(300)
        self._scan_timer.timeout.connect(self.scan_and_attach)
        self._running = False

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        # 延迟 150ms 执行首次扫描，避免在 Designer 启动阶段 UI 尚未稳定时阻塞或报错
        QtCore.QTimer.singleShot(150, self.scan_and_attach)
        self._scan_timer.start()

    def _find_all_component_widgets(self) -> Tuple[List[QtWidgets.QWidget], List[QtWidgets.QWidget]]:
        found: List[QtWidgets.QWidget] = []
        seen_ids: Set[int] = set()

        roots: List[QtWidgets.QWidget] = []
        app = QtWidgets.QApplication.instance()
        if app is not None:
            for tl in app.topLevelWidgets():
                if _is_alive(tl) and tl not in roots:
                    roots.append(tl)
        if not roots and self._ui_mgr is not None and hasattr(self._ui_mgr, "getMainWindow"):
            try:
                mw = self._ui_mgr.getMainWindow()
                if _is_alive(mw):
                    roots.append(mw)
            except Exception:
                pass

        for root in roots:
            candidates = [root] + list(root.findChildren(QtWidgets.QWidget))
            for w in candidates:
                if not _is_alive(w):
                    continue
                if _is_class_or_match(w, CLASS_PROPERTIES_COMPONENT, "properties_component"):
                    ptr = int(shiboken6.getCppPointer(w)[0])
                    if ptr not in seen_ids:
                        seen_ids.add(ptr)
                        found.append(w)
        return found, roots

    def scan_and_attach(self) -> None:
        if not self._running:
            return
        # 先扫描当前真实存活的 Properties 面板（保持 roots 存活直到绑定/重绑定完成）
        comps, _roots_keepalive = self._find_all_component_widgets()
        live_by_ptr: Dict[int, QtWidgets.QWidget] = {}
        for comp in comps:
            if _is_alive(comp):
                live_by_ptr[int(shiboken6.getCppPointer(comp)[0])] = comp

        # 清理真正消失或搜索栏被销毁的面板；若仅包装失效而 C++ 面板仍在，则无损重绑定
        for ptr, panel in list(self._panels.items()):
            live_comp = live_by_ptr.get(ptr)
            if live_comp is None or not _is_alive(panel.bar):
                _diag_log(
                    f"CLEANUP_PANEL ptr={hex(ptr)} in_live={live_comp is not None} bar_alive={_is_alive(panel.bar)}"
                )
                if live_comp is not None and (not _is_alive(panel.component) or not _is_alive(panel._pin_host)):
                    panel.rebind_wrappers(live_comp)
                panel.cleanup()
                self._panels.pop(ptr, None)
            else:
                if not _is_alive(panel.component) or not _is_alive(panel._pin_host):
                    if not getattr(panel, "_logged_rebind", False):
                        panel._logged_rebind = True
                        _diag_log(f"REBIND_PANEL ptr={hex(ptr)} (后续同面板静默重绑定)")
                    panel.rebind_wrappers(live_comp)
                panel.ensure_pinned()

        # 绑定新出现的 Properties 面板（单个控件异常绝不影响其他面板）
        for ptr, comp in live_by_ptr.items():
            if ptr in self._panels:
                continue
            try:
                attached = _AttachedPropertiesPanel(comp, cpp_ptr=ptr, parent=self)
                self._panels[ptr] = attached
                self._logged_failures.discard(ptr)
                try:
                    comp.destroyed.connect(lambda *_args, p=ptr: self._on_component_destroyed(p))
                except Exception:
                    pass
            except RuntimeError as exc:
                if ptr not in self._logged_failures:
                    self._logged_failures.add(ptr)
                    logger.warning("跳过暂不可用属性面板 (%s): %s", hex(ptr), exc)
                    _diag_log(f"SKIP_PANEL ptr={hex(ptr)}: {exc}")
            except Exception as exc:
                if ptr not in self._logged_failures:
                    self._logged_failures.add(ptr)
                    logger.warning("绑定属性面板失败 (%s): %s", hex(ptr), exc)
                    _diag_log(f"FAIL_PANEL ptr={hex(ptr)}: {exc}")

    def _on_component_destroyed(self, ptr: int) -> None:
        panel = self._panels.pop(ptr, None)
        if panel is not None:
            panel.cleanup()

    def stop(self) -> None:
        self._running = False
        self._scan_timer.stop()
        for ptr, panel in list(self._panels.items()):
            panel.cleanup()
        self._panels.clear()
