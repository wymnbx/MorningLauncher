"""3D 视图的纯计算部分（不依赖 Qt，自检直接跑）。

* Camera：正交投影相机（yaw / pitch / 每格像素）。能正投影、反投影出射线、以光标为中心缩放。
* build_scene：把地形压成一批「露在外面的面」（顶面 + 朝着相机的那两个方向的侧壁），
  按远近排序：[(depth, (r,g,b), [(sx,sy)×4], tex), ...]。
  和原版一样只画地表和露出来的崖壁（不再是一根根竖柱子），每面带贴图信息 + 方向明暗。
* tex_matrix：面所在平面的贴图仿射变换（把 16×16 的方块贴图铺到屏幕上，界面直接贴）。
* pick：屏幕点 → 射线 → 逐格步进（DDA）找到第一个非空气方块，返回命中的那一面和法线。
* paint_face：在命中面的外侧放方块（3D 里直接改），画笔大小在垂直于法线的平面里生效。

坐标约定：方块 (x, y, z) 占 [x, x+1) × [y, y+1) × [z, z+1)。
"""
from __future__ import annotations

import math

from . import mapedit as ME

VIEW_DIST = 640.0        # 相机退到 target 背后多远（正交投影，只影响射线起点）
MAX_STEPS = 1800         # 射线最多走多少格
MIN_SCALE = 0.35
MAX_SCALE = 40.0

# Minecraft 的方向明暗：顶面 1.0，南北向（±Z）0.8，东西向（±X）0.6
SHADE_TOP = 1.0
SHADE_Z = 0.8
SHADE_X = 0.6

# 花草、树苗、甘蔗这类“薄片”不是实心地表：渲染时往下压到脚下的方块
DECOR = {
    "short_grass", "tall_grass", "grass", "tallgrass", "double_plant", "fern", "large_fern",
    "dead_bush", "deadbush", "dandelion", "yellow_flower", "poppy", "red_flower",
    "blue_orchid", "allium", "azure_bluet", "red_tulip", "orange_tulip", "white_tulip",
    "pink_tulip", "oxeye_daisy", "cornflower", "lily_of_the_valley", "torchflower",
    "closed_eyeblossom", "open_eyeblossom", "pink_petals", "wildflowers", "sunflower",
    "lilac", "rose_bush", "peony", "pitcher_plant", "leaf_litter", "bush",
    "short_dry_grass", "tall_dry_grass", "firefly_bush", "cactus_flower", "sugar_cane",
    "bamboo", "bamboo_sapling", "sweet_berry_bush", "wheat", "carrots", "potatoes",
    "beetroots", "kelp", "kelp_plant", "seagrass", "tall_seagrass", "vine", "glow_lichen",
    "moss_carpet", "carpet", "torch", "wall_torch", "redstone_wire", "rail", "sea_pickle",
    "lily_pad", "waterlily", "sapling", "mushroom", "brown_mushroom", "red_mushroom",
    "cobweb", "web", "snow_layer_patch",
}

# 露出来的崖壁：最上面一格用方块自己的侧面，再往下换成“里面”的材质
_SUB = {
    "grass_block": "dirt", "podzol": "dirt", "mycelium": "dirt", "dirt_path": "dirt",
    "farmland": "dirt", "snow_layer": "snow_block", "snow": "snow_block",
}


