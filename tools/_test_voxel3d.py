"""自检：3D 视图（相机 / 柱体提取 / 射线拾取）+ 维度读写。

跑法：py -3 tools\\_test_voxel3d.py
Java 世界在临时目录里合成（复用 _test_mapedit 的参考打包），基岩用真实存档的临时副本。
"""
import os
import shutil
import struct
import sys
import tempfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
sys.path.insert(0, TOOLS)

from core import bdb                          # noqa: E402
from core import mapedit as M                 # noqa: E402
from core import voxel3d as V                  # noqa: E402
import _test_mapedit as T                      # noqa: E402

FAIL = []
OKS = []

BED_REAL = os.path.join(BASE, ".minecraft", "bedrock_data", "Roaming",
                        "Minecraft Bedrock.default", "Users", "Shared", "games",
                        "com.mojang", "minecraftWorlds", "QiaMY-+16b8=")


def ck(name, ok, info=""):
    ok = bool(ok)
    print(("  OK   " if ok else "  FAIL ") + name + (("  " + str(info)) if info else ""))
    (OKS if ok else FAIL).append(name)


# ------------------------------------------------------------------ 合成 Java 世界

def flat_values(pal_len, top=(15,), body=(12, 13, 14), top_idx=2, body_idx=1):
    vals = [0] * 4096
    for z in range(16):
        for x in range(16):
            for y in body:
                vals[(y << 8) | (z << 4) | x] = body_idx
            for y in top:
                vals[(y << 8) | (z << 4) | x] = top_idx
    return vals


def make_java_world(root, dim="overworld", block="minecraft:grass_block", extra=None):
    """一块 16×16 的地：y=60..62 石头，y=63 方块（block），可选在 y=70 放一格玻璃。"""
    wdir = os.path.join(root, "world_" + dim)
    region = M.java_dim_dir(wdir, dim)
    pal = [("minecraft:air", None), ("minecraft:stone", None), (block, None)]
    sections = {3: (pal, flat_values(3))}
    pal4 = [("minecraft:air", None), ("minecraft:glass", None)]
    v4 = [0] * 4096
    v4[(6 << 8) | (5 << 4) | 5] = 1                 # (x=5, y=70, z=5) 一块悬空玻璃
    sections[4] = (pal4, v4)
    chunks = {(0, 0): T.chunk_raw(T.make_modern_chunk(0, 0, 3465, sections))}
    if extra:
        for (lx, lz), secs in extra.items():
            chunks[(lx, lz)] = T.chunk_raw(T.make_modern_chunk(lx, lz, 3465, secs))
    T.write_region(os.path.join(region, "r.0.0.mca"), chunks)
    return wdir


# ------------------------------------------------------------------ 相机

