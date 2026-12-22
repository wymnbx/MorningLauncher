"""基岩版（Bedrock / UWP / GDK）检测与启动。

Windows 上的基岩版是 UWP 应用，不能直接运行 exe，必须通过包身份（AUMID）交给
explorer 激活，等价于开始菜单里点一下。三种来源都支持：

1. Microsoft Store 安装版 —— 直接读 Get-AppxPackage 拿 AUMID；
2. 解包的实例目录（含 AppxManifest.xml）—— 用 Add-AppxPackage -Register 注册后启动，
   这就是 BedrockBoot / BedrockLauncher 一类启动器的做法，一个目录就是一个实例；
3. GDK / 便携版（只有 Minecraft.Windows.exe）—— 直接起 exe。
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from . import dllmods as inject_mod

WINDOWS = os.name == "nt"
CREATE_NO_WINDOW = 0x08000000 if WINDOWS else 0

# 商店里 Minecraft（基岩版）的产品 ID；旧代码里的 9NBLGGH4R315 已下架（410）
STORE_PRODUCT_ID = "9NBLGGH537BL"

# 常见包名：正式版、预览版、教育版
KNOWN_PACKAGES = {
    "Microsoft.MinecraftUWP": "Minecraft 基岩版",
    "Microsoft.MinecraftWindowsBeta": "Minecraft 基岩版（预览版）",
    "Microsoft.MinecraftEducationEdition": "Minecraft 教育版",
}

EXE_NAMES = ("Minecraft.Windows.exe", "Minecraft.Client.exe")
MANIFEST_NAME = "AppxManifest.xml"
GDK_MARKER = ".gdk_instance"
GDK_CONFIG = "MicrosoftGame.Config"

# inspect_dir 的缓存：key = (目录, 目录 mtime_ns)，见 inspect_dir
_INSPECT_CACHE: dict = {}


# ---------------------------------------------------------------- 日志

def log(msg: str) -> None:
    """把下载/解包关键步骤追加到 logs/bedrock.log，出问题能追。"""
    from core import paths
    try:
        d = os.path.join(paths.app_dir(), "logs")
        os.makedirs(d, exist_ok=True)
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        with open(os.path.join(d, "bedrock.log"), "a", encoding="utf-8") as f:
            f.write(f"[{stamp}] {msg}\n")
    except OSError:
        pass


# ---------------------------------------------------------------- PowerShell

def _powershell(script: str, timeout: int = 60) -> tuple[str, str]:
    if not WINDOWS:
        return "", "非 Windows"
    wrapped = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + script
    try:
        proc = subprocess.Popen(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", wrapped],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            creationflags=CREATE_NO_WINDOW, encoding="utf-8", errors="replace",
        )
        out, err = proc.communicate(timeout=timeout)
        return (out or "").strip(), (err or "").strip()
    except subprocess.TimeoutExpired:
        try:
            proc.kill()
        except Exception:  # noqa: BLE001
            pass
        return "", "PowerShell 执行超时"
    except (OSError, subprocess.SubprocessError) as e:
        return "", str(e)


# ---------------------------------------------------------------- 包身份

_ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"


def publisher_id(publisher: str) -> str:
    """微软的 PublisherId：SHA256(UTF-16LE 的 Publisher 字符串) 前 8 字节做 base32。"""
    digest = hashlib.sha256((publisher or "").encode("utf-16-le")).digest()[:8]
    bits = "".join(f"{b:08b}" for b in digest)
    if len(bits) % 5:
        bits += "0" * (5 - len(bits) % 5)
    return "".join(_ALPHABET[int(bits[i:i + 5], 2)] for i in range(0, len(bits), 5))


def parse_manifest(manifest_path: str) -> dict:
    """解析 AppxManifest.xml，返回包身份信息。"""
    info: dict = {}
    try:
        tree = ET.parse(manifest_path)
    except (ET.ParseError, OSError):
        return info
    root = tree.getroot()

    def tag(name: str) -> str:
        return name if "}" not in root.tag else "{" + root.tag.split("}")[0].strip("{") + "}" + name

    ident = root.find(tag("Identity"))
    if ident is not None:
        info["name"] = ident.get("Name") or ""
        info["publisher"] = ident.get("Publisher") or ""
        info["version"] = ident.get("Version") or ""
        info["arch"] = ident.get("ProcessorArchitecture") or ""
    app = root.find(f"{tag('Applications')}/{tag('Application')}")
    if app is not None:
        info["app_id"] = app.get("Id") or "App"
        info["exe"] = app.get("Executable") or ""
    if info.get("name") and info.get("publisher"):
        info["publisher_id"] = publisher_id(info["publisher"])
        info["family"] = f"{info['name']}_{info['publisher_id']}"
        info["aumid"] = f"{info['family']}!{info.get('app_id') or 'App'}"
    return info


def _file_version(exe: str) -> str:
    if not (WINDOWS and exe and os.path.isfile(exe)):
        return ""
    out, _ = _powershell(
        f"(Get-Item -LiteralPath '{exe.replace(chr(39), chr(39) * 2)}').VersionInfo.FileVersion"
    )
    return out.strip()


def _dir_version(path: str) -> str:
    """目录名本身就是版本号（bedrock_versions/1.26.7003.0）时直接用它。"""
    import re
    name = os.path.basename(os.path.normpath(path or ""))
    return name if re.fullmatch(r"\d+(\.\d+){2,3}", name or "") else ""


def inspect_dir(path: str) -> dict:
    """判断一个目录是什么，返回识别结果（不会注册、不改动任何东西）。

    结果按「目录 + 目录修改时间」缓存：识别一次要起 PowerShell 读 FileVersion，
    单次 1 秒多，实例页每刷新一次都重算就卡成幻灯片。目录里增删文件会改
    mtime，缓存自动失效。
    """
    key = ("", 0)
    if path:
        try:
            key = (os.path.abspath(os.path.expanduser(path.strip().strip('"'))),
                   os.stat(key[0]).st_mtime_ns)
        except OSError:
            key = (os.path.abspath(os.path.expanduser(path.strip().strip('"'))), 0)
    hit = _INSPECT_CACHE.get(key)
    if hit is not None:
        return dict(hit)
    out = _inspect_dir_raw(path)
    if len(_INSPECT_CACHE) > 64:
        _INSPECT_CACHE.clear()
    _INSPECT_CACHE[key] = dict(out)
    return out


def _inspect_dir_raw(path: str) -> dict:
    """判断一个目录是什么，返回识别结果（不会注册、不改动任何东西）。"""
    out = {
        "path": path or "", "ok": False, "kind": "invalid", "label": "",
        "version": "", "exe": "", "manifest": "", "family": "", "aumid": "",
        "name": "", "reason": "",
    }
    if not path:
        out["reason"] = "未设置基岩版目录"
        return out
    p = os.path.abspath(os.path.expanduser(path.strip().strip('"')))
    out["path"] = p
    if not os.path.isdir(p):
        out["reason"] = "目录不存在"
        return out

    manifest = os.path.join(p, MANIFEST_NAME)
    # 有些实例把游戏放在子目录里，浅层找一下
    if not os.path.isfile(manifest):
        for sub in ("Minecraft", "Game", "app", "content"):
            cand = os.path.join(p, sub, MANIFEST_NAME)
            if os.path.isfile(cand):
                p, manifest = os.path.join(p, sub), cand
                out["path"] = p
                break

    exe = ""
    for name in EXE_NAMES:
        cand = os.path.join(p, name)
        if os.path.isfile(cand):
            exe = cand
            break
    if not exe and os.path.isdir(p):
        for sub in ("", "Game", "Minecraft"):
            for name in EXE_NAMES:
                cand = os.path.join(p, sub, name) if sub else os.path.join(p, name)
                if os.path.isfile(cand):
                    exe = cand
                    break
            if exe:
                break

    out["exe"] = exe
    # GDK 实例：解包出来的 GDK 包里也有 appxmanifest.xml，但它不是 UWP 包，
    # 靠 MicrosoftGame.Config（或安装时写的标记）认出来，直接跑 exe。
    if exe and (os.path.isfile(os.path.join(p, GDK_CONFIG))
                or os.path.isfile(os.path.join(p, GDK_MARKER))):
        # GDK 包自带的 appxmanifest 不是 UWP 包，没法注册；实例名直接取目录名，
        # 版本号优先用目录名（FileVersion 是 1.26.70.3 这种被截断的写法）
        label = _dir_version(p) or _file_version(exe) or os.path.basename(p)
        out.update({"ok": True, "kind": "gdk", "version": label, "name": label,
                    "label": "GDK 实例（直接运行 exe）"})
        if os.path.isfile(manifest):
            # 记下清单里的包身份，启动时可以用它争取注册成「包」，让 Xbox 授权、
            # 成就、联机都认这个实例（注册不上就退回直接跑 exe）
            mf = parse_manifest(manifest)
            if mf.get("name"):
                out.update({"manifest": manifest, "package_name": mf["name"],
                            "family": mf.get("family", ""), "aumid": mf.get("aumid", "")})
        return out
    if os.path.isfile(manifest):
        info = parse_manifest(manifest)
        out.update({
            "ok": True, "kind": "appx", "manifest": manifest,
            "name": info.get("name", ""), "family": info.get("family", ""),
            "aumid": info.get("aumid", ""), "version": info.get("version", ""),
            "label": "实例（可注册启动）",
        })
        if not out["version"]:
            out["version"] = _file_version(exe)
        return out

    if exe:
        out.update({"ok": True, "kind": "exe", "version": _file_version(exe),
                    "label": "GDK / 便携版（直接运行 exe）"})
        return out

    # 也许用户选的是 com.mojang 数据目录
    if os.path.isdir(os.path.join(p, "minecraftWorlds")) or os.path.isdir(os.path.join(p, "resource_packs")):
        out.update({"kind": "data", "label": "游戏数据目录（com.mojang）",
                    "reason": "这是存档/资源目录，不是游戏本体所在目录"})
        return out

    out["reason"] = "目录里没有 AppxManifest.xml，也没有 Minecraft.Windows.exe"
    return out


# ---------------------------------------------------------------- 系统已安装

def detect() -> dict:
    """返回 {"supported": bool, "apps": [ {...} ], "reason": str}"""
    if not WINDOWS:
        return {"supported": False, "apps": [],
                "reason": "当前系统不是 Windows，基岩版（UWP）只能在 Windows 10/11 上启动。"}

    apps = []
    # 解包实例被注册成包之后，Get-AppxPackage 也能查到它；把 InstallLocation 落在
    # bedrock_versions 下的这些挑出来标成 instance，别当成「商店安装版」。
    inst_base = os.path.normcase(os.path.abspath(instances_dir(versions_root()))).rstrip("\\/")
    for pkg, label in KNOWN_PACKAGES.items():
        raw, _ = _powershell(
            f"$p = Get-AppxPackage -Name '{pkg}'; "
            "if ($p) { $p | Select-Object Name,PackageFamilyName,Version,InstallLocation | ConvertTo-Json -Compress }"
        )
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except ValueError:
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            family = item.get("PackageFamilyName") or ""
            if not family:
                continue
            loc = os.path.normcase(os.path.abspath(item.get("InstallLocation") or "")).rstrip("\\/")
            apps.append({
                "package": item.get("Name") or pkg,
                "label": label,
                "family": family,
                "version": str(item.get("Version") or ""),
                "location": item.get("InstallLocation") or "",
                "aumid": f"{family}!App",
                "kind": "instance" if inst_base and loc.startswith(inst_base) else "store",
            })
        if apps:
            break

    if not apps:
        return {"supported": True, "apps": [],
                "reason": "未检测到已安装的基岩版，请到 Microsoft Store 搜索 “Minecraft” 安装。"}
    return {"supported": True, "apps": apps, "reason": ""}


def query_package(name: str) -> dict:
    """按包名查已注册的包（注册实例后用它拿真实的 PackageFamilyName）。"""
    if not (WINDOWS and name):
        return {}
    raw, _ = _powershell(
        f"$p = Get-AppxPackage -Name '{name}'; "
        "if ($p) { $p | Select-Object Name,PackageFamilyName,Version,InstallLocation | ConvertTo-Json -Compress }"
    )
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    if isinstance(data, list):
        data = data[0] if data else {}
    return data or {}


# ---------------------------------------------------------------- 启动

def dev_mode_enabled() -> bool:
    """开发者模式 / 旁加载是否打开（注册未签名包需要）。"""
    if not WINDOWS:
        return False
    try:
        import winreg  # type: ignore[import-not-found]

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SOFTWARE\Microsoft\Windows\CurrentVersion\AppModelUnlock") as key:
            for value in ("AllowDevelopmentWithoutDevLicense", "AllowAllTrustedApps"):
                try:
                    if winreg.QueryValueEx(key, value)[0]:
                        return True
                except OSError:
                    continue
    except (ImportError, OSError):
        return False
    return False


def register_dir(manifest: str) -> tuple[bool, str]:
    """把解包的实例注册进系统（BedrockBoot 同款做法）。"""
    if not WINDOWS:
        return False, "仅支持 Windows"
    if not os.path.isfile(manifest):
        return False, "找不到 AppxManifest.xml"
    quoted = manifest.replace("'", "''")
    out, err = _powershell(
        f"try {{ Add-AppxPackage -Register '{quoted}' -ErrorAction Stop; 'OK' }} "
        "catch { 'ERR:' + $_.Exception.Message }", timeout=180
    )
    text = (out or "") + (" " + err if err else "")
    if out.startswith("OK"):
        return True, ""
    msg = text.replace("ERR:", "").strip() or "注册失败"
    if "0x80073D06" in msg or "已安装" in msg or "already installed" in msg.lower():
        return True, "该包已注册，直接启动"
    return False, msg


def launch(aumid: str) -> tuple[bool, str]:
    """通过 explorer 激活 UWP 应用。"""
    if not WINDOWS:
        return False, "仅支持 Windows"
    if not aumid:
        return False, "缺少 AUMID"
    try:
        subprocess.Popen(
            ["explorer.exe", f"shell:AppsFolder\\{aumid}"],
            creationflags=CREATE_NO_WINDOW,
        )
        return True, ""
    except OSError as e:
        return False, f"启动失败：{e}"


CONFLICT_PREFIX = "CONFLICT::"


def check_conflict(info: dict) -> dict:
    """同包名已在别处安装（通常是商店版）时返回那个包，否则空。"""
    name = (info or {}).get("name") or ""
    if not (WINDOWS and name):
        return {}
    pkg = query_package(name)
    if not pkg:
        return {}
    loc = (pkg.get("InstallLocation") or "").rstrip("\\/")
    here = os.path.normcase(os.path.abspath((info or {}).get("path") or ""))
    if loc and (os.path.normcase(os.path.abspath(loc)) == here
                or os.path.normcase(os.path.abspath(loc)).startswith(here)):
        return {}
    return pkg


def launch_dir(path: str, log=None, force: bool = False,
               offline: bool = False,
               inject_dlls: list[str] | None = None,
               isolate: bool | None = None,
               progress=None) -> tuple[bool, str]:
    """按实例目录启动：注册（如需）→ 查真实 PFN → 激活。

    offline=True 时是「离线启动」：不登录 Xbox 账号，也不走在线许可校验，
    直接用本机已有档案启动（GDK 版就是起 exe，UWP 版就是激活应用）。
    inject_dlls 给了就等游戏进程起来后后台注入这些 DLL（BedrockBoot 式 DLL 模组）。
    isolate=True/False 时先摆好存档目录：True=每个实例一套独立存档（版本隔离），
    False=用启动器共享目录；None=不动（老行为）。
    progress(pct, text)：给启动进度条用的阶段回调（0–70，等窗口留给界面）。
    """
    log = log or (lambda *_: None)
    progress = progress or (lambda *_: None)
    progress(8, "正在检查实例目录…")
    if offline:
        log("离线启动：不登录 Xbox 账号、不走在线许可校验，直接用本机档案启动（不改变游戏许可状态）")
    # 游戏自己按「存档目录所在卷」的剩余空间判断要不要弹「存储空间即将不足」，
    # 这里顺手把读数写进日志，出问题时一眼能看出是哪个卷吃紧。
    try:
        for s in data_spots():
            log("存档卷 " + s["where"] + "\\" + s["name"] + "：剩余 " +
                fmt_size(s["free"]) + ("（已外置到 " + s["target"] + "）" if s["external"] else ""))
    except OSError:
        pass
    dlls = [d for d in (inject_dlls or []) if d]
    before = inject_mod.game_pids() if dlls else set()
    info = inspect_dir(path)
    if not info["ok"]:
        return False, info.get("reason") or "目录不可用"
    progress(22, "正在部署存档目录…")
    if isolate is not None:
        if info["kind"] == "appx":
            log("UWP 实例不支持版本隔离（BedrockBoot 同样限制），这次按共享存档启动")
        else:
            ok, msg = prepare_data(path, bool(isolate), log)
            if not ok:
                return False, msg
            log(msg)
    conflict = check_conflict(info) if info["kind"] == "appx" else {}
    if conflict and not force:
        return False, (f"{CONFLICT_PREFIX}系统里已经装了同一个包：{conflict.get('Name')} "
                       f"{conflict.get('Version')}（{conflict.get('InstallLocation')}）。\n"
                       "注册这个实例会顶掉它（UWP 不允许同一包身份并存）。")
    progress(40, "正在准备启动方式（包身份 / 便携）…")

    if info["kind"] in ("exe", "gdk"):
        log(f"{'离线启动 ' if offline else ''}以 GDK / 便携方式启动：{info['exe']}")
        if dlls:
            progress(55, f"正在注入 DLL（{len(dlls)} 个）…")
            ok, msg = inject_mod.launch_preload(info["exe"], os.path.dirname(info["exe"]),
                                                dlls, log=log)
            if not ok:
                return False, msg
            progress(70, "游戏已唤起，等待窗口…")
            return True, msg
        progress(58, "正在唤起游戏…")
        if info["kind"] == "gdk" and info.get("manifest") and not offline:
            # 有包身份，游戏才会把 Xbox 授权、成就、联机当成「这个实例」的；
            # 注册失败（比如系统里已装商店版占着同一个包名）就退回直接跑 exe
            ok, msg = register_dir(info["manifest"])
            if ok:
                log("包身份已注册")
                pkg = query_package(info.get("package_name") or "")
                family = pkg.get("PackageFamilyName") or info.get("family") or ""
                app_id = (info.get("aumid") or "!Game").split("!")[-1]
                aumid = f"{family}!{app_id}" if family else ""
                if aumid:
                    launched, why = launch(aumid)
                    if launched:
                        log(f"已唤起 {aumid}")
                        progress(70, "游戏已唤起，等待窗口…")
                        return True, ""
                    log(f"唤起失败：{why}，改为直接跑 exe")
            else:
                log(f"包身份注册没成（{msg}），直接跑 exe")
        try:
            subprocess.Popen([info["exe"]], cwd=os.path.dirname(info["exe"]),
                             creationflags=CREATE_NO_WINDOW)
        except OSError as e:
            return False, f"启动失败：{e}"
        progress(70, "游戏已唤起，等待窗口…")
        return True, ""

    if info["kind"] != "appx":
        return False, "这个目录不是可启动的基岩版实例"

    progress(45, "正在注册包身份…")
    log(f"注册实例：{info['manifest']}")
    ok, msg = register_dir(info["manifest"])
    if not ok:
        hint = "" if dev_mode_enabled() else "（可能需要在 Windows 设置里打开“开发人员模式”）"
        return False, f"{msg}{hint}"
    if msg:
        log(msg)

    pkg = query_package(info.get("name") or "")
    family = pkg.get("PackageFamilyName") or info.get("family") or ""
    app_id = (info.get("aumid") or "!App").split("!")[-1]
    aumid = f"{family}!{app_id}" if family else info.get("aumid", "")
    log(f"包族名：{family or '（未知）'}")
    progress(58, "正在唤起游戏…")
    ok, msg = launch(aumid)
    if ok:
        log(f"已唤起 {aumid}")
        if dlls:
            progress(62, f"正在注入 DLL（{len(dlls)} 个）…")
            inject_mod.start_worker(dlls, log=log, before=before)
        progress(70, "游戏已唤起，等待窗口…")
    return ok, msg


def data_dir(family: str) -> str:
    """实例的存档/资源目录（com.mojang）。"""
    if not family:
        return ""
    local = os.environ.get("LOCALAPPDATA") or ""
    if not local:
        return ""
    return os.path.join(local, "Packages", family, "LocalState", "games", "com.mojang")


def comj_dir(instance_dir: str = "", family: str = "") -> str:
    """在实例目录 / 包族名 / 常见位置里找 com.mojang（存档、资源包所在处）。

    只做浅层探测，不扫全盘；找不到返回空串。
    """
    cands: list[str] = []

    def add(p: str) -> None:
        if p and p not in cands:
            cands.append(p)

    if instance_dir:
        p = os.path.abspath(os.path.expanduser(instance_dir.strip().strip('"')))
        for sub in ("games/com.mojang", "data/games/com.mojang", "com.mojang",
                    "LocalState/games/com.mojang", "Minecraft/games/com.mojang"):
            add(os.path.join(p, sub))
        # 有些实例把数据放在 data/ 或 users/ 下：浅层找 minecraftWorlds 的父目录
        for base in (p, os.path.join(p, "data"), os.path.join(p, "users")):
            if not os.path.isdir(base):
                continue
            try:
                for name in os.listdir(base)[:40]:
                    sub = os.path.join(base, name)
                    if os.path.isdir(os.path.join(sub, "minecraftWorlds")):
                        add(sub)
                        break
            except OSError:
                pass
        if os.path.isdir(os.path.join(p, "minecraftWorlds")):
            add(p)

    if family:
        local = os.environ.get("LOCALAPPDATA") or ""
        if local:
            add(os.path.join(local, "Packages", family, "LocalState", "games", "com.mojang"))

    appdata = os.environ.get("APPDATA") or ""
    if appdata:
        for prod in ("Minecraft Bedrock", "Minecraft Bedrock Preview"):
            add(os.path.join(appdata, prod, "Users", "Shared", "games", "com.mojang"))

    for c in cands:
        if os.path.isdir(c):
            return c
    return ""


def guess_family_from_dir(path: str) -> str:
    info = inspect_dir(path)
    family = info.get("family") or ""
    if family:
        return family
    name = info.get("name") or ""
    pkg = query_package(name) if name else {}
    return pkg.get("PackageFamilyName") or ""


def install_package(path: str) -> tuple[bool, str]:
    """用 Appx 安装本地基岩版安装包（.msixbundle / .appx / .msix）。"""
    if not WINDOWS:
        return False, "只有 Windows 能安装基岩版安装包"
    if not path or not os.path.isfile(path):
        return False, "安装包不存在"
    safe = path.replace("'", "''")
    out, err = _powershell(
        "try { Add-AppxPackage -Path '" + safe + "' -ErrorAction Stop; 'OK' } "
        "catch { 'ERR: ' + $_.Exception.Message }", timeout=600)
    text = (out or err or "").strip()
    if text.startswith("OK"):
        return True, "安装完成，稍后在「刷新」里就能看到新版本"
    return False, text[:220] or "安装失败"


# ---------------------------------------------------------------- 解包实例
# BedrockBoot 的做法：把商店包解开成一个目录，用 Add-AppxPackage -Register 注册，
# 一个目录就是一个实例，互不影响，也不会顶掉系统里的商店版（包身份改过才不冲突）。

def instances_dir(root: str) -> str:
    return os.path.join(root, "bedrock_versions")


def _safe_target(root: str, rel: str) -> str:
    target = os.path.normpath(os.path.join(root, rel))
    if not target.lower().startswith(os.path.normpath(root).lower()):
        raise ValueError("包内路径越界")
    return target


def extract_package(package: str, dest: str, progress=None,
                    cancel=None) -> tuple[bool, str]:
    """把 .appx / .msix 解到 dest，返回是否找到 AppxManifest.xml。"""
    import zipfile
    if not os.path.isfile(package):
        return False, "安装包不存在"
    os.makedirs(dest, exist_ok=True)
    try:
        with zipfile.ZipFile(package) as zf:
            items = zf.infolist()
            total = len(items) or 1
            for i, item in enumerate(items):
                if cancel is not None and cancel.is_set():
                    return False, "已取消"
                name = item.filename
                if name.endswith("/"):
                    continue
                try:
                    target = _safe_target(dest, name)
                except ValueError:
                    continue
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with zf.open(item) as src, open(target, "wb") as out:
                    while True:
                        chunk = src.read(1 << 20)
                        if not chunk:
                            break
                        out.write(chunk)
                if progress and i % 200 == 0:
                    progress(int(i * 100 / total), f"解开安装包 {i}/{total}")
    except (zipfile.BadZipFile, OSError) as e:
        return False, f"解包失败：{e}"
    manifest = os.path.join(dest, MANIFEST_NAME)
    if not os.path.isfile(manifest):
        return False, "包里没有 AppxManifest.xml，可能不是基岩版安装包"
    return True, ""


def install_instance(package: str, root: str, name: str, progress=None,
                     cancel=None) -> tuple[bool, str, dict]:
    """下载好的 appx → bedrock_versions/<name> 解包 → 注册。返回 (ok, msg, 实例信息)。"""
    dest = os.path.join(instances_dir(root), name)
    ok, msg = extract_package(package, dest, progress=progress, cancel=cancel)
    if not ok:
        return False, msg, {}
    info = inspect_dir(dest)
    if not info.get("ok") or info.get("kind") != "appx":
        return False, info.get("reason") or "解出来的目录不是有效的基岩版实例", {}
    ok, msg = register_dir(info["manifest"])
    if not ok:
        hint = "" if dev_mode_enabled() else "（需要打开 Windows 的“开发人员模式”）"
        return False, f"{msg}{hint}", info
    return True, f"实例已就绪：{dest}", info


def list_instances(root: str, limit: int = 20) -> list[dict]:
    """列 <root>/bedrock_versions 下的实例目录（按版本倒序）。"""
    base = instances_dir(root)
    if not os.path.isdir(base):
        return []
    found: list[dict] = []
    try:
        names = os.listdir(base)
    except OSError:
        return []
    for name in names:
        path = os.path.join(base, name)
        if not os.path.isdir(path):
            continue
        info = inspect_dir(path)
        if info.get("ok"):
            info["instance"] = name
            found.append(info)
    found.sort(key=lambda i: i.get("version") or "", reverse=True)
    return found[:limit]


def open_store_page() -> str:
    """打开商店的 Minecraft 页面。返回实际方式：store / web / ""（打不开）。

    旧链接用的是 9NBLGGH4R315，这个产品页早就下架了（apps.microsoft.com 返回 410），
    商店客户端会弹「你搜索的内容不在此处…」——那不是启动器的问题，是链接失效。
    现在改指向真正的 Minecraft 页面 9NBLGGH537BL，并且先用 https 打开，
    商店客户端抽风/区域不支持时也能在浏览器里直接看。
    """
    if not WINDOWS:
        return ""
    uri = "ms-windows-store://pdp/?productid=" + STORE_PRODUCT_ID
    url = "https://apps.microsoft.com/detail/" + STORE_PRODUCT_ID
    try:
        os.startfile(uri)  # type: ignore[attr-defined]
        return "store"
    except (OSError, AttributeError):
        pass
    try:
        subprocess.Popen(["cmd", "/c", "start", "", uri],
                         creationflags=CREATE_NO_WINDOW)
        return "store"
    except OSError:
        pass
    try:
        import webbrowser

        if webbrowser.open(url):
            return "web"
    except Exception:  # noqa: BLE001
        pass
    return ""


def open_path(path: str) -> None:
    if not path:
        return
    try:
        if WINDOWS:
            os.startfile(path)  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", path], creationflags=CREATE_NO_WINDOW)
    except (OSError, AttributeError):
        pass


def system_summary() -> str:
    if not WINDOWS:
        return "非 Windows 系统，不支持基岩版启动"
    return "Windows 基岩版（UWP / GDK）"


def guess_instances(limit: int = 12) -> list[dict]:
    """在常见位置找解包的基岩版实例目录（只读，不发散全盘扫描）。"""
    roots: list[str] = []
    home = os.path.expanduser("~")
    appdata = os.environ.get("APPDATA") or ""
    local = os.environ.get("LOCALAPPDATA") or ""
    prog = os.environ.get("ProgramFiles") or ""

    for base in (home, os.path.join(home, "Desktop"), os.path.join(home, "Documents"),
                 appdata, local, prog, os.path.dirname(os.path.dirname(os.path.abspath(__file__)))):
        if not base or not os.path.isdir(base):
            continue
        for name in ("BedrockBoot", "Minecraft", "MinecraftBedrock", "Bedrock",
                     "instances", "Instances", "MC", ".minecraft"):
            cand = os.path.join(base, name)
            if cand not in roots:
                roots.append(cand)
    if os.path.isdir(r"C:\XboxGames"):
        roots.append(r"C:\XboxGames")

    found: list[dict] = []
    seen: set[str] = set()
    for root in roots:
        if not os.path.isdir(root):
            continue
        try:
            names = os.listdir(root)[:80]
        except OSError:
            continue
        for name in names:
            cand = os.path.join(root, name)
            if not os.path.isdir(cand) or cand in seen:
                continue
            seen.add(cand)
            info = inspect_dir(cand)
            if info["ok"]:
                found.append(info)
                if len(found) >= limit:
                    return found
        info = inspect_dir(root)
        if info["ok"] and root not in seen:
            found.append(info)
    return found


# ---------------------------------------------------------------- 商店版本目录
# 基岩版没有公开的版本清单接口，这里按 BedrockBoot 的做法接版本库（mcappx 数据，
# 覆盖 667 个历史版本，字段含 Type/BuildType/Date/Variations）再回商店取安装包。

CATALOG_URLS = (
    "https://data.mcappx.com/v2/bedrock.json",
    "https://api.chlna6666.com/api/v1/bedrock/mcappx",
)
CATALOG_TTL = 6 * 3600
RING_OF = {"Release": "Retail", "Preview": "RP", "Beta": "RP"}
PACKAGE_OF = {
    "Release": "Microsoft.MinecraftUWP",
    "Preview": "Microsoft.MinecraftWindowsBeta",
    "Beta": "Microsoft.MinecraftWindowsBeta",
}
PUB_ID = "8wekyb3d8bbwe"
FAMILY_OF = {k: f"{v}_{PUB_ID}" for k, v in PACKAGE_OF.items()}
STORE_API = "https://store.rg-adguard.net/api/GetFiles"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) MorningLauncher/2.0"
ARCH_ORDER = ("x64", "x86", "neutral", "arm64", "arm")


def _cache_dir(name: str = "bedrock") -> str:
    from core import paths
    d = os.path.join(paths.app_dir(), "cache", name)
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        pass
    return d


def _http(url: str, data: bytes | None = None, timeout: int = 40,
          headers: dict | None = None) -> bytes:
    import urllib.request
    hdr = {"User-Agent": UA}
    if headers:
        hdr.update(headers)
    req = urllib.request.Request(url, data=data, headers=hdr)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _ver_tuple(text: str) -> tuple:
    parts = []
    for chunk in str(text or "").replace("-", ".").split("."):
        digits = "".join(c for c in chunk if c.isdigit())
        parts.append(int(digits or 0))
    while len(parts) < 4:
        parts.append(0)
    return tuple(parts[:4])


def _norm_version(entry_key: str, ident: str) -> str:
    """mcappx 里 ID 是 1.21.11401 这种，补成 1.21.11401.0。"""
    ver = (ident or "").strip() or str(entry_key or "")
    digits = [p for p in ver.replace("-", ".").split(".") if p.isdigit()]
    while len(digits) < 4:
        digits.append("0")
    return ".".join(digits[:4])


def fetch_catalog(force: bool = False) -> list[dict]:
    """取基岩版版本目录（带磁盘缓存），返回按版本号倒序的条目列表。"""
    cache = os.path.join(_cache_dir(), "catalog.json")
    if not force and os.path.isfile(cache):
        try:
            import time
            if time.time() - os.path.getmtime(cache) < CATALOG_TTL:
                with open(cache, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if data.get("versions"):
                    return data["versions"]
        except (OSError, ValueError):
            pass

    raw = b""
    for url in CATALOG_URLS:
        try:
            raw = _http(url, timeout=45)
            if raw.strip().startswith(b"{"):
                break
        except Exception:  # noqa: BLE001
            raw = b""
    if not raw:
        if os.path.isfile(cache):
            try:
                with open(cache, "r", encoding="utf-8") as f:
                    return (json.load(f) or {}).get("versions") or []
            except (OSError, ValueError):
                pass
        return []

    try:
        doc = json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        return []
    db = (doc.get("From_mcappx.com") or doc) if isinstance(doc, dict) else {}
    if not isinstance(db, dict):
        return []

    versions: list[dict] = []
    for key, ent in db.items():
        if not isinstance(ent, dict):
            continue
        kind = ent.get("Type") or "Release"
        build = ent.get("BuildType") or "UWP"
        version = _norm_version(key, ent.get("ID") or "")
        variations = ent.get("Variations") or []
        arches: list[str] = []
        urls: dict[str, str] = {}
        updates: dict[str, str] = {}
        md5s: dict[str, str] = {}
        for var in variations:
            arch = str(var.get("Arch") or "").lower()
            if not arch:
                continue
            arches.append(arch)
            meta = [str(m) for m in (var.get("MetaData") or [])]
            direct = next((m for m in meta if m.startswith("http")), "")
            if direct:
                urls[arch] = direct
            elif meta:
                updates[arch] = meta[0]
            if var.get("MD5"):
                md5s[arch] = str(var["MD5"]).lower()
        if not arches:
            continue
        versions.append({
            "version": version, "key": str(key), "type": kind, "build": build,
            "date": str(ent.get("Date") or ""), "arches": arches,
            "urls": urls, "updates": updates, "md5": md5s,
        })

    versions.sort(key=lambda v: _ver_tuple(v["version"]), reverse=True)
    try:
        with open(cache, "w", encoding="utf-8") as f:
            json.dump({"versions": versions, "from": "mcappx"}, f)
    except OSError:
        pass
    return versions


def list_versions(kind: str = "Release", limit: int = 12, build: str = "UWP") -> list[dict]:
    """按正式版 / 预览版分组，只留能直接装成应用包的 UWP 条目。"""
    items = [v for v in fetch_catalog() if v["type"] == kind and v["build"] == build]
    return items[:limit] if limit else items


def best_arch(entry: dict) -> str:
    for arch in ARCH_ORDER:
        if arch in entry.get("arches", []):
            return arch
    return (entry.get("arches") or [""])[0]


_store_cache: dict[str, tuple[float, list[dict]]] = {}


def store_links(kind: str = "Release", force: bool = False) -> list[dict]:
    """问 store.rg-adguard.net 要这个通道当前的安装包直链（含 P1~P4 签名）。"""
    import time
    import urllib.parse
    ring = RING_OF.get(kind, "Retail")
    hit = _store_cache.get(ring)
    if hit and not force and time.time() - hit[0] < 600:
        return hit[1]

    body = urllib.parse.urlencode({
        "type": "PackageFamilyName",
        "url": FAMILY_OF.get(kind, FAMILY_OF["Release"]),
        "ring": ring, "lang": "en-US"}).encode()
    html = _http(STORE_API, data=body, timeout=45,
                 headers={"Origin": "https://store.rg-adguard.net",
                          "Referer": "https://store.rg-adguard.net/",
                          "Content-Type": "application/x-www-form-urlencoded"}).decode("utf-8", "replace")
    import re
    links = []
    for href, name in re.findall(
            r'<a href="([^"]+)"[^>]*>([^<]+\.(?:appx|appxbundle|msixbundle|msix))</a>', html):
        links.append({"name": name,
                      "url": href.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")})
    _store_cache[ring] = (time.time(), links)
    return links


def resolve_url(version: str, kind: str = "Release", arch: str = "x64") -> tuple[str, str]:
    """给定版本号，找这个版本的可下载直链；返回 (url, 实际匹配到的文件名)。

    先走 FE3（按目录里的 PackageUpdateID 问 Windows Update 要签名直链，老版本也有），
    拿不到再退回 rg-adguard 的「当前版本」清单。
    """
    family = FAMILY_OF.get(kind, FAMILY_OF["Release"])
    for ent in fetch_catalog():
        if ent["build"] != "UWP" or ent["type"] != kind or ent["version"] != version:
            continue
        upd = ent.get("updates") or {}
        uid = upd.get(arch) or next(iter(upd.values()), "")
        if not uid:
            break
        try:
            url = fe3_url(uid)
        except Exception:  # noqa: BLE001
            url = ""
        if url:
            return url, f"{PACKAGE_OF.get(kind, PACKAGE_OF['Release'])}_{version}_{arch}__{PUB_ID}.appx"
        break

    links = store_links(kind)
    want = f"{PACKAGE_OF.get(kind, PACKAGE_OF['Release'])}_{version}_"
    for a in (arch, "x64", "x86", "neutral", "arm64"):
        for link in links:
            name = link["name"]
            if name.startswith(want) and f"_{a}_" in name:
                return link["url"], name
    return "", ""


# ---------------------------------------------------------------- FE3（按 UpdateID 取直链）
# 商店页面 / rg-adguard 只给「当前版本」的安装包链接，老版本看上去像下架了。
# 其实老版本一直在 CDN 上：mcappx 目录里每一版都带着 PackageUpdateID，
# 拿它去 Windows Update 的 FE3 接口（fe3cr.delivery.mp.microsoft.com）问一次
# GetExtendedUpdateInfo2，就能拿到微软签好名的 tlu.dl.delivery 直链。
# 这就是 BedrockBoot / StoreListings 下历史 UWP 版本的做法，无需登录、无需 Key。

FE3_API = "https://fe3cr.delivery.mp.microsoft.com/ClientWebService/client.asmx"
_FE3_WU = "http://www.microsoft.com/SoftwareDistribution/Server/ClientWebService"
_FE3_UA = {"User-Agent": "Windows-Update-Agent/10.0.10011.16384 Client-Protocol/2.1",
           "Connection": "keep-alive",
           "Content-Type": "application/soap+xml; charset=utf-8"}
_FE3_SEC = (
    '<Security d3p1:mustUnderstand="1" xmlns:d3p1="http://www.w3.org/2003/05/soap-envelope"'
    ' xmlns="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd">'
    '<Timestamp xmlns="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd">'
    '<Created>%s</Created><Expires>2044-08-02T20:09:03Z</Expires></Timestamp>'
    '<WindowsUpdateTicketsToken d4p1:id="ClientMSA"'
    ' xmlns:d4p1="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd"'
    ' xmlns="http://schemas.microsoft.com/msus/2014/10/WindowsUpdateAuthorization"></WindowsUpdateTicketsToken>'
    '</Security>'
)
_FE3_CK: dict = {"data": "", "exp": "", "ts": 0.0}
_FE3_URLS: dict = {}          # update_id -> (取到的时间, url)


def _fe3_soap(action: str, body: str, secured: bool = False) -> str:
    import time
    import urllib.error
    import urllib.request
    import uuid as _uuid
    now = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
    to = FE3_API + ("/secured" if secured else "")
    xml = (
        '<Envelope xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"'
        ' xmlns:xsd="http://www.w3.org/2001/XMLSchema"'
        ' xmlns="http://www.w3.org/2003/05/soap-envelope">'
        '<Header>'
        '<Action d3p1:mustUnderstand="1" xmlns:d3p1="http://www.w3.org/2003/05/soap-envelope"'
        ' xmlns="http://www.w3.org/2005/08/addressing">%s</Action>'
        '<MessageID xmlns="http://www.w3.org/2005/08/addressing">urn:uuid:%s</MessageID>'
        '<To d3p1:mustUnderstand="1" xmlns:d3p1="http://www.w3.org/2003/05/soap-envelope"'
        ' xmlns="http://www.w3.org/2005/08/addressing">%s</To>%s'
        '</Header><Body>%s</Body></Envelope>'
    ) % (action, _uuid.uuid4(), to, _FE3_SEC % now, body)
    req = urllib.request.Request(to, data=xml.encode(), headers=_FE3_UA, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raise RuntimeError("FE3 HTTP %s" % e.code) from None


def _fe3_cookie(force: bool = False) -> tuple[str, str]:
    """FE3 的匿名会话 cookie，半小时内复用。"""
    import re as _re
    import time
    if not force and _FE3_CK["data"] and time.time() - _FE3_CK["ts"] < 1800:
        return _FE3_CK["data"], _FE3_CK["exp"]
    now = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
    body = ('<GetCookie xmlns="%s"><oldCookie><Expiration>2016-07-27T07:18:09Z</Expiration>'
            '</oldCookie><lastChange>2015-10-21T17:01:07.1472913Z</lastChange>'
            '<currentTime>%s</currentTime><protocolVersion>2.50</protocolVersion></GetCookie>'
            % (_FE3_WU, now))
    raw = _fe3_soap(_FE3_WU + "/GetCookie", body)
    data = _re.search(r"<EncryptedData>([^<]+)</EncryptedData>", raw)
    if not data:
        raise RuntimeError("FE3 没给 cookie")
    exp = _re.search(r"<Expiration>([^<]+)</Expiration>", raw)
    _FE3_CK.update({"data": data.group(1), "exp": exp.group(1) if exp else "", "ts": time.time()})
    return _FE3_CK["data"], _FE3_CK["exp"]


def _fe3_pick_appx(xml: str) -> str:
    """从 GetExtendedUpdateInfo2 的返回里挑出安装包（别拿 BlockMap）的直链。"""
    import html as _html
    import re as _re
    want = set()
    for blk in _re.findall(r"<File>([\s\S]*?)</File>", xml):
        name = _re.search(r"<FileName>([^<]+)</FileName>", blk)
        dig = _re.search(r"<Digest>([^<]+)</Digest>", blk)
        pat = _re.search(r"<PatchingType>([^<]+)</PatchingType>", blk)
        if not (name and dig):
            continue
        n = _html.unescape(name.group(1)).lower()
        if pat and pat.group(1) == "DynamicMetadata":
            continue
        if n.endswith((".appx", ".msix", ".appxbundle", ".msixbundle")):
            want.add(dig.group(1))
    fallback = ""
    for blk in _re.findall(r"<FileLocation>([\s\S]*?)</FileLocation>", xml):
        dig = _re.search(r"<FileDigest>([^<]+)</FileDigest>", blk)
        url = _re.search(r"<Url>([^<]+)</Url>", blk)
        if not url:
            continue
        u = _html.unescape(url.group(1).strip())
        if dig and dig.group(1) in want:
            return u
        if "tlu.dl.delivery.mp.microsoft.com" in u:
            # tlu 是微软签过名的包本体（886MB 那种）；不带 tlu 的 dl.delivery
            # 往往只有 1MB，是 BlockMap，拿它装必然失败
            return u
        if not fallback and "delivery.mp.microsoft.com" in u:
            fallback = u
    return fallback


def fe3_url(update_id: str, revision: int = 1) -> str:
    """按 PackageUpdateID 取某一版 UWP 安装包的签名直链（结果缓存 25 分钟）。"""
    import time
    hit = _FE3_URLS.get(update_id)
    if hit and time.time() - hit[0] < 1500:
        return hit[1]
    ck, exp = _fe3_cookie()
    for rev in range(revision, revision + 4):
        body = (
            '<GetExtendedUpdateInfo2 xmlns="%s">'
            '<cookie><Expiration>%s</Expiration><EncryptedData>%s</EncryptedData></cookie>'
            '<updateIDs><UpdateIdentity><UpdateID>%s</UpdateID>'
            '<RevisionNumber>%d</RevisionNumber></UpdateIdentity></updateIDs>'
            '<infoTypes><XmlUpdateFragmentType>FileUrl</XmlUpdateFragmentType>'
            '<XmlUpdateFragmentType>FileDecryption</XmlUpdateFragmentType></infoTypes>'
            '<deviceAttributes>App=WU_STORE;OSSkuId=48;FlightRing=Retail;OSArchitecture=AMD64;'
            'OSVersion=10.0.22621.1;DeviceFamily=Windows.Desktop;</deviceAttributes>'
            '</GetExtendedUpdateInfo2>'
        ) % (_FE3_WU, exp, ck, update_id, rev)
        try:
            xml = _fe3_soap(
                "http://www.microsoft.com/SoftwareDistribution/Server/ClientWebService/GetExtendedUpdateInfo2",
                body, secured=True)
        except RuntimeError:
            ck, exp = _fe3_cookie(force=True)
            continue
        url = _fe3_pick_appx(xml)
        if url:
            _FE3_URLS[update_id] = (time.time(), url)
            return url
    return ""



_packages_root = ""


def set_packages_root(path: str) -> None:
    """安装包统一放 <启动器目录>/packages（启动时由界面建好）。"""
    global _packages_root
    _packages_root = (path or "").strip()


def packages_dir() -> str:
    from core import paths
    d = _packages_root or os.path.join(paths.app_dir(), "cache", "bedrock")
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        pass
    return d


def package_path(version: str, kind: str = "Release", arch: str = "x64",
                 ext: str = "appx") -> str:
    family = FAMILY_OF.get(kind, FAMILY_OF["Release"])
    return os.path.join(packages_dir(), f"{family}_{version}_{arch}.{ext}")


def download_appx(url: str, dest: str, progress=None, cancel=None,
                  check_zip: bool = True, expect_md5: str = "") -> tuple[bool, str]:
    """流式下载商店安装包，断线用 Range 续传。

    check_zip=True 时校验 appx 的 ZIP 头（PK）；GDK 的 .msixvc 不是 ZIP，走 md5 校验。
    """
    import urllib.request
    if not url:
        return False, "没有可用的下载直链"
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    part = dest + ".part"
    total = 0
    done = os.path.getsize(part) if os.path.isfile(part) else 0
    tries = 0
    while tries < 4:
        tries += 1
        try:
            hdr = {"User-Agent": UA}
            if done:
                hdr["Range"] = f"bytes={done}-"
            req = urllib.request.Request(url, headers=hdr)
            with urllib.request.urlopen(req, timeout=90) as resp:
                if done and resp.status != 206:
                    done = 0            # 服务器不支持续传，从头来
                total = int(resp.headers.get("Content-Length") or 0)
                if resp.status == 206:
                    rng = resp.headers.get("Content-Range") or ""
                    if "/" in rng:
                        total = int(rng.rsplit("/", 1)[-1] or 0)
                elif done:
                    total = total
                mode = "ab" if done else "wb"
                with open(part, mode) as f:
                    while True:
                        if cancel is not None and cancel.is_set():
                            raise RuntimeError("已取消")
                        chunk = resp.read(1 << 20)
                        if not chunk:
                            break
                        f.write(chunk)
                        done += len(chunk)
                        if progress:
                            pct = int(done * 100 / total) if total else 0
                            progress(pct, f"下载安装包 {done // (1 << 20)}MB"
                                           + (f" / {total // (1 << 20)}MB" if total else ""))
            if total and done >= total:
                break
            if not total and done:
                break
        except Exception as e:  # noqa: BLE001
            if cancel is not None and cancel.is_set():
                try:
                    os.remove(part)
                except OSError:
                    pass
                return False, "下载已取消"
            done = os.path.getsize(part) if os.path.isfile(part) else 0
            if tries >= 4:
                try:
                    os.remove(part)
                except OSError:
                    pass
                return False, f"下载失败：{e}"

    if not os.path.isfile(part):
        return False, "下载失败：没有落地文件"
    size = os.path.getsize(part)
    if size < (1 << 20) * 4:
        try:
            os.remove(part)
        except OSError:
            pass
        return False, f"安装包只有 {size // 1024}KB，肯定不完整（商店接口可能没给签名）"
    try:
        with open(part, "rb") as f:
            magic = f.read(4)
    except OSError as e:
        return False, f"读不到安装包：{e}"
    if check_zip and magic[:2] != b"PK":
        try:
            os.remove(part)
        except OSError:
            pass
        return False, "下载到的不是 appx（文件头不是 ZIP），换通道重试"
    if total and size < total - 1024 * 1024:
        return False, f"下载大小不对（{size // (1 << 20)}MB / 应为 {total // (1 << 20)}MB）"
    if expect_md5:
        import hashlib
        h = hashlib.md5()
        try:
            with open(part, "rb") as f:
                while True:
                    if cancel is not None and cancel.is_set():
                        return False, "下载已取消"
                    chunk = f.read(4 << 20)
                    if not chunk:
                        break
                    h.update(chunk)
        except OSError as e:
            return False, f"校验失败：{e}"
        if h.hexdigest().lower() != expect_md5.lower():
            try:
                os.remove(part)
            except OSError:
                pass
            return False, "安装包校验和不匹配（下载损坏），已删除重试"
    try:
        os.replace(part, dest)
    except OSError as e:
        return False, f"落盘失败：{e}"
    return True, f"下载完成（{size // (1 << 20)}MB）"


def install_url(url: str, version: str, kind: str = "Release", arch: str = "x64",
                progress=None, cancel=None) -> tuple[bool, str]:
    """下载 + 安装一条龙，供 UI 后台线程直接调用。"""
    dest = package_path(version, kind, arch)
    if os.path.isfile(dest) and os.path.getsize(dest) > 0:
        ok, msg = True, "用缓存里的安装包"
    else:
        ok, msg = download_appx(url, dest, progress=progress, cancel=cancel)
    if not ok:
        return False, msg
    return install_package(dest)


def available(limit: int = 0) -> dict:
    """给界面用的 UWP 清单：正式版 / 预览版全量（直链等点「下载并安装」时再用 FE3 现取）。

    limit=0 表示不截断；以前是每个版本都先探一次直链，慢到只能取 8 条。
    """
    out: dict[str, list[dict]] = {"Release": [], "Preview": []}
    try:
        for kind in out:
            for v in list_versions(kind, limit):
                out[kind].append({**v, "arch": best_arch(v), "url": "", "file": ""})
    except Exception:  # noqa: BLE001
        return {"Release": [], "Preview": []}
    return out

# ---------------------------------------------------------------- GDK（.msixvc）
# 与 BedrockBoot 相同做法：官方 .msixvc 包 + BedrockLauncher.Core 的 GdkDecode 解包，
# 解完就是可以直接运行 Minecraft.Windows.exe 的实例目录（不注册 Appx）。

GDK_HOSTS = ("assets2.xboxlive.cn", "assets1.xboxlive.com",
             "assets2.xboxlive.com", "d1.xboxlive.com", "xvcf2.xboxlive.com")
_gdk_host_cache: dict = {}


_PWSH_CACHE: dict = {}


def pwsh7_path() -> str | None:
    """找一个 PowerShell 7+。

    解包要用 BedrockLauncher.Core.dll（.NET 8 程序集）+ WinRT 投影，
    Windows 自带的 PowerShell 5.1 加载不了，只会报个莫名的 TypeNotFound。
    """
    if "path" in _PWSH_CACHE:
        return _PWSH_CACHE["path"]
    from shutil import which
    cands = [which("pwsh"), which("pwsh.exe"),
             os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"),
                          "PowerShell", "7", "pwsh.exe"),
             os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                          "PowerShell", "7", "pwsh.exe"),
             os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"),
                          "PowerShell", "7-preview", "pwsh.exe"),
             os.path.join(os.environ.get("LOCALAPPDATA", ""),
                          "Microsoft", "WindowsApps", "pwsh.exe")]
    found = None
    for c in cands:
        if not c or not os.path.isfile(c):
            continue
        try:
            r = subprocess.run([c, "-NoProfile", "-NonInteractive", "-Command",
                                "$PSVersionTable.PSVersion.Major"],
                               capture_output=True, timeout=20,
                               creationflags=CREATE_NO_WINDOW)
            if int((r.stdout or b"").decode("utf-8", "replace").strip() or 0) >= 7:
                found = c
                break
        except (OSError, subprocess.SubprocessError, ValueError):
            continue
    _PWSH_CACHE["path"] = found
    return found


def _pwsh_exe() -> str:
    """只要 PowerShell 7+；没有就返回空串，由调用方给出明确提示。"""
    return pwsh7_path() or ""


def _curl(args: list[str], timeout: int = 30) -> tuple[int, str]:
    """跑 curl.exe（走系统 schannel），返回 (返回码, 输出文本)。"""
    exe = which_curl()
    if not exe:
        return -1, ""
    try:
        r = subprocess.run([exe] + args, capture_output=True, timeout=timeout,
                           creationflags=CREATE_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return -1, ""
    out = (r.stdout or b"").decode("utf-8", "replace") + \
        (r.stderr or b"").decode("utf-8", "replace")
    return r.returncode, out.strip()


def which_curl() -> str:
    from shutil import which
    return which("curl.exe") or which("curl") or ""


def gdk_probe(url: str, timeout: int = 8) -> bool:
    """用 curl 打一个 1 字节 Range 请求：206/200 说明这台 CDN 能用这个路径。

    注意官方目录给的是 http 直链，https 在部分主机上会 TLS 握手失败，
    所以这里保持链接原本的协议，不要自己改成 https。
    """
    if url in _gdk_host_cache:
        return _gdk_host_cache[url]
    code, out = _curl(["-sS", "-o", os.devnull, "-w", "%{http_code}",
                       "-r", "0-0", "--max-time", str(timeout), url], timeout + 6)
    ok = code == 0 and out[:1] in ("2",)
    _gdk_host_cache[url] = ok
    return ok


def gdk_url(entry: dict, arch: str = "x64") -> str:
    """GDK 直链；官方给的主机常常 403，按实测可用顺序换 CDN（保持原协议）。"""
    urls = entry.get("urls") or {}
    raw = urls.get(arch) or next(iter(urls.values()), "")
    if not raw:
        return ""
    parts = urllib.parse.urlsplit(raw)
    path_and_query = parts.path + (("?" + parts.query) if parts.query else "")
    host = parts.hostname or ""
    scheme = parts.scheme or "http"
    first = urllib.parse.urlunsplit((scheme, host, parts.path, parts.query, ""))
    if gdk_probe(first):
        return first
    for h in GDK_HOSTS:
        if h == host:
            continue
        cand = urllib.parse.urlunsplit((scheme, h, parts.path, parts.query, ""))
        if gdk_probe(cand):
            return cand
    return first


def curl_size(url: str) -> int:
    """HEAD 拿包体大小，拿不到返回 0。"""
    code, out = _curl(["-sS", "-I", "-L", "--max-time", "20", url], 30)
    if code != 0:
        return 0
    for line in out.splitlines():
        low = line.lower()
        if low.startswith("content-length:"):
            try:
                return int(line.split(":", 1)[1].strip())
            except ValueError:
                continue
    return 0


def http_download(url: str, dest: str, progress=None, cancel=None,
                  expect_md5: str = "", total: int = 0,
                  tries: int = 3) -> tuple[bool, str]:
    """官方 CDN 直链是 http（https 在部分主机会 TLS 握手失败），这里用 urllib 流式下载。

    半截文件用 Range 续传；下完按 md5 校验，坏包直接删掉重来。
    """
    try:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
    except OSError:
        pass
    if not total:
        total = curl_size(url)
    t0 = time.time()
    for attempt in range(tries):
        have = os.path.getsize(dest) if os.path.isfile(dest) else 0
        if total and have >= total - 1024:
            break
        hdr = {"User-Agent": UA}
        if have:
            hdr["Range"] = f"bytes={have}-"
        try:
            req = urllib.request.Request(url, headers=hdr)
            with urllib.request.urlopen(req, timeout=30) as resp:
                mode = "ab" if have and resp.status == 206 else "wb"
                if mode == "wb":
                    have = 0
                got = have
                with open(dest, mode) as f:
                    while True:
                        if cancel is not None and cancel.is_set():
                            return False, "下载已取消"
                        chunk = resp.read(1 << 20)
                        if not chunk:
                            break
                        f.write(chunk)
                        got += len(chunk)
                        if progress and total:
                            speed = (got - have) / max(time.time() - t0, 0.1)
                            progress(got, total,
                                     f"正在下载 {got // (1 << 20)} / {total // (1 << 20)} MB"
                                     f"（{speed / (1 << 20):.1f} MB/s）")
        except Exception as e:  # noqa: BLE001
            log(f"下载中断（第 {attempt + 1} 次）：{e}")
            if attempt == tries - 1:
                return False, f"下载失败：{e}"
            time.sleep(3)
            continue
        size = os.path.getsize(dest) if os.path.isfile(dest) else 0
        if total and size < total - 1024 * 1024:
            log(f"还没下完（{size} / {total}），继续续传")
            continue
        break
    size = os.path.getsize(dest) if os.path.isfile(dest) else 0
    if total and size < total - 1024 * 1024:
        return False, f"下载不完整（{size // (1 << 20)}MB / 应为 {total // (1 << 20)}MB）"
    if expect_md5:
        if progress:
            progress(size, size, "正在校验安装包…")
        h = hashlib.md5()
        with open(dest, "rb") as f:
            while True:
                if cancel is not None and cancel.is_set():
                    return False, "下载已取消"
                chunk = f.read(8 << 20)
                if not chunk:
                    break
                h.update(chunk)
        if h.hexdigest().lower() != expect_md5.lower():
            try:
                os.remove(dest)
            except OSError:
                pass
            return False, "安装包校验失败（md5 不符），已删除，请重试"
    return True, ""

def script_path() -> str:
    from core import paths
    return os.path.join(paths.app_dir(), "vendor", "gdk_extract.ps1")


def gdk_ready() -> bool:
    """GDK 解码依赖随包的 .NET 库 + pwsh，两者缺一不可。"""
    from core import paths
    vendor = os.path.join(paths.app_dir(), "vendor")
    for name in ("BedrockLauncher.Core.dll", "Microsoft.Windows.SDK.NET.dll",
                 "WinRT.Runtime.dll", "gdk_extract.ps1"):
        if not os.path.isfile(os.path.join(vendor, name)):
            return False
    return True


def _merge_into(src: str, dest: str, keep: tuple[str, ...] = (), log=None) -> None:
    """把 src 里的东西搬进 dest；keep 里的名字如果 dest 已有就留着不覆盖。"""
    log = log or (lambda *_: None)
    os.makedirs(dest, exist_ok=True)
    for name in os.listdir(src):
        s = os.path.join(src, name)
        d = os.path.join(dest, name)
        if name in keep and os.path.exists(d):
            log("保留 " + d)
            continue
        if os.path.isdir(s):
            if os.path.isdir(d):
                shutil.rmtree(d, ignore_errors=True)
            elif os.path.exists(d):
                os.remove(d)
            shutil.move(s, d)
        else:
            if os.path.exists(d):
                os.remove(d)
            shutil.move(s, d)


def extract_gdk(package: str, dest: str, kind: str = "Release",
                progress=None, cancel=None) -> tuple[bool, str]:
    """调 pwsh + BedrockLauncher.Core 解 .msixvc，产出可运行的实例目录。

    先解到临时目录，成功后才替换到 dest；失败不会动已有实例。
    已有可运行实例时保留 config（存档 / 版本隔离数据）和 preload（DLL 模组）。
    """
    if not gdk_ready():
        return False, "缺少 GDK 解码组件（vendor/BedrockLauncher.Core.dll 等）"
    script = script_path()
    if not os.path.isfile(script):
        return False, "缺少解包脚本 vendor/gdk_extract.ps1"
    exe = _pwsh_exe()
    if not exe:
        return False, ("没有找到 PowerShell 7（解包依赖 .NET 8 组件，5.1 跑不了）。"
                       "装一下：winget install Microsoft.PowerShell")
    stage = dest + ".staging-" + time.strftime("%Y%m%d%H%M%S")
    try:
        os.makedirs(stage, exist_ok=True)
    except OSError as e:
        return False, f"建临时目录失败：{e}"
    cmd = [exe, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
           "-File", script, "-Package", package, "-Dest", stage, "-Channel", kind]
    log("解包 GDK：" + " ".join(cmd))
    t0 = time.time()
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, encoding="utf-8", errors="replace",
                                creationflags=CREATE_NO_WINDOW)
    except OSError as e:
        return False, f"调用 pwsh 失败：{e}"
    while True:
        if cancel is not None and cancel.is_set():
            try:
                proc.kill()
            except OSError:
                pass
            shutil.rmtree(stage, ignore_errors=True)
            return False, "已取消解包"
        try:
            out, err = proc.communicate(timeout=2)
            break
        except subprocess.TimeoutExpired:
            if progress:
                progress(0, 0, f"正在解包 GDK 包… 已用 {int(time.time() - t0)} 秒")
            continue
    if proc.returncode != 0 or "OK" not in (out or ""):
        lines = [l.strip() for l in ((err or "") + "\n" + (out or "")).splitlines() if l.strip()]
        hint = ""
        for l in lines:
            if "Exception" in l or "缺少" in l or "异常" in l:
                hint = l
                break
        if not hint:
            hint = lines[-1] if lines else f"退出码 {proc.returncode}"
        shutil.rmtree(stage, ignore_errors=True)
        return False, f"GDK 解包失败：{hint}"
    if not os.path.isfile(os.path.join(stage, "Minecraft.Windows.exe")):
        shutil.rmtree(stage, ignore_errors=True)
        return False, "解包完成但没找到 Minecraft.Windows.exe"
    try:
        with open(os.path.join(stage, GDK_MARKER), "w", encoding="utf-8") as f:
            f.write(kind)
    except OSError:
        pass
    if os.path.isfile(os.path.join(dest, "Minecraft.Windows.exe")):
        log("已有同版本实例：保留 config（存档）与 preload（DLL 模组），其余替换")
        _merge_into(stage, dest, keep=("config", "preload"), log=log)
        shutil.rmtree(stage, ignore_errors=True)
    else:
        if os.path.isdir(dest):
            try:
                os.rmdir(dest)  # 空目录直接删
            except OSError:
                bak = dest + ".old-" + time.strftime("%Y%m%d%H%M%S")
                os.rename(dest, bak)
                log("原目录已改名留在 " + bak)
        shutil.move(stage, dest)
    log(f"GDK 解包完成：{dest}（{int(time.time() - t0)} 秒）")
    return True, f"已解包到 {os.path.basename(dest)}"


def gdk_available(limit: int = 4) -> dict:
    """GDK 正式版 / 预览版各取前几条（直链等安装时再探）。"""
    out = {"Release": [], "Preview": []}
    try:
        data = fetch_catalog()
    except Exception:  # noqa: BLE001
        return out
    for kind in ("Release", "Preview"):
        items = [v for v in data if v.get("build") == "GDK" and v.get("type") == kind]
        for v in items[:limit]:
            try:
                out[kind].append({**v, "arch": best_arch(v), "url": "", "file": None})
            except Exception:  # noqa: BLE001
                continue
    return out


def versions_root(root: str = "") -> str:
    """基岩实例根（未传时读配置，再退回程序目录下的 .minecraft）。"""
    from core import paths
    from core import config as configmod
    if root:
        return root
    d = ""
    try:
        cfg = configmod.Config(os.environ.get("MCL_CONFIG") or None)
        d = str(cfg.get("bedrock_versions_dir") or "").strip()
    except Exception:  # noqa: BLE001
        d = ""
    if d:
        return os.path.dirname(os.path.abspath(d))
    return os.path.join(paths.app_dir(), ".minecraft")


def install_gdk(entry: dict, kind: str = "Release", progress=None,
                cancel=None, root: str = "") -> tuple[bool, str, dict]:
    """下载 → md5 校验 → 解包 → 实例目录（BedrockBoot 的 GDK 流程）。"""
    from core import paths
    ver = entry.get("version") or ""
    if not ver:
        return False, "版本号缺失", {}
    if not gdk_ready():
        return False, "缺少 GDK 解码组件，无法安装 GDK 版本", {}
    arch = entry.get("arch") or best_arch(entry)
    dest_pkg = package_path(ver, kind, arch, ext="msixvc")
    raw_md5 = entry.get("md5")
    if isinstance(raw_md5, dict):
        raw_md5 = raw_md5.get(arch) or next(iter(raw_md5.values()), "")
    md5 = str(raw_md5 or "").lower()
    url = entry.get("url") or gdk_url(entry, arch)
    total = curl_size(url) if url else 0
    have = os.path.getsize(dest_pkg) if os.path.isfile(dest_pkg) else 0
    # 下完的包才校验 md5；半截包留着续传，别把 1.8GB 白扔了
    size_ok = bool(have) and (not total or have >= total - 1024 * 1024)
    if size_ok and md5:
        if progress:
            progress(0, 0, "检查已经下好的安装包…")
        h = hashlib.md5()
        with open(dest_pkg, "rb") as f:
            while True:
                if cancel is not None and cancel.is_set():
                    return False, "已取消", {}
                chunk = f.read(8 << 20)
                if not chunk:
                    break
                h.update(chunk)
        if h.hexdigest().lower() != md5:
            log("已有安装包 md5 不符，重新下载")
            try:
                os.remove(dest_pkg)
            except OSError:
                pass
            size_ok = False
    if not size_ok:
        if not url:
            return False, "这个版本没有可用直链", {}
        log(f"下载 GDK {ver}：{url}")
        ok, msg = http_download(url, dest_pkg, progress=progress, cancel=cancel,
                                expect_md5=md5, total=total)
        if not ok:
            return False, msg, {}
    inst_dir = os.path.join(instances_dir(versions_root(root)), ver)
    ok, msg = extract_gdk(dest_pkg, inst_dir, kind, progress=progress, cancel=cancel)
    if not ok:
        return False, msg, {}
    info = inspect_dir(inst_dir)
    info["path"] = inst_dir
    info["kind"] = "gdk"
    return True, f"GDK {ver} 安装完成", info


# ---------------------------------------------------------------- 存储空间
# 基岩版把存档/世界写在 %APPDATA%\Minecraft Bedrock*，临时缓存在
# %LOCALAPPDATA%\Temp\Minecraft Bedrock\minecraftpe。这两处都在 C 盘，
# 游戏自己查的是「存档目录所在卷」的剩余空间，C 盘一紧它就弹
# 「您的存储空间即将不足」。启动器把这两处搬到自己目录，再用目录联接
# （junction）指回原路径：游戏看到的路径没变，空间却算在大盘上。

DATA_PREFIX = "Minecraft Bedrock"


def _link_target(path: str) -> str:
    """目录联接 / 符号链接的指向；不是链接返回空串。"""
    try:
        t = os.readlink(path)
    except (OSError, ValueError):
        return ""
    for pfx in ("\\\\?\\", "\\??\\"):
        if t.startswith(pfx):
            t = t[len(pfx):]
    return t


def link_target(path: str) -> str:
    """目录联接 / 符号链接的指向（对外别名）。"""
    return _link_target(path)


def is_external(path: str) -> bool:
    return bool(_link_target(path))


def free_bytes(path: str) -> int:
    try:
        return shutil.disk_usage(path).free
    except OSError:
        return 0


def fmt_size(n: int) -> str:
    gb = (n or 0) / (1024 ** 3)
    if gb >= 1:
        return "%.1f GB" % gb
    return "%.0f MB" % ((n or 0) / (1024 ** 2))


def _roaming_dirs() -> list[str]:
    roaming = os.environ.get("APPDATA") or ""
    out = []
    if not roaming or not os.path.isdir(roaming):
        return out
    try:
        names = os.listdir(roaming)
    except OSError:
        return out
    for name in names:
        if not name.lower().startswith(DATA_PREFIX.lower()):
            continue
        p = os.path.join(roaming, name)
        if os.path.isdir(p):
            out.append(p)
    return out


def _temp_dir() -> str:
    local = os.environ.get("LOCALAPPDATA") or ""
    if not local:
        return ""
    p = os.path.join(local, "Temp", DATA_PREFIX)
    return p if os.path.isdir(p) else ""


def data_spots() -> list[dict]:
    """游戏真正读写的、跟「存储空间」有关的位置。"""
    spots = []
    for p in _roaming_dirs():
        spots.append({"where": "Roaming", "path": p, "name": os.path.basename(p)})
    t = _temp_dir()
    if t:
        spots.append({"where": "Local", "path": t, "name": DATA_PREFIX})
    for s in spots:
        s["target"] = _link_target(s["path"])
        s["external"] = bool(s["target"])
        s["free"] = free_bytes(s["path"])
    return spots


def data_store_root(root: str) -> str:
    return os.path.join(root, "bedrock_data")


def game_processes() -> list[tuple[int, int]]:
    """返回 [(pid, 内存 KB)]；只看真的游戏进程，卡死的挂起进程（几十 KB）不算。"""
    if not WINDOWS:
        return []
    try:
        r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq Minecraft.Windows.exe", "/FO", "CSV", "/NH"],
                           capture_output=True, text=True, errors="replace",
                           creationflags=CREATE_NO_WINDOW)
    except OSError:
        return []
    out = []
    for line in (r.stdout or "").splitlines():
        parts = [p.strip('" ') for p in line.split('","')]
        if len(parts) < 5 or "Minecraft.Windows.exe" not in parts[0]:
            continue
        try:
            pid = int(parts[1])
        except ValueError:
            continue
        mem = "".join(ch for ch in parts[4] if ch.isdigit())
        out.append((pid, int(mem or 0)))
    return out


def _game_running() -> bool:
    """有真的在跑的游戏吗（挂起卡死的空壳进程不算，否则隔离永远切不过去）。"""
    return any(mem >= 100_000 for _pid, mem in game_processes())


def make_junction(link: str, target: str) -> tuple[bool, str]:
    try:
        r = subprocess.run(["cmd", "/c", "mklink", "/J", link, target],
                           capture_output=True, text=True, errors="replace", creationflags=CREATE_NO_WINDOW)
    except OSError as e:
        return False, str(e)
    if is_external(link):
        return True, target
    return False, (r.stderr or r.stdout or "创建目录联接失败").strip()


def remove_junction(link: str) -> tuple[bool, str]:
    try:
        r = subprocess.run(["cmd", "/c", "rmdir", link],
                           capture_output=True, text=True, errors="replace", creationflags=CREATE_NO_WINDOW)
    except OSError as e:
        return False, str(e)
    if not os.path.exists(link):
        return True, ""
    return False, (r.stderr or r.stdout or "删除目录联接失败").strip()


def migrate_data(root: str, log=None) -> tuple[bool, str]:
    """把游戏的存档/缓存目录搬到 <root>\\bedrock_data，原位只留目录联接。"""
    log = log or (lambda m: None)
    if _game_running():
        return False, "游戏还在运行，先关掉基岩版再搬"
    spots = data_spots()
    if not spots:
        return False, "没找到基岩版的存档目录（还没进过游戏？）"
    store = data_store_root(root)
    os.makedirs(store, exist_ok=True)
    done, skipped, failed = [], [], []
    for s in spots:
        if s["external"]:
            skipped.append(s["where"] + "\\" + s["name"])
            continue
        src = s["path"]
        dst = os.path.join(store, s["where"], s["name"])
        if os.path.exists(dst):
            dst = dst + "-" + time.strftime("%Y%m%d%H%M%S")
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        try:
            shutil.move(src, dst)
        except OSError as e:
            failed.append("%s：%s" % (src, e))
            log("搬 %s 失败：%s" % (src, e))
            continue
        ok, msg = make_junction(src, dst)
        if not ok:
            try:
                shutil.move(dst, src)
            except OSError:
                pass
            failed.append("%s：%s" % (src, msg))
            log("给 %s 建联接失败：%s" % (src, msg))
            continue
        log("已外置 %s -> %s" % (src, dst))
        done.append(s["where"] + "\\" + s["name"])
    if done and not failed:
        return True, "已搬到 " + store + "（" + "、".join(done) + "）"
    if done:
        return True, "部分完成（" + "、".join(done) + "），失败：" + "；".join(failed)
    if skipped and not failed:
        return True, "已经外置过了：" + "、".join(skipped)
    return False, "没搬成：" + "；".join(failed)


def restore_data(log=None) -> tuple[bool, str]:
    """把外置的目录搬回 %APPDATA% / %TEMP%，删掉目录联接。"""
    log = log or (lambda m: None)
    if _game_running():
        return False, "游戏还在运行，先关掉基岩版再搬"
    done, failed = [], []
    for s in data_spots():
        if not s["external"]:
            continue
        link, target = s["path"], s["target"]
        ok, msg = remove_junction(link)
        if not ok:
            failed.append("%s：%s" % (link, msg))
            continue
        if os.path.isdir(target):
            try:
                if os.path.exists(link):
                    shutil.rmtree(link, ignore_errors=True)
                shutil.move(target, link)
            except OSError as e:
                failed.append("%s：%s" % (link, e))
                log("搬回 %s 失败：%s" % (link, e))
                continue
        log("已搬回 %s" % link)
        done.append(s["where"] + "\\" + s["name"])
    if done:
        return True, "已搬回原位置：" + "、".join(done)
    if failed:
        return False, "失败：" + "；".join(failed)
    return False, "没有需要搬回的目录"


def storage_report(root: str = "") -> dict:
    """给界面用：C 盘剩余 + 各处是否已外置。"""
    c_free = free_bytes((os.environ.get("SystemDrive") or "C:") + "\\")
    spots = data_spots()
    low = c_free < 20 * 1024 ** 3
    pending = [s for s in spots if not s["external"]]
    return {"c_free": c_free, "low": low, "spots": spots,
            "pending": pending, "store": data_store_root(root or "")}


# ---------------------------------------------------------------- 版本隔离
# 参考 BedrockBoot：每个实例一套独立的存档/世界/设置。做法和它一样——游戏真实数据
# 放 <实例>\config\BedrockBoot2\isolation，再把 %APPDATA% 下的游戏数据目录
# （Minecraft Bedrock / Minecraft Bedrock.default）用目录联接指过去。关掉隔离就
# 指回启动器共享的 bedrock_data\Roaming，数据两边都留着，不会丢。

ISOLATION_PARTS = ("config", "BedrockBoot2", "isolation")


def instance_root(path: str) -> str:
    """实例所在的 <根>（…\\bedrock_versions\\<版本> 的上两级）；不在里面返回空串。"""
    parent = os.path.dirname(os.path.abspath(path))
    if os.path.basename(parent).lower() == "bedrock_versions":
        return os.path.dirname(parent)
    return ""


def isolation_dir(path: str) -> str:
    return os.path.join(path, *ISOLATION_PARTS)


def _channel(instance_dir: str) -> str:
    cfg = os.path.join(instance_dir, "MicrosoftGame.Config")
    try:
        with open(cfg, encoding="utf-8", errors="ignore") as f:
            text = f.read()
    except OSError:
        text = ""
    return "Preview" if "MinecraftWindowsBeta" in text else "Release"


def data_names(instance_dir: str) -> list[str]:
    """游戏在 %APPDATA% 下会用的目录名（正式版 / 预览版各两个写法）。"""
    base = "Minecraft Bedrock Preview" if _channel(instance_dir) == "Preview" else "Minecraft Bedrock"
    return [base + ".default", base]


def _has_files(path: str) -> bool:
    try:
        for _root_, _dirs, files in os.walk(path):
            if files:
                return True
    except OSError:
        return False
    return False


def _copy_tree(src: str, dst: str, log) -> int:
    """把 src 里的文件补进 dst（不覆盖已有文件），返回复制了几个文件。"""
    n = 0
    for root, _dirs, files in os.walk(src):
        rel = os.path.relpath(root, src)
        target_dir = dst if rel == "." else os.path.join(dst, rel)
        os.makedirs(target_dir, exist_ok=True)
        for name in files:
            s = os.path.join(root, name)
            d = os.path.join(target_dir, name)
            if os.path.exists(d):
                continue
            try:
                shutil.copy2(s, d)
                n += 1
            except OSError as e:
                log("复制 %s 失败：%s" % (s, e))
    return n


def _same_path(a: str, b: str) -> bool:
    if not a or not b:
        return False
    try:
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))
    except (OSError, ValueError):
        return False


def _swap_link(link: str, target: str, log) -> tuple[bool, str]:
    """把 link 换成指向 target 的目录联接（原来的真目录会被改名留着）。"""
    if is_external(link):
        ok, msg = remove_junction(link)
        if not ok:
            return False, msg
    elif os.path.isdir(link):
        if os.listdir(link):
            aside = link + ".bak-" + time.strftime("%Y%m%d%H%M%S")
            try:
                os.rename(link, aside)
                log("原目录已改名留在 %s" % aside)
            except OSError as e:
                return False, "改名 %s 失败：%s" % (link, e)
        else:
            try:
                os.rmdir(link)
            except OSError as e:
                return False, "删空目录 %s 失败：%s" % (link, e)
    elif os.path.exists(link):
        return False, "%s 不是目录" % link
    os.makedirs(os.path.dirname(link), exist_ok=True)
    return make_junction(link, target)


def prepare_data(instance_dir: str, isolate: bool, log=None) -> tuple[bool, str]:
    """启动前摆好存档目录：isolate=True 指到实例隔离目录，False 指回共享目录。"""
    log = log or (lambda m: None)
    if not instance_dir:
        return False, "没有实例目录"
    if _game_running():
        return False, "基岩版还在运行：先关掉它（版本隔离要切换存档目录）"
    appdata = os.environ.get("APPDATA") or ""
    if not appdata:
        return False, "拿不到 %APPDATA%"
    root = instance_root(instance_dir)
    iso = isolation_dir(instance_dir)
    names = data_names(instance_dir)
    done = []
    for name in names:
        link = os.path.join(appdata, name)
        real = _link_target(link)
        if isolate:
            os.makedirs(iso, exist_ok=True)
            if _same_path(real, iso):
                done.append(name + "（已隔离）")
                continue
            # 第一次隔离：先把现在能看到的存档复制一份过去，别把世界弄丢。
            # 现在能看到的 = 联接指着的真目录（得真存在）；联接断了/指着已经删掉的旧实例时，
            # 退回去拿启动器共享目录当种子，不能直接建个空隔离目录让游戏以为世界没了。
            if not _has_files(iso):
                seed = ""
                if real and os.path.isdir(real) and not _same_path(real, iso) and _has_files(real):
                    seed = real
                elif root:
                    for nm in names:
                        cand = os.path.join(data_store_root(root), "Roaming", nm)
                        if (os.path.isdir(cand) and not _same_path(cand, iso)
                                and _has_files(cand)):
                            seed = cand
                            break
                if seed:
                    n = _copy_tree(seed, iso, log)
                    log("已把 %s 的 %d 个文件复制进隔离目录" % (seed, n))
            ok, msg = _swap_link(link, iso, log)
            if not ok:
                return False, "隔离 %s 失败：%s" % (name, msg)
            done.append(name)
        else:
            if not root:
                log("实例不在 bedrock_versions 里，跳过「指回共享」")
                continue
            shared = os.path.join(data_store_root(root), "Roaming", name)
            os.makedirs(shared, exist_ok=True)
            if _same_path(real, shared):
                done.append(name + "（已共享）")
                continue
            if os.path.isdir(iso) and _has_files(iso):
                log("隔离目录里的存档仍保留在 %s" % iso)
            ok, msg = _swap_link(link, shared, log)
            if not ok:
                return False, "改回共享 %s 失败：%s" % (name, msg)
            done.append(name)
    if not done:
        return True, "无需切换"
    return True, ("已切到实例隔离目录 " + iso) if isolate else ("已切回共享目录")


def isolation_state(instance_dir: str) -> dict:
    """给界面看：这个实例的隔离目录、以及游戏目录现在指哪儿。"""
    appdata = os.environ.get("APPDATA") or ""
    iso = isolation_dir(instance_dir)
    items = []
    for name in data_names(instance_dir):
        link = os.path.join(appdata, name)
        real = _link_target(link)
        items.append({"name": name, "target": real,
                      "isolation": _same_path(real, iso)})
    return {"dir": iso, "exists": os.path.isdir(iso), "items": items}


# ---------------------------------------------------------------- 按实例的隔离开关 / 数据目录
# 界面上的「版本隔离」开关按实例存在启动器配置里（bedrock_isolation），启动或拨开关时
# 按它去摆 %APPDATA% 的目录联接。查存档/内容目录也要按这个开关算，而不是去赌
# %APPDATA% 的联接现在指着谁——那个联接可能指着别的实例、甚至指着已经删掉的实例（悬空）。

ISO_CFG_KEY = "bedrock_isolation"


def iso_key(instance_dir: str) -> str:
    try:
        return os.path.normcase(os.path.abspath(instance_dir)) if instance_dir else ""
    except (OSError, ValueError):
        return ""


def is_isolated(cfg, instance_dir: str) -> bool:
    """这个基岩实例开没开版本隔离（没单独设过就沿用总开关 bedrock_isolate，默认开）。"""
    default = True
    try:
        if cfg is not None:
            v = cfg.get("bedrock_isolate", True)
            default = True if v is None else bool(v)
            rec = cfg.get(ISO_CFG_KEY) or {}
            k = iso_key(instance_dir)
            if isinstance(rec, dict) and k in rec:
                return bool(rec[k])
    except Exception:  # noqa: BLE001
        pass
    return default


def set_isolated(cfg, instance_dir: str, on: bool) -> None:
    """把某个基岩实例的版本隔离开关写进启动器配置。"""
    rec: dict = {}
    try:
        old = cfg.get(ISO_CFG_KEY) or {}
        if isinstance(old, dict):
            rec = dict(old)
    except Exception:  # noqa: BLE001
        rec = {}
    k = iso_key(instance_dir)
    if k:
        rec[k] = bool(on)
        cfg.set(ISO_CFG_KEY, rec)


def shared_dir(instance_dir: str, name: str) -> str:
    """不隔离时这个实例用的共享目录（<根>\\bedrock_data\\Roaming\\<名>）；不在 bedrock_versions 里返回空串。"""
    root = instance_root(instance_dir)
    if not root:
        return ""
    return os.path.join(data_store_root(root), "Roaming", name)


def _comj_under(root_dir: str) -> list[str]:
    """一个 Roaming 形状的数据目录里所有 com.mojang：Shared 最前，其次各账号，最后根下的 games\\com.mojang。"""
    out: list[str] = []

    def add(p: str) -> None:
        if p and os.path.isdir(p) and p not in out:
            out.append(p)

    if not root_dir or not os.path.isdir(root_dir):
        return out
    add(os.path.join(root_dir, "Users", "Shared", "games", "com.mojang"))
    users = os.path.join(root_dir, "Users")
    try:
        names = sorted(os.listdir(users))
    except OSError:
        names = []
    for n in names:
        if n.lower() != "shared":
            add(os.path.join(users, n, "games", "com.mojang"))
    add(os.path.join(root_dir, "games", "com.mojang"))
    return out


def _instance_self_comj(instance_dir: str) -> list[str]:
    """实例目录自带的 com.mojang（便携 exe / 解包数据里直接带的那种）。"""
    out: list[str] = []
    if not instance_dir:
        return out
    p = os.path.abspath(instance_dir)

    def add(c: str) -> None:
        if c and os.path.isdir(c) and c not in out:
            out.append(c)

    for sub in ("games/com.mojang", "data/games/com.mojang", "data/com.mojang",
                "com.mojang", "LocalState/games/com.mojang", "Minecraft/games/com.mojang"):
        add(os.path.join(p, *sub.split("/")))
    for base in (p, os.path.join(p, "data"), os.path.join(p, "users")):
        if not os.path.isdir(base):
            continue
        try:
            for nm in os.listdir(base)[:40]:
                sub = os.path.join(base, nm)
                if os.path.isdir(os.path.join(sub, "minecraftWorlds")):
                    add(sub)
                    break
        except OSError:
            pass
    if os.path.isdir(os.path.join(p, "minecraftWorlds")):
        add(p)
    return out


def instance_data_roots(instance_dir: str, isolated: bool) -> list[str]:
    """实例的数据根（Roaming 形状，里面有 Users/.../games/com.mojang）：
    隔离 → 实例自己的 isolation 目录；不隔离 → 启动器共享的 bedrock_data\\Roaming\\<名>（有数据才算）。"""
    if not instance_dir:
        return []
    if isolated:
        iso = isolation_dir(instance_dir)
        return [iso] if os.path.isdir(iso) else []
    out: list[str] = []
    for name in data_names(instance_dir):
        d = shared_dir(instance_dir, name)
        if d and os.path.isdir(d) and d not in out and _has_files(d):
            out.append(d)
    return out


def instance_comj_dirs(instance_dir: str, isolated: bool) -> list[str]:
    """这个实例的 com.mojang 目录（按优先级）：实例自带 → 隔离/共享数据根里各账号（Shared 在前）。
    一个都还没有时返回它「以后会在」的路径（隔离 → isolation\\Users\\Shared\\games\\com.mojang）。"""
    if not instance_dir:
        return []
    out: list[str] = []

    def add(p: str) -> None:
        if p and p not in out:
            out.append(p)

    for c in _instance_self_comj(instance_dir):
        add(c)
    for root in instance_data_roots(instance_dir, isolated):
        for c in _comj_under(root):
            add(c)
    if not out:
        if isolated:
            add(os.path.join(isolation_dir(instance_dir), "Users", "Shared", "games", "com.mojang"))
        else:
            root = instance_root(instance_dir)
            if root:
                add(os.path.join(data_store_root(root), "Roaming", data_names(instance_dir)[0],
                                 "Users", "Shared", "games", "com.mojang"))
    return out


def instance_comj_dir(instance_dir: str, isolated: bool) -> str:
    """这个实例的主 com.mojang（内容页 / 导入附加包用）：Shared 优先，再账号目录，再实例自带。"""
    dirs = instance_comj_dirs(instance_dir, isolated)
    return dirs[0] if dirs else ""
