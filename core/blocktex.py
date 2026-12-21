"""程序化 16×16 方块纹理（Minecraft 像素风）。

不读任何图片：每个方块按名字 + 面的方向（top 顶面 / side 侧面）现算出一张 16×16 RGBA 小图，
结果全局缓存（一个方块只算一次），所以 exe 体积不会涨。

texture(block, face="side") -> bytes   # SIZE*SIZE*4，RGBA，行优先（第 0 行 = 最上面一行）
"""
from __future__ import annotations

import hashlib

from . import mapedit as ME

SIZE = 16
_CACHE: dict = {}


def texture(block, face: str = "side") -> bytes:
    """方块贴图字节（16×16 RGBA）。face: "top" 顶面 / "side" 侧面。"""
    k = f"runtime:{block}" if isinstance(block, int) else ME.short_id(block)
    face = "top" if face == "top" else "side"
    key = (k, face)
    got = _CACHE.get(key)
    if got is None:
        got = _pack(_build(k, face))
        _CACHE[key] = got
    return got


# ---------------------------------------------------------------- 工具

def _cl(v: float) -> int:
    return 0 if v < 0 else (255 if v > 255 else int(v))


def _rgba(rgb, a: int = 255):
    return (int(rgb[0]), int(rgb[1]), int(rgb[2]), a)


def _mul(c, k: float, a=None):
    return (_cl(c[0] * k), _cl(c[1] * k), _cl(c[2] * k), c[3] if a is None else a)


def _add(c, d: float, a=None):
    return (_cl(c[0] + d), _cl(c[1] + d), _cl(c[2] + d), c[3] if a is None else a)


def _seed(s: str) -> int:
    return int.from_bytes(hashlib.md5(s.encode("utf-8")).digest()[:4], "little")


def _rnd(seed: int, x: int, y: int) -> int:
    """0–255 的确定性噪声（同一个方块每次算出来一样）。"""
    v = (seed + (x & 127) * 374761393 + (y & 127) * 668265263) & 0xFFFFFFFF
    v = ((v ^ (v >> 13)) * 1274126177) & 0xFFFFFFFF
    return (v ^ (v >> 16)) & 0xFF


def _pack(px) -> bytes:
    out = bytearray(SIZE * SIZE * 4)
    j = 0
    for p in px:
        out[j] = p[0]
        out[j + 1] = p[1]
        out[j + 2] = p[2]
        out[j + 3] = p[3]
        j += 4
    return bytes(out)


def _noise(base, seed: int, amp: float = 12.0):
    out = []
    for y in range(SIZE):
        for x in range(SIZE):
            out.append(_add(base, (_rnd(seed, x, y) - 128) * (2.0 * amp / 255.0)))
    return out


# ---------------------------------------------------------------- 基础配色（贴图用，略调过更接近原版）

_BASE = {
    "grass_block": (124, 180, 62),
    "dirt": (134, 96, 67),
    "stone": (125, 125, 125),
    "sand": (219, 211, 160),
    "sandstone": (216, 203, 155),
    "gravel": (136, 126, 126),
    "clay": (160, 166, 179),
    "water": (56, 100, 214),
    "flowing_water": (60, 106, 220),
    "lava": (226, 104, 24),
    "flowing_lava": (236, 124, 34),
    "snow": (240, 246, 248),
    "snow_block": (249, 254, 254),
    "snow_layer": (240, 246, 248),
    "ice": (140, 178, 240),
    "packed_ice": (141, 180, 249),
    "blue_ice": (116, 167, 253),
    "bedrock": (52, 52, 52),
    "deepslate": (74, 74, 80),
    "cobbled_deepslate": (77, 77, 81),
    "tuff": (108, 109, 102),
    "granite": (154, 106, 92),
    "diorite": (188, 188, 190),
    "andesite": (136, 136, 138),
    "obsidian": (24, 18, 34),
    "netherrack": (97, 38, 38),
    "end_stone": (219, 222, 158),
    "mud": (60, 57, 61),
    "farmland": (100, 70, 50),
}

_GRASS = {"grass_block"}
_GRASS_SIDE = {"grass_block"}
_LOGS = {"oak_log", "spruce_log", "birch_log", "jungle_log", "acacia_log", "dark_oak_log",
         "mangrove_log", "cherry_log", "pale_oak_log", "oak_wood", "spruce_wood",
         "birch_wood", "jungle_wood", "acacia_wood", "dark_oak_wood", "mangrove_wood",
         "cherry_wood", "pale_oak_wood", "crimson_stem", "warped_stem", "crimson_hyphae",
         "warped_hyphae"}