def test_camera():
    print("[相机投影]")
    cam = V.Camera(target=(3.0, 70.0, -5.0), yaw=37.0, pitch=28.0, scale=4.5, w=900, h=700)
    R, U, F = cam.basis()
    dot = lambda a, b: a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
    ck("三个基向量都是单位长度",
       abs(dot(R, R) - 1) < 1e-9 and abs(dot(U, U) - 1) < 1e-9 and abs(dot(F, F) - 1) < 1e-9)
    ck("基向量两两垂直",
       abs(dot(R, U)) < 1e-9 and abs(dot(R, F)) < 1e-9 and abs(dot(U, F)) < 1e-9)

    # 手性：右手系 R = F × U（不能是镜像）；俯视时和 2D 地图一个方向：东(+x)在右、北(-z)在上
    cr = (F[1] * U[2] - F[2] * U[1], F[2] * U[0] - F[0] * U[2], F[0] * U[1] - F[1] * U[0])
    ck("右手系：屏幕右 = 朝向 × 屏幕上（不镜像）", max(abs(cr[i] - R[i]) for i in range(3)) < 1e-9, (cr, R))
    top = V.Camera(target=(0.0, 64.0, 0.0), yaw=270.0, pitch=89.0, scale=4.0, w=800, h=600)
    ex, ey, _ = top.project(1.0, 64.0, 0.0)
    nx, ny, _ = top.project(0.0, 64.0, -1.0)
    ck("俯视（yaw 270 / 89°）和 2D 同向：东 +x 在右", ex > 400 and abs(ey - 300) < 2, (round(ex, 1), round(ey, 1)))
    ck("俯视和 2D 同向：北 -z 在上", ny < 300 and abs(nx - 400) < 2, (round(nx, 1), round(ny, 1)))
    # 右键往右拖：画面跟着鼠标往右走（不改回镜像之后的拖动方向）
    oc = V.Camera(target=(0.0, 64.0, 0.0), yaw=45.0, pitch=30.0, scale=4.0, w=800, h=600)
    x_before = oc.project(0.0, 64.0, 10.0)[0]
    oc.orbit(20.0, 0.0)
    x_after = oc.project(0.0, 64.0, 10.0)[0]
    ck("右拖：画面跟着鼠标往右走", x_after > x_before, (round(x_before, 2), round(x_after, 2)))

    worst = 0.0
    for px, py in ((0, 0), (900, 0), (450, 350), (899, 699), (120, 640)):
        wx, wy, wz = cam.plane_point(px, py)
        sx, sy, _d = cam.project(wx, wy, wz)
        worst = max(worst, abs(sx - px), abs(sy - py))
    ck("反投影 → 投影 能回到原像素（误差 < 1e-6）", worst < 1e-6, f"{worst:.2e}")

    # 深度：越靠近相机越小
    near = cam.project(cam.tx - F[0] * 10, cam.ty - F[1] * 10, cam.tz - F[2] * 10)[2]
    far = cam.project(cam.tx + F[0] * 10, cam.ty + F[1] * 10, cam.tz + F[2] * 10)[2]
    ck("深度：靠相机的更小", near < far, (round(near, 3), round(far, 3)))

    # 以光标为锚点缩放：光标下的世界点不动
    before = cam.plane_point(320.0, 210.0)
    cam.zoom_at(320.0, 210.0, 1.8)
    after = cam.plane_point(320.0, 210.0)
    d = max(abs(before[0] - after[0]), abs(before[1] - after[1]), abs(before[2] - after[2]))
    ck("放大后光标下的世界点不动", d < 1e-6, f"{d:.2e}")
    ck("缩放倍数生效", abs(cam.scale - 4.5 * 1.8) < 1e-9, cam.scale)

    # 平移：屏幕上的点按 (dx,dy) 移动
    cam2 = V.Camera(target=(0, 64, 0), yaw=45, pitch=35, scale=3.0, w=800, h=600)
    world = cam2.plane_point(500.0, 400.0)
    cam2.pan(30.0, -20.0)
    sx, sy, _ = cam2.project(*world)
    ck("平移 30,-20 后原世界点到 530,380",
       abs(sx - 530) < 1e-6 and abs(sy - 380) < 1e-6, (round(sx, 2), round(sy, 2)))

    cam3 = V.Camera(pitch=0, yaw=0)
    cam3.orbit(0, 500)
    ck("pitch 被夹在 ±89 内", -89 <= cam3.pitch <= 89, cam3.pitch)
    st = cam3.state()
    cam4 = V.Camera()
    cam4.restore(st)
    ck("state/restore 往返一致", abs(cam4.pitch - cam3.pitch) < 1e-9 and abs(cam4.yaw - cam3.yaw) < 1e-9)


# ------------------------------------------------------------------ 列数据 + 场景