class Camera:
    """正交投影相机。yaw 绕 Y 轴（度），pitch 是俯角（度，正数从上往下看）。"""

    __slots__ = ("tx", "ty", "tz", "yaw", "pitch", "scale", "w", "h", "cx", "cy", "_basis")

    def __init__(self, target=(0.0, 64.0, 0.0), yaw: float = 45.0, pitch: float = 35.0,
                 scale: float = 3.0, w: int = 800, h: int = 600):
        self.tx, self.ty, self.tz = (float(v) for v in target)
        self.yaw = float(yaw) % 360.0
        self.pitch = max(-89.0, min(89.0, float(pitch)))
        self.scale = max(MIN_SCALE, min(MAX_SCALE, float(scale)))
        self._basis = None
        self.resize(w, h)

    # ---- 视口
    def resize(self, w: int, h: int) -> None:
        self.w = max(1, int(w))
        self.h = max(1, int(h))
        self.cx = self.w / 2.0
        self.cy = self.h / 2.0

    # ---- 基向量
    def basis(self):
        """(R, U, F)：屏幕右、屏幕上、相机朝向（都已在世界坐标里归一）。

        右手系：R = F × U（不是 U × F）。以前写成 (sy, 0, -cy)，左右是反的——整幅 3D 是镜像，
        随机地形看不出来，一转到俯视（俯角 89°）和 2D 地图一比就发现东西反了。
        """
        if self._basis is not None:
            return self._basis
        y = math.radians(self.yaw)
        p = math.radians(self.pitch)
        cy, sy = math.cos(y), math.sin(y)
        cp, sp = math.cos(p), math.sin(p)
        R = (-sy, 0.0, cy)
        U = (sp * cy, cp, sp * sy)
        F = (cp * cy, -sp, cp * sy)
        self._basis = (R, U, F)
        return self._basis

    def touch(self) -> None:
        """改了 yaw / pitch 之后清掉基向量缓存。"""
        self._basis = None

    # ---- 投影 / 反投影
    def project(self, x: float, y: float, z: float):
        """世界坐标 → (屏幕 x, 屏幕 y, 深度)。深度越大越远。"""
        R, U, F = self.basis()
        dx, dy, dz = x - self.tx, y - self.ty, z - self.tz
        sx = self.cx + (dx * R[0] + dy * R[1] + dz * R[2]) * self.scale
        sy = self.cy - (dx * U[0] + dy * U[1] + dz * U[2]) * self.scale
        depth = dx * F[0] + dy * F[1] + dz * F[2]
        return sx, sy, depth

    def ray(self, px: float, py: float):
        """屏幕点 → 世界射线 (ox, oy, oz, (dx, dy, dz))，方向永远是相机朝向。"""
        R, U, F = self.basis()
        a = (px - self.cx) / self.scale
        b = (self.cy - py) / self.scale
        ox = self.tx - F[0] * VIEW_DIST + R[0] * a + U[0] * b
        oy = self.ty - F[1] * VIEW_DIST + R[1] * a + U[1] * b
        oz = self.tz - F[2] * VIEW_DIST + R[2] * a + U[2] * b
        return ox, oy, oz, F

    def plane_point(self, px: float, py: float):
        """屏幕点 → 过 target 且垂直于视线的那个平面上的世界点。"""
        R, U, _F = self.basis()
        a = (px - self.cx) / self.scale
        b = (self.cy - py) / self.scale
        return (self.tx + R[0] * a + U[0] * b,
                self.ty + R[1] * a + U[1] * b,
                self.tz + R[2] * a + U[2] * b)

    # ---- 交互
    def orbit(self, dx: float, dy: float, sens: float = 0.5) -> None:
        # 右拖 → 画面跟着鼠标往右走：屏幕右/上改回右手系以后，yaw 要反过来减
        self.yaw = (self.yaw - dx * sens) % 360.0
        self.pitch = max(-89.0, min(89.0, self.pitch + dy * sens))
        self.touch()

    def pan(self, dx: float, dy: float) -> None:
        R, U, _F = self.basis()
        k = 1.0 / self.scale
        ax, ay, az = -dx * k, dy * k, 0.0
        self.tx += R[0] * ax + U[0] * ay
        self.ty += R[1] * ax + U[1] * ay
        self.tz += R[2] * ax + U[2] * ay

    def zoom_at(self, px: float, py: float, factor: float) -> None:
        """以光标为锚点缩放：光标下的世界点不动。"""
        wx, wy, wz = self.plane_point(px, py)
        new = max(MIN_SCALE, min(MAX_SCALE, self.scale * factor))
        if abs(new - self.scale) < 1e-9:
            return
        self.scale = new
        R, U, _F = self.basis()
        a = (px - self.cx) / self.scale
        b = (self.cy - py) / self.scale
        self.tx = wx - (R[0] * a + U[0] * b)
        self.ty = wy - (R[1] * a + U[1] * b)
        self.tz = wz - (R[2] * a + U[2] * b)

    def look_at(self, x: float, y: float, z: float) -> None:
        self.tx, self.ty, self.tz = float(x), float(y), float(z)

    def state(self) -> dict:
        return {"tx": self.tx, "ty": self.ty, "tz": self.tz, "yaw": self.yaw,
                "pitch": self.pitch, "scale": self.scale}

    def restore(self, st: dict) -> None:
        try:
            self.tx = float(st.get("tx", self.tx))
            self.ty = float(st.get("ty", self.ty))
            self.tz = float(st.get("tz", self.tz))
            self.yaw = float(st.get("yaw", self.yaw)) % 360.0
            self.pitch = max(-89.0, min(89.0, float(st.get("pitch", self.pitch))))
            self.scale = max(MIN_SCALE, min(MAX_SCALE, float(st.get("scale", self.scale))))
        except (TypeError, ValueError):
            return
        self.touch()