_LOG_TOP = {
    "oak_log": (177, 143, 86), "oak_wood": (177, 143, 86),
    "spruce_log": (122, 92, 58), "spruce_wood": (122, 92, 58),
    "birch_log": (196, 176, 118), "birch_wood": (196, 176, 118),
    "jungle_log": (150, 114, 78), "acacia_log": (168, 92, 50),
    "dark_oak_log": (90, 72, 44), "mangrove_log": (120, 84, 66),
    "cherry_log": (140, 92, 96), "pale_oak_log": (128, 122, 110),
    "crimson_stem": (96, 38, 48), "warped_stem": (58, 60, 92),
}
_ORES = {
    "coal_ore": (38, 38, 38), "iron_ore": (216, 175, 147), "gold_ore": (250, 232, 74),
    "diamond_ore": (93, 219, 213), "emerald_ore": (23, 209, 73), "redstone_ore": (255, 64, 64),
    "lapis_ore": (44, 84, 222), "copper_ore": (204, 116, 86),
}
_METAL = {"gold_block", "iron_block", "diamond_block", "emerald_block", "lapis_block",
          "redstone_block", "coal_block", "copper_block", "netherite_block", "quartz_block"}


def _base_rgba(k: str):
    rgb = _BASE.get(k) or ME.block_color("minecraft:" + k) or (128, 128, 128)
    return _rgba(rgb)


# ---------------------------------------------------------------- 各种花纹

def _grass_top(base, seed: int):
    out = []
    for y in range(SIZE):
        for x in range(SIZE):
            n = _rnd(seed, x, y)
            if n < 26:
                out.append(_add(_mul(base, 0.84), 0))
            elif n > 232:
                out.append(_add(_mul(base, 1.12), 6))
            else:
                out.append(_add(base, (n - 128) * 0.10))
    return out


def _grass_side(seed: int):
    dirt = _rgba(_BASE["dirt"])
    grass = _rgba(_BASE["grass_block"])
    out = [None] * (SIZE * SIZE)
    for x in range(SIZE):
        deep = 4 + (_rnd(seed, x, 0) & 1)          # 草边 4–5 像素，参差一点
        for y in range(SIZE):
            if y < deep:
                out[y * SIZE + x] = _add(grass, (_rnd(seed + 7, x, y) - 128) * 0.09)
            else:
                out[y * SIZE + x] = _add(dirt, (_rnd(seed, x, y) - 128) * 0.11)
    return out


def _log_side(base, seed: int):
    out = []
    for x in range(SIZE):
        col = (_rnd(seed, x, 3) - 128) * 0.16      # 一条一条竖纹
        crack = _rnd(seed + 5, x, 9) < 30
        for y in range(SIZE):
            c = _mul(base, 0.80 if crack else 1.0)
            out.append(_add(c, col + (_rnd(seed, x, y) - 128) * 0.06))
    return out


def _log_top(base, wood, seed: int):
    out = []
    for y in range(SIZE):
        for x in range(SIZE):
            d = max(abs(x - 7.5), abs(y - 7.5))
            if d >= 7.1:
                out.append(_add(_mul(base, 0.92), (_rnd(seed, x, y) - 128) * 0.08))
            else:
                ring = int(d) % 2
                c = _mul(wood, 1.0 if ring else 0.80)
                out.append(_add(c, (_rnd(seed, x, y) - 128) * 0.06))
    return out


def _planks(base, seed: int):
    out = []
    for y in range(SIZE):
        plank = y // 4
        tone = (0.92, 1.04, 0.98, 1.08)[_rnd(seed, plank, 11) & 3]
        seam = (plank * 7 + 3) % SIZE
        for x in range(SIZE):
            if y % 4 == 3 or x == seam:
                out.append(_add(_mul(base, 0.70), (_rnd(seed, x, y) - 128) * 0.04))
            else:
                out.append(_add(_mul(base, tone), (_rnd(seed, x, y) - 128) * 0.08))
    return out


def _leaves(base, seed: int):
    out = []
    for y in range(SIZE):
        for x in range(SIZE):
            n = _rnd(seed, x, y)
            if n < 34:
                out.append(_mul(base, 0.70))
            elif n > 216:
                out.append(_add(_mul(base, 1.22), 4))
            else:
                out.append(_add(base, (n - 128) * 0.14))
    return out


