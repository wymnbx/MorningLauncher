"""原版方块贴图：直接从本机 Java 版本的 jar 里读 16×16 的 block 贴图。

启动器里本来就装着原版版本，`<版本>/<版本>.jar` 里就有 `assets/minecraft/textures/block/*.png`，
所以地图编辑器不用自带任何素材（不撑大 exe），运行时按需从 jar 里取一张 16×16 的图。

用法：
    pack = find_pack(mc_dir)        # 找一台装了原版贴图的 jar
    png = pack.png("minecraft:stone")   # bytes 或 None（没这张就退回纯色）
"""

from __future__ import annotations

import os
import zipfile

BLOCK_DIR = "assets/minecraft/textures/block/"

# 贴图文件名不叫方块名本身的，先查这张表
SPECIAL = {
    "grass_block": ["grass_block_top"],
    "podzol": ["podzol_top"],
    "mycelium": ["mycelium_top"],
    "dirt_path": ["dirt_path_top"],
    "farmland": ["farmland_top"],
    "farmland_moist": ["farmland_moist"],
    "water": ["water_still"],
    "lava": ["lava_still"],
    "flowing_water": ["water_flow"],
    "flowing_lava": ["lava_flow"],
    "redstone_wire": ["redstone_dust_dot", "redstone_dust_line0"],
    "snow": ["snow"],
    "cactus": ["cactus_top", "cactus_side"],
    "melon": ["melon_top"],
    "pumpkin": ["pumpkin_top"],
    "carved_pumpkin": ["carved_pumpkin"],
    "jack_o_lantern": ["jack_o_lantern"],
    "hay_block": ["hay_block_top"],
    "magma_block": ["magma"],
    "nether_portal": ["nether_portal"],
    "end_portal": ["end_portal"],
    "bricks": ["bricks"],
    "stone": ["stone"],
    "cobblestone": ["cobblestone"],
    "tall_grass": ["short_grass", "tall_grass_top", "tall_grass_bottom"],
    "short_grass": ["short_grass"],
    "fern": ["fern"],
    "large_fern": ["large_fern_top", "large_fern_bottom"],
    "dead_bush": ["dead_bush"],
    "sugar_cane": ["sugar_cane"],
    "kelp": ["kelp"],
    "seagrass": ["seagrass"],
    "lily_pad": ["lily_pad"],
    "torch": ["torch"],
    "wall_torch": ["torch"],
    "soul_torch": ["soul_torch"],
    "lantern": ["lantern"],
    "chain": ["chain"],
    "vine": ["vine"],
    "cobweb": ["cobweb"],
    "wheat": ["wheat_stage7", "wheat_stage0"],
    "carrots": ["carrots_stage3", "carrots_stage0"],
    "potatoes": ["potatoes_stage3", "potatoes_stage0"],
    "beetroots": ["beetroots_stage3", "beetroots_stage0"],
    "nether_wart": ["nether_wart_stage2", "nether_wart_stage0"],
    "sweet_berry_bush": ["sweet_berry_bush_stage3", "sweet_berry_bush_stage0"],
    "cocoa": ["cocoa_stage2", "cocoa_stage0"],
    "cauldron": ["cauldron_top", "cauldron_side"],
    "hopper": ["hopper_top", "hopper_outside"],
    "brewing_stand": ["brewing_stand"],
    "enchanting_table": ["enchanting_table_top", "enchanting_table_side"],
    "command_block": ["command_block_front", "command_block_side", "command_block"],
    "chain_command_block": ["chain_command_block_front", "chain_command_block_side"],
    "repeating_command_block": ["repeating_command_block_front", "repeating_command_block_side"],
    "structure_block": ["structure_block"],
    "jigsaw": ["jigsaw_top", "jigsaw_side"],
    "spawner": ["spawner"],
    "beacon": ["beacon"],
    "dragon_egg": ["dragon_egg"],
    "barrier": ["barrier"],
    "light": ["light"],
    "bedrock": ["bedrock"],
    "obsidian": ["obsidian"],
    "crying_obsidian": ["crying_obsidian"],
    "respawn_anchor": ["respawn_anchor_top", "respawn_anchor_side0"],
    "ancient_debris": ["ancient_debris_top", "ancient_debris_side"],
    "sculk": ["sculk"],
    "sculk_catalyst": ["sculk_catalyst_top", "sculk_catalyst_side"],
    "amethyst_block": ["amethyst_block"],
}

