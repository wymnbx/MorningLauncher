"""真窗口截图：基岩实例页的「版本隔离」开关 + 地图编辑器里按隔离找出来的实例存档。

跑法：Remove-Item Env:QT_QPA_PLATFORM; $env:ML_SHOT_REAL="1"; py -3 tools\\_shot_bediso.py
输出：uiqt/iso1.png（实例页详情）、uiqt/iso2.png（地图编辑器列表页）
只读：只截图，不改隔离开关 / 不碰存档。
"""
import os
import sys

os.environ.setdefault("ML_QUIET", "1")
if not os.environ.get("ML_SHOT_REAL"):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from PySide6.QtTest import QTest                                     # noqa: E402
from PySide6.QtWidgets import QApplication                           # noqa: E402

import uiqt.app as A                                                 # noqa: E402
from core import config as core_config                               # noqa: E402


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    cfg = core_config.Config()
    cfg.load()
    A.init_root(cfg)
    win = A.ML(cfg)
    win.resize(1280, 860)
    win.show()
    QTest.qWait(300)
    if getattr(win, "platform", "java") != "bedrock":
        win.set_platform("bedrock")
    win.go(1)                                 # 实例页
    win._refresh_instances()                  # 不等后台 scan，直接刷一遍
    QTest.qWait(900)
    win.grab().save(os.path.join(BASE, "uiqt", "iso1.png"))
    print("instance rows:", [(r.get("name"), r.get("isolated")) for r in getattr(win, "inst_data", [])])
    print("chk:", getattr(win, "bed_iso_chk", None) and win.bed_iso_chk.isChecked())

    win.go(A.EXTRAS_NAV)
    QTest.qWait(600)
    win.extras_page.open_feature("mapedit")
    QTest.qWait(1400)
    mp = win.extras_page.mapedit_page
    win.grab().save(os.path.join(BASE, "uiqt", "iso2.png"))
    print("combo items:")
    for i in range(mp.cb_game.count()):
        print("   ", mp.cb_game.itemText(i))
    print("picked:", mp.cb_game.currentText())
    print("dir:", mp.list_dir.text())
    print("worlds:", [w.get("name") for w in getattr(mp, "world_list", [])])
    win.close()


if __name__ == "__main__":
    main()