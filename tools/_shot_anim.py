"""转场中间态截图：确认淡入那一下真的渲染出来了，不是黑块也不是硬切。"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ML_QUIET", "1")
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from PySide6.QtTest import QTest                                # noqa: E402
from PySide6.QtWidgets import QApplication                      # noqa: E402

import uiqt.app as A                                            # noqa: E402
from core import config as core_config                          # noqa: E402


def shot(win, name):
    p = os.path.join(BASE, "uiqt", name)
    win.grab().save(p)
    print("saved", p)


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    cfg = core_config.Config()
    cfg.load()
    cfg.set("ui_anim", True)
    cfg.set("ui_anim_ms", 190)
    A.init_root(cfg)
    win = A.ML(cfg)
    win.resize(1280, 860)
    win.show()
    QTest.qWait(200)
    win.go(0)
    QTest.qWait(400)
    shot(win, "anim-a-start.png")

    win.go(3)                      # 启动 → 下载
    QTest.qWait(55)                # 大约动画 1/3 处
    shot(win, "anim-b-mid.png")
    QTest.qWait(400)
    shot(win, "anim-c-end.png")

    win.go(6)                      # 下载 → 联机（往回走，方向应为负）
    QTest.qWait(55)
    shot(win, "anim-d-back.png")
    QTest.qWait(400)
    win.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
