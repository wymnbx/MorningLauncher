"""NBT 读取器测试：正常解析、大小端、损坏文件、超限保护。

运行：python tests/test_nbt.py
"""
from __future__ import annotations

import gzip
import os
import struct
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import nbt  # noqa: E402
from tests import nbt_build as nb  # noqa: E402

OK = "\033[92mOK\033[0m"
FAIL = "\033[91mFAIL\033[0m"
results: list[tuple[bool, str]] = []


def check(cond: bool, label: str) -> None:
    results.append((bool(cond), label))


JAVA_LEVEL = {
    "Data": {
        "LevelName": "我的生存",
        "LastPlayed": ("l", 1700000000123),
        "RandomSeed": ("l", -1234567890123),
        "GameType": ("i", 1),
        "Difficulty": ("B", 2),
        "Version": {"Name": "1.20.4", "Id": ("i", 3700)},
        "DayTime": ("l", 6000),
        "hardcore": ("B", 0),
        "GameRules": {"doDaylightCycle": "true"},
        "Player": {"Inventory": ("list", (nb.T_COMPOUND, [{"id": "minecraft:stone",
                                                          "Count": ("B", 64)}]))},
        "Tall": ("list", (nb.T_LONG, [0, 1, 2])),
    }
}


def main() -> None:
    tmp = tempfile.mkdtemp(prefix="ml_nbt_")

    # 1) Java 大端
    p = os.path.join(tmp, "java.dat")
    nb.write(p, JAVA_LEVEL, little=False)
    data, kind = nbt.load(p)
    check(kind == "java", "识别 Java 大端 level.dat")
    check(nbt.get(data, "Data.LevelName") == "我的生存", "读取中文世界名")
    check(nbt.as_int(data, "Data.GameType") == 1, "读取 int 字段")
    check(nbt.get(data, "Data.RandomSeed") == -1234567890123, "读取负数 long")
    check(nbt.as_time(data, "Data.LastPlayed") == 1700000000.123, "LastPlayed 毫秒转秒")
    check(nbt.get(data, "Data.Player.Inventory")[0]["Count"] == 64, "嵌套 list/compound")
    check(len(nbt.get(data, "Data.Tall")) == 3, "Python 列表被编码成 list 并能读回")
    check(nbt.text(data, "Data.Version.Name") == "1.20.4", "text 取字符串")

    # 2) 基岩小端
    bed = {
        "LevelName": "Bedrock World",
        "LastPlayed": ("l", 1700000002000),
        "GameType": ("i", 0),
        "RandomSeed": ("l", 42),
        "InventoryVersion": "1.21.0",
        "lastOpenedWithVersion": ("list", (nb.T_INT, [1, 21, 0, 0, 0])),
    }
    p2 = os.path.join(tmp, "bedrock.dat")
    nb.write(p2, bed, little=True)
    d2, k2 = nbt.load(p2)
    check(k2 == "bedrock", "识别基岩小端 level.dat")
    check(nbt.get(d2, "LevelName") == "Bedrock World", "基岩世界名")
    check(nbt.get(d2, "lastOpenedWithVersion") == [1, 21, 0, 0, 0], "基岩 int 列表")

    # 3) 未压缩也能读
    p3 = os.path.join(tmp, "raw.dat")
    nb.write(p3, {"Data": {"LevelName": "无压缩"}}, gz=False)
    d3, k3 = nbt.load(p3)
    check(nbt.get(d3, "Data.LevelName") == "无压缩", "未压缩 NBT")

    # 4) 文件不存在 / 空 / 随机字节：一律不抛，返回空
    check(nbt.load(os.path.join(tmp, "nope.dat")) == ({}, ""), "文件不存在返回空")
    empty = os.path.join(tmp, "empty.dat")
    open(empty, "wb").close()
    check(nbt.load(empty) == ({}, ""), "空文件返回空")
    junk = os.path.join(tmp, "junk.dat")
    with open(junk, "wb") as f:
        f.write(os.urandom(512))
    check(nbt.load(junk) == ({}, ""), "随机字节不崩溃")

    # 5) 截断：不崩溃
    blob = nb.dump(JAVA_LEVEL)
    trunc = os.path.join(tmp, "trunc.dat")
    with open(trunc, "wb") as f:
        f.write(blob[:len(blob) // 2])
    check(nbt.load(trunc) == ({}, ""), "截断文件返回空")

    # 6) 直接 parse 时抛 NbtError（内部契约）
    raised = False
    try:
        nbt.parse(b"\x0a\x00\x00\x01", little=False)
    except nbt.NbtError:
        raised = True
    check(raised, "坏的 NBT 抛 NbtError")

    # 7) 嵌套过深
    deep = cur = {}
    for _ in range(80):
        cur["a"] = {}
        cur = cur["a"]
    deep_raised = False
    try:
        nbt.parse(nb.dump(deep, gz=False), little=False)
    except nbt.NbtError:
        deep_raised = True
    check(deep_raised, "超过 64 层嵌套被拒绝")

    # 8) 伪造的超大列表长度不能把内存吃光
    body = bytes([nb.T_COMPOUND]) + b"\x00\x00" + bytes([nb.T_LIST]) + b"\x00\x01X" + bytes([nb.T_COMPOUND])
    body += struct.pack(">i", 2_000_000) + b"\x00"
    huge_raised = False
    try:
        nbt.parse(body, little=False)
    except nbt.NbtError:
        huge_raised = True
    check(huge_raised, "超大列表长度被拒绝")

    # 9) get 的边界
    check(nbt.get({}, "a.b", "x") == "x", "缺字段返回默认值")
    check(nbt.get({"a": [1, 2]}, "a.5", "x") == "x", "越界下标返回默认值")
    check(nbt.get({"a": [1, 2]}, "a.1") == 2, "列表下标取值")

    # 9.5) 数组后面还有字段：读完数组必须把指针推过去
    p_arr = os.path.join(tmp, "arr.dat")
    nb.write(p_arr, {"Arr": ("ia", [7, 8, 9]), "Longs": ("la", [1, 2]),
                     "After": "尾巴"}, little=False)
    arr, _who = nbt.load(p_arr)
    check(arr.get("Arr") == [7, 8, 9], "int 数组内容正确")
    check(arr.get("Longs") == [1, 2], "long 数组内容正确")
    check(arr.get("After") == "尾巴", "数组后面的字段没被吃错")

    # 10) 压缩识别
    check(nbt.decompress(gzip.compress(b"abc")) == b"abc", "gzip 自动解压")
    check(nbt.decompress(b"abc") == b"abc", "无压缩原样返回")

    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(1 for ok, _ in results if ok)
    for ok, label in results:
        print(f"{OK if ok else FAIL}  {label}")
    print(f"\n{passed}/{len(results)} 项通过")
    sys.exit(0 if passed == len(results) else 1)


if __name__ == "__main__":
    main()
