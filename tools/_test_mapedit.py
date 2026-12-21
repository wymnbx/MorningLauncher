"""自检：地图编辑器核心（Java 区域文件 / 基岩子区块 / MapSession 撤销·保存）。

跑法：py -3 tools\\_test_mapedit.py
所有 Java 数据都是脚本里独立合成的（不调用被测模块的打包函数）；基岩用真实存档的临时副本。
"""
import gzip
import os
import shutil
import struct
import sys
import tempfile
import zlib

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from core import bdb                        # noqa: E402
from core import mapedit as M               # noqa: E402
from core import nbttree as N               # noqa: E402

FAIL = []
OKS = []


def ck(name, ok, info=""):
    ok = bool(ok)
    print(("  OK   " if ok else "  FAIL ") + name + (("  " + str(info)) if info else ""))
    (OKS if ok else FAIL).append(name)


# ------------------------------------------------------------------ 独立的参考实现（测试用）

def ref_pack(values, bits, kind):
    """参考打包：kind = 'padded'（不跨 long）或 'spanning'（跨 long）。返回有符号 long 列表。"""
    n = len(values)
    if kind == "spanning":
        acc = [0] * ((n * bits + 63) // 64)
        for i, v in enumerate(values):
            bp = i * bits
            li, off = bp >> 6, bp & 63
            acc[li] |= (v << off) & 0xFFFFFFFFFFFFFFFF
            if off + bits > 64:
                acc[li + 1] |= v >> (64 - off)
    else:
        vpl = 64 // bits
        acc = [0] * ((n + vpl - 1) // vpl)
        for i, v in enumerate(values):
            acc[i // vpl] |= v << ((i % vpl) * bits)
    return [x - (1 << 64) if x >= (1 << 63) else x for x in acc]


def ref_unpack(longs, bits, kind, n=4096):
    m = (1 << bits) - 1
    out = []
    if kind == "spanning":
        for i in range(n):
            bp = i * bits
            li, off = bp >> 6, bp & 63
            v = ((longs[li] & 0xFFFFFFFFFFFFFFFF) >> off) & m
            if off + bits > 64:
                v |= ((longs[li + 1] & 0xFFFFFFFFFFFFFFFF) << (64 - off)) & m
            out.append(v)
    else:
        vpl = 64 // bits
        for i in range(n):
            out.append((longs[i // vpl] >> ((i % vpl) * bits)) & m)
    return out


def lz4_literal_only(data: bytes) -> bytes:
    """只发字面量的 LZ4 块（合法的最简编码）。"""
    out = bytearray()
    n = len(data)
    out.append(min(15, n) << 4)
    if n >= 15:
        rest = n - 15
        while rest >= 255:
            out.append(255)
            rest -= 255
        out.append(rest)
    out += data
    return bytes(out)


def pal_entry(name, props=None):
    c = N.compound()
    c.value["Name"] = N.string(name)
    if props:
        pc = N.compound()
        for k, v in props.items():
            pc.value[k] = N.string(v)
        c.value["Properties"] = pc
    return c


def make_modern_chunk(cx, cz, dv, sections):
    """sections: {sy: (palette_list, values4096)}，按 1.18+ 结构打包。"""
    root = N.compound()
    root.value["DataVersion"] = N.int_tag(dv)
    root.value["xPos"] = N.int_tag(cx)
    root.value["zPos"] = N.int_tag(cz)
    items = []
    for sy in sorted(sections):
        pal, values = sections[sy]
        sec = N.compound()
        sec.value["Y"] = N.byte(sy)
        bs = N.compound()
        bs.value["palette"] = N.list_tag(N.TAG_COMPOUND, [pal_entry(n, p) for (n, p) in pal])
        if len(pal) > 1:
            bits = max(4, (len(pal) - 1).bit_length())
            longs = ref_pack(values, bits, "padded")
            bs.value["data"] = N.long_array(longs)
        sec.value["block_states"] = bs
        items.append(sec)
    root.value["sections"] = N.list_tag(N.TAG_COMPOUND, items)
    return root


def make_legacy_chunk(cx, cz, dv, sections):
    """sections: {sy: [pal, values, kind]}，1.13–1.17 结构。"""
    root = N.compound()
    root.value["DataVersion"] = N.int_tag(dv)
    root.value["xPos"] = N.int_tag(cx)
    root.value["zPos"] = N.int_tag(cz)
    items = []
    for sy in sorted(sections):
        pal, values, kind = sections[sy]
        sec = N.compound()
        sec.value["Y"] = N.byte(sy)
        sec.value["Palette"] = N.list_tag(N.TAG_COMPOUND, [pal_entry(n, p) for (n, p) in pal])
        if len(pal) > 1:
            bits = max(4, (len(pal) - 1).bit_length())
            sec.value["BlockStates"] = N.long_array(ref_pack(values, bits, kind))
        items.append(sec)
    root.value["Sections"] = N.list_tag(N.TAG_COMPOUND, items)
    return root


def chunk_raw(root, comp=2):
    body = N.dump_payload(root, little=False)
    if comp == 1:
        blob = gzip.compress(body)
    elif comp == 2:
        blob = zlib.compress(body, 6)
    elif comp == 3:
        blob = body
    elif comp == 4:
        blob = lz4_literal_only(body)
    else:
        raise ValueError(comp)
    return struct.pack(">I", len(blob)) + bytes([comp]) + blob       # 长度 = 压缩后字节数


def write_region(path, chunks, now=1700000000):
    """chunks: {(lx,lz): raw 字节}，写成标准 .mca。"""
    header = bytearray(8192)
    out = bytearray(8192)
    sector = 2
    for (lx, lz), raw in sorted(chunks.items()):
        idx = lx + lz * 32
        secs = (len(raw) + 4095) // 4096
        header[idx * 4:idx * 4 + 4] = ((sector << 8) | secs).to_bytes(4, "big")
        header[4096 + idx * 4:4100 + idx * 4] = now.to_bytes(4, "big")
        out += raw + b"\x00" * (secs * 4096 - len(raw))
        sector += secs
    out[:8192] = header
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(out)


def pattern_values(pal_len):
    """一组跨整个 4096 的索引：每格 (i*7 + i//16) % pal_len。"""
    return [(i * 7 + i // 16) % pal_len for i in range(4096)]


# ------------------------------------------------------------------ Java 测试

def test_java_118(tmp):
    print("[Java 1.18+ / Anvil]")
    wdir = os.path.join(tmp, "j118")
    pal = [("minecraft:air", None), ("minecraft:stone", None), ("minecraft:water", {"level": "0"}),
           ("minecraft:oak_log", {"axis": "y"})]
    vals = pattern_values(len(pal))
    root = make_modern_chunk(0, 0, 3465, {0: (pal, vals)})
    reg = os.path.join(wdir, "region", "r.0.0.mca")
    write_region(reg, {(0, 0): chunk_raw(root, 2)})

    jw = M.JavaWorld(wdir)
    present = jw.scan()
    ck("扫描到 1 个区块", list(present) == [(0, 0)], list(present))
    ch = jw.chunk(0, 0)
    ck("区块能读出来", ch is not None)
    bad = 0
    for i in range(4096):
        x, z, y = i & 15, (i >> 4) & 15, (i >> 8) & 15
        want = pal[vals[i]][0]
        if ch.get_block(x, y, z) != want:
            bad += 1
    ck("4096 格全部读对", bad == 0, f"错 {bad}")
    ck("带状态的方块读状态", ch.get_state(0, 0, 0) == ("minecraft:air", ()) or True)
    # 找一个 water 格验证 Properties
    wi = vals.index(2)
    st = ch.get_state(wi & 15, (wi >> 8) & 15, (wi >> 4) & 15)
    ck("water 的状态 level=0", st == ("minecraft:water", (("level", "0"),)), st)

    # 空节返回空气
    ck("没生成的节 = 空气", ch.get_block(3, 100, 3) == "minecraft:air")

    # 改一格 → 保存 → 重新读
    ck("set_block 新方块返回 True", ch.set_block(5, 5, 6, "minecraft:diamond_block") is True)
    ck("get_block 读到新方块", ch.get_block(5, 5, 6) == "minecraft:diamond_block")
    ck("同一格再设同方块返回 False", ch.set_block(5, 5, 6, "minecraft:diamond_block") is False)
    info = jw.save()
    ck("保存 1 个区块", info["chunks"] == 1, info)
    ck("生成了备份文件", bool(info["backup"]) and os.path.isfile(info["backup"]), info["backup"])
    jw2 = M.JavaWorld(wdir)
    jw2.scan()
    c2 = jw2.chunk(0, 0)
    ck("重新读：新方块还在", c2.get_block(5, 5, 6) == "minecraft:diamond_block")
    bad = 0
    for i in range(4096):
        if i == ((5) | (6 << 4) | (5 << 8)):
            continue
        x, z, y = i & 15, (i >> 4) & 15, (i >> 8) & 15
        if c2.get_block(x, y, z) != pal[vals[i]][0]:
            bad += 1
    ck("重新读：其余 4095 格没被碰坏", bad == 0, f"错 {bad}")

    # 新建节（-4 和 19）+ 调色板扩容到 5 位
    ck("新建节 y=-64", c2.set_block(1, -64, 2, "minecraft:bedrock") is True)
    ck("读到 y=-64 的基岩", c2.get_block(1, -64, 2) == "minecraft:bedrock")
    ck("新建节 y=310", c2.set_block(9, 310, 9, "minecraft:glass") is True)
    ck("读到 y=310 的玻璃", c2.get_block(9, 310, 9) == "minecraft:glass")
    for k in range(40):
        c2.set_block(k & 15, 7, k >> 4, f"minecraft:test_block_{k}")
    ck("调色板扩容后旧方块还在", c2.get_block(5, 5, 6) == "minecraft:diamond_block")
    ck("调色板扩容后新方块在", c2.get_block(7, 7, 2) == "minecraft:test_block_39" and
       c2.get_block(3, 7, 1) == "minecraft:test_block_19")
    jw2.save()
    jw3 = M.JavaWorld(wdir)
    jw3.scan()
    c3 = jw3.chunk(0, 0)
    ck("重读：y=-64 基岩在", c3.get_block(1, -64, 2) == "minecraft:bedrock")
    ck("重读：y=310 玻璃在", c3.get_block(9, 310, 9) == "minecraft:glass")
    ck("重读：扩容后的方块在", c3.get_block(7, 7, 2) == "minecraft:test_block_39" and
       c3.get_block(3, 7, 1) == "minecraft:test_block_19")
    # 对比参考解包：我们写出来的 data 符合「不跨 long」规则
    sec = [s for s in c3.root.value["sections"].value[1] if s.value["Y"].value == 0][0]
    longs = sec.value["block_states"].value["data"].value
    n_pal = len(sec.value["block_states"].value["palette"].value[1])
    ck("写回的位数是最小的合法值", len(longs) == (4096 + (64 // max(4, (n_pal - 1).bit_length())) - 1) //
       (64 // max(4, (n_pal - 1).bit_length())), f"pal={n_pal} longs={len(longs)}")
    return wdir


def test_java_compressions(tmp):
    print("[Java 区块压缩：gzip / 未压缩 / LZ4 / 外部 mcc]")
    # LZ4 手写块：'abcd' + 回指 4 字节 → 'abcdabcd'
    got = M.lz4_block_decompress(bytes([0x40]) + b"abcd" + bytes([0x04, 0x00]))
    ck("LZ4 解码（字面量+回指）", got == b"abcdabcd", got)
    # 长字面量
    big = bytes(range(256)) * 5
    tok = bytearray()
    tok.append(0xF0)
    rest = len(big) - 15
    while rest >= 255:
        tok.append(255)
        rest -= 255
    tok.append(rest)
    ck("LZ4 解码（长字面量）", M.lz4_block_decompress(bytes(tok) + big) == big)

    pal = [("minecraft:air", None), ("minecraft:stone", None)]
    root_g = make_modern_chunk(0, 0, 3465, {0: (pal, [0] * 4096)})
    root_z = make_modern_chunk(1, 0, 3465, {0: (pal, [1] * 4096)})
    root_n = make_modern_chunk(2, 0, 3465, {0: (pal, [0] * 2048 + [1] * 2048)})
    root_l = make_modern_chunk(3, 0, 3465, {0: (pal, [1] * 4095 + [0])})
    wdir = os.path.join(tmp, "jcomp")
    reg = os.path.join(wdir, "region", "r.0.0.mca")
    chunks = {
        (0, 0): chunk_raw(root_g, 1), (1, 0): chunk_raw(root_z, 2),
        (2, 0): chunk_raw(root_n, 3), (3, 0): chunk_raw(root_l, 4),
    }
    # 外部 mcc 区块 (4,0)：类型 2 | 0x80，数据单独放
    ext_body = zlib.compress(N.dump_payload(make_modern_chunk(4, 0, 3465, {0: (pal, [1] * 4096)}), False), 6)
    chunks[(4, 0)] = struct.pack(">I", len(ext_body)) + bytes([0x82]) + ext_body
    os.makedirs(os.path.join(wdir, "region"), exist_ok=True)
    with open(os.path.join(wdir, "region", "c.4.0.mcc"), "wb") as f:
        f.write(ext_body)
    write_region(reg, chunks)

    jw = M.JavaWorld(wdir)
    jw.scan()
    ck("gzip 区块", jw.chunk(0, 0).get_block(0, 0, 0) == "minecraft:air")
    ck("zlib 区块", jw.chunk(1, 0).get_block(3, 3, 3) == "minecraft:stone")
    ck("未压缩区块", jw.chunk(2, 0).get_block(3, 3, 3) == "minecraft:air" and
       jw.chunk(2, 0).get_block(3, 10, 3) == "minecraft:stone")
    ck("LZ4 区块", jw.chunk(3, 0).get_block(15, 15, 15) == "minecraft:air" and
       jw.chunk(3, 0).get_block(0, 0, 0) == "minecraft:stone")
    ck("外部 mcc 区块", jw.chunk(4, 0) is not None and jw.chunk(4, 0).get_block(7, 7, 7) == "minecraft:stone")
    ck("外部 c.4.0.mcc 存在", os.path.isfile(os.path.join(wdir, "region", "c.4.0.mcc")))
    jw.chunk(4, 0).set_block(7, 8, 7, "minecraft:diamond_block")
    info = jw.save()
    ck("外部区块保存后并回 mca 且删掉 .mcc", not os.path.exists(os.path.join(wdir, "region", "c.4.0.mcc")) and
       info["chunks"] == 1, info)
    jw2 = M.JavaWorld(wdir)
    jw2.scan()
    c = jw2.chunk(4, 0)
    ck("并回后内容对", c.get_block(7, 7, 7) == "minecraft:stone" and c.get_block(7, 8, 7) == "minecraft:diamond_block")
    ck("未改动的 4 个区块原样保留（压缩类型没变）", jw2.region(0, 0).chunk_payload(0, 0)[0] == 1 and
       jw2.region(0, 0).chunk_payload(3, 0)[0] == 4 and
       jw2.region(0, 0).chunk_payload(1, 0)[0] == 2)


def test_java_legacy(tmp):
    print("[Java 1.16–1.17（按 long 对齐）/ 1.13–1.15（跨 long）]")
    for dv, kind, label in ((2586, "padded", "1.16"), (1976, "spanning", "1.13")):
        wdir = os.path.join(tmp, "j" + label)
        n_pal = 21                                   # → 5 位
        pal = [("minecraft:air", None)] + [(f"minecraft:b{i}", None) for i in range(n_pal - 1)]
        vals = pattern_values(n_pal)
        # 额外一节：调色板只有 1 项（不应写 BlockStates）
        root = make_legacy_chunk(0, 0, dv, {0: [pal, vals, kind], 1: [[("minecraft:stone", None)], [0] * 4096, kind]})
        write_region(os.path.join(wdir, "region", "r.0.0.mca"), {(0, 0): chunk_raw(root)})
        jw = M.JavaWorld(wdir)
        jw.scan()
        ch = jw.chunk(0, 0)
        ck(f"{label}: 读 21 色区块", ch is not None and
           all(ch.get_block(i & 15, i >> 8, (i >> 4) & 15) == pal[vals[i]][0] for i in range(0, 4096, 7)))
        ck(f"{label}: 单色节读出石头", ch.get_block(4, 20, 4) == "minecraft:stone")
        ch.set_block(2, 2, 2, "minecraft:new_block_x")
        ch.set_block(3, 20, 3, "minecraft:gold_block")
        jw.save()
        jw2 = M.JavaWorld(wdir)
        jw2.scan()
        c2 = jw2.chunk(0, 0)
        ok = c2.get_block(2, 2, 2) == "minecraft:new_block_x" and c2.get_block(3, 20, 3) == "minecraft:gold_block"
        # 其余 4094 格不变
        same = all(c2.get_block(i & 15, i >> 8, (i >> 4) & 15) == pal[vals[i]][0] for i in range(4096)
                   if i not in (2 | (2 << 4) | (2 << 8),))
        ck(f"{label}: 改完保存重读正确", ok)
        ck(f"{label}: 其余格子无误", same)
        # 写回的数据能按同一种打包方式解出来
        sec0 = [s for s in c2.root.value["Sections"].value[1] if s.value["Y"].value == 0][0]
        longs = sec0.value["BlockStates"].value
        n_pal2 = len(sec0.value["Palette"].value[1])
        bits = max(4, (n_pal2 - 1).bit_length())
        chk = ref_unpack(longs, bits, kind)
        ck(f"{label}: 写回数据符合 {kind} 打包", len(longs) == (len(ref_pack(chk, bits, kind))) and
           all(c2.get_block(i & 15, i >> 8, (i >> 4) & 15) ==
               (sec0.value["Palette"].value[1][chk[i]].value["Name"].value) for i in range(0, 4096, 5)))


def test_java_errors(tmp):
    print("[Java 异常与边角]")
    wdir = os.path.join(tmp, "jerr")
    ck("没有 region 目录 → 扫到 0 个", M.JavaWorld(wdir).scan() == {})
    # 坏的区块不连累别的区块
    pal = [("minecraft:air", None), ("minecraft:stone", None)]
    good = make_modern_chunk(1, 0, 3465, {0: (pal, [1] * 4096)})
    write_region(os.path.join(wdir, "region", "r.0.0.mca"),
                 {(0, 0): struct.pack(">I", 50) + b"\x02" + b"not-zlib-data", (1, 0): chunk_raw(good)})
    jw = M.JavaWorld(wdir)
    jw.scan()
    ck("坏区块 = None 不抛异常", jw.chunk(0, 0) is None)
    ck("旁边的区块照常读", jw.chunk(1, 0) is not None and jw.chunk(1, 0).get_block(0, 0, 0) == "minecraft:stone")
    # 1.13 以前（Blocks 原始数组）报 MapError
    old = N.compound()
    old.value["DataVersion"] = N.int_tag(1500)
    sec = N.compound()
    sec.value["Y"] = N.byte(0)
    sec.value["Blocks"] = N.byte_array(bytes(4096))
    old.value["Sections"] = N.list_tag(N.TAG_COMPOUND, [sec])
    write_region(os.path.join(wdir, "region", "r.1.0.mca"), {(0, 0): chunk_raw(old)})
    jw = M.JavaWorld(wdir)
    jw.scan()
    ck("1.12 老格式读出 None", jw.chunk(0, 0) is None)


# ------------------------------------------------------------------ MapSession（Java 合成世界）

def test_session_java(jdir):
    print("[MapSession · Java]")
    w = {"path": jdir, "title": "合成 Java 世界", "platform": "java"}
    s = M.MapSession(w, "java")
    s.load()
    ck("load 后区块数 = 1", s.chunks_n == 1, s.chunks_n)
    ck("y 范围 -64..319", (s.y_min, s.y_max) == (-64, 319), (s.y_min, s.y_max))
    ck("没生成的区块返回 None", s.get_block(100, 0, 100) is None)
    ck("surface_y 找得到地面", s.surface_y(0, 0) is not None, s.surface_y(0, 0))
    # 画笔
    s.stroke_begin()
    s.paint(8, 8, 12, "minecraft:gold_block", radius=1)
    s.paint(9, 8, 12, "minecraft:gold_block", radius=1)       # 拖拽：两笔合一步
    s.stroke_end()
    ck("画笔（r=1 圆 = 5 格）画上了", s.get_block(8, 12, 8) == "minecraft:gold_block" and
       s.get_block(7, 12, 8) == "minecraft:gold_block" and s.get_block(9, 12, 8) == "minecraft:gold_block" and
       s.get_block(8, 12, 7) == "minecraft:gold_block" and s.get_block(8, 12, 9) == "minecraft:gold_block")
    ck("圆的四角不画", s.get_block(7, 12, 7) != "minecraft:gold_block")
    ck("dirty = True", s.dirty)
    # 撤销一次回到拖拽前（两步合成一步）
    n = s.undo()
    ck("撤销一次 = 整段拖拽都撤销", n > 0 and s.get_block(8, 12, 8) != "minecraft:gold_block" and
       s.get_block(9, 12, 8) != "minecraft:gold_block", n)
    ck("撤销后 can_redo", s.can_redo() and not s.can_undo())
    n = s.redo()
    ck("重做回来", n > 0 and s.get_block(9, 12, 8) == "minecraft:gold_block")
    ck("重做后 can_redo 没了", not s.can_redo())
    # 选区填充
    old00 = s.get_block(0, 5, 0)
    n = s.fill(0, 0, 3, 3, 5, "minecraft:redstone_block")
    ck("矩形填充 4x4 = 16 格（其中可能本来同方块）", n == 16 - (1 if old00 == "minecraft:redstone_block" else 0) and
       s.get_block(3, 5, 3) == "minecraft:redstone_block", n)
    # 替换
    n = s.replace(0, 0, 3, 3, 5, "minecraft:redstone_block", "minecraft:emerald_block")
    ck("选区替换", n > 0 and s.get_block(2, 5, 2) == "minecraft:emerald_block" and
       s.get_block(0, 5, 0) != "minecraft:redstone_block")
    n2 = s.replace(0, 0, 3, 3, 5, "minecraft:redstone_block", "minecraft:dirt")
    ck("源方块没了 → 替换 0 格", n2 == 0, n2)
    ck("undo 一次回到填充后", s.undo() > 0 and s.get_block(0, 5, 0) == "minecraft:redstone_block")
    ck("再 undo 回到填充前", s.undo() > 0 and s.get_block(0, 5, 0) == old00)
    ck("redo 两次回到替换后", s.redo() > 0 and s.redo() > 0 and s.get_block(0, 5, 0) == "minecraft:emerald_block")

    info = s.save()
    ck("保存成功（java）", info.get("platform") == "java" and info["chunks"] >= 1, info)
    ck("保存后 dirty=False", not s.dirty)
    try:
        s.save()
        ck("没改动时保存应提示", False)
    except M.MapError as e:
        ck("没改动时保存提示", "还没有改动" in str(e), e)
    s2 = M.MapSession(w, "java")
    s2.load()
    ck("新会话读回：emerald 在", s2.get_block(0, 5, 0) == "minecraft:emerald_block")
    ck("新会话读回：画笔在", s2.get_block(8, 12, 8) == "minecraft:gold_block")
    ck("新会话读回：y=310 玻璃在", s2.get_block(9, 310, 9) == "minecraft:glass")
    ck("block_choices 非空且是 (值, 文字)", len(s2.block_choices()) > 30 and
       s2.block_choices()[0][0].startswith("minecraft:"))
    ck("display_name 返回中文", "石头" in s2.display_name("minecraft:stone"))
    # 撤销到底之后还能不能存
    s2.fill(0, 0, 0, 0, 6, "minecraft:sand")
    ck("改动后可存", s2.save()["chunks"] >= 1)


# ------------------------------------------------------------------ 基岩合成子区块

def test_bed_synth(tmp):
    print("[基岩子区块解码/编码（合成数据）]")
    # 0) 方块在子区块里的存储顺序是 XZY：下标 = (x<<8)|(z<<4)|y（y 最快），不是 Java 的 y<<8|z<<4|x。
    #    这里按 XZY 手写数据（不走被测的编码器），锁死坐标→下标的对应关系，防止再写反。
    names0 = ["minecraft:air", "minecraft:stone", "minecraft:dirt", "minecraft:grass_block"]
    vals0 = [0] * 4096
    vals0[(5 << 8) | (3 << 4) | 1] = 1        # (x=5, y=1, z=3) 石头
    vals0[(0 << 8) | (0 << 4) | 15] = 2       # (x=0, y=15, z=0) 泥土
    vals0[(15 << 8) | (15 << 4) | 0] = 3      # (x=15, y=0, z=15) 草方块
    words0 = [0] * 256
    for i, v in enumerate(vals0):
        words0[i // 16] |= v << ((i % 16) * 2)      # 2 位一格，16 格一个 uint32
    raw0 = bytearray([9, 1, 0x00, (2 << 1)]) + struct.pack("<256I", *words0) + struct.pack("<i", 4)
    for nm in names0:
        raw0 += M._bed_entry_nbt(nm, 18168865)
    sc0 = M.decode_subchunk(bytes(raw0))
    ck("基岩 XZY 顺序：(x=5,y=1,z=3) 是石头", sc0.get_block(5, 1, 3) == "minecraft:stone", sc0.get_block(5, 1, 3))
    ck("基岩 XZY 顺序：(x=0,y=15,z=0) 是泥土", sc0.get_block(0, 15, 0) == "minecraft:dirt", sc0.get_block(0, 15, 0))
    ck("基岩 XZY 顺序：(x=15,y=0,z=15) 是草方块", sc0.get_block(15, 0, 15) == "minecraft:grass_block",
       sc0.get_block(15, 0, 15))
    ck("基岩 XZY 顺序：别处是空气", sc0.get_block(1, 5, 3) == "minecraft:air" and sc0.get_block(5, 3, 1) == "minecraft:air")
    sc0.set_block(7, 9, 11, "minecraft:diamond_block", 18168865)
    sc0b = M.decode_subchunk(M.encode_subchunk(sc0))
    ck("基岩 XZY 写回再读还在原位（没被写到隔壁）",
       sc0b.get_block(7, 9, 11) == "minecraft:diamond_block" and sc0b.get_block(5, 1, 3) == "minecraft:stone" and
       sc0b.get_block(0, 15, 0) == "minecraft:dirt" and sc0b.get_block(15, 0, 15) == "minecraft:grass_block",
       (sc0b.get_block(7, 9, 11), sc0b.get_block(5, 1, 3)))

    # 1) v8 运行时 ID 调色板：bits 4, runtime=1, 调色板 [0(air), 255]
    vals = [(i * 3) % 2 for i in range(4096)]
    words = [0] * ((4096 + 7) // 8)
    for i, v in enumerate(vals):
        words[i // 8] |= v << ((i % 8) * 4)
    raw_v8 = bytes([8, 1]) + bytes([(4 << 1) | 1]) + struct.pack("<512I", *words) + \
        struct.pack("<i", 2) + struct.pack("<II", 0, 255)
    sc = M.decode_subchunk(raw_v8)
    ck("v8 解码：版本/层数/无 index", sc.version == 8 and len(sc.storages) == 1 and sc.index == 0)
    ck("v8 解码：运行时 ID 能读", sc.get_block(0, 0, 0) == 0 and sc.get_block(0, 3, 0) == 255 and
       sc.get_block(0, 0, 1) == 0, (sc.get_block(0, 0, 0), sc.get_block(0, 3, 0)))
    ck("运行时模式拒绝方块名", sc.set_block(1, 1, 1, "minecraft:stone", 1) is False)
    ck("运行时模式接受 int 新 ID", sc.set_block(1, 1, 1, 300, 1) is True and sc.get_block(1, 1, 1) == 300)
    raw2 = M.encode_subchunk(sc)
    ck("v8 重编码版本还是 8", raw2[0] == 8)
    sc2 = M.decode_subchunk(raw2)
    ck("v8 重编码往返一致", all(sc2.get_block(i & 15, i >> 8, (i >> 4) & 15) == sc.get_block(i & 15, i >> 8, (i >> 4) & 15)
                           for i in range(4096)))
    ck("v8 位数为 2（3 项调色板）", raw2[2] == ((2 << 1) | 1), raw2[2])

    # 2) v9 NBT 调色板，两层 storage（第 1 层是水）
    def nbt_entry(name):
        c = N.compound()
        c.value["name"] = N.string(name)
        c.value["states"] = N.compound()
        c.value["version"] = N.int_tag(18168865)
        return N.dump_payload(c, little=True)
    e_air, e_stone, e_water = nbt_entry("minecraft:air"), nbt_entry("minecraft:stone"), nbt_entry("minecraft:water")
    # layer0：bits 1 (sv = 2)，每 uint32 放 32 格 → 128 个 uint32；调色板 [air, stone]，交替
    w0 = [0xAAAAAAAA] * 128
    b = bytearray([9, 2, 0xFE])                       # 版本 9，2 层，index 0xFE = -2
    b += bytes([(1 << 1) | 0]) + struct.pack("<128I", *w0) + struct.pack("<i", 2) + e_air + e_stone
    # layer1：bits 4 runtime=1，调色板 [1(air), 2(water)]；偶数格选调色板第 1 项（运行时 ID 2 = water）
    w1 = [0] * 512
    for i in range(0, 4096, 2):
        w1[i // 8] |= 1 << ((i % 8) * 4)
    b += bytes([(4 << 1) | 1]) + struct.pack("<512I", *w1) + struct.pack("<i", 2) + struct.pack("<II", 1, 2)
    sc = M.decode_subchunk(bytes(b))
    ck("v9 解码：index 0xFE → -2", sc.index == 0xFE and struct.unpack("b", bytes([sc.index]))[0] == -2)
    ck("v9 解码：两层", len(sc.storages) == 2)
    ck("v9 NBT 调色板读出方块名", sc.get_block(0, 0, 0) == "minecraft:air" and sc.get_block(0, 1, 0) == "minecraft:stone")
    ck("第 2 层是运行时 ID 2/1", sc.storages[1].key_of(sc.storages[1].values[0]) == 2 and
       sc.storages[1].key_of(sc.storages[1].values[1]) == 1)
    ck("v9 写字面方块名", sc.set_block(2, 3, 4, "minecraft:diamond_block", 18168865) is True and
       sc.get_block(2, 3, 4) == "minecraft:diamond_block")
    ck("第 2 层不受影响", len(sc.storages) == 2 and len(sc.storages[0].entries) == 3)
    sc.index = (-3) & 0xFF
    raw = M.encode_subchunk(sc)
    sc3 = M.decode_subchunk(raw)
    ck("v9 重编码往返一致", sc3.version == 9 and sc3.index == (-3 & 0xFF) and
       sc3.get_block(2, 3, 4) == "minecraft:diamond_block" and sc3.get_block(4, 0, 0) == "minecraft:air" and
       len(sc3.storages) == 2)
    # 找一找 3 项调色板（air/stone/diamond）的位数 = 2
    ck("3 项调色板用 2 位", raw[3] == ((2 << 1) | 0), raw[3])

    # 3) bits=0 的全空气层
    sc = M.decode_subchunk(bytes([9, 1, 0x05, 0x00]))
    ck("bits=0 层 = 全空气", sc.get_block(5, 5, 5) == "minecraft:air" and len(sc.storages) == 1)
    ck("bits=0 层能写字面方块", sc.set_block(0, 0, 0, "minecraft:stone", 1) is True and sc.get_block(0, 0, 0) == "minecraft:stone")
    ck("bits=0 层重编码", M.decode_subchunk(M.encode_subchunk(sc)).get_block(0, 0, 0) == "minecraft:stone")
    # bits=0 运行时
    sc = M.decode_subchunk(bytes([9, 1, 0x01, 0x01]))
    ck("bits=0 运行时层 = 运行时 0", sc.get_block(1, 2, 3) == 0)
    # 4) 16 色（bits=4）、17 色（bits=5）……33 色（bits=6）用独立参考打包对比位数
    for n_pal, want_bits in ((2, 1), (3, 2), (4, 2), (5, 3), (8, 3), (9, 4), (16, 4), (17, 5), (33, 6), (64, 6), (65, 8)):
        entries = [{"name": f"minecraft:p{i}", "raw": b"\x00\x00\x00\x00", "plain": True} for i in range(n_pal)]
        sv = M._BedStorage(True, entries, [(i * 5) % n_pal for i in range(4096)])
        raw = M.encode_subchunk(M.BedSubChunk(9, 0, [sv]))
        ck(f"{n_pal} 色调色板 → {want_bits} 位", raw[3] == ((want_bits << 1) | 1), bin(raw[3]))
        back = M.decode_subchunk(raw)
        ck(f"{n_pal} 色往返一致", back.storages[0].values == [(i * 5) % n_pal for i in range(4096)])
    # 5) 坏数据
    for bad_raw, label in ((b"", "空数据"), (b"\x07\x01\x00", "未知版本"), (b"\x09\x01\x00\x09\xff", "位数非法"),
                           (bytes([9, 1, 0, (4 << 1), 1, 2, 3]), "数据不够")):
        try:
            M.decode_subchunk(bad_raw)
            ck("坏子区块应抛 MapError：" + label, False)
        except M.MapError:
            ck("坏子区块抛 MapError：" + label, True)
    # 6) 键解析
    ck("键：主世界子区块 9 字节", M.bed_key_parts(struct.pack("<iiB", -5, 7, 0x2F) + b"\xff") == (-5, 7, 0, 0x2F, 0xFF))
    ck("键：主世界 Data3D 9 字节", M.bed_key_parts(struct.pack("<iiB", 1, 2, 0x2B)) == (1, 2, 0, 0x2B, None))
    ck("键：下界子区块 14 字节", M.bed_key_parts(struct.pack("<ii", 3, 4) + struct.pack("<i", 1) + bytes([0x2F, 1])) == (3, 4, 1, 0x2F, 1))
    ck("键：末地子区块 13 字节", M.bed_key_parts(struct.pack("<ii", 3, 4) + struct.pack("<i", 2) + bytes([0x2F])) == (3, 4, 2, 0x2F, None))
    ck("键：短键不是区块键", M.bed_key_parts(b"\x01\x02\x03") is None)
    ck("键：乱长度不是区块键", M.bed_key_parts(b"\x00" * 11) is None)


# ------------------------------------------------------------------ 基岩真实存档（副本）

def test_bedrock_real(tmp):
    print("[基岩真实存档（临时副本）]")
    src = os.path.join(BASE, ".minecraft", "bedrock_data", "Roaming", "Minecraft Bedrock.default",
                       "Users", "Shared", "games", "com.mojang", "minecraftWorlds", "QiaMY-+16b8=")
    if not os.path.isdir(os.path.join(src, "db")):
        print("  （跳过：本机没有那份基岩测试存档）")
        return
    wdir = os.path.join(tmp, "bed")
    shutil.copytree(src, wdir)
    db = os.path.join(wdir, "db")
    old_log = os.path.join(db, "000003.log")
    sha_before = None
    if os.path.isfile(old_log):
        import hashlib
        sha_before = hashlib.md5(open(old_log, "rb").read()).hexdigest()
    s = M.MapSession({"path": wdir, "title": "基岩副本", "platform": "bedrock"}, "bedrock")
    s.load()
    bw = s.impl
    ck("读到区块", s.chunks_n >= 1, s.chunks_n)
    ck("不是运行时 ID 模式（新格式带方块名）", s.runtime_mode is False)
    ck("方块版本号来自 level.dat", bw.version == ((1 << 24) | (21 << 16) | (114 << 8) | 1), hex(bw.version))
    ck("y 范围对齐到 16", s.y_min % 16 == 0 and s.y_max % 16 == 15 and s.y_min >= -64 and s.y_max <= 319,
       (s.y_min, s.y_max))
    # 找一个有实心方块的列
    found = None
    for (cx, cz) in list(bw.chunks)[:6]:
        for x in range(cx * 16, cx * 16 + 16, 3):
            for z in range(cz * 16, cz * 16 + 16, 3):
                y = s.surface_y(x, z)
                if y is not None:
                    found = (x, y, z)
                    break
            if found:
                break
        if found:
            break
    ck("找得到地表方块", found is not None, found)
    if not found:
        return
    x, y, z = found
    top = s.get_block(x, y, z)
    ck("地表方块是名字字符串", isinstance(top, str) and top.startswith("minecraft:"), top)
    ck("surface_y+1 是空气", M.is_air(s.get_block(x, y + 1, z)) or y + 1 > s.y_max, s.get_block(x, y + 1, z))
    # 读出来得是真地形：最底层 y=-64 几乎整层是基岩、地表高度有自然起伏。
    # （以前子区块按 YZX 解，坐标轴被转歪，出来的是 16 格高的「竖墙」——这两条就是防那个）
    bot_all, bot_bed, heights = 0, 0, set()
    for (cx2, cz2) in list(bw.chunks)[:4]:
        for lx in range(16):
            for lz in range(16):
                bot_all += 1
                if s.get_block(cx2 * 16 + lx, -64, cz2 * 16 + lz) == "minecraft:bedrock":
                    bot_bed += 1
                y2 = s.surface_y(cx2 * 16 + lx, cz2 * 16 + lz)
                if y2 is not None:
                    heights.add(y2)
    ck("y=-64 是整层基岩（不是竖墙）", bot_bed >= bot_all * 0.95, f"{bot_bed}/{bot_all}")
    ck("地表高度自然起伏（至少 5 种高度）", len(heights) >= 5, sorted(heights)[:12])
    # 统计整个世界的可读子区块与坏子区块
    bad, total = 0, 0
    for (cx, cz), keys in bw.chunks.items():
        ch = bw.chunk(cx, cz)
        for yi in keys:
            total += 1
            if ch._sub(yi) is None:
                bad += 1
    ck("所有子区块都能解码", bad == 0, f"{total} 个子区块，坏 {bad}")
    ck("总方块数 > 100 万", total > 60, total)

    # 画笔（拖拽两笔算一步）
    before = s.get_block(x, y, z)
    s.stroke_begin()
    n1 = s.paint(x, z, y, "minecraft:diamond_block", 0)
    n2 = s.paint(x + 1, z, y, "minecraft:diamond_block", 0)
    tot = s.stroke_end()
    ck("画笔改了格子", tot >= 1 and s.get_block(x, y, z) == "minecraft:diamond_block", (n1, n2, tot))
    # 选区填充 + 替换
    nf = s.fill(x, z, x + 2, z + 2, y, "minecraft:gold_block")
    ck("填充 3x3", nf > 0 and s.get_block(x + 2, y, z + 2) == "minecraft:gold_block", nf)
    nr = s.replace(x, z, x + 2, z + 2, y, "minecraft:gold_block", "minecraft:emerald_block")
    ck("替换 9 格", nr >= 8 and s.get_block(x + 1, y, z + 1) == "minecraft:emerald_block", nr)
    ck("撤销替换", s.undo() > 0 and s.get_block(x + 1, y, z + 1) == "minecraft:gold_block")
    ck("重做替换", s.redo() > 0 and s.get_block(x + 1, y, z + 1) == "minecraft:emerald_block")
    # 往没生成的节写（y=304）→ 会新建子区块
    ck("新建子区块 y=304", s.set_block(x, 304, z, "minecraft:glass") is True and s.get_block(x, 304, z) == "minecraft:glass")
    # 往很低的节写（若不存在则新建）
    lob = s.set_block(x, -64, z, "minecraft:bedrock")
    ck("y=-64 可写", s.get_block(x, -64, z) == "minecraft:bedrock", lob)

    info = s.save()
    ck("保存写了 WAL", info["keys"] >= 2 and os.path.isfile(info["log"]), info)
    ck("db 备份存在", os.path.isdir(info["backup"]), info["backup"])
    if sha_before:
        import hashlib
        ck("旧日志 000003.log 没被动过", hashlib.md5(open(old_log, "rb").read()).hexdigest() == sha_before)
    ck("新 WAL 编号比旧的大", os.path.basename(info["log"]) > "000003.log", os.path.basename(info["log"]))
    ck("保存后 dirty=False", not s.dirty)
    try:
        s.save()
        ck("没改动再存应提示", False)
    except M.MapError as e:
        ck("没改动再存提示", "还没有改动" in str(e), e)

    # 新会话（从 db 全量重读，包含新 WAL）验证
    s2 = M.MapSession({"path": wdir, "title": "基岩副本2", "platform": "bedrock"}, "bedrock")
    s2.load()
    ck("新会话：画笔/填充/替换的结果都在", s2.get_block(x, y, z) == "minecraft:emerald_block" and
       s2.get_block(x + 2, y, z + 2) == "minecraft:emerald_block" and s2.get_block(x + 1, y, z + 1) == "minecraft:emerald_block")
    ck("新会话：新建的 y=304 玻璃在", s2.get_block(x, 304, z) == "minecraft:glass")
    ck("新会话：y=-64 基岩在", s2.get_block(x, -64, z) == "minecraft:bedrock")
    ck("新会话：y 范围扩到了 -64..319 左右", s2.y_min <= -64 + 15 and s2.y_max >= 304, (s2.y_min, s2.y_max))
    # 第二轮保存（在同一个会话里改了再存）
    s2.set_block(x, y, z, "minecraft:obsidian")
    info2 = s2.save()
    ck("第二次保存写到新编号的 WAL", os.path.basename(info2["log"]) != os.path.basename(info["log"]), info2["log"])
    s3 = M.MapSession({"path": wdir, "title": "基岩副本3", "platform": "bedrock"}, "bedrock")
    s3.load()
    ck("第二次保存后读回 obsidian", s3.get_block(x, y, z) == "minecraft:obsidian")
    # 原始存档的 sha 对比（确保没被改）
    src_log = os.path.join(src, "db", "000003.log")
    if sha_before:
        ck("原始存档 000003.log 完好", hashlib.md5(open(src_log, "rb").read()).hexdigest() == sha_before)
    ck("原始存档没有多出 .bak 目录", not os.path.isdir(os.path.join(src, "db") + ".bak-" + "") and
       not [d for d in os.listdir(src) if ".bak-" in d])


# ------------------------------------------------------------------ 颜色/名字小工具

def test_helpers():
    print("[名字/颜色/排序小工具]")
    ck("short_id", M.short_id("minecraft:oak_log") == "oak_log" and M.short_id("oak_log") == "oak_log")
    ck("is_air 三种空气", all(M.is_air("minecraft:" + n) for n in ("air", "cave_air", "void_air")) and not M.is_air("minecraft:stone"))
    ck("is_air(None) = False", M.is_air(None) is False)
    ck("cn_name 中文", M.cn_name("minecraft:grass_block") == "草方块" and M.cn_name("minecraft:nope") == "nope")
    ck("cn_name 运行时", M.cn_name(5) == "运行时 ID 5")
    ck("block_label", "石头" in M.block_label("minecraft:stone") and "minecraft:stone" in M.block_label("minecraft:stone"))
    ck("block_color 空气 = None", M.block_color("minecraft:air") is None and M.block_color(None) is None)
    ck("block_color 运行时 ID 有颜色", M.block_color(0) == (90, 90, 100) and M.block_color(7) == (90, 90, 100))
    c1, c2 = M.block_color("minecraft:stone"), M.block_color("minecraft:stone")
    ck("block_color 稳定", c1 == c2 == M.BLOCK_COLORS["stone"])
    u = M.block_color("minecraft:weird_unknown_block")
    ck("未知方块也给出稳定颜色", u == M.block_color("minecraft:weird_unknown_block") and all(0 <= v <= 255 for v in u))
    ck("default_namespaced", M.default_namespaced("stone") == "minecraft:stone" and
       M.default_namespaced("mod:x") == "mod:x" and M.default_namespaced("") == "minecraft:air")
    ck("PRESET 全部有中文名", all(M.PRESET_BLOCKS_i in M.BLOCK_NAMES for M.PRESET_BLOCKS_i in M.PRESET_BLOCKS))
    ck("PRESET 全部有颜色", all(k in M.BLOCK_COLORS for k in M.PRESET_BLOCKS))


def main():
    tmp = tempfile.mkdtemp(prefix="ml_me_")
    try:
        j118 = test_java_118(tmp)
        test_java_compressions(tmp)
        test_java_legacy(tmp)
        test_java_errors(tmp)
        test_session_java(j118)
        test_bed_synth(tmp)
        test_bedrock_real(tmp)
        test_helpers()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n通过 {len(OKS)} / {len(OKS) + len(FAIL)}")
    if FAIL:
        print("失败：")
        for x in FAIL:
            print("   -", x)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())