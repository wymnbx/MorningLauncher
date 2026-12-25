"""无边框窗口自检：拖动移动、边缘拉伸、最大化贴合、圆角与玻璃联动。"""
import os
import sys
import time

os.environ.setdefault("ML_QUIET", "1")
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt                 # noqa: E402
from PySide6.QtGui import QMouseEvent                              # noqa: E402
from PySide6.QtTest import QTest                                  # noqa: E402
from PySide6.QtWidgets import QApplication                        # noqa: E402

import uiqt.app as A                                              # noqa: E402
from core import config as core_config                            # noqa: E402

FAILED = []


def check(name, ok, info=""):
    print(("  OK   " if ok else "  FAIL ") + name + (f"  {info}" if info else ""))
    if not ok:
        FAILED.append(name)


def pump(app, sec=0.2):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents()
        time.sleep(0.01)


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    cfg = core_config.Config()
    cfg.load()
    cfg.set("ui_anim", False)
    A.init_root(cfg)
    w = A.ML(cfg)
    w.resize(1200, 800)
    w.show()
    pump(app, 1.0)

    check("没有系统标题栏", bool(w.windowFlags() & Qt.FramelessWindowHint))
    check("背景透明（圆角靠它）", w.testAttribute(Qt.WA_TranslucentBackground))
    check("顶栏是拖动区", isinstance(w.head_bar, A.HeadBar))
    check("窗口按钮三个", len(w._wbtns) == 3, str(len(w._wbtns)))

    # 拖顶栏移动（直接发给 HeadBar，和真实点击落点一致）
    p0 = w.pos()
    head = w.head_bar
    QTest.mousePress(head, Qt.LeftButton, Qt.NoModifier, QPoint(560, 26))
    pump(app, 0.1)
    # 真实拖动时 Qt 会把带按键状态的移动事件送给按下时那个控件
    for dx in (10, 25, 40):
        ev = QMouseEvent(QEvent.MouseMove, QPointF(560 + dx, 26 + dx * 0.6),
                         head.mapToGlobal(QPointF(560 + dx, 26 + dx * 0.6)),
                         Qt.NoButton, Qt.LeftButton, Qt.NoModifier)
        QApplication.sendEvent(head, ev)
        pump(app, 0.05)
    QTest.mouseRelease(head, Qt.LeftButton, Qt.NoModifier, QPoint(600, 50))
    pump(app, 0.2)
    moved = w.pos() != p0
    check("按住顶栏能拖窗口", moved, f"{p0.x()},{p0.y()} -> {w.pos().x()},{w.pos().y()}")
    if moved:
        w.move(p0)
        pump(app, 0.15)

    # 右下角拉伸（往里拖 = 缩小，只看尺寸有变化且不小于最小尺寸）
    w.resize(1200, 800)
    pump(app, 0.2)
    g0 = w.geometry()
    QTest.mousePress(w, Qt.LeftButton, Qt.NoModifier, QPoint(w.width() - 3, w.height() - 3))
    ev = QMouseEvent(QEvent.MouseMove, QPointF(w.width() - 60, w.height() - 40),
                     w.mapToGlobal(QPoint(w.width() - 60, w.height() - 40)),
                     Qt.NoButton, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(w, ev)
    pump(app, 0.1)
    QTest.mouseRelease(w, Qt.LeftButton, Qt.NoModifier, QPoint(w.width() - 60, w.height() - 40))
    pump(app, 0.2)
    check("右下拉能改窗口大小", w.height() != g0.height() and w.height() >= w.minimumHeight(),
          f"{g0.width()}x{g0.height()} -> {w.width()}x{w.height()}")

    # 最小尺寸不能被拉破
    check("有最小尺寸", w.minimumWidth() >= 900 and w.minimumHeight() >= 600)

    # 最大化：贴边 + 去圆角
    w.toggle_max()
    pump(app, 0.5)
    check("最大化生效", w.isMaximized())
    check("最大化去掉外边距", w._outer.contentsMargins().left() == 0,
          str(w._outer.contentsMargins().left()))
    check("最大化去掉圆角", w.bd._r == 0, str(w.bd._r))
    w.toggle_max()
    pump(app, 0.5)
    check("还原后圆角回来", w.bd._r == w.radius, f"{w.bd._r} vs {w.radius}")

    # 玻璃三档下窗口玻璃的 alpha
    p = 0.1
    semi_page = min(1.0, A.BASE_ALPHA["page"] + A.BASE_GAIN["page"] * (1.0 - p))
    for mode, want in (("semi", semi_page), ("full", A.FULL_A["page"]), ("off", 1.0)):
        w.set_glass_mode(mode)
        pump(app, 0.2)
        got = w.bd._glass.alphaF()
        check(f"{mode} 档整窗玻璃", abs(got - want) < 0.02, f"{got:.2f} vs {want:.2f}")
    w.set_glass_mode("full")
    pump(app, 0.2)

    # 页面 / 顶栏 / 底栏都不再有底色
    for c in w.cards:
        if c.tier in ("page", "clear"):
            css = c.styleSheet()
            check("透明面板无底色", "background: transparent" in css and "border: none" in css, c.tier)
            break

    w.close()
    print("\n结果：%d 项失败" % len(FAILED))
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
