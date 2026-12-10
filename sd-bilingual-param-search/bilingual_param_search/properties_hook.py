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

import json
import logging
import os
import re
import time
import traceback
import weakref
from typing import Dict, List, Optional, Set, Tuple

import shiboken6
from PySide6 import QtCore, QtGui, QtWidgets

from .param_dict import ensure_custom_aliases_template, get_custom_aliases_path
from .param_matcher import (
    are_bilingual_equivalent,
    expand_exact_bilingual_phrases,
    match_parameter_label,
    reload_matcher_caches,
)

_PARAM_NORM_RE = re.compile(r"[^a-z0-9\u4e00-\u9fff]+")

logger = logging.getLogger("bilingual_param_search")
_PLUGIN_ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_DIAG_LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bilingual_param_search.log")
_PREFS_PATH = os.path.join(_PLUGIN_ROOT_DIR, "user_prefs.json")
_BASE_SCROLL_MARGINS: Dict[int, QtCore.QMargins] = {}
_VERBOSE_DIAG = False
_QUICK_FILTER_TAGS: Tuple[str, ...] = ("随机", "大小", "旋转", "位置", "样式", "蒙版", "输出", "颜色")
_MAX_RECENT_QUERIES = 8

_SD_BUILTIN_ID_LABELS: Dict[str, str] = {
    "$outputsize": "输出大小",
    "$randomseed": "随机种子",
    "$format": "格式",
    "$pixelsize": "像素大小",
    "$pixelratio": "像素比例",
    "$tiling": "平铺模式",
}
_SD_INHERITABLE_IDS: Set[str] = set(_SD_BUILTIN_ID_LABELS.keys())
_SD_LOCALIZED_ID_LABELS: Dict[str, str] = {
    "blendingmode": "混合模式",
    "blending_mode": "混合模式",
    "alphablending": "透明混合",
    "croppingarea": "裁剪区域",
    "pattern": "样式",
    "opacity": "不透明度",
    "global_opacity": "全局不透明度",
}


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


def _diag_log(msg: str, verbose_only: bool = False) -> None:
    """将异常与关键诊断日志写入本地文件并刷新（常规运行仅记录异常与关键状态）。"""
    if verbose_only and not _VERBOSE_DIAG:
        return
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
_PROP_ORIG_STYLE = "_jiaoxiu_orig_style"
_PROP_HIGHLIGHTED = "_jiaoxiu_highlighted"


def _default_prefs() -> Dict[str, object]:
    return {"pin_query": True, "recent_queries": []}


