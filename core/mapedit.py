"""地图编辑器核心：直接读写世界里的方块（类似 Amulet 的缩小版）。

* Java 版：Anvil 区域文件（region/r.x.z.mca）。支持 1.18+ 的 block_states、1.16–1.17 的
  Palette/BlockStates（按 long 对齐）、1.13–1.15（跨 long 打包）；区块压缩 gzip / zlib /
  未压缩 / LZ4 都认，外部 .mcc 区块也能读。
* 基岩版：LevelDB 里的 SubChunkPrefix 记录（版本 8 / 9）。运行时 ID 调色板和 NBT 调色板
  （新版直接带方块名）都认；保存时把改动拼成一条 WriteBatch 追加到新 WAL 文件，
  不碰旧日志，游戏下次启动自己回放。
* 两边共用 MapSession：get_block / set_block / paint / fill / replace / undo / redo / save。

写盘之前都会先备份（Java：被改到的区域文件复制成 *.bak-时间；基岩：整个 db 复制成
db.bak-时间）。写的时候先写临时文件再替换，最坏情况只是「没改成」。
"""
from __future__ import annotations

import gzip
import hashlib
import os
import re
import shutil
import struct
import time
import zlib

from . import bdb, nbttree, worldedit
from .nbttree import (
    TAG_BYTE,
    TAG_COMPOUND,
    TAG_INT,
    TAG_LIST,
    TAG_LONG_ARRAY,
    TAG_SHORT,
    TAG_STRING,
)

AIR = "minecraft:air"
_AIR_NAMES = {"air", "cave_air", "void_air"}

JAVA_MIN_DV_NEW_PACK = 2529       # 20w17a 起区块调色板不再跨 long
JAVA_MIN_DV_118 = 2700            # 1.18 附近：-64..319 的世界高度
BEDROCK_DEFAULT_BLOCK_VERSION = (1 << 24) | (21 << 16) | (60 << 8) | 33   # 1.21.60.33


class MapError(Exception):
    """地图/区块读不了、改不了、存不了。"""


# ====================================================================== 维度

DIMS = (("overworld", "主世界"), ("nether", "下界"), ("end", "末地"))
DIM_LABEL = dict(DIMS)
# 旧布局：<存档>/region、<存档>/DIM-1/region、<存档>/DIM1/region
_JAVA_DIM_DIRS = {
    "overworld": "region",
    "nether": os.path.join("DIM-1", "region"),
    "end": os.path.join("DIM1", "region"),
}
# 新布局（1.21.9 / 26.x 起把每个维度放进 dimensions/ 里）：
#   <存档>/dimensions/minecraft/overworld/region 等
_JAVA_DIM_DIRS_NEW = {
    "overworld": os.path.join("dimensions", "minecraft", "overworld", "region"),
    "nether": os.path.join("dimensions", "minecraft", "the_nether", "region"),
    "end": os.path.join("dimensions", "minecraft", "the_end", "region"),
}
_BED_DIM_ID = {"overworld": 0, "nether": 1, "end": 2}


def _has_mca(folder: str) -> bool:
    try:
        return any(n.endswith(".mca") for n in os.listdir(folder))
    except OSError:
        return False


def dim_label(dim) -> str:
    return DIM_LABEL.get(dim, str(dim))


def java_dim_dir(world_dir: str, dim: str = "overworld") -> str:
    """Java 存档里某个维度的 region 目录（两种布局都认）。

    * 老存档：`<存档>/region`、`<存档>/DIM-1/region`、`<存档>/DIM1/region`
    * 新存档（1.21.9 / 26.x）：`<存档>/dimensions/minecraft/<overworld|the_nether|the_end>/region`

    两边都有 .mca 时优先新布局；都没有时返回老布局的路径（报错信息里看着顺眼）。
    """
    new = os.path.join(world_dir, _JAVA_DIM_DIRS_NEW.get(dim, ""))
    old = os.path.join(world_dir, _JAVA_DIM_DIRS.get(dim, "region"))
    if os.path.isdir(new) and _has_mca(new):
        return new
    if os.path.isdir(old) and _has_mca(old):
        return old
    if os.path.isdir(new):
        return new
    return old


def java_dim_available(world_dir: str, dim: str) -> bool:
    return _has_mca(java_dim_dir(world_dir, dim))


def bed_dim_id(dim) -> int:
    return _BED_DIM_ID.get(dim, 0)


# ====================================================================== 方块名字与颜色

# id（不带命名空间）→ 中文名
BLOCK_NAMES = {
    "air": "空气", "cave_air": "洞穴空气", "void_air": "虚空空气", "structure_void": "结构空位",
    "command_block": "命令方块", "chain_command_block": "连锁命令方块",
    "repeating_command_block": "循环命令方块", "barrier": "屏障", "light": "光源方块",
    "structure_block": "结构方块", "dragon_egg": "龙蛋", "beacon": "信标", "spawner": "刷怪笼",
    "hopper": "漏斗", "note_block": "音符盒", "jukebox": "唱片机", "bone_block": "骨块",
    "stone": "石头", "granite": "花岗岩", "diorite": "闪长岩", "andesite": "安山岩",
    "cobblestone": "圆石", "mossy_cobblestone": "苔石", "deepslate": "深板岩",
    "cobbled_deepslate": "深板岩圆石", "tuff": "凝灰岩", "calcite": "方解石",
    "dripstone_block": "滴水石块", "bedrock": "基岩", "obsidian": "黑曜石",
    "dirt": "泥土", "coarse_dirt": "砂土", "grass_block": "草方块", "podzol": "灰化土",
    "mycelium": "菌丝体", "sand": "沙子", "red_sand": "红沙", "sandstone": "砂岩",
    "gravel": "沙砾", "clay": "黏土", "mud": "泥巴", "snow": "雪", "snow_block": "雪块",
    "ice": "冰", "packed_ice": "浮冰", "blue_ice": "蓝冰",
    "oak_log": "橡木原木", "spruce_log": "云杉原木", "birch_log": "白桦原木",
    "jungle_log": "丛林原木", "acacia_log": "金合欢原木", "dark_oak_log": "深色橡木原木",
    "mangrove_log": "红树原木", "cherry_log": "樱花原木", "pale_oak_log": "苍白橡木原木",
    "oak_planks": "橡木木板", "spruce_planks": "云杉木板", "birch_planks": "白桦木板",
    "stone_bricks": "石砖", "bricks": "红砖块", "mud_bricks": "泥砖", "prismarine": "海晶石",
    "oak_leaves": "橡树树叶", "spruce_leaves": "云杉树叶", "birch_leaves": "白桦树叶",
    "glass": "玻璃", "tinted_glass": "遮光玻璃", "glowstone": "萤石", "sea_lantern": "海晶灯",
    "shroomlight": "菌光体", "ochre_froglight": "赭黄蛙明灯",
    "water": "水", "lava": "熔岩", "flowing_water": "流动的水", "flowing_lava": "流动的熔岩",
    "netherrack": "下界岩", "soul_sand": "灵魂沙", "soul_soil": "灵魂土",
    "basalt": "玄武岩", "blackstone": "黑石", "end_stone": "末地石",
    "gold_block": "金块", "iron_block": "铁块", "diamond_block": "钻石块",
    "emerald_block": "绿宝石块", "lapis_block": "青金石块", "redstone_block": "红石块",
    "coal_block": "煤炭块", "copper_block": "铜块", "netherite_block": "下界合金块",
    "quartz_block": "石英块", "hay_block": "干草块", "melon": "西瓜", "pumpkin": "南瓜",
    "bookshelf": "书架", "crafting_table": "工作台", "furnace": "熔炉",
    "chest": "箱子", "tnt": "TNT", "terracotta": "陶瓦", "farmland": "耕地",
    "white_wool": "白色羊毛", "red_wool": "红色羊毛", "orange_wool": "橙色羊毛",
    "yellow_wool": "黄色羊毛", "green_wool": "绿色羊毛", "cyan_wool": "青色羊毛",
    "blue_wool": "蓝色羊毛", "purple_wool": "紫色羊毛", "black_wool": "黑色羊毛",
    "white_concrete": "白色混凝土", "red_concrete": "红色混凝土", "orange_concrete": "橙色混凝土",
    "yellow_concrete": "黄色混凝土", "green_concrete": "绿色混凝土", "blue_concrete": "蓝色混凝土",
    "black_concrete": "黑色混凝土", "lime_concrete": "黄绿色混凝土",
    "oak_fence": "橡木栅栏", "oak_stairs": "橡木楼梯", "lantern": "灯笼",
    "copper_ore": "铜矿石", "coal_ore": "煤矿石", "iron_ore": "铁矿石",
    "gold_ore": "金矿石", "diamond_ore": "钻石矿石", "emerald_ore": "绿宝石矿石",
    "redstone_ore": "红石矿石", "lapis_ore": "青金石矿石",
}

# id（不带命名空间）→ (r, g, b)
BLOCK_COLORS = {
    "stone": (125, 125, 125), "granite": (154, 106, 92), "diorite": (188, 188, 190),
    "andesite": (136, 136, 138), "cobblestone": (110, 110, 110), "mossy_cobblestone": (100, 120, 95),
    "deepslate": (70, 70, 76), "cobbled_deepslate": (77, 77, 81), "tuff": (108, 109, 102),
    "calcite": (223, 224, 220), "bedrock": (48, 48, 48), "obsidian": (24, 18, 34),
    "dirt": (134, 96, 67), "coarse_dirt": (119, 85, 59), "grass_block": (92, 154, 62),
    "podzol": (121, 85, 50), "mycelium": (113, 104, 108), "sand": (219, 207, 163),
    "red_sand": (190, 102, 33), "sandstone": (216, 203, 155), "gravel": (128, 124, 122),
    "clay": (160, 164, 178), "mud": (60, 57, 61), "snow": (240, 246, 246),
    "snow_block": (249, 254, 254), "ice": (145, 183, 246), "packed_ice": (141, 180, 249),
    "blue_ice": (116, 167, 253), "oak_log": (102, 81, 50), "spruce_log": (58, 37, 16),
    "birch_log": (216, 211, 204), "jungle_log": (86, 65, 30), "acacia_log": (105, 100, 93),
    "dark_oak_log": (60, 46, 26), "mangrove_log": (84, 52, 36), "cherry_log": (54, 33, 44),
    "oak_planks": (162, 130, 78), "spruce_planks": (114, 84, 48), "birch_planks": (196, 179, 123),
    "stone_bricks": (122, 122, 122), "bricks": (150, 97, 83), "mud_bricks": (137, 103, 79),
    "prismarine": (99, 156, 151), "oak_leaves": (60, 114, 36), "spruce_leaves": (45, 92, 52),
    "birch_leaves": (104, 144, 62), "glass": (200, 225, 230), "tinted_glass": (60, 58, 70),
    "glowstone": (225, 195, 110), "sea_lantern": (170, 215, 213), "shroomlight": (240, 150, 80),
    "water": (52, 92, 200), "flowing_water": (62, 102, 210), "lava": (226, 104, 24),
    "flowing_lava": (236, 124, 34), "netherrack": (97, 38, 38), "soul_sand": (81, 62, 50),
    "soul_soil": (76, 57, 46), "basalt": (80, 82, 84), "blackstone": (42, 36, 41),
    "end_stone": (219, 222, 158), "gold_block": (246, 208, 61), "iron_block": (220, 220, 220),
    "diamond_block": (98, 219, 214), "emerald_block": (42, 203, 88),
    "lapis_block": (30, 67, 140), "redstone_block": (175, 24, 5), "coal_block": (16, 16, 16),
    "copper_block": (192, 107, 79), "netherite_block": (66, 61, 63), "quartz_block": (235, 229, 222),
    "hay_block": (170, 150, 40), "melon": (140, 160, 40), "pumpkin": (198, 118, 24),
    "bookshelf": (140, 112, 70), "crafting_table": (160, 112, 70), "furnace": (120, 120, 120),
    "chest": (170, 125, 60), "tnt": (200, 60, 50), "terracotta": (152, 94, 67),
    "farmland": (100, 70, 50), "white_wool": (233, 236, 236), "red_wool": (161, 39, 34),
    "orange_wool": (240, 118, 19), "yellow_wool": (248, 197, 39), "green_wool": (84, 109, 27),
    "cyan_wool": (21, 137, 145), "blue_wool": (53, 57, 157), "purple_wool": (121, 42, 172),
    "black_wool": (25, 25, 25), "white_concrete": (207, 213, 214), "red_concrete": (142, 32, 32),
    "orange_concrete": (224, 97, 0), "yellow_concrete": (241, 175, 21), "green_concrete": (73, 91, 36),
    "blue_concrete": (44, 46, 143), "black_concrete": (8, 10, 15), "lime_concrete": (94, 168, 24),
    "oak_fence": (156, 127, 76), "oak_stairs": (160, 130, 80), "lantern": (180, 140, 70),
    "copper_ore": (124, 124, 116), "coal_ore": (115, 115, 115), "iron_ore": (131, 127, 122),
    "gold_ore": (145, 132, 94), "diamond_ore": (129, 144, 148), "emerald_ore": (118, 132, 118),
    "redstone_ore": (132, 107, 107), "lapis_ore": (108, 122, 156),
}

