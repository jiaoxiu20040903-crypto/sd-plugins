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
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Sequence, Tuple

from .official_dict import OfficialNodeEntry, normalize_key
from .pinyin_lite import contains_cjk

if TYPE_CHECKING:
    from .library_keywords import LibraryKeywordEntry
    from .user_config import PluginUserStore


@dataclass
class OfficialSnapshotItem:
    """从原生弹窗/库面板空搜索列表捕获的节点快照（官方双语原子节点或内置 .sbs 库节点）。"""

    native_name: str
    entry: Optional[OfficialNodeEntry] = None
    lib_entry: Optional["LibraryKeywordEntry"] = None
    icon: Any = None
    tooltip: str = ""
    url: str = ""
    source_row: int = -1
    mime_payload: Dict[str, bytes] = field(default_factory=dict)

    @property
    def canonical_en_name(self) -> str:
        if self.entry is not None:
            return self.entry.en_name
        if self.lib_entry is not None:
            return self.lib_entry.en_name
        return self.native_name

    @property
    def secondary_name(self) -> str:
        """
        返回副标题提示：
        - 官方双语原子节点：返回与界面语言相反的另一官方语言名；
        - 内置 .sbs 库节点：保持英文主标题绝不强译，仅展示简洁的 [检索词] 概念提示。
        """
        if self.entry is not None:
            if contains_cjk(self.native_name):
                return self.entry.en_name
            return self.entry.zh_name
        if self.lib_entry is not None and self.lib_entry.hint_summary:
            return f"[检索词] {self.lib_entry.hint_summary}"
        return ""


@dataclass
class BilingualHit:
    """单条跨语言/关键词/别名/拼音命中结果。"""

    item: OfficialSnapshotItem
    score: float
    match_kind: str  # "en" / "zh" / "pinyin" / "acronym" / "keyword" / "alias"


def _is_already_matched_natively(q_tokens: Sequence[str], native_name: str) -> bool:
    """
    判断当前输入分词是否已经能被 Designer 原生单语搜索直接命中该节点。
    若能直接命中，说明无需插件介入，直接把结果留给原生列表即可。
    """
    nat = normalize_key(native_name)
    if not q_tokens or not nat:
        return False
    return all(t in nat for t in q_tokens)


def _score_english_and_pinyin_fields(
    token: str,
    en_low: str,
    en_words: Tuple[str, ...],
    en_acronym: str,
    pinyin_init: Tuple[str, ...],
    pinyin_full: Tuple[str, ...],
    enable_pinyin: bool,
) -> Tuple[float, str]:
    best_score = 0.0
    best_kind = ""

    if en_low:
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

    for idx, word in enumerate(en_words):
        if token == word:
            sc = 94.0 if idx == 0 else 88.0
            if sc > best_score:
                best_score, best_kind = sc, "en"
        elif word.startswith(token):
            sc = 86.0 if idx == 0 else 78.0
            if sc > best_score:
                best_score, best_kind = sc, "en"

    if en_acronym and len(token) >= 2:
        if token == en_acronym:
            if 92.0 > best_score:
                best_score, best_kind = 92.0, "acronym"
        elif en_acronym.startswith(token):
            if 82.0 > best_score:
                best_score, best_kind = 82.0, "acronym"

    if enable_pinyin and token.isascii():
        for py_init in pinyin_init:
            if token == py_init:
                if 91.0 > best_score:
                    best_score, best_kind = 91.0, "pinyin"
            elif len(token) >= 2 and py_init.startswith(token):
                if 80.0 > best_score:
                    best_score, best_kind = 80.0, "pinyin"
            elif len(token) >= 2 and token in py_init:
                if 66.0 > best_score:
                    best_score, best_kind = 66.0, "pinyin"

        for py_full in pinyin_full:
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


def _score_token_on_entry(
    token: str,
    entry: OfficialNodeEntry,
    enable_pinyin: bool = True,
) -> Tuple[float, str]:
    zh_low = entry.zh_norm or normalize_key(entry.zh_name)
    if contains_cjk(token):
        if token == zh_low:
            return 120.0, "zh"
        if zh_low.startswith(token):
            return 100.0 + 15.0 * (len(token) / max(len(zh_low), 1)), "zh"
        if token in zh_low:
            return 85.0 + 10.0 * (len(token) / max(len(zh_low), 1)), "zh"
        return 0.0, ""

    en_low = entry.en_norm or normalize_key(entry.en_name)
    return _score_english_and_pinyin_fields(
        token=token,
        en_low=en_low,
        en_words=entry.en_words,
        en_acronym=entry.en_acronym,
        pinyin_init=entry.pinyin_init,
        pinyin_full=entry.pinyin_full,
        enable_pinyin=enable_pinyin,
    )


