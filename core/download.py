"""下载：BMCLAPI 镜像、补全缺失依赖、从官方源安装版本。"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import threading
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import meta, paths

USER_AGENT = "MCLauncher/1.0 (Tk)"

MIRROR_RULES = (
    ("https://launchermeta.mojang.com", "https://bmclapi2.bangbang93.com"),
    ("https://piston-meta.mojang.com", "https://bmclapi2.bangbang93.com"),
    ("https://launcher.mojang.com", "https://bmclapi2.bangbang93.com"),
    ("https://resources.download.minecraft.net", "https://bmclapi2.bangbang93.com/assets"),
    ("https://libraries.minecraft.net", "https://bmclapi2.bangbang93.com/maven"),
    ("https://files.bangbang93.com", "https://bmclapi2.bangbang93.com"),
)

MANIFEST_URLS = {
    # BMCLAPI 镜像的是 piston-meta 的 /mc/game 路径，少这个前缀会 404
    "bmclapi": "https://bmclapi2.bangbang93.com/mc/game/version_manifest_v2.json",
    "mojang": "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json",
}


def map_url(url: str, source: str = "bmclapi") -> str:
    if not url or source == "mojang":
        return url
    out = url
    for official, mirror in MIRROR_RULES:
        out = out.replace(official, mirror)
    return out


def sha1_of(path: str, chunk: int = 1 << 20) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        while True:
            data = f.read(chunk)
            if not data:
                break
            h.update(data)
    return h.hexdigest()


class Downloader:
    def __init__(self, source: str = "bmclapi", workers: int = 16,
                 log=None, progress=None, cancel: threading.Event | None = None):
        self.source = source
        self.workers = max(1, workers)
        self.log = log or (lambda *_: None)
        self.progress = progress or (lambda *_: None)
        self.cancel = cancel or threading.Event()
        self._lock = threading.Lock()
        self._done_bytes = 0
        self._total_bytes = 0

    # -------------------------------------------------- 基础请求
    def url(self, url: str) -> str:
        return map_url(url, self.source)

    def _candidates(self, url: str) -> list[str]:
        """镜像地址在前，官方地址兜底（镜像挂了不至于完全下不动）。"""
        primary = self.url(url)
        if self.source != "mojang" and primary != url:
            return [primary, url]
        return [primary]

    def get_json(self, url: str) -> dict:
        last_err = None
        for cand in self._candidates(url):
            for attempt in range(2):
                if self.cancel.is_set():
                    raise RuntimeError("已取消")
                req = urllib.request.Request(cand, headers={"User-Agent": USER_AGENT})
                try:
                    with urllib.request.urlopen(req, timeout=20) as resp:
                        return json.loads(resp.read().decode("utf-8", "replace"))
                except (urllib.error.URLError, ValueError, OSError) as e:
                    last_err = e
                    self.log(f"  请求失败（第 {attempt + 1} 次）：{cand} → {e}")
            if cand != url:
                self.log("  镜像不可用，改用官方源重试")
        raise RuntimeError(f"无法获取 {url}：{last_err}")

    def _download_file(self, url: str, dest: str, sha1: str | None = None,
                       size: int | None = None) -> tuple[str, bytes]:
        tmp = dest + ".part"
        last_err: Exception | None = None
        for cand in self._candidates(url):
            for attempt in range(2):
                if self.cancel.is_set():
                    raise RuntimeError("已取消")
                got = 0
                try:
                    req = urllib.request.Request(cand, headers={"User-Agent": USER_AGENT})
                    with urllib.request.urlopen(req, timeout=60) as resp, open(tmp, "wb") as f:
                        while True:
                            if self.cancel.is_set():
                                raise RuntimeError("已取消")
                            chunk = resp.read(1 << 16)
                            if not chunk:
                                break
                            f.write(chunk)
                            got += len(chunk)
                            with self._lock:
                                self._done_bytes += len(chunk)
                                self.progress(self._done_bytes, self._total_bytes, os.path.basename(dest))
                    os.replace(tmp, dest)
                    return "ok", b""
                except Exception as e:  # noqa: BLE001
                    last_err = e
                    if got:
                        with self._lock:
                            self._done_bytes -= got
                    try:
                        os.remove(tmp)
                    except OSError:
                        pass
                    if isinstance(e, RuntimeError) and str(e) == "已取消":
                        raise
        return "fail", str(last_err).encode()

    def _check(self, path: str, sha1: str | None, size: int | None) -> bool:
        if not os.path.isfile(path):
            return False
        if size and os.path.getsize(path) != size:
            return False
        if sha1:
            return sha1_of(path) == sha1
        return True

    def sync(self, tasks: list[dict]) -> tuple[int, int]:
        """tasks: [{"path","url","sha1","size"}]，返回 (成功数, 失败数)。"""
        pending = []
        for t in tasks:
            if self._check(t["path"], t.get("sha1"), t.get("size")):
                if t.get("size"):
                    with self._lock:
                        self._done_bytes += t["size"]
                        self._total_bytes += t["size"]
                continue
            paths.ensure_dir(os.path.dirname(t["path"]))
            pending.append(t)
        total = sum(t.get("size") or 0 for t in pending)
        with self._lock:
            self._total_bytes += total
        ok = fail = 0
        if not pending:
            return 0, 0
        self.log(f"需要下载 {len(pending)} 个文件，约 {total / 1048576:.1f} MB")
        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            futures = {pool.submit(self._download_file, t["url"], t["path"], t.get("sha1"), t.get("size")): t
                       for t in pending}
            for fut in as_completed(futures):
                t = futures[fut]
                try:
                    status, err = fut.result()
                except RuntimeError:
                    raise
                except Exception as e:  # noqa: BLE001
                    status, err = "fail", str(e).encode()
                if status == "ok":
                    ok += 1
                else:
                    fail += 1
                    self.log(f"  下载失败：{os.path.basename(t['path'])} {err.decode('utf-8', 'replace')[:80]}")
        return ok, fail


# ---------------------------------------------------------------- 依赖清单

def build_tasks(mc_dir: str, version_id: str, want_assets: bool = True) -> tuple[list[dict], dict]:
    """生成补全所需的下载任务。返回 (tasks, info)。"""
    seq = meta.inheritance_chain(mc_dir, version_id)
    merged = meta.merge_chain(seq)
    tasks: list[dict] = []

    for m in seq:
        vid = m.get("id")
        client = (m.get("downloads") or {}).get("client")
        if isinstance(client, dict) and client.get("url"):
            tasks.append({
                "path": os.path.join(paths.version_dir(mc_dir, vid), vid + ".jar"),
                "url": client["url"], "sha1": client.get("sha1"), "size": client.get("size"),
            })

    cp = meta.build_classpath(mc_dir, merged, {})
    for miss in cp.missing:
        if miss.get("url"):
            tasks.append({"path": miss["path"], "url": miss["url"],
                          "sha1": miss.get("sha1"), "size": miss.get("size")})

    index = merged.get("assetIndex") or {}
    index_id = index.get("id") or merged.get("assets")
    if want_assets and index_id:
        index_path = os.path.join(paths.assets_dir(mc_dir), "indexes", index_id + ".json")
        if isinstance(index, dict) and index.get("url") and not os.path.isfile(index_path):
            tasks.append({"path": index_path, "url": index["url"],
                          "sha1": None, "size": index.get("size")})

    logging_file = ((merged.get("logging") or {}).get("client") or {}).get("file") or {}
    if logging_file.get("id") and logging_file.get("url"):
        tasks.append({
            "path": os.path.join(paths.assets_dir(mc_dir), "log_configs", logging_file["id"]),
            "url": logging_file["url"], "sha1": logging_file.get("sha1"), "size": logging_file.get("size"),
        })
    return tasks, {"merged": merged, "index_id": index_id, "mc_dir": mc_dir}


def asset_tasks(mc_dir: str, index_id: str, log=None) -> tuple[list[dict], dict | None]:
    index_path = os.path.join(paths.assets_dir(mc_dir), "indexes", index_id + ".json")
    if not os.path.isfile(index_path):
        return [], None
    try:
        with open(index_path, "r", encoding="utf-8") as f:
            index = json.load(f)
    except (OSError, ValueError):
        return [], None
    objects = index.get("objects") or {}
    tasks = []
    for name, obj in objects.items():
        h = obj.get("hash")
        if not h or len(h) < 2:
            continue
        sub = h[:2]
        tasks.append({
            "path": os.path.join(paths.assets_dir(mc_dir), "objects", sub, h),
            "url": f"https://resources.download.minecraft.net/{sub}/{h}",
            "sha1": h, "size": obj.get("size"),
        })
    if log:
        log(f"资源索引 {index_id} 共 {len(tasks)} 个资源文件")
    return tasks, index


def ensure_files(mc_dir: str, version_id: str, downloader: Downloader,
                 want_assets: bool = True, log=None) -> dict:
    """补全一个版本所需的所有文件。"""
    log = log or downloader.log
    tasks, info = build_tasks(mc_dir, version_id, want_assets)
    ok, fail = downloader.sync(tasks)

    result = {"ok": ok, "fail": fail, "assets": (0, 0)}
    if want_assets and info.get("index_id"):
        idx_tasks, index = asset_tasks(mc_dir, info["index_id"], log)
        if index is None:
            log("资源索引未就绪，跳过资源文件下载")
        else:
            ok2, fail2 = downloader.sync(idx_tasks)
            result["assets"] = (ok2, fail2)
            fail += fail2
            result["fail"] = fail
            if index.get("virtual"):
                _materialize_virtual_assets(mc_dir, info["index_id"], index)
    return result


def _materialize_virtual_assets(mc_dir: str, index_id: str, index: dict) -> None:
    """1.7 之前的老版本需要 assets/virtual/<index>/<name> 布局。"""
    virtual_root = os.path.join(paths.assets_dir(mc_dir), "virtual", index_id)
    objects_root = os.path.join(paths.assets_dir(mc_dir), "objects")
    paths.ensure_dir(virtual_root)
    for name, obj in (index.get("objects") or {}).items():
        h = obj.get("hash") or ""
        src = os.path.join(objects_root, h[:2], h)
        dst = os.path.join(virtual_root, name.replace("/", os.sep))
        if os.path.isfile(src):
            paths.ensure_dir(os.path.dirname(dst))
            try:
                shutil.copyfile(src, dst)
            except OSError:
                pass


# ---------------------------------------------------------------- 安装版本

def fetch_manifest(downloader: Downloader) -> list[dict]:
    urls = [MANIFEST_URLS.get(downloader.source, MANIFEST_URLS["bmclapi"])]
    if downloader.source != "mojang":
        urls.append(MANIFEST_URLS["mojang"])
    last_err: Exception | None = None
    for url in urls:
        try:
            data = downloader.get_json(url)
            versions = data.get("versions") or []
            if versions:
                return versions
        except RuntimeError as exc:
            last_err = exc
            downloader.log("  这个源没返回版本清单，换下一个源")
    raise RuntimeError(f"无法获取版本清单：{last_err}")


def install_version(mc_dir: str, version_entry: dict, downloader: Downloader,
                    want_assets: bool = True, log=None) -> dict:
    """按 manifest 条目下载版本 JSON 并补全依赖。"""
    log = log or downloader.log
    vid = version_entry["id"]
    json_path = paths.version_json_path(mc_dir, vid)
    if not os.path.isfile(json_path):
        log(f"正在下载版本清单：{vid}")
        req = urllib.request.Request(downloader.url(version_entry["url"]),
                                     headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
        paths.ensure_dir(os.path.dirname(json_path))
        with open(json_path, "wb") as f:
            f.write(raw)
    return ensure_files(mc_dir, vid, downloader, want_assets, log)
