"""地图编辑器的「存档来源」清单：哪个游戏（实例）的哪一份 saves。

Java 版每个实例一个游戏目录：开了版本隔离的在实例目录里，没隔离的与 .minecraft/saves 共用，
所以这里会给出「公共存档目录」+ 每个隔离实例各一条，界面上可以直接选是哪个游戏的存档。

基岩版每个实例一份 com.mojang/minecraftWorlds；商店安装版（包族）另算一条；启动器自己
托管的数据目录（.minecraft/bedrock_data）也会浅扫一遍。

只做浅探测，任何异常都当「没有」，绝不抛给界面。
"""
from __future__ import annotations

import os

from . import bedrock, instances, mapedit as ME, worlds

MAX_DEPTH = 8            # bedrock_data 下面能埋到 7 层（Roaming/<包>/Users/Shared/games/com.mojang/minecraftWorlds）
MAX_VISITS = 4000        # 浅扫时最多看这么多目录，防止有人把整个盘挂进来


def _norm(path: str) -> str:
    try:
        return os.path.normcase(os.path.abspath(path)) if path else ""
    except (OSError, ValueError):
        return ""


def _isdir(path: str) -> bool:
    try:
        return bool(path) and os.path.isdir(path)
    except OSError:
        return False


def _subdirs(path: str) -> int:
    """数一数目录下有几个子目录（存档数量，不读 level.dat，快）。"""
    try:
        return sum(1 for n in os.listdir(path) if os.path.isdir(os.path.join(path, n)))
    except OSError:
        return 0


def _isfile(path: str) -> bool:
    try:
        return bool(path) and os.path.isfile(path)
    except OSError:
        return False


def world_count(saves: str) -> int:
    """存档目录里有几个能认的世界（带 level.dat 或 db 的子目录），跟列表里真扫出来的对齐；
    一个都认不出但确实有子目录（没生成完的半成品）时按子目录数算，不吞掉。"""
    try:
        names = os.listdir(saves) if saves and os.path.isdir(saves) else []
    except OSError:
        return 0
    dirs = 0
    good = 0
    for n in names:
        if n.startswith("."):
            continue
        p = os.path.join(saves, n)
        if not _isdir(p):
            continue
        dirs += 1
        if _isfile(os.path.join(p, "level.dat")) or _isdir(os.path.join(p, "db")):
            good += 1
    return good if good else dirs


# ---------------------------------------------------------------- Java

def java_sources(mc_dir: str, cfg=None, versions: list[dict] | None = None) -> list[dict]:
    """Java 版的所有存档来源：公共目录 + 每个隔离实例。"""
    mc = mc_dir or ""
    public = os.path.join(mc, "saves") if mc else ""
    out: list[dict] = []
    shared_vids: list[str] = []
    insts: list[dict] = []
    if mc:
        try:
            insts = instances.list_instances(mc, cfg, versions) or []
        except Exception:  # noqa: BLE001
            insts = []
    for inst in insts:
        vid = str(inst.get("id") or "")
        if not vid:
            continue
        try:
            saves = instances.saves_root(mc, cfg, vid)
        except Exception:  # noqa: BLE001
            continue
        if _norm(saves) == _norm(public):
            shared_vids.append(vid)
            continue
        name = str(inst.get("name") or vid)
        out.append({
            "key": f"java:{vid}",
            "platform": "java",
            "vid": vid,
            "label": f"{name}（版本隔离）",
            "short": name,
            "saves": saves,
            "root": str(inst.get("game_dir") or mc),
            "isolated": True,
            "exists": _isdir(saves),
            "note": "实例自己的存档，别的版本看不到",
        })
    out.sort(key=lambda s: (s.get("short") or "").lower())
    out.insert(0, {
        "key": "java:shared",
        "platform": "java",
        "vid": "",
        "label": "公共存档目录（.minecraft/saves，不隔离）",
        "short": "公共目录",
        "saves": public,
        "root": mc,
        "isolated": False,
        "exists": _isdir(public),
        "shared_vids": shared_vids,
        "note": "没开版本隔离的版本共用这一份",
    })
    for src in out:
        src["count"] = _subdirs(src.get("saves") or "")
    return out


# ---------------------------------------------------------------- 基岩

def _bedrock_data_roots(mc_dir: str) -> list[str]:
    """启动器托管 / 迁移过的基岩数据目录里找 minecraftWorlds（浅扫）。"""
    found: list[str] = []
    base = os.path.join(mc_dir or "", "bedrock_data") if mc_dir else ""
    if not _isdir(base):
        return found
    stack = [(base, 0)]
    visits = 0
    while stack:
        cur, depth = stack.pop()
        visits += 1
        if visits > MAX_VISITS:
            break
        try:
            names = os.listdir(cur)
        except OSError:
            continue
        for name in names:
            sub = os.path.join(cur, name)
            if not _isdir(sub):
                continue
            if name.lower() == "minecraftworlds":
                found.append(sub)
                continue
            if depth + 1 < MAX_DEPTH:
                stack.append((sub, depth + 1))
    return found


def _bed_user_tag(comj: str) -> str:
    """com.mojang 在 Users\\<谁>\\games 下面时给个称呼：共享空间 / 账号存档；不是这种布局返回空串。"""
    try:
        parts = os.path.normpath(comj).split(os.sep)
    except (OSError, ValueError):
        return ""
    low = [p.lower() for p in parts]
    for i, part in enumerate(low[:-1]):
        if part == "users":
            u = parts[i + 1] if i + 1 < len(parts) else ""
            if not u:
                return ""
            return "共享空间" if u.lower() == "shared" else "账号存档"
    return ""


