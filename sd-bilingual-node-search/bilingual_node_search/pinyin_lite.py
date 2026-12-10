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
    "an": "暗安",
    "ao": "凹",
    "ba": "八",
    "bai": "白",
    "ban": "半斑板",
    "bang": "帮",
    "bao": "保剥爆胞曝",
    "bei": "北倍焙贝",
    "ben": "本",
    "beng": "崩",
    "bi": "比笔蔽",
    "bian": "变边编辨",
    "biao": "标表",
    "bie": "别",
    "bin": "宾",
    "bing": "并",
    "bo": "波玻驳柏",
    "bu": "不布补部",
    "ca": "擦",
    "cai": "材彩裁采",
    "cang": "藏",
    "cao": "草",
    "ce": "测",
    "ceng": "层",
    "cha": "差插查",
    "chai": "拆",
    "chan": "产",
    "chang": "场长常",
    "chao": "朝潮超",
    "che": "车",
    "chen": "尘",
    "cheng": "乘成称",
    "chi": "尺齿",
    "chong": "重充",
    "chou": "抽",
    "chu": "出除处触础",
    "chuan": "串",
    "chuang": "创",
    "chui": "垂",
    "chun": "纯",
    "ci": "次瓷",
    "cong": "从",
    "cu": "粗",
    "cuan": "攒",
    "cui": "脆",
    "cun": "寸",
    "cuo": "错",
    "da": "大",
    "dai": "代",
    "dan": "单淡",
    "dang": "当",
    "dao": "到道倒",
    "de": "的",
    "deng": "等灯",
    "di": "低底笛地",
    "dian": "点",
    "diao": "雕调掉",
    "die": "迭叠",
    "ding": "顶定",
    "dong": "动",
    "dou": "抖",
    "du": "度读",
    "duan": "断",
    "dui": "对",
    "dun": "顿",
    "duo": "多朵",
    "e": "额",
    "en": "恩",
    "er": "尔二而",
    "fa": "法发",
    "fan": "反泛范翻",
    "fang": "方放防",
    "fei": "飞非",
    "fen": "分",
    "feng": "风蜂缝",
    "fu": "浮符辅腐覆辐复",
    "ga": "伽",
    "gai": "盖改",
    "gan": "干",
    "gang": "刚",
    "gao": "高",
    "ge": "各格割革",
    "gen": "根",
    "geng": "更",
    "gong": "工",
    "gou": "垢",
    "gu": "固",
    "gua": "刮",
    "guan": "关",
    "guang": "光",
    "gui": "归龟",
    "gun": "滚",
    "guo": "果",
    "hai": "海",
    "han": "含",
    "hang": "行",
    "hao": "号",
    "he": "合和盒何",
    "hei": "黑",
    "hen": "痕",
    "heng": "衡",
    "hong": "红烘洪",
    "hou": "后",
    "hu": "糊弧",
    "hua": "化画滑花划",
    "huan": "换环",
    "huang": "黄",
    "hui": "灰辉绘",
    "hun": "混",
    "huo": "或获",
    "ji": "机积基及几级挤肌季集迹计脊极",
    "jia": "加",
    "jian": "减渐简间剪检溅",
    "jiang": "降",
    "jiao": "角较焦矫",
    "jie": "阶截界结解接节",
    "jin": "金进",
    "jing": "景晶镜境径",
    "jiu": "旧",
    "ju": "距局据锯",
    "juan": "卷",
    "jue": "绝",
    "jun": "均",
    "ka": "卡",
    "kai": "开",
    "kan": "看",
    "kang": "抗",
    "ke": "克颗",
    "keng": "坑",
    "kong": "空孔",
    "kou": "口抠",
    "ku": "库",
    "kuai": "块快",
    "kuan": "宽",
    "kuang": "框",
    "kui": "亏",
    "kun": "困",
    "kuo": "扩廓",
    "la": "拉",
    "lan": "蓝览",
    "lang": "浪",
    "lao": "老",
    "leng": "冷楞",
    "li": "离理砾粒立璃",
    "lian": "连",
    "liang": "量亮",
    "liao": "料",
    "lie": "列裂",
    "lin": "林",
    "ling": "零",
    "liu": "流",
    "long": "隆",
    "lou": "漏",
    "lu": "路",
    "luan": "乱",
    "lv": "率绿滤",
    "lun": "轮",
    "luo": "罗落",
    "ma": "马",
    "man": "漫",
    "mao": "毛",
    "mei": "每",
    "mi": "密幂",
    "mian": "面",
    "miao": "描",
    "min": "敏",
    "ming": "明",
    "mo": "模磨",
    "mu": "木",
    "neng": "能",
    "ni": "泥",
    "ning": "凝",
    "niu": "扭",
    "nuan": "暖",
    "nuo": "诺",
    "ou": "偶",
    "pa": "爬",
    "pai": "排",
    "pan": "盘",
    "pang": "旁",
    "pao": "抛",
    "pei": "配",
    "pen": "喷",
    "peng": "膨",
    "pi": "匹皮",
    "pian": "偏片",
    "piao": "漂",
    "pin": "频",
    "ping": "平",
    "po": "坡泼破",
    "pou": "剖",
    "pu": "铺曝",
    "qi": "器棋期漆砌气",
    "qia": "恰",
    "qian": "钳前",
    "qiang": "强腔墙",
    "qiao": "桥",
    "qie": "切",
    "qing": "青清倾",
    "qiu": "求球",
    "qu": "取曲区去",
    "quan": "全",
    "que": "缺",
    "qun": "群",
    "ran": "然染",
    "rang": "让",
    "rao": "扰",
    "re": "热",
    "ren": "任",
    "ri": "日",
    "rong": "融溶",
    "rou": "柔",
    "ru": "入",
    "rui": "锐",
    "run": "润",
    "ruo": "弱",
    "sai": "赛",
    "san": "三散",
    "sang": "桑",
    "sao": "扫",
    "se": "色",
    "sen": "森",
    "sha": "沙",
    "shai": "晒",
    "shan": "山扇",
    "shang": "上",
    "shao": "少",
    "she": "射",
    "shen": "深伸渗",
    "sheng": "生",
    "shi": "是矢湿石识视蚀",
    "shou": "手",
    "shu": "数输属",
    "shua": "刷",
    "shui": "水",
    "shun": "顺",
    "shuo": "说",
    "si": "四丝斯",
    "song": "松",
    "su": "素速",
    "suan": "算",
    "sui": "随碎",
    "sun": "损",
    "suo": "索缩",
    "tai": "态泰太苔",
    "tang": "淌",
    "te": "特",
    "ti": "体提梯替",
    "tian": "添天填",
    "tiao": "条调",
    "tie": "铁贴",
    "tong": "通统",
    "tou": "头透投",
    "tu": "图土凸",
    "tuan": "团",
    "tui": "推褪",
    "tun": "吞",
    "tuo": "拖",
    "wa": "瓦",
    "wai": "外",
    "wan": "弯",
    "wang": "网",
    "wei": "为位微维围",
    "wen": "文纹温",
    "wo": "沃涡窝",
    "wu": "污无物雾五",
    "xi": "晰细隙息",
    "xia": "下",
    "xian": "弦线限纤显藓",
    "xiang": "像向象相",
    "xiao": "小效消校",
    "xie": "斜",
    "xin": "信",
    "xing": "型形性星",
    "xiu": "修锈",
    "xu": "序絮续",
    "xuan": "旋选渲漩",
    "xue": "雪",
    "xun": "循",
    "ya": "压",
    "yan": "颜延岩",
    "yang": "样阳",
    "ye": "液",
    "yi": "一以伊异易移",
    "yin": "引阴",
    "ying": "映影应",
    "you": "油有",
    "yu": "与于余域预阈",
    "yuan": "原圆缘",
    "yun": "云匀运",
    "za": "杂",
    "zan": "攒",
    "zang": "脏",
    "zao": "噪",
    "ze": "泽择",
    "zhan": "展",
    "zhang": "张章",
    "zhao": "着照找罩",
    "zhe": "折遮褶",
    "zhen": "阵",
    "zheng": "整正",
    "zhi": "值直指质织枝脂制置纸智",
    "zhong": "中重",
    "zhou": "周轴皱",
    "zhu": "主",
    "zhuan": "转砖",
    "zhuang": "状",
    "zhui": "追",
    "zhun": "准",
    "zhuo": "着",
    "zi": "字自子渍",
    "zong": "综踪",
    "zui": "最",
    "zuo": "坐做",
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