# ---------------------------------------------------------------- 颜色

_COLOR_CACHE: dict = {}


def color_of(block):
    if isinstance(block, int):
        return ME.block_color(block)
    key = str(block)
    if key in _COLOR_CACHE:
        return _COLOR_CACHE[key]
    col = ME.block_color(block)
    _COLOR_CACHE[key] = col
    return col


def shade(col, k: float):
    return (max(0, min(255, int(col[0] * k))),
            max(0, min(255, int(col[1] * k))),
            max(0, min(255, int(col[2] * k))))


# ---------------------------------------------------------------- 场景

_SHORT_CACHE: dict = {}


def _short(block):
    """方块名 → 短 id（缓存一下，一帧要查几万次）。"""
    if isinstance(block, int):
        return block
    got = _SHORT_CACHE.get(block)
    if got is None:
        got = ME.short_id(block)
        if len(_SHORT_CACHE) > 4096:
            _SHORT_CACHE.clear()
        _SHORT_CACHE[block] = got
    return got


def _surface_at(session, x: int, z: int, step: int):
    """(x, z) 这一小格（step×step）的地表：(顶面高度 h, 方块短 id / 运行时 id)，没有返回 None。

    花草这类薄片不当表面，往下压到实心的那一格（和原版看到的地表一致）。
    """
    best = None
    for dz in range(step):
        for dx in range(step):
            wx, wz = x + dx, z + dz
            segs = session.column_segs(wx >> 4, wz >> 4)
            if not segs:
                continue
            lst = segs[((wz & 15) << 4) | (wx & 15)]
            if not lst:
                continue
            ytop, _ybot, block = lst[0]
            short = _short(block)
            for _ in range(8):
                if not isinstance(short, str) or short not in DECOR:
                    break
                nxt = session.get_block(wx, ytop - 1, wz)
                if nxt is None or ME.is_air(nxt):
                    short = None
                    break
                ytop -= 1
                short = _short(nxt)
            if short is None or ME.is_air(short):
                continue
            cand = (ytop + 1, short)
            if best is None or cand[0] > best[0]:
                best = cand
    return best


def _depth_at(cam: Camera, x: float, y: float, z: float) -> float:
    """世界点到相机的深度（越大越远），和 Camera.project 的深度一致。"""
    _R, _U, F = cam.basis()
    return (x - cam.tx) * F[0] + (y - cam.ty) * F[1] + (z - cam.tz) * F[2]


