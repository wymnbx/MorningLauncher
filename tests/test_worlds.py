"""存档管理测试：Java/基岩世界读取、备份、导入、导出 .mcworld、回收站。

运行：python tests/test_worlds.py
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import gamedata, worlds  # noqa: E402
from tests import nbt_build as nb  # noqa: E402

OK = "\033[92mOK\033[0m"
FAIL = "\033[91mFAIL\033[0m"
results: list[tuple[bool, str]] = []


def check(cond: bool, label: str) -> None:
    results.append((bool(cond), label))


def make_java_world(saves: str, name: str = "生存世界") -> str:
    d = os.path.join(saves, name)
    os.makedirs(os.path.join(d, "region"), exist_ok=True)
    nb.write(os.path.join(d, "level.dat"), {
        "Data": {
            "LevelName": name,
            "LastPlayed": ("l", 1700000000000),
            "RandomSeed": ("l", 123456789),
            "GameType": ("i", 0),
            "Difficulty": ("B", 2),
            "Version": {"Name": "1.20.4", "Id": ("i", 3700)},
        }
    })
    with open(os.path.join(d, "icon.png"), "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + b"\0" * 32)
    with open(os.path.join(d, "session.lock"), "wb") as f:
        f.write(b"lock")
    with open(os.path.join(d, "region", "r.0.0.mca"), "wb") as f:
        f.write(b"\0" * 2048)
    return d


def make_bedrock_world(comj: str, folder: str = "abc123") -> str:
    d = os.path.join(comj, "minecraftWorlds", folder)
    os.makedirs(os.path.join(d, "db"), exist_ok=True)
    nb.write(os.path.join(d, "level.dat"), {
        "LevelName": "Bedrock 生存",
        "LastPlayed": ("l", 1700000500000),
        "GameType": ("i", 1),
        "RandomSeed": ("l", 987654321),
        "InventoryVersion": "1.21.0",
    }, little=True)
    with open(os.path.join(d, "levelname.txt"), "w", encoding="utf-8") as f:
        f.write("Bedrock 生存")
    with open(os.path.join(d, "world_icon.jpeg"), "wb") as f:
        f.write(b"\xff\xd8\xff" + b"\0" * 16)
    with open(os.path.join(d, "db", "CURRENT"), "wb") as f:
        f.write(b"MANIFEST-000001\n")
    return d


def main() -> None:
    tmp = tempfile.mkdtemp(prefix="ml_world_")
    try:
        saves = os.path.join(tmp, "saves")
        jw = make_java_world(saves, "生存世界")
        jw2 = make_java_world(saves, "创造世界")
        # 不是世界的普通文件夹不应出现在列表里
        os.makedirs(os.path.join(saves, "随手放的文件夹"), exist_ok=True)

        lst = worlds.scan(saves)
        check(len(lst) == 2, f"只列出真正的世界（实际 {len(lst)}）")
        w = next(x for x in lst if x["name"] == "生存世界")
        check(w["title"] == "生存世界", "读取 Java 世界名")
        check(w["game_mode"] == "生存", "读取游戏模式")
        check(w["version"] == "1.20.4", "读取版本")
        check(w["seed"] == "123456789", "读取种子")
        check(w["edition"] == "java", "识别 Java 世界")
        check(w["icon"].endswith("icon.png"), "找到世界图标")
        check(w["locked"] is True, "识别 session.lock（可能正在游戏里）")
        check(w["size"] > 0, "统计世界体积")

        # ---------- 基岩
        comj = os.path.join(tmp, "comj")
        bw = make_bedrock_world(comj)
        blst = worlds.scan(os.path.join(comj, "minecraftWorlds"), "bedrock")
        check(len(blst) == 1, "基岩世界被列出")
        b = blst[0]
        check(b["title"] == "Bedrock 生存", "读取基岩世界名")
        check(b["edition"] == "bedrock", "识别基岩世界")
        check(b["game_mode"] == "创造", "基岩游戏模式")
        check(b["icon"].endswith("world_icon.jpeg"), "基岩世界图标")

        # 损坏的 level.dat 不影响列表
        bad = os.path.join(comj, "minecraftWorlds", "broken")
        os.makedirs(bad, exist_ok=True)
        with open(os.path.join(bad, "level.dat"), "wb") as f:
            f.write(b"not nbt at all")
        with open(os.path.join(bad, "levelname.txt"), "w", encoding="utf-8") as f:
            f.write("坏存档")
        blst2 = worlds.scan(os.path.join(comj, "minecraftWorlds"), "bedrock")
        check(len(blst2) == 2, "损坏的 level.dat 仍然列出")
        check(any(x["title"] == "坏存档" for x in blst2), "坏存档退回 levelname.txt")

        # ---------- 备份
        backups = os.path.join(tmp, "backups")
        zp = worlds.backup(w, backups)
        check(os.path.isfile(zp) and zp.endswith(".zip"), "备份生成 zip")
        with zipfile.ZipFile(zp) as zf:
            names = zf.namelist()
            check("level.dat" in names, "备份里包含 level.dat")
            check("region/r.0.0.mca" in names, "备份里包含区块")
            check(not any("session.lock" in n.lower() for n in names),
                  "备份跳过 session.lock")
            check(zf.testzip() is None, "备份 zip 完整")
        check(os.path.basename(zp).startswith("生存世界-"), "备份文件名带世界名和时间")

        # ---------- 导入（还原）
        new_saves = os.path.join(tmp, "restored")
        dest = worlds.import_world(zp, new_saves)
        check(os.path.isfile(os.path.join(dest, "level.dat")), "导入后 level.dat 存在")
        check(os.path.isfile(os.path.join(dest, "region", "r.0.0.mca")), "导入后区块存在")
        again = worlds.scan(new_saves)
        check(len(again) == 1 and again[0]["title"] == "生存世界", "导入的世界可再次读取")
        # 再导入一次不会覆盖
        dest2 = worlds.import_world(zp, new_saves)
        check(dest2 != dest and os.path.isdir(dest2), "重复导入自动改名，不覆盖")
        check(len(worlds.scan(new_saves)) == 2, "两个同名世界并存")

        # ---------- 导出 mcworld
        out = os.path.join(tmp, "exports")
        mcw = worlds.export_mcworld(b, out)
        check(mcw.endswith(".mcworld") and os.path.isfile(mcw), "导出 .mcworld")
        with zipfile.ZipFile(mcw) as zf:
            check("level.dat" in zf.namelist() and "db/CURRENT" in zf.namelist(),
                  ".mcworld 内容正确")
        # .mcworld 也能再导入
        dest3 = worlds.import_world(mcw, new_saves)
        check(os.path.isdir(os.path.join(dest3, "db")), ".mcworld 可再导入")

        # ---------- 坏包
        junk = os.path.join(tmp, "junk.zip")
        with zipfile.ZipFile(junk, "w") as zf:
            zf.writestr("readme.txt", "nothing")
        bad_raised = False
        try:
            worlds.import_world(junk, new_saves)
        except worlds.WorldError:
            bad_raised = True
        check(bad_raised, "没有 level.dat 的压缩包被拒绝")
        check(not any("readme" in d for d in os.listdir(new_saves)), "被拒绝的包没有留垃圾")

        # 路径穿越：恶意条目被跳过，不写到外面
        evil = os.path.join(tmp, "evil.zip")
        with zipfile.ZipFile(evil, "w") as zf:
            zf.writestr("level.dat", b"")
            zf.writestr("../evil.txt", "bad")
        worlds.import_world(evil, new_saves)
        check(not os.path.exists(os.path.join(tmp, "evil.txt")), "导入时拒绝路径穿越")

        # ---------- 删除进回收站
        res = worlds.delete(b, comj)
        check(res[0]["ok"] and not os.path.exists(bw), "世界删除进回收站")
        rec = gamedata.list_recycle(comj)
        check(len(rec) == 1, "回收站可看到世界")
        gamedata.restore_from_recycle(rec[0], os.path.join(comj, "minecraftWorlds"))
        check(os.path.isdir(bw), "世界可从回收站还原")

        # ---------- 边界
        check(worlds.scan(os.path.join(tmp, "nope")) == [], "目录不存在返回空")
        check(worlds.world_title({"title": "", "name": "x"}) == "x", "没有标题时退回文件夹名")
        bad_raised = False
        try:
            worlds.backup(os.path.join(tmp, "nope"), backups)
        except worlds.WorldError:
            bad_raised = True
        check(bad_raised, "备份不存在的世界给出明确错误")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(1 for ok, _ in results if ok)
    for ok, label in results:
        print(f"{OK if ok else FAIL}  {label}")
    print(f"\n{passed}/{len(results)} 项通过")
    sys.exit(0 if passed == len(results) else 1)


if __name__ == "__main__":
    main()
