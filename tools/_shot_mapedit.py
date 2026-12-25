"""截三张地图编辑器的图（看排版 / 真实地形渲染）。

跑法：$env:ML_SHOT_REAL="1"; py -3 tools\\_shot_mapedit.py   （真窗口，中文才不是方框）
输出：uiqt/me1.png（世界列表）、uiqt/me2.png（编辑器刚打开）、uiqt/me3.png（选区 + 填充之后）
基岩存档用真实世界的临时副本，不碰原件。
"""
import os
import shutil
import sys
import tempfile

os.environ.setdefault("ML_QUIET", "1")
if not os.environ.get("ML_SHOT_REAL"):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt                # noqa: E402
from PySide6.QtGui import QMouseEvent                                # noqa: E402
from PySide6.QtTest import QTest                                     # noqa: E402
from PySide6.QtWidgets import QApplication                           # noqa: E402

import uiqt.app as A                                                 # noqa: E402
from core import config as core_config                               # noqa: E402


def send_mouse(widget, kind, x, y, button=Qt.LeftButton, buttons=Qt.LeftButton):
    glob = widget.mapToGlobal(QPoint(int(x), int(y)))
    ev = QMouseEvent(kind, QPointF(x, y), QPointF(glob), button, buttons, Qt.NoModifier)
    QApplication.sendEvent(widget, ev)
    QApplication.processEvents()


def drag(widget, p0, p1, steps=5, button=Qt.LeftButton):
    send_mouse(widget, QEvent.MouseButtonPress, p0[0], p0[1], button, button)
    for i in range(1, steps + 1):
        send_mouse(widget, QEvent.MouseMove, p0[0] + (p1[0] - p0[0]) * i / steps,
                   p0[1] + (p1[1] - p0[1]) * i / steps, Qt.NoButton, button)
    send_mouse(widget, QEvent.MouseButtonRelease, p1[0], p1[1], button, Qt.NoButton)


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    cfg = core_config.Config()
    cfg.load()
    A.init_root(cfg)
    win = A.ML(cfg)
    win.resize(1280, 860)
    win.show()
    QTest.qWait(250)

    real_bed = os.path.join(BASE, ".minecraft", "bedrock_data", "Roaming", "Minecraft Bedrock.default",
                            "Users", "Shared", "games", "com.mojang", "minecraftWorlds")
    tmp = tempfile.mkdtemp(prefix="ml_shot_me_")
    bsaves = os.path.join(tmp, "minecraftWorlds")
    src = os.path.join(real_bed, "QiaMY-+16b8=")
    have = os.path.isdir(os.path.join(src, "db"))
    if have:
        shutil.copytree(src, os.path.join(bsaves, "QiaMY-+16b8="))
    state = {"platform": "bedrock" if have else "java"}

    def fake_folders():
        return {"saves": bsaves, "platform": state["platform"], "mods": "", "resourcepacks": "",
                "shaderpacks": "", "root": ""}

    real_folders = win._content_folders
    win._content_folders = fake_folders
    try:
        win.go(A.EXTRAS_NAV)
        QTest.qWait(500)
        win.extras_page.open_feature("mapedit")
        QTest.qWait(1100)
        win.grab().save(os.path.join(BASE, "uiqt", "me1.png"))        # 世界列表

        mp = win.extras_page.mapedit_page
        if mp.world_list:
            mp.open_world(mp.world_list[0])
            QTest.qWait(1200)
            win.grab().save(os.path.join(BASE, "uiqt", "me2.png"))    # 编辑器刚打开
            v = mp.view
            cx, cy = v.width() * 0.45, v.height() * 0.45
            mp.set_tool("brush")
            mp._set_current_block("minecraft:oak_planks")
            drag(v, (cx, cy), (cx + 100, cy + 40), steps=8)           # 先画一条木板路
            mp.set_tool("select")
            drag(v, (cx - 20, cy - 10), (cx + 26, cy + 22))
            mp._set_current_block("minecraft:diamond_block")
            mp.fill_selection()
            send_mouse(v, QEvent.MouseMove, cx + 40, cy + 30, Qt.NoButton, Qt.NoButton)
            QTest.qWait(400)
            win.grab().save(os.path.join(BASE, "uiqt", "me3.png"))    # 选区 + 填充后

            # me4：透明/细线方块（红石线、玻璃、火把、灯笼、花盆、铁栏杆）看贴图
            gx = int(v.vx + (v.width() * 0.45) / v.scale)
            gz = int(v.vz + (v.height() * 0.45) / v.scale)
            ty = v.top_cell(gx, gz)[0]
            if ty is not None:
                for i, b in enumerate(("redstone_wire", "glass", "redstone_torch", "lantern",
                                       "flower_pot", "iron_bars")):
                    for k in range(7):
                        v.session.paint(gx + i * 2, gz + k, ty, "minecraft:" + b, 0)
                for i in range(6):
                    for k in range(7):
                        v.drop_cell_cache(gx + i * 2, gz + k)
                send_mouse(v, QEvent.MouseMove, cx + 40, cy + 30, Qt.NoButton, Qt.NoButton)
                QTest.qWait(400)
                win.grab().save(os.path.join(BASE, "uiqt", "me4.png"))
        print("OK me1.png me2.png me3.png me4.png")
    finally:
        win._content_folders = real_folders
        win.close()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()