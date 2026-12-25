"""额外功能 · 地图编辑器（类似 Amulet 的缩小版）。

两层：
* 世界列表（读当前平台的存档目录：Java 的 saves / 基岩的 minecraftWorlds），选一个 → 编辑地图；
* 编辑器：2D 俯视图（按 Y 层切片，1 格 = 若干像素），左键用当前工具：
  画笔（圆形笔头，拖动连续画）/ 删除（点击或拖动删方块）/ 吸管（点哪吸哪）
  / 选区（拖矩形，之后可填充或替换）；
  右键或中键拖动平移，滚轮以光标为中心缩放，Ctrl+Z / Ctrl+Y 撤销重做。
  读写逻辑全在 core/mapedit.py，这里只管界面。
"""
from __future__ import annotations

import math
import os
import time

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, QTimer, Qt, Signal
from PySide6.QtGui import (QBrush, QColor, QImage, QPainter, QPen, QPixmap, QPolygonF,
                           QTransform)
from PySide6.QtWidgets import (QApplication, QComboBox, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QScrollArea, QSizePolicy, QSpinBox,
                               QStackedWidget, QVBoxLayout, QWidget)

from core import mapedit as ME
from core import mapsource as MS
from core import mcfunc
from core import liveedit
from core import winkey
from core import worlds
from uiqt.app import Btn, Card, SmoothStack, rgba


class ToolBtn(Btn):
    """可勾选的工具按钮（画笔 / 删除 / 选区 / 吸管），选中时用主题强调色。"""

    def restyle(self) -> None:
        if not getattr(self, "_themed", True):
            return
        pal, a, r = self.win.pal, self.win.alpha, self.win.radius
        self.setStyleSheet(
            f"QPushButton {{ background: transparent; color: {pal['dim']};"
            f" border: 1px solid {pal['inner_edge']}; border-radius: {max(2, r - 8)}px;"
            " padding: 4px 8px; }}"
            f"QPushButton:hover {{ background: {rgba(pal['tone_widget'], min(1.0, a + 0.14))};"
            f" color: {pal['text']}; }}"
            f"QPushButton:checked {{ background: {pal['accent']}; color: {pal['accent_fg']};"
            " border: 1px solid transparent; font-weight: bold; }}"
            f"QPushButton:disabled {{ color: {pal['faint']}; }}")


class SoftBtn(Btn):
    """soft 按钮 + 禁用态（撤销 / 重做不能点时变淡，看得清状态）。"""

    def restyle(self) -> None:
        if not getattr(self, "_themed", True):
            return
        pal, a, r = self.win.pal, self.win.alpha, self.win.radius
        self.setStyleSheet(
            f"QPushButton {{ background: {rgba(pal['tone_widget'], min(1.0, a + 0.22))};"
            f" color: {pal['text']}; border: 1px solid {pal['inner_edge']};"
            f" border-radius: {max(2, r - 8)}px; padding: 4px 12px; }}"
            f"QPushButton:hover {{ background: {rgba(pal['tone_widget'], min(1.0, a + 0.40))}; }}"
            f"QPushButton:disabled {{ background: transparent; color: {pal['faint']};"
            f" border: 1px solid {pal['inner_edge']}; }}")


# 新版贴图是灰阶的，颜色要靠乘色（原版是运行时按生物群系染的）
TINT = {
    # 草、草方块顶面、草类植物
    "grass_block": (124, 189, 89), "short_grass": (124, 189, 89),
    "tall_grass": (124, 189, 89), "fern": (124, 189, 89),
    "large_fern": (124, 189, 89), "potted_fern": (124, 189, 89),
    "sugar_cane": (124, 189, 89), "vine": (124, 189, 89),
    "lily_pad": (90, 168, 90), "moss_block": (96, 145, 70),
    "bush": (124, 189, 89), "firefly_bush": (124, 189, 89),
    "short_dry_grass": (171, 148, 90), "tall_dry_grass": (171, 148, 90),
    # 树叶
    "oak_leaves": (89, 168, 48), "jungle_leaves": (89, 168, 48),
    "acacia_leaves": (89, 168, 48), "dark_oak_leaves": (89, 168, 48),
    "mangrove_leaves": (89, 168, 48), "azalea_leaves": (89, 168, 48),
    "flowering_azalea_leaves": (89, 168, 48),
    "spruce_leaves": (97, 153, 97), "birch_leaves": (128, 167, 85),
    "cherry_leaves": (242, 167, 201), "pale_oak_leaves": (143, 155, 143),
    # 水 / 红石
    "water": (63, 118, 228), "flowing_water": (63, 118, 228),
    "redstone_wire": (200, 34, 34),
}

# 这些贴图是「动画帧竖排」（水/岩浆），只取第一帧
ANIMATED = {"water", "lava", "flowing_water", "flowing_lava", "water_still", "lava_still",
            "fire", "soul_fire", "magma"}


class MapView(QWidget):
    """2D 俯视地图：自绘一张 1 像素 = 1 方块的图，再按缩放倍率贴到屏幕上。"""

    hovered = Signal(int, int, int, object)       # x, y, z, block(None=没生成)
    picked = Signal(object)
    edited = Signal()
    selection_changed = Signal()
    undo_req = Signal()
    redo_req = Signal()

    MAX_SCALE = 24.0
    MIN_SCALE = 2.0
    MAX_SPAN_X = 220.0          # 一屏最多看多少格（字，别超过，不然画着卡）
    MAX_SPAN_Z = 150.0

    def __init__(self, win, parent=None):
        super().__init__(parent)
        self.win = win
        self.session = None
        self.y = 64
        self.scale = 8.0
        self.vx = -60.0
        self.vz = -40.0
        self.tool = "brush"
        self.radius = 0
        self.block = "minecraft:stone"
        self.hover: tuple[int, int] | None = None
        self.selection: tuple[int, int, int, int] | None = None
        self._anchor: tuple[int, int] | None = None
        self._pan: tuple[QPointF, float, float] | None = None
        self._stroke_last: tuple[int, int] | None = None
        self._pending: tuple[float, float] | None = None
        self._painting = False
        self._selecting = False
        self._colors: dict = {}
        self._dim_colors: dict = {}
        self._below: dict = {}
        self._below_key = None
        self._base_pair = (b"\x30\x30\x30\x00",) * 2
        self._void_pair = (b"\x18\x18\x18\x00",) * 2
        self._void_hex = "#1c1d22"
        self._accent = "#e08a3c"
        self._edge = "#888888"
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(360, 280)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setCursor(Qt.CrossCursor)
        self.apply_theme()

    # ---------------------------------------------------------------- 主题
    def apply_theme(self) -> None:
        pal = self.win.pal
        base = QColor(pal["tone_inner"])
        # 没生成的区块固定用深色（不管浅色/深色主题都一眼看得出「这里没东西」）
        # 普通模式 = 只看当前 Y 层；俯视模式 = 每列从上往下第一块（表面）+ 整列操作
        self.mode = "layer"
        self.tex = None                 # core.textures.TexturePack，页面注入
        self._tile_cache: dict = {}     # (方块, 像素大小) -> QImage
        self._top_cache: dict = {}      # (x, z) -> (y, block)
        self._frame_key = None          # 底图缓存：视口/数据没变就不重画
        self._frame_pix = None
        self._void_pair = (self._bgra(34, 37, 43),) * 2
        self._void_hex = "#22252b"
        # 空气：平铺底色，不做棋盘格，免得看着像透明背景
        b = self._bgra(base.red(), base.green(), base.blue())
        self._base_pair = (b, b)
        self._accent = pal["accent"]
        self._edge = pal["inner_edge"]
        self._colors.clear()
        self._dim_colors.clear()
        self.update()

    @staticmethod
    def _bgra(r: int, g: int, b: int) -> bytes:
        # 第 4 个字节在 Format_RGB32 里是「不用」的填充位，但必须填 255：这台启动器的窗口是
        # 无边框 + 半透明（WA_TranslucentBackground），画布贴图会被 Qt 转成带 alpha 的格式
        # 再缩放合成，填 0 就变成整块透明 —— 屏幕上直接透到桌面、鼠标也点不中。
        return bytes((max(0, min(255, b)), max(0, min(255, g)), max(0, min(255, r)), 255))

    def _pair(self, r: int, g: int, b: int) -> tuple[bytes, bytes]:
        """一格颜色的两个变体（棋盘格微差，让方格看得清）。"""
        return (self._bgra(r, g, b), self._bgra(r + 7, g + 7, b + 7))

    def _color_pair(self, block) -> tuple[bytes, bytes]:
        if block is None:
            pair = self._void_pair
        elif ME.is_air(block):
            pair = self._base_pair
        else:
            c = ME.block_color(block) or (128, 128, 128)
            pair = self._pair(*c)
        self._colors[block] = pair
        return pair

    @staticmethod
    def _see_below(s, x: int, y: int, z: int) -> tuple:
        """这一列在 y 下面最近的非空气方块 → (方块, 差了几层)；没有 / 没生成 → (None, 0)。

        先查按区块缓存的列段（整列最高那几段已经算好、改动会自动作废）：当前层悬空在树顶/云层上面时
        一次就拿到地表；列段里没有（比如掉在洞穴里、下面还有更深的空间）再一格一格往下扫到底。
        """
        try:
            segs = s.column_segs(x >> 4, z >> 4)
        except Exception:  # noqa: BLE001 — 坏区块当没有
            segs = None
        if segs is not None:
            col = segs[(z & 15) * 16 + (x & 15)]
            for seg in col:
                ytop, ybot = seg[0], seg[1]
                if ytop >= y:
                    continue
                yy = ytop
                b = s.get_block(x, yy, z)
                if b is not None and not ME.is_air(b):
                    return (b, y - yy)
        yy = y - 1
        ymin = s.y_min
        while yy >= ymin:
            bb = s.get_block(x, yy, z)
            if bb is None:
                return (None, 0)
            if not ME.is_air(bb):
                return (bb, y - yy)
            yy -= 1
        return (None, 0)

    def _dim_pair(self, block, depth: int) -> tuple[bytes, bytes]:
        """当前 Y 层是空气时，透出来的底下那层方块：按差了几层压暗（越深越暗），和当前层分得清。"""
        bucket = min(8, max(1, int(depth)))
        key = (block, bucket)
        pair = self._dim_colors.get(key)
        if pair is None:
            base = self._color_pair(block)
            f = max(0.45, 0.80 - 0.05 * (bucket - 1))

            def sh(t: bytes) -> bytes:
                return bytes((int(t[0] * f), int(t[1] * f), int(t[2] * f), 255))

            pair = (sh(base[0]), sh(base[1]))
            self._dim_colors[key] = pair
        return pair

    # ---------------------------------------------------------------- 状态
    def set_session(self, session) -> None:
        self.session = session
        self._below = {}
        self._below_key = None
        self.hover = None
        self.selection = None
        self._anchor = None
        self._pan = None
        self._painting = False
        self._selecting = False
        self._pending = None
        self.update()

    def set_y(self, y: int) -> None:
        if self.session is not None:
            y = max(self.session.y_min, min(self.session.y_max, int(y)))
        self.y = int(y)
        self.update()

    def set_tool(self, tool: str) -> None:
        self.tool = tool
        self.update()

    def set_radius(self, r: int) -> None:
        self.radius = max(0, min(8, int(r)))
        self.update()

    def set_block(self, block) -> None:
        self.block = block
        self.update()

    def clear_selection(self) -> None:
        self.selection = None
        self._anchor = None
        self._selecting = False
        self.update()
        self.selection_changed.emit()

    def norm_selection(self) -> tuple[int, int, int, int] | None:
        if not self.selection:
            return None
        x0, z0, x1, z1 = self.selection
        return (min(x0, x1), min(z0, z1), max(x0, x1), max(z0, z1))

    # ---------------------------------------------------------------- 视角
    def min_scale(self) -> float:
        w = max(self.width(), 200)
        h = max(self.height(), 160)
        return max(self.MIN_SCALE, w / self.MAX_SPAN_X, h / self.MAX_SPAN_Z)

    def fit_scale(self) -> float:
        w = max(self.width(), 480)
        h = max(self.height(), 360)
        s = min(w / 84.0, h / 62.0)
        return max(self.min_scale(), min(12.0, s))

    def center_on(self, cx: float, cz: float) -> None:
        # 刚打开时视图可能还没排版好（宽高是旧值），等 resizeEvent 来了再按真尺寸居中一次
        self._pending = (cx, cz)
        self._apply_center()

    def _apply_center(self) -> None:
        if self._pending is None:
            return
        cx, cz = self._pending
        w = max(self.width(), 480)
        h = max(self.height(), 360)
        self.scale = self.fit_scale()
        self.vx = cx - w / (2.0 * self.scale)
        self.vz = cz - h / (2.0 * self.scale)
        self.update()

    def block_at(self, pos) -> tuple[int, int]:
        return (int(math.floor(self.vx + pos.x() / self.scale)),
                int(math.floor(self.vz + pos.y() / self.scale)))

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        if self._pending is not None:
            self._apply_center()          # 用户还没动过视角：跟着新尺寸重新居中
            return
        ms = self.min_scale()
        if self.scale < ms:
            self.scale = ms
            self.update()

    # ---------------------------------------------------------------- 模式 / 贴图
    def set_mode(self, mode: str) -> None:
        mode = mode if mode in ("layer", "top") else "layer"
        if mode == self.mode:
            return
        self.mode = mode
        self._top_cache.clear()
        self._below.clear()
        self.update()

    def set_textures(self, pack) -> None:
        """换上原版贴图包（None = 退回纯色）。"""
        self.tex = pack
        self._tile_cache.clear()
        self.update()

    def tile(self, block, size: int):
        """方块贴图按格子像素大小缩好的 QImage；没这张贴图返回 None（用纯色兜底）。"""
        key = (block, size)
        if key in self._tile_cache:
            return self._tile_cache[key]
        img = None
        if self.tex is not None and block is not None and not ME.is_air(block):
            try:
                data = self.tex.png(block)
            except Exception:  # noqa: BLE001 — 贴图读坏了不能画不出图
                data = None
            if data:
                src = QImage.fromData(data)
                if not src.isNull():
                    if src.height() > src.width() * 2:
                        # 水的贴图是一串动画帧竖着排的，只取第一帧
                        src = src.copy(0, 0, src.width(), src.width())
                    t = src.convertToFormat(QImage.Format_ARGB32_Premultiplied).scaled(
                        size, size, Qt.IgnoreAspectRatio, Qt.FastTransformation)
                    img = QPixmap.fromImage(self._tint(t, ME.short_id(block)))
        if len(self._tile_cache) > 1200:
            self._tile_cache.clear()
        self._tile_cache[key] = img
        return img

    @staticmethod
    def _tint(img, key: str):
        """给灰阶贴图乘上原版色（草绿、叶绿、水蓝、红石红）；不认识的方块原样返回。"""
        col = TINT.get(key)
        if col is None:
            return img
        out = QImage(img.size(), QImage.Format_ARGB32_Premultiplied)
        out.fill(Qt.transparent)
        p = QPainter(out)
        p.drawImage(0, 0, img)
        p.setCompositionMode(QPainter.CompositionMode_Multiply)
        p.fillRect(out.rect(), QColor(col[0], col[1], col[2]))
        # 乘色会把透明区域一起涂满（红石线、玻璃、花草都会被糊成色块），
        # 再按原图 alpha 削一遍，只留下原本有像素的地方
        p.setCompositionMode(QPainter.CompositionMode_DestinationIn)
        p.drawImage(0, 0, img)
        p.end()
        return out

    def top_cell(self, x: int, z: int):
        """俯视模式：这一列从上往下第一块非空气方格 → (y, block)；整列空气 → (None, None)。"""
        s = self.session
        if s is None:
            return (None, None)
        key = (x, z)
        hit = self._top_cache.get(key)
        if hit is not None:
            return hit
        res = (None, None)
        try:
            segs = s.column_segs(x >> 4, z >> 4)
        except Exception:  # noqa: BLE001
            segs = None
        if segs:
            lst = segs[(z & 15) * 16 + (x & 15)]
            if lst:
                res = (lst[0][0], lst[0][2])
        self._top_cache[key] = res
        return res

    def cell_at(self, x: int, z: int):
        """画布上这一格「代表」的是哪块：普通模式 = 当前 Y 层（空气就透出下面那块），
        俯视模式 = 这一列最上面那块。返回 (y, block)。"""
        s = self.session
        if s is None:
            return (self.y, None)
        if self.mode == "top":
            return self.top_cell(x, z)
        y = self.y
        b = s.get_block(x, y, z)
        if b is None or ME.is_air(b):
            sb, sd = self._see_below(s, x, y, z)
            if sb is not None:
                return (y - sd, sb)
        return (y, b)

    def drop_cell_cache(self, x: int, z: int) -> None:
        self._below.pop((x, z), None)
        self._top_cache.pop((x, z), None)

    # ---------------------------------------------------------------- 底图（带缓存）
    def _base_frame(self):
        """把整块地图画进一张 QPixmap 缓存起来：视口/数据/模式没变就直接复用，
        省得每动一下鼠标就把几千格贴图重画一遍。"""
        s = self.session
        if s is None:
            return None
        key = (id(s), len(getattr(s, "_undo", ())), len(getattr(s, "_redo", ())),
               getattr(s, "dim", ""), self.mode, self.y,
               round(self.vx, 4), round(self.vz, 4), round(self.scale, 6),
               self.width(), self.height(), id(self.tex))
        if key == self._frame_key and self._frame_pix is not None:
            return self._frame_pix

        w, h = max(1, self.width()), max(1, self.height())
        dpr = max(1.0, float(self.devicePixelRatioF()))
        pix = QPixmap(int(w * dpr), int(h * dpr))
        pix.setDevicePixelRatio(dpr)
        pix.fill(QColor(self._void_hex))
        p = QPainter(pix)

        sc = self.scale
        x0 = int(math.floor(self.vx))
        z0 = int(math.floor(self.vz))
        x1 = int(math.floor(self.vx + w / sc))
        z1 = int(math.floor(self.vz + h / sc))
        cols = x1 - x0 + 1
        rows = z1 - z0 + 1
        y = self.y
        getb = s.get_block
        colors = self._colors
        # 「空气格往下一层层找」很费时：按 (存档, Y, 撤销/重做次数, 维度) 缓存每列透出来的方块，
        # 画一下之后只是查表；自己画/删时只清掉动过的那几列，撤销重做/保存/换维度时整表作废
        ekey = (id(s), y, len(getattr(s, "_undo", ())), len(getattr(s, "_redo", ())),
                getattr(s, "dim", ""))
        if ekey != self._below_key:
            self._below = {}
            self._below_key = ekey
        below = self._below
        top_mode = self.mode == "top"
        tex = self.tex
        # 格子像素大小取整：贴图按这个尺寸预缩放好，绘制时 1:1 贴上去（不缩放，快）
        size = max(2, int(round(sc)))
        p.setRenderHint(QPainter.SmoothPixmapTransform, False)
        for iz in range(rows):
            z = z0 + iz
            py = int(round((z - self.vz) * sc))
            for ix in range(cols):
                x = x0 + ix
                px = int(round((x - self.vx) * sc))
                depth = 0
                if top_mode:
                    # 俯视：这一列最上面那块（看到的就是它）
                    _ty, b = self.top_cell(x, z)
                else:
                    b = getb(x, y, z)
                    if b is not None and ME.is_air(b):
                        got = below.get((x, z))
                        if got is None:
                            got = self._see_below(s, x, y, z)
                            below[(x, z)] = got
                        if got[0] is not None:
                            b, depth = got
                # 贴图多画 1px（size+1）：格子像素取整后和格间距差一点点，
                # 不然相邻格之间会露出 1px 的缝，看着像一层灰色网格线
                img = self.tile(b, size + 1) if tex is not None else None
                if img is not None:
                    p.drawPixmap(QPoint(px, py), img)
                    if depth:
                        # 当前层是空气、底下透出来的那块：压一层半透明黑，
                        # 一眼就能分出「这格是空的」和「这格真有方块」
                        p.fillRect(px, py, size + 1, size + 1, QColor(0, 0, 0, 96))
                    continue
                if depth:
                    pair = self._dim_pair(b, depth)
                    c = pair[(x + z) & 1]
                else:
                    pair = colors.get(b)
                    if pair is None:
                        pair = self._color_pair(b)
                    c = pair[(x + z) & 1]
                p.fillRect(px, py, size, size, QColor(c[2], c[1], c[0]))
        p.end()
        self._frame_key = key
        self._frame_pix = pix
        return pix

    # ---------------------------------------------------------------- 绘制
    def paintEvent(self, ev):  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(self._void_hex))
        s = self.session
        if s is None:
            p.end()
            return
        w, h = max(1, self.width()), max(1, self.height())
        sc = self.scale
        pix = self._base_frame()
        if pix is not None:
            p.drawPixmap(0, 0, pix)

        # 叠加层：选区、光标
        p.setRenderHint(QPainter.Antialiasing, True)
        acc = QColor(self._accent)
        sel = self.norm_selection()
        if sel is not None:
            sx0, sz0, sx1, sz1 = sel
            l = (sx0 - self.vx) * sc
            t = (sz0 - self.vz) * sc
            ww = (sx1 - sx0 + 1) * sc
            hh = (sz1 - sz0 + 1) * sc
            fill = QColor(acc)
            fill.setAlpha(56)
            p.fillRect(QRectF(l, t, ww, hh), fill)
            pen = QPen(acc, 1.8)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawRect(QRectF(l, t, ww, hh))
        if self.hover is not None:
            hx, hz = self.hover
            cx = (hx + 0.5 - self.vx) * sc
            cz = (hz + 0.5 - self.vz) * sc
            if self.tool in ("brush", "erase"):
                pc = QColor(229, 72, 77) if self.tool == "erase" else QColor(self._accent)
                pen = QPen(pc, 1.6)
                p.setPen(pen)
                p.setBrush(Qt.NoBrush)
                r = (self.radius + 0.5) * sc
                p.drawEllipse(QPointF(cx, cz), r, r)
            else:
                l = (hx - self.vx) * sc
                t = (hz - self.vz) * sc
                pen = QPen(QColor(255, 255, 255, 230), 1.4)
                p.setPen(pen)
                p.setBrush(Qt.NoBrush)
                p.drawRect(QRectF(l, t, sc, sc))
        # 画布细边框
        p.setRenderHint(QPainter.Antialiasing, False)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(self._edge), 1))
        p.drawRect(QRectF(0.5, 0.5, w - 1, h - 1))
        p.end()

    # ---------------------------------------------------------------- 鼠标
    def _emit_hover(self) -> None:
        if self.session is None:
            return
        if self.hover is None:
            self.hovered.emit(-1, -1, -1, None)
            return
        hx, hz = self.hover
        if self.mode == "top":
            ty, b = self.top_cell(hx, hz)
            self.hovered.emit(hx, ty if ty is not None else -1, hz, b)
        else:
            self.hovered.emit(hx, self.y, hz, self.session.get_block(hx, self.y, hz))

    def _brush_at(self, bx: int, bz: int) -> int:
        s = self.session
        if s is None:
            return 0
        r = self.radius
        for dz in range(-r, r + 1):              # 动过的列：透出/表面缓存作废
            for dx in range(-r, r + 1):
                self.drop_cell_cache(bx + dx, bz + dz)
        if self.mode != "top":
            if self.tool == "erase":
                return s.paint(bx, bz, self.y, "minecraft:air", self.radius)
            return s.paint(bx, bz, self.y, self.block, self.radius)
        # 俯视模式：每一格各改各的表面那一层（不同列高度不一样，只能逐格 paint）
        n = 0
        for dz in range(-r, r + 1):
            for dx in range(-r, r + 1):
                x, z = bx + dx, bz + dz
                ty, cur = self.top_cell(x, z)
                if self.tool == "erase":
                    if cur is None or ME.is_air(cur):
                        continue
                    n += s.paint(x, z, ty, "minecraft:air", 0)
                else:
                    y = ty if (cur is not None and not ME.is_air(cur)) else self.y
                    n += s.paint(x, z, y, self.block, 0)
                self.drop_cell_cache(x, z)
        return n

    def _brush_line(self, x0: int, z0: int, x1: int, z1: int) -> int:
        """Bresenham 连线，避免鼠标挪太快中间断格。"""
        n = 0
        dx = abs(x1 - x0)
        dz = abs(z1 - z0)
        sx = 1 if x0 < x1 else -1
        sz = 1 if z0 < z1 else -1
        err = dx - dz
        x, z = x0, z0
        first = True
        while True:
            if not first:
                n += self._brush_at(x, z)
            first = False
            if x == x1 and z == z1:
                break
            e2 = 2 * err
            if e2 > -dz:
                err -= dz
                x += sx
            if e2 < dx:
                err += dx
                z += sz
        return n

    def mousePressEvent(self, ev):  # noqa: N802
        if self.session is None:
            return
        pos = ev.position()
        if ev.button() in (Qt.RightButton, Qt.MiddleButton):
            self._pending = None
            self._pan = (QPointF(pos), self.vx, self.vz)
            self.setCursor(Qt.ClosedHandCursor)
            return
        if ev.button() != Qt.LeftButton:
            return
        self._pending = None
        bx, bz = self.block_at(pos)
        if self.tool in ("brush", "erase"):
            self.session.stroke_begin()
            self._painting = True
            self._stroke_last = (bx, bz)
            self._brush_at(bx, bz)
            self.update()
        elif self.tool == "select":
            self._selecting = True
            self._anchor = (bx, bz)
            self.selection = (bx, bz, bx, bz)
            self.update()
            self.selection_changed.emit()
        elif self.tool == "pick":
            if self.mode == "top":
                # 俯视模式：吸这一列最上面那块（看到的即吸到）
                _ty, b = self.top_cell(bx, bz)
            else:
                b = self.session.get_block(bx, self.y, bz)
                if b is None or ME.is_air(b):
                    # 当前 Y 层是空气时，画布上看到的是「底下透出来的那块」，
                    # 吸管也吸那块 —— 否则在空地上吸永远是「吸不到东西」
                    got = self._see_below(self.session, bx, self.y, bz)
                    if got[0] is not None:
                        b = got[0]
            self.picked.emit(b)

    def mouseMoveEvent(self, ev):  # noqa: N802
        if self.session is None:
            return
        pos = ev.position()
        if self._pan is not None:
            p0, vx0, vz0 = self._pan
            self.vx = vx0 - (pos.x() - p0.x()) / self.scale
            self.vz = vz0 - (pos.y() - p0.y()) / self.scale
            self.update()
            return
        bx, bz = self.block_at(pos)
        if self.hover != (bx, bz):
            self.hover = (bx, bz)
            self.update()
        self._emit_hover()
        if self._painting and self._stroke_last is not None:
            lx, lz = self._stroke_last
            if (lx, lz) != (bx, bz):
                self._brush_line(lx, lz, bx, bz)
                self._stroke_last = (bx, bz)
                self.update()
        elif self._selecting and self._anchor is not None:
            ax, az = self._anchor
            if self.selection != (ax, az, bx, bz):
                self.selection = (ax, az, bx, bz)
                self.update()
                self.selection_changed.emit()

    def mouseReleaseEvent(self, ev):  # noqa: N802
        if ev.button() in (Qt.RightButton, Qt.MiddleButton):
            self._pan = None
            self.setCursor(Qt.CrossCursor)
            return
        if ev.button() != Qt.LeftButton:
            return
        if self._painting:
            self._painting = False
            self._stroke_last = None
            if self.session is not None:
                self.session.stroke_end()
            self.update()
            self.edited.emit()
        if self._selecting:
            self._selecting = False
            self._anchor = None
            self.selection_changed.emit()

    def wheelEvent(self, ev):  # noqa: N802
        if self.session is None:
            return
        d = ev.angleDelta().y()
        if not d:
            return
        pos = ev.position()
        bx = self.vx + pos.x() / self.scale
        bz = self.vz + pos.y() / self.scale
        ns = self.scale * (1.16 if d > 0 else 1.0 / 1.16)
        ns = max(self.min_scale(), min(self.MAX_SCALE, ns))
        if abs(ns - self.scale) < 1e-6:
            return
        self._pending = None
        self.scale = ns
        self.vx = bx - pos.x() / ns
        self.vz = bz - pos.y() / ns
        self.update()

    def leaveEvent(self, ev):  # noqa: N802
        if self.hover is not None:
            self.hover = None
            self.update()
            self.hovered.emit(-1, -1, -1, None)
        super().leaveEvent(ev)

    def keyPressEvent(self, ev):  # noqa: N802
        if ev.modifiers() & Qt.ControlModifier:
            k = ev.key()
            if k == Qt.Key_Z and not (ev.modifiers() & Qt.ShiftModifier):
                self.undo_req.emit()
                return
            if k == Qt.Key_Y or (k == Qt.Key_Z and (ev.modifiers() & Qt.ShiftModifier)):
                self.redo_req.emit()
                return
        super().keyPressEvent(ev)



