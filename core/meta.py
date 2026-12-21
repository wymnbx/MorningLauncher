"""版本元数据：读取版本 JSON、合并 inheritsFrom 继承链、规则判定、构建类路径与启动参数。"""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import sys
import zipfile
from typing import Any

from . import paths


# ---------------------------------------------------------------- 平台判定

def os_name() -> str:
    if os.name == "nt":
        return "windows"
    if sys.platform == "darwin":
        return "osx"
    return "linux"


def os_arch() -> str:
    return "64" if platform.machine() in ("AMD64", "x86_64", "arm64", "aarch64") else "32"


def _os_version() -> str:
    try:
        return platform.version()
    except Exception:
        return ""


# ---------------------------------------------------------------- 规则判定

def _rule_matches(rule: dict, features: dict[str, bool]) -> bool:
    os_rule = rule.get("os")
    if isinstance(os_rule, dict):
        name = os_rule.get("name")
        if name and name != os_name():
            return False
        arch = os_rule.get("arch")
        if arch == "x86" and os_arch() != "32":
            return False
        ver = os_rule.get("version")
        if ver:
            try:
                if not re.search(ver, _os_version()):
                    return False
            except re.error:
                pass
    feat_rule = rule.get("features")
    if isinstance(feat_rule, dict):
        for key, want in feat_rule.items():
            if bool(features.get(key, False)) != bool(want):
                return False
    return True


def rules_allow(rules, features: dict[str, bool] | None = None) -> bool:
    """按规则列表判断条目是否适用于当前环境；无规则视为允许。"""
    if not rules:
        return True
    features = features or {}
    allowed = False
    for rule in rules:
        if not isinstance(rule, dict):
            continue
        if _rule_matches(rule, features):
            allowed = rule.get("action") == "allow"
    return allowed


def normalize_args(raw) -> list:
    """把 arguments.game/jvm 归一化成 [str | dict] 原始列表。"""
    if isinstance(raw, list):
        return raw
    return []


# ---------------------------------------------------------------- Maven 坐标

def maven_path(name: str) -> str:
    """group:artifact:version[:classifier][@ext] -> 相对 libraries 的路径。"""
    ext = "jar"
    if "@" in name:
        name, ext = name.rsplit("@", 1)
    parts = name.split(":")
    if len(parts) < 3:
        return ""
    group, artifact, version = parts[0], parts[1], parts[2]
    classifier = "-" + parts[3] if len(parts) > 3 else ""
    filename = f"{artifact}-{version}{classifier}.{ext}"
    return "/".join(group.split(".")) + f"/{artifact}/{version}/{filename}"


def lib_key(lib: dict) -> str:
    """去重键：group:artifact[:classifier]，忽略版本。"""
    name = lib.get("name") or ""
    if "@" in name:
        name = name.split("@", 1)[0]
    parts = name.split(":")
    if len(parts) >= 2:
        return ":".join(p for p in (parts[0], parts[1], parts[3] if len(parts) > 3 else "") if p)
    return name or str(id(lib))


# ---------------------------------------------------------------- 版本读取与继承

class VersionError(Exception):
    pass


def load_json(path: str) -> dict:
    """读 json，兼容 BOM 与 GBK（不少启动器/整合包的版本文件不是干净 UTF-8）。"""
    last: Exception | None = None
    for enc in ("utf-8-sig", "gbk", "latin-1"):
        try:
            with open(path, "r", encoding=enc) as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
            raise VersionError(f"不是对象：{path}")
        except UnicodeDecodeError as e:
            last = e
            continue
        except ValueError as e:
            # 编码能读但 json 坏了，换编码也没用
            raise VersionError(f"版本文件格式损坏：{path}（{e}）") from e
    raise VersionError(f"版本文件编码无法识别：{path}（{last}）")


