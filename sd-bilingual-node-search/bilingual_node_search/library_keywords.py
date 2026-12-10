# -*- coding: utf-8 -*-
"""
Substance 3D Designer 506 个内置 .sbs 库节点纯检索中文关键词索引
核心原则：
1. 严格保持全部内置 .sbs 库节点的原生英文显示名称（绝不强译节点名称本身）；
2. 仅作为后台“意图/概念检索关键词”与拼音索引：输入「倒角 / dj」「平铺 / 砖 / pp」等中文或拼音时，
   自动召回对应的原生英文库节点（如 Bevel、Tile Sampler、Brick Generator），并在副标题标注 [检索词]。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .official_dict import build_acronym, extract_english_words, normalize_key
from .pinyin_lite import text_to_pinyin_keys

_EXACT_KEYWORDS: Dict[str, Tuple[str, ...]] = {
    "Hald CLUT": ("查找表", "色彩映射", "调色滤镜", "lut"),
    "Old painted planks": ("旧漆木板", "木板", "木纹", "旧油漆"),
    "Multiangle to Albedo": ("多角度转反照率", "多角度转固有色", "扫描去光照"),
    "Multiangle to Normal": ("多角度转法线", "扫描转法线"),
    "Gaussian 1": ("高斯渐变", "柔和圆点", "渐变圆"),
    "Gaussian 2": ("高斯渐变", "柔和圆点", "渐变圆"),
    "Star": ("星形", "五角星"),
    "Color": ("颜色混合", "着色"),
    "Base Color 8 Inputs": ("基础色合并", "固有色混合"),
    "Base Color 4  Inputs": ("基础色合并", "固有色混合"),
    "Base Color 2 Inputs": ("基础色合并", "固有色混合"),
}

_PHRASE_RULES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("tile sampler", ("平铺采样", "砖块散布", "铺砖", "散布")),
    ("tile generator", ("平铺生成", "瓷砖阵列", "砖块")),
    ("tile random", ("随机平铺", "随机砖块")),
    ("make it tile", ("无缝化", "四方连续", "去接缝", "平铺修复")),
    ("smart auto tile", ("智能无缝", "自动平铺")),
    ("slope blur", ("斜坡模糊", "坡度模糊")),
    ("anisotropic blur", ("各向异性模糊", "拉丝模糊", "方向模糊")),
    ("anisotropic kuwahara", ("各向异性桑原", "油画笔触", "水彩笔触")),
    ("anisotropic noise", ("各向异性噪点", "拉丝噪点")),
    ("blur hq", ("高质量模糊", "高清模糊")),
    ("radial blur", ("径向模糊", "旋转模糊")),
    ("non-uniform blur", ("非均匀模糊", "局部模糊")),
    ("non-uniform dir. warp", ("非均匀方向变形", "局部方向变形")),
    ("non-uniform rotation", ("非均匀旋转", "局部旋转")),
    ("non-square transform", ("非正方形变换", "宽高比调整")),
    ("median filter", ("中值滤波", "去噪平滑")),
    ("mlv", ("多级方差滤波", "保边平滑")),
    ("bevel smooth", ("平滑倒角", "柔滑斜角", "圆角")),
    ("bevel", ("倒角", "斜角", "切角")),
    ("ambient occlusion (hbao)", ("环境光遮蔽", "阴影", "ao")),
    ("ambient occlusion (rtao)", ("光线追踪遮蔽", "环境光遮蔽", "ao")),
    ("ao cancellation", ("去除遮蔽", "消除阴影")),
    ("edge detect", ("边缘检测", "线框", "分割线")),
    ("flood fill to gradient", ("洪水填充转渐变", "区块渐变")),
    ("flood fill to random color", ("洪水填充随机色", "区块随机颜色")),
    ("flood fill to random grayscale", ("洪水填充随机灰度", "区块随机灰度")),
    ("flood fill to bbox size", ("洪水填充边界尺寸", "区块大小")),
    ("flood fill to position", ("洪水填充位置", "区块坐标")),
    ("flood fill to color", ("洪水填充转颜色", "区块取色")),
    ("flood fill to grayscale", ("洪水填充转灰度", "区块取灰度")),
    ("flood fill to index", ("洪水填充索引", "区块编号")),
    ("flood fill mapper", ("洪水填充映射", "区块贴图填充")),
    ("flood fill", ("洪水填充", "泛洪", "区块识别")),
    ("histogram scan", ("直方图扫描", "对比度遮罩", "阈值推进")),
    ("non-uniform histogram scan", ("非均匀直方图扫描", "局部阈值")),
    ("histogram range", ("直方图范围", "明暗压缩")),
    ("histogram select", ("直方图选择", "灰度选区")),
    ("histogram shift", ("直方图偏移", "亮度循环")),
    ("histogram equalize", ("直方图均衡", "均亮化")),
    ("histogram compute", ("直方图统计", "直方图计算")),
    ("histogram render", ("直方图绘制", "波形图")),
    ("auto levels", ("自动色阶", "自动黑白场")),
    ("auto crop", ("自动裁剪", "自动裁切")),
    ("highpass", ("高反差", "高通滤波", "去低频")),
    ("luminance highpass", ("亮度高通", "去明暗不均")),
    ("lighting cancel", ("消除光照", "去光影", "去阴影高光")),
    ("color equalizer", ("色彩均衡", "去光照不均")),
    ("multicolor equalizer", ("多色均衡", "去除色差")),
    ("color match", ("颜色匹配", "自动校色")),
    ("color to mask", ("颜色转遮罩", "色值抠图", "取色遮罩")),
    ("color dodge", ("颜色减淡", "高亮混合")),
    ("color burn", ("颜色加深", "暗部混合")),
    ("linear burn", ("线性加深",)),
    ("color temperature", ("色温调节", "冷暖色")),
    ("channel mixer", ("通道混合器", "rgb混合")),
    ("chrominance extract", ("色度提取", "纯色提取")),
    ("contrast/luminosity", ("对比度亮度", "明暗调整")),
    ("grayscale conversion advanced", ("高级灰度转换", "去色", "明度转换")),
    ("id to mask", ("id转遮罩", "材质id遮罩")),
    ("replace color range", ("替换颜色范围", "区域换色")),
    ("replace color", ("替换颜色", "换色")),
    ("alpha merge", ("透明通道合并", "alpha合并")),
    ("alpha split", ("透明通道拆分", "alpha分离")),
    ("rgba merge", ("四通道合并", "rgba合并")),
    ("rgba split", ("四通道拆分", "rgba分离")),
    ("premultiplied to straight", ("预乘转直通", "去黑边")),
    ("straight to premultiplied", ("直通转预乘",)),
    ("cartesian to polar", ("笛卡尔转极坐标", "直角转极坐标", "环形展开")),
    ("polar to cartesian", ("极坐标转笛卡尔", "圆环转平面")),
    ("quad transform", ("四点变换", "透视变形")),
    ("trapezoid transform", ("梯形变换", "透视矫正")),
    ("safe transform", ("安全变换", "防裁切变换")),
    ("normal to height", ("法线转高度", "凹凸反推")),
    ("height to normal", ("高度转法线", "凹凸转法线")),
    ("normal blend", ("法线混合", "法线叠加")),
    ("normal combine", ("法线合并", "细节法线叠加")),
    ("normal intensity", ("法线强度",)),
    ("normal invert", ("法线反转", "翻转法线绿通道")),
    ("normal normalize", ("法线归一化", "法线标准化")),
    ("normal sobel", ("法线索贝尔", "高度转法线")),
    ("normal transform", ("法线旋转变换", "法线方向矫正")),
    ("normal uncombine", ("法线拆分", "分离法线")),
    ("normal vector rotation", ("法线矢量旋转",)),
    ("facing normal", ("朝向法线", "顶面遮罩")),
    ("bent normal", ("弯曲法线", "空腔法线")),
    ("height blend", ("高度混合", "材质高度融合")),
    ("height normal blender", ("高度法线混合",)),
    ("height map frequencies mapper", ("高度频率映射",)),
    ("height extrude", ("高度挤出",)),
    ("shape extrude", ("形状挤出", "立体挤出")),
    ("shape splatter", ("形状泼溅", "物体散布")),
    ("shape mapper", ("形状映射", "环形阵列")),
    ("shape glow", ("形状发光", "外发光")),
    ("shape drop shadow", ("形状投影", "外阴影")),
    ("shape stroke", ("形状描边", "轮廓线")),
    ("splatter circular", ("环形泼溅", "圆周阵列")),
    ("splatter", ("泼溅", "飞溅", "随机散布")),
    ("arc pavement", ("弧形铺路", "扇形石砖")),
    ("brick generator", ("砖块生成器", "砌砖")),
    ("bricks 0", ("红砖材质", "砖墙材质")),
    ("brick", ("砖块", "砌砖")),
    ("checker", ("棋盘格", "黑白格")),
    ("starburst", ("星爆", "放射线")),
    ("stripes", ("条纹", "斑马纹")),
    ("triangle grid", ("三角网格", "三角形阵列")),
    ("weave generator", ("高级编织", "织物生成")),
    ("weave", ("编织", "布纹")),
    ("fibers", ("纤维", "细丝")),
    ("messy fibers", ("杂乱纤维", "毛絮")),
    ("scratches generator", ("划痕生成器", "金属划痕")),
    ("directional scratches", ("方向划痕", "拉丝划痕")),
    ("scratches", ("划痕", "刮痕")),
    ("directional noise", ("方向噪点", "拉丝噪点")),
    ("directional distance", ("方向距离场",)),
    ("perlin noise", ("柏林噪点", "云雾噪点")),
    ("simplex noise", ("单纯形噪点",)),
    ("worley noise", ("细胞噪点", "沃罗诺伊")),
    ("voronoi", ("泰森多边形", "细胞裂纹", "沃罗诺伊")),
    ("gaussian noise", ("高斯噪点", "细颗粒噪点")),
    ("gaussian spots", ("高斯斑点", "柔和噪点")),
    ("blue noise", ("蓝噪点", "抖动噪点")),
    ("white noise", ("白噪点", "雪花噪点")),
    ("fractal sum", ("分形噪点", "自然噪点")),
    ("ridged noise", ("山脊噪点", "褶皱噪点")),
    ("bnw spots", ("黑白斑点", "污渍点")),
    ("moisture noise", ("潮湿噪点", "水渍")),
    ("microscope view", ("显微镜噪点", "细胞纹理")),
    ("clouds", ("云朵噪点", "云雾")),
    ("cells", ("细胞噪点", "蜂窝分裂")),
    ("creased", ("褶皱", "折痕")),
    ("crystal", ("晶体", "多面体结晶")),
    ("plasma", ("等离子噪点", "云团")),
    ("waveform", ("波形纹理", "波浪线")),
    ("grunge", ("做旧脏迹", "斑驳肌理")),
    ("metal edge wear", ("金属边缘磨损", "磨边掉漆")),
    ("edge wear", ("边缘磨损", "磨损遮罩")),
    ("edge damages", ("边缘破损", "崩角破损")),
    ("edge dirt", ("边缘脏迹", "缝隙积灰")),
    ("edge blur", ("边缘模糊",)),
    ("edge notch", ("边缘缺口",)),
    ("edge select", ("边缘选区",)),
    ("edge speckle", ("边缘斑点",)),
    ("mask builder", ("遮罩生成器", "综合做旧")),
    ("dripping rust", ("流淌锈迹", "流锈")),
    ("ground dirt", ("地面脏迹", "底部积灰")),
    ("selective dirt", ("局部脏迹", "选择性污垢")),
    ("sun bleach", ("日晒褪色", "发白老化")),
    ("surface brush", ("表面笔刷", "笔触遮罩")),
    ("cloth wear", ("布料磨损",)),
    ("leather wear", ("皮革磨损",)),
    ("paint wear", ("油漆剥落", "掉漆")),
    ("fiber glass", ("玻璃纤维",)),
    ("bottom to top", ("自下而上渐变", "底部遮罩")),
    ("dirt", ("脏迹", "污垢", "泥土")),
    ("dust", ("灰尘", "积灰")),
    ("grease", ("油污", "油脂")),
    ("leaks", ("渗漏", "水渍流痕")),
    ("light", ("光照遮罩", "灯光")),
    ("cracks weathering", ("裂纹风化", "龟裂做旧")),
    ("fabric weathering", ("布料风化", "织物做旧")),
    ("leather weathering", ("皮革风化",)),
    ("moss weathering", ("苔藓风化", "青苔覆盖")),
    ("rock weathering", ("岩石风化", "碎裂风化")),
    ("rust weathering", ("生锈风化", "铁锈腐蚀")),
    ("wood weathering", ("木头风化", "木裂老化")),
    ("metal weathering", ("金属风化", "漆面锈蚀")),
    ("snow cover", ("积雪覆盖", "雪景")),
    ("water level", ("水位积水", "水坑效果")),
    ("triplanar", ("三平面投影", "三轴映射")),
    ("planar projection", ("平面投影",)),
    ("bitmap to material", ("位图转材质", "照片转pbr")),
    ("base material", ("基础材质", "pbr主材质")),
    ("pbr", ("物理材质", "pbr校准")),
    ("concrete", ("混凝土", "水泥")),
    ("fabric", ("布料", "织物")),
    ("gravel", ("碎石", "砾石")),
    ("metal", ("金属", "铁板")),
    ("wood", ("木头", "木纹", "木板")),
    ("paper", ("纸张",)),
    ("cardboard", ("纸板", "瓦楞纸")),
    ("tiles", ("瓷砖", "地砖")),
    ("atlas scatter", ("图集散布", "碎片散落")),
    ("atlas splitter", ("图集拆分", "切分贴图")),
    ("clone patch", ("修补图章", "去接缝修复")),
    ("material", ("材质",)),
    ("multidir. warp", ("多方向变形", "多向扭曲")),
    ("vector morph", ("矢量变形融合",)),
    ("vector warp", ("矢量变形", "向量扭曲")),
    ("reaction diffusion", ("反应扩散", "生物斑纹")),
    ("fxaa", ("抗锯齿", "边缘平滑")),
    ("curvature", ("曲率", "凹凸边缘")),
    ("emboss with gloss", ("光泽浮雕",)),
    ("uber emboss", ("超级浮雕", "多层浮雕")),
    ("spot emboss", ("点状浮雕",)),
    ("cross section", ("截面", "剖面")),
    ("extend shape", ("形状延伸", "边缘外扩")),
    ("mirror", ("镜像", "对称")),
    ("symmetry", ("对称",)),
    ("mosaic", ("马赛克", "像素化")),
    ("swirl", ("漩涡", "旋转扭曲")),
    ("skew", ("倾斜", "斜切")),
    ("clamp", ("钳制", "范围限制")),
    ("invert", ("反相", "反转")),
    ("threshold", ("阈值", "二值化")),
    ("quantize", ("量化", "色调分离")),
    ("glow", ("发光", "辉光")),
    ("shadows", ("阴影",)),
    ("difference", ("差值", "相减对比")),
    ("dissolve", ("溶解", "噪点混合")),
    ("luminosity", ("明度混合",)),
    ("switch", ("开关切换", "选择")),
    ("gradient axial", ("轴向渐变",)),
    ("gradient circular", ("环形渐变",)),
    ("gradient linear", ("线性渐变",)),
    ("gradient radial", ("径向渐变",)),
    ("cube 3d", ("立体方块", "三维立方体")),
    ("polygon", ("多边形",)),
    ("shape", ("基础形状", "几何图形")),
    ("spline", ("样条曲线", "矢量样条")),
    ("paths", ("路径", "矢量路径")),
    ("path", ("路径",)),
    ("point list", ("点列表", "点集")),
    ("scatter", ("散布", "分布")),
    ("mesh data", ("网格烘焙数据", "模型信息")),
    ("mesh warper", ("模型贴图变形",)),
    ("mesh", ("网格",)),
    ("details to baked maps", ("细节转烘焙贴图",)),
    ("blackbody", ("黑体色温",)),
    ("exposure", ("曝光",)),
    ("panorama", ("全景贴图", "环境球")),
    ("nadir", ("天底修补",)),
    ("physical sun/sky", ("物理天空", "太阳光照")),
    ("straighten horizon", ("地平线拉直",)),
    ("hdr", ("高动态范围", "hdr环境")),
    ("caustics", ("焦散", "水波光斑")),
    ("irradiance", ("辐照度", "环境漫反射")),
    ("diffusion", ("扩散",)),
    ("upscale", ("放大清晰化",)),
    ("color palette", ("调色板", "色板")),
    ("acescg", ("色彩空间转换", "aces")),
    ("srgb", ("色彩空间转换", "srgb")),
    ("summed area table", ("积分图", "区域求和")),
    ("get size", ("获取尺寸", "分辨率读取")),
    ("season filter", ("季节滤镜", "四季变化")),
    ("post_effects", ("后期特效",)),
    ("hotspot", ("热区",)),
    ("hemisphere", ("半球",)),
    ("alveolus", ("蜂窝气孔", "微孔")),
    ("crop", ("裁剪",)),
    ("pow", ("幂次运算", "伽马")),
    ("min max", ("极值对比", "最小最大")),
    ("clone", ("克隆", "复制")),
    ("fluid", ("流体",)),
    ("liquid", ("液体",)),
    ("fur", ("毛发",)),
    ("noise", ("噪点",)),
    ("gradient", ("渐变",)),
    ("blur", ("模糊",)),
    ("blend", ("混合",)),
    ("transform", ("变换", "位移旋转")),
    ("3d texture", ("三维体纹理", "体积纹理")),
    ("3d", ("三维", "3d")),
)

_WORD_MODIFIERS: Dict[str, Tuple[str, ...]] = {
    "color": ("彩色",),
    "grayscale": ("灰度",),
    "random": ("随机",),
    "directional": ("方向",),
    "circular": ("环形",),
    "smooth": ("平滑",),
    "fast": ("快速",),
    "mapper": ("映射",),
    "generator": ("生成器",),
    "bridge": ("桥接",),
    "append": ("追加",),
    "merge": ("合并",),
    "select": ("选择",),
    "sample": ("采样",),
    "warp": ("变形",),
    "fill": ("填充",),
    "render": ("渲染",),
    "preview": ("预览",),
    "trace": ("追踪",),
    "simple": ("简易",),
    "advanced": ("高级",),
    "adjustments": ("调整",),
}

BUILTIN_SBS_LABELS: Tuple[str, ...] = ('3D Linear Gradient', '3D Perlin Noise', '3D Perlin Noise Fractal', '3D Ridged Noise Fractal',
 '3D Planar Projection Color', '3D Planar Projection Grayscale', '3D Simplex Noise', '3D Texture SDF',
 '3D Texture Position', '3D Texture Surface Render', '3D Texture Volume Render',
 '3D Texture Offset Grayscale', '3D Texture Offset Color', '3D Volume Mask', '3D Worley Noise',
 'Anisotropic Blur Color', 'Anisotropic Blur Grayscale', 'Anisotropic Kuwahara Color',
 'Anisotropic Kuwahara Grayscale', 'AO Cancellation', 'Atlas Scatter', 'Atlas Splitter',
 'Auto Crop Grayscale', 'Auto Crop Color', 'Auto Levels', 'Bevel', 'Bevel Smooth',
 'Bitmap to Material Light', 'Blackbody', 'Difference', 'Color', 'Color Dodge', 'Color Burn', 'Linear Burn',
 'Dissolve', 'Luminosity', 'Multiswitch Color', 'Multiswitch Grayscale', 'Switch Grayscale', 'Switch Color',
 'Blue Noise Fast', 'Blur HQ Color', 'Blur HQ Grayscale', 'Cartesian To Polar Color',
 'Polar to Cartesian Color', 'Cartesian To Polar Grayscale', 'Polar to Cartesian Grayscale',
 'Channel Mixer', 'Chrominance Extract', 'Clamp Grayscale', 'Clamp Color', 'Clone', 'Clone Patch Color',
 'Clone Patch Grayscale', 'Multiclone Patch Color', 'Multiclone Patch Grayscale', 'Material Clone Patch',
 'Color Equalizer', 'Multicolor Equalizer', 'Color Match', 'Linear sRGB to ACEScg', 'ACESCg to Linear sRGB',
 'sRGB to ACESCg', 'ACEScg to sRGB', 'Linear sRGB to sRGB Color', 'sRGB to Linear sRGB Color',
 'Linear sRGB to sRGB Grayscale', 'sRGB to Linear sRGB Grayscale', 'Color Temperature Adjustment',
 'Color to Mask', 'Contrast/Luminosity Color', 'Contrast/Luminosity Grayscale', 'Cracks Weathering',
 'Crop Color', 'Crop Grayscale', 'Multicrop Color', 'Multicrop Grayscale', 'Material Crop', 'Cross Section',
 'Curvature', 'Curvature Smooth', 'Curvature Sobel', 'Details to Baked Maps', 'Diffusion Color',
 'Diffusion Grayscale', 'Diffusion UV', 'Directional Distance', 'Edge Detect', 'Emboss With Gloss',
 'Exposure', 'Extend Shape Grayscale', 'Extend Shape Color', 'Fabric Weathering', 'Facing Normal',
 'Flood Fill', 'Flood Fill to Gradient', 'Flood Fill to Random Color', 'Flood Fill to Random Grayscale',
 'Flood Fill to BBox Size', 'Flood Fill to Position', 'Flood Fill to Color', 'Flood Fill to Grayscale',
 'Flood Fill Mapper Grayscale', 'Flood Fill Mapper Color', 'Flood Fill to Index', 'FXAA Color',
 'FXAA Grayscale', 'Glow Color', 'Glow Grayscale', 'Clamp (deprecated)', 'Gradient Axial',
 'Gradient Axial Reflected', 'Gradient Circular', 'Gradient Linear 1', 'Gradient Linear 2',
 'Gradient Linear 3', 'Gradient Radial', 'Grayscale Conversion Advanced', 'Grunge Concrete', 'Grunge Damas',
 'Grunge Galvanic Large', 'Grunge Galvanic Small', 'Grunge Leaks', 'Grunge Leaky Paint',
 'Grunge Rough Dirty', 'Grunge Rust Fine', 'Grunge Scratches Dirty', 'Grunge Scratches Fine',
 'Grunge Scratches Rough', 'Grunge Shavings', 'Grunge Splashes Dusty', 'Grunge Spots', 'Grunge Spots Dirty',
 'Hald CLUT', 'Ambient Occlusion (HBAO)', 'Exposure Preview', 'HDR Merge', 'HDR Range Viewer Grayscale',
 'HDR Range Viewer Color', 'Height Blend', 'Height Extrude', 'Height Map Frequencies Mapper',
 'Height Normal Blender', 'Height to Normal World Units', 'Highpass Color', 'Highpass Grayscale',
 'Histogram Range', 'Histogram Scan', 'Non-Uniform Histogram Scan', 'Histogram Select', 'Histogram Shift',
 'Histogram Compute', 'Histogram Equalize', 'Histogram Render', 'ID To Mask Grayscale', 'Invert Color',
 'Invert Grayscale', 'Leather Weathering', 'Lighting Cancel High Frequencies',
 'Lighting Cancel Low Frequencies', 'Luminance Highpass', 'Make It Tile Patch Color',
 'Make It Tile Patch Grayscale', 'Make It Tile Photo Color', 'Make It Tile Photo Grayscale',
 'Material Adjustment Blend', 'Material Blend', 'Material Color Blend', 'Material Height Blend',
 'Material Mesh Data Blender', 'Material Selector', 'Material Switch', 'Material Transform', 'Bricks 001',
 'Bricks 005', 'Cardboard 001', 'Concrete 002', 'Concrete 006', 'Concrete 010', 'Concrete 011',
 'Concrete 044', 'Concrete 070', 'Fabric 002', 'Fabric 009', 'Fabric 025', 'Gravel', 'Metal 002',
 'Metal 003', 'Metal 006', 'Metal plate 001', 'Metal plate 004', 'Old painted planks', 'Paper 005',
 'Rough concrete with lines', 'Tiles 002', 'Tiles 008', 'Tiles 011', 'Tiles 025', 'Wood american cherry',
 'Snow Cover', 'Water Level', 'MLV Color', 'MLV Grayscale', 'Median Filter Color',
 'Median Filter Grayscale', 'Base Color 8 Inputs', 'Base Color 4  Inputs', 'Base Color 2 Inputs',
 'Mesh Data Combiner', 'Mesh Warper', 'Bottom To Top', 'Cloth Wear', 'Dirt', 'Dripping Rust', 'Dust',
 'Edge Blur', 'Edge Damages', 'Edge Dirt', 'Edge Notch', 'Edge Select', 'Edge Speckle', 'Edge Wear',
 'Fiber Glass Edge Wear', 'Grease', 'Ground Dirt', 'Leaks', 'Leather Wear', 'Light', 'Mask Builder',
 'Metal Edge Wear', 'Paint Wear', 'Selective Dirt', 'Sun Bleach', 'Surface Brush', 'Min Max',
 'Mirror Color', 'Mirror Grayscale', 'Mosaic Color', 'Mosaic Grayscale', 'Moss Weathering',
 'Multidir. Warp Grayscale', 'Multidir. Warp Color', 'Multimaterial Blend', 'Multiangle to Albedo',
 'Multiangle to Normal', 'Anisotropic Noise', 'BnW Spots 1', 'BnW Spots 2', 'BnW Spots 3', 'Cells 1',
 'Cells 2', 'Cells 3', 'Cells 4', 'Clouds 1', 'Clouds 2', 'Clouds 3', 'Creased', 'Crystal 1', 'Crystal 2',
 'Directional Noise 1', 'Directional Noise 2', 'Directional Noise 3', 'Directional Noise 4',
 'Directional Scratches', 'Dirt 1', 'Dirt 2', 'Dirt 3', 'Dirt 4', 'Dirt 5', 'Dirt Gradient', 'Fluid',
 'Fractal Sum 1', 'Fractal Sum 2', 'Fractal Sum 3', 'Fractal Sum 4', 'Fractal Sum Base', 'Fur 1', 'Fur 2',
 'Fur 3', 'Gaussian Noise', 'Gaussian Spots 1', 'Gaussian Spots 2', 'Grunge Map 001', 'Grunge Map 002',
 'Grunge Map 003', 'Grunge Map 004', 'Grunge Map 005', 'Grunge Map 006', 'Grunge Map 007', 'Grunge Map 008',
 'Grunge Map 009', 'Grunge Map 010', 'Grunge Map 011', 'Grunge Map 012', 'Grunge Map 013', 'Grunge Map 014',
 'Grunge Map 015', 'Liquid', 'Messy Fibers 1', 'Messy Fibers 2', 'Messy Fibers 3', 'Microscope View',
 'Moisture Noise', 'Perlin Noise', 'Plasma', 'Noise Upscale 1', 'Noise Upscale 2', 'Noise Upscale 3',
 '3D Voronoi Fractal', '3D Voronoi', 'Voronoi', 'Voronoi Fractal', 'Non-Square Transform Color',
 'Non-Square Transform Grayscale', 'Non-Uniform Blur Color', 'Non-Uniform Blur Grayscale',
 'Non-Uniform Dir. Warp Grayscale', 'Non-Uniform Dir. Warp Color', 'Non-Uniform Rotation Grayscale',
 'Non-Uniform Rotation Color', 'Normal Blend', 'Normal Color', 'Normal Combine', 'Normal Intensity',
 'Normal Invert', 'Normal normalize', 'Normal Sobel', 'Normal to Height', 'Normal To Height HQ',
 'Normal Transform', 'Normal Uncombine', 'Normal Vector Rotation', 'Metal Weathering', 'Gradient Linear',
 'Gradient 2 Points', 'Nadir Extract', 'Nadir Patch', 'Physical Sun/Sky', 'Panorama 3D Position',
 'Panorama Rotation', 'Panorama Shape', 'Shape Light', 'Sphere Light', 'Line Light', 'Plane Light',
 'Straighten Horizon', 'Mask to Paths', 'Paths Polygon', 'Preview Paths', 'Quad Transform on Path',
 'Path 2D Transform', 'Paths Warp', 'Paths Vertex Processor', 'Paths Vertex Processor Simple',
 'Paths Select', 'Paths to Spline', 'Alveolus', 'Arc Pavement', 'Brick 1', 'Brick 2', 'Brick Generator',
 'Checker 1', 'Cube 3D', 'Cube 3D GBuffers', 'Fibers 1', 'Fibers 2', 'Gaussian 1', 'Gaussian 2', 'Mesh 1',
 'Mesh 2', 'Polygon 1', 'Polygon 2', 'Scratches Generator Normal', 'Scratches Generator', 'Shape',
 'hemisphere', 'Splatter Circular Grayscale', 'Splatter Circular Color', 'Star', 'Stripes',
 'Tile Generator Grayscale', 'Tile Generator Color', 'Tile Random Grayscale', 'Tile Random Color',
 'Tile Random 2', 'Tile Sampler Grayscale', 'Tile Sampler Color', 'Triangle Grid Grayscale',
 'Triangle Grid Color', 'Weave 1', 'Weave 2', 'Weave Generator', 'PBR Albedo Safe Color', 'Base Material',
 'PBR BaseColor / Metallic Validate', 'BaseColor/Metallic/Roughness converter', 'PBR Dielectric F0',
 'PBR Metal Reflectance', 'post_effects', 'hotspot', 'PBR Render', 'PBR Render Mapping Color',
 'PBR Render Mapping Grayscale', 'Pow Grayscale', 'Pow Color', 'Premultiplied to Straight',
 'Straight to Premultiplied', 'Quad Transform Color', 'Quad Transform Grayscale', 'Quantize Color (Simple)',
 'Quantize Grayscale', 'Quantize Color', 'Apply Color Palette', 'Modify Color Palette',
 'Create Color Palette (16)', 'View Color Palette', 'Radial Blur Grayscale', 'Radial Blur Color',
 'Reaction Diffusion Fast', 'Replace Color Range', 'Replace Color', 'Alpha Merge', 'Alpha Split',
 'RGBA Merge', 'RGBA Split', 'Rock Weathering', 'Ambient Occlusion (RTAO)', 'Bent Normal',
 'RT Caustics Grayscale', 'RT Caustics Color', 'RT Irradiance', 'RT Shadows', 'Rust Weathering',
 'Safe Transform Color', 'Safe Transform Grayscale', 'Season Filter', 'Shadows', 'Shape Extrude',
 'Shape Glow Grayscale', 'Shape Glow Color', 'Shape Mapper', 'Shape Drop Shadow Grayscale',
 'Shape Drop Shadow Color', 'Shape Splatter', 'Shape Splatter Blend Color',
 'Shape Splatter Blend Grayscale', 'Shape Splatter Data Extract', 'Shape Splatter to Mask',
 'Shape Stroke Color', 'Shape Stroke Grayscale', 'Skew Color', 'Skew Grayscale', 'Slope Blur Color',
 'Slope Blur Grayscale', 'Smart Auto Tile', 'Splatter', 'Splatter Color', 'Spline Circle', 'Spline (Cubic)',
 'Spline (Quadratic)', 'Spline (Poly Quadratic)', 'Spline Render', 'Spline Fill',
 'Spline Bridge (2 Splines)', 'Spline Bridge (List)', 'Spline Append', 'Spline Merge List', 'Spline Select',
 'Spline Sample Height', 'Spline Sample Thickness', 'Spline 2D Transform', 'Spline Warp', 'Point List',
 'Scatter on Spline Grayscale', 'Scatter on Spline Color', 'Spline Mapper Grayscale', 'Spline Mapper Color',
 'Spline Bridge Mapper Grayscale', 'Spline Bridge Mapper Color', 'Spline Flow Mapper',
 'Scatter Splines on Splines', 'Spot Emboss', 'Starburst', 'Summed Area Table', 'Swirl Color',
 'Swirl Grayscale', 'Symmetry', 'Symmetry Slice', 'Threshold', 'Tileable Material to Mesh Material',
 'Trapezoid Transform Color', 'Trapezoid Transform Grayscale', 'Triplanar Color', 'Triplanar Grayscale',
 'Uber Emboss', 'UV Mapper Color', 'UV Mapper Grayscale', 'Get Size Color', 'Get Size Grayscale',
 'Vector Morph Color', 'Vector Morph Grayscale', 'Vector Warp Color', 'Vector Warp Grayscale', 'Waveform 1',
 'White Noise Fast', 'Wood Weathering')

def build_keywords_for_label(label: str) -> Tuple[str, ...]:
    """为指定原生英文 .sbs 库节点名推导中文检索关键词（不更改原生英文名）。"""
    kws: List[str] = []
    if label in _EXACT_KEYWORDS:
        for k in _EXACT_KEYWORDS[label]:
            if k not in kws:
                kws.append(k)

    low = label.lower()
    for phrase, zh_list in _PHRASE_RULES:
        if phrase in low:
            for z in zh_list:
                if z not in kws:
                    kws.append(z)

    words = set(low.replace("-", " ").replace("/", " ").split())
    for w, zh_list in _WORD_MODIFIERS.items():
        if w in words:
            for z in zh_list:
                if z not in kws:
                    kws.append(z)

    return tuple(kws)


@dataclass(frozen=True)
class LibraryKeywordEntry:
    """单个内置 .sbs 库节点的只读中文检索关键词条目（原生名保持英文）。"""

    en_name: str
    en_norm: str
    keywords: Tuple[str, ...] = field(default_factory=tuple)
    kw_norms: Tuple[str, ...] = field(default_factory=tuple)
    en_words: Tuple[str, ...] = field(default_factory=tuple)
    en_acronym: str = ""
    pinyin_full: Tuple[str, ...] = field(default_factory=tuple)
    pinyin_init: Tuple[str, ...] = field(default_factory=tuple)
    hint_summary: str = ""


class LibraryKeywordDictionary:
    """管理全部内置 .sbs 库节点的纯检索中文关键词与拼音索引。"""

    def __init__(self) -> None:
        self._entries: List[LibraryKeywordEntry] = []
        self._by_en_norm: Dict[str, LibraryKeywordEntry] = {}
        self.reload()

    @property
    def entries(self) -> List[LibraryKeywordEntry]:
        return list(self._entries)

    def reload(self) -> None:
        self._entries.clear()
        self._by_en_norm.clear()

        for label in BUILTIN_SBS_LABELS:
            en_norm = normalize_key(label)
            if not en_norm or en_norm in self._by_en_norm:
                continue
            kws = build_keywords_for_label(label)
            if not kws:
                continue
            kw_norms = tuple(dict.fromkeys(normalize_key(k) for k in kws if normalize_key(k)))
            py_full: List[str] = []
            py_init: List[str] = []
            # 仅对核心关键词生成拼音与首字母索引，控制在可控体积
            for k in kws[:5]:
                pf, pi = text_to_pinyin_keys(k, max_variants=4)
                py_full.extend(pf)
                py_init.extend(pi)

            entry = LibraryKeywordEntry(
                en_name=label,
                en_norm=en_norm,
                keywords=kws,
                kw_norms=kw_norms,
                en_words=tuple(extract_english_words(label)),
                en_acronym=build_acronym(label),
                pinyin_full=tuple(dict.fromkeys(py_full)),
                pinyin_init=tuple(dict.fromkeys(py_init)),
                hint_summary=" · ".join(kws[:3]),
            )
            self._entries.append(entry)
            self._by_en_norm[en_norm] = entry

    def lookup_by_native_name(self, native_name: str) -> Optional[LibraryKeywordEntry]:
        norm = normalize_key(native_name)
        if not norm:
            return None
        return self._by_en_norm.get(norm)
