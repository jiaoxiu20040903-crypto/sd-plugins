# -*- coding: utf-8 -*-
"""
Substance 3D Designer 官方中英节点对照词典
原则：
1. 严格从本机安装的官方 resources/translations/substance_zh.qm 动态提取官方译名；
2. 仅收录官方实际存在中文译名的原子节点（Compositing 26 个 + FX-Map 4 个 + Function Graph 81 个）；
3. 全部 508 个内置库节点以及 HSL / FX-Map / SVG / 2Pow / Pow / If...Else 均无官方中文，
   完全保持官方英文原名，绝不做任何强行翻译。
"""

from __future__ import annotations

import logging
import os
import re
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .pinyin_lite import contains_cjk, text_to_pinyin_keys

logger = logging.getLogger("bilingual_node_search")

_TOKEN_SPLIT_RE = re.compile(r"[^A-Za-z0-9]+")
_CAMEL_RE = re.compile(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Za-z])(?=[0-9])|(?<=[0-9])(?=[A-Za-z])")

# 官方原子节点定义表: (图类型, sdDefinitionId, 官方英文名, 官方 QM 优先上下文, 离线兜底官方中文名)
# 说明：启动时会优先以本机 substance_zh.qm 的真实译文为准，保证 100% 同步当前安装版本；
# 仅在无法读取 .qm 文件时才回退到核对过的 14.1.0 官方中文译文。
OFFICIAL_ATOMIC_SPECS: Tuple[Tuple[str, str, str, Tuple[str, ...], str], ...] = (
    # --- Compositing Graph (26 个有官方中文；HSL / FX-Map / SVG 官方保持英文) ---
    ("Compositing", "sbs::compositing::gradient", "Gradient Map", ("Alg::SBSData::Desc::Filters",), "渐变映射"),
    ("Compositing", "sbs::compositing::blend", "Blend", ("Alg::SBSData::Desc::Filters",), "混合"),
    ("Compositing", "sbs::compositing::blur", "Blur", ("Alg::SBSData::Desc::Filters",), "模糊"),
    ("Compositing", "sbs::compositing::dirmotionblur", "Directional Blur", ("Alg::SBSData::Desc::Filters",), "方向模糊"),
    ("Compositing", "sbs::compositing::directionalwarp", "Directional Warp", ("Alg::SBSData::Desc::Filters",), "方向变形"),
    ("Compositing", "sbs::compositing::sharpen", "Sharpen", ("Alg::SBSData::Desc::Filters",), "锐化"),
    ("Compositing", "sbs::compositing::levels", "Levels", ("Alg::SBSData::Desc::Filters",), "色阶"),
    ("Compositing", "sbs::compositing::bitmap", "Bitmap", ("Alg::SBSData::Desc::Filters",), "位图"),
    ("Compositing", "sbs::compositing::text", "Text", ("Alg::SBSData::Desc::Filters",), "文本"),
    ("Compositing", "sbs::compositing::normal", "Normal", ("Alg::SBSData::Desc::Filters",), "法线"),
    ("Compositing", "sbs::compositing::transformation", "Transformation 2D", ("Alg::SBSData::Desc::Filters",), "2D 变形"),
    ("Compositing", "sbs::compositing::dyngradient", "Gradient (Dynamic)", ("Alg::SBSData::Desc::Filters",), "渐变（动态）"),
    ("Compositing", "sbs::compositing::pixelprocessor", "Pixel Processor", ("Alg::SBSData::Desc::Filters",), "像素处理器"),
    ("Compositing", "sbs::compositing::distance", "Distance", ("Alg::SBSData::Desc::Filters",), "距离"),
    ("Compositing", "sbs::compositing::curve", "Curve", ("Alg::SBSData::Desc::Filters",), "曲线"),
    ("Compositing", "sbs::compositing::valueprocessor", "Value Processor", ("Alg::SBSData::Desc::Filters",), "值处理器"),
    ("Compositing", "sbs::compositing::grayscaleconversion", "Grayscale Conversion", ("Alg::SBSData::Desc::Filters",), "灰度转换"),
    ("Compositing", "sbs::compositing::shuffle", "Channels Shuffle", ("Alg::SBSData::Desc::Filters",), "通道随机排列"),
    ("Compositing", "sbs::compositing::uniform", "Uniform Color", ("Alg::SBSData::Desc::Filters",), "均一颜色"),
    ("Compositing", "sbs::compositing::warp", "Warp", ("Alg::SBSData::Desc::Filters",), "变形"),
    ("Compositing", "sbs::compositing::emboss", "Emboss", ("Alg::SBSData::Desc::Filters",), "浮雕效果"),
    ("Compositing", "sbs::compositing::input_color", "Input Color", ("QObject", "Alg::SBSData::Desc::Filters"), "输入颜色"),
    ("Compositing", "sbs::compositing::input_grayscale", "Input Grayscale", ("QObject", "Alg::SBSData::Desc::Filters"), "输入灰度"),
    ("Compositing", "sbs::compositing::input_value", "Input Value", ("QObject", "Alg::SBSData::Desc::Filters"), "输入值"),
    ("Compositing", "sbs::compositing::output", "Output", ("Alg::SBSData::Desc::Filters", "QObject"), "输出"),
    ("Compositing", "sbs::compositing::passthrough", "Dot", ("Alg::SBSData::Desc::Filters", "QObject"), "网点"),

    # --- FX-Map Graph (4 个，全部有官方中文) ---
    ("FX-Map", "sbs::fxmap::paramset", "Quadrant", ("Alg::SBSData::Desc::Filters",), "象限"),
    ("FX-Map", "sbs::fxmap::markov2", "Switch", ("Alg::SBSData::Desc::Filters",), "切换"),
    ("FX-Map", "sbs::fxmap::addnode", "Iterate", ("Alg::SBSData::Desc::Filters",), "迭代"),
    ("FX-Map", "sbs::fxmap::passthrough", "Dot", ("Alg::SBSData::Desc::Filters", "QObject"), "网点"),

    # --- Function Graph (81 个有官方中文；2Pow / Pow / If...Else 官方保持英文) ---
    ("Function", "sbs::function::const_float1", "Float", ("Alg::SBSData::Desc::Functions",), "浮点"),
    ("Function", "sbs::function::const_float2", "Float2", ("Alg::SBSData::Desc::Functions",), "浮点 2"),
    ("Function", "sbs::function::const_float3", "Float3", ("Alg::SBSData::Desc::Functions",), "浮点 3"),
    ("Function", "sbs::function::const_float4", "Float4", ("Alg::SBSData::Desc::Functions",), "浮点 4"),
    ("Function", "sbs::function::const_int1", "Integer", ("Alg::SBSData::Desc::Functions",), "整数"),
    ("Function", "sbs::function::const_int2", "Integer2", ("Alg::SBSData::Desc::Functions",), "整数 2"),
    ("Function", "sbs::function::const_int3", "Integer3", ("Alg::SBSData::Desc::Functions",), "整数 3"),
    ("Function", "sbs::function::const_int4", "Integer4", ("Alg::SBSData::Desc::Functions",), "整数 4"),
    ("Function", "sbs::function::const_bool", "Boolean", ("Alg::SBSData::Desc::Functions",), "布尔型"),
    ("Function", "sbs::function::const_string", "String", ("Alg::SBSData::Desc::Functions",), "字符串"),
    ("Function", "sbs::function::vector2", "Vector Float2", ("Alg::SBSData::Desc::Functions",), "矢量浮点 2"),
    ("Function", "sbs::function::vector3", "Vector Float3", ("Alg::SBSData::Desc::Functions",), "矢量浮点 3"),
    ("Function", "sbs::function::vector4", "Vector Float4", ("Alg::SBSData::Desc::Functions",), "矢量浮点 4"),
    ("Function", "sbs::function::swizzle1", "Swizzle Float1", ("Alg::SBSData::Desc::Functions",), "Swizzle 浮点 1"),
    ("Function", "sbs::function::swizzle2", "Swizzle Float2", ("Alg::SBSData::Desc::Functions",), "Swizzle 浮点 2"),
    ("Function", "sbs::function::swizzle3", "Swizzle Float3", ("Alg::SBSData::Desc::Functions",), "Swizzle 浮点 3"),
    ("Function", "sbs::function::swizzle4", "Swizzle Float4", ("Alg::SBSData::Desc::Functions",), "Swizzle 浮点 4"),
    ("Function", "sbs::function::ivector2", "Vector Integer2", ("Alg::SBSData::Desc::Functions",), "矢量整数 2"),
    ("Function", "sbs::function::ivector3", "Vector Integer3", ("Alg::SBSData::Desc::Functions",), "矢量整数 3"),
    ("Function", "sbs::function::ivector4", "Vector Integer4", ("Alg::SBSData::Desc::Functions",), "矢量整数 4"),
    ("Function", "sbs::function::iswizzle1", "Swizzle Integer1", ("Alg::SBSData::Desc::Functions",), "Swizzle 整数 1"),
    ("Function", "sbs::function::iswizzle2", "Swizzle Integer2", ("Alg::SBSData::Desc::Functions",), "Swizzle 整数 2"),
    ("Function", "sbs::function::iswizzle3", "Swizzle Integer3", ("Alg::SBSData::Desc::Functions",), "Swizzle 整数 3"),
    ("Function", "sbs::function::iswizzle4", "Swizzle Integer4", ("Alg::SBSData::Desc::Functions",), "Swizzle 整数 4"),
    ("Function", "sbs::function::set", "Set", ("Alg::SBSData::Desc::Functions",), "着色器列表"),
    ("Function", "sbs::function::get_float1", "Get Float", ("Alg::SBSData::Desc::Functions",), "获取浮点"),
    ("Function", "sbs::function::get_float2", "Get Float2", ("Alg::SBSData::Desc::Functions",), "获取浮点 2"),
    ("Function", "sbs::function::get_float3", "Get Float3", ("Alg::SBSData::Desc::Functions",), "获取浮点 3"),
    ("Function", "sbs::function::get_float4", "Get Float4", ("Alg::SBSData::Desc::Functions",), "获取浮点 4"),
    ("Function", "sbs::function::get_integer1", "Get Integer", ("Alg::SBSData::Desc::Functions",), "获取整数"),
    ("Function", "sbs::function::get_integer2", "Get Integer2", ("Alg::SBSData::Desc::Functions",), "获取整数 2"),
    ("Function", "sbs::function::get_integer3", "Get Integer3", ("Alg::SBSData::Desc::Functions",), "获取整数 3"),
    ("Function", "sbs::function::get_integer4", "Get Integer4", ("Alg::SBSData::Desc::Functions",), "获取整数 4"),
    ("Function", "sbs::function::get_bool", "Get Boolean", ("Alg::SBSData::Desc::Functions",), "获取布尔"),
    ("Function", "sbs::function::get_string", "Get String", ("Alg::SBSData::Desc::Functions",), "获取字符串"),
    ("Function", "sbs::function::samplelum", "Sample Gray", ("Alg::SBSData::Desc::Functions",), "样本灰色"),
    ("Function", "sbs::function::samplecol", "Sample Color", ("Alg::SBSData::Desc::Functions",), "取样颜色"),
    ("Function", "sbs::function::tofloat", "To Float", ("Alg::SBSData::Desc::Functions",), "到浮点"),
    ("Function", "sbs::function::tofloat2", "To Float2", ("Alg::SBSData::Desc::Functions",), "到浮点 2"),
    ("Function", "sbs::function::tofloat3", "To Float3", ("Alg::SBSData::Desc::Functions",), "到浮点 3"),
    ("Function", "sbs::function::tofloat4", "To Float4", ("Alg::SBSData::Desc::Functions",), "到浮点 4"),
    ("Function", "sbs::function::toint1", "To Integer", ("Alg::SBSData::Desc::Functions",), "到整数"),
    ("Function", "sbs::function::toint2", "To Integer2", ("Alg::SBSData::Desc::Functions",), "到整数 2"),
    ("Function", "sbs::function::toint3", "To Integer3", ("Alg::SBSData::Desc::Functions",), "到整数 3"),
    ("Function", "sbs::function::toint4", "To Integer4", ("Alg::SBSData::Desc::Functions",), "到整数 4"),
    ("Function", "sbs::function::add", "Add", ("Alg::SBSData::Desc::Functions",), "添加"),
    ("Function", "sbs::function::sub", "Subtraction", ("Alg::SBSData::Desc::Functions",), "减"),
    ("Function", "sbs::function::mul", "Multiplication", ("Alg::SBSData::Desc::Functions",), "乘"),
    ("Function", "sbs::function::mulscalar", "Scalar Multiplication", ("Alg::SBSData::Desc::Functions",), "标量乘法"),
    ("Function", "sbs::function::div", "Division", ("Alg::SBSData::Desc::Functions",), "除"),
    ("Function", "sbs::function::neg", "Negation", ("Alg::SBSData::Desc::Functions",), "求反"),
    ("Function", "sbs::function::mod", "Modulo", ("Alg::SBSData::Desc::Functions",), "模数"),
    ("Function", "sbs::function::dot", "Dot Product", ("Alg::SBSData::Desc::Functions",), "点积"),
    ("Function", "sbs::function::and", "And", ("Alg::SBSData::Desc::Functions",), "与"),
    ("Function", "sbs::function::or", "Or", ("Alg::SBSData::Desc::Functions",), "或"),
    ("Function", "sbs::function::not", "Not", ("Alg::SBSData::Desc::Functions",), "不是"),
    ("Function", "sbs::function::eq", "Equal", ("Alg::SBSData::Desc::Functions",), "等于"),
    ("Function", "sbs::function::noteq", "Not Equal", ("Alg::SBSData::Desc::Functions",), "不等于"),
    ("Function", "sbs::function::gt", "Greater", ("Alg::SBSData::Desc::Functions",), "大于"),
    ("Function", "sbs::function::gteq", "Greater or Equal", ("Alg::SBSData::Desc::Functions",), "大于等于"),
    ("Function", "sbs::function::lr", "Lower", ("Alg::SBSData::Desc::Functions",), "较低"),
    ("Function", "sbs::function::lreq", "Lower or Equal", ("Alg::SBSData::Desc::Functions",), "小于或等于"),
    ("Function", "sbs::function::abs", "Absolute", ("Alg::SBSData::Desc::Functions",), "绝对"),
    ("Function", "sbs::function::floor", "Floor", ("Alg::SBSData::Desc::Functions",), "下限"),
    ("Function", "sbs::function::ceil", "Ceil", ("Alg::SBSData::Desc::Functions",), "上限"),
    ("Function", "sbs::function::cos", "Cosine", ("Alg::SBSData::Desc::Functions",), "余弦"),
    ("Function", "sbs::function::sin", "Sine", ("Alg::SBSData::Desc::Functions",), "正弦"),
    ("Function", "sbs::function::tan", "Tangent", ("Alg::SBSData::Desc::Functions",), "切线"),
    ("Function", "sbs::function::atan2", "Arc Tangent 2", ("Alg::SBSData::Desc::Functions",), "反正切 2"),
    ("Function", "sbs::function::cartesian", "Cartesian", ("Alg::SBSData::Desc::Functions",), "直角坐标"),
    ("Function", "sbs::function::sqrt", "Square Root", ("Alg::SBSData::Desc::Functions",), "平方根"),
    ("Function", "sbs::function::log", "Logarithm", ("Alg::SBSData::Desc::Functions",), "对数"),
    ("Function", "sbs::function::exp", "Exponential", ("Alg::SBSData::Desc::Functions",), "指数"),
    ("Function", "sbs::function::log2", "Logarithm base 2", ("Alg::SBSData::Desc::Functions",), "以 2 为底的对数"),
    ("Function", "sbs::function::lerp", "Linear Interpolation", ("Alg::SBSData::Desc::Functions",), "线性插值"),
    ("Function", "sbs::function::min", "Minimum", ("Alg::SBSData::Desc::Functions",), "最小"),
    ("Function", "sbs::function::max", "Maximum", ("Alg::SBSData::Desc::Functions",), "最大"),
    ("Function", "sbs::function::rand", "Random", ("Alg::SBSData::Desc::Functions",), "随机"),
    ("Function", "sbs::function::sequence", "Sequence", ("Alg::SBSData::Desc::Functions",), "序列"),
    ("Function", "sbs::function::while", "While Loop", ("Alg::SBSData::Desc::Functions",), "当型循环"),
    ("Function", "sbs::function::passthrough", "Dot", ("Alg::SBSData::Desc::Functions", "Alg::SBSData::Desc::Filters", "QObject"), "网点"),
)


