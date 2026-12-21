"""模组加载器与 OptiFine 的安装支持。

只依赖标准库：

- Fabric：官方 meta 接口，拿到 profile JSON 直接写成版本文件，再补全依赖。
- Forge / NeoForge：拿官方安装器 jar，用本机 Java 以 ``--installClient`` 无头安装
  （安装器会自己生成版本目录、下载库并跑处理器），装完再补全资源文件。
- OptiFine：BMCLAPI 镜像有现成 jar；1.13 以后它是模组，下载后放进 mods 目录，
  用 Forge / NeoForge 版本启动即可。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request

from . import paths, proc

UA = "MorningLauncher/1.3 (local; tkinter)"
BMCL = "https://bmclapi2.bangbang93.com"
FABRIC = "https://meta.fabricmc.net/v2"
QUILT = "https://meta.quiltmc.org/v3"

LOADERS = (
    ("vanilla", "原版"),
    ("fabric", "Fabric"),
    ("quilt", "Quilt"),
    ("forge", "Forge"),
    ("neoforge", "NeoForge"),
    ("optifine", "OptiFine"),
)

LOADER_DESC = {
    "vanilla": "纯官方版本，最稳；没有模组支持。",
    "fabric": "轻量、更新快，绝大多数性能模组和光影前置都在这上面。",
    "quilt": "Fabric 的社区分支，能跑大部分 Fabric 模组，生态比 Fabric 小。",
    "forge": "老牌加载器，模组生态最大，适合整合包和 OptiFine。",
    "neoforge": "Forge 的分支，1.20.2 之后的新版本基本走它。",
    "optifine": "光影与优化；1.13 以后当模组用，需要 Forge / NeoForge 版本。",
}


class LoaderError(Exception):
    pass


# ------------------------------------------------------------------ 网络
def _open(url: str, timeout: float = 25.0):
    return urllib.request.urlopen(
        urllib.request.Request(url, headers={"User-Agent": UA}), timeout=timeout)


def get_json(url: str, timeout: float = 25.0):
    """取 JSON；meta.fabricmc.net 偶尔抽风，失败再等 0.5s 重试一次。"""
    last: Exception | None = None
    for attempt in range(2):
        try:
            with _open(url, timeout) as resp:
                raw = resp.read()
            try:
                return json.loads(raw.decode("utf-8"))
            except ValueError as exc:
                raise LoaderError(f"返回的不是 JSON：{exc}") from exc
        except urllib.error.HTTPError as exc:
            # 4xx 是「这个版本没有」，重试也没用，直接抛
            raise LoaderError(f"网络请求失败：{exc}") from exc
        except Exception as exc:  # noqa: BLE001
            last = exc
            if attempt == 0:
                time.sleep(0.5)
    raise LoaderError(f"网络请求失败：{last}") from last
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except ValueError as exc:
        raise LoaderError(f"返回内容不是 JSON：{url}") from exc


def download_to(url: str, dest: str, cb=None, timeout: float = 60.0) -> str:
    """流式下载到 dest，cb(done, total)。"""
    os.makedirs(os.path.dirname(os.path.abspath(dest)) or ".", exist_ok=True)
    part = dest + ".part"
    try:
        with _open(url, timeout) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            with open(part, "wb") as f:
                while True:
                    chunk = resp.read(1 << 16)
                    if not chunk:
                        break
                    f.write(chunk)
                    done += len(chunk)
                    if cb:
                        cb(done, total)
        os.replace(part, dest)
    except Exception as exc:  # noqa: BLE001
        try:
            if os.path.exists(part):
                os.remove(part)
        except OSError:
            pass
        raise LoaderError(f"下载失败：{exc}") from exc
    return dest


def _vkey(ver: str) -> tuple:
    parts = []
    for bit in str(ver).replace("-", ".").split("."):
        parts.append(int(bit) if bit.isdigit() else 0)
    return tuple(parts)


# 版本清单缓存：详情页每次进来都重拉一遍太慢，同一个版本 10 分钟内复用
_CACHE: dict[str, tuple[float, object]] = {}
_CACHE_TTL = 600.0


def _cached(key: str, build):
    hit = _CACHE.get(key)
    if hit and time.time() - hit[0] < _CACHE_TTL:
        return hit[1]
    val = build()
    _CACHE[key] = (time.time(), val)
    return val


# ------------------------------------------------------------------ 清单
def fabric_loaders(mc: str) -> list[dict]:
    """某个游戏版本可用的 Fabric 加载器（稳定版在前）。"""
    def build() -> list[dict]:
        rows = None
        for base in (BMCL + "/fabric-meta/v2", FABRIC):
            try:
                rows = get_json(f"{base}/versions/loader/{mc}", timeout=15)
                break
            except LoaderError:
                continue
        else:
            raise LoaderError(f"Fabric 版本清单取不到（镜像和官方都失败）")
        out = []
        for row in rows if isinstance(rows, list) else []:
            ld = row.get("loader") or {}
            if ld.get("version"):
                out.append({"version": ld["version"], "stable": bool(ld.get("stable"))})
        stable = [r for r in out if r["stable"]]
        rest = [r for r in out if not r["stable"]]
        stable.sort(key=lambda r: _vkey(r["version"]), reverse=True)
        rest.sort(key=lambda r: _vkey(r["version"]), reverse=True)
        return stable + rest

    return _cached(f"fabric:{mc}", build)


def forge_versions(mc: str) -> list[dict]:
    """某个游戏版本的 Forge 构建（新的在前）。"""
    def build() -> list[dict]:
        rows = get_json(f"{BMCL}/forge/minecraft/{mc}")
        out = []
        for row in rows if isinstance(rows, list) else []:
            ver = str(row.get("version") or "").strip()
            if not ver:
                continue
            full = f"{mc}-{ver}"
            out.append({
                "id": full,
                "version": ver,
                "installer": f"{BMCL}/maven/net/minecraftforge/forge/{full}/forge-{full}-installer.jar",
            })
        out.sort(key=lambda r: _vkey(r["version"]), reverse=True)
        return out

    return _cached(f"forge:{mc}", build)


def neoforge_versions(mc: str) -> list[dict]:
    """某个游戏版本的 NeoForge 构建（新的在前）。"""
    def build() -> list[dict]:
        rows = get_json(f"{BMCL}/neoforge/list/{mc}")
        out = []
        for row in rows if isinstance(rows, list) else []:
            ver = str(row.get("version") or "").strip()
            path = str(row.get("installerPath") or "").strip()
            if not ver or not path:
                continue
            out.append({
                "id": f"neoforge-{ver}",
                "version": ver,
                "installer": BMCL + path if path.startswith("/") else path,
            })
        out.sort(key=lambda r: _vkey(r["version"]), reverse=True)
        return out

    return _cached(f"neoforge:{mc}", build)


def forge_hint(rec: dict) -> str:
    """把 OptiFine 的 forge 字段洗成能匹配的写法。

    实测格式有三种：Forge 47.0.35 / Forge #2493 / Forge N/A。
    """
    raw = str((rec or {}).get("forge") or "").strip()
    if not raw:
        return ""
    low = raw.lower()
    if "n/a" in low or low in ("forge", "-", "none"):
        return ""
    val = raw[5:].strip() if low.startswith("forge") else raw
    return val.lstrip("#").strip()


def pick_forge(rows, hint: str) -> dict | None:
    """在 forge 构建列表里找 hint 对应的那一条（精确版本或 .2493 这种构建尾号）。"""
    if not hint:
        return None
    for r in rows or []:
        if str(r.get("version") or "") == hint:
            return r
    tail = "." + hint
    for r in rows or []:
        if str(r.get("version") or "").endswith(tail):
            return r
    return None


def optifine_versions(mc: str) -> list[dict]:
    """某个游戏版本的 OptiFine 补丁（预览版在后）。"""
    def build() -> list[dict]:
        rows = get_json(f"{BMCL}/optifine/{mc}")
        stable, preview = [], []
        for row in rows if isinstance(rows, list) else []:
            typ = str(row.get("type") or "")
            patch = str(row.get("patch") or "")
            if not typ or not patch:
                continue
            name = str(row.get("filename") or f"OptiFine_{mc}_{typ}_{patch}.jar")
            rec = {
                "type": typ,
                "patch": patch,
                "name": name,
                "preview": name.lower().startswith("preview"),
                "forge": str(row.get("forge") or ""),
                "url": f"{BMCL}/optifine/{mc}/{typ}/{patch}",
            }
            (preview if rec["preview"] else stable).append(rec)
        return stable + preview

    return _cached(f"optifine:{mc}", build)


# ------------------------------------------------------------------ 安装
def _version_dir(mc_dir: str, vid: str) -> str:
    return os.path.join(paths.versions_dir(mc_dir), vid)


def install_fabric(mc_dir: str, mc: str, loader_version: str = "",
                   log=None) -> dict:
    """写 Fabric 版本文件（依赖由调用方用 download.ensure_files 补全）。"""
    log = log or (lambda *_a, **_k: None)
    if not loader_version:
        items = fabric_loaders(mc)
        if not items:
            raise LoaderError(f"{mc} 没有可用的 Fabric 加载器")
        loader_version = items[0]["version"]
    profile = None
    for base in (BMCL + "/fabric-meta/v2", FABRIC):
        try:
            profile = get_json(f"{base}/versions/loader/{mc}/{loader_version}/profile/json")
            break
        except LoaderError:
            continue
    if profile is None:
        raise LoaderError("Fabric profile 取不到（镜像和官方都失败）")
    vid = str(profile.get("id") or f"fabric-loader-{loader_version}-{mc}")
    vdir = _version_dir(mc_dir, vid)
    os.makedirs(vdir, exist_ok=True)
    with open(os.path.join(vdir, vid + ".json"), "w", encoding="utf-8") as f:
        json.dump(profile, f, ensure_ascii=False, indent=2)
    log(f"已写入 Fabric 版本 {vid}")
    return {"id": vid, "mc": mc, "loader": loader_version}


def quilt_loaders(mc: str) -> list[dict]:
    """某个游戏版本可用的 Quilt 加载器（正式版在前）。"""
    def build() -> list[dict]:
        rows = get_json(f"{QUILT}/versions/loader/{mc}", timeout=15)
        out = []
        for row in rows if isinstance(rows, list) else []:
            ld = row.get("loader") or {}
            ver = str(ld.get("version") or "").strip()
            if ver:
                out.append({"version": ver,
                            "stable": not any(t in ver.lower() for t in ("beta", "alpha", "rc"))})
        stable = [r for r in out if r["stable"]]
        rest = [r for r in out if not r["stable"]]
        stable.sort(key=lambda r: _vkey(r["version"]), reverse=True)
        rest.sort(key=lambda r: _vkey(r["version"]), reverse=True)
        return stable + rest

    return _cached(f"quilt:{mc}", build)


def install_quilt(mc_dir: str, mc: str, loader_version: str = "",
                  log=None) -> dict:
    """Quilt 的 profile 也是直接写成版本 JSON，依赖交给 download.ensure_files 补。"""
    log = log or (lambda *_a, **_k: None)
    if not loader_version:
        items = quilt_loaders(mc)
        if not items:
            raise LoaderError(f"{mc} 没有可用的 Quilt 加载器")
        loader_version = items[0]["version"]
    profile = get_json(f"{QUILT}/versions/loader/{mc}/{loader_version}/profile/json")
    vid = str(profile.get("id") or f"quilt-loader-{loader_version}-{mc}")
    vdir = _version_dir(mc_dir, vid)
    os.makedirs(vdir, exist_ok=True)
    with open(os.path.join(vdir, vid + ".json"), "w", encoding="utf-8") as f:
        json.dump(profile, f, ensure_ascii=False, indent=2)
    log(f"已写入 Quilt 版本 {vid}")
    return {"id": vid, "mc": mc, "loader": "quilt", "loader_version": loader_version}


def required_java(mc: str) -> int:
    """按 MC 版本给出最低 Java 大版本（Forge / NeoForge 安装器要跑在它上面）。"""
    parts = []
    for bit in str(mc).split(".")[:3]:
        parts.append(int(bit) if bit.isdigit() else 0)
    while len(parts) < 3:
        parts.append(0)
    major, minor, patch = parts
    if major >= 2:                        # 26.x 这种新版本号
        return 21
    if (major, minor) >= (1, 21):         # 1.21 全系要 21
        return 21
    if (major, minor) >= (1, 20) and patch >= 5:
        return 21
    if (major, minor) >= (1, 18):
        return 17
    if (major, minor) == (1, 17):
        return 16
    return 8


def pick_java(mc: str, mc_dir: str = ""):
    """挑一个能跑这个 MC 版本的 Java（返回 JavaInfo 或 None）。

    安装器对版本很挑：老版本只有 Java 8 能跑，1.17 用 16/17 最稳，
    所以按「够用的最小版本」挑，而不是直接上最新的 25。
    """
    from . import javaruntime
    need = required_java(mc)
    javas = javaruntime.scan(mc_dir) or []
    ok = [j for j in javas if getattr(j, "major", 0) >= need]
    if not ok:
        return None
    if need <= 8:
        exact = [j for j in ok if j.major == 8]
        return exact[0] if exact else None   # 老版本 Forge 安装器在 8 以上会直接崩
    ok.sort(key=lambda j: j.major)
    return ok[0]


def _ensure_launcher_profiles(mc_dir: str) -> None:
    path = os.path.join(mc_dir, "launcher_profiles.json")
    if os.path.isfile(path):
        return
    os.makedirs(mc_dir, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"profiles": {}, "settings": {}, "version": 3}, f)


def _prepare_parent_version(mc_dir: str, mc: str) -> str:
    """给 Forge / NeoForge 安装器准备父版本。

    安装器只读 ``<mc_dir>/versions/<mc>``，而本启动器把原版装在 ``java_versions``。
    这里在 ``versions/<mc>`` 放一份 json + jar（同盘硬链接，不占空间；不行才复制），
    装完由调用方删掉。返回临时目录，空串表示没建。
    """
    if not mc:
        return ""
    dst = os.path.join(mc_dir, "versions", mc)
    if os.path.isdir(dst):
        return ""                       # 本来就有，别动
    src = paths.version_dir(mc_dir, mc)
    if not os.path.isdir(src) or os.path.normcase(os.path.abspath(src)) == \
            os.path.normcase(os.path.abspath(dst)):
        return ""
    json_src = paths.find_version_json(mc_dir, mc)
    if not json_src:
        return ""
    try:
        os.makedirs(dst, exist_ok=True)
        for s, name in ((json_src, mc + ".json"),
                        (os.path.join(src, mc + ".jar"), mc + ".jar")):
            if not os.path.isfile(s):
                continue
            d = os.path.join(dst, name)
            try:
                os.link(s, d)           # 硬链接：安装器读得到，删链接不影响原文件
            except OSError:
                shutil.copy2(s, d)
    except OSError:
        shutil.rmtree(dst, ignore_errors=True)
        return ""
    return dst


def run_installer(java: str, installer: str, mc_dir: str, log=None,
                  progress=None, timeout: int = 900, mc: str = "") -> str:
    """无头跑 Forge / NeoForge 安装器，返回新增的版本 id。"""
    log = log or (lambda *_a, **_k: None)
    if not java or not os.path.isfile(java):
        raise LoaderError("没有可用的 Java：先到「设置 → Java 运行时」指定一个")
    if not os.path.isfile(installer):
        raise LoaderError("安装器文件不存在，重新下载一次")
    _ensure_launcher_profiles(mc_dir)
    # Forge / NeoForge 安装器写死往 <mc_dir>/versions 里装，装完再搬到真正的版本目录
    raw = os.path.join(mc_dir, "versions")
    before = set(os.listdir(raw)) if os.path.isdir(raw) else set()
    # 原版在 java_versions 时安装器找不到父版本 → 先补一份到 versions/<mc>
    parent_copy = _prepare_parent_version(mc_dir, mc)
    work = tempfile.mkdtemp(prefix="ml-installer-")
    log("正在运行安装器（首次会下载较多库文件，需要几分钟）…")
    try:
        handle = proc.popen(
            [java, "-jar", installer, "--installClient", mc_dir],
            cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace")
        tail: list[str] = []
        while True:
            line = handle.stdout.readline() if handle.stdout else ""
            if line:
                line = line.strip()
                if line:
                    tail.append(line)
                    del tail[:-40]
                    if progress:
                        progress(line)
                    if "install" in line.lower() or "%" in line:
                        log("  " + line[:110])
            if line == "" and handle.poll() is not None:
                break
        rc = handle.wait(timeout=timeout)
    except Exception as exc:  # noqa: BLE001
        if parent_copy:
            shutil.rmtree(parent_copy, ignore_errors=True)
        raise LoaderError(f"安装器没能正常结束：{exc}") from exc
    # 安装器已经读完父版本，临时补的那份收掉（硬链接删掉也不影响原版）
    if parent_copy:
        shutil.rmtree(parent_copy, ignore_errors=True)
    if rc != 0:
        detail = " / ".join(tail[-3:]) or "没有输出"
        raise LoaderError(f"安装器返回码 {rc}，最后输出：{detail}")
    after = set(os.listdir(raw)) if os.path.isdir(raw) else set()
    new = sorted(after - before)
    if not new:
        raise LoaderError("安装器跑完了，但没有生成新版本，可能是版本号重复或目录不对")
    target_root = paths.versions_dir(mc_dir)
    if os.path.normcase(raw) != os.path.normcase(target_root):
        os.makedirs(target_root, exist_ok=True)
        for name in new:
            src = os.path.join(raw, name)
            dst = os.path.join(target_root, name)
            try:
                if os.path.isdir(dst):
                    shutil.rmtree(dst)
                shutil.move(src, dst)
            except OSError as exc:  # noqa: BLE001
                raise LoaderError(f"版本目录搬运失败：{exc}") from exc
        log(f"已把 {len(new)} 个版本目录搬到 {target_root}")
    return new[0]


def download_installer(url: str, dest: str, cb=None) -> str:
    return download_to(url, dest, cb=cb, timeout=120)


def install_loader(mc_dir: str, kind: str, mc: str, entry: dict, java: str,
                   log=None, progress=None) -> dict:
    """统一入口：kind = forge / neoforge。"""
    if kind not in ("forge", "neoforge"):
        raise LoaderError(f"不支持的加载器：{kind}")
    log = log or (lambda *_a, **_k: None)
    progress = progress or (lambda *_a, **_k: None)
    tmp = tempfile.mkdtemp(prefix="ml-loader-")
    dest = os.path.join(tmp, entry["id"] + "-installer.jar")
    log(f"正在下载 {kind} 安装器 {entry['version']}")
    download_installer(entry["installer"], dest,
                       cb=lambda d, t: progress((d * 100 / t) if t else 0, "安装器"))
    vid = run_installer(java, dest, mc_dir, log=log, progress=None, mc=mc)
    try:
        os.remove(dest)
        os.rmdir(tmp)
    except OSError:
        pass
    return {"id": vid, "mc": mc, "loader": kind, "loader_version": entry["version"]}


def install_optifine(mc_dir: str, mc: str, rec: dict, version_dir: str = "",
                     log=None, progress=None) -> dict:
    """OptiFine 1.13+ 是模组：下载 jar 放进 mods 目录。"""
    log = log or (lambda *_a, **_k: None)
    progress = progress or (lambda *_a, **_k: None)
    name = rec.get("name") or f"OptiFine_{mc}.jar"
    mods = os.path.join(mc_dir, "mods")
    os.makedirs(mods, exist_ok=True)
    dest = os.path.join(mods, name)
    log(f"正在下载 {name}")
    download_to(rec["url"], dest,
                cb=lambda d, t: progress((d * 100 / t) if t else 0, "OptiFine"))
    log(f"OptiFine 已放入 {mods}")
    return {"path": dest, "mods": mods, "name": name}


def find_version_dir(mc_dir: str, keyword: str) -> str:
    """在版本目录里找一个名字包含关键字、且带 json 的版本目录（两处命名都看）。"""
    for root in paths.versions_dirs(mc_dir):
        if not os.path.isdir(root):
            continue
        for vid in sorted(os.listdir(root)):
            if keyword.lower() in vid.lower():
                if os.path.isfile(os.path.join(root, vid, vid + ".json")):
                    return os.path.join(root, vid)
    return ""