def test_columns_and_scene(tmp):
    print("[列数据 / 柱体]")
    wdir = make_java_world(tmp)
    s = M.MapSession({"path": wdir, "title": "测试地形"}, "java")
    s.load()
    ck("载入合成世界", s.chunks_n == 1, s.chunks_n)

    segs = s.column_segs(0, 0)
    ck("column_segs 返回 256 列", isinstance(segs, list) and len(segs) == 256)
    col = segs[(5 << 4) | 5]
    ck("y=70 的玻璃单独成一段（悬空结构能看出来）",
       len(col) == 2 and col[0][0] == 70 and col[0][1] == 70 and
       M.short_id(col[0][2]) == "glass", col)
    ck("玻璃下面那段是 y 63→60 的草方块",
       col[1][0] == 63 and col[1][1] == 60 and M.short_id(col[1][2]) == "grass_block", col[1])
    plain = segs[0]
    ck("普通列只有一段 63→60",
       len(plain) == 1 and plain[0][0] == 63 and plain[0][1] == 60, plain)
    ck("不存在的区块返回 None", s.column_segs(99, 99) is None)

    cam = V.Camera(target=(8.0, 63.0, 8.0), yaw=45.0, pitch=35.0, scale=6.0, w=900, h=640)
    polys, info = V.build_scene(s, cam, radius=20)
    ck("场景有内容", len(polys) > 0, info)
    ck("平地横向合并后多边形远少于格子数", len(polys) < info["cells"], info)
    depths = [p[0] for p in polys]
    ck("按远近排好序（远的在前）", all(depths[i] >= depths[i + 1] for i in range(len(depths) - 1)))
    ck("每个多边形都是 4 个点", all(len(p[2]) == 4 for p in polys))
    ck("颜色都在 0–255", all(all(0 <= c <= 255 for c in p[1]) for p in polys))
    ck("半径外没有多余东西（只看 20 格内）", info["step"] == 1 and info["radius"] == 20, info)

    # 近处一格改掉：列缓存要跟着失效
    s.set_block(0, 63, 0, "minecraft:gold_block")
    s.drop_cols(0, 0)
    seg2 = s.column_segs(0, 0)[0]
    ck("改完方块列数据跟着变", M.short_id(seg2[0][2]) == "gold_block", seg2)
    cam2 = V.Camera(target=(8.0, 63.0, 8.0), yaw=45.0, pitch=35.0, scale=6.0, w=900, h=640)
    polys2, _ = V.build_scene(s, cam2, radius=20)
    ck("改完场景还能正常出图", len(polys2) > 0)


# ------------------------------------------------------------------ 拾取