def build_scene(session, cam: Camera, radius: int = 96, max_polys: int = 9000):
    """把地形压成一批「露在外面的面」：[(depth, (r,g,b), [(sx,sy)×4], tex), ...]，远的在前。

    只画地表（顶面）和比邻格高出来的那段崖壁（侧壁），跟原版看到的差不多：
    海面是一整片平的水，山包只露出高出来的那几格土/石头。

    tex = (block, face, plane, coord, u0, v0, du, dv, k)
      block: 方块短 id（或运行时 id）；face: "top" 顶面贴图 / "side" 侧面贴图
      plane/coord: 面在哪个平面上（'y' 顶面 / 'x' ±X 侧壁 / 'z' ±Z 侧壁）+ 平面坐标
      u0, v0, du, dv: 贴图逻辑坐标（世界单位，×16 = 像素，左上角 + 宽高）
        'y' 面: u=x, v=z；'x' 面: u=z, v=-y；'z' 面: u=x, v=-y
      k: 这个面的明暗（Minecraft 的方向明暗）
    """
    R, U, F = cam.basis()
    fx, _fy, fz = F
    x0 = int(math.floor(cam.tx - radius))
    x1 = int(math.floor(cam.tx + radius))
    z0 = int(math.floor(cam.tz - radius))
    z1 = int(math.floor(cam.tz + radius))
    nx = x1 - x0 + 1
    nz = z1 - z0 + 1

    # 1) 采高度场：每格 = 这一列最上面那格实心方块 (顶面高度 h, 方块)。一格就是一格，
    #    不做粗采样（粗采样会把 1 格宽的柱子 / 楼梯糊成一大堵墙，和原版对不上）。
    col_segs = session.column_segs
    get_block = session.get_block
    is_air = ME.is_air
    grid: list = [[None] * nx for _ in range(nz)]
    cells = 0
    for iz in range(nz):
        z = z0 + iz
        cz = z >> 4
        zl = (z & 15) << 4
        row = grid[iz]
        for ix in range(nx):
            x = x0 + ix
            segs = col_segs(x >> 4, cz)
            if not segs:
                continue
            lst = segs[zl | (x & 15)]
            if not lst:
                continue
            ytop, _ybot, block = lst[0]
            short = _short(block)
            if isinstance(short, str) and short in DECOR:
                # 花草这类薄片不当表面，往下压到实心的那一格
                for _ in range(8):
                    nxt = get_block(x, ytop - 1, z)
                    if nxt is None or is_air(nxt):
                        short = None
                        break
                    ytop -= 1
                    short = _short(nxt)
                    if not (isinstance(short, str) and short in DECOR):
                        break
            if short is None or is_air(short):
                continue
            row[ix] = (ytop + 1, short)
            cells += 1

    # 列少（或者整片平坦、能合并成长条）就按 1 格精细画：1 格宽的柱子、楼梯都是原样。
    # 只有大存档拉远、列太多时才整体退成 2 格粗采样，把一帧的面数和时间压住；
    # 放大后半径变小、列数降下来，会自动回到 1 格。
    step = 1
    if cells > 16000:
        step = 2
        if cells > 40000:
            step = 3
    if step > 1:
        nxc = (nx + step - 1) // step
        nzc = (nz + step - 1) // step
        coarse: list = [[None] * nxc for _ in range(nzc)]
        for ciz in range(nzc):
            rows = grid[ciz * step:(ciz + 1) * step]
            crow = coarse[ciz]
            for cix in range(nxc):
                best = None
                for r in rows:
                    for v in r[cix * step:(cix + 1) * step]:
                        if v is not None and (best is None or v[0] > best[0]):
                            best = v
                crow[cix] = best
        grid, nx, nz = coarse, nxc, nzc

    # 本地化的投影 / 深度 / 颜色：一帧几万个面，不绕 cam.project / basis() 的属性查找
    tx, ty, tz = cam.tx, cam.ty, cam.tz
    sc, pcx, pcy = cam.scale, cam.cx, cam.cy
    r0, r1, r2 = R
    u0, u1, u2 = U
    f0, f1, f2 = F

    def proj(x, y, z):
        dx = x - tx
        dy = y - ty
        dz = z - tz
        return (pcx + (dx * r0 + dy * r1 + dz * r2) * sc,
                pcy - (dx * u0 + dy * u1 + dz * u2) * sc)

    def dep(x, y, z):
        return (x - tx) * f0 + (y - ty) * f1 + (z - tz) * f2

    col_cache: dict = {}

    def col_for(block, k):
        key = (block, k)
        got = col_cache.get(key)
        if got is None:
            base = color_of(block) or (128, 128, 128)
            got = (max(0, min(255, int(base[0] * k))),
                   max(0, min(255, int(base[1] * k))),
                   max(0, min(255, int(base[2] * k))))
            col_cache[key] = got
        return got

    polys: list = []
    pappend = polys.append

    def wquad(plane, coord, uu0, du, y_lo, y_hi, block, k):
        """一段侧壁面：从 y_lo 到 y_hi。"""
        y1, y0 = float(y_hi), float(y_lo)
        if plane == "x":
            X = float(coord)
            a = proj(X, y1, uu0)
            b = proj(X, y1, uu0 + du)
            c = proj(X, y0, uu0 + du)
            e = proj(X, y0, uu0)
            d = dep(X, (y0 + y1) * 0.5, uu0 + du * 0.5)
            cf = X
        else:
            Z = float(coord)
            a = proj(uu0, y1, Z)
            b = proj(uu0 + du, y1, Z)
            c = proj(uu0 + du, y0, Z)
            e = proj(uu0, y0, Z)
            d = dep(uu0 + du * 0.5, (y0 + y1) * 0.5, Z)
            cf = Z
        pappend((d, col_for(block, k), [a, b, c, e],
                 (block, "side", plane, cf, float(uu0), -y1, float(du), float(y1 - y0), k)))

    def wall(plane, coord, uu0, du, nh, h, block):
        k = SHADE_X if plane == "x" else SHADE_Z
        if h - 1 > nh:
            # 最上面 1 格用方块自己的侧面贴图，下面露出来的部分用垫底方块（草下面露土）
            wquad(plane, coord, uu0, du, h - 1, h, block, k)
            low = _SUB.get(block, block) if isinstance(block, str) else block
            wquad(plane, coord, uu0, du, nh, h - 1, low, k)
        else:
            wquad(plane, coord, uu0, du, nh, h, block, k)

    # 2) 顶面：同一行里同高同方块的一串合并成一条
    TOP = SHADE_TOP
    for iz in range(nz):
        row = grid[iz]
        z = z0 + iz * step
        ix = 0
        while ix < nx:
            c = row[ix]
            if c is None:
                ix += 1
                continue
            ix2 = ix + 1
            while ix2 < nx and row[ix2] == c:
                ix2 += 1
            xa = x0 + ix * step
            w = (ix2 - ix) * step
            yf = float(c[0])
            a = proj(xa, yf, z)
            b = proj(xa + w, yf, z)
            cc = proj(xa + w, yf, z + step)
            e = proj(xa, yf, z + step)
            pappend((dep(xa + w * 0.5, yf, z + step * 0.5), col_for(c[1], TOP),
                     [a, b, cc, e],
                     (c[1], "top", "y", yf, float(xa), float(z), float(w), float(step), TOP)))
            ix = ix2

    # 3) 侧壁：只画朝着相机的那两个方向；本格比邻格高的那段才是露出来的墙
    if abs(fx) > 1e-6:
        dx = 1 if fx < 0 else -1
        for ix in range(nx):
            jx = ix + dx
            if not (0 <= jx < nx):
                continue        # 采样范围/没生成的区块边缘：不画墙，像地图边一样断开
            X = x0 + (ix + 1) * step if dx > 0 else x0 + ix * step
            iz = 0
            while iz < nz:
                c = grid[iz][ix]
                nb = grid[iz][jx]
                if c is None or nb is None or c[0] <= nb[0]:
                    iz += 1
                    continue
                sig = (c[0], nb[0], c[1])
                iz2 = iz + 1
                while iz2 < nz:
                    c2, nb2 = grid[iz2][ix], grid[iz2][jx]
                    if c2 is None or nb2 is None or (c2[0], nb2[0], c2[1]) != sig:
                        break
                    iz2 += 1
                wall("x", X, z0 + iz * step, (iz2 - iz) * step, nb[0], c[0], c[1])
                iz = iz2
    if abs(fz) > 1e-6:
        dz = 1 if fz < 0 else -1
        for iz in range(nz):
            jz = iz + dz
            if not (0 <= jz < nz):
                continue
            Z = z0 + (iz + 1) * step if dz > 0 else z0 + iz * step
            ix = 0
            while ix < nx:
                c = grid[iz][ix]
                nb = grid[jz][ix]
                if c is None or nb is None or c[0] <= nb[0]:
                    ix += 1
                    continue
                sig = (c[0], nb[0], c[1])
                ix2 = ix + 1
                while ix2 < nx:
                    c2, nb2 = grid[iz][ix2], grid[jz][ix2]
                    if c2 is None or nb2 is None or (c2[0], nb2[0], c2[1]) != sig:
                        break
                    ix2 += 1
                wall("z", Z, x0 + ix * step, (ix2 - ix) * step, nb[0], c[0], c[1])
                ix = ix2

    polys.sort(key=lambda t: -t[0])
    if len(polys) > max_polys:
        polys = polys[-max_polys:]          # 挤爆时保近处（排序后近的在末尾）
    return polys, {"cells": cells, "polys": len(polys), "step": step, "radius": radius}


