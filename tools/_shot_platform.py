"""真窗口：下载页两栏 + 平台切换的中间帧。"""
import os
import sys
import time

os.environ.setdefault("ML_QUIET", "1")
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from PySide6.QtTest import QTest                                # noqa: E402
from PySide6.QtWidgets import QApplication                      # noqa: E402

import uiqt.app as A                                            # noqa: E402
from core import config as core_config                          # noqa: E402


def pump(app, sec):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents()
        time.sleep(0.02)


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
    pump(app, 1.0)
    win.set_platform("java")
    win.go(3)
    pump(app, 0.6)
    win.dl_game()
    t0 = time.time()
    while time.time() - t0 < 12 and not win._jv_rows:
        pump(app, 0.3)
    pump(app, 0.6)
    shot(win, "dl-java.png")

    win.set_platform("bedrock")     # 这一下整块内容区淡入
    pump(app, 0.06)
    shot(win, "dl-flash.png")
    pump(app, 1.2)
    shot(win, "dl-bedrock.png")
    win.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