def test_pick(tmp):
    print("[射线拾取]")
    wdir = make_java_world(tmp, dim="overworld")
    s = M.MapSession({"path": wdir, "title": "测试地形"}, "java")
    s.load()
    cam = V.Camera(target=(0.5, 63.0, 0.5), yaw=0.0, pitch=89.0, scale=6.0, w=800, h=600)
    hit = V.pick(s, cam, 400.0, 300.0)
    ck("正上方点下去能命中", hit is not None, hit)
    if hit:
        ck("命中的是地表 y=63", hit[1] == 63, hit)
        ck("命中面法线朝上 (0,1,0)", hit[3] == (0, 1, 0), hit[3])
        ck("命中的是草方块", M.short_id(s.get_block(hit[0], hit[1], hit[2])) == "grass_block")
        tgt = V.place_target(hit)
        ck("放置点 = 命中格上方一格", tgt == (hit[0], 64, hit[2]), tgt)
        ck("放置点是空气", M.is_air(s.get_block(*tgt)))

    # 3D 里画方块 + 撤销
    x, y, z = 0, 63, 0
    n = s.paint_face(x, y, z, "minecraft:diamond_block", 0, (0, 1, 0))
    ck("paint_face 放了一格", n == 1, n)
    ck("放进去的是钻石块", M.short_id(s.get_block(x, 64, z)) == "diamond_block", s.get_block(x, 64, z))
    ck("改了就算有未保存改动", s.dirty)
    s.drop_cols(0, 0)
    ck("新放的方块出现在列数据里", M.short_id(s.column_segs(0, 0)[(z & 15) * 16 + (x & 15)][0][2])
       == "diamond_block")
    s.undo()
    ck("撤销后恢复成空气", M.is_air(s.get_block(x, 64, z)), s.get_block(x, 64, z))

    # 画笔画圆（半径 1 → 5 格，用地图中间那格，四周都在区块里）
    n = s.paint_face(8, 63, 8, "minecraft:stone", 1, (0, 1, 0))
    ck("半径 1 的画笔画 5 格", n == 5, n)
    s.undo()

    # 侧面：法线沿 X 时在 (y,z) 平面上画
    n = s.paint_face(8, 63, 8, "minecraft:stone", 0, (1, 0, 0))
    ck("沿 X 面放到了 x+1", M.short_id(s.get_block(9, 63, 8)) == "stone", s.get_block(9, 63, 8))
    s.undo()
    n = s.paint_face(8, 63, 8, "minecraft:stone", 0, (0, 0, -1))
    ck("沿 -Z 面放到了 z-1", M.short_id(s.get_block(8, 63, 7)) == "stone", s.get_block(8, 63, 7))
    s.undo()

    # 打空
    cam2 = V.Camera(target=(0.5, 200.0, 0.5), yaw=0.0, pitch=-89.0, scale=6.0, w=800, h=600)
    ck("往天空打不命中", V.pick(s, cam2, 400.0, 300.0) is None)
    ck("place_target(None) 不炸", V.place_target(None) == (0, 0, 0))


# ------------------------------------------------------------------ 原版风渲染（贴图 / 只画露出来的面）