# 界面「当前方块」下拉框里列出的常用方块
PRESET_BLOCKS = [
    "stone", "cobblestone", "deepslate", "granite", "diorite", "andesite", "stone_bricks",
    "dirt", "grass_block", "coarse_dirt", "sand", "red_sand", "sandstone", "gravel", "clay",
    "bedrock", "obsidian", "oak_log", "spruce_log", "birch_log", "oak_planks", "spruce_planks",
    "oak_leaves", "glass", "bricks", "mud_bricks", "water", "lava", "ice", "snow_block",
    "netherrack", "soul_sand", "basalt", "blackstone", "end_stone",
    "gold_block", "iron_block", "diamond_block", "emerald_block", "lapis_block",
    "redstone_block", "coal_block", "copper_block", "quartz_block", "tnt", "glowstone",
    "chest", "crafting_table", "furnace", "bookshelf", "hay_block", "pumpkin", "melon",
    "white_wool", "red_wool", "orange_wool", "yellow_wool", "green_wool", "blue_wool",
    "purple_wool", "black_wool", "white_concrete", "red_concrete", "orange_concrete",
    "yellow_concrete", "green_concrete", "blue_concrete", "black_concrete", "terracotta",
    "diamond_ore", "gold_ore", "iron_ore", "coal_ore", "emerald_ore",
]


def short_id(block: str) -> str:
    """'minecraft:oak_log' → 'oak_log'。"""
    s = str(block or AIR)
    return s.split(":", 1)[1] if ":" in s else s


def is_air(block) -> bool:
    if block is None:
        return False
    if isinstance(block, int):
        return block == 0
    return short_id(block) in _AIR_NAMES


def cn_name(block) -> str:
    """中文名（没有收录就返回原 id）。"""
    if isinstance(block, int):
        return f"运行时 ID {block}"
    if not block:
        return "未知"
    k = short_id(block)
    return BLOCK_NAMES.get(k, k)


# ---------------------------------------------------------------- 中文名拼装
# 方块 id 按词拆开逐个翻译再拼起来：overworld 里绝大多数方块都能这么得到中文名。
_CN_WORDS = {
    # 颜色 / 明暗
    "white": "白色", "orange": "橙色", "magenta": "品红色", "light_blue": "淡蓝色",
    "yellow": "黄色", "lime": "黄绿色", "pink": "粉红色", "gray": "灰色",
    "light_gray": "淡灰色", "cyan": "青色", "purple": "紫色", "blue": "蓝色",
    "brown": "棕色", "green": "绿色", "red": "红色", "black": "黑色",
    "dark": "深色", "pale": "苍白", "light": "淡",
    # 木种
    "oak": "橡木", "spruce": "云杉", "birch": "白桦", "jungle": "丛林",
    "acacia": "金合欢", "cherry": "樱花", "mangrove": "红树", "bamboo": "竹",
    "crimson": "绯红", "warped": "诡异", "stripped": "去皮",
    # 形状 / 构件
    "planks": "木板", "slab": "台阶", "stairs": "楼梯", "fence": "栅栏",
    "gate": "栅栏门", "door": "门", "trapdoor": "活板门", "sign": "告示牌",
    "hanging": "悬挂", "button": "按钮", "pressure": "压力", "plate": "板",
    "leaves": "树叶", "sapling": "树苗", "log": "原木", "wood": "木头",
    "hyphae": "菌丝体", "stem": "菌柄", "roots": "根", "sprouts": "苗",
    "bricks": "砖", "brick": "砖", "tiles": "瓦", "pane": "板", "bars": "栏杆",
    "wall": "墙", "carpet": "地毯", "bed": "床", "banner": "旗帜", "candle": "蜡烛",
    "glass": "玻璃", "stained": "染色", "wool": "羊毛", "concrete": "混凝土",
    "powder": "粉末", "terracotta": "陶瓦", "glazed": "带釉", "shulker": "潜影",
    "box": "盒", "carpet_": "地毯",
    # 石材 / 地形
    "stone": "石", "cobblestone": "圆石", "mossy": "苔藓", "cracked": "裂纹",
    "chiseled": "雕纹", "polished": "抛光", "smooth": "平滑", "cut": "切制",
    "deepslate": "深板岩", "cobbled": "碎", "tuff": "凝灰岩", "calcite": "方解石",
    "dripstone": "滴水石", "pointed": "尖", "netherrack": "下界岩", "quartz": "石英",
    "purpur": "紫珀", "prismarine": "海晶石", "dark_prismarine": "暗海晶石",
    "blackstone": "黑石", "basalt": "玄武岩", "soul": "灵魂", "soul_sand": "灵魂沙",
    "sand": "沙", "gravel": "沙砾", "clay": "黏土", "mud": "泥", "packed": "紧密",
    "ice": "冰", "snow": "雪", "dirt": "泥土", "grass": "草", "path": "小径",
    "farmland": "耕地", "podzol": "灰化土", "mycelium": "菌丝体", "end_stone": "末地石",
    "obsidian": "黑曜石", "bedrock": "基岩", "sponge": "海绵", "sculk": "幽匿",
    "amethyst": "紫水晶", "budding": "芽", "copper": "铜", "oxidized": "氧化",
    "weathered": "风化", "exposed": "斑驳", "waxed": "打蜡", "grate": "格栅",
    "resin": "树脂", "sulfur": "硫磺", "creaking": "嘎枝", "moss": "苔藓",
    "heart": "心", "mosaic": "马赛克", "harness": "马铠", "bundle": "收纳袋",
    "infested": "虫蚀", "reinforced": "加固", "heavy": "重质", "core": "核心",
    # 矿石
    "coal": "煤炭", "iron": "铁", "gold": "金", "diamond": "钻石", "emerald": "绿宝石",
    "lapis": "青金石", "redstone": "红石", "netherite": "下界合金", "copper_ore": "铜矿石",
    "ore": "矿石", "raw": "粗", "ancient": "远古", "debris": "残骸",
    # 植物 / 装饰
    "fern": "蕨", "large": "大型", "tall": "高", "short": "矮", "dead": "枯萎",
    "bush": "灌木", "flower": "花", "tulip": "郁金香", "dandelion": "蒲公英",
    "poppy": "虞美人", "cornflower": "矢车菊", "lily": "铃兰", "orchid": "兰花",
    "allium": "绒球葱", "azure": "蓝花", "bluet": "蓝花", "oxeye": "滨菊",
    "daisy": "雏菊", "sunflower": "向日葵", "lilac": "丁香", "rose": "玫瑰",
    "peony": "牡丹", "vine": "藤蔓", "kelp": "海带", "seagrass": "海草",
    "coral": "珊瑚", "tube": "管", "brain": "脑", "bubble": "气泡", "fire": "火",
    "horn": "角", "fan": "扇", "sea": "海", "pickle": "腌菜", "cactus": "仙人掌",
    "pumpkin": "南瓜", "melon": "西瓜", "carved": "雕刻", "jack": "南瓜灯",
    "o": "的", "hay": "干草", "wheat": "小麦", "carrots": "胡萝卜",
    "potatoes": "马铃薯", "beetroots": "甜菜根", "wart": "疣", "cocoa": "可可",
    "berry": "浆果", "sweet": "甜", "cave": "洞穴", "glow": "发光",
    "lichen": "地衣", "azalea": "杜鹃", "flowering": "盛开的", "spore": "孢子",
    "blossom": "花", "mushroom": "蘑菇", "brown_mushroom": "棕色蘑菇",
    "red_mushroom": "红色蘑菇", "lily_pad": "睡莲", "cobweb": "蜘蛛网",
    # 功能方块
    "crafting": "工作", "table": "台", "furnace": "熔炉", "blast": "高炉",
    "smoker": "烟熏炉", "chest": "箱子", "barrel": "木桶", "hopper": "漏斗",
    "dropper": "投掷器", "dispenser": "发射器", "piston": "活塞", "sticky": "黏性",
    "observer": "侦测器", "repeater": "中继器", "comparator": "比较器",
    "torch": "火把", "lantern": "灯笼", "campfire": "营火", "beacon": "信标",
    "conduit": "潮涌核心", "spawner": "刷怪笼", "spawn": "刷怪", "egg": "蛋",
    "dragon": "龙", "end": "末地", "portal": "传送门", "frame": "边框",
    "enchanting": "附魔", "anvil": "铁砧", "chipped": "开裂的", "damaged": "损坏的",
    "grindstone": "砂轮", "smithing": "锻造", "loom": "织布机", "cartography": "制图",
    "fletching": "制箭", "stonecutter": "切石机", "lectern": "讲台",
    "composter": "堆肥桶", "cauldron": "炼药锅", "brewing": "酿造", "stand": "台",
    "bell": "钟", "note": "音符", "jukebox": "唱片机", "chest_boat": "运输船",
    "daylight": "阳光", "detector": "探测器", "target": "标靶", "tripwire": "绊线",
    "lever": "拉杆", "rail": "铁轨", "powered": "动力", "activator": "激活",
    "minecart": "矿车", "tnt": "TNT", "firework": "烟花", "cake": "蛋糕",
    "composter_": "堆肥桶", "beacon_": "信标",
    # 下界 / 末地 / 新版本
    "nether": "下界", "quartz_block": "石英块", "glowstone": "荧石", "magma": "岩浆块",
    "shroomlight": "菌光体", "froglight": "蛙明灯", "ochre": "赭色",
    "verdant": "青翠", "pearlescent": "珠光", "chorus": "紫颂", "purpur_block": "紫珀块",
    "end_stone_bricks": "末地石砖", "sulfur_": "硫磺", "bone": "骨", "block": "块",
    "fence_gate": "栅栏门", "sea_pickle": "海泡菜", "pressure_plate": "压力板",
    "wire": "线", "dust": "粉", "pot": "花盆", "flower_pot": "花盆", "bud": "芽",
    "chain": "锁链", "iron_bars": "铁栏杆", "ladder": "梯子", "scaffolding": "脚手架",
    "vine_": "藤蔓", "cobblestone_": "圆石",
}


