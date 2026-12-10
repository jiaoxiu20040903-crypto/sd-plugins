# -*- coding: utf-8 -*-
"""
Substance 3D Designer 全域官方中英双语节点搜索插件 (v3.0.0)
覆盖全部官方中英节点搜索入口：
1. 节点图「添加节点」弹窗 (Space / Tab / 拉线)
2. 主界面「库」面板搜索 (网格缩略图 / 列表 / 拖拽入图)
3. 节点图顶部工具栏「搜索文本、节点类型、变量、UID」(画布高亮 + 回车居中跳转)
4. 首选项 → 快捷键节点搜索

严格只映射官方 substance_zh.qm 存在中文译名的原子节点，其余库节点保持官方英文原名，绝不强行翻译；
同时支持官方中文/英文/缩写/拼音检索。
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
    "pinyin_lite",
    "official_dict",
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
from .official_dict import OfficialBilingualDictionary
from .reference_dialog import OfficialReferenceDialog
from .resource_table_hook import UnifiedResourceHookManager

logger = logging.getLogger("bilingual_node_search")

MENU_OBJECT_NAME = "jiaoxiu.official_bilingual_search.menu"

_dictionary: Optional[OfficialBilingualDictionary] = None
_resource_hook: Optional[UnifiedResourceHookManager] = None
_graph_hook: Optional[GraphHighlighterHookManager] = None
_ref_dialog: Optional[OfficialReferenceDialog] = None


def _on_toggle_enabled(checked: bool) -> None:
    if _resource_hook is not None:
        _resource_hook.enabled = checked
    if _graph_hook is not None:
        _graph_hook.enabled = checked


def _on_open_reference_dialog() -> None:
    global _ref_dialog
    if _dictionary is None:
        return
    import sd  # type: ignore

    ctx = sd.getContext()
    ui_mgr = ctx.getSDApplication().getQtForPythonUIMgr()
    main_win = ui_mgr.getMainWindow() if ui_mgr else None
    if main_win is not None and not shiboken6.isValid(main_win):
        main_win = None
    _ref_dialog = OfficialReferenceDialog(
        dictionary=_dictionary,
        get_diag_text=_resource_hook.get_diag_text if _resource_hook else None,
        parent=main_win,
    )
    _ref_dialog.show()
    _ref_dialog.raise_()
    _ref_dialog.activateWindow()


def initializeSDPlugin() -> None:
    """Substance 3D Designer 插件启动入口。"""
    global _dictionary, _resource_hook, _graph_hook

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
    _resource_hook = UnifiedResourceHookManager(_dictionary, parent=None)
    _resource_hook.install()

    _graph_hook = GraphHighlighterHookManager(
        _dictionary,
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

            act_ref = QtGui.QAction("查看官方中英对照表与诊断日志...", menu)
            act_ref.triggered.connect(_on_open_reference_dialog)
            menu.addAction(act_ref)
        except Exception as exc:
            logger.warning("创建顶部菜单失败: %s", exc)

    logger.info("官方中英双语节点搜索插件 (v3.0.0) 已加载。")


def uninitializeSDPlugin() -> None:
    """Substance 3D Designer 插件卸载清理入口。"""
    global _dictionary, _resource_hook, _graph_hook, _ref_dialog

    if _ref_dialog is not None:
        try:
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

    try:
        import sd  # type: ignore

        ctx = sd.getContext()
        ui_mgr = ctx.getSDApplication().getQtForPythonUIMgr()
        if ui_mgr is not None and ui_mgr.findMenuFromObjectName(MENU_OBJECT_NAME) is not None:
            ui_mgr.deleteMenu(MENU_OBJECT_NAME)
    except Exception:
        pass

    _dictionary = None
    logger.info("官方中英双语节点搜索插件已卸载。")
