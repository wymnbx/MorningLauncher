"""免 Key 的 CurseForge 通道：项目信息 / 文件列表 / 文件下载。

两个公开入口，都不需要 API Key：
  1. api.cfwidget.com  —— 按「项目 ID」或「网站路径」取项目详情 + 全量文件列表（含版本、加载器、文件名）
  2. mediafilez.forgecdn.net —— CurseForge 的 CDN 直链，fileID 换算路径后可直接下载

限制（实测）：
  - cfwidget 没有关键词搜索接口，只能「给 ID / 给链接」直达，所以这条路是"我知道要装哪个"的模式
  - cfwidget 不索引基岩（Bedrock）项目，基岩专区仍然只能靠 API Key
  - CDN 匿名下载并不是官方承诺，2026 年起官方在推强制鉴权，随时可能收紧；失败时会提示改填 Key
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.cfwidget.com"
# 顺序即优先级：mediafilez 实测仍可匿名下载；edge 作为回落
CDN_HOSTS = ("https://mediafilez.forgecdn.net/files",
             "https://edge.forgecdn.net/files")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"

# 加载器名字（cfwidget 的 versions 里混着游戏版本、运行侧和加载器）
LOADER_WORDS = ("neoforge", "forge", "fabric", "quilt", "rift", "liteloader")
SIDE_WORDS = ("client", "server")


class CFWidgetError(Exception):
    pass


def parse_ref(text: str) -> dict | None:
    """把用户输入解析成 cfwidget 的查询路径。

    支持：纯项目 ID / slug / 完整 CurseForge 链接（含 /files/12345）。
    """
    t = (text or "").strip()
    if not t:
        return None
    if t.isdigit():
        return {"path": f"/{t}", "project_id": int(t), "file_id": None, "slug": ""}
    m = re.search(r"curseforge\.com/([A-Za-z0-9._\-]+)/([A-Za-z0-9._\-]+)/([A-Za-z0-9._\-]+)",
                  t, re.I)
    if m:
        game, cat, slug = m.group(1), m.group(2), m.group(3)
        fid = None
        fm = re.search(r"/files/(\d+)", t)
        if fm:
            fid = int(fm.group(1))
        return {"path": f"/{game}/{cat}/{slug}", "project_id": None,
                "file_id": fid, "slug": slug}
    # 只给了一段 slug：默认当 Java 模组试（其他分类失败会提示粘完整链接）
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._\-]{1,63}", t):
        return {"path": f"/minecraft/mc-mods/{t}", "project_id": None,
                "file_id": None, "slug": t}
    return None


def _get_json(path: str, timeout: float = 20.0):
    req = urllib.request.Request(API + path, headers={
        "User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", "ignore"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise CFWidgetError("这个项目不存在（检查一下链接或 ID）") from exc
        if exc.code == 429:
            raise CFWidgetError("cfwidget 限流了，等一分钟再试") from exc
        raise CFWidgetError(f"cfwidget 返回 HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise CFWidgetError(f"连不上 cfwidget：{exc.reason}") from exc
    except ValueError as exc:
        raise CFWidgetError("cfwidget 返回的不是合法 JSON") from exc


def project(ref: dict | str) -> dict:
    """按 parse_ref 的结果（或原始字符串）拉取项目。"""
    r = ref if isinstance(ref, dict) else parse_ref(ref)
    if not r:
        raise CFWidgetError("看不懂这个输入：粘贴项目链接，或填项目 ID / 短名")
    data = _get_json(r["path"])
    if not isinstance(data, dict) or not data.get("id"):
        raise CFWidgetError("cfwidget 没返回这个项目（可能是基岩项目，需要用 API Key）")
    return data


def slug_of(data: dict) -> str:
    urls = data.get("urls") or {}
    url = str(urls.get("curseforge") or urls.get("website") or urls.get("project") or "")
    m = re.search(r"curseforge\.com/(?:[^/]+/){2}([^/?#]+)", url)
    return m.group(1) if m else ""


def categories_of(data: dict) -> list[str]:
    out = []
    for c in data.get("categories") or []:
        name = str((c.get("name") if isinstance(c, dict) else c) or "").strip()
        if name:
            out.append(name)
    return out


def _downloads_of(data: dict) -> int:
    d = data.get("downloads")
    if isinstance(d, dict):
        d = d.get("total") or d.get("monthly") or 0
    try:
        return int(d or 0)
    except (TypeError, ValueError):
        return 0


def to_hit(data: dict) -> dict:
    """归一化成与 Modrinth / CFClient.search 同构的一条结果。"""
    return {
        "source": "curseforge",
        "via": "cfwidget",
        "project_id": str(data.get("id") or ""),
        "slug": slug_of(data),
        "title": str(data.get("title") or "").strip() or f"项目 {data.get('id')}",
        "description": str(data.get("summary") or "").strip()
        or re.sub(r"<[^>]+>", "", str(data.get("description") or ""))[:240],
        "downloads": _downloads_of(data),
        "versions": [str(v) for v in list((data.get("versions") or {}).keys())[:4]],
        "categories": categories_of(data)[:4],
        "icon": str((data.get("thumbnail") if isinstance(data.get("thumbnail"), str)
                     else (data.get("thumbnail") or {}).get("url") or "") or ""),
        "files": data.get("files") or [],
    }


def _is_loader(word: str) -> bool:
    w = word.lower()
    return any(k in w for k in LOADER_WORDS)


def detail_files(files: list[dict]) -> list[dict]:
    """cfwidget 的文件列表 → 详情页统一的版本行（免 Key 也能看全部版本）。"""
    from core.catalog import split_versions, version_row
    rows: list[dict] = []
    for f in files or []:
        games, loaders = split_versions(_file_versions(f))
        name = name_of(f)
        label = str(f.get("display") or "").strip() or name
        rows.append(version_row(
            label=label, date=str(f.get("uploaded_at") or "")[:10],
            game_versions=games, loaders=loaders,
            filename=name, size=int(f.get("filesize") or 0),
            channel=str(f.get("type") or ""), file=f, source="cfwidget"))
    return rows


def _file_versions(f: dict) -> list[str]:
    return [str(v) for v in (f.get("versions") or [])]


def pick_file(files: list[dict], game_version: str = "", loader: str = "",
              file_id: int | None = None) -> dict | None:
    """挑一个文件：优先指定 fileID，其次按游戏版本/加载器过滤，release 优先、最新优先。"""
    if file_id:
        for f in files:
            if int(f.get("id") or 0) == int(file_id):
                return f
    gv = (game_version or "").strip().lower()
    ld = (loader or "").strip().lower()

    def match(f: dict) -> bool:
        vs = [v.lower() for v in _file_versions(f)]
        if gv and not any(gv == v or gv in v for v in vs):
            if gv not in str(f.get("display") or "").lower():
                return False
        if ld and not any(ld in v for v in vs):
            if ld not in str(f.get("display") or "").lower():
                return False
        return True

    cands = [f for f in files if match(f)]
    if not cands:
        return None
    # 先取 release（type 为 release 的排前面），再取其中最新
    releases = [f for f in cands if str(f.get("type") or "").lower() == "release"]
    pool = releases or cands
    pool.sort(key=lambda f: str(f.get("uploaded_at") or ""), reverse=True)
    return pool[0]


def name_of(f: dict) -> str:
    return str(f.get("name") or f.get("display") or "download.bin")


def cdn_urls(f: dict) -> list[str]:
    """按 fileID 生成所有可试的直链。"""
    try:
        fid = int(f.get("id") or 0)
    except (TypeError, ValueError):
        return []
    if not fid:
        return []
    name = urllib.parse.quote(name_of(f))
    tail = f"{fid // 1000}/{fid % 1000:03d}/{name}"
    return [f"{host}/{tail}" for host in CDN_HOSTS]


def download(f: dict, dest: str, progress=None, timeout: float = 300.0,
             log=None) -> str:
    """按 CDN 顺序尝试下载，全部失败时给出可操作的提示。"""
    progress = progress or (lambda *_: None)
    log = log or (lambda *_: None)
    urls = cdn_urls(f)
    if not urls:
        raise CFWidgetError("这个文件没有 ID，拼不出下载地址")
    parent = os.path.dirname(dest)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp = dest + ".part"
    last: Exception | None = None
    for url in urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as resp, open(tmp, "wb") as fh:
                total = int(resp.headers.get("Content-Length") or 0)
                got = 0
                while True:
                    chunk = resp.read(1 << 16)
                    if not chunk:
                        break
                    fh.write(chunk)
                    got += len(chunk)
                    progress(got, total or f.get("filesize") or 0)
            os.replace(tmp, dest)
            return dest
        except Exception as exc:  # noqa: BLE001
            last = exc
            log(f"  这个 CDN 没下成（{url.split('/')[2]}）：{exc}")
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
    raise CFWidgetError(
        f"下载失败：{last}\nCurseForge 可能已开始强制鉴权，去设置里填一个 API Key 就能继续")
