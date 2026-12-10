# -*- coding: utf-8 -*-
"""
插件用户偏好设置、个人别名词典与高频使用 (MRU) 持久化存储
"""

from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from .official_dict import normalize_key

logger = logging.getLogger("bilingual_node_search")

DEFAULT_DATA_PATH = Path(__file__).resolve().parent / "user_data.json"
MAX_MRU_RECENT = 80
MAX_MRU_COUNTS = 400


@dataclass
class PluginSettings:
    """用户可配置选项。"""

    enable_sbs_keywords: bool = True
    enable_custom_aliases: bool = True
    enable_mru: bool = True
    show_secondary_label: bool = True
    enable_pinyin: bool = True
    min_latin_chars: int = 2  # 1 或 2
    enable_shelf_hook: bool = True
    enable_highlighter_hook: bool = True


class PluginUserStore:
    """管理用户设置、自定义别名与最近/高频节点统计（JSON 持久化）。"""

    def __init__(self, data_path: Optional[Path] = None) -> None:
        self._path = data_path or DEFAULT_DATA_PATH
        self.settings = PluginSettings()
        # 规范化节点名 -> 用户自定义别名列表（小写归一化或原文本）
        self.custom_aliases: Dict[str, List[str]] = {}
        self._aliases_norm: Dict[str, Tuple[str, ...]] = {}
        # 规范化节点名 -> 使用次数
        self.mru_counts: Dict[str, int] = {}
        # 最近使用序列（最新在最前）
        self.mru_recent: List[str] = []
        self._change_listeners: List[Callable[[], None]] = []
        self.load()

    @property
    def data_path(self) -> Path:
        return self._path

    def add_change_listener(self, cb: Callable[[], None]) -> None:
        if cb not in self._change_listeners:
            self._change_listeners.append(cb)

    def remove_change_listener(self, cb: Callable[[], None]) -> None:
        if cb in self._change_listeners:
            self._change_listeners.remove(cb)

    def notify_changed(self) -> None:
        for cb in list(self._change_listeners):
            try:
                cb()
            except Exception as exc:
                logger.warning("通知设置变更回调失败: %s", exc)

    def load(self) -> None:
        if not self._path.is_file():
            self._rebuild_alias_index()
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except Exception as exc:
            logger.warning("读取 user_data.json 失败，使用默认配置: %s", exc)
            return
        if not isinstance(raw, dict):
            return

        s_raw = raw.get("settings", {})
        if isinstance(s_raw, dict):
            self.settings = PluginSettings(
                enable_sbs_keywords=bool(s_raw.get("enable_sbs_keywords", True)),
                enable_custom_aliases=bool(s_raw.get("enable_custom_aliases", True)),
                enable_mru=bool(s_raw.get("enable_mru", True)),
                show_secondary_label=bool(s_raw.get("show_secondary_label", True)),
                enable_pinyin=bool(s_raw.get("enable_pinyin", True)),
                min_latin_chars=1 if int(s_raw.get("min_latin_chars", 2)) == 1 else 2,
                enable_shelf_hook=bool(s_raw.get("enable_shelf_hook", True)),
                enable_highlighter_hook=bool(s_raw.get("enable_highlighter_hook", True)),
            )

        a_raw = raw.get("custom_aliases", {})
        loaded_aliases: Dict[str, List[str]] = {}
        if isinstance(a_raw, dict):
            for node_name, alias_list in a_raw.items():
                if not isinstance(node_name, str) or not node_name.strip():
                    continue
                if isinstance(alias_list, list):
                    cleaned = [str(a).strip() for a in alias_list if str(a).strip()]
                    if cleaned:
                        loaded_aliases[node_name.strip()] = cleaned
        self.custom_aliases = loaded_aliases
        self._rebuild_alias_index()

        c_raw = raw.get("mru_counts", {})
        if isinstance(c_raw, dict):
            self.mru_counts = {
                normalize_key(str(k)): max(1, int(v))
                for k, v in c_raw.items()
                if normalize_key(str(k)) and isinstance(v, (int, float)) and int(v) > 0
            }
        r_raw = raw.get("mru_recent", [])
        if isinstance(r_raw, list):
            self.mru_recent = [normalize_key(str(x)) for x in r_raw if normalize_key(str(x))][:MAX_MRU_RECENT]

    def save(self) -> None:
        payload = {
            "settings": {
                "enable_sbs_keywords": self.settings.enable_sbs_keywords,
                "enable_custom_aliases": self.settings.enable_custom_aliases,
                "enable_mru": self.settings.enable_mru,
                "show_secondary_label": self.settings.show_secondary_label,
                "enable_pinyin": self.settings.enable_pinyin,
                "min_latin_chars": self.settings.min_latin_chars,
                "enable_shelf_hook": self.settings.enable_shelf_hook,
                "enable_highlighter_hook": self.settings.enable_highlighter_hook,
            },
            "custom_aliases": self.custom_aliases,
            "mru_counts": self.mru_counts,
            "mru_recent": self.mru_recent[:MAX_MRU_RECENT],
        }
        try:
            self._path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as exc:
            logger.warning("保存 user_data.json 失败: %s", exc)

    def _rebuild_alias_index(self) -> None:
        idx: Dict[str, Tuple[str, ...]] = {}
        for node_name, aliases in self.custom_aliases.items():
            key = normalize_key(node_name)
            if not key:
                continue
            norms = tuple(dict.fromkeys(normalize_key(a) for a in aliases if normalize_key(a)))
            if norms:
                idx[key] = norms
        self._aliases_norm = idx

    def set_all_aliases(self, mapping: Dict[str, List[str]]) -> None:
        cleaned: Dict[str, List[str]] = {}
        for k, vals in mapping.items():
            nk = k.strip()
            if not nk:
                continue
            vs = [v.strip() for v in vals if v.strip()]
            if vs:
                cleaned[nk] = list(dict.fromkeys(vs))
        self.custom_aliases = cleaned
        self._rebuild_alias_index()
        self.save()
        self.notify_changed()

    def get_aliases_for_keys(self, *names: str) -> Tuple[str, ...]:
        if not self.settings.enable_custom_aliases:
            return ()
        out: List[str] = []
        for n in names:
            nk = normalize_key(n)
            if nk and nk in self._aliases_norm:
                for a in self._aliases_norm[nk]:
                    if a not in out:
                        out.append(a)
        return tuple(out)

    def score_alias_match(self, token: str, *names: str) -> float:
        aliases = self.get_aliases_for_keys(*names)
        if not aliases:
            return 0.0
        best = 0.0
        for al in aliases:
            if token == al:
                return 118.0
            if al.startswith(token):
                best = max(best, 96.0 + 10.0 * (len(token) / max(len(al), 1)))
            elif len(token) >= 2 and token in al:
                best = max(best, 78.0)
        return best

    def record_usage(self, *names: str) -> None:
        if not self.settings.enable_mru:
            return
        canonical = ""
        for n in names:
            nk = normalize_key(n)
            if nk:
                canonical = nk
                break
        if not canonical:
            return

        self.mru_counts[canonical] = self.mru_counts.get(canonical, 0) + 1
        if len(self.mru_counts) > MAX_MRU_COUNTS:
            # 保留频次最高的条目前缀，避免无限膨胀
            top_items = sorted(self.mru_counts.items(), key=lambda kv: kv[1], reverse=True)[:MAX_MRU_COUNTS]
            self.mru_counts = dict(top_items)

        if canonical in self.mru_recent:
            self.mru_recent.remove(canonical)
        self.mru_recent.insert(0, canonical)
        del self.mru_recent[MAX_MRU_RECENT:]
        self.save()

    def get_mru_boost(self, *names: str) -> float:
        """返回常用与最近使用加权分（封顶 +22.0，避免压过跨类别精确命中）。"""
        if not self.settings.enable_mru:
            return 0.0
        best_count = 0
        best_recency = -1
        for n in names:
            nk = normalize_key(n)
            if not nk:
                continue
            cnt = self.mru_counts.get(nk, 0)
            if cnt > best_count:
                best_count = cnt
            if nk in self.mru_recent:
                pos = self.mru_recent.index(nk)
                if best_recency < 0 or pos < best_recency:
                    best_recency = pos
        if best_count <= 0 and best_recency < 0:
            return 0.0
        freq_bonus = min(14.0, math.log1p(best_count) * 4.5)
        recency_bonus = max(0.0, 8.0 - best_recency * 0.4) if best_recency >= 0 else 0.0
        return min(22.0, freq_bonus + recency_bonus)

    def reset_mru(self) -> None:
        self.mru_counts.clear()
        self.mru_recent.clear()
        self.save()
        self.notify_changed()
