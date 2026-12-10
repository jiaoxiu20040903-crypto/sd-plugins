# -*- coding: utf-8 -*-
"""
参数中英双语、同义词与乱序分词匹配引擎
支持：
- 英文子串 / 多词乱序（如 "scale"、"random"、"random scale"）
- 中文乱序与同义词（如 "Scale Random" <- "随机缩放"、"缩放随机"、"大小随机"、"随机大小"）
- 中搜英 & 英搜中（如 "样式" <- "pattern"，"输出大小" <- "output"/"size"）
- 常见中文词根拼音首字母速查（如 "sjsf" / "sfzj" / "dxsj"）
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Set

from .param_dict import (
    PHRASE_ALIASES,
    WORD_ALIASES,
    build_reverse_cn_index,
    cn_to_pinyin_initials,
)

_REV_CN_INDEX: Dict[str, Set[str]] = build_reverse_cn_index()
# 按长度降序排列已知中文词汇，用于动态规划/最大匹配切分连续中文查询
_KNOWN_CN_TERMS: List[str] = sorted(
    {k for k in _REV_CN_INDEX.keys() if any("\u4e00" <= c <= "\u9fff" for c in k)},
    key=len,
    reverse=True,
)
# 同时保留一个“无‘的/性/度’或常见双字基础词”集合，用于切分查询


def _tokenize_label(label: str) -> List[str]:
    """拆分英文驼峰与空格/符号，同时保留数字与连续汉字片段。"""
    # 先拆分 CamelCase
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", label)
    raw_parts = re.findall(r"[A-Za-z0-9]+|[\u4e00-\u9fff]+", spaced)
    return [p.lower() for p in raw_parts if p]


def _stem_english(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us")):
        return word[:-1]
    return word


def _segment_mixed_query(part: str) -> List[str]:
    """将无空格的中英混合查询串切分为最小概念片段（使用动态规划尽量按词典长词覆盖）。"""
    raw_chunks = re.findall(r"[A-Za-z0-9]+|[\u4e00-\u9fff]+", part.lower())
    segments: List[str] = []
    for chunk in raw_chunks:
        if chunk.isascii():
            segments.append(chunk)
            continue
        # 对纯汉字串做词典切分 DP（尽量少片段且覆盖全串）
        n = len(chunk)
        dp: List[List[str]] = [[] for _ in range(n + 1)]
        cost: List[int] = [10**9] * (n + 1)
        cost[0] = 0
        for i in range(n):
            if cost[i] >= 10**9:
                continue
            # 尝试所有词典匹配
            matched_len = False
            for j in range(min(n, i + 8), i, -1):
                sub = chunk[i:j]
                if sub in _REV_CN_INDEX:
                    matched_len = True
                    new_cost = cost[i] + 1
                    if new_cost < cost[j]:
                        cost[j] = new_cost
                        dp[j] = dp[i] + [sub]
            # 允许单字兜底（权重稍高），确保任意连续输入都能完整切分
            step_cost = cost[i] + (3 if not matched_len else 4)
            if step_cost < cost[i + 1]:
                cost[i + 1] = step_cost
                dp[i + 1] = dp[i] + [chunk[i : i + 1]]
        segments.extend(dp[n] if dp[n] else [chunk])
    return segments


@dataclass(frozen=True)
class ParamProfile:
    label_lower: str
    compact_lower: str
    tokens: tuple[str, ...]
    concepts: frozenset[str]
    cn_phrases: frozenset[str]
    pinyin_combos: frozenset[str]


_PROFILE_CACHE: Dict[str, ParamProfile] = {}


def build_param_profile(label: str) -> ParamProfile:
    cached = _PROFILE_CACHE.get(label)
    if cached is not None:
        return cached

    label_lower = label.strip().lower()
    tokens = _tokenize_label(label)
    compact_lower = "".join(tokens)

    concepts: Set[str] = set()
    cn_phrases: Set[str] = set()
    token_cn_lists: List[List[str]] = []

    # 1. 整短语命中
    norm_space = " ".join(tokens)
    for phrase, aliases in PHRASE_ALIASES.items():
        if phrase in norm_space:
            for a in aliases:
                al = a.lower()
                concepts.add(al)
                cn_phrases.add(al)
                for seg in _segment_mixed_query(al):
                    concepts.add(seg)

    # 2. 逐词根展开
    for tok in tokens:
        concepts.add(tok)
        stem = _stem_english(tok)
        concepts.add(stem)

        if tok.isascii():
            aliases = WORD_ALIASES.get(tok) or WORD_ALIASES.get(stem) or []
            if aliases:
                token_cn_lists.append([a.lower() for a in aliases])
            for a in aliases:
                al = a.lower()
                concepts.add(al)
                cn_phrases.add(al)
                for seg in _segment_mixed_query(al):
                    concepts.add(seg)
        else:
            # 中文标签（如「样式」「基本参数」「输出大小」「随机种子」）
            cn_phrases.add(tok)
            segs = _segment_mixed_query(tok)
            word_aliases: List[str] = [tok]
            for seg in segs:
                concepts.add(seg)
                word_aliases.append(seg)
                for mapped in _REV_CN_INDEX.get(seg, ()):
                    concepts.add(mapped)
                    if any("\u4e00" <= ch <= "\u9fff" for ch in mapped):
                        cn_phrases.add(mapped)
            token_cn_lists.append(word_aliases)

    # 3. 为词根中文同义词生成正向+逆向拼音首字母组合，方便不切输入法速查
    pinyin_combos: Set[str] = set()
    if any("\u4e00" <= ch <= "\u9fff" for ch in label_lower):
        py_self = cn_to_pinyin_initials(label_lower)
        if len(py_self) >= 2:
            pinyin_combos.add(py_self)

    for lst in token_cn_lists:
        for cn in lst[:4]:
            py = cn_to_pinyin_initials(cn)
            if len(py) >= 2:
                pinyin_combos.add(py)

    if len(token_cn_lists) >= 2:
        # 重点对相邻前 2 个和首尾 2 个词组组合正序+倒序拼音（如 Scale Random -> sjsf / sfzj / dxsj / sjdx）
        first_cns = token_cn_lists[0][:4]
        for other_list in token_cn_lists[1:3]:
            for a in first_cns:
                pa = cn_to_pinyin_initials(a)
                for b in other_list[:4]:
                    pb = cn_to_pinyin_initials(b)
                    if pa and pb:
                        pinyin_combos.add(pa + pb)
                        pinyin_combos.add(pb + pa)

    profile = ParamProfile(
        label_lower=label_lower,
        compact_lower=compact_lower,
        tokens=tuple(tokens),
        concepts=frozenset(concepts),
        cn_phrases=frozenset(cn_phrases),
        pinyin_combos=frozenset(pinyin_combos),
    )
    _PROFILE_CACHE[label] = profile
    return profile


def _segment_matches_profile(seg: str, profile: ParamProfile) -> bool:
    """判断单个切分出的查询片段是否在参数概念集合中命中。"""
    if seg in profile.concepts:
        return True
    if seg.isascii():
        # 英文词根/前缀模糊匹配（如输入 "rand" 命中 "random"，"scal" 命中 "scale"）
        if any(c.startswith(seg) or seg in c for c in profile.concepts if c.isascii()):
            return True
        if len(seg) >= 2 and any(py.startswith(seg) for py in profile.pinyin_combos):
            return True
        return False

    # 中文子串模糊匹配（例如只输入了某个词的一部分如 "正方" 命中 "正方形"）
    if any(seg in phrase for phrase in profile.cn_phrases):
        return True
    # 如果查询片段本身在反向索引中存在同义词根（比如「缩放」与「大小」互转）
    mapped = _REV_CN_INDEX.get(seg)
    if mapped and (mapped & profile.concepts):
        return True
    return False


def _query_part_matches(part: str, profile: ParamProfile) -> bool:
    p = part.strip().lower()
    if not p:
        return True
    if p in profile.label_lower or p in profile.compact_lower:
        return True
    if p in profile.cn_phrases or any(p in cp for cp in profile.cn_phrases):
        return True
    if p.isascii() and len(p) >= 2 and any(py == p or py.startswith(p) for py in profile.pinyin_combos):
        return True

    segs = _segment_mixed_query(p)
    if not segs:
        return False
    return all(_segment_matches_profile(s, profile) for s in segs)


def match_parameter_label(query: str, label: str) -> bool:
    """
    判断用户搜索词 query 是否命中属性标签 label（支持空格多词、乱序中文、同义词与拼音）。
    """
    q = query.strip().lower()
    if not q:
        return True
    if not label or not label.strip():
        return False

    profile = build_param_profile(label)
    parts = [part for part in re.split(r"\s+", q) if part]
    if not parts:
        return True
    return all(_query_part_matches(part, profile) for part in parts)
