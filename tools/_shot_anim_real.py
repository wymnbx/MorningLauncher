"""真窗口看一眼转场（带真实字体）：抓中间帧，确认没有糊字/黑块。"""
import os
import sys

os.environ.setdefault("ML_QUIET", "1")
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from PySide6.QtTest import QTest                                # noqa: E402
from PySide6.QtWidgets import QApplication                      # noqa: E402

import uiqt.app as A                                            # noqa: E402
from core import config as core_config                          # noqa: E402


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
    QTest.qWait(400)
    win.go(3)
    QTest.qWait(50)
    win.grab().save(os.path.join(BASE, "uiqt", "anim-real-mid.png"))
    QTest.qWait(400)
    win.grab().save(os.path.join(BASE, "uiqt", "anim-real-end.png"))
    print("ok")
    win.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
