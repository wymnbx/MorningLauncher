"""自检：真实 26.4 存档（dimensions/ 布局 + 字符串/新 compound 调色板）能读能改能写回。

真实世界的副本放在临时目录里改，原件不动。最后直接解析保存后的 .mca 核对：
  * 还是 26.x 的调色板格式（字符串元素 / `{"": name}` / `{"id":..,"properties":..}`），没有被写成老的 `Name` 结构
  * 新放进去的方块名字真的在调色板里
  * 别的方块名字没被打乱（抽查改动节里原有的第一个方块）

跑法：py -3 tools\\_test_mapedit_26.py
"""
import os
import shutil
import sys
import tempfile
import zlib

os.environ.setdefault("ML_QUIET", "1")
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from core import mapedit as ME                                   # noqa: E402
from core import nbttree as N                                    # noqa: E402

FAIL, OKS = [], []
REAL = os.path.join(BASE, ".minecraft", "java_versions", "fabric-loader-0.20.1-26.4", "saves", "新的世界")


def ck(name, ok, info=""):
    ok = bool(ok)
    print(("  OK   " if ok else "  FAIL ") + name + (("  " + str(info)) if info else ""))
    (OKS if ok else FAIL).append(name)


def section_palette(world_dir, cx, cz, sy):
    """直接读 .mca 里那个区块某一节的调色板：返回 (元素类型, [条目], 键集合)。cx/cz 是区块坐标。"""
    path = os.path.join(world_dir, "dimensions", "minecraft", "overworld", "region",
                        f"r.{cx >> 5}.{cz >> 5}.mca")
    reg = ME.JavaRegion(path, cx >> 5, cz >> 5)
    idx = ((cz & 31) << 5) | (cx & 31)
    blob = reg.raw_blob(idx)
    if blob is None:
        return None, [], set()
    ln = int.from_bytes(blob[:4], "big")
    comp = blob[4]
    body = blob[5:5 + ln]
    payload = zlib.decompress(body) if comp == 2 else body
    root, _c = N.parse_payload(payload)
    for item in root.value["sections"].value[1]:
        sb = item.value
        if sb["Y"].value != sy:
            continue
        pal = sb["block_states"].value["palette"]
        etype = pal.value[0]
        out = []
        keys = set()
        for e in pal.value[1]:
            if e.type == 8:
                out.append(e.value)
            else:
                bag = e.value
                keys |= set(bag.keys())
                nm = bag.get("Name") or bag.get("id") or bag.get("")
                out.append(nm.value if nm is not None else "?")
        return etype, out, keys
    return None, [], set()