def _score_token_on_lib_entry(
    token: str,
    lib_entry: "LibraryKeywordEntry",
    enable_pinyin: bool = True,
) -> Tuple[float, str]:
    """在内置 .sbs 库节点的中文检索关键词与拼音字段上评分（略低于官方汉化原子节点，避免喧宾夺主）。"""
    if contains_cjk(token):
        best = 0.0
        for kw in lib_entry.kw_norms:
            if token == kw:
                best = max(best, 108.0)
            elif kw.startswith(token):
                best = max(best, 94.0 + 8.0 * (len(token) / max(len(kw), 1)))
            elif token in kw:
                best = max(best, 80.0 + 6.0 * (len(token) / max(len(kw), 1)))
        return (best, "keyword") if best > 0.0 else (0.0, "")

    sc, kind = _score_english_and_pinyin_fields(
        token=token,
        en_low=lib_entry.en_norm,
        en_words=lib_entry.en_words,
        en_acronym=lib_entry.en_acronym,
        pinyin_init=lib_entry.pinyin_init,
        pinyin_full=lib_entry.pinyin_full,
        enable_pinyin=enable_pinyin,
    )
    if sc > 0.0:
        # 仅通过拼音/关键词/英文缩写召回 .sbs 节点时微降权重，官方汉化原子节点保持优先
        return sc * 0.92, ("keyword" if kind == "pinyin" else kind)
    return 0.0, ""


def _score_tokens_with_fn(
    q: str,
    tokens: Sequence[str],
    compact_q: str,
    token_scorer,
    bonus_names: Tuple[str, ...] = (),
) -> Tuple[float, str]:
    total_score = 0.0
    best_kind = ""
    for tok in tokens:
        sc, kind = token_scorer(tok)
        if sc <= 0.0:
            if len(tokens) == 1:
                return 0.0, ""
            compact_sc, compact_kind = token_scorer(compact_q)
            return (compact_sc * 0.92, compact_kind) if compact_sc > 0.0 else (0.0, "")
        total_score += sc
        if not best_kind:
            best_kind = kind

    avg_score = total_score / len(tokens)
    for bname in bonus_names:
        if not bname:
            continue
        if q == bname:
            avg_score += 30.0
            break
        if bname.startswith(q):
            avg_score += 15.0
            break
    return avg_score, best_kind


def _score_entry_for_query(
    q: str,
    tokens: Sequence[str],
    compact_q: str,
    entry: OfficialNodeEntry,
    enable_pinyin: bool = True,
) -> Tuple[float, str]:
    en_low = entry.en_norm or normalize_key(entry.en_name)
    zh_low = entry.zh_norm or normalize_key(entry.zh_name)
    return _score_tokens_with_fn(
        q,
        tokens,
        compact_q,
        lambda tok: _score_token_on_entry(tok, entry, enable_pinyin=enable_pinyin),
        bonus_names=(en_low, zh_low),
    )


