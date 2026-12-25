import os, sys
BASE = r"H:\mc\MCBEJA\MorningLauncher"; sys.path.insert(0, BASE)
os.environ.pop("ML_SHOT_REAL", None)
from PySide6.QtWidgets import QApplication
import core.config as core_config
import uiqt.app as A
app = QApplication.instance() or QApplication(sys.argv)
cfg = core_config.Config(); cfg.load(); A.init_root(cfg)
win = A.ML(cfg); win.show()
win.go(A.EXTRAS_NAV)
win.extras_page.open_feature("mapedit")
mp = win.extras_page.mapedit_page
mp.open_world(mp.world_list[0])
bad = 0
for want in ("minecraft:command_block", "minecraft:gold_ore", "minecraft:red_wool",
             "minecraft:chain_command_block", "somemod:magic_block", "minecraft:netherite_block"):
    mp._on_picked(want)
    cb = mp.cb_block.currentData()
    ok = (mp._block == want and mp._view.block == want and cb == want
          and want in [v for v, _t in mp._filtered])
    text = mp.cb_block.currentText()
    print("OK " if ok else "FAIL", want, "| _block=", mp._block, "| 画布=", mp._view.block,
          "| 下拉=", cb, "|", text)
    if not ok: bad += 1
# 搜索框里还能找到命令方块
mp.ed_search.setText("命令方块"); mp._fill_block_combo()
hits = [v for v, _t in mp._filtered]
print("搜索「命令方块」→", hits)
# 吸空气不该覆盖当前方块
before = mp._block
mp._on_picked("minecraft:air")
print("吸空气后仍是", mp._block, before == mp._block)
print("失败", bad, "项")
win.close()
