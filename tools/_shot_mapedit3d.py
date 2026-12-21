"""截地图编辑器 3D 版的图（真窗口，中文才不是方框）。

跑法：$env:ML_SHOT_REAL="1"; py -3 tools\\_shot_mapedit3d.py
输出：uiqt/me3d1.png（世界列表 + 游戏下拉）、me3d2.png（3D 刚打开）、
      me3d3.png（3D 里点着放了几块）、me3d4.png（切回 2D 还是原来那套）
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


def click(widget, x, y):
    send_mouse(widget, QEvent.MouseButtonPress, x, y, Qt.LeftButton, Qt.LeftButton)
    send_mouse(widget, QEvent.MouseButtonRelease, x, y, Qt.LeftButton, Qt.NoButton)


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
    tmp = tempfile.mkdtemp(prefix="ml_shot_me3d_")
    bsaves = os.path.join(tmp, "minecraftWorlds")
    src = os.path.join(real_bed, "QiaMY-+16b8=")
    have = os.path.isdir(os.path.join(src, "db"))
    if have:
        shutil.copytree(src, os.path.join(bsaves, "QiaMY-+16b8="))

    def fake_folders():
        return {"saves": bsaves, "platform": "bedrock", "mods": "", "resourcepacks": "",
                "shaderpacks": "", "root": ""}

    real_folders = win._content_folders
    win._content_folders = fake_folders
    try:
        win.go(A.EXTRAS_NAV)
        QTest.qWait(500)
        win.extras_page.open_feature("mapedit")
        QTest.qWait(1300)
        mp = win.extras_page.mapedit_page
        win.grab().save(os.path.join(BASE, "uiqt", "me3d1.png"))      # 列表 + 游戏下拉

        if mp.world_list:
            mp.open_world(mp.world_list[0])
            QTest.qWait(1200)
            mp.switch_view("3d")
            QTest.qWait(1400)
            win.grab().save(os.path.join(BASE, "uiqt", "me3d2.png"))  # 3D
            v3 = mp.view3d
            v3.reset_cam()
            QTest.qWait(200)
            cx, cy = v3.width() * 0.5, v3.height() * 0.52
            mp._set_current_block("minecraft:diamond_block")
            mp.set_tool("brush")
            drag(v3, (cx, cy), (cx + 70, cy + 26), steps=7)
            mp._set_current_block("minecraft:gold_block")
            drag(v3, (cx - 30, cy + 10), (cx + 20, cy - 10), steps=5)
            send_mouse(v3, QEvent.MouseMove, cx + 30, cy + 14, Qt.NoButton, Qt.NoButton)
            QTest.qWait(700)
            win.grab().save(os.path.join(BASE, "uiqt", "me3d3.png"))  # 3D 里改过
            mp.switch_view("2d")
            QTest.qWait(900)
            win.grab().save(os.path.join(BASE, "uiqt", "me3d4.png"))  # 切回 2D
        print("OK me3d1.png me3d2.png me3d3.png me3d4.png")
    finally:
        win._content_folders = real_folders
        win.close()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