def read_meta(mc_dir: str, version_id: str) -> dict:
    fp = paths.find_version_json(mc_dir, version_id)
    if not fp:
        raise VersionError(f"找不到版本配置文件：{paths.version_json_paths(mc_dir, version_id)[0]}")
    meta = load_json(fp)
    meta.setdefault("id", version_id)
    return meta


def inheritance_chain(mc_dir: str, version_id: str) -> list[dict]:
    """返回 [子版本, ..., 根版本]。"""
    seq: list[dict] = []
    seen: set[str] = set()
    cur = version_id
    while cur and cur not in seen:
        seen.add(cur)
        meta = read_meta(mc_dir, cur)
        seq.append(meta)
        cur = meta.get("inheritsFrom") or ""
    return seq


_MERGE_SCALARS = (
    "type", "mainClass", "assets", "assetIndex", "downloads",
    "javaVersion", "logging", "releaseTime", "time", "complianceLevel",
    "minimumLauncherVersion", "clientVersion",
)


def merge_chain(seq: list[dict]) -> dict:
    """子版本优先覆盖，合并库与参数。"""
    merged: dict[str, Any] = {"id": seq[0].get("id"), "chain_ids": [m.get("id") for m in seq]}
    for meta in seq:
        for key in _MERGE_SCALARS:
            if key not in merged and key in meta:
                merged[key] = meta[key]

    libs: list[dict] = []
    seen: set[str] = set()
    for meta in seq:
        for lib in meta.get("libraries") or []:
            key = lib_key(lib)
            if key in seen:
                continue
            seen.add(key)
            libs.append(lib)
    merged["libraries"] = libs

    game_args: list = []
    jvm_args: list = []
    legacy_args = None
    for meta in seq:
        args = meta.get("arguments") or {}
        game_args.extend(normalize_args(args.get("game")))
        jvm_args.extend(normalize_args(args.get("jvm")))
        if legacy_args is None and meta.get("minecraftArguments"):
            legacy_args = meta["minecraftArguments"]
    merged["game_args"] = game_args
    merged["jvm_args"] = jvm_args
    merged["minecraftArguments"] = legacy_args
    merged["type"] = merged.get("type") or "release"
    return merged


# ---------------------------------------------------------------- 版本列表

def list_versions(mc_dir: str) -> list[dict]:
    """扫描版本目录（java_versions 与 versions 两处都认），返回可启动版本列表。"""
    out: list[dict] = []
    seen: set[str] = set()
    for vdir in paths.versions_dirs(mc_dir):
        if not os.path.isdir(vdir):
            continue
        try:
            names = sorted(os.listdir(vdir))
        except OSError:
            continue
        for name in names:
            if name in seen:
                continue                      # 两处同名：先出现的（java_versions）为准
            sub = os.path.join(vdir, name)
            if not os.path.isdir(sub):
                continue
            fp = os.path.join(sub, name + ".json")
            if not os.path.isfile(fp):
                # 目录名和 json 名不一致（整合包/手工改名的常见情况）
                cands = [n for n in (paths._json_in(sub, 20) or []) if n.lower() != "manifest.json"]
                if not cands:
                    continue
                fp = os.path.join(sub, cands[0])
            seen.add(name)
            try:
                meta = load_json(fp)
            except VersionError as exc:
                out.append({"id": name, "type": "release", "releaseTime": "", "has_jar": False,
                            "inherits": "", "is_modded": False, "path": sub, "broken": str(exc)})
                continue
            # 版本 id 以目录名为准（启动时按它定位 json 与 jar）
            jar = os.path.join(sub, name + ".jar")
            if not os.path.isfile(jar):
                jar = os.path.join(sub, os.path.basename(fp)[:-5] + ".jar")
            inherited = bool(meta.get("inheritsFrom"))
            has_jar = os.path.isfile(jar)
            # 继承版本（Forge/Fabric/Quilt）自己通常没有 jar，父版本有 jar 即可启动
            loaders = [l.get("name", "") for l in (meta.get("libraries") or [])[:40]]
            is_modded = inherited or any(
                ("forge" in n or "fabric" in n or "quilt" in n or "neoforge" in n) for n in loaders
            ) or "forge" in name.lower() or "fabric" in name.lower() or "quilt" in name.lower()
            out.append({
                "id": name,
                "type": meta.get("type", "release"),
                "releaseTime": meta.get("releaseTime", ""),
                "has_jar": has_jar,
                "inherits": meta.get("inheritsFrom") or "",
                "is_modded": is_modded,
                "path": sub,
                "broken": "",
            })
    def sort_key(v):
        return (v["releaseTime"] or "", v["id"])
    out.sort(key=sort_key, reverse=True)
    return out


