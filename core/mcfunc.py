# -*- coding: utf-8 -*-
"""把地图编辑器的改动导出成基岩版行为包里的 .mcfunction，再用游戏自己的命令刷进世界。

为什么这么做：基岩版客户端没有 Fabric 那样的模组装载器，外部程序不能直接改运行中的世界。
但游戏自己执行 `/setblock` 是合法的、立即生效的 —— 所以让编辑器生成函数文件，游戏跑一遍，
就等于"实时编辑"，不用退出世界、不用挂起进程、也不会跟存档写盘打架。

流程：
    ensure_pack(comj)        建好 behavior_packs/ml_bridge（manifest + functions/ml/）
    register_pack(world)     把包注册进这个世界的 world_behavior_packs.json（首次要重进世界）
    write_changes(world, ...) 把改动写成 ml/apply1.mcfunction、apply2...
    （然后由 winkey 帮游戏把它们执行掉）
"""
from __future__ import annotations

import json
import os
import re

# 包 id 固定，别每次随机，否则世界配置里会堆一堆重复项
PACK_ID = "6d1f7b52-1c4a-4c1e-9a1e-3c5d5f0a71b1"
MODULE_ID = "b3a1e8c4-52d7-4a6b-9c33-71f0a2d4e5f6"
PACK_NAME = "ml_bridge"
PACK_TITLE = "MorningLauncher 编辑桥"
PACK_VER = [1, 0, 0]
MIN_ENGINE = [1, 21, 0]

# 一条函数里最多塞多少条 setblock。基岩版 functioncommandlimit 默认 10000，
# 保守取 6000：留出余量，也给游戏一点喘息时间，不至于一瞬间卡死。
CHUNK = 6000

# Java 名 → 基岩名（只列真的不一样的，其余同名）
_BED_ALIAS = {
    "grass_block": "grass_block",
    "short_grass": "short_grass",
    "tall_grass": "tallgrass",
    "fern": "fern",
    "large_fern": "double_plant",
    "oak_slab": "oak_slab",
    "cobweb": "web",
    "lily_pad": "waterlily",
    "melon": "melon_block",
    "snow_block": "snow",
    "snow": "snow_layer",
    "bricks": "brick_block",
    "nether_bricks": "nether_brick",
    "terracotta": "hardened_clay",
    "dirt_path": "grass_path",
    "magma_block": "magma",
    "slime_block": "slime",
    "melon_slice": "melon_slice",
    "oak_fence_gate": "fence_gate",
    "redstone_wire": "redstone_wire",
    "wall_torch": "torch",
    "soul_wall_torch": "soul_torch",
}

_ID_RE = re.compile(r"[^a-z0-9_:/\.\-]")


def comj_of(world_dir: str) -> str:
    """从存档目录反推出 com.mojang：<comj>/minecraftWorlds/<世界>。"""
    world_dir = os.path.normpath(world_dir or "")
    parent = os.path.dirname(world_dir)
    if os.path.basename(parent).lower() == "minecraftworlds":
        return os.path.dirname(parent)
    return ""


def pack_dir(comj: str) -> str:
    return os.path.join(comj, "behavior_packs", PACK_NAME)


def _manifest() -> dict:
    return {
        "format_version": 2,
        "header": {
            "name": PACK_TITLE,
            "description": "MorningLauncher 地图编辑器用来把改动刷进世界的桥",
            "uuid": PACK_ID,
            "version": list(PACK_VER),
            "min_engine_version": list(MIN_ENGINE),
        },
        "modules": [{
            "type": "data",
            "uuid": MODULE_ID,
            "version": list(PACK_VER),
        }],
    }


