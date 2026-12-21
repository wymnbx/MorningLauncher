"""路径与平台工具。"""
from __future__ import annotations

import os
import sys


def app_dir() -> str:
    """程序所在目录（打包成 exe 后为 exe 目录）。"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def default_mc_dir() -> str:
    """自动探测 .minecraft：优先 %APPDATA%，其次用户目录、程序目录。"""
    cands = []
    appdata = os.environ.get("APPDATA")
    if appdata:
        cands.append(os.path.join(appdata, ".minecraft"))
    cands.append(os.path.join(os.path.expanduser("~"), ".minecraft"))
    cands.append(os.path.join(app_dir(), ".minecraft"))
    for cd in cands:
        if (os.path.isdir(os.path.join(cd, "versions"))
                or os.path.isdir(os.path.join(cd, "java_versions"))):
            return cd
    return cands[0]


# Java 版本目录名：默认兼容原版 .minecraft（versions），启动器自建目录时用 java_versions
JAVA_VERSIONS_SUB = "versions"


def set_java_versions_sub(name: str) -> None:
    """切换 Java 版本子目录名（versions / java_versions）。"""
    global JAVA_VERSIONS_SUB
    name = (name or "").strip().strip("\\/")
    JAVA_VERSIONS_SUB = name or "versions"


def versions_dir(mc_dir: str) -> str:
    return os.path.join(mc_dir, JAVA_VERSIONS_SUB)


def libraries_dir(mc_dir: str) -> str:
    return os.path.join(mc_dir, "libraries")


def assets_dir(mc_dir: str) -> str:
    return os.path.join(mc_dir, "assets")


def versions_dirs(mc_dir: str) -> list[str]:
    """版本目录清单：当前命名的那个排第一，另一种命名跟在后面（存在才算）。

    启动器新建的 .minecraft 用 java_versions，原版/别的启动器用的是 versions。
    两处都认，才不会出现「装在 versions 里，列表却说没版本」。
    """
    subs = [JAVA_VERSIONS_SUB] + [s for s in ("java_versions", "versions")
                                  if s != JAVA_VERSIONS_SUB]
    out: list[str] = []
    for sub in subs:
        d = os.path.join(mc_dir, sub)
        if os.path.isdir(d) and d not in out:
            out.append(d)
    return out


def version_dir(mc_dir: str, version_id: str) -> str:
    """版本本体的实际目录；当前目录没有就回退到另一种命名（兼容旧安装）。"""
    p = os.path.join(versions_dir(mc_dir), version_id)
    if os.path.isdir(p):
        return p
    for d in versions_dirs(mc_dir)[1:]:
        q = os.path.join(d, version_id)
        if os.path.isdir(q):
            return q
    return p


def version_json_path(mc_dir: str, version_id: str) -> str:
    return os.path.join(versions_dir(mc_dir), version_id, version_id + ".json")


def ensure_dir(p: str) -> str:
    if p and not os.path.isdir(p):
        os.makedirs(p, exist_ok=True)
    return p


# 启动器自建 .minecraft 时要铺好的目录（游戏本体 + 内容 + 日志，缺一个游戏都会自己再建）
LAYOUT_DIRS = (
    "java_versions", "versions", "libraries", "assets", "assets/indexes",
    "assets/objects", "mods", "resourcepacks", "shaderpacks", "datapacks",
    "saves", "config", "logs", "crash-reports", "screenshots",
    "bedrock_versions", "packages",
)

LAUNCHER_PROFILES = {"profiles": {}, "settings": {"language": "zh_CN"},
                     "version": 3, "selectedProfile": ""}


def bootstrap_layout(root: str, log=None) -> list[str]:
    """把 .minecraft 的目录结构铺好，返回这次真正新建了哪些。

    幂等：已经有的不碰；只补空的 launcher_profiles.json（Forge 安装器要它）。
    """
    import json

    log = log or (lambda *_a, **_k: None)
    created: list[str] = []
    if not root:
        return created
    if not os.path.isdir(root):
        os.makedirs(root, exist_ok=True)
        created.append(root)
    for rel in LAYOUT_DIRS:
        p = os.path.join(root, rel.replace("/", os.sep))
        if not os.path.isdir(p):
            try:
                os.makedirs(p, exist_ok=True)
                created.append(rel)
            except OSError as exc:
                log(f"[目录] 建不出来 {rel}：{exc}")
    prof = os.path.join(root, "launcher_profiles.json")
    if not os.path.isfile(prof):
        try:
            with open(prof, "w", encoding="utf-8") as f:
                json.dump(LAUNCHER_PROFILES, f, ensure_ascii=False, indent=2)
            created.append("launcher_profiles.json")
        except OSError as exc:
            log(f"[目录] launcher_profiles.json 写不进去：{exc}")
    return created


# ---------------------------------------------------------------- 目录识别

# 向下搜索时要跳过的重目录（避免在 .minecraft 里翻几十万个文件）
_SKIP_DIRS = {
    "libraries", "assets", "mods", "config", "resourcepacks", "shaderpacks",
    "saves", "logs", "crash-reports", "screenshots", "backup", "backups",
    "cache", "temp", "tmp", "downloads", "installer", "java", "jre", "jdk",
    "runtime", "__pycache__", ".git", "node_modules", "paper", "bukkit",
}

def _json_in(d: str, limit: int = 40) -> list[str]:
    try:
        names = os.listdir(d)
    except OSError:
        return []
    out = []
    for n in names[:limit]:
        if n.lower().endswith(".json") and os.path.isfile(os.path.join(d, n)):
            out.append(n)
    return out


def _dirs_in(d: str, limit: int = 60) -> list[str]:
    try:
        names = os.listdir(d)
    except OSError:
        return []
    return [n for n in names[:limit] if os.path.isdir(os.path.join(d, n))]


def has_versions(root: str) -> bool:
    """root/versions（或 java_versions）里是否至少有一个像样的版本。"""
    for sub in ("versions", "java_versions"):
        if _has_versions_in(os.path.join(root, sub)):
            return True
    return False


def _has_versions_in(v: str) -> bool:
    if not os.path.isdir(v):
        return False
    for n in _dirs_in(v):
        if _json_in(os.path.join(v, n)):
            return True
    try:
        names = os.listdir(v)
    except OSError:
        return False
    for n in names:
        if n.lower().endswith(".json"):
            return True
    return False


def version_json_paths(mc_dir: str, version_id: str) -> list[str]:
    """版本 json 可能的位置：标准目录 > 平铺；java_versions / versions 两处都试。"""
    out: list[str] = []
    roots = versions_dirs(mc_dir) or [versions_dir(mc_dir)]
    for vroot in roots:
        out.append(os.path.join(vroot, version_id, version_id + ".json"))
        out.append(os.path.join(vroot, version_id + ".json"))
    return out


def find_version_json(mc_dir: str, version_id: str) -> str | None:
    for p in version_json_paths(mc_dir, version_id):
        if os.path.isfile(p):
            return p
    # 目录名与 json 名不一致时，退回该目录里唯一的 json
    for vroot in (versions_dirs(mc_dir) or [versions_dir(mc_dir)]):
        sub = os.path.join(vroot, version_id)
        if not os.path.isdir(sub):
            continue
        cands = [n for n in _json_in(sub, 20) if n.lower() not in ("manifest.json", "modrinth.index.json")]
        if len(cands) == 1:
            return os.path.join(sub, cands[0])
    return None


def _parent(p: str, n: int = 1) -> str:
    for _ in range(n):
        p = os.path.dirname(os.path.normpath(p))
    return p


def resolve_mc_dir(path: str) -> tuple[str, str]:
    """把用户随手选的一个目录，尽量翻译成真正的 .minecraft。

    返回 (mc_dir, 说明)。说明为空表示原样可用；否则是"已自动定位到 xxx"的原因。
    """
    if not path:
        return path, ""
    p = os.path.abspath(os.path.expanduser(path.strip().strip('"')))
    if not os.path.isdir(p):
        return p, ""

    # 1. 本身就是 .minecraft
    if has_versions(p):
        return p, ""

    # 2. 选的是 versions 目录
    if os.path.basename(p).lower() in ("versions", "java_versions"):
        parent = os.path.dirname(p)
        if has_versions(parent):
            return parent, f"你选的是 versions 目录，已改用它的上级：{parent}"

    # 3. 选的是某个版本目录（versions/<版本名>）
    base = os.path.basename(p)
    if _json_in(p) and os.path.basename(os.path.dirname(p)).lower() in ("versions", "java_versions"):
        root = _parent(p, 2)
        return root, f"你选的是单个版本目录，已改用游戏根目录：{root}"

    # 4. 选的是整合包/启动器的外层（下面有 .minecraft 或 minecraft）
    for sub in (".minecraft", "minecraft", "Minecraft", ".Minecraft"):
        cand = os.path.join(p, sub)
        if os.path.isdir(cand) and has_versions(cand):
            return cand, f"在所选目录下找到了 {sub}，已自动切换：{cand}"

    # 5. 向上找（最多 4 层）
    cur = p
    for i in range(4):
        cur = os.path.dirname(cur)
        if not cur or cur == os.path.dirname(cur):
            break
        if has_versions(cur):
            return cur, f"已向上找到游戏根目录（上 {i + 1} 层）：{cur}"

    # 6. 向下浅搜（最多 3 层，跳过 libraries/assets 等）
    queue = [(p, 0)]
    seen = set()
    while queue:
        cur, depth = queue.pop(0)
        if cur in seen or depth > 3:
            continue
        seen.add(cur)
        for name in _dirs_in(cur, 80):
            if name.lower() in _SKIP_DIRS or name.startswith("."):
                continue
            child = os.path.join(cur, name)
            if name.lower() in ("versions", "java_versions") and has_versions(os.path.dirname(child)):
                root = os.path.dirname(child)
                return root, f"在子目录里找到了游戏根目录：{root}"
            if has_versions(child):
                return child, f"在子目录里找到了游戏根目录：{child}"
            queue.append((child, depth + 1))

    return p, ""


def explain_mc_dir(path: str) -> dict:
    """给界面的诊断信息：为什么识别不到版本。"""
    info: dict = {"input": path, "resolved": path, "note": "", "problems": [], "found": []}
    if not path:
        info["problems"].append("还没有选择游戏目录。")
        return info
    p = os.path.abspath(os.path.expanduser(path.strip().strip('"')))
    info["exists"] = os.path.isdir(p)
    if not info["exists"]:
        info["problems"].append(f"目录不存在：{p}")
        return info
    resolved, note = resolve_mc_dir(p)
    info["resolved"] = resolved
    info["note"] = note

    v = versions_dir(resolved)
    info["versions_dir"] = v
    info["has_versions_dir"] = os.path.isdir(v)
    if not info["has_versions_dir"]:
        tops = _dirs_in(resolved, 25)
        info["problems"].append(f"这个目录下没有 versions 文件夹（只有：{'、'.join(tops[:12]) or '空目录'}）")
        info["problems"].append("大概率选错了层级：请选含有 versions / libraries / assets 的那一层（通常叫 .minecraft）。")
        return info

    subs = _dirs_in(v, 200)
    if not subs:
        info["problems"].append("versions 文件夹是空的，说明这个目录里还没有安装任何游戏版本。")
        return info

    bad = []
    for name in subs:
        sub = os.path.join(v, name)
        js = _json_in(sub)
        target = os.path.join(sub, name + ".json")
        if os.path.isfile(target):
            info["found"].append((name, "正常"))
        elif js:
            info["found"].append((name, f"json 名字不匹配（实际是 {js[0]}）"))
        else:
            jar = os.path.join(sub, name + ".jar")
            if os.path.isfile(jar):
                bad.append((name, "只有 jar 没有版本 json，无法启动"))
            else:
                bad.append((name, "空目录"))
    for name, why in bad[:12]:
        info["found"].append((name, why))
        info["problems"].append(f"{name}：{why}")
    return info