# ---------------------------------------------------------------- 类路径

def _lib_entries(mc_dir: str, lib: dict) -> tuple[dict | None, dict | None]:
    """返回 (主 jar 条目, natives 压缩包条目)，条目形如 {"path","url","sha1","size"}。"""
    downloads = lib.get("downloads") or {}
    libs_root = paths.libraries_dir(mc_dir)
    art_entry = None
    native_entry = None

    artifact = downloads.get("artifact")
    if isinstance(artifact, dict) and artifact.get("path"):
        art_entry = {
            "path": os.path.join(libs_root, *artifact["path"].split("/")),
            "url": artifact.get("url"),
            "sha1": artifact.get("sha1"),
            "size": artifact.get("size"),
        }
    elif lib.get("name"):
        rel = maven_path(lib["name"])
        if rel:
            base = (lib.get("url") or "").rstrip("/")
            art_entry = {
                "path": os.path.join(libs_root, *rel.split("/")),
                "url": (base + "/" + rel) if base else None,
                "sha1": None, "size": None,
            }

    natives = lib.get("natives")
    if isinstance(natives, dict):
        classifier = natives.get(os_name())
        if classifier:
            classifier = classifier.replace("${arch}", os_arch())
            cls = (downloads.get("classifiers") or {}).get(classifier)
            if isinstance(cls, dict) and cls.get("path"):
                native_entry = {
                    "path": os.path.join(libs_root, *cls["path"].split("/")),
                    "url": cls.get("url"), "sha1": cls.get("sha1"), "size": cls.get("size"),
                }
            elif lib.get("name"):
                parts = lib["name"].split(":")
                if len(parts) >= 3:
                    coord = ":".join(parts[:2]) + ":" + parts[2] + ":" + classifier
                    rel = maven_path(coord)
                    base = (lib.get("url") or "").rstrip("/")
                    native_entry = {
                        "path": os.path.join(libs_root, *rel.split("/")),
                        "url": (base + "/" + rel) if base else None,
                        "sha1": None, "size": None,
                    }
    return art_entry, native_entry


class ClasspathInfo:
    def __init__(self):
        self.entries: list[str] = []
        self.client_jars: list[str] = []
        self.native_zips: list[str] = []
        self.missing: list[dict] = []   # {"path","url","sha1","size"}


def build_classpath(mc_dir: str, merged: dict, features: dict[str, bool]) -> ClasspathInfo:
    info = ClasspathInfo()

    # 版本 jar：继承链上凡是存在 jar 的都加入（子版本在前）
    for vid in merged.get("chain_ids") or []:
        jar = os.path.join(paths.version_dir(mc_dir, vid), vid + ".jar")
        if os.path.isfile(jar) and jar not in info.entries:
            info.entries.append(jar)
            info.client_jars.append(jar)

    seen_paths = set(info.entries)
    for lib in merged.get("libraries") or []:
        if not rules_allow(lib.get("rules"), features):
            continue
        art_entry, native_entry = _lib_entries(mc_dir, lib)
        if art_entry:
            p = art_entry["path"]
            if os.path.isfile(p):
                if p not in seen_paths:
                    info.entries.append(p)
                    seen_paths.add(p)
            elif art_entry.get("url"):
                info.missing.append(art_entry)
        if native_entry:
            p = native_entry["path"]
            if os.path.isfile(p):
                if p not in info.native_zips:
                    info.native_zips.append(p)
            elif native_entry.get("url"):
                info.missing.append(native_entry)
    return info


