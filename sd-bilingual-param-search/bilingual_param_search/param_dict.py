# -*- coding: utf-8 -*-
"""
Substance 3D Designer 14.1.0 属性参数中英双语与同义词词典
覆盖：
1. 常见 CG/Substance 复合短语直译与俗称 (PHRASE_ALIASES)
2. 400+ Substance 节点库高频词根 -> 中文/同义词概念表 (WORD_ALIASES)
3. 反向中文 -> 英文/同义概念索引，实现中搜英、英搜中、乱序词组（如「随机缩放」「缩放随机」「大小随机」「随机大小」互搜）
4. 零外部依赖轻量汉语拼音首字母表 (用于双语拼音速查)
"""

from __future__ import annotations

import json
import os
from typing import Dict, List, Set

_PLUGIN_ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CUSTOM_ALIASES_FILENAME = "custom_aliases.json"

# 1. 复合短语精确补充（优先级最高，保留整组高频表达）
PHRASE_ALIASES: Dict[str, List[str]] = {
    "non square expansion": ["非正方形扩展", "非方形扩展", "非正方扩展", "宽高比适应"],
    "ambient occlusion": ["环境光遮蔽", "环境遮蔽", "ao"],
    "base color": ["基础颜色", "固有色", "底色", "基础色"],
    "world space normal": ["世界空间法线", "世界法线"],
    "blending mode": ["混合模式", "叠加模式", "混色模式"],
    "blend mode": ["混合模式", "叠加模式"],
    "alpha blending": ["透明混合", "alpha混合", "通道混合"],
    "random seed": ["随机种子", "种子"],
    "output size": ["输出大小", "输出尺寸", "分辨率"],
    "pixel ratio": ["像素比例", "像素纵横比"],
    "pixel size": ["像素大小", "像素尺寸"],
    "tiling mode": ["平铺模式", "平铺方式"],
    "normal format": ["法线格式"],
    "normal intensity": ["法线强度"],
    "height range": ["高度范围"],
    "height position": ["高度位置"],
    "hue shift": ["色相偏移", "色调偏移"],
    "flood fill": ["泛洪填充", "区块填充"],
    "color space": ["色彩空间", "颜色空间"],
    "scale random": ["缩放随机", "随机缩放", "大小随机", "随机大小", "比例随机", "随机比例"],
    "size random": ["大小随机", "随机大小", "尺寸随机", "随机尺寸"],
    "rotation random": ["旋转随机", "随机旋转", "角度随机", "随机角度"],
    "position random": ["位置随机", "随机位置", "偏移随机", "随机偏移"],
    "symmetry random": ["对称随机", "随机对称"],
    "color random": ["颜色随机", "随机颜色", "色彩随机", "亮度随机"],
    "luminance random": ["亮度随机", "随机亮度", "明度随机"],
    "pattern input": ["样式输入", "图案输入"],
    "pattern specific": ["样式特定", "图案专属", "特定参数", "图案参数"],
    "global opacity": ["全局不透明度", "全局透明", "整体透明度"],
    "mask optional": ["遮罩", "蒙版"],
    "input selection": ["输入选择"],
    "ao spreading": ["ao扩散", "遮蔽扩散"],
    "show direction helper": ["显示方向辅助", "方向辅助"],
    "background color": ["背景颜色", "背景色", "底色"],
    "specular level": ["高光等级", "高光强度"],
    "specular range": ["高光范围"],
    "subsurface scattering": ["次表面散射", "sss"],
    "clear coat": ["清漆", "透明涂层"],
}

