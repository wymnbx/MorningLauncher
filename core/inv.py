"""存档里的玩家数据：物品栏、附魔、状态。

Java 存单人存档（level.dat 里内嵌 Data.Player）；基岩存在 world/db 这个
LevelDB 里的 ~local_player（小端 NBT）。

写回流程：Java 先复制 level.dat.bak-<时间> 再整体替换；基岩先整库复制一份
db.bak-<时间>，再把改动作为一条 WriteBatch 追加到 WAL，让游戏下次启动自己
回放——不重写 .ldb，所以改坏了最多是这条改动不生效，不会把存档弄坏。
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time

from . import bdb, nbttree, proc, worldedit
from .nbttree import Tag
from .nbt import (NbtError, TAG_BYTE, TAG_BYTE_ARRAY, TAG_COMPOUND, TAG_DOUBLE,
                  TAG_FLOAT, TAG_INT, TAG_INT_ARRAY, TAG_LIST, TAG_LONG,
                  TAG_LONG_ARRAY, TAG_SHORT, TAG_STRING)

# 附魔：数字 id（1.20.4 及以前）与名字（1.20.5 起）
ENCHANTS = {
    0: "protection", 1: "fire_protection", 2: "feather_falling", 3: "blast_protection",
    4: "projectile_protection", 5: "respiration", 6: "aqua_affinity", 7: "thorns",
    8: "depth_strider", 9: "frost_walker", 10: "binding_curse", 11: "soul_speed",
    12: "swift_sneak", 16: "sharpness", 17: "smite", 18: "bane_of_arthropods",
    19: "knockback", 20: "fire_aspect", 21: "looting", 22: "sweeping",
    23: "efficiency", 24: "silk_touch", 25: "unbreaking", 26: "fortune",
    27: "power", 28: "punch", 29: "flame", 30: "infinity", 31: "luck_of_the_sea",
    32: "lure", 33: "loyalty", 34: "impaling", 35: "riptide", 36: "channeling",
    37: "mending", 38: "vanishing_curse", 39: "multishot", 40: "quick_charge",
    41: "piercing",
}
ENCHANT_NAMES = {
    "protection": "保护", "fire_protection": "火焰保护", "feather_falling": "摔落缓冲",
    "blast_protection": "爆炸保护", "projectile_protection": "弹射物保护",
    "respiration": "水下呼吸", "aqua_affinity": "水下速掘", "thorns": "荆棘",
    "depth_strider": "深海探索者", "frost_walker": "冰霜行者",
    "binding_curse": "绑定诅咒", "soul_speed": "灵魂疾行", "swift_sneak": "迅捷潜行",
    "sharpness": "锋利", "smite": "亡灵杀手", "bane_of_arthropods": "节肢杀手",
    "knockback": "击退", "fire_aspect": "火焰附加", "looting": "抢夺",
    "sweeping": "横扫之刃", "efficiency": "效率", "silk_touch": "精准采集",
    "unbreaking": "耐久", "fortune": "时运", "power": "力量", "punch": "冲击",
    "flame": "火矢", "infinity": "无限", "luck_of_the_sea": "海之眷顾", "lure": "饵钓",
    "loyalty": "忠诚", "impaling": "穿刺", "riptide": "激流", "channeling": "引雷",
    "mending": "经验修补", "vanishing_curse": "消失诅咒", "multishot": "多重射击",
    "quick_charge": "快速装填", "piercing": "穿透",
}

# 基岩版的附魔数字 id 跟 Java 完全是两套编号：16 在基岩是精准采集、在 Java 是锋利，
# 9 在基岩是锋利。写基岩存档必须用这张表，用错了就是「写锋利出来变精准采集」。
BED_ENCHANTS = {
    0: "protection", 1: "fire_protection", 2: "feather_falling", 3: "blast_protection",
    4: "projectile_protection", 5: "thorns", 6: "respiration", 7: "depth_strider",
    8: "aqua_affinity", 9: "sharpness", 10: "smite", 11: "bane_of_arthropods",
    12: "knockback", 13: "fire_aspect", 14: "looting", 15: "efficiency",
    16: "silk_touch", 17: "unbreaking", 18: "fortune", 19: "power", 20: "punch",
    21: "flame", 22: "infinity", 23: "luck_of_the_sea", 24: "lure",
    25: "frost_walker", 26: "mending", 27: "binding_curse", 28: "vanishing_curse",
    29: "impaling", 30: "riptide", 31: "loyalty", 32: "channeling",
    33: "multishot", 34: "piercing", 35: "quick_charge", 36: "soul_speed",
    37: "swift_sneak",
}
BED_ENCH_IDS = {name: num for num, name in BED_ENCHANTS.items()}

# 常见物品的中文名（查不到就显示原 id，不影响编辑）
ITEM_NAMES = {
    "diamond": "钻石", "diamond_sword": "钻石剑", "diamond_pickaxe": "钻石镐",
    "diamond_axe": "钻石斧", "diamond_shovel": "钻石锹", "diamond_hoe": "钻石锄",
    "diamond_helmet": "钻石头盔", "diamond_chestplate": "钻石胸甲",
    "diamond_leggings": "钻石护腿", "diamond_boots": "钻石靴",
    "netherite_ingot": "下界合金锭", "netherite_sword": "下界合金剑",
    "netherite_pickaxe": "下界合金镐", "netherite_chestplate": "下界合金胸甲",
    "iron_ingot": "铁锭", "iron_sword": "铁剑", "iron_pickaxe": "铁镐",
    "gold_ingot": "金锭", "golden_apple": "金苹果", "enchanted_golden_apple": "附魔金苹果",
    "apple": "苹果", "bread": "面包", "cooked_beef": "牛排", "carrot": "胡萝卜",
    "ender_pearl": "末影珍珠", "blaze_rod": "烈焰棒", "nether_star": "下界之星",
    "elytra": "鞘翅", "totem_of_undying": "不死图腾", "shulker_shell": "潜影壳",
    "emerald": "绿宝石", "redstone": "红石", "coal": "煤炭", "charcoal": "木炭",
    "stick": "木棍", "oak_log": "橡木原木", "cobblestone": "圆石", "dirt": "泥土",
    "stone": "石头", "grass_block": "草方块", "torch": "火把", "bucket": "桶",
    "water_bucket": "水桶", "lava_bucket": "岩浆桶", "bow": "弓", "arrow": "箭",
    "crossbow": "弩", "trident": "三叉戟", "shield": "盾牌", "flint_and_steel": "打火石",
    "book": "书", "writable_book": "书与笔", "written_book": "成书",
    "enchanted_book": "附魔书", "experience_bottle": "附魔之瓶", "saddle": "鞍",
    "name_tag": "命名牌", "map": "地图", "compass": "指南针", "clock": "钟",
    "bedrock": "基岩", "obsidian": "黑曜石", "netherrack": "下界岩", "end_stone": "末地石",
}

GAMEMODE_NAMES = {0: "生存", 1: "创造", 2: "冒险", 3: "旁观"}
DIM_NAMES = {
    "minecraft:overworld": "主世界", "minecraft:the_nether": "下界",
    "minecraft:the_end": "末地", "overworld": "主世界", "nether": "下界", "the_end": "末地",
}


class InvError(Exception):
    pass


def item_label(item_id: str) -> str:
    raw = (item_id or "").split(":")[-1]
    zh = ITEM_NAMES.get(raw)
    return f"{zh}（{raw}）" if zh else raw


def enchant_label(name: str) -> str:
    return ENCHANT_NAMES.get(name, name)


def enchant_name(raw) -> tuple[str, bool]:
    """返回 (名字, 是否是数字 id 的老格式)。"""
    if isinstance(raw, Tag):
        if raw.type == TAG_SHORT or raw.type == 2:      # TAG_Short
            num = raw.as_int(0)
            return ENCHANTS.get(num, f"unknown_{num}"), True
        return raw.as_text(), False
    if isinstance(raw, int):
        return ENCHANTS.get(raw, f"unknown_{raw}"), True
    return str(raw), False


def _player(root: Tag, platform: str) -> Tag | None:
    if platform != "java":
        return None
    data = worldedit._node(root, "Data")
    if data is None:
        return None
    return worldedit._node(data, "Player")


# ---------------------------------------------------------------- 列表小工具
def _list_items(tag: Tag | None) -> list:
    """nbttree 的列表值是 (元素类型, 列表) 二元组，这里统一取出元素。"""
    if tag is None or tag.type != TAG_LIST:
        return []
    v = tag.value
    return list(v[1] or []) if isinstance(v, tuple) else list(v or [])


def _set_list_items(tag: Tag, items: list, elem: int = TAG_COMPOUND) -> None:
    et = tag.value[0] if isinstance(tag.value, tuple) else elem
    tag.value = (et or elem, list(items))


# ---------------------------------------------------------------- 基岩版
BED_PLAYER_KEY = b"~local_player"


def _bed_db(world_dir: str) -> str:
    db = os.path.join(world_dir, "db")
    if not os.path.isdir(db):
        raise InvError("这个存档里没有 db 目录，不是基岩存档")
    return db


def _bed_player(world_dir: str) -> tuple[Tag | None, str]:
    db = _bed_db(world_dir)
    raw = bdb.get(db, BED_PLAYER_KEY)
    if not raw:
        return None, db
    try:
        tag, _used = nbttree.parse_payload(raw, little=True)
    except NbtError as e:
        raise InvError(f"db 里的玩家数据读不出来：{e}") from e
    return tag, db


def _bed_read_items(tag: Tag | None, kind: str) -> list[dict]:
    out: list[dict] = []
    for one in _list_items(tag):
        if one.type != TAG_COMPOUND:
            continue
        name = one.value.get("Name")
        iid = name.as_text() if name is not None else ""
        if not iid or iid == "minecraft:air":
            continue
        cnt = one.value.get("Count")
        count = cnt.as_int(1) if cnt is not None else 1
        slot = one.value.get("Slot")
        s = slot.as_int(0) if slot is not None else 0
        ench: list[dict] = []
        custom = ""
        tagc = one.value.get("tag")
        if tagc is not None and tagc.type == TAG_COMPOUND:
            for ee in _list_items(tagc.value.get("ench")):
                if ee.type != TAG_COMPOUND:
                    continue
                eid = ee.value.get("id")
                lvl = ee.value.get("lvl")
                if eid is None:
                    continue
                num = eid.as_int(0)
                ename = BED_ENCHANTS.get(num, f"unknown_{num}")
                ench.append({"id": ename, "name": enchant_label(ename),
                             "lvl": lvl.as_int(1) if lvl is not None else 1, "old": True})
            disp = tagc.value.get("display")
            if disp is not None and disp.type == TAG_COMPOUND:
                nm = disp.value.get("Name")
                if nm is not None:
                    custom = nm.as_text()
        out.append({"slot": s, "id": iid, "count": count,
                    "label": item_label(iid), "custom": custom,
                    "enchants": ench, "kind": kind})
    return sorted(out, key=lambda r: r["slot"])


def _bed_make_item(slot: int, iid: str, count: int, enchants: list[dict],
                   custom: str) -> Tag:
    iid = (iid or "").strip()
    if not iid:
        raise InvError("物品 id 不能为空")
    if ":" not in iid:
        iid = "minecraft:" + iid
    body: dict = {"Count": nbttree.byte(max(1, min(127, int(count)))), "Damage": nbttree.short(0),
                  "Name": nbttree.string(iid), "Slot": nbttree.byte(int(slot)),
                  "WasPickedUp": nbttree.byte(0)}
    inner: dict = {}
    rows = []
    rev = BED_ENCH_IDS          # 基岩的编号表，别用 Java 的 ENCHANTS
    for one in enchants:
        name = str(one.get("id") or "").strip()
        if not name:
            continue
        rows.append(nbttree.compound({
            "id": nbttree.short(rev.get(name, 0)),
            "lvl": nbttree.short(max(1, min(32767, int(one.get("lvl") or 1)))),
        }))
    if custom:
        inner["display"] = nbttree.compound({"Name": nbttree.string(custom)})
    if rows:
        inner["ench"] = nbttree.list_tag(TAG_COMPOUND, rows)
    if inner:
        body["tag"] = nbttree.compound(inner)
    return nbttree.compound(body)


def _bed_backup(db: str) -> str:
    ts = time.strftime("%Y%m%d-%H%M%S")
    dest = f"{db}.bak-{ts}"
    if os.path.isdir(dest):
        shutil.rmtree(dest, ignore_errors=True)
    shutil.copytree(db, dest)
    return dest


def _bed_running() -> bool:
    """基岩版进程真的在跑吗 —— 开着游戏改 db 会被游戏覆盖，必须拦下来。

    注意 UWP 关掉以后还会留几个 1 MB 的空壳进程，不能一看见进程名就拦；
    只认占用内存超过 150 MB 的那个（真在跑的时候是 1 GB 上下）。
    """
    try:
        out = proc.run(["tasklist", "/FI", "IMAGENAME eq Minecraft.Windows.exe",
                        "/FO", "CSV", "/NH"],
                       capture_output=True, text=True, errors="replace", timeout=10).stdout or ""
    except (OSError, subprocess.SubprocessError):
        return False
    for line in out.splitlines():
        if "Minecraft.Windows" not in line:
            continue
        cells = [c.strip().strip('"') for c in line.split('","')]
        mem = cells[-1].upper().replace("K", "").replace(",", "").strip() if cells else ""
        try:
            if int(float(mem)) >= 150_000:
                return True
        except ValueError:
            continue
    return False


def _bed_write(db: str, raw: bytes) -> str:
    """写玩家数据并当场回读校验；写不进就报错，不要假装成功。"""
    if _bed_running():
        raise InvError("基岩版还开着，先把游戏关掉再改 —— 游戏运行时会把 db 盖回去。")
    path = bdb.append_put(db, BED_PLAYER_KEY, raw)
    got = bdb.get(db, BED_PLAYER_KEY)
    if got != raw:
        raise InvError(f"写进 {os.path.basename(path)} 了，但回读对不上："
                       f"读回 {len(got or b'')} 字节，应为 {len(raw)} 字节。"
                       "先确认游戏已完全退出再重试。")
    return path


def _bed_set_item(world_dir: str, slot: int, iid: str, count: int,
                  enchants: list[dict], custom: str) -> dict:
    player, db = _bed_player(world_dir)
    if player is None:
        raise InvError("这个存档里还没写玩家数据（游戏里进去过一次再来改）")
    lst = player.value.get("Inventory")
    if lst is None or lst.type != TAG_LIST:
        lst = nbttree.list_tag(TAG_COMPOUND, [])
        player.value["Inventory"] = lst
    keep = [one for one in _list_items(lst)
            if not (one.type == TAG_COMPOUND
                    and (one.value.get("Slot").as_int(-1) if one.value.get("Slot") else -1) == slot)]
    if iid:
        keep.append(_bed_make_item(slot, iid, count, enchants or [], custom))
    _set_list_items(lst, keep)
    raw = nbttree.dump_payload(player, little=True)
    bak = _bed_backup(db)
    log = _bed_write(db, raw)
    return {"slot": slot, "backup": bak, "log": os.path.basename(log)}


def _read_enchants(tag: Tag | None) -> list[dict]:
    out: list[dict] = []
    if tag is None or tag.type != TAG_LIST:
        return out
    old = True
    for one in _list_items(tag):
        if one.type != TAG_COMPOUND:
            continue
        name = None
        for key in ("id", "Id"):
            node = one.value.get(key)
            if node is not None:
                name, was_num = enchant_name(node)
                old = was_num
                break
        lvl = one.value.get("lvl") or one.value.get("Level") or one.value.get("Lvl")
        if name:
            out.append({"id": name, "name": enchant_label(name),
                        "lvl": lvl.as_int(1) if lvl is not None else 1, "old": old})
    return out


def _tag_to_py(tag: Tag | None):
    """NBT 标签 → 普通 Python 值（给界面 JSON 框用，可原样写回）。"""
    if tag is None:
        return None
    t = tag.type
    if t == TAG_COMPOUND:
        return {k: _tag_to_py(v) for k, v in tag.value.items()}
    if t == TAG_LIST:
        return [_tag_to_py(v) for v in _list_items(tag)]
    if t in (TAG_BYTE_ARRAY, TAG_INT_ARRAY, TAG_LONG_ARRAY):
        return list(tag.value)
    if t == TAG_STRING:
        return tag.as_text()
    if t in (TAG_BYTE, TAG_SHORT, TAG_INT, TAG_LONG):
        return int(tag.value)
    if t in (TAG_FLOAT, TAG_DOUBLE):
        return float(tag.value)
    return str(tag.value)


def _read_items(tag: Tag | None, kind: str) -> list[dict]:
    out: list[dict] = []
    if tag is None or tag.type != TAG_LIST:
        return out
    for one in _list_items(tag):
        if one.type != TAG_COMPOUND:
            continue
        slot = one.value.get("Slot") or one.value.get("slot")
        iid = None
        for key in ("id", "name", "Name"):
            node = one.value.get(key)
            if node is not None:
                iid = node.as_text()
                break
        cnt = one.value.get("Count") or one.value.get("count")
        count = cnt.as_int(1) if cnt is not None else 1
        tag_node = one.value.get("tag") or one.value.get("Tag")
        ench = _read_enchants(tag_node.value.get("Enchantments") if tag_node is not None
                              and tag_node.type == TAG_COMPOUND else None)
        name_node = tag_node.value.get("display") if tag_node is not None and \
            tag_node.type == TAG_COMPOUND else None
        custom = ""
        if name_node is not None and name_node.type == TAG_COMPOUND:
            nm = name_node.value.get("Name")
            if nm is not None:
                custom = nm.as_text()
        # 除附魔、display.Name 之外的标签原样带回去，改一格时不会把其它 NBT 弄丢
        extra: dict = {}
        if tag_node is not None and tag_node.type == TAG_COMPOUND:
            for key, node in tag_node.value.items():
                if key == "Enchantments":
                    continue
                if key == "display" and node.type == TAG_COMPOUND:
                    rest = {k: _tag_to_py(v) for k, v in node.value.items() if k != "Name"}
                    if rest:
                        extra["display"] = rest
                    continue
                extra[key] = _tag_to_py(node)
        out.append({"slot": slot.as_int(0) if slot is not None else 0,
                    "id": iid or "minecraft:air", "count": count,
                    "label": item_label(iid or ""), "custom": custom,
                    "enchants": ench, "kind": kind, "nbt": extra})
    return sorted(out, key=lambda r: r["slot"])


def _read_bedrock(world_dir: str) -> dict:
    player, _db = _bed_player(world_dir)
    if player is None:
        return {"available": False, "platform": "bedrock",
                "why": "这个存档里还没有你的玩家数据。基岩版要先把玩家写进 db，"
                       "得在游戏里进过一次这个世界（会生成 ~local_player）；"
                       "世界规则照样能改。",
                "inventory": [], "ender": [], "stats": {}}
    stats: dict = {"Health": None, "foodLevel": None}
    lvl = player.value.get("PlayerLevel")
    stats["XpLevel"] = lvl.as_int(0) if lvl is not None else 0
    pos_vals = []
    for one in _list_items(player.value.get("Pos")):
        try:
            pos_vals.append(round(float(one.value), 1))
        except (TypeError, ValueError):
            pass
    stats["pos"] = pos_vals
    dim = player.value.get("DimensionId")
    dim_id = dim.as_int(0) if dim is not None else 0
    stats["dimension"] = {0: "minecraft:overworld", 1: "minecraft:the_nether",
                          2: "minecraft:the_end"}.get(dim_id, "minecraft:overworld")
    stats["dim_zh"] = DIM_NAMES.get(stats["dimension"], stats["dimension"]) 
    gm = player.value.get("PlayerGameMode")
    return {"available": True, "platform": "bedrock",
            "inventory": _bed_read_items(player.value.get("Inventory"), "main"),
            "ender": _bed_read_items(player.value.get("EnderChestInventory"), "ender"),
            "stats": stats, "container": "LevelDB",
            "gamemode": GAMEMODE_NAMES.get(gm.as_int(0) if gm is not None else 0, "生存")}


def _is_bedrock(world_dir: str) -> bool:
    return os.path.isdir(os.path.join(world_dir, "db"))


def read(world_dir: str, platform: str = "java") -> dict:
    platform = worldedit.validate_platform(platform)
    if platform == "bedrock":
        return _read_bedrock(world_dir)
    path = worldedit.level_dat(world_dir)
    if not os.path.isfile(path):
        raise InvError("这个文件夹里没有 level.dat")
    try:
        root, container = nbttree.read_file(path)
    except NbtError as e:
        raise InvError(f"level.dat 读不出来：{e}") from e
    player = _player(root, platform)
    if player is None:
        return {"available": False, "platform": platform,
                "why": "这个存档还没有玩家数据（可能是服务器存档或多人生成前的备份）。",
                "inventory": [], "ender": [], "stats": {}}
    stats: dict = {}
    for key, fallback in (("Health", 20.0), ("foodLevel", 20), ("XpLevel", 0),
                          ("Score", 0), ("XpTotal", 0)):
        node = player.value.get(key)
        if node is None:
            stats[key] = fallback
        elif key in ("Health",):
            try:
                stats[key] = round(float(node.value), 1)
            except (TypeError, ValueError):
                stats[key] = fallback
        else:
            stats[key] = node.as_int(fallback)
    pos = player.value.get("Pos")
    stats["pos"] = [round(float(v), 1) for v in (pos.value or [])] \
        if pos is not None and pos.type == TAG_LIST else []
    dim = player.value.get("Dimension")
    stats["dimension"] = (dim.as_text() if dim is not None else "minecraft:overworld")
    stats["dim_zh"] = DIM_NAMES.get(stats["dimension"], stats["dimension"])
    inv = _read_items(player.value.get("Inventory"), "main")
    ender = _read_items(player.value.get("EnderItems"), "ender")
    return {"available": True, "platform": platform, "inventory": inv, "ender": ender,
            "stats": stats, "container": container.label(),
            "gamemode": GAMEMODE_NAMES.get(
                (worldedit._node(root, "Data").value.get("GameType").as_int(0)
                 if platform == "java" and worldedit._node(root, "Data") is not None
                 and worldedit._node(root, "Data").value.get("GameType") is not None else 0),
                "生存")}


def _backup(path: str) -> str:
    ts = time.strftime("%Y%m%d-%H%M%S")
    dest = f"{path}.bak-{ts}"
    shutil.copy2(path, dest)
    return dest


def _ench_list(items: list[dict], old: bool) -> Tag:
    tags = []
    for one in items:
        name = str(one.get("id") or "").strip()
        if not name:
            continue
        lvl = max(1, min(32767, int(one.get("lvl") or 1)))
        node: dict = {}
        if old:
            rev = {v: k for k, v in ENCHANTS.items()}
            bare = name.split(":", 1)[-1]
            node["id"] = nbttree.short(rev.get(name, rev.get(bare, 0)))
        else:
            node["id"] = nbttree.string(name if ":" in name else f"minecraft:{name}")
        node["lvl"] = nbttree.short(lvl)
        tags.append(nbttree.compound(node))
    if not tags:
        return nbttree.list_tag(TAG_COMPOUND, [])
    return nbttree.list_tag(TAG_COMPOUND, tags)


def _py_tag(v: Tag | object) -> Tag:
    """把界面传下来的 JSON 值（bool/int/float/str/list/dict）变成 NBT 标签。"""
    if isinstance(v, Tag):
        return v
    if isinstance(v, bool):
        return nbttree.byte(1 if v else 0)
    if isinstance(v, int):
        return nbttree.int_tag(v)
    if isinstance(v, float):
        return nbttree.double_tag(v)
    if isinstance(v, str):
        return nbttree.string(v)
    if isinstance(v, list):
        tags = [_py_tag(x) for x in v]
        if not tags:
            return nbttree.list_tag(TAG_STRING, [])
        first = tags[0].type
        if all(t.type == first for t in tags):
            return nbttree.list_tag(first, tags)
        return nbttree.list_tag(TAG_STRING, [nbttree.string(str(x)) for x in v])
    if isinstance(v, dict):
        return nbttree.compound({str(k): _py_tag(x) for k, x in v.items()})
    return nbttree.string(str(v))


def _make_item(slot: int, iid: str, count: int, enchants: list[dict],
               custom: str = "", old: bool = False, extra: dict | None = None) -> Tag:
    iid = (iid or "").strip()
    if not iid:
        raise InvError("物品 id 不能为空")
    if ":" not in iid:
        iid = "minecraft:" + iid
    body: dict = {"Slot": nbttree.byte(int(slot)), "id": nbttree.string(iid),
                  "Count": nbttree.byte(max(1, min(127, int(count))))}
    tag: dict = {}
    if enchants:
        tag["Enchantments"] = _ench_list(enchants, old)
    if custom:
        tag["display"] = nbttree.compound({"Name": nbttree.string(custom)})
    # 其它 NBT：Unbreakable / Damage / Lore / Potion / SkullOwner / 自定义任意树
    for k, v in (extra or {}).items():
        key = str(k).strip()
        if not key:
            continue
        if key == "display" and isinstance(v, dict):
            disp = dict(v)
            if custom:
                disp["Name"] = nbttree.string(custom)
            tag["display"] = _py_tag(disp)
            continue
        tag[key] = _py_tag(v)
    if tag:
        body["tag"] = nbttree.compound(tag)
    return nbttree.compound(body)


def _write(path: str, root: Tag, container) -> None:
    tmp = path + ".tmp"
    nbttree.write_file(tmp, root, container)
    os.replace(tmp, path)


def _legacy_enchants(root: Tag) -> bool:
    """1.13 之前的附魔存数字 id，1.13+ 存字符串 id：存档里没现成附魔时按版本判断。"""
    data = root.value.get("Data")
    ver = ""
    if data is not None and data.type == TAG_COMPOUND:
        node = data.value.get("Version")
        if node is not None and node.type == TAG_COMPOUND:
            nm = node.value.get("Name")
            ver = nm.as_text() if nm is not None else ""
    parts = ver.split(".")
    try:
        return (int(parts[0]), int(parts[1])) < (1, 13)
    except (IndexError, ValueError):
        return False


def set_item(world_dir: str, slot: int, iid: str, count: int = 1,
             enchants: list[dict] | None = None, custom: str = "",
             extra: dict | None = None) -> dict:
    """写入/替换某一格；iid 为空等于删除这一格。

    extra：任意额外 NBT（Python dict，值支持 bool/int/float/str/list/dict），
    会并进物品的 tag 里；display 里已有 Name 时以 custom 为准。
    """
    if _is_bedrock(world_dir):
        return _bed_set_item(world_dir, slot, iid, count, enchants or [], custom)
    path = worldedit.level_dat(world_dir)
    root, container = nbttree.read_file(path)
    player = _player(root, "java")
    if player is None:
        raise InvError("这个存档没有玩家数据，改不了物品")
    inv = player.value.get("Inventory")
    if inv is None or inv.type != TAG_LIST:
        inv = nbttree.list_tag(TAG_COMPOUND, [])
        player.value["Inventory"] = inv
    old = _legacy_enchants(root)
    for one in _list_items(inv):
        if one.type != TAG_COMPOUND:
            continue
        tag_node = one.value.get("tag")
        if tag_node is not None and tag_node.type == TAG_COMPOUND:
            e = tag_node.value.get("Enchantments")
            if e is not None and e.type == TAG_LIST and _list_items(e):
                first = _list_items(e)[0]
                old = enchant_name(first.value.get("id"))[1] if \
                    first.type == TAG_COMPOUND and first.value.get("id") else True
                break
    items = [one for one in _list_items(inv)
             if one.type == TAG_COMPOUND
             and (one.value.get("Slot").as_int(-1) if one.value.get("Slot") else -1) != slot]
    if iid:
        items.append(_make_item(slot, iid, count, enchants or [], custom, old, extra))
    _set_list_items(inv, items)
    bak = _backup(path)
    _write(path, root, container)
    return {"slot": slot, "backup": bak}


def set_stats(world_dir: str, health: float | None = None, food: int | None = None,
              xp_level: int | None = None) -> dict:
    if _is_bedrock(world_dir):
        player, db = _bed_player(world_dir)
        if player is None:
            raise InvError("这个存档没有玩家数据")
        if xp_level is not None:
            player.value["PlayerLevel"] = nbttree.int_tag(max(0, int(xp_level)))
        raw = nbttree.dump_payload(player, little=True)
        bak = _bed_backup(db)
        log = _bed_write(db, raw)
        return {"backup": bak, "log": os.path.basename(log)}
    path = worldedit.level_dat(world_dir)
    root, container = nbttree.read_file(path)
    player = _player(root, "java")
    if player is None:
        raise InvError("这个存档没有玩家数据")
    if health is not None:
        player.value["Health"] = nbttree.float_tag(max(0.0, min(20.0, float(health))))
    if food is not None:
        player.value["foodLevel"] = nbttree.int_tag(max(0, min(20, int(food))))
    if xp_level is not None:
        player.value["XpLevel"] = nbttree.int_tag(max(0, int(xp_level)))
    bak = _backup(path)
    _write(path, root, container)
    return {"backup": bak}


def dump_text(world_dir: str, limit: int = 0) -> str:
    """把存档的 NBT 打成缩进文本，方便「原始 NBT」那栏直接看。

    基岩版没有 level.dat 里的玩家数据，这里打的是 db 里 ~local_player 那棵
    NBT 树（世界规则在 level.dat，另有分栏可改）。
    """
    if _is_bedrock(world_dir):
        player, _db = _bed_player(world_dir)
        if player is None:
            return ("这个存档的 db 里还没有 ~local_player。\n"
                    "基岩版要把玩家写进 db，得先在游戏里进过一次这个世界。")
        roots = [player]
    else:
        path = worldedit.level_dat(world_dir)
        root, _container = nbttree.read_file(path)
        roots = [root]
    lines: list[str] = []

    def walk(tag: Tag, name: str, depth: int) -> None:
        if limit and len(lines) >= limit:
            return
        pad = "  " * depth
        if tag.type == TAG_COMPOUND:
            lines.append(f"{pad}{name}: {{")
            for key, val in tag.value.items():
                walk(val, key, depth + 1)
            lines.append(f"{pad}}}")
        elif tag.type == TAG_LIST:
            items = _list_items(tag)
            lines.append(f"{pad}{name}: [ {len(items)} 项")
            for i, val in enumerate(items):
                walk(val, f"[{i}]", depth + 1)
            lines.append(f"{pad}]")
        else:
            lines.append(f"{pad}{name}: {tag.value if isinstance(tag.value, str) else tag.as_text() or tag.value}")

    for root in roots:
        for key, val in root.value.items():
            walk(val, key, 0)
    return "\n".join(lines)