def bedrock_sources(bed_instances: list[dict] | None = None, mc_dir: str = "",
                    store_family: str = "", cfg=None) -> list[dict]:
    """基岩版的所有存档来源：每个实例（按版本隔离开关找它自己的目录）+ 商店安装版 + 共享数据目录。"""
    out: list[dict] = []
    seen: set[str] = set()

    def add(key: str, label: str, saves: str, root: str, note: str,
            short: str = "", isolated: bool = True) -> None:
        n = _norm(saves)
        if not n or n in seen:
            return
        seen.add(n)
        out.append({
            "key": key, "platform": "bedrock", "vid": "",
            "label": label, "short": short or label,
            "saves": saves, "root": root, "isolated": bool(isolated),
            "exists": _isdir(saves), "note": note,
        })

    for inst in bed_instances or []:
        path = str(inst.get("path") or "")
        if not path:
            continue
        name = os.path.basename(path.rstrip("\\/")) or str(inst.get("instance") or "基岩实例")
        ver = str(inst.get("version") or "")
        head = name if (not ver or ver == name) else f"{name} · {ver}"
        try:
            isolate = bedrock.is_isolated(cfg, path)
        except Exception:  # noqa: BLE001
            isolate = True
        tag = "版本隔离" if isolate else "共享存档"
        note = ("这个实例自己的世界（开了版本隔离，别的实例看不到）" if isolate
                else "跟别的实例共用的启动器存档目录（版本隔离关着）")
        try:
            comjs = bedrock.instance_comj_dirs(path, isolate)
        except Exception:  # noqa: BLE001
            comjs = []
        # 只列真有 minecraftWorlds 的 com.mojang（隔离目录里可能还带个只有缓存文件的 games\com.mojang）；
        # 一个都没有就留第一条当占位（0 个存档，提示还没进过游戏）。
        with_worlds = [c for c in comjs if _isdir(os.path.join(c, "minecraftWorlds"))]
        pick = with_worlds or comjs[:1]
        used: dict[str, int] = {}
        for i, comj in enumerate(pick):
            saves = os.path.join(comj, "minecraftWorlds")
            user = _bed_user_tag(comj)
            if i == 0:
                label = f"{head}（{tag}）"
                key = f"bed:{_norm(path)}"
                short = name
            else:
                extra = user or "其他目录"
                used[extra] = used.get(extra, 0) + 1
                n_dup = used[extra]
                label = f"{head}（{tag} · {extra}{f' {n_dup}' if n_dup > 1 else ''}）"
                key = f"bed:{_norm(path)}#{_norm(comj)}"
                short = f"{name} {extra}"
            add(key, label, saves, path, note, short, isolated=isolate)

    # 商店安装版（按包族名找 com.mojang）
    for family, tag in ((store_family, "商店安装版"),
                        ("Microsoft.MinecraftUWP_8wekyb3d8bbwe", "商店安装版"),
                        ("Microsoft.MinecraftWindowsBeta_8wekyb3d8bbwe", "商店测试版")):
        if not family:
            continue
        try:
            comj = bedrock.comj_dir("", family)
        except Exception:  # noqa: BLE001
            comj = ""
        if comj:
            add(f"bed:store:{family}", f"{tag}（{family.split('_')[0]}）",
                os.path.join(comj, "minecraftWorlds"), comj,
                "系统里就地安装的那一份世界", tag)

    for saves in _bedrock_data_roots(mc_dir):
        if _subdirs(saves) <= 0:
            continue              # 空的残留目录（比如预览版留下的空壳）不往列表里塞
        comj = os.path.dirname(saves)
        utag = _bed_user_tag(comj)
        add(f"bed:local:{_norm(saves)}",
            "共享数据目录（不隔离）" + (f" · {utag}" if utag else ""),
            saves, comj, "启动器共享的基岩数据目录：关掉版本隔离时各实例共用这一份",
            "共享数据目录", isolated=False)
    out.sort(key=lambda s: (s.get("short") or "").lower())
    for src in out:
        src["count"] = world_count(src.get("saves") or "")
    return out


# ---------------------------------------------------------------- 汇总

def all_sources(mc_dir: str, cfg=None, versions: list[dict] | None = None,
                bed_instances: list[dict] | None = None,
                store_family: str = "") -> list[dict]:
    out = java_sources(mc_dir, cfg, versions)
    out += bedrock_sources(bed_instances, mc_dir, store_family, cfg=cfg)
    for src in out:
        src["count"] = world_count(src.get("saves") or "")
    return out


def find_source(sources: list[dict], key: str) -> dict | None:
    for src in sources or []:
        if src.get("key") == key:
            return src
    return None


def worlds_of(src: dict, with_size: bool = False) -> list[dict]:
    """某个来源下的世界列表。"""
    path = str((src or {}).get("saves") or "")
    if not path:
        return []
    try:
        return worlds.scan(path, str(src.get("platform") or "java"), with_size=with_size)
    except Exception:  # noqa: BLE001
        return []


def dims_for(world_dir: str, platform: str) -> list[dict]:
    """这个存档有哪些维度。基岩要整库扫描才准，这里返回 available=None（未知，让编辑器试）。"""
    out: list[dict] = []
    for key, label in ME.DIMS:
        if platform == "java":
            ok = ME.java_dim_available(world_dir, key)
        else:
            ok = None
        out.append({"key": key, "label": label, "available": ok})
    return out
