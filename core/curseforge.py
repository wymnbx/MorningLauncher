"""CurseForge 数据源：检索、文件列表、下载地址、整合包（manifest.json）安装。

官方 v1 接口需要在设置里填一个免费申请的 API Key；Key 只存在本地 config.json 里。
基岩版（Bedrock）的内容只有 CurseForge 有，所以基岩专区走这里。
"""
from __future__ import annotations

import json
import os
import shutil
import urllib.error
import urllib.parse
import urllib.request
import zipfile

from core import catalog

API = "https://api.curseforge.com/v1"
# 国内社区维护的转发（服务端持 Key），默认走这个，客户端不用申请 Key
MIRROR = "https://mod.mcimirror.top/curseforge/v1"
UA = "MCLauncher/1.0 (local; tkinter)"
CDN = "https://edge.forgecdn.net/files"
CDN_ALT = "https://mediafilez.forgecdn.net/files"

# 游戏 ID：优先用线上 /games 列表按 slug 反查，这两个只是兜底
GAME_FALLBACK = {"java": 432, "bedrock": 78022}
GAME_SLUG = {"java": "minecraft", "bedrock": "minecraft-bedrock"}
GAME_LABEL = {"java": "Java 版", "bedrock": "基岩版"}

# 分类关键词：用来把「附加包 / 地图 / 材质」映射到具体 classId
CLASS_HINTS = {
    "modpack": ("modpack", "整合包"),
    "mod": ("mods", "mod"),
    "resourcepack": ("resource pack", "texture", "resourcepack", "材质"),
    "rpack": ("resource pack", "texture", "材质"),
    "shader": ("shader", "光影"),
    "world": ("world", "map", "地图", "save"),
    "addon": ("addon", "add-on", "附加"),
    "skin": ("skin", "皮肤"),
    "script": ("script", "脚本"),
}


class CFError(Exception):
    pass


def file_cdn_url(file_id: int, file_name: str) -> str:
    """CurseForge 的 CDN 直链格式：files/{id//1000}/{id%1000 补三位}/{文件名}。"""
    try:
        fid = int(file_id)
    except (TypeError, ValueError):
        return ""
    return f"{CDN}/{fid // 1000}/{fid % 1000:03d}/{urllib.parse.quote(file_name)}"


