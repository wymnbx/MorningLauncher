"""真机抓内容页：看实例下拉的排布，以及切换实例后列表是否跟着换。"""
import json
import os
import sys

os.environ["QT_QPA_PLATFORM"] = "windows"

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from PySide6.QtWidgets import QApplication  # noqa: E402

from core import config as core_config  # noqa: E402
from uiqt import app as A  # noqa: E402

with open(os.path.join(BASE, "config.json"), encoding="utf-8") as f:
    src = json.load(f)
src["bg_image"] = "H:/ddd/图片/2026-08-20_16.32.10.png"
src["glass_mode"] = "full"
src["bg_dim"] = 0
src["theme_mode"] = "light"
src["platform"] = "java"
tmp = os.path.join(BASE, "uiqt", "tmpcfg_content_shot.json")
with open(tmp, "w", encoding="utf-8") as f:
    json.dump(src, f, ensure_ascii=False)

qapp = QApplication(sys.argv)
cfg = core_config.Config(tmp)
win = A.ML(cfg)
win.resize(1280, 820)
win.show()
A.ML.load_hot = lambda self: None
win.scan()
import time  # noqa: E402
for _ in range(80):
    qapp.processEvents()
    if getattr(win, "inst_data", []):
        break
    time.sleep(0.1)
qapp.processEvents()

win.go(A.CONTENT_NAV)
win.content_tab("saves")
for _ in range(10):
    qapp.processEvents()
win.grab().save(os.path.join(BASE, "uiqt", "qt-content-inst.png"))
print("实例：", [win.content_combo.itemText(i) for i in range(win.content_combo.count())])
print("当前：", win.content_combo.currentData(), "｜副标题：", win.content_sub.text())
