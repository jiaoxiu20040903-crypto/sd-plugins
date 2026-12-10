# -*- coding: utf-8 -*-
"""
官方中英原子节点对照表、内置库节点关键词表、个人设置/别名与控件探针诊断窗口
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable, Dict, List, Optional

from PySide6 import QtCore, QtGui, QtWidgets

from .official_dict import OfficialBilingualDictionary, normalize_key
from .user_config import PluginSettings

if TYPE_CHECKING:
    from .library_keywords import LibraryKeywordDictionary
    from .user_config import PluginUserStore


class OfficialReferenceDialog(QtWidgets.QDialog):
    """查看官方中英对照、506 个内置 .sbs 库节点检索词、编辑个人设置/别名与诊断控件树。"""

    def __init__(
        self,
        dictionary: OfficialBilingualDictionary,
        lib_dict: Optional["LibraryKeywordDictionary"] = None,
        user_store: Optional["PluginUserStore"] = None,
        get_diag_text: Optional[Callable[[], str]] = None,
        probe_cursor_fn: Optional[Callable[[], str]] = None,
        initial_tab: int = 0,
        parent: Optional[QtWidgets.QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._dict = dictionary
        self._lib_dict = lib_dict
        self._user_store = user_store
        self._get_diag_text = get_diag_text
        self._probe_cursor_fn = probe_cursor_fn
        self._probe_countdown = 0
        self._probe_timer = QtCore.QTimer(self)
        self._probe_timer.setInterval(1000)
        self._probe_timer.timeout.connect(self._on_probe_tick)

        self.setWindowTitle("SD 双语节点搜索 — 对照表、偏好设置与诊断")
        self.resize(820, 580)

        root = QtWidgets.QVBoxLayout(self)
        self._tabs = QtWidgets.QTabWidget(self)
        root.addWidget(self._tabs)

        self._build_official_tab()
        self._build_library_tab()
        self._build_settings_tab()
        self._build_diag_tab()

        self.switch_to_tab(initial_tab)

    def switch_to_tab(self, index: int) -> None:
        if 0 <= index < self._tabs.count():
            self._tabs.setCurrentIndex(index)

    def start_cursor_probe(self) -> None:
        self.switch_to_tab(3)
        if self._probe_cursor_fn is None:
            return
        self._probe_countdown = 3
        self._probe_btn.setEnabled(False)
        self._probe_btn.setText("请将鼠标移至目标面板 (3s)...")
        self._probe_timer.start()

    # ------------------------------------------------------------------
    # Tab 1: 官方 111 条原子对照
    # ------------------------------------------------------------------
    def _build_official_tab(self) -> None:
        tab = QtWidgets.QWidget(self)
        layout = QtWidgets.QVBoxLayout(tab)

        self._filter_edit = QtWidgets.QLineEdit(tab)
        self._filter_edit.setPlaceholderText("筛选官方对照表（输入官方中文、官方英文、缩写或拼音首字母）...")
        layout.addWidget(self._filter_edit)

        self._table = QtWidgets.QTableWidget(tab)
        self._table.setColumnCount(4)
        self._table.setHorizontalHeaderLabels(["图类型", "官方英文", "官方中文", "拼音首字母 / 英文缩写"])
        self._table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self._table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self._table.horizontalHeader().setStretchLastSection(True)
        self._table.setColumnWidth(0, 105)
        self._table.setColumnWidth(1, 210)
        self._table.setColumnWidth(2, 160)
        layout.addWidget(self._table, 1)

        src_desc = str(self._dict.qm_source_path) if self._dict.qm_source_path else "内置 14.1.0 官方核对表"
        self._info_label = QtWidgets.QLabel(f"翻译来源：{src_desc}（严格不强译库节点）", tab)
        layout.addWidget(self._info_label)
        self._tabs.addTab(tab, f"官方原子对照（{len(self._dict.entries)} 项）")

        self._filter_edit.textChanged.connect(self._populate_table)
        self._populate_table("")

    def _populate_table(self, query: str) -> None:
        q = normalize_key(query)
        rows = []
        for e in self._dict.entries:
            hints = list(e.pinyin_init)
            if e.en_acronym and e.en_acronym not in hints:
                hints.append(e.en_acronym)
            hint_str = " / ".join(hints)
            if q:
                hay = normalize_key(
                    f"{e.graph_type} {e.en_name} {e.zh_name} {' '.join(e.pinyin_full)} {hint_str}"
                )
                if q not in hay:
                    continue
            rows.append((e.graph_type, e.en_name, e.zh_name, hint_str))

        self._table.setUpdatesEnabled(False)
        try:
            self._table.setRowCount(len(rows))
            for r, (gtype, en, zh, hints) in enumerate(rows):
                self._table.setItem(r, 0, QtWidgets.QTableWidgetItem(gtype))
                self._table.setItem(r, 1, QtWidgets.QTableWidgetItem(en))
                self._table.setItem(r, 2, QtWidgets.QTableWidgetItem(zh))
                self._table.setItem(r, 3, QtWidgets.QTableWidgetItem(hints))
        finally:
            self._table.setUpdatesEnabled(True)

    # ------------------------------------------------------------------
    # Tab 2: 506 个内置 .sbs 库节点纯检索关键词
    # ------------------------------------------------------------------
    def _build_library_tab(self) -> None:
        tab = QtWidgets.QWidget(self)
        layout = QtWidgets.QVBoxLayout(tab)

        self._lib_filter_edit = QtWidgets.QLineEdit(tab)
        self._lib_filter_edit.setPlaceholderText("筛选内置 .sbs 库节点（例如：倒角 / dj / 砖 / 斜坡模糊 / bevel）...")
        layout.addWidget(self._lib_filter_edit)

        self._lib_table = QtWidgets.QTableWidget(tab)
        self._lib_table.setColumnCount(3)
        self._lib_table.setHorizontalHeaderLabels(["原生英文名（保持不变）", "中文检索关键词", "拼音首字母提示"])
        self._lib_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self._lib_table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self._lib_table.horizontalHeader().setStretchLastSection(True)
        self._lib_table.setColumnWidth(0, 230)
        self._lib_table.setColumnWidth(1, 310)
        layout.addWidget(self._lib_table, 1)

        note = QtWidgets.QLabel(
            "说明：内置 .sbs 库节点界面仍保留原生英文名，此处关键词仅用于后台中文/拼音意图召回。",
            tab,
        )
        layout.addWidget(note)

        lib_count = len(self._lib_dict.entries) if self._lib_dict is not None else 0
        self._tabs.addTab(tab, f"库节点检索词（{lib_count} 项）")

        self._lib_filter_edit.textChanged.connect(self._populate_lib_table)
        self._populate_lib_table("")

    def _populate_lib_table(self, query: str) -> None:
        if self._lib_dict is None:
            self._lib_table.setRowCount(0)
            return
        q = normalize_key(query)
        rows = []
        for e in self._lib_dict.entries:
            kws_str = " · ".join(e.keywords)
            py_str = " / ".join(e.pinyin_init[:5])
            if q:
                hay = normalize_key(f"{e.en_name} {kws_str} {' '.join(e.pinyin_full)} {py_str}")
                if q not in hay:
                    continue
            rows.append((e.en_name, kws_str, py_str))

        self._lib_table.setUpdatesEnabled(False)
        try:
            self._lib_table.setRowCount(len(rows))
            for r, (en, kws_str, py_str) in enumerate(rows):
                self._lib_table.setItem(r, 0, QtWidgets.QTableWidgetItem(en))
                self._lib_table.setItem(r, 1, QtWidgets.QTableWidgetItem(kws_str))
                self._lib_table.setItem(r, 2, QtWidgets.QTableWidgetItem(py_str))
        finally:
            self._lib_table.setUpdatesEnabled(True)

    # ------------------------------------------------------------------
    # Tab 3: 设置与个人自定义别名
    # ------------------------------------------------------------------
    def _build_settings_tab(self) -> None:
        tab = QtWidgets.QWidget(self)
        layout = QtWidgets.QVBoxLayout(tab)

        opts_box = QtWidgets.QGroupBox("检索行为与开关设置", tab)
        opts_grid = QtWidgets.QGridLayout(opts_box)

        self._chk_sbs = QtWidgets.QCheckBox("启用内置 .sbs 库节点中文关键词检索（保持原生英文名不强译）", opts_box)
        self._chk_alias = QtWidgets.QCheckBox("启用个人自定义别名速记词典", opts_box)
        self._chk_mru = QtWidgets.QCheckBox("启用最近/高频使用智能置顶 (MRU)", opts_box)
        self._chk_sec = QtWidgets.QCheckBox("在列表/卡片右侧显示双语或 [检索词] 副标题", opts_box)
        self._chk_pinyin = QtWidgets.QCheckBox("启用拼音全拼与声母首字母检索", opts_box)
        self._chk_shelf = QtWidgets.QCheckBox("启用主界面「库」面板双语融合视图", opts_box)
        self._chk_hl = QtWidgets.QCheckBox("启用节点图工具栏画布高亮与 Ctrl+Enter 全选", opts_box)

        opts_grid.addWidget(self._chk_sbs, 0, 0)
        opts_grid.addWidget(self._chk_alias, 0, 1)
        opts_grid.addWidget(self._chk_mru, 1, 0)
        opts_grid.addWidget(self._chk_sec, 1, 1)
        opts_grid.addWidget(self._chk_pinyin, 2, 0)
        opts_grid.addWidget(self._chk_shelf, 2, 1)
        opts_grid.addWidget(self._chk_hl, 3, 0)

        latin_row = QtWidgets.QHBoxLayout()
        latin_row.addWidget(QtWidgets.QLabel("英文/拼音最小触发长度：", opts_box))
        self._combo_min_latin = QtWidgets.QComboBox(opts_box)
        self._combo_min_latin.addItem("2 个字符起（推荐，减少单字母噪声）", 2)
        self._combo_min_latin.addItem("1 个字符起（输入单个字母立即匹配）", 1)
        latin_row.addWidget(self._combo_min_latin)
        latin_row.addStretch(1)
        opts_grid.addLayout(latin_row, 3, 1)

        layout.addWidget(opts_box)

        alias_box = QtWidgets.QGroupBox("个人自定义别名（节点名 → 英文逗号分隔的速记词，例如: Directional Warp → dw, fx）", tab)
        alias_lay = QtWidgets.QVBoxLayout(alias_box)

        self._alias_table = QtWidgets.QTableWidget(alias_box)
        self._alias_table.setColumnCount(2)
        self._alias_table.setHorizontalHeaderLabels(["节点原生英文或官方中文名", "自定义别名（多个用逗号分隔）"])
        self._alias_table.horizontalHeader().setStretchLastSection(True)
        self._alias_table.setColumnWidth(0, 260)
        alias_lay.addWidget(self._alias_table, 1)

        alias_btns = QtWidgets.QHBoxLayout()
        add_btn = QtWidgets.QPushButton("新增别名行", alias_box)
        del_btn = QtWidgets.QPushButton("删除选中行", alias_box)
        add_btn.clicked.connect(self._on_add_alias_row)
        del_btn.clicked.connect(self._on_del_alias_row)
        alias_btns.addWidget(add_btn)
        alias_btns.addWidget(del_btn)
        alias_btns.addStretch(1)
        alias_lay.addLayout(alias_btns)
        layout.addWidget(alias_box, 1)

        bottom_row = QtWidgets.QHBoxLayout()
        reset_mru_btn = QtWidgets.QPushButton("清空常用频次 (MRU)", tab)
        open_dir_btn = QtWidgets.QPushButton("打开配置目录", tab)
        reset_def_btn = QtWidgets.QPushButton("恢复默认设置", tab)
        save_btn = QtWidgets.QPushButton("保存并应用", tab)
        save_btn.setDefault(True)

        reset_mru_btn.clicked.connect(self._on_reset_mru)
        open_dir_btn.clicked.connect(self._on_open_config_dir)
        reset_def_btn.clicked.connect(self._on_reset_defaults)
        save_btn.clicked.connect(self._on_save_settings)

        bottom_row.addWidget(reset_mru_btn)
        bottom_row.addWidget(open_dir_btn)
        bottom_row.addWidget(reset_def_btn)
        bottom_row.addStretch(1)
        bottom_row.addWidget(save_btn)
        layout.addLayout(bottom_row)

        self._tabs.addTab(tab, "设置与个人别名")
        self._load_settings_into_ui()

    def _load_settings_into_ui(self) -> None:
        if self._user_store is None:
            return
        st = self._user_store.settings
        self._chk_sbs.setChecked(st.enable_sbs_keywords)
        self._chk_alias.setChecked(st.enable_custom_aliases)
        self._chk_mru.setChecked(st.enable_mru)
        self._chk_sec.setChecked(st.show_secondary_label)
        self._chk_pinyin.setChecked(st.enable_pinyin)
        self._chk_shelf.setChecked(st.enable_shelf_hook)
        self._chk_hl.setChecked(st.enable_highlighter_hook)
        idx = 1 if st.min_latin_chars == 1 else 0
        self._combo_min_latin.setCurrentIndex(idx)

        aliases = self._user_store.custom_aliases
        self._alias_table.setRowCount(len(aliases))
        for r, (node_name, al_list) in enumerate(sorted(aliases.items())):
            self._alias_table.setItem(r, 0, QtWidgets.QTableWidgetItem(node_name))
            self._alias_table.setItem(r, 1, QtWidgets.QTableWidgetItem(", ".join(al_list)))

    def _on_add_alias_row(self) -> None:
        r = self._alias_table.rowCount()
        self._alias_table.insertRow(r)
        self._alias_table.setItem(r, 0, QtWidgets.QTableWidgetItem(""))
        self._alias_table.setItem(r, 1, QtWidgets.QTableWidgetItem(""))
        self._alias_table.editItem(self._alias_table.item(r, 0))

    def _on_del_alias_row(self) -> None:
        rows = sorted({idx.row() for idx in self._alias_table.selectedIndexes()}, reverse=True)
        for r in rows:
            self._alias_table.removeRow(r)

    def _on_reset_mru(self) -> None:
        if self._user_store is not None:
            self._user_store.reset_mru()
            QtWidgets.QMessageBox.information(self, "完成", "已清空近期节点使用频次统计。")

    def _on_open_config_dir(self) -> None:
        if self._user_store is None:
            return
        url = QtCore.QUrl.fromLocalFile(str(self._user_store.data_path.parent))
        QtGui.QDesktopServices.openUrl(url)

    def _on_reset_defaults(self) -> None:
        if self._user_store is None:
            return
        self._user_store.settings = PluginSettings()
        self._user_store.save()
        self._user_store.notify_changed()
        self._load_settings_into_ui()

    def _on_save_settings(self) -> None:
        if self._user_store is None:
            return
        st = self._user_store.settings
        st.enable_sbs_keywords = self._chk_sbs.isChecked()
        st.enable_custom_aliases = self._chk_alias.isChecked()
        st.enable_mru = self._chk_mru.isChecked()
        st.show_secondary_label = self._chk_sec.isChecked()
        st.enable_pinyin = self._chk_pinyin.isChecked()
        st.enable_shelf_hook = self._chk_shelf.isChecked()
        st.enable_highlighter_hook = self._chk_hl.isChecked()
        st.min_latin_chars = int(self._combo_min_latin.currentData() or 2)

        mapping: Dict[str, List[str]] = {}
        for r in range(self._alias_table.rowCount()):
            n_it = self._alias_table.item(r, 0)
            a_it = self._alias_table.item(r, 1)
            n_txt = n_it.text().strip() if n_it else ""
            a_txt = a_it.text().strip() if a_it else ""
            if n_txt and a_txt:
                parts = [p.strip() for p in a_txt.replace("，", ",").split(",") if p.strip()]
                if parts:
                    mapping[n_txt] = parts
        self._user_store.set_all_aliases(mapping)
        QtWidgets.QMessageBox.information(self, "已保存", "设置与个人别名已保存并立即生效。")

    # ------------------------------------------------------------------
    # Tab 4: 运行诊断日志与控件探针
    # ------------------------------------------------------------------
    def _build_diag_tab(self) -> None:
        tab = QtWidgets.QWidget(self)
        layout = QtWidgets.QVBoxLayout(tab)
        self._diag_edit = QtWidgets.QPlainTextEdit(tab)
        self._diag_edit.setReadOnly(True)
        layout.addWidget(self._diag_edit, 1)

        btn_row = QtWidgets.QHBoxLayout()
        self._probe_btn = QtWidgets.QPushButton("3 秒后抓取鼠标下控件快照", tab)
        self._probe_btn.setEnabled(self._probe_cursor_fn is not None)
        self._probe_btn.clicked.connect(self.start_cursor_probe)

        copy_btn = QtWidgets.QPushButton("复制诊断文本", tab)
        copy_btn.clicked.connect(self._on_copy_diag)

        refresh_btn = QtWidgets.QPushButton("刷新日志", tab)
        refresh_btn.clicked.connect(self._refresh_diag)

        btn_row.addWidget(self._probe_btn)
        btn_row.addStretch(1)
        btn_row.addWidget(copy_btn)
        btn_row.addWidget(refresh_btn)
        layout.addLayout(btn_row)

        self._tabs.addTab(tab, "诊断日志与控件探针")
        self._refresh_diag()

    def _on_probe_tick(self) -> None:
        self._probe_countdown -= 1
        if self._probe_countdown > 0:
            self._probe_btn.setText(f"请将鼠标移至目标面板 ({self._probe_countdown}s)...")
            return
        self._probe_timer.stop()
        self._probe_btn.setEnabled(True)
        self._probe_btn.setText("3 秒后抓取鼠标下控件快照")
        if self._probe_cursor_fn is not None:
            self._probe_cursor_fn()
            self._refresh_diag()

    def _on_copy_diag(self) -> None:
        cb = QtWidgets.QApplication.clipboard()
        if cb is not None:
            cb.setText(self._diag_edit.toPlainText())

    def _refresh_diag(self) -> None:
        if self._get_diag_text:
            self._diag_edit.setPlainText(
                self._get_diag_text() or "暂无日志（在节点图按 Space 弹出添加节点窗口后将记录挂载状态）。"
            )

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        self._probe_timer.stop()
        super().closeEvent(event)