def block_cn(block) -> str:
    """方块的中文名：整块命中就用 BLOCK_NAMES，否则按词拆开拼（翻不出就退回短 id）。"""
    if block is None or isinstance(block, int):
        return ""
    k = short_id(block)
    if k in BLOCK_NAMES:
        return BLOCK_NAMES[k]
    words = k.split("_")
    out, i, hit = [], 0, False
    while i < len(words):
        for n in (4, 3, 2, 1):
            if i + n > len(words):
                continue
            seg = "_".join(words[i:i + n])
            cn = _CN_WORDS.get(seg)
            if cn:
                out.append(cn)
                i += n
                hit = True
                break
        else:
            out.append(words[i])
            i += 1
    if not hit:
        return k
    # 只要还有没翻出来的英文词，就整体退回 id —— 免得出现「magic块」这种半中半英
    for w in out:
        if w and all(ord(c) < 128 for c in w) and not w.isdigit():
            return k
    return "".join(out)


def block_label(block) -> str:
    """界面显示用：'石头 · minecraft:stone'。"""
    if isinstance(block, int):
        return f"运行时 ID {block}"
    if not block:
        return "未知方块"
    cn = block_cn(block)
    if cn and cn != block and cn != short_id(block):
        return f"{cn} · {block}"
    return str(block)


def block_color(block):
    """方块颜色 (r, g, b)；空气返回 None（画透明底）。"""
    if block is None:
        return None
    if isinstance(block, int):
        return (90, 90, 100)
    if is_air(block):
        return None
    k = short_id(block)
    col = BLOCK_COLORS.get(k)
    if col is not None:
        return col
    for suffix in ("_planks", "_wool", "_concrete", "_log", "_leaves", "_terracotta",
                   "_bricks", "_block", "_ore"):
        if k.endswith(suffix) and suffix == "_planks":
            return (162, 130, 78)
    h = hashlib.md5(k.encode("utf-8")).digest()
    return (62 + h[0] % 140, 62 + h[1] % 140, 62 + h[2] % 140)


def default_namespaced(name: str) -> str:
    name = (name or "").strip()
    if not name:
        return AIR
    return name if ":" in name else "minecraft:" + name


# ====================================================================== Java：区域文件

def lz4_block_decompress(src: bytes) -> bytes:
    """LZ4 块格式解压（Java 1.20.5+ 区块压缩类型 4）。"""
    out = bytearray()
    i, n = 0, len(src)
    while i < n:
        token = src[i]
        i += 1
        lit = token >> 4
        if lit == 15:
            while True:
                if i >= n:
                    raise MapError("LZ4 数据损坏")
                b = src[i]
                i += 1
                lit += b
                if b != 255:
                    break
        if i + lit > n:
            raise MapError("LZ4 数据损坏")
        out += src[i:i + lit]
        i += lit
        if i >= n:
            break
        if i + 2 > n:
            raise MapError("LZ4 数据损坏")
        offset = src[i] | (src[i + 1] << 8)
        i += 2
        if offset == 0 or offset > len(out):
            raise MapError("LZ4 数据损坏")
        ml = token & 15
        if ml == 15:
            while True:
                if i >= n:
                    raise MapError("LZ4 数据损坏")
                b = src[i]
                i += 1
                ml += b
                if b != 255:
                    break
        ml += 4
        start = len(out) - offset
        for k in range(ml):
            out.append(out[start + k])
    return bytes(out)


def _decompress_chunk(comp: int, blob: bytes) -> bytes:
    try:
        if comp == 1:
            return gzip.decompress(blob)
        if comp == 2:
            return zlib.decompress(blob)
        if comp == 3:
            return blob
        if comp == 4:
            return lz4_block_decompress(blob)
    except MapError:
        raise
    except Exception as e:  # noqa: BLE001
        raise MapError(f"区块解压失败（类型 {comp}）：{e}") from e
    raise MapError(f"不认识的区块压缩类型 {comp}")


class JavaRegion:
    """一个 r.x.z.mca：头部是 1024 个位置项 + 1024 个时间戳，后面是 4KB 扇区。"""

    def __init__(self, path: str, rx: int, rz: int):
        self.path = path
        self.rx, self.rz = rx, rz
        with open(path, "rb") as f:
            self.data = f.read()
        if len(self.data) < 8192:
            raise MapError("区域文件太小（不到 8KB）")
        hdr = self.data[:4096]
        self.locs: list[tuple[int, int]] = []
        for i in range(1024):
            raw = int.from_bytes(hdr[i * 4:i * 4 + 4], "big")
            self.locs.append((raw >> 8, raw & 0xFF))
        ts = self.data[4096:8192]
        self.ts = [int.from_bytes(ts[i * 4:i * 4 + 4], "big") for i in range(1024)]

    def raw_blob(self, idx: int) -> bytes | None:
        """某格子的原始存储（4 字节长度 + 1 字节压缩类型 + 数据），外部 .mcc 会并进来。"""
        off, cnt = self.locs[idx]
        if not off or not cnt:
            return None
        pos = off * 4096
        if pos + 5 > len(self.data):
            return None
        ln = int.from_bytes(self.data[pos:pos + 4], "big")
        comp = self.data[pos + 4]
        if comp & 0x80:                       # 外部文件 c.x.z.mcc
            cx = self.rx * 32 + (idx & 31)
            cz = self.rz * 32 + (idx >> 5)
            ext = os.path.join(os.path.dirname(self.path), f"c.{cx}.{cz}.mcc")
            if not os.path.isfile(ext):
                return None
            with open(ext, "rb") as f:
                body = f.read()
            return struct.pack(">I", len(body)) + bytes([comp & 0x7F]) + body
        blob = self.data[pos + 5:pos + 5 + ln]
        if len(blob) < ln:
            return None
        return struct.pack(">I", ln) + bytes([comp]) + blob

    def chunk_payload(self, lx: int, lz: int) -> tuple[int, bytes] | None:
        idx = lx + lz * 32
        raw = self.raw_blob(idx)
        if raw is None:
            return None
        return raw[4], raw[5:]


# ---------------------------------------------------------------- Java 调色板打包