# 2. 词根 -> 中英文同义概念词列表（双向通用，词组会自动按词根组合扩展，支持任意词序搜索）
WORD_ALIASES: Dict[str, List[str]] = {
    # 尺寸 / 缩放 / 变换 / 随机（英文词根映射纯中文同义词，确保搜英文精确、搜中文泛化）
    "scale": ["缩放", "大小", "比例", "尺度"],
    "size": ["大小", "尺寸", "尺度"],
    "random": ["随机", "随机性", "杂乱", "抖动"],
    "randomness": ["随机", "随机性", "杂乱度"],
    "seed": ["种子", "随机种子"],
    "amount": ["数量", "个数", "数目", "次数", "密度"],
    "count": ["数量", "计数", "个数"],
    "number": ["数量", "编号", "个数", "数目"],
    "rotation": ["旋转", "转动", "角度"],
    "rotate": ["旋转", "转动", "角度"],
    "angle": ["角度", "夹角", "旋转"],
    "orientation": ["方向", "朝向", "旋转", "角度"],
    "position": ["位置", "坐标", "定位"],
    "pos": ["位置", "坐标"],
    "offset": ["偏移", "位移", "错位", "错开"],
    "shift": ["偏移", "移动", "移位"],
    "transform": ["变换", "变形"],
    "transformation": ["变换", "二维变换"],
    "pivot": ["轴心", "枢轴", "中心点"],
    "center": ["中心", "居中"],
    "origin": ["原点", "起点"],
    "symmetry": ["对称", "镜像"],
    "mirror": ["镜像", "对称"],
    "flip": ["翻转", "镜像"],
    "skew": ["倾斜", "斜切"],
    "slant": ["倾斜", "斜角"],
    "twist": ["扭转", "拧转"],
    "swirl": ["漩涡", "涡旋"],
    "warp": ["变形", "扭曲"],
    "warping": ["变形", "扭曲"],
    "distortion": ["畸变", "失真", "扭曲", "变形"],
    "disorder": ["混乱", "无序", "扰动", "杂乱", "打乱"],
    "variation": ["变化", "差异", "变异"],
    "non": ["非", "不"],
    "square": ["正方形", "方形", "正方"],
    "expansion": ["扩展", "延伸", "拉伸", "适应"],
    "ratio": ["比例", "纵横比", "比值"],

    # 样式 / 图形 / 几何 / 分布
    "pattern": ["样式", "图案", "形状", "纹理"],
    "style": ["样式", "风格", "图案"],
    "shape": ["形状", "外形", "图形"],
    "distribution": ["分布", "排布", "散布"],
    "filtering": ["过滤", "滤波", "采样"],
    "filter": ["过滤", "滤镜", "滤波"],
    "sampling": ["采样"],
    "samples": ["采样数", "采样", "样本"],
    "tile": ["平铺", "瓷砖", "瓦片", "网格"],
    "tiles": ["瓷砖", "瓦片", "网格"],
    "tiling": ["平铺", "重复", "拼接"],
    "splatter": ["飞溅", "散布", "喷溅"],
    "scatter": ["散布", "分散", "散射"],
    "grid": ["网格", "格子"],
    "circle": ["圆形", "圆"],
    "circular": ["圆形", "环形", "圆周"],
    "sphere": ["球形", "球体"],
    "cylinder": ["圆柱", "柱面"],
    "triangle": ["三角形", "三角"],
    "quad": ["四边形", "矩形"],
    "polygon": ["多边形"],
    "poly": ["多边", "面数"],
    "line": ["线条", "直线", "线"],
    "linear": ["线性"],
    "curve": ["曲线", "弯曲"],
    "spline": ["样条", "样条线", "曲线"],
    "splines": ["样条", "样条线"],
    "path": ["路径"],
    "paths": ["路径"],
    "coords": ["坐标"],
    "points": ["点数", "点", "控制点"],
    "point": ["点", "定点"],
    "segments": ["分段", "段数", "细分"],
    "segment": ["分段", "线段"],
    "radius": ["半径", "圆角"],
    "corner": ["角落", "拐角", "圆角"],
    "width": ["宽度", "宽"],
    "height": ["高度", "高"],
    "depth": ["深度", "深"],
    "thickness": ["厚度", "粗细"],
    "length": ["长度", "长"],
    "area": ["区域", "面积"],
    "padding": ["边距", "内边距", "留白", "填充间距"],
    "spacing": ["间距", "间隔"],
    "margin": ["边距", "外边距"],
    "bbox": ["边界框", "包围盒"],
    "envelope": ["包络", "轮廓线"],
    "profile": ["轮廓", "剖面"],

    # 颜色 / 明度 / 质感 / PBR 通道
    "color": ["颜色", "色彩", "色调"],
    "basecolor": ["基础颜色", "固有色", "底色"],
    "base": ["基础", "底层", "底"],
    "background": ["背景", "底色", "后景"],
    "backgound": ["背景", "底色"],
    "bg": ["背景", "底"],
    "foreground": ["前景"],
    "fg": ["前景"],
    "hue": ["色相", "色调"],
    "saturation": ["饱和度", "鲜艳度"],
    "luminosity": ["亮度", "明度"],
    "luminance": ["亮度", "流明", "明度"],
    "luma": ["亮度", "明度"],
    "brightness": ["亮度", "明暗"],
    "lightness": ["明度", "亮度"],
    "contrast": ["对比度", "反差"],
    "gamma": ["伽马", "灰度系数"],
    "exposure": ["曝光", "曝光度"],
    "ev": ["曝光值", "曝光"],
    "temperature": ["色温"],
    "chroma": ["色度", "彩度"],
    "desaturation": ["去饱和", "降饱和"],
    "grayscale": ["灰度", "黑白"],
    "rgb": ["rgb", "彩色", "三通道"],
    "srgb": ["srgb", "标准色域"],
    "acescg": ["acescg", "线性色域"],
    "red": ["红", "红色", "r通道"],
    "green": ["绿", "绿色", "g通道"],
    "blue": ["蓝", "蓝色", "b通道"],
    "alpha": ["透明", "透明通道", "阿尔法"],
    "opacity": ["不透明度", "透明度", "浓淡"],
    "invert": ["反转", "反向", "反相"],
    "reverse": ["反转", "逆向", "倒序"],
    "roughness": ["粗糙度"],
    "glossiness": ["光泽度", "光滑度"],
    "metallic": ["金属度"],
    "metal": ["金属"],
    "specular": ["高光", "镜面反射"],
    "reflectance": ["反射率", "高光反射"],
    "reflection": ["反射"],
    "diffuse": ["漫反射", "固有色"],
    "albedo": ["反照率", "固有色", "基础色"],
    "normal": ["法线"],
    "tangent": ["切线"],
    "tangeant": ["切线"],
    "world": ["世界", "全局"],
    "wold": ["世界"],
    "space": ["空间"],
    "ambient": ["环境", "环境光"],
    "occlusion": ["遮蔽", "闭塞"],
    "ao": ["ao", "环境光遮蔽", "环境遮蔽"],
    "emissive": ["自发光", "发光"],
    "glow": ["辉光", "发光"],
    "bloom": ["泛光", "辉光"],
    "displacement": ["置换", "位移凹凸"],
    "anisotropy": ["各向异性"],
    "anisotropic": ["各向异性"],
    "coat": ["清漆", "涂层"],
    "dielectric": ["非金属", "电介质"],
    "pbr": ["pbr", "物理渲染"],
    "physical": ["物理"],

    # 混合 / 遮罩 / 滤镜 / 效果
    "blend": ["混合", "融合", "叠加"],
    "blending": ["混合", "融合", "叠加"],
    "multiply": ["正片叠底", "相乘", "乘法"],
    "multiplied": ["相乘", "叠加"],
    "mask": ["遮罩", "蒙版", "选区"],
    "matte": ["蒙版", "遮罩", "哑光"],
    "masking": ["遮罩", "蒙版"],
    "intensity": ["强度", "力度", "浓烈度"],
    "strength": ["强度", "力度"],
    "multiplier": ["乘数", "倍增", "倍率", "强度"],
    "mulitplier": ["乘数", "倍增", "倍率"],
    "balance": ["平衡", "均衡", "比例"],
    "threshold": ["阈值", "临界值", "门槛"],
    "threshlod": ["阈值", "临界值"],
    "fuzziness": ["模糊度", "羽化", "柔和度", "容差"],
    "softness": ["柔和度", "柔化", "软边"],
    "smoothness": ["平滑度", "光滑度", "圆滑度"],
    "smooth": ["平滑", "光滑", "圆滑"],
    "blur": ["模糊"],
    "gaussian": ["高斯", "高斯模糊"],
    "sharpen": ["锐化", "清晰"],
    "sharpness": ["锐度", "清晰度"],
    "sharp": ["锐利", "尖锐"],
    "slope": ["斜率", "坡度", "方向模糊"],
    "bevel": ["倒角", "斜角", "斜面"],
    "extrude": ["挤出", "凸出"],
    "emboss": ["浮雕", "凹凸"],
    "relief": ["浮雕", "起伏"],
    "distance": ["距离", "间距"],
    "curvature": ["曲率", "弯曲度"],
    "edge": ["边缘", "边"],
    "edges": ["边缘", "边角"],
    "flood": ["泛洪", "漫水"],
    "fill": ["填充"],
    "gradient": ["渐变"],
    "noise": ["噪点", "噪波", "噪声", "杂色"],
    "perlin": ["柏林", "柏林噪波"],
    "fractal": ["分形"],
    "clouds": ["云雾", "云彩噪波"],
    "grunge": ["斑驳", "脏迹", "做旧"],
    "dirt": ["污垢", "脏迹", "灰尘"],
    "dirtiness": ["脏污度", "脏迹", "污垢度"],
    "dust": ["灰尘", "浮尘"],
    "rust": ["锈迹", "生锈", "铁锈"],
    "moss": ["青苔", "苔藓"],
    "weathering": ["风化", "做旧"],
    "wear": ["磨损", "做旧", "破损"],
    "wearing": ["磨损", "破损"],
    "scratches": ["划痕", "刮痕"],
    "scratch": ["划痕", "刮痕"],
    "cracks": ["裂缝", "裂纹"],
    "creases": ["折痕", "皱褶"],
    "peeling": ["剥落", "起皮"],
    "stains": ["污渍", "水渍"],
    "drips": ["滴落", "流挂"],
    "spots": ["斑点", "点渍"],
    "age": ["老化", "年代", "做旧"],
    "damage": ["破损", "损坏"],
    "impacts": ["撞击", "弹坑"],
    "bullets": ["弹孔", "弹痕"],
    "water": ["水", "水面", "水渍"],
    "snow": ["雪", "积雪"],
    "concrete": ["混凝土", "水泥"],
    "brick": ["砖块", "砖墙"],
    "bricks": ["砖块", "砖墙"],
    "wood": ["木纹", "木材"],
    "fabric": ["织物", "布料"],
    "weave": ["编织", "织纹"],
    "fibers": ["纤维", "丝缕"],
    "fur": ["毛发", "皮毛"],
    "leather": ["皮革"],
    "rock": ["岩石", "石头"],
    "ground": ["地面", "泥土"],
    "mossy": ["长苔"],
    "crystal": ["水晶", "晶体"],
    "cartoon": ["卡通", "风格化"],

    # 通用参数 / 控制 / 方向 / 轴向 / 输入输出
    "mode": ["模式", "方式"],
    "type": ["类型", "种类"],
    "format": ["格式"],
    "precision": ["精度", "位深"],
    "resolution": ["分辨率", "清晰度"],
    "quality": ["质量", "品质"],
    "level": ["色阶", "级别", "层级", "程度"],
    "levels": ["色阶", "层级"],
    "histogram": ["直方图"],
    "range": ["范围", "区间"],
    "min": ["最小", "最小值", "下限"],
    "max": ["最大", "最大值", "上限"],
    "maximum": ["最大", "最大值"],
    "minimum": ["最小", "最小值"],
    "start": ["开始", "起点"],
    "end": ["结束", "终点"],
    "middle": ["中间", "中点"],
    "first": ["第一", "首个", "起始"],
    "last": ["最后", "末尾"],
    "value": ["值", "数值"],
    "values": ["数值"],
    "float": ["浮点", "小数"],
    "integer": ["整数"],
    "int": ["整数"],
    "bool": ["布尔", "开关"],
    "boolean": ["布尔", "开关"],
    "switch": ["开关", "切换"],
    "enable": ["启用", "开启", "开关"],
    "disable": ["禁用", "关闭"],
    "use": ["使用", "启用"],
    "used": ["已用", "启用"],
    "keep": ["保留", "保持"],
    "override": ["覆盖", "重写"],
    "auto": ["自动"],
    "custom": ["自定义"],
    "fixed": ["固定"],
    "absolute": ["绝对", "绝对值"],
    "relative": ["相对"],
    "parent": ["父级", "继承父级"],
    "global": ["全局", "整体"],
    "local": ["局部", "本地"],
    "legacy": ["旧版", "经典版", "传统"],
    "deprecated": ["已弃用", "旧版"],
    "optional": ["可选"],
    "show": ["显示"],
    "preview": ["预览"],
    "helper": ["辅助", "辅助线", "提示器"],
    "render": ["渲染"],
    "rendering": ["渲染"],
    "compute": ["计算"],
    "normalize": ["归一化", "标准化"],
    "clamp": ["钳制", "截断", "限制"],
    "quantize": ["量化", "阶梯化"],
    "dithering": ["抖动", "色阶抖动"],
    "attenuation": ["衰减", "减弱"],
    "fade": ["渐隐", "淡出", "衰减"],
    "falloff": ["衰减", "过渡"],
    "spreading": ["扩散", "蔓延"],
    "spread": ["扩散", "展开"],
    "influence": ["影响", "权重"],
    "weight": ["权重"],
    "frequency": ["频率"],
    "detail": ["细节"],
    "details": ["细节"],
    "fine": ["精细", "细小"],
    "medium": ["中等", "中级"],
    "large": ["大型", "大尺度"],
    "micro": ["微细节", "微观"],
    "macro": ["宏观"],
    "input": ["输入"],
    "inputs": ["输入", "输入端"],
    "output": ["输出"],
    "ouput": ["输出"],
    "outputs": ["输出"],
    "source": ["源", "前景", "来源"],
    "target": ["目标"],
    "selection": ["选择", "选区"],
    "channel": ["通道"],
    "channels": ["通道"],
    "index": ["索引", "序号"],
    "id": ["id", "编号", "识别"],
    "map": ["贴图", "映射"],
    "mapper": ["映射器"],
    "projection": ["投影", "投射"],
    "planar": ["平面", "平面投影"],
    "triplanar": ["三平面", "三面投影"],
    "parallax": ["视差"],
    "uv": ["uv", "坐标"],
    "uvs": ["uv", "纹理坐标"],
    "texture": ["纹理", "贴图"],
    "image": ["图像", "图片", "贴图"],
    "bitmap": ["位图"],
    "svg": ["svg", "矢量图"],
    "vector": ["矢量", "向量"],
    "vec": ["矢量", "向量"],
    "matrix": ["矩阵"],
    "array": ["数组", "阵列"],
    "list": ["列表"],
    "preset": ["预设"],
    "presets": ["预设"],
    "group": ["组", "分组"],
    "layer": ["图层", "层"],
    "material": ["材质"],
    "substance": ["物质", "材质"],
    "surface": ["表面"],
    "mesh": ["网格", "模型"],
    "vertex": ["顶点"],
    "camera": ["相机", "摄像机"],
    "view": ["视图", "视角"],
    "fov": ["视野", "视场角"],
    "focus": ["焦点", "对焦"],
    "lens": ["镜头", "透镜"],
    "light": ["灯光", "光照"],
    "lighting": ["光照", "照明"],
    "sun": ["太阳", "日光"],
    "shadow": ["阴影"],
    "shadows": ["阴影"],
    "highlight": ["高光", "高亮"],
    "hotspot": ["热点"],
    "environment": ["环境"],
    "directional": ["方向", "定向", "方向性"],
    "direction": ["方向", "朝向"],
    "horizontal": ["水平", "横向"],
    "vertical": ["垂直", "纵向"],
    "x": ["x", "x轴", "横向", "水平"],
    "y": ["y", "y轴", "纵向", "垂直"],
    "z": ["z", "z轴", "深度"],
    "left": ["左", "左侧"],
    "right": ["右", "右侧"],
    "top": ["顶部", "上", "上方"],
    "bottom": ["底部", "下", "下方"],
    "up": ["向上", "上"],
    "down": ["向下", "下"],
    "in": ["入", "内部", "输入"],
    "out": ["出", "外部", "输出"],
    "axis": ["轴", "轴线"],
    "plane": ["平面"],
    "volume": ["体积", "音量"],
    "crop": ["裁剪", "裁切"],
    "checker": ["棋盘格", "方格"],
    "cells": ["细胞", "晶格", "单元"],
    "interstice": ["缝隙", "间隙"],
    "convex": ["凸面", "凸起"],
    "concave": ["凹面", "凹陷"],
    "merge": ["合并"],
    "sum": ["求和", "相加", "总和"],
    "data": ["数据"],
    "specific": ["特定", "专属"],
    "affect": ["影响"],
    "parametrization": ["参数化"],
    "parametrisation": ["参数化"],
    "adjustment": ["调整", "调节"],
    "correction": ["校正", "修正"],
    "downscale": ["降采样", "缩小"],
    "extension": ["扩展", "延伸"],
    "hardness": ["硬度"],
    "brush": ["画笔", "笔刷"],
    "paint": ["绘制", "涂抹"],
    "trail": ["拖尾", "轨迹"],
    "palette": ["调色板", "色板"],
    "hsl": ["hsl", "色相饱和度亮度"],
    "black": ["黑色", "黑", "暗部"],
    "white": ["白色", "白", "亮部"],
    "raw": ["原始", "未处理"],
    "atlas": ["图集"],
    "generator": ["生成器"],
    "bridge": ["桥接"],
    "user": ["用户", "自定义"],
    "properties": ["属性"],
    "parameters": ["参数"],
    "instance": ["实例"],
    "basic": ["基本", "基础"],
    "attributes": ["属性", "特性"],
}