def ensure_pack(comj: str) -> str:
    """把行为包和目录结构备好（幂等），返回包目录。"""
    if not comj:
        raise ValueError("找不到 com.mojang 目录")
    root = pack_dir(comj)
    funcs = os.path.join(root, "functions", "ml")
    os.makedirs(funcs, exist_ok=True)
    mp = os.path.join(root, "manifest.json")
    want = _manifest()
    cur = None
    try:
        with open(mp, encoding="utf-8") as f:
            cur = json.load(f)
    except Exception:  # noqa: BLE001
        cur = None
    if cur != want:
        with open(mp, "w", encoding="utf-8") as f:
            json.dump(want, f, ensure_ascii=False, indent=2)
    return root


def is_registered(world_dir: str) -> bool:
    p = os.path.join(world_dir, "world_behavior_packs.json")
    try:
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:  # noqa: BLE001
        return False
    if isinstance(data, dict):          # 有的版本整个文件是一个对象
        data = [data]
    for it in data or []:
        if isinstance(it, dict) and str(it.get("pack_id", "")).lower() == PACK_ID:
            return True
    return False


def register_pack(world_dir: str) -> bool:
    """把包写进世界的启用列表。返回 True 表示这次是新注册（需要重进世界才生效）。"""
    if is_registered(world_dir):
        return False
    p = os.path.join(world_dir, "world_behavior_packs.json")
    data = []
    try:
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:  # noqa: BLE001
        data = []
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        data = []
    data = [it for it in data if isinstance(it, dict)]
    data.append({"pack_id": PACK_ID, "version": list(PACK_VER)})
    with open(p, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return True


def bed_id(block: str) -> str:
    """把编辑器里的方块名换成基岩版 setblock 能认的名字。"""
    if not block:
        return "minecraft:air"
    b = str(block).strip()
    if b.startswith("minecraft:"):
        b = b[len("minecraft:"):]
    b = _BED_ALIAS.get(b, b)
    b = _ID_RE.sub("", b)
    return "minecraft:" + b


def commands_for(changes) -> list[str]:
    """changes: {(x, y, z): block} → 一串 setblock 命令（按 y 从低到高，先铺底再盖上面）。"""
    items = sorted(changes.items(), key=lambda kv: (kv[0][1], kv[0][0], kv[0][2]))
    out = []
    for (x, y, z), block in items:
        out.append(f"setblock {int(x)} {int(y)} {int(z)} {bed_id(block)}")
    return out


def write_changes(world_dir: str, changes, chunk: int = CHUNK) -> list[str]:
    """把改动切成若干函数文件写进行为包，返回要执行的命令（/function ml/applyN）。"""
    comj = comj_of(world_dir)
    root = ensure_pack(comj)
    funcs = os.path.join(root, "functions", "ml")
    # 先清掉上一轮的旧分块，免得文件越堆越多
    for name in os.listdir(funcs):
        if name.startswith("apply") and name.endswith(".mcfunction"):
            try:
                os.remove(os.path.join(funcs, name))
            except OSError:
                pass
    cmds = commands_for(changes)
    if not cmds:
        return []
    runs: list[str] = []
    chunk = max(1, int(chunk))
    for i in range(0, len(cmds), chunk):
        part = cmds[i:i + chunk]
        name = f"apply{i // chunk + 1}"
        with open(os.path.join(funcs, name + ".mcfunction"), "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(part) + "\n")
        runs.append(f"/function ml/{name}")
    return runs


def pending_files(world_dir: str) -> list[str]:
    """包里现在有哪些 apply 分块（诊断用）。"""
    comj = comj_of(world_dir)
    funcs = os.path.join(pack_dir(comj), "functions", "ml")
    if not os.path.isdir(funcs):
        return []
    return sorted(n for n in os.listdir(funcs) if n.startswith("apply") and n.endswith(".mcfunction"))


def clear_functions(world_dir: str) -> None:
    comj = comj_of(world_dir)
    funcs = os.path.join(pack_dir(comj), "functions", "ml")
    if not os.path.isdir(funcs):
        return
    for n in os.listdir(funcs):
        if n.endswith(".mcfunction"):
            try:
                os.remove(os.path.join(funcs, n))
            except OSError:
                pass
