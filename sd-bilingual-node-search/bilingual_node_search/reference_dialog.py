# -*- coding: utf-8 -*-
"""
官方中英原子节点对照表与运行诊断日志窗口
仅展示 Designer 本机官方 substance_zh.qm 核对后的 111 个官方中英节点对照，
不含任何人工强译的库节点名称。
"""

from __future__ import annotations

from typing import Callable, Optional

from PySide6 import QtWidgets

from .official_dict import OfficialBilingualDictionary, normalize_key


class OfficialReferenceDialog(QtWidgets.QDialog):
    """查看官方中英节点对照与诊断日志。"""

    def __init__(
        self,
        dictionary: OfficialBilingualDictionary,
        get_diag_text: Optional[Callable[[], str]] = None,
        parent: Optional[QtWidgets.QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._dict = dictionary
        self._get_diag_text = get_diag_text

        self.setWindowTitle("官方中英文原子节点对照表（无强译）")
        self.resize(740, 520)

        root = QtWidgets.QVBoxLayout(self)
        tabs = QtWidgets.QTabWidget(self)
        root.addWidget(tabs)

        # --- Tab 1: 官方对照表 ---
        ref_tab = QtWidgets.QWidget(self)
        ref_layout = QtWidgets.QVBoxLayout(ref_tab)

        self._filter_edit = QtWidgets.QLineEdit(ref_tab)
        self._filter_edit.setPlaceholderText("筛选对照表（输入官方中文、官方英文、缩写或拼音首字母）...")
        ref_layout.addWidget(self._filter_edit)

        self._table = QtWidgets.QTableWidget(ref_tab)
        self._table.setColumnCount(4)
        self._table.setHorizontalHeaderLabels(["图类型", "官方英文", "官方中文", "拼音首字母 / 英文缩写"])
        self._table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self._table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self._table.horizontalHeader().setStretchLastSection(True)
        self._table.setColumnWidth(0, 105)
        self._table.setColumnWidth(1, 200)
        self._table.setColumnWidth(2, 160)
        ref_layout.addWidget(self._table, 1)

        src_desc = str(dictionary.qm_source_path) if dictionary.qm_source_path else "内置 14.1.0 官方核对表"
        self._info_label = QtWidgets.QLabel(f"翻译来源：{src_desc}", ref_tab)
        ref_layout.addWidget(self._info_label)
        tabs.addTab(ref_tab, "官方中英对照（111 项）")

        # --- Tab 2: 运行诊断日志 ---
        diag_tab = QtWidgets.QWidget(self)
        diag_layout = QtWidgets.QVBoxLayout(diag_tab)
        self._diag_edit = QtWidgets.QPlainTextEdit(diag_tab)
        self._diag_edit.setReadOnly(True)
        diag_layout.addWidget(self._diag_edit, 1)

        btn_row = QtWidgets.QHBoxLayout()
        btn_row.addStretch(1)
        refresh_btn = QtWidgets.QPushButton("刷新日志", diag_tab)
        refresh_btn.clicked.connect(self._refresh_diag)
        btn_row.addWidget(refresh_btn)
        diag_layout.addLayout(btn_row)
        tabs.addTab(diag_tab, "运行诊断日志")

        self._filter_edit.textChanged.connect(self._populate_table)
        self._populate_table("")
        self._refresh_diag()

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

        self._table.setRowCount(len(rows))
        for r, (gtype, en, zh, hints) in enumerate(rows):
            self._table.setItem(r, 0, QtWidgets.QTableWidgetItem(gtype))
            self._table.setItem(r, 1, QtWidgets.QTableWidgetItem(en))
            self._table.setItem(r, 2, QtWidgets.QTableWidgetItem(zh))
            self._table.setItem(r, 3, QtWidgets.QTableWidgetItem(hints))

    def _refresh_diag(self) -> None:
        if self._get_diag_text:
            self._diag_edit.setPlainText(
                self._get_diag_text() or "暂无日志（在节点图按 Space 弹出添加节点窗口后将记录挂载状态）。"
            )
