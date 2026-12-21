"""存档编辑：读写 Java/基岩 level.dat、备份、规则映射、占用与坏文件保护。"""
from __future__ import annotations

import os
import shutil
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import nbttree as nt  # noqa: E402
from core import worldedit  # noqa: E402
from core.nbt import (  # noqa: E402
    TAG_BYTE, TAG_COMPOUND, TAG_FLOAT, TAG_INT, TAG_LONG, TAG_STRING,
)

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  OK   {name} {detail}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {detail}")


def make_java(path: str) -> nt.Tag:
    root = nt.compound({
        "Data": nt.compound({
            "LevelName": nt.string("老世界"),
            "GameType": nt.int_tag(0),
            "Difficulty": nt.byte(2),
            "allowCommands": nt.byte(0),
            "hardcore": nt.byte(0),
            "LastPlayed": nt.long_tag(1700000000000),
            "GameRules": nt.compound({
                "keepInventory": nt.string("false"),
                "randomTickSpeed": nt.string("3"),
                "unknownRuleX": nt.byte(1),
            }),
            "Player": nt.compound({"Health": nt.float_tag(20.0)}),
        })
    })
    nt.write_file(path, root, nt.Container(False, "gzip"))
    return root


def make_bedrock(path: str) -> nt.Tag:
    root = nt.compound({
        "LevelName": nt.string("基岩老世界"),
        "GameType": nt.int_tag(0),
        "Difficulty": nt.int_tag(2),
        "commandsEnabled": nt.byte(0),
        "cheatsEnabled": nt.byte(0),
        "keepinventory": nt.byte(0),
        "randomtickspeed": nt.int_tag(1),
        "StorageVersion": nt.int_tag(10),
    })
    nt.write_file(path, root, nt.Container(True, None, struct.pack("<ii", 9, 0)))
    return root


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="mcl_we_")
    jw = os.path.join(tmp, "saves", "JavaWorld")
    bw = os.path.join(tmp, "comj", "minecraftWorlds", "BedWorld")
    os.makedirs(jw)
    os.makedirs(bw)
    make_java(os.path.join(jw, "level.dat"))
    make_bedrock(os.path.join(bw, "level.dat"))
    with open(os.path.join(jw, "region.mca"), "wb") as f:
        f.write(b"BLOCKS")
    origin = open(os.path.join(jw, "level.dat"), "rb").read()

    # ---------- 读 Java
    info = worldedit.read(jw, "java")
    check("Java 读世界名", info["name"] == "老世界", info["name"])
    check("Java 读模式", info["gamemode"] == 0)
    check("Java 读难度", info["difficulty"] == 2)
    check("Java 读作弊", info["cheats"] is False)
    check("Java 读规则", info["rules"]["randomTickSpeed"] == 3 and
          info["rules"]["keepInventory"] is False)
    check("Java 外壳标注", "gzip" in info["container"], info["container"])

    # ---------- 写 Java
    res = worldedit.apply(jw, "java", {
        "name": "新世界 🌍", "gamemode": 1, "difficulty": 3, "cheats": True,
        "hardcore": True,
        "rules": {"keepInventory": True, "randomTickSpeed": 42},
    })
    check("Java 返回改动清单", "世界名" in res["changed"] and "游戏模式" in res["changed"])
    check("Java 备份已生成", os.path.isfile(res["backup"]))
    check("Java 备份等于原文件", open(res["backup"], "rb").read() == origin)
    check("Java 备份在存档目录", os.path.dirname(res["backup"]) == jw)

    tree, box = nt.read_file(os.path.join(jw, "level.dat"))
    d = tree.value["Data"].value
    check("Java 世界名写回", d["LevelName"].value == "新世界 🌍")
    check("Java 模式写回", d["GameType"].value == 1 and d["GameType"].type == TAG_INT)
    check("Java 难度保持 byte", d["Difficulty"].value == 3 and d["Difficulty"].type == TAG_BYTE)
    check("Java 作弊写回", d["allowCommands"].value == 1)
    check("Java 极限写回", d["hardcore"].value == 1)
    rules = d["GameRules"].value
    check("Java 布尔规则写成字符串", rules["keepInventory"].value == "true" and
          rules["keepInventory"].type == TAG_STRING)
    check("Java 整数规则写成字符串", rules["randomTickSpeed"].value == "42" and
          rules["randomTickSpeed"].type == TAG_STRING)
    check("Java 未知规则保留", rules["unknownRuleX"].value == 1)
    check("Java 其它字段保留", d["LastPlayed"].value == 1700000000000 and
          d["LastPlayed"].type == TAG_LONG)
    check("Java 嵌套字段保留", d["Player"].value["Health"].type == TAG_FLOAT and
          d["Player"].value["Health"].value == 20.0)
    check("Java 仍是 gzip", box.comp == "gzip" and box.little is False)
    check("Java 区块文件没被碰", open(os.path.join(jw, "region.mca"), "rb").read() == b"BLOCKS")

    info2 = worldedit.read(jw, "java")
    check("改完能再读", info2["name"] == "新世界 🌍" and info2["gamemode"] == 1 and
          info2["rules"]["randomTickSpeed"] == 42)

    # 连续改两次：备份不覆盖
    res2 = worldedit.apply(jw, "java", {"name": "再改一次"})
    check("第二次备份是新文件", res2["backup"] != res["backup"] and
          os.path.isfile(res2["backup"]))

    # ---------- Java 1.21.11 之后的下划线命名
    nw = os.path.join(tmp, "saves", "NewNames")
    os.makedirs(nw)
    nt.write_file(os.path.join(nw, "level.dat"), nt.compound({
        "Data": nt.compound({
            "LevelName": nt.string("新命名"),
            "GameType": nt.int_tag(0),
            "GameRules": nt.compound({
                "keep_inventory": nt.string("false"),
                "random_tick_speed": nt.string("5"),
                "mob_griefing": nt.string("true"),
            }),
        })
    }), nt.Container(False, "gzip"))
    ninfo = worldedit.read(nw, "java")
    check("新命名能读出来", ninfo["rules"]["keepInventory"] is False and
          ninfo["rules"]["randomTickSpeed"] == 5, str(ninfo["rules"]))
    worldedit.apply(nw, "java", {"rules": {"keepInventory": True, "randomTickSpeed": 9,
                                           "mobGriefing": False}})
    ntree, _ = nt.read_file(os.path.join(nw, "level.dat"))
    nrules = ntree.value["Data"].value["GameRules"].value
    check("新命名原地更新", nrules["keep_inventory"].value == "true" and
          nrules["random_tick_speed"].value == "9" and
          nrules["mob_griefing"].value == "false")
    check("不混入旧命名", "keepInventory" not in nrules and "randomTickSpeed" not in nrules)
    worldedit.apply(nw, "java", {"rules": {"naturalRegeneration": False,
                                           "doImmediateRespawn": True}})
    ntree, _ = nt.read_file(os.path.join(nw, "level.dat"))
    nrules = ntree.value["Data"].value["GameRules"].value
    check("新命名的特殊规则名", nrules["natural_health_regeneration"].value == "false" and
          nrules["immediate_respawn"].value == "true")

    # ---------- 读基岩
    binfo = worldedit.read(bw, "bedrock")
    check("基岩读世界名", binfo["name"] == "基岩老世界")
    check("基岩读规则", binfo["rules"]["keepinventory"] is False and
          binfo["rules"]["randomtickspeed"] == 1)
    check("基岩默认规则补齐", binfo["rules"]["showcoordinates"] is False)
    check("基岩没有极限模式", binfo["has_hardcore"] is False)

    # ---------- 写基岩
    bres = worldedit.apply(bw, "bedrock", {
        "name": "基岩新世界", "gamemode": 2, "difficulty": 0, "cheats": True,
        "rules": {"keepinventory": True, "randomtickspeed": 77, "showcoordinates": True},
    })
    btree, bbox = nt.read_file(os.path.join(bw, "level.dat"))
    b = btree.value
    check("基岩世界名写回", b["LevelName"].value == "基岩新世界")
    check("基岩模式写回", b["GameType"].value == 2)
    check("基岩难度写回", b["Difficulty"].value == 0)
    check("基岩作弊两处都写", b["commandsEnabled"].value == 1 and b["cheatsEnabled"].value == 1)
    check("基岩布尔规则写回", b["keepinventory"].value == 1 and
          b["keepinventory"].type == TAG_BYTE)
    check("基岩整数规则写回", b["randomtickspeed"].value == 77 and
          b["randomtickspeed"].type == TAG_INT)
    check("基岩缺失规则被创建", b["showcoordinates"].value == 1)
    check("基岩其它字段保留", b["StorageVersion"].value == 10)
    check("基岩头仍在", bbox.header is not None and bbox.little is True)
    with open(os.path.join(bw, "level.dat"), "rb") as f:
        head = f.read(8)
    ver, ln = struct.unpack("<ii", head)
    check("基岩头版本还是 9", ver == 9, str(ver))
    check("基岩头长度同步", ln == os.path.getsize(os.path.join(bw, "level.dat")) - 8)

    # ---------- 校验拦截
    before = open(os.path.join(jw, "level.dat"), "rb").read()
    try:
        worldedit.apply(jw, "java", {"name": "   "})
        check("空世界名被拒", False)
    except worldedit.EditError:
        check("空世界名被拒", True)
    check("被拒后文件没动", open(os.path.join(jw, "level.dat"), "rb").read() == before)

    try:
        worldedit.apply(jw, "java", {"gamemode": 9})
        check("非法模式被拒", False)
    except worldedit.EditError:
        check("非法模式被拒", True)

    try:
        worldedit.apply(bw, "bedrock", {"gamemode": 3})
        check("基岩旁观被拒", False)
    except worldedit.EditError:
        check("基岩旁观被拒", True)

    try:
        worldedit.apply(jw, "java", {"difficulty": 7})
        check("非法难度被拒", False)
    except worldedit.EditError:
        check("非法难度被拒", True)

    try:
        worldedit.apply(jw, "java", {"name": "名" * 65})
        check("超长世界名被拒", False)
    except worldedit.EditError:
        check("超长世界名被拒", True)

    try:
        worldedit.apply(jw, "java", {"rules": {"randomTickSpeed": -1}})
        check("负数随机刻被拒", False)
    except worldedit.EditError:
        check("负数随机刻被拒", True)

    try:
        worldedit.apply(jw, "java", {"rules": {"不存在的规则": True}})
        check("没有可改内容时报错", False)
    except worldedit.EditError:
        check("没有可改内容时报错", True)

    # ---------- 坏文件 / 缺文件
    broken = os.path.join(tmp, "saves", "Broken")
    os.makedirs(broken)
    with open(os.path.join(broken, "level.dat"), "wb") as f:
        f.write(b"garbage-level")
    bad_origin = open(os.path.join(broken, "level.dat"), "rb").read()
    try:
        worldedit.apply(broken, "java", {"name": "x"})
        check("坏 level.dat 拒绝编辑", False)
    except worldedit.EditError:
        check("坏 level.dat 拒绝编辑", True)
    check("坏文件保持原样", open(os.path.join(broken, "level.dat"), "rb").read() == bad_origin)

    try:
        worldedit.read(os.path.join(tmp, "saves", "Nope"), "java")
        check("没有 level.dat 报错", False)
    except worldedit.EditError:
        check("没有 level.dat 报错", True)

    # ---------- 正在游戏里（session.lock 被锁）
    if os.name != "nt":
        lock = os.path.join(jw, "session.lock")
        with open(lock, "wb") as f:
            f.write(b"\x00" * 8)
        code = ("import fcntl,sys,time;"
                f"f=open({lock!r},'r+b');fcntl.lockf(f,fcntl.LOCK_EX);"
                "print('locked',flush=True);time.sleep(20)")
        proc = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE,
                                text=True)
        try:
            line = proc.stdout.readline().strip()
            check("子进程已持锁", line == "locked", line)
            check("占用检测为真", worldedit.in_use(jw) is True)
            try:
                worldedit.apply(jw, "java", {"name": "不该写进去"})
                check("游戏占用时拒绝写入", False)
            except worldedit.EditError as e:
                check("游戏占用时拒绝写入", "游戏里" in str(e), str(e))
        finally:
            proc.terminate()
            proc.wait(timeout=5)
        check("解锁后占用检测为假", worldedit.in_use(jw) is False)

    # ---------- 只读文件
    if hasattr(os, "geteuid") and os.geteuid() != 0:
        ro = os.path.join(tmp, "saves", "ReadOnly")
        os.makedirs(ro)
        make_java(os.path.join(ro, "level.dat"))
        os.chmod(os.path.join(ro, "level.dat"), 0o444)
        try:
            worldedit.apply(ro, "java", {"name": "x"})
            check("只读文件被拒", False)
        except worldedit.EditError:
            check("只读文件被拒", True)
        os.chmod(os.path.join(ro, "level.dat"), 0o644)

    shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n{PASS}/{PASS + FAIL} 项通过")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
