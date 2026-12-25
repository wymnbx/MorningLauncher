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
print("贴图:", v.tex.jar_path if v.tex else None)
print("模式初始:", v.mode, mp._mode, "| 模式按钮:", {k: b.isChecked() for k, b in mp.mode_btns.items()})
print("模式框可见:", mp.mode_box.isVisible(), mp.mode_box.geometry().getRect())

# 测一次绘制耗时
t0 = time.time()
for _ in range(5):
    v.repaint()
print("单帧 repaint ≈ %.1f ms" % ((time.time() - t0) / 5 * 1000))

# 切俯视
mp.set_mode("top")
for _ in range(10): app.processEvents(); time.sleep(0.02)
print("切后模式:", v.mode, mp._mode, mp.mode_btns["top"].isChecked(), mp.mode_btns["layer"].isChecked())
print("Y 输入禁用:", not mp.sp_y.isEnabled())
# 俯视下的表面方块 & 高度
x, z = int(v.vx) + 5, int(v.vz) + 5
ty, tb = v.top_cell(x, z)
print("列", (x, z), "表面:", ty, tb, ME.block_label(tb) if tb else None)
# 吸管：吸表面
mp.set_tool("pick")
before = mp._block
QTest.mouseClick(v, Qt.LeftButton, Qt.NoModifier, v.rect().center())
for _ in range(10): app.processEvents(); time.sleep(0.02)
print("俯视吸管:", before, "->", mp._block)
# 画笔：改表面
mp.set_tool("brush"); mp._set_current_block("minecraft:gold_block")
cx, cz = int(v.vx) + 3, int(v.vz) + 3
ty0, tb0 = v.top_cell(cx, cz)
v._brush_at(cx, cz)
ty1, tb1 = v.top_cell(cx, cz)
print("俯视画笔：", ty0, tb0, "->", ty1, tb1)
print("同层 Y 未变（画笔没写到当前 Y 层）:", v.y)
# 选区整列填充
mp.view.selection = (cx, cz, cx + 2, cz + 1)
ys = mp._sel_ys()
print("选区层数:", len(ys), ys[0], ys[-1])
mp.view.selection = (cx, cz, cx + 2, cz + 1)
t0 = time.time()
mp.fill_selection()
print("整列填充耗时 %.2f s" % (time.time() - t0), "|", mp.lbl_msg.text())
print("柱子中间 Y=0 现在是:", ME.block_label(v.session.get_block(cx, 0, cz)))
print("最底层 Y=-64:", ME.block_label(v.session.get_block(cx, v.session.y_min, cz)))
v.session.undo(); v.session.undo()
win.close()