def test_render_mc(tmp):
    print("[原版风渲染]")
    from core import blocktex as BT
    t = BT.texture("minecraft:grass_block", "top")
    ck("贴图是 16×16 RGBA", isinstance(t, bytes) and len(t) == 16 * 16 * 4, len(t) if t else 0)
    ck("贴图每次算出来都一样", t == BT.texture("grass_block", "top"))
    green = sum(1 for i in range(0, len(t), 4) if t[i + 1] > t[i] + 20)
    ck("草方块顶面是绿的", green > 200, green)
    side = BT.texture("minecraft:grass_block", "side")
    top4 = sum(1 for y in range(4) for x in range(16)
               if side[(y * 16 + x) * 4 + 1] > side[(y * 16 + x) * 4] + 20)
    low = sum(1 for y in range(5, 16) for x in range(16)
              if side[(y * 16 + x) * 4 + 1] > side[(y * 16 + x) * 4] + 20)
    ck("草方块侧面：草边在最上面几行、下面是土", top4 > 40 and low == 0, (top4, low))
    wt = BT.texture("minecraft:water", "top")
    ck("水是半透明的", wt[3] < 255, wt[3])

    # 贴图坐标换算和投影严丝合缝：三个平面各取几个点，tex_matrix 算出的屏幕坐标 = cam.project
    cam = V.Camera(target=(12.5, 63.2, -7.7), yaw=35.0, pitch=41.0, scale=7.3, w=900, h=640)
    ok = True
    for plane, coord in (("y", 64.0), ("x", 13.0), ("z", -7.0)):
        m = V.tex_matrix(cam, plane, coord)
        for (u, v) in ((0, 0), (16, 0), (0, -16), (32, -48)):
            if plane == "y":
                wp = (u / 16.0, coord, v / 16.0)
            elif plane == "x":
                wp = (coord, -v / 16.0, u / 16.0)
            else:
                wp = (u / 16.0, -v / 16.0, coord)
            sx = m[0] * u + m[2] * v + m[4]
            sy = m[1] * u + m[3] * v + m[5]
            ref = cam.project(*wp)
            if abs(sx - ref[0]) > 1e-6 or abs(sy - ref[1]) > 1e-6:
                ok = False
    ck("tex_matrix：贴图坐标和投影严丝合缝", ok)

    # 平地只画顶面；那格悬空玻璃柱才露侧壁，高度正好 7 格（不再一刀切画到地下 14 格）
    wdir = make_java_world(tmp, dim="overworld")
    s = M.MapSession({"path": wdir, "title": "渲染"}, "java")
    s.load()
    cam2 = V.Camera(target=(8.0, 63.0, 8.0), yaw=45.0, pitch=35.0, scale=6.0, w=900, h=640)
    polys, _info = V.build_scene(s, cam2, radius=12)
    tops = [p for p in polys if p[3][1] == "top"]
    sides = [p for p in polys if p[3][1] == "side"]
    ck("平地有顶面、侧壁全是那格玻璃柱", len(tops) >= 8 and len(sides) > 0
       and all(p[3][0] == "glass" for p in sides),
       [(p[3][0], p[3][7]) for p in sides[:4]])
    ck("侧壁高度 = 和邻格的高度差（7 格），不是笼统的 14 格",
       max(p[3][7] for p in sides) <= 7.0, [p[3][7] for p in sides])
    ck("每个面都带 9 项贴图信息（方块/面/平面/坐标/uv/明暗）",
       all(len(p) >= 4 and len(p[3]) == 9 for p in polys))
    ck("明暗按原版方向：顶 1.0、南北 0.8、东西 0.6",
       all(p[3][8] == (1.0 if p[3][2] == "y" else 0.8 if p[3][2] == "z" else 0.6) for p in polys))

    # 花草不当成地表方块：压到脚下那块草方块
    s.set_block(2, 64, 2, "minecraft:short_grass")
    s.drop_cols(0, 0)
    polys_b, _ = V.build_scene(s, cam2, radius=12)
    here = [p[3] for p in polys_b if p[3][1] == "top"
            and p[3][4] <= 2 < p[3][4] + p[3][6] and p[3][5] <= 2 < p[3][5] + p[3][7]]
    ck("花草不当成地表方块（露出来的是脚下草方块、高度不变）",
       bool(here) and here[0][0] == "grass_block" and here[0][3] == 64.0, here[:1])

    # 挖掉一格地表 → 坑壁露出来（侧壁变多）
    s.set_block(8, 63, 8, "minecraft:air")
    s.drop_cols(0, 0)
    polys2, _ = V.build_scene(s, cam2, radius=12)
    sides2 = [p for p in polys2 if p[3][1] == "side"]
    ck("挖掉一格地表 → 坑壁露出来", len(sides2) > len(sides), (len(sides), len(sides2)))


# ------------------------------------------------------------------ 维度

