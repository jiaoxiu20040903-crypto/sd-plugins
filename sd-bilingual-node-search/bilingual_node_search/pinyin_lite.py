# -*- coding: utf-8 -*-
"""
零依赖轻量中文转拼音模块（严格覆盖 Designer 官方中文原子节点全部 118 个汉字）
支持全拼与声母首字母检索，如：
- "渐变映射" -> 全拼 "jianbianyingshe" / 首字母 "jbys"
- "均一颜色" -> 全拼 "junyiyanse" / 首字母 "jyys"
- "通道随机排列" -> 全拼 "tongdaosuijipailie" / 首字母 "tdsjpl"
- "线性插值" -> 全拼 "xianxingchazhi" / 首字母 "xxcz"
"""

from __future__ import annotations

from typing import Dict, List, Tuple

_PINYIN_GROUPS: Dict[str, str] = {
    "ben": "本",
    "bian": "变",
    "biao": "标表",
    "bu": "不布",
    "cha": "插",
    "cheng": "乘",
    "chu": "出除处",
    "chuan": "串",
    "da": "大",
    "dai": "代",
    "dang": "当",
    "dao": "到道",
    "de": "的",
    "deng": "等",
    "di": "低底",
    "dian": "点",
    "diao": "雕",
    "die": "迭",
    "dong": "动",
    "du": "度",
    "dui": "对",
    "er": "尔",
    "fa": "法",
    "fan": "反",
    "fang": "方",
    "fu": "浮符",
    "gen": "根",
    "guo": "果",
    "he": "合",
    "hu": "糊",
    "hua": "化",
    "huan": "换环",
    "hui": "灰",
    "hun": "混",
    "huo": "或获",
    "ji": "机积",
    "jia": "加",
    "jian": "减渐",
    "jiao": "角较",
    "jie": "阶",
    "ju": "距",
    "jue": "绝",
    "jun": "均",
    "li": "离理",
    "liang": "量",
    "lie": "列",
    "mo": "模",
    "pai": "排",
    "ping": "平",
    "qi": "器",
    "qie": "切",
    "qiu": "求",
    "qu": "取曲",
    "ru": "入",
    "rui": "锐",
    "se": "色",
    "shang": "上",
    "she": "射",
    "shi": "是矢",
    "shu": "数输",
    "su": "素",
    "sui": "随",
    "tai": "态",
    "tian": "添",
    "tong": "通",
    "tu": "图",
    "wang": "网",
    "wei": "为位",
    "wen": "文",
    "xia": "下",
    "xian": "弦线限",
    "xiang": "像向象",
    "xiao": "小效",
    "xing": "型形性",
    "xu": "序",
    "xun": "循",
    "yan": "颜",
    "yang": "样",
    "yi": "一以",
    "ying": "映",
    "yu": "与于余",
    "zhao": "着",
    "zheng": "整正",
    "zhi": "值直指",
    "zhuan": "转",
    "zhuo": "着",
    "zi": "字",
    "zui": "最",
    "zuo": "坐",
}

CHAR_TO_PINYIN: Dict[str, Tuple[str, ...]] = {}
for _py, _chars in _PINYIN_GROUPS.items():
    for _ch in _chars:
        if _ch in CHAR_TO_PINYIN:
            if _py not in CHAR_TO_PINYIN[_ch]:
                CHAR_TO_PINYIN[_ch] = CHAR_TO_PINYIN[_ch] + (_py,)
        else:
            CHAR_TO_PINYIN[_ch] = (_py,)


def is_cjk(ch: str) -> bool:
    return "\u4e00" <= ch <= "\u9fff"


def contains_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def text_to_pinyin_keys(text: str, max_variants: int = 8) -> Tuple[List[str], List[str]]:
    """
    将官方中文节点名转换为拼音全拼列表和首字母缩写列表。
    例如: "2D 变形" -> (["2dbianxing", "bianxing"], ["2dbx", "bx"])
          "渐变映射" -> (["jianbianyingshe"], ["jbys"])
    """
    if not text or not contains_cjk(text):
        return [], []

    full_variants: List[str] = [""]
    init_variants: List[str] = [""]
    # 同时记录纯汉字版本（忽略前导数字/英文，例如 "2D 变形" 也能用 "bx" / "bianxing" 搜到）
    cjk_full: List[str] = [""]
    cjk_init: List[str] = [""]
    has_ascii_alnum = False

    for ch in text:
        if is_cjk(ch):
            pys = CHAR_TO_PINYIN.get(ch)
            if not pys:
                continue
            inits = tuple(dict.fromkeys(p[0] for p in pys if p))

            new_full: List[str] = []
            new_init: List[str] = []
            new_cjk_full: List[str] = []
            new_cjk_init: List[str] = []

            for base in full_variants:
                for p in pys:
                    new_full.append(base + p)
                    if len(new_full) >= max_variants:
                        break
                if len(new_full) >= max_variants:
                    break
            for base in init_variants:
                for ini in inits:
                    new_init.append(base + ini)
                    if len(new_init) >= max_variants:
                        break
                if len(new_init) >= max_variants:
                    break
            for base in cjk_full:
                for p in pys:
                    new_cjk_full.append(base + p)
                    if len(new_cjk_full) >= max_variants:
                        break
                if len(new_cjk_full) >= max_variants:
                    break
            for base in cjk_init:
                for ini in inits:
                    new_cjk_init.append(base + ini)
                    if len(new_cjk_init) >= max_variants:
                        break
                if len(new_cjk_init) >= max_variants:
                    break

            full_variants = new_full or full_variants
            init_variants = new_init or init_variants
            cjk_full = new_cjk_full or cjk_full
            cjk_init = new_cjk_init or cjk_init
        elif ch.isalnum():
            has_ascii_alnum = True
            low = ch.lower()
            full_variants = [v + low for v in full_variants]
            init_variants = [v + low for v in init_variants]

    merged_full = full_variants + (cjk_full if has_ascii_alnum else [])
    merged_init = init_variants + (cjk_init if has_ascii_alnum else [])

    return (
        list(dict.fromkeys(v for v in merged_full if v)),
        list(dict.fromkeys(v for v in merged_init if v)),
    )
