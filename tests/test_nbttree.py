"""NBT 树读写往返：类型、压缩、基岩头、emoji、异常输入。"""
from __future__ import annotations

import gzip
import os
import struct
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import nbttree as nt  # noqa: E402
from core.nbt import (  # noqa: E402
    NbtError, TAG_BYTE, TAG_BYTE_ARRAY, TAG_COMPOUND, TAG_DOUBLE, TAG_FLOAT,
    TAG_INT, TAG_INT_ARRAY, TAG_LIST, TAG_LONG, TAG_LONG_ARRAY, TAG_SHORT, TAG_STRING,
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


def same(a: nt.Tag, b: nt.Tag, path="") -> bool:
    if a.type != b.type:
        print(f"    type diff at {path}: {a.type} != {b.type}")
        return False
    if a.type == TAG_COMPOUND:
        if set(a.value) != set(b.value):
            print(f"    keys diff at {path}: {set(a.value) ^ set(b.value)}")
            return False
        return all(same(a.value[k], b.value[k], f"{path}.{k}") for k in a.value)
    if a.type == TAG_LIST:
        ea, ia = a.value
        eb, ib = b.value
        if ea != eb or len(ia) != len(ib):
            print(f"    list shape diff at {path}: {ea}/{len(ia)} vs {eb}/{len(ib)}")
            return False
        return all(same(x, y, f"{path}[{i}]") for i, (x, y) in enumerate(zip(ia, ib)))
    if a.type in (TAG_FLOAT, TAG_DOUBLE):
        return abs(float(a.value) - float(b.value)) < 1e-6
    return a.value == b.value


def sample() -> nt.Tag:
    return nt.compound({
        "byte": nt.byte(1),
        "short": nt.short(-300),
        "int": nt.int_tag(-70000),
        "long": nt.long_tag(1700000000000),
        "float": nt.float_tag(1.5),
        "double": nt.double_tag(2.25),
        "text": nt.string("中文世界 · Morning 🌅"),
        "bytes": nt.byte_array(b"\x00\x01\xff"),
        "ints": nt.int_array([1, -2, 3]),
        "longs": nt.long_array([1, 2 ** 40]),
        "list": nt.list_tag(TAG_COMPOUND, [
            nt.compound({"id": nt.string("a"), "n": nt.int_tag(1)}),
            nt.compound({"id": nt.string("b"), "n": nt.int_tag(2)}),
        ]),
        "empty_list": nt.list_tag(0, []),
        "nested": nt.compound({"deep": nt.compound({"x": nt.byte(0)})}),
    })


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="mcl_nbtt_")

    # ---- Java gzip 往返
    root = sample()
    p = os.path.join(tmp, "java.dat")
    nt.write_file(p, root, nt.Container(False, "gzip"))
    with open(p, "rb") as f:
        blob = f.read()
    check("Java 写成 gzip", blob[:2] == b"\x1f\x8b")
    back, box = nt.read_file(p)
    check("Java 外壳识别", box.little is False and box.comp == "gzip")
    check("Java 全类型往返", same(root, back))
    check("emoji 往返", back.value["text"].value == "中文世界 · Morning 🌅")
    check("long 没被降级", back.value["long"].type == TAG_LONG and
          back.value["long"].value == 1700000000000)

    # ---- 基岩：8 字节头 + 小端
    p2 = os.path.join(tmp, "bedrock.dat")
    header = struct.pack("<ii", 9, 0)
    nt.write_file(p2, root, nt.Container(True, None, header))
    with open(p2, "rb") as f:
        b2 = f.read()
    ver, ln = struct.unpack_from("<ii", b2, 0)
    check("基岩头版本保留", ver == 9, str(ver))
    check("基岩头长度正确", ln == len(b2) - 8, f"{ln} vs {len(b2) - 8}")
    back2, box2 = nt.read_file(p2)
    check("基岩外壳识别", box2.little is True and box2.header is not None)
    check("基岩全类型往返", same(root, back2))

    # ---- zlib
    p3 = os.path.join(tmp, "z.dat")
    nt.write_file(p3, root, nt.Container(False, "zlib"))
    back3, box3 = nt.read_file(p3)
    check("zlib 往返", box3.comp == "zlib" and same(root, back3))

    # ---- 空 compound
    p4 = os.path.join(tmp, "empty.dat")
    nt.write_file(p4, nt.compound(), nt.Container(False, "gzip"))
    back4, _ = nt.read_file(p4)
    check("空 compound", back4.type == TAG_COMPOUND and back4.value == {})

    # ---- 字符串原字节保留：坏 UTF-8 不被悄悄改写
    tag = nt.Tag(TAG_STRING, "x", b"\xff\xfe")
    nt.write_file(p4, nt.compound({"s": tag}), nt.Container(False, "gzip"))
    with gzip.open(p4, "rb") as f:
        raw = f.read()
    check("未改字符串沿用原字节", b"\xff\xfe" in raw)

    # ---- 异常
    bad = os.path.join(tmp, "bad.dat")
    with open(bad, "wb") as f:
        f.write(b"not nbt at all")
    try:
        nt.read_file(bad)
        check("坏文件抛 NbtError", False)
    except NbtError:
        check("坏文件抛 NbtError", True)

    try:
        nt.read_file(os.path.join(tmp, "missing.dat"))
        check("缺文件抛错", False)
    except NbtError:
        check("缺文件抛错", True)

    # 深度上限
    deep = nt.compound()
    cur = deep
    for _ in range(70):
        nxt = nt.compound()
        cur.value["c"] = nxt
        cur = nxt
    try:
        nt.dump_payload(deep)
        check("写超深树被拒", False)
    except NbtError:
        check("写超深树被拒", True)

    # 截断
    full = nt.dump_payload(root)
    try:
        nt.parse_payload(full[:-5])
        check("截断数据被拒", False)
    except NbtError:
        check("截断数据被拒", True)

    # 尾部多余字节
    try:
        nt.parse_payload(full + b"\x00\x00")
        root5, used = nt.parse_payload(full + b"\x00\x00")
        check("parse 返回消耗长度", used == len(full))
    except NbtError:
        check("parse 返回消耗长度", False)

    print(f"\n{PASS}/{PASS + FAIL} 项通过")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
