"""进程内点「皮肤包」标签：页面真的切过去了吗？高亮跟不跟？"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ML_QUIET", "1")
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from PySide6.QtCore import QPoint, Qt                          # noqa: E402
from PySide6.QtTest import QTest                                # noqa: E402
from PySide6.QtWidgets import QApplication                      # noqa: E402

import uiqt.app as A                                            # noqa: E402
from core import config as core_config                          # noqa: E402

FAIL = []


def ck(name, ok, info=""):
    print(("  OK   " if ok else "  FAIL ") + name + (("  " + str(info)) if info else ""))
    if not ok:
        FAIL.append(name)


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    cfg = core_config.Config()
    cfg.load()
    A.init_root(cfg)
    win = A.ML(cfg)
    win.resize(1280, 820)
    win.show()
    app.processEvents()
    win.set_platform("bedrock")
    win.go(A.CONTENT_NAV)
    app.processEvents()
    win.content_tab("saves")
    app.processEvents()
    ck("初始在「世界」", win.content_stack.currentIndex() == 0, win.content_stack.currentIndex())
    ck("基岩下第四个标签是「皮肤包」", win.content_tabs[3].text() == "皮肤包",
       win.content_tabs[3].text())
    ck("基岩下「皮肤包」标签可点（以前被禁用）", win.content_tabs[3].isEnabled())

    b = win.content_tabs[3]
    QTest.mouseClick(b, Qt.LeftButton, Qt.NoModifier, QPoint(b.width() // 2, b.height() // 2))
    for _ in range(10):
        app.processEvents()
    ck("点一下「皮肤包」，页面切过去了", win.content_stack.currentIndex() == 3,
       win.content_stack.currentIndex())
    ck("高亮跟着走（accent）", b.style_kind == "accent",
       [t.style_kind for t in win.content_tabs])

    # 切回 Java：第四格变「光影」，仍然可点
    win.set_platform("java")
    app.processEvents()
    ck("切回 Java 第四个标签是「光影」", win.content_tabs[3].text() == "光影",
       win.content_tabs[3].text())
    ck("Java 下「光影」标签可点", win.content_tabs[3].isEnabled())
    win.close()
    print("\n结果：", "全部通过" if not FAIL else f"{len(FAIL)} 项失败")
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
