"""物品 id ↔ 中文名，让存档编辑里「填中文或从列表选，自动写英文 id」。

表从客户端自带的语言文件来：jar 里的 `assets/minecraft/lang/zh_cn.json`
（`item.minecraft.diamond_sword` → `钻石剑`），所以和玩家装的版本对得上、模组物品不会瞎猜。
有的整合包 jar 被精简掉 zh_cn，这时按版本号从 minecraft-assets 镜像拉一份（约 500 KB），
拉到的表缓存进 `<mc_dir>/.cache/items_<版本>.json`，之后离线也能用。
最后还有一张内置常用表兜底（没网、没 jar 时至少能按中文搜到常见物品）。
"""
from __future__ import annotations

import json
import os
import time
import urllib.parse
import urllib.request
import zipfile

MIRROR = ("https://raw.githubusercontent.com/InventivetalentDev/"
          "minecraft-assets/{v}/assets/minecraft/lang/zh_cn.json")
UA = "MorningLauncher/1.0 (items)"
_MEM: dict[str, dict[str, str]] = {}

# 内置兜底（中文 → id），只在完全拿不到语言文件时用
BUILTIN = {
    "钻石剑": "diamond_sword", "钻石镐": "diamond_pickaxe", "钻石斧": "diamond_axe",
    "钻石锹": "diamond_shovel", "钻石锄": "diamond_hoe", "下界合金剑": "netherite_sword",
    "下界合金镐": "netherite_pickaxe", "下界合金斧": "netherite_axe",
    "下界合金锹": "netherite_shovel", "铁剑": "iron_sword", "铁镐": "iron_pickaxe",
    "铁斧": "iron_axe", "石剑": "stone_sword", "木剑": "wooden_sword",
    "弓": "bow", "弩": "crossbow", "三叉戟": "trident", "盾牌": "shield",
    "箭": "arrow", "光灵箭": "spectral_arrow", "雪球": "snowball",
    "钻石": "diamond", "下界合金锭": "netherite_ingot", "铁锭": "iron_ingot",
    "金锭": "gold_ingot", "铜锭": "copper_ingot", "绿宝石": "emerald",
    "青金石": "lapis_lazuli", "红石": "redstone", "煤炭": "coal", "木炭": "charcoal",
    "石英": "quartz", "紫水晶碎片": "amethyst_shard", "下界之星": "nether_star",
    "末影之眼": "ender_eye", "末影珍珠": "ender_pearl", "烈焰棒": "blaze_rod",
    "恶魂之泪": "ghast_tear", "海晶碎片": "prismarine_shard", "海晶灯": "sea_lantern",
    "苹果": "apple", "金苹果": "golden_apple", "附魔金苹果": "enchanted_golden_apple",
    "面包": "bread", "熟牛肉": "cooked_beef", "生牛肉": "beef", "熟鸡肉": "cooked_chicken",
    "胡萝卜": "carrot", "金萝卜": "golden_carrot", "马铃薯": "potato", "烤马铃薯": "baked_potato",
    "南瓜派": "pumpkin_pie", "蛋糕": "cake", "糖": "sugar", "鸡蛋": "egg",
    "小麦": "wheat", "小麦种子": "wheat_seeds", "南瓜": "pumpkin", "西瓜": "melon",
    "牛奶桶": "milk_bucket", "水桶": "water_bucket", "岩浆桶": "lava_bucket",
    "空桶": "bucket", "书": "book", "成书": "written_book", "书与笔": "writable_book",
    "命名牌": "name_tag", "鞍": "saddle", "橡木船": "oak_boat", "矿车": "minecart",
    "火药": "gunpowder", "萤石粉": "glowstone_dust", "不死图腾": "totem_of_undying",
    "鞘翅": "elytra", "潜影盒": "shulker_box", "末影箱": "ender_chest",
    "信标": "beacon", "附魔台": "enchanting_table", "铁砧": "anvil",
    "命令方块": "command_block", "屏障": "barrier", "结构方块": "structure_block",
    "基岩": "bedrock", "石头": "stone", "圆石": "cobblestone", "泥土": "dirt",
    "草方块": "grass_block", "沙子": "sand", "沙砾": "gravel", "玻璃": "glass",
    "钻石块": "diamond_block", "金块": "gold_block", "铁块": "iron_block",
    "下界合金块": "netherite_block", "绿宝石块": "emerald_block",
    "橡木原木": "oak_log", "橡木木板": "oak_planks", "火把": "torch",
    "工作台": "crafting_table", "熔炉": "furnace", "箱子": "chest",
    "床": "red_bed", "TNT": "tnt", "末地传送门框架": "end_portal_frame",
    "下界传送门方块": "nether_portal", "海晶石": "prismarine", "海绵": "sponge",
}

# 需要转成物品 id 的语言键前缀（方块也算物品）
_PREFIXES = (("item.minecraft.", ""), ("block.minecraft.", ""))


def cache_dir(mc_dir: str) -> str:
    return os.path.join(mc_dir, ".cache")


def _table_from_lang(lang: dict) -> dict[str, str]:
    out: dict[str, str] = {}
    for key, zh in lang.items():
        if not isinstance(zh, str):
            continue
        for pre, _ in _PREFIXES:
            if key.startswith(pre):
                name = key[len(pre):]
                out["minecraft:" + name] = zh.strip()
                break
    return out