def _ore(seed: int, col):
    out = _noise(_rgba(_BASE["stone"]), seed, 9.0)
    ore = _rgba(col)
    for i in range(5):
        bx = 1 + (_rnd(seed + 17, i, 1) % 12)
        by = 1 + (_rnd(seed + 17, i, 2) % 12)
        for dy in range(2 if i % 2 else 3):
            for dx in range(2):
                x, y = bx + dx, by + dy
                if 0 <= x < SIZE and 0 <= y < SIZE:
                    out[y * SIZE + x] = _add(ore, (_rnd(seed, x, y) - 128) * 0.08)
    return out


def _water(seed: int):
    base = _rgba(_BASE["water"])
    out = []
    for y in range(SIZE):
        for x in range(SIZE):
            n = _rnd(seed, (x + y * 3) & 63, y)
            if n > 222:
                c = _add(base, 34)
            elif n < 34:
                c = _mul(base, 0.86)
            else:
                c = _add(base, (_rnd(seed, x, y) - 128) * 0.05)
            out.append((c[0], c[1], c[2], 216))      # 半透明：能透出下面/背景
    return out


def _lava(seed: int):
    base = _rgba(_BASE["lava"])
    out = []
    for y in range(SIZE):
        for x in range(SIZE):
            n = _rnd(seed, x, y)
            if n > 214:
                out.append(_add((252, 196, 74, 255), (n - 214) * 0.4))
            elif n < 46:
                out.append(_add((168, 52, 12, 255), n * 0.3))
            else:
                out.append(_add(base, (n - 128) * 0.12))
    return out


def _glass(seed: int):
    out = []
    for y in range(SIZE):
        for x in range(SIZE):
            if x in (0, SIZE - 1) or y in (0, SIZE - 1):
                out.append((212, 234, 240, 236))
            elif x + y == 8 or x + y == 18:
                out.append((236, 248, 252, 170))
            else:
                out.append((190, 222, 228, 56))
    return out


def _sandstone(base, seed: int, face: str):
    if face == "top":
        return _noise(base, seed, 7.0)
    out = []
    for y in range(SIZE):
        for x in range(SIZE):
            if y < 3:
                c = _mul(base, 1.07)
            elif y >= 14:
                c = _mul(base, 0.88)
            elif y in (7, 11):
                c = _mul(base, 0.93)
            else:
                c = base
            out.append(_add(c, (_rnd(seed, x, y) - 128) * 0.06))
    return out


def _gravel(base, seed: int):
    tones = (0.80, 0.94, 1.04, 1.18, 0.72)
    out = []
    for y in range(SIZE):
        for x in range(SIZE):
            t = tones[_rnd(seed, x, y) % len(tones)]
            out.append(_add(_mul(base, t), (_rnd(seed + 1, x, y) - 128) * 0.05))
    return out