def _load_prefs(prefs_path: str = _PREFS_PATH) -> Dict[str, object]:
    data = _default_prefs()
    try:
        if os.path.exists(prefs_path):
            with open(prefs_path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                if isinstance(raw.get("pin_query"), bool):
                    data["pin_query"] = raw["pin_query"]
                if isinstance(raw.get("recent_queries"), list):
                    data["recent_queries"] = [
                        str(x).strip() for x in raw["recent_queries"] if isinstance(x, str) and x.strip()
                    ][:_MAX_RECENT_QUERIES]
    except Exception:
        pass
    return data


def _save_prefs(data: Dict[str, object], prefs_path: str = _PREFS_PATH) -> None:
    try:
        with open(prefs_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def _add_recent_query(query: str, prefs_path: str = _PREFS_PATH) -> None:
    q = query.strip()
    if len(q) < 2 and q.isascii():
        return
    if not q:
        return
    prefs = _load_prefs(prefs_path)
    hist = [x for x in list(prefs.get("recent_queries", [])) if x != q]  # type: ignore[arg-type]
    hist.insert(0, q)
    prefs["recent_queries"] = hist[:_MAX_RECENT_QUERIES]
    _save_prefs(prefs, prefs_path)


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


def _extract_property_label_widget(pw_widget: QtWidgets.QWidget) -> Tuple[str, Optional[QtWidgets.QLabel]]:
    """提取 PropertyWidget 自身展示的参数名文本及对应主 QLabel 控件。"""
    for lbl in pw_widget.findChildren(QtWidgets.QLabel, options=QtCore.Qt.FindDirectChildrenOnly):
        if _is_alive(lbl) and lbl.text().strip():
            return lbl.text().strip(), lbl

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
            return txt, lbl
    return "", None


def _extract_property_label(pw_widget: QtWidgets.QWidget) -> str:
    """提取 PropertyWidget 自身展示的参数名标签。"""
    return _extract_property_label_widget(pw_widget)[0]


def _sd_value_signature(sd_val) -> object:
    """将 Designer SDValue 安全转为可比较的 Python 签名。"""
    if sd_val is None:
        return None
    try:
        raw = sd_val.get() if hasattr(sd_val, "get") else sd_val
    except Exception:
        return None
    if isinstance(raw, float):
        return round(raw, 6)
    if isinstance(raw, (int, bool, str)):
        return raw
    fields = []
    for attr in ("x", "y", "z", "w", "r", "g", "b", "a"):
        if hasattr(raw, attr):
            val = getattr(raw, attr)
            fields.append(round(val, 6) if isinstance(val, float) else val)
    if fields:
        return tuple(fields)
    try:
        return tuple(_sd_value_signature(item) for item in raw)
    except Exception:
        return str(raw)


def _norm_param_key(text: str) -> str:
    return _PARAM_NORM_RE.sub("", text.strip().lower())


def _extract_page_labels_sig(component: Optional[QtWidgets.QWidget]) -> frozenset[str]:
    if not _is_alive(component):
        return frozenset()
    assert component is not None
    sig: Set[str] = set()
    for w in component.findChildren(QtWidgets.QWidget):
        if _is_alive(w) and _is_class_or_match(w, CLASS_PROPERTY_WIDGET, "prop"):
            lbl = _extract_property_label(w)
            nk = _norm_param_key(lbl)
            if nk:
                sig.add(nk)
    return frozenset(sig)


def _find_unique_graph_node_by_title(ui_mgr, dock_title: str):
    """当未选中节点（如刚重载插件）且面板仍展示某节点属性时，按标题前缀尝试唯一反查 SDNode。"""
    if not dock_title or ui_mgr is None or not hasattr(ui_mgr, "getCurrentGraph"):
        return None
    title_prefix = dock_title.split(" - ", 1)[0].strip().lower()
    if not title_prefix:
        return None
    try:
        graph = ui_mgr.getCurrentGraph()
        if graph is None or not hasattr(graph, "getNodes"):
            return None
        nodes = graph.getNodes()
        if not nodes:
            return None
        matches = []
        for n in nodes:
            try:
                nid = (n.getIdentifier() or "").strip().lower() if hasattr(n, "getIdentifier") else ""
                defn = n.getDefinition() if hasattr(n, "getDefinition") else None
                did = (defn.getId() or "").strip().lower() if defn is not None and hasattr(defn, "getId") else ""
                dlabel = (defn.getLabel() or "").strip().lower() if defn is not None and hasattr(defn, "getLabel") else ""
                short_did = did.split("::")[-1].split("/")[-1] if did else ""
                if title_prefix in (nid, did, dlabel, short_did):
                    matches.append(n)
            except Exception:
                continue
        if len(matches) == 1:
            return matches[0]
    except Exception:
        pass
    return None


def _collect_sd_node_state(
    ui_mgr,
    fallback_node=None,
    dock_title: str = "",
    page_sig: Optional[frozenset[str]] = None,
    cached_sig: Optional[frozenset[str]] = None,
    cached_title: str = "",
    collect_diag: bool = False,
) -> Tuple[object, Optional[str], Set[str], List[str], List[str]]:
    """
    通过 Designer API 获取节点唯一标识及已修改/函数驱动属性集合：
    - 优先使用当前单选节点；
    - 若画布未选中任何节点（selected_count==0）且属性面板仍保留上一个节点页面，则自动沿用缓存节点或按标题唯一反查。
    """
    diag_lines: List[str] = []
    if ui_mgr is None:
        return None, None, set(), [], diag_lines
    try:
        nodes = ui_mgr.getCurrentGraphSelectedNodes() if hasattr(ui_mgr, "getCurrentGraphSelectedNodes") else None
        node = None
        source = "selected"
        if nodes is not None and len(nodes) == 1:
            node = nodes[0]
        elif nodes is None or len(nodes) == 0:
            # 校验缓存节点是否仍对应当前展示的属性面板页面
            title_ok = (not cached_title) or (not dock_title) or (dock_title == cached_title)
            sig_ok = (not page_sig) or (not cached_sig) or (len(page_sig & cached_sig) >= max(1, min(len(page_sig), len(cached_sig)) // 2))
            if fallback_node is not None and title_ok and sig_ok:
                node = fallback_node
                source = "cached"
            else:
                node = _find_unique_graph_node_by_title(ui_mgr, dock_title)
                if node is not None:
                    source = "title_lookup"

        if node is None:
            if collect_diag:
                diag_lines.append(f"selected_count={0 if nodes is None else len(nodes)}")
            return None, None, set(), [], diag_lines

        node_key = str(node.getIdentifier()) if hasattr(node, "getIdentifier") else None
        defn = node.getDefinition() if hasattr(node, "getDefinition") else None
        if collect_diag:
            def_id = defn.getId() if defn is not None and hasattr(defn, "getId") else ""
            diag_lines.append(f"src={source}, node_cls={type(node).__name__}, id={node_key}, def={def_id}")

        mod_keys: Set[str] = set()
        mod_raw_labels: List[str] = []
        mod_raw_seen: Set[str] = set()
        from sd.api.sdproperty import SDPropertyCategory  # type: ignore

        try:
            from sd.api.sdproperty import SDPropertyInheritanceMethod  # type: ignore
            rel_parent_val = SDPropertyInheritanceMethod.RelativeToParent
        except Exception:
            rel_parent_val = None

        for cat in (SDPropertyCategory.Input, SDPropertyCategory.Annotation):
            try:
                props = node.getProperties(cat)
            except Exception:
                continue
            if props is None:
                continue
            for prop in props:
                try:
                    if hasattr(prop, "isReadOnly") and prop.isReadOnly():
                        continue
                    pid = (prop.getId() or "").strip()
                    plabel = (prop.getLabel() or "").strip()
                    is_connectable = bool(hasattr(prop, "isConnectable") and prop.isConnectable())
                    is_func_only = bool(hasattr(prop, "isFunctionOnly") and prop.isFunctionOnly())

                    is_mod = False
                    reason = ""
                    if hasattr(node, "getPropertyGraph"):
                        try:
                            if node.getPropertyGraph(prop) is not None:
                                is_mod = True
                                reason = "graph"
                        except Exception:
                            pass

                    if not is_mod and is_connectable and hasattr(node, "getPropertyConnections"):
                        try:
                            conns = node.getPropertyConnections(prop)
                            if conns is not None and len(conns) > 0:
                                is_mod = True
                                reason = f"conns={len(conns)}"
                        except Exception:
                            pass

                    # 对可继承父级默认值的内建属性（如 $outputsize），若仍为 RelativeToParent 则视为未修改默认值
                    inherited_default = False
                    if (
                        not is_mod
                        and pid.lower() in _SD_INHERITABLE_IDS
                        and rel_parent_val is not None
                        and hasattr(node, "getPropertyInheritanceMethod")
                    ):
                        try:
                            if node.getPropertyInheritanceMethod(prop) == rel_parent_val:
                                inherited_default = True
                        except Exception:
                            pass

                    if not is_mod and not inherited_default and not is_connectable and not is_func_only and hasattr(node, "getPropertyValue"):
                        try:
                            cur_val = node.getPropertyValue(prop)
                            def_val = None
                            if defn is not None and pid and hasattr(defn, "getPropertyFromId"):
                                def_prop = defn.getPropertyFromId(pid, cat)
                                if def_prop is not None and hasattr(def_prop, "getDefaultValue"):
                                    def_val = def_prop.getDefaultValue()
                            if def_val is None and hasattr(prop, "getDefaultValue"):
                                def_val = prop.getDefaultValue()
                            if cur_val is not None and def_val is not None:
                                cur_sig = _sd_value_signature(cur_val)
                                def_sig = _sd_value_signature(def_val)
                                if cur_sig != def_sig:
                                    is_mod = True
                                    reason = f"val={cur_sig}!=def={def_sig}"
                        except Exception:
                            pass

                    if is_mod:
                        if collect_diag:
                            cat_name = getattr(cat, "name", str(cat))
                            diag_lines.append(f"  MOD [{cat_name}] id={pid!r} label={plabel!r} ({reason})")
                        for raw_name in (pid, plabel):
                            if raw_name:
                                low = raw_name.lower()
                                mod_keys.add(low)
                                norm = _norm_param_key(low)
                                if norm:
                                    mod_keys.add(norm)
                                for alias in expand_exact_bilingual_phrases(raw_name):
                                    al = alias.lower()
                                    mod_keys.add(al)
                                    an = _norm_param_key(al)
                                    if an:
                                        mod_keys.add(an)
                                if raw_name not in mod_raw_seen:
                                    mod_raw_seen.add(raw_name)
                                    mod_raw_labels.append(raw_name)
                        pid_low = pid.lower()
                        for id_map in (_SD_BUILTIN_ID_LABELS, _SD_LOCALIZED_ID_LABELS):
                            if pid_low in id_map:
                                cn_alias = id_map[pid_low]
                                mod_keys.add(cn_alias)
                                mod_keys.add(_norm_param_key(cn_alias))
                except Exception:
                    continue
        return node, node_key, mod_keys, mod_raw_labels, diag_lines
    except Exception as exc:
        if collect_diag:
            diag_lines.append(f"sd_state_exc={exc}")
        return None, None, set(), [], diag_lines


def _is_property_widget_modified(
    pw_widget: QtWidgets.QWidget,
    pw_label: str,
    sd_modified_keys: Set[str],
    sd_modified_labels: Optional[List[str]] = None,
) -> bool:
    """结合 UI 标记（标题末尾 ` *`、可用 `#pwEditButton`、`#delete-tweak`）与 SDNode 状态（含中文本地化标签对齐）判定参数是否修改。"""
    if not _is_alive(pw_widget):
        return False
    if pw_label and pw_label.rstrip().endswith(" *"):
        return True

    for btn_name in ("delete-tweak", "pwEditButton"):
        btn = pw_widget.findChild(QtWidgets.QToolButton, btn_name)
        if _is_alive(btn) and not btn.isHidden() and btn.isEnabled():
            return True

    if sd_modified_keys and pw_label:
        pl_lower = pw_label.strip().lower()
        if pl_lower in sd_modified_keys:
            return True
        pl_norm = _norm_param_key(pw_label)
        if pl_norm and pl_norm in sd_modified_keys:
            return True
        if sd_modified_labels and not pw_label.isascii():
            for raw_mod in sd_modified_labels:
                if are_bilingual_equivalent(pw_label, raw_mod):
                    return True
    return False


class _CustomAliasesDialog(QtWidgets.QDialog):
    """插件内置自定义双语同义词管理弹窗，支持一键增删并即时生效。"""

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("自定义参数同义词管理")
        self.resize(460, 380)
        self.setStyleSheet(
            "QDialog { background-color: #2b2b2b; color: #e6e6e6; }"
            "QLabel { color: #dcdcdc; font-size: 12px; }"
            "QLineEdit, QComboBox, QListWidget {"
            "  background-color: #1f1f1f; color: #e6e6e6; border: 1px solid #444444; border-radius: 3px; padding: 4px;"
            "}"
            "QPushButton {"
            "  background-color: #383838; color: #e6e6e6; border: 1px solid #525252; border-radius: 3px; padding: 5px 10px;"
            "}"
            "QPushButton:hover { background-color: #464646; border-color: #6e6e6e; }"
            "QPushButton#primary_btn { background-color: #2b5278; border-color: #3a8ee6; color: #ffffff; }"
            "QPushButton#primary_btn:hover { background-color: #356695; }"
        )

        root = QtWidgets.QVBoxLayout(self)
        root.setSpacing(8)

        hint = QtWidgets.QLabel("添加专属同义词后立即生效（支持热重载，升级插件不会覆盖）：", self)
        root.addWidget(hint)

        form = QtWidgets.QGridLayout()
        form.setSpacing(6)
        form.addWidget(QtWidgets.QLabel("英文词根 / 短语：", self), 0, 0)
        self.en_edit = QtWidgets.QLineEdit(self)
        self.en_edit.setPlaceholderText("例如：grunge 或 edge wear")
        form.addWidget(self.en_edit, 0, 1)

        form.addWidget(QtWidgets.QLabel("中文别名（逗号分隔）：", self), 1, 0)
        self.cn_edit = QtWidgets.QLineEdit(self)
        self.cn_edit.setPlaceholderText("例如：做旧, 脏迹, 污渍")
        form.addWidget(self.cn_edit, 1, 1)

        form.addWidget(QtWidgets.QLabel("词条类型：", self), 2, 0)
        self.kind_combo = QtWidgets.QComboBox(self)
        self.kind_combo.addItem("单词根 (word_aliases)", "word_aliases")
        self.kind_combo.addItem("完整短语 (phrase_aliases)", "phrase_aliases")
        form.addWidget(self.kind_combo, 2, 1)
        root.addLayout(form)

        btn_row = QtWidgets.QHBoxLayout()
        self.add_btn = QtWidgets.QPushButton("添加 / 更新并生效", self)
        self.add_btn.setObjectName("primary_btn")
        self.add_btn.clicked.connect(self._on_add_clicked)
        btn_row.addWidget(self.add_btn)

        self.del_btn = QtWidgets.QPushButton("删除选中", self)
        self.del_btn.clicked.connect(self._on_delete_clicked)
        btn_row.addWidget(self.del_btn)

        self.open_json_btn = QtWidgets.QPushButton("打开 JSON 原文件", self)
        self.open_json_btn.clicked.connect(self._on_open_json)
        btn_row.addWidget(self.open_json_btn)
        root.addLayout(btn_row)

        self.list_widget = QtWidgets.QListWidget(self)
        root.addWidget(self.list_widget, 1)

        self.status_lbl = QtWidgets.QLabel("", self)
        self.status_lbl.setStyleSheet("color: #8fd19e; font-size: 11px;")
        root.addWidget(self.status_lbl)

        self.changed = False
        self._load_items()

    def _read_data(self) -> Dict[str, object]:
        path = ensure_custom_aliases_template()
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except Exception:
            pass
        return {"phrase_aliases": {}, "word_aliases": {}, "pinyin_chars": {}}

    def _write_data(self, data: Dict[str, object]) -> None:
        path = get_custom_aliases_path()
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        reload_matcher_caches()
        self.changed = True

    def _load_items(self) -> None:
        self.list_widget.clear()
        data = self._read_data()
        for kind, tag in (("word_aliases", "词根"), ("phrase_aliases", "短语")):
            section = data.get(kind) or {}
            if not isinstance(section, dict):
                continue
            for k, vals in section.items():
                if not isinstance(vals, list):
                    continue
                item = QtWidgets.QListWidgetItem(f"[{tag}] {k}  →  {', '.join(str(x) for x in vals)}")
                item.setData(QtCore.Qt.UserRole, (kind, str(k)))
                self.list_widget.addItem(item)

    def _on_add_clicked(self) -> None:
        en = re.sub(r"[_\s]+", " ", self.en_edit.text().strip().lower())
        raw_cn = self.cn_edit.text().strip()
        aliases = [s.strip() for s in re.split(r"[,，、\s]+", raw_cn) if s.strip()]
        if not en or not aliases:
            self.status_lbl.setStyleSheet("color: #e68a6a; font-size: 11px;")
            self.status_lbl.setText("请同时填写英文词根/短语和至少一个中文别名")
            return
        kind = str(self.kind_combo.currentData())
        if " " in en and kind == "word_aliases":
            kind = "phrase_aliases"
        data = self._read_data()
        sec = data.setdefault(kind, {})
        if not isinstance(sec, dict):
            sec = {}
            data[kind] = sec
        sec[en] = list(dict.fromkeys(aliases))
        self._write_data(data)
        self._load_items()
        self.en_edit.clear()
        self.cn_edit.clear()
        self.status_lbl.setStyleSheet("color: #8fd19e; font-size: 11px;")
        self.status_lbl.setText(f"已保存「{en}」并热重载生效")

    def _on_delete_clicked(self) -> None:
        cur = self.list_widget.currentItem()
        if cur is None:
            return
        kind, key = cur.data(QtCore.Qt.UserRole)
        data = self._read_data()
        sec = data.get(kind)
        if isinstance(sec, dict) and key in sec:
            sec.pop(key, None)
            self._write_data(data)
            self._load_items()
            self.status_lbl.setStyleSheet("color: #8fd19e; font-size: 11px;")
            self.status_lbl.setText(f"已删除「{key}」并刷新词典")

    def _on_open_json(self) -> None:
        path = ensure_custom_aliases_template()
        try:
            os.startfile(path)  # type: ignore[attr-defined]
        except Exception:
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(path))


class _PinnedParamSearchBar(QtWidgets.QWidget):
    """固定置顶在属性面板顶部的双语参数搜索条（无任何快捷键）。"""

    queryChanged = QtCore.Signal(str)
    modifiedToggled = QtCore.Signal(bool)
    pinQueryToggled = QtCore.Signal(bool)
    manageCustomAliasesRequested = QtCore.Signal()

    _BTN_STYLE = (
        "QToolButton {"
        "  background-color: #252525;"
        "  color: #b8c2cc;"
        "  border: 1px solid #3f3f3f;"
        "  border-radius: 3px;"
        "  font-size: 11px;"
        "  padding: 0px;"
        "}"
        "QToolButton:hover {"
        "  border-color: #666666;"
        "  color: #ffffff;"
        "}"
        "QToolButton:checked {"
        "  background-color: #2b5278;"
        "  color: #ffffff;"
        "  border: 1px solid #3a8ee6;"
        "}"
        "QToolButton::menu-indicator {"
        "  image: none;"
        "  width: 0px;"
        "}"
    )

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName(SEARCH_BAR_OBJECT_NAME)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)

        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(3)

        self.search_edit = QtWidgets.QLineEdit(self)
        self.search_edit.setPlaceholderText("搜索参数（中/英/拼音）")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMinimumWidth(80)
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
        self.count_label.setStyleSheet("color: #98a6b8; font-size: 11px; padding: 0px 2px;")
        self.count_label.setVisible(False)
        layout.addWidget(self.count_label)

        self._notice_timer = QtCore.QTimer(self)
        self._notice_timer.setSingleShot(True)
        self._notice_timer.setInterval(2000)
        self._notice_timer.timeout.connect(self._clear_temp_notice)
        self._has_temp_notice = False

        self.modified_btn = QtWidgets.QToolButton(self)
        self.modified_btn.setText("改")
        self.modified_btn.setCheckable(True)
        self.modified_btn.setFixedSize(22, 22)
        self.modified_btn.setToolTip("仅看已修改参数（含函数驱动参数，可与搜索词叠加）")
        self.modified_btn.setStyleSheet(self._BTN_STYLE)
        self.modified_btn.toggled.connect(self.modifiedToggled.emit)
        layout.addWidget(self.modified_btn)

        pin_default = bool(_load_prefs().get("pin_query", True))
        self.pin_query_btn = QtWidgets.QToolButton(self)
        self.pin_query_btn.setCheckable(True)
        self.pin_query_btn.setChecked(pin_default)
        self.pin_query_btn.setFixedSize(22, 22)
        self.pin_query_btn.setStyleSheet(self._BTN_STYLE)
        self._update_pin_btn_ui(pin_default)
        self.pin_query_btn.toggled.connect(self._on_pin_toggled)
        layout.addWidget(self.pin_query_btn)

        self.tools_btn = QtWidgets.QToolButton(self)
        self.tools_btn.setText("▾")
        self.tools_btn.setFixedSize(22, 22)
        self.tools_btn.setToolTip("常用筛选词、搜索历史与自定义词典")
        self.tools_btn.setPopupMode(QtWidgets.QToolButton.InstantPopup)
        self.tools_btn.setStyleSheet(self._BTN_STYLE)
        self._tools_menu = QtWidgets.QMenu(self.tools_btn)
        self._tools_menu.setStyleSheet(
            "QMenu { background-color: #2b2b2b; color: #e0e0e0; border: 1px solid #484848; }"
            "QMenu::item { padding: 4px 18px 4px 12px; }"
            "QMenu::item:selected { background-color: #3a8ee6; color: #ffffff; }"
            "QMenu::separator { height: 1px; background: #404040; margin: 3px 6px; }"
        )
        self._tools_menu.aboutToShow.connect(self._rebuild_tools_menu)
        self.tools_btn.setMenu(self._tools_menu)
        layout.addWidget(self.tools_btn)

        self.setStyleSheet(
            f"QWidget#{SEARCH_BAR_OBJECT_NAME} {{"
            "  background-color: #2c2c2c;"
            "  border-bottom: 1px solid #1e1e1e;"
            "}"
        )

    def _update_pin_btn_ui(self, pinned: bool) -> None:
        if pinned:
            self.pin_query_btn.setText("留")
            self.pin_query_btn.setToolTip("切换节点时保留当前搜索词（点击切换为自动清空）")
        else:
            self.pin_query_btn.setText("清")
            self.pin_query_btn.setToolTip("切换节点时自动清空搜索词（点击切换为保留）")

    def _on_pin_toggled(self, checked: bool) -> None:
        self._update_pin_btn_ui(checked)
        prefs = _load_prefs()
        prefs["pin_query"] = bool(checked)
        _save_prefs(prefs)
        self.pinQueryToggled.emit(checked)

    def _rebuild_tools_menu(self) -> None:
        self._tools_menu.clear()

        quick_menu = self._tools_menu.addMenu("常用词快速填入")
        for tag in _QUICK_FILTER_TAGS:
            act = quick_menu.addAction(tag)
            act.triggered.connect(lambda _chk=False, t=tag: self._apply_quick_query(t))

        hist_menu = self._tools_menu.addMenu("最近搜索历史")
        recent = list(_load_prefs().get("recent_queries", []))  # type: ignore[arg-type]
        if recent:
            for item in recent:
                act = hist_menu.addAction(item)
                act.triggered.connect(lambda _chk=False, t=item: self._apply_quick_query(t))
            hist_menu.addSeparator()
            clr = hist_menu.addAction("清空搜索历史")
            clr.triggered.connect(self._clear_history)
        else:
            empty_act = hist_menu.addAction("（暂无记录）")
            empty_act.setEnabled(False)

        self._tools_menu.addSeparator()
        act_manage_dict = self._tools_menu.addAction("自定义同义词管理...")
        act_manage_dict.triggered.connect(self.manageCustomAliasesRequested.emit)

    def _apply_quick_query(self, text: str) -> None:
        self.search_edit.setText(text)
        self.search_edit.setFocus()

    def _clear_history(self) -> None:
        prefs = _load_prefs()
        prefs["recent_queries"] = []
        _save_prefs(prefs)

    def show_temp_notice(self, text: str) -> None:
        self._has_temp_notice = True
        self.count_label.setStyleSheet("color: #7cc5ff; font-size: 11px; padding: 0px 2px;")
        self.count_label.setText(text)
        self.count_label.setVisible(True)
        self._notice_timer.start()

    def _clear_temp_notice(self) -> None:
        self._has_temp_notice = False
        if not self.search_edit.text().strip() and not self.modified_btn.isChecked():
            self.count_label.setVisible(False)
            self.count_label.setText("")

    def set_match_stats(self, matched: int, total: int, has_filter: bool) -> None:
        if not has_filter:
            if not self._has_temp_notice:
                self.count_label.setVisible(False)
                self.count_label.setText("")
            return
        self._has_temp_notice = False
        self.count_label.setVisible(True)
        if matched == 0 and total > 0:
            self.count_label.setStyleSheet("color: #e68a6a; font-size: 11px; padding: 0px 2px;")
        else:
            self.count_label.setStyleSheet("color: #8fd19e; font-size: 11px; padding: 0px 2px;")
        self.count_label.setText(f"{matched}/{total}")


class _AttachedPropertiesPanel(QtCore.QObject):
    """绑定单个 Properties ComponentWidget，负责置顶栏保活、树变化监听与过滤执行。"""

    BAR_HEIGHT = 34

    def __init__(
        self,
        component: QtWidgets.QWidget,
        cpp_ptr: int = 0,
        ui_mgr=None,
        parent: Optional[QtCore.QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._ui_mgr = ui_mgr
        self._ptr = cpp_ptr or (int(shiboken6.getCppPointer(component)[0]) if _is_alive(component) else 0)
        self.component: Optional[QtWidgets.QWidget] = component
        comp_before_bar = _is_alive(self.component)
        # 先以 parent=None 构造再挂入，避免部分 Designer C++ 包装对象作 parent 触发 RuntimeError
        self.bar = _PinnedParamSearchBar(None)
        self._connect_bar_signals()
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
        _diag_log(f"__init__ ptr={hex(self._ptr)}: {self._diag_state}; {self._describe_component()}", verbose_only=True)

        self._observed_objects: "weakref.WeakSet[QtCore.QObject]" = weakref.WeakSet()
        self._cleaned_up = False
        self._is_filtering = False
        self._logged_rebind = False
        self._watched_scroll_content_ptr: int = 0
        self._last_node_key: Optional[str] = None
        self._has_node_baseline = False
        self._cached_sd_node = None
        self._cached_page_sig: frozenset[str] = frozenset()
        self._cached_dock_title: str = ""
        self._sd_modified_keys: Set[str] = set()
        self._sd_modified_labels: List[str] = []
        self._pin_mode: str = ""
        self._pin_host: Optional[QtWidgets.QWidget] = None
        self._dock_host: Optional[QtWidgets.QWidget] = None
        self._orig_scroll_margins: Optional[QtCore.QMargins] = None
        self._orig_comp_margins: Optional[QtCore.QMargins] = None

        self._debounce_timer = QtCore.QTimer(self)
        self._debounce_timer.setSingleShot(True)
        self._debounce_timer.setInterval(45)
        self._debounce_timer.timeout.connect(self.apply_filter)

        self._history_timer = QtCore.QTimer(self)
        self._history_timer.setSingleShot(True)
        self._history_timer.setInterval(900)
        self._history_timer.timeout.connect(self._commit_query_history)

        ok, detail = self._ensure_bar_pinned()
        if not ok:
            if _is_alive(self.bar):
                self.bar.deleteLater()
            raise RuntimeError(detail or "未能将搜索栏挂入属性面板布局")
        logger.info("已挂载属性面板搜索栏: %s", detail)
        _diag_log(f"ATTACH_OK ptr={hex(self._ptr)}: {detail}", verbose_only=True)
        init_node, node_key, _, _, _ = _collect_sd_node_state(
            self._ui_mgr,
            dock_title=self._current_dock_title(),
        )
        if init_node is not None:
            self._cached_sd_node = init_node
            self._cached_dock_title = self._current_dock_title()
            self._cached_page_sig = _extract_page_labels_sig(self.component)
        if node_key is not None:
            self._last_node_key = node_key
            self._has_node_baseline = True
        self._setup_event_watchers()

    def _current_dock_title(self) -> str:
        if _is_alive(self._dock_host):
            try:
                return (self._dock_host.windowTitle() or "").strip()  # type: ignore[union-attr]
            except Exception:
                pass
        return ""

    def _connect_bar_signals(self) -> None:
        if not _is_alive(self.bar):
            return
        self.bar.queryChanged.connect(self._on_query_changed)
        self.bar.modifiedToggled.connect(self._on_modified_toggled)
        self.bar.manageCustomAliasesRequested.connect(self._open_custom_aliases_dialog)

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
                    w = self._pin_host.widget()
                    if _is_alive(w):
                        self._watched_scroll_content_ptr = int(shiboken6.getCppPointer(w)[0])
                        self._install_watchers_recursively(w)
                    else:
                        self._watched_scroll_content_ptr = 0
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

    def _check_node_switch_and_auto_clear(self, content_changed: bool = False) -> None:
        """检测节点切换：更新缓存节点；若处于「自动清空」模式，切到新节点时清空旧搜索词。"""
        if self._cleaned_up or not _is_alive(self.bar):
            return
        cur_title = self._current_dock_title()
        cur_sig = _extract_page_labels_sig(self.component)
        node, new_key, _, _, _ = _collect_sd_node_state(
            self._ui_mgr,
            fallback_node=self._cached_sd_node,
            dock_title=cur_title,
            page_sig=cur_sig,
            cached_sig=self._cached_page_sig,
            cached_title=self._cached_dock_title,
        )
        if node is not None:
            self._cached_sd_node = node
            self._cached_dock_title = cur_title
            if cur_sig:
                self._cached_page_sig = cur_sig
        elif content_changed or (self._cached_dock_title and cur_title and cur_title != self._cached_dock_title):
            self._cached_sd_node = None
            self._cached_page_sig = frozenset()
            self._cached_dock_title = ""

        switched = False
        if new_key is not None:
            if self._has_node_baseline and new_key != self._last_node_key:
                switched = True
            self._last_node_key = new_key
            self._has_node_baseline = True
        elif content_changed:
            switched = True

        if switched and not self.bar.pin_query_btn.isChecked() and self.bar.search_edit.text().strip():
            self.bar.search_edit.clear()

    def ensure_pinned(self) -> None:
        if self._cleaned_up or not _is_alive(self.component) or not _is_alive(self.bar):
            return
        self._ensure_bar_pinned()
        content_changed = False
        if self._pin_mode == "dock_scroll_overlay" and isinstance(self._pin_host, QtWidgets.QScrollArea):
            w = self._pin_host.widget()
            if _is_alive(w):
                w_ptr = int(shiboken6.getCppPointer(w)[0])
                if w_ptr != self._watched_scroll_content_ptr:
                    content_changed = self._watched_scroll_content_ptr != 0
                    self._watched_scroll_content_ptr = w_ptr
                    self._install_watchers_recursively(w)
            else:
                self._watched_scroll_content_ptr = 0
        self._check_node_switch_and_auto_clear(content_changed=content_changed)
        if self.bar.modified_btn.isChecked():
            self.apply_filter()

    def _apply_scroll_viewport_margin(self, sa: QtWidgets.QAbstractScrollArea) -> None:
        """幂等应用顶部 BAR_HEIGHT 视口边距，避免重复叠加。"""
        om = self._resolve_base_scroll_margins(sa)
        self._orig_scroll_margins = om
        target_top = om.top() + self.BAR_HEIGHT
        if sa.viewportMargins().top() != target_top:
            sa.setViewportMargins(om.left(), target_top, om.right(), om.bottom())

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
                target_geom = QtCore.QRect(pos.x(), pos.y(), w, self.BAR_HEIGHT)
                target_vis = self.component.isVisible() and self._pin_host.isVisible()
                geom_changed = self.bar.geometry() != target_geom
                vis_changed = self.bar.isVisible() != target_vis
                if geom_changed:
                    self.bar.setGeometry(target_geom)
                if vis_changed:
                    self.bar.setVisible(target_vis)
                if geom_changed or vis_changed:
                    self.bar.raise_()
                return
        target_geom = QtCore.QRect(0, 0, w, self.BAR_HEIGHT)
        target_vis = self.component.isVisible()
        if self.bar.geometry() != target_geom:
            self.bar.setGeometry(target_geom)
        if self.bar.isVisible() != target_vis:
            self.bar.setVisible(target_vis)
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
                self._apply_scroll_viewport_margin(main_sa)
                if self.bar.parentWidget() is not dock_host:
                    self.bar.setParent(dock_host)
                if not _is_alive(self.bar):
                    _diag_log(f"BAR_DIED_IN_DOCK_HOST ptr={hex(self._ptr)}, dock={_cpp_class_name(dock_host)}")
                    win_host = self.component.window()
                    if _is_alive(win_host) and win_host is not dock_host and win_host is not self.component:
                        self.bar = _PinnedParamSearchBar(win_host)
                        self._connect_bar_signals()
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
                self._apply_scroll_viewport_margin(main_sa)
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
                if _is_alive(self.bar) and _is_alive(self.bar.search_edit):
                    if self.bar.search_edit.text().strip() or self.bar.modified_btn.isChecked():
                        self._debounce_timer.start()
            except RuntimeError:
                return False
        return False

    def _on_query_changed(self, text: str) -> None:
        if text.strip():
            self._history_timer.start()
        else:
            self._history_timer.stop()
        self.apply_filter()

    def _on_modified_toggled(self, checked: bool) -> None:
        self._diag_next_modified = bool(checked)
        self.apply_filter()

    def _commit_query_history(self) -> None:
        if self._cleaned_up or not _is_alive(self.bar):
            return
        q = self.bar.search_edit.text().strip()
        if q:
            _add_recent_query(q)

    def _open_custom_aliases_dialog(self) -> None:
        parent_win = self.component.window() if _is_alive(self.component) else None
        dlg = _CustomAliasesDialog(parent_win)
        dlg.exec()
        if dlg.changed:
            if _is_alive(self.bar):
                self.bar.show_temp_notice("词典已更新")
            self.apply_filter()

    def _set_matched_highlight(self, pw_widget: QtWidgets.QWidget, lbl: Optional[QtWidgets.QLabel], highlighted: bool) -> None:
        target: Optional[QtWidgets.QWidget] = lbl if _is_alive(lbl) else pw_widget
        if not _is_alive(target):
            return
        assert target is not None
        try:
            was_hl = bool(target.property(_PROP_HIGHLIGHTED))
            if highlighted:
                if not was_hl:
                    target.setProperty(_PROP_ORIG_STYLE, target.styleSheet() or "")
                    target.setProperty(_PROP_HIGHLIGHTED, True)
                    orig = str(target.property(_PROP_ORIG_STYLE) or "")
                    target.setStyleSheet(
                        f"{orig}\nQLabel {{ color: #ffe08a; border-left: 3px solid #3a8ee6; padding-left: 9px; }}"
                        if isinstance(target, QtWidgets.QLabel)
                        else f"{orig}\nborder-left: 3px solid #3a8ee6;"
                    )
            else:
                if was_hl:
                    orig = str(target.property(_PROP_ORIG_STYLE) or "")
                    target.setStyleSheet(orig)
                    target.setProperty(_PROP_HIGHLIGHTED, None)
                    target.setProperty(_PROP_ORIG_STYLE, None)
        except Exception:
            pass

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
            try:
                if bool(w.property(_PROP_HIGHLIGHTED)):
                    orig = str(w.property(_PROP_ORIG_STYLE) or "")
                    w.setStyleSheet(orig)
                    w.setProperty(_PROP_HIGHLIGHTED, None)
                    w.setProperty(_PROP_ORIG_STYLE, None)
            except Exception:
                pass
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
        modified_only: bool,
        ancestor_matched: bool,
    ) -> Tuple[bool, int, int]:
        """
        递归评估并更新容器内 WidgetGroup / PropertyWidget / PropertyWidgetContainer 的可见性。
        返回: (当前子树内是否存在命中项, 命中叶子参数数, 可见叶子参数总数)
        """
        any_match = False
        matched_cnt = 0
        total_cnt = 0
        has_query = bool(query)

        # 按直接子控件向下遍历（若中间有匿名 QWidget 布局包装层则透传）
        for child in container.findChildren(QtWidgets.QWidget, options=QtCore.Qt.FindDirectChildrenOnly):
            if not _is_alive(child) or child is self.bar:
                continue

            if _is_class_or_match(child, CLASS_WIDGET_GROUP, "group"):
                if self._should_skip_natively_hidden(child):
                    continue
                grp_title, grp_body, min_btn = _extract_group_title(child)
                grp_query_match = (not has_query) or ancestor_matched or match_parameter_label(query, grp_title)
                grp_ancestor_for_kids = (ancestor_matched or (has_query and match_parameter_label(query, grp_title)))
                if grp_body is not None and _is_alive(grp_body):
                    was_collapsed = grp_body.isHidden()
                    sub_match, sub_m, sub_t = self._filter_subtree(
                        grp_body, query, modified_only, grp_ancestor_for_kids
                    )
                    matched_cnt += sub_m
                    total_cnt += sub_t
                    # 仅看已修改模式下，只有子孙实际存在已修改项才展示该组；常规搜索允许组名直接命中
                    show_group = sub_match if modified_only else (grp_query_match or sub_match)
                    self._set_hidden_by_us(child, not show_group)
                    if show_group:
                        any_match = True
                        if was_collapsed and min_btn is not None:
                            try:
                                min_btn.click()
                                child.setProperty(_PROP_AUTO_EXPANDED, True)
                            except Exception:
                                pass
                else:
                    show_group = False if modified_only else grp_query_match
                    self._set_hidden_by_us(child, not show_group)
                    if show_group:
                        any_match = True
                continue

            if _is_class_or_match(child, CLASS_PROPERTY_WIDGET, "prop"):
                if self._should_skip_natively_hidden(child):
                    continue
                pw_label, pw_lbl_widget = _extract_property_label_widget(child)
                pw_direct_query = has_query and match_parameter_label(query, pw_label)
                pw_query_pass = (not has_query) or ancestor_matched or pw_direct_query
                pw_mod_pass = (not modified_only) or _is_property_widget_modified(
                    child, pw_label, self._sd_modified_keys, self._sd_modified_labels
                )
                pw_self_show = pw_query_pass and pw_mod_pass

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
                        nm, n_m, n_t = self._filter_subtree(nc, query, modified_only, pw_query_pass)
                        matched_cnt += n_m
                        total_cnt += n_t
                        self._set_hidden_by_us(nc, not nm)
                        if nm:
                            sub_match = True
                else:
                    total_cnt += 1
                    if pw_self_show:
                        matched_cnt += 1

                show_pw = pw_self_show or sub_match
                self._set_hidden_by_us(child, not show_pw)
                # 视觉高亮：直接命中搜索词或处于仅看已修改模式下命中的项
                should_hl = show_pw and (pw_direct_query or (modified_only and pw_mod_pass and not has_query))
                self._set_matched_highlight(child, pw_lbl_widget, should_hl)
                if show_pw:
                    any_match = True
                continue

            if _is_class_or_match(child, CLASS_PROPERTY_CONTAINER, "container"):
                if self._should_skip_natively_hidden(child):
                    continue
                sub_m_flag, sub_m, sub_t = self._filter_subtree(child, query, modified_only, ancestor_matched)
                matched_cnt += sub_m
                total_cnt += sub_t
                self._set_hidden_by_us(child, not sub_m_flag)
                if sub_m_flag:
                    any_match = True
                continue

            # 普通布局包装容器（例如 QScrollArea、viewport 等）继续递归往下找
            sub_m_flag, sub_m, sub_t = self._filter_subtree(child, query, modified_only, ancestor_matched)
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
        modified_only = self.bar.modified_btn.isChecked()
        has_filter = bool(query) or modified_only
        self._is_filtering = True
        try:
            if not has_filter:
                self._restore_all()
                self.bar.set_match_stats(0, 0, has_filter=False)
                return

            diag_mod = bool(getattr(self, "_diag_next_modified", False))
            self._diag_next_modified = False
            if modified_only:
                cur_title = self._current_dock_title()
                cur_sig = _extract_page_labels_sig(self.component)
                used_node, _, self._sd_modified_keys, self._sd_modified_labels, mod_diag = _collect_sd_node_state(
                    self._ui_mgr,
                    fallback_node=self._cached_sd_node,
                    dock_title=cur_title,
                    page_sig=cur_sig,
                    cached_sig=self._cached_page_sig,
                    cached_title=self._cached_dock_title,
                    collect_diag=diag_mod and _VERBOSE_DIAG,
                )
                if used_node is not None:
                    self._cached_sd_node = used_node
                    self._cached_dock_title = cur_title
                    if cur_sig:
                        self._cached_page_sig = cur_sig
            else:
                self._sd_modified_keys = set()
                self._sd_modified_labels = []
                mod_diag = []

            _, matched, total = self._filter_subtree(
                self.component, query, modified_only=modified_only, ancestor_matched=False
            )
            self.bar.set_match_stats(matched, total, has_filter=True)
            if diag_mod and _VERBOSE_DIAG:
                _diag_log(
                    f"MOD_TOGGLE_DIAG matched={matched}/{total}, keys={sorted(self._sd_modified_keys)[:25]}; "
                    + " | ".join(mod_diag[:25])
                )
        finally:
            self._is_filtering = False

    def cleanup(self) -> None:
        self._cleaned_up = True
        try:
            self._debounce_timer.stop()
            self._history_timer.stop()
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
        self._scan_count = 0
        self._last_tl_count = 0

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

        tl_changed = len(roots) != self._last_tl_count
        self._last_tl_count = len(roots)
        full_scan = (not self._panels) or tl_changed or (self._scan_count % 10 == 0)
        self._scan_count += 1

        for root in roots:
            if isinstance(root, QtWidgets.QMainWindow) and not full_scan:
                # 常规周期仅扫描 QDockWidget 子树，避免每 300ms 遍历全软件数千个无关控件
                candidates: List[QtWidgets.QWidget] = []
                for dock in root.findChildren(QtWidgets.QDockWidget):
                    if not _is_alive(dock):
                        continue
                    w_inner = dock.widget()
                    if _is_alive(w_inner):
                        candidates.append(w_inner)
                    candidates.extend(
                        c for c in dock.findChildren(QtWidgets.QWidget, options=QtCore.Qt.FindDirectChildrenOnly) if _is_alive(c)
                    )
            else:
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
                        _diag_log(f"REBIND_PANEL ptr={hex(ptr)} (后续同面板静默重绑定)", verbose_only=True)
                    panel.rebind_wrappers(live_comp)
                panel.ensure_pinned()

        # 绑定新出现的 Properties 面板（单个控件异常绝不影响其他面板）
        for ptr, comp in live_by_ptr.items():
            if ptr in self._panels:
                continue
            try:
                attached = _AttachedPropertiesPanel(comp, cpp_ptr=ptr, ui_mgr=self._ui_mgr, parent=self)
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