# 这些方块从正上方看到的是 *_top 那张图
TOP_SUFFIX = ("_log", "_wood", "_stem", "_hyphae")


def _norm(block) -> str:
    s = str(block or "").strip()
    if ":" in s:
        s = s.split(":", 1)[1]
    return s


def _candidates(k: str) -> list[str]:
    out: list[str] = []
    for n in SPECIAL.get(k, ()):
        out.append(n)
    if k.endswith(TOP_SUFFIX):
        out.append(k + "_top")
    out.append(k)
    out.append(k + "_top")
    out.append(k + "_side")
    out.append(k + "_still")
    out.append(k + "_front")
    seen, uniq = set(), []
    for n in out:
        if n not in seen:
            seen.add(n)
            uniq.append(n)
    return uniq


def _read_png(data) -> "object":
    return data


class TexturePack:
    """一个版本的方块贴图包（懒加载，读到的 png 字节会缓存）。"""

    def __init__(self, jar_path: str):
        self.jar_path = jar_path
        self.name = os.path.basename(jar_path)
        self._zip = zipfile.ZipFile(jar_path)
        self._names = set(self._zip.namelist())
        self._cache: dict[str, bytes | None] = {}

    # ------------------------------------------------------------------ 查询
    def has_block_dir(self) -> bool:
        return BLOCK_DIR in self._names

    def png(self, block) -> bytes | None:
        k = _norm(block)
        if not k:
            return None
        if k in self._cache:
            return self._cache[k]
        data = None
        for cand in _candidates(k):
            path = BLOCK_DIR + cand + ".png"
            if path in self._names:
                data = self._zip.read(path)
                break
        self._cache[k] = data
        return data

    def block_texture_count(self) -> int:
        return sum(1 for n in self._names if n.startswith(BLOCK_DIR) and n.endswith(".png"))

    def close(self) -> None:
        try:
            self._zip.close()
        except Exception:  # noqa: BLE001
            pass


def _version_jars(mc_dir: str) -> list[str]:
    """<mc>/java_versions/*/*.jar 和 <mc>/versions/*/*.jar（只挑像客户端的）。"""
    out: list[str] = []
    for sub in ("java_versions", "versions"):
        base = os.path.join(mc_dir, sub)
        if not os.path.isdir(base):
            continue
        try:
            names = os.listdir(base)
        except OSError:
            continue
        for v in names:
            d = os.path.join(base, v)
            if not os.path.isdir(d):
                continue
            try:
                for f in os.listdir(d):
                    if f.lower().endswith(".jar"):
                        out.append(os.path.join(d, f))
            except OSError:
                continue
    return out


def find_pack(mc_dir: str, prefer_version: str = "") -> TexturePack | None:
    """挑一个带方块贴图的 jar（优先 prefer_version 对应的版本，其次体积最大的）。"""
    jars = _version_jars(mc_dir)
    if not jars:
        return None
    jars.sort(key=lambda p: (-os.path.getsize(p) if os.path.exists(p) else 0))
    # 版本号匹配的排前面
    if prefer_version:
        jars.sort(key=lambda p: 0 if prefer_version in os.path.basename(os.path.dirname(p)) else 1)
    for jar in jars:
        try:
            pack = TexturePack(jar)
        except (OSError, zipfile.BadZipFile):
            continue
        if pack.has_block_dir():
            return pack
        pack.close()
    return None