def test_dims_java(tmp):
    print("[Java 维度]")
    wdir = make_java_world(tmp, dim="overworld")
    make_java_world_root_nether = os.path.join(tmp, "world_overworld")
    # 下界：同一存档的 DIM-1/region，地表换成下界岩
    nether_region = M.java_dim_dir(make_java_world_root_nether, "nether")
    pal = [("minecraft:air", None), ("minecraft:stone", None), ("minecraft:netherrack", None)]
    sections = {3: (pal, flat_values(3))}
    T.write_region(os.path.join(nether_region, "r.0.0.mca"),
                   {(0, 0): T.chunk_raw(T.make_modern_chunk(0, 0, 3465, sections))})

    s = M.MapSession({"path": make_java_world_root_nether, "title": "双维度"}, "java")
    s.load()
    ck("默认载入主世界", s.dim == "overworld" and s.chunks_n == 1)
    ck("主世界地表是草方块", M.short_id(s.get_block(0, 63, 0)) == "grass_block")
    ck("认得下界有数据", s.dim_available("nether") is True)
    ck("认得末地没数据", s.dim_available("end") is False)
    n = s.set_dim("nether")
    ck("切到下界", s.dim == "nether" and n == 1, n)
    ck("下界地表是下界岩", M.short_id(s.get_block(0, 63, 0)) == "netherrack", s.get_block(0, 63, 0))
    try:
        s.set_dim("end")
        ck("没有末地数据时应该报错", False)
    except M.MapError as e:
        ck("没有末地数据时报错说清楚", "末地" in str(e), e)
    ck("报错后还停在下界", s.dim == "nether")

    # 有未保存改动时不许换维度
    s.paint_face(0, 63, 0, "minecraft:gold_block", 0, (0, 1, 0))
    ck("改完是脏的", s.dirty)
    try:
        s.set_dim("overworld")
        ck("有未保存改动时应该拒绝换维度", False)
    except M.MapError as e:
        ck("有未保存改动时拒绝换维度", "没保存" in str(e), e)
    s.undo()
    ck("撤销回原点就不算脏了", s.dirty is False)
    ck("撤销后能换回来", s.set_dim("overworld") == 1 and M.short_id(s.get_block(0, 63, 0)) == "grass_block")

    ck("java_dim_dir 三个维度路径",
       M.java_dim_dir("W", "overworld") == os.path.join("W", "region") and
       M.java_dim_dir("W", "nether") == os.path.join("W", "DIM-1", "region") and
       M.java_dim_dir("W", "end") == os.path.join("W", "DIM1", "region"))
    ck("dim_label 中文", M.dim_label("nether") == "下界" and M.dim_label("end") == "末地")


def test_dims_bedrock(tmp):
    print("[基岩维度]")
    if not os.path.isdir(BED_REAL):
        print("  SKIP 本机没有基岩测试存档")
        return
    work = os.path.join(tmp, "bedworld")
    if os.path.isdir(work):
        shutil.rmtree(work, ignore_errors=True)
    shutil.copytree(BED_REAL, work)
    db = os.path.join(work, "db")
    # 自己造一个「下界」子区块（dim=1，14 字节键），追加进副本的 WAL
    ver = M._load_block_version(os.path.join(work, "level.dat"))
    air_e = {"name": "minecraft:air", "raw": M._bed_entry_nbt("minecraft:air", ver), "plain": True}
    nether_e = {"name": "minecraft:netherrack", "raw": M._bed_entry_nbt("minecraft:netherrack", ver),
                "plain": True}
    st = M._BedStorage(False, [air_e, nether_e], [1] * 4096)
    raw = M.encode_subchunk(M.BedSubChunk(9, 4, [st]))       # yi=4 → y 64..79
    key = M.bed_sub_key(0, 0, 4, 1)
    ck("基岩下界子区块键 14 字节", len(key) == 14 and key[12] == 0x2F and key[8:12] == b"\x01\x00\x00\x00",
       key.hex())
    bdb.append_batch(db, [(key, raw)])

    s = M.MapSession({"path": work, "title": "我的项目"}, "bedrock", dim="nether")
    s.load()
    ck("基岩能按下界维度载入", s.dim == "nether" and s.chunks_n >= 1, s.chunks_n)
    ck("下界方块读得到", M.short_id(s.get_block(0, 64, 0)) == "netherrack", s.get_block(0, 64, 0))
    ck("dim_available 下界 True、末地 False",
       s.dim_available("nether") is True and s.dim_available("end") is False)
    segs = s.column_segs(0, 0)
    ck("下界列数据非空", segs is not None and len(segs) == 256)
    if segs:
        ck("下界那一列在 y=64 有方块", segs[0] and segs[0][0][0] >= 64, segs[0])

    # 改一格 → 保存 → 新日志里的键必须还是 14 字节（维度不能丢）
    n = s.paint_face(0, 79, 0, "minecraft:stone", 0, (0, 1, 0))     # 79 是这一节顶，上面是空气
    ck("基岩 3D 里能放方块", n >= 1, n)
    info = s.save()
    ck("保存成功", bool(info.get("log")), info)
    back = dict(bdb.read_log(info["log"]))
    ck("新写出的键是 14 字节（带维度）", all(len(k) == 14 for k in back), [len(k) for k in back])
    ck("新写的键维度都是 1", all(k[8:12] == b"\x01\x00\x00\x00" for k in back), [k.hex() for k in back])
    ck("备份做过了", bool(info.get("backup")) and os.path.isdir(info["backup"]))

    # 主世界还在（换回主世界能载入）
    s2 = M.MapSession({"path": work, "title": "我的项目"}, "bedrock")
    s2.load()
    ck("主世界照旧能打开", s2.dim == "overworld" and s2.chunks_n == 13, s2.chunks_n)