def extract_natives(native_zips: list[str], dest: str) -> int:
    """解压 natives 包到 dest，返回解压出的文件数。

    以前每次启动都把 dest 清空重解一遍（老版本 1.12 及更早每次要写好几十 MB），
    现在先看 dest 里的 .natives.stamp：源 zip 的路径/大小/时间都没变就直接跳过。
    """
    if not native_zips:
        return 0
    stamp_path = os.path.join(dest, ".natives.stamp")
    sig = []
    for zp in native_zips:
        try:
            st = os.stat(zp)
            sig.append("%s|%d|%d" % (os.path.abspath(zp), st.st_size, int(st.st_mtime)))
        except OSError:
            sig.append(os.path.abspath(zp) + "|missing")
    want = "\n".join(sig)
    if os.path.isdir(dest) and os.path.isfile(stamp_path):
        try:
            with open(stamp_path, "r", encoding="utf-8") as f:
                if f.read() == want and len(os.listdir(dest)) > 1:
                    return 0            # 上次解好的还在，直接用
        except OSError:
            pass
    if os.path.isdir(dest):
        shutil.rmtree(dest, ignore_errors=True)
    paths.ensure_dir(dest)
    count = 0
    for zp in native_zips:
        if not os.path.isfile(zp):
            continue
        try:
            with zipfile.ZipFile(zp) as zf:
                for member in zf.namelist():
                    if member.endswith("/") or member.startswith("META-INF/"):
                        continue
                    target = os.path.join(dest, os.path.basename(member))
                    with zf.open(member) as src, open(target, "wb") as dst:
                        shutil.copyfileobj(src, dst)
                    count += 1
        except (zipfile.BadZipFile, OSError):
            continue
    try:
        with open(stamp_path, "w", encoding="utf-8") as f:
            f.write(want)
    except OSError:
        pass
    return count


# ---------------------------------------------------------------- 参数渲染

def _substitute(text: str, values: dict[str, str]) -> str:
    if "${" not in text:
        return text
    out = text
    for key, val in values.items():
        out = out.replace("${" + key + "}", str(val))
    return out


def render_args(arg_list: list, features: dict[str, bool], values: dict[str, str]) -> list[str]:
    result: list[str] = []
    for item in arg_list:
        if isinstance(item, str):
            result.append(_substitute(item, values))
        elif isinstance(item, dict):
            if not rules_allow(item.get("rules"), features):
                continue
            val = item.get("value")
            if isinstance(val, str):
                result.append(_substitute(val, values))
            elif isinstance(val, list):
                for v in val:
                    if isinstance(v, str):
                        result.append(_substitute(v, values))
    return result


# ---------------------------------------------------------------- Java 版本推断

def guess_java_major(merged: dict) -> int:
    java_ver = merged.get("javaVersion") or {}
    major = java_ver.get("majorVersion")
    if isinstance(major, int) and major > 0:
        return major
    vid = str(merged.get("id") or "")
    m = re.match(r"1\.(\d+)(?:\.(\d+))?", vid)
    if m:
        minor = int(m.group(1))
        patch = int(m.group(2)) if m.group(2) else 0
        if minor > 20 or (minor == 20 and patch >= 5):
            return 21
        if minor >= 18:
            return 17
        if minor == 17:
            return 16
    # 快照：1.20.5 之后都需要 21
    rt = str(merged.get("releaseTime") or "")
    if rt >= "2024-04-23":
        return 21
    return 8


def logging_config_path(mc_dir: str, merged: dict) -> str | None:
    logging = merged.get("logging") or {}
    client = logging.get("client") or {}
    f = client.get("file") or {}
    fid = f.get("id")
    if not fid:
        return None
    return os.path.join(paths.assets_dir(mc_dir), "log_configs", fid)
