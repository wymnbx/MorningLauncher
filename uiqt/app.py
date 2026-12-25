"""ML 的 Qt 界面（真 alpha 玻璃 + 明暗分层）。业务全走 core/。

跑法：
    python uiqt/app.py              开窗口
    python uiqt/app.py --shot       不开窗口，抓启动/下载/设置三张图
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import zipfile

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJ not in sys.path:
    sys.path.insert(0, PROJ)

import PySide6
from PySide6.QtCore import (QEasingCurve, QEvent, QObject, QParallelAnimationGroup,
                            QPoint, QPointF, QPropertyAnimation, QRect, QRectF, QSize, Qt, QTimer,
                            Signal, qVersion)
from PySide6.QtGui import (QColor, QFont, QIcon, QImage, QPainter, QPainterPath, QPen,
                           QPixmap, QPolygonF, QRadialGradient)
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QCompleter, QDialog,
                               QFileDialog,
                               QFrame, QGraphicsOpacityEffect, QGridLayout, QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QPlainTextEdit,
                               QProgressBar, QPushButton,
                               QRadioButton, QScrollArea, QSizePolicy, QSlider,
                               QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

PSIDE_VER = getattr(PySide6, "__version__", "6.x")

from core import (accounts, bedrock, catalog, doctor, download, dropdetect, gameopts,
                  gamedata, hotcache, instances, inv, items, javaruntime, jre,
                  launcher_java, loaders, paths, thumbs, update as appupdate,
                  winwait, worldedit, worlds)
from core.worldedit import DIFFICULTIES, GAMEMODES, RULES
from core import config as core_config

# ---------------------------------------------------------------- 配色
# 四层各不同色，不靠透明度分家：底(冷灰/近黑) → 侧栏 → 页(淡) → 页里的块(最亮/最实)
LIGHT = dict(
    base="#dfe5ee", page="#ffffff", tone_page="#ffffff", tone_card="#f8fbfe",
    tone_nav="#c9d4e3", tone_inner="#eff4fa", tone_widget="#ffffff",
    text="#090c11", dim="#333c4b", faint="#6b7484",
    edge="rgba(15,20,30,0.16)", inner_edge="rgba(20,30,50,0.11)",
    accent="#f0902e", accent_fg="#ffffff", shadow=0.26, wall=14,
)
DARK = dict(
    base="#05070a", page="#0a0d11", tone_page="#161b23", tone_card="#1a2028",
    tone_nav="#1f252e", tone_inner="#232b36", tone_widget="#2c3440",
    text="#ffffff", dim="#c9d2e0", faint="#939cab",
    edge="rgba(255,255,255,0.16)", inner_edge="rgba(255,255,255,0.12)",
    accent="#ffa64d", accent_fg="#160e05", shadow=0.85, wall=24,
)

# 半透明档：壁纸越透出来的百分比越高；内层永远比外层实，字才读得清
BASE_ALPHA = {"page": 0.42, "card": 0.70, "nav": 0.82, "inner": 0.87}
BASE_GAIN = {"page": 0.52, "card": 0.26, "nav": 0.16, "inner": 0.12}
# 「玻璃全透」档：整窗一层玻璃，page 就是窗口那一块，壁纸从这里透进来
FULL_A = {"page": 0.56, "card": 0.80, "nav": 0.90, "inner": 0.95}

KINDS = [("mod", "模组"), ("modpack", "整合包"), ("resourcepack", "资源包"),
         ("shader", "光影"), ("world", "地图 / 附加包")]

# 列表每页条数（内容搜索 / 基岩 GDK）
DL_PAGE = 24
GD_PAGE = 30

SLIDER_CSS = """
QSlider { min-height: 22px; }
QSlider::groove:horizontal { height: 6px; border-radius: 3px; background: rgba(128,138,155,0.28); }
QSlider::sub-page:horizontal { height: 6px; border-radius: 3px; background: %ACCENT%; }
QSlider::add-page:horizontal { height: 6px; border-radius: 3px; background: rgba(128,138,155,0.28); }
QSlider::handle:horizontal { width: 16px; height: 16px; margin: -6px 0; border-radius: 8px;
                            background: #ffffff; border: 3px solid %ACCENT%; }
QSlider::handle:horizontal:hover { border: 3px solid %ACCENT2%; background: %ACCENT2%; }
QSlider::handle:horizontal:pressed { background: %ACCENT%; }
"""


def rgba(hex_color, alpha: float) -> str:
    c = hex_color if isinstance(hex_color, QColor) else QColor(hex_color)
    return (f"rgba({c.red()},{c.green()},{c.blue()},"
            f"{int(round(max(0.0, min(1.0, alpha)) * 255))})")


def shade(hex_color: str, k: float) -> str:
    """k>0 往白里提亮，k<0 往黑里压暗（0.1 ≈ 一成），给 hover / pressed 用。"""
    c = QColor(hex_color)
    if k >= 0:
        r, g, b = (v + (255 - v) * k for v in (c.red(), c.green(), c.blue()))
    else:
        r, g, b = (v * (1.0 + k) for v in (c.red(), c.green(), c.blue()))
    return QColor(int(r), int(g), int(b)).name()


class Bus(QObject):
    scanDone = Signal(object, object, object)
    line = Signal(str, str)
    exited = Signal(int)
    hits = Signal(object, object)          # hits, kind
    versions = Signal(object, str)        # rows, project
    icon = Signal(str, str)               # path, url
    worldsList = Signal(object)
    stats = Signal(str, object)           # vid, stats dict
    account = Signal(object, str)         # rec, err
    device = Signal(str, str)             # user_code, url
    jvDone = Signal(object, str)          # rows, err
    jvOpts = Signal(object, object, str)  # mc, opts dict, err
    task = Signal(str, int, str)          # name, pct, text（"" -> 清空）
    preHits = Signal(object, str)         # {"plat","src","kind","hits","total"} 或 {"done":True}
    gdRows = Signal(object, str)          # rows, err
    gdkDone = Signal(bool, str, object)   # ok, msg, info
    pcDone = Signal(str, bool, str)       # 动作(host/join), ok, msg（PaperConnect 后台线程回主线程用）
    updDone = Signal(object, bool)        # 检查更新结果 dict, 是否手动点的
    updProg = Signal(object)              # (已下载字节, 总字节)
    updReady = Signal(object)             # 下载/替换结果 dict(ok, bat/msg/path)


class DropHint(QWidget):
    """拖文件进来时盖一层虚线提示，松手就没。"""

    def __init__(self, win: "ML"):
        super().__init__(win)
        self.win = win
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setVisible(False)
        self.lab = QLabel("", self)
        self.lab.setAlignment(Qt.AlignCenter)
        self.lab.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.lab.setWordWrap(True)

    def show_hint(self, text: str) -> None:
        pal, r = self.win.pal, max(8, self.win.radius)
        self.lab.setStyleSheet(
            f"QLabel {{ background: {rgba(pal['accent'], 0.92)};"
            f" color: {pal['accent_fg']}; border: none; border-radius: {r + 2}px;"
            f" font-family: 'Microsoft YaHei UI'; font-size: 13pt; font-weight: bold;"
            f" padding: 18px 26px; }}")
        self.lab.setText(text)
        self.lab.adjustSize()
        self.setGeometry(self.win.rect())
        self.lab.move(max(0, (self.width() - self.lab.width()) // 2),
                      max(0, (self.height() - self.lab.height()) // 2))
        self.raise_()
        self.show()

    def paintEvent(self, ev) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, 40))
        pen = QPen(QColor(self.win.pal["accent"]))
        pen.setWidth(3)
        pen.setStyle(Qt.DashLine)
        p.setPen(pen)
        p.drawRoundedRect(self.rect().adjusted(8, 8, -8, -8), 16, 16)


class Backdrop(QWidget):
    """整窗底板：壁纸 + 压暗 + 一层玻璃 + 圆角裁切，窗外四角是透明的。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pm = QPixmap()
        self._dim = 45
        self._flat = QColor("#f2f5f9")
        self._r = 0
        self._glass = QColor(255, 255, 255, 130)
        self._edge = QColor(0, 0, 0, 34)

    def setup(self, path: str, dim: int, flat: str) -> None:
        self._pm = QPixmap(path) if path and os.path.isfile(path) else QPixmap()
        self._dim = max(0, min(90, int(dim)))
        self._flat = QColor(flat)
        self._cache_size = None
        self.update()

    def set_frame(self, radius: int, glass: QColor, edge: QColor) -> None:
        """窗口圆角半径 + 整窗玻璃色（含 alpha）+ 描边色。"""
        self._r = max(0, int(radius))
        self._glass = QColor(glass)
        self._edge = QColor(edge)
        self.update()

    def image(self) -> QImage | None:
        if self._pm.isNull() or self.width() <= 0:
            return None
        if getattr(self, "_cache_size", None) != (self.width(), self.height()):
            scaled = self._pm.scaled(self.size(), Qt.KeepAspectRatioByExpanding,
                                     Qt.SmoothTransformation)
            ox = (scaled.width() - self.width()) // 2
            oy = (scaled.height() - self.height()) // 2
            self._cache = scaled.copy(ox, oy, self.width(), self.height()).toImage()
            self._cache_size = (self.width(), self.height())
        return self._cache

    def paintEvent(self, ev) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = self._r
        box = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(box, r, r)
        p.setClipPath(path)
        p.fillRect(self.rect(), self._flat)
        img = self.image()
        if img is not None:
            p.setRenderHint(QPainter.SmoothPixmapTransform, True)
            p.drawImage(0, 0, img)
            p.fillRect(self.rect(), QColor(0, 0, 0, int(self._dim / 100 * 255)))
        # 壁纸透多少全看这一层：整窗共用一块玻璃，页和标题栏才是一体的
        p.fillRect(self.rect(), self._glass)
        if r:
            p.setClipping(False)
            pen = QPen(self._edge)
            pen.setWidth(1)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(box, r, r)


def square_pix(path: str, size: int) -> QPixmap | None:
    """按中心正方形裁一刀再缩放：世界图标大多是横图，直接按比例缩小会变成一条。"""
    if not path:
        return None
    pm = QPixmap(str(path))
    if pm.isNull():
        return None
    side = min(pm.width(), pm.height())
    if side <= 0:
        return None
    pm = pm.copy((pm.width() - side) // 2, (pm.height() - side) // 2, side, side)
    return pm.scaled(size, size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)


class Card(QFrame):
    """扁平面板：只有底色 + 1px 边 + 圆角，没有阴影也没有渐变。"""

    def __init__(self, win: "ML", radius: int | None = None, tier: str = "card",
                 parent=None):
        super().__init__(parent)
        self.win = win
        self.tier = tier
        self.setObjectName("glassCard")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._radius = radius
        win.cards.append(self)
        # 控件被 Qt 删掉以后还留在 win.cards 里，下次 apply_all 会撞
        # RuntimeError: Internal C++ object (Card) already deleted；销毁时自己摘掉
        self.destroyed.connect(self._forget)
        self.restyle()

    def _forget(self, *_a) -> None:
        try:
            self.win.cards.remove(self)
        except (ValueError, AttributeError):
            pass

    def restyle(self) -> None:
        win = self.win
        # 有些面板不再是「一块板」，而是直接坐在整窗玻璃上（页、标题栏、底栏）
        if self.tier in ("clear", "page"):
            self.setStyleSheet("QFrame#glassCard { background: transparent; border: none; }")
            return
        r = win.radius if self._radius is None else win.radius_for(self._radius)
        a = win.tier_alpha(self.tier)
        tone = win.pal.get(f"tone_{self.tier}") or win.pal["tone_page"]
        edge = win.pal["edge"] if self.tier in ("card", "nav") else win.pal["inner_edge"]
        self.setStyleSheet(
            f"QFrame#glassCard {{ background: {rgba(tone, a)};"
            f" border: 1px solid {edge}; border-radius: {r}px; }}")


class L(QLabel):
    """透明文字：只有字，没有底色，也没有投影。"""

    def __init__(self, text: str, role: str = "text", size: int = 10,
                 bold: bool = False, parent=None):
        super().__init__(text, parent)
        self.role = role
        self.setFont(QFont("Microsoft YaHei UI", size, QFont.Bold if bold else QFont.Normal))
        self.setStyleSheet("background: transparent; border: none;")


class Btn(QPushButton):
    def __init__(self, win: "ML", text: str, style: str = "ghost", parent=None,
                 small: bool = False):
        super().__init__(text, parent)
        self.win = win
        self.style_kind = style           # ghost / accent / soft
        big = style == "accent" and not small
        self.setFont(QFont("Microsoft YaHei UI", 13 if big else 10,
                           QFont.Bold if style == "accent" else QFont.Normal))
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(44 if big else 30)
        self.setMinimumWidth(64)
        # 弹窗（QDialog）不是 ML，没有 pal / btns；以前无脑 append 会抛
        # AttributeError: 'QDialog' object has no attribute 'btns'
        self._themed = hasattr(win, "pal") and hasattr(win, "btns")
        if self._themed:
            win.btns.append(self)
            self.destroyed.connect(self._forget)
            self.restyle()

    def _forget(self, *_a) -> None:
        try:
            self.win.btns.remove(self)
        except (ValueError, AttributeError):
            pass

    def restyle(self) -> None:
        if not getattr(self, "_themed", True):
            return
        pal, a, r = self.win.pal, self.win.alpha, self.win.radius
        acc = pal["accent"]
        if self.style_kind == "accent":
            self.setStyleSheet(
                f"QPushButton {{ background: {acc}; color: {pal['accent_fg']};"
                f" border: none; border-radius: {max(2, r - 4)}px; font-weight: bold; }}"
                f"QPushButton:hover {{ background: {shade(acc, 0.10)}; }}"
                f"QPushButton:pressed {{ background: {shade(acc, -0.12)}; }}"
                f"QPushButton:disabled {{ background: rgba(128,138,155,0.35);"
                f" color: {pal['faint']}; }}")
        elif self.style_kind == "soft":
            self.setStyleSheet(
                f"QPushButton {{ background: {rgba(pal['tone_widget'], min(1.0, a + 0.22))};"
                f" color: {pal['text']}; border: 1px solid {pal['inner_edge']};"
                f" border-radius: {max(2, r - 8)}px; padding: 4px 12px; }}"
                f"QPushButton:hover {{ background: {rgba(pal['tone_widget'], 1.0)};"
                f" border: 1px solid {rgba(acc, 0.55)}; }}"
                f"QPushButton:pressed {{ background: {rgba(acc, 0.18)}; }}")
        else:
            self.setStyleSheet(
                f"QPushButton {{ background: transparent; color: {pal['dim']};"
                f" border: 1px solid {pal['inner_edge']};"
                f" border-radius: {max(2, r - 8)}px; padding: 4px 12px; }}"
                f"QPushButton:hover {{ background: {rgba(pal['tone_widget'], min(1.0, a + 0.14))};"
                f" color: {pal['text']}; border: 1px solid {rgba(acc, 0.45)}; }}"
                f"QPushButton:pressed {{ background: {rgba(acc, 0.16)}; }}")


def nav_glyph(kind: str, color: str, size: int = 44) -> QPixmap:
    """侧栏图标：自己在 24×24 的坐标里画线稿，单色（跟着主题变），不用 emoji 的彩色图。"""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    k = size / 24.0
    p.scale(k, k)
    pen = QPen(QColor(color))
    pen.setWidthF(1.9)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    if kind == "play":                       # 火箭换成一个实心三角：干净、单色
        p.setBrush(QColor(color))
        p.setPen(Qt.NoPen)
        p.drawPolygon(QPolygonF([QPointF(9, 5.5), QPointF(19, 12), QPointF(9, 18.5)]))
    elif kind == "box":                      # 实例：一个立方体
        p.drawRect(5, 9, 9.5, 9)
        p.drawPolyline([QPointF(5, 9), QPointF(9.5, 5), QPointF(19, 5), QPointF(14.5, 9)])
        p.drawPolyline([QPointF(14.5, 9), QPointF(19, 5), QPointF(19, 14), QPointF(14.5, 18)])
    elif kind == "grid":                     # 内容：四宫格
        for x in (4.5, 13):
            for y in (4.5, 13):
                p.drawRect(x, y, 6.5, 6.5)
    elif kind == "download":                 # 下载：箭头落进托盘
        p.drawLine(QPointF(12, 4), QPointF(12, 13.5))
        p.drawPolyline([QPointF(7.5, 9.5), QPointF(12, 14.5), QPointF(16.5, 9.5)])
        p.drawPolyline([QPointF(5, 17), QPointF(5, 19.5), QPointF(19, 19.5), QPointF(19, 17)])
    elif kind == "user":                     # 账号：头 + 肩
        p.drawEllipse(QPointF(12, 8.5), 3.6, 3.6)
        p.drawPolyline([QPointF(4.8, 19.5), QPointF(4.8, 17.5),
                        QPointF(8.5, 14.6), QPointF(15.5, 14.6),
                        QPointF(19.2, 17.5), QPointF(19.2, 19.5)])
    elif kind == "gear":                     # 设置：小圆 + 八根齿
        p.drawEllipse(QPointF(12, 12), 3.1, 3.1)
        p.drawEllipse(QPointF(12, 12), 7.0, 7.0)
        for i in range(8):
            a = i * math.pi / 4
            p.drawLine(QPointF(12 + math.cos(a) * 7.0, 12 + math.sin(a) * 7.0),
                       QPointF(12 + math.cos(a) * 9.4, 12 + math.sin(a) * 9.4))
    elif kind == "globe":                    # 联机：球 + 经线 + 纬线
        p.drawEllipse(QPointF(12, 12), 8, 8)
        p.drawEllipse(QPointF(12, 12), 3.6, 8)
        p.drawLine(QPointF(4.2, 12), QPointF(19.8, 12))
    elif kind == "sparkle":                  # 额外功能：四角星
        p.setBrush(QColor(color))
        p.setPen(Qt.NoPen)
        p.drawPolygon(QPolygonF([QPointF(12, 3), QPointF(14.2, 9.8), QPointF(21, 12),
                                 QPointF(14.2, 14.2), QPointF(12, 21), QPointF(9.8, 14.2),
                                 QPointF(3, 12), QPointF(9.8, 9.8)]))
    elif kind == "list":                     # 日志：三行
        p.drawLine(QPointF(5, 7), QPointF(19, 7))
        p.drawLine(QPointF(5, 12), QPointF(19, 12))
        p.drawLine(QPointF(5, 17), QPointF(14, 17))
    p.end()
    return pm


class NavBtn(QPushButton):
    """侧栏按钮：上面一个卡通图标，下面一行字。"""

    def __init__(self, win: "ML", text: str, icon: str = "", parent=None):
        super().__init__("", parent)
        self.win = win
        self.kind = icon
        self.setCursor(Qt.PointingHandCursor)
        self.setCheckable(True)
        self.size_px = 40
        self.setFixedSize(self.size_px, self.size_px)
        self.setToolTip(text)          # 圆形按钮放不下四个字，名字放悬停提示里
        self.setIconSize(QSize(self.size_px - 14, self.size_px - 14))
        self.toggled.connect(self._sync_fg)

    def _icons(self) -> None:
        pal = self.win.pal
        # State.On = 选中（橙底白线），State.Off = 平时（深色线）：勾选状态一变，Qt 自动换图
        ic = QIcon()
        for state, color in ((QIcon.State.Off, pal["text"]),
                             (QIcon.State.On, pal["accent_fg"])):
            ic.addPixmap(nav_glyph(self.kind, color, self.size_px), QIcon.Normal, state)
        self.setIcon(ic)

    def _sync_fg(self, *_a) -> None:
        self._icons()

    def restyle(self) -> None:
        pal = self.win.pal
        acc = pal["accent"]
        half = self.size_px // 2          # 圆角取一半边长 = 正圆
        base = rgba(pal["tone_nav"], 0.9 if self.win.pal is LIGHT else 0.72)
        self.setStyleSheet(
            f"QPushButton {{ background: {base};"
            f" border: 1px solid {pal['inner_edge']};"
            f" border-radius: {half}px; padding: 0; }}"
            f"QPushButton:hover {{ background: {rgba(pal['tone_nav'], 1.0)};"
            f" border: 1px solid {rgba(acc, 0.55)}; }}"
            f"QPushButton:checked {{ background: {acc};"
            f" border: 1px solid {shade(acc, -0.14)}; }}")
        self._sync_fg()


NAV = [("启动", "launch", "play"), ("实例", "instances", "box"),
       ("内容", "content", "grid"), ("下载", "download", "download"),
       ("账号", "account", "user"), ("设置", "settings", "gear"),
       ("联机", "link", "globe"), ("额外功能", "extras", "sparkle"),
       ("日志", "log", "list")]
CONTENT_NAV = 2
LINK_NAV = 6
EXTRAS_NAV = 7

# 换页动效：全局开关 + 标准时长（毫秒）。设置页「页面转场」改的就是这两个值。
ANIM = {"on": True, "ms": 190}


class SmoothStack(QStackedWidget):
    """换页不再硬切：新页从 0 淡到 1，同时顺着点击方向横移十来像素就位。

    三条保命规矩：
    1. 窗口还没显示、页不可见、动效关掉 → 一律直接切，启动不会被拖慢；
    2. 每次切换先把上一段动画收干净（去特效、把页摆正），连点导航不会留半透明残影；
    3. 只动 opacity 和平移，不缩放、不重排内部布局，页里的滚动位置不会被重置。
    """

    def __init__(self, parent=None, scale: float = 1.0, slide: int = 14):
        super().__init__(parent)
        self._scale = float(scale)
        self._slide = int(slide)
        self._grp: QParallelAnimationGroup | None = None
        self._anim_page: QWidget | None = None

    # ---------------------------------------------------------------- 内部
    def _dur_ms(self) -> int:
        if not ANIM.get("on", True):
            return 0
        try:
            ms = int(ANIM.get("ms") or 190)
        except (TypeError, ValueError):
            ms = 190
        return max(0, int(ms * self._scale))

    def _tidy(self, extra: QWidget | None = None) -> None:
        """收掉动画留下的临时状态：停动画、去特效、把页摆回 layout 给的位置。"""
        grp, self._grp = self._grp, None
        if grp is not None:
            try:
                grp.stop()
                grp.deleteLater()
            except RuntimeError:
                pass
        page, self._anim_page = self._anim_page, None
        try:
            cur = self.currentWidget()
        except RuntimeError:
            cur = None
        for w in (page, extra, cur):
            if w is None:
                continue
            try:
                if w.graphicsEffect() is not None:
                    w.setGraphicsEffect(None)
            except RuntimeError:
                continue
            try:
                if w.geometry() != self.rect():
                    w.setGeometry(self.rect())
            except RuntimeError:
                continue

    def _finish(self, page) -> None:
        if page is not self._anim_page:
            return          # 已经被后来那次切换接管了
        self._tidy()

    def _play(self, prev: int, idx: int, start_op: float = 0.0) -> None:
        ms = self._dur_ms()
        try:
            page = self.widget(idx)
        except RuntimeError:
            return
        if page is None or ms <= 0:
            return
        if not self.isVisible() or self.width() < 48 or self.height() < 48:
            return
        if not page.isVisible():
            return
        rect = self.rect()
        dx = 0 if prev < 0 else (self._slide if idx > prev else -self._slide)
        self._run(page, rect.translated(dx, 0), start_op, ms)

    def _run(self, page, start_rect, start_op: float, ms: int) -> None:
        rect = self.rect()
        try:
            page.setGeometry(start_rect)
            fx = QGraphicsOpacityEffect(page)
            fx.setOpacity(float(start_op))
            page.setGraphicsEffect(fx)
            a_op = QPropertyAnimation(fx, b"opacity", self)
            a_op.setDuration(ms)
            a_op.setStartValue(float(start_op))
            a_op.setEndValue(1.0)
            a_op.setEasingCurve(QEasingCurve.OutCubic)
            a_geo = QPropertyAnimation(page, b"geometry", self)
            a_geo.setDuration(ms)
            a_geo.setStartValue(start_rect)
            a_geo.setEndValue(rect)
            a_geo.setEasingCurve(QEasingCurve.OutCubic)
            grp = QParallelAnimationGroup(self)
            grp.addAnimation(a_op)
            grp.addAnimation(a_geo)
        except RuntimeError:
            return
        self._grp = grp
        self._anim_page = page
        grp.finished.connect(lambda p=page: self._finish(p))
        grp.start()

    # ---------------------------------------------------------------- 对外
    def flash(self, start_op: float = 0.35, ms: int | None = None, rise: int = 8) -> None:
        """页面没换、只是内容整体重画（Java/基岩互切那种）：原地淡入 + 轻微上移。"""
        try:
            page = self.currentWidget()
        except RuntimeError:
            return
        if page is None:
            return
        dur = self._dur_ms() if ms is None else max(0, int(ms))
        if dur <= 0 or not self.isVisible() or self.width() < 48 or self.height() < 48:
            return
        self._tidy()
        self._run(page, self.rect().translated(0, int(rise)), start_op, dur)

    def setCurrentIndex(self, idx: int) -> None:  # noqa: N802
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            return
        try:
            if idx < 0 or idx >= self.count():
                return
            prev = self.currentIndex()
        except RuntimeError:
            return
        if idx == prev:
            self._tidy()
            return
        self._tidy()
        QStackedWidget.setCurrentIndex(self, idx)
        self._play(prev, idx)

    def setCurrentWidget(self, w) -> None:  # noqa: N802
        try:
            i = self.indexOf(w)
        except (RuntimeError, TypeError):
            i = -1
        if i >= 0:
            self.setCurrentIndex(i)



class PageShell(QWidget):
    """一页里套了几个子页（比如联机：Java 陶瓦 / 基岩 PaperConnect）。

    `pages` 里的东西换主题时要能被统一叫一下 apply_theme，所以外壳自己也实现一份。
    """

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.shell_pages: list = []

    def add_shell_page(self, w):
        self.shell_pages.append(w)
        return w

    def apply_theme(self) -> None:
        for w in list(self.shell_pages):
            try:
                w.apply_theme()
            except (AttributeError, RuntimeError):
                pass


def combo_css(pal: dict, a: float, radius: int) -> str:
    return (f"QComboBox {{ background: {rgba(pal['tone_widget'], min(1.0, a + 0.18))};"
            f" color: {pal['text']}; border: 1px solid {pal['edge']};"
            f" border-radius: {radius}px; padding: 4px 10px; min-height: 22px; }}"
            f"QComboBox:hover {{ background: {rgba(pal['tone_widget'], min(1.0, a + 0.30))}; }}"
            f"QComboBox::drop-down {{ border: none; width: 18px; }}"
            f"QComboBox QAbstractItemView {{ background: {pal['page']}; color: {pal['text']};"
            f" border: 1px solid {pal['edge']}; outline: none; padding: 2px; }}")


class GlassDialog(QDialog):
    """无系统边框的玻璃小窗：和主窗同一套圆角 / 底色 / 主题，标题栏可拖动。

    以前这类小窗是普通 QDialog + 实色 dialog_qss，深色主题下就是一块纯黑，
    跟半透明的主窗完全两个画风。这里换成透明底 + Card 外壳。
    """

    def __init__(self, win: "ML", title: str, width: int, height: int):
        super().__init__(win)
        self.win = win
        self.title = title
        self.setWindowTitle(title)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint
                            | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setStyleSheet("background: transparent;")
        self.resize(width, height)
        self._drag = None
        shell = QVBoxLayout(self)
        shell.setContentsMargins(0, 0, 0, 0)
        self.card = Card(win, None, tier="card", parent=self)
        shell.addWidget(self.card)
        body = QVBoxLayout(self.card)
        body.setContentsMargins(14, 10, 14, 12)
        body.setSpacing(8)
        self.body = body
        head = QHBoxLayout()
        head.setSpacing(6)
        self.title_lab = win.lab(title, "text", 11, True)
        head.addWidget(self.title_lab, 1)
        self.btn_x = Btn(win, "×", "ghost", parent=self.card, small=True)
        self.btn_x.setFont(QFont("Microsoft YaHei UI", 12))
        self.btn_x.setFixedWidth(30)
        self.btn_x.setMinimumHeight(24)
        self.btn_x.setToolTip("关闭")
        self.btn_x.clicked.connect(self.reject)
        head.addWidget(self.btn_x)
        body.addLayout(head)
        # 标题和面板空白处按下就能拖走，不像系统标题栏那样被固定在顶上
        self.card.installEventFilter(self)
        self.title_lab.installEventFilter(self)

    def set_title(self, text: str) -> None:
        self.title = text
        self.setWindowTitle(text)
        self.title_lab.setText(text)

    def show_centered(self) -> None:
        g = self.win.frameGeometry()
        self.move(max(0, g.center().x() - self.width() // 2),
                  max(0, g.center().y() - self.height() // 2))
        self.show()

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QEvent.MouseButtonPress and ev.button() == Qt.LeftButton:
            self._drag = ev.globalPosition().toPoint() - self.pos()
            return True
        if t == QEvent.MouseMove and self._drag is not None:
            self.move(ev.globalPosition().toPoint() - self._drag)
            return True
        if t in (QEvent.MouseButtonRelease, QEvent.Leave) and self._drag is not None:
            self._drag = None
            return True
        return super().eventFilter(obj, ev)


class VersionDialog(GlassDialog):
    """点「全部版本」开的小窗：每个版本一行，标着适配的游戏版本与加载器。"""

    def __init__(self, win: "ML", project: str, title: str, kind: str, games=None,
                 source: str = "modrinth"):
        super().__init__(win, f"{title} · 全部版本", 820, 620)
        self.project, self.kind = project, kind
        self.source = source or "modrinth"
        outer = self.body
        games = ", ".join([str(g) for g in (games or [])][:8])
        self.games_tip = f"支持的游戏版本：{games}" if games else ""
        tip = f"{self.games_tip}　" if games else ""
        self.hint = win.lab(f"{tip}正在取全部文件列表…", "dim", 9)
        outer.addWidget(self.hint)
        self.sa = QScrollArea()
        self.sa.setWidgetResizable(True)
        self.sa.setFrameShape(QFrame.NoFrame)
        self.sa.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.sa.viewport().setStyleSheet("background: transparent;")
        self.host = QWidget()
        self.host.setStyleSheet("background: transparent;")
        self.rows = QVBoxLayout(self.host)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(6)
        self.sa.setWidget(self.host)
        outer.addWidget(self.sa)
        close = Btn(win, "关闭", "soft", parent=self)
        close.clicked.connect(self.close)
        near = QHBoxLayout()
        near.addStretch(1)
        near.addWidget(close)
        outer.addLayout(near)
        threading.Thread(target=self._load, daemon=True).start()

    def _load(self) -> None:
        try:
            if self.source == "curseforge":
                from core import curseforge as cfmod
                rows = cfmod.detail_files(self.win._cf_client().detail_files(self.project))
            else:
                rows = catalog.detail_versions(self.project, limit=300, timeout=45.0)
        except Exception as e:  # noqa: BLE001
            rows = []
            self.win.log(f"[版本] {e}", "err")
        self.win.bus.versions.emit(rows, self.project)

    def fill(self, rows: list) -> None:
        for i in reversed(range(self.rows.count())):
            w = self.rows.itemAt(i).widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        if not rows:
            self.hint.setText((self.games_tip + "　" if self.games_tip else "")
                              + "文件列表没取到（网络慢），关掉再点一次「全部版本」")
            return
        self.hint.setText(f"共 {len(rows)} 个版本　{self.games_tip}".strip())
        for r in rows[:300]:
            card = Card(self.win, tier="inner", parent=self.host)
            h = QHBoxLayout(card)
            h.setContentsMargins(10, 6, 10, 6)
            h.setSpacing(10)
            v = QVBoxLayout()
            v.setSpacing(1)
            name = self.win.lab(r.get("label") or "未命名", "text", 10, bold=True)
            name.setParent(self.host)
            v.addWidget(name)
            games = ", ".join((r.get("game_versions") or [])[:6]) or "未标注版本"
            lo = ", ".join(r.get("loaders") or [])
            meta = self.win.lab(f"{games}" + (f" · {lo}" if lo else ""), "dim", 9)
            meta.setParent(self.host)
            meta.setWordWrap(True)
            v.addWidget(meta)
            h.addLayout(v, 1)
            size = catalog.human_size(int(r.get("size") or 0))
            h.addWidget(self.win.lab(size, "faint", 9))
            dl = Btn(self.win, "下载", "soft", parent=card)
            dl.clicked.connect(lambda _=False, row=r: self.win.download_version(row, self.kind))
            h.addWidget(dl)
            self.rows.addWidget(card)
        self.win.style_widgets(self)
        self.win._auto_text()


class UpdateDialog(GlassDialog):
    """发现新版本时弹出的更新窗：发布说明 + 一键更新（下载、替换、重启）。"""

    def __init__(self, win: "ML", info: dict):
        newer = bool(info.get("newer"))
        ver = info.get("version") or "?"
        title = f"发现新版本 v{ver}" if newer else "检查更新"
        super().__init__(win, title, 580, 470)
        self.info = info
        self._busy = False
        v = self.body
        v.addWidget(win.lab(f"当前版本 v{appupdate.APP_VERSION}　→　最新版本 v{ver}",
                            "text", 11, True))
        pub = str(info.get("published") or "")[:10]
        sub = (f"发布于 {pub}" if pub else "") + (f" · 更新包 {len(info.get('assets') or [])} 个" if info.get("assets") else "")
        if sub.strip(" ·"):
            v.addWidget(win.lab(sub.strip(" ·"), "dim", 9))
        notes = str(info.get("notes") or "").strip()
        self.notes = QPlainTextEdit()
        self.notes.setReadOnly(True)
        self.notes.setPlainText(notes or "（这个版本没有填写发布说明，点「打开发布页」查看。）")
        self.notes.setFixedHeight(230)
        v.addWidget(self.notes, 1)
        self.state = win.lab("点「一键更新」会自动下载新版、替换启动器并重启。", "dim", 9)
        self.state.setWordWrap(True)
        v.addWidget(self.state)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        self.bar.setVisible(False)
        v.addWidget(self.bar)
        h = QHBoxLayout()
        h.setSpacing(8)
        self.btn_go = Btn(win, "一键更新", "accent", parent=self.card)
        self.btn_go.clicked.connect(self._go)
        self.btn_page = Btn(win, "打开发布页", "soft", parent=self.card)
        self.btn_page.clicked.connect(
            lambda: win._open_url(info.get("url") or appupdate.REPO_URL))
        self.btn_later = Btn(win, "稍后再说", "ghost", parent=self.card)
        self.btn_later.clicked.connect(self.reject)
        h.addWidget(self.btn_go)
        h.addWidget(self.btn_page)
        h.addStretch(1)
        h.addWidget(self.btn_later)
        v.addLayout(h)
        win.bus.updProg.connect(self._on_prog)
        win.bus.updReady.connect(self._on_ready)
        if not info.get("assets"):
            self.btn_go.setVisible(False)
            self.state.setText("这次只查到了版本号，没有拿到发布附件；点「打开发布页」手动下载新版。")
        self.win.style_widgets(self)
        self.win._auto_text()

    def _on_prog(self, p) -> None:
        try:
            got, total = max(0, int(p[0])), max(0, int(p[1]))
            self.bar.setVisible(True)
            if total:
                self.bar.setRange(0, 100)
                self.bar.setValue(max(0, min(100, int(got * 100 / total))))
                self.state.setText(f"正在下载更新包… {got / 1048576:.1f} / {total / 1048576:.1f} MB")
            else:
                self.bar.setRange(0, 0)
                self.state.setText(f"正在下载更新包… {got / 1048576:.1f} MB")
        except (RuntimeError, IndexError, TypeError, ValueError):
            pass

    def _on_ready(self, res) -> None:
        if not isinstance(res, dict):
            return
        try:
            if not res.get("ok"):
                self._busy = False
                self.btn_go.setEnabled(True)
                self.btn_go.setText("重试一键更新")
                self.bar.setVisible(False)
                self.state.setText(f"更新失败：{res.get('msg') or '未知错误'}")
                return
            if res.get("bat"):
                self.btn_go.setEnabled(False)
                self.btn_go.setText("正在重启…")
                self.state.setText("下载完成，正在替换并重启启动器…")
                appupdate.launch_bat(res["bat"])
                QTimer.singleShot(400, QApplication.quit)
                return
            # 源码运行 / 没有写权限：已经下载好了，手动替换
            self._busy = False
            self.btn_go.setEnabled(True)
            self.btn_go.setText("一键更新")
            self.bar.setVisible(False)
            path = str(res.get("path") or "")
            self.state.setText(str(res.get("msg") or "") + (f"\n已下载到：{path}" if path else ""))
        except RuntimeError:
            pass

    def _go(self) -> None:
        if self._busy:
            return
        info = self.info or {}
        asset = appupdate.pick_asset(info)
        if asset is None:
            self.state.setText("这个版本没有可下载的更新附件，请点「打开发布页」手动下载。")
            return
        self._busy = True
        self.btn_go.setEnabled(False)
        self.btn_go.setText("正在下载…")
        self.bar.setVisible(True)
        self.bar.setRange(0, 0)
        self.state.setText("正在连接 GitHub 下载更新包…")
        win = self.win

        def work() -> None:
            try:
                tmp = os.path.join(tempfile.gettempdir(), "MorningLauncher_update")
                os.makedirs(tmp, exist_ok=True)
                dest = os.path.join(tmp, asset["name"])
                appupdate.download_asset(
                    asset["url"], dest,
                    progress=lambda g, t: win.bus.updProg.emit((g, t)))
                new_exe = appupdate.extract_exe(dest, tmp)
                ok, bat_or_msg = appupdate.apply_update(new_exe)
                if ok:
                    win.bus.updReady.emit({"ok": True, "bat": bat_or_msg, "path": new_exe})
                else:
                    win.bus.updReady.emit({"ok": True, "msg": str(bat_or_msg), "path": new_exe})
            except Exception as e:  # noqa: BLE001
                win.bus.updReady.emit({"ok": False, "msg": str(e)})

        threading.Thread(target=work, daemon=True).start()


class ItemPanel(QWidget):
    """改一格物品的浮窗：id、数量、附魔（名字 + 等级）、显示名。

    浮在主界面上方（无边框、圆角、不挤占物品栏高度）；附魔多了窗口自己长高，
    长到 700 就在里面滚动。保存后格子立刻变样。
    """

    MAX_H = 700

    def __init__(self, win: "ML", page: "WorldPage", kind: str):
        super().__init__(win)
        self.win, self.page, self.kind = win, page, kind
        self.slot = -1
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint
                            | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet("background: transparent;")
        self.setFixedWidth(560)
        card = Card(win, 10, tier="card", parent=self)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(card)
        cv = QVBoxLayout(card)
        cv.setContentsMargins(0, 0, 0, 0)
        sa = QScrollArea(card)                 # 附魔很多时在里面滚，窗口不会撑破屏幕
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.NoFrame)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sa.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        self._inner = inner
        v = QVBoxLayout(inner)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(6)
        sa.setWidget(inner)
        cv.addWidget(sa)

        head = QHBoxLayout()
        self.title = win.lab("选一格开始改", "dim", 9)
        head.addWidget(self.title, 1)
        hide = Btn(win, "收起", "ghost", parent=card)
        hide.clicked.connect(lambda: self.setVisible(False))
        head.addWidget(hide)
        v.addLayout(head)

        idrow = QHBoxLayout()
        idrow.addWidget(win.lab("物品", "dim", 9))
        self.id_in = QComboBox()
        self.id_in.setEditable(True)
        self.id_in.setInsertPolicy(QComboBox.NoInsert)
        self.id_in.setMinimumHeight(30)
        # 组合框默认按最长条目撑宽（能到 900+），把滚动区顶爆、右边控件全被裁掉；
        # 按字符数收窄，多出来的交给弹层显示。
        self.id_in.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.id_in.setMinimumContentsLength(12)
        le = self.id_in.lineEdit()
        if le is not None:
            le.setPlaceholderText("填中文或英文（钻石剑 / diamond_sword），也可以直接从列表选")
        comp = QCompleter(self.id_in.model(), self.id_in)
        comp.setFilterMode(Qt.MatchContains)
        comp.setCaseSensitivity(Qt.CaseInsensitive)
        comp.setCompletionMode(QCompleter.PopupCompletion)
        self.id_in.setCompleter(comp)
        idrow.addWidget(self.id_in, 1)
        v.addLayout(idrow)

        self._tbl: dict[str, str] = {}
        self._tbl_filled = False
        self._tbl_query = ""
        self._load_items()

        crow = QHBoxLayout()
        crow.addWidget(win.lab("数量", "dim", 9))
        self.count = QSpinBox()
        self.count.setRange(1, 127)          # 基岩 Count 是单字节，最多 127
        self.count.setFixedWidth(78)
        self.count.setFixedHeight(28)
        crow.addWidget(self.count)
        crow.addSpacing(10)
        crow.addWidget(win.lab("显示名", "dim", 9))
        self.custom = QLineEdit()
        self.custom.setPlaceholderText("留空 = 用物品原名")
        crow.addWidget(self.custom, 1)
        v.addLayout(crow)

        eh = QHBoxLayout()
        eh.addWidget(win.lab("附魔", "dim", 9), 1)
        add = Btn(win, "加一条附魔", "soft", parent=card, small=True)
        add.clicked.connect(lambda: self._add_row("sharpness", 1))
        eh.addWidget(add)
        v.addLayout(eh)
        self.ench_box = QVBoxLayout()
        self.ench_box.setSpacing(4)
        v.addLayout(self.ench_box)
        self.ench_rows: list = []

        # 其它 NBT：不用记英文标签也能改（勾/填就行），兜底再给一栏 JSON
        nrow = QHBoxLayout()
        self.unbreak = QCheckBox("无法破坏")
        nrow.addWidget(self.unbreak)
        nrow.addSpacing(6)
        nrow.addWidget(win.lab("损耗值", "dim", 9))
        self.dmg = QSpinBox()
        self.dmg.setRange(0, 32767)
        self.dmg.setFixedWidth(84)
        self.dmg.setFixedHeight(28)
        nrow.addWidget(self.dmg)
        nrow.addSpacing(6)
        nrow.addWidget(win.lab("药水", "dim", 9))
        self.potion = QLineEdit()
        self.potion.setPlaceholderText("如 strong_healing（留空不加）")
        nrow.addWidget(self.potion, 1)
        v.addLayout(nrow)

        lrow = QHBoxLayout()
        lrow.addWidget(win.lab("Lore", "dim", 9))
        self.lore = QPlainTextEdit()
        self.lore.setFixedHeight(46)
        self.lore.setPlaceholderText("一行一条；会写成灰色小字（可留空）")
        lrow.addWidget(self.lore, 1)
        v.addLayout(lrow)

        srow = QHBoxLayout()
        srow.addWidget(win.lab("头颅主人", "dim", 9))
        self.skull = QLineEdit()
        self.skull.setPlaceholderText("正版玩家名（不是头颅就留空）")
        srow.addWidget(self.skull, 1)
        v.addLayout(srow)

        # 其它 NBT 走「选中文标签 → 填值」的向导：不用记键名、不用写 JSON
        tip_nbt = win.lab("下面这些是物品的额外属性，不知道就留空 —— 不影响正常保存。", "faint", 8)
        tip_nbt.setWordWrap(True)
        v.addWidget(tip_nbt)
        nh = QHBoxLayout()
        nh.addWidget(win.lab("其它 NBT", "dim", 9))
        self.nbt_pick = QComboBox()
        for one in NBT_PRESETS:
            self.nbt_pick.addItem(f"{one['label']} · {one['key']}", one["key"])
        self.nbt_pick.setFixedHeight(28)
        nh.addWidget(self.nbt_pick, 1)
        addnbt = Btn(win, "加一项", "soft", parent=card, small=True)
        addnbt.clicked.connect(lambda: self._add_nbt(self.nbt_pick.currentData(), None))
        nh.addWidget(addnbt)
        v.addLayout(nh)
        self.nbt_hint = win.lab("", "faint", 8)
        self.nbt_hint.setWordWrap(True)
        v.addWidget(self.nbt_hint)
        self.nbt_pick.currentIndexChanged.connect(self._show_nbt_hint)
        self.nbt_box = QVBoxLayout()
        self.nbt_box.setSpacing(4)
        v.addLayout(self.nbt_box)
        self.nbt_rows: list = []

        # 老玩家/复杂标签才展开这块；新手默认不看
        self.adv_btn = Btn(win, "高级：面板没做的标签（一般不用动）", "ghost",
                           parent=card, small=True)
        self.adv_btn.clicked.connect(self._toggle_adv)
        v.addWidget(self.adv_btn)
        self.extra = QPlainTextEdit()
        self.extra.setFixedHeight(66)
        self.extra.setPlaceholderText('只在面板没有这个标签时才写这里，例如 {"AttributeModifiers": [...]}')
        self.extra.setVisible(False)
        v.addWidget(self.extra)
        inner_s = (f"QPlainTextEdit {{ background: {rgba(win.pal['tone_inner'], 0.9)};"
                   f" color: {win.pal['text']}; border: 1px solid {win.pal['inner_edge']};"
                   " border-radius: 6px; padding: 4px 6px; font-size: 9pt; }")
        self.lore.setStyleSheet(inner_s)
        self.extra.setStyleSheet(inner_s)
        self._show_nbt_hint()

        v.addSpacing(4)

        # 底部这一条固定在窗口底，附魔多到滚动时「写进去」也不会滚走
        bottom = QWidget()
        bottom.setStyleSheet("background: transparent;")
        self._bottom = bottom
        bl = QVBoxLayout(bottom)
        bl.setContentsMargins(14, 6, 14, 12)
        bl.setSpacing(6)
        self.note = win.lab("", "dim", 9)
        self.note.setWordWrap(True)
        self.note.setVisible(False)
        bl.addWidget(self.note)
        foot = QHBoxLayout()
        clearb = Btn(win, "清空这一格", "ghost", parent=bottom)
        clearb.clicked.connect(self._clear)
        foot.addWidget(clearb)
        foot.addStretch(1)
        okb = Btn(win, "写进去", "accent", parent=bottom)
        okb.clicked.connect(self._save)
        foot.addWidget(okb)
        bl.addLayout(foot)
        cv.addWidget(bottom)

        outer.addWidget(card)
        win.style_widgets(self)
        win._auto_text()
        self._fit()

    def _content_height(self) -> int:
        """自己把每一行的高度加起来 —— scroll 里的布局不会更新 sizeHint。"""
        lay = self._inner.layout()
        if lay is None:
            return 300
        m = lay.contentsMargins()
        total = m.top() + m.bottom()
        n = lay.count()
        for i in range(n):
            it = lay.itemAt(i)
            wd = it.widget()
            sub = it.layout()
            sp = it.spacerItem()
            if wd is not None:
                total += wd.sizeHint().height()
            elif sub is not None:
                total += sub.sizeHint().height()
            elif sp is not None:
                total += sp.sizeHint().height()
            if i < n - 1:
                total += lay.spacing()
        return total

    def _fit(self) -> None:
        """窗口高度跟着内容走：附魔越多越高，到顶就滚动。"""
        body = self._content_height()
        try:
            foot_h = self._bottom.sizeHint().height()
        except Exception:  # noqa: BLE001
            foot_h = 70
        h = max(240, min(self.MAX_H, body + foot_h + 14))
        self.resize(560, h)
        self._shrink_to(h - foot_h - 6)

    def _shrink_to(self, h: int) -> None:
        """滚到顶 + 把滚动区放到刚好这么高，别留一圈空白。"""
        sa = self.findChild(QScrollArea)
        if sa is not None:
            sa.setMinimumHeight(0)
            sa.setMaximumHeight(h - 8)

    def place(self) -> None:
        """贴在主窗口右下（屏幕上放不下就往里收），别离屏幕边。"""
        win = self.win
        g = win.mapToGlobal(QPoint(0, 0))
        x = g.x() + win.width() - self.width() - 30
        y = g.y() + 110
        scr = win.screen().availableGeometry() if win.screen() else None
        if scr is not None:
            x = max(scr.left() + 8, min(x, scr.right() - self.width() - 8))
            y = max(scr.top() + 8, min(y, scr.bottom() - self.height() - 8))
        self.move(x, y)

    # ------------------------------------------------ 物品表（中文 ↔ id）
    def _load_items(self) -> None:
        """先用缓存/内置表顶上，真表（jar/镜像，最多 2799 条）后台补，不卡界面。"""
        mc, ver = self.win.mc_dir(), str(self.win.cfg.get("last_version") or "")
        self._tbl = items.cached(mc, ver)
        self._fill_items()

        def work():
            # items.table 的 log 是 log(msg, level) 两参，这里要吃得下两个参数
            quiet = lambda m, *a: self.win.log(str(m), "dim")  # noqa: E731
            try:
                tbl = items.table(mc, ver, log=quiet)
            except Exception as e:                       # 断网也不能让面板崩
                try:
                    quiet(f"物品表加载失败：{e}")
                except RuntimeError:                    # 窗口已经关了，日志控件没了
                    pass
                return
            self._tbl = tbl
            QTimer.singleShot(0, lambda: self._fill_items(True))

        threading.Thread(target=work, daemon=True).start()

    def _fill_items(self, fresh: bool = False) -> None:
        tbl = self._tbl or items.builtin_table()
        if self._tbl_filled and not fresh:
            return
        cur = self.id_in.currentText()
        rows = sorted(items.search(tbl, "", 4000), key=lambda r: r[1])
        self.id_in.blockSignals(True)
        self.id_in.clear()
        for iid, zh in rows:
            self.id_in.addItem(f"{zh} · {iid.split(':', 1)[-1]}", iid)
        self.id_in.setCurrentIndex(-1)
        self.id_in.setEditText(cur)
        self.id_in.blockSignals(False)
        self._tbl_filled = True

    def _item_id(self) -> str:
        """列表里选的一步到位；手打的走 items.resolve（中文/英文/片段都能认）。"""
        txt = self.id_in.currentText().strip()
        idx = self.id_in.currentIndex()
        if idx >= 0 and txt == self.id_in.itemText(idx):
            data = self.id_in.itemData(idx)
            if data:
                return str(data)
        return items.resolve(self._tbl or items.builtin_table(), txt)

    def _show_nbt_hint(self) -> None:
        key = self.nbt_pick.currentData()
        one = next((p for p in NBT_PRESETS if p["key"] == key), None)
        self.nbt_hint.setText(one["hint"] if one else "")

    def _add_nbt(self, key: str, value=None) -> None:
        """加一行「中文标签 + 值」；value 从存档里带出来就顺手回填。"""
        one = next((p for p in NBT_PRESETS if p["key"] == key), None)
        if one is None:
            return
        if any(k == key for _r, k, _kind, _w in self.nbt_rows):
            self._note(False, f"「{one['label']}」已经加过了，改那一行就行")
            return
        row = QWidget()
        row.setStyleSheet("background: transparent;")
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        lb = self.win.lab(one["label"], "dim", 9)
        lb.setFixedWidth(104)
        lb.setToolTip(f"{one['label']} · {key}")
        h.addWidget(lb)
        kind = one["kind"]
        if kind in ("int", "flags"):
            wgt = QSpinBox()
            wgt.setRange(0, 255 if kind == "flags" else 2_000_000_000)
            wgt.setFixedWidth(112)
            wgt.setFixedHeight(28)
            if value is not None:
                try:
                    wgt.setValue(int(value))
                except (TypeError, ValueError):
                    pass
        else:                                  # ids：逗号/空格分隔的方块 id
            wgt = QLineEdit()
            wgt.setFixedHeight(28)
            wgt.setMinimumWidth(80)
            wgt.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            wgt.setPlaceholderText(one["hint"])
            if value:
                wgt.setText(", ".join(value) if isinstance(value, list) else str(value))
        h.addWidget(wgt, 1)
        rm = Btn(self.win, "删", "ghost", parent=row)
        rm.setFixedWidth(38)
        rm.clicked.connect(lambda _=False, r=row: self._drop_nbt(r))
        h.addWidget(rm)
        self.nbt_box.addWidget(row)
        self.nbt_rows.append((row, key, kind, wgt))
        row.ensurePolished()
        QTimer.singleShot(0, self._fit)

    def _drop_nbt(self, row) -> None:
        for one in list(self.nbt_rows):
            if one[0] is row:
                self.nbt_rows.remove(one)
        self.nbt_box.removeWidget(row)
        row.deleteLater()
        QTimer.singleShot(0, self._fit)

    def _toggle_adv(self) -> None:
        show = not self.extra.isVisible()
        self.extra.setVisible(show)
        self._fit()

    def _collect_nbt(self):
        """行式标签 → NBT dict；留空/填 0 不写；方块 id 认中文，认不出返回 None + 提示。"""
        extra: dict = {}
        tbl = self._tbl or items.builtin_table()
        for _row, key, kind, wgt in self.nbt_rows:
            if kind in ("int", "flags"):
                val = int(wgt.value())
                if val:
                    extra[key] = val
                continue
            txt = wgt.text().strip()
            if not txt:
                continue
            ids, bad = [], []
            for one in re.split("[,，\\s]+", txt):
                if not one:
                    continue
                got = items.resolve(tbl, one)
                if got:
                    ids.append(got)
                else:
                    bad.append(one)
            if bad:                                  # 中文片段对不上唯一物品：别瞎写
                label = next((p["label"] for p in NBT_PRESETS if p["key"] == key), key)
                self._note(False, f"「{label}」里这些对不上唯一物品：{'、'.join(bad)}；"
                                  "改用全名或英文 id")
                return None
            if ids:
                extra[key] = ids
        return extra

    def _extra_nbt(self):
        """固定控件 + 行式标签 + 高级 JSON 合成最终 tag；写错返回 None。"""
        extra = self._collect_nbt()
        if extra is None:
            return None
        raw = self.extra.toPlainText().strip()
        if raw:
            try:
                parsed = json.loads(raw)
            except ValueError as e:
                self._note(False, f"高级 NBT 不是合法 JSON：{e}")
                return None
            if not isinstance(parsed, dict):
                self._note(False, "高级 NBT 要写成 {...} 对象")
                return None
            for k, v in parsed.items():        # 行式填过的优先，别被旧 JSON 盖回去
                extra.setdefault(k, v)
        if self.unbreak.isChecked():
            extra["Unbreakable"] = 1
        if self.dmg.value() > 0:
            extra["Damage"] = int(self.dmg.value())
        potion = self.potion.text().strip()
        if potion:
            extra["Potion"] = potion if ":" in potion else "minecraft:" + potion
        skull = self.skull.text().strip()
        if skull:
            extra["SkullOwner"] = skull
        lore = [x for x in self.lore.toPlainText().splitlines() if x.strip()]
        if lore:
            disp = extra.get("display")
            disp = dict(disp) if isinstance(disp, dict) else {}
            disp["Lore"] = [json.dumps({"text": x, "color": "gray", "italic": False},
                                       ensure_ascii=False) for x in lore]
            extra["display"] = disp
        return extra

    def open(self, slot: int, item: dict | None) -> None:
        self.slot = slot
        empty = not item
        item = item or {}
        self.title.setText(f"第 {slot} 格" + (" · 空格子" if empty else ""))
        self.id_in.setCurrentIndex(-1)
        self.id_in.setEditText(item.get("id") or "")
        self.count.setValue(int(item.get("count") or 1))
        self.custom.setText(item.get("custom") or "")
        nbt = dict(item.get("nbt") or {})
        self.unbreak.setChecked(bool(nbt.get("Unbreakable") or 0))
        try:
            self.dmg.setValue(int(nbt.get("Damage") or 0))
        except (TypeError, ValueError):
            self.dmg.setValue(0)
        self.potion.setText(str(nbt.get("Potion") or ""))
        owner = nbt.get("SkullOwner")
        self.skull.setText(owner if isinstance(owner, str) else
                           (str(owner.get("Name")) if isinstance(owner, dict) and owner.get("Name")
                            else ""))
        lore_rows = []
        disp = nbt.get("display")
        if isinstance(disp, dict):
            for one in (disp.get("Lore") or []):
                if isinstance(one, str):
                    try:
                        comp = json.loads(one)
                        lore_rows.append(str(comp.get("text") or one) if isinstance(comp, dict) else one)
                    except ValueError:
                        lore_rows.append(one)
        self.lore.setPlainText("\n".join(lore_rows))
        for row, _key, _kind, _wgt in list(self.nbt_rows):
            self._drop_nbt(row)
        for one in NBT_PRESETS:
            if one["key"] in nbt:
                self._add_nbt(one["key"], nbt[one["key"]])
        # 面板没做控件的标签，原样塞进高级框；有就自动展开，别让它们悄悄消失
        known = {p["key"] for p in NBT_PRESETS} | {"Unbreakable", "Damage", "Potion",
                                                   "SkullOwner", "display"}
        other = {k: v for k, v in nbt.items() if k not in known}
        rest = {k: v for k, v in (nbt.get("display") or {}).items()
                if k not in ("Name", "Lore")} if isinstance(nbt.get("display"), dict) else {}
        if rest:
            other["display"] = rest
        self.extra.setPlainText(json.dumps(other, ensure_ascii=False, indent=2) if other else "")
        self.extra.setVisible(bool(other))
        self.adv_btn.setText(f"高级：其它 NBT（这里存着 {len(other)} 项）" if other
                             else "高级：面板没做的标签（一般不用动）")

        for row, _combo, _sp in list(self.ench_rows):
            self._drop_row(row)
        for one in item.get("enchants") or []:
            self._add_row(one.get("id"), int(one.get("lvl") or 1))
        self._fit()
        self.place()
        self.show()
        QTimer.singleShot(0, self._fit)
        self.raise_()

    def _add_row(self, eid: str, lvl: int) -> None:
        row = QWidget()
        row.setStyleSheet("background: transparent;")
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        combo = QComboBox()
        combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(9)      # 附魔名很长，别把行撑出面板
        for key, zh in sorted(ENCHANT_ZH.items()):
            combo.addItem(zh, key)
        idx = combo.findData(eid)
        if idx < 0 and ":" in str(eid):        # 读回来是带 minecraft: 的，列表里是裸名
            idx = combo.findData(str(eid).split(":", 1)[-1])
        combo.setCurrentIndex(max(0, idx))
        h.addWidget(combo, 1)
        sp = QSpinBox()
        sp.setRange(1, 32767)                # 基岩 lvl 是 short，别卡在 99
        sp.setValue(lvl)
        sp.setFixedWidth(84)
        sp.setFixedHeight(28)
        h.addWidget(sp)
        rm = Btn(self.win, "删", "ghost", parent=row)
        rm.setFixedWidth(44)
        rm.clicked.connect(lambda _=False, r=row: self._drop_row(r))
        h.addWidget(rm)
        self.ench_box.addWidget(row)
        self.ench_rows.append((row, combo, sp))
        row.ensurePolished()
        QTimer.singleShot(0, self._fit)      # 等这一帧排完版再量高度

    def _drop_row(self, row) -> None:
        for item in list(self.ench_rows):
            if item[0] is row:
                self.ench_rows.remove(item)
        self.ench_box.removeWidget(row)
        row.deleteLater()
        QTimer.singleShot(0, self._fit)

    def _clear(self) -> None:
        if self.slot < 0:
            return
        ok, msg = self.page.save_item(self.kind, {"slot": self.slot, "id": "", "count": 0,
                                                  "enchants": [], "custom": ""})
        self._note(ok, msg)
        if ok:
            self.hide()

    def _note(self, ok: bool, msg: str) -> None:
        """保存结果直接写在面板里 —— 右下角那行小字没人会看见。"""
        color = self.win.pal["accent"] if ok else "#d64545"
        self.note.setStyleSheet(f"color: {color}; background: transparent; border: none;")
        self.note.setText(("✓ " if ok else "✘ ") + msg)
        self.note.setVisible(True)

    def _save(self) -> None:
        iid = self._item_id()
        if not iid:
            txt = self.id_in.currentText().strip()
            if not txt:
                self.win.status.setText("物品不能为空；要删就用「清空这一格」")
            else:
                self._note(False, f"「{txt}」没对上唯一物品，从下拉列表里选一个")
            return
        extra = self._extra_nbt()
        if extra is None:
            return
        ench = [{"id": combo.currentData(), "lvl": int(sp.value())}
                for _row, combo, sp in self.ench_rows]
        ok, msg = self.page.save_item(self.kind,
                                      {"slot": self.slot, "id": iid,
                                       "count": int(self.count.value()),
                                       "enchants": ench,
                                       "custom": self.custom.text().strip(),
                                       "nbt": extra})
        self._note(ok, msg)
        if ok and self.page.platform == "bedrock" and extra:
            self._note(True, msg + "；基岩版这格只认物品和附魔，NBT 扩展没写进去")


ENCHANT_ZH = {key: f"{zh}（{key}）" for key, zh in inv.ENCHANT_NAMES.items()}

# 面板做成一选一填的常用 NBT（中文名 + 键）。复杂的、没列的先在「高级」里写 JSON。
NBT_PRESETS = [
    dict(key="RepairCost", label="修复成本", kind="int",
         hint="铁砧修一次要花多少级经验；0 表示没修过"),
    dict(key="CustomModelData", label="自定义模型数据", kind="int",
         hint="资源包换模型用的编号；没装资源包就别填"),
    dict(key="HideFlags", label="隐藏提示", kind="flags",
         hint="0 = 全显示，63 = 附魔/药水/属性等提示全隐藏"),
    dict(key="CanDestroy", label="可破坏方块", kind="ids",
         hint="物品模式下能拆的方块，逗号分隔，如 stone, oak_log"),
    dict(key="CanPlaceOn", label="可放置于", kind="ids",
         hint="冒险模式能放上去的方块，逗号分隔"),
    dict(key="CustomPotionColor", label="药水颜色", kind="int",
         hint="十进制颜色，如 16253176；不是药水就别填"),
]



class WorldPage(QWidget):
    """存档详情页：规则、玩家状态、物品栏、末影箱、原始 NBT。

    不弹窗，直接占满主窗口内容区，左上角「← 存档列表」回去。
    """

    def __init__(self, win: "ML", world: dict, platform: str = "java"):
        super().__init__()
        self.win, self.world, self.platform = win, world, platform
        self.dir = world.get("path") or ""
        self.dirty = False
        self.setStyleSheet("background: transparent;")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)
        torso = Card(win, 10, tier="card", parent=self)
        v = QVBoxLayout(torso)
        v.setContentsMargins(14, 10, 14, 12)
        v.setSpacing(8)

        head = QHBoxLayout()
        back = Btn(win, "← 存档列表", "ghost", parent=torso)
        back.clicked.connect(self._close)
        head.addWidget(back)
        head.addSpacing(6)
        self.icon = QLabel()
        self.icon.setFixedSize(176, 176)
        self.icon.setAlignment(Qt.AlignCenter)
        pm = square_pix(world.get("icon") or "", 176)
        if pm is not None:
            self.icon.setPixmap(pm)
            self.icon.setStyleSheet("background: transparent; border: none;")
        else:
            self.icon.setStyleSheet(
                f"QLabel {{ background: {rgba(win.pal['tone_widget'], 0.5)};"
                f" color: {win.pal['faint']}; border: 1px solid {win.pal['inner_edge']};"
                f" border-radius: 10px; font-size: 26pt; }}")
            self.icon.setText(worlds.world_title(world)[:1])
        head.addWidget(self.icon)
        ht = QVBoxLayout()
        ht.setSpacing(1)
        ht.addWidget(win.lab(worlds.world_title(world), "text", 14, True))
        ver = world.get("version") or (win.bed_version_hint() if platform == "bedrock" else "")
        self.sub = win.lab(f"{platform} · {ver or '未知版本'} · "
                           f"{'正在游戏里打开' if worldedit.in_use(self.dir) else '未占用'}",
                           "faint", 8)
        ht.addWidget(self.sub)
        head.addLayout(ht, 1)
        v.addLayout(head)

        tabs = QHBoxLayout()
        self.tab_btns: list = []
        self.tabs = SmoothStack(self, scale=0.72, slide=10)
        self.tabs.setStyleSheet("QStackedWidget { background: transparent; }")
        for i, name in enumerate(("世界规则", "玩家", "物品栏", "末影箱", "原始 NBT")):
            b = Btn(win, name, "soft")
            b.setFixedHeight(30)
            b.setMinimumWidth(72)
            b.clicked.connect(lambda _=False, k=i: self.set_tab(k))
            tabs.addWidget(b)
            self.tab_btns.append(b)
        tabs.addStretch(1)
        v.addLayout(tabs)
        v.addWidget(self.tabs, 1)

        self.tabs.addWidget(self._tab_rules())
        self.tabs.addWidget(self._tab_player())
        self.tabs.addWidget(self._tab_inv("main"))
        self.tabs.addWidget(self._tab_inv("ender"))
        self.tabs.addWidget(self._tab_nbt())
        self.save_btn = Btn(win, "保存规则", "accent", parent=torso, small=True)
        self.save_btn.clicked.connect(self._apply)
        self.set_tab(0)

        foot = QHBoxLayout()
        for text, cb in (("备份", self._backup), ("导出 .mcworld", self._export),
                         ("打开目录", lambda: win._open_dir(self.dir))):
            b = Btn(win, text, "ghost", parent=torso)
            b.clicked.connect(lambda _=False, f=cb: f())
            foot.addWidget(b)
        foot.addStretch(1)
        done = Btn(win, "完成", "ghost", parent=torso)
        done.clicked.connect(self._close)
        foot.addWidget(done)
        foot.addWidget(self.save_btn)
        v.addLayout(foot)
        outer.addWidget(torso, 1)
        win.style_widgets(self)
        win._auto_text()

    def set_tab(self, idx: int) -> None:
        self.tabs.setCurrentIndex(idx)
        for i, b in enumerate(self.tab_btns):
            b.style_kind = "accent" if i == idx else "soft"
            b.setMinimumHeight(30)
            b.restyle()
        self.save_btn.setEnabled(idx in (0, 1))
        self.save_btn.setVisible(idx in (0, 1))   # 物品栏/末影箱/NBT 不用这个按钮

    # 世界规则
    def _tab_rules(self) -> QWidget:
        host, v = self._tab_host()
        try:
            self.data = worldedit.read(self.dir, self.platform)
        except Exception as e:  # noqa: BLE001
            v.addWidget(self.win.lab(f"这个存档读不出来：{e}", "dim", 10))
            self.data = {}
        if not self.data:
            return host

        v.addWidget(self._lab("世界名", "dim", 9))
        self.name_in = QLineEdit(self.data.get("name") or "")
        self.name_in.setMaximumWidth(460)
        nr = QHBoxLayout()
        nr.addWidget(self.name_in, 1, Qt.AlignLeft)
        nr.addStretch(1)
        v.addLayout(nr)

        row = QHBoxLayout()
        row.addWidget(self._lab("游戏模式", "dim", 9))
        self.gm = QComboBox()
        for value, zh in GAMEMODES[self.platform]:
            self.gm.addItem(zh, value)
        cur = int(self.data.get("gamemode") or 0)
        self.gm.setCurrentIndex(max(0, self.gm.findData(cur)))
        row.addWidget(self.gm)
        row.addStretch(1)
        v.addLayout(row)

        row2 = QHBoxLayout()
        row2.addWidget(self._lab("难度", "dim", 9))
        self.diff = QComboBox()
        for value, zh in DIFFICULTIES:
            self.diff.addItem(zh, value)
        self.diff.setCurrentIndex(max(0, self.diff.findData(int(self.data.get("difficulty") or 2))))
        row2.addWidget(self.diff)
        row2.addStretch(1)
        v.addLayout(row2)

        ch = QHBoxLayout()
        self.cheats = QCheckBox("允许作弊（命令）")
        self.cheats.setChecked(bool(self.data.get("cheats")))
        ch.addWidget(self.cheats)
        if self.data.get("has_hardcore"):
            self.hardcore = QCheckBox("极限模式")
            self.hardcore.setChecked(bool(self.data.get("hardcore")))
            ch.addWidget(self.hardcore)
        else:
            self.hardcore = None
        ch.addStretch(1)
        v.addLayout(ch)

        v.addWidget(self._lab("游戏规则", "dim", 9))
        grid_host = QWidget()
        grid_host.setStyleSheet("background: transparent;")
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(6)
        self.rule_widgets: dict = {}
        rules = self.data.get("rules") or {}
        for i, (key, label, kind, default) in enumerate(RULES[self.platform]):
            if kind == "bool":
                cb = QCheckBox(label)
                cb.setChecked(bool(rules.get(key, default)))
                grid.addWidget(cb, i // 2, i % 2)
                self.rule_widgets[key] = ("bool", cb)
            else:
                cell = QWidget()
                cell.setStyleSheet("background: transparent;")
                h = QHBoxLayout(cell)
                h.setContentsMargins(0, 0, 0, 0)
                h.addWidget(self._lab(label + "（刻）", "dim", 9))
                sp = QSpinBox()
                sp.setRange(0, 100000)
                sp.setValue(int(rules.get(key, default) or 0))
                sp.setFixedWidth(86)
                sp.setFixedHeight(28)
                h.addWidget(sp)
                h.addStretch(1)
                grid.addWidget(cell, i // 2, i % 2)
                self.rule_widgets[key] = ("int", sp)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        v.addWidget(grid_host)
        v.addStretch(1)
        return host

    def _lab(self, text: str, role: str = "dim", size: int = 9) -> "L":
        return self.win.lab(text, role, size)

    def _tab_host(self) -> tuple:
        host = QWidget()
        host.setStyleSheet("background: transparent;")
        v = QVBoxLayout(host)
        v.setContentsMargins(0, 6, 0, 0)
        v.setSpacing(6)
        return host, v

    # 玩家
    def _tab_player(self) -> QWidget:
        host, v = self._tab_host()
        self.inv_data = {}
        try:
            self.inv_data = inv.read(self.dir, self.platform)
        except Exception as e:  # noqa: BLE001
            v.addWidget(self._lab(f"读玩家数据失败：{e}", "dim", 9))
            return host
        if not self.inv_data.get("available"):
            why = self._lab(self.inv_data.get("why") or "读不到玩家数据", "dim", 9)
            why.setWordWrap(True)
            v.addWidget(why)
            v.addStretch(1)
            return host

        st = self.inv_data.get("stats") or {}
        bed = self.platform == "bedrock"
        box = Card(self.win, tier="inner", parent=host)
        g = QGridLayout(box)
        g.setContentsMargins(12, 10, 12, 10)
        self.stat_health = None
        self.stat_food = None
        row = 0
        if not bed:                       # 基岩的 db 里没有生命/饥饿这两项
            self.stat_health = QSlider(Qt.Horizontal)
            self.stat_health.setRange(0, 20)
            self.stat_health.setValue(int(round(float(st.get("Health") or 20))))
            self.stat_food = QSlider(Qt.Horizontal)
            self.stat_food.setRange(0, 20)
            self.stat_food.setValue(int(st.get("foodLevel") or 20))
            for r, (label, wgt, val) in enumerate((
                    ("生命值", self.stat_health, f"{st.get('Health')} / 20"),
                    ("饥饿值", self.stat_food, f"{st.get('foodLevel')} / 20"))):
                g.addWidget(self._lab(label, "dim", 9), r, 0)
                g.addWidget(wgt, r, 1, 1, 2)
                g.addWidget(self._lab(val, "faint", 8), r, 3)
            row = 2
        self.stat_xp = QSpinBox()
        self.stat_xp.setRange(0, 100000)
        self.stat_xp.setValue(int(st.get("XpLevel") or 0))
        self.stat_xp.setFixedWidth(86)
        self.stat_xp.setFixedHeight(28)
        g.addWidget(self._lab("经验等级", "dim", 9), row, 0)
        g.addWidget(self.stat_xp, row, 1)
        pos = st.get("pos") or []
        g.addWidget(self._lab(f"坐标 {pos[0]}, {pos[1]}, {pos[2]}" if len(pos) == 3 else "坐标 —",
                              "faint", 9), row, 2, 1, 2)
        g.addWidget(self._lab(f"维度 {st.get('dim_zh')}", "faint", 9), 3, 0, 1, 4)
        v.addWidget(box)
        self.health_lab = None
        note = self._lab("改完点右下角「保存规则」一起写回，写之前会自动备份 "
                         + ("db 目录。" if bed else "level.dat。"), "faint", 8)
        note.setWordWrap(True)
        v.addWidget(note)
        v.addStretch(1)
        return host

    # 物品栏 / 末影箱
    def _tab_inv(self, kind: str) -> QWidget:
        host, v = self._tab_host()
        key = "inventory" if kind == "main" else "ender"
        self.inv_grids = getattr(self, "inv_grids", {})
        grid_host = QWidget()
        grid_host.setStyleSheet("background: transparent;")
        g = QGridLayout(grid_host)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(4)
        items = list((getattr(self, "inv_data", {}) or {}).get(key) or [])
        if not items:
            data = getattr(self, "inv_data", {}) or {}
            if data.get("available"):
                text = "这一栏是空的"
            elif self.platform == "bedrock":
                text = ("先在游戏里进一次这个世界：基岩把玩家写进 db 的 ~local_player，"
                        "没进去过就没有玩家数据")
            else:
                text = "读不到这个存档的物品数据"
            v.addWidget(self._lab(text, "faint", 9))
        slots = 36 if kind == "main" else 27
        by_slot = {int(it.get("slot") or 0): it for it in items}
        buttons = []
        for i in range(slots):
            b = QPushButton("")
            b.setFixedSize(104, 78)
            self._paint_slot(b, i, by_slot.get(i))
            b.clicked.connect(lambda _=False, s=i, k=kind: self._edit_item(s, k))
            g.addWidget(b, i // 9, i % 9)
            buttons.append(b)
        self.inv_grids[kind] = buttons
        self.item_panels = getattr(self, "item_panels", {})
        panel = ItemPanel(self.win, self, kind)
        panel.hide()                        # 浮窗：不进布局，点格子才浮出来
        self.item_panels[kind] = panel
        v.addWidget(grid_host)
        tip = self._lab("点格子会浮出一个编辑窗口：物品填中文名（或从下拉列表选，自动写英文 id）、"
                        "数量、附魔；Lore、无法破坏/损耗/药水/头颅主人和常用 NBT 都用中文选项填，"
                        "认不出的标签才需要「高级」里的 JSON。清空就等于拿走。",
                        "faint", 8)
        tip.setWordWrap(True)
        v.addWidget(tip)
        v.addStretch(1)
        return host

    def _paint_slot(self, b: QPushButton, i: int, it: dict | None) -> None:
        if it:
            name = inv.item_label(it.get("id")).split("（")[0]   # 格子里只放中文名，英文名点开看
            lines = [name]
            count = int(it.get("count") or 1)
            if count > 1:
                lines.append(f"×{count}")
            ench = it.get("enchants") or []
            if ench:                     # 名字太长会裁字，只写条数
                lines.append(f"✦ {len(ench)} 条附魔")
            b.setText("\n".join(lines)[:60])
            b.setStyleSheet(
                f"QPushButton {{ background: {rgba(self.win.pal['tone_widget'], 0.95)};"
                f" color: {self.win.pal['text']}; border: 1px solid {self.win.pal['edge']};"
                f" border-radius: {max(2, self.win.radius - 8)}px; font-size: 8pt;"
                " text-align: center; padding: 4px 4px; }")
        else:
            b.setText(f"{i}")
            b.setStyleSheet(
                f"QPushButton {{ background: {rgba(self.win.pal['inner_edge'], 0.16)};"
                f" color: {self.win.pal['faint']}; border: 1px dashed {self.win.pal['inner_edge']};"
                f" border-radius: {max(2, self.win.radius - 8)}px; font-size: 8pt; }}")

    def _repaint_grid(self, kind: str) -> None:
        buttons = (getattr(self, "inv_grids", {}) or {}).get(kind) or []
        key = "inventory" if kind == "main" else "ender"
        by_slot = {int(it.get("slot") or 0): it
                   for it in ((getattr(self, "inv_data", {}) or {}).get(key) or [])}
        for i, b in enumerate(buttons):
            self._paint_slot(b, i, by_slot.get(i))

    def _edit_item(self, slot: int, kind: str) -> None:
        cur = None
        key = "inventory" if kind == "main" else "ender"
        for it in (getattr(self, "inv_data", {}) or {}).get(key) or []:
            if int(it.get("slot") or 0) == slot:
                cur = it
        panels = getattr(self, "item_panels", {})
        if kind in panels:
            panels[kind].open(slot, cur)

    def save_item(self, kind: str, data: dict) -> tuple[bool, str]:
        """物品面板写一格：写盘后立刻把那格重画，并把结果交回面板显示。"""
        data = dict(data)
        data["kind"] = kind
        self._pending_item = data
        self.dirty = True
        if self._apply(quiet=True, skip_stats=True):
            self._pending_item = None
            msg = f"第 {data['slot']} 格已写进去"
            if self.platform == "bedrock":
                msg += "（db 里新开了一个 log，进游戏才看得到；改前已整库备份）"
            self.win.status.setText(msg)
            return True, msg
        msg = self.win.status.text() or "写入失败"
        self._pending_item = None
        return False, msg

    # 原始 NBT
    def _tab_nbt(self) -> QWidget:
        host, v = self._tab_host()
        view = QPlainTextEdit()
        view.setReadOnly(True)
        try:
            text = inv.dump_text(self.dir)
        except Exception as e:  # noqa: BLE001
            text = f"读不出来：{e}"
        view.setPlainText(text)
        off = self.win.pal["text"]
        view.setStyleSheet(
            f"QPlainTextEdit {{ background: {rgba(self.win.pal['tone_inner'], 0.9)}; color: {off};"
            f" border: 1px solid {self.win.pal['inner_edge']};"
            f" border-radius: {max(2, self.win.radius - 8)}px; padding: 6px;"
            " font-family: Consolas; font-size: 9pt; }}")
        v.addWidget(view, 1)
        hint = self._lab("这里是 " + ("db 里 ~local_player 那棵 NBT 树" if self.platform == "bedrock"
                                      else "level.dat 的完整结构")
                         + "，只读。要改就用前面的分栏，改完自动写回。", "faint", 8)
        v.addWidget(hint)
        return host

    # 动作
    def _refresh_inv(self) -> None:
        try:
            self.inv_data = inv.read(self.dir, self.platform)
        except Exception:  # noqa: BLE001
            return

    def _apply(self, quiet: bool = False, skip_stats: bool = False) -> bool:
        try:
            if hasattr(self, "name_in"):
                changes = {
                    "name": self.name_in.text().strip(),
                    "gamemode": self.gm.currentData(),
                    "difficulty": self.diff.currentData(),
                    "cheats": bool(self.cheats.isChecked()),
                    "rules": {},
                }
                if getattr(self, "hardcore", None) is not None:
                    changes["hardcore"] = bool(self.hardcore.isChecked())
                for key, (kind, wgt) in self.rule_widgets.items():
                    changes["rules"][key] = wgt.isChecked() if kind == "bool" else wgt.value()
                worldedit.apply(self.dir, self.platform, changes)
            if not skip_stats and getattr(self, "inv_data", {}).get("available"):
                inv.set_stats(self.dir,
                              health=(float(self.stat_health.value())
                                      if self.stat_health is not None else None),
                              food=(int(self.stat_food.value())
                                    if self.stat_food is not None else None),
                              xp_level=int(self.stat_xp.value()))
            pend = getattr(self, "_pending_item", None)
            if pend:
                inv.set_item(self.dir, int(pend["slot"]), pend.get("id") or "",
                             int(pend.get("count") or 1), pend.get("enchants") or [],
                             pend.get("custom") or "", pend.get("nbt") or None)
                self._pending_item = None
                self._refresh_inv()
                self._repaint_grid(pend.get("kind") or "main")
            self.dirty = False
            if not quiet:
                self.win.status.setText("存档已写回（原 level.dat 已备份）")
                self.win.log(f"[存档] {worlds.world_title(self.world)} 已保存", "ok")
            return True
        except Exception as e:  # noqa: BLE001
            self.win.status.setText(f"保存失败：{e}")
            self.win.log(f"[存档] 保存失败：{e}", "err")
            return False

    def _backup(self) -> None:
        try:
            out = os.path.join(os.path.dirname(self.dir), "backups")
            dest = worlds.backup(self.dir, out, "手动")
            self.win.status.setText(f"已备份到 {os.path.basename(str(dest))}")
        except Exception as e:  # noqa: BLE001
            self.win.status.setText(f"备份失败：{e}")

    def _export(self) -> None:
        try:
            out = os.path.join(os.path.dirname(self.dir), "exports")
            os.makedirs(out, exist_ok=True)
            dest = worlds.export_mcworld(self.world, out)
            self.win.status.setText(f"已导出 {os.path.basename(str(dest))}")
        except Exception as e:  # noqa: BLE001
            self.win.status.setText(f"导出失败：{e}")

    def _close(self) -> None:
        if self.dirty:
            self._apply()
        for p in (getattr(self, "item_panels", {}) or {}).values():
            p.hide()                    # 浮窗是独立窗口，不随页面一起消失
        self.win.close_world_page()

class RecyclePage(QWidget):
    """回收站：列表 + 还原 + 彻底删除 + 清空。不弹窗，占满内容区。"""

    def __init__(self, win: "ML", base: str):
        super().__init__()
        self.win, self.base = win, base
        self.setStyleSheet("background: transparent;")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)

        torso = Card(win, 10, tier="card", parent=self)
        v = QVBoxLayout(torso)
        v.setContentsMargins(14, 10, 14, 12)
        v.setSpacing(8)
        head = QHBoxLayout()
        back = Btn(win, "← 返回内容", "ghost", parent=torso)
        back.clicked.connect(lambda: win.close_sub_page())
        head.addWidget(back)
        head.addSpacing(6)
        head.addWidget(win.lab("回收站", "text", 14, True), 1)
        v.addLayout(head)
        note = win.lab("删除的存档和模组都在这里，可以还原；彻底删除后无法恢复。", "faint", 9)
        note.setWordWrap(True)
        v.addWidget(note)

        self.list_box = QVBoxLayout()
        self.list_box.setSpacing(4)
        holder = QWidget()
        holder.setStyleSheet("background: transparent;")
        inner = QVBoxLayout(holder)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.setSpacing(4)
        inner.addLayout(self.list_box)
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.NoFrame)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sa.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        sa.viewport().setStyleSheet("background: transparent;")
        sa.setWidget(holder)
        v.addWidget(sa, 1)

        foot = QHBoxLayout()
        purge = Btn(win, "清空回收站", "ghost", parent=torso)
        purge.clicked.connect(self._purge_all)
        foot.addWidget(purge)
        foot.addStretch(1)
        close = Btn(win, "完成", "ghost", parent=torso)
        close.clicked.connect(lambda: win.close_sub_page())
        foot.addWidget(close)
        v.addLayout(foot)

        outer.addWidget(torso, 1)
        self._fill()
        win.style_widgets(self)
        win._auto_text()

    def _fill(self) -> None:
        while self.list_box.count():
            item = self.list_box.takeAt(0)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)   # 只 deleteLater 的话旧卡片会残留画面，叠在新内容上
                w.deleteLater()
        try:
            rows = gamedata.list_recycle(self.base)
        except Exception as e:  # noqa: BLE001
            self.list_box.addWidget(self.win.lab(f"读不出来：{e}", "dim", 9))
            return
        if not rows:
            self.list_box.addWidget(self.win.lab("回收站是空的", "faint", 9))
            self.list_box.addStretch(1)
            return
        for ent in rows:
            row = Card(self.win, tier="inner")
            h = QHBoxLayout(row)
            h.setContentsMargins(10, 6, 10, 6)
            h.addWidget(self.win.lab(str(ent.get("name") or "?"), "text", 10, True), 1)
            inst = ent.get("instance") or {}
            if inst.get("kind") in ("java", "bedrock"):
                h.addWidget(self.win.lab("Java 实例" if inst["kind"] == "java" else "基岩实例",
                                         "faint", 8))
            h.addWidget(self.win.lab(gamedata.human_size(int(ent.get("size") or 0)),
                                     "faint", 8))
            h.addWidget(self.win.lab(gamedata.fmt_time(ent.get("mtime")),
                                     "faint", 8))
            back = Btn(self.win, "还原", "soft", parent=row)
            back.clicked.connect(lambda _=False, e2=ent: self._restore(e2))
            h.addWidget(back)
            kill = Btn(self.win, "彻底删除", "ghost", parent=row)
            kill.clicked.connect(lambda _=False, e2=ent: self._purge(e2))
            h.addWidget(kill)
            self.list_box.addWidget(row)
        self.list_box.addStretch(1)

    def _restore(self, ent: dict) -> None:
        try:
            name = str(ent.get("name") or "")
            info = ent.get("instance") or {}
            if info.get("kind") in ("java", "bedrock"):
                # 整个实例要放回它自己的根目录，不能塞进 saves
                if info["kind"] == "bedrock":
                    root = bedrock.instances_dir(bedrock.versions_root())
                else:
                    root = os.path.join(self.win.mc_dir(), "versions")
                dst = gamedata.restore_from_recycle(ent, root)
                self.win.log(f"[回收站] 还原实例 → {dst}", "dim")
                self.win.status.setText(f"已还原实例到 {root}")
                self.win.scan()
                self._fill()
                return
            tabs = self.win._content_folders()
            kind = "saves" if ent.get("kind") == "world" else "mods"
            dest = tabs.get(kind) or tabs.get("root") or ""
            if kind == "saves":
                dest = tabs.get("saves") or dest
            gamedata.restore_from_recycle(ent, dest)
            self.win.status.setText(f"已还原 {name}")
            self._fill()
        except Exception as e:  # noqa: BLE001
            self.win.status.setText(f"还原失败：{e}")

    def _purge(self, ent: dict) -> None:
        try:
            gamedata.purge_recycle_item(ent)
            self.win.status.setText("已彻底删除")
            self._fill()
        except Exception as e:  # noqa: BLE001
            self.win.status.setText(f"删除失败：{e}")

    def _purge_all(self) -> None:
        try:
            for ent in gamedata.list_recycle(self.base):
                gamedata.purge_recycle_item(ent)
            self.win.status.setText("回收站已清空")
            self._fill()
        except Exception as e:  # noqa: BLE001
            self.win.status.setText(f"清空失败：{e}")
class HeadBar(Card):
    """没有系统标题栏了，按住这条顶栏拖动窗口，双击最大化 / 还原。"""

    def __init__(self, win: "ML"):
        super().__init__(win, tier="clear")
        self.win = win
        self._drag: QPoint | None = None

    def mousePressEvent(self, ev) -> None:  # noqa: N802
        if ev.button() == Qt.LeftButton and not self.win.isMaximized():
            self._drag = ev.globalPosition().toPoint() - self.win.frameGeometry().topLeft()
            ev.accept()
            return
        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev) -> None:  # noqa: N802
        if self._drag is not None and ev.buttons() & Qt.LeftButton:
            self.win.move(ev.globalPosition().toPoint() - self._drag)
            ev.accept()
            return
        super().mouseMoveEvent(ev)

    def mouseReleaseEvent(self, ev) -> None:  # noqa: N802
        self._drag = None
        super().mouseReleaseEvent(ev)

    def mouseDoubleClickEvent(self, ev) -> None:  # noqa: N802
        if ev.button() == Qt.LeftButton:
            self.win.toggle_max()
            ev.accept()
            return
        super().mouseDoubleClickEvent(ev)


class ML(QWidget):
    ROLES_D = dict(text="#101419", dim="#3d4552", faint="#6d7583", accent="#b25c00")
    ROLES_L = dict(text="#f5f7fb", dim="#ccd2db", faint="#9aa2b0", accent="#ffc078")

    def __init__(self, cfg: core_config.Config):
        super().__init__()
        self.cfg = cfg
        self.pal = dict(DARK if str(cfg.get("theme_mode")) == "dark" else LIGHT)
        self.pal["accent"] = (self._norm_hex(str(cfg.get("accent") or ""))
                              or self.pal["accent"])
        self.pal["accent_fg"] = self._fg_for(self.pal["accent"])
        self.alpha = self._alpha_from_cfg()
        raw_r = cfg.get("glass_radius")
        self.radius = 18 if raw_r is None else max(0, int(raw_r))
        # 转场动效：开关 + 时长（设置页可改，默认开、190ms）
        ANIM["on"] = bool(cfg.get("ui_anim", True))
        try:
            ANIM["ms"] = max(0, int(cfg.get("ui_anim_ms") or 190))
        except (TypeError, ValueError):
            ANIM["ms"] = 190
        self.cards: list[Card] = []
        self.btns: list[Btn] = []
        self.navs: list[NavBtn] = []
        self.labels: list[L] = []
        self.versions: list[dict] = []
        self.javas: list[dict] = []
        self.bed: dict = {}
        self.hits: list[dict] = []
        self.kind = "mod"
        self.inst_data: list[dict] = []
        self.cur_inst = ""
        self.content_inst = ""          # 内容页自己选的实例（默认跟当前实例）
        self.content_bed_inst = ""      # 基岩侧同理，存实例目录路径
        self.dlg: VersionDialog | None = None
        self._upd: dict = {}
        self._icons: dict[str, list[QLabel]] = {}
        self.bus = Bus()
        self.bus.scanDone.connect(self._on_scan)
        self.bus.line.connect(self._on_line)
        self.bus.exited.connect(lambda c: self._on_line(f"游戏进程结束（{c}）", "ok"))
        self.bus.hits.connect(self._fill_download)
        self.bus.versions.connect(self._on_versions)
        self.bus.icon.connect(self._on_icon)
        self.bus.worldsList.connect(self._fill_worlds)
        self.bus.stats.connect(self._on_stats)
        self.bus.account.connect(self._on_account)
        self.bus.device.connect(self._on_device)
        self.bus.jvDone.connect(self._on_jv_rows)
        self.bus.jvOpts.connect(self._on_jv_opts)
        self.bus.task.connect(self._on_task)
        self.bus.preHits.connect(self._on_pre_hits)
        self.bus.gdRows.connect(self._on_gd_rows)
        self.bus.gdkDone.connect(self._on_gdk_done)
        self.bus.updDone.connect(self._on_upd_done)

        icon = self._asset_path(os.path.join("assets", "icon.png"))
        if icon:
            self.setWindowIcon(QIcon(icon))
        self.setWindowTitle(f"Morning Launcher v{appupdate.APP_VERSION} · Qt")
        # 不要系统标题栏：自绘圆角 + 顶栏自己的最小化 / 最大化 / 关闭
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setMinimumSize(1000, 680)
        self.resize(1200, 820)
        self._wbtns: list[QPushButton] = []
        self._edges: str = ""            # 正在拖哪条边（tl / t / tr …）
        self._edge_from: QPoint | None = None
        self._edge_geo: QRect | None = None
        self.bd = Backdrop(self)
        self.bd.setGeometry(self.rect())

        self._outer = QVBoxLayout(self)
        self._outer.setContentsMargins(10, 10, 10, 10)
        self._outer.setSpacing(8)
        self._outer.addWidget(self._build_head())
        self.head_bar = self._outer.itemAt(0).widget()
        self._outer.addLayout(self._build_body(), 1)
        self._outer.addWidget(self._build_foot())
        self.setMouseTracking(True)      # 无边框窗口：靠鼠标移动自己报边缘光标

        self.apply_all()
        self._load_wallpaper()
        self._mark_modes()
        self._sync_platform()      # 页面全都建好后再同步一次：启动时的平台要落到各页
        try:
            instances.apply_default_isolation(self.cfg)
        except Exception as e:  # noqa: BLE001
            self.log(f"[隔离] 默认隔离迁移失败：{e}", "err")
        self.scan()
        self.load_hot()
        self._setup_drops()
        # 启动后自动去 GitHub Releases 看看有没有新版本；有就弹窗提示一键更新
        if bool(self.cfg.get("auto_check_update", True)) and not os.environ.get("ML_QUIET"):
            QTimer.singleShot(1800, lambda: self._check_update(False))

    # ---------------------------------------------------------------- 拖进来就导入
    def _setup_drops(self) -> None:
        """整窗接住拖进来的文件；输入框自己不收，才不会把路径当文字塞进去。

        后建的页面（存档详情、回收站）里的输入框也要扫一遍，所以这里做成可以反复调。
        """
        self.setAcceptDrops(True)
        if getattr(self, "drop_hint", None) is None:
            self.drop_hint = DropHint(self)
        for w in self.findChildren(QWidget):
            if isinstance(w, (QLineEdit, QPlainTextEdit)) and w.acceptDrops():
                w.setAcceptDrops(False)

    @staticmethod
    def _drop_paths(md) -> list[str]:
        if md is None or not md.hasUrls():
            return []
        out = []
        for u in md.urls():
            p = u.toLocalFile()
            if p and os.path.exists(p):
                out.append(os.path.normpath(p))
        return out

    def _drop_title(self, paths: list[str]) -> str:
        names = [dropdetect.quick_label(p) for p in paths[:3]]
        head = f"{len(paths)} 个项目" if len(paths) > 1 else names[0]
        more = f"（{names[0]} 等）" if len(paths) > 1 else ""
        return f"松手就导入：{head}{more}"

    def dragEnterEvent(self, ev) -> None:  # noqa: N802
        paths = self._drop_paths(ev.mimeData())
        if not paths:
            ev.ignore()
            return
        self.drop_hint.show_hint(self._drop_title(paths))
        ev.setDropAction(Qt.CopyAction)
        ev.accept()

    def dragMoveEvent(self, ev) -> None:  # noqa: N802
        if self._drop_paths(ev.mimeData()):
            ev.setDropAction(Qt.CopyAction)
            ev.accept()
        else:
            ev.ignore()

    def dragLeaveEvent(self, ev) -> None:  # noqa: N802
        if getattr(self, "drop_hint", None) is not None:
            self.drop_hint.hide()
        ev.accept()

    def dropEvent(self, ev) -> None:  # noqa: N802
        paths = self._drop_paths(ev.mimeData())
        if getattr(self, "drop_hint", None) is not None:
            self.drop_hint.hide()
        if not paths:
            ev.ignore()
            return
        ev.setDropAction(Qt.CopyAction)
        ev.accept()
        QTimer.singleShot(0, lambda p=list(paths): self._import_paths(p, "拖入"))

    # ---------------------------------------------------------------- 外观
    def _alpha_from_cfg(self) -> float:
        mode = str(self.cfg.get("glass_mode"))
        if mode == "off":
            return 1.0
        if mode == "full":
            return 0.12
        return 1.0 - int(self.cfg.get("glass_alpha") or 45) / 100.0

    def tier_alpha(self, tier: str) -> float:
        mode = str(self.cfg.get("glass_mode"))
        if mode == "off" or self.alpha >= 0.999:
            return 1.0
        if mode == "full":
            return FULL_A.get(tier, 0.6)
        p = max(0.0, min(1.0, self.alpha))       # 0 全实，1 全透
        return min(1.0, BASE_ALPHA.get(tier, 0.9) + BASE_GAIN.get(tier, 0.05) * (1.0 - p))

    def radius_for(self, r: int) -> int:
        return max(0, min(int(r), self.radius))

    def bg_dim(self) -> int:
        v = self.cfg.get("bg_dim")
        return 45 if v is None else max(0, min(90, int(v)))

    def _load_wallpaper(self) -> None:
        off = str(self.cfg.get("glass_mode")) == "off"
        dim = self.bg_dim() + int(self.pal.get("wall", 0))
        self.bd.setup("" if off else (self.cfg.get("bg_image") or ""),
                      min(90, dim), self.pal["base"])

    def apply_all(self) -> None:
        self.alpha = self._alpha_from_cfg()
        raw_r = self.cfg.get("glass_radius")
        self.radius = 18 if raw_r is None else max(0, int(raw_r))
        want = self._norm_hex(str(self.cfg.get("accent") or ""))
        if want and want != self.pal["accent"]:
            self.pal["accent"] = want
            self.pal["accent_fg"] = self._fg_for(want)
        pal = self.pal
        bar = ("QScrollBar:vertical { background: transparent; width: 8px; margin: 2px; }"
               f"QScrollBar::handle:vertical {{ background: {rgba(pal['text'], 0.26)};"
               " border-radius: 4px; min-height: 28px; }"
               f"QScrollBar::handle:vertical:hover {{ background: {rgba(pal['text'], 0.44)}; }}"
               "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }"
               "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }"
               "QScrollBar:horizontal { background: transparent; height: 8px; margin: 2px; }"
               f"QScrollBar::handle:horizontal {{ background: {rgba(pal['text'], 0.26)};"
               " border-radius: 4px; min-width: 28px; }"
               "QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }"
               "QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }")
        self.setStyleSheet(self.base_stylesheet(bar))
        # 列表里可能还挂着已经被 Qt 删掉的控件（销毁信号没跑到时），逐个兜住
        for c in list(self.cards):
            try:
                c.restyle()
            except RuntimeError:
                if c in self.cards:
                    self.cards.remove(c)
        for b in list(self.btns):
            try:
                b.restyle()
            except RuntimeError:
                if b in self.btns:
                    self.btns.remove(b)
        for n in self.navs:
            n.restyle()
        btn_play = getattr(self, "btn_play", None)
        if btn_play is not None:
            try:
                btn_play.setIcon(QIcon(nav_glyph("play", pal["accent_fg"], 32)))
            except RuntimeError:
                pass
        self.style_widgets(self)
        if getattr(self, "log_view", None) is not None:
            self.log_view.setStyleSheet(
                f"QPlainTextEdit {{ background: transparent; border: none; color: {pal['text']};"
                f" font-family: Consolas, 微软雅黑; font-size: 10pt; }}")
        self._auto_text()
        extra = (getattr(self, "pages", None) or {}).get("extras")
        if extra is not None:
            extra.apply_theme()          # 额外功能页里的自定义按钮跟着换色
        link = (getattr(self, "pages", None) or {}).get("link")
        if link is not None:
            link.apply_theme()           # 联机页的状态徽章 / 房间码跟着换色
        paper = getattr(self, "paper_page", None)
        if paper is not None:
            paper.apply_theme()          # 基岩版联机页（PaperConnect）同理
        self._sync_frame()               # 整窗玻璃 / 圆角 / 窗口按钮跟着主题走

    def base_stylesheet(self, bar: str = "") -> str:
        pal = self.pal
        return ("QWidget { background: transparent; }" + (bar or "")
                + SLIDER_CSS.replace("%ACCENT%", pal["accent"])
                .replace("%ACCENT2%", pal["accent"]))

    def dialog_qss(self, bar: str = "") -> str:
        """给独立 QDialog 用的一份同款底色 + 滚动条样式。"""
        bar = ("QScrollBar:vertical { background: transparent; width: 8px; margin: 2px; }"
               f"QScrollBar::handle:vertical {{ background: {rgba(self.pal['text'], 0.26)};"
               " border-radius: 4px; min-height: 28px; }}"
               "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }"
               "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }")
        return f"QDialog {{ background: {self.pal['page']}; }}" + self.base_stylesheet(bar)

    def style_widgets(self, root) -> None:
        """把输入类控件套上主题（主窗和各 QDialog 共用）。"""
        pal = self.pal
        for cb in root.findChildren(QComboBox):
            cb.setStyleSheet(combo_css(pal, self.alpha, max(2, self.radius - 6)))
        for sp in root.findChildren(QSpinBox):
            sp.setStyleSheet(f"QSpinBox {{ background: {rgba(pal['tone_widget'], min(1.0, self.alpha + 0.18))};"
                             f" color: {pal['text']}; border: 1px solid {pal['edge']};"
                             f" border-radius: {max(2, self.radius - 8)}px; padding: 3px 8px;"
                             " min-height: 20px; }")
        for cb in root.findChildren(QCheckBox):
            cb.setStyleSheet(f"QCheckBox {{ color: {pal['text']}; spacing: 6px; }}")
        for ed in root.findChildren(QLineEdit):
            ed.setStyleSheet(
                f"QLineEdit {{ background: {rgba(pal['tone_widget'], min(1.0, self.alpha + 0.18))};"
                f" color: {pal['text']}; border: 1px solid {pal['edge']};"
                f" border-radius: {max(2, self.radius - 8)}px; padding: 4px 9px; }}"
                f"QLineEdit:focus {{ border: 1px solid {pal['accent']}; }}")
        for te in root.findChildren(QPlainTextEdit):
            te.setStyleSheet(
                f"QPlainTextEdit {{ background: {rgba(pal['tone_inner'], min(1.0, self.alpha + 0.14))};"
                f" color: {pal['text']}; border: 1px solid {pal['edge']};"
                f" border-radius: {max(2, self.radius - 8)}px; padding: 6px 8px;"
                " font-family: Consolas, 微软雅黑; font-size: 10pt; }")
        # 滑块以前全靠系统默认，浅色主题下是一条蓝的，跟橙色主题不搭
        sl = SLIDER_CSS.replace("%ACCENT%", pal["accent"]).replace("%ACCENT2%", shade(pal["accent"], 0.12))
        for s in root.findChildren(QSlider):
            s.setStyleSheet(sl)

    def _auto_text(self) -> None:
        img = self.bd.image()
        alive: list[L] = []
        for lb in self.labels:
            try:
                if not lb.isVisible():
                    alive.append(lb)
                    continue
            except RuntimeError:          # 列表刷新时旧标签已经被 C++ 删掉了
                continue
            alive.append(lb)
            pal = self.pal
            role = getattr(lb, "role", "text")
            color = pal.get(role, pal["text"])
            if img is not None and self.alpha < 0.75:
                pt = lb.mapTo(self, QPoint(0, 0))
                x0 = max(0, min(img.width() - 1, pt.x()))
                y0 = max(0, min(img.height() - 1, pt.y()))
                x1 = max(x0 + 1, min(img.width(), pt.x() + max(1, lb.width())))
                y1 = max(y0 + 1, min(img.height(), pt.y() + max(1, lb.height())))
                one = img.copy(x0, y0, x1 - x0, y1 - y0).scaled(
                    1, 1, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
                lum = QColor(one.pixel(0, 0)).lightness() / 255.0
                lum *= 1.0 - self.bg_dim() / 100.0
                lum *= 1.0 - int(self.pal.get("wall", 0)) / 100.0
                tone_lum = QColor(pal["tone_page"]).lightness() / 255.0
                eff = lum * (1.0 - self.tier_alpha("page")) + tone_lum * self.tier_alpha("page")
                if eff < 0.5 and role != "accent":
                    color = self.ROLES_L.get(role, color)
            lb.setStyleSheet(f"color: {color}; background: transparent; border: none;")
        self.labels = alive

    # ---------------------------------------------------------------- 结构
    def lab(self, text: str, role: str = "text", size: int = 10, bold: bool = False) -> L:
        lb = L(text, role, size, bold)
        self.labels.append(lb)
        return lb

    def _build_head(self) -> Card:
        card = HeadBar(self)
        card.setFixedHeight(64)
        h = QHBoxLayout(card)
        h.setContentsMargins(4, 4, 0, 4)
        logo = Card(self, 12, tier="inner")
        logo.setFixedSize(50, 50)
        lt = QVBoxLayout(logo)
        lt.setContentsMargins(6, 6, 6, 6)
        icon = self._asset_path(os.path.join("assets", "icon.png"))
        if icon:
            il = QLabel(logo)
            il.setAlignment(Qt.AlignCenter)
            il.setStyleSheet("background: transparent; border: none;")
            il.setPixmap(QPixmap(icon).scaled(36, 36, Qt.KeepAspectRatio,
                                              Qt.SmoothTransformation))
            lt.addWidget(il)
        else:
            lm = self.lab("ML", "accent", 17, True)
            lm.setAlignment(Qt.AlignCenter)
            lt.addWidget(lm)
        h.addWidget(logo)
        titles = QVBoxLayout()
        titles.setContentsMargins(10, 0, 0, 0)
        titles.setSpacing(0)
        titles.addWidget(self.lab("Morning Launcher", "text", 16, True))
        titles.addWidget(self.lab("Java · Bedrock", "dim", 9))
        h.addLayout(titles)
        h.addStretch(1)
        self.platform = str(self.cfg.get("platform") or "java")
        self.plat_java = Btn(self, "Java 版", "soft")
        self.plat_bed = Btn(self, "基岩版", "soft")
        for b, key in ((self.plat_java, "java"), (self.plat_bed, "bedrock")):
            b.setFixedWidth(78)
            b.clicked.connect(lambda _=False, k=key: self.set_platform(k))
            h.addWidget(b)
        h.addSpacing(10)
        self.head_hint = self.lab("正在扫描…", "dim", 10)
        h.addWidget(self.head_hint)
        self.btn_refresh = Btn(self, "刷新", "soft")
        self.btn_refresh.clicked.connect(self.scan)
        self.btn_update = Btn(self, "发现新版本", "accent")
        self.btn_update.setVisible(False)
        self.btn_update.setToolTip("发现新版本，点这里查看并一键更新")
        self.btn_update.clicked.connect(self._show_update_dialog)
        h.addWidget(self.btn_update)
        h.addWidget(self.btn_refresh)

        h.addSpacing(10)
        self._task = None
        self.task_btn = Btn(self, "任务", "soft")
        self.task_btn.setFixedWidth(62)
        self.task_btn.clicked.connect(lambda _=False: self._task_open())
        h.addWidget(self.task_btn)
        self.task_box = QWidget(self)
        self.task_box.setFixedWidth(160)
        tv = QVBoxLayout(self.task_box)
        tv.setContentsMargins(2, 2, 2, 2)
        tv.setSpacing(2)
        self.task_name = self.lab("当前无任务", "faint", 9)
        self.task_bar = QProgressBar()
        self.task_bar.setRange(0, 100)
        self.task_bar.setValue(0)
        self.task_bar.setTextVisible(False)
        self.task_bar.setFixedSize(150, 6)
        self.task_bar.setStyleSheet(
            "QProgressBar { background: rgba(128,138,155,0.35); border: none;"
            " border-radius: 3px; }"
            f"QProgressBar::chunk {{ background: {self.pal['accent']}; border-radius: 3px; }}")
        tv.addWidget(self.task_name)
        tv.addWidget(self.task_bar)
        self.task_box.setVisible(False)
        h.addWidget(self.task_box, 0)
        h.addSpacing(14)
        h.addWidget(self._win_btns())
        return card

    def _win_btns(self) -> QWidget:
        """顶栏最右边的三个圆钮：最小化 / 最大化 / 关闭。"""
        box = QWidget(self)
        box.setStyleSheet("background: transparent;")
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 6, 0)
        h.setSpacing(4)
        self.btn_min = self._win_btn("–", "最小化", self.showMinimized)
        self.btn_max = self._win_btn("□", "最大化", self.toggle_max)
        self.btn_close = self._win_btn("✕", "关闭", self.close, close=True)
        for b in (self.btn_min, self.btn_max, self.btn_close):
            h.addWidget(b)
        return box

    def _win_btn(self, text: str, tip: str, slot, close: bool = False) -> QPushButton:
        b = QPushButton(text, self)
        b.setFixedSize(28, 26)
        b.setToolTip(tip)
        b.setCursor(Qt.PointingHandCursor)
        b.setFont(QFont("Microsoft YaHei UI", 10))
        b.clicked.connect(lambda _=False: slot())
        b._close = close
        self._wbtns.append(b)
        return b

    def _style_win_btns(self) -> None:
        pal = self.pal
        for b in getattr(self, "_wbtns", []):
            try:
                if getattr(b, "_close", False):
                    hover = "#e5484d"
                    hv_fg = "#ffffff"
                else:
                    hover = rgba(pal["text"], 0.12)
                    hv_fg = pal["text"]
                b.setStyleSheet(
                    f"QPushButton {{ background: transparent; color: {pal['dim']};"
                    " border: none; border-radius: 13px; }"
                    f"QPushButton:hover {{ background: {hover}; color: {hv_fg}; }}")
                if b is getattr(self, "btn_max", None):
                    b.setText("❐" if self.isMaximized() else "□")
            except RuntimeError:
                pass

    # ------------------------------------------------------------ 顶部任务条
    def _task_start(self, name: str) -> None:
        self._task = {"name": name, "pct": 0}
        self.task_name.setText(name if len(name) <= 20 else name[:19] + "…")
        self.task_name.setStyleSheet(f"color: {self.pal['text']}; background: transparent;"
                                     " border: none;")
        self.task_bar.setValue(0)
        self.task_box.setVisible(True)

    def _task_step(self, pct: int, text: str = "") -> None:
        if not self._task:
            return
        p = max(0, min(100, int(pct)))
        self._task["pct"] = p
        if text:
            self._task["text"] = text
        try:
            self.task_bar.setValue(p)
            if text:
                self.task_name.setText(text if len(text) <= 24 else text[:23] + "…")
        except RuntimeError:
            pass

    def _task_end(self, msg: str = "") -> None:
        self._task = None
        try:
            self.task_box.setVisible(False)
            self.task_name.setText("当前无任务")
            self.task_name.setStyleSheet(f"color: {self.pal['faint']};"
                                         " background: transparent; border: none;")
            self.task_bar.setValue(0)
        except RuntimeError:
            pass
        if msg:
            self.status.setText(msg)

    def _on_task(self, name: str, pct: int, text: str) -> None:
        if not name:
            self._task_end("")
        else:
            if not self._task:
                self._task_start(name)
            self._task_step(pct, text)

    def _task_open(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("任务")
        dlg.setFixedWidth(360)
        v = QVBoxLayout(dlg)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(8)
        if not self._task:
            lb = QLabel("当前无任务")
            lb.setStyleSheet(f"color: {self.pal['text']}; font-size: 12px;")
            v.addWidget(lb)
            sub = QLabel("下载、安装、解包开始后会在这里显示名字和进度。")
            sub.setWordWrap(True)
            sub.setStyleSheet(f"color: {self.pal['faint']}; font-size: 11px;")
            v.addWidget(sub)
        else:
            name = QLabel(self._task.get("name") or "")
            name.setStyleSheet(f"color: {self.pal['text']}; font-size: 12px; font-weight: 600;")
            v.addWidget(name)
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(self._task.get("pct") or 0)
            bar.setFixedHeight(8)
            bar.setTextVisible(False)
            bar.setStyleSheet(
                "QProgressBar { background: rgba(128,138,155,0.35); border: none;"
                " border-radius: 4px; }"
                f"QProgressBar::chunk {{ background: {self.pal['accent']}; border-radius: 4px; }}")
            v.addWidget(bar)
            pct = QLabel(f"{self._task.get('pct') or 0}%")
            pct.setStyleSheet(f"color: {self.pal['dim']}; font-size: 11px;")
            v.addWidget(pct)
            caption = QLabel("当前状态")
            caption.setStyleSheet(f"color: {self.pal['faint']}; font-size: 10px;")
            v.addWidget(caption)
            stage = QLabel(self._task.get("text") or "…")
            stage.setWordWrap(True)
            stage.setMinimumHeight(18)
            stage.setStyleSheet(
                f"color: {self.pal['text']}; font-size: 11px; font-weight: 600;")
            v.addWidget(stage)
            timer = QTimer(dlg)
            timer.setInterval(300)

            def tick() -> None:
                if not self._task:
                    name.setText("任务已结束")
                    bar.setValue(100)
                    pct.setText("100%")
                    stage.setText("完成")
                    timer.stop()
                    return
                bar.setValue(self._task.get("pct") or 0)
                pct.setText(f"{self._task.get('pct') or 0}%")
                stage.setText(self._task.get("text") or "…")

            timer.timeout.connect(tick)
            timer.start()
        b = QPushButton("关闭", dlg)
        b.setCursor(Qt.PointingHandCursor)
        b.setMinimumHeight(30)
        b.setMinimumWidth(72)
        b.setStyleSheet(
            f"QPushButton {{ background: {rgba(self.pal['tone_widget'], 0.9)};"
            f" color: {self.pal['text']}; border: 1px solid {self.pal['inner_edge']};"
            f" border-radius: 6px; padding: 4px 14px; }}"
            f"QPushButton:hover {{ background: {self.pal['accent']};"
            f" color: {self.pal['accent_fg']}; }}")
        b.clicked.connect(dlg.accept)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(b)
        v.addLayout(row)
        dlg.exec()

    def _build_body(self) -> QHBoxLayout:
        body = QHBoxLayout()
        body.setSpacing(8)
        side_card = Card(self, tier="nav")
        side_card.setFixedWidth(52)
        side = QVBoxLayout(side_card)
        side.setContentsMargins(6, 10, 6, 10)
        side.setSpacing(8)
        self.stack = SmoothStack(self, scale=1.0, slide=16)
        self.stack.setStyleSheet("background: transparent;")
        for i, (name, key, icon) in enumerate(NAV):
            b = NavBtn(self, name, icon)
            b.clicked.connect(lambda _=False, idx=i: self.go(idx))
            self.navs.append(b)
            side.addWidget(b)
        side.addStretch(1)
        body.addWidget(side_card)

        self.pages = {
            "launch": self._page_launch(),
            "instances": self._page_instances(),
            "content": self._page_content(),
            "download": self._page_download(),
            "account": self._page_account(),
            "settings": self._page_settings(),
            "link": self._page_link(),
            "extras": self._page_extras(),
            "log": self._page_log(),
        }
        for p in self.pages.values():
            self.stack.addWidget(p)
        self.world_holder = QWidget()
        self.world_holder.setStyleSheet("background: transparent;")
        wl = QVBoxLayout(self.world_holder)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.setSpacing(0)
        self.world_box = wl
        self._world_page = None
        self.stack.addWidget(self.world_holder)
        body.addWidget(self.stack, 1)
        self.go(0)
        return body

    def _build_foot(self) -> Card:
        card = Card(self, 10, tier="clear")
        card.setFixedHeight(30)
        h = QHBoxLayout(card)
        h.setContentsMargins(12, 2, 12, 2)
        self.status = self.lab("就绪", "dim", 9)
        self.status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        h.addWidget(self.status, 1)
        # 版本号只认 core/update.py 的 APP_VERSION，别再手写死数字，
        # 不然标题栏是 v1.0.0、底栏还是老的 v1.4.0，用户一眼就看出对不上
        self.ver_lab = self.lab(f"v{appupdate.APP_VERSION} · Qt", "faint", 9)
        h.addWidget(self.ver_lab)
        return card

    def _vscroll(self, inner: QWidget | None = None) -> tuple[QScrollArea, QVBoxLayout]:
        """透明滚动区；传了 inner 就把它装进去（inner 自己已有布局时原样用）。"""
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        sc.viewport().setStyleSheet("background: transparent;")
        if inner is None:
            inner = QWidget()
            inner.setStyleSheet("background: transparent;")
            lay = QVBoxLayout(inner)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(6)
        else:
            inner.setStyleSheet("background: transparent;")
            lay = inner.layout() or QVBoxLayout(inner)
        sc.setWidget(inner)
        return sc, lay

    def _page(self, tier: str = "page") -> tuple[QWidget, QVBoxLayout]:
        page = Card(self, tier=tier)
        pv = QVBoxLayout(page)
        pv.setContentsMargins(6, 6, 6, 6)
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.NoFrame)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sa.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        sa.viewport().setStyleSheet("background: transparent;")
        host = QWidget()
        host.setStyleSheet("background: transparent;")
        lay = QVBoxLayout(host)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)
        sa.setWidget(host)
        pv.addWidget(sa)
        return page, lay

    def _title(self, lay: QVBoxLayout, text: str, sub: str = "") -> None:
        lay.addWidget(self.lab(text, "text", 15, True))
        if sub:
            lay.addWidget(self.lab(sub, "dim", 10))

    def _sect(self, lay: QVBoxLayout, title: str, sub: str = "") -> Card:
        card = Card(self, tier="card")
        v = QVBoxLayout(card)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(6)
        v.addWidget(self.lab(title, "text", 11, True))
        if sub:
            v.addWidget(self.lab(sub, "dim", 9))
        card.body = v              # 调用方继续往同一份布局里塞东西，别再建第二个布局
        lay.addWidget(card)
        return card

    # ---------------------------------------------------------------- 启动页
    def _page_launch(self) -> QWidget:
        sa, lay = self._page()
        head = QHBoxLayout()
        head.setSpacing(10)
        htxt = QVBoxLayout()
        htxt.setSpacing(0)
        htxt.addWidget(self.lab("启动游戏", "text", 15, True))
        htxt.addWidget(self.lab("一个窗口，双端都在", "faint", 9))
        head.addLayout(htxt)
        head.addStretch(1)
        self.plat_hint = self.lab("", "dim", 9)
        head.addWidget(self.plat_hint)
        lay.addLayout(head)

        body = QHBoxLayout()
        body.setSpacing(10)

        # ---- 左：档案 + 版本 + 启动（PCL 的排法）
        left = Card(self, tier="card")
        left.setFixedWidth(300)
        lv = QVBoxLayout(left)
        lv.setContentsMargins(14, 12, 14, 12)
        lv.setSpacing(6)
        b_acc = Btn(self, "档案选择  ›", "soft", parent=left)
        b_acc.clicked.connect(lambda: self.go(4))
        lv.addWidget(b_acc)
        self.ver_label = self.lab("版本选择", "dim", 9)
        lv.addWidget(self.ver_label)
        self.ver_combo = QComboBox()
        self.ver_combo.setMinimumWidth(180)
        self.ver_combo.currentIndexChanged.connect(lambda _i: self._sync_version_card())
        lv.addWidget(self.ver_combo)
        self.acc_label = self.lab("账号", "dim", 9)
        lv.addWidget(self.acc_label)
        self.acc_combo = QComboBox()
        self.acc_combo.setMinimumWidth(180)
        self._fill_accounts()
        lv.addWidget(self.acc_combo)
        lv.addSpacing(4)
        self.bed_label = self.lab("基岩实例", "dim", 9)
        lv.addWidget(self.bed_label)
        self.bed_combo = QComboBox()
        self.bed_combo.currentIndexChanged.connect(lambda _i: self._sync_platform())
        lv.addWidget(self.bed_combo)

        lv.addStretch(1)
        self.side_hint = self.lab("", "faint", 8)
        self.side_hint.setAlignment(Qt.AlignCenter)
        self.side_hint.setWordWrap(True)
        lv.addWidget(self.side_hint)

        self.btn_play = Btn(self, "启动游戏", "accent", parent=left)
        self.btn_play.setIconSize(QSize(14, 14))
        self.btn_play.setMinimumHeight(48)
        self.btn_play.clicked.connect(self.launch)
        lv.addWidget(self.btn_play)
        self.play_sub = self.lab("未选择版本", "faint", 8)
        self.play_sub.setAlignment(Qt.AlignCenter)
        lv.addWidget(self.play_sub)
        self.java_status = self.lab("等待启动", "faint", 8)
        self.java_status.setAlignment(Qt.AlignCenter)
        self.java_status.setWordWrap(True)
        lv.addWidget(self.java_status)
        lv.addWidget(self.lab("", "faint", 2))
        # 只留「商店安装」：版本设置点进去是设置页（外观），存档目录也跟存档页对不上，
        # 内容页已经覆盖存档，两个都删掉。
        b_store = Btn(self, "商店安装", "ghost", parent=left)
        b_store.clicked.connect(lambda _=False: self._open_store())
        lv.addWidget(b_store)
        body.addWidget(left)

        # ---- 右：版本详情 + 基岩
        right = QVBoxLayout()
        right.setSpacing(10)
        vcard = Card(self, tier="card")
        vv = QVBoxLayout(vcard)
        vv.setContentsMargins(14, 12, 14, 12)
        vv.setSpacing(4)
        vhead = QHBoxLayout()
        vhead.setSpacing(10)
        self.ver_icon = Card(self, 8, tier="inner", parent=vcard)
        self.ver_icon.setFixedSize(44, 44)
        vi = QVBoxLayout(self.ver_icon)
        vi.setContentsMargins(0, 0, 0, 0)
        vb = self.lab("?", "accent", 15, True)
        vb.setAlignment(Qt.AlignCenter)
        vi.addWidget(vb)
        vhead.addWidget(self.ver_icon)
        vt = QVBoxLayout()
        vt.setSpacing(1)
        self.ver_title = self.lab("未选择版本", "text", 15, True)
        vt.addWidget(self.ver_title)
        self.java_badge = self.lab("扫描中…", "faint", 8)
        vt.addWidget(self.java_badge)
        vhead.addLayout(vt, 1)
        vv.addLayout(vhead)
        self.version_hint = self.lab("正在扫描 .minecraft/versions …", "faint", 8)
        self.version_hint.setWordWrap(True)
        vv.addWidget(self.version_hint)
        vv.addSpacing(6)

        memrow = QHBoxLayout()
        memrow.addWidget(self.lab("内存分配", "dim", 9))
        memrow.addStretch(1)
        self.mem = QSlider(Qt.Horizontal)
        self.mem.setRange(1024, 16384)
        self.mem.setSingleStep(256)
        self.mem.setValue(int(self.cfg.get("memory_mb") or 4096))
        self.mem.valueChanged.connect(self._mem_changed)
        self.mem_lab = self.lab(f"{self.mem.value()} MB", "text", 9, True)
        memrow.addWidget(self.mem_lab)
        vv.addLayout(memrow)
        vv.addWidget(self.mem)

        wrow = QHBoxLayout()
        wrow.setSpacing(4)
        wrow.addWidget(self.lab("窗口尺寸", "dim", 9))
        wrow.addStretch(1)
        self.w_sp = QSpinBox()
        self.h_sp = QSpinBox()
        for sp, key, dv in ((self.w_sp, "window_width", 1024), (self.h_sp, "window_height", 640)):
            sp.setRange(320, 3840)
            sp.setValue(int(self.cfg.get(key) or dv))
            sp.setButtonSymbols(QSpinBox.NoButtons)
            sp.setFixedWidth(72)
            sp.setFixedHeight(28)
        wrow.addWidget(self.w_sp)
        wrow.addWidget(self.lab("×", "faint", 9))
        wrow.addWidget(self.h_sp)
        wrow.addSpacing(8)
        self.full = QCheckBox("全屏")
        self.full.setChecked(bool(self.cfg.get("fullscreen")))
        wrow.addWidget(self.full)
        vv.addLayout(wrow)

        jrow = QHBoxLayout()
        jrow.addWidget(self.lab("Java 引擎", "dim", 9))
        jrow.addStretch(1)
        jb = Btn(self, "更换", "ghost", parent=vcard)
        jb.setFixedWidth(64)
        jb.clicked.connect(self._pick_java)
        jrow.addWidget(jb)
        vv.addLayout(jrow)
        self.java_lbl = self.lab("正在检测…", "faint", 8)
        self.java_lbl.setWordWrap(True)
        vv.addWidget(self.java_lbl)
        vv.addStretch(1)
        vbtn = QHBoxLayout()
        vbtn.setSpacing(6)
        for text, cb in (("补全依赖", self._ensure_deps), ("安装版本", self._open_install),
                         ("游戏目录", lambda: self._open_dir(self.mc_dir()))):
            b = Btn(self, text, "ghost", parent=vcard)
            b.clicked.connect(lambda _=False, f=cb: f())
            vbtn.addWidget(b)
        vv.addLayout(vbtn)
        right.addWidget(vcard)
        self.vcard = vcard

        bcard = Card(self, tier="card")
        self.bedrock_card = bcard
        bv = QVBoxLayout(bcard)
        bv.setContentsMargins(14, 10, 14, 10)
        bv.setSpacing(3)
        bhead = QHBoxLayout()
        bhead.addWidget(self.lab("基岩版", "text", 12, True))
        bhead.addWidget(self.lab("Windows UWP / GDK", "faint", 8))
        bhead.addStretch(1)
        bv.addLayout(bhead)
        self.bedrock_state = self.lab("检测中…", "dim", 12, True)
        bv.addWidget(self.bedrock_state)
        self.bedrock_detail = self.lab("正在查询 Microsoft Store 应用包…", "faint", 8)
        self.bedrock_detail.setWordWrap(True)
        bv.addWidget(self.bedrock_detail)
        self.bedrock_note = self.lab(
            "商店安装版直接唤起；解包实例（含 AppxManifest.xml）启动时先注册成包再唤起，"
            "GDK 实例也走同一条路（注册不上才直接跑 exe）；不改游戏文件，DLL 只注入 preload 里放的那几个。",
            "faint", 8)
        self.bedrock_note.setWordWrap(True)
        bv.addWidget(self.bedrock_note)
        self.bed_tips = QVBoxLayout()
        self.bed_tips.setSpacing(1)
        for line in ("启动前注册成包，不把游戏文件写进系统目录",
                     "GDK 实例自动注入DLL。",
                     "存档与配置留在实例目录内，切换版本不会丢"):
            self.bed_tips.addWidget(self.lab("· " + line, "faint", 8))
        bv.addLayout(self.bed_tips)

        self.bed_off = QCheckBox("离线模式")
        self.bed_off.setChecked(bool(self.cfg.get("bedrock_offline")))
        self.bed_off.stateChanged.connect(self._toggle_bedrock_offline)
        bv.addWidget(self.bed_off)
        self.bed_off_note = self.lab("", "faint", 8)
        self.bed_off_note.setWordWrap(True)
        bv.addWidget(self.bed_off_note)
        modrow = QHBoxLayout()
        bm = Btn(self, "DLL 模组", "ghost", parent=bcard)
        bm.setFixedWidth(88)
        bm.clicked.connect(lambda: self._open_dir(self.bedrock_preload()))
        modrow.addWidget(bm)
        self.bed_mod_btn = bm
        self.bed_mode_note = self.lab("", "faint", 8)
        self.bed_mode_note.setWordWrap(True)
        modrow.addWidget(self.bed_mode_note, 1)
        bv.addLayout(modrow)
        self.bedrock_btn = Btn(self, "启动基岩版", "accent", parent=bcard)
        self.bedrock_btn.setMinimumHeight(44)
        self.bedrock_btn.clicked.connect(self._start_bedrock)
        bv.addWidget(self.bedrock_btn)
        right.addWidget(bcard)
        right.addStretch(1)
        body.addLayout(right, 1)
        lay.addLayout(body)
        lay.addStretch(1)
        self._sync_platform()
        return sa

    def set_platform(self, key: str) -> None:
        self.platform = key
        self.cfg.set("platform", key)
        if key == "bedrock":
            self._fill_bedrock()
        self._sync_platform()
        self.refresh_content_platform()      # 内容页立刻换成这一端的目录和分类
        if hasattr(self, "inst_list"):       # 实例页已经建过的话，列表/详情也跟着换端
            self._refresh_instances()
        extra = (getattr(self, "pages", None) or {}).get("extras")
        if extra is not None:
            extra.set_platform(key)          # 额外功能页里的指令池跟着换 Java / 基岩
        self._flash_switch()

    def _flash_switch(self) -> None:
        """Java / 基岩互切：整块内容区淡入一下（不换页，只是内容整体换了一套）。"""
        st = getattr(self, "stack", None)
        if st is None:
            return
        st.flash(0.32, None, 8)

    def bed_builds(self) -> list:
        try:
            return bedrock.list_instances(bedrock.versions_root(), limit=50)
        except Exception:  # noqa: BLE001
            return []

    def bed_inst_dir(self) -> str:
        """当前基岩实例目录：跟启动页选的那个保持一致。"""
        path = str(self.cfg.get("last_bedrock_instance") or "")
        if path and os.path.isdir(path):
            return path
        name = str(self.cfg.get("bedrock_instance") or "")
        builds = self.bed_builds()
        if name:
            for b in builds:
                if os.path.basename(str(b.get("path") or "").rstrip("\\/")) == name:
                    return str(b["path"])
        return str(builds[0]["path"]) if builds else ""

    def bed_version_hint(self) -> str:
        """基岩世界自己不一定记版本，用它所在实例的目录名兜一下。"""
        inst = self.bed_inst_dir()
        return os.path.basename((inst or "").rstrip("\\/"))

    def bed_family(self, inst: str) -> str:
        if not inst:
            return ""
        try:
            return bedrock.guess_family_from_dir(inst)
        except Exception:  # noqa: BLE001
            return ""

    def _fill_bedrock(self) -> None:
        bed = self.bed or {}
        apps = bed.get("apps") or []
        stores = [a for a in apps if a.get("kind") != "instance"]
        insts_reg = [a for a in apps if a.get("kind") == "instance"]
        if bed.get("supported") is False:
            self.bedrock_state.setText("不支持")
            self.bedrock_detail.setText(bed.get("reason") or "这台机器装不了 UWP 版")
        elif stores:
            first = stores[0]
            self.bedrock_state.setText("已检测到商店安装版")
            self.bedrock_detail.setText(
                f"{first.get('label') or 'Minecraft'} · {first.get('version') or ''} · {first.get('aumid') or ''}")
        elif insts_reg:
            self.bedrock_state.setText(f"已注册 {len(insts_reg)} 个实例")
            self.bedrock_detail.setText(
                f"{insts_reg[0].get('version') or ''} · 已注册成包，可直接唤起")
        else:
            self.bedrock_state.setText("未检测到商店版")
            self.bedrock_detail.setText("可以装解包实例（下载页 → 基岩版），或点下面「商店安装」。")

        # 和 bed_builds() 用同一个根，不然一边能扫到实例、一边是空的
        root = bedrock.versions_root()
        insts = []
        try:
            insts = bedrock.list_instances(root) if root else []
        except Exception:  # noqa: BLE001
            insts = []
        self.bed_combo.blockSignals(True)
        self.bed_combo.clear()
        self.bed_combo.addItem("（用商店安装版）", "")
        for it in insts:
            label = it.get("name") or it.get("instance") or os.path.basename(
                str(it.get("path") or "").rstrip("\\/"))
            ver = str(it.get("version") or "")
            kind = "GDK" if it.get("kind") == "gdk" else "UWP"
            head = label if not ver or ver == label else f"{label} · {ver}"
            self.bed_combo.addItem(f"{head} · {kind}", it.get("path"))
        if not insts:
            self.bed_combo.setItemText(0, "（没有实例：去下载页装「基岩版 GDK」）")
        last = self.cfg.get("last_bedrock_instance") or ""
        for i in range(self.bed_combo.count()):
            if self.bed_combo.itemData(i) == last:
                self.bed_combo.setCurrentIndex(i)
        if not last and len(insts) == 1:
            # 只有一个实例就直接选中它，别让人对着「用商店安装版」发呆
            self.bed_combo.setCurrentIndex(1)
        self.bed_combo.blockSignals(False)
        self._update_bed_note()
        self._sync_platform()

    def _toggle_bedrock_offline(self, *_a) -> None:
        on = bool(self.bed_off.isChecked())
        self.cfg.set("bedrock_offline", on)
        self.bed_off_note.setText(
            "离线启动：不注册应用包、不联网、不登录 Xbox 账号、不走在线许可校验，直接运行"
            "已安装的游戏（preload 里的 DLL 照样注入）。该方式只改变启动流程，不改变游戏许可状态。"
            if on else "关掉后按正常流程注册包身份、登录并校验 Xbox 账号，成就和联机都正常。")
        self._update_bed_note()

    def _update_bed_note(self) -> None:
        if not hasattr(self, "bed_mode_note"):
            return
        path = self.bed_combo.currentData() if hasattr(self, "bed_combo") else ""
        if not path:
            self.bed_mode_note.setText("选一个实例才能注入 DLL；商店版走官方启动。")
            return
        try:
            from core import dllmods
            mods = dllmods.list_mods(path)
            n = len([m for m in mods if m.get("enabled")])
        except Exception:  # noqa: BLE001
            n = 0
        self.bed_mode_note.setText(
            f"{n} 个 DLL 将在启动时注入"
            if n else "preload 是空的。")

    def _preload_list(self, path: str) -> list[str]:
        try:
            from core import dllmods
            return dllmods.enabled_dlls(path)
        except Exception:  # noqa: BLE001
            return []

    def _start_bedrock(self) -> None:
        path = self.bed_combo.currentData() if hasattr(self, "bed_combo") else ""
        job = "启动基岩版"
        if not path:
            # 「用商店安装版」：只认真正的商店版，注册过的实例不算
            apps = [a for a in (self.bed or {}).get("apps") or [] if a.get("kind") != "instance"]
            if not apps:
                self.status.setText("没检测到商店版：上面选一个实例，或去下载页装基岩版 GDK")
                return
            aumid = apps[0]["aumid"]
            label = apps[0].get("label") or "Minecraft"

            def run_store() -> None:
                self.bus.task.emit(job, 10, f"正在唤起商店版 {label}…")
                ok, err = bedrock.launch(aumid)
                self.log(f"[基岩版] {'已唤起 ' if ok else ''}{err or label}", "ok" if ok else "err")
                if ok:
                    self.bus.task.emit(job, 75, "正在等待游戏窗口显现…")
                    seen, title = winwait.wait_window(exe_name="Minecraft.Windows.exe", timeout=90)
                    if seen:
                        self.bus.task.emit(job, 100, f"游戏窗口已出现 · {title[:18]}")
                        self.status.setText("基岩版已启动")
                    else:
                        self.bus.task.emit(job, 100, "没等到游戏窗口，去看日志")
                        self.status.setText("已唤起基岩版，但没看到窗口")
                else:
                    self.bus.task.emit(job, 100, "唤起失败")
                    self.status.setText(f"启动失败：{err}")
                self.bus.task.emit("", 0, "")

            threading.Thread(target=run_store, daemon=True).start()
            return
        self.cfg.set("last_bedrock_instance", path)
        self.bedrock_btn.setEnabled(False)
        self.status.setText("正在注册并唤起基岩实例…")
        offline = bool(self.bed_off.isChecked())
        inject = self._preload_list(path)
        try:
            isolate = bedrock.is_isolated(self.cfg, path)   # 按实例的版本隔离开关
        except Exception:  # noqa: BLE001
            isolate = bool(self.cfg.get("bedrock_isolate", True))

        def work() -> None:
            try:
                ok, err = bedrock.launch_dir(
                    path, log=lambda m: self.log(f"[基岩版] {m}", "dim"),
                    offline=offline, inject_dlls=inject, isolate=isolate,
                    progress=lambda pct, text: self.bus.task.emit(job, pct, text))
                if ok:
                    self.log("[基岩版] 已启动", "ok")
                    self.bus.task.emit(job, 75, "正在等待游戏窗口显现…")
                    seen, title = winwait.wait_window(exe_name="Minecraft.Windows.exe",
                                                      timeout=90)
                    if seen:
                        self.bus.task.emit(job, 100, f"游戏窗口已出现 · {title[:18]}")
                        self.status.setText("基岩版已启动")
                    else:
                        self.bus.task.emit(job, 100, "没等到游戏窗口，去看日志")
                        self.status.setText("已唤起基岩版，但没看到窗口")
                else:
                    self.bus.task.emit(job, 100, "启动失败")
                    self.log(f"[基岩版] {err}", "err")
                    self.status.setText(f"启动失败：{err}")
            except Exception as e:  # noqa: BLE001
                self.bus.task.emit(job, 100, "启动失败")
                self.log(f"[基岩版] {e}", "err")
                self.status.setText(f"启动失败：{e}")
            finally:
                self.bedrock_btn.setEnabled(True)
                self.bus.task.emit("", 0, "")

        threading.Thread(target=work, daemon=True).start()

    def _bed_comj_of(self, inst: str) -> str:
        """某个基岩实例的 com.mojang（按它的版本隔离开关找：隔离目录 / 共享目录 / 实例自带）。"""
        if not inst:
            return ""
        try:
            iso = bedrock.is_isolated(self.cfg, inst)
            return bedrock.instance_comj_dir(inst, iso)
        except Exception:  # noqa: BLE001
            return ""

    def _open_bedrock_data(self) -> None:
        path = self.bed_combo.currentData() if hasattr(self, "bed_combo") else ""
        if not path:
            self.status.setText("先选一个基岩实例")
            return
        try:
            p = self._bed_comj_of(path)
        except Exception:  # noqa: BLE001
            p = path
        self._open_dir(p or path)

    def _open_store(self) -> None:
        """商店安装：走商店客户端；打不开就让浏览器兜底。"""
        how = bedrock.open_store_page()
        if how == "store":
            self.status.setText("已打开商店里的 Minecraft 页面，点「获取」安装")
        elif how == "web":
            self.status.setText("已用浏览器打开 Minecraft 商店页面")
        else:
            self.status.setText("商店打不开，手动在商店里搜「Minecraft」安装")

    def _pick_java(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "选择 java.exe", "", "java.exe (java.exe);;所有文件 (*)")
        if p:
            self.cfg.set("java_path", p)
            self.log(f"[Java] 已指定 {p}", "dim")
            self.scan()

    def _ensure_deps(self) -> None:
        vid = self.current_vid()
        if not vid:
            self.status.setText("先选一个版本")
            return
        self.status.setText(f"正在补全 {vid} 的依赖…")

        def work() -> None:
            try:
                dl = download.Downloader(source=self.cfg.get("download_source") or "bmclapi",
                                         log=lambda m: self.log(m, "dim"))
                res = download.ensure_files(self.mc_dir(), vid, dl, True,
                                            log=lambda m: self.log(m, "dim"))
                self.log(f"[依赖] {vid}：成功 {res.get('ok')}，失败 {res.get('fail')}", "ok")
                self.status.setText(f"依赖补全完成（失败 {res.get('fail')}）")
            except Exception as e:  # noqa: BLE001
                self.log(f"[依赖] {e}", "err")
                self.status.setText(f"补全失败：{e}")

        threading.Thread(target=work, daemon=True).start()

    def _open_install(self) -> None:
        self.go(3)

    def bedrock_preload(self) -> str:
        root = bedrock.versions_root() or self.cfg.get("bedrock_versions_dir") or ""
        picked = self.bed_combo.currentData() if hasattr(self, "bed_combo") else ""
        if picked and os.path.isdir(str(picked)):
            base = str(picked)          # 下拉里存的就是实例目录本身
        else:
            insts = bedrock.list_instances(root) if root else []
            base = str(insts[0].get("path")) if insts else (root or self.mc_dir())
        p = os.path.join(base, "preload")
        os.makedirs(p, exist_ok=True)
        return p

    def _sync_version_card(self) -> None:
        vid = self.ver_combo.currentData() if hasattr(self, "ver_combo") else ""
        info = next((v for v in self.versions if v["id"] == vid), None)
        if not info:
            self.ver_title.setText("未选择版本")
            self.java_badge.setText("没有版本" if not self.versions else "点下拉选一个")
            self.version_hint.setText(
                "还没装版本。去「下载」页装一个，或把它放到 .minecraft/java_versions 里。"
                if not self.versions else f"当前目录：{self.mc_dir()}")
            self.play_sub.setText("未选择版本")
            return
        self.ver_title.setText(info.get("id") or "")
        tag = "模组实例" if info.get("is_modded") else ("缺少 jar" if not info.get("has_jar") else "原版")
        self.java_badge.setText(tag)
        self.version_hint.setText(f"目录：{self.mc_dir()}　·　{info.get('jar') or ''}")
        self.play_sub.setText(f"{info.get('id')} · {tag}")

    def _sync_platform(self) -> None:
        bed = self.platform == "bedrock"
        for b, key in ((getattr(self, "plat_java", None), "java"), (getattr(self, "plat_bed", None), "bedrock")):
            if b is None:
                continue
            b.style_kind = "accent" if key == self.platform else "soft"
            b.setMinimumHeight(44 if key == self.platform else 30)
            b.restyle()
        if hasattr(self, "plat_hint"):
            self.plat_hint.setText("当前：基岩版" if bed else "当前：Java 版")
        for name in ("ver_label", "ver_combo", "acc_label", "acc_combo", "vcard"):
            w = getattr(self, name, None)
            if w is not None:
                w.setVisible(not bed)
        if hasattr(self, "ver_combo"):
            self.ver_combo.setEnabled(not bed)
            self.bed_combo.setEnabled(bed)
            self.bed_combo.setVisible(bed)
            if hasattr(self, "bed_label"):
                self.bed_label.setVisible(bed)
        if hasattr(self, "bed_tips"):
            for i in range(self.bed_tips.count()):
                w = self.bed_tips.itemAt(i).widget()
                if w:
                    w.setVisible(bed)
        if hasattr(self, "_dl_sync_platform") and hasattr(self, "dl_stack"):
            self._dl_sync_platform()          # 下载页「游戏」跟着换成这一端的清单
        self._link_sync_platform()            # 联机页：Java=陶瓦 / 基岩=PaperConnect
        for name in ("bedrock_detail", "bed_off", "bed_off_note", "bed_mode_note"):
            w = getattr(self, name, None)
            if w is not None:
                w.setVisible(bed)
        if hasattr(self, "bedrock_note"):
            self.bedrock_note.setVisible(bed)
        # 第四个分类两端都有东西可管（Java 是光影、基岩是皮肤包），
        # 以前这里会把基岩下的第四个标签禁用，导致「皮肤包」点不开。
        for attr in ("bed_mod_btn",):
            w = getattr(self, attr, None)
            if w is not None:
                w.setVisible(bed)
        if hasattr(self, "bedrock_btn"):
            self.bedrock_btn.setVisible(False)   # 左下大按钮就是它，这里不重复
        if hasattr(self, "btn_play"):
            self.btn_play.setText("启动基岩版" if bed else "启动游戏")
            try:
                self.btn_play.clicked.disconnect()
            except (RuntimeError, TypeError):
                pass
            self.btn_play.clicked.connect(self._start_bedrock if bed else self.launch)
        # 大按钮下面那两行：基岩模式别继续写着 Java 的「未选择版本 / 等待启动」
        if bed:
            picked = self.bed_combo.currentData() if hasattr(self, "bed_combo") else ""
            label = os.path.basename(str(picked).rstrip("\\/")) if picked else "没选实例"
            self.play_sub.setText(f"基岩版 {label}")
            self.java_status.setText(
                "离线启动：不登录、不走在线校验（不改许可状态）" if bool(self.cfg.get("bedrock_offline")) else "启动时登录并校验 Xbox 账号")
        else:
            self._sync_version_card()

    def _version_combo(self) -> QComboBox:
        self.ver_combo = QComboBox()
        self.ver_combo.setMinimumWidth(200)
        return self.ver_combo

    def _account_combo(self) -> QComboBox:
        self.acc_combo = QComboBox()
        self.acc_combo.setMinimumWidth(200)
        self._fill_accounts()
        return self.acc_combo

    def _fill_accounts(self) -> None:
        self.acc_combo.clear()
        recs = list(self.cfg.get("accounts") or [])
        for r in recs:
            kind = {"offline": "离线", "authlib": "外置"}.get(str(r.get("type")), "正版")
            self.acc_combo.addItem(f"{r.get('name') or r.get('username') or '玩家'}（{kind}）")
        if not recs:
            self.acc_combo.addItem(f"{self.cfg.get('current_account') or 'Steve'}（离线）")

    # ---------------------------------------------------------------- 实例页
    def _page_instances(self) -> QWidget:
        sa, lay = self._page()
        head = QHBoxLayout()
        htxt = QVBoxLayout()
        htxt.setSpacing(0)
        htxt.addWidget(self.lab("实例管理", "text", 15, True))
        self.inst_sub = self.lab("一个版本就是一个实例，存档与模组可以单独隔开", "faint", 9)
        htxt.addWidget(self.inst_sub)
        head.addLayout(htxt)
        head.addStretch(1)
        new_btn = Btn(self, "新建实例", "accent", small=True)
        new_btn.setFixedWidth(120)
        new_btn.clicked.connect(self._new_instance)
        head.addWidget(new_btn)
        lay.addLayout(head)

        body = QHBoxLayout()
        body.setSpacing(10)
        left = Card(self, tier="card")
        left.setFixedWidth(300)
        lv = QVBoxLayout(left)
        lv.setContentsMargins(12, 10, 12, 10)
        lv.setSpacing(6)
        self.inst_search = QLineEdit()
        self.inst_search.setPlaceholderText("搜索实例名…")
        self.inst_search.textChanged.connect(lambda _t: self._render_inst_list())
        lv.addWidget(self.inst_search)
        self.inst_count = self.lab("", "faint", 8)
        lv.addWidget(self.inst_count)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        sc.viewport().setStyleSheet("background: transparent;")
        host = QWidget()
        host.setStyleSheet("background: transparent;")
        self.inst_list = QVBoxLayout(host)
        self.inst_list.setContentsMargins(0, 0, 0, 0)
        self.inst_list.setSpacing(4)
        sc.setWidget(host)
        lv.addWidget(sc, 1)
        body.addWidget(left)

        right = Card(self, tier="card")
        self.inst_detail = QVBoxLayout(right)
        self.inst_detail.setContentsMargins(16, 14, 16, 14)
        self.inst_detail.setSpacing(8)
        body.addWidget(right, 1)
        lay.addLayout(body, 1)
        self.inst_card = right
        return sa

    def _new_instance(self) -> None:
        if getattr(self, "platform", "java") == "bedrock":
            self.status.setText("基岩实例要在下载页装：选好版本点「安装基岩实例」")
            self.log("[实例] 基岩版实例由下载页解包装出来，这里不复制（整包几个 G）", "dim")
            self.go(3)
            return
        if not self.versions:
            self.status.setText("还没有版本，先去下载页装一个")
            self.go(3)
            return
        src, ok = QInputDialog.getItem(self, "新建实例", "从哪个版本复制（只复制版本清单）",
                                       [v["id"] for v in self.versions], 0, False)
        if not ok or not src:
            return
        name, ok2 = QInputDialog.getText(self, "新建实例", "新实例名（例如 1.21-生存）")
        if not ok2 or not name.strip():
            return
        good, why = instances.valid_id(name.strip())
        if not good:
            self.status.setText(why)
            return
        try:
            path = instances.create(self.mc_dir(), self.cfg, src, name.strip(), copy_data=False)
            want = self.cfg.get("isolate_default")
            isolated = True if want is None else bool(want)
            instances.update(self.cfg, name.strip(), {"isolated": isolated})
            self.log(f"[实例] 新建 {name.strip()} → {path}"
                     f"{'（已隔离）' if isolated else '（共用目录）'}", "ok")
            self.status.setText(f"已新建实例 {name.strip()}")
        except Exception as e:  # noqa: BLE001
            self.log(f"[实例] 新建失败：{e}", "err")
            return
        self.scan()

    def _bedrock_inst_rows(self) -> list[dict]:
        """基岩实例 = <root>/bedrock_versions 下每个解包目录（跟内容页同一个来源）。"""
        rows: list[dict] = []
        try:
            root = bedrock.versions_root()
            insts = bedrock.list_instances(root) if root else []
        except Exception as e:  # noqa: BLE001
            self.log(f"[实例] 读基岩实例失败：{e}", "err")
            insts = []
        for it in insts:
            path = str(it.get("path") or "")
            if not path:
                continue
            name = str(it.get("name") or os.path.basename(path.rstrip("\\/")))
            kind = str(it.get("kind") or "")
            try:
                iso = False if kind == "appx" else bedrock.is_isolated(self.cfg, path)
            except Exception:  # noqa: BLE001
                iso = False
            rows.append({
                "id": path,                 # 基岩实例用目录路径当 id（重名目录也能区分）
                "name": name,
                "version": str(it.get("version") or ""),
                "kind": "bedrock",
                "bed_kind": kind,           # gdk / appx / exe
                "family": str(it.get("family") or ""),
                "aumid": str(it.get("aumid") or ""),
                "broken": "" if it.get("ok") else str(it.get("reason") or "无法识别"),
                "is_modded": False,
                "isolated": iso,
                "game_dir": path,
                "path": path,
                "memory_mb": 0,
                "notes": "",
            })
        return rows

    def _is_bedrock_inst(self, inst: dict | None) -> bool:
        return bool(inst) and inst.get("kind") == "bedrock"

    def _refresh_instances(self) -> None:
        bed = getattr(self, "platform", "java") == "bedrock"
        if hasattr(self, "inst_sub"):
            self.inst_sub.setText(
                "基岩实例 = 解包出来的游戏目录，一个目录就是一个实例"
                if bed else "一个版本就是一个实例，存档与模组可以单独隔开")
        if bed:
            self.inst_data = self._bedrock_inst_rows()
        else:
            try:
                self.inst_data = instances.list_instances(self.mc_dir(), self.cfg, self.versions)
            except Exception as e:  # noqa: BLE001
                self.inst_data = []
                self.log(f"[实例] 读列表失败：{e}", "err")
        ids = [i["id"] for i in self.inst_data]
        if bed:
            cur = (getattr(self, "cur_inst", "") or self.cfg.get("last_bedrock_instance") or "")
        else:
            cur = getattr(self, "cur_inst", "") or (self.cfg.get("last_instance") or "")
        self.cur_inst = cur if cur in ids else (ids[0] if ids else "")
        self._render_inst_list()
        self._render_inst_detail()
        self._fill_content_inst_combo()      # 版本装了/删了，内容页的实例下拉也跟着更新
        if hasattr(self, "content_sub"):
            self.content_sub.setText(self._content_hint())

    def _select_inst(self, vid: str) -> None:
        self.cur_inst = vid
        if getattr(self, "platform", "java") == "bedrock":
            # 基岩实例选谁，就是启动页要启的那个（两边保持同步）
            self.cfg.set("last_bedrock_instance", vid)
            self.cfg.set("bedrock_instance", os.path.basename(vid.rstrip("\\/")))
            bc = getattr(self, "bed_combo", None)
            if bc is not None:
                for i in range(bc.count()):
                    if bc.itemData(i) == vid:
                        bc.blockSignals(True)
                        bc.setCurrentIndex(i)
                        bc.blockSignals(False)
                        break
            self.content_bed_inst = vid
            if hasattr(self, "content_combo"):
                self._fill_content_inst_combo()
                if hasattr(self, "content_pages"):
                    for key in ("saves", "mods", "resourcepacks", "shaderpacks"):
                        self.content_page_no[key] = 1
                    self._fill_content(getattr(self, "content_key", "saves"))
        else:
            self.cfg.set("last_instance", vid)
            self.content_inst = vid
            combo = getattr(self, "content_combo", None)
            if combo is not None and combo.currentData() != vid:
                for i in range(combo.count()):
                    if combo.itemData(i) == vid:
                        combo.blockSignals(True)
                        combo.setCurrentIndex(i)
                        combo.blockSignals(False)
                        break
                if hasattr(self, "content_sub"):
                    self.content_sub.setText(self._content_hint())
                if hasattr(self, "content_pages"):
                    for key in ("saves", "mods", "resourcepacks", "shaderpacks"):
                        self.content_page_no[key] = 1
                    self._fill_content(getattr(self, "content_key", "saves"))
        self._render_inst_list()
        self._render_inst_detail()

    def _render_inst_list(self) -> None:
        if not hasattr(self, "inst_list"):
            return
        for i in reversed(range(self.inst_list.count())):
            item = self.inst_list.takeAt(i)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)   # 只 deleteLater 的话旧卡片会残留画面，叠在新内容上
                w.deleteLater()
        q = self.inst_search.text().lower() if hasattr(self, "inst_search") else ""
        rows = [i for i in getattr(self, "inst_data", [])
                if not q or q in (i.get("id") or "").lower() or q in (i.get("name") or "").lower()]
        self.inst_count.setText(f"共 {len(getattr(self, 'inst_data', []))} 个实例")
        bed = getattr(self, "platform", "java") == "bedrock"
        if not rows:
            empty = ("还没有基岩实例。去「下载」页选一个基岩版本，点「安装基岩实例」解包装一个。"
                     if bed else
                     "还没有实例。点右上角「新建实例」，或去下载页装一个版本。")
            self.inst_list.addWidget(self.lab(empty, "faint", 9))
            self.inst_list.addStretch(1)
            self._auto_text()
            return
        for it in rows:
            sel = it["id"] == getattr(self, "cur_inst", "")
            row = Card(self, tier="inner", parent=self.inst_card.parentWidget())
            row.setCursor(Qt.PointingHandCursor)
            rv = QVBoxLayout(row)
            rv.setContentsMargins(9, 6, 9, 6)
            rv.setSpacing(1)
            top = QHBoxLayout()
            name = self.lab(it.get("name") or it["id"], "accent" if sel else "text", 10, True)
            top.addWidget(name, 1)
            flag = "损坏" if it.get("broken") else ("隔离" if it.get("isolated") else "")
            if flag:
                top.addWidget(self.lab(flag, "faint", 7))
            rv.addLayout(top)
            if self._is_bedrock_inst(it):
                badge = {"gdk": "GDK", "appx": "UWP", "exe": "便携"}.get(
                    str(it.get("bed_kind") or ""), "基岩")
                sub = " · ".join(x for x in (badge, it.get("version") or "") if x)
            else:
                sub = it.get("version") or ""
            rv.addWidget(self.lab(sub, "faint", 8))
            row.mousePressEvent = lambda _e, vid=it["id"]: self._select_inst(vid)
            self.inst_list.addWidget(row)
        self.inst_list.addStretch(1)
        self._auto_text()

    def _render_inst_detail(self) -> None:
        lay = getattr(self, "inst_detail", None)
        if lay is None:
            return
        while lay.count():
            item = lay.takeAt(0)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)   # 只 deleteLater 的话旧卡片会残留画面，叠在新内容上
                w.deleteLater()
            elif item.layout():
                self._clear_layout(item.layout())
        inst = next((i for i in getattr(self, "inst_data", [])
                     if i["id"] == getattr(self, "cur_inst", "")), None)
        if not inst:
            bed = getattr(self, "platform", "java") == "bedrock"
            lay.addWidget(self.lab("左侧还没有可管理的实例", "faint", 12))
            lay.addWidget(self.lab(
                "先去「下载」页装一个基岩实例（解包 Appx 那种），装完这里就能管。"
                if bed else
                "先到「下载」页安装一个版本，或点右上角「新建实例」从已有版本复制。",
                "faint", 9))
            lay.addStretch(1)
            self._auto_text()
            return
        if self._is_bedrock_inst(inst):
            self._render_bed_detail(inst, lay)
            self._auto_text()
            return
        head = QHBoxLayout()
        head.addWidget(self.lab(inst.get("name") or inst["id"], "text", 16, True))
        for text in ("实例隔离" if inst.get("isolated") else "",
                     "模组实例" if inst.get("is_modded") else "",
                     "版本损坏" if inst.get("broken") else ""):
            if text:
                head.addWidget(self.lab(text, "faint", 8))
        head.addStretch(1)
        lay.addLayout(head)
        path_lab = self.lab(inst.get("path") or "", "faint", 8)
        path_lab.setWordWrap(True)
        lay.addWidget(path_lab)
        self.inst_stats = self.lab("正在统计模组与存档…", "dim", 9)
        lay.addWidget(self.inst_stats)
        self._inst_stats_async(inst["id"])

        rule = QFrame()
        rule.setFixedHeight(1)
        rule.setStyleSheet(f"background: {rgba(self.pal['text'], 0.12)};")
        lay.addWidget(rule)

        lay.addWidget(self.lab("实例设置", "text", 10, True))
        sub = self.lab("只影响这个实例；清空就沿用设置页里的默认值。", "faint", 8)
        sub.setWordWrap(True)
        lay.addWidget(sub)

        alias = QHBoxLayout()
        alias.addWidget(self.lab("显示名", "dim", 9))
        self.inst_alias = QLineEdit(inst.get("name") if inst.get("name") != inst["id"] else "")
        self.inst_alias.setPlaceholderText(f"留空显示 {inst['id']}")
        self.inst_alias.editingFinished.connect(lambda: self._inst_set_alias())
        alias.addWidget(self.inst_alias, 1)
        lay.addLayout(alias)

        iso = QCheckBox("版本隔离（存档 / 模组 / 资源包各用各的）")
        iso.setChecked(bool(inst.get("isolated")))
        iso.stateChanged.connect(lambda v: self._inst_set_isolated(bool(v)))
        lay.addWidget(iso)
        note = self.lab("参考 BedrockBoot：隔离后这个实例的 saves、mods、resourcepacks、config "
                        "都在自己的目录里，不会和别的实例串。", "faint", 8)
        note.setWordWrap(True)
        lay.addWidget(note)

        memrow = QHBoxLayout()
        memrow.addWidget(self.lab("内存分配", "dim", 9))
        memrow.addStretch(1)
        cur_mem = int(inst.get("memory_mb") or self.cfg.get("memory_mb") or 4096)
        self.inst_mem_lab = self.lab(f"{cur_mem} MB", "text", 9, True)
        memrow.addWidget(self.inst_mem_lab)
        lay.addLayout(memrow)
        self.inst_mem = QSlider(Qt.Horizontal)
        self.inst_mem.setRange(1024, 16384)
        self.inst_mem.setSingleStep(256)
        self.inst_mem.setValue(cur_mem)
        self.inst_mem.valueChanged.connect(self._inst_set_memory)
        lay.addWidget(self.inst_mem)

        lay.addStretch(1)
        btns = QHBoxLayout()
        btns.setSpacing(6)
        for text, cb in (("打开目录", lambda: self._open_dir(inst.get("path") or "")),
                         ("复制实例", self._inst_copy),
                         ("重命名", self._inst_rename),
                         ("删除", self._inst_delete)):
            b = Btn(self, text, "ghost")
            b.clicked.connect(lambda _=False, f=cb: f())
            btns.addWidget(b)
        btns.addStretch(1)
        lay.addLayout(btns)
        self._auto_text()

    def _render_bed_detail(self, inst: dict, lay) -> None:
        """基岩实例的详情：目录、包身份、内容数量，以及版本隔离开关。"""
        kind = str(inst.get("bed_kind") or "")
        iso_on = bool(inst.get("isolated"))
        head = QHBoxLayout()
        head.addWidget(self.lab(inst.get("name") or "基岩实例", "text", 16, True))
        for text in ("基岩版",
                     {"gdk": "GDK 实例", "appx": "UWP 实例（已注册）",
                      "exe": "便携 exe"}.get(kind, ""),
                     "实例隔离" if iso_on else "",
                     "无法识别" if inst.get("broken") else ""):
            if text:
                head.addWidget(self.lab(text, "faint", 8))
        head.addStretch(1)
        lay.addLayout(head)
        def zwrap(sv: str) -> str:
            """路径里插零宽空格，长路径才能在框里折行（纯显示用）。"""
            return str(sv).replace("\\", "\\\u200b").replace("/", "/\u200b")

        path_lab = self.lab(zwrap(inst.get("path") or ""), "faint", 8)
        path_lab.setWordWrap(True)
        lay.addWidget(path_lab)
        self.inst_stats = self.lab("正在统计世界与内容包…", "dim", 9)
        lay.addWidget(self.inst_stats)
        self._bed_stats_async(inst["id"], iso_on)

        rule = QFrame()
        rule.setFixedHeight(1)
        rule.setStyleSheet(f"background: {rgba(self.pal['text'], 0.12)};")
        lay.addWidget(rule)

        # 数据到底在哪：按版本隔离开关算（隔离 → 实例自己的 isolation；关 → 启动器共享目录），
        # 不去读 %APPDATA% 的联接——那个联接可能还指着别的 / 已经删掉的实例。
        if kind == "appx":
            data_where = "UWP 实例由系统托管（不支持版本隔离）"
        else:
            comj = self._bed_comj_of(inst["id"])
            data_where = ("版本隔离 · " if iso_on else "共享存档 · ") + (comj or "（还没生成）")

        lay.addWidget(self.lab("实例信息", "text", 10, True))
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(3)
        rows = (("版本", inst.get("version") or "—"),
                ("目录名", os.path.basename((inst.get("path") or "").rstrip("\\/")) or "—"),
                ("包身份", inst.get("aumid") or "—"),
                ("游戏数据", data_where))
        for i, (k, v) in enumerate(rows):
            grid.addWidget(self.lab(k, "faint", 9), i, 0)
            val = self.lab(zwrap(v) if k == "游戏数据" else str(v), "dim", 9)
            val.setWordWrap(True)
            grid.addWidget(val, i, 1)
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)

        lay.addWidget(self.lab("版本隔离", "text", 10, True))
        self.bed_iso_chk = QCheckBox("版本隔离（这个实例单独一套存档 / 资源包，不跟别的实例混）")
        self.bed_iso_chk.setChecked(iso_on)
        if kind == "appx":
            self.bed_iso_chk.setEnabled(False)
            self.bed_iso_chk.setToolTip("UWP 实例不支持版本隔离（BedrockBoot 同样限制）")
        else:
            self.bed_iso_chk.stateChanged.connect(lambda v: self._bed_set_isolated(bool(v)))
        lay.addWidget(self.bed_iso_chk)
        iso_note = (
            "UWP 实例不支持版本隔离（BedrockBoot 同样限制），只能跟系统里的商店版共用存档。"
            if kind == "appx" else
            "开：这个实例的存档 / 资源包装在自己的 config\\BedrockBoot2\\isolation 里，"
            "启动时把游戏的存档目录联接过去；\n"
            "关：用启动器共享的 bedrock_data\\Roaming，跟没开隔离的实例共用一份。\n"
            "切换只改目录联接、不删数据；基岩版正在运行时先记下设置，下次启动按新设置切换。")
        note = self.lab(iso_note, "faint", 8)
        note.setWordWrap(True)
        lay.addWidget(note)
        tip = self.lab("基岩实例的目录名就是系统里的包注册路径，改名 / 复制都要重新注册，"
                       "所以不做重命名和复制；删除会连同世界和包一起进回收站，可在内容页回收站还原。",
                       "faint", 8)
        tip.setWordWrap(True)
        lay.addWidget(tip)

        lay.addStretch(1)
        btns = QHBoxLayout()
        btns.setSpacing(6)
        for text, cb in (("打开目录", lambda: self._open_dir(inst.get("path") or "")),
                         ("设为启动实例", self._bed_use_for_launch),
                         ("删除", self._inst_delete)):
            b = Btn(self, text, "ghost")
            b.clicked.connect(lambda _=False, f=cb: f())
            btns.addWidget(b)
        btns.addStretch(1)
        lay.addLayout(btns)

    def _bed_set_isolated(self, on: bool) -> None:
        """基岩实例详情页的「版本隔离」开关：记进配置，并立刻把目录联接摆好（游戏在跑就下次启动生效）。"""
        path = self.cur_inst
        if not path:
            return
        try:
            bedrock.set_isolated(self.cfg, path, on)
        except Exception as e:  # noqa: BLE001
            self.log(f"[实例] 基岩隔离开关写不进配置：{e}", "err")
            self.status.setText(f"保存失败：{e}")
            self._refresh_instances()
            return
        name = os.path.basename(path.rstrip("\\/"))
        try:
            ok, msg = bedrock.prepare_data(path, on, log=lambda m: self.log(f"[基岩版] {m}", "dim"))
        except Exception as e:  # noqa: BLE001
            ok, msg = False, str(e)
        if ok:
            self.log(f"[实例] 基岩 {name} 版本隔离 = {'开' if on else '关'}（{msg}）", "ok")
            self.status.setText(("版本隔离已开：" if on else "版本隔离已关：") + msg)
        else:
            # 设置已经记下了，只是这次联接没切成（多半是游戏还在跑），下次启动按新设置来
            self.log(f"[实例] 基岩 {name} 版本隔离 = {'开' if on else '关'}，但这次没切换：{msg}", "err")
            self.status.setText(f"已记下版本隔离{'开' if on else '关'}，但没切换成功：{msg}")
        self._refresh_instances()

    def _bed_use_for_launch(self) -> None:
        path = self.cur_inst
        if not path:
            return
        self.cfg.set("last_bedrock_instance", path)
        self.cfg.set("bedrock_instance", os.path.basename(path.rstrip("\\/")))
        combo = getattr(self, "bed_combo", None)
        if combo is not None:
            for i in range(combo.count()):
                if combo.itemData(i) == path:
                    combo.blockSignals(True)
                    combo.setCurrentIndex(i)
                    combo.blockSignals(False)
                    break
        self.status.setText(f"基岩启动实例：{os.path.basename(path.rstrip(chr(92) + '/'))}")
        self.log(f"[实例] 基岩启动实例 → {path}", "dim")

    def _bed_stats_async(self, path: str, isolated: bool = False) -> None:
        def work() -> None:
            st: dict = {}
            try:
                # 按版本隔离开关找这个实例的 com.mojang（隔离目录 / 共享目录 / 实例自带），
                # 而不是猜包族走 %APPDATA% 的联接——那个联接可能指着别的实例甚至断了
                comjs = bedrock.instance_comj_dirs(path, isolated)
                st = {"worlds": 0, "behavior_packs": 0, "resource_packs": 0, "skin_packs": 0}
                for comj in comjs:
                    for key, folder in (("worlds", "minecraftWorlds"),
                                        ("behavior_packs", "behavior_packs"),
                                        ("resource_packs", "resource_packs"),
                                        ("skin_packs", "skin_packs")):
                        d = os.path.join(comj, folder)
                        try:
                            if os.path.isdir(d):
                                st[key] += len([n for n in os.listdir(d) if not n.startswith(".")])
                        except OSError:
                            pass
                st["size"] = gamedata.dir_size(path, max_files=40_000)
            except Exception:  # noqa: BLE001
                st = {}
            try:
                self.bus.stats.emit(path, st)
            except RuntimeError:      # 窗口已经关了，控件和 bus 都被 Qt 删掉，别再往上报
                pass

        threading.Thread(target=work, daemon=True).start()

    def _clear_layout(self, lay) -> None:
        while lay.count():
            item = lay.takeAt(0)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)   # 只 deleteLater 的话旧卡片会残留画面，叠在新内容上
                w.deleteLater()
            elif item.layout():
                self._clear_layout(item.layout())

    def _inst_stats_async(self, vid: str) -> None:
        def work() -> None:
            try:
                st = instances.stats(self.mc_dir(), self.cfg, vid, deep=False)
            except Exception:  # noqa: BLE001
                st = {}
            try:
                self.bus.stats.emit(vid, st)
            except RuntimeError:      # 同上：窗口没了就算了
                pass

        threading.Thread(target=work, daemon=True).start()

    def _on_stats(self, vid: str, st: dict) -> None:
        if vid != getattr(self, "cur_inst", "") or not hasattr(self, "inst_stats"):
            return
        inst = next((i for i in getattr(self, "inst_data", []) if i["id"] == vid), None)
        if self._is_bedrock_inst(inst):
            size = st.get("size", -1)
            self.inst_stats.setText(
                f"世界 {st.get('worlds', 0)} 个 · 行为包 {st.get('behavior_packs', 0)} 个 · "
                f"资源包 {st.get('resource_packs', 0)} 个 · 皮肤包 {st.get('skin_packs', 0)} 个"
                + (f" · 占用 {gamedata.human_size(size)}" if isinstance(size, (int, float)) and size >= 0 else ""))
            return
        self.inst_stats.setText(
            f"模组 {st.get('mods', 0)} 个 · 资源包 {st.get('resourcepacks', 0)} 个 · "
            f"光影 {st.get('shaderpacks', 0)} 个 · 存档 {st.get('saves', 0)} 个")

    def _inst_set_alias(self) -> None:
        if not hasattr(self, "inst_alias"):
            return
        name = self.inst_alias.text().strip()
        try:
            instances.update(self.cfg, self.cur_inst, {"name": name or self.cur_inst})
            self.status.setText(f"显示名：{name or self.cur_inst}")
        except Exception as e:  # noqa: BLE001
            self.log(f"[实例] 改名失败：{e}", "err")
        self._refresh_instances()

    def _inst_set_isolated(self, on: bool) -> None:
        try:
            instances.update(self.cfg, self.cur_inst, {"isolated": on})
            self.status.setText("实例隔离已开" if on else "实例隔离已关")
            self.log(f"[实例] {self.cur_inst} 隔离 = {on}", "dim")
        except Exception as e:  # noqa: BLE001
            self.log(f"[实例] 隔离设置失败：{e}", "err")
        self._refresh_instances()

    def _inst_set_memory(self, v: int) -> None:
        v = max(1024, (v // 256) * 256)
        self.inst_mem_lab.setText(f"{v} MB")
        try:
            instances.update(self.cfg, self.cur_inst, {"memory_mb": v})
        except Exception:  # noqa: BLE001
            pass

    def _inst_copy(self) -> None:
        if not self.cur_inst:
            return
        if getattr(self, "platform", "java") == "bedrock":
            self.status.setText("基岩实例是解包的游戏本体，复制没意义；要新的就去下载页再装一个")
            return
        name, ok = QInputDialog.getText(self, "复制实例", f"从 {self.cur_inst} 复制出新的实例名")
        if not ok or not name.strip():
            return
        good, why = instances.valid_id(name.strip())
        if not good:
            self.status.setText(why)
            return
        try:
            instances.create(self.mc_dir(), self.cfg, self.cur_inst, name.strip(), copy_data=True)
            self.status.setText(f"已复制到 {name.strip()}")
        except Exception as e:  # noqa: BLE001
            self.status.setText(f"复制失败：{e}")
        self.scan()

    def _inst_rename(self) -> None:
        if not self.cur_inst:
            return
        if getattr(self, "platform", "java") == "bedrock":
            self.status.setText("基岩实例的目录名就是包注册路径，改名得重新注册，这里不支持")
            return
        name, ok = QInputDialog.getText(self, "重命名", f"把 {self.cur_inst} 改成")
        if not ok or not name.strip():
            return
        good, why = instances.valid_id(name.strip())
        if not good:
            self.status.setText(why)
            return
        try:
            instances.rename(self.mc_dir(), self.cfg, self.cur_inst, name.strip())
            self.status.setText(f"已重命名为 {name.strip()}")
        except Exception as e:  # noqa: BLE001
            self.status.setText(f"重命名失败：{e}")
        self.scan()

    def _inst_delete(self) -> None:
        if not self.cur_inst:
            return
        if getattr(self, "platform", "java") == "bedrock":
            path = self.cur_inst
            name = os.path.basename(path.rstrip("\\/")) or "bedrock"
            res = gamedata.recycle_instance(path, self.mc_dir(), "bedrock", name)
            if not res.get("ok"):
                self.status.setText(f"删除失败（游戏可能正在运行）：{res.get('error') or ''}")
                return
            self.log(f"[实例] 基岩实例 {name} → 回收站 {res.get('dst')}", "dim")
            self.status.setText(f"已把基岩实例 {name} 移到回收站（可在内容页回收站还原）")
            if str(self.cfg.get("last_bedrock_instance") or "") == path:
                self.cfg.set("last_bedrock_instance", "")
                self.cfg.set("bedrock_instance", "")
            self.cur_inst = ""
            self.scan()
            return
        self.status.setText(f"已把 {self.cur_inst} 移到回收站（可还原）")
        try:
            dest = instances.delete(self.mc_dir(), self.cfg, self.cur_inst, recycle=True)
            self.log(f"[实例] 删除 → {dest}", "dim")
        except Exception as e:  # noqa: BLE001
            self.status.setText(f"删除失败：{e}")
        self.scan()

    # ---------------------------------------------------------------- 内容页
    def _content_tab_names(self) -> tuple:
        """四个内容标签按平台换名字：基岩没有光影，多行为包和皮肤包。"""
        if getattr(self, "platform", "java") == "bedrock":
            return (("saves", "世界"), ("mods", "行为包"),
                    ("resourcepacks", "资源包"), ("shaderpacks", "皮肤包"))
        return (("saves", "存档"), ("mods", "模组"),
                ("resourcepacks", "资源包"), ("shaderpacks", "光影"))

    def _content_hint(self) -> str:
        if getattr(self, "platform", "java") == "bedrock":
            base = "世界、行为包、资源包、皮肤包：看、导入、删"
        else:
            base = "存档、模组、资源包、光影：看、改、备份、删"
        name = self._content_inst_name()
        return f"{base}　·　当前实例：{name}" if name else base

    def _content_inst_name(self) -> str:
        """副标题里那串「实例：xxx」，让人一眼知道现在看的是哪个。"""
        combo = getattr(self, "content_combo", None)
        if combo is None or combo.count() == 0:
            return ""
        text = combo.currentText() or ""
        if text.startswith("（"):
            return ""
        return text.split("（")[0].split(" · ")[0].strip()

    def _page_content(self) -> QWidget:
        sa, lay = self._page()
        head = QHBoxLayout()
        htxt = QVBoxLayout()
        htxt.setSpacing(0)
        htxt.addWidget(self.lab("内容管理", "text", 15, True))
        self.content_sub = self.lab(self._content_hint(), "faint", 9)
        htxt.addWidget(self.content_sub)
        head.addLayout(htxt, 1)
        self.content_inst_lab = self.lab("实例", "dim", 9)
        self.content_combo = QComboBox()          # 内容页看哪个实例，由这里决定
        self.content_combo.setMinimumWidth(240)
        self.content_combo.setToolTip("切换实例：下面四个分类跟着换成这个实例的目录")
        self.content_combo.currentIndexChanged.connect(lambda _i: self._content_inst_changed())
        for text, cb in (("游戏目录", lambda: self._open_content("root")),
                         ("回收站", self._recycle_dialog), ("导入", self._import_content),
                         ("刷新", self.refresh_worlds)):
            b = Btn(self, text, "soft", small=True)
            b.clicked.connect(lambda _=False, f=cb: f())
            head.addWidget(b)
        lay.addLayout(head)
        self.folder_btns: list[Btn] = []

        tabs = QHBoxLayout()
        tabs.setSpacing(4)
        self.content_tabs: list = []
        for i, (key, name) in enumerate(self._content_tab_names()):
            b = Btn(self, name, "soft")
            b.setFixedHeight(30)
            b.setMinimumWidth(64)
            b.clicked.connect(lambda _=False, k=i, n=key: self.content_tab(n))
            tabs.addWidget(b)
            self.content_tabs.append(b)
        tabs.addStretch(1)
        tabs.addWidget(self.content_inst_lab)
        tabs.addWidget(self.content_combo)
        lay.addLayout(tabs)

        self.content_stack = SmoothStack(self, scale=0.82, slide=12)
        self.content_stack.setStyleSheet("QStackedWidget { background: transparent; }")
        self.content_pages: dict[str, QVBoxLayout] = {}
        self.content_meta: dict[str, object] = {}
        self.content_items: dict[str, list] = {}
        self.content_page_no: dict[str, int] = {}
        for key in ("saves", "mods", "resourcepacks", "shaderpacks"):
            self.content_stack.addWidget(self._content_tab(key))
        lay.addWidget(self.content_stack, 1)
        self._fill_content_inst_combo()
        self.content_tab("saves")
        return sa

    def _content_inst_rows(self) -> list:
        """内容页下拉要显示的实例：Java 用实例列表，基岩用解包实例目录。"""
        if getattr(self, "platform", "java") == "bedrock":
            try:
                root = bedrock.versions_root()
                insts = bedrock.list_instances(root) if root else []
            except Exception:  # noqa: BLE001
                insts = []
            rows = []
            for it in insts:
                path = str(it.get("path") or "")
                label = (it.get("name") or it.get("instance")
                         or os.path.basename(path.rstrip("\\/")))
                ver = str(it.get("version") or "")
                kind = "GDK" if it.get("kind") == "gdk" else "UWP"
                head = label if not ver or ver == label else f"{label} · {ver}"
                rows.append({"id": path, "text": f"{head} · {kind}"})
            return rows
        rows = []
        for it in getattr(self, "inst_data", []) or []:
            name = str(it.get("name") or "")
            tag = "隔离" if it.get("isolated") else "共用"
            text = it["id"] + (f"（{name}）" if name and name != it["id"] else "") + f" · {tag}"
            rows.append({"id": it["id"], "text": text})
        return rows

    def _fill_content_inst_combo(self) -> None:
        combo = getattr(self, "content_combo", None)
        if combo is None:
            return
        rows = self._content_inst_rows()
        bed = getattr(self, "platform", "java") == "bedrock"
        if bed:
            want = self.content_bed_inst or self.bed_inst_dir()
        else:
            want = self.content_inst or self.cur_inst or self.current_vid()
        combo.blockSignals(True)
        combo.clear()
        if not rows:
            combo.addItem("（没有实例）" if not bed else "（没有基岩实例）", "")
            combo.setEnabled(False)
        else:
            combo.setEnabled(True)
            for r in rows:
                combo.addItem(r["text"], r["id"])
            idx = 0
            for i, r in enumerate(rows):
                if r["id"] == want:
                    idx = i
                    break
            combo.setCurrentIndex(idx)
        combo.blockSignals(False)
        if bed:
            self.content_bed_inst = str(combo.currentData() or "")
        else:
            self.content_inst = str(combo.currentData() or "")
        if hasattr(self, "content_sub"):
            self.content_sub.setText(self._content_hint())

    def _content_inst_changed(self) -> None:
        combo = getattr(self, "content_combo", None)
        if combo is None:
            return
        vid = str(combo.currentData() or "")
        bed = getattr(self, "platform", "java") == "bedrock"
        if bed:
            self.content_bed_inst = vid
            if vid:
                # 基岩这边没有「实例列表 + 当前实例」那套，直接把启动页的实例一起换掉
                self.cfg.set("last_bedrock_instance", vid)
                bc = getattr(self, "bed_combo", None)
                if bc is not None:
                    for i in range(bc.count()):
                        if bc.itemData(i) == vid:
                            bc.blockSignals(True)
                            bc.setCurrentIndex(i)
                            bc.blockSignals(False)
                            break
        else:
            self.content_inst = vid
            if vid and vid != getattr(self, "cur_inst", ""):
                # 实例页、启动目标一起切过去（不走 _select_inst，避免又刷新一遍内容）
                self.cur_inst = vid
                self.cfg.set("last_instance", vid)
                self._render_inst_list()
                self._render_inst_detail()
        for key in ("saves", "mods", "resourcepacks", "shaderpacks"):
            self.content_page_no[key] = 1
        self.content_sub.setText(self._content_hint())
        self._fill_content(getattr(self, "content_key", "saves"))
        self.status.setText(f"内容页切到实例：{vid or '（未选）'}")

    def _content_tab(self, key: str) -> QWidget:
        host = QWidget()
        host.setStyleSheet("background: transparent;")
        v = QVBoxLayout(host)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)

        card = Card(self, tier="card")
        body = QVBoxLayout(card)
        body.setContentsMargins(12, 10, 12, 10)
        body.setSpacing(6)
        hint_row = QHBoxLayout()
        self.content_meta[key] = self.lab("读取中…", "dim", 9)
        hint_row.addWidget(self.content_meta[key], 1)
        body.addLayout(hint_row)             # 不放进去这条提示就永远不会显示
        v.addWidget(card)
        v.addStretch(1)                      # 卡片按内容高度长，不撑成一整片空白
        self.content_pages[key] = body

        pager = QHBoxLayout()
        prev = Btn(self, "上一页", "ghost", parent=host)
        prev.clicked.connect(lambda _=False, k=key: self.content_page_move(k, -1))
        nxt = Btn(self, "下一页", "ghost", parent=host)
        nxt.clicked.connect(lambda _=False, k=key: self.content_page_move(k, +1))
        self.content_page_no[key] = 1
        page_lab = self.lab("1 / 1", "faint", 8)
        pager.addWidget(prev)
        pager.addStretch(1)
        pager.addWidget(page_lab)
        pager.addStretch(1)
        pager.addWidget(nxt)
        v.addLayout(pager)
        self.content_meta[key + "_page"] = page_lab
        self.content_meta[key + "_prev"] = prev
        self.content_meta[key + "_next"] = nxt
        self.content_pages[key].addLayout(hint_row)
        return host

    def content_tab(self, key: str) -> None:
        if not hasattr(self, "content_stack"):
            return
        if getattr(self, "_sub_page", None) is not None:
            # 正停在存档详情/回收站那一页时点分类，先退回列表
            self._drop_sub_page()
            self.go(CONTENT_NAV)
        self.content_key = key
        order = ("saves", "mods", "resourcepacks", "shaderpacks")
        self.content_stack.setCurrentIndex(order.index(key) if key in order else 0)
        for i, b in enumerate(getattr(self, "content_tabs", [])):
            b.style_kind = "accent" if i == order.index(key) else "soft"
            b.setMinimumHeight(30)
            b.restyle()
        self._fill_content(key)

    def refresh_content_platform(self) -> None:
        """Java / 基岩切过来时，标签名和列表内容都要立刻换掉。"""
        if not hasattr(self, "content_tabs"):
            return
        for b, (_key, name) in zip(self.content_tabs, self._content_tab_names()):
            b.setText(name)
            b.restyle()
        if hasattr(self, "content_sub"):
            self.content_sub.setText(self._content_hint())
        self._fill_content_inst_combo()
        if hasattr(self, "content_sub"):
            self.content_sub.setText(self._content_hint())
        key = getattr(self, "content_key", "saves")
        self.content_tab(key if key in ("saves", "mods", "resourcepacks", "shaderpacks")
                         else "saves")

    def content_page_move(self, key: str, delta: int) -> None:
        no = self.content_page_no.get(key, 1) + delta
        self.content_page_no[key] = max(1, no)
        self._fill_content(key)

    def _content_kind_spec(self, key: str) -> tuple[str, int, str]:
        """key → (目录键, 每页条数, gamedata 的 kind)。基岩的四类名字不一样。"""
        bed = getattr(self, "platform", "java") == "bedrock"
        if key == "saves":
            return "saves", 4, "worlds" if bed else "world"
        if bed:
            return key, 12, {"mods": "behavior_packs", "resourcepacks": "resource_packs",
                             "shaderpacks": "skin_packs"}[key]
        return key, 12, {"mods": "mod", "resourcepacks": "resourcepack",
                         "shaderpacks": "shader"}[key]

    def _fill_content(self, key: str) -> None:
        if key not in getattr(self, "content_pages", {}):
            return
        body = self.content_pages[key]
        while body.count() > 1:              # 第一项是提示行，保留
            item = body.takeAt(1)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)   # 只 deleteLater 的话旧卡片会残留画面，叠在新内容上
                w.deleteLater()
            lay = item.layout()
            if lay is not None:              # 万一是残留的布局/stretch，也一起清
                sub = lay
                while sub.count():
                    sub.takeAt(0)
        folders = self._content_folders()
        platform = folders.get("platform") or "java"
        page_size = self._content_kind_spec(key)[1]
        items: list = []
        root = folders.get(key) or ""
        if key == "saves":
            try:
                items = worlds.scan(root, platform, with_size=False) if root else []
            except Exception:  # noqa: BLE001
                items = []
        else:
            try:
                items = (gamedata.scan(root, platform, self._content_kind_spec(key)[2])
                         if root else [])
            except Exception:  # noqa: BLE001
                items = []
        self.content_items[key] = items
        pages = max(1, (len(items) + page_size - 1) // page_size)
        self.content_page_no[key] = min(self.content_page_no.get(key, 1), pages)
        start = (self.content_page_no[key] - 1) * page_size
        shown = items[start:start + page_size]
        if items:
            text = f"{len(items)} 项 · 第 {self.content_page_no[key]}/{pages} 页"
        elif platform == "bedrock" and not root:
            text = "还没选基岩实例：去启动页装一个 GDK 版本"
        elif not root:
            text = "这个目录还没建出来"
        elif key == "saves":
            text = "这个实例的存档目录里还没有世界"
        elif platform == "bedrock":
            text = "这个目录里还没有东西：点「导入」装 .mcpack / .mcaddon"
        else:
            text = "目录是空的，点「导入」或者从下载页装"
        self.content_meta[key].setText(text)
        self.content_meta[key + "_page"].setText(f"{self.content_page_no[key]} / {pages}")
        self.content_meta[key + "_prev"].setEnabled(self.content_page_no[key] > 1)
        self.content_meta[key + "_next"].setEnabled(self.content_page_no[key] < pages)
        for it in shown:
            body.addWidget(self._content_row(key, it))
        body.addStretch(1)          # 行按自己高度排，别被拉成一片大空白
        self._auto_text()

    def _content_row(self, key: str, it: dict) -> Card:
        row = Card(self, tier="inner")
        h = QHBoxLayout(row)
        if key == "saves":
            h.setContentsMargins(12, 10, 12, 10)
            h.setSpacing(12)
        else:
            h.setContentsMargins(12, 6, 12, 6)      # 包没有大图标，行矮一点才不空
            h.setSpacing(8)
        if key == "saves":
            icon = QLabel()
            icon.setFixedSize(124, 124)
            icon.setAlignment(Qt.AlignCenter)
            pm = square_pix(it.get("icon") or "", 124)
            if pm is not None:
                icon.setPixmap(pm)
                icon.setStyleSheet("background: transparent; border: none;")
            else:
                icon.setText(worlds.world_title(it)[:1])
                icon.setStyleSheet(
                    f"QLabel {{ background: {rgba(self.pal['tone_widget'], 0.5)};"
                    f" color: {self.pal['faint']}; border: 1px solid {self.pal['inner_edge']};"
                    f" border-radius: 12px; font-size: 34pt; }}")
            h.addWidget(icon)
        v = QVBoxLayout()
        v.setSpacing(1)
        if key == "saves":
            v.addWidget(self.lab(worlds.world_title(it), "text", 10, True))
            last = it.get("last_played") or it.get("mtime")
            ver = it.get("version") or ""
            if not ver and (self.platform or "java") == "bedrock":
                ver = self.bed_version_hint()
            meta = " · ".join(x for x in (
                ver,
                gamedata.fmt_time(last) if last else "",
                gamedata.human_size(int(it.get("size") or 0)) if it.get("size") else "",
            ) if x)
            v.addWidget(self.lab(meta or "没有版本信息", "faint", 8))
        else:
            bed_skin = (getattr(self, "platform", "java") == "bedrock" and key == "shaderpacks")
            title = it.get("name") or ""
            if bed_skin:
                title = gamedata.pack_title(it.get("path") or "") or title
            v.addWidget(self.lab(title, "text", 10, True))
            if it.get("is_dir"):
                if bed_skin:
                    n = gamedata.skin_count(it.get("path") or "")
                    sub = f"{n} 款皮肤" if n else "皮肤包"
                    if title != (it.get("name") or ""):     # 目录名和游戏里的名字不一样时补一行
                        sub += f" · {it.get('name')}"
                    v.addWidget(self.lab(sub, "faint", 8))
                else:
                    v.addWidget(self.lab("文件夹", "faint", 8))
            else:
                v.addWidget(self.lab(gamedata.human_size(int(it.get("size") or 0)),
                                     "faint", 8))
        h.addLayout(v, 1)
        if key == "saves":
            for text, cb in (("详情", lambda _=False, w=it: self._open_world(w)),
                             ("备份", lambda _=False, w=it: self._backup_world(w)),
                             ("导出", lambda _=False, w=it: self._export_world(w)),
                             ("删除", lambda _=False, w=it: self._delete_world(w))):
                b = Btn(self, text, "ghost", parent=row)
                b.clicked.connect(cb)
                h.addWidget(b)
        elif getattr(self, "platform", "java") == "bedrock" and key == "shaderpacks":
            # 皮肤包在基岩里没有「启用/禁用」这回事（游戏里皮肤一律可选），
            # 改后缀只会让人以为操作生效，所以只留「目录」和「删除」。
            o = Btn(self, "目录", "ghost", parent=row)
            o.clicked.connect(lambda _=False, i2=it: self._open_dir(i2.get("path") or ""))
            h.addWidget(o)
            d = Btn(self, "删除", "ghost", parent=row)
            d.clicked.connect(lambda _=False, i2=it: self._delete_item(key, i2))
            h.addWidget(d)
        else:
            on = bool(it.get("enabled"))
            b = Btn(self, "禁用" if on else "启用", "ghost", parent=row)
            b.clicked.connect(lambda _=False, i2=it: self._toggle_item(key, i2))
            h.addWidget(b)
            d = Btn(self, "删除", "ghost", parent=row)
            d.clicked.connect(lambda _=False, i2=it: self._delete_item(key, i2))
            h.addWidget(d)
        return row

    def _content_folders(self) -> dict:
        if getattr(self, "platform", "java") == "bedrock":
            inst = getattr(self, "content_bed_inst", "") or self.bed_inst_dir()
            fallback = {"mods": "", "resourcepacks": "", "shaderpacks": "",
                        "saves": "", "root": inst, "platform": "bedrock"}
            if not inst:
                return fallback
            try:
                comj = self._bed_comj_of(inst)
            except Exception:  # noqa: BLE001
                return fallback
            if not comj:
                return fallback
            return {"mods": os.path.join(comj, "behavior_packs"),
                    "resourcepacks": os.path.join(comj, "resource_packs"),
                    "shaderpacks": os.path.join(comj, "skin_packs"),
                    "saves": os.path.join(comj, "minecraftWorlds"),
                    "root": inst, "comj": comj, "platform": "bedrock"}
        vid = (getattr(self, "content_inst", "") or self.cur_inst or self.current_vid())
        mc = self.mc_dir()
        if not vid:
            return {"mods": os.path.join(mc, "mods"),
                    "resourcepacks": os.path.join(mc, "resourcepacks"),
                    "shaderpacks": os.path.join(mc, "shaderpacks"),
                    "saves": os.path.join(mc, "saves"), "root": mc, "platform": "java"}
        try:
            out = instances.content_folders(mc, self.cfg, vid)
            out["platform"] = "java"
            return out
        except Exception:  # noqa: BLE001
            return {"mods": os.path.join(mc, "mods"),
                    "resourcepacks": os.path.join(mc, "resourcepacks"),
                    "shaderpacks": os.path.join(mc, "shaderpacks"),
                    "saves": os.path.join(mc, "saves"), "root": mc, "platform": "java"}

    def _open_world(self, world: dict) -> None:
        if worldedit.in_use(world.get("path") or ""):
            self.status.setText("这个存档正在游戏里打开，先退出游戏再改")
            return
        platform = self._content_folders().get("platform") or "java"
        self.show_sub_page(WorldPage(self, world, platform))
        if hasattr(self, "head_hint"):
            self.head_hint.setText(f"正在看：{worlds.world_title(world)}")

    def show_sub_page(self, page: QWidget) -> None:
        """把一页推进内容区（存档详情、回收站都走这条路，不弹窗）。"""
        self._drop_sub_page()
        self._sub_page = page
        if isinstance(page, WorldPage):
            self._world_page = page
        self.world_box.addWidget(page)
        self.stack.setCurrentWidget(self.world_holder)
        self.navs[CONTENT_NAV].setChecked(True)
        self._setup_drops()          # 新页面里的输入框别抢走文件拖放

    def _drop_sub_page(self) -> None:
        page = getattr(self, "_sub_page", None)
        if page is None:
            return
        for p in (getattr(page, "item_panels", {}) or {}).values():
            p.hide()
            p.setParent(None)
            p.deleteLater()
        self.world_box.removeWidget(page)
        page.setParent(None)
        page.deleteLater()
        self._sub_page = None
        self._world_page = None

    def close_world_page(self) -> None:
        self.close_sub_page()

    def close_sub_page(self) -> None:
        self._drop_sub_page()
        self.go(CONTENT_NAV)
        self._fill_content("saves")
        if hasattr(self, "head_hint"):
            self.head_hint.setText("内容已刷新")

    def _backup_world(self, world: dict) -> None:
        try:
            out = os.path.join(os.path.dirname(world.get("path") or ""), "backups")
            dest = worlds.backup(world.get("path") or "", out, "备份")
            self.status.setText(f"已备份 {os.path.basename(str(dest))}")
            self.log(f"[存档] 备份 → {dest}", "ok")
        except Exception as e:  # noqa: BLE001
            self.status.setText(f"备份失败：{e}")
            self.log(f"[存档] 备份失败：{e}", "err")

    def _export_world(self, world: dict) -> None:
        try:
            out = os.path.join(os.path.dirname(world.get("path") or ""), "exports")
            os.makedirs(out, exist_ok=True)
            dest = worlds.export_mcworld(world, out)
            self.status.setText(f"已导出 {os.path.basename(str(dest))}")
            self.log(f"[存档] 导出 → {dest}", "ok")
        except Exception as e:  # noqa: BLE001
            self.status.setText(f"导出失败：{e}")
            self.log(f"[存档] 导出失败：{e}", "err")

    def _delete_world(self, world: dict) -> None:
        base = self._content_folders().get("root") or self.mc_dir()
        try:
            moved = worlds.delete(world, base)
            self.status.setText(f"已移到回收站：{worlds.world_title(world)}")
            self.log(f"[存档] 删除 → 回收站 {moved}", "ok")
            self._fill_content("saves")
        except Exception as e:  # noqa: BLE001
            self.status.setText(f"删除失败：{e}")
            self.log(f"[存档] 删除失败：{e}", "err")

    def _toggle_item(self, key: str, it: dict) -> None:
        try:
            gamedata.set_enabled(it, not bool(it.get("enabled")))
            self._fill_content(key)
        except Exception as e:  # noqa: BLE001
            self.status.setText(f"改名失败：{e}")

    def _delete_item(self, key: str, it: dict) -> None:
        base = self._content_folders().get("root") or self.mc_dir()
        try:
            gamedata.move_to_recycle([it.get("path") or ""], base)
            self.status.setText(f"已移到回收站：{it.get('name')}")
            self._fill_content(key)
        except Exception as e:  # noqa: BLE001
            self.status.setText(f"删除失败：{e}")

    def _recycle_dialog(self) -> None:
        base = self._content_folders().get("root") or self.mc_dir()
        self.show_sub_page(RecyclePage(self, base))

    def _import_content(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self, "导入到当前实例", "",
            "Minecraft 内容 (*.jar *.zip *.mrpack *.mcworld *.mcaddon *.mcpack);;所有文件 (*)")
        if not files:
            return
        self._import_paths(files, "导入")

    def _import_paths(self, paths: list[str], source: str = "导入") -> int:
        """所有导入都走这儿：先认是什么，再落到它该去的地方。拖进来和点「导入」同一条路。"""

        done = 0
        skipped: list[str] = []
        for path in paths:
            name = os.path.basename(str(path).rstrip("\\/")) or str(path)
            try:
                kind, why = dropdetect.detect(path)
                if kind == "unknown":
                    skipped.append(name)
                    self.log(f"[{source}] 跳过 {name}：{why}", "err")
                    continue
                if kind == "mcaddon":
                    self._drop_bedrock_pack(path)
                    done += 1
                elif kind == "world":
                    self._drop_world(path)
                    done += 1
                elif kind == "modpack":
                    self._drop_modpack(path)
                    done += 1
                else:                          # mod / resourcepack / shader
                    self._drop_java(path, kind)
                    done += 1
            except Exception as e:  # noqa: BLE001
                self.log(f"[{source}] {name} 失败：{e}", "err")
        if done:
            self.log(f"[{source}] 已导入 {done} 个" + (f"，跳过 {len(skipped)} 个" if skipped else ""),
                     "ok")
            self.status.setText(f"已导入 {done} 个" + (f"（跳过 {len(skipped)}）" if skipped else ""))
        elif skipped:
            self.status.setText("没认出这些东西是什么，没导入")
        self._refresh_content_all()
        return done

    def _bed_comj(self) -> str:
        """当前基岩实例的 com.mojang（按版本隔离开关找；没有实例就抛，让调用方去提示）。"""
        inst = self.bed_inst_dir()
        if not inst:
            raise RuntimeError("先装一个基岩版实例，再往里面放包")
        comj = self._bed_comj_of(inst)
        if not comj:
            raise RuntimeError("找不到这个基岩实例的 com.mojang 目录")
        return comj

    def _drop_bedrock_pack(self, path: str) -> str:
        """基岩包：文件走 import_addon（按模块分到行为/资源/皮肤），文件夹直接放。"""
        comj = self._bed_comj()
        if os.path.isdir(path):
            got = gamedata.import_pack_dir(path, comj, log=lambda m: self.log(m, "dim"))
        else:
            got = gamedata.import_addon(path, comj, log=lambda m: self.log(m, "dim"))
        place = "、".join(got) or os.path.basename(path)
        self.log(f"[基岩] {place} → {os.path.basename(comj)}（切到基岩版内容页就能看到）", "ok")
        return place

    def _drop_world(self, path: str) -> str:
        folders = self._content_folders()
        dest_dir = folders.get("saves") or os.path.join(self.mc_dir(), "saves")
        os.makedirs(dest_dir, exist_ok=True)
        if os.path.isdir(path):
            dst = gamedata.unique_path(dest_dir, os.path.basename(path.rstrip("\\/")))
            shutil.copytree(path, dst)
            got = os.path.basename(dst)
        else:
            res = worlds.import_world(path, dest_dir)
            if isinstance(res, dict):
                got = str(res.get("name") or res.get("path") or os.path.basename(path))
            else:
                got = os.path.basename(str(res).rstrip("\\/")) or os.path.basename(path)
        self.log(f"[存档] {got} → {dest_dir}", "ok")
        return got

    def _drop_java(self, path: str, kind: str) -> str:
        mc = self.mc_dir()
        vid = self.current_vid()
        try:
            folders = instances.content_folders(mc, self.cfg, vid) if vid else {
                "mods": os.path.join(mc, "mods"),
                "resourcepacks": os.path.join(mc, "resourcepacks"),
                "shaderpacks": os.path.join(mc, "shaderpacks"),
                "root": mc}
        except Exception:  # noqa: BLE001
            folders = {"mods": os.path.join(mc, "mods"),
                       "resourcepacks": os.path.join(mc, "resourcepacks"),
                       "shaderpacks": os.path.join(mc, "shaderpacks"), "root": mc}
        if kind == "mod":
            if os.path.isdir(path):
                raise RuntimeError("模组是 .jar 文件，不是文件夹")
            dest = catalog.install_mod(path, folders["root"])
        else:
            key = "shaderpacks" if kind == "shader" else "resourcepacks"
            os.makedirs(folders[key], exist_ok=True)
            dest = os.path.join(folders[key], os.path.basename(path.rstrip("\\/")))
            if os.path.isdir(path):
                if os.path.exists(dest):
                    dest = gamedata.unique_path(folders[key], os.path.basename(path.rstrip("\\/")))
                shutil.copytree(path, dest)
            else:
                shutil.copy2(path, dest)
        note = "（Java 的东西，基岩版用不了）" if getattr(self, "platform", "java") == "bedrock" else ""
        self.log(f"[装好] {os.path.basename(str(dest))}{note}", "ok")
        return str(dest)

    def _drop_modpack(self, path: str) -> None:
        """整合包要联网下文件，扔后台线程，别把界面卡住。"""
        mc = self.mc_dir()
        vid = self.current_vid()
        try:
            root = instances.content_folders(mc, self.cfg, vid)["root"] if vid else mc
        except Exception:  # noqa: BLE001
            root = mc
        name = os.path.basename(path)

        def work() -> None:
            try:
                res = catalog.install_mrpack(path, root,
                                             cb=lambda d, t, n: self.bus.line.emit(
                                                 f"[整合包] {n} {d * 100 // max(1, t)}%", "dim"),
                                             log=lambda m: self.bus.line.emit(m, "dim"))
                self.bus.line.emit(f"[整合包] {res.get('name') or name} 已装好 → {root}", "ok")
            except Exception as e:  # noqa: BLE001
                self.bus.line.emit(f"[整合包] {name} 失败：{e}", "err")

        self.log(f"[整合包] 正在展开 {name}…（要下载，进日志看进度）", "dim")
        threading.Thread(target=work, daemon=True).start()

    def _refresh_content_all(self) -> None:
        """导入完把四个分类都刷一遍：只刷存档+模组的话，刚装的皮肤包会看不见。"""
        for k in ("saves", "mods", "resourcepacks", "shaderpacks"):
            try:
                self._fill_content(k)
            except Exception as e:  # noqa: BLE001
                self.log(f"[内容] 刷新 {k} 失败：{e}", "err")

    def _import_bedrock_addon(self, path: str) -> None:
        """基岩附加包 → 解到基岩实例的 comj 目录。"""
        try:
            inst = self.bed_inst_dir()
            if not inst:
                self.status.setText("先选一个基岩实例")
                return
            comj = self._bed_comj_of(inst)
            gamedata.import_addon(path, comj, log=lambda m: self.log(m, "dim"))
            self.status.setText(f"已导入附加包：{os.path.basename(path)}")
            self.log(f"[基岩] 附加包 → {comj}", "ok")
            self._refresh_content_all()
        except Exception as e:  # noqa: BLE001
            self.status.setText(f"附加包导入失败：{e}")
            self.log(f"[基岩] 附加包失败：{e}", "err")

    def _open_content(self, key: str) -> None:
        p = (self._content_folders() or {}).get(key) or ""
        if key != "root":
            os.makedirs(p, exist_ok=True)
        self._open_dir(p)

    def _fill_worlds(self, rows) -> None:
        """老接口：世界列表刷新统一走 _fill_content。"""
        self._fill_content("saves")

    # ---------------------------------------------------------------- 下载页
    def _page_download(self) -> QWidget:
        sa, lay = self._page()
        head = QHBoxLayout()
        htxt = QVBoxLayout()
        htxt.setSpacing(0)
        htxt.addWidget(self.lab("下载", "text", 15, True))
        self.dl_sub = self.lab(self._dl_hint_text(), "faint", 9)
        htxt.addWidget(self.dl_sub)
        head.addLayout(htxt, 1)
        self.dl_src = QComboBox()
        for k, n in (("bmclapi", "BMCLAPI 镜像"), ("mojang", "Mojang 官方")):
            self.dl_src.addItem(n, k)
        self.dl_src.setCurrentIndex(1 if (self.cfg.get("download_source") or "bmclapi") == "mojang" else 0)
        self.dl_src.setFixedWidth(160)
        self.dl_src.currentIndexChanged.connect(self._dl_source_changed)
        head.addWidget(self.dl_src)
        lay.addLayout(head)

        self.dl_tabs = QHBoxLayout()
        self.dl_tabs.setSpacing(4)
        self.dl_tab_btns: list[Btn] = []
        # 只两栏：模组内容 / 游戏。Java 还是基岩由上方那个全局平台开关决定，
        # 不再让下载页自己再选一次端（以前三个标签，切到基岩还得再点一下）。
        for i, name in enumerate(("模组内容", "游戏")):
            b = Btn(self, name, "soft")
            b.setFixedHeight(30)
            b.setMinimumWidth(88)
            b.clicked.connect(lambda _=False, k=i: self.dl_game() if k == 1 else self.dl_tab(0))
            self.dl_tabs.addWidget(b)
            self.dl_tab_btns.append(b)
        self.dl_tabs.addStretch(1)
        lay.addLayout(self.dl_tabs)

        self._jv_rows: list = []
        self._gd_rows: list = []
        self._dl_busy = False
        self._pre: dict = {}
        self._dl_page = 0          # 「模组内容」搜索结果页码，跟停在哪一栏无关
        self.dl_stack = SmoothStack(self, scale=0.82, slide=12)
        self.dl_stack.setStyleSheet("QStackedWidget { background: transparent; }")
        self.dl_stack.addWidget(self._dl_content_page())
        self.dl_stack.addWidget(self._dl_java_page())
        self.dl_stack.addWidget(self._dl_gdk_page())
        lay.addWidget(self.dl_stack, 1)
        self.dl_tab(0)
        return sa

    def dl_tab(self, key: int) -> None:
        """0 = 模组内容；1 = Java 游戏本体；2 = 基岩原版。

        界面只有两个标签，「游戏」那一栏按当前平台落到 1 或 2；
        但 1 / 2 仍然可以显式指定（截图和测试脚本一直这么用）。
        """
        if not hasattr(self, "dl_stack"):
            return
        try:
            idx = int(key)
        except (TypeError, ValueError):
            idx = 0
        idx = 0 if idx <= 0 else (2 if idx >= 2 else 1)
        self.dl_stack.setCurrentIndex(idx)
        hl = 0 if idx == 0 else 1
        for i, b in enumerate(getattr(self, "dl_tab_btns", [])):
            b.style_kind = "accent" if i == hl else "soft"
            b.setMinimumHeight(30)
            b.restyle()
        if idx == 1 and not self._jv_rows:
            self._dl_java_versions()
        elif idx == 2 and not self._gd_rows:
            self._dl_gdk_versions()

    def dl_game(self) -> None:
        """点「游戏」：按上方平台落到 Java 清单还是基岩清单。"""
        self.dl_tab(2 if self.platform == "bedrock" else 1)

    def _dl_hint_text(self) -> str:
        return ("模组内容 · 基岩原版（UWP / GDK）" if self.platform == "bedrock"
                else "模组内容 · Java 游戏本体")

    def _dl_sync_platform(self) -> None:
        """平台切过来时，正停在「游戏」就同步换成那一端，标题也跟着换；
        「模组内容」上方那个 Java / 基岩 也一起跟着走（基岩内容只有 CurseForge 有）。"""
        if not hasattr(self, "dl_stack"):
            return
        # 用真正停在哪一栏判断，别用 _dl_page（那是搜索结果页码，搜索会把它清成 0）
        if self.dl_stack.currentIndex() != 0:
            self.dl_game()
        if hasattr(self, "dl_sub"):
            self.dl_sub.setText(self._dl_hint_text())
        box = getattr(self, "plat_box", None)
        if box is None:
            return
        want = 1 if self.platform == "bedrock" else 0
        if box.currentIndex() == want:
            return
        if want == 0:                        # 回 Java 时把来源恢复成上次 Java 用的那个
            src = str(getattr(self, "_dl_src_java", "") or self.cfg.get("dl_src") or "modrinth")
            i = self.src_box.findData(src) if hasattr(self, "src_box") else -1
            if i >= 0:
                self.src_box.blockSignals(True)
                self.src_box.setCurrentIndex(i)
                self.src_box.blockSignals(False)
        box.blockSignals(True)
        box.setCurrentIndex(want)
        box.blockSignals(False)
        self._dl_scope_changed()

    def _dl_plat_changed(self) -> None:
        """手动点「模组内容」上方的 Java / 基岩：等于切整个启动器的平台。"""
        plat = self.plat_box.currentData() or "java"
        if plat != self.platform:
            self.set_platform(plat)
        else:
            self._dl_scope_changed()

    def _dl_source_changed(self, _idx: int = 0) -> None:
        src = self.dl_src.currentData() or "bmclapi"
        self.cfg.set("download_source", src)
        try:
            self.cfg.save()
        except Exception:  # noqa: BLE001
            pass
        if getattr(self, "src_combo", None) is not None:
            self.src_combo.blockSignals(True)
            self.src_combo.setCurrentIndex(max(0, self.src_combo.findData(src)))
            self.src_combo.blockSignals(False)
        self.status.setText(f"下载源：{self.dl_src.currentText()}")
        self._jv_rows = []
        self._gd_rows = []
        if hasattr(self, "dl_stack"):
            cur = self.dl_stack.currentIndex()
            if cur == 1:
                self._dl_java_versions()
            elif cur == 2:
                self._dl_gdk_versions()
        self.log(f"[下载] 源切到 {src}", "dim")

    # ------------------------------------------------ 栏 1：模组内容
    def _dl_content_page(self) -> QWidget:
        host = QWidget()
        host.setStyleSheet("background: transparent;")
        v = QVBoxLayout(host)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)

        bar = Card(self, tier="card")
        h = QHBoxLayout(bar)
        h.setContentsMargins(12, 10, 12, 10)
        h.setSpacing(8)
        self.src_box = QComboBox()
        self.src_box.addItem("Modrinth", "modrinth")
        self.src_box.addItem("CurseForge", "curseforge")
        self.src_box.setFixedWidth(120)
        self.src_box.currentIndexChanged.connect(lambda _i=0: self._dl_scope_changed())
        h.addWidget(self.src_box)

        self.plat_box = QComboBox()
        self.plat_box.addItem("Java 版", "java")
        self.plat_box.addItem("基岩版", "bedrock")
        self.plat_box.setFixedWidth(92)
        self.plat_box.setToolTip("跟上方那个平台开关是同一个东西，两边互通")
        self.plat_box.currentIndexChanged.connect(lambda _i=0: self._dl_plat_changed())
        h.addWidget(self.plat_box)

        self._dl_src = str(self.cfg.get("dl_src") or "modrinth")
        self._dl_plat = "java"
        self.kind_combo = QComboBox()
        self.kind_combo.setFixedWidth(112)
        self.kind_combo.currentIndexChanged.connect(self._kind_changed)
        h.addWidget(self.kind_combo)
        self.search_in = QComboBox()
        self.search_in.setEditable(True)
        self.search_in.lineEdit().setPlaceholderText("搜索名字，留空 = 按下载量热门")
        self.search_in.setMinimumWidth(200)
        h.addWidget(self.search_in, 1)
        self.btn_search = Btn(self, "搜索", "accent", small=True)
        self.btn_search.setFixedWidth(96)
        self.btn_search.setMinimumHeight(32)
        self.btn_search.clicked.connect(lambda _=False: self.search(0))
        h.addWidget(self.btn_search)
        v.addWidget(bar)

        self.dl_hint = self.lab("热门列表读取中…", "dim", 9)
        v.addWidget(self.dl_hint)

        self.dl_card = Card(self, tier="card")
        self.dl_list = QVBoxLayout()
        self.dl_list.setContentsMargins(10, 10, 10, 10)
        self.dl_list.setSpacing(8)
        self.dl_card.setLayout(self.dl_list)
        sc, _ = self._vscroll(self.dl_card)
        v.addWidget(sc, 1)

        pager = QHBoxLayout()
        pager.setSpacing(6)
        self.dl_prev = Btn(self, "上一页", "soft", small=True)
        self.dl_prev.clicked.connect(lambda _=False: self.dl_page(-1))
        self.dl_next = Btn(self, "下一页", "soft", small=True)
        self.dl_next.clicked.connect(lambda _=False: self.dl_page(1))
        self.dl_pinfo = self.lab("", "faint", 9)
        pager.addStretch(1)
        pager.addWidget(self.dl_prev)
        pager.addWidget(self.dl_pinfo)
        pager.addWidget(self.dl_next)
        pager.addStretch(1)
        v.addLayout(pager)
        self._dl_scope_changed(initial=True)
        return host

    # ------------------------------------------------ 栏 2：Java 游戏
    def _dl_java_page(self) -> QWidget:
        host = QWidget()
        host.setStyleSheet("background: transparent;")
        v = QVBoxLayout(host)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)

        bar = Card(self, tier="card")
        h = QHBoxLayout(bar)
        h.setContentsMargins(12, 10, 12, 10)
        h.setSpacing(8)
        self.jv_kind = QComboBox()
        for k, n in (("release", "正式版"), ("snapshot", "快照"), ("old_beta", "旧版 Beta"),
                     ("old_alpha", "远古 Alpha"), ("all", "全部类型")):
            self.jv_kind.addItem(n, k)
        self.jv_kind.setFixedWidth(120)
        self.jv_kind.currentIndexChanged.connect(lambda _i=0: self._dl_fill_java())
        h.addWidget(self.jv_kind)
        self.jv_filter = QComboBox()
        self.jv_filter.setEditable(True)
        self.jv_filter.lineEdit().setPlaceholderText("按版本号筛选，例如 1.21 / 1.20.4")
        self.jv_filter.currentTextChanged.connect(lambda _t: self._dl_fill_java())
        self.jv_filter.setMinimumWidth(240)
        h.addWidget(self.jv_filter, 1)
        b = Btn(self, "刷新清单", "soft", small=True)
        b.clicked.connect(lambda _=False: self._dl_java_versions(force=True))
        h.addWidget(b)
        v.addWidget(bar)

        self.jv_hint = self.lab("切到这一栏会自动读取官方版本清单", "dim", 9)
        v.addWidget(self.jv_hint)
        self.jv_stack = SmoothStack(self, scale=0.86, slide=18)
        self.jv_stack.setStyleSheet("background: transparent;")
        sc, self.jv_list = self._vscroll()
        self.jv_stack.addWidget(sc)
        self.jv_stack.addWidget(self._jv_detail_page())
        v.addWidget(self.jv_stack, 1)
        return host

    # -------------------------------------------- Java：版本详情（选加载器）
    def _jv_detail_page(self) -> QWidget:
        host = QWidget()
        host.setStyleSheet("background: transparent;")
        v = QVBoxLayout(host)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)

        bar = Card(self, tier="card")
        h = QHBoxLayout(bar)
        h.setContentsMargins(12, 8, 12, 8)
        h.setSpacing(8)
        back = Btn(self, "← 返回", "soft", small=True)
        back.clicked.connect(lambda _=False: self.jv_stack.setCurrentIndex(0))
        h.addWidget(back)
        self.jv_d_title = self.lab("", "text", 12, True)
        h.addWidget(self.jv_d_title)
        h.addStretch(1)
        self.jv_d_tag = self.lab("", "faint", 9)
        h.addWidget(self.jv_d_tag)
        v.addWidget(bar)

        self.jv_d_hint = self.lab("选一个加载器或原版，点右下角安装", "dim", 9)
        v.addWidget(self.jv_d_hint)

        inner = Card(self, tier="inner")
        self.jv_opts = QVBoxLayout(inner)
        self.jv_opts.setContentsMargins(10, 10, 10, 10)
        self.jv_opts.setSpacing(6)
        sc, _ = self._vscroll(inner)
        v.addWidget(sc, 1)

        foot = QHBoxLayout()
        foot.setSpacing(8)
        self.jv_d_state = self.lab("", "faint", 9)
        foot.addWidget(self.jv_d_state, 1)
        self.jv_install_btn = Btn(self, "安装", "accent")
        self.jv_install_btn.setFixedWidth(96)
        self.jv_install_btn.clicked.connect(lambda _=False: self._jv_install())
        foot.addWidget(self.jv_install_btn)
        v.addLayout(foot)
        return host

    def _jv_clear_opts(self) -> None:
        while self.jv_opts.count():
            item = self.jv_opts.takeAt(0)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()

    def _jv_open_detail(self, entry: dict) -> None:
        """点版本行后进二级页：列出加载器，单选，再点安装。"""
        mc = entry.get("id") or ""
        self._jv_cur = entry
        self._jv_opts = {}
        self._jv_sel = "vanilla"
        self._jv_loading = True
        self.jv_d_title.setText(f"Java {mc}")
        self.jv_d_tag.setText({"release": "正式版", "snapshot": "快照"}.get(entry.get("type") or "", ""))
        self.jv_d_hint.setText("正在读取这个版本可用的加载器…")
        self.jv_d_state.setText("")
        self.jv_install_btn.setEnabled(False)
        self._jv_clear_opts()
        self.jv_radios, self.jv_combos = {}, {}
        # 六行分别在各自的卡片里，QRadioButton 的自动互斥只在同一个父控件内生效，
        # 所以必须自己拿 QButtonGroup 管，否则会同时点亮好几个。
        if getattr(self, "_jv_group", None):
            self._jv_group.deleteLater()
        self._jv_group = QButtonGroup(self)
        self._jv_group.setExclusive(True)

        for kind, name in loaders.LOADERS:
            row = Card(self, tier="inner")
            rv = QVBoxLayout(row)
            rv.setContentsMargins(10, 8, 10, 8)
            rv.setSpacing(4)
            line = QHBoxLayout()
            line.setSpacing(8)
            rb = QRadioButton(name)
            rb.setStyleSheet(f"QRadioButton {{ color: {self.pal['text']}; font-size: 12px;"
                             " background: transparent; }"
                             f"QRadioButton:disabled {{ color: {self.pal['faint']}; }}")
            rb.setFixedWidth(96)
            rb.toggled.connect(lambda on, k=kind: self._jv_pick(k) if on else None)
            self.jv_radios[kind] = rb
            self._jv_group.addButton(rb)
            line.addWidget(rb)
            combo = QComboBox()
            combo.setMinimumWidth(200)
            combo.setVisible(False)
            combo.currentIndexChanged.connect(lambda _i=0, k=kind: self._jv_sync(k))
            self.jv_combos[kind] = combo
            line.addWidget(combo)
            line.addStretch(1)
            if kind == "optifine":
                self.jv_of_forge = QCheckBox("同时安装它要求的 Forge")
                self.jv_of_forge.setVisible(False)
                self.jv_of_forge.setStyleSheet(
                    f"QCheckBox {{ color: {self.pal['dim']}; font-size: 10px;"
                    " background: transparent; }")
                self.jv_of_forge.toggled.connect(lambda _on=False: self._jv_sync("optifine"))
                line.addWidget(self.jv_of_forge)
            rv.addLayout(line)
            sub = self.lab(loaders.LOADER_DESC.get(kind, ""), "faint", 8)
            rv.addWidget(sub)
            setattr(self, f"_jv_row_{kind}", row)
            self.jv_opts.addWidget(row)

        self.jv_opts.addStretch(1)
        self.jv_radios["vanilla"].setChecked(True)
        self.jv_stack.setCurrentIndex(1)
        self._jv_load_opts(mc)

    def _jv_load_opts(self, mc: str) -> None:
        self._jv_t0 = time.time()
        if getattr(self, "_jv_timer", None) is None:
            self._jv_timer = QTimer(self)
            self._jv_timer.setInterval(1000)
            self._jv_timer.timeout.connect(self._jv_tick)
        self._jv_timer.start()

        def work() -> None:
            jobs = (("fabric", loaders.fabric_loaders), ("quilt", loaders.quilt_loaders),
                    ("forge", loaders.forge_versions),
                    ("neoforge", loaders.neoforge_versions),
                    ("optifine", loaders.optifine_versions))
            opts: dict = {}
            errs: list[str] = []

            def run(kind: str, fn) -> None:
                try:
                    opts[kind] = fn(mc) or []
                except Exception as e:  # noqa: BLE001
                    opts[kind] = []
                    errs.append(f"{kind}: {e}")

            ts = [threading.Thread(target=run, args=(k, f), daemon=True) for k, f in jobs]
            for t in ts:
                t.start()
            for t in ts:
                t.join()
            self.bus.jvOpts.emit(mc, opts, "；".join(errs))

        threading.Thread(target=work, daemon=True).start()

    def _jv_tick(self) -> None:
        if not getattr(self, "_jv_loading", False):
            if getattr(self, "_jv_timer", None):
                self._jv_timer.stop()
            return
        sec = int(time.time() - getattr(self, "_jv_t0", time.time()))
        try:
            self.jv_d_hint.setText(f"正在读取这个版本可用的加载器… {sec}s"
                                   "（Fabric/Quilt 的清单在国外，偶尔会慢）")
        except RuntimeError:
            pass

    def _on_jv_opts(self, mc, opts, err: str) -> None:
        if not getattr(self, "_jv_cur", None) or (self._jv_cur.get("id") or "") != mc:
            return                      # 已经切到别的版本了，丢弃迟到的结果
        self._jv_opts = opts or {}
        self._jv_loading = False
        for kind, _name in loaders.LOADERS:
            if kind == "vanilla":
                continue
            rb = self.jv_radios.get(kind)
            combo = self.jv_combos.get(kind)
            rows = self._jv_opts.get(kind) or []
            if not rb or not combo:
                continue
            combo.blockSignals(True)
            combo.clear()
            for r in rows:
                if kind == "fabric" or kind == "quilt":
                    combo.addItem(r["version"], r["version"])
                elif kind == "optifine":
                    combo.addItem(("%s %s" % (r["type"], r["patch"])).strip(), r["patch"])
                else:
                    combo.addItem(r["version"], r["version"])
            combo.blockSignals(False)
            if not rows:
                rb.setEnabled(False)
                if rb.isChecked():
                    self.jv_radios["vanilla"].setChecked(True)
        self.jv_install_btn.setEnabled(True)
        lack = [n for k, n in loaders.LOADERS
                if k != "vanilla" and not (self._jv_opts.get(k) or [])]
        self.jv_d_hint.setText(("这些加载器在这个版本上不可选：" + " / ".join(lack))
                               if lack else "五个加载器和原版都能装，选一个点安装")
        if err:
            self.jv_d_state.setText(err)
        self._jv_sync(self._jv_sel)

    def _jv_pick(self, kind: str) -> None:
        self._jv_sel = kind
        self._jv_sync(kind)

    def _jv_sync(self, kind: str) -> None:
        """只显示当前选中加载器的版本下拉，其余藏起来。"""
        if not getattr(self, "jv_combos", None):
            return
        sel = self._jv_sel
        for k, combo in self.jv_combos.items():
            combo.setVisible(k == sel and bool(combo.count()))
        if getattr(self, "_jv_loading", True):
            return
        if sel == "optifine":
            rec = self._jv_optifine_rec()
            forge = loaders.forge_hint(rec or {})
            has = bool(forge)
            self.jv_of_forge.setVisible(has)
            if has:
                self.jv_of_forge.setText(f"同时安装它要求的 Forge {forge}")
                self.jv_of_forge.setChecked(True)
            self.jv_d_state.setText(f"OptiFine 会作为模组放进 mods；"
                                    f"{'配套 Forge ' + forge if has else '这个补丁没有配套 Forge 记录'}")
        else:
            self.jv_d_state.setText("")

    def _jv_optifine_rec(self):
        combo = self.jv_combos.get("optifine")
        rows = self._jv_opts.get("optifine") or []
        if not combo or not rows:
            return None
        idx = max(0, combo.currentIndex())
        return rows[idx] if idx < len(rows) else rows[0]

    def _dl_java_versions(self, force: bool = False) -> None:
        if not force and getattr(self, "_jv_rows", None):
            # 清单已经拿过了：切「正式版 / 快照 / 全部」只是本地过滤，不该再去拉网络
            self._dl_fill_java()
            return
        kind = self.jv_kind.currentData() or "release"
        self.jv_hint.setText("读取版本清单中…")
        src = self.cfg.get("download_source") or "bmclapi"

        def work() -> None:
            try:
                dl = download.Downloader(source=src, workers=4,
                                         log=lambda m: self.bus.line.emit(str(m), "dim"))
                rows = download.fetch_manifest(dl)
                self.bus.jvDone.emit(rows, "")
            except Exception as e:  # noqa: BLE001
                self.bus.jvDone.emit([], str(e))

        threading.Thread(target=work, daemon=True).start()

    def _on_jv_rows(self, rows, err: str) -> None:
        if err:
            self.jv_hint.setText(f"版本清单读取失败：{err}")
            self._jv_rows = []
            return
        self._jv_rows = rows or []
        names = [r.get("id") or "" for r in self._jv_rows][:400]
        self.jv_filter.blockSignals(True)
        self.jv_filter.clear()
        self.jv_filter.addItems(names)
        self.jv_filter.setCurrentText("")
        self.jv_filter.blockSignals(False)
        self._dl_fill_java()

    def _dl_fill_java(self) -> None:
        while self.jv_list.count():
            item = self.jv_list.takeAt(0)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)   # 只 deleteLater 的话旧卡片会残留画面，叠在新内容上
                w.deleteLater()
        kind = self.jv_kind.currentData() or "release"
        text = (self.jv_filter.currentText() or "").strip().lower()
        rows = [r for r in self._jv_rows if kind in ("all", r.get("type"))]
        if text:
            rows = [r for r in rows if text in str(r.get("id") or "").lower()]
        self.jv_hint.setText(f"{len(rows)} 个版本 · 点「选择加载器」进详情页，选加载器再安装"
                             if rows else "没有匹配的版本")
        for r in rows[:120]:
            self.jv_list.addWidget(self._java_row(r))
        self.jv_list.addStretch(1)
        self._auto_text()

    def _java_row(self, r: dict) -> Card:
        row = Card(self, tier="inner")
        h = QHBoxLayout(row)
        h.setContentsMargins(10, 6, 10, 6)
        h.setSpacing(8)
        v = QVBoxLayout()
        v.setSpacing(1)
        v.addWidget(self.lab(r.get("id") or "", "text", 10, True))
        typ = {"release": "正式版", "snapshot": "快照", "old_beta": "旧 Beta",
               "old_alpha": "远古 Alpha"}.get(r.get("type") or "", r.get("type") or "")
        v.addWidget(self.lab(f"{typ} · {(r.get('releaseTime') or '')[:10]}", "faint", 8))
        h.addLayout(v, 1)
        if instances.instance_path(self.mc_dir(), r.get("id") or ""):
            h.addWidget(self.lab("已安装", "accent", 9))
        b = Btn(self, "选择加载器", "soft", parent=row)
        b.clicked.connect(lambda _=False, e=r: self._jv_open_detail(e))
        h.addWidget(b)
        return row

    def _jv_install(self) -> None:
        """详情页的「安装」：按当前单选走原版或某个加载器。"""
        if getattr(self, "_jv_loading", False):
            self.status.setText("还在读加载器清单，稍等")
            return
        if self._dl_busy:
            self.status.setText("已经有任务在跑，等它完成")
            return
        entry = getattr(self, "_jv_cur", None)
        if not entry:
            return
        kind = self._jv_sel or "vanilla"
        sub = ""
        rec = None
        want_forge = False
        if kind in ("fabric", "quilt", "forge", "neoforge"):
            combo = self.jv_combos.get(kind)
            sub = str(combo.currentData() or "") if combo and combo.count() else ""
            if not sub:
                self.status.setText(f"这个版本没有可用的 {kind} 构建")
                return
        if kind == "optifine":
            rec = self._jv_optifine_rec()
            if not rec:
                self.status.setText("这个版本没有 OptiFine 可选")
                return
            want_forge = bool(self.jv_of_forge.isVisible() and self.jv_of_forge.isChecked())
        self._dl_install_mc(entry, kind, sub, rec, want_forge)

    def _dl_install_java(self, entry: dict) -> None:
        """老入口：只装原版。"""
        self._dl_install_mc(entry, "vanilla", "", None, False)

    def _dl_install_mc(self, entry: dict, kind: str = "vanilla", sub: str = "",
                       rec: dict | None = None, want_forge: bool = False) -> None:
        if self._dl_busy:
            self.status.setText("已经有任务在跑，等它完成")
            return
        mc = entry.get("id") or ""
        label = dict(loaders.LOADERS).get(kind, kind)
        name = f"Java {mc} · {label}"
        src = self.cfg.get("download_source") or "bmclapi"
        workers = int(self.cfg.get("download_workers") or 8)
        self._dl_busy = True
        self._task_start(name)
        self.status.setText(f"开始安装 {name}…")
        self.log(f"[Java] 安装 {name}（源 {src}，{workers} 线程）", "dim")
        cancel = threading.Event()
        self._dl_cancel = cancel
        opts = dict(getattr(self, "_jv_opts", {}) or {})

        def say(pct: int, text: str = "") -> None:
            self.bus.task.emit(name, pct, text or name)

        def prog(done, total, text=""):
            pct = int(done * 100 / total) if total else 0
            base = 5 if kind != "vanilla" else 0
            say(min(95, base + int(pct * 0.75)), f"{name} {pct}%")

        def num(p) -> float:
            """安装器日志行也会当成进度传进来，转不动就当 0。"""
            try:
                return float(p)
            except (TypeError, ValueError):
                return 0.0

        def forge_prog(p, _t="", _n=name, _base=60) -> None:
            say(_base + int(min(100.0, num(p)) * 0.2), _n)

        def work() -> None:
            err, msg = "", ""
            try:
                dl = download.Downloader(source=src, workers=workers, progress=prog,
                                         log=lambda m: self.bus.line.emit(str(m), "dim"),
                                         cancel=cancel)
                root = self.mc_dir()
                if not paths.find_version_json(root, mc):
                    say(3, f"{name} 下载原版")
                    download.install_version(root, entry, dl)
                if kind in ("fabric", "quilt"):
                    say(70, f"{name} 写入加载器")
                    fn = loaders.install_fabric if kind == "fabric" else loaders.install_quilt
                    info = fn(root, mc, sub, log=lambda m: self.log(str(m), "dim"))
                    say(80, f"{name} 补依赖")
                    download.ensure_files(root, info["id"], dl,
                                          log=lambda m: self.log(str(m), "dim"))
                    msg = f"{label} {sub} 已装到 {os.path.basename(paths.versions_dir(root))}/{info['id']}"
                elif kind in ("forge", "neoforge"):
                    say(60, f"{name} 准备安装器")
                    row = None
                    for r in (opts.get(kind) or []):
                        if str(r.get("version")) == sub:
                            row = r
                            break
                    if not row:
                        raise loaders.LoaderError(f"没找到 {kind} {sub} 的安装器")
                    java = loaders.pick_java(mc, root)
                    if not java:
                        raise loaders.LoaderError(
                            f"没找到能跑安装器的 Java（这个版本要 {'Java 8' if loaders.required_java(mc) <= 8 else 'Java ' + str(loaders.required_java(mc)) + '+'}），先到「设置 → Java 运行时」指定")
                    say(70, f"{name} 跑安装器（几分钟）")
                    info = loaders.install_loader(
                        root, kind, mc, row, java.path,
                        log=lambda m: self.log(str(m), "dim"),
                        progress=lambda p, _t="", _n=name: forge_prog(p, "", _n, 70))
                    msg = f"{label} {sub} 已装到 {os.path.basename(paths.versions_dir(root))}/{info['id']}"
                elif kind == "optifine":
                    forge = loaders.forge_hint(rec)
                    if want_forge and forge:
                        say(60, f"{name} 先装配套 Forge {forge}")
                        frow = loaders.pick_forge(opts.get("forge"), forge)
                        if not frow:
                            raise loaders.LoaderError(f"这个版本没有 Forge {forge} 构建")
                        java = loaders.pick_java(mc, root)
                        if not java:
                            raise loaders.LoaderError(
                                f"没找到能跑安装器的 Java（这个版本要 {'Java 8' if loaders.required_java(mc) <= 8 else 'Java ' + str(loaders.required_java(mc)) + '+'}），先到「设置 → Java 运行时」指定")
                        loaders.install_loader(
                            root, "forge", mc, frow, java.path,
                            log=lambda m: self.log(str(m), "dim"),
                            progress=lambda p, _t="", _n=name: forge_prog(p, "", _n, 60))
                    say(85, f"{name} 下载 OptiFine")
                    info = loaders.install_optifine(
                        root, mc, rec, log=lambda m: self.log(str(m), "dim"),
                        progress=lambda p, _t="", _n=name: say(85 + int(num(p) * 0.13), _n))
                    msg = f"{info['name']} 已放进 mods" + (f"（配套 Forge {forge}）" if want_forge and forge else "")
                else:
                    msg = f"Java {mc} 原版已安装"
                say(100, f"{name} 完成")
            except Exception as e:  # noqa: BLE001
                err = f"{name} 安装失败：{e}"
                msg = ""
            self.bus.gdkDone.emit(not err, err or msg, {"kind": kind})

        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------ 栏 3：基岩版 GDK
    def _dl_gdk_page(self) -> QWidget:
        host = QWidget()
        host.setStyleSheet("background: transparent;")
        v = QVBoxLayout(host)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)

        bar = Card(self, tier="card")
        h = QHBoxLayout(bar)
        h.setContentsMargins(12, 10, 12, 10)
        h.setSpacing(8)
        self.gd_kind = QComboBox()
        self.gd_kind.addItem("正式版 Release", "Release")
        self.gd_kind.addItem("预览版 Preview", "Preview")
        self.gd_kind.setFixedWidth(150)
        self.gd_kind.currentIndexChanged.connect(lambda _i=0: self._dl_gdk_versions())
        h.addWidget(self.gd_kind)

        self.gd_ch = QComboBox()
        self.gd_ch.addItem("UWP 商店包", "UWP")
        self.gd_ch.addItem("GDK .msixvc", "GDK")
        self.gd_ch.setFixedWidth(132)
        self.gd_ch.currentIndexChanged.connect(lambda _i=0: self._dl_gdk_versions())
        h.addWidget(self.gd_ch)
        self.gd_filter = QLineEdit()
        self.gd_filter.setPlaceholderText("按版本号筛选，例如 1.21 / 26.70")
        self.gd_filter.textChanged.connect(lambda _t: (setattr(self, "_gd_page", 0),
                                                       self._dl_fill_gd()))
        h.addWidget(self.gd_filter, 1)
        self.gd_hint = self.lab("UWP 走商店包直链，GDK 走 BedrockBoot 的 .msixvc 解包",
                                "dim", 9)
        h.addWidget(self.gd_hint, 1)
        b = Btn(self, "刷新列表", "soft", small=True)
        b.clicked.connect(self._dl_gdk_versions)
        h.addWidget(b)
        v.addWidget(bar)

        ready = bedrock.gdk_ready()
        self.gd_state = self.lab(
            "解码组件就绪，可以装 GDK 版本" if ready
            else "缺少 vendor/BedrockLauncher.Core.dll 等解码组件，装不了 GDK", 
            "dim" if ready else "accent", 9)
        v.addWidget(self.gd_state)
        if not bedrock.pwsh7_path():
            self.gd_state.setText("没找到 PowerShell 7（解包必须用它）：winget install Microsoft.PowerShell")

        sc, self.gd_list = self._vscroll()
        v.addWidget(sc, 1)

        pager = QHBoxLayout()
        pager.setSpacing(6)
        self.gd_prev = Btn(self, "上一页", "soft", small=True)
        self.gd_prev.clicked.connect(lambda _=False: self.gd_page(-1))
        self.gd_next = Btn(self, "下一页", "soft", small=True)
        self.gd_next.clicked.connect(lambda _=False: self.gd_page(1))
        pager.addStretch(1)
        pager.addWidget(self.gd_prev)
        pager.addWidget(self.gd_next)
        pager.addStretch(1)
        v.addLayout(pager)
        return host

    def _dl_gdk_versions(self) -> None:
        kind = self.gd_kind.currentData() or "Release"
        chan = self.gd_ch.currentData() or "UWP"
        self.gd_state.setText(f"读取 {chan} 版本目录中…")
        self._gd_rows = []
        self._gd_page = 0
        while self.gd_list.count():
            it = self.gd_list.takeAt(0)
            w = it.widget()
            if w:
                w.deleteLater()
        self.gd_list.addWidget(self.lab(f"读取 {chan} 版本目录中…", "faint", 9))
        self.gd_list.addStretch(1)
        self._gd_seq = int(getattr(self, "_gd_seq", 0)) + 1
        seq = self._gd_seq

        def work() -> None:
            try:
                if chan == "UWP":
                    avail = bedrock.available()
                else:
                    avail = bedrock.gdk_available(limit=200)
                if seq != self._gd_seq:      # 切了通道/版本类型，这个结果已经过期
                    return
                self.bus.gdRows.emit(avail.get(kind) or [], "")
            except Exception as e:  # noqa: BLE001
                if seq != self._gd_seq:
                    return
                self.bus.gdRows.emit([], str(e))

        threading.Thread(target=work, daemon=True).start()

    def gd_page(self, delta: int) -> None:
        self._gd_page = max(0, int(getattr(self, "_gd_page", 0) or 0) + int(delta))
        self._dl_fill_gd()

    def _on_gd_rows(self, rows, err: str) -> None:
        if err:
            self.gd_state.setText(f"GDK 目录读取失败：{err}")
            return
        self._gd_rows = rows or []
        self._dl_fill_gd()

    def _dl_fill_gd(self) -> None:
        while self.gd_list.count():
            item = self.gd_list.takeAt(0)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)   # 只 deleteLater 的话旧卡片会残留画面，叠在新内容上
                w.deleteLater()
        text = (self.gd_filter.text() or "").strip()
        rows_all = [r for r in self._gd_rows if text in str(r.get("version") or "")]
        total = len(rows_all)
        pages = max(1, -(-total // GD_PAGE))
        page = min(max(0, int(getattr(self, "_gd_page", 0) or 0)), pages - 1)
        self._gd_page = page
        rows = rows_all[page * GD_PAGE:(page + 1) * GD_PAGE]
        chan = self.gd_ch.currentData() or "UWP"
        extra = ("老版本直链由 FE3 现取" if chan == "UWP"
                 else "直链在安装时再探")
        self.gd_state.setText(f"共 {total} 个 {chan} 版本 · 第 {page + 1}/{pages} 页 · {extra}")
        if hasattr(self, "gd_prev"):
            self.gd_prev.setEnabled(page > 0)
            self.gd_next.setEnabled(page + 1 < pages)
        for r in rows:
            self.gd_list.addWidget(self._uwp_row(r) if chan == "UWP" else self._gdk_row(r))
        if not rows:
            self.gd_list.addWidget(self.lab("这条分支没有匹配的版本", "faint", 9))
        self.gd_list.addStretch(1)
        self._auto_text()

    def _uwp_row(self, r: dict) -> Card:
        """UWP 商店包（.appx/.msixbundle）：下载后解成实例再注册。"""
        row = Card(self, tier="inner")
        h = QHBoxLayout(row)
        h.setContentsMargins(10, 6, 10, 6)
        h.setSpacing(8)
        v = QVBoxLayout()
        v.setSpacing(1)
        v.addWidget(self.lab(str(r.get("version") or ""), "text", 10, True))
        info = (f"UWP · {r.get('type') or ''} · "
                f"{(r.get('arch') or 'x64').upper()} · {r.get('date') or ''}")
        v.addWidget(self.lab(info, "faint", 8))
        h.addLayout(v, 1)
        b = Btn(self, "下载并安装", "soft", parent=row)
        b.clicked.connect(lambda _=False, e=r: self._dl_install_uwp(e))
        h.addWidget(b)
        return row

    def _dl_install_uwp(self, entry: dict) -> None:
        if self._dl_busy:
            self.status.setText("已经有任务在跑，等它完成")
            return
        kind = self.gd_kind.currentData() or "Release"
        ver = str(entry.get("version") or "")
        url = str(entry.get("url") or "")
        arch = str(entry.get("arch") or "x64")
        self._dl_busy = True
        self._task_start(f"基岩 UWP {ver}")
        self.status.setText(f"开始下载基岩版 UWP {ver}…")
        self.log(f"[基岩] 下 UWP {ver}（{kind}/{arch}）", "dim")
        cancel = threading.Event()
        self._dl_cancel = cancel

        def prog(done, total, text=""):
            pct = int(done * 100 / total) if total else 0
            self.bus.line.emit(f"[基岩] {text or 'UWP'} {pct}%", "dim")
            self.bus.task.emit(f"基岩 UWP {ver}", pct, f"基岩 UWP {ver} {pct}%")

        def work() -> None:
            ok, msg, info = False, "下载没开始", {}
            try:
                u = url
                if not u:
                    self.bus.line.emit(f"[基岩] {ver} 没现成直链，用 FE3 现取", "dim")
                    u, _fn = bedrock.resolve_url(ver, kind, arch)
                if not u:
                    raise RuntimeError(f"{ver} 取不到商店直链")
                dest = bedrock.package_path(ver, kind, arch)
                if not (os.path.isfile(dest) and os.path.getsize(dest) > 0):
                    ok, msg = bedrock.download_appx(u, dest, progress=prog,
                                                    cancel=cancel)
                    if not ok:
                        raise RuntimeError(msg)
                else:
                    self.bus.line.emit("[基岩] 用缓存里的安装包", "dim")
                ok, msg, info = bedrock.install_instance(
                    dest, bedrock.versions_root(), ver, progress=prog, cancel=cancel)
            except Exception as e:  # noqa: BLE001
                ok, msg, info = False, f"{e}", {}
            self.bus.gdkDone.emit(ok, msg, info)

        threading.Thread(target=work, daemon=True).start()

    def _gdk_row(self, r: dict) -> Card:
        row = Card(self, tier="inner")
        h = QHBoxLayout(row)
        h.setContentsMargins(10, 6, 10, 6)
        h.setSpacing(8)
        v = QVBoxLayout()
        v.setSpacing(1)
        v.addWidget(self.lab(str(r.get("version") or ""), "text", 10, True))
        arch = r.get("arch") or "x64"
        v.addWidget(self.lab(f"{r.get('build') or 'GDK'} · {r.get('type') or ''} · {arch}",
                             "faint", 8))
        h.addLayout(v, 1)
        b = Btn(self, "安装", "soft", parent=row)
        b.clicked.connect(lambda _=False, e=r: self._dl_install_gdk(e))
        h.addWidget(b)
        return row

    def _dl_install_gdk(self, entry: dict) -> None:
        if self._dl_busy:
            self.status.setText("已经有任务在跑，等它完成")
            return
        kind = self.gd_kind.currentData() or "Release"
        ver = str(entry.get("version") or "")
        self._dl_busy = True
        self._task_start(f"基岩 GDK {ver}")
        self.status.setText(f"开始安装基岩版 {ver}…")
        self.log(f"[基岩] 安装 GDK {ver}（{kind}）", "dim")
        cancel = threading.Event()
        self._dl_cancel = cancel

        def prog(done, total, text=""):
            pct = int(done * 100 / total) if total else 0
            self.bus.line.emit(f"[基岩] {text} {pct}%", "dim")
            self.bus.task.emit(f"基岩 GDK {ver}", pct, f"基岩 GDK {ver} {pct}%")

        def work() -> None:
            try:
                ok, msg, info = bedrock.install_gdk(entry, kind, progress=prog,
                                                    cancel=cancel,
                                                    root=bedrock.versions_root())
            except Exception as e:  # noqa: BLE001
                ok, msg, info = False, f"{e}", {}
            self.bus.gdkDone.emit(ok, msg, info)

        threading.Thread(target=work, daemon=True).start()

    def _on_gdk_done(self, ok: bool, msg: str, info: dict) -> None:
        self._dl_busy = False
        self._task_end(msg)
        if ok:
            self.log(f"[完成] {msg}", "ok")
            self.status.setText(msg)
            name = os.path.basename(str((info or {}).get("path") or "")) or ""
            if name:
                self.cfg.set("bedrock_instance", name)
            self.scan()
        else:
            self.log(f"[失败] {msg}", "err")
            self.status.setText(msg)

    def _kind_changed(self, idx: int) -> None:
        self.kind = self.kind_combo.itemData(idx) or "mod"
        self.search(0)

    def _dl_tick_start(self) -> None:
        """搜索期间每秒刷一次提示：让「搜索中…」带上秒数，免得看着像卡死。"""
        if getattr(self, "_dl_timer", None) is None:
            self._dl_timer = QTimer(self)
            self._dl_timer.setInterval(1000)
            self._dl_timer.timeout.connect(self._dl_tick)
        self._dl_timer.start()

    def _dl_tick(self) -> None:
        if not hasattr(self, "_dl_t0"):
            return
        sec = int(time.time() - self._dl_t0)
        src = getattr(self, "_dl_src", "modrinth")
        base = ("Modrinth 有时会卡，20 秒还没结果就点「搜索」重来"
                if src != "curseforge" else "")
        self.dl_hint.setText(f"搜索中… {sec}s（第 {int(self._dl_page) + 1} 页）"
                             + (f" · {base}" if base else ""))

    def _dl_tick_stop(self) -> None:
        if getattr(self, "_dl_timer", None) is not None:
            self._dl_timer.stop()

    def search(self, page: int = 0) -> None:
        if not hasattr(self, "dl_hint"):
            return
        page = max(0, int(page or 0))
        q = self.search_in.currentText().strip()
        kind = self.kind
        src = getattr(self, "_dl_src", "modrinth")
        plat = getattr(self, "_dl_plat", "java")
        self._dl_page = page
        self._dl_q = q
        # 开屏已经预取过这个栏目：直接铺缓存，别再去等网络
        if page == 0 and not q:
            hit = (getattr(self, "_pre", None) or {}).get(self._pre_key(plat, src, kind))
            if hit and hit.get("hits"):
                self._dl_seq = int(getattr(self, "_dl_seq", 0)) + 1   # 作废在飞的旧请求
                self._dl_page, self._dl_q = 0, ""
                self._dl_err = hit.get("err") or ""
                self._dl_total = int(hit.get("total") or len(hit["hits"]))
                self._fill_download(hit["hits"], kind)
                self.dl_hint.setText(f"{len(hit['hits'])} 个结果 · 开屏已预取，"
                                     "点「全部版本」看适配"
                                     + ("　（地图只有 CurseForge 收录）"
                                        if plat == "java" and kind == "world" else ""))
                return
        self._dl_seq = int(getattr(self, "_dl_seq", 0)) + 1
        seq = self._dl_seq
        cf = src == "curseforge" or (plat == "java" and kind == "world")
        self.hits = []
        self._dl_clear(f"正在取第 {page + 1} 页…")
        self.dl_hint.setText(f"搜索中…（第 {page + 1} 页）")
        if hasattr(self, "dl_pinfo"):
            self.dl_pinfo.setText("第 1 页")
            self.dl_prev.setEnabled(False)
            self.dl_next.setEnabled(False)
        self.btn_search.setEnabled(False)
        self._dl_t0 = time.time()
        self._dl_tick_start()

        def work() -> None:
            err = ""
            try:
                if cf:
                    hits, total = self._cf_client().search(
                        plat, kind, q, offset=page * DL_PAGE, limit=DL_PAGE)
                    hits = [self._cf_to_hit(h, kind) for h in hits]
                else:
                    # 超时压到 10 秒、只重试一次：Modrinth 抽风时别让人对着「搜索中」干等两分钟
                    hits, total = catalog.search(kind, q, offset=page * DL_PAGE,
                                                 limit=DL_PAGE, timeout=10, retries=1)
            except Exception as e:  # noqa: BLE001
                hits, total, err = [], 0, f"{type(e).__name__}: {e}"
                self.log(f"[搜索] {err}", "err")
            if seq != self._dl_seq:      # 切了来源/平台，这个结果已经过期
                return
            self._dl_err = err
            self._dl_total = int(total or 0)
            self.bus.hits.emit(hits, kind)
            self.log(f"[搜索] {src}/{plat} {kind} {q or '（热门）'} 第{page + 1}页 → "
                     f"{len(hits)}/{total}", "dim")

        threading.Thread(target=work, daemon=True).start()

    @staticmethod
    def _cf_to_hit(h: dict, kind: str) -> dict:
        out = dict(h)
        out["icon_url"] = h.get("icon") or ""
        out["source"] = "curseforge"
        out["_kind"] = kind
        return out

    def _dl_kinds(self) -> list:
        if self._dl_plat == "bedrock":
            return [("addon", "附加包"), ("rpack", "材质包"), ("skin", "皮肤包"),
                    ("world", "地图")]
        return list(KINDS)

    def _dl_scope_changed(self, initial: bool = False) -> None:
        """来源 / 平台变了：重建类型下拉并重搜。"""
        plat = self.plat_box.currentData() or "java"
        src = self.src_box.currentData() or "modrinth"
        if plat == "bedrock":
            src = "curseforge"           # 基岩内容只有 CurseForge 有
            idx = self.src_box.findData("curseforge")
            if idx >= 0 and self.src_box.currentIndex() != idx:
                self.src_box.blockSignals(True)
                self.src_box.setCurrentIndex(idx)
                self.src_box.blockSignals(False)
        self._dl_src, self._dl_plat = src, plat
        if plat == "java":
            self._dl_src_java = src      # 等一下切到基岩再切回来，还要用它
        kinds = self._dl_kinds()
        self.kind_combo.blockSignals(True)
        self.kind_combo.clear()
        for k, name in kinds:
            self.kind_combo.addItem(name, k)
        self.kind_combo.blockSignals(False)
        self.kind = kinds[0][0] if kinds else "mod"
        self.kind_combo.blockSignals(True)
        self.kind_combo.setCurrentIndex(0)
        self.kind_combo.blockSignals(False)
        try:
            self.cfg.set("dl_src", src)
        except Exception:  # noqa: BLE001
            pass
        if initial:
            return
        self.search(0)

    def _cf_client(self):
        from core import curseforge as cfmod
        base = str(self.cfg.get("curseforge_base") or "").strip() or cfmod.MIRROR
        key = str(self.cfg.get("curseforge_key") or "").strip()
        cli = getattr(self, "_cf", None)
        if cli is None:
            cli = cfmod.CFClient(api_key=key, base=base,
                                 log=lambda m: self.log(m, "dim"))
            self._cf = cli
        else:
            cli.api_key = key
            cli.base = base.rstrip("/")
        return cli

    def dl_page(self, delta: int) -> None:
        """内容列表翻页。delta 为 +1/-1。"""
        cur = int(getattr(self, "_dl_page", 0) or 0)
        total = int(getattr(self, "_dl_total", 0) or 0)
        nxt = cur + int(delta)
        if nxt < 0:
            return
        if delta > 0 and total and nxt * DL_PAGE >= total:
            self.status.setText("已经是最后一页了")
            return
        self.search(nxt)

    def _dl_clear(self, hint: str = "") -> None:
        """立刻清空结果列表：切来源/平台/类型时先给个反馈，别让旧列表赖着不动。"""
        for i in reversed(range(self.dl_list.count())):
            item = self.dl_list.takeAt(i)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)   # 只 deleteLater 的话旧卡片会残留画面，叠在新内容上
                w.deleteLater()
        self.dl_card.setMinimumHeight(0)
        if hint:
            self.dl_list.addWidget(self.lab(hint, "faint", 9))
        self.dl_list.addStretch(1)

    def _fill_download(self, hits, kind) -> None:
        self._dl_tick_stop()
        self.btn_search.setEnabled(True)
        self.hits = hits or []
        self.dl_card.setMinimumHeight(0)
        for i in reversed(range(self.dl_list.count())):
            item = self.dl_list.takeAt(i)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)   # 只 deleteLater 的话旧卡片会残留画面，叠在新内容上
                w.deleteLater()
        page = int(getattr(self, "_dl_page", 0) or 0)
        total = int(getattr(self, "_dl_total", 0) or 0)
        pages = max(1, -(-total // DL_PAGE)) if total else page + 1
        if hasattr(self, "dl_pinfo"):
            self.dl_pinfo.setText(f"第 {page + 1}/{pages} 页 · 共 {total} 个" if total
                                  else f"第 {page + 1} 页")
            self.dl_prev.setEnabled(page > 0)
            self.dl_next.setEnabled(page + 1 < pages)
        err = getattr(self, "_dl_err", "") or ""
        if self.hits:
            self.dl_hint.setText(f"第 {page + 1} 页，{len(self.hits)} 个结果 · "
                                 "点「全部版本」看适配哪些版本")
        elif err:
            self.dl_hint.setText(f"没取到列表（点「搜索」重来）：{err[:90]}")
        else:
            self.dl_hint.setText("没搜到，换个词或者切「热门」试试")
        for it in self.hits:
            self.dl_list.addWidget(self._download_row(it))
        self.dl_list.addStretch(1)
        self.dl_card.setMinimumHeight(
            max(self.dl_list.sizeHint().height(), 63))
        self._auto_text()

    def _download_row(self, it: dict) -> Card:
        row = Card(self, tier="inner", parent=self.dl_card)
        h = QHBoxLayout(row)
        h.setContentsMargins(10, 8, 10, 8)
        h.setSpacing(10)
        icon = QLabel()
        icon.setFixedSize(46, 46)
        icon.setStyleSheet("background: transparent; border: none;")
        h.addWidget(icon)
        url = it.get("icon_url") or ""
        if url:
            self._icons.setdefault(url, []).append(icon)
            self._load_icon(url)
        v = QVBoxLayout()
        v.setSpacing(2)
        title = self.lab(it.get("title") or "未命名", "text", 11, bold=True)
        v.addWidget(title)
        desc = self.lab((it.get("description") or "").strip(), "dim", 9)
        desc.setWordWrap(True)
        desc.setMaximumHeight(38)
        v.addWidget(desc)
        meta = self.lab(self._hit_meta(it), "faint", 9)
        v.addWidget(meta)
        h.addLayout(v, 1)
        pid = it.get("project_id") or it.get("slug") or ""
        vb = QVBoxLayout()
        vb.setSpacing(4)
        allb = Btn(self, "全部版本", "soft", parent=row)
        allb.clicked.connect(lambda _=False, p=pid, t=it.get("title") or "",
                             g=it.get("versions") or [], s=it.get("source") or "modrinth":
                             self.open_versions(p, t, g, s))
        vb.addWidget(allb)
        one = Btn(self, "装最新", "soft", parent=row)
        one.clicked.connect(lambda _=False, h=it: self.install_latest(h))
        vb.addWidget(one)
        h.addLayout(vb)
        # 高度钉死成内容高度：滚动区里 20 多条时否则会被一起压成细条
        row.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        row.setMinimumHeight(row.sizeHint().height())
        return row

    def _hit_meta(self, it: dict) -> str:
        dl = int(it.get("downloads") or 0)
        vers = it.get("versions") or []
        tail = f" · {len(vers)} 个版本" if vers else ""
        return f"↓ {catalog.human_size(dl) if dl else '—'}{tail}"

    def _load_icon(self, url: str) -> None:
        root = self.cfg.get("mc_root") or self.mc_dir()

        def work() -> None:
            try:
                hit = thumbs.cached(root, url) or thumbs.ensure(root, url)
            except Exception:  # noqa: BLE001
                return
            self.bus.icon.emit(hit, url)

        threading.Thread(target=work, daemon=True).start()

    def _on_icon(self, path: str, url: str) -> None:
        pm = QPixmap(path)
        if pm.isNull():
            return
        pm = pm.scaled(46, 46, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        for lb in self._icons.get(url, []):
            try:
                lb.setPixmap(pm)
            except RuntimeError:
                pass

    def open_versions(self, project: str, title: str, games=None,
                      source: str = "modrinth") -> None:
        if not project:
            self.status.setText("这个结果没有项目 id")
            return
        self.dlg = VersionDialog(self, project, title, self.kind, games=games,
                                 source=source)
        self.dlg.show_centered()

    def _on_versions(self, rows, project: str) -> None:
        if self.dlg is None or self.dlg.project != project:
            return
        self.dlg.fill(rows)
        self.dlg = self.dlg

    # ---------------------------------------------------------------- 安装
    def download_version(self, row: dict, kind: str) -> None:
        url = row.get("url") or ""
        if not url:
            self.status.setText("这个版本没有可下载的文件")
            return
        name = row.get("filename") or (row.get("label") or "file")
        src = row.get("source") or "modrinth"
        self.status.setText(f"正在下载 {name}…")

        def work() -> None:
            tmp = tempfile.mkdtemp(prefix="ml_qt_")
            dest = os.path.join(tmp, name)
            try:
                if src == "curseforge":
                    self._cf_client().fetch(url, dest)
                else:
                    catalog.download(url, dest, cb=None)
                self._install(dest, kind)
            except Exception as e:  # noqa: BLE001
                self.log(f"[下载失败] {e}", "err")
                return

        threading.Thread(target=work, daemon=True).start()

    def install_latest(self, target) -> None:
        hit = target if isinstance(target, dict) else {"project_id": str(target)}
        kind = hit.get("_kind") or self.kind
        src = hit.get("source") or "modrinth"
        plat = getattr(self, "_dl_plat", "java")
        pid = hit.get("project_id") or hit.get("slug") or ""
        if not pid:
            self.status.setText("这个结果没有项目 id")
            return
        self.status.setText("正在取最新文件…")

        def work() -> None:
            try:
                tmp = tempfile.mkdtemp(prefix="ml_qt_")
                if src == "curseforge":
                    f = self._cf_client().best_file(pid, platform=plat) or {}
                    url = f.get("url") or ""
                    name = f.get("filename") or "file"
                    if not url:
                        raise RuntimeError("没有下载地址")
                    dest = os.path.join(tmp, name)
                    self._cf_client().fetch(url, dest)
                else:
                    ver = catalog.best_version(pid)
                    if not ver:
                        raise RuntimeError("没有可用版本")
                    f = ver.get("file") or ver
                    url = f.get("url") or ""
                    name = f.get("filename") or "file"
                    if not url:
                        raise RuntimeError("没有下载地址")
                    dest = os.path.join(tmp, name)
                    catalog.download(url, dest)
                self._install(dest, kind)
            except Exception as e:  # noqa: BLE001
                self.log(f"[安装失败] {e}", "err")

        threading.Thread(target=work, daemon=True).start()

    def _install(self, path: str, kind: str) -> None:
        """装到当前实例的目录（实例开了隔离就进隔离目录，跟内容页看到的一致）。"""

        if kind in ("addon", "rpack", "skin") or getattr(self, "_dl_plat", "java") == "bedrock":
            self._install_bedrock(path, kind)
            return

        mc = self.mc_dir()
        vid = self.current_vid()
        try:
            if vid:
                folders = instances.content_folders(mc, self.cfg, vid)
            else:
                folders = {"mods": os.path.join(mc, "mods"),
                           "resourcepacks": os.path.join(mc, "resourcepacks"),
                           "shaderpacks": os.path.join(mc, "shaderpacks"),
                           "saves": os.path.join(mc, "saves"), "root": mc}
            if kind == "mod":
                dest = catalog.install_mod(path, folders["root"])
            elif kind in ("resourcepack", "shader"):
                key = "shaderpacks" if kind == "shader" else "resourcepacks"
                os.makedirs(folders[key], exist_ok=True)
                dest = os.path.join(folders[key], os.path.basename(path))
                shutil.copy2(path, dest)
            elif kind == "modpack":
                dest = catalog.install_mrpack(path, folders["root"]) or "整合包已展开"
            else:
                res = catalog.install_world(path, folders["root"])
                dest = res.get("name") or "地图"
            self.log(f"[装好] {os.path.basename(str(dest))} → {folders['root']}", "ok")
            self.status.setText(f"已装好：{os.path.basename(str(dest))}")
        except Exception as e:  # noqa: BLE001
            self.log(f"[装失败] {e}", "err")
            self.status.setText(f"装失败：{e}")

    def _install_bedrock(self, path: str, kind: str) -> None:
        """基岩附加包 / 材质 / 皮肤 / 地图：解成目录放进实例的 com.mojang。"""
        inst = self.bed_inst_dir()
        if not inst:
            self.status.setText("先装一个基岩版实例（下载页 → 游戏，切到基岩版），再往实例里放包")
            return
        try:
            comj = self._bed_comj_of(inst)
        except Exception as e:  # noqa: BLE001
            self.status.setText(f"读不到实例的 com.mojang：{e}")
            return
        if not comj:
            self.status.setText("找不到这个基岩实例的 com.mojang 目录")
            return
        sub = {"addon": "behavior_packs", "rpack": "resource_packs",
               "skin": "skin_packs", "world": "minecraftWorlds"}.get(kind, "imports")
        dest_dir = os.path.join(comj, sub)
        os.makedirs(dest_dir, exist_ok=True)
        name = os.path.splitext(os.path.basename(path))[0] or "pack"
        out = os.path.join(dest_dir, name)
        try:
            if zipfile.is_zipfile(path):
                os.makedirs(out, exist_ok=True)
                with zipfile.ZipFile(path) as zf:
                    zf.extractall(out)
                gamedata.normalize_pack_dir(out)      # manifest 在一层子目录里的包，提上来
                dest = out
            else:
                dest = os.path.join(dest_dir, os.path.basename(path))
                shutil.copy2(path, dest)
        except Exception as e:  # noqa: BLE001
            self.log(f"[装失败] {e}", "err")
            self.status.setText(f"装失败：{e}")
            return
        self.log(f"[装好] {os.path.basename(str(dest))} → {sub}", "ok")
        self.status.setText(f"已装好：{os.path.basename(str(dest))}（进游戏「设置 → 存储」里启用）")
        if hasattr(self, "content_stack"):
            self._refresh_content_all()

    # ------------------------------------------------ 开屏预取（下载页全栏目）
    def _pre_root(self) -> str:
        return self.cfg.get("mc_root") or self.mc_dir()

    def load_hot(self) -> None:
        """开屏：先把上次缓存的热门铺出来（有多少用多少），再后台全量刷新。"""
        root = self._pre_root()
        cache = hotcache.load(root)
        self._pre = {k: {"hits": v["hits"], "total": v["total"], "ts": v["ts"], "err": ""}
                     for k, v in cache.items()}
        if self._pre:
            self.log(f"[预取] 读上次缓存：{len(self._pre)} 个栏目", "dim")
        self._prefetch_start()

    def _pre_key(self, plat: str, src: str, kind: str) -> str:
        return hotcache.key_of(plat, src, kind)

    def _prefetch_start(self) -> None:
        """开屏就把下载页所有栏目搜一遍：模组内容 5+4、Java 原版、基岩原版。"""
        if getattr(self, "_pre_go", False):
            return
        self._pre_go = True
        self.log("[预取] 开屏先搜一遍下载页所有栏目（后台，不挡界面）", "dim")
        try:
            if not self._jv_rows:
                self._dl_java_versions()
            if not self._gd_rows:
                self._dl_gdk_versions()
        except Exception as e:  # noqa: BLE001
            self.log(f"[预取] 版本清单失败：{e}", "err")

        jobs = ([("java", "modrinth", k) for k, _n in KINDS]
                + [("bedrock", "curseforge", k) for k in ("addon", "rpack", "skin", "world")])
        try:
            self._cf_client()                 # 先在主线程建好，免得几个线程各建一个
        except Exception:  # noqa: BLE001
            pass

        def pool() -> None:
            from concurrent.futures import ThreadPoolExecutor

            def one(job) -> None:
                idx, (plat, src, kind) = job
                time.sleep(idx * 0.2)          # 错开一点，别同时把接口打爆
                err = ""
                hits: list = []
                total = 0
                try:
                    # 地图（Java）Modrinth 根本不收录，直接走 CurseForge
                    if src == "curseforge" or (plat == "java" and kind == "world"):
                        hits, total = self._cf_client().search(
                            plat, kind, "", offset=0, limit=DL_PAGE)
                        hits = [self._cf_to_hit(h, kind) for h in hits]
                    else:
                        hits, total = catalog.search(kind, "", offset=0, limit=DL_PAGE,
                                                     timeout=10, retries=1)
                except Exception as e:  # noqa: BLE001
                    err = f"{type(e).__name__}: {e}"
                self.bus.preHits.emit({"plat": plat, "src": src, "kind": kind,
                                       "hits": hits, "total": total}, err)

            # Modrinth 的 5 个栏目可以并行；CurseForge 共用一个客户端，串着跑更稳
            fast = [j for j in jobs
                    if not (j[1] == "curseforge" or (j[0] == "java" and j[2] == "world"))]
            slow = [j for j in jobs if j not in fast]
            with ThreadPoolExecutor(max_workers=4) as ex:
                list(ex.map(one, list(enumerate(fast))))
            for i, job in enumerate(slow):
                one((i, job))
            self.bus.preHits.emit({"done": True}, "")

        threading.Thread(target=pool, daemon=True).start()

    def _pre_save(self) -> None:
        if getattr(self, "_pre_dead", False):   # 窗口已经关了，别再往里写
            return
        if not getattr(self, "_pre", None):
            return
        items = {k: {"hits": v.get("hits") or [],
                     "total": int(v.get("total") or 0),
                     "ts": float(v.get("ts") or 0)}
                 for k, v in self._pre.items() if v.get("hits")}
        hotcache.save(self._pre_root(), items)

    def _pre_current(self, plat: str, src: str, kind: str) -> bool:
        """用户此刻正好停在（平台/来源/类型）这一栏、且没输关键词。"""
        if not hasattr(self, "search_in") or not hasattr(self, "dl_stack"):
            return False
        if self.dl_stack.currentIndex() != 0:
            return False
        if (self.search_in.currentText() or "").strip():
            return False
        return (getattr(self, "_dl_plat", "") == plat
                and getattr(self, "_dl_src", "") == src
                and getattr(self, "kind", "") == kind)

    def _on_pre_hits(self, payload, err: str) -> None:
        if not payload or getattr(self, "_pre_dead", False):
            return
        if payload.get("done"):
            self._pre_save()
            self.log("[预取] 下载页栏目全部就绪", "ok")
            return
        plat, src, kind = payload["plat"], payload["src"], payload["kind"]
        self._pre[self._pre_key(plat, src, kind)] = {
            "hits": payload.get("hits") or [],
            "total": int(payload.get("total") or 0),
            "ts": time.time(),
            "err": err or "",
        }
        self._pre_save()
        if self._pre_current(plat, src, kind):
            self.search(0)                    # 命中的话不会再走网络
        elif err:
            self.log(f"[预取] {plat}/{kind} 失败：{err}", "dim")

    # ---------------------------------------------------------------- 账号页
    def _page_account(self) -> QWidget:
        sa, lay = self._page()
        head = QHBoxLayout()
        htxt = QVBoxLayout()
        htxt.setSpacing(0)
        htxt.addWidget(self.lab("账号", "text", 15, True))
        htxt.addWidget(self.lab("正版（微软）· 外置（authlib）· 离线", "faint", 9))
        head.addLayout(htxt)
        head.addStretch(1)
        lay.addLayout(head)

        card = self._sect(lay, "已有账号", "点一行右侧的「设为当前」就会用它启动")
        self.acc_list = QVBoxLayout()
        self.acc_list.setSpacing(6)
        card.body.addLayout(self.acc_list)
        self.acc_hint = self.lab("", "faint", 8)
        card.body.addWidget(self.acc_hint)

        addcard = self._sect(lay, "添加账号", "")
        arow = QHBoxLayout()
        arow.setSpacing(6)
        b_off = Btn(self, "离线账号", "soft", parent=addcard)
        b_off.clicked.connect(self._add_offline)
        b_ext = Btn(self, "外置登录", "soft", parent=addcard)
        b_ext.clicked.connect(self._add_authlib)
        b_ms = Btn(self, "微软正版", "soft", parent=addcard)
        b_ms.clicked.connect(self._add_msa)
        for b in (b_off, b_ext, b_ms):
            arow.addWidget(b)
        arow.addStretch(1)
        addcard.body.addLayout(arow)
        for text in ("离线：只按名字算 UUID，不联网，进不了正版服",
                     "外置：填 authlib 地址 + 邮箱密码，皮肤站那种",
                     "微软：弹出设备码，去 microsoft.com/link 输入即可"):
            addcard.body.addWidget(self.lab("· " + text, "faint", 8))
        lay.addStretch(1)
        return sa

    def _fill_account_rows(self) -> None:
        for i in reversed(range(self.acc_list.count())):
            item = self.acc_list.takeAt(i)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)   # 只 deleteLater 的话旧卡片会残留画面，叠在新内容上
                w.deleteLater()
        recs = list(self.cfg.get("accounts") or [])
        cur = self.cfg.get("current_account") or ""
        if not recs:
            self.acc_list.addWidget(self.lab("还没有账号。下面随便加一个离线账号就能启动。", "faint", 9))
        for r in recs:
            rowc = Card(self, tier="inner", parent=self.acc_list.parentWidget())
            h = QHBoxLayout(rowc)
            h.setContentsMargins(10, 7, 10, 7)
            kind = {"offline": "离线", "authlib": "外置", "msa": "正版"}.get(str(r.get("type")), "账号")
            name = r.get("name") or r.get("username") or "玩家"
            h.addWidget(self.lab(name, "text", 10, True))
            h.addWidget(self.lab(kind, "faint", 8))
            if r.get("api"):
                h.addWidget(self.lab(r.get("api") or "", "faint", 7))
            h.addStretch(1)
            if name == cur:
                h.addWidget(self.lab("当前", "accent", 8))
            else:
                use = Btn(self, "设为当前", "ghost", parent=rowc)
                use.clicked.connect(lambda _=False, n=name: self._use_account(n))
                h.addWidget(use)
            dele = Btn(self, "删除", "ghost", parent=rowc)
            dele.clicked.connect(lambda _=False, n=name: self._del_account(n))
            h.addWidget(dele)
            self.acc_list.addWidget(rowc)
        self.acc_list.addStretch(1)
        if hasattr(self, "acc_hint"):
            self.acc_hint.setText(f"共 {len(recs)} 个账号" if recs else "")
        self._auto_text()

    def _use_account(self, name: str) -> None:
        self.cfg.set("current_account", name)
        self._fill_accounts()
        self._fill_account_rows()
        self.status.setText(f"当前账号：{name}")

    def _del_account(self, name: str) -> None:
        recs = [r for r in (self.cfg.get("accounts") or [])
                if (r.get("name") or r.get("username")) != name]
        self.cfg.set("accounts", recs)
        if (self.cfg.get("current_account") or "") == name:
            self.cfg.set("current_account", recs[0].get("name") if recs else "")
        self._fill_accounts()
        self._fill_account_rows()
        self.status.setText(f"已删除账号 {name}")

    def _add_authlib(self) -> None:
        api, ok = QInputDialog.getText(self, "外置登录", "authlib 地址，例如 https://skin.example.com/api/yggdrasil")
        if not ok or not api.strip():
            return
        user, ok2 = QInputDialog.getText(self, "外置登录", "邮箱 / 用户名")
        if not ok2 or not user.strip():
            return
        pwd, ok3 = QInputDialog.getText(self, "外置登录", "密码", QLineEdit.Password)
        if not ok3 or not pwd:
            return
        self.status.setText("正在登录外置账号…")

        def work() -> None:
            try:
                rec = accounts.authlib_login(api.strip(), user.strip(), pwd)
                self.bus.account.emit(rec, "")
            except Exception as e:  # noqa: BLE001
                self.bus.account.emit({}, str(e))

        threading.Thread(target=work, daemon=True).start()

    def _add_msa(self) -> None:
        self.status.setText("正在申请微软设备码…")

        def work() -> None:
            try:
                client, dev = accounts.msa_device_code_any()
                self.bus.device.emit(dev.get("user_code") or "", dev.get("verification_uri")
                                     or "https://microsoft.com/link")
                resp = accounts.msa_poll(client, dev.get("device_code") or "",
                                         interval=int(dev.get("interval") or 5),
                                         expires_in=int(dev.get("expires_in") or 900),
                                         log=lambda m: self.log(f"[微软] {m}", "dim"))
                rec = accounts.msa_full_login(resp, client, log=lambda m: self.log(f"[微软] {m}", "dim"))
                self.bus.account.emit(rec, "")
            except Exception as e:  # noqa: BLE001
                self.bus.account.emit({}, str(e))

        threading.Thread(target=work, daemon=True).start()

    def _on_device(self, code: str, url: str) -> None:
        self.acc_hint.setText(f"去 {url} 输入代码 {code}，登录完这里会自动加进来")
        self.status.setText(f"等待微软登录：{code}")

    def _on_account(self, rec: dict, err: str) -> None:
        if not rec:
            self.status.setText(f"登录失败：{err}")
            self.log(f"[账号] 登录失败：{err}", "err")
            return
        recs = list(self.cfg.get("accounts") or [])
        name = rec.get("name") or rec.get("username") or "玩家"
        recs = [r for r in recs if (r.get("name") or r.get("username")) != name] + [rec]
        self.cfg.set("accounts", recs)
        self.cfg.set("current_account", name)
        self._fill_accounts()
        self._fill_account_rows()
        self.status.setText(f"已添加账号 {name}")
        self.log(f"[账号] 已添加 {name}（{rec.get('type')}）", "ok")

    # ---------------------------------------------------------------- 设置页
    def _page_settings(self) -> QWidget:
        sa, lay = self._page()
        self._title(lay, "设置", "外观 · 启动 · 下载 · 路径 · 高级 · 关于")

        tabs = QHBoxLayout()
        tabs.setSpacing(4)
        self.set_tabs: list = []
        for i, name in enumerate(("外观", "启动", "下载", "路径", "高级", "关于")):
            b = Btn(self, name, "soft")
            b.setFixedHeight(30)
            b.setMinimumWidth(64)
            b.clicked.connect(lambda _=False, k=i: self.set_tab(k))
            tabs.addWidget(b)
            self.set_tabs.append(b)
        tabs.addStretch(1)
        lay.addLayout(tabs)

        self.set_stack = SmoothStack(self, scale=0.82, slide=12)
        self.set_stack.setStyleSheet("QStackedWidget { background: transparent; }")
        for page in (self._tab_look(), self._tab_launch(), self._tab_download(),
                     self._tab_paths(), self._tab_advanced(), self._tab_about()):
            self.set_stack.addWidget(page)
        lay.addWidget(self.set_stack, 1)
        self.set_tab(0)
        return sa

    def set_tab(self, idx: int) -> None:
        if not hasattr(self, "set_stack"):
            return
        self.set_stack.setCurrentIndex(idx)
        for i, b in enumerate(getattr(self, "set_tabs", [])):
            b.style_kind = "accent" if i == idx else "soft"
            b.setMinimumHeight(30)
            b.restyle()

    def _tab_host(self) -> tuple:
        host = QWidget()
        host.setStyleSheet("background: transparent;")
        v = QVBoxLayout(host)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        return host, v

    def _chk(self, lay, text: str, key: str, default: bool = False) -> QCheckBox:
        cb = QCheckBox(text)
        cb.setChecked(bool(self.cfg.get(key)) if self.cfg.get(key) is not None else default)
        cb.stateChanged.connect(lambda v, k=key: self.cfg.set(k, bool(v)))
        lay.addWidget(cb)
        return cb

    # ---- 外观
    def _tab_look(self) -> QWidget:
        host, v = self._tab_host()

        dark = Card(self, tier="card")
        dh = QHBoxLayout(dark)
        dh.setContentsMargins(14, 10, 14, 10)
        dh.addWidget(self.lab("明暗", "text", 10), 1)
        self.btn_light = Btn(self, "浅色", "soft")
        self.btn_dark = Btn(self, "深色", "soft")
        self.btn_light.clicked.connect(lambda: self.set_mode("light"))
        self.btn_dark.clicked.connect(lambda: self.set_mode("dark"))
        dh.addWidget(self.btn_light)
        dh.addWidget(self.btn_dark)
        v.addWidget(dark)

        bg = self._sect(v, "背景图片", "选一张图，页面四周会透出来；纯色底就点清除")
        bh = QHBoxLayout()
        self.bg_lab = self.lab(self._bg_text(), "dim", 9)
        bh.addWidget(self.bg_lab, 1)
        pick = Btn(self, "选择图片", "soft", parent=bg)
        pick.clicked.connect(self._pick_bg)
        clear = Btn(self, "清除", "ghost", parent=bg)
        clear.clicked.connect(lambda: self.set_bg(""))
        bh.addWidget(pick)
        bh.addWidget(clear)
        bg.body.addLayout(bh)

        dh2 = QHBoxLayout()
        dh2.addWidget(self.lab("暗化", "dim", 9), 1)
        self.dim_lab = self.lab(f"{self.bg_dim()}%", "dim", 9)
        dh2.addWidget(self.dim_lab)
        bg.body.addLayout(dh2)
        self.dim = QSlider(Qt.Horizontal)
        self.dim.setRange(0, 90)
        self.dim.setValue(self.bg_dim())
        self.dim.valueChanged.connect(self._dim_changed)
        bg.body.addWidget(self.dim)
        note = self.lab("0% 就是壁纸原样，90% 几乎全黑；文字会跟着底下的亮度换深浅。", "faint", 8)
        note.setWordWrap(True)
        bg.body.addWidget(note)

        gl = self._sect(v, "页面玻璃", "关掉就退回实心主题色；半透明可调百分比")
        gh = QHBoxLayout()
        self.g_off = Btn(self, "关闭", "soft", parent=gl)
        self.g_semi = Btn(self, "半透明", "soft", parent=gl)
        self.g_full = Btn(self, "全透明", "soft", parent=gl)
        for b, key in ((self.g_off, "off"), (self.g_semi, "semi"), (self.g_full, "full")):
            b.clicked.connect(lambda _=False, k=key: self.set_glass_mode(k))
            gh.addWidget(b)
        gh.addStretch(1)
        gl.body.addLayout(gh)
        self.alpha_lab = self.lab(self._alpha_text(), "dim", 9)
        gl.body.addWidget(self.alpha_lab)
        self.asl = QSlider(Qt.Horizontal)
        self.asl.setRange(10, 90)
        self.asl.setValue(int(self.cfg.get("glass_alpha") or 45))
        self.asl.valueChanged.connect(self._alpha_changed)
        gl.body.addWidget(self.asl)

        rd = self._sect(v, "圆角", "0 = 直角，所有面板一起变")
        self.radius_lab = self.lab(f"{self.radius} px", "dim", 9)
        rd.body.addWidget(self.radius_lab)
        self.rsl = QSlider(Qt.Horizontal)
        self.rsl.setRange(0, 26)
        self.rsl.setValue(self.radius)
        self.rsl.valueChanged.connect(self._radius_changed)
        rd.body.addWidget(self.rsl)

        # 换页不再硬切：新页淡入 + 轻微横移。嫌慢或机器卡就在这里调。
        an = self._sect(v, "页面转场", "换页时新页淡入并顺着点击方向滑进来；嫌卡就关闭")
        ah = QHBoxLayout()
        ah.setSpacing(8)
        self.anim_btns: list = []
        for text, ms in (("关闭", 0), ("快", 120), ("标准", 190), ("慢", 280)):
            b = Btn(self, text, "soft", parent=an)
            b.clicked.connect(lambda _=False, m=ms: self.set_anim(m))
            ah.addWidget(b)
            self.anim_btns.append((ms, b))
        ah.addStretch(1)
        an.body.addLayout(ah)
        self.anim_note = self.lab("", "faint", 8)
        self.anim_note.setWordWrap(True)
        an.body.addWidget(self.anim_note)
        self._mark_anim()

        th = self._sect(v, "主题色", "按钮、滑杆、高亮都用这个色")
        ch = QHBoxLayout()
        ch.setSpacing(8)
        self.accent_btns: list = []
        for col in ("#f0902e", "#e2603c", "#f2c14e", "#37a86b",
                    "#3f8ae0", "#8a63d2", "#d24a84", "#5a6470"):
            b = Btn(self, "", "soft")
            b.setFixedSize(32, 26)
            b.clicked.connect(lambda _=False, c=col: self.set_accent(c))
            ch.addWidget(b)
            if b in self.btns:
                self.btns.remove(b)          # 别让 apply_all 把它刷成灰底
            self.accent_btns.append((col, b))
        ch.addStretch(1)
        th.body.addLayout(ch)

        # 十六进制：色块不够用就自己填编号（#f0902e / f0902e / #f90 都认）
        hx = QHBoxLayout()
        hx.setSpacing(6)
        hx.addWidget(self.lab("十六进制", "dim", 9))
        self.accent_hex = QLineEdit()
        self.accent_hex.setPlaceholderText("#RRGGBB，例如 #f0902e")
        self.accent_hex.setMaxLength(9)
        self.accent_hex.setFixedHeight(28)
        self.accent_hex.returnPressed.connect(self._apply_hex_accent)
        hx.addWidget(self.accent_hex, 1)
        self.accent_preview = QLabel("")
        self.accent_preview.setFixedSize(34, 26)
        hx.addWidget(self.accent_preview)
        hb = Btn(self, "应用", "soft")
        hb.clicked.connect(self._apply_hex_accent)
        hx.addWidget(hb)
        th.body.addLayout(hx)
        self.accent_hex_note = self.lab("支持 #RRGGBB、#RGB 简写，也可以不写 #；0x 前缀也认",
                                        "faint", 8)
        th.body.addWidget(self.accent_hex_note)
        cur = str(self.cfg.get("accent") or "")
        if cur:
            self.accent_hex.setText(cur)
            self._paint_hex_preview(cur)
        v.addStretch(1)
        self._paint_swatches()
        return host

    @staticmethod
    def _norm_hex(text: str) -> str:
        """把玩家填的编号规范成 #rrggbb；认不出返回空串（不瞎改主题）。"""
        s = (text or "").strip().lower()
        for pre in ("#", "0x"):
            if s.startswith(pre):
                s = s[len(pre):]
        if len(s) == 3:
            s = "".join(ch * 2 for ch in s)
        if len(s) != 6:
            return ""
        try:
            int(s, 16)
        except ValueError:
            return ""
        return "#" + s

    def _paint_hex_preview(self, color: str) -> None:
        r = max(2, self.radius - 6)
        self.accent_preview.setStyleSheet(
            f"QLabel {{ background: {color}; border: 1px solid {rgba(self.pal['text'], 0.3)};"
            f" border-radius: {r}px; }}")

    def _apply_hex_accent(self) -> None:
        raw = self.accent_hex.text()
        got = self._norm_hex(raw)
        if not got:
            self.accent_hex.setStyleSheet(
                f"QLineEdit {{ border: 1px solid #d64545; border-radius: 6px; padding: 2px 6px; }}")
            self.accent_hex_note.setText("这个编号不对：要 6 位（#f0902e）或 3 位（#f90）")
            self.status.setText("主题色没改：编号不合法")
            return
        self.accent_hex.setStyleSheet("")
        self.accent_hex.setText(got)
        self._paint_hex_preview(got)
        self.accent_hex_note.setText(f"已应用 {got}")
        self.set_accent(got)

    def _paint_swatches(self) -> None:
        cur = str(self.cfg.get("accent") or "").lower()
        r = max(2, self.radius - 6)
        for col, b in getattr(self, "accent_btns", []):
            on = col.lower() == cur
            edge = self.pal["text"] if on else rgba(self.pal["text"], 0.25)
            b.setStyleSheet(
                f"QPushButton {{ background: {col}; border: {2 if on else 1}px solid {edge};"
                f" border-radius: {r}px; }}"
                f"QPushButton:hover {{ border: 2px solid {rgba(self.pal['text'], 0.6)}; }}")

    # ---- 启动
    def _tab_launch(self) -> QWidget:
        host, v = self._tab_host()

        mem = self._sect(v, "默认内存分配", "实例里没单独设时就用这个")
        mh = QHBoxLayout()
        mh.addWidget(self.lab("内存", "dim", 9), 1)
        self.set_mem_lab = self.lab(f"{int(self.cfg.get('memory_mb') or 4096)} MB", "text", 9, True)
        mh.addWidget(self.set_mem_lab)
        mem.body.addLayout(mh)
        self.set_mem = QSlider(Qt.Horizontal)
        self.set_mem.setRange(1024, 16384)
        self.set_mem.setSingleStep(256)
        self.set_mem.setValue(int(self.cfg.get("memory_mb") or 4096))
        self.set_mem.valueChanged.connect(self._set_mem_changed)
        mem.body.addWidget(self.set_mem)

        win = self._sect(v, "默认窗口", "进游戏时的分辨率，实例里可以单独覆盖")
        wh = QHBoxLayout()
        wh.addWidget(self.lab("宽 × 高", "dim", 9))
        wh.addStretch(1)
        self.set_w = QSpinBox()
        self.set_h = QSpinBox()
        for sp, key, dv in ((self.set_w, "window_width", 1024), (self.set_h, "window_height", 640)):
            sp.setRange(320, 3840)
            sp.setValue(int(self.cfg.get(key) or dv))
            sp.setButtonSymbols(QSpinBox.NoButtons)
            sp.setFixedWidth(72)
            sp.setFixedHeight(28)
            sp.valueChanged.connect(lambda val, k=key: self.cfg.set(k, int(val)))
        wh.addWidget(self.set_w)
        wh.addWidget(self.lab("×", "faint", 9))
        wh.addWidget(self.set_h)
        win.body.addLayout(wh)
        self.chk_full = self._chk(win.body, "默认全屏启动", "fullscreen", False)

        iso = self._sect(v, "方法 · 版本隔离", "参考 BedrockBoot：每个版本自己的存档/模组/资源包")
        self.chk_iso = self._chk(iso.body, "新建实例默认开启版本隔离", "isolate_default", True)
        self.chk_iso.note = None
        for text in ("开：实例目录里各有 saves / mods / resourcepacks / shaderpacks / config",
                     "关：所有实例共用 .minecraft 根目录下的那一套",
                     "实例页里还能对单个实例单独开关"):
            iso.body.addWidget(self.lab("· " + text, "faint", 8))

        behave = self._sect(v, "启动行为", "")
        self.chk_hide = self._chk(behave.body, "启动成功后自动收起启动器", "hide_on_launch", False)
        self.chk_kill = self._chk(behave.body, "关闭启动器时结束游戏进程", "kill_on_close", False)
        self.chk_offline = self._chk(behave.body, "基岩版默认离线启动（启动时不弹 Xbox 登录，不改许可状态）",
                                     "bedrock_offline", True)
        v.addStretch(1)
        return host

    # ---- 下载
    def _tab_download(self) -> QWidget:
        host, v = self._tab_host()

        src = self._sect(v, "游戏文件下载源", "只影响 Java 版原版文件；模组市场另算")
        self.src_combo = QComboBox()
        self.src_combo.addItem("BMCLAPI 镜像（国内快）", "bmclapi")
        self.src_combo.addItem("Mojang 官方", "mojang")
        cur = str(self.cfg.get("download_source") or "bmclapi")
        self.src_combo.setCurrentIndex(0 if cur == "bmclapi" else 1)
        self.src_combo.currentIndexChanged.connect(self._source_changed)
        src.body.addWidget(self.src_combo)

        mk = self._sect(v, "模组 / 整合包市场", "搜索走 Modrinth，下载走它给的 CDN")
        self.market_combo = QComboBox()
        self.market_combo.addItem("Modrinth（官方）", "modrinth")
        self.market_combo.addItem("CurseForge（需 API Key，暂只读列表）", "curseforge")
        cur_m = str(self.cfg.get("market_source") or "modrinth")
        self.market_combo.setCurrentIndex(0 if cur_m == "modrinth" else 1)
        self.market_combo.currentIndexChanged.connect(
            lambda i: self.cfg.set("market_source", self.market_combo.itemData(i)))
        mk.body.addWidget(self.market_combo)

        pw = self._sect(v, "并发与缓存", "")
        ph = QHBoxLayout()
        ph.addWidget(self.lab("同时下载线程", "dim", 9), 1)
        self.workers = QSpinBox()
        self.workers.setRange(1, 32)
        self.workers.setValue(int(self.cfg.get("download_workers") or 8))
        self.workers.setButtonSymbols(QSpinBox.NoButtons)
        self.workers.setFixedWidth(64)
        self.workers.setFixedHeight(28)
        self.workers.valueChanged.connect(lambda val: self.cfg.set("download_workers", int(val)))
        ph.addWidget(self.workers)
        pw.body.addLayout(ph)
        self.chk_hot = self._chk(pw.body, "每次进启动器先拉一遍热门列表", "auto_hot", True)
        ch = QHBoxLayout()
        cb1 = Btn(self, "清空缩略图缓存", "soft", parent=pw)
        cb1.clicked.connect(lambda: self._clear_cache("thumbs"))
        cb2 = Btn(self, "清空热门缓存", "soft", parent=pw)
        cb2.clicked.connect(lambda: self._clear_cache("hot"))
        ch.addWidget(cb1)
        ch.addWidget(cb2)
        ch.addStretch(1)
        pw.body.addLayout(ch)
        v.addStretch(1)
        return host

    # ---- 路径
    def _tab_paths(self) -> QWidget:
        host, v = self._tab_host()

        pth = self._sect(v, "路径", "改完立刻按新目录重新扫描")
        jr = QHBoxLayout()
        jr.addWidget(self.lab("Java", "dim", 9))
        self.java_lab = self.lab(self._java_text(), "faint", 8)
        self.java_lab.setWordWrap(True)
        jr.addWidget(self.java_lab, 1)
        jb = Btn(self, "更换 java", "soft", parent=pth)
        jb.clicked.connect(self._pick_java)
        jr.addWidget(jb)
        pth.body.addLayout(jr)

        mr = QHBoxLayout()
        mr.addWidget(self.lab("游戏目录", "dim", 9))
        self.mcdir_lab = self.lab(self.mc_dir(), "faint", 8)
        self.mcdir_lab.setWordWrap(True)
        mr.addWidget(self.mcdir_lab, 1)
        mb = Btn(self, "选择目录", "soft", parent=pth)
        mb.clicked.connect(self._pick_mc_dir)
        mr.addWidget(mb)
        pth.body.addLayout(mr)

        br = QHBoxLayout()
        br.addWidget(self.lab("基岩实例目录", "dim", 9))
        self.broot_lab = self.lab(self.cfg.get("bedrock_root") or "（跟随游戏目录）", "faint", 8)
        self.broot_lab.setWordWrap(True)
        br.addWidget(self.broot_lab, 1)
        bb = Btn(self, "选择目录", "soft", parent=pth)
        bb.clicked.connect(self._pick_bedrock_root)
        br.addWidget(bb)
        pth.body.addLayout(br)

        oh = QHBoxLayout()
        for text, path in (("打开 .minecraft", lambda: self._open_dir(self.mc_dir())),
                           ("打开实例根目录", lambda: self._open_dir(os.path.join(self.mc_dir(), "instances"))),
                           ("打开基岩实例", self._open_bedrock_data)):
            b = Btn(self, text, "ghost")
            b.clicked.connect(lambda _=False, f=path: f())
            oh.addWidget(b)
        oh.addStretch(1)
        pth.body.addLayout(oh)

        v.addStretch(1)
        return host

    # ---- 高级
    def _tab_advanced(self) -> QWidget:
        host, v = self._tab_host()

        adv = self._sect(v, "额外参数", "留空就用默认；一条一行，别带引号")
        self.jvm_in = QLineEdit()
        self.jvm_in.setPlaceholderText("额外 JVM 参数，例如 -XX:+UseG1GC -XX:+AlwaysPreTouch")
        self.jvm_in.setText(self.cfg.get("extra_jvm") or "")
        self.jvm_in.editingFinished.connect(self._save_jvm)
        adv.body.addWidget(self.jvm_in)
        self.game_in = QLineEdit()
        self.game_in.setPlaceholderText("额外游戏参数，例如 -fullscreen")
        self.game_in.setText(self.cfg.get("extra_game") or "")
        self.game_in.editingFinished.connect(self._save_game)
        adv.body.addWidget(self.game_in)

        lg = self._sect(v, "日志", "启动器只记启动器这边的事；游戏输出原样收")
        lh = QHBoxLayout()
        lh.addWidget(self.lab("日志级别", "dim", 9), 1)
        self.log_combo = QComboBox()
        for name, key in (("全部", "info"), ("只记要点", "dim"), ("只记错误", "err")):
            self.log_combo.addItem(name, key)
        cur = str(self.cfg.get("log_level") or "info")
        idx = {"info": 0, "dim": 1, "err": 2}.get(cur, 0)
        self.log_combo.setCurrentIndex(idx)
        self.log_combo.currentIndexChanged.connect(
            lambda i: self.cfg.set("log_level", self.log_combo.itemData(i)))
        lh.addWidget(self.log_combo)
        lg.body.addLayout(lh)

        dz = self._sect(v, "维护", "出问题先导出配置，再重置")
        bh = QHBoxLayout()
        e1 = Btn(self, "导出配置", "soft", parent=dz)
        e1.clicked.connect(self._export_cfg)
        e2 = Btn(self, "重置外观", "soft", parent=dz)
        e2.clicked.connect(self._reset_look)
        e3 = Btn(self, "打开配置文件", "ghost", parent=dz)
        e3.clicked.connect(lambda: self._open_dir(os.path.dirname(self.cfg.path)))
        for b in (e1, e2, e3):
            bh.addWidget(b)
        bh.addStretch(1)
        dz.body.addLayout(bh)
        v.addStretch(1)
        return host

    # ---- 关于
    def _tab_about(self) -> QWidget:
        host, v = self._tab_host()
        ab = self._sect(v, "Morning Launcher", f"Qt 版 · v{appupdate.APP_VERSION} · 扁平 2D · 真透明")
        for line in (f"版本：v{appupdate.APP_VERSION}",
                     f"界面：PySide6 {PSIDE_VER} / Qt {qVersion()}",
                     f"配置：{self.cfg.path}",
                     f"游戏目录：{self.mc_dir()}",
                     f"版本：{len(self.versions)} 个 · Java 运行时 {len(self.javas)} 个"):
            lab = self.lab(line, "dim", 9)
            lab.setWordWrap(True)
            ab.body.addWidget(lab)

        up = self._sect(v, "检查更新", f"自动从 GitHub 仓库 {appupdate.REPO} 的 Releases 检查新版本")
        uh = QHBoxLayout()
        uh.setSpacing(8)
        cur = self._upd.get("version") if (self._upd and self._upd.get("newer")) else ""
        self.upd_lab = self.lab(
            f"当前版本 v{appupdate.APP_VERSION}" + (f" · 发现新版本 v{cur}" if cur else ""),
            "dim", 9)
        self.upd_lab.setWordWrap(True)
        uh.addWidget(self.upd_lab, 1)
        ub = Btn(self, "检查更新", "accent", parent=up)
        ub.clicked.connect(lambda: self._check_update(True))
        uh.addWidget(ub)
        up.body.addLayout(uh)
        self.upd_chk = self._chk(up.body, "启动启动器时自动检查更新，有新版本弹窗提示",
                                 "auto_check_update", True)
        ubr = QHBoxLayout()
        ubr.setSpacing(8)
        gb = Btn(self, "打开发布页", "soft", parent=up)
        gb.clicked.connect(lambda: self._open_url(appupdate.REPO_URL + "/releases"))
        gr = Btn(self, "GitHub 仓库", "ghost", parent=up)
        gr.clicked.connect(lambda: self._open_url(appupdate.REPO_URL))
        ubr.addWidget(gb)
        ubr.addWidget(gr)
        ubr.addStretch(1)
        up.body.addLayout(ubr)

        tips = self._sect(v, "键位与习惯", "")
        for line in ("回车 = 搜索 / 确定，Esc = 关闭小窗",
                     "下载页留空搜索 = 按下载量排热门",
                     "实例页点一行就会在右边展开它的设置",
                     "所有改完立刻生效，不用重启启动器"):
            tips.body.addWidget(self.lab("· " + line, "faint", 8))

        bh = QHBoxLayout()
        rb = Btn(self, "打开 README", "soft", parent=tips)
        rb.clicked.connect(lambda: self._open_dir(os.path.join(PROJ, "README.md")))
        bh.addWidget(rb)
        bh.addStretch(1)
        tips.body.addLayout(bh)
        v.addStretch(1)
        return host

    @staticmethod
    def _asset_path(rel: str) -> str:
        """资源文件定位：源码运行在项目目录；打包后在 PyInstaller 解包目录。"""
        bases = []
        if getattr(sys, "frozen", False) and getattr(sys, "_MEIPASS", None):
            bases.append(sys._MEIPASS)
        bases.append(PROJ)
        for b in bases:
            p = os.path.join(b, rel)
            if os.path.exists(p):
                return p
        return ""

    def _open_url(self, url: str) -> None:
        try:
            if url:
                os.startfile(url)  # noqa: S606
        except Exception as e:  # noqa: BLE001
            self.log(f"打不开链接：{e}", "err")

    # ---------------------------------------------------------------- 更新
    def _check_update(self, manual: bool = False) -> None:
        if manual and getattr(self, "upd_lab", None) is not None:
            self.upd_lab.setText("正在检查更新…")
            self.status.setText("正在检查更新…")
        self.log("[更新] 正在检查 GitHub 最新版本…", "dim")

        def work() -> None:
            info = appupdate.check()
            self.bus.updDone.emit(info, bool(manual))

        threading.Thread(target=work, daemon=True).start()

    def _on_upd_done(self, info: dict, manual: bool) -> None:
        info = info if isinstance(info, dict) else {"ok": False, "err": "返回异常"}
        if not info.get("ok"):
            self.log(f"[更新] 检查失败：{info.get('err')}", "dim")
            if manual:
                if getattr(self, "upd_lab", None) is not None:
                    self.upd_lab.setText(f"检查失败：{info.get('err')}")
                self.status.setText(f"检查更新失败：{info.get('err')}")
            return
        self._upd = info
        ver = info.get("version") or "?"
        if info.get("newer"):
            self.btn_update.setText(f"新版本 v{ver}")
            self.btn_update.setVisible(True)
            self.log(f"[更新] 发现新版本 v{ver}（当前 v{appupdate.APP_VERSION}）", "ok")
            if getattr(self, "upd_lab", None) is not None:
                self.upd_lab.setText(f"当前版本 v{appupdate.APP_VERSION} · 发现新版本 v{ver}")
            self.status.setText(f"发现新版本 v{ver}，点右上角「新版本 v{ver}」查看并一键更新")
            UpdateDialog(self, info).show_centered()
        else:
            self.btn_update.setVisible(False)
            self.log(f"[更新] 已是最新版本 v{appupdate.APP_VERSION}", "dim")
            if manual:
                if getattr(self, "upd_lab", None) is not None:
                    self.upd_lab.setText(f"已是最新版本 v{appupdate.APP_VERSION}")
                self.status.setText(f"已是最新版本 v{appupdate.APP_VERSION}")

    def _show_update_dialog(self) -> None:
        if self._upd and self._upd.get("ok"):
            UpdateDialog(self, self._upd).show_centered()
        else:
            self._check_update(True)

    def _set_mem_changed(self, v: int) -> None:
        v = max(1024, (v // 256) * 256)
        self.set_mem_lab.setText(f"{v} MB")
        self.cfg.set("memory_mb", v)

    def _source_changed(self, idx: int) -> None:
        src = self.src_combo.itemData(idx) or "bmclapi"
        self.cfg.set("download_source", src)
        if hasattr(self, "dl_src"):
            self.dl_src.blockSignals(True)
            self.dl_src.setCurrentIndex(1 if src == "mojang" else 0)
            self.dl_src.blockSignals(False)
        self.status.setText(f"下载源：{self.src_combo.currentText()}")

    def _save_jvm(self) -> None:
        self.cfg.set("extra_jvm", self.jvm_in.text().strip())

    def _save_game(self) -> None:
        self.cfg.set("extra_game", self.game_in.text().strip())

    def _clear_cache(self, which: str) -> None:
        root = self.cfg.get("mc_root") or self.mc_dir()
        try:
            if which == "thumbs":
                d = os.path.join(root, ".cache", "thumbs")
            else:
                d = os.path.join(root, ".cache", "hot")
            n = 0
            if os.path.isdir(d):
                for name in os.listdir(d):
                    try:
                        os.remove(os.path.join(d, name))
                        n += 1
                    except OSError:
                        pass
            self.status.setText(f"清掉 {n} 个缓存文件")
        except Exception as e:  # noqa: BLE001
            self.status.setText(f"清理失败：{e}")

    def _export_cfg(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "导出配置", f"morning-config-{time.strftime('%Y%m%d')}.json", "JSON (*.json)")
        if not path:
            return
        try:
            shutil.copy2(self.cfg.path, path)
            self.status.setText(f"已导出到 {os.path.basename(path)}")
        except OSError as e:
            self.status.setText(f"导出失败：{e}")

    def _reset_look(self) -> None:
        for key, val in (("theme_mode", "light"), ("glass_mode", "semi"),
                         ("glass_alpha", 45), ("glass_radius", 18),
                         ("bg_dim", 40), ("accent", "#f0902e")):
            self.cfg.set(key, val)
        self.pal = dict(DARK if False else LIGHT)
        self.pal["accent"] = self.cfg.get("accent")
        self.dim.setValue(self.bg_dim())
        self.asl.setValue(int(self.cfg.get("glass_alpha")))
        self.rsl.setValue(int(self.cfg.get("glass_radius")))
        self._load_wallpaper()
        self.apply_all()
        self._mark_modes()
        self._paint_swatches()
        self.status.setText("外观已重置")

    def _java_text(self) -> str:
        if not self.javas:
            return "未检测到，点「更换 java」手动指定"
        j = self.javas[0]
        return f"{j.path}（Java {j.major}）"

    def _pick_mc_dir(self) -> None:
        p = QFileDialog.getExistingDirectory(self, "选择 .minecraft 目录", self.mc_dir())
        if p:
            self.cfg.set("mc_dir", p)
            self.mcdir_lab.setText(p)
            self.scan()
            self.status.setText(f"游戏目录：{p}")

    def _pick_bedrock_root(self) -> None:
        p = QFileDialog.getExistingDirectory(self, "选择基岩实例目录",
                                             self.cfg.get("bedrock_root") or self.mc_dir())
        if p:
            self.cfg.set("bedrock_root", p)
            self.broot_lab.setText(p)
            self._fill_bedrock()
            self.status.setText(f"基岩实例目录：{p}")

    @staticmethod
    def _fg_for(color: str) -> str:
        """主题色上的字：亮底配深字、暗底配白字，换什么色都看得清。"""
        s = (color or "").strip().lstrip("#")
        try:
            r, g, b = int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
        except (ValueError, IndexError):
            return "#ffffff"
        return "#0f1115" if (0.299 * r + 0.587 * g + 0.114 * b) >= 150 else "#ffffff"

    def set_accent(self, color: str) -> None:
        color = self._norm_hex(color) or color
        self.cfg.set("accent", color)
        self.pal["accent"] = color
        self.pal["accent_fg"] = self._fg_for(color)
        if getattr(self, "accent_hex", None) is not None:
            self.accent_hex.setText(color)
            self.accent_hex.setStyleSheet("")
            if getattr(self, "accent_preview", None) is not None:
                self._paint_hex_preview(color)
        self.apply_all()
        self._mark_modes()
        self._paint_swatches()
        self.status.setText(f"主题色：{color}")

    # ---------------------------------------------------------------- 联机
    def _page_link(self) -> QWidget:
        """联机：Java 版走陶瓦联机，基岩版走 PaperConnect，跟着上方平台开关切。"""
        from uiqt.link_page import LinkPage
        from uiqt.pc_page import PaperPage
        host = PageShell()
        host.setStyleSheet("background: transparent;")
        v = QVBoxLayout(host)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.link_stack = SmoothStack(self, scale=0.88, slide=14)
        self.link_stack.setStyleSheet("QStackedWidget { background: transparent; }")
        self.link_page = host.add_shell_page(LinkPage(self))
        self.paper_page = host.add_shell_page(PaperPage(self))
        self.link_stack.addWidget(self.link_page)
        self.link_stack.addWidget(self.paper_page)
        v.addWidget(self.link_stack)
        self._link_sync_platform()
        return host

    def _link_sync_platform(self) -> None:
        """平台切过来时，联机页换成对应那一端（Java=陶瓦 / 基岩=PaperConnect）。"""
        if not hasattr(self, "link_stack"):
            return
        idx = 1 if self.platform == "bedrock" else 0
        if self.link_stack.currentIndex() != idx:
            self.link_stack.setCurrentIndex(idx)

    # ---------------------------------------------------------------- 额外功能
    def _page_extras(self) -> QWidget:
        """额外功能：先进功能列表，再进具体功能（指令生成器 / 皮肤包制作）。"""
        from uiqt.extras_page import ExtrasPage
        self.extras_page = ExtrasPage(self)
        return self.extras_page

    def _page_log(self) -> QWidget:
        sa, lay = self._page()
        head = QHBoxLayout()
        htxt = QVBoxLayout()
        htxt.setSpacing(0)
        htxt.addWidget(self.lab("日志", "text", 15, True))
        htxt.addWidget(self.lab("启动器与游戏的输出，按级别上色", "faint", 9))
        head.addLayout(htxt)
        head.addStretch(1)
        for text, cb in (("复制全部", self._log_copy),
                         ("导出文件", self._log_export),
                         ("清空", self._log_clear)):
            b = Btn(self, text, "soft")
            b.clicked.connect(lambda _=False, f=cb: f())
            head.addWidget(b)
        lay.addLayout(head)
        card = Card(self, tier="card")
        v = QVBoxLayout(card)
        v.setContentsMargins(10, 8, 10, 8)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMinimumHeight(420)
        self.log_view.setStyleSheet(
            f"QPlainTextEdit {{ background: {rgba(self.pal['tone_inner'], min(1.0, self.alpha + 0.12))};"
            f" color: {self.pal['text']}; border: 1px solid {self.pal['inner_edge']};"
            f" border-radius: {max(2, self.radius - 8)}px; padding: 6px; }}")
        v.addWidget(self.log_view)
        self.log_hint = self.lab("", "faint", 8)
        v.addWidget(self.log_hint)
        lay.addWidget(card)
        lay.addStretch(1)
        self._log_count = 0
        return sa

    def _log_copy(self) -> None:
        text = self.log_view.toPlainText()
        QApplication.clipboard().setText(text)
        self.status.setText(f"已复制 {len(text)} 字")

    def _log_clear(self) -> None:
        self.log_view.clear()
        self._log_count = 0
        self._log_count_update()
        self.status.setText("日志已清空")

    def _log_export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "导出日志",
                                              f"morning-{time.strftime('%Y%m%d-%H%M%S')}.log",
                                              "日志文件 (*.log *.txt)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.log_view.toPlainText())
            self.status.setText(f"已导出：{os.path.basename(path)}")
        except OSError as e:
            self.status.setText(f"导出失败：{e}")

    def _log_count_update(self) -> None:
        if hasattr(self, "log_hint"):
            self.log_hint.setText(f"{self._log_count} 行")

    # ---------------------------------------------------------------- 交互
    def go(self, idx: int) -> None:
        self.stack.setCurrentIndex(idx)
        for i, b in enumerate(self.navs):
            b.setChecked(i == idx)
        if idx == 2:
            self.refresh_worlds()

    def current_vid(self) -> str:
        vid = self.ver_combo.currentData() if hasattr(self, "ver_combo") else ""
        return vid or (self.cfg.get("last_version") or "")

    def _bg_text(self) -> str:
        p = (self.cfg.get("bg_image") or "").strip()
        return os.path.basename(p) if p else "未选择（纯色底）"

    def _alpha_text(self) -> str:
        mode = str(self.cfg.get("glass_mode"))
        if mode == "off":
            return "已关闭（页面是实心主题色）"
        if mode == "full":
            return "全透明：只压一成色，基本只剩壁纸"
        return f"壁纸透出 {int(self.cfg.get('glass_alpha') or 45)}%"

    def _mem_changed(self, v: int) -> None:
        v = max(1024, (v // 256) * 256)
        self.mem_lab.setText(f"{v} MB")
        self.cfg.set("memory_mb", v)

    def _dim_changed(self, v: int) -> None:
        self.cfg.set("bg_dim", int(v))
        self._load_wallpaper()
        self._auto_text()

    def _alpha_changed(self, v: int) -> None:
        self.cfg.set("glass_alpha", int(v))
        self.alpha_lab.setText(self._alpha_text())
        self.apply_all()

    def _radius_changed(self, v: int) -> None:
        self.cfg.set("glass_radius", int(v))
        self.radius_lab.setText(f"{v} px")
        self.apply_all()

    def set_anim(self, ms: int) -> None:
        """换页动效：0 = 关；其余是时长（毫秒）。所有层级的 stack 一起生效。"""
        ms = max(0, int(ms))
        ANIM["on"] = ms > 0
        ANIM["ms"] = ms or 190
        self.cfg.set("ui_anim", ms > 0)
        self.cfg.set("ui_anim_ms", ms)
        self._mark_anim()
        self.status.setText("页面转场：已关闭（直接切）" if ms == 0 else f"页面转场：{ms} ms")

    def _mark_anim(self) -> None:
        if not hasattr(self, "anim_btns"):
            return
        cur = int(self.cfg.get("ui_anim_ms") or 190)
        if not bool(self.cfg.get("ui_anim", True)):
            cur = 0
        for ms, b in self.anim_btns:
            b.style_kind = "accent" if ms == cur else "soft"
            b.setMinimumHeight(30)
            b.restyle()
        if hasattr(self, "anim_note"):
            self.anim_note.setText(
                "现在是直接硬切，一点过渡都没有。" if cur == 0 else
                f"现在是 {cur} ms：{int(cur * 0.72)}–{cur} ms 之间逐层错开"
                "（整页最长，页内小标签最短）")

    def set_glass_mode(self, key: str) -> None:
        self.cfg.set("glass_mode", key)
        self.alpha_lab.setText(self._alpha_text())
        self.asl.setEnabled(key == "semi")
        self._load_wallpaper()
        self.apply_all()
        self._mark_modes()

    def _mark_modes(self) -> None:
        cur_mode = str(self.cfg.get("theme_mode"))
        cur_glass = str(self.cfg.get("glass_mode"))
        for b, on in ((self.btn_light, cur_mode != "dark"), (self.btn_dark, cur_mode == "dark"),
                      (self.g_off, cur_glass == "off"), (self.g_semi, cur_glass == "semi"),
                      (self.g_full, cur_glass == "full")):
            b.style_kind = "accent" if on else "soft"
            b.setMinimumHeight(30)
            b.restyle()

    def set_mode(self, mode: str) -> None:
        self.cfg.set("theme_mode", mode)
        self.pal = dict(DARK if mode == "dark" else LIGHT)
        self.pal["accent"] = self.cfg.get("accent") or self.pal["accent"]
        self._load_wallpaper()
        self.apply_all()
        self._mark_modes()
        self.status.setText(f"已切到{'深色' if mode == 'dark' else '浅色'}")

    def set_bg(self, path: str) -> None:
        self.cfg.set("bg_image", path)
        self.bg_lab.setText(self._bg_text())
        self._load_wallpaper()
        self._auto_text()

    def _pick_bg(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "选择背景图片", "",
                                           "图片 (*.png *.jpg *.jpeg *.bmp)")
        if p:
            self.set_bg(p)

    def _add_offline(self) -> None:
        name, ok = QInputDialog.getText(self, "添加离线账号", "玩家名")
        if ok and name.strip():
            recs = list(self.cfg.get("accounts") or [])
            recs.append(accounts.make_offline(name.strip()))
            self.cfg.set("accounts", recs)
            self._fill_accounts()
            self._fill_account_rows()
            self.status.setText(f"已添加离线账号 {name.strip()}")

    def _open_dir(self, path: str) -> None:
        try:
            if path and os.path.isdir(path):
                os.startfile(path)  # noqa: S606
        except Exception as e:  # noqa: BLE001
            self.log(f"打不开目录：{e}", "err")

    # ---------------------------------------------------------------- 数据
    def mc_dir(self) -> str:
        return (self.cfg.get("mc_dir") or "").strip() or paths.default_mc_dir()

    def scan(self) -> None:
        self.head_hint.setText("正在扫描…")
        self.status.setText("正在扫描版本、Java 与基岩版…")

        def work() -> None:
            try:
                vs = meta_list(self.mc_dir())
            except Exception:  # noqa: BLE001
                vs = []
            try:
                js = javaruntime.scan(self.mc_dir(), extra=[self.cfg.get("java_path") or ""])
            except Exception:  # noqa: BLE001
                js = []
            try:
                bd = bedrock.detect()
            except Exception:  # noqa: BLE001
                bd = {"supported": False, "apps": [], "reason": "检测失败"}
            self.bus.scanDone.emit(vs, js, bd)

        threading.Thread(target=work, daemon=True).start()

    def _on_scan(self, vs, js, bd) -> None:
        from core import meta as _meta
        self.versions, self.javas, self.bed = vs or [], js or [], bd or {}
        self.ver_combo.clear()
        for v in self.versions:
            tag = "（模组）" if v.get("is_modded") else ("" if v.get("has_jar") else "（缺少 jar）")
            if v.get("broken"):
                tag = "（损坏）"
            self.ver_combo.addItem(v["id"] + tag, v["id"])
        if not self.versions:
            self.ver_combo.addItem("没有找到版本", "")
        last = self.cfg.get("last_version") or ""
        ids = [v["id"] for v in self.versions]
        if last in ids:
            self.ver_combo.setCurrentIndex(ids.index(last))

        n_ver = len(self.versions)
        n_java = len(self.javas)
        java_txt = getattr(self.javas[0], "path", "") if self.javas else "未找到"
        bed_txt = "已检测到" if self.bed.get("apps") else "未检测到"
        self.head_hint.setText(f"{n_ver} 个版本 · {n_java} 个 Java 运行时 · 基岩{bed_txt}")
        self.status.setText(f"就绪 · Java {java_txt}")
        self.java_lbl.setText(f"{java_txt}" + (f"（major {getattr(self.javas[0], 'major', '?')}）"
                                               if self.javas else ""))
        self._sync_version_card()
        self._fill_bedrock()
        self._refresh_instances()
        self._fill_account_rows()
        self._auto_text()

    def refresh_worlds(self) -> None:
        if not hasattr(self, "content_stack"):
            return
        order = ("saves", "mods", "resourcepacks", "shaderpacks")
        cur = order[max(0, self.content_stack.currentIndex())]
        for key in order:
            self._fill_content(key)
        self.status.setText(f"内容已刷新（{len(self.content_items.get(cur, []))} 项）")

    def log(self, text: str, level: str = "dim") -> None:
        self.bus.line.emit(text, level)

    def _on_line(self, text: str, level: str = "dim") -> None:
        self.log_view.appendPlainText(text)
        self._log_count = getattr(self, "_log_count", 0) + 1
        self._log_count_update()
        self.status.setText(text[:120])

    # ---------------------------------------------------------------- 启动
    def launch(self) -> None:
        vid = self.ver_combo.currentData()
        if not vid:
            self.status.setText("没有可启动的版本")
            return
        mc_dir = self.mc_dir()
        # 按版本挑 Java：以前无脑用 self.javas[0]，1.21 装到 Java 8 上必崩
        need = doctor.java_need(mc_dir, vid)
        java = javaruntime.pick(self.javas, need)
        if java is None and need <= 8 and self.javas:
            java = self.javas[0]              # 老版本兜底：没有 8 也别直接不给启动
        recs = list(self.cfg.get("accounts") or [])
        idx = max(0, self.acc_combo.currentIndex())
        rec = dict(recs[idx]) if idx < len(recs) else accounts.make_offline("Steve")
        inst_id = self.cur_inst or vid
        try:
            game_dir = instances.game_dir(mc_dir, self.cfg, inst_id)
        except Exception:  # noqa: BLE001
            game_dir = mc_dir
        isolated = game_dir != mc_dir
        settings = {
            "memory_mb": max(1024, int(self.mem.value() // 256 * 256)),
            "window_width": int(self.w_sp.value()),
            "window_height": int(self.h_sp.value()),
            "fullscreen": bool(self.full.isChecked()),
            "extra_jvm_args": self.cfg.get("extra_jvm") or "",
            "extra_game_args": self.cfg.get("extra_game") or "",
            "game_dir": game_dir,
        }
        self.cfg.set("last_version", vid)
        self.btn_play.setEnabled(False)
        self.status.setText(f"正在准备启动 {vid}…")
        self.log(f"[启动] {vid} · 需要 Java {need} · 选中 "
                 f"{getattr(java, 'path', '（没有，准备自动装）')}"
                 f"{' · 隔离目录 ' + game_dir if isolated else ' · 共用 .minecraft'}", "dim")

        def work() -> None:
            java_path = getattr(java, "path", "") or ""
            job = f"启动 {vid}"
            self.bus.task.emit(job, 5, "正在检查版本文件…")

            # 第一次进这个实例：把游戏语言设成简体中文（玩家自己设过就不动）
            lang_act = gameopts.ensure_chinese_lang(game_dir, vid)
            if lang_act in ("created", "appended", "fixed"):
                self.bus.task.emit(job, 6, "正在设置游戏语言为简体中文…")
                self.log(f"[语言] options.txt 已设为 {gameopts.lang_value(vid)}（{lang_act}）", "dim")
            elif lang_act == "failed":
                self.log("[语言] options.txt 写不进去，先按原样启动", "warn")

            def on_dl(done: int, total: int, name: str) -> None:
                pct = 12 + (33 * (done / total if total else 0.0))
                self.bus.task.emit(job, int(pct), f"正在部署游戏文件 · {name}")

            try:
                # ① 本地自检：版本 jar / 库 / 资源索引缺了就先补齐（都不缺就0开销）
                pre = doctor.inspect(mc_dir, vid, settings)
                if not pre.get("version_ok", True):
                    self.bus.task.emit("", 0, "")
                    self.bus.exited.emit(-1)
                    self.log("[自检] " + "；".join(pre.get("notes") or ["版本文件缺失"]), "err")
                    return
                if pre.get("missing") or pre.get("index_missing"):
                    self.bus.task.emit(job, 12, f"正在部署：补 {len(pre['missing'])} 个缺失文件…")
                    self.log(f"[自检] 缺 {len(pre['missing'])} 个文件"
                             f"{'、资源索引' if pre.get('index_missing') else ''}，开始补全", "warn")
                    dl = download.Downloader(
                        source=str(self.cfg.get("download_source") or "bmclapi"),
                        log=lambda m: self.log(m, "dim"), progress=on_dl)
                    tasks, _info = download.build_tasks(mc_dir, vid, True)
                    okn, fail = dl.sync(tasks)
                    self.log(f"[自检] 补全 {okn} 个，失败 {fail} 个", "ok" if not fail else "err")
                    self.bus.task.emit(job, 45, "部署完成，继续准备")
                    pre2 = doctor.inspect(mc_dir, vid, settings)
                    if pre2.get("missing"):
                        self.log(f"[自检] 还缺 {len(pre2['missing'])} 个文件，先按现状启动", "err")
                self.bus.task.emit(job, 46, "正在准备 Java 运行时…")

                # ② 没有能用的 Java 就自动装一个（约 50 MB，优先走国内镜像）
                if not java_path:
                    self.bus.task.emit(job, 48, "正在查找 Java 下载地址…")
                    self.log(f"[Java] 本机没有可用的 Java {need}，自动下载安装", "warn")
                    java_path = jre.ensure(
                        mc_dir, need,
                        log=lambda m: self.log(m, "dim"),
                        progress=lambda pct, text: self.bus.task.emit(
                            job, 48 + int(max(0, min(100, pct)) * 0.36),
                            f"正在部署 Java {need} 运行时 · {text}"))
                    self.bus.task.emit(job, 85, f"Java {need} 已装好")
                    self.log(f"[Java] 装好：{java_path}", "ok")
                    try:
                        self.javas = javaruntime.scan(mc_dir, self.javas and [j.path for j in self.javas])
                    except Exception:  # noqa: BLE001
                        pass

                self.bus.task.emit(job, 86, "正在部署运行环境（解压 natives / 整理库）…")
                runtime = accounts.resolve_account(rec, log=lambda m: self.log(f"[账号] {m}"))
                self.bus.task.emit(job, 90, "正在装配启动参数（Java 参数 / 类路径）…")
                plan = launcher_java.prepare(mc_dir, vid, runtime, settings, java_path)
                self.bus.task.emit(job, 94, "正在拉起游戏进程…")
                # 游戏本体起窗口要十来秒，日志里这几个关键字能把「卡在 96%」变成看得懂的阶段
                stages = (("Datafixer optimizations", 96, "游戏已启动，正在初始化数据修复…"),
                          ("Setting user", 97, "正在装配玩家与资源索引…"),
                          ("Backend library", 98, "正在创建图形后端…"),
                          ("Created window using", 99, "窗口已创建，正在加载资源包…"),
                          ("Reloading ResourceManager", 99, "正在加载资源包…"))

                def on_game_line(line: str) -> None:
                    self.log(line)
                    for key, pct, msg in stages:
                        if key in line:
                            self.bus.task.emit(job, pct, msg)
                            break

                game = launcher_java.JavaGame(
                    on_line=on_game_line,
                    on_exit=lambda code: (self.bus.exited.emit(code),
                                          self.log("可以再点一次启动", "dim")))
                game.start(plan)
                self.log("[启动] 进程已拉起", "ok")
                self.log(plan.command_line()[:300], "dim")
                # ③ 等窗口真的画出来，才算「启动完成」；进程一崩就别干等
                self.bus.task.emit(job, 96, "正在等待游戏窗口显现…")
                pid = getattr(game.proc, "pid", None)
                waited = {"stop": False}

                def tick_waited() -> None:
                    n = 0
                    while not waited["stop"] and game.is_running():
                        time.sleep(3)
                        n += 3
                        if waited["stop"]:
                            break
                        self.bus.task.emit(job, 96, f"游戏正在加载…（已等 {n} 秒）")

                threading.Thread(target=tick_waited, daemon=True).start()
                seen, title = winwait.wait_window(
                    pid=pid, timeout=90, poll=0.3,
                    alive=lambda: game.is_running())
                waited["stop"] = True
                if seen:
                    self.bus.task.emit(job, 100, f"游戏窗口已出现 · {title[:18]}")
                    self.log(f"[启动] 游戏窗口已出现：{title}", "ok")
                    self.status.setText(f"{vid} 已启动")
                else:
                    self.bus.task.emit(job, 100, "没等到游戏窗口，去看日志")
                    self.status.setText("游戏进程已拉起，但没看到窗口，日志里看原因")
                self.bus.task.emit("", 0, "")
            except Exception as e:  # noqa: BLE001
                self.bus.task.emit("", 0, "")
                self.log(f"[启动失败] {e}", "err")
                self.bus.exited.emit(-1)

        threading.Thread(target=work, daemon=True).start()

    # ---------------------------------------------------------------- 杂项
    EDGE = 7

    def toggle_max(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()
        self._sync_frame()

    def _sync_frame(self) -> None:
        """最大化时贴边、去圆角；平时留 10px 边距给圆角和描边。"""
        try:
            mx = self.isMaximized()
        except RuntimeError:
            return
        m = 0 if mx else 10
        lay = getattr(self, "_outer", None)
        if lay is not None:
            lay.setContentsMargins(m, m, m, m)
        pal = self.pal
        glass = QColor(pal["tone_page"])
        glass.setAlphaF(max(0.0, min(1.0, self.tier_alpha("page"))))
        edge = QColor(20, 30, 50, 46) if pal is LIGHT else QColor(255, 255, 255, 46)
        self.bd.set_frame(0 if mx else self.radius, glass, edge)
        self._style_win_btns()

    def _edge_hit(self, pos: QPoint) -> str:
        try:
            if self.isMaximized():
                return ""
        except RuntimeError:
            return ""
        w, h, m = self.width(), self.height(), self.EDGE
        x, y = pos.x(), pos.y()
        top, bottom = y <= m, y >= h - m
        left, right = x <= m, x >= w - m
        if top and left:
            return "tl"
        if top and right:
            return "tr"
        if bottom and left:
            return "bl"
        if bottom and right:
            return "br"
        if top:
            return "t"
        if bottom:
            return "b"
        if left:
            return "l"
        if right:
            return "r"
        return ""

    def _cursor_for(self, edge: str):
        return {"l": Qt.SizeHorCursor, "r": Qt.SizeHorCursor,
                "t": Qt.SizeVerCursor, "b": Qt.SizeVerCursor,
                "tl": Qt.SizeFDiagCursor, "br": Qt.SizeFDiagCursor,
                "tr": Qt.SizeBDiagCursor, "bl": Qt.SizeBDiagCursor}.get(edge, Qt.ArrowCursor)

    def _do_resize(self, gp: QPoint) -> None:
        if self._edge_geo is None or self._edge_from is None:
            return
        g = QRect(self._edge_geo)
        d = gp - self._edge_from
        minw, minh = self.minimumWidth(), self.minimumHeight()
        if "l" in self._edges:
            g.setLeft(min(g.left() + d.x(), g.right() - minw + 1))
        if "r" in self._edges:
            g.setRight(max(g.right() + d.x(), g.left() + minw - 1))
        if "t" in self._edges:
            g.setTop(min(g.top() + d.y(), g.bottom() - minh + 1))
        if "b" in self._edges:
            g.setBottom(max(g.bottom() + d.y(), g.top() + minh - 1))
        self.setGeometry(g)

    def mousePressEvent(self, ev) -> None:  # noqa: N802
        if ev.button() == Qt.LeftButton:
            e = self._edge_hit(ev.position().toPoint())
            if e:
                self._edges = e
                self._edge_from = ev.globalPosition().toPoint()
                self._edge_geo = self.geometry()
                ev.accept()
                return
        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev) -> None:  # noqa: N802
        if self._edges and ev.buttons() & Qt.LeftButton:
            self._do_resize(ev.globalPosition().toPoint())
            ev.accept()
            return
        self.setCursor(self._cursor_for(self._edge_hit(ev.position().toPoint())))
        super().mouseMoveEvent(ev)

    def mouseReleaseEvent(self, ev) -> None:  # noqa: N802
        self._edges = ""
        self._edge_from = None
        self._edge_geo = None
        self.setCursor(Qt.ArrowCursor)
        super().mouseReleaseEvent(ev)

    def changeEvent(self, ev) -> None:  # noqa: N802
        if ev.type() == QEvent.WindowStateChange:
            QTimer.singleShot(0, self._sync_frame)
        super().changeEvent(ev)

    def resizeEvent(self, ev) -> None:  # noqa: N802
        self.bd.setGeometry(self.rect())
        super().resizeEvent(ev)
        self._auto_text()

    def closeEvent(self, ev) -> None:  # noqa: N802
        self._pre_dead = True
        self.cfg.save()
        # 用户要求：关掉启动器就把这次预取的缓存清掉，下次开屏重新搜一遍
        try:
            p = hotcache.cache_path(self._pre_root())
            if os.path.isfile(p):
                os.remove(p)
        except OSError:
            pass
        super().closeEvent(ev)


def meta_list(mc_dir: str):
    from core import meta
    return meta.list_versions(mc_dir)


def init_root(cfg: core_config.Config) -> None:
    root = (cfg.get("mc_root") or "").strip() or os.path.join(paths.app_dir(), ".minecraft")
    cfg.set("mc_root", root)
    # tk 版那套「开屏就把 .minecraft 铺好」搬过来：目录 + launcher_profiles.json
    paths.bootstrap_layout(root)
    for sub in ("java_versions", "bedrock_versions", "packages", "assets", "libraries", "mods"):
        paths.ensure_dir(os.path.join(root, sub))
    cfg.set("bedrock_versions_dir", os.path.join(root, "bedrock_versions"))
    try:
        bedrock.set_packages_root(os.path.join(root, "packages"))
    except Exception:  # noqa: BLE001
        pass
    if bool(cfg.get("use_managed_root", True)):
        paths.set_java_versions_sub("java_versions")
        cfg.set("mc_dir", root)
    else:
        paths.set_java_versions_sub("versions")


def shot() -> None:
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)
    out_dir = os.path.join(PROJ, "uiqt")

    def grab(mode: str, name: str, page: int, radius: int = 14, alpha: int = 45,
             versions: bool = False, bedrock: bool = False, dim: int = 45,
             accent: str = "", dl: int = 0,
             bg: str = r"C:/Windows/Web/4K/Wallpaper/Windows/img0_2560x1600.jpg") -> None:
        p = os.path.join(out_dir, "_shot.json")
        if os.path.exists(p):
            os.remove(p)
        cfg = core_config.Config(p)
        cfg.load()
        cfg.set("bg_image", bg)
        cfg.set("theme_mode", mode)
        cfg.set("glass_mode", "semi")
        cfg.set("glass_alpha", alpha)
        cfg.set("glass_radius", radius)
        cfg.set("bg_dim", dim)
        if accent:
            cfg.set("accent", accent)
        init_root(cfg)
        w = ML(cfg)
        w.resize(1200, 820)
        w.show()
        t0 = time.time()
        while time.time() - t0 < 14:
            app.processEvents()
            if w.hits and w.ver_combo.count() and time.time() - t0 > 3:
                break
            time.sleep(0.03)
        w.go(page)
        for _ in range(40):
            app.processEvents()
        if page == 3 and dl:
            w.dl_tab(dl)
            t2 = time.time()
            while time.time() - t2 < 20:
                app.processEvents()
                rows = w._jv_rows if dl == 1 else w._gd_rows
                if rows:
                    break
                time.sleep(0.05)
            for _ in range(20):
                app.processEvents()
        if bedrock:
            w.platform = "bedrock"
            w._sync_platform()
            try:
                w._fill_bedrock()
            except Exception as exc:  # noqa: BLE001
                print("bedrock fill err", exc)
            for _ in range(40):
                app.processEvents()
        if versions:
            for _ in range(40):
                app.processEvents()
            if w.hits:
                w.open_versions(w.hits[0].get("project_id") or "", w.hits[0].get("title") or "项目")
                t1 = time.time()
                while time.time() - t1 < 20:
                    app.processEvents()
                    if w.dlg is not None and w.dlg.rows.count() > 1:
                        break
                    time.sleep(0.05)
                for _ in range(20):
                    app.processEvents()
                if w.dlg is not None:
                    print("saved", name, "rows", w.dlg.rows.count())
                    w.dlg.grab().save(os.path.join(out_dir, name))
                    w.cfg.save = lambda *a, **k: None
                    w.close()
                    return
        # QScrollArea 里的内容在 grab 时不一定会被重绘，先强制刷一遍
        for s in w.findChildren(QScrollArea):
            s.viewport().repaint()
        for _ in range(10):
            app.processEvents()
        w.grab().save(os.path.join(out_dir, name))
        print("saved", name, "mode", mode, "alpha", round(w.alpha, 2))
        w.cfg.save = lambda *a, **k: None
        w.close()

    grab("light", "qt-launch.png", 0)
    grab("light", "qt-instances.png", 1)
    grab("light", "qt-content.png", 2)
    grab("light", "qt-download.png", 3)
    grab("light", "qt-download-java.png", 3, dl=1)
    grab("light", "qt-download-gdk.png", 3, dl=2)
    grab("light", "qt-settings.png", 5)
    grab("light", "qt-log.png", 6)
    grab("dark", "qt-dark-launch.png", 0)
    grab("dark", "qt-dark-download.png", 3)
    grab("light", "qt-bedrock.png", 0, bedrock=True)
    grab("light", "qt-dim0.png", 0, dim=0)
    grab("light", "qt-accent-blue.png", 0, accent="#3f8ae0")
    grab("light", "qt-versions.png", 3, versions=True)
    grab("light", "qt-plain.png", 0, bg="")


def main() -> int:
    from PySide6.QtWidgets import QApplication

    if "--shot" in sys.argv:
        shot()
        return 0
    app = QApplication(sys.argv)
    cfg = core_config.Config()
    cfg.load()
    init_root(cfg)
    w = ML(cfg)
    w.show()
    # --page=link 之类：开在指定页，给自动化测试和快捷方式用（平时没人传）
    for arg in sys.argv[1:]:
        if arg.startswith("--page="):
            key = arg.split("=", 1)[1].strip()
            for i, (_, k, *_rest) in enumerate(NAV):
                if k == key:
                    QTimer.singleShot(0, lambda i=i: w.go(i))
                    break
            break
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

















