# -*- coding: utf-8 -*-
"""兼容导出模块：统一指向 resource_table_hook。"""

from .resource_table_hook import (
    ResourceTableController,
    UnifiedResourceHookManager,
)

NativePopupHookManager = UnifiedResourceHookManager

__all__ = [
    "ResourceTableController",
    "UnifiedResourceHookManager",
    "NativePopupHookManager",
]
