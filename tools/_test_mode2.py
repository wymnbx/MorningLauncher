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
s = v.session
print("世界高度范围:", s.y_min, s.y_max, "| 区块数", s.chunks_n)
mp.set_mode("top")
for _ in range(10): app.processEvents(); time.sleep(0.02)
# 用画布中心列（一定有地形）
cx, cz = v.block_at(v.rect().center())
ty, tb = v.top_cell(cx, cz)
print("中心列", (cx, cz), "表面:", ty, ME.block_label(tb) if tb else None)
# 画笔改表面
mp.set_tool("brush"); mp._set_current_block("minecraft:gold_block")
v._brush_at(cx, cz)
ty1, tb1 = v.top_cell(cx, cz)
print("俯视画笔后:", ty1, tb1, "| 该位置读回:", ME.block_label(s.get_block(cx, ty1, cz)))
# 吸管吸表面
mp.set_tool("pick")
before = mp._block
QTest.mouseClick(v, Qt.LeftButton, Qt.NoModifier, v.rect().center())
for _ in range(10): app.processEvents(); time.sleep(0.02)
print("俯视吸管:", before, "->", mp._block, "|", mp.lbl_msg.text())
# 整列填充
mp.view.selection = (cx, cz, cx + 1, cz + 1)
ys = mp._sel_ys()
print("选区层数:", len(ys), ys[0], ys[-1])
mp._set_current_block("minecraft:glass")
t0 = time.time(); mp.fill_selection()
print("整列填充 %.2f s" % (time.time() - t0), "|", mp.lbl_msg.text())
print("柱底 Y=%d:" % s.y_min, ME.block_label(s.get_block(cx, s.y_min, cz)))
print("柱顶 Y=%d:" % s.y_max, ME.block_label(s.get_block(cx, s.y_max, cz)))
# 回到普通模式，确认互斥
mp.set_mode("layer")
print("互斥:", {k: b.isChecked() for k, b in mp.mode_btns.items()}, "| Y 可用:", mp.sp_y.isEnabled(), "| view.mode:", v.mode)
for _ in range(3): v.session.undo()
win.close()