# 3. 高频中文单字轻量汉语全拼映射（首字母与全拼均可直接衍生）
_CN_PINYIN_CHAR_MAP: Dict[str, str] = {
    "随": "sui", "机": "ji", "缩": "suo", "放": "fang", "大": "da", "小": "xiao",
    "尺": "chi", "寸": "cun", "比": "bi", "例": "li", "数": "shu", "量": "liang",
    "个": "ge", "旋": "xuan", "转": "zhuan", "角": "jiao", "度": "du", "位": "wei",
    "置": "zhi", "偏": "pian", "移": "yi", "对": "dui", "称": "cheng", "镜": "jing",
    "像": "xiang", "样": "yang", "式": "shi", "图": "tu", "案": "an", "形": "xing",
    "状": "zhuang", "分": "fen", "布": "bu", "过": "guo", "滤": "lv", "采": "cai",
    "颜": "yan", "色": "se", "相": "xiang", "饱": "bao", "和": "he", "亮": "liang",
    "明": "ming", "暗": "an", "反": "fan", "差": "cha", "强": "qiang", "遮": "zhe",
    "罩": "zhao", "蒙": "meng", "版": "ban", "粗": "cu", "糙": "cao", "金": "jin",
    "属": "shu", "高": "gao", "法": "fa", "线": "xian", "光": "guang", "泽": "ze",
    "平": "ping", "铺": "pu", "重": "chong", "复": "fu", "不": "bu", "透": "tou",
    "混": "hun", "合": "he", "模": "mo", "糊": "hu", "基": "ji", "本": "ben", "参": "can",
    "实": "shi", "性": "xing", "输": "shu", "出": "chu", "入": "ru", "种": "zhong",
    "子": "zi", "扩": "kuo", "展": "zhan", "正": "zheng", "方": "fang", "非": "fei",
    "宽": "kuan", "深": "shen", "厚": "hou", "长": "chang", "半": "ban", "径": "jing",
    "圆": "yuan", "边": "bian", "缘": "yuan", "曲": "qu", "率": "lv", "斜": "xie",
    "坡": "po", "倒": "dao", "噪": "zao", "波": "bo", "点": "dian", "变": "bian",
    "扭": "niu", "扰": "rao", "动": "dong", "乱": "luan", "序": "xu", "梯": "ti",
    "渐": "jian", "阈": "yu", "值": "zhi", "均": "jun", "衡": "heng", "全": "quan",
    "局": "ju", "部": "bu", "整": "zheng", "体": "ti", "向": "xiang", "水": "shui",
    "垂": "chui", "直": "zhi", "横": "heng", "纵": "zong", "纹": "wen", "理": "li",
    "贴": "tie", "磨": "mo", "损": "sun", "划": "hua", "痕": "hen", "裂": "lie",
    "缝": "feng", "脏": "zang", "污": "wu", "锈": "xiu", "尘": "chen", "清": "qing",
    "漆": "qi", "发": "fa", "自": "zi", "换": "huan", "各": "ge", "异": "yi",
    "阶": "jie", "泛": "fan", "洪": "hong", "填": "tian", "充": "chong", "块": "kuai",
    "滑": "hua", "锐": "rui", "化": "hua", "浮": "fu", "雕": "diao", "挤": "ji",
    "距": "ju", "离": "li", "环": "huan", "境": "jing", "闭": "bi", "塞": "sai",
    "卡": "ka", "通": "tong", "木": "mu", "砖": "zhuan", "石": "shi", "皮": "pi",
    "革": "ge", "雪": "xue", "开": "kai", "关": "guan", "启": "qi", "用": "yong",
    "禁": "jin", "固": "gu", "定": "ding", "绝": "jue", "父": "fu", "级": "ji",
    "预": "yu", "览": "lan", "显": "xian", "示": "shi", "辅": "fu", "助": "zhu",
    "最": "zui", "上": "shang", "下": "xia", "左": "zuo", "右": "you", "顶": "ding",
    "底": "di", "前": "qian", "后": "hou", "网": "wang", "格": "ge", "瓷": "ci",
    "瓦": "wa", "片": "pian", "飞": "fei", "溅": "jian", "散": "san", "段": "duan",
    "细": "xi", "胞": "bao", "晶": "jing", "单": "dan", "元": "yuan", "节": "jie",
    "外": "wai", "内": "nei", "质": "zhi", "材": "cai", "感": "gan", "表": "biao",
    "面": "mian", "切": "qie", "界": "jie", "密": "mi", "杂": "za", "抖": "dou",
    "轴": "zhou", "心": "xin", "原": "yuan", "奇": "qi", "偶": "ou", "空": "kong",
    "间": "jian", "彩": "cai", "柔": "rou", "软": "ruan", "硬": "ying", "笔": "bi",
    "刷": "shua", "调": "tiao", "校": "jiao", "压": "ya", "涡": "wo", "畸": "ji",
    "倾": "qing", "翻": "fan", "范": "fan", "围": "wei", "照": "zhao", "阴": "yin",
    "影": "ying", "素": "su", "传": "chuan", "递": "di", "层": "ceng", "组": "zu",
    "设": "she", "编": "bian", "号": "hao", "次": "ci", "目": "mu", "隙": "xi",
    "凸": "tu", "凹": "ao", "倍": "bei", "剪": "jian", "裁": "cai",
}

