"""authlib-injector 的获取与缓存。"""
from __future__ import annotations

import json
import os

from . import paths

LATEST_URL = "https://authlib-injector.yushi.moe/artifact/latest.json"
JAR_NAME = "authlib-injector.jar"


def cached_path(launcher_dir: str) -> str:
    return os.path.join(launcher_dir, "libs", JAR_NAME)


def ensure(launcher_dir: str, downloader, log=None) -> str:
    """返回本地 jar 路径；已存在则直接复用。"""
    log = log or (lambda *_: None)
    dest = cached_path(launcher_dir)
    if os.path.isfile(dest) and os.path.getsize(dest) > 100 * 1024:
        return dest
    paths.ensure_dir(os.path.dirname(dest))
    log("正在获取 authlib-injector…")
    meta = downloader.get_json(LATEST_URL)
    url = meta.get("download_url")
    if not url:
        raise RuntimeError("无法获取 authlib-injector 下载地址")
    result = downloader.sync([{"path": dest, "url": url, "sha1": None, "size": None}])
    ok, fail = result
    if fail or not os.path.isfile(dest):
        raise RuntimeError("authlib-injector 下载失败，请检查网络")
    if meta.get("version"):
        with open(dest + ".version", "w", encoding="utf-8") as f:
            f.write(str(meta["version"]))
    return dest
