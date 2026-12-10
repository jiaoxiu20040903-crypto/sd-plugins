# -*- coding: utf-8 -*-
"""
统一双语列表/网格视图组件
同时服务于：
1. 节点图「添加节点」弹窗 (BrowserWidgetShelf，ListMode)
2. 库面板 (Shelf::ComponentWidget，IconMode 网格缩略图与 ListMode 列表，支持直接拖拽入图)
3. 首选项快捷键搜索 (ShortcutsSettingsWidget)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

import shiboken6
from PySide6 import QtCore, QtGui, QtWidgets

from .matcher import OfficialSnapshotItem
from .official_dict import normalize_key

UNIFIED_VIEW_OBJECT_NAME = "OfficialBilingualUnifiedListView"
LIST_ROW_HEIGHT = 24
LIST_ICON_SIZE = 18


@dataclass
class UnifiedRowItem:
    """统一单列表/网格中的每一项（跨语言官方原子节点或原生当前过滤结果）。"""

    native_name: str
    secondary_name: str = ""
    icon: Optional[QtGui.QIcon] = None
    tooltip: str = ""
    url: str = ""
    native_row: int = -1
    snapshot_item: Optional[OfficialSnapshotItem] = None
    is_cross_hit: bool = False

    def identity_key(self) -> Tuple[str, str]:
        return (normalize_key(self.native_name), self.url)


class UnifiedListModel(QtCore.QAbstractListModel):
    """支持 ListMode / IconMode 及原生 MIME 拖拽的数据模型。"""

    ROW_ROLE = int(QtCore.Qt.UserRole) + 102

    def __init__(
        self,
        parent: Optional[QtCore.QObject] = None,
        drag_enabled: bool = False,
        mime_provider: Optional[Callable[[UnifiedRowItem], Optional[QtCore.QMimeData]]] = None,
        mime_types_provider: Optional[Callable[[], List[str]]] = None,
    ) -> None:
        super().__init__(parent)
        self._rows: List[UnifiedRowItem] = []
        self._drag_enabled = drag_enabled
        self._mime_provider = mime_provider
        self._mime_types_provider = mime_types_provider

    def set_drag_enabled(self, enabled: bool) -> None:
        self._drag_enabled = bool(enabled)

    def set_rows(self, rows: List[UnifiedRowItem]) -> None:
        self.beginResetModel()
        self._rows = list(rows)
        self.endResetModel()

    def row_at(self, row: int) -> Optional[UnifiedRowItem]:
        if 0 <= row < len(self._rows):
            return self._rows[row]
        return None

    def find_row_by_key(self, key: Tuple[str, str]) -> int:
        for i, item in enumerate(self._rows):
            if item.identity_key() == key:
                return i
        return -1

    def rowCount(self, parent: QtCore.QModelIndex = QtCore.QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._rows)

    def flags(self, index: QtCore.QModelIndex) -> QtCore.Qt.ItemFlags:
        base = super().flags(index)
        if self._drag_enabled and index.isValid():
            return base | QtCore.Qt.ItemIsDragEnabled
        return base

    def supportedDragActions(self) -> QtCore.Qt.DropActions:
        if self._drag_enabled:
            return QtCore.Qt.CopyAction | QtCore.Qt.MoveAction | QtCore.Qt.LinkAction
        return QtCore.Qt.IgnoreAction

    def mimeTypes(self) -> List[str]:
        if self._mime_types_provider is not None:
            types = self._mime_types_provider()
            if types:
                return types
        return super().mimeTypes()

    def mimeData(self, indexes: List[QtCore.QModelIndex]) -> Optional[QtCore.QMimeData]:
        if not self._drag_enabled or not indexes:
            return None
        for idx in indexes:
            if not idx.isValid():
                continue
            item = self.row_at(idx.row())
            if item is not None and self._mime_provider is not None:
                md = self._mime_provider(item)
                if md is not None:
                    return md
        return None

    def data(self, index: QtCore.QModelIndex, role: int = int(QtCore.Qt.DisplayRole)):
        if not index.isValid() or not (0 <= index.row() < len(self._rows)):
            return None
        item = self._rows[index.row()]
        if role == QtCore.Qt.DisplayRole:
            return item.native_name
        if role == QtCore.Qt.DecorationRole:
            return item.icon
        if role == QtCore.Qt.ToolTipRole:
            if item.secondary_name:
                return f"{item.native_name} ({item.secondary_name})"
            return item.tooltip or item.native_name
        if role == self.ROW_ROLE:
            return item
        return None


class UnifiedItemDelegate(QtWidgets.QStyledItemDelegate):
    """自适应 ListMode（紧凑行）与 IconMode（库网格缩略图卡片）的原生风格绘制器。"""

    _COLOR_SEL_BG = QtGui.QColor("#333333")
    _PEN_SEL_BORDER = QtGui.QPen(QtGui.QColor("#1a8dff"), 1)
    _COLOR_HOVER_BG = QtGui.QColor("#2f2f2f")
    _COLOR_PRI_SEL = QtGui.QColor("#e8e8e8")
    _COLOR_PRI_NORMAL = QtGui.QColor("#cccccc")
    _COLOR_SEC_SEL = QtGui.QColor("#8cb8e8")
    _COLOR_SEC_NORMAL = QtGui.QColor("#7c94ad")

    def __init__(self, parent: Optional[QtCore.QObject] = None) -> None:
        super().__init__(parent)
        # 缓存按主字体与降字号步长派生的副标题字体及度量对象，减少高频重绘分配
        self._sec_font_cache: Dict[Tuple[str, float, float, float], Tuple[QtGui.QFont, QtGui.QFontMetrics]] = {}

    def _get_secondary_font(
        self,
        base_font: QtGui.QFont,
        delta: float,
        min_pt: float,
    ) -> Tuple[QtGui.QFont, QtGui.QFontMetrics]:
        pt = base_font.pointSizeF()
        key = (base_font.family(), pt, delta, min_pt)
        cached = self._sec_font_cache.get(key)
        if cached is None:
            sec_font = QtGui.QFont(base_font)
            if pt > 0:
                sec_font.setPointSizeF(max(min_pt, pt - delta))
            cached = (sec_font, QtGui.QFontMetrics(sec_font))
            self._sec_font_cache[key] = cached
        return cached

    def sizeHint(self, option: QtWidgets.QStyleOptionViewItem, index: QtCore.QModelIndex) -> QtCore.QSize:
        widget = option.widget
        if isinstance(widget, QtWidgets.QListView) and widget.viewMode() == QtWidgets.QListView.IconMode:
            grid = widget.gridSize()
            if grid.isValid() and grid.width() > 20 and grid.height() > 20:
                return grid
            isz = widget.iconSize()
            iw = isz.width() if (isz.isValid() and isz.width() > 0) else 64
            ih = isz.height() if (isz.isValid() and isz.height() > 0) else 64
            return QtCore.QSize(max(76, iw + 16), ih + 34)
        return QtCore.QSize(option.rect.width(), LIST_ROW_HEIGHT)

    def paint(
        self,
        painter: QtGui.QPainter,
        option: QtWidgets.QStyleOptionViewItem,
        index: QtCore.QModelIndex,
    ) -> None:
        item: Optional[UnifiedRowItem] = index.data(UnifiedListModel.ROW_ROLE)
        if item is None:
            super().paint(painter, option, index)
            return

        widget = option.widget
        if isinstance(widget, QtWidgets.QListView) and widget.viewMode() == QtWidgets.QListView.IconMode:
            self._paint_icon_mode(painter, option, item, widget)
        else:
            self._paint_list_mode(painter, option, item)

    def _paint_list_mode(
        self,
        painter: QtGui.QPainter,
        option: QtWidgets.QStyleOptionViewItem,
        item: UnifiedRowItem,
    ) -> None:
        painter.save()
        rect = option.rect
        is_selected = bool(option.state & QtWidgets.QStyle.State_Selected)
        is_hovered = bool(option.state & QtWidgets.QStyle.State_MouseOver)

        if is_selected:
            sel_rect = rect.adjusted(1, 1, -2, -1)
            painter.setBrush(self._COLOR_SEL_BG)
            painter.setPen(self._PEN_SEL_BORDER)
            painter.drawRoundedRect(sel_rect, 2, 2)
        elif is_hovered:
            painter.fillRect(rect, self._COLOR_HOVER_BG)

        x = rect.left() + 4
        icon = item.icon
        if isinstance(icon, QtGui.QIcon) and not icon.isNull():
            icon_y = rect.top() + (rect.height() - LIST_ICON_SIZE) // 2
            icon.paint(painter, QtCore.QRect(x, icon_y, LIST_ICON_SIZE, LIST_ICON_SIZE))
        x += LIST_ICON_SIZE + 6

        right_limit = rect.right() - 6
        avail_w = max(40, right_limit - x)

        painter.setFont(option.font)
        fm_p = option.fontMetrics

        if item.secondary_name:
            max_p_w = min(fm_p.horizontalAdvance(item.native_name), int(avail_w * 0.62))
            p_elided = fm_p.elidedText(item.native_name, QtCore.Qt.ElideRight, max_p_w)
            actual_p_w = fm_p.horizontalAdvance(p_elided)

            painter.setPen(self._COLOR_PRI_SEL if is_selected else self._COLOR_PRI_NORMAL)
            painter.drawText(
                QtCore.QRect(x, rect.top(), actual_p_w + 4, rect.height()),
                QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft,
                p_elided,
            )

            sec_x = x + actual_p_w + 8
            sec_w = right_limit - sec_x
            if sec_w > 20:
                sec_font, fm_s = self._get_secondary_font(option.font, 0.5, 8.0)
                painter.setFont(sec_font)
                s_elided = fm_s.elidedText(item.secondary_name, QtCore.Qt.ElideRight, sec_w)
                painter.setPen(self._COLOR_SEC_SEL if is_selected else self._COLOR_SEC_NORMAL)
                painter.drawText(
                    QtCore.QRect(sec_x, rect.top(), sec_w, rect.height()),
                    QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft,
                    s_elided,
                )
        else:
            p_elided = fm_p.elidedText(item.native_name, QtCore.Qt.ElideRight, avail_w)
            painter.setPen(self._COLOR_PRI_SEL if is_selected else self._COLOR_PRI_NORMAL)
            painter.drawText(
                QtCore.QRect(x, rect.top(), avail_w, rect.height()),
                QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft,
                p_elided,
            )

        painter.restore()

    def _paint_icon_mode(
        self,
        painter: QtGui.QPainter,
        option: QtWidgets.QStyleOptionViewItem,
        item: UnifiedRowItem,
        view: QtWidgets.QListView,
    ) -> None:
        painter.save()
        rect = option.rect.adjusted(2, 2, -2, -2)
        is_selected = bool(option.state & QtWidgets.QStyle.State_Selected)
        is_hovered = bool(option.state & QtWidgets.QStyle.State_MouseOver)

        if is_selected:
            painter.setBrush(self._COLOR_SEL_BG)
            painter.setPen(self._PEN_SEL_BORDER)
            painter.drawRect(rect)
        elif is_hovered:
            painter.setBrush(self._COLOR_HOVER_BG)
            painter.setPen(QtCore.Qt.NoPen)
            painter.drawRect(rect)

        isz = view.iconSize()
        iw = isz.width() if (isz.isValid() and isz.width() > 0) else min(64, max(24, rect.width() - 8))
        ih = isz.height() if (isz.isValid() and isz.height() > 0) else iw
        # 预留底部至少 24px 文本区域
        max_icon_h = max(20, rect.height() - 26)
        draw_w = min(iw, max(20, rect.width() - 6))
        draw_h = min(ih, max_icon_h)

        icon = item.icon
        if isinstance(icon, QtGui.QIcon) and not icon.isNull():
            icon_x = rect.left() + (rect.width() - draw_w) // 2
            icon_y = rect.top() + 3
            icon.paint(painter, QtCore.QRect(icon_x, icon_y, draw_w, draw_h))

        text_top = rect.top() + draw_h + 5
        text_h = max(14, rect.bottom() - text_top - 1)
        text_rect = QtCore.QRect(rect.left() + 3, text_top, max(16, rect.width() - 6), text_h)

        painter.setFont(option.font)
        fm = option.fontMetrics

        if item.secondary_name and text_h >= fm.height() * 2:
            line_h = fm.height()
            p_txt = fm.elidedText(item.native_name, QtCore.Qt.ElideRight, text_rect.width())
            painter.setPen(self._COLOR_PRI_SEL if is_selected else self._COLOR_PRI_NORMAL)
            painter.drawText(
                QtCore.QRect(text_rect.left(), text_rect.top(), text_rect.width(), line_h),
                QtCore.Qt.AlignHCenter | QtCore.Qt.AlignTop,
                p_txt,
            )

            sec_font, fm_s = self._get_secondary_font(option.font, 1.0, 7.5)
            painter.setFont(sec_font)
            s_txt = fm_s.elidedText(item.secondary_name, QtCore.Qt.ElideRight, text_rect.width())
            painter.setPen(self._COLOR_SEC_SEL if is_selected else self._COLOR_SEC_NORMAL)
            painter.drawText(
                QtCore.QRect(text_rect.left(), text_rect.top() + line_h, text_rect.width(), line_h),
                QtCore.Qt.AlignHCenter | QtCore.Qt.AlignTop,
                s_txt,
            )
        else:
            painter.setPen(self._COLOR_PRI_SEL if is_selected else self._COLOR_PRI_NORMAL)
            txt = fm.elidedText(item.native_name, QtCore.Qt.ElideRight, text_rect.width())
            flags = QtCore.Qt.AlignHCenter | QtCore.Qt.AlignVCenter
            if text_h >= fm.height() * 2:
                flags = QtCore.Qt.AlignHCenter | QtCore.Qt.AlignTop | QtCore.Qt.TextWordWrap
                txt = item.native_name
            painter.drawText(text_rect, flags, txt)

        painter.restore()


class UnifiedBilingualListView(QtWidgets.QListView):
    """
    完全平铺覆盖原生 CustomListView 区域的单一统一视图。
    - single_click_activate=True: 用于 BrowserWidgetShelf / Shortcuts（左键单击松开即触发）
    - single_click_activate=False: 用于 Shelf 库面板（左键单击选中、支持直接拖拽、双击触发）
    """

    rowActivated = QtCore.Signal(object)  # UnifiedRowItem

    def __init__(
        self,
        parent: QtWidgets.QWidget,
        single_click_activate: bool = True,
        drag_enabled: bool = False,
        mime_provider: Optional[Callable[[UnifiedRowItem], Optional[QtCore.QMimeData]]] = None,
        mime_types_provider: Optional[Callable[[], List[str]]] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName(UNIFIED_VIEW_OBJECT_NAME)
        self._single_click_activate = single_click_activate
        self._user_moved_selection: bool = False

        if single_click_activate:
            self.setFocusPolicy(QtCore.Qt.NoFocus)
            self.viewport().setFocusPolicy(QtCore.Qt.NoFocus)
        else:
            self.setFocusPolicy(QtCore.Qt.ClickFocus)
            self.viewport().setFocusPolicy(QtCore.Qt.ClickFocus)

        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.setUniformItemSizes(True)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QtWidgets.QAbstractItemView.ScrollPerPixel)
        self.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.setFrameShape(QtWidgets.QFrame.NoFrame)

        if drag_enabled:
            self.setDragEnabled(True)
            self.setDragDropMode(QtWidgets.QAbstractItemView.DragOnly)
            self.setDefaultDropAction(QtCore.Qt.CopyAction)

        self.setStyleSheet(
            f"""
            QListView#{UNIFIED_VIEW_OBJECT_NAME} {{
                background-color: #262626;
                border: none;
                outline: none;
                margin: 0px;
                padding: 0px;
            }}
            """
        )

        self._model = UnifiedListModel(
            self,
            drag_enabled=drag_enabled,
            mime_provider=mime_provider,
            mime_types_provider=mime_types_provider,
        )
        self.setModel(self._model)
        self.setItemDelegate(UnifiedItemDelegate(self))
        self.doubleClicked.connect(self._on_double_clicked)

    def sync_layout_from(self, native_view: QtWidgets.QAbstractItemView) -> None:
        """精确同步原生 CustomListView 的网格/列表模式与图标尺寸。"""
        if not shiboken6.isValid(native_view):
            return
        if isinstance(native_view, QtWidgets.QListView):
            try:
                vm = native_view.viewMode()
                if self.viewMode() != vm:
                    self.setViewMode(vm)
                if vm == QtWidgets.QListView.IconMode:
                    self.setFlow(QtWidgets.QListView.LeftToRight)
                    self.setWrapping(True)
                    self.setResizeMode(QtWidgets.QListView.Adjust)
                    self.setMovement(QtWidgets.QListView.Static)
                    self.setUniformItemSizes(False)
                    self.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectItems)
                    self.setWordWrap(native_view.wordWrap())
                else:
                    self.setFlow(QtWidgets.QListView.TopToBottom)
                    self.setWrapping(False)
                    self.setResizeMode(QtWidgets.QListView.Adjust)
                    self.setUniformItemSizes(True)
                    self.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
                    self.setWordWrap(False)

                self.setSpacing(native_view.spacing())
                self.setGridSize(native_view.gridSize())
                isz = native_view.iconSize()
                if isz.isValid() and not isz.isEmpty():
                    self.setIconSize(isz)
                else:
                    self.setIconSize(QtCore.QSize(64, 64) if vm == QtWidgets.QListView.IconMode else QtCore.QSize(LIST_ICON_SIZE, LIST_ICON_SIZE))
            except RuntimeError:
                pass

    def reset_navigation_state(self) -> None:
        self._user_moved_selection = False

    def set_rows(self, rows: List[UnifiedRowItem]) -> None:
        prev_key: Optional[Tuple[str, str]] = None
        if self._user_moved_selection:
            cur_item = self.current_row_item()
            if cur_item is not None:
                prev_key = cur_item.identity_key()

        self._model.set_rows(rows)
        if not rows:
            return

        target_row = 0
        if prev_key is not None:
            found = self._model.find_row_by_key(prev_key)
            if found >= 0:
                target_row = found
        idx = self._model.index(target_row, 0)
        self.setCurrentIndex(idx)
        if target_row == 0:
            self.scrollToTop()
        else:
            self.scrollTo(idx, QtWidgets.QAbstractItemView.EnsureVisible)

    def current_row_item(self) -> Optional[UnifiedRowItem]:
        idx = self.currentIndex()
        if idx.isValid():
            return self._model.row_at(idx.row())
        return self._model.row_at(0)

    def move_selection(self, delta: int) -> None:
        count = self._model.rowCount()
        if count <= 0:
            return
        self._user_moved_selection = True
        cur = self.currentIndex().row()
        nxt = 0 if cur < 0 else max(0, min(count - 1, cur + delta))
        idx = self._model.index(nxt, 0)
        self.setCurrentIndex(idx)
        self.scrollTo(idx, QtWidgets.QAbstractItemView.EnsureVisible)

    def _on_double_clicked(self, idx: QtCore.QModelIndex) -> None:
        if not self._single_click_activate and idx.isValid():
            item = self._model.row_at(idx.row())
            if item is not None:
                self.rowActivated.emit(item)

    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        if self._single_click_activate:
            pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
            idx = self.indexAt(pos)
            if idx.isValid() and idx != self.currentIndex():
                self._user_moved_selection = True
                self.setCurrentIndex(idx)
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        if self._single_click_activate and event.button() == QtCore.Qt.LeftButton:
            pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
            idx = self.indexAt(pos)
            if idx.isValid():
                self._user_moved_selection = True
                self.setCurrentIndex(idx)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QtGui.QMouseEvent) -> None:
        if self._single_click_activate and event.button() == QtCore.Qt.LeftButton:
            pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
            idx = self.indexAt(pos)
            if idx.isValid():
                item = self._model.row_at(idx.row())
                if item is not None:
                    event.accept()
                    self.rowActivated.emit(item)
                    return
            event.accept()
            return
        super().mouseReleaseEvent(event)
