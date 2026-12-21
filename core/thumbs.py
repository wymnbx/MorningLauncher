"""下载页小图标缓存：按图片 URL 存到 <根>/.cache/thumbs。

热门列表里每个项目都有图标，如果每次都现拉，切页面会一闪一闪；
这里第一次下下来放本地，之后启动直接读文件，界面秒出。
"""
from __future__ import annotations

import hashlib
import os
import urllib.parse
import urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
MAX_BYTES = 4 * 1024 * 1024


def cache_dir(root: str) -> str:
    return os.path.join(root or ".", ".cache", "thumbs")


def _suffix(url: str) -> str:
    ext = os.path.splitext(urllib.parse.urlparse(url).path)[1].lower()
    return ext if ext in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp") else ".img"


def local_path(root: str, url: str) -> str:
    if not url:
        return ""
    name = hashlib.sha1(url.encode("utf-8")).hexdigest()[:20] + _suffix(url)
    return os.path.join(cache_dir(root), name)


def cached(root: str, url: str) -> str:
    """已经有本地图就返回路径，否则空串（不联网）。"""
    p = local_path(root, url)
    return p if p and os.path.isfile(p) and os.path.getsize(p) > 0 else ""


def fetch(url: str, dest: str, timeout: float = 12.0) -> str:
    if not url or not dest:
        raise ValueError("没有图片地址")
    os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "image/*,*/*"})
    tmp = dest + ".part"
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read(MAX_BYTES + 1)
        if not data or len(data) > MAX_BYTES:
            raise ValueError("图片太大或为空")
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, dest)
        return dest
    except Exception:
        if os.path.isfile(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise


def ensure(root: str, url: str, log=None) -> str:
    """本地没有就去下；返回本地路径，失败抛异常。"""
    hit = cached(root, url)
    if hit:
        return hit
    dest = local_path(root, url)
    try:
        return fetch(url, dest)
    except Exception as exc:  # noqa: BLE001
        if log:
            log(f"[图标] 没下下来：{exc}")
        raise
