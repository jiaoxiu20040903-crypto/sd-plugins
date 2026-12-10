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

import functools
import re
from dataclasses import dataclass
from typing import Dict, List, Set, Tuple

from .param_dict import (
    PHRASE_ALIASES,
    WORD_ALIASES,
    build_reverse_cn_index,
    cn_to_full_pinyin,
    cn_to_pinyin_initials,
    reload_dictionaries,
)

_REV_CN_INDEX: Dict[str, Set[str]] = build_reverse_cn_index()
_TOKEN_CAMEL_RE = re.compile(r"([a-z0-9])([A-Z])")
_CHUNK_RE = re.compile(r"[A-Za-z0-9]+|[\u4e00-\u9fff]+")
_WS_RE = re.compile(r"\s+")


def _tokenize_label(label: str) -> List[str]:
    """拆分英文驼峰与空格/符号，同时保留数字与连续汉字片段。"""
    spaced = _TOKEN_CAMEL_RE.sub(r"\1 \2", label)
    raw_parts = _CHUNK_RE.findall(spaced)
    return [p.lower() for p in raw_parts if p]


@functools.lru_cache(maxsize=1024)
def _stem_english(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us")):
        return word[:-1]
    return word


@functools.lru_cache(maxsize=512)
def _segment_mixed_query(part: str) -> Tuple[str, ...]:
    """将无空格的中英混合查询串切分为最小概念片段（使用动态规划尽量按词典长词覆盖）。"""
    raw_chunks = _CHUNK_RE.findall(part.lower())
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
    return tuple(segments)


@dataclass(frozen=True)
class ParamProfile:
    label_lower: str
    compact_lower: str
    tokens: Tuple[str, ...]
    concepts: frozenset[str]
    ascii_concepts: Tuple[str, ...]
    cn_phrases: frozenset[str]
    pinyin_combos: frozenset[str]
    full_pinyin_combos: frozenset[str]


@functools.lru_cache(maxsize=2048)
def build_param_profile(label: str) -> ParamProfile:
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
                concepts.update(_segment_mixed_query(al))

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
                concepts.update(_segment_mixed_query(al))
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

    # 3. 为词根中文同义词生成正向+逆向拼音（首字母 + 全拼），方便不切输入法速查
    pinyin_combos: Set[str] = set()
    full_pinyin_combos: Set[str] = set()
    if any("\u4e00" <= ch <= "\u9fff" for ch in label_lower):
        py_self = cn_to_pinyin_initials(label_lower)
        fpy_self = cn_to_full_pinyin(label_lower)
        if len(py_self) >= 2:
            pinyin_combos.add(py_self)
        if len(fpy_self) >= 3:
            full_pinyin_combos.add(fpy_self)

    for lst in token_cn_lists:
        for cn in lst[:4]:
            py = cn_to_pinyin_initials(cn)
            fpy = cn_to_full_pinyin(cn)
            if len(py) >= 2:
                pinyin_combos.add(py)
            if len(fpy) >= 3:
                full_pinyin_combos.add(fpy)

    if len(token_cn_lists) >= 2:
        # 重点对相邻前 2 个和首尾 2 个词组组合正序+倒序拼音（如 Scale Random -> sjsf / sfzj / suijisuofang / suofangsuiji）
        first_cns = token_cn_lists[0][:4]
        for other_list in token_cn_lists[1:3]:
            for a in first_cns:
                pa = cn_to_pinyin_initials(a)
                fa = cn_to_full_pinyin(a)
                for b in other_list[:4]:
                    pb = cn_to_pinyin_initials(b)
                    fb = cn_to_full_pinyin(b)
                    if pa and pb:
                        pinyin_combos.add(pa + pb)
                        pinyin_combos.add(pb + pa)
                    if fa and fb:
                        full_pinyin_combos.add(fa + fb)
                        full_pinyin_combos.add(fb + fa)

    return ParamProfile(
        label_lower=label_lower,
        compact_lower=compact_lower,
        tokens=tuple(tokens),
        concepts=frozenset(concepts),
        ascii_concepts=tuple(c for c in concepts if c.isascii()),
        cn_phrases=frozenset(cn_phrases),
        pinyin_combos=frozenset(pinyin_combos),
        full_pinyin_combos=frozenset(full_pinyin_combos),
    )


def _is_edit_distance_1(a: str, b: str) -> bool:
    """轻量英文容错：判断是否仅差 1 次替换、插删或相邻字符换位（Damerau-Levenshtein <= 1）。"""
    la, lb = len(a), len(b)
    if abs(la - lb) > 1 or la < 4 or lb < 4:
        return False
    if a == b:
        return True
    if la == lb:
        diffs = [i for i in range(la) if a[i] != b[i]]
        if len(diffs) == 1:
            return True
        if len(diffs) == 2 and diffs[1] == diffs[0] + 1:
            i, j = diffs[0], diffs[1]
            return a[i] == b[j] and a[j] == b[i]
        return False
    # 确保 shorter 比 longer 短 1 个字符
    shorter, longer = (a, b) if la < lb else (b, a)
    i = j = 0
    skipped = False
    while i < len(shorter) and j < len(longer):
        if shorter[i] == longer[j]:
            i += 1
            j += 1
        elif not skipped:
            skipped = True
            j += 1
        else:
            return False
    return True


def _segment_matches_profile(seg: str, profile: ParamProfile) -> bool:
    """判断单个切分出的查询片段是否在参数概念集合中命中。"""
    if seg in profile.concepts:
        return True
    if seg.isascii():
        # 英文词根/前缀模糊匹配（如输入 "rand" 命中 "random"，"scal" 命中 "scale"）
        if any(c.startswith(seg) or seg in c for c in profile.ascii_concepts):
            return True
        if len(seg) >= 2 and any(py.startswith(seg) for py in profile.pinyin_combos):
            return True
        if len(seg) >= 3 and any(fpy.startswith(seg) for fpy in profile.full_pinyin_combos):
            return True
        # 轻量英文拼写容错（长度>=4且首字母相同或长度>=5，仅容忍1处手误）
        if len(seg) >= 4:
            for c in profile.ascii_concepts:
                if len(c) >= 4 and (seg[0] == c[0] or len(seg) >= 5) and _is_edit_distance_1(seg, c):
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


@functools.lru_cache(maxsize=256)
def _parse_query_parts(query_norm: str) -> Tuple[Tuple[str, Tuple[str, ...]], ...]:
    parts = [part for part in _WS_RE.split(query_norm) if part]
    return tuple((part, _segment_mixed_query(part)) for part in parts)


def _query_part_matches(part: str, segs: Tuple[str, ...], profile: ParamProfile) -> bool:
    if not part:
        return True
    if part in profile.label_lower or part in profile.compact_lower:
        return True
    if part in profile.cn_phrases or any(part in cp for cp in profile.cn_phrases):
        return True
    if part.isascii():
        if len(part) >= 2 and any(py.startswith(part) for py in profile.pinyin_combos):
            return True
        if len(part) >= 3 and any(fpy.startswith(part) for fpy in profile.full_pinyin_combos):
            return True
    if not segs:
        return False
    return all(_segment_matches_profile(s, profile) for s in segs)


@functools.lru_cache(maxsize=2048)
def are_bilingual_equivalent(ui_label: str, sd_label: str) -> bool:
    """
    严格判定 UI 展示标签与底层 SDProperty 名称是否互为中英等价参数。
    仅用于中文本地化界面标签与英文属性名之间的精确对齐，不做前缀/子串/容错，避免 Rotation 误匹配 Rotation Random。
    """
    ui_clean = ui_label.strip().rstrip("*").strip().lower()
    sd_clean = sd_label.strip().rstrip("*").strip().lower()
    if not ui_clean or not sd_clean:
        return False
    if ui_clean == sd_clean:
        return True

    sd_tokens = tuple(_tokenize_label(sd_clean))
    ui_tokens = tuple(_tokenize_label(ui_clean))
    if not sd_tokens or not ui_tokens:
        return False
    if sd_tokens == ui_tokens:
        return True

    # 两侧均为 ASCII（未本地化为中文）时不做同义词互转，防止 Size 与 Scale 等英文近义词混淆
    if ui_clean.isascii() and sd_clean.isascii():
        return False

    ui_compact = "".join(ui_tokens)
    sd_compact = "".join(sd_tokens)
    sd_space = " ".join(sd_tokens)
    ui_space = " ".join(ui_tokens)

    # 1. 短语词典精确互译（如 "blending mode" <-> "混合模式"）
    for key_space, cand_forms in (
        (sd_space, (ui_clean, ui_compact, ui_space)),
        (ui_space, (sd_clean, sd_compact, sd_space)),
    ):
        aliases = PHRASE_ALIASES.get(key_space)
        if aliases:
            alias_set = {a.lower() for a in aliases}
            if any(cf in alias_set for cf in cand_forms):
                return True

    # 2. 英文词根与中文切分片段的精确 1 对 1 双射（要求片段数量一致）
    if not ui_clean.isascii() and sd_clean.isascii():
        cn_str, en_toks = ui_compact, sd_tokens
    elif ui_clean.isascii() and not sd_clean.isascii():
        cn_str, en_toks = sd_compact, ui_tokens
    else:
        return False

    cn_segs = _segment_mixed_query(cn_str)
    if len(cn_segs) != len(en_toks):
        return False

    # 单词项避免少数近义交叉词误串（如 Scale="缩放" 与 Size="大小"）
    if len(en_toks) == 1:
        tok, seg = en_toks[0], cn_segs[0]
        if tok == "scale" and seg in ("大小", "尺度"):
            return False
        if tok == "size" and seg in ("缩放", "比例"):
            return False

    def _tok_matches_seg(tok: str, seg: str) -> bool:
        if tok == seg:
            return True
        stem = _stem_english(tok)
        aliases = WORD_ALIASES.get(tok) or WORD_ALIASES.get(stem)
        if aliases and any(a.lower() == seg for a in aliases):
            return True
        rev = _REV_CN_INDEX.get(seg)
        return bool(rev and (tok in rev or stem in rev))

    used = [False] * len(cn_segs)

    def _backtrack(idx: int) -> bool:
        if idx == len(en_toks):
            return True
        tok = en_toks[idx]
        for j, seg in enumerate(cn_segs):
            if not used[j] and _tok_matches_seg(tok, seg):
                used[j] = True
                if _backtrack(idx + 1):
                    return True
                used[j] = False
        return False

    return _backtrack(0)


def expand_exact_bilingual_phrases(raw_label: str) -> Tuple[str, ...]:
    """返回单个属性名在短语词典中对应的精确双语等价表达。"""
    clean = raw_label.strip().lower()
    if not clean:
        return ()
    tokens = _tokenize_label(clean)
    if not tokens:
        return ()
    space_key = " ".join(tokens)
    aliases = PHRASE_ALIASES.get(space_key)
    return tuple(aliases) if aliases else ()


def reload_matcher_caches(custom_path: str | None = None) -> int:
    """重载词典与自定义别名，并清空所有匹配缓存。"""
    global _REV_CN_INDEX
    added = reload_dictionaries(custom_path)
    _REV_CN_INDEX = build_reverse_cn_index()
    _stem_english.cache_clear()
    _segment_mixed_query.cache_clear()
    _parse_query_parts.cache_clear()
    build_param_profile.cache_clear()
    are_bilingual_equivalent.cache_clear()
    return added


def match_parameter_label(query: str, label: str) -> bool:
    """
    判断用户搜索词 query 是否命中属性标签 label（支持空格多词、乱序中文、同义词与拼音）。
    """
    q = query.strip().lower()
    if not q:
        return True
    if not label or not label.strip():
        return False

    parsed_parts = _parse_query_parts(q)
    if not parsed_parts:
        return True
    profile = build_param_profile(label)
    return all(_query_part_matches(part, segs, profile) for part, segs in parsed_parts)
