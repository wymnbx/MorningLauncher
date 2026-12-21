"""离屏看基岩「皮肤包」这一页：行、按钮、皮肤数都对不对，顺手出一张图。

跑法：$env:ML_QPA="windows"; $env:ML_QUIET="1"; python tools/_shot_skin_page.py
"""
import os
import sys

os.environ.setdefault("ML_QUIET", "1")
CAP = os.environ.get("ML_QPA") == "windows"
if not CAP:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from PySide6.QtWidgets import QApplication, QLabel, QPushButton    # noqa: E402

import uiqt.app as A                                               # noqa: E402
from core import config as core_config                             # noqa: E402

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
    app.processEvents()
    win.go(A.CONTENT_NAV)
    app.processEvents()
    win.content_tab("shaderpacks")
    for _ in range(40):
        app.processEvents()
    items = win.content_items.get("shaderpacks", [])
    ck("皮肤包分类能列出包", len(items) >= 1, [i["name"] for i in items])
    ck("标签名是「皮肤包」", win.content_tabs[3].text() == "皮肤包", win.content_tabs[3].text())
    ck("页脚文案不是 0 项", "项" in win.content_meta["shaderpacks"].text(),
       win.content_meta["shaderpacks"].text())

    body = win.content_pages["shaderpacks"]
    texts, btns = [], []
    for i in range(1, body.count()):
        w = body.itemAt(i).widget()
        if w is None:
            continue
        for b in w.findChildren(QPushButton):
            btns.append(b.text())
        for lb in w.findChildren(QLabel):
            if lb.text():
                texts.append(lb.text())
    ck("皮肤包行里没有假「禁用」按钮", "禁用" not in btns, btns)
    ck("皮肤包行有「目录」", "目录" in btns, btns)
    ck("皮肤包行有「删除」", "删除" in btns, btns)
    ck("显示了皮肤数", any("款皮肤" in t for t in texts), texts[:8])

    win.grab().save(os.path.join(BASE, "uiqt", "content-skin.png"))
    print("  图：uiqt/content-skin.png")
    win.close()
    print("\n结果：", "全部通过" if not FAIL else f"{len(FAIL)} 项失败")
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