class CFClient:
    def __init__(self, api_key: str = "", timeout: float = 20.0, log=None,
                 cache_path: str = "", base: str = ""):
        self.api_key = (api_key or "").strip()
        self.base = (base or API).rstrip("/")
        self.timeout = timeout
        self.log = log or (lambda *_: None)
        self.cache_path = cache_path
        self._games: list[dict] = []
        self._classes: dict[int, list[dict]] = {}
        self._load_cache()

    # -------------------------------------------------- 基础设施
    def enabled(self) -> bool:
        # 走自建代理时，Key 由代理持有，本地可以只填地址
        return bool(self.api_key) or bool(self.base and self.base != API)

    def _raw(self, path: str):
        # 走镜像/代理时本地可以没有 Key（Key 由对方持有）
        if not self.api_key and not (self.base and self.base != API):
            raise CFError("没有配置 CurseForge API Key")
        headers = {"Accept": "application/json", "User-Agent": UA}
        if self.api_key:
            headers["x-api-key"] = self.api_key
        req = urllib.request.Request(self.base + path, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8", "ignore"))
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise CFError("CurseForge 拒绝了这个 Key（401/403），请检查设置里的 API Key") from exc
            raise CFError(f"CurseForge 返回 HTTP {exc.code}") from exc
        except urllib.error.URLError as exc:
            raise CFError(f"连不上 CurseForge：{exc.reason}") from exc
        except ValueError as exc:
            raise CFError("CurseForge 返回的不是合法 JSON") from exc

    def fetch(self, url: str, dest: str, progress=None, timeout: float = 300.0) -> str:
        """下载 CF 文件。

        2026-07 起 edge.forgecdn.net 收紧鉴权，部分文件匿名 404/403；mediafilez 往往还能下，
        所以两个 CDN 域名轮流试，别在一个上死磕。
        """
        progress = progress or (lambda *_: None)
        parent = os.path.dirname(dest)
        if parent:
            os.makedirs(parent, exist_ok=True)
        tmp = dest + ".part"
        headers = {"User-Agent": UA}
        if self.api_key:
            headers["x-api-key"] = self.api_key

        tries = [url]
        if "edge.forgecdn.net" in url:
            tries.append(url.replace("edge.forgecdn.net", "mediafilez.forgecdn.net"))
        elif "mediafilez.forgecdn.net" in url:
            tries.append(url.replace("mediafilez.forgecdn.net", "edge.forgecdn.net"))

        last: Exception | None = None
        denied = False
        for target in tries:
            try:
                req = urllib.request.Request(target, headers=headers)
                with urllib.request.urlopen(req, timeout=timeout) as resp, open(tmp, "wb") as f:
                    total = int(resp.headers.get("Content-Length") or 0)
                    got = 0
                    while True:
                        chunk = resp.read(1 << 16)
                        if not chunk:
                            break
                        f.write(chunk)
                        got += len(chunk)
                        progress(got, total)
                os.replace(tmp, dest)
                return dest
            except urllib.error.HTTPError as exc:
                last = exc
                if exc.code in (401, 403):
                    denied = True
                if os.path.exists(tmp):
                    try:
                        os.remove(tmp)
                    except OSError:
                        pass
            except urllib.error.URLError as exc:
                last = exc
                if os.path.exists(tmp):
                    try:
                        os.remove(tmp)
                    except OSError:
                        pass

        if denied:
            raise CFError("文件下载被拒绝（401/403）：换一个 CDN 或检查设置里的 API Key") from last
        raise CFError(f"下载失败：{last}") from last

    def _cache(self, data: dict):
        if not self.cache_path:
            return
        try:
            os.makedirs(os.path.dirname(self.cache_path) or ".", exist_ok=True)
            with open(self.cache_path, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False)
        except OSError:
            pass

    def _load_cache(self):
        if not self.cache_path or not os.path.isfile(self.cache_path):
            return
        try:
            with open(self.cache_path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            self._games = data.get("games") or []
            self._classes = {int(k): v for k, v in (data.get("classes") or {}).items()}
        except (OSError, ValueError, TypeError):
            self._games, self._classes = [], {}

    def game_id(self, platform: str = "java") -> int:
        slug = GAME_SLUG.get(platform, "minecraft")
        if not self._games and not getattr(self, "_games_dead", False):
            try:
                data = self._raw("/games?pageSize=50")
                self._games = data.get("data") or []
                self._cache({"games": self._games, "classes": self._classes})
            except CFError:
                # 镜像站（MCIM）没有 /games，别每次都去撞一次 404
                self._games_dead = True
                return GAME_FALLBACK.get(platform, 432)
        for game in self._games:
            if (game.get("slug") or "").lower() == slug:
                return int(game.get("id") or 0)
        if platform == "bedrock":
            for game in self._games:
                name = (game.get("name") or "").lower()
                if "bedrock" in name:
                    return int(game.get("id") or 0)
        return GAME_FALLBACK.get(platform, 432)

    def classes(self, platform: str = "java") -> list[dict]:
        gid = self.game_id(platform)
        if gid in self._classes:
            return self._classes[gid]
        cats: list[dict] = []
        # 先走 /categories：镜像站（如 MCIM）通常没有 /games，但有这个
        try:
            data = self._raw(f"/categories?gameId={gid}")
            cats = [c for c in (data.get("data") or []) if c.get("isClass") is not False]
        except CFError:
            cats = []
        if not cats:
            try:
                data = self._raw(f"/games/{gid}")
                cats = ((data.get("data") or {}).get("categories") or [])
            except CFError:
                return []
        self._classes[gid] = cats
        self._cache({"games": self._games, "classes": self._classes})
        return cats

    def class_id(self, platform: str, kind: str) -> int:
        hints = CLASS_HINTS.get(kind, ())
        cats = self.classes(platform)
        best, best_score = 0, 0
        for cat in cats:
            # 只认真正的顶层分类，别被同名子分类（Skins 的子项之类）抢走
            if cat.get("isClass") is not True:
                continue
            name = (cat.get("name") or "").lower()
            slug = (cat.get("slug") or "").lower()
            score = 0
            for hint in hints:
                if hint in name or hint in slug:
                    score = max(score, len(hint))
            if score > best_score:
                best, best_score = int(cat.get("id") or 0), score
        return best

    # -------------------------------------------------- 检索
    def search(self, platform: str, kind: str, query: str = "", game_version: str = "",
               loader: str = "", offset: int = 0, limit: int = 20) -> tuple[list[dict], int]:
        gid = self.game_id(platform)
        params = {
            "gameId": gid,
            "index": max(0, int(offset)),
            "pageSize": max(1, min(int(limit), 50)),
            "sortField": 6,      # 6 = 总下载量
            "sortOrder": "desc",
        }
        cid = self.class_id(platform, kind)
        if cid:
            params["classId"] = cid
        if query:
            params["searchFilter"] = query
        if game_version:
            params["gameVersion"] = game_version
        if loader and platform == "java":
            params["modLoaderType"] = {"forge": 1, "fabric": 4, "quilt": 5, "neoforge": 6}.get(
                loader.lower(), 0)
        data = self._raw("/mods/search?" + urllib.parse.urlencode(params))
        items = data.get("data") or []
        total = int((data.get("pagination") or {}).get("totalCount") or len(items))
        return [normalize_mod(m, platform, kind) for m in items], total

    def files(self, mod_id, game_version: str = "", platform: str = "java",
              page_size: int = 30, index: int = 0) -> list[dict]:
        params = {"pageSize": max(1, min(int(page_size), 50)), "index": max(0, int(index))}
        if game_version:
            params["gameVersion"] = game_version
        data = self._raw(f"/mods/{int(mod_id)}/files?" + urllib.parse.urlencode(params))
        out = []
        for f in data.get("data") or []:
            out.append(normalize_file(f))
        return out

    def detail_files(self, mod_id, page_size: int = 50) -> list[dict]:
        """详情页要「全部版本」：尽量多拿一页，拿不满再补一页。"""
        items: list[dict] = []
        for idx in (0, 50):
            try:
                more = self.files(mod_id, page_size=page_size, index=idx)
            except CFError:
                break
            if not more:
                break
            items.extend(more)
            if len(more) < page_size:
                break
        return items

    def best_file(self, mod_id, game_version: str = "", platform: str = "java") -> dict | None:
        for gv in (game_version, ""):
            try:
                items = self.files(mod_id, gv, platform)
            except CFError:
                items = []
            for f in items:
                if f.get("url"):
                    return f
        return None

    # -------------------------------------------------- 整合包
    def install_modpack(self, zip_path: str, mc_dir: str, cb=None, log=None) -> dict:
        """CurseForge 整合包：manifest.json 里按 projectID/fileID 拉每个文件，再展开 overrides。"""
        say = log or (lambda *_: None)
        if not os.path.isfile(zip_path):
            raise CFError("整合包文件不存在")
        os.makedirs(mc_dir, exist_ok=True)
        with zipfile.ZipFile(zip_path) as zf:
            try:
                manifest = json.loads(zf.read("manifest.json").decode("utf-8", "ignore"))
            except KeyError as exc:
                raise CFError("不是 CurseForge 整合包（缺 manifest.json）") from exc
            except ValueError as exc:
                raise CFError("manifest.json 解析失败") from exc

            mc_ver = ((manifest.get("minecraft") or {}).get("version") or "")
            loader = ""
            mods = ((manifest.get("minecraft") or {}).get("modLoaders") or [])
            for m in mods:
                mid = str(m.get("id") or "").lower()
                if mid.startswith("neoforge"):
                    loader = "neoforge"
                elif mid.startswith("fabric"):
                    loader = "fabric"
                elif mid.startswith("quilt"):
                    loader = "quilt"
                elif mid.startswith("forge"):
                    loader = "forge"
                if loader:
                    break

            files = manifest.get("files") or []
            total = len(files)
            done = 0
            for item in files:
                pid = item.get("projectID")
                fid = item.get("fileID")
                dest_rel = ""
                try:
                    info = self._raw(f"/mods/{int(pid)}/files/{int(fid)}")
                    fdata = (info.get("data") or {})
                    dest_rel = str(fdata.get("fileName") or "")
                    url = (fdata.get("downloadUrl") or file_cdn_url(fdata.get("id"), dest_rel))
                except CFError:
                    url = ""
                if not dest_rel or not url:
                    done += 1
                    continue
                sub = "mods"
                name = dest_rel.lower()
                if name.endswith(".zip") or name.endswith(".mrpack"):
                    sub = "resourcepacks"
                dest = catalog._safe_join(mc_dir, f"{sub}/{dest_rel}")
                if not os.path.isfile(dest):
                    say(f"[整合包] 下载 {dest_rel}")
                    self.fetch(url, dest,
                               (lambda d, t: cb(done + d, total, dest_rel)) if cb else None)
                done += 1
                if cb:
                    cb(done, total, dest_rel)

            overrides = 0
            for root in ("overrides", "client-overrides"):
                for name in zf.namelist():
                    if not name.startswith(root + "/") or name.endswith("/"):
                        continue
                    rel = name[len(root) + 1:]
                    if not rel:
                        continue
                    dest = catalog._safe_join(mc_dir, rel)
                    os.makedirs(os.path.dirname(dest), exist_ok=True)
                    with zf.open(name) as src, open(dest, "wb") as out:
                        shutil.copyfileobj(src, out)
                    overrides += 1

        return {"name": manifest.get("name") or os.path.basename(zip_path),
                "minecraft": mc_ver, "loader": loader,
                "files": len(files), "overrides": overrides}


def normalize_mod(mod: dict, platform: str = "java", kind: str = "") -> dict:
    """把 CurseForge 的 mod 转成界面通用的 hit 结构。"""
    latest = mod.get("latestFilesIndexes") or []
    versions, loaders = [], []
    for item in latest:
        gv = item.get("gameVersion")
        if gv and gv not in versions:
            versions.append(gv)
        lt = item.get("modLoader")
        if lt and lt not in loaders:
            loaders.append({1: "forge", 4: "fabric", 5: "quilt", 6: "neoforge"}.get(lt, ""))
    categories = []
    for cat in (mod.get("categories") or []):
        name = (cat.get("name") or "").strip()
        if name and name not in categories:
            categories.append(name)
    return {
        "source": "curseforge",
        "project_id": str(mod.get("id") or ""),
        "slug": mod.get("slug") or "",
        "title": mod.get("name") or "未命名",
        "description": (mod.get("summary") or "").strip(),
        "downloads": int(mod.get("downloadCount") or 0),
        "versions": versions[-4:],
        "categories": categories[:3] + [l for l in loaders if l],
        "platform": platform,
        "kind": kind,
        "icon": (mod.get("logo") or {}).get("thumbnailUrl") or "",
    }


def normalize_file(f: dict) -> dict:
    name = f.get("fileName") or ""
    url = f.get("downloadUrl") or file_cdn_url(f.get("id"), name)
    return {
        "id": f.get("id"),
        "filename": name,
        "url": url or "",
        "size": int(f.get("fileLength") or 0),
        "versions": f.get("gameVersions") or [],
        "release": (f.get("fileDate") or "")[:10],
        "release_type": int(f.get("releaseType") or 0),
    }


def detail_files(files: list[dict]) -> list[dict]:
    """官方接口的文件列表 → 详情页统一的版本行（拆出游戏版本与加载器）。"""
    rows: list[dict] = []
    for f in files or []:
        games, loaders = catalog.split_versions(f.get("versions") or [])
        rows.append(catalog.version_row(
            label=f.get("filename") or "",
            date=f.get("release") or "",
            game_versions=games,
            loaders=loaders,
            filename=f.get("filename") or "",
            size=int(f.get("size") or 0),
            url=f.get("url") or "",
            channel={1: "release", 2: "beta", 3: "alpha"}.get(f.get("release_type") or 0, ""),
            file=f, source="curseforge"))
    return rows
