# -*- coding: utf-8 -*-
"""
PySide6 / shiboken6 共享生命周期守卫与元对象安全工具
"""

from __future__ import annotations

from typing import Optional

import shiboken6
from PySide6 import QtCore, QtWidgets


def is_qt_valid(obj: Optional[QtCore.QObject]) -> bool:
    """安全检测 QObject 对应的底层 C++ 实例是否仍存活。"""
    if obj is None:
        return False
    try:
        return bool(shiboken6.isValid(obj))
    except Exception:
        return False


def is_graphics_item_valid(item: Optional[QtWidgets.QGraphicsItem]) -> bool:
    """安全检测 QGraphicsItem 对应的底层 C++ 实例是否仍存活。"""
    if item is None:
        return False
    try:
        return bool(shiboken6.isValid(item))
    except Exception:
        return False


def qt_meta_class_name(obj: Optional[QtCore.QObject]) -> str:
    """安全读取 QObject 的 C++ metaObject 类名，失效或异常时返回空字符串。"""
    if not is_qt_valid(obj):
        return ""
    try:
        assert obj is not None
        return str(obj.metaObject().className())
    except Exception:
        return ""