def normalize_key(text: str) -> str:
    """大小写不敏感且归一化全角括号与多余空白。"""
    s = text.strip().lower().replace("（", "(").replace("）", ")")
    return " ".join(s.split())


def extract_english_words(text: str) -> List[str]:
    expanded = _CAMEL_RE.sub(" ", text)
    return [w.lower() for w in _TOKEN_SPLIT_RE.split(expanded) if w]


def build_acronym(text: str) -> str:
    words = extract_english_words(text)
    if len(words) < 2:
        return ""
    return "".join(w[0] for w in words if w)


def _find_substance_zh_qm(install_dir: Optional[str] = None) -> Optional[Path]:
    candidates: List[Path] = []
    if install_dir:
        candidates.append(Path(install_dir) / "resources" / "translations" / "substance_zh.qm")
    candidates.append(
        Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        / "Adobe" / "Adobe Substance 3D Designer" / "resources" / "translations" / "substance_zh.qm"
    )
    for p in candidates:
        if p.is_file():
            return p
    return None


def _parse_qm_map(qm_path: Path) -> Dict[Tuple[str, str], str]:
    """解析 Qt .qm 文件，返回 {(context, source): translation}。"""
    data = qm_path.read_bytes()
    if len(data) < 16:
        return {}
    pos = 16
    msgs: Optional[bytes] = None
    while pos + 5 <= len(data):
        tag = data[pos]
        length = struct.unpack(">I", data[pos + 1 : pos + 5])[0]
        if pos + 5 + length > len(data):
            break
        if tag == 0x69:
            msgs = data[pos + 5 : pos + 5 + length]
            break
        pos += 5 + length
    if not msgs:
        return {}

    result: Dict[Tuple[str, str], str] = {}
    i = 0
    total = len(msgs)
    while i < total:
        rec: Dict[str, str] = {}
        while i < total:
            tag = msgs[i]
            i += 1
            if tag == 1:
                break
            elif tag == 2:
                l = struct.unpack(">I", msgs[i : i + 4])[0]; i += 4
                rec["src"] = msgs[i : i + l].decode("utf-16-be", "replace"); i += l
            elif tag == 3:
                l = struct.unpack(">I", msgs[i : i + 4])[0]; i += 4
                rec["tr"] = msgs[i : i + l].decode("utf-16-be", "replace"); i += l
            elif tag == 4:
                l = struct.unpack(">I", msgs[i : i + 4])[0]; i += 4
                rec["ctx"] = msgs[i : i + l].decode("utf-16-be", "replace"); i += l
            elif tag == 5:
                i += 4
            elif tag == 6:
                l = struct.unpack(">I", msgs[i : i + 4])[0]; i += 4
                rec["src"] = msgs[i : i + l].decode("utf-8", "replace"); i += l
            elif tag == 7:
                l = struct.unpack(">I", msgs[i : i + 4])[0]; i += 4
                rec["ctx"] = msgs[i : i + l].decode("utf-8", "replace"); i += l
            elif tag == 8:
                l = struct.unpack(">I", msgs[i : i + 4])[0]; i += 4
                i += l
            else:
                i = total
                break
        if rec.get("src") and rec.get("tr"):
            result[(rec.get("ctx", ""), rec["src"])] = rec["tr"]
    return result