def _elide_path(path: str, keep: int = 66) -> str:
    if len(path) <= keep:
        return path
    head = (keep - 1) // 2
    tail = keep - 1 - head
    return path[:head] + "…" + path[-tail:]


class MapEditPage(QWidget):
    """额外功能里的「地图编辑器」：世界列表 ↔ 编辑器，各自一整页。"""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self._view = None          # 画布，等编辑器页显示出来才建（见 _make_view）
        self._block = "minecraft:stone"   # 当前方块（画布可能还没建，状态先存页面里）
        self._radius = 1
        self._tool = "brush"
        self._mode = "layer"      # layer = 普通模式（只看当前 Y 层）；top = 俯视模式
        self._y = 64
        self.session: ME.MapSession | None = None
        self.world_list: list[dict] = []
        self.rows: list[QWidget] = []
        self._choices: list[tuple] = []
        self._extra: list[tuple] = []      # 吸管吸到的、候选表里没有的方块
        self._filtered: list[tuple] = []
        self._confirm_discard = False
        self._platform = "java"
        self.sources: list[dict] = []
        self.source: dict | None = None
        self._dims: list[dict] = []
        self.setStyleSheet("background: transparent;")
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.stack = SmoothStack(self, scale=0.88, slide=14)
        self.stack.setStyleSheet("QStackedWidget { background: transparent; }")
        v.addWidget(self.stack)
        self.list_page = self._build_list()
        self.editor_page = self._build_editor()
        self.stack.addWidget(self.list_page)
        self.stack.addWidget(self.editor_page)
        self.refresh_list()

    # ================================================================ 世界列表页
    def _build_list(self) -> QWidget:
        outer = QWidget()
        outer.setStyleSheet("background: transparent;")
        v = QVBoxLayout(outer)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        page = Card(self.win, tier="page")
        v.addWidget(page)
        pv = QVBoxLayout(page)
        pv.setContentsMargins(12, 12, 12, 12)
        pv.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(8)
        ht = QVBoxLayout()
        ht.setSpacing(0)
        ht.addWidget(self.win.lab("地图编辑器", "text", 14, True))
        self.list_sub = self.win.lab("选一个存档进去直接改方块：画笔 / 删除 / 矩形选区填充 / 替换 / 吸管 / 撤销重做", "faint", 9)
        ht.addWidget(self.list_sub)
        head.addLayout(ht, 1)
        self.btn_refresh = Btn(self.win, "刷新", "soft", small=True)
        self.btn_refresh.setMinimumWidth(64)
        self.btn_refresh.clicked.connect(self.refresh_list)
        head.addWidget(self.btn_refresh)
        pv.addLayout(head)

        row_game = QHBoxLayout()
        row_game.setSpacing(8)
        row_game.addWidget(self.win.lab("游戏", "dim", 9))
        self.cb_game = QComboBox()
        self.cb_game.setMaxVisibleItems(16)
        self.cb_game.setMinimumWidth(300)
        self.cb_game.currentIndexChanged.connect(self._on_game_changed)
        row_game.addWidget(self.cb_game, 1)
        pv.addLayout(row_game)

        self.list_dir = self.win.lab("", "faint", 8)
        pv.addWidget(self.list_dir)
        self.list_msg = self.win.lab("", "dim", 9)
        self.list_msg.setWordWrap(True)
        pv.addWidget(self.list_msg)
        self.sa = QScrollArea()
        self.sa.setWidgetResizable(True)
        self.sa.setFrameShape(QFrame.NoFrame)
        self.sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.sa.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.sa.viewport().setStyleSheet("background: transparent;")
        host = QWidget()
        host.setStyleSheet("background: transparent;")
        self.rows_lay = QVBoxLayout(host)
        self.rows_lay.setContentsMargins(0, 0, 0, 0)
        self.rows_lay.setSpacing(8)
        self.rows_lay.addStretch(1)
        self.sa.setWidget(host)
        pv.addWidget(self.sa, 1)

        self.list_empty = self.win.lab("", "dim", 10)
        self.list_empty.setAlignment(Qt.AlignCenter)
        self.list_empty.setWordWrap(True)
        pv.addWidget(self.list_empty, 1)
        return outer

    def refresh_list(self) -> None:
        self._clear_rows()
        folders = {}
        try:
            folders = self.win._content_folders() or {}
        except Exception:  # noqa: BLE001
            folders = {}
        platform = folders.get("platform") or "java"
        self._platform = platform
        pname = "基岩版" if platform == "bedrock" else "Java 版"
        self.list_sub.setText(f"当前平台：{pname} —— 先选是哪个游戏的存档，再进去改方块"
                              "（画笔 / 删除 / 选区 / 替换 / 吸管 / 撤销重做）")
        self.list_msg.setText("")
        self.sources = self._collect_sources(platform, folders)
        self._fill_games()
        self._fill_worlds()

    def _collect_sources(self, platform: str, folders: dict) -> list[dict]:
        win = self.win
        try:
            mc = win.mc_dir()
        except Exception:  # noqa: BLE001
            mc = ""
        try:
            bed = win.bed_builds()
        except Exception:  # noqa: BLE001
            bed = []
        try:
            allsrc = MS.all_sources(mc, win.cfg, getattr(win, "versions", None), bed)
        except Exception as e:  # noqa: BLE001
            self.list_msg.setText(f"列出存档目录出错：{e}")
            allsrc = []
        srcs = [s for s in allsrc if s.get("platform") == platform]
        # 启动器当前生效的那个存档目录也要在列表里，而且排第一（它才是一进来就该看的）
        cur = str((folders or {}).get("saves") or "")
        if cur:
            norm = os.path.normcase(os.path.abspath(cur))
            hit = None
            for s in srcs:
                p = str(s.get("saves") or "")
                if p and os.path.normcase(os.path.abspath(p)) == norm:
                    hit = s
                    break
            if hit is not None:
                srcs.remove(hit)
                srcs.insert(0, hit)
            else:
                item = {"key": f"{platform}:current", "platform": platform,
                        "label": "当前存档目录", "short": "当前存档目录",
                        "saves": cur, "root": os.path.dirname(cur),
                        "isolated": False, "exists": os.path.isdir(cur),
                        "note": ""}
                try:
                    item["count"] = MS.world_count(cur)
                except Exception:  # noqa: BLE001
                    item["count"] = 0
                srcs.insert(0, item)
        return srcs

    def _fill_games(self) -> None:
        self.cb_game.blockSignals(True)
        self.cb_game.clear()
        for src in self.sources:
            cnt = src.get("count", 0)
            extra = "" if src.get("exists") else "（还没进过游戏）"
            self.cb_game.addItem(f"{src.get('label')} · {cnt} 个存档{extra}".strip(),
                                 src.get("key"))
        want = ""
        try:
            want = str(self.win.cfg.get("mapedit_source") or "")
        except Exception:  # noqa: BLE001
            want = ""
        idx = 0
        for i, src in enumerate(self.sources):
            if src.get("key") == want:
                idx = i
                break
        self.cb_game.blockSignals(False)
        if self.sources:
            self.cb_game.setCurrentIndex(idx)
        self.source = self.sources[idx] if self.sources else None

    def _on_game_changed(self, idx: int) -> None:
        if idx < 0 or idx >= len(self.sources):
            return
        self.source = self.sources[idx]
        try:
            self.win.cfg.set("mapedit_source", self.source.get("key") or "", save=True)
        except Exception:  # noqa: BLE001
            pass
        self._fill_worlds()

    def _fill_worlds(self) -> None:
        self._clear_rows()
        src = self.source
        root = (src or {}).get("saves") or ""
        platform = self._platform
        pname = "基岩版" if platform == "bedrock" else "Java 版"
        self.list_dir.setText("存档目录：" + (_elide_path(root, 88) if root else "（没有）"))
        if not src:
            self.world_list = []
        else:
            try:
                self.world_list = MS.worlds_of(src, with_size=False)
            except Exception as e:  # noqa: BLE001
                self.world_list = []
                self.list_msg.setText(f"扫描存档出错：{e}")
        for w in self.world_list:
            self.rows.append(self._world_row(w, platform))
        if not self.world_list:
            self.sa.setVisible(False)
            self.list_empty.setVisible(True)
            if src and not src.get("exists"):
                extra = ""
                if platform == "bedrock":
                    extra = ("\n这个实例开着版本隔离：存档在它自己的隔离目录里，"
                             "先在实例页确认隔离开关、再启动它一次生成存档，回来点「刷新」。"
                             if src.get("isolated") else
                             "\n这个实例关着版本隔离：用的是启动器共享的 bedrock_data 目录，"
                             "先用它进一次游戏生成存档，回来点「刷新」。")
                self.list_empty.setText(
                    f"这个游戏还没有存档（{pname}）。\n先用它进一次游戏生成世界，再回来点「刷新」。" + extra)
            else:
                self.list_empty.setText(
                    f"这个目录里还没有{pname}世界。\n先进一次游戏（生成存档），再回来点「刷新」。")
        else:
            self.list_empty.setVisible(False)
            self.sa.setVisible(True)

    def _clear_rows(self) -> None:
        for r in self.rows:
            try:
                r.setParent(None)
                r.deleteLater()
            except RuntimeError:
                pass
        self.rows = []

    def _world_row(self, w: dict, platform: str) -> QWidget:
        host = self.sa.widget()
        card = Card(self.win, tier="card", parent=host)
        card.setFixedHeight(76)
        h = QHBoxLayout(card)
        h.setContentsMargins(12, 8, 12, 8)
        h.setSpacing(10)

        badge = QLabel("基岩" if platform == "bedrock" else "Java")
        badge.setFixedSize(44, 44)
        badge.setAlignment(Qt.AlignCenter)
        pal = self.win.pal
        badge.setStyleSheet(
            f"background: {rgba(pal['tone_widget'], min(1.0, self.win.alpha + 0.22))};"
            f" color: {pal['text']}; border: 1px solid {pal['inner_edge']};"
            f" border-radius: {max(2, self.win.radius - 8)}px; font-weight: bold;")
        icon_path = w.get("icon") or ""
        if icon_path and os.path.isfile(icon_path):
            pm = QPixmap(icon_path)
            if not pm.isNull():
                badge.setPixmap(pm.scaled(42, 42, Qt.IgnoreAspectRatio, Qt.FastTransformation))
                badge.setText("")
        h.addWidget(badge)

        txt = QVBoxLayout()
        txt.setSpacing(1)
        title = worlds.world_title(w)
        ver = str(w.get("version") or "").strip()
        name_lab = self.win.lab(title, "text", 11, True)
        txt.addWidget(name_lab)
        meta_parts = [str(w.get("version") or "").strip()]
        gm = str(w.get("game_mode") or "").strip()
        if gm and gm not in ("—", "-"):
            meta_parts.append(gm)
        meta_parts.append(str(w.get("name") or ""))
        meta = " · ".join(p for p in meta_parts if p)
        txt.addWidget(self.win.lab(meta, "dim", 8))
        path_lab = self.win.lab(_elide_path(w.get("path") or "", 72), "faint", 8)
        txt.addWidget(path_lab)
        h.addLayout(txt, 1)

        btn = Btn(self.win, "编辑地图", "soft")
        btn.setMinimumWidth(88)
        btn.clicked.connect(lambda _=False, ww=w: self.open_world(ww))
        h.addWidget(btn)
        self.rows_lay.insertWidget(max(0, self.rows_lay.count() - 1), card)
        return card

    # ================================================================ 编辑器页
    def _build_editor(self) -> QWidget:
        outer = QWidget()
        outer.setStyleSheet("background: transparent;")
        v = QVBoxLayout(outer)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)

        # 顶栏
        bar = Card(self.win, tier="soft")
        bh = QHBoxLayout(bar)
        bh.setContentsMargins(8, 6, 10, 6)
        bh.setSpacing(8)
        self.btn_back = Btn(self.win, "← 世界列表", "ghost", small=True)
        self.btn_back.setMinimumWidth(96)
        self.btn_back.clicked.connect(self.back)
        bh.addWidget(self.btn_back)
        self.ed_title = self.win.lab("", "text", 11, True)
        bh.addWidget(self.ed_title)
        self.ed_badge = self.win.lab("", "faint", 9)
        bh.addWidget(self.ed_badge)
        self.lbl_dirty = self.win.lab("", "accent", 9, True)
        bh.addWidget(self.lbl_dirty)
        bh.addStretch(1)
        self.btn_undo = SoftBtn(self.win, "撤销", "soft", small=True)
        self.btn_undo.setMinimumWidth(56)
        self.btn_undo.clicked.connect(self.undo)
        bh.addWidget(self.btn_undo)
        self.btn_redo = SoftBtn(self.win, "重做", "soft", small=True)
        self.btn_redo.setMinimumWidth(56)
        self.btn_redo.clicked.connect(self.redo)
        bh.addWidget(self.btn_redo)
        self.btn_game = SoftBtn(self.win, "应用到游戏", "soft", small=True)
        self.btn_game.setMinimumWidth(92)
        self.btn_game.setToolTip("把改动刷进正在运行的存档：Java 版走实时编辑模组（不用退世界），"
                                "基岩版走行为包函数（游戏里要开着世界）")
        self.btn_game.clicked.connect(self.apply_to_game)
        bh.addWidget(self.btn_game)
        self.btn_save = Btn(self.win, "保存", "accent", small=True)
        self.btn_save.setMinimumWidth(64)
        self.btn_save.clicked.connect(self.save)
        bh.addWidget(self.btn_save)
        v.addWidget(bar)

        body = QHBoxLayout()
        body.setSpacing(8)

        # 左侧工具栏
        side = Card(self.win, tier="card")
        side.setFixedWidth(262)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(10, 10, 10, 10)
        sv.setSpacing(6)

        sv.addWidget(self.win.lab("工具", "dim", 9))
        tools = QHBoxLayout()
        tools.setSpacing(6)
        self.tool_btns: dict[str, ToolBtn] = {}
        for key, text, tip in (("brush", "画笔", "左键拖动直接画"),
                               ("erase", "删除", "左键点击/拖动删方块：删掉当前 Y 层的方块"),
                               ("select", "选区", "左键拖一个矩形"),
                               ("pick", "吸管", "左键吸取方块")):
            b = ToolBtn(self.win, text, "soft", small=True)
            b.setCheckable(True)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, k=key: self.set_tool(k))
            tools.addWidget(b, 1)
            self.tool_btns[key] = b
        self.tool_btns["brush"].setChecked(True)
        sv.addLayout(tools)

        row_r = QHBoxLayout()
        row_r.setSpacing(6)
        row_r.addWidget(self.win.lab("画笔大小", "dim", 9))
        row_r.addStretch(1)
        self.sp_radius = QSpinBox()
        self.sp_radius.setRange(1, 9)
        self.sp_radius.setValue(1)
        self.sp_radius.setSuffix(" 格")
        self.sp_radius.setFixedWidth(76)
        self.sp_radius.valueChanged.connect(self._on_radius_changed)
        row_r.addWidget(self.sp_radius)
        sv.addLayout(row_r)

        row_y = QHBoxLayout()
        row_y.setSpacing(6)
        row_y.addWidget(self.win.lab("高度 Y 层", "dim", 9))
        row_y.addStretch(1)
        self.sp_y = QSpinBox()
        self.sp_y.setKeyboardTracking(False)
        self.sp_y.setRange(-64, 319)
        self.sp_y.setFixedWidth(76)
        self.sp_y.valueChanged.connect(self._on_y_changed)
        row_y.addWidget(self.sp_y)
        self.btn_ground = Btn(self.win, "地面", "soft", small=True)
        self.btn_ground.setMinimumWidth(48)
        self.btn_ground.setToolTip("跳到光标所在列的地表高度")
        self.btn_ground.clicked.connect(self.jump_ground)
        row_y.addWidget(self.btn_ground)
        sv.addLayout(row_y)

        row_dim = QHBoxLayout()
        row_dim.setSpacing(6)
        row_dim.addWidget(self.win.lab("维度", "dim", 9))
        row_dim.addStretch(1)
        self.cb_dim = QComboBox()
        self.cb_dim.setFixedWidth(124)
        self.cb_dim.setToolTip("换主世界 / 下界 / 末地（没生成过的维度会标灰）")
        self.cb_dim.currentIndexChanged.connect(self._on_dim_changed)
        row_dim.addWidget(self.cb_dim)
        sv.addLayout(row_dim)

        # 当前方块
        sv.addWidget(self.win.lab("当前方块（要画的）", "dim", 9))
        self.ed_search = QLineEdit()
        self.ed_search.setPlaceholderText("搜方块：石头 / stone / grass")
        self.ed_search.setClearButtonEnabled(True)
        self.ed_search.textChanged.connect(lambda _t="": self._fill_block_combo())
        sv.addWidget(self.ed_search)
        row_cb = QHBoxLayout()
        row_cb.setSpacing(6)
        self.swatch = QLabel()
        self.swatch.setFixedSize(22, 22)
        row_cb.addWidget(self.swatch)
        self.cb_block = QComboBox()
        self.cb_block.setMaxVisibleItems(14)
        self.cb_block.currentIndexChanged.connect(self._on_block_changed)
        row_cb.addWidget(self.cb_block, 1)
        sv.addLayout(row_cb)

        # 被替换方块
        sv.addWidget(self.win.lab("只替换这种方块（选区替换用）", "dim", 9))
        self.cb_src = QComboBox()
        self.cb_src.setMaxVisibleItems(14)
        sv.addWidget(self.cb_src)

        # 信息
        self.lbl_hover = self.win.lab("把鼠标移到右边地图上看方块信息", "dim", 9)
        self.lbl_hover.setWordWrap(True)
        self.lbl_hover.setMinimumHeight(34)
        sv.addWidget(self.lbl_hover)
        self.lbl_sel = self.win.lab("选区：无（切到「选区」工具，在地图上拖一个矩形）", "faint", 9)
        self.lbl_sel.setWordWrap(True)
        self.lbl_sel.setMinimumHeight(32)
        sv.addWidget(self.lbl_sel)

        sel_btns = QHBoxLayout()
        sel_btns.setSpacing(6)
        self.btn_fill = Btn(self.win, "填充选区", "soft", small=True)
        self.btn_fill.clicked.connect(self.fill_selection)
        sel_btns.addWidget(self.btn_fill, 1)
        self.btn_replace = Btn(self.win, "替换选区", "soft", small=True)
        self.btn_replace.clicked.connect(self.replace_selection)
        sel_btns.addWidget(self.btn_replace, 1)
        self.btn_clear = Btn(self.win, "清除选区", "ghost", small=True)
        self.btn_clear.clicked.connect(self.clear_selection)
        sel_btns.addWidget(self.btn_clear, 1)
        sv.addLayout(sel_btns)

        self.lbl_msg = self.win.lab("", "dim", 9)
        self.lbl_msg.setWordWrap(True)
        sv.addWidget(self.lbl_msg)
        self.lbl_hint = self.win.lab(
            "操作说明：左键 = 用当前工具；右键或中键拖动 = 平移；滚轮 = 以光标为中心缩放；"
            "Ctrl+Z 撤销；Ctrl+Y 重做。保存前会自动把要改的文件备份成 .bak。", "faint", 8)
        self.lbl_hint.setWordWrap(True)
        sv.addWidget(self.lbl_hint)
        sv.addStretch(1)
        body.addWidget(side)

        # 右侧地图（顶天立地占满整列）：俯视切片
        #
        # 这块画布**不能**在页面还藏在 QStackedWidget 里的时候建：Qt 会给它算错绘制区域
        # （paintEvent 照常被调用、单独 grab() 也对，但屏幕上永远是一片白或直接透到桌面，
        # 鼠标也点不到；把尺寸缩到 900×600 以下又能画出来）。所以这里只放一个空的占位格，
        # 等编辑器页真的显示出来（open_world 里切完页）再调 _make_view() 把 MapView 建进去。
        self.view_host = QWidget(outer)
        self.view_host.setMinimumSize(360, 280)
        hv = QVBoxLayout(self.view_host)
        hv.setContentsMargins(0, 0, 0, 0)
        hv.setSpacing(0)
        body.addWidget(self.view_host, 1)

        # 画布右上角的小模式选择框：普通模式 / 俯视模式，二选一（互斥）
        self.mode_box = Card(self.win, tier="card")
        self.mode_box.setParent(self.view_host)
        mb = QHBoxLayout(self.mode_box)
        mb.setContentsMargins(8, 5, 8, 5)
        mb.setSpacing(5)
        mb.addWidget(self.win.lab("模式", "dim", 9))
        self.mode_btns: dict[str, ToolBtn] = {}
        for key, text, tip in (
                ("layer", "普通", "只看当前 Y 层：画笔、吸管、选区都作用在这一层"
                                  "（吸到空气就吸不到东西）"),
                ("top", "俯视", "从上往下看：吸的是这一列最上面那块方块，"
                                "画笔改的也是表面；选区 = 整根柱子（基岩层到世界顶）")):
            b = ToolBtn(self.win, text, "soft", small=True)
            b.setCheckable(True)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, k=key: self.set_mode(k))
            mb.addWidget(b)
            self.mode_btns[key] = b
        self.mode_btns["layer"].setChecked(True)
        self.mode_box.adjustSize()
        self.view_host.installEventFilter(self)
        v.addLayout(body, 1)
        return outer

    # ---------------------------------------------------------------- 模式
    def set_mode(self, key: str) -> None:
        key = key if key in ("layer", "top") else "layer"
        self._mode = key
        for k, b in self.mode_btns.items():
            b.setChecked(k == key)
        if self._view is not None:
            self._view.set_mode(key)
        self.sp_y.setEnabled(key == "layer")
        self.btn_ground.setEnabled(key == "layer")
        if key == "top":
            self.lbl_hover.setText("俯视模式：鼠标下面是这一列最上面那块方块")
        self._on_selection_changed()
        self._refresh_hint()

    def _sel_ys(self) -> list:
        """选区要动哪几层：普通模式 = 当前 Y 一层；俯视模式 = 整根柱子。"""
        s = self.session
        if s is None:
            return []
        if self._mode == "top":
            return list(range(s.y_min, s.y_max + 1))
        return [self.view.y]

    def eventFilter(self, obj, ev):  # noqa: N802
        if obj is getattr(self, "view_host", None) and ev.type() == QEvent.Resize:
            self._place_mode_box()
        return super().eventFilter(obj, ev)

    def _place_mode_box(self) -> None:
        box = getattr(self, "mode_box", None)
        if box is None:
            return
        box.adjustSize()
        box.move(max(8, self.view_host.width() - box.width() - 10), 10)
        box.raise_()

    # ================================================================ 画布（懒建）
    @property
    def view(self) -> "MapView":
        if self._view is None:
            self._make_view()
        return self._view

    def _make_view(self) -> "MapView":
        v = MapView(self.win, self.view_host)
        v.hovered.connect(self._on_hover)
        v.picked.connect(self._on_picked)
        v.edited.connect(self._after_edit)
        v.selection_changed.connect(self._on_selection_changed)
        v.undo_req.connect(self.undo)
        v.redo_req.connect(self.redo)
        v.set_block(self._block)
        v.set_radius(self._radius)
        v.set_tool(self._tool)
        v.set_y(self._y)
        v.set_mode(self._mode)
        v.apply_theme()
        self.view_host.layout().addWidget(v, 1)
        v.show()
        self._view = v
        return v

    # ================================================================ 打开 / 关闭世界
    def open_world(self, w: dict) -> bool:
        title = worlds.world_title(w)
        platform = self._platform
        self.list_msg.setText(f"正在打开「{title}」…")
        QApplication.processEvents()
        s = ME.MapSession(w, platform)
        try:
            s.load(progress=lambda msg: (self.list_msg.setText(str(msg)), QApplication.processEvents()))
        except ME.MapError as e:
            self.list_msg.setText(f"打不开「{title}」：{e}")
            self.win.log(f"[地图编辑器] 打不开 {title}：{e}", "err")
            self.win.status.setText(f"地图打不开：{e}")
            return False
        self.session = s
        self._confirm_discard = False
        self.btn_back.setText("← 世界列表")
        self.lbl_msg.setText("")

        self.ed_title.setText(s.title)
        self._init_dims(s)
        self._set_badge()

        # Y 层
        self.sp_y.blockSignals(True)
        self.sp_y.setRange(s.y_min, s.y_max)
        y = self._default_y(s)
        self.sp_y.setValue(y)
        self.sp_y.blockSignals(False)

        # 方块下拉框
        self._choices = s.block_choices()
        self._extra = []
        self.ed_search.blockSignals(True)
        self.ed_search.setText("")
        self.ed_search.blockSignals(False)
        self._fill_block_combo(keep_value=None)
        self.cb_src.blockSignals(True)
        self.cb_src.clear()
        for val, text in self._choices:
            self.cb_src.addItem(text, val)
        idx = 0
        for i, (val, _t) in enumerate(self._choices):
            if val == "minecraft:stone":
                idx = i
                break
        self.cb_src.setCurrentIndex(idx if self._choices else -1)
        self.cb_src.blockSignals(False)
        if self._choices:
            self.view.set_block(self._choices[0][0])

        # 地图视图
        # 原版 16×16 贴图：从本机 Java 版本 jar 里取，取不到就用纯色兜底
        if self._view is None or self._view.tex is None:
            self._load_textures()
        # 先把编辑器页亮出来，再建画布 —— 画布必须诞生在「已经能在屏幕上看到」的状态下，
        # 否则 Qt 会算坏它的绘制区域（屏幕上永远白/透桌面、鼠标也点不中）。
        self.stack.setCurrentIndex(1)
        self._place_mode_box()
        self._refresh_hint()
        self.set_tool("brush")
        self.view.set_session(s)
        self.view.set_radius(int(self.sp_radius.value()) - 1)
        cx, cz = s.center()
        self.view.set_y(y)
        self.view.center_on(cx + 0.5, cz + 0.5)
        self._on_selection_changed()
        self._on_hover(-1, -1, -1, None)
        self._after_edit()
        self.lbl_msg.setText(f"已打开「{s.title}」，共 {s.chunks_n} 个区块。改完点右上角「保存」。")
        self.view.setFocus()
        return True

    @staticmethod
    def _default_y(s: ME.MapSession) -> int:
        cx, cz = s.center()
        y = s.surface_y(cx, cz)
        if y is None:
            for dz in (0, 4, 8, -4, -8, 12, -12):
                for dx in (0, 4, 8, -4, -8, 12, -12):
                    y = s.surface_y(cx + dx, cz + dz)
                    if y is not None:
                        break
                if y is not None:
                    break
        if y is None:
            y = 64
        return max(s.y_min, min(s.y_max, int(y)))

    # ================================================================ 维度
    def _set_badge(self) -> None:
        s = self.session
        if s is None:
            self.ed_badge.setText("")
            return
        pname = "基岩版" if s.platform == "bedrock" else "Java 版"
        dim = ME.dim_label(s.dim)
        self.ed_badge.setText(f"{pname} · {dim} · {s.chunks_n} 个区块 · Y {s.y_min} ~ {s.y_max}")

    def _init_dims(self, s: ME.MapSession) -> None:
        try:
            self._dims = MS.dims_for(s.world_dir, s.platform)
        except Exception:  # noqa: BLE001
            self._dims = [{"key": "overworld", "label": "主世界", "available": True}]
        self.cb_dim.blockSignals(True)
        self.cb_dim.clear()
        for d in self._dims:
            txt = str(d.get("label") or d.get("key"))
            if d.get("available") is False:
                txt += "（无）"
            self.cb_dim.addItem(txt, d.get("key"))
        self.cb_dim.blockSignals(False)
        self._sync_dim_combo()

    def _sync_dim_combo(self) -> None:
        s = self.session
        if s is None or not hasattr(self, "cb_dim"):
            return
        self.cb_dim.blockSignals(True)
        for i in range(self.cb_dim.count()):
            if self.cb_dim.itemData(i) == s.dim:
                self.cb_dim.setCurrentIndex(i)
                break
        self.cb_dim.blockSignals(False)

    def _on_dim_changed(self, idx: int) -> None:
        s = self.session
        if s is None or idx < 0:
            return
        key = self.cb_dim.itemData(idx)
        if not key or key == s.dim:
            return
        info = self._dims[idx] if idx < len(self._dims) else {}
        label = str(info.get("label") or ME.dim_label(key))
        if info.get("available") is False:
            self.lbl_msg.setText(f"「{label}」里还没有区块（这个存档没去过那个维度）")
            self._sync_dim_combo()
            return
        if s.dirty:
            self.lbl_msg.setText("先保存（或撤销回没改过）再换维度，不然改动会丢")
            self._sync_dim_combo()
            return
        self.lbl_msg.setText(f"正在切到「{label}」…")
        QApplication.processEvents()
        try:
            s.set_dim(key, progress=lambda m: (self.lbl_msg.setText(str(m)),
                                               QApplication.processEvents()))
        except ME.MapError as e:
            self.lbl_msg.setText(f"没切过去：{e}")
            self._sync_dim_combo()
            return
        except Exception as e:  # noqa: BLE001
            self.lbl_msg.setText(f"没切过去（意外错误）：{e}")
            self._sync_dim_combo()
            return
        # 成功后：Y 范围、方块表、两个视图全部按新维度重来
        self.sp_y.blockSignals(True)
        self.sp_y.setRange(s.y_min, s.y_max)
        y = self._default_y(s)
        self.sp_y.setValue(y)
        self.sp_y.blockSignals(False)
        self._choices = s.block_choices()
        self._extra = []
        self._fill_block_combo(keep_value=None)
        self.cb_src.blockSignals(True)
        self.cb_src.clear()
        for val, text in self._choices:
            self.cb_src.addItem(text, val)
        self.cb_src.blockSignals(False)
        self.view.set_session(s)
        self.view.set_radius(int(self.sp_radius.value()) - 1)
        self.view.set_y(y)
        cx, cz = s.center()
        self.view.center_on(cx + 0.5, cz + 0.5)
        self._set_badge()
        self._on_selection_changed()
        self._after_edit()
        self.lbl_msg.setText(f"已切到「{label}」，{s.chunks_n} 个区块。")

    def switch_view(self, which: str = "2d") -> None:
        """只剩一套 2D 视图了：这里只负责把当前 session / 画笔 / 半径同步过去。"""
        s = self.session
        if s is not None:
            if self.view.session is not s:
                self.view.set_session(s)
            self.view.set_radius(int(self.sp_radius.value()) - 1)
            self.view.set_y(self.sp_y.value())
            self.view.update()
        self._refresh_hint()
        self.view.setFocus()

    def _refresh_hint(self) -> None:
        if self._mode == "top":
            self.lbl_hint.setText(
                "俯视模式：画布画的是每列最上面那块方块（地表），画笔 / 删除改的也是表面；"
                "吸管吸的是看到的那块；选区 = 整根柱子（基岩层到世界顶），填充 / 替换会灌满整列。"
                "右键或中键拖动 = 平移；滚轮 = 缩放；Ctrl+Z 撤销；Ctrl+Y 重做。")
        else:
            self.lbl_hint.setText(
                "普通模式：左键 = 用当前工具（「删除」= 删掉当前 Y 层的方块，画笔大小可拖一片）；"
                "空气格会透出底下最近的方块（压暗显示）；"
                "右键或中键拖动 = 平移；滚轮 = 以光标为中心缩放；"
                "Ctrl+Z 撤销；Ctrl+Y 重做。保存前会自动把要修改的文件备份成 .bak。")

    def back(self) -> None:
        s = self.session
        if s is not None and s.dirty and not self._confirm_discard:
            self._confirm_discard = True
            self.btn_back.setText("放弃改动并返回")
            self.lbl_msg.setText("还有没保存的改动 —— 想保留就点「保存」；再点一次左边按钮就丢掉这些改动回列表。")
            return
        self._confirm_discard = False
        self.btn_back.setText("← 世界列表")
        self.session = None
        if self._view is not None:
            self._view.set_session(None)
        self._refresh_hint()
        self.stack.setCurrentIndex(0)
        self.refresh_list()

    # ================================================================ 贴图
    def _load_textures(self) -> bool:
        """找一份原版方块贴图（Java 版本 jar 里自带），找不到就保持纯色。"""
        from core import textures as TEX

        dirs = []
        try:
            dirs.append(self.win.mc_dir())
        except Exception:  # noqa: BLE001
            pass
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        dirs.append(os.path.join(here, ".minecraft"))
        ver = ""
        try:
            ver = str(self.win.cfg.get("last_version") or "")
        except Exception:  # noqa: BLE001
            ver = ""
        for d in dirs:
            if not d or not os.path.isdir(d):
                continue
            try:
                pack = TEX.find_pack(d, prefer_version=ver)
            except Exception:  # noqa: BLE001
                pack = None
            if pack is not None:
                self.tex_pack = pack
                self.view.set_textures(pack)
                self.win.log(f"[地图编辑器] 贴图：{pack.jar_path}（{pack.block_texture_count()} 张方块图）",
                             "dim")
                return True
        self.tex_pack = None
        self.win.log("[地图编辑器] 没找到原版方块贴图，先用纯色方块显示", "dim")
        return False

    # ================================================================ 方块下拉框
    def _fill_block_combo(self, keep_value="__keep__") -> None:
        if keep_value == "__keep__":
            keep_value = self._block
        cand = self._choices + self._extra
        q = (self.ed_search.text() or "").strip().lower()
        if q:
            self._filtered = [(v, t) for (v, t) in cand
                              if q in str(v).lower() or q in str(t).lower()]
        else:
            self._filtered = list(cand)
        self.cb_block.blockSignals(True)
        self.cb_block.clear()
        for val, text in self._filtered:
            self.cb_block.addItem(text, val)
        idx = -1
        for i, (val, _t) in enumerate(self._filtered):
            if val == keep_value:
                idx = i
                break
        if idx < 0 and keep_value is not None:
            # 当前方块不在候选里（吸管吸到的命令方块、模组方块等）：置顶保留，
            # 绝不能悄悄换成列表第一项 —— 那正是「吸什么都变石头」的原因
            self._filtered.insert(0, (keep_value, ME.block_label(keep_value)))
            self.cb_block.insertItem(0, ME.block_label(keep_value), keep_value)
            idx = 0
        if idx < 0 and self._filtered:
            idx = 0
        self.cb_block.setCurrentIndex(idx)
        self.cb_block.blockSignals(False)
        if idx >= 0:
            val = self._filtered[idx][0]
            self._block = val
            if self._view is not None:
                self._view.set_block(val)
            self._update_swatch()

    def _on_block_changed(self, idx: int) -> None:
        if idx < 0:
            return
        val = self.cb_block.itemData(idx)
        if val is None:
            return
        self._block = val
        if self._view is not None:
            self._view.set_block(val)
        self._update_swatch()

    def _update_swatch(self) -> None:
        """当前方块的颜色小方块。"""
        col = ME.block_color(self._block)
        pal = self.win.pal
        if col is None:
            self.swatch.setStyleSheet(
                f"background: {pal['tone_inner']}; border: 1px solid {pal['inner_edge']}; border-radius: 4px;")
        else:
            r, g, b = col
            self.swatch.setStyleSheet(
                f"background: rgb({r},{g},{b}); border: 1px solid {pal['edge']}; border-radius: 4px;")

    def _set_current_block(self, value) -> None:
        """吸管：把当前方块换成吸取到的那个（列表里没有就插到最上面）。"""
        self.ed_search.blockSignals(True)
        self.ed_search.setText("")
        self.ed_search.blockSignals(False)
        if value not in [v for v, _t in self._choices]:
            if value not in [v for v, _t in self._extra]:
                self._extra.append((value, ME.block_label(value)))
        self._fill_block_combo(keep_value=value)
        self._block = value
        if self._view is not None:
            self._view.set_block(value)
        self._update_swatch()

    # ================================================================ 工具与操作
    def set_tool(self, key: str) -> None:
        if key not in self.tool_btns:
            return
        for k, b in self.tool_btns.items():
            b.setChecked(k == key)
        self._tool = key
        if self._view is not None:
            self._view.set_tool(key)
            self._view.setFocus()

    def _on_radius_changed(self, val: int) -> None:
        self._radius = int(val) - 1
        if self._view is not None:
            self._view.set_radius(self._radius)

    def _on_y_changed(self, val: int) -> None:
        self._y = int(val)
        if self._view is not None:
            self._view.set_y(self._y)
        self._on_hover(*self._pos_args())

    def _pos_args(self):
        if self.session is None or self._view is None:
            return (-1, -1, -1, None)
        v = self._view
        if v.hover is None:
            return (-1, -1, -1, None)
        hx, hz = v.hover
        return (hx, v.y, hz, self.session.get_block(hx, v.y, hz))

    def jump_ground(self) -> None:
        s = self.session
        if s is None:
            return
        v = self.view
        if v.hover is not None:
            x, z = v.hover
        else:
            x, z = v.block_at(QPointF(v.width() / 2.0, v.height() / 2.0))
        y = s.surface_y(x, z)
        if y is None:
            self.lbl_msg.setText("光标下面这一列没找到地表（区块没生成或者是空的）")
            return
        self.sp_y.setValue(y)

    def _on_hover(self, x: int, y: int, z: int, block) -> None:
        if x == -1 or y == -1 or self.session is None:
            self.lbl_hover.setText("把鼠标移到右边地图上看方块信息")
            return
        if block is None:
            what = "（这一格没生成 / 读不了）"
        else:
            what = ME.block_label(block)
        txt = f"X {x} · Y {y} · Z {z}\n{what}"
        if block is not None and ME.is_air(block):
            # 空气格会透出下面最近的方块，这里顺便告诉你是哪一格
            sb, sd = MapView._see_below(self.session, x, y, z)
            if sb is not None:
                txt += f"\n底下透出：{ME.block_label(sb)} · Y {y - sd}"
        self.lbl_hover.setText(txt)

    def _on_picked(self, block) -> None:
        if block is None or (isinstance(block, str) and ME.is_air(block)):
            self.lbl_msg.setText("这里没有方块（空气或未生成），吸不到东西")
            return
        self._set_current_block(block)
        self.lbl_msg.setText("已吸取：" + ME.block_label(block))

    def _on_selection_changed(self) -> None:
        sel = self.view.norm_selection()
        if sel is None:
            self.lbl_sel.setText("选区：无（切到「选区」工具，在地图上拖一个矩形）")
            return
        x0, z0, x1, z1 = sel
        w = x1 - x0 + 1
        h = z1 - z0 + 1
        if self._mode == "top":
            self.lbl_sel.setText(
                f"选区：X {x0}~{x1} · Z {z0}~{z1}（{w}×{h} 列 = {w * h} 根柱子，"
                f"整列 Y 到底）")
        else:
            self.lbl_sel.setText(f"选区：X {x0}~{x1} · Z {z0}~{z1}（{w}×{h} = {w * h} 格，Y={self.view.y}）")

    def _need_selection(self) -> tuple[int, int, int, int] | None:
        sel = self.view.norm_selection()
        if sel is None:
            self.lbl_msg.setText("先用「选区」工具在地图上拖一个矩形，再按填充 / 替换")
            return None
        return sel

    def fill_selection(self) -> None:
        s = self.session
        if s is None:
            return
        sel = self._need_selection()
        if sel is None:
            return
        x0, z0, x1, z1 = sel
        ys = self._sel_ys()
        if not ys:
            return
        whole = len(ys) > 1
        if whole:
            self.lbl_msg.setText(f"正在填充整根柱子（{len(ys)} 层 × {x1 - x0 + 1}×{z1 - z0 + 1} 格）…")
            QApplication.processEvents()
        n = 0
        try:
            for yy in ys:
                n += s.fill(x0, z0, x1, z1, yy, self.view.block)
        except ME.MapError as e:
            self.lbl_msg.setText(f"填充失败：{e}")
            return
        self.view._top_cache.clear()
        self.view.update()
        self._after_edit()
        where = f"整根柱子 Y {ys[0]}~{ys[-1]}" if whole else f"Y={ys[0]}"
        if n:
            self.lbl_msg.setText(f"已填充 {n} 格：" + ME.block_label(self.view.block) + f"（{where}）")
        else:
            self.lbl_msg.setText("选区里本来就已经全是这种方块了，没改东西")

    def replace_selection(self) -> None:
        s = self.session
        if s is None:
            return
        sel = self._need_selection()
        if sel is None:
            return
        src = self.cb_src.currentData()
        dst = self.view.block
        if src is None:
            self.lbl_msg.setText("先在「只替换这种方块」里选一种要换掉的方块")
            return
        if src == dst:
            self.lbl_msg.setText("「被替换的方块」和「当前方块」是同一种，换了等于没换")
            return
        x0, z0, x1, z1 = sel
        ys = self._sel_ys()
        if not ys:
            return
        whole = len(ys) > 1
        if whole:
            self.lbl_msg.setText(f"正在替换整根柱子（{len(ys)} 层）…")
            QApplication.processEvents()
        n = 0
        try:
            for yy in ys:
                n += s.replace(x0, z0, x1, z1, yy, src, dst)
        except ME.MapError as e:
            self.lbl_msg.setText(f"替换失败：{e}")
            return
        self.view._top_cache.clear()
        self.view.update()
        self._after_edit()
        where = f"整根柱子 Y {ys[0]}~{ys[-1]}" if whole else f"Y={ys[0]}"
        if n:
            self.lbl_msg.setText(f"已把 {n} 格「{ME.block_label(src)}」换成「{ME.block_label(dst)}」（{where}）")
        else:
            self.lbl_msg.setText(f"选区里没有「{ME.block_label(src)}」，没改东西")

    def clear_selection(self) -> None:
        self.view.clear_selection()
        self.view.setFocus()

    def undo(self) -> None:
        s = self.session
        if s is None:
            return
        n = s.undo()
        if not n:
            self.lbl_msg.setText("没有可以撤销的改动了")
            return
        self.view.update()
        self._after_edit()
        self.lbl_msg.setText(f"撤销了一步（{n} 格）")

    def redo(self) -> None:
        s = self.session
        if s is None:
            return
        n = s.redo()
        if not n:
            self.lbl_msg.setText("没有可以重做的改动了")
            return
        self.view.update()
        self._after_edit()
        self.lbl_msg.setText(f"重做了一步（{n} 格）")

    def _after_edit(self) -> None:
        s = self.session
        if s is None:
            return
        self.btn_undo.setEnabled(s.can_undo())
        self.btn_redo.setEnabled(s.can_redo())
        self.lbl_dirty.setText("● 有没保存的改动" if s.dirty else "")
        if not s.dirty:
            self._confirm_discard = False
            self.btn_back.setText("← 世界列表")

    def save(self) -> bool:
        s = self.session
        if s is None:
            return False
        if not s.dirty:
            self.lbl_msg.setText("还没有改动，不用保存")
            return False
        self.lbl_msg.setText("正在保存…（大会先备份再写）")
        QApplication.processEvents()
        try:
            info = s.save()
        except ME.MapError as e:
            self.lbl_msg.setText(f"没保存：{e}")
            self.win.log(f"[地图编辑器] 保存失败：{e}", "err")
            self.win.status.setText(f"地图没保存：{e}")
            return False
        except Exception as e:  # noqa: BLE001 — 写盘异常也要说清楚，不能让界面卡死
            self.lbl_msg.setText(f"没保存（意外错误）：{e}")
            self.win.log(f"[地图编辑器] 保存失败：{e}", "err")
            return False
        if info.get("platform") == "java":
            msg = (f"已保存 {info['chunks']} 个区块 → {'、'.join(info['regions'])}"
                   "（改前已备份成 .bak 文件）")
        else:
            msg = (f"已保存 {info['keys']} 个子区块 → 新日志 {os.path.basename(info['log'])}"
                   "（db 已整份备份）")
        self.lbl_msg.setText(msg)
        self.win.log(f"[地图编辑器] {s.title}：{msg}", "ok")
        self.win.status.setText(f"地图已保存：{s.title}")
        self.view.update()
        self._after_edit()
        return True

    # ================================================================ 刷进游戏
    def apply_to_game(self) -> None:
        """把本次改动导出成行为包函数，再让游戏自己执行 /function。

        顺序很重要：先把改动落盘（保证磁盘和游戏说的是同一件事），再生成函数，
        最后才把窗口抢到前台敲键盘 —— 万一中途失败，存档也已经是保存好的状态。
        """
        s = self.session
        if s is None:
            return
        if s.platform == "java":
            self._apply_java(s)
            return
        if not s.changes:
            self.lbl_msg.setText("还没有改动可以刷进游戏")
            return
        if s.dirty:
            if not self.save():
                return
        try:
            runs = mcfunc.write_changes(s.world_dir, s.changes)
        except Exception as e:  # noqa: BLE001
            self.lbl_msg.setText(f"生成函数失败：{e}")
            self.win.log(f"[地图编辑器] 生成函数失败：{e}", "err")
            return
        if not runs:
            self.lbl_msg.setText("没有可执行的命令")
            return
        try:
            new_reg = mcfunc.register_pack(s.world_dir)
        except Exception as e:  # noqa: BLE001
            self.lbl_msg.setText(f"写世界行为包配置失败：{e}")
            self.win.log(f"[地图编辑器] 注册行为包失败：{e}", "err")
            return
        n = len(s.changes)
        if new_reg:
            self.lbl_msg.setText(
                f"已生成 {len(runs)} 个函数、共 {n} 格，并首次启用「MorningLauncher 编辑桥」行为包。"
                "这一步必须回主菜单重进一次世界才生效 —— 重进后再点一次这个按钮。")
            self.win.log("[地图编辑器] 行为包已注册，需要重进世界一次", "warn")
            return
        self.lbl_msg.setText(f"正在把 {n} 格刷进游戏（{len(runs)} 条命令）…")
        QApplication.processEvents()
        # 先 /reload 让游戏重新读行为包里的函数文件，否则跑的还是上一轮的内容
        res = winkey.send_commands(["/reload"] + runs, per_cmd_delay=1.7, wait_first=0.55)
        if not res["ok"]:
            self.lbl_msg.setText(
                f"{res['error']}。函数已写好，回到游戏里手动执行：/reload → {runs[0]}"
                + (f" … 共 {len(runs)} 条" if len(runs) > 1 else ""))
            self.win.log(f"[地图编辑器] 刷进游戏失败：{res['error']}", "warn")
            return
        self.lbl_msg.setText(
            f"已把 {n} 格刷进游戏（发了 {res['sent']} 条命令）。游戏里就站在改动附近的话，"
            "现在就能看见变化。")
        self.win.log(f"[地图编辑器] 已刷进游戏：{n} 格 / {res['sent']} 条命令", "ok")
        self.win.status.setText(f"地图改动已刷进游戏：{s.title}")
        s.changes.clear()
        self._after_edit()

    def _apply_java(self, s) -> None:
        """Java 版：走游戏里那个 Fabric 模组开的本地端口，直接改内存里的世界。

        好处是游戏不用退出、不用重进世界、也不用保存 —— 画完立刻能看见。
        """
        if not s.changes:
            self.lbl_msg.setText("还没有改动可以刷进游戏")
            return
        pong = liveedit.ping()
        if not pong:
            self.lbl_msg.setText(
                "连不上游戏里的实时编辑端口（127.0.0.1:25588）。检查："
                "① 启动器里选的实例装了 MorningLauncher 实时编辑模组（ml_liveedit）；"
                "② 游戏已经进入世界（在主菜单时端口是关的）。")
            self.win.log("[地图编辑器] Java 实时编辑：端口没开", "warn")
            return
        n = len(s.changes)
        self.lbl_msg.setText(f"正在把 {n} 格推进游戏…")
        QApplication.processEvents()
        try:
            sent = liveedit.push(s.changes)
        except liveedit.LiveEditError as e:
            self.lbl_msg.setText(f"游戏那边拒了：{e}")
            self.win.log(f"[地图编辑器] 实时编辑失败：{e}", "err")
            return
        except OSError as e:
            self.lbl_msg.setText(f"发送失败：{e}。游戏还开着吗？")
            self.win.log(f"[地图编辑器] 实时编辑失败：{e}", "err")
            return
        self.lbl_msg.setText(
            f"已把 {sent} 格推进正在运行的存档（{pong}）。游戏里走回去就能看见，"
            "区块会自己刷新；不用退出，也不用保存。")
        self.win.log(f"[地图编辑器] 实时编辑：{sent} 格已推进游戏", "ok")
        self.win.status.setText(f"改动已实时刷进游戏：{s.title}")
        s.changes.clear()
        self._after_edit()

    # ================================================================ 转发
    def apply_theme(self) -> None:
        if self._view is not None:
            self._view.apply_theme()
        self.win.style_widgets(self)
        for b in self.tool_btns.values():
            try:
                b.restyle()
            except RuntimeError:
                pass
        self._update_swatch()

    def set_platform(self, platform: str) -> None:
        """上方切了 Java / 基岩：编辑器里没改东西就退回列表并换成对应存档目录。"""
        if self.session is not None:
            if self.session.dirty:
                return
            self.session = None
            if self._view is not None:
                self._view.set_session(None)
            self._refresh_hint()
            self._confirm_discard = False
            self.btn_back.setText("← 世界列表")
        if self.stack.currentIndex() != 0:
            self.stack.setCurrentIndex(0)
        self.refresh_list()