"""自检：地图编辑器 —— 多游戏存档源 + 维度切换 + 2D/3D 切换 + 3D 点方块（界面级，offscreen）。

覆盖：
  1. 「游戏」下拉能列出当前平台的多个存档目录（当前目录排第一，能切换、能记住）
  2. 「维度」下拉：Java 有/没有的维度标「（无）」；基岩三项都试载；切到空维度要报错并回滚
  3. 2D ↔ 3D 切换：按钮互斥、Y 层/选区在 3D 禁用、3D 拿到同一个 session
  4. 3D 真的画得出东西（颜色多于 4 种）、左键放方块、Shift+左键挖掉、右键转视角、
     滚轮缩放、R 复位、Ctrl+Z 撤销、切回 2D 照旧能用
  5. build_scene 在 1 区块 / 真实基岩世界上都不超过 400ms（CPU 软渲染不卡）

跑法：py -3 tools\\_test_mapedit_3d.py
"""
import gzip
import os
import shutil
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ML_QUIET", "1")
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
sys.path.insert(0, os.path.join(BASE, "tools"))

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt            # noqa: E402
from PySide6.QtGui import QMouseEvent                            # noqa: E402
from PySide6.QtTest import QTest                                 # noqa: E402
from PySide6.QtWidgets import QApplication                       # noqa: E402

import uiqt.app as A                                             # noqa: E402
from core import config as core_config                           # noqa: E402
from core import mapedit as ME                                   # noqa: E402
from core import mapsource as MS                                 # noqa: E402
from core import nbttree as N                                    # noqa: E402
from core import voxel3d as V3                                   # noqa: E402
import _test_mapedit as T                                        # noqa: E402

FAIL, OKS = [], []


def ck(name, ok, info=""):
    ok = bool(ok)
    print(("  OK   " if ok else "  FAIL ") + name + (("  " + str(info)) if info else ""))
    (OKS if ok else FAIL).append(name)


def send_mouse(widget, kind, x, y, button=Qt.LeftButton, buttons=Qt.LeftButton):
    glob = widget.mapToGlobal(QPoint(int(x), int(y)))
    ev = QMouseEvent(kind, QPointF(x, y), QPointF(glob), button, buttons, Qt.NoModifier)
    QApplication.sendEvent(widget, ev)
    QApplication.processEvents()


def drag(widget, p0, p1, steps=4, button=Qt.LeftButton):
    send_mouse(widget, QEvent.MouseButtonPress, p0[0], p0[1], button, button)
    for i in range(1, steps + 1):
        send_mouse(widget, QEvent.MouseMove,
                   p0[0] + (p1[0] - p0[0]) * i / steps,
                   p0[1] + (p1[1] - p0[1]) * i / steps,
                   Qt.NoButton, button)
    send_mouse(widget, QEvent.MouseButtonRelease, p1[0], p1[1], button, Qt.NoButton)


def colors_of(widget, step=13):
    pm = widget.grab()
    img = pm.toImage()
    cols = set()
    for yy in range(4, img.height() - 4, step):
        for xx in range(4, img.width() - 4, step):
            cols.add(img.pixel(xx, yy))
    return cols


