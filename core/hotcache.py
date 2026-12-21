"""下载页「热门」列表的本地缓存。

启动器一打开就把上次拉到的热门铺出来（配图标缓存），再在后台刷新，
用户切到「下载」时列表已经是满的，不用等转圈，也不用自己点搜索。
"""
from __future__ import annotations

import json
import os
import time

STALE_SECONDS = 7 * 24 * 3600


def cache_path(root: str) -> str:
    return os.path.join(root or ".", ".cache", "dl_hot.json")


def load(root: str) -> dict:
    """读缓存；返回 {key: {"hits": [...], "total": n, "ts": t}}。坏了就当没有。"""
    p = cache_path(root)
    if not os.path.isfile(p):
        return {}
    try:
        with open(p, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    items = raw.get("items") or {}
    if not isinstance(items, dict):
        return {}
    out: dict[str, dict] = {}
    for key, val in items.items():
        if not isinstance(val, dict):
            continue
        hits = val.get("hits")
        if not isinstance(hits, list) or not hits:
            continue
        out[str(key)] = {
            "hits": hits,
            "total": int(val.get("total") or len(hits)),
            "ts": float(val.get("ts") or 0),
        }
    return out


def save(root: str, items: dict) -> bool:
    """原子写入（先写 .tmp 再改名），失败静默。items 里的值同上。"""
    p = cache_path(root)
    try:
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        payload = {"items": items, "saved_at": time.time()}
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False)
        os.replace(tmp, p)
        return True
    except OSError:
        return False


def age_of(entry: dict) -> float:
    ts = float((entry or {}).get("ts") or 0)
    return max(0.0, time.time() - ts) if ts else 1e9


def stale(entry: dict) -> bool:
    return age_of(entry) > STALE_SECONDS


def key_of(platform: str, source: str, kind: str) -> str:
    return f"{platform}:{source}:{kind}"


def split_key(key: str) -> tuple[str, str, str]:
    parts = (key or "").split(":")
    while len(parts) < 3:
        parts.append("")
    return tuple(parts[:3])  # type: ignore[return-value]
