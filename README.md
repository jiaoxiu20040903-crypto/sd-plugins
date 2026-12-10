# Substance 3D Designer 插件合集

皎琇自己做的 Adobe Substance 3D Designer 插件，适配 Designer 14.1。

## 插件

| 文件夹 | 插件 | 说明 |
| --- | --- | --- |
| `sd-bilingual-node-search` | Bilingual Node Search（官方中英双语节点搜索） | 在节点搜索里用中文、英文或拼音查找节点，中文译名来自本机 Designer 自带的官方翻译 |
| `sd-bilingual-param-search` | Bilingual Parameter Search（属性参数双语搜索） | 在属性面板顶部加一个搜索栏，用中文、英文、同义词或拼音查找参数 |

## 安装

1. 打开 Designer 的用户插件目录：
   `文档\Adobe\Adobe Substance 3D Designer\python\sduserplugins`
2. 把要用的插件文件夹整个复制进去，例如 `sd-bilingual-node-search`。每个子文件夹里都有自己的 `pluginInfo.json`，不要只复制里面的代码目录。
3. 重启 Designer，或在插件管理里重新加载。

两个插件可以同时安装。