def _cobble(base, seed: int, moss: bool):
    out = []
    for y in range(SIZE):
        for x in range(SIZE):
            cx, cy = x // 4, y // 4
            if x % 4 == 0 or y % 4 == 0:
                c = _mul(base, 0.62)
            else:
                t = 0.86 + (_rnd(seed, cx, cy) % 30) * 0.010
                c = _add(_mul(base, t), (_rnd(seed, x, y) - 128) * 0.06)
            if moss and _rnd(seed + 3, x // 3, y // 3) > 196:
                c = _add((86, 120, 58, 255), (_rnd(seed, x, y) - 128) * 0.08)
            out.append(c)
    return out


def _bricks(base, seed: int):
    out = []
    mortar = _add(_mul(base, 1.30), 26)
    for y in range(SIZE):
        row = y // 4
        off = 4 if row % 2 else 0
        for x in range(SIZE):
            if y % 4 == 3 or (x + off) % 8 == 0:
                c = mortar
            else:
                t = 0.90 + (_rnd(seed, (x + off) // 8, row) % 26) * 0.010
                c = _add(_mul(base, t), (_rnd(seed, x, y) - 128) * 0.07)
            out.append(c)
    return out


def _bedrock(seed: int):
    tones = ((30, 30, 30), (46, 46, 46), (62, 62, 62), (40, 40, 40), (74, 74, 74))
    out = []
    for y in range(SIZE):
        for x in range(SIZE):
            out.append(_rgba(tones[_rnd(seed, x, y) % len(tones)]))
    return out


def _deepslate(base, seed: int):
    out = []
    for y in range(SIZE):
        for x in range(SIZE):
            n = _rnd(seed, x // 2, y)
            t = 0.84 + (n % 36) * 0.010
            out.append(_add(_mul(base, t), (_rnd(seed, x, y) - 128) * 0.05))
    return out


def _ice(base, seed: int):
    out = []
    for y in range(SIZE):
        for x in range(SIZE):
            c = _add(base, (_rnd(seed, x, y) - 128) * 0.06)
            if (x + y) % 11 == 0 or (x * 2 - y) % 17 == 0:
                c = _add(c, 26)
            out.append((c[0], c[1], c[2], 236))
    return out


def _bevel(base, seed: int):
    out = []
    for y in range(SIZE):
        for x in range(SIZE):
            if x == 0 or y == 0:
                c = _add(_mul(base, 1.16), 14)
            elif x == SIZE - 1 or y == SIZE - 1:
                c = _mul(base, 0.78)
            elif x + y == 14 or x + y == 15:
                c = _add(base, 34)
            else:
                c = _add(base, (_rnd(seed, x, y) - 128) * 0.05)
            out.append(c)
    return out


def _bookshelf(base, seed: int):
    out = _planks(base, seed)
    spine = ((150, 66, 52), (64, 96, 140), (86, 120, 60), (168, 140, 70), (110, 70, 120))
    for y in range(4, 12):
        for x in range(SIZE):
            if x % 3 == 2:
                continue
            c = spine[_rnd(seed, x // 3, 3 + (y // 4)) % len(spine)]
            out[y * SIZE + x] = _add(_rgba(c), (_rnd(seed, x, y) - 128) * 0.08)
    return out


def _tnt(base, seed: int):
    out = []
    for y in range(SIZE):
        for x in range(SIZE):
            if y in (5, 6, 7, 8) and 1 <= x <= 14:
                c = (236, 232, 220, 255) if (x in (2, 3, 12, 13) or y in (5, 8)) else (0, 0, 0, 255)
                if y in (6, 7) and x in (2, 3, 12, 13):
                    c = (190, 40, 36, 255)
            else:
                c = _add((200, 60, 50, 255), (_rnd(seed, x, y) - 128) * 0.10)
            out.append(c)
    return out


def _pumpkin(base, seed: int):
    out = []
    for y in range(SIZE):
        for x in range(SIZE):
            t = 0.84 if x % 4 == 0 else (1.06 if x % 4 == 2 else 0.96)
            out.append(_add(_mul(base, t), (_rnd(seed, x, y) - 128) * 0.07))
    return out


# ---------------------------------------------------------------- 主入口

def _build(k: str, face: str):
    base = _base_rgba(k)
    seed = _seed(k + "|" + face)
    if k in _GRASS and face == "top":
        return _grass_top(_rgba(_BASE["grass_block"]), seed)
    if k in _GRASS_SIDE and face == "side":
        return _grass_side(seed)
    if k in _LOGS:
        if face == "top" and not (k.endswith("_wood") or k.endswith("_hyphae")):
            return _log_top(base, _rgba(_LOG_TOP.get(k, (int(base[0] * 1.55), int(base[1] * 1.55), int(base[2] * 1.55)))), seed)
        return _log_side(base, seed)
    if k.endswith("_planks"):
        return _planks(base, seed)
    if k.endswith("_leaves"):
        return _leaves(base, seed)
    if k in _ORES:
        return _ore(seed, _ORES[k])
    if k in ("water", "flowing_water"):
        return _water(seed)
    if k in ("lava", "flowing_lava"):
        return _lava(seed)
    if k in ("glass", "tinted_glass"):
        return _glass(seed)
    if k in ("sandstone", "red_sandstone", "cut_sandstone", "smooth_sandstone"):
        return _sandstone(base, seed, face)
    if k == "gravel":
        return _gravel(base, seed)
    if k in ("cobblestone", "mossy_cobblestone"):
        return _cobble(base, seed, "moss" in k)
    if k == "stone_bricks" or k.endswith("_bricks"):
        return _bricks(base, seed)
    if k == "bedrock":
        return _bedrock(seed)
    if k in ("deepslate", "cobbled_deepslate"):
        return _deepslate(base, seed)
    if k in ("ice", "packed_ice", "blue_ice"):
        return _ice(base, seed)
    if k in _METAL:
        return _bevel(base, seed)
    if k == "bookshelf":
        return _bookshelf(base, seed)
    if k == "tnt":
        return _tnt(base, seed)
    if k == "pumpkin":
        return _pumpkin(base, seed)
    if k in ("snow", "snow_block", "snow_layer"):
        return _noise(base, seed, 5.0)
    if k in ("white_wool",) or k.endswith("_wool"):
        return _noise(base, seed, 8.0)
    if k.endswith("_concrete"):
        return _noise(base, seed, 4.0)
    return _noise(base, seed, 10.0)