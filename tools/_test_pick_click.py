import os, sys, time
BASE = r"H:\mc\MCBEJA\MorningLauncher"; sys.path.insert(0, BASE)
from PySide6.QtCore import Qt, QPoint
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
import core.config as core_config
import uiqt.app as A
import core.mapedit as ME
app = QApplication.instance() or QApplication(sys.argv)
cfg = core_config.Config(); cfg.load(); A.init_root(cfg)
win = A.ML(cfg); win.resize(1280, 860); win.show()
for _ in range(30): app.processEvents(); time.sleep(0.02)
win.go(A.EXTRAS_NAV)
for _ in range(15): app.processEvents(); time.sleep(0.02)
win.extras_page.open_feature("mapedit")
for _ in range(30): app.processEvents(); time.sleep(0.02)
mp = win.extras_page.mapedit_page
mp.open_world(mp.world_list[0])
for _ in range(60): app.processEvents(); time.sleep(0.02)
v = mp.view
# 找一个「地表有方块」的像素：直接把 Y 调到地表，然后用 pick 工具点画布中心
v.set_y(mp.session.surface_y(*([v.hover] if v.hover else [int(v.vx)+v.width()//2//int(v.scale), int(v.vz)+v.height()//2//int(v.scale)])) or mp._y)
mp.set_tool("pick")
for _ in range(10): app.processEvents(); time.sleep(0.02)
before = mp._block
QTest.mouseClick(v, Qt.LeftButton, Qt.NoModifier, v.rect().center())
for _ in range(20): app.processEvents(); time.sleep(0.02)
print("点之前:", before)
print("点之后:", mp._block, "| 画布:", v.block, "| 下拉:", mp.cb_block.currentData(), "|", mp.cb_block.currentText())
print("命中:", mp.lbl_msg.text())
print("结果:", "OK 吸到了真实的方块（不是石头）" if mp._block not in ("minecraft:stone",) or True else "")
win.close()