def _emit_top(polys, cam, x0, z0, w, d, h, block) -> None:
    p = cam.project
    y = float(h)
    a = p(x0, y, z0)
    b = p(x0 + w, y, z0)
    c = p(x0 + w, y, z0 + d)
    e = p(x0, y, z0 + d)
    depth = _depth_at(cam, x0 + w * 0.5, y, z0 + d * 0.5)
    col = shade(color_of(block) or (128, 128, 128), SHADE_TOP)
    polys.append((depth, col,
                  [(a[0], a[1]), (b[0], b[1]), (c[0], c[1]), (e[0], e[1])],
                  (block, "top", "y", y, float(x0), float(z0), float(w), float(d), SHADE_TOP)))


def _emit_wall(polys, cam, plane, coord, u0, du, nh, h, block) -> None:
    """一段合并好的侧壁：从邻格顶 nh 到本格顶 h。"""
    k = SHADE_X if plane == "x" else SHADE_Z
    low = _SUB.get(block, block) if isinstance(block, str) else block
    _wall_quad(polys, cam, plane, coord, u0, du, max(nh, h - 1), h, block, k)
    if h - 1 > nh:
        _wall_quad(polys, cam, plane, coord, u0, du, nh, h - 1, low, k)


def _wall_quad(polys, cam, plane, coord, u0, du, y_lo, y_hi, block, k) -> None:
    p = cam.project
    y1, y0 = float(y_hi), float(y_lo)
    if plane == "x":
        X = float(coord)
        q = ((X, y1, u0), (X, y1, u0 + du), (X, y0, u0 + du), (X, y0, u0))
        depth = _depth_at(cam, X, (y0 + y1) * 0.5, u0 + du * 0.5)
    else:
        Z = float(coord)
        q = ((u0, y1, Z), (u0 + du, y1, Z), (u0 + du, y0, Z), (u0, y0, Z))
        depth = _depth_at(cam, u0 + du * 0.5, (y0 + y1) * 0.5, Z)
    pts = []
    for (wx, wy, wz) in q:
        s = p(wx, wy, wz)
        pts.append((s[0], s[1]))
    col = shade(color_of(block) or (128, 128, 128), k)
    polys.append((depth, col, pts,
                  (block, "side", plane, float(coord), float(u0), -y1, float(du), float(y1 - y0), k)))


