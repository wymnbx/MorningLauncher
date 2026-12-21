"""离屏验证：小窗是玻璃样式（半透明、无系统边框、跟主题），不是纯黑实色。"""
import json
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ML_QUIET"] = "1"

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from core import config as core_config  # noqa: E402
from uiqt import app as A  # noqa: E402
from uiqt.wym_page import NbtDialog, PickerDialog  # noqa: E402

fail = 0


def ck(name, cond):
    global fail
    print(("[OK] " if cond else "[FAIL] ") + name)
    if not cond:
        fail += 1


with open(os.path.join(BASE, "config.json"), encoding="utf-8") as f:
    src = json.load(f)
src["glass_mode"] = "full"
src["bg_image"] = ""
tmp = os.path.join(BASE, "uiqt", "tmpcfg_dlg.json")
with open(tmp, "w", encoding="utf-8") as f:
    json.dump(src, f, ensure_ascii=False)

qapp = QApplication(sys.argv)
cfg = core_config.Config(tmp)
win = A.ML(cfg)
win.resize(1280, 820)
win.show()

A.VersionDialog._load = lambda self: None
dlg = A.VersionDialog(win, "fabric-api", "Fabric API", "mod", games=["1.14", "1.14.1"])
ck("全部版本窗是玻璃基类", isinstance(dlg, A.GlassDialog))
ck("背景透明（不再是一块实色）", dlg.testAttribute(Qt.WA_TranslucentBackground))
ck("没有系统边框", bool(dlg.windowFlags() & Qt.FramelessWindowHint))
ck("版心是 Card 外壳", isinstance(dlg.card, A.Card))
qss = dlg.card.styleSheet()
ck("卡片底色是 rgba（带透明度）", "rgba(" in qss)
alpha_part = qss.split("rgba(")[1].split(")")[0].split(",")[-1].strip()
ck("卡片不是全不透明", int(alpha_part) < 255)
ck("标题栏有关闭按钮", dlg.btn_x.text() == "×")
ck("标题写进自绘标题栏", "Fabric API" in dlg.title_lab.text())

ROWS = [{"label": "0.169.4+26.4", "game_versions": ["26.4"], "loaders": ["fabric"],
         "size": 1800000, "url": "x"},
        {"label": "0.161.2+26.2", "game_versions": ["26.2"], "loaders": ["fabric"],
         "size": 2500000, "url": "x"}]
dlg.fill(ROWS)
ck("填一次两行", len([w for w in dlg.host.findChildren(A.Card)]) == 2)
dlg.fill(ROWS)
qapp.processEvents()
ck("再填一次不叠行", len([w for w in dlg.host.findChildren(A.Card)]) == 2)
ck("版本数写在提示行", "共 2 个版本" in dlg.hint.text())

win.cfg.set("theme_mode", "dark")
win.pal = dict(A.DARK)
win.apply_all()
dlg.card.restyle()
ck("切深色后卡片仍透明", "rgba(" in dlg.card.styleSheet())
ck("切深色后标题字跟着变", dlg.title_lab.styleSheet() == "background: transparent; border: none;")

picker = PickerDialog(win, "挑物品", [("minecraft:diamond", "钻石"), ("minecraft:emerald", "绿宝石")])
ck("物品选择窗也是玻璃", isinstance(picker, A.GlassDialog)
   and picker.testAttribute(Qt.WA_TranslucentBackground))
ck("选择窗有搜索框", picker.search.placeholderText() != "")
nbt = NbtDialog(win, "je", "obj", "minecraft:diamond", {}, "NBT")
ck("NBT 窗也是玻璃", isinstance(nbt, A.GlassDialog)
   and nbt.testAttribute(Qt.WA_TranslucentBackground))
ck("NBT 窗有标签页", nbt.tab in [k for k, _ in __import__("core.wym", fromlist=["wym"]).nbt_tabs("je")])

win.cfg.set("theme_mode", "light")
win.pal = dict(A.LIGHT)
win.apply_all()
ck("切回浅色不崩", True)
print("FAIL=%d" % fail)
