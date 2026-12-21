"""存档编辑：改世界名、游戏模式、难度、作弊开关、常用游戏规则。

只动 level.dat，不碰区块。写之前一定先备份，写的时候先写临时文件再替换，
所以最坏情况也只是"没改成"，不会留下半个存档。

Java 与基岩的字段位置不一样：
* Java：`Data.LevelName` / `Data.GameType` / `Data.Difficulty` /
  `Data.allowCommands` / `Data.hardcore` / `Data.GameRules.<规则>`
* 基岩：根上的 `LevelName` / `GameType` / `Difficulty` /
  `commandsEnabled` / `cheatsEnabled`，规则直接是根上的小写键
  （`keepinventory`、`mobgriefing`、`randomtickspeed`…）
"""
from __future__ import annotations

import os
import re
import shutil
import time

from . import nbttree
from .nbt import NbtError, TAG_BYTE, TAG_COMPOUND, TAG_INT, TAG_LONG, TAG_SHORT

PLATFORMS = ("java", "bedrock")

GAMEMODES = {
    "java": [(0, "生存"), (1, "创造"), (2, "冒险"), (3, "旁观")],
    "bedrock": [(0, "生存"), (1, "创造"), (2, "冒险")],
}
DIFFICULTIES = [(0, "和平"), (1, "简单"), (2, "普通"), (3, "困难")]

# (键, 显示名, 类型, 默认值)
JAVA_RULES: list[tuple[str, str, str, object]] = [
    ("keepInventory", "保留物品", "bool", False),
    ("mobGriefing", "生物破坏", "bool", True),
    ("doDaylightCycle", "白天黑夜循环", "bool", True),
    ("doWeatherCycle", "天气循环", "bool", True),
    ("doMobSpawning", "生物生成", "bool", True),
    ("doFireTick", "火焰蔓延", "bool", True),
    ("naturalRegeneration", "自然回血", "bool", True),
    ("doImmediateRespawn", "立即重生", "bool", False),
    ("showDeathMessages", "死亡消息", "bool", True),
    ("commandBlockOutput", "命令方块输出", "bool", True),
    ("sendCommandFeedback", "命令反馈", "bool", True),
    ("randomTickSpeed", "随机刻速度", "int", 3),
]

BEDROCK_RULES: list[tuple[str, str, str, object]] = [
    ("keepinventory", "保留物品", "bool", False),
    ("mobgriefing", "生物破坏", "bool", True),
    ("dodaylightcycle", "白天黑夜循环", "bool", True),
    ("doweathercycle", "天气循环", "bool", True),
    ("domobspawning", "生物生成", "bool", True),
    ("dofiretick", "火焰蔓延", "bool", True),
    ("naturalregeneration", "自然回血", "bool", True),
    ("doimmediaterespawn", "立即重生", "bool", False),
    ("showdeathmessages", "死亡消息", "bool", True),
    ("showcoordinates", "显示坐标", "bool", False),
    ("pvp", "玩家互相伤害", "bool", True),
    ("tntexplodes", "TNT 爆炸", "bool", True),
    ("falldamage", "摔落伤害", "bool", True),
    ("firedamage", "火焰伤害", "bool", True),
    ("drowningdamage", "溺水伤害", "bool", True),
    ("commandblockoutput", "命令方块输出", "bool", True),
    ("sendcommandfeedback", "命令反馈", "bool", True),
    ("domobloot", "生物掉落", "bool", True),
    ("doinsomnia", "幻翼生成", "bool", True),
    ("respawnblocksexplode", "重生点爆炸", "bool", True),
    ("randomtickspeed", "随机刻速度", "int", 1),
]

RULES = {"java": JAVA_RULES, "bedrock": BEDROCK_RULES}


