# -*- coding: utf-8 -*-
"""「应用到游戏」按钮的自检：只在临时目录里跑，不碰真实存档、不真的敲键盘。"""
import json
import os
import shutil
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ML_QUIET", "1")
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from PySide6.QtWidgets import QApplication                        # noqa: E402
from PySide6.QtTest import QTest                                   # noqa: E402

import uiqt.app as A                                               # noqa: E402
from core import config as core_config                             # noqa: E402
from core import mcfunc, winkey                                    # noqa: E402

n_ok = n_bad = 0


def ck(name, cond, info=""):
    global n_ok, n_bad
    if cond:
        n_ok += 1
        print("  OK  ", name)
    else:
        n_bad += 1
        print("  FAIL", name, info)


app = QApplication.instance() or QApplication(sys.argv)
cfg = core_config.Config()
cfg.load()
A.init_root(cfg)
win = A.ML(cfg)
win.resize(1280, 860)
win.show()
QTest.qWait(250)
win.go(A.EXTRAS_NAV)
QTest.qWait(300)
win.extras_page.open_feature("mapedit")
QTest.qWait(700)

mp = win.extras_page.mapedit_page
ck("编辑器页有「应用到游戏」按钮", hasattr(mp, "btn_game"))
ck("按钮文字对", mp.btn_game.text() == "应用到游戏", mp.btn_game.text())

# 换平台后按钮应该禁用吗？不做强制，只检查它在
tmp = tempfile.mkdtemp(prefix="ml_apply_")
try:
    comj = os.path.join(tmp, "com.mojang")
    world = os.path.join(comj, "minecraftWorlds", "W1")
    os.makedirs(world)
    json.dump([], open(os.path.join(world, "world_behavior_packs.json"), "w"))

    if not mp.world_list:
        print("（这台机器上没有基岩存档，跳过界面联调）")
    else:
        mp.open_world(mp.world_list[0])
        QTest.qWait(600)
        s = mp.session
        ck("会话是基岩版", s is not None and s.platform == "bedrock")

        # 把会话指到临时世界，别动真实存档
        s.world_dir = world
        s.dirty = False
        s.changes = {(3, 70, 4): "minecraft:stone", (3, 71, 4): "minecraft:glass"}

        mp.apply_to_game()
        QTest.qWait(200)
        ck("首次会注册行为包并要求重进世界",
           "重进" in mp.lbl_msg.text(), mp.lbl_msg.text())
        ck("世界配置里写进了包", mcfunc.is_registered(world) is True)
        ck("函数文件已生成", len(mcfunc.pending_files(world)) == 1,
           mcfunc.pending_files(world))

        # 第二次：已经注册过，会走发送流程；没开游戏 → 失败提示要给出
        real_find = winkey.find_window
        winkey.find_window = lambda: 0
        try:
            mp.apply_to_game()
            QTest.qWait(200)
        finally:
            winkey.find_window = real_find
        ck("游戏没开时给出失败提示", "没找到" in mp.lbl_msg.text(), mp.lbl_msg.text())
        ck("失败时改动还留着（可以再试）", len(s.changes) == 2, s.changes)

        # 模拟一次成功的发送：把发送函数换掉，检查命令内容
        seen = {}

        def fake_send(cmds, **kw):
            seen["cmds"] = list(cmds)
            return {"ok": True, "hwnd": 1, "sent": len(cmds), "error": ""}

        real_send = winkey.send_commands
        winkey.send_commands = fake_send
        try:
            mp.apply_to_game()
            QTest.qWait(200)
        finally:
            winkey.send_commands = real_send
        ck("先发 /reload", seen.get("cmds", [""])[0] == "/reload", seen.get("cmds"))
        ck("再发 function", any(c.startswith("/function ml/apply") for c in seen.get("cmds", [])),
           seen.get("cmds"))
        ck("成功后清空待刷列表", len(s.changes) == 0, s.changes)
        ck("成功后提示已刷进游戏", "刷进游戏" in mp.lbl_msg.text(), mp.lbl_msg.text())
finally:
    shutil.rmtree(tmp, ignore_errors=True)
    win.close()

print(f"\n结果：通过 {n_ok} 项，失败 {n_bad} 项")
sys.exit(1 if n_bad else 0)
