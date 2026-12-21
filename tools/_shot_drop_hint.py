"""出一张「拖进来」提示层的图，看样式对不对。

跑法：$env:ML_QPA="windows"; $env:ML_QUIET="1"; python tools/_shot_drop_hint.py
"""
import os
import sys

os.environ.setdefault("ML_QUIET", "1")
if os.environ.get("ML_QPA") != "windows":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from PySide6.QtCore import QMimeData, QPoint, Qt, QUrl        # noqa: E402
from PySide6.QtGui import QDragEnterEvent                      # noqa: E402
from PySide6.QtWidgets import QApplication                     # noqa: E402

import uiqt.app as A                                           # noqa: E402
from core import config as core_config                         # noqa: E402


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    cfg = core_config.Config()
    cfg.load()
    A.init_root(cfg)
    win = A.ML(cfg)
    win.resize(1280, 820)
    win.show()
    app.processEvents()

    md = QMimeData()
    md.setUrls([QUrl.fromLocalFile(r"C:\Windows\System32\drivers\etc\hosts")])
    ev = QDragEnterEvent(QPoint(400, 300), Qt.CopyAction, md, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(win, ev)
    for _ in range(10):
        app.processEvents()
    out = os.path.join(BASE, "uiqt", "drop-hint.png")
    win.grab().save(out)
    print("图：", out, "accepted=", ev.isAccepted())
    win.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
