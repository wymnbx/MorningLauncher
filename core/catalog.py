"""资源下载：Modrinth 搜索、整合包（.mrpack）安装、模组/资源包/地图落盘、基岩附加包导入。

只依赖标准库。所有网络调用都可注入 opener 便于测试。
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
import urllib.parse
import urllib.request
import zipfile

API = "https://api.modrinth.com/v2"
UA = "MCLauncher/1.0 (local; tkinter)"
LOADERS = ["fabric", "forge", "neoforge", "quilt"]

# 分类 -> Modrinth project_type 列表（一个分类可对应多种类型）
KINDS = {
    "modpack": ["modpack"],
    "mod": ["mod"],
    "pack": ["resourcepack", "shader"],
}

KIND_LABEL = {
    "game": "游戏版本",
    "modpack": "整合包",
    "mod": "模组",
    "pack": "资源包 / 光影",
    "resourcepack": "资源包",
    "shader": "光影",
    "world": "地图 / 附加包",
    "addon": "附加包",
    "rpack": "材质包",
    "skin": "皮肤",
}


class CatalogError(Exception):
    pass


def _open(url: str, timeout: float = 25.0):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "application/json",
    })
    return urllib.request.urlopen(req, timeout=timeout)


def get_json(url: str, timeout: float = 25.0, retries: int = 2):
    raw = None
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            with _open(url, timeout) as resp:
                raw = resp.read()
            break
        except Exception as exc:  # InternetUnreachable / HTTPError / SSL / read timeout
            last = exc
            if attempt < retries:
                time.sleep(0.8 * (attempt + 1))
    if raw is None:
        raise CatalogError(f"网络请求失败：{last}") from last
    try:
        return json.loads(raw.decode("utf-8"))
    except ValueError as exc:
        raise CatalogError("接口返回的不是合法 JSON") from exc


def search(kind: str, query: str = "", game_version: str = "", loader: str = "",
           offset: int = 0, limit: int = 20, timeout: float = 25.0, retries: int = 2):
    """返回 (hits, total_hits)。kind 见 KINDS。

    Modrinth 偶尔会挂很久，界面那边把 timeout/retries 压小，宁可快点失败也别干等。
    """
    types = KINDS.get(kind) or [kind]
    facets = [[f"project_type:{t}" for t in types]]
    if game_version:
        facets.append([f"versions:{game_version}"])
    if loader:
        facets.append([f"categories:{loader}"])
    params = {
        "query": query or "",
        "limit": int(limit),
        "offset": int(offset),
        "index": "downloads" if not query else "relevance",
        "facets": json.dumps(facets, separators=(",", ":")),
    }
    data = get_json(API + "/search?" + urllib.parse.urlencode(params),
                    timeout=timeout, retries=retries)
    return data.get("hits") or [], int(data.get("total_hits") or 0)


def versions(project: str, game_version: str = "", loader: str = "", timeout: float = 25.0):
    """项目的所有版本文件，可按游戏版本/加载器过滤。

    大项目（Fabric API 这种几百个版本）JSON 很大，详情页调用时要把 timeout 放大。
    """
    params = {}
    if game_version:
        params["game_versions"] = json.dumps([game_version])
    if loader:
        params["loaders"] = json.dumps([loader])
    url = f"{API}/project/{urllib.parse.quote(project)}/version"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    data = get_json(url, timeout=timeout)
    if not isinstance(data, list):
        raise CatalogError("版本列表格式异常")
    return data


def pick_file(ver: dict) -> dict | None:
    """从一个 version 里挑主文件。"""
    files = ver.get("files") or []
    if not files:
        return None
    for f in files:
        if f.get("primary"):
            return f
    return files[0]


def best_version(project: str, game_version: str = "", loader: str = "") -> dict | None:
    """取最新且带文件的版本；先按条件过滤，失败再放宽。"""
    for gv, ld in ((game_version, loader), (game_version, ""), ("", "")):
        if not gv and not ld:
            break
        try:
            items = versions(project, gv, ld)
        except CatalogError:
            items = []
        for ver in items:
            if pick_file(ver):
                return ver
    try:
        items = versions(project)
    except CatalogError:
        return None
    for ver in items:
        if pick_file(ver):
            return ver
    return None


def human_size(n: int) -> str:
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def download(url: str, dest: str, cb=None, timeout: float = 60.0) -> str:
    """下载到 dest（先写 .part 再改名）。cb(done, total) 会按块回调。"""
    os.makedirs(os.path.dirname(os.path.abspath(dest)) or ".", exist_ok=True)
    tmp = dest + ".part"
    try:
        with _open(url, timeout) as resp, open(tmp, "wb") as fh:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = resp.read(262144)
                if not chunk:
                    break
                fh.write(chunk)
                done += len(chunk)
                if cb:
                    cb(done, total)
    except Exception as exc:
        if os.path.isfile(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise CatalogError(f"下载失败：{exc}") from exc
    os.replace(tmp, dest)
    return dest


def file_sha1(path: str) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_join(base: str, rel: str) -> str:
    rel = rel.replace("\\", "/").lstrip("/")
    target = os.path.normpath(os.path.join(base, rel))
    root = os.path.normpath(base)
    if target != root and not target.startswith(root + os.sep):
        raise CatalogError(f"压缩包内有非法路径：{rel}")
    return target


# ---------------------------------------------------------------- 安装
def install_mrpack(zip_path: str, mc_dir: str, cb=None, log=None) -> dict:
    """按 Modrinth 规范安装整合包：下载 files 到实例目录，展开 overrides。"""
    say = log or (lambda *_: None)
    if not os.path.isfile(zip_path):
        raise CatalogError("整合包文件不存在")
    os.makedirs(mc_dir, exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
        try:
            index = json.loads(zf.read("modrinth.index.json").decode("utf-8"))
        except KeyError as exc:
            raise CatalogError("不是有效的 .mrpack（缺 modrinth.index.json）") from exc
        except ValueError as exc:
            raise CatalogError("modrinth.index.json 解析失败") from exc

        files = index.get("files") or []
        total = sum(int(f.get("fileSize") or 0) for f in files)
        done_bytes = 0
        ok_files = 0
        skipped = 0
        for item in files:
            rel = item.get("path") or ""
            urls = item.get("downloads") or []
            if not rel or not urls:
                skipped += 1
                continue
            dest = _safe_join(mc_dir, rel)
            sha1 = (item.get("hashes") or {}).get("sha1") or ""
            if os.path.isfile(dest) and sha1:
                try:
                    if file_sha1(dest) == sha1:
                        done_bytes += int(item.get("fileSize") or 0)
                        ok_files += 1
                        if cb:
                            cb(done_bytes, total, os.path.basename(dest))
                        continue
                except OSError:
                    pass
            say(f"[整合包] 下载 {rel}")
            last_err = None
            for url in urls:
                try:
                    base = done_bytes

                    def inner(d: int, t: int, _b=base, _n=os.path.basename(dest)):
                        if cb:
                            cb(_b + d, total, _n)

                    download(url, dest, inner)
                    last_err = None
                    break
                except CatalogError as exc:
                    last_err = exc
            if last_err:
                raise CatalogError(f"{rel} 下载失败：{last_err}")
            if sha1 and file_sha1(dest) != sha1:
                raise CatalogError(f"{rel} 校验失败（sha1 不匹配）")
            done_bytes += int(item.get("fileSize") or 0)
            ok_files += 1
            if cb:
                cb(done_bytes, total, os.path.basename(dest))

        overrides = 0
        for root in ("overrides", "client-overrides"):
            for name in zf.namelist():
                if not name.startswith(root + "/"):
                    continue
                rel = name[len(root) + 1:]
                if not rel or name.endswith("/"):
                    continue
                dest = _safe_join(mc_dir, rel)
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with zf.open(name) as src, open(dest, "wb") as out:
                    shutil.copyfileobj(src, out)
                overrides += 1

    deps = index.get("dependencies") or {}
    return {
        "name": index.get("name") or os.path.basename(zip_path),
        "version_id": index.get("versionId") or "",
        "minecraft": deps.get("minecraft") or "",
        "loader": ("fabric " + deps["fabric-loader"]) if deps.get("fabric-loader")
        else ("forge " + deps["forge"]) if deps.get("forge")
        else ("neoforge " + deps["neoforge"]) if deps.get("neoforge")
        else ("quilt " + deps["quilt-loader"]) if deps.get("quilt-loader") else "",
        "files": ok_files,
        "skipped": skipped,
        "overrides": overrides,
    }


def install_mod(jar_path: str, mc_dir: str) -> str:
    dest_dir = os.path.join(mc_dir, "mods")
    os.makedirs(dest_dir, exist_ok=True)
    dest = os.path.join(dest_dir, os.path.basename(jar_path))
    if os.path.abspath(jar_path) != os.path.abspath(dest):
        shutil.move(jar_path, dest)
    return dest


def pack_subdir(loader: str = "", kind: str = "resourcepack") -> str:
    if kind == "shader" or "shader" in (loader or ""):
        return "shaderpacks"
    return "resourcepacks"


def install_pack(zip_path: str, mc_dir: str, kind: str = "resourcepack") -> str:
    """资源包/光影：直接放进 resourcepacks / shaderpacks。"""
    sub = pack_subdir("", kind)
    dest_dir = os.path.join(mc_dir, sub)
    os.makedirs(dest_dir, exist_ok=True)
    dest = os.path.join(dest_dir, os.path.basename(zip_path))
    if os.path.abspath(zip_path) != os.path.abspath(dest):
        shutil.move(zip_path, dest)
    return dest


def world_root(zf: zipfile.ZipFile) -> str:
    """找到含 level.dat 的那一层目录（返回前缀，'' 表示根）。"""
    names = [n for n in zf.namelist() if not n.endswith("/")]
    for name in names:
        if os.path.basename(name) == "level.dat":
            return name[: -len("level.dat")].rstrip("/")
    return ""


def install_world(zip_path: str, mc_dir: str, name: str = "") -> dict:
    """把地图 zip 解到 saves/<名字>。"""
    if not os.path.isfile(zip_path):
        raise CatalogError("地图文件不存在")
    saves = os.path.join(mc_dir, "saves")
    os.makedirs(saves, exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
        prefix = world_root(zf)
        if prefix == "" and "level.dat" not in zf.namelist():
            raise CatalogError("这个压缩包里没找到 level.dat，不像是地图存档")
        world_name = name or (os.path.basename(prefix) if prefix else
                              os.path.splitext(os.path.basename(zip_path))[0])
        world_name = world_name.strip() or "新地图"
        dest = os.path.join(saves, world_name)
        base = os.path.join(saves, world_name + "_tmp")
        if os.path.isdir(base):
            shutil.rmtree(base, ignore_errors=True)
        os.makedirs(base, exist_ok=True)
        count = 0
        for info in zf.infolist():
            if info.is_dir():
                continue
            rel = info.filename
            if prefix:
                if not rel.startswith(prefix + "/"):
                    continue
                rel = rel[len(prefix) + 1:]
            out = _safe_join(base, rel)
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with zf.open(info) as src, open(out, "wb") as fh:
                shutil.copyfileobj(src, fh)
            count += 1
        if os.path.isdir(dest):
            shutil.rmtree(dest, ignore_errors=True)
        os.replace(base, dest)
    return {"name": world_name, "files": count, "path": dest}


# ---------------------------------------------------------------- 版本列表（详情页）
LOADER_WORDS = ("neoforge", "forge", "fabric", "quilt", "liteloader", "rift")
SIDE_WORDS = ("client", "server")


def split_versions(words) -> tuple[list[str], list[str]]:
    """把 CurseForge 那种混在一起的 gameVersions 拆成（游戏版本, 加载器）。"""
    games: list[str] = []
    loaders: list[str] = []
    for raw in list(words or []):
        w = str(raw or "").strip()
        if not w:
            continue
        low = w.lower()
        if any(k in low for k in LOADER_WORDS):
            if low not in loaders:
                loaders.append(low)
            continue
        if low in SIDE_WORDS:
            continue
        if not games or games[-1] != w:
            games.append(w)
    return games, loaders


def version_row(label: str = "", date: str = "", game_versions=None, loaders=None,
                filename: str = "", size: int = 0, url: str = "", channel: str = "",
                file: dict | None = None, source: str = "") -> dict:
    """详情页里一行版本的统一结构。"""
    return {
        "label": str(label or filename or "未命名"),
        "date": str(date or "")[:10],
        "game_versions": list(game_versions or []),
        "loaders": list(loaders or []),
        "filename": str(filename or ""),
        "size": int(size or 0),
        "url": str(url or ""),
        "channel": str(channel or "").lower(),
        "file": file or {},
        "source": source,
    }


def detail_versions(project: str, limit: int = 400, timeout: float = 90.0,
                    retries: int = 2) -> list[dict]:
    """Modrinth：项目的全部版本（新的在前），每行带支持的游戏版本与加载器。

    大项目这份 JSON 有几 MB，网络抖一下就 read timeout；重试一次比直接报错好。
    """
    last: Exception | None = None
    data = None
    for _ in range(max(1, retries)):
        try:
            data = versions(project, timeout=timeout)
            break
        except TypeError:  # 被替换成不接受 timeout 的取数函数（测试替身）时退回默认
            data = versions(project)
            break
        except CatalogError as exc:
            last = exc
    if data is None:
        raise last or CatalogError("取不到版本列表")
    rows: list[dict] = []
    for ver in data[:limit]:
        f = pick_file(ver) or {}
        games = [str(v) for v in (ver.get("game_versions") or [])]
        rows.append(version_row(
            label=ver.get("version_number") or ver.get("name") or "",
            date=ver.get("date_published") or "",
            game_versions=games,
            loaders=[str(x).lower() for x in (ver.get("loaders") or [])],
            filename=f.get("filename") or "",
            size=int(f.get("size") or 0),
            url=f.get("url") or "",
            channel=ver.get("version_type") or "",
            file=f, source="modrinth"))
    return rows


BEDROCK_EXTS = (".mcpack", ".mcaddon", ".mcworld", ".mctemplate", ".zip")


def import_bedrock_pack(path: str, target_dir: str = "") -> dict:
    """基岩附加包：复制到实例目录；.mcworld 进 minecraftWorlds。"""
    if not os.path.isfile(path):
        raise CatalogError("文件不存在")
    ext = os.path.splitext(path)[1].lower()
    if ext not in BEDROCK_EXTS:
        raise CatalogError(
            f"不支持的基岩包类型：{ext or '无扩展名'}（支持 .mcpack/.mcaddon/.mcworld/.zip）")
    dest = ""
    if target_dir:
        sub = "minecraftWorlds" if ext == ".mcworld" else "imports"
        out_dir = os.path.join(target_dir, sub)
        os.makedirs(out_dir, exist_ok=True)
        dest = os.path.join(out_dir, os.path.basename(path))
        shutil.copy2(path, dest)
    return {"path": dest or path, "kind": ext.lstrip(".")}