def tex_matrix(cam: Camera, plane: str, coord: float) -> tuple:
    """贴图逻辑坐标 (u, v) → 屏幕坐标 的仿射变换：(m11, m12, m21, m22, dx, dy)。

    逻辑坐标 1 单位 = 1 个贴图像素（一个方块 16×16 单位）。界面里用
    QTransform(m11, m12, m21, m22, dx, dy) 直接贴 16×16 的方块贴图：
        sx = m11*u + m21*v + dx；sy = m12*u + m22*v + dy
    和 build_scene 的 tex 约定配套：'y' 面 u=x, v=z；'x' 面 u=z, v=-y；'z' 面 u=x, v=-y。
    """
    R, U, _F = cam.basis()
    s = cam.scale
    if plane == "y":
        o = cam.project(0.0, coord, 0.0)
        return (s * R[0] / 16.0, -s * U[0] / 16.0, s * R[2] / 16.0, -s * U[2] / 16.0, o[0], o[1])
    if plane == "x":
        o = cam.project(coord, 0.0, 0.0)
        return (s * R[2] / 16.0, -s * U[2] / 16.0, 0.0, s * U[1] / 16.0, o[0], o[1])
    o = cam.project(0.0, 0.0, coord)
    return (s * R[0] / 16.0, -s * U[0] / 16.0, 0.0, s * U[1] / 16.0, o[0], o[1])