def _snake(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def java_aliases(key: str) -> tuple[str, ...]:
    """Java 1.21.11 起规则名改成了下划线风格，两套都认。

    返回顺序固定：旧驼峰名在前，新名字在第二位（写新世界时用它），
    其余别名只用于读取兼容。
    """
    names = [key]
    if key == "naturalRegeneration":
        names.append("natural_health_regeneration")
    elif key == "doImmediateRespawn":
        names.append("immediate_respawn")
    else:
        names.append(_snake(key))
    names.append(_snake(key))
    return tuple(dict.fromkeys(names))


def _java_rule_value(tag, kind: str, default):
    """Java 的规则值是字符串："true" / "false" / "3"。"""
    if not isinstance(tag, nbttree.Tag):
        return default
    raw = tag.value
    if isinstance(raw, str):
        low = raw.strip().lower()
        if kind == "bool":
            if low in ("true", "1", "yes"):
                return True
            if low in ("false", "0", "no"):
                return False
            return default
        try:
            return int(float(low))
        except ValueError:
            return default
    if isinstance(raw, (int, float, bool)):
        return bool(raw) if kind == "bool" else int(raw)
    return default


class EditError(Exception):
    """存档不能改：文件坏了、正在游戏里、名字不合法……"""


# ---------------------------------------------------------------- 小工具

def level_dat(world_dir: str) -> str:
    return os.path.join(world_dir, "level.dat")


def _data(root: nbttree.Tag) -> dict:
    if root.type != TAG_COMPOUND:
        raise EditError("level.dat 根标签不是 compound")
    return root.value


def _child(tag: nbttree.Tag, name: str, create: int | None = None) -> nbttree.Tag:
    if tag.type != TAG_COMPOUND:
        raise EditError("字段结构异常")
    got = tag.value.get(name)
    if got is None:
        if create is None:
            raise KeyError(name)
        got = nbttree.Tag(create, {} if create == TAG_COMPOUND else b"")
        tag.value[name] = got
    return got


def _node(root: nbttree.Tag, name: str) -> nbttree.Tag | None:
    got = root.value.get(name)
    return got if isinstance(got, nbttree.Tag) else None


def _set_number(container: dict, name: str, value: int, default_type: int = TAG_INT) -> None:
    old = container.get(name)
    t = old.type if isinstance(old, nbttree.Tag) and old.type in (
        TAG_BYTE, TAG_SHORT, TAG_INT, TAG_LONG) else default_type
    container[name] = nbttree.Tag(t, int(value))


def _set_bool(container: dict, name: str, value: bool) -> None:
    old = container.get(name)
    t = old.type if isinstance(old, nbttree.Tag) and old.type in (
        TAG_BYTE, TAG_SHORT, TAG_INT, TAG_LONG) else TAG_BYTE
    container[name] = nbttree.Tag(t, 1 if value else 0)


def _set_text(container: dict, name: str, value: str) -> None:
    container[name] = nbttree.string(value)


def validate_name(name: str) -> str:
    name = (name or "").strip()
    if not name:
        raise EditError("世界名不能为空")
    if len(name) > 64:
        raise EditError("世界名太长（最多 64 个字）")
    if any(ord(ch) < 32 for ch in name):
        raise EditError("世界名里不能有控制字符")
    return name


def validate_platform(platform: str) -> str:
    platform = (platform or "").lower()
    if platform not in PLATFORMS:
        raise EditError(f"不认识的平台：{platform}")
    return platform


# ---------------------------------------------------------------- 占用检测

def in_use(world_dir: str) -> bool:
    """session.lock 被别的进程锁住 → 认为存档正在游戏里打开。"""
    lock = os.path.join(world_dir, "session.lock")
    if not os.path.isfile(lock):
        return False
    try:
        f = open(lock, "r+b")
    except OSError:
        return True
    try:
        try:
            if os.name == "nt":
                import msvcrt

                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.lockf(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.lockf(f.fileno(), fcntl.LOCK_UN)
        except OSError:
            return True
        return False
    finally:
        f.close()


# ---------------------------------------------------------------- 读

def read(world_dir: str, platform: str) -> dict:
    """读出可编辑字段（缺失的规则用默认值补齐）。"""
    platform = validate_platform(platform)
    path = level_dat(world_dir)
    if not os.path.isfile(path):
        raise EditError("这个文件夹里没有 level.dat")
    try:
        root, container = nbttree.read_file(path)
    except NbtError as e:
        raise EditError(f"level.dat 读不出来：{e}") from e
    except OSError as e:
        raise EditError(f"level.dat 打不开：{e}") from e

    if platform == "java":
        data = _node(root, "Data")
        if data is None or data.type != TAG_COMPOUND:
            raise EditError("不是 Java 存档：缺少 Data")
        name = _node(data, "LevelName")
        out = {
            "name": name.as_text() if name else "",
            "gamemode": (_node(data, "GameType").as_int(0) if _node(data, "GameType") else 0),
            "difficulty": (_node(data, "Difficulty").as_int(2) if _node(data, "Difficulty") else 2),
            "cheats": (_node(data, "allowCommands").as_bool(False)
                       if _node(data, "allowCommands") else False),
            "hardcore": (_node(data, "hardcore").as_bool(False)
                         if _node(data, "hardcore") else False),
            "has_hardcore": True,
            "rules": {},
            "container": container.label(),
        }
        rules = _node(data, "GameRules")
        bag = rules.value if rules is not None and rules.type == TAG_COMPOUND else {}
    else:
        name = _node(root, "LevelName")
        cheats = _node(root, "commandsEnabled")
        if cheats is None:
            cheats = _node(root, "cheatsEnabled")
        out = {
            "name": name.as_text() if name else "",
            "gamemode": (_node(root, "GameType").as_int(0) if _node(root, "GameType") else 0),
            "difficulty": (_node(root, "Difficulty").as_int(2)
                           if _node(root, "Difficulty") else 2),
            "cheats": cheats.as_bool(False) if cheats else False,
            "hardcore": False,
            "has_hardcore": False,
            "rules": {},
            "container": container.label(),
        }
        bag = root.value

    for key, _label, kind, default in RULES[platform]:
        if platform == "java":
            tag = next((bag[a] for a in java_aliases(key) if a in bag), None)
            out["rules"][key] = _java_rule_value(tag, kind, default)
        else:
            tag = bag.get(key)
            if kind == "bool":
                out["rules"][key] = (tag.as_bool(bool(default))
                                     if isinstance(tag, nbttree.Tag) else default)
            else:
                out["rules"][key] = (tag.as_int(int(default))
                                     if isinstance(tag, nbttree.Tag) else default)
    return out


# ---------------------------------------------------------------- 校验

def _validate_changes(platform: str, changes: dict) -> dict:
    clean: dict = {}
    if "name" in changes:
        clean["name"] = validate_name(changes.get("name"))
    if "gamemode" in changes:
        try:
            gm = int(changes["gamemode"])
        except (TypeError, ValueError):
            raise EditError("游戏模式不合法")
        allowed = [v for v, _ in GAMEMODES[platform]]
        if gm not in allowed:
            raise EditError("这个平台不支持该游戏模式")
        clean["gamemode"] = gm
    if "difficulty" in changes:
        try:
            df = int(changes["difficulty"])
        except (TypeError, ValueError):
            raise EditError("难度不合法")
        if df not in [v for v, _ in DIFFICULTIES]:
            raise EditError("难度只能是 0–3")
        clean["difficulty"] = df
    if "cheats" in changes:
        clean["cheats"] = bool(changes["cheats"])
    if "hardcore" in changes and platform == "java":
        clean["hardcore"] = bool(changes["hardcore"])
    rules = changes.get("rules") or {}
    if not isinstance(rules, dict):
        raise EditError("规则格式不对")
    known = {k: (kind, default) for k, _l, kind, default in RULES[platform]}
    clean_rules: dict = {}
    for key, value in rules.items():
        if key not in known:
            continue
        kind, _default = known[key]
        if kind == "bool":
            clean_rules[key] = bool(value)
        else:
            try:
                iv = int(value)
            except (TypeError, ValueError):
                raise EditError(f"「{key}」需要一个整数")
            if not 0 <= iv <= 100000:
                raise EditError(f"「{key}」超出范围（0–100000）")
            clean_rules[key] = iv
    if clean_rules:
        clean["rules"] = clean_rules
    if not clean:
        raise EditError("没有要改的内容")
    return clean


# ---------------------------------------------------------------- 写

def _backup_path(path: str) -> str:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    base = f"{path}.bak-{stamp}"
    cand, i = base, 2
    while os.path.exists(cand):
        cand = f"{base}-{i}"
        i += 1
    return cand


def apply(world_dir: str, platform: str, changes: dict) -> dict:
    """写入改动。返回 {"backup": 备份路径, "changed": [...]}。"""
    platform = validate_platform(platform)
    clean = _validate_changes(platform, changes)
    path = level_dat(world_dir)
    if not os.path.isfile(path):
        raise EditError("这个文件夹里没有 level.dat")
    if not os.access(path, os.W_OK):
        raise EditError("level.dat 是只读的，先去文件属性里去掉只读")
    if in_use(world_dir):
        raise EditError("这个存档正在游戏里打开，请先退出存档再改")

    try:
        root, container = nbttree.read_file(path)
    except NbtError as e:
        raise EditError(f"level.dat 读不出来，没敢改：{e}") from e
    except OSError as e:
        raise EditError(f"level.dat 打不开：{e}") from e

    changed: list[str] = []
    if platform == "java":
        data = _node(root, "Data")
        if data is None or data.type != TAG_COMPOUND:
            raise EditError("不是 Java 存档：缺少 Data")
        bag = data.value
        if "name" in clean:
            _set_text(bag, "LevelName", clean["name"])
            changed.append("世界名")
        if "gamemode" in clean:
            _set_number(bag, "GameType", clean["gamemode"])
            changed.append("游戏模式")
        if "difficulty" in clean:
            _set_number(bag, "Difficulty", clean["difficulty"], TAG_BYTE)
            changed.append("难度")
        if "cheats" in clean:
            _set_bool(bag, "allowCommands", clean["cheats"])
            changed.append("作弊")
        if "hardcore" in clean:
            _set_bool(bag, "hardcore", clean["hardcore"])
            changed.append("极限模式")
        if clean.get("rules"):
            rules = bag.get("GameRules")
            if not isinstance(rules, nbttree.Tag) or rules.type != TAG_COMPOUND:
                rules = nbttree.compound()
                bag["GameRules"] = rules
            rbag = rules.value
            kinds = {k: kind for k, _l, kind, _d in JAVA_RULES}
            for key, value in clean["rules"].items():
                text = str(int(value)) if kinds.get(key) == "int" else (
                    "true" if value else "false")
                aliases = java_aliases(key)
                hits = [a for a in aliases if a in rbag]
                # 世界里有这条规则就原地改；没有就把新旧两套名字都写上，
                # 1.21.11 前后的版本各认各的，不会出现"改了没生效"。
                targets = hits or list(aliases)
                for name in targets:
                    old_tag = rbag.get(name)
                    if isinstance(old_tag, nbttree.Tag) and old_tag.type == 8:
                        old_tag.value = text
                        old_tag.raw = None
                    else:
                        rbag[name] = nbttree.string(text)
            changed.append(f"{len(clean['rules'])} 条规则")
    else:
        bag = root.value
        if "name" in clean:
            _set_text(bag, "LevelName", clean["name"])
            changed.append("世界名")
        if "gamemode" in clean:
            _set_number(bag, "GameType", clean["gamemode"])
            changed.append("游戏模式")
        if "difficulty" in clean:
            _set_number(bag, "Difficulty", clean["difficulty"])
            changed.append("难度")
        if "cheats" in clean:
            _set_bool(bag, "commandsEnabled", clean["cheats"])
            _set_bool(bag, "cheatsEnabled", clean["cheats"])
            changed.append("作弊")
        if clean.get("rules"):
            kinds = {k: kind for k, _l, kind, _d in BEDROCK_RULES}
            for key, value in clean["rules"].items():
                if kinds.get(key) == "int":
                    _set_number(bag, key, int(value))
                else:
                    _set_bool(bag, key, bool(value))
            changed.append(f"{len(clean['rules'])} 条规则")

    backup = _backup_path(path)
    try:
        shutil.copy2(path, backup)
    except OSError as e:
        raise EditError(f"备份失败，没敢改：{e}") from e

    try:
        nbttree.write_file(path, root, container)
    except (OSError, NbtError) as e:
        raise EditError(f"写入失败（原文件未动，备份在 {backup}）：{e}") from e
    return {"backup": backup, "changed": changed, "container": container.label()}
