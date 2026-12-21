"""真机抓「全部版本」小窗：验证不再是纯黑不透明，浅色/深色两套都跟主题。"""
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
src["platform"] = "java"
tmp = os.path.join(BASE, "uiqt", "tmpcfg_dlg_shot.json")
with open(tmp, "w", encoding="utf-8") as f:
    json.dump(src, f, ensure_ascii=False)

ROWS = [
    {"label": "0.169.4+26.4.1", "game_versions": ["26.4.1-rc-1", "26.4"], "loaders": ["fabric"],
     "size": 1800000, "url": "x"},
    {"label": "0.169.4+26.4", "game_versions": ["26.4"], "loaders": ["fabric"],
     "size": 1800000, "url": "x"},
    {"label": "0.161.2+26.2", "game_versions": ["26.2"], "loaders": ["fabric"],
     "size": 2500000, "url": "x"},
    {"label": "0.155.5+26.1.2", "game_versions": ["26.1.2", "26.1.1", "26.1"], "loaders": ["fabric"],
     "size": 2400000, "url": "x"},
]

qapp = QApplication(sys.argv)
cfg = core_config.Config(tmp)
win = A.ML(cfg)
win.resize(1280, 820)
win.show()
A.VersionDialog._load = lambda self: None     # 不动网络，只喂假数据看外观
dlg = A.VersionDialog(win, "fabric-api", "Fabric API", "mod",
                      games=["1.14", "1.14.1", "1.14.2", "1.14.3"])
dlg.fill(ROWS)
dlg.show_centered()
for _ in range(8):
    qapp.processEvents()
dlg.grab().save(os.path.join(BASE, "uiqt", "qt-dialog-light.png"))

win.cfg.set("theme_mode", "dark")
win.pal = dict(A.DARK)
win.apply_all()
dlg.card.restyle()
dlg.fill(ROWS)
for _ in range(8):
    qapp.processEvents()
dlg.grab().save(os.path.join(BASE, "uiqt", "qt-dialog-dark.png"))

# 整屏合成图，能看出到底透不透明
screen = QApplication.primaryScreen()
screen.grabWindow(0).save(os.path.join(BASE, "uiqt", "qt-dialog-screen.png"))
print("ok", dlg.width(), dlg.height())
