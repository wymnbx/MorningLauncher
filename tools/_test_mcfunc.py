# -*- coding: utf-8 -*-
"""A 方案自检：行为包、注册、函数生成、分批、命名对齐。"""
import json
import os
import shutil
import sys
import tempfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from core import mcfunc  # noqa: E402

n_ok = n_bad = 0


def ck(name, cond, info=""):
    global n_ok, n_bad
    if cond:
        n_ok += 1
        print("  OK  ", name)
    else:
        n_bad += 1
        print("  FAIL", name, info)


tmp = tempfile.mkdtemp(prefix="ml_mcfunc_")
try:
    comj = os.path.join(tmp, "com.mojang")
    world = os.path.join(comj, "minecraftWorlds", "W1")
    os.makedirs(world)
    json.dump([], open(os.path.join(world, "world_behavior_packs.json"), "w"))

    ck("comj_of 能从存档反推 com.mojang", mcfunc.comj_of(world) == comj, mcfunc.comj_of(world))

    root = mcfunc.ensure_pack(comj)
    ck("行为包目录建好", os.path.isdir(os.path.join(root, "functions", "ml")), root)
    man = json.load(open(os.path.join(root, "manifest.json"), encoding="utf-8"))
    ck("manifest 是 data 模块", man["modules"][0]["type"] == "data")
    ck("manifest 包 id 固定", man["header"]["uuid"] == mcfunc.PACK_ID)

    ck("初次未注册", mcfunc.is_registered(world) is False)
    ck("注册返回 True（需要重进世界）", mcfunc.register_pack(world) is True)
    ck("注册后能查到", mcfunc.is_registered(world) is True)
    ck("再注册返回 False（幂等）", mcfunc.register_pack(world) is False)
    packs = json.load(open(os.path.join(world, "world_behavior_packs.json"), encoding="utf-8"))
    ck("世界配置里只有一条", len(packs) == 1, packs)

    ck("bed_id 去前缀再加", mcfunc.bed_id("minecraft:stone") == "minecraft:stone")
    ck("bed_id 处理裸名", mcfunc.bed_id("oak_planks") == "minecraft:oak_planks")
    ck("bed_id 查别名", mcfunc.bed_id("lily_pad") == "minecraft:waterlily")
    ck("bed_id 空值当空气", mcfunc.bed_id("") == "minecraft:air")

    runs = mcfunc.write_changes(world, {(1, -60, 2): "minecraft:stone",
                                        (1, -59, 2): "minecraft:gold_block"})
    ck("生成一条执行命令", runs == ["/function ml/apply1"], runs)
    body = open(os.path.join(root, "functions", "ml", "apply1.mcfunction"), encoding="utf-8").read()
    ck("函数里是 setblock", "setblock 1 -60 2 minecraft:stone" in body, body)
    ck("按 Y 从低到高排", body.splitlines()[0].endswith("stone"), body.splitlines())

    many = {(x, 64, 0): "stone" for x in range(7000)}
    runs2 = mcfunc.write_changes(world, many)
    ck("7000 格切成 2 段", len(runs2) == 2, runs2)
    ck("上一轮的旧文件没留", len(mcfunc.pending_files(world)) == 2, mcfunc.pending_files(world))
    ck("返回的是 /function 命令", all(r.startswith("/function ml/apply") for r in runs2), runs2)

    ck("空改动不生成文件", mcfunc.write_changes(world, {}) == [])
    ck("清空后没残留", mcfunc.pending_files(world) == [], mcfunc.pending_files(world))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print(f"\n结果：通过 {n_ok} 项，失败 {n_bad} 项")
sys.exit(1 if n_bad else 0)