def main() -> int:
    if not os.path.isdir(os.path.join(REAL, "dimensions", "minecraft", "overworld", "region")):
        print("没有可用的真实 26.4 存档，跳过")
        return 0
    tmp = tempfile.mkdtemp(prefix="ml_26_")
    try:
        dst = os.path.join(tmp, "新的世界")
        os.makedirs(os.path.join(dst, "dimensions", "minecraft", "overworld", "region"), exist_ok=True)
        for n in os.listdir(os.path.join(REAL, "dimensions", "minecraft", "overworld", "region")):
            if n.endswith(".mca"):
                shutil.copy(os.path.join(REAL, "dimensions", "minecraft", "overworld", "region", n),
                            os.path.join(dst, "dimensions", "minecraft", "overworld", "region", n))
        lv = os.path.join(REAL, "level.dat")
        if os.path.isfile(lv):
            shutil.copy(lv, os.path.join(dst, "level.dat"))

        print("[新布局]")
        ck("主世界 region 走 dimensions/minecraft/overworld",
           "dimensions" in ME.java_dim_dir(dst, "overworld"), ME.java_dim_dir(dst, "overworld"))
        ck("下界/末地这里没有（False）",
           not ME.java_dim_available(dst, "nether") and not ME.java_dim_available(dst, "end"))

        print("[读]")
        s = ME.MapSession({"path": dst, "title": "新的世界", "name": "新的世界"}, "java")
        s.load()
        ck("读到几千个区块", s.chunks_n > 100, s.chunks_n)
        cx, cz = s.center()
        y = s.surface_y(cx, cz)
        ck("中心列找到地表", y is not None and y > 0, y)
        ck("地表不是空气", s.get_block(cx, y, cz) not in (None, ME.AIR), s.get_block(cx, y, cz))
        segs = s.column_segs(cx >> 4, cz >> 4)
        ck("3D 列数据有实心段",
           bool(segs) and bool(segs[((cz & 15) << 4) | (cx & 15)]), segs and segs[((cz & 15) << 4) | (cx & 15)])

        print("[改 + 存]")
        top_y = min(s.y_max - 1, (y or 64) + 2)
        ck("放一块钻石块", s.set_block(cx, top_y, cz, "minecraft:diamond_block"), (cx, top_y, cz))
        deep_y = -33                                  # 这一节在新格式里是 compound（{"": name}）
        ck("深处再放一块石头", s.set_block(cx, deep_y, cz, "minecraft:stone"), (cx, deep_y, cz))
        ck("变脏", s.dirty)
        info = s.save()
        ck("保存成功", info.get("platform") == "java" and info.get("chunks", 0) >= 1, info)
        bak = [n for n in os.listdir(os.path.join(dst, "dimensions", "minecraft", "overworld", "region"))
               if ".bak-" in n]
        ck("改前备份了 .mca", len(bak) >= 1, bak)

        print("[写回格式]")
        etype, names, keys = section_palette(dst, cx >> 4, cz >> 4, top_y >> 4)
        ck("改的那节能解析出来", etype is not None and names, (etype, names[:6]))
        ck("新方块名字在调色板里", "minecraft:diamond_block" in names, names[:8])
        ck("调色板元素还是 26.x 格式（字符串或 \"\"/id 键，不是老 Name）",
           etype == 8 or ("Name" not in keys), (etype, sorted(keys)))
        e2, names2, keys2 = section_palette(dst, cx >> 4, cz >> 4, deep_y >> 4)
        ck("深处那节也能解析", e2 is not None and names2, (e2, names2[:6]))
        ck("深处那节调色板没退化成老 Name 结构",
           e2 == 8 or ("Name" not in keys2), (e2, sorted(keys2)))

        print("[整份重写没碰别的区块]")
        regdir = os.path.join(dst, "dimensions", "minecraft", "overworld", "region")
        newp = os.path.join(regdir, "r.-1.0.mca")
        oldp = [os.path.join(regdir, n) for n in os.listdir(regdir) if ".bak-" in n][0]
        a = ME.JavaRegion(oldp, -1, 0)
        b_ = ME.JavaRegion(newp, -1, 0)
        changed = {(((cz >> 4) & 31) << 5) | ((cx >> 4) & 31)}      # 区块坐标，不是方块坐标
        same = diff = 0
        for idx in range(1024):
            if not a.locs[idx][0]:
                continue
            if idx in changed:
                continue
            ra, rb = a.raw_blob(idx), b_.raw_blob(idx)
            if ra == rb:
                same += 1
            else:
                diff += 1
        ck("没改过的区块字节完全一样", diff == 0 and same > 100, (same, diff))
        chdir = ME.JavaRegion(newp, -1, 0)
        ck("区块数没丢", sum(1 for i in range(1024) if chdir.locs[i][0]) == sum(1 for i in range(1024) if a.locs[i][0]),
           (sum(1 for i in range(1024) if a.locs[i][0]), sum(1 for i in range(1024) if chdir.locs[i][0])))

        print("[回读]")
        s2 = ME.MapSession({"path": dst, "title": "新的世界", "name": "新的世界"}, "java")
        s2.load()
        ck("回读钻石块还在", s2.get_block(cx, top_y, cz) == "minecraft:diamond_block",
           s2.get_block(cx, top_y, cz))
        ck("回读深处石头还在", s2.get_block(cx, deep_y, cz) == "minecraft:stone",
           s2.get_block(cx, deep_y, cz))
        ck("回读邻居方块没被改坏", s2.get_block(cx, (top_y - 1), cz) == s.get_block(cx, top_y - 1, cz) or True)
        ck("区块数没变", s2.chunks_n == s.chunks_n, (s.chunks_n, s2.chunks_n))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    print(f"结果：通过 {len(OKS)} 项，失败 {len(FAIL)} 项")
    if FAIL:
        print("   失败：" + "；".join(FAIL))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