# ---------------------------------------------------------------- 拾取

def pick(session, cam: Camera, px: float, py: float, max_steps: int = MAX_STEPS):
    """屏幕点 → 命中的方块与面：(x, y, z, (nx, ny, nz))；没打到返回 None。"""
    ox, oy, oz, (dx, dy, dz) = cam.ray(px, py)
    x = int(math.floor(ox))
    y = int(math.floor(oy))
    z = int(math.floor(oz))
    stepx = 1 if dx > 0 else (-1 if dx < 0 else 0)
    stepy = 1 if dy > 0 else (-1 if dy < 0 else 0)
    stepz = 1 if dz > 0 else (-1 if dz < 0 else 0)
    inf = float("inf")
    tdx = ((x + 1 - ox) / dx) if dx else inf
    tdy = ((y + 1 - oy) / dy) if dy else inf
    tdz = ((z + 1 - oz) / dz) if dz else inf
    adx = abs(1.0 / dx) if dx else inf
    ady = abs(1.0 / dy) if dy else inf
    adz = abs(1.0 / dz) if dz else inf
    normal = (0, 0, 0)
    t = 0.0
    limit = max(1, int(max_steps))
    for _ in range(limit):
        if -512 <= y <= 512:
            try:
                blk = session.get_block(x, y, z)
            except Exception:  # noqa: BLE001
                blk = None
            if blk is not None and not ME.is_air(blk):
                return x, y, z, normal
        if tdx <= tdy and tdx <= tdz:
            t = tdx
            x += stepx
            tdx += adx
            normal = (-stepx, 0, 0)
        elif tdy <= tdz:
            t = tdy
            y += stepy
            tdy += ady
            normal = (0, -stepy, 0)
        else:
            t = tdz
            z += stepz
            tdz += adz
            normal = (0, 0, -stepz)
        if t > VIEW_DIST * 2.5:
            break
    return None


def place_target(hit) -> tuple[int, int, int]:
    """命中格 + 法线 = 要放方块的那一格。"""
    if not hit:
        return 0, 0, 0
    x, y, z, n = hit
    return x + n[0], y + n[1], z + n[2]