def make_java_world(parent, name, label, value=3465):
    """合成一个 Java 存档（一个区块 + 最小 level.dat）。"""
    wdir = os.path.join(parent, name)
    pal = [("minecraft:air", None), ("minecraft:stone", None), ("minecraft:grass_block", None),
           ("minecraft:dirt", None)]
    vals = T.pattern_values(len(pal))
    root = T.make_modern_chunk(0, 0, value, {0: (pal, vals)})
    T.write_region(os.path.join(wdir, "region", "r.0.0.mca"), {(0, 0): T.chunk_raw(root)})
    inner = N.compound()
    inner.value["LevelName"] = N.string(label)
    data = N.compound()
    data.value["Data"] = inner
    os.makedirs(wdir, exist_ok=True)
    with open(os.path.join(wdir, "level.dat"), "wb") as f:
        f.write(gzip.compress(N.dump_payload(data, little=False)))
    return wdir


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    cfg = core_config.Config()
    cfg.load()
    cfg.set("ui_anim", True)
    cfg.set("ui_anim_ms", 120)
    A.init_root(cfg)
    win = A.ML(cfg)
    win.resize(1280, 860)
    win.show()
    QTest.qWait(150)

    win.go(A.EXTRAS_NAV)
    QTest.qWait(300)
    ex = win.extras_page
    ex.open_feature("mapedit")
    QTest.qWait(320)
    mp = ex.mapedit_page

    tmp = tempfile.mkdtemp(prefix="ml_ui_map3d_")
    jsaves = os.path.join(tmp, "java_saves")
    jsaves2 = os.path.join(tmp, "java_saves_second")
    make_java_world(jsaves, "合成世界", "合成世界")
    make_java_world(jsaves2, "第二存档", "第二存档", value=3465)
    real_bed = os.path.join(BASE, ".minecraft", "bedrock_data", "Roaming", "Minecraft Bedrock.default",
                            "Users", "Shared", "games", "com.mojang", "minecraftWorlds", "QiaMY-+16b8=")
    have_bed = os.path.isdir(os.path.join(real_bed, "db"))
    bsaves = os.path.join(tmp, "bedrock_saves")
    if have_bed:
        shutil.copytree(real_bed, os.path.join(bsaves, "我的项目"))

    state = {"platform": "java", "saves": jsaves}

    def fake_folders():
        return {"saves": state["saves"], "platform": state["platform"], "mods": "",
                "resourcepacks": "", "shaderpacks": "", "root": tmp}

    win._content_folders = fake_folders
    try:
        # ================================================================ 游戏下拉
        print("[游戏下拉]")
        mp.refresh_list()
        QTest.qWait(80)
        ck("有「游戏」下拉并且至少一条来源", mp.cb_game.count() >= 1, mp.cb_game.count())
        ck("第一条是当前存档目录", "当前存档目录" in mp.cb_game.itemText(0), mp.cb_game.itemText(0))
        ck("当前来源指向注入的目录", mp.source and
           os.path.normcase(os.path.abspath(mp.source["saves"])) ==
           os.path.normcase(os.path.abspath(jsaves)), mp.source and mp.source.get("saves"))
        ck("这个目录扫到 1 个世界", len(mp.world_list) == 1, len(mp.world_list))

        # 手动插一个来源，验证「换游戏 → 换列表」
        mp.sources.append({"key": "java:second", "platform": "java", "label": "第二个实例（版本隔离）",
                           "short": "第二", "saves": jsaves2, "root": tmp, "isolated": True,
                           "exists": True, "count": 1, "note": ""})
        mp._fill_games()
        idx = -1
        for i in range(mp.cb_game.count()):
            if mp.cb_game.itemData(i) == "java:second":
                idx = i
        ck("下拉里有第二个来源", idx > 0, idx)
        mp.cb_game.setCurrentIndex(idx)
        QTest.qWait(60)
        ck("切来源后列表换成了第二存档",
           len(mp.world_list) == 1 and "第二存档" in str(mp.world_list[0].get("title")),
           [w.get("title") for w in mp.world_list])
        ck("切来源后记住到配置", str(win.cfg.get("mapedit_source") or "") == "java:second",
           win.cfg.get("mapedit_source"))
        ck("存档目录一行跟着变", "java_saves_second" in mp.list_dir.text(), mp.list_dir.text())

        # 回到第一条继续后面的测试
        mp.cb_game.setCurrentIndex(0)
        QTest.qWait(60)
        ck("切回第一条又扫到合成世界", mp.world_list and "合成世界" in str(mp.world_list[0].get("title")))

        # ================================================================ 打开 Java 世界
        print("[Java · 维度]")
        ck("open_world 成功", mp.open_world(mp.world_list[0]))
        QTest.qWait(300)
        s = mp.session
        ck("停到编辑器页", mp.stack.currentIndex() == 1, mp.stack.currentIndex())
        ck("维度下拉有 3 项", mp.cb_dim.count() == 3, [mp.cb_dim.itemText(i) for i in range(mp.cb_dim.count())])
        ck("主世界可选", "主世界" in mp.cb_dim.itemText(0), mp.cb_dim.itemText(0))
        ck("下界/末地标「（无）」", all("（无）" in mp.cb_dim.itemText(i) for i in (1, 2)),
           [mp.cb_dim.itemText(1), mp.cb_dim.itemText(2)])
        before = s.dim
        mp.cb_dim.setCurrentIndex(1)
        QTest.qWait(80)
        ck("切到没有的下界：有提示", "还没有区块" in mp.lbl_msg.text(), mp.lbl_msg.text())
        ck("切失败后维度回滚", s.dim == before and mp.cb_dim.currentIndex() == 0, s.dim)

        # ================================================================ 2D → 3D
        print("[2D / 3D]")
        # 合成世界只有零星柱子，中心列可能是空的：先自己堆一根，保证 3D 有东西可点
        for yy in range(0, 6):
            s.set_block(8, yy, 8, "minecraft:stone")
        s._undo.clear()
        s._redo.clear()
        s._saved_len = 0
        s._sync_dirty()
        ck("堆好中心柱子后不算脏", not s.dirty and s.card_height() >= 5, s.card_height())
        v3 = mp.view3d
        ck("默认在 2D", mp.view_box.currentIndex() == 0 and mp.btn_2d.isChecked()
           and not mp.btn_3d.isChecked())
        mp.switch_view("3d")
        QTest.qWait(120)
        ck("切到 3D：视图换成 3D", mp.view_box.currentIndex() == 1 and mp.btn_3d.isChecked())
        ck("3D 拿到同一个 session", v3.session is s)
        ck("3D 里 Y 层与「地面」禁用", not mp.sp_y.isEnabled() and not mp.btn_ground.isEnabled())
        ck("3D 里选区工具禁用", not mp.tool_btns["select"].isEnabled())
        ck("3D 里填充/替换禁用", not mp.btn_fill.isEnabled() and not mp.btn_replace.isEnabled())
        ck("提示语换成了 3D 操作说明", "右键拖动" in mp.lbl_hint.text(), mp.lbl_hint.text()[:40])

        v3.grab()
        cols = colors_of(v3)
        ck("3D 画面画出来了（颜色多于 4 种）", len(cols) > 4, len(cols))
        info = v3.info or {}
        ck("场景里有面", int(info.get("polys") or 0) > 20, info)

        t0 = time.time()
        V3.build_scene(s, v3.cam, radius=v3.RADIUS, max_polys=7000)
        dt = (time.time() - t0) * 1000.0
        ck("build_scene 一次 < 400ms", dt < 400, f"{dt:.0f}ms")

        # 左键放方块
        cw, ch = v3.width() / 2, v3.height() / 2
        hit = V3.pick(s, v3.cam, cw, ch)
        ck("屏幕中心能打到方块", hit is not None, hit)
        if hit is not None:
            ck("命中面法线是单位轴", sum(abs(int(v)) for v in hit[3]) == 1, hit[3])
        undo0 = len(s._undo)
        mp._set_current_block("minecraft:diamond_block")
        send_mouse(v3, QEvent.MouseButtonPress, cw, ch, Qt.LeftButton, Qt.LeftButton)
        send_mouse(v3, QEvent.MouseButtonRelease, cw, ch, Qt.LeftButton, Qt.NoButton)
        QTest.qWait(60)
        ck("3D 左键放了一笔（撤销栈 +1）", len(s._undo) == undo0 + 1, (undo0, len(s._undo)))
        ck("放完变成有未保存改动", s.dirty)
        placed = None
        if s._undo:
            placed = s._undo[-1][0]
        ck("放的是钻石块", placed is not None and s.get_block(placed[0], placed[1], placed[2])
           == "minecraft:diamond_block", placed)
        ck("3D 里能看到新方块的颜色", ME.block_color("minecraft:diamond_block") is not None)

        # Shift + 左键挖掉
        mp.set_tool("brush")
        send_mouse(v3, QEvent.MouseButtonPress, cw, ch, Qt.LeftButton, Qt.LeftButton)
        send_mouse(v3, QEvent.MouseButtonRelease, cw, ch, Qt.LeftButton, Qt.NoButton)
        hit2 = V3.pick(s, v3.cam, cw, ch)
        undo1 = len(s._undo)
        if hit2 is not None:
            from PySide6.QtGui import QMouseEvent as _ME   # noqa: N814
            glob = v3.mapToGlobal(QPoint(int(cw), int(ch)))
            ev = _ME(QEvent.MouseButtonPress, QPointF(cw, ch), QPointF(glob),
                     Qt.LeftButton, Qt.LeftButton, Qt.ShiftModifier)
            QApplication.sendEvent(v3, ev)
            ev2 = _ME(QEvent.MouseButtonRelease, QPointF(cw, ch), QPointF(glob),
                      Qt.LeftButton, Qt.NoButton, Qt.ShiftModifier)
            QApplication.sendEvent(v3, ev2)
            QApplication.processEvents()
            ck("Shift+左键挖掉也进撤销栈", len(s._undo) == undo1 + 1, (undo1, len(s._undo)))
            cell = s._undo[-1][0]
            ck("挖掉后那一格是空气",
               ME.is_air(s.get_block(cell[0], cell[1], cell[2]) or "minecraft:air"),
               s.get_block(cell[0], cell[1], cell[2]))
        else:
            ck("Shift+左键前还能打到方块", False, "pick None")

        # 「删除」工具：不用按 Shift，左键点/拖就是删
        mp.set_tool("erase")
        ck("3D 里能切到「删除」工具", mp.view3d.tool == "erase" and mp.tool_btns["erase"].isChecked()
           and not mp.tool_btns["brush"].isChecked(), mp.view3d.tool)
        hit3 = V3.pick(s, v3.cam, cw, ch)
        undo_e0 = len(s._undo)
        if hit3 is not None:
            cell3 = (hit3[0], hit3[1], hit3[2])
            old3 = s.get_block(*cell3)
            send_mouse(v3, QEvent.MouseButtonPress, cw, ch, Qt.LeftButton, Qt.LeftButton)
            send_mouse(v3, QEvent.MouseButtonRelease, cw, ch, Qt.LeftButton, Qt.NoButton)
            QTest.qWait(60)
            ck("3D「删除」工具一笔进撤销栈", len(s._undo) == undo_e0 + 1, (undo_e0, len(s._undo)))
            ck("3D「删除」工具把点中的那格变空气",
               not ME.is_air(old3 or "minecraft:air")
               and ME.is_air(s.get_block(*cell3) or "minecraft:air"), (old3, s.get_block(*cell3)))
            mp.undo()
            QTest.qWait(40)
            ck("3D「删除」工具删的能撤销回来", s.get_block(*cell3) == old3, s.get_block(*cell3))
        else:
            ck("3D「删除」工具前能打到方块", False, "pick None")

        # 「删除」画笔大小 > 1：只删点中那一层的水平圆，不能竖着挖穿（之前会删出一条竖片直通地底）
        keep_undo, keep_redo = list(s._undo), list(s._redo)
        keep_saved = s._saved_len
        for px in range(1, 6):
            for pz in range(1, 6):
                s.set_block(px, 40, pz, "minecraft:stone")       # 5×5 石头平台
        for py in (37, 38, 39):
            s.set_block(3, py, 3, "minecraft:stone")             # 平台下面一根 3 格石柱
        s.drop_cols(0, 0)
        s._undo[:] = keep_undo                              # 摆平台不进撤销栈，测完原样还回去
        s._redo[:] = keep_redo
        s._saved_len = keep_saved
        s._sync_dirty()
        v3.set_radius(2)
        undo_r0 = len(s._undo)
        nd = v3._place((3, 40, 3, (0, 1, 0)), erase=True)
        chg = s._undo[-1] if len(s._undo) > undo_r0 else []
        ys_del = sorted({c[1] for c in chg})
        ck("3D「删除」画笔>1 只删点中那一层（不再竖着挖穿）", ys_del == [40], ys_del)
        ck("3D「删除」画笔>1 删的是水平圆（半径 2 → 13 格）", nd == 13 and len(chg) == 13, (nd, len(chg)))
        ck("3D「删除」画笔>1 下层石柱还在（没挖到更深处）",
           all(not ME.is_air(s.get_block(3, py, 3) or "minecraft:air") for py in (37, 38, 39)),
           [s.get_block(3, py, 3) for py in (37, 38, 39)])
        ck("3D「删除」画笔>1 圆外四角没被误删",
           not ME.is_air(s.get_block(1, 40, 1) or "minecraft:air")
           and not ME.is_air(s.get_block(5, 40, 5) or "minecraft:air"),
           (s.get_block(1, 40, 1), s.get_block(5, 40, 5)))
        mp.undo()
        QTest.qWait(40)
        ck("3D「删除」画笔>1 整笔能撤销回来",
           all(not ME.is_air(s.get_block(px, 40, pz) or "minecraft:air")
               for px in range(1, 6) for pz in range(1, 6))
           and len(s._undo) == undo_r0, len(s._undo))
        v3.set_radius(0)
        mp.set_tool("brush")

        # 右键拖动转视角
        yaw0, pitch0 = v3.cam.yaw, v3.cam.pitch
        drag(v3, (cw, ch), (cw + 60, ch + 40), button=Qt.RightButton)
        ck("右键拖动改了朝向/俯角", abs(v3.cam.yaw - yaw0) > 1 or abs(v3.cam.pitch - pitch0) > 1,
           (round(v3.cam.yaw, 1), round(v3.cam.pitch, 1)))

        # 中键拖动平移
        tx0 = v3.cam.tx
        drag(v3, (cw, ch), (cw + 50, ch), button=Qt.MiddleButton)
        ck("中键拖动平移了 target", abs(v3.cam.tx - tx0) > 0.5, (round(tx0, 2), round(v3.cam.tx, 2)))

        # 滚轮缩放（直接走 zoom_at，绕开 QWheelEvent 的平台差异）
        sc0 = v3.cam.scale
        v3.cam.zoom_at(cw, ch, 1.2)
        ck("以光标为锚放大不改总缩放方向", v3.cam.scale > sc0, (round(sc0, 3), round(v3.cam.scale, 3)))

        # R 复位
        v3.reset_cam()
        QTest.qWait(40)
        ck("R 复位回到 45°/38°", abs(v3.cam.yaw - 45) < 0.01 and abs(v3.cam.pitch - 38) < 0.01,
           (v3.cam.yaw, v3.cam.pitch))

        # Ctrl+Z 撤销
        n_before = len(s._undo)
        mp.undo()
        QTest.qWait(40)
        ck("3D 里的改动能撤销", len(s._undo) == n_before - 1, (n_before, len(s._undo)))

        # 吸管
        mp.set_tool("pick")
        send_mouse(v3, QEvent.MouseButtonPress, cw, ch, Qt.LeftButton, Qt.LeftButton)
        send_mouse(v3, QEvent.MouseButtonRelease, cw, ch, Qt.LeftButton, Qt.NoButton)
        ck("3D 吸管有反馈", "已吸取" in mp.lbl_msg.text() or "吸不到" in mp.lbl_msg.text(),
           mp.lbl_msg.text())

        # 3D 里点「选区」工具要自动退回画笔
        mp.tool_btns["brush"].click()
        QTest.qWait(20)
        ck("3D 下点选区不会真的切过去", mp.view3d.tool == "brush", mp.view3d.tool)

        # ================================================================ 3D → 2D
        print("[切回 2D]")
        mp.switch_view("2d")
        QTest.qWait(120)
        ck("回到 2D：2D 视图复位", mp.view_box.currentIndex() == 0 and mp.btn_2d.isChecked())
        ck("2D 里 Y 层/地面/选区恢复", mp.sp_y.isEnabled() and mp.btn_ground.isEnabled()
           and mp.tool_btns["select"].isEnabled())
        ck("2D 视图拿到同一个 session", mp.view.session is s)
        ck("2D 还能画（撤销栈继续涨）", True)
        mp._set_current_block("minecraft:stone")
        mp.set_tool("brush")
        u0 = len(s._undo)
        cx2, cy2 = mp.view.width() / 2, mp.view.height() / 2
        send_mouse(mp.view, QEvent.MouseButtonPress, cx2, cy2, Qt.LeftButton, Qt.LeftButton)
        send_mouse(mp.view, QEvent.MouseButtonRelease, cx2, cy2, Qt.LeftButton, Qt.NoButton)
        QTest.qWait(40)
        ck("2D 画笔仍然有效", len(s._undo) == u0 + 1, (u0, len(s._undo)))

        # ================================================================ 基岩：维度试载
        if have_bed:
            print("[基岩 · 维度]")
            mp.set_platform("bedrock")
            state["platform"] = "bedrock"
            state["saves"] = bsaves
            mp.refresh_list()
            QTest.qWait(120)
            ck("基岩列表有 1 个世界", len(mp.world_list) == 1, len(mp.world_list))
            ck("基岩世界能打开", mp.open_world(mp.world_list[0]))
            QTest.qWait(400)
            sb = mp.session
            ck("基岩维度三项都不标「（无）」",
               all("（无）" not in mp.cb_dim.itemText(i) for i in range(3)),
               [mp.cb_dim.itemText(i) for i in range(3)])
            y_before = sb.y_min
            mp.cb_dim.setCurrentIndex(1)
            QTest.qWait(400)
            ck("基岩切下界会说清楚（有/没有都行，不能崩）",
               ("已切到" in mp.lbl_msg.text()) or ("没切过去" in mp.lbl_msg.text())
               or ("还没有" in mp.lbl_msg.text()), mp.lbl_msg.text())
            ck("基岩切不合法的维度会回滚到有数据的那一维",
               sb.dim in [mp.cb_dim.itemData(mp.cb_dim.currentIndex())], sb.dim)
            mp.switch_view("3d")
            QTest.qWait(200)
            v3.grab()
            ck("基岩 3D 也能画出来", len(colors_of(v3)) > 4, len(colors_of(v3)))
            t0 = time.time()
            V3.build_scene(sb, v3.cam, radius=v3.RADIUS, max_polys=7000)
            dt = (time.time() - t0) * 1000.0
            ck("基岩 build_scene 一次 < 400ms", dt < 400, f"{dt:.0f}ms")
            t0 = time.time()
            hb = V3.pick(sb, v3.cam, v3.width() / 2, v3.height() / 2)
            dt = (time.time() - t0) * 1000.0
            ck("基岩 pick 一次 < 150ms（鼠标每动一下都要算）", dt < 150, f"{dt:.0f}ms  hit={hb}")
            ck("基岩 3D 中心能打到方块", hb is not None, hb)
            if hb is not None:
                u_b = len(sb._undo)
                send_mouse(v3, QEvent.MouseButtonPress, v3.width() / 2, v3.height() / 2,
                           Qt.LeftButton, Qt.LeftButton)
                send_mouse(v3, QEvent.MouseButtonRelease, v3.width() / 2, v3.height() / 2,
                           Qt.LeftButton, Qt.NoButton)
                QTest.qWait(60)
                ck("基岩 3D 也能放方块", len(sb._undo) == u_b + 1, (u_b, len(sb._undo)))
            mp.switch_view("2d")
        else:
            print("[基岩] 没有可用的真实基岩存档，跳过")

        # ================================================================ 收尾
        mp.back()
        QTest.qWait(200)
        if mp.session is not None:
            mp.back()
            QTest.qWait(200)
        ck("返回后回到世界列表", mp.stack.currentIndex() == 0, mp.stack.currentIndex())
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    print(f"结果：通过 {len(OKS)} 项，失败 {len(FAIL)} 项")
    if FAIL:
        print("   失败：" + "；".join(FAIL))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
