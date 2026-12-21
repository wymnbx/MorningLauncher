"""带壁纸 + 深色两种状态下抓「额外功能」页的图，确认主题跟随。"""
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
src["platform"] = "bedrock"
tmp = os.path.join(BASE, "uiqt", "tmpcfg_wym_shot.json")
with open(tmp, "w", encoding="utf-8") as f:
    json.dump(src, f, ensure_ascii=False)

qapp = QApplication(sys.argv)
cfg = core_config.Config(tmp)
win = A.ML(cfg)
win.resize(1280, 820)
win.show()
win.go(A.EXTRAS_NAV)
page = win.pages["extras"]
for _ in range(5):
    qapp.processEvents()
win.grab().save(os.path.join(BASE, "uiqt", "qt-extras-wall.png"))

win.cfg.set("theme_mode", "dark")
win.pal = dict(A.DARK)
win.apply_all()
win.cfg.set("accent", "#7bdc6a")
win.pal["accent"] = "#7bdc6a"
win.apply_all()
for _ in range(5):
    qapp.processEvents()
win.grab().save(os.path.join(BASE, "uiqt", "qt-extras-dark.png"))
print("ok")