# ------------------------------------------------------------------ 精细度（1 格宽结构不糊 + 大场景兜底）

class _FlatWorld:
    """一大片平地（假的 session）：每个区块 256 列都是 y=60..63 的石头。"""

    def __init__(self):
        self._segs = {}

    def column_segs(self, cx, cz):
        got = self._segs.get((cx, cz))
        if got is None:
            got = [[(63, 60, "minecraft:stone")]] * 256
            self._segs[(cx, cz)] = got
        return got

    def get_block(self, x, y, z):
        return "minecraft:stone" if 60 <= y <= 63 else "minecraft:air"


def test_precision_and_lod(tmp):
    print("[精细度：1 格宽结构 / 大场景兜底]")
    wdir = make_java_world(tmp, dim="overworld")
    s = M.MapSession({"path": wdir, "title": "细柱子"}, "java")
    s.load()
    # 一根 1×1 的沙柱（2 格高）
    s.set_block(3, 64, 3, "minecraft:sand")
    s.set_block(3, 65, 3, "minecraft:sand")
    s.drop_cols(0, 0)
    cam = V.Camera(target=(8.0, 63.0, 8.0), yaw=45.0, pitch=35.0, scale=6.0, w=900, h=640)
    polys, info = V.build_scene(s, cam, radius=12)
    sid = M.short_id("minecraft:sand")
    st = [p[3] for p in polys if p[3][0] == sid and p[3][1] == "top"]
    ck("小场景走 1 格精细渲染", info["step"] == 1, info)
    ck("1 格宽的沙柱顶面还是 1×1（没被糊成粗块）",
       len(st) == 1 and st[0][6] == 1.0 and st[0][7] == 1.0
       and st[0][4] == 3.0 and st[0][5] == 3.0, st[:2])
    sw = [p[3] for p in polys if p[3][0] == sid and p[3][1] == "side"]
    ck("1 格宽沙柱露出来的侧壁宽也是 1 格", len(sw) >= 2 and all(q[6] == 1.0 for q in sw),
       [(q[6], q[7]) for q in sw[:3]])

    # 列数太多的大场景：整体退成 2 格粗采样，把面数/耗时压住（近处保持 1 格）
    flat = _FlatWorld()
    cam2 = V.Camera(target=(0.5, 63.0, 0.5), yaw=45.0, pitch=38.0, scale=4.0, w=900, h=640)
    _, big = V.build_scene(flat, cam2, radius=96)
    ck("大场景（>16000 列）自动退成 2 格粗采样",
       big["step"] == 2 and big["cells"] == 193 * 193, big)
    _, small = V.build_scene(flat, cam2, radius=40)
    ck("同一场景只看近处（<=16000 列）保持 1 格精细", small["step"] == 1, small)


def main():
    tmp = tempfile.mkdtemp(prefix="ml_voxel3d_")
    try:
        test_camera()
        test_columns_and_scene(tmp)
        test_render_mc(tmp)
        test_precision_and_lod(tmp)
        test_pick(tmp)
        test_dims_java(tmp)
        test_dims_bedrock(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    print(f"通过 {len(OKS)} / {len(OKS) + len(FAIL)}")
    if FAIL:
        print("失败：" + "、".join(FAIL))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
