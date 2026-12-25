# -*- coding: utf-8 -*-
"""看看这个基岩世界开没开作弊（/function 能不能用）。"""
import io
import sys

sys.path.insert(0, r"H:\mc\MCBEJA\MorningLauncher")
from core import nbttree

W = r"H:\mc\MCBEJA\MorningLauncher\.minecraft\bedrock_data\Roaming\Minecraft Bedrock.default\Users\Shared\games\com.mojang\minecraftWorlds\QiaMY-+16b8=\level.dat"

root, _ = nbttree.read_file(W)
bag = root.value
for k in ("LevelName", "commandsEnabled", "cheatsEnabled", "hasBeenLoadedInCreative",
          "experiments", "GameType", "StorageVersion", "lastOpenedWithVersion"):
    if k in bag:
        v = bag[k]
        print(k, "=", getattr(v, "value", v))
print("--- 全部键")
print(" ".join(sorted(bag.keys())))