@dataclass(frozen=True)
class OfficialNodeEntry:
    """单个拥有官方中英文对照的原子节点条目。"""

    graph_type: str
    definition_id: str
    en_name: str
    zh_name: str
    en_norm: str = ""
    zh_norm: str = ""
    en_words: Tuple[str, ...] = field(default_factory=tuple)
    en_acronym: str = ""
    pinyin_full: Tuple[str, ...] = field(default_factory=tuple)
    pinyin_init: Tuple[str, ...] = field(default_factory=tuple)


class OfficialBilingualDictionary:
    """
    严格官方中英文原子节点词典。
    对不存在官方中文的节点（如 508 个库节点及 HSL / FX-Map / SVG / Pow 等），lookup 返回 None。
    """

    def __init__(self, install_dir: Optional[str] = None) -> None:
        self._install_dir = install_dir
        self._entries: List[OfficialNodeEntry] = []
        self._by_en_norm: Dict[str, List[OfficialNodeEntry]] = {}
        self._by_zh_norm: Dict[str, List[OfficialNodeEntry]] = {}
        self._by_def_id: Dict[str, OfficialNodeEntry] = {}
        self._qm_source_path: Optional[Path] = None
        self.reload()

    @property
    def entries(self) -> List[OfficialNodeEntry]:
        return list(self._entries)

    @property
    def qm_source_path(self) -> Optional[Path]:
        return self._qm_source_path

    def reload(self) -> None:
        self._entries.clear()
        self._by_en_norm.clear()
        self._by_zh_norm.clear()
        self._by_def_id.clear()

        qm_map: Dict[Tuple[str, str], str] = {}
        qm_path = _find_substance_zh_qm(self._install_dir)
        self._qm_source_path = qm_path
        if qm_path is not None:
            try:
                qm_map = _parse_qm_map(qm_path)
            except Exception as exc:
                logger.warning("解析官方中文翻译文件失败，将使用内置官方核对表: %s", exc)

        for graph_type, def_id, en_name, ctxs, fallback_zh in OFFICIAL_ATOMIC_SPECS:
            zh_name = ""
            for ctx in ctxs:
                found = qm_map.get((ctx, en_name))
                if found and found.strip() and found.strip() != en_name:
                    zh_name = found.strip()
                    break
            if not zh_name:
                zh_name = fallback_zh
            if not zh_name or zh_name == en_name:
                continue

            en_norm = normalize_key(en_name)
            zh_norm = normalize_key(zh_name)
            py_full, py_init = text_to_pinyin_keys(zh_name)
            entry = OfficialNodeEntry(
                graph_type=graph_type,
                definition_id=def_id,
                en_name=en_name,
                zh_name=zh_name,
                en_norm=en_norm,
                zh_norm=zh_norm,
                en_words=tuple(extract_english_words(en_name)),
                en_acronym=build_acronym(en_name),
                pinyin_full=tuple(py_full),
                pinyin_init=tuple(py_init),
            )
            self._entries.append(entry)
            self._by_en_norm.setdefault(en_norm, []).append(entry)
            self._by_zh_norm.setdefault(zh_norm, []).append(entry)
            self._by_def_id[def_id] = entry

        logger.info(
            "官方中英节点词典加载完成: 共 %d 条（QM来源: %s）。",
            len(self._entries),
            str(self._qm_source_path) if self._qm_source_path else "内置14.1.0核对表",
        )

    def lookup_by_native_name(
        self,
        native_name: str,
        graph_type_hint: Optional[str] = None,
    ) -> Optional[OfficialNodeEntry]:
        """
        根据原生列表里的节点名称查找对应的官方中英条目。
        若该节点没有官方中文（例如全部 508 个库节点或 HSL/SVG/FX-Map），严格返回 None。
        """
        norm = normalize_key(native_name)
        if not norm:
            return None
        candidates = (
            self._by_zh_norm.get(norm) if contains_cjk(native_name) else self._by_en_norm.get(norm)
        )
        if not candidates:
            return None
        if graph_type_hint:
            for item in candidates:
                if item.graph_type == graph_type_hint:
                    return item
        return candidates[0]

    def lookup_by_definition_id(self, definition_id: str) -> Optional[OfficialNodeEntry]:
        """根据节点定义 ID（如 sbs::compositing::blend）精确查找官方条目（语言中立）。"""
        return self._by_def_id.get(definition_id.strip())
