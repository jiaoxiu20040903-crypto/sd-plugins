# -*- coding: utf-8 -*-
"""
Substance 3D Designer 属性参数双语搜索插件 (Bilingual Parameter Search) v1.0.0
功能：
- 在原生属性面板顶部常态置顶插入中英双语搜索框（不随参数滚动条滚动）
- 支持中英双语、同义词（如 Scale Random 支持「随机缩放」「缩放随机」「大小随机」「随机大小」「scale」「random」）、乱序与拼音检索
- 自动隐藏不匹配项、展开命中的折叠分组，并严格保护 Designer 原生条件隐藏（visibleIf）参数
- 无快捷键，零改动其他插件
"""

from __future__ import annotations

import importlib
import logging
import sys
from typing import Optional

_SUBMODULES = ("param_dict", "param_matcher", "properties_hook")
for _sub in _SUBMODULES:
    _full = f"{__name__}.{_sub}"
    if _full in sys.modules:
        importlib.reload(sys.modules[_full])

from .properties_hook import PropertiesSearchController

logger = logging.getLogger("bilingual_param_search")

_controller: Optional[PropertiesSearchController] = None


def initializeSDPlugin() -> None:
    """Substance 3D Designer 插件启动入口。"""
    global _controller
    import sd  # type: ignore

    if _controller is not None:
        try:
            _controller.stop()
        except Exception:
            pass
        _controller = None

    ui_mgr = sd.getContext().getSDApplication().getQtForPythonUIMgr()
    # parent 固定为 None，避免 shiboken6.wrapInstance 返回的 QMainWindow 包装在热重载时失效
    _controller = PropertiesSearchController(ui_mgr=ui_mgr, parent=None)
    _controller.start()
    logger.info("属性参数双语搜索插件 (bilingual_param_search v1.0.0) 已加载。")


def uninitializeSDPlugin() -> None:
    """Substance 3D Designer 插件卸载清理入口。"""
    global _controller
    if _controller is not None:
        try:
            _controller.stop()
        except Exception:
            pass
        _controller = None
    logger.info("属性参数双语搜索插件 (bilingual_param_search) 已卸载。")