def _unpack_java(data, n_pal: int, prefer: str = "padded") -> list[int] | None:
    """把 4096 个调色板索引解出来；长度对不上返回 None。"""
    n = 4096
    if n_pal <= 1 and not data:
        return [0] * n
    if not data:
        return None
    bits = max(4, (max(1, n_pal) - 1).bit_length())
    mask = (1 << bits) - 1

    def padded(b: int) -> list[int] | None:
        vpl = 64 // b
        need = (n + vpl - 1) // vpl
        if len(data) != need:
            return None
        m = (1 << b) - 1
        out = [0] * n
        for i in range(n):
            out[i] = (data[i // vpl] >> ((i % vpl) * b)) & m
        return out

    def spanning(b: int) -> list[int] | None:
        need = (n * b + 63) // 64
        if len(data) < need or len(data) > need + 1:
            return None
        m = (1 << b) - 1
        out = [0] * n
        for i in range(n):
            bp = i * b
            li = bp >> 6
            off = bp & 63
            v = ((data[li] & 0xFFFFFFFFFFFFFFFF) >> off) & m
            if off + b > 64:
                v |= (((data[li + 1] & 0xFFFFFFFFFFFFFFFF) << (64 - off))) & m
            out[i] = v
        return out

    order = ["spanning", "padded"] if prefer == "spanning" else ["padded", "spanning"]
    for kind in order:
        got = spanning(bits) if kind == "spanning" else padded(bits)
        if got is not None:
            return got
    # 兜底：也许调色板用了非标准的位数
    for b in range(4, 25):
        for kind in order:
            if (1 << b) < n_pal:
                continue
            got = spanning(b) if kind == "spanning" else padded(b)
            if got is not None:
                return got
    return None


def _pack_java(values: list[int], n_pal: int, kind: str) -> list[int] | None:
    """索引 → long 数组（有符号 64 位，直接塞进 NBT）。调色板只有 1 项返回 None（不写 data）。"""
    if n_pal <= 1:
        return None
    bits = max(4, (n_pal - 1).bit_length())
    mask = (1 << bits) - 1
    n = len(values)
    acc: list[int]
    if kind == "spanning":
        nlongs = (n * bits + 63) // 64
        acc = [0] * nlongs
        for i, v in enumerate(values):
            v &= mask
            bp = i * bits
            li = bp >> 6
            off = bp & 63
            acc[li] |= (v << off) & 0xFFFFFFFFFFFFFFFF
            if off + bits > 64:
                acc[li + 1] |= v >> (64 - off)
    else:
        vpl = 64 // bits
        nlongs = (n + vpl - 1) // vpl
        acc = [0] * nlongs
        for i, v in enumerate(values):
            acc[i // vpl] |= (v & mask) << ((i % vpl) * bits)
    return [x - (1 << 64) if x >= (1 << 63) else x for x in acc]


_PAL_STRING = "string"     # 调色板元素就是方块名字符串（26.x 新格式，无属性的方块）
_PAL_NAME = "name"         # 老格式：{"Name": "...", "Properties": {...}}
_PAL_ID = "id"             # 26.x 带属性：{"id": "...", "properties": {...}}；无属性时用 {"": "..."}


def _pal_style(pal_t) -> str:
    """看这个 palette 列表的元素类型，决定写回时用哪种格式（原样还回去最安全）。"""
    v = getattr(pal_t, "value", None)
    if not isinstance(v, tuple) or len(v) != 2:
        return _PAL_NAME
    etype, items = v
    if etype == TAG_STRING:
        return _PAL_STRING
    for e in list(items)[:8]:
        if e.type == TAG_COMPOUND:
            bag = e.value
            if "Name" in bag:
                return _PAL_NAME
            if "id" in bag or "" in bag:
                return _PAL_ID
    return _PAL_NAME


def _pal_tag(entry, style: str = _PAL_NAME) -> nbttree.Tag:
    name, props = entry
    if style == _PAL_STRING:
        return nbttree.string(name)
    t = nbttree.compound()
    if style == _PAL_ID:
        if props:
            t.value["id"] = nbttree.string(name)
            pc = nbttree.compound()
            for k, v in props:
                pc.value[k] = nbttree.string(v)
            t.value["properties"] = pc
        else:
            t.value[""] = nbttree.string(name)
        return t
    t.value["Name"] = nbttree.string(name)
    if props:
        pc = nbttree.compound()
        for k, v in props:
            pc.value[k] = nbttree.string(v)
        t.value["Properties"] = pc
    return t


def _pal_parse(tag) -> tuple[str, tuple]:
    if tag.type == TAG_STRING:                       # 26.x：直接是方块名
        return (str(tag.value), ()) if isinstance(tag.value, str) else (AIR, ())
    if tag.type != TAG_COMPOUND:
        return (AIR, ())
    bag = tag.value
    nt = bag.get("Name")
    if nt is None:
        nt = bag.get("id")
    if nt is None:
        nt = bag.get("")
    name = nt.value if nt is not None and isinstance(nt.value, str) else AIR
    props = ()
    pt = bag.get("Properties")
    if pt is None:
        pt = bag.get("properties")
    if pt is not None and pt.type == TAG_COMPOUND:
        props = tuple(sorted((str(k), str(v.value)) for k, v in pt.value.items()))
    return (name, props)


class _JSection:
    __slots__ = ("sy", "kind", "palette", "values", "tag", "dirty", "new", "pal_style")

    def __init__(self, sy: int, kind: str, palette: list, values: list[int],
                 tag: dict | None, new: bool = False, pal_style: str = _PAL_NAME):
        self.sy = sy
        self.kind = kind                    # modern / padded / spanning
        self.palette = palette              # list[(name, props)]
        self.values = values                # list[int] len 4096
        self.tag = tag                      # 所属 section 的 compound 字典
        self.pal_style = pal_style          # 写回时调色板用哪种格式
        self.dirty = False
        self.new = new


class JavaChunk:
    """一个区块：sections[节号] → _JSection；get_block / set_block 用区块内坐标（0–15）。"""

    def __init__(self, cx: int, cz: int, root: nbttree.Tag, dv: int, layout: str):
        self.cx, self.cz = cx, cz
        self.root = root
        self.dv = dv
        self.layout = layout                # modern（1.18+）| legacy（Sections）
        self.sections: dict[int, _JSection] = {}
        self.dirty = False
        self.broken = False
        if layout == "legacy":
            self.pack_kind = "spanning" if (0 < dv < JAVA_MIN_DV_NEW_PACK) else "padded"
        else:
            self.pack_kind = "modern"
        try:
            self._parse()
        except MapError:
            raise
        except Exception as e:  # noqa: BLE001
            raise MapError(f"区块 NBT 结构不对：{e}") from e

    # ---- 解析
    def _parse(self) -> None:
        bag = self.root.value
        if self.layout == "modern":
            lst = bag.get("sections")
            items = lst.value[1] if (lst is not None and lst.type == TAG_LIST) else []
            for item in items:
                if item.type != TAG_COMPOUND:
                    continue
                sb = item.value
                yt = sb.get("Y")
                if yt is None:
                    continue
                sy = yt.as_int(0)
                bs = sb.get("block_states")
                if bs is None or bs.type != TAG_COMPOUND:
                    continue
                bb = bs.value
                pal_t = bb.get("palette")
                if pal_t is None or pal_t.type != TAG_LIST:
                    continue
                pal = [_pal_parse(e) for e in pal_t.value[1]]
                dt = bb.get("data")
                data = dt.value if (dt is not None and dt.type == TAG_LONG_ARRAY) else []
                vals = _unpack_java(data, len(pal), "padded")
                if vals is None:
                    raise MapError(f"区块 {self.cx},{self.cz} 第 {sy} 节的方块数据长度不对")
                self.sections[sy] = _JSection(sy, "modern", pal, vals, sb,
                                              pal_style=_pal_style(pal_t))
        else:
            lst = bag.get("Sections")
            items = lst.value[1] if (lst is not None and lst.type == TAG_LIST) else []
            for item in items:
                if item.type != TAG_COMPOUND:
                    continue
                sb = item.value
                yt = sb.get("Y")
                if yt is None:
                    continue
                sy = yt.as_int(0)
                pal_t = sb.get("Palette")
                if pal_t is None:
                    if sb.get("Blocks") is not None:
                        raise MapError("这个区块是 1.13 以前的老格式，暂不支持")
                    continue
                if pal_t.type != TAG_LIST:
                    continue
                pal = [_pal_parse(e) for e in pal_t.value[1]]
                dt = sb.get("BlockStates")
                data = dt.value if (dt is not None and dt.type == TAG_LONG_ARRAY) else []
                vals = _unpack_java(data, len(pal), self.pack_kind)
                if vals is None:
                    raise MapError(f"区块 {self.cx},{self.cz} 第 {sy} 节的方块数据长度不对")
                self.sections[sy] = _JSection(sy, self.pack_kind, pal, vals, sb)

    # ---- 读写
    @staticmethod
    def _idx(x: int, y: int, z: int) -> int:
        return ((y & 15) << 8) | ((z & 15) << 4) | (x & 15)

    def section_spans(self, yi: int):
        """3D 用：这一节 256 列的实心连续段（局部高度 0–15）。

        返回 list[256]，每项是 [(top, bottom), ...]（bottom 含）；没这一节返回 None。
        索引 i = (z&15)*16 + (x&15)，和区块里方块数据的排列一致。
        """
        sec = self.sections.get(yi)
        if sec is None:
            return None
        pal = sec.palette
        if not pal or len(pal) > 256:
            return None
        tbl = bytearray(256)
        for i, (name, _props) in enumerate(pal):
            if not is_air(name):
                tbl[i] = 1
        try:
            raw = bytes(sec.values)
        except (ValueError, TypeError):
            return None
        if len(raw) != 4096:
            return None
        solid = raw.translate(bytes(tbl))
        if b"\x01" not in solid:          # 整节全空，白跑
            return None
        out: list[list[tuple[int, int]]] = []
        for i in range(256):
            col = solid[i::256]           # 16 字节，下标就是 (y & 15)
            spans: list[tuple[int, int]] = []
            hi = 15
            while hi >= 0 and len(spans) < 8:
                p = col.rfind(b"\x01", 0, hi + 1)
                if p < 0:
                    break
                q = col.rfind(b"\x00", 0, p)
                spans.append((p, q + 1 if q >= 0 else 0))
                hi = q - 1 if q >= 0 else -1
            out.append(spans)
        return out

    def get_block(self, x: int, y: int, z: int) -> str:
        sec = self.sections.get(y >> 4)
        if sec is None:
            return AIR
        i = sec.values[self._idx(x, y, z)]
        if i < 0 or i >= len(sec.palette):
            return AIR
        return sec.palette[i][0]

    def get_state(self, x: int, y: int, z: int) -> tuple[str, tuple]:
        sec = self.sections.get(y >> 4)
        if sec is None:
            return (AIR, ())
        i = sec.values[self._idx(x, y, z)]
        if i < 0 or i >= len(sec.palette):
            return (AIR, ())
        return sec.palette[i]

    def set_block(self, x: int, y: int, z: int, name: str, allow_new: bool = True) -> bool:
        sy = y >> 4
        key = (name, ())
        sec = self.sections.get(sy)
        if sec is None:
            if not allow_new:
                return False
            kind = "modern" if self.layout == "modern" else self.pack_kind
            # 同区块其他节用哪种调色板格式，新节就跟着用（26.x 的字符串调色板别写成老格式）
            style = _PAL_NAME
            for other in self.sections.values():
                style = getattr(other, "pal_style", _PAL_NAME)
                break
            sec = _JSection(sy, kind, [(AIR, ()), key], [0] * 4096, None, new=True,
                            pal_style=style)
            self.sections[sy] = sec
        i = self._idx(x, y, z)
        cur = sec.values[i]
        if sec.palette[cur] == key:
            return False
        try:
            pi = sec.palette.index(key)
        except ValueError:
            sec.palette.append(key)
            pi = len(sec.palette) - 1
        sec.values[i] = pi
        sec.dirty = True
        self.dirty = True
        return True

    # ---- 写回 NBT
    def flush(self) -> None:
        if not self.dirty:
            return
        bag = self.root.value
        for sy, sec in self.sections.items():
            if not sec.dirty and not sec.new:
                continue
            if sec.new:
                item = nbttree.compound()
                item.value["Y"] = nbttree.byte(sy)
                if self.layout == "modern":
                    item.value["block_states"] = nbttree.compound()
                sec.tag = item.value
                lname = "sections" if self.layout == "modern" else "Sections"
                lst = bag.get(lname)
                if lst is None or lst.type != TAG_LIST:
                    lst = nbttree.list_tag(TAG_COMPOUND, [])
                    bag[lname] = lst
                lst.value[1].append(item)
                sec.new = False
            sb = sec.tag
            if sb is None:
                continue
            packed = _pack_java(sec.values, len(sec.palette), sec.kind)
            style = getattr(sec, "pal_style", _PAL_NAME)
            etype = TAG_STRING if style == _PAL_STRING else TAG_COMPOUND
            pal_tag = nbttree.list_tag(etype, [_pal_tag(e, style) for e in sec.palette])
            if sec.kind == "modern":
                bs = sb.get("block_states")
                if bs is None or bs.type != TAG_COMPOUND:
                    bs = nbttree.compound()
                    sb["block_states"] = bs
                bb = bs.value
                bb["palette"] = pal_tag
                if packed is None:
                    bb.pop("data", None)
                else:
                    bb["data"] = nbttree.long_array(packed)
            else:
                sb["Palette"] = pal_tag
                if packed is None:
                    sb.pop("BlockStates", None)
                else:
                    sb["BlockStates"] = nbttree.long_array(packed)
            sec.dirty = False
        self.dirty = False

    def to_bytes(self) -> bytes:
        self.flush()
        return nbttree.dump_payload(self.root, little=False)


class JavaWorld:
    """一个 Java 存档的某个维度：region 目录里所有 r.x.z.mca。"""

    def __init__(self, world_dir: str, dim: str = "overworld"):
        self.dir = world_dir
        self.dim = dim if dim in DIM_LABEL else "overworld"
        self.region_dir = java_dim_dir(world_dir, self.dim)
        self._regions: dict[tuple[int, int], JavaRegion | None] = {}
        self._chunks: dict[tuple[int, int], JavaChunk | None] = {}
        self._bad: set[tuple[int, int]] = set()
        self.present: dict[tuple[int, int], bool] = {}
        self.dirty: list[JavaChunk] = []
        self._dv_hint: int | None = None

    # ---- 扫描
    def scan(self) -> dict[tuple[int, int], bool]:
        present: dict[tuple[int, int], bool] = {}
        if os.path.isdir(self.region_dir):
            for name in os.listdir(self.region_dir):
                m = re.match(r"^r\.(-?\d+)\.(-?\d+)\.mca$", name)
                if not m:
                    continue
                rx, rz = int(m.group(1)), int(m.group(2))
                reg = self.region(rx, rz)
                if reg is None:
                    continue
                for idx, (off, _cnt) in enumerate(reg.locs):
                    if off:
                        present[(rx * 32 + (idx & 31), rz * 32 + (idx >> 5))] = True
        self.present = present
        return present

    def region(self, rx: int, rz: int) -> JavaRegion | None:
        if (rx, rz) in self._regions:
            return self._regions[(rx, rz)]
        path = os.path.join(self.region_dir, f"r.{rx}.{rz}.mca")
        reg: JavaRegion | None = None
        if os.path.isfile(path):
            try:
                reg = JavaRegion(path, rx, rz)
            except (OSError, MapError):
                reg = None
        # 控制内存：只留最近用到的 12 个区域
        if len(self._regions) >= 12:
            old = next(iter(self._regions))
            self._regions.pop(old, None)
        self._regions[(rx, rz)] = reg
        return reg

    def chunk(self, cx: int, cz: int) -> JavaChunk | None:
        key = (cx, cz)
        if key in self._bad:
            return None
        if key in self._chunks:
            return self._chunks[key]
        chunk = None
        if self.present.get(key):
            reg = self.region(cx >> 5, cz >> 5)
            payload = reg.chunk_payload(cx & 31, cz & 31) if reg is not None else None
            if payload is not None:
                comp, blob = payload
                try:
                    raw = _decompress_chunk(comp, blob)
                    root, _used = nbttree.parse_payload(raw, little=False)
                    bag = root.value
                    modern = isinstance(bag.get("sections"), nbttree.Tag) and \
                        bag["sections"].type == TAG_LIST
                    dv_t = bag.get("DataVersion")
                    dv = dv_t.as_int(0) if dv_t is not None else 0
                    chunk = JavaChunk(cx, cz, root, dv, "modern" if modern else "legacy")
                    if self._dv_hint is None and dv:
                        self._dv_hint = dv
                except MapError:
                    chunk = None
                except Exception:  # noqa: BLE001 — 坏区块只当空气，不能连累整张图
                    chunk = None
        if chunk is None:
            self._bad.add(key)
            self._chunks[key] = None
            return None
        self._chunks[key] = chunk
        return chunk

    def data_version_hint(self) -> int:
        if self._dv_hint is None:
            for (cx, cz) in list(self.present)[:12]:
                self.chunk(cx, cz)
                if self._dv_hint:
                    break
        return self._dv_hint or 0

    # ---- 保存
    def save(self) -> dict:
        """把所有改过的区块写回区域文件（先备份被改到的 .mca）。"""
        dirty = [c for c in self._chunks.values() if c is not None and c.dirty]
        if not dirty:
            return {"regions": [], "chunks": 0, "backup": ""}
        by_region: dict[tuple[int, int], dict[int, bytes]] = {}
        for c in dirty:
            body = c.to_bytes()
            comp = zlib.compress(body, 6)
            raw = struct.pack(">I", len(comp)) + b"\x02" + comp      # 长度 = 盘上压缩数据的字节数
            if (len(raw) + 4095) // 4096 > 255:
                raise MapError(f"区块 {c.cx},{c.cz} 改完太大，塞不进区域文件")
            by_region.setdefault((c.cx >> 5, c.cz >> 5), {})[(c.cx & 31) + (c.cz & 31) * 32] = raw
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backups: list[str] = []
        done: list[str] = []
        for (rx, rz), changes in by_region.items():
            path = os.path.join(self.region_dir, f"r.{rx}.{rz}.mca")
            bak = f"{path}.bak-{stamp}"
            if os.path.isfile(path):
                n = 2
                while os.path.exists(bak):
                    bak = f"{path}.bak-{stamp}-{n}"
                    n += 1
                shutil.copy2(path, bak)
                backups.append(bak)
            _rewrite_region(path, rx, rz, changes)
            done.append(os.path.basename(path))
        for c in dirty:
            c.dirty = False
        # 区域文件的字节缓存已经旧了，下次从磁盘重新读；区块对象本身是最新的，留着
        for key in by_region:
            self._regions.pop(key, None)
        return {"regions": done, "chunks": len(dirty), "backup": "; ".join(backups)}


def _rewrite_region(path: str, rx: int, rz: int, changes: dict[int, bytes]) -> None:
    """整份重写区域文件：没改的区块原样搬（原始压缩字节不动），改过的换成新字节。"""
    old = JavaRegion(path, rx, rz) if os.path.isfile(path) else None
    blobs: dict[int, bytes] = {}
    ts: dict[int, int] = {}
    if old is not None:
        for idx in range(1024):
            if old.locs[idx][0]:
                raw = old.raw_blob(idx)
                if raw is not None:
                    blobs[idx] = raw
                    ts[idx] = old.ts[idx]
    now = int(time.time())
    for idx, raw in changes.items():
        blobs[idx] = raw
        ts[idx] = now
    header = bytearray(8192)
    out = bytearray(8192)
    sector = 2
    for idx in sorted(blobs):
        raw = blobs[idx]
        sectors = (len(raw) + 4095) // 4096
        if sectors > 255:
            raise MapError(f"区块太大（{len(raw)} 字节），区域文件塞不下")
        if sectors <= 0:
            continue
        header[idx * 4:idx * 4 + 4] = ((sector << 8) | sectors).to_bytes(4, "big")
        header[4096 + idx * 4:4100 + idx * 4] = (ts.get(idx, now) & 0xFFFFFFFF).to_bytes(4, "big")
        out += raw
        pad = sectors * 4096 - len(raw)
        if pad:
            out += b"\x00" * pad
        sector += sectors
    out[:8192] = header
    folder = os.path.dirname(os.path.abspath(path)) or "."
    tmp = os.path.join(folder, f".{os.path.basename(path)}.tmp-{os.getpid()}")
    try:
        with open(tmp, "wb") as f:
            f.write(out)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
    # 原来放在外部 .mcc 里的区块已经并回 .mca，旧文件清理掉
    if old is not None:
        for idx, (off, _cnt) in enumerate(old.locs):
            if not off:
                continue
            pos = off * 4096
            if pos + 5 > len(old.data):
                continue
            if old.data[pos + 4] & 0x80:
                cx = rx * 32 + (idx & 31)
                cz = rz * 32 + (idx >> 5)
                ext = os.path.join(folder, f"c.{cx}.{cz}.mcc")
                if os.path.isfile(ext) and idx in blobs:
                    try:
                        os.remove(ext)
                    except OSError:
                        pass


# ====================================================================== 基岩：子区块

_BED_CHUNK_TAGS = {0x2B, 0x2C, 0x2D, 0x2E, 0x2F, 0x30, 0x31, 0x32, 0x33, 0x34, 0x35, 0x36,
                   0x37, 0x38, 0x39, 0x3A, 0x3B, 0x3C, 0x3D, 0x3E, 0x3F, 0x40, 0x41, 0x42,
                   0x43, 0x44, 0x45, 0x46, 0x47, 0x48, 0x49, 0x4A, 0x4B, 0x4C, 0x4D, 0x4E,
                   0x4F, 0x50, 0x76}


def bed_key_parts(key: bytes):
    """区块键 → (cx, cz, dim, tag, y)；不是区块键返回 None。

    主世界：x(4LE) z(4LE) tag(1) [y(1)]；下界/末地中间多 4 字节维度（1 / 2）。
    """
    n = len(key)
    if n in (9, 10):
        x, z = struct.unpack_from("<ii", key, 0)
        return x, z, 0, key[8], (key[9] if n == 10 else None)
    if n in (13, 14):
        dim = key[8:12]
        if dim not in (b"\x01\x00\x00\x00", b"\x02\x00\x00\x00") or key[12] not in _BED_CHUNK_TAGS:
            return None
        x, z = struct.unpack_from("<ii", key, 0)
        return x, z, int.from_bytes(dim, "little"), key[12], (key[13] if n == 14 else None)
    return None


def bed_sub_key(cx: int, cz: int, yi: int, dim: int = 0) -> bytes:
    """子区块键：主世界 10 字节（x,z,tag,y）；下界/末地 14 字节（中间多 4 字节维度）。"""
    tag = bytes([0x2F, yi & 0xFF])
    head = struct.pack("<ii", cx, cz)
    if not dim:
        return head + tag
    return head + struct.pack("<I", int(dim) & 0xFFFFFFFF) + tag


class _BedStorage:
    """子区块里的一层（第 0 层是方块本体，第 1 层多半是水）。"""

    __slots__ = ("runtime", "entries", "values")

    def __init__(self, runtime: bool, entries: list[dict], values: list[int]):
        self.runtime = runtime
        self.entries = entries        # [{"name": str|None, "raw": bytes, "plain": bool}]
        self.values = values          # list[int] len 4096，指向 entries

    def key_of(self, i: int):
        e = self.entries[i]
        if self.runtime:
            return struct.unpack("<I", e["raw"][:4])[0]
        return e["name"] or AIR

    def find(self, block) -> int:
        """调色板里找这个方块（优先没带 states 的那一项）；找不到返回 -1。"""
        if self.runtime:
            if not isinstance(block, int):
                return -1
            want = struct.pack("<I", block & 0xFFFFFFFF)
            for i, e in enumerate(self.entries):
                if e["raw"] == want:
                    return i
            return -1
        if not isinstance(block, str):
            return -1
        name = default_namespaced(block)
        loose = -1
        for i, e in enumerate(self.entries):
            if e["name"] == name:
                if e.get("plain"):
                    return i
                if loose < 0:
                    loose = i
        return loose

    def add(self, block, version: int) -> int:
        if self.runtime:
            raw = struct.pack("<I", int(block) & 0xFFFFFFFF)
            self.entries.append({"name": None, "raw": raw, "plain": True})
        else:
            name = default_namespaced(block)
            raw = _bed_entry_nbt(name, version)
            self.entries.append({"name": name, "raw": raw, "plain": True})
        return len(self.entries) - 1


def _bed_entry_nbt(name: str, version: int) -> bytes:
    tag = nbttree.compound()
    tag.value["name"] = nbttree.string(name)
    tag.value["states"] = nbttree.compound()
    tag.value["version"] = nbttree.int_tag(int(version))
    return nbttree.dump_payload(tag, little=True)


class BedSubChunk:
    """一个 16×16×16 子区块（子区块格式版本 8 / 9）。"""

    def __init__(self, version: int = 9, index: int = 0,
                 storages: list[_BedStorage] | None = None):
        self.version = version
        self.index = index
        self.storages = storages or []
        self.dirty = False

    # ---- 读写
    # 基岩子区块按 XZY 存：下标 = (x<<8) | (z<<4) | y，y 变化最快（和 Java 的 YZX 相反）
    @staticmethod
    def _idx(x: int, y: int, z: int) -> int:
        return ((x & 15) << 8) | ((z & 15) << 4) | (y & 15)

    def get_block(self, x: int, y: int, z: int):
        if not self.storages:
            return AIR
        st = self.storages[0]
        i = self._idx(x, y, z)
        v = st.values[i]
        if v < 0 or v >= len(st.entries):
            return AIR
        return st.key_of(v)

    def set_block(self, x: int, y: int, z: int, block, version: int) -> bool:
        if not self.storages:
            rt = isinstance(block, int)
            air_raw = b"\x00\x00\x00\x00" if rt else _bed_entry_nbt(AIR, version)
            self.storages.append(
                _BedStorage(rt, [{"name": None if rt else AIR, "raw": air_raw, "plain": True}], [0] * 4096))
        st = self.storages[0]
        i = self._idx(x, y, z)
        pi = st.find(block)
        if pi < 0:
            if isinstance(block, int) != st.runtime:
                return False
            pi = st.add(block, version)
        if st.values[i] == pi:
            return False
        st.values[i] = pi
        self.dirty = True
        return True


def decode_subchunk(raw: bytes) -> BedSubChunk:
    """解析子区块记录（版本 8 / 9）。格式不对抛 MapError。"""
    if not raw:
        raise MapError("子区块是空的")
    version = raw[0]
    if version not in (8, 9):
        raise MapError(f"不认识的子区块格式版本 {version}")
    if len(raw) < 4:
        raise MapError("子区块数据太短")
    count = raw[1]
    p = 2
    index = 0
    if version >= 9:
        index = raw[p]
        p += 1
    storages: list[_BedStorage] = []
    for _ in range(count):
        if p >= len(raw):
            raise MapError("子区块数据提前结束")
        sv = raw[p]
        p += 1
        bits = sv >> 1
        runtime = bool(sv & 1)
        entries: list[dict] = []
        values: list[int] = []
        if bits == 0:
            # 整层只有一种方块（空气）：没有数据也没有调色板
            entries = [{"name": None if runtime else AIR, "raw": (b"\x00\x00\x00\x00" if runtime else _bed_entry_nbt(AIR, BEDROCK_DEFAULT_BLOCK_VERSION)), "plain": True}]
            storages.append(_BedStorage(runtime, entries, [0] * 4096))
            continue
        if bits not in (1, 2, 3, 4, 5, 6, 8, 16):
            raise MapError(f"子区块每格位数不支持：{bits}")
        bpw = 32 // bits
        numints = (4096 + bpw - 1) // bpw
        if p + 4 * numints + 4 > len(raw):
            raise MapError("子区块方块数据越界")
        words = struct.unpack_from("<%dI" % numints, raw, p)
        p += 4 * numints
        mask = (1 << bits) - 1
        values = [0] * 4096
        for i in range(4096):
            values[i] = (words[i // bpw] >> ((i % bpw) * bits)) & mask
        pc = struct.unpack_from("<i", raw, p)[0]
        p += 4
        if pc < 0 or pc > 1 << 20:
            raise MapError(f"子区块调色板长度异常：{pc}")
        for _j in range(pc):
            if runtime:
                if p + 4 > len(raw):
                    raise MapError("子区块调色板越界")
                entries.append({"name": None, "raw": raw[p:p + 4], "plain": True})
                p += 4
            else:
                if p >= len(raw):
                    raise MapError("子区块调色板越界")
                if raw[p] == 0x0A:      # 新版：每项是一整个 NBT 复合标签
                    start = p
                    try:
                        tag, used = nbttree.parse_payload(raw[p:], little=True)
                    except Exception as e:  # noqa: BLE001
                        raise MapError(f"方块调色板 NBT 坏了：{e}") from e
                    p += used
                    name = None
                    plain = False
                    if tag.type == TAG_COMPOUND:
                        nb = tag.value.get("name") or tag.value.get("Name")
                        if isinstance(nb, nbttree.Tag) and isinstance(nb.value, str):
                            name = nb.value
                        st_t = tag.value.get("states")
                        plain = not (st_t is not None and st_t.type == TAG_COMPOUND and st_t.value)
                    entries.append({"name": name, "raw": raw[start:p], "plain": plain})
                else:                   # 老格式：4 字节数字 id
                    if p + 4 > len(raw):
                        raise MapError("子区块调色板越界")
                    entries.append({"name": None, "raw": raw[p:p + 4], "plain": True})
                    p += 4
        if not entries:
            raise MapError("子区块调色板是空的")
        for i in range(4096):
            if values[i] >= len(entries):
                values[i] = 0
        storages.append(_BedStorage(runtime, entries, values))
    return BedSubChunk(version, index, storages)


def encode_subchunk(sub: BedSubChunk) -> bytes:
    """子区块 → 字节。每层按调色板大小挑最小可用位数（1,2,3,4,5,6,8,16）。"""
    version = 9 if sub.version >= 9 else 8
    out = bytearray()
    out.append(version)
    out.append(len(sub.storages))
    if version >= 9:
        out.append(sub.index & 0xFF)
    for st in sub.storages:
        n = len(st.entries)
        if n <= 1:
            out.append(0 | (1 if st.runtime else 0))
            continue
        bits = 16
        for b in (1, 2, 3, 4, 5, 6, 8, 16):
            if (1 << b) >= n:
                bits = b
                break
        out.append((bits << 1) | (1 if st.runtime else 0))
        bpw = 32 // bits
        numints = (4096 + bpw - 1) // bpw
        words = [0] * numints
        mask = (1 << bits) - 1
        for i, v in enumerate(st.values):
            words[i // bpw] |= (v & mask) << ((i % bpw) * bits)
        out += struct.pack("<%dI" % numints, *words)
        out += struct.pack("<i", n)
        for e in st.entries:
            out += e["raw"]
    return bytes(out)


class BedChunk:
    def __init__(self, world: "BedWorld", cx: int, cz: int, keys: dict[int, bytes]):
        self.world = world
        self.cx, self.cz = cx, cz
        self.keys = keys                       # yi → 键
        self.subs: dict[int, BedSubChunk | None] = {}
        self.bad: set[int] = set()
        self.dirty = False

    def _sub(self, yi: int) -> BedSubChunk | None:
        if yi in self.bad:
            return None
        if yi in self.subs:
            return self.subs[yi]
        key = self.keys.get(yi)
        if key is None:
            return None
        raw = self.world.records.get(key)
        try:
            sc = decode_subchunk(raw or b"")
        except MapError:
            self.bad.add(yi)
            self.subs[yi] = None
            return None
        self.subs[yi] = sc
        return sc

    @staticmethod
    def _idx(x: int, y: int, z: int) -> int:
        """基岩 XZY 顺序：下标 = (x<<8) | (z<<4) | y。"""
        return ((x & 15) << 8) | ((z & 15) << 4) | (y & 15)

    def section_spans(self, yi: int):
        """3D 用：这一节 256 列的实心连续段，格式同 JavaChunk.section_spans。

        基岩一列（固定 x,z，y 从 0 到 15）是 16 个连续字节；返回下标仍是 (z&15)*16 + (x&15)。
        """
        sc = self._sub(yi)
        if sc is None or not sc.storages:
            return None
        st = sc.storages[0]
        entries = st.entries
        if not entries or len(entries) > 256:
            return None
        tbl = bytearray(256)
        for i, e in enumerate(entries):
            if st.runtime:
                raw = e.get("raw") or b""
                rid = struct.unpack("<I", raw[:4])[0] if len(raw) >= 4 else 0
                if rid != 0:              # 运行时 ID 0 = 空气
                    tbl[i] = 1
            elif not is_air(e.get("name") or AIR):
                tbl[i] = 1
        try:
            raw = bytes(st.values)
        except (ValueError, TypeError):
            return None
        if len(raw) != 4096:
            return None
        solid = raw.translate(bytes(tbl))
        if b"\x01" not in solid:
            return None
        out: list[list[tuple[int, int]]] = [[] for _ in range(256)]
        for x in range(16):
            for z in range(16):
                base = (x << 8) | (z << 4)
                col = solid[base:base + 16]           # 16 字节，下标就是 (y & 15)
                spans: list[tuple[int, int]] = []
                hi = 15
                while hi >= 0 and len(spans) < 8:
                    p = col.rfind(b"\x01", 0, hi + 1)
                    if p < 0:
                        break
                    q = col.rfind(b"\x00", 0, p)
                    spans.append((p, q + 1 if q >= 0 else 0))
                    hi = q - 1 if q >= 0 else -1
                out[(z << 4) | x] = spans
        return out

    def get_block(self, x: int, y: int, z: int):
        """返回方块名 / 运行时 ID；没生成或读不了返回 None。"""
        yi = y >> 4
        if yi not in self.keys and yi not in self.subs:
            return AIR
        sc = self._sub(yi)
        if sc is None:
            return None
        return sc.get_block(x, y, z)

    def set_block(self, x: int, y: int, z: int, block, version: int) -> bool:
        yi = y >> 4
        sc = self._sub(yi)
        if sc is None:
            if yi in self.bad or (yi in self.keys and self.keys[yi] not in self.world.records):
                return False
            if yi in self.keys:
                return False
            # 这一层还没有数据：新建一个子区块（空气 + 要放的方块）
            rt = isinstance(block, int)
            air_raw = b"\x00\x00\x00\x00" if rt else _bed_entry_nbt(AIR, version)
            st = _BedStorage(rt, [{"name": None if rt else AIR, "raw": air_raw, "plain": True}], [0] * 4096)
            sc = BedSubChunk(9, yi & 0xFF, [st])
            self.subs[yi] = sc
        changed = sc.set_block(x, y, z, block, version)
        if changed:
            sc.dirty = True
            self.dirty = True
        return changed

    def encode_dirty(self) -> list[tuple[bytes, bytes]]:
        out: list[tuple[bytes, bytes]] = []
        for yi, sc in self.subs.items():
            if sc is None or not sc.dirty:
                continue
            key = self.keys.get(yi) or bed_sub_key(self.cx, self.cz, yi, self.world.dim)
            out.append((key, encode_subchunk(sc)))
            sc.dirty = False
        return out


def _load_block_version(level_dat: str) -> int:
    """从 level.dat 的 lastOpenedWithVersion 推方块版本号（1.21.114.1 → 0x01157201）。"""
    try:
        root, _cont = nbttree.read_file(level_dat)
    except Exception:  # noqa: BLE001
        return BEDROCK_DEFAULT_BLOCK_VERSION
    bag = root.value
    t = bag.get("lastOpenedWithVersion")
    nums = []
    if t is not None and t.type == TAG_LIST:
        nums = [int(x.as_int(0)) for x in t.value[1]]
    if len(nums) >= 3:
        a, b, c = nums[0], nums[1], nums[2]
        d = nums[3] if len(nums) > 3 else 0
        v = ((a & 0xFF) << 24) | ((b & 0xFF) << 16) | ((c & 0xFF) << 8) | (d & 0xFF)
        if v > 0:
            return v
    return BEDROCK_DEFAULT_BLOCK_VERSION


class BedWorld:
    """一个基岩存档的某个维度：db 目录里的 LevelDB。只把区块相关记录读进内存。"""

    def __init__(self, world_dir: str, dim=0):
        self.dir = world_dir
        self.db = os.path.join(world_dir, "db")
        self.dim = bed_dim_id(dim) if isinstance(dim, str) else int(dim or 0)
        self.records: dict[bytes, bytes] = {}
        self.all_records: dict[bytes, bytes] = {}
        self.chunks: dict[tuple[int, int], dict[int, bytes]] = {}
        self._loaded: dict[tuple[int, int], BedChunk] = {}
        self.version = BEDROCK_DEFAULT_BLOCK_VERSION
        self.runtime_mode = False
        self.y_min, self.y_max = -64, 319
        self._versions: dict[tuple[int, int], int] = {}

    def load(self, progress=None, records=None) -> None:
        """records 给一份已读好的 db 记录就复用（换维度时省一次整库扫描）。"""
        if records is None and not os.path.isdir(self.db):
            raise MapError("这个存档里没有 db 文件夹（不是基岩版世界？）")
        if records is not None:
            self.all_records = records
        else:
            if progress:
                progress("正在读 LevelDB…")
            self.all_records = bdb.records(self.db, keep=_bed_keep_key)
        self.records = self.all_records
        if progress:
            progress("正在数区块…")
        subs_by_chunk: dict[tuple[int, int], dict[int, bytes]] = {}
        for key, val in self.records.items():
            parts = bed_key_parts(key)
            if not parts:
                continue
            x, z, dim, tag, y = parts
            if dim != self.dim:
                continue
            if tag == 0x2F and y is not None:
                yi = struct.unpack("b", bytes([y]))[0]
                subs_by_chunk.setdefault((x, z), {})[yi] = key
            elif tag == 0x2C and val:
                self._versions[(x, z)] = val[0]
        self.chunks = subs_by_chunk
        level_dat = os.path.join(self.dir, "level.dat")
        self.version = _load_block_version(level_dat) if os.path.isfile(level_dat) \
            else BEDROCK_DEFAULT_BLOCK_VERSION
        yis = [yi for d in self.chunks.values() for yi in d]
        if yis:
            self.y_min = min(yis) * 16
            self.y_max = max(yis) * 16 + 15
        self._detect_mode()

    def _detect_mode(self) -> None:
        """看头几个子区块的调色板是运行时 ID（老世界）还是方块名（1.21.x 新格式）。"""
        shown = 0
        for (cx, cz), keys in self.chunks.items():
            for yi, key in keys.items():
                raw = self.records.get(key)
                if not raw:
                    continue
                try:
                    sc = decode_subchunk(raw)
                except MapError:
                    continue
                if sc.storages:
                    self.runtime_mode = sc.storages[0].runtime
                    return
                shown += 1
                if shown > 20:
                    return

    def chunk(self, cx: int, cz: int) -> BedChunk | None:
        key = (cx, cz)
        if key in self._loaded:
            return self._loaded[key]
        keys = self.chunks.get(key)
        if not keys:
            return None
        ch = BedChunk(self, cx, cz, keys)
        self._loaded[key] = ch
        return ch

    def runtime_ids(self, limit: int = 400, top: int = 80) -> list[tuple[int, int]]:
        """运行时 ID 世界里最常出现的那些方块（ID, 次数），给「当前方块」下拉框用。"""
        from collections import Counter
        cnt: Counter = Counter()
        done = 0
        for (cx, cz), keys in self.chunks.items():
            ch = self.chunk(cx, cz)
            if ch is None:
                continue
            for yi in keys:
                sc = ch._sub(yi)
                done += 1
                if sc is not None and sc.storages and sc.storages[0].runtime:
                    for v in sc.storages[0].values:
                        cnt[sc.storages[0].key_of(v)] += 1
                if done >= limit:
                    return cnt.most_common(top)
        return cnt.most_common(top)

    def dirty_items(self) -> list[tuple[bytes, bytes]]:
        items: list[tuple[bytes, bytes]] = []
        for ch in self._loaded.values():
            if ch.dirty:
                items.extend(ch.encode_dirty())
                ch.dirty = False
        return items

    def save(self) -> dict:
        items = self.dirty_items()
        if not items:
            return {"keys": 0, "backup": "", "log": ""}
        try:
            from . import inv
            if inv._bed_running():
                raise MapError("基岩版还开着，先把游戏关掉再保存 —— 游戏运行时会把 db 盖回去。")
        except MapError:
            raise
        except Exception:  # noqa: BLE001
            pass
        stamp = time.strftime("%Y%m%d-%H%M%S")
        bak = f"{self.db}.bak-{stamp}"
        n = 2
        while os.path.exists(bak):
            bak = f"{self.db}.bak-{stamp}-{n}"
            n += 1
        try:
            shutil.copytree(self.db, bak)
        except OSError as e:
            raise MapError(f"备份 db 失败，没敢改：{e}") from e
        log = bdb.append_batch(self.db, items)
        # 当场回读新日志校验（旧库不动，只查刚写的这条 WAL）
        got = {}
        for k, v in bdb.read_log(log):
            got[k] = v
        for k, v in items:
            if got.get(k) != v:
                raise MapError(f"写进 {os.path.basename(log)} 了，但回读对不上（键 {k.hex()}）")
        for k, v in items:
            self.records[k] = v
        return {"keys": len(items), "backup": bak, "log": log}


def _bed_keep_key(k: bytes) -> bool:
    n = len(k)
    if n in (9, 10):
        return k[8] in (0x2F, 0x2C)
    if n in (13, 14):
        # 下界/末地：中间多了 4 字节维度，三种维度都留着（load 时按维度过滤）
        return k[12] in (0x2F, 0x2C)
    return False


# ====================================================================== 统一会话

class MapSession:
    """一个打开的地图：读方块、批量改、撤销/重做、保存。界面和自检都只用这一层。"""

    def __init__(self, world: dict, platform: str, dim: str = "overworld"):
        self.world = world or {}
        self.world_dir = self.world.get("path") or ""
        self.platform = platform if platform in ("java", "bedrock") else "java"
        self.dim = dim if dim in DIM_LABEL else "overworld"
        self.title = self.world.get("title") or os.path.basename(self.world_dir.rstrip("\\/")) or "未命名世界"
        self.impl: JavaWorld | BedWorld | None = None
        self.chunks_n = 0
        self.y_min, self.y_max = (-64, 319) if self.platform == "java" else (-64, 319)
        self.runtime_mode = False
        self.dirty = False
        self._undo: list[list[tuple]] = []
        self._redo: list[list[tuple]] = []
        self._stroke: list[tuple] | None = None
        self._runtime_choices: list | None = None
        self._cols: dict[tuple[int, int], list | None] = {}
        self._bed_records: dict | None = None
        self._saved_len = 0
        # 本次会话改过哪些格（(x,y,z) → 最终方块值），导出 .mcfunction 刷进游戏时用
        self.changes: dict[tuple, object] = {}

    # ---------------------------------------------------------------- 载入
    def load(self, progress=None) -> None:
        if not self.world_dir or not os.path.isdir(self.world_dir):
            raise MapError("世界目录不存在")
        self._cols.clear()
        self._runtime_choices = None
        self._undo.clear()
        self._redo.clear()
        self._stroke = None
        self._saved_len = 0
        self.dirty = False
        if self.platform == "java":
            impl = JavaWorld(self.world_dir, self.dim)
            present = impl.scan()
            self.chunks_n = len(present)
            self.impl = impl
            if not self.chunks_n:
                raise MapError(f"这个存档的「{dim_label(self.dim)}」还没有区块"
                               "（没进游戏生成过这一维的地图？）")
            dv = impl.data_version_hint()
            if dv and dv < JAVA_MIN_DV_118:
                self.y_min, self.y_max = 0, 255
            else:
                self.y_min, self.y_max = -64, 319
        else:
            impl = BedWorld(self.world_dir, bed_dim_id(self.dim))
            impl.load(progress=progress, records=self._bed_records)
            self._bed_records = impl.all_records
            self.impl = impl
            self.chunks_n = len(impl.chunks)
            if not self.chunks_n:
                raise MapError(f"这个基岩存档里还没有「{dim_label(self.dim)}」的区块"
                               "（没进过这一维？）")
            self.y_min, self.y_max = impl.y_min, impl.y_max
            self.runtime_mode = impl.runtime_mode
        # 层号对齐到 16 的倍数
        self.y_min = max(-64, (self.y_min // 16) * 16)
        self.y_max = min(319, ((self.y_max + 15) // 16) * 16 - 1)

    def dim_available(self, dim: str) -> bool:
        """这个维度有没有数据（换维度前先看，免得白载一次整库）。"""
        if self.platform == "java":
            return java_dim_available(self.world_dir, dim)
        want = bed_dim_id(dim)
        if self._bed_records is not None:
            for key in self._bed_records:
                parts = bed_key_parts(key)
                if parts and parts[2] == want and parts[3] == 0x2F:
                    return True
            return False
        try:
            return any(p and p[2] == want and p[3] == 0x2F
                       for p in (bed_key_parts(k) for k in bdb.records(
                           os.path.join(self.world_dir, "db"), keep=_bed_keep_key)))
        except Exception:  # noqa: BLE001
            return os.path.isdir(self.world_dir)

    def set_dim(self, dim: str, progress=None) -> int:
        """换维度重新载入（要求当前没有未保存改动，界面负责拦）。失败时状态原样不动。"""
        dim = dim if dim in DIM_LABEL else "overworld"
        if dim == self.dim:
            return self.chunks_n
        if self.dirty:
            raise MapError("还有没保存的改动，先保存或撤销再换维度")
        if not self.dim_available(dim):
            raise MapError(f"这个存档的「{dim_label(dim)}」还没有区块"
                           "（没进游戏生成过这一维的地图？）")
        old = (self.dim, self.impl, self.chunks_n, self.y_min, self.y_max, self.runtime_mode)
        self.dim = dim
        self.impl = None
        self.chunks_n = 0
        self._undo.clear()
        self._redo.clear()
        self._stroke = None
        self.dirty = False
        try:
            self.load(progress=progress)
        except Exception:  # noqa: BLE001 — 换维度失败不能把原来的维度搞丢
            self.dim, self.impl, self.chunks_n, self.y_min, self.y_max, self.runtime_mode = old
            self._cols.clear()
            raise
        return self.chunks_n

    # ---------------------------------------------------------------- 查询
    def bounds(self) -> tuple[int, int, int, int]:
        """区块包成一块时的范围（区块坐标）：(min_cx, min_cz, max_cx, max_cz)。"""
        if self.platform == "java":
            keys = list(self.impl.present.keys())
        else:
            keys = list(self.impl.chunks.keys())
        if not keys:
            return (0, 0, 0, 0)
        xs = [k[0] for k in keys]
        zs = [k[1] for k in keys]
        return (min(xs), min(zs), max(xs), max(zs))

    def center(self) -> tuple[int, int]:
        """世界中心那一列的方块坐标（给界面做初始视角）：取离区块包围盒中心最近的那个真实区块。"""
        if self.platform == "java":
            keys = list(self.impl.present.keys())
        else:
            keys = list(self.impl.chunks.keys())
        if not keys:
            return (8, 8)
        x0, z0, x1, z1 = self.bounds()
        mx, mz = (x0 + x1) / 2.0, (z0 + z1) / 2.0
        cx, cz = min(keys, key=lambda k: (k[0] - mx) ** 2 + (k[1] - mz) ** 2)
        return cx * 16 + 8, cz * 16 + 8

    def has_chunk(self, cx: int, cz: int) -> bool:
        if self.platform == "java":
            return bool(self.impl.present.get((cx, cz)))
        return (cx, cz) in self.impl.chunks

    def get_block(self, x: int, y: int, z: int):
        """方块名（基岩运行时模式是 int）；None = 这块没生成/读不了。"""
        if y < -64 or y > 319:
            return None
        if self.platform == "java":
            ch = self.impl.chunk(x >> 4, z >> 4)
            if ch is None:
                return None
            return ch.get_block(x & 15, y, z & 15)
        ch = self.impl.chunk(x >> 4, z >> 4)
        if ch is None:
            return None
        return ch.get_block(x & 15, y, z & 15)

    def get_state(self, x: int, y: int, z: int):
        """Java：连方块状态一起返回 (name, props)；基岩只返回名字。"""
        if self.platform == "java":
            ch = self.impl.chunk(x >> 4, z >> 4)
            if ch is None:
                return None
            return ch.get_state(x & 15, y, z & 15)
        return self.get_block(x, y, z)

    def set_block(self, x: int, y: int, z: int, block) -> bool:
        if y < -64 or y > 319:
            return False
        if self.platform == "java":
            if not isinstance(block, str):
                return False
            ch = self.impl.chunk(x >> 4, z >> 4)
            if ch is None:
                return False
            ok = ch.set_block(x & 15, y, z & 15, default_namespaced(block))
            if ok:
                self.dirty = True
                self._cols.pop((x >> 4, z >> 4), None)
                self.changes[(x, y, z)] = default_namespaced(block)
            return ok
        ch = self.impl.chunk(x >> 4, z >> 4)
        if ch is None:
            return False
        ok = ch.set_block(x & 15, y, z & 15, block, self.impl.version)
        if ok:
            self.dirty = True
            self._cols.pop((x >> 4, z >> 4), None)
            self.changes[(x, y, z)] = block
        return ok

    def card_height(self) -> int:
        """求一个能代表这块地形的层号（3D 初始高度用）：取中心列地表。

        中心列正好是空的（全区只有零星柱子 / 区块边缘）时，向外找一圈，
        别让 3D 相机一头扎到 y_min 去。
        """
        cx, cz = self.center()
        y = self.surface_y(cx, cz)
        if y is not None:
            return y
        for rr in (3, 8, 16, 32, 64, 96):
            for dz in (-rr, 0, rr):
                for dx in (-rr, 0, rr):
                    if dx == 0 and dz == 0:
                        continue
                    y = self.surface_y(cx + dx, cz + dz)
                    if y is not None:
                        return y
        return self.y_min

    # ---------------------------------------------------------------- 3D 列数据
    MAX_SPANS = 3

    def _section_spans(self, cx: int, cz: int, yi: int):
        if self.impl is None:
            return None
        try:
            ch = self.impl.chunk(cx, cz)
        except Exception:  # noqa: BLE001
            return None
        if ch is None:
            return None
        try:
            return ch.section_spans(yi)
        except Exception:  # noqa: BLE001 — 坏区块当空的，别连累 3D 视图
            return None

    def column_segs(self, cx: int, cz: int):
        """区块里 256 列的实心段（3D 渲染用，结果缓存到下次改动）。

        返回 list[256]，每项 = [(y_top, y_bot, block), ...]，从上到下最多 MAX_SPANS 段；
        这个区块没生成返回 None。索引 i = (z&15)*16 + (x&15)。
        """
        key = (cx, cz)
        if key in self._cols:
            return self._cols[key]
        if not self.has_chunk(cx, cz):
            self._cols[key] = None
            return None
        segs: list[list[list]] = [[] for _ in range(256)]
        carry = [False] * 256
        x0, z0 = cx * 16, cz * 16
        for yi in range(self.y_max >> 4, (self.y_min >> 4) - 1, -1):
            spans = self._section_spans(cx, cz, yi)
            if spans is None:
                carry = [False] * 256
                continue
            base = yi * 16
            for i in range(256):
                lst = spans[i]
                if not lst:
                    carry[i] = False
                    continue
                cur = segs[i]
                for (top, bot) in lst:
                    ytop, ybot = base + top, base + bot
                    if cur and carry[i] and cur[-1][1] == ytop + 1:
                        cur[-1][1] = ybot          # 和上面那段连成一根
                    elif len(cur) < self.MAX_SPANS:
                        cur.append([ytop, ybot, None])
                carry[i] = lst[-1][1] == 0
        out: list[list[tuple]] = []
        for i, lst in enumerate(segs):
            x = x0 + (i & 15)
            z = z0 + (i >> 4)
            for seg in lst:
                seg[2] = self.get_block(x, seg[0], z)
            out.append([tuple(s) for s in lst])
        self._cols[key] = out
        return out

    def drop_cols(self, cx: int, cz: int) -> None:
        self._cols.pop((cx, cz), None)
        surf = getattr(self, "_v3d_surf", None)
        if surf is not None:
            surf.pop((cx, cz), None)   # 3D 渲染的列缓存跟着失效

    def surface_y(self, x: int, z: int, y_lo: int | None = None, y_hi: int | None = None) -> int | None:
        """这一列最高的非空气方块高度；整列都是空气返回 None。"""
        lo = self.y_min if y_lo is None else max(y_lo, self.y_min)
        hi = self.y_max if y_hi is None else min(y_hi, self.y_max)
        for y in range(hi, lo - 1, -1):
            b = self.get_block(x, y, z)
            if b is None or is_air(b):
                continue
            return y
        return None

    def display_name(self, block) -> str:
        return block_label(block)

    def block_choices(self) -> list[tuple]:
        """「当前方块」下拉框的选项：[(方块值, 显示文字)]。"""
        if self.runtime_mode:
            if self._runtime_choices is None:
                pairs = self.impl.runtime_ids()
                self._runtime_choices = [(rid, f"运行时 ID {rid}（{cnt} 格）") for rid, cnt in pairs]
            return list(self._runtime_choices)
        out = []
        seen = set()
        for k in PRESET_BLOCKS:
            name = "minecraft:" + k
            seen.add(k)
            out.append((name, f"{BLOCK_NAMES.get(k, k)} · {name}"))
        # 预设之外，把方块名表里其余的也列出来：挖到的矿石、命令方块、羊毛混凝土这些
        # 以前根本选不到，吸管吸一口还会被下拉框顶回「石头」。空气类不列（擦除有删除工具）。
        for k in sorted(BLOCK_NAMES):
            if k in seen or is_air(k) or k.startswith("flowing_"):
                continue
            name = "minecraft:" + k
            out.append((name, f"{BLOCK_NAMES[k]} · {name}"))
        return out

    # ---------------------------------------------------------------- 改动
    def _push(self, changes: list[tuple]) -> None:
        if not changes:
            return
        if self._stroke is not None:
            self._stroke.extend(changes)
            self.dirty = True
            return
        self._undo.append(changes)
        self._redo.clear()
        self._sync_dirty()

    def _sync_dirty(self) -> bool:
        """有未保存改动 = 撤销栈深度和上次保存的位置不一样（撤销回保存点就不算脏）。"""
        self.dirty = bool(self._stroke is not None) or (len(self._undo) != self._saved_len)
        return self.dirty

    def stroke_begin(self) -> None:
        self._stroke = []

    def stroke_end(self) -> int:
        buf, self._stroke = self._stroke, None
        if buf:
            self._undo.append(buf)
            self._redo.clear()
            self._sync_dirty()
        return len(buf or [])

    def _set_record(self, x: int, y: int, z: int, block, changes: list[tuple]) -> bool:
        old = self.get_block(x, y, z)
        if old is None or old == block:
            return False
        if not self.set_block(x, y, z, block):
            return False
        changes.append((x, y, z, old, block))
        return True

    def paint(self, x: int, z: int, y: int, block, radius: int = 0) -> int:
        """在 (x,z) 这一层画一个圆（radius=0 只改一格）。返回改了几格。"""
        r = max(0, int(radius))
        changes: list[tuple] = []
        rr = r * r
        for dz in range(-r, r + 1):
            for dx in range(-r, r + 1):
                if r and dx * dx + dz * dz > rr:
                    continue
                self._set_record(x + dx, y, z + dz, block, changes)
        self._push(changes)
        return len(changes)

    def paint_face(self, x: int, y: int, z: int, block, radius: int = 0,
                   normal: tuple = (0, 1, 0)) -> int:
        """沿命中面的外侧放方块（3D 里点方块用）：在垂直于法线的平面里画一个圆。

        (x, y, z) 是命中的那一格，normal 是命中面的法线，方块放在 x+normal 那边。
        """
        ax, ay, az = int(normal[0]), int(normal[1]), int(normal[2])
        ox, oy, oz = x + ax, y + ay, z + az
        r = max(0, int(radius))
        rr = r * r
        changes: list[tuple] = []
        if ay:                                    # 水平面 → 在 (x, z) 上画
            for dz in range(-r, r + 1):
                for dx in range(-r, r + 1):
                    if r and dx * dx + dz * dz > rr:
                        continue
                    self._set_record(ox + dx, oy, oz + dz, block, changes)
        elif ax:                                  # 竖直面（法线沿 X）→ 在 (y, z) 上画
            for dz in range(-r, r + 1):
                for dy in range(-r, r + 1):
                    if r and dy * dy + dz * dz > rr:
                        continue
                    self._set_record(ox, oy + dy, oz + dz, block, changes)
        else:                                     # 法线沿 Z → 在 (x, y) 上画
            for dy in range(-r, r + 1):
                for dx in range(-r, r + 1):
                    if r and dx * dx + dy * dy > rr:
                        continue
                    self._set_record(ox + dx, oy + dy, oz, block, changes)
        self._push(changes)
        return len(changes)

    @staticmethod
    def _rect(x0: int, z0: int, x1: int, z1: int):
        xa, xb = (x0, x1) if x0 <= x1 else (x1, x0)
        za, zb = (z0, z1) if z0 <= z1 else (z1, z0)
        return xa, za, xb, zb

    def fill(self, x0: int, z0: int, x1: int, z1: int, y: int, block) -> int:
        xa, za, xb, zb = self._rect(x0, z0, x1, z1)
        changes: list[tuple] = []
        for z in range(za, zb + 1):
            for x in range(xa, xb + 1):
                self._set_record(x, y, z, block, changes)
        self._push(changes)
        return len(changes)

    def replace(self, x0: int, z0: int, x1: int, z1: int, y: int, src, dst) -> int:
        xa, za, xb, zb = self._rect(x0, z0, x1, z1)
        changes: list[tuple] = []
        for z in range(za, zb + 1):
            for x in range(xa, xb + 1):
                cur = self.get_block(x, y, z)
                if cur is None or cur != src or cur == dst:
                    continue
                if self.set_block(x, y, z, dst):
                    changes.append((x, y, z, cur, dst))
        self._push(changes)
        return len(changes)

    # ---------------------------------------------------------------- 撤销/重做
    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self) -> int:
        if not self._undo:
            return 0
        op = self._undo.pop()
        for (x, y, z, old, _new) in reversed(op):
            self.set_block(x, y, z, old)
        self._redo.append(op)
        self._sync_dirty()
        return len(op)

    def redo(self) -> int:
        if not self._redo:
            return 0
        op = self._redo.pop()
        for (x, y, z, _old, new) in op:
            self.set_block(x, y, z, new)
        self._undo.append(op)
        self._sync_dirty()
        return len(op)

    # ---------------------------------------------------------------- 保存
    def save(self) -> dict:
        if not self.dirty:
            raise MapError("还没有改动")
        if self.platform == "java":
            if worldedit.in_use(self.world_dir):
                raise MapError("这个存档正在游戏里打开，先退出游戏再保存")
            info = self.impl.save()
            info["platform"] = "java"
        else:
            info = self.impl.save()
            info["platform"] = "bedrock"
        self._saved_len = len(self._undo)
        self.dirty = False
        return info

    def dirty_chunks(self) -> int:
        if self.platform == "java":
            return sum(1 for c in self.impl._chunks.values() if c is not None and c.dirty)
        return sum(1 for c in self.impl._loaded.values() if c.dirty)