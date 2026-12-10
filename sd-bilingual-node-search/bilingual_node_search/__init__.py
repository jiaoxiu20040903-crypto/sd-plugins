# -*- coding: utf-8 -*-
"""
Substance 3D Designer 全域官方中英双语节点搜索插件 (v3.1.0)
覆盖全部官方中英节点搜索入口：
1. 节点图「添加节点」弹窗 (Space / Tab / 拉线)
2. 主界面「库」面板搜索 (网格缩略图 / 列表 / 拖拽入图)
3. 节点图顶部工具栏「搜索文本、节点类型、变量、UID」(画布高亮 + 回车居中跳转 + Ctrl+Enter 全选 + 计数角标)
4. 首选项 → 快捷键节点搜索

核心原则：
- 严格保留官方译名边界：仅 111 个官方汉化原子节点展示中文/英文双语；
  全部 506 个内置 .sbs 库节点严格保持原生英文展示名，仅提供“纯检索中文关键词/拼音”后台召回；
- 支持个人自定义别名词典、最近/高频使用 (MRU) 智能排权、可视化偏好设置与控件探针诊断。
"""

from __future__ import annotations

import importlib
import logging
import sys
from typing import Optional

from PySide6 import QtGui
import shiboken6

# 支持 Plugin Manager 点击「重新加载 (Reload)」时同步刷新所有子模块
_SUBMODULES = (
    "qt_utils",
    "pinyin_lite",
    "official_dict",
    "library_keywords",
    "user_config",
    "matcher",
    "unified_view",
    "resource_table_hook",
    "graph_highlighter_hook",
    "popup_hook",
    "reference_dialog",
)
for _sub in _SUBMODULES:
    _full = f"{__name__}.{_sub}"
    if _full in sys.modules:
        importlib.reload(sys.modules[_full])

from .graph_highlighter_hook import GraphHighlighterHookManager
from .library_keywords import LibraryKeywordDictionary
from .official_dict import OfficialBilingualDictionary
from .qt_utils import is_qt_valid
from .reference_dialog import OfficialReferenceDialog
from .resource_table_hook import UnifiedResourceHookManager
from .user_config import PluginUserStore

logger = logging.getLogger("bilingual_node_search")

MENU_OBJECT_NAME = "jiaoxiu.official_bilingual_search.menu"

_dictionary: Optional[OfficialBilingualDictionary] = None
_lib_dict: Optional[LibraryKeywordDictionary] = None
_user_store: Optional[PluginUserStore] = None
_resource_hook: Optional[UnifiedResourceHookManager] = None
_graph_hook: Optional[GraphHighlighterHookManager] = None
_ref_dialog: Optional[OfficialReferenceDialog] = None


def _on_toggle_enabled(checked: bool) -> None:
    if _resource_hook is not None:
        _resource_hook.enabled = checked
    if _graph_hook is not None:
        _graph_hook.enabled = checked


def _on_user_settings_changed() -> None:
    if _resource_hook is not None:
        _resource_hook.refresh_active_views()
    if _graph_hook is not None:
        _graph_hook.refresh_active_views()


def _on_open_dialog(initial_tab: int = 0, start_probe: bool = False) -> None:
    global _ref_dialog
    if _dictionary is None:
        return

    if not is_qt_valid(_ref_dialog):
        import sd  # type: ignore

        ctx = sd.getContext()
        ui_mgr = ctx.getSDApplication().getQtForPythonUIMgr()
        main_win = ui_mgr.getMainWindow() if ui_mgr else None
        if main_win is not None and not shiboken6.isValid(main_win):
            main_win = None
        _ref_dialog = OfficialReferenceDialog(
            dictionary=_dictionary,
            lib_dict=_lib_dict,
            user_store=_user_store,
            get_diag_text=_resource_hook.get_diag_text if _resource_hook else None,
            probe_cursor_fn=_resource_hook.inspect_widget_under_cursor if _resource_hook else None,
            initial_tab=initial_tab,
            parent=main_win,
        )
    else:
        assert _ref_dialog is not None
        _ref_dialog.switch_to_tab(initial_tab)
        _ref_dialog._refresh_diag()

    assert _ref_dialog is not None
    _ref_dialog.show()
    _ref_dialog.raise_()
    _ref_dialog.activateWindow()
    if start_probe:
        _ref_dialog.start_cursor_probe()