_BASE_PHRASE_ALIASES: Dict[str, List[str]] = {k: list(v) for k, v in PHRASE_ALIASES.items()}
_BASE_WORD_ALIASES: Dict[str, List[str]] = {k: list(v) for k, v in WORD_ALIASES.items()}
_BASE_PINYIN_CHAR_MAP: Dict[str, str] = dict(_CN_PINYIN_CHAR_MAP)


def get_custom_aliases_path() -> str:
    return os.path.join(_PLUGIN_ROOT_DIR, CUSTOM_ALIASES_FILENAME)


def ensure_custom_aliases_template() -> str:
    """若用户自定义词典尚不存在，生成一份可直接编辑的中文模板文件。"""
    path = get_custom_aliases_path()
    if not os.path.exists(path):
        template = {
            "_说明": "在此添加你的专属中英同义词。保存后在搜索框右侧「▾ -> 重新加载自定义词典」即可热生效，升级插件不会被覆盖。",
            "phrase_aliases": {
                "custom edge wear": ["自定义边缘磨损", "边缘划痕"],
            },
            "word_aliases": {
                "grunge": ["垃圾", "污渍", "做旧", "脏迹"],
                "bevel": ["倒角", "斜角", "切角"],
            },
            "pinyin_chars": {},
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(template, f, ensure_ascii=False, indent=2)
    return path


def reload_dictionaries(custom_path: str | None = None) -> int:
    """重置基础词典并合并用户自定义同义词表，返回成功合并的词条数。"""
    PHRASE_ALIASES.clear()
    for k, v in _BASE_PHRASE_ALIASES.items():
        PHRASE_ALIASES[k] = list(v)

    WORD_ALIASES.clear()
    for k, v in _BASE_WORD_ALIASES.items():
        WORD_ALIASES[k] = list(v)

    _CN_PINYIN_CHAR_MAP.clear()
    _CN_PINYIN_CHAR_MAP.update(_BASE_PINYIN_CHAR_MAP)

    path = custom_path or get_custom_aliases_path()
    if not os.path.exists(path):
        return 0

    added = 0
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return 0

        for en_phrase, aliases in (data.get("phrase_aliases") or {}).items():
            if not isinstance(en_phrase, str) or not isinstance(aliases, list):
                continue
            key = en_phrase.strip().lower()
            vals = [str(a).strip() for a in aliases if str(a).strip()]
            if key and vals:
                merged = list(dict.fromkeys(PHRASE_ALIASES.get(key, []) + vals))
                PHRASE_ALIASES[key] = merged
                added += 1

        for en_word, aliases in (data.get("word_aliases") or {}).items():
            if not isinstance(en_word, str) or not isinstance(aliases, list):
                continue
            key = en_word.strip().lower()
            vals = [str(a).strip() for a in aliases if str(a).strip()]
            if key and vals:
                merged = list(dict.fromkeys(WORD_ALIASES.get(key, []) + vals))
                WORD_ALIASES[key] = merged
                added += 1

        for ch, syl in (data.get("pinyin_chars") or {}).items():
            if isinstance(ch, str) and isinstance(syl, str) and len(ch.strip()) == 1 and syl.strip().isalpha():
                _CN_PINYIN_CHAR_MAP[ch.strip()] = syl.strip().lower()
                added += 1
    except Exception:
        return added
    return added


def build_reverse_cn_index() -> Dict[str, Set[str]]:
    """构建中文单词/词根同义词 -> 对应英文词根集合的反向索引（不混入复合长短语，避免分词过长误命单词）。"""
    rev: Dict[str, Set[str]] = {}
    for en_word, cn_list in WORD_ALIASES.items():
        for cn in cn_list:
            key = cn.strip().lower()
            if not key:
                continue
            rev.setdefault(key, set()).add(en_word)
            rev.setdefault(key, set()).add(key)
    return rev


def cn_to_pinyin_initials(text: str) -> str:
    """提取字符串中的拼音首字母（ASCII 字符保留小写）。"""
    out: List[str] = []
    for ch in text:
        if ch in _CN_PINYIN_CHAR_MAP:
            out.append(_CN_PINYIN_CHAR_MAP[ch][0])
        elif "a" <= ch.lower() <= "z" or ch.isdigit():
            out.append(ch.lower())
    return "".join(out)


def cn_to_full_pinyin(text: str) -> str:
    """提取字符串中的全拼串联串（仅当全部汉字均命中拼音表时返回完整全拼，否则忽略未知汉字）。"""
    out: List[str] = []
    for ch in text:
        if ch in _CN_PINYIN_CHAR_MAP:
            out.append(_CN_PINYIN_CHAR_MAP[ch])
        elif "a" <= ch.lower() <= "z" or ch.isdigit():
            out.append(ch.lower())
    return "".join(out)


reload_dictionaries()
