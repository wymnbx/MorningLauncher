"""截两张额外功能页的图（offscreen 真渲染），看排版有没有挤/切。

跑法：py -3 tools\\_shot_extras.py
输出：uiqt/ex1.png（功能列表）、uiqt/ex2.png（皮肤包制作）
"""
import os
import sys
import tempfile

os.environ.setdefault("ML_QUIET", "1")
if not os.environ.get("ML_SHOT_REAL"):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from PySide6.QtTest import QTest                                # noqa: E402
from PySide6.QtWidgets import QApplication                      # noqa: E402

import uiqt.app as A                                            # noqa: E402
from core import config as core_config                          # noqa: E402
from core import skinpack as SP                                 # noqa: E402


def make_skin(path, tint):
    rows = []
    for y in range(64):
        line = [(30, 30, 40, 255)] * 64 if y < 16 else (
            [(tint[0], tint[1], tint[2], 255)] * 64 if y < 32 else [(60, 90, 200, 255)] * 64)
        rows.append(line)
    for y in range(8, 12):
        for x in (9, 14):
            rows[y][x] = (255, 255, 255, 255)
    SP.write_png(path, 64, 64, rows)
    return path


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    cfg = core_config.Config()
    cfg.load()
    A.init_root(cfg)
    win = A.ML(cfg)
    win.resize(1280, 860)
    win.show()
    QTest.qWait(200)
    win.go(A.EXTRAS_NAV)
    QTest.qWait(1200)
    win.grab().save(os.path.join(BASE, "uiqt", "ex1.png"))

    ex = win.extras_page
    ex.open_feature("wym")
    QTest.qWait(900)
    win.grab().save(os.path.join(BASE, "uiqt", "ex0.png"))

    ex.open_feature("skin")
    QTest.qWait(1200)
    QTest.qWait(800)                                         # 等启动扫描那波重刷主题结束再拍
    win.grab().save(os.path.join(BASE, "uiqt", "ex3.png"))   # 空列表长什么样
    tmp = tempfile.mkdtemp(prefix="ml_shot_")
    sp = ex.skin_page
    sp.add_paths([make_skin(os.path.join(tmp, "小红.png"), (210, 90, 90)),
                  make_skin(os.path.join(tmp, "蓝精灵.png"), (80, 120, 220)),
                  make_skin(os.path.join(tmp, "Steve.png"), (120, 190, 120))])
    sp.name_in.setText("我的皮肤包")
    QTest.qWait(300)
    win.grab().save(os.path.join(BASE, "uiqt", "ex2.png"))
    print("OK ex1.png ex2.png")
    win.close()


if __name__ == "__main__":
    main()