def initializeSDPlugin() -> None:
    """Substance 3D Designer 插件启动入口。"""
    global _dictionary, _lib_dict, _user_store, _resource_hook, _graph_hook

    import sd  # type: ignore
    from sd.api.sdapplication import SDApplicationPath  # type: ignore

    ctx = sd.getContext()
    app = ctx.getSDApplication()
    ui_mgr_qt = app.getQtForPythonUIMgr()
    ui_mgr_sd = app.getUIMgr()

    try:
        install_dir = app.getPath(SDApplicationPath.InstallationDir)
    except Exception:
        install_dir = None

    # parent 固定为 None，避免 shiboken6.wrapInstance 返回的 QMainWindow 包装对象在热重载时失效
    _dictionary = OfficialBilingualDictionary(install_dir=install_dir)
    _lib_dict = LibraryKeywordDictionary()
    _user_store = PluginUserStore()
    _user_store.add_change_listener(_on_user_settings_changed)

    _resource_hook = UnifiedResourceHookManager(
        _dictionary,
        lib_dict=_lib_dict,
        user_store=_user_store,
        parent=None,
    )
    _resource_hook.install()

    _graph_hook = GraphHighlighterHookManager(
        _dictionary,
        lib_dict=_lib_dict,
        user_store=_user_store,
        log_fn=_resource_hook.log_diag,
        parent=None,
    )
    _graph_hook.install(ui_mgr_qt=ui_mgr_qt, ui_mgr_sd=ui_mgr_sd)

    if ui_mgr_qt is not None:
        try:
            if ui_mgr_qt.findMenuFromObjectName(MENU_OBJECT_NAME) is not None:
                ui_mgr_qt.deleteMenu(MENU_OBJECT_NAME)
            menu = ui_mgr_qt.newMenu("双语搜索", MENU_OBJECT_NAME)

            act_enable = QtGui.QAction("启用全域官方中英双语检索", menu)
            act_enable.setCheckable(True)
            act_enable.setChecked(True)
            act_enable.toggled.connect(_on_toggle_enabled)
            menu.addAction(act_enable)

            menu.addSeparator()

            act_ref = QtGui.QAction("对照表与库节点检索词...", menu)
            act_ref.triggered.connect(lambda: _on_open_dialog(0, False))
            menu.addAction(act_ref)

            act_settings = QtGui.QAction("偏好设置与个人别名...", menu)
            act_settings.triggered.connect(lambda: _on_open_dialog(2, False))
            menu.addAction(act_settings)

            act_probe = QtGui.QAction("3 秒后抓取鼠标下控件快照（诊断）", menu)
            act_probe.triggered.connect(lambda: _on_open_dialog(3, True))
            menu.addAction(act_probe)
        except Exception as exc:
            logger.warning("创建顶部菜单失败: %s", exc)

    logger.info("官方中英双语节点搜索插件 (v3.1.0) 已加载。")


def uninitializeSDPlugin() -> None:
    """Substance 3D Designer 插件卸载清理入口。"""
    global _dictionary, _lib_dict, _user_store, _resource_hook, _graph_hook, _ref_dialog

    if is_qt_valid(_ref_dialog):
        try:
            assert _ref_dialog is not None
            _ref_dialog.close()
            _ref_dialog.deleteLater()
        except Exception:
            pass
    _ref_dialog = None

    if _graph_hook is not None:
        _graph_hook.uninstall()
        _graph_hook = None

    if _resource_hook is not None:
        _resource_hook.uninstall()
        _resource_hook = None

    if _user_store is not None:
        _user_store.remove_change_listener(_on_user_settings_changed)
        _user_store = None

    try:
        import sd  # type: ignore

        ctx = sd.getContext()
        ui_mgr = ctx.getSDApplication().getQtForPythonUIMgr()
        if ui_mgr is not None and ui_mgr.findMenuFromObjectName(MENU_OBJECT_NAME) is not None:
            ui_mgr.deleteMenu(MENU_OBJECT_NAME)
    except Exception:
        pass

    _dictionary = None
    _lib_dict = None
    logger.info("官方中英双语节点搜索插件已卸载。")