def _from_jar(path: str) -> dict[str, str]:
    try:
        with zipfile.ZipFile(path) as z:
            name = "assets/minecraft/lang/zh_cn.json"
            if name not in z.namelist():
                return {}
            return _table_from_lang(json.loads(z.read(name).decode("utf-8", "ignore")))
    except (OSError, ValueError, zipfile.BadZipFile):
        return {}


def _from_mirror(version: str, timeout: float = 8.0) -> dict[str, str]:
    if not version:
        return {}
    url = MIRROR.format(v=urllib.parse.quote(version))
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return _table_from_lang(json.loads(resp.read().decode("utf-8", "ignore")))
    except Exception:  # noqa: BLE001
        return {}


def _jar_for(mc_dir: str, version: str) -> str:
    if version:
        for cand in (os.path.join(mc_dir, "java_versions", version, version + ".jar"),
                     os.path.join(mc_dir, "versions", version, version + ".jar")):
            if os.path.isfile(cand) and os.path.getsize(cand) > 1024:
                return cand
    for sub in ("java_versions", "versions"):
        root = os.path.join(mc_dir, sub)
        if not os.path.isdir(root):
            continue
        jars = []
        for name in os.listdir(root):
            p = os.path.join(root, name, name + ".jar")
            if os.path.isfile(p) and os.path.getsize(p) > 1024:
                jars.append(p)
        if jars:
            jars.sort(key=os.path.getmtime, reverse=True)
            return jars[0]
    return ""


def builtin_table() -> dict[str, str]:
    return {"minecraft:" + iid: zh for zh, iid in BUILTIN.items()}


def cached(mc_dir: str, version: str = "") -> dict[str, str]:
    """只吃现成缓存（内存或 .cache/items_<版本>.json），绝不联网/解 jar。"""
    key = f"{os.path.abspath(mc_dir)}|{version}"
    if key in _MEM:
        return _MEM[key]
    path = os.path.join(cache_dir(mc_dir), f"items_{version or 'any'}.json")
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    if isinstance(data, dict) and data:
        _MEM[key] = data
        return data
    return {}


def table(mc_dir: str, version: str = "", log=None, allow_net: bool = True) -> dict[str, str]:
    """id → 中文名。带缓存，同一版本只解析一次。"""
    log = log or (lambda *_a, **_k: None)
    key = f"{os.path.abspath(mc_dir)}|{version}"
    if key in _MEM:
        return _MEM[key]

    cdir = cache_dir(mc_dir)
    cache = os.path.join(cdir, f"items_{version or 'any'}.json")
    if os.path.isfile(cache):
        try:
            with open(cache, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and data:
                _MEM[key] = data
                return data
        except (OSError, ValueError):
            pass

    tbl: dict[str, str] = {}
    jar = _jar_for(mc_dir, version)
    if jar:
        tbl = _from_jar(jar)
        if tbl:
            log(f"[物品] 从客户端 jar 读到 {len(tbl)} 个名字")
    if not tbl and allow_net:
        tbl = _from_mirror(version)
        if tbl:
            log(f"[物品] 从镜像读到 {len(tbl)} 个名字（{version}）")
    if not tbl:
        tbl = builtin_table()
        log("[物品] 没有语言文件，用内置常用表", "dim")

    # 补内置（镜像/旧版本可能缺个别新物品）
    for iid, zh in builtin_table().items():
        tbl.setdefault(iid, zh)
    try:
        os.makedirs(cdir, exist_ok=True)
        with open(cache, "w", encoding="utf-8") as f:
            json.dump(tbl, f, ensure_ascii=False)
    except OSError:
        pass
    _MEM[key] = tbl
    return tbl


def search(tbl: dict[str, str], term: str, limit: int = 60) -> list[tuple[str, str]]:
    """按中文名或 id 片段搜，中文名开头命中的排前面。"""
    term = (term or "").strip().lower()
    rows = []
    for iid, zh in tbl.items():
        short = iid.split(":", 1)[-1]
        hay = (zh + " " + short).lower()
        if not term or term in hay:
            rank = 0 if zh.lower().startswith(term) else (1 if term in zh.lower() else 2)
            rows.append((rank, zh, iid))
        if len(rows) > 4000:
            break
    rows.sort(key=lambda r: (r[0], len(r[1]), r[1]))
    return [(iid, zh) for _r, zh, iid in rows[:limit]]


def resolve(tbl: dict[str, str], text: str) -> str:
    """把用户输入变成 `minecraft:xxx`：中文全名 / 中文片段唯一命中 / 英文 id。

    中文片段命中多个（比如只打「剑」）就不猜，返回空串，让界面提示去列表里选——
    瞎猜成「铜剑」比让用户多点一下更坑。
    """
    text = (text or "").strip()
    if not text:
        return ""
    low = text.lower()
    if ":" in low:
        return low
    for iid, zh in tbl.items():            # 中文全名
        if zh == text:
            return iid
    cand = "minecraft:" + low.replace(" ", "_")   # 英文 id
    if cand in tbl:
        return cand
    if all(ord(ch) < 128 for ch in text):          # 纯英文但不是已知 id：原样交给上层
        return cand
    hits = [iid for iid, zh in tbl.items() if text in zh]
    if len(hits) == 1:
        return hits[0]
    return ""
