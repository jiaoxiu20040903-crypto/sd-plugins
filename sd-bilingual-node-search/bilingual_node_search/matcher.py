# -*- coding: utf-8 -*-
"""
官方中英双语 + 拼音跨语言匹配器
核心策略：
1. 仅对当前图上下文中实际存在官方中英对照的原子节点进行跨语言与拼音检索；
2. 如果用户输入的词本身就已经能被原生列表直接命中（如在中文界面输 "混合"，或在英文界面输 "blend"），
   则标记为 already_native_matched=True，不重复打扰原生体验；
3. 仅当存在“原生单语搜索搜不到，但通过另一语言或拼音能命中”的官方节点时，才返回结果展示在顶部补全栏！
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .official_dict import OfficialNodeEntry, normalize_key
from .pinyin_lite import contains_cjk


@dataclass
class OfficialSnapshotItem:
    """从原生弹窗/库面板空搜索列表捕获的单个官方双语原子节点。"""

    native_name: str
    entry: OfficialNodeEntry
    icon: Any = None
    tooltip: str = ""
    url: str = ""
    source_row: int = -1
    mime_payload: Dict[str, bytes] = field(default_factory=dict)

    @property
    def secondary_name(self) -> str:
        """返回与当前界面语言相反的另一官方语言名称。"""
        if contains_cjk(self.native_name):
            return self.entry.en_name
        return self.entry.zh_name


@dataclass
class BilingualHit:
    """单条跨语言/拼音命中结果。"""

    item: OfficialSnapshotItem
    score: float
    match_kind: str  # "en" / "zh" / "pinyin" / "acronym"


def _is_already_matched_natively(query: str, native_name: str) -> bool:
    """
    判断当前输入词是否已经能被 Designer 原生单语搜索直接命中该节点。
    若能直接命中，说明无需插件介入，直接把结果留给原生列表即可。
    """
    q = normalize_key(query)
    nat = normalize_key(native_name)
    if not q or not nat:
        return False
    tokens = [t for t in q.split(" ") if t]
    return all(t in nat for t in tokens)


def _score_token_on_entry(token: str, item: OfficialSnapshotItem) -> Tuple[float, str]:
    entry = item.entry
    en_low = normalize_key(entry.en_name)
    zh_low = normalize_key(entry.zh_name)
    best_score = 0.0
    best_kind = ""

    # 1. 官方中文匹配
    if contains_cjk(token):
        if token == zh_low:
            return 120.0, "zh"
        if zh_low.startswith(token):
            return 100.0 + 15.0 * (len(token) / max(len(zh_low), 1)), "zh"
        if token in zh_low:
            return 85.0 + 10.0 * (len(token) / max(len(zh_low), 1)), "zh"
        return 0.0, ""

    # 2. 官方英文匹配（整名、前缀、单词首部、子串、词首缩写）
    if token == en_low:
        best_score, best_kind = 120.0, "en"
    elif en_low.startswith(token):
        best_score = 98.0 + 15.0 * (len(token) / max(len(en_low), 1))
        best_kind = "en"
    elif token in en_low:
        pos = en_low.find(token)
        at_boundary = pos == 0 or not en_low[pos - 1].isalnum()
        score = (86.0 if at_boundary else 72.0) + 10.0 * (len(token) / max(len(en_low), 1))
        if score > best_score:
            best_score, best_kind = score, "en"

    for idx, word in enumerate(entry.en_words):
        if token == word:
            sc = 94.0 if idx == 0 else 88.0
            if sc > best_score:
                best_score, best_kind = sc, "en"
        elif word.startswith(token):
            sc = 86.0 if idx == 0 else 78.0
            if sc > best_score:
                best_score, best_kind = sc, "en"

    if entry.en_acronym and len(token) >= 2:
        if token == entry.en_acronym:
            if 92.0 > best_score:
                best_score, best_kind = 92.0, "acronym"
        elif entry.en_acronym.startswith(token):
            if 82.0 > best_score:
                best_score, best_kind = 82.0, "acronym"

    # 3. 官方中文拼音全拼与声母首字母匹配
    if token.isascii():
        for py_init in entry.pinyin_init:
            if token == py_init:
                if 91.0 > best_score:
                    best_score, best_kind = 91.0, "pinyin"
            elif len(token) >= 2 and py_init.startswith(token):
                if 80.0 > best_score:
                    best_score, best_kind = 80.0, "pinyin"
            elif len(token) >= 2 and token in py_init:
                if 66.0 > best_score:
                    best_score, best_kind = 66.0, "pinyin"

        for py_full in entry.pinyin_full:
            if token == py_full:
                if 93.0 > best_score:
                    best_score, best_kind = 93.0, "pinyin"
            elif len(token) >= 2 and py_full.startswith(token):
                if 82.0 > best_score:
                    best_score, best_kind = 82.0, "pinyin"
            elif len(token) >= 3 and token in py_full:
                if 68.0 > best_score:
                    best_score, best_kind = 68.0, "pinyin"

    return best_score, best_kind


def search_cross_language_hits(
    query: str,
    items: Sequence[OfficialSnapshotItem],
    limit: int = 8,
) -> List[BilingualHit]:
    """
    在当前图快照的官方双语原子节点中检索“原生单语搜索搜不到的跨语言/拼音命中项”。
    """
    q = normalize_key(query)
    if not q or not items:
        return []

    # 单字符拉丁字母（如刚敲下 "a" / "b"）噪声太大且原生也会大量匹配库节点；
    # 英文/拼音检索从 2 个字符起生效，中文从 1 个字起立即生效！
    if not contains_cjk(q) and len(q) < 2:
        return []

    tokens = [t for t in q.split(" ") if t]
    compact_q = "".join(tokens)
    hits: List[BilingualHit] = []

    for item in items:
        # 关键防打扰规则：若原生列表本身就能直接搜到该节点，则不重复弹出补全栏
        if _is_already_matched_natively(q, item.native_name):
            continue

        total_score = 0.0
        best_kind = ""
        all_ok = True
        for tok in tokens:
            sc, kind = _score_token_on_entry(tok, item)
            if sc <= 0.0:
                all_ok = False
                break
            total_score += sc
            if not best_kind:
                best_kind = kind

        if not all_ok:
            if len(tokens) == 1:
                continue
            sc, kind = _score_token_on_entry(compact_q, item)
            if sc <= 0.0:
                continue
            avg_score = sc * 0.92
            best_kind = kind
        else:
            avg_score = total_score / len(tokens)
            en_low = normalize_key(item.entry.en_name)
            zh_low = normalize_key(item.entry.zh_name)
            if q in (en_low, zh_low):
                avg_score += 30.0
            elif en_low.startswith(q) or zh_low.startswith(q):
                avg_score += 15.0

        hits.append(BilingualHit(item=item, score=avg_score, match_kind=best_kind))

    hits.sort(key=lambda h: (-h.score, len(h.item.entry.en_name), h.item.entry.en_name.lower()))
    return hits[:limit]


def score_cross_language_entry(query: str, entry: OfficialNodeEntry, native_label: str = "") -> float:
    """
    判断查询词 query 是否通过跨语言/缩写/拼音命中官方条目 entry。
    若 native_label 不为空且原生已直接匹配该词，返回 0.0（不重复介入）；
    主要用于图内工具栏搜索 (HighlighterToolBar) 的节点匹配判定。
    """
    q = normalize_key(query)
    if not q:
        return 0.0
    if not contains_cjk(q) and len(q) < 2:
        return 0.0
    if native_label and _is_already_matched_natively(q, native_label):
        return 0.0

    dummy = OfficialSnapshotItem(native_name=native_label or entry.zh_name, entry=entry)
    tokens = [t for t in q.split(" ") if t]
    compact_q = "".join(tokens)

    total_score = 0.0
    all_ok = True
    for tok in tokens:
        sc, _ = _score_token_on_entry(tok, dummy)
        if sc <= 0.0:
            all_ok = False
            break
        total_score += sc

    if not all_ok:
        if len(tokens) == 1:
            return 0.0
        sc, _ = _score_token_on_entry(compact_q, dummy)
        return sc * 0.92 if sc > 0.0 else 0.0

    avg = total_score / len(tokens)
    en_low = normalize_key(entry.en_name)
    zh_low = normalize_key(entry.zh_name)
    if q in (en_low, zh_low):
        avg += 30.0
    elif en_low.startswith(q) or zh_low.startswith(q):
        avg += 15.0
    return avg