def search_cross_language_hits(
    query: str,
    items: Sequence[OfficialSnapshotItem],
    limit: int = 8,
    user_store: Optional["PluginUserStore"] = None,
) -> List[BilingualHit]:
    """
    在当前节点池中检索「原生单语搜索搜不到的跨语言/关键词/自定义别名/拼音命中项」。
    同时叠加 MRU 常用/最近使用权重，保证最顺手的节点靠前出现。
    """
    q = normalize_key(query)
    if not q or not items:
        return []

    settings = user_store.settings if user_store is not None else None
    min_latin = settings.min_latin_chars if settings is not None else 2
    enable_pinyin = settings.enable_pinyin if settings is not None else True
    enable_sbs = settings.enable_sbs_keywords if settings is not None else True
    enable_aliases = settings.enable_custom_aliases if settings is not None else True

    if not contains_cjk(q) and len(q) < min_latin:
        return []

    tokens = [t for t in q.split(" ") if t]
    if not tokens:
        return []
    compact_q = "".join(tokens)
    hits: List[BilingualHit] = []

    for item in items:
        alias_names = (
            (item.native_name, item.entry.en_name, item.entry.zh_name)
            if item.entry is not None
            else (item.native_name, item.lib_entry.en_name if item.lib_entry else "")
        )

        # 检查是否命中个人自定义别名（即使原词也能部分匹配原生名，精准别名仍可提权）
        alias_score = 0.0
        if enable_aliases and user_store is not None:
            sc_a, _ = _score_tokens_with_fn(
                q,
                tokens,
                compact_q,
                lambda tok: (
                    (s := user_store.score_alias_match(tok, *alias_names)),
                    "alias" if s > 0.0 else "",
                ),
            )
            alias_score = sc_a

        already_native = _is_already_matched_natively(tokens, item.native_name)
        if already_native and alias_score <= 0.0:
            continue

        score = 0.0
        kind = ""
        if item.entry is not None and not already_native:
            score, kind = _score_entry_for_query(
                q, tokens, compact_q, item.entry, enable_pinyin=enable_pinyin
            )
        elif item.lib_entry is not None and enable_sbs and not already_native:
            score, kind = _score_tokens_with_fn(
                q,
                tokens,
                compact_q,
                lambda tok: _score_token_on_lib_entry(tok, item.lib_entry, enable_pinyin=enable_pinyin),  # type: ignore[arg-type]
                bonus_names=item.lib_entry.kw_norms,
            )

        if alias_score > score:
            score = alias_score
            kind = "alias"

        if score <= 0.0:
            continue

        if user_store is not None:
            score += user_store.get_mru_boost(*alias_names)

        hits.append(BilingualHit(item=item, score=score, match_kind=kind))

    hits.sort(
        key=lambda h: (
            -h.score,
            0 if h.item.entry is not None else 1,
            len(h.item.canonical_en_name),
            h.item.canonical_en_name.lower(),
        )
    )
    return hits[:limit]


def score_cross_language_entry(
    query: str,
    entry: Optional[OfficialNodeEntry] = None,
    native_label: str = "",
    lib_entry: Optional["LibraryKeywordEntry"] = None,
    user_store: Optional["PluginUserStore"] = None,
) -> float:
    """
    判断查询词 query 是否通过跨语言/关键词/自定义别名/拼音命中官方条目或内置 .sbs 库条目。
    主要用于图内工具栏搜索 (HighlighterToolBar) 的节点匹配判定。
    """
    q = normalize_key(query)
    if not q:
        return 0.0
    settings = user_store.settings if user_store is not None else None
    min_latin = settings.min_latin_chars if settings is not None else 2
    enable_pinyin = settings.enable_pinyin if settings is not None else True
    enable_sbs = settings.enable_sbs_keywords if settings is not None else True
    enable_aliases = settings.enable_custom_aliases if settings is not None else True

    if not contains_cjk(q) and len(q) < min_latin:
        return 0.0
    tokens = [t for t in q.split(" ") if t]
    if not tokens:
        return 0.0

    alias_names = (
        (native_label, entry.en_name, entry.zh_name)
        if entry is not None
        else (native_label, lib_entry.en_name if lib_entry else "")
    )
    compact_q = "".join(tokens)
    best = 0.0

    if enable_aliases and user_store is not None:
        sc_a, _ = _score_tokens_with_fn(
            q,
            tokens,
            compact_q,
            lambda tok: (
                (s := user_store.score_alias_match(tok, *alias_names)),
                "alias" if s > 0.0 else "",
            ),
        )
        best = max(best, sc_a)

    if native_label and _is_already_matched_natively(tokens, native_label):
        return best

    if entry is not None:
        sc, _ = _score_entry_for_query(q, tokens, compact_q, entry, enable_pinyin=enable_pinyin)
        best = max(best, sc)
    elif lib_entry is not None and enable_sbs:
        sc, _ = _score_tokens_with_fn(
            q,
            tokens,
            compact_q,
            lambda tok: _score_token_on_lib_entry(tok, lib_entry, enable_pinyin=enable_pinyin),
            bonus_names=lib_entry.kw_norms,
        )
        best = max(best, sc)

    return best
