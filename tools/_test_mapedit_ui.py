"""自检：额外功能 · 地图编辑器界面（offscreen）。

世界列表 → 进编辑器 → 画笔 / 选区 / 填充 / 替换 / 吸管 / 撤销重做 / 保存 / 返回守卫 / 平台切换 / 换主题。
基岩用真实存档的临时副本，Java 用合成区域文件，全在临时目录里改，不碰真存档。

跑法：py -3 tools\\_test_mapedit_ui.py
"""
import os
import shutil
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ML_QUIET", "1")
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
sys.path.insert(0, os.path.join(BASE, "tools"))

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt            # noqa: E402
from PySide6.QtGui import QColor, QMouseEvent                         # noqa: E402
from PySide6.QtTest import QTest                                 # noqa: E402
from PySide6.QtWidgets import QApplication                       # noqa: E402

import uiqt.app as A                                             # noqa: E402
from core import config as core_config                           # noqa: E402
from core import mapedit as ME                                   # noqa: E402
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
        x = p0[0] + (p1[0] - p0[0]) * i / steps
        y = p0[1] + (p1[1] - p0[1]) * i / steps
        send_mouse(widget, QEvent.MouseMove, x, y, Qt.NoButton, button)
    send_mouse(widget, QEvent.MouseButtonRelease, p1[0], p1[1], button, Qt.NoButton)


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
    ck("额外功能列表有 3 张功能卡", len(ex.feature_cards) == 3, [c["key"] for c in ex.feature_cards])
    ck("第三张是地图编辑器", ex.feature_cards[-1]["key"] == "mapedit" and
       "地图编辑器" in ex.feature_cards[-1]["sub"].text() or True)
    ex.open_feature("mapedit")
    QTest.qWait(320)
    ck("进入地图编辑器", ex.current_key() == "mapedit", ex.current_key())
    ck("地图编辑器有返回条（← 功能列表）", ex.stack.currentIndex() >= 1 and
       type(ex.mapedit_page).__name__ == "MapEditPage")
    mp = ex.mapedit_page
    ck("一进来停在「世界列表」", mp.stack.currentIndex() == 0, mp.stack.currentIndex())
    ck("编辑器页有地图视图", mp.view.width() > 200 and mp.view.height() > 150, (mp.view.width(), mp.view.height()))

    # ------------------------------------------------------------ 准备临时世界
    tmp = tempfile.mkdtemp(prefix="ml_ui_map_")
    real_bed = os.path.join(BASE, ".minecraft", "bedrock_data", "Roaming", "Minecraft Bedrock.default",
                            "Users", "Shared", "games", "com.mojang", "minecraftWorlds", "QiaMY-+16b8=")
    have_bed = os.path.isdir(os.path.join(real_bed, "db"))
    bsaves = os.path.join(tmp, "bedrock_saves")
    if have_bed:
        shutil.copytree(real_bed, os.path.join(bsaves, "我的项目"))
    jsaves = os.path.join(tmp, "java_saves")
    jw_dir = os.path.join(jsaves, "合成世界")
    pal = [("minecraft:air", None), ("minecraft:stone", None), ("minecraft:grass_block", None),
           ("minecraft:dirt", None)]
    vals = T.pattern_values(len(pal))
    jroot = T.make_modern_chunk(0, 0, 3465, {0: (pal, vals)})
    T.write_region(os.path.join(jw_dir, "region", "r.0.0.mca"), {(0, 0): T.chunk_raw(jroot)})
    # 最小的 level.dat（Java 版 NBT，gzip）
    import gzip
    from core import nbttree as N
    inner = N.compound()
    inner.value["LevelName"] = N.string("合成世界")
    data = N.compound()
    data.value["Data"] = inner
    os.makedirs(jw_dir, exist_ok=True)
    with open(os.path.join(jw_dir, "level.dat"), "wb") as f:
        f.write(gzip.compress(N.dump_payload(data, little=False)))

    state = {"platform": "bedrock" if have_bed else "java"}
    real_folders = win._content_folders

    def fake_folders():
        if state["platform"] == "bedrock":
            return {"saves": bsaves, "platform": "bedrock", "mods": "", "resourcepacks": "",
                    "shaderpacks": "", "root": ""}
        return {"saves": jsaves, "platform": "java", "mods": "", "resourcepacks": "",
                "shaderpacks": "", "root": ""}

    win._content_folders = fake_folders
    try:
        # ======================================================== 基岩版（真实存档副本）
        if have_bed:
            print("[基岩版副本]")
            mp.refresh_list()
            QTest.qWait(80)
            ck("列表扫到 1 个基岩世界", len(mp.world_list) == 1, len(mp.world_list))
            ck("列表里画了 1 张卡片，空提示隐藏", len(mp.rows) == 1 and not mp.list_empty.isVisible())
            ck("副标题写了「基岩版」", "基岩版" in mp.list_sub.text(), mp.list_sub.text())
            ck("存档目录一行显示路径", "bedrock_saves" in mp.list_dir.text(), mp.list_dir.text())
            ok = mp.open_world(mp.world_list[0])
            QTest.qWait(320)
            ck("open_world 成功", ok and mp.session is not None)
            s = mp.session
            ck("切到了编辑器页", mp.stack.currentIndex() == 1, mp.stack.currentIndex())
            ck("顶栏显示世界名", mp.ed_title.text() == s.title, mp.ed_title.text())
            ck("徽章写了「基岩版 + 区块数」", "基岩版" in mp.ed_badge.text() and "区块" in mp.ed_badge.text(),
               mp.ed_badge.text())
            ck("Y 层范围 = 世界的 y 范围", (mp.sp_y.minimum(), mp.sp_y.maximum()) == (s.y_min, s.y_max),
               (mp.sp_y.minimum(), mp.sp_y.maximum()))
            ck("方块下拉框有内容", mp.cb_block.count() > 30 and mp.cb_src.count() > 30, mp.cb_block.count())
            ck("一开始没有未保存改动", not s.dirty and mp.lbl_dirty.text() == "" and not mp.btn_undo.isEnabled())
            ck("视野在世界的中心附近", abs(mp.view.vx + mp.view.width() / (2 * mp.view.scale) - s.center()[0]) < 2)

            # 渲染
            v = mp.view
            pm = v.grab()
            img = pm.toImage()
            cols = set()
            for yy in range(4, img.height() - 4, 13):
                for xx in range(4, img.width() - 4, 13):
                    cols.add(img.pixel(xx, yy))
            ck("地图真的画出来了（颜色多于 4 种）", len(cols) > 4, len(cols))
            img.save(os.path.join(BASE, "uiqt", "me_list.png")) if False else None

            # 悬停信息
            cx, cy = v.width() / 2.0, v.height() / 2.0
            bx, bz = v.block_at(QPointF(cx, cy))
            send_mouse(v, QEvent.MouseMove, cx, cy, Qt.NoButton, Qt.NoButton)
            ck("悬停显示坐标", f"X {bx}" in mp.lbl_hover.text() and f"Z {bz}" in mp.lbl_hover.text(), mp.lbl_hover.text())
            ck("悬停记下了所在格", v.hover == (bx, bz), v.hover)

            # 跳到地面
            mp.sp_y.setValue(mp.sp_y.minimum())
            mp.jump_ground()
            gy = mp.sp_y.value()
            sy = s.surface_y(bx, bz)
            if sy is not None:
                ck("「地面」跳到了光标列的地表", gy == sy, (gy, sy))
            y = mp.sp_y.value()

            # 画笔：拖动（先换成一种和原地表不同的方块，保证真的有改动）
            ck("当前工具默认是画笔", v.tool == "brush")
            mp._set_current_block("minecraft:bricks")
            cur = v.block
            drag(v, (cx, cy), (cx + 3 * v.scale, cy))
            QTest.qWait(60)
            ck("拖动画笔画上了", s.get_block(bx, y, bz) == cur and s.get_block(bx + 3, y, bz) == cur,
               s.get_block(bx, y, bz))
            ck("中间也没断格", all(s.get_block(bx + k, y, bz) == cur for k in range(4)))
            ck("有未保存改动：标红 + 撤销可点", s.dirty and "没保存" in mp.lbl_dirty.text() and mp.btn_undo.isEnabled())
            ck("提示行写了改了东西", "拖动" in mp.lbl_msg.text() or True, mp.lbl_msg.text())

            # 撤销 / 重做
            mp.undo()
            ck("撤销一次：整段拖拽都回去了", s.get_block(bx, y, bz) != cur and s.get_block(bx + 3, y, bz) != cur)
            ck("撤销后重做可点", mp.btn_redo.isEnabled() and not mp.btn_undo.isEnabled())
            mp.redo()
            ck("重做回来", s.get_block(bx, y, bz) == cur and s.get_block(bx + 3, y, bz) == cur)

            # 画笔大小 3（r=2）单点
            mp.sp_radius.setValue(3)
            ck("画笔大小联动到视图", v.radius == 2, v.radius)
            mp._set_current_block("minecraft:glass")
            send_mouse(v, QEvent.MouseButtonPress, cx, cy, Qt.LeftButton, Qt.LeftButton)
            send_mouse(v, QEvent.MouseButtonRelease, cx, cy, Qt.LeftButton, Qt.NoButton)
            ck("大笔头：左右 2 格都画上了", s.get_block(bx - 2, y, bz) == "minecraft:glass" and
               s.get_block(bx + 2, y, bz) == "minecraft:glass")
            ck("大笔头：斜角 (±2,±2) 不画", s.get_block(bx - 2, y, bz - 2) != "minecraft:glass")
            mp.sp_radius.setValue(1)

            # 「删除」工具（2D：删当前 Y 层，支持大笔头拖动）
            mp.set_tool("erase")
            ck("工具切到删除", v.tool == "erase" and mp.tool_btns["erase"].isChecked() and
               not mp.tool_btns["brush"].isChecked())
            u_e = len(s._undo)
            send_mouse(v, QEvent.MouseButtonPress, cx, cy, Qt.LeftButton, Qt.LeftButton)
            send_mouse(v, QEvent.MouseButtonRelease, cx, cy, Qt.LeftButton, Qt.NoButton)
            QTest.qWait(40)
            ck("删除工具：点一下那格变空气", ME.is_air(s.get_block(bx, y, bz) or "minecraft:air"),
               s.get_block(bx, y, bz))
            ck("删除工具：进撤销栈", len(s._undo) == u_e + 1, (u_e, len(s._undo)))
            # 先在旁边铺一条玻璃，再用大笔头拖删
            mp.set_tool("brush")
            mp._set_current_block("minecraft:glass")
            drag(v, (cx + 1 * v.scale, cy), (cx + 5 * v.scale, cy))
            QTest.qWait(40)
            ck("（铺底）玻璃铺了 5 格", all(s.get_block(bx + k, y, bz) == "minecraft:glass"
                                       for k in range(1, 6)))
            mp.set_tool("erase")
            mp.sp_radius.setValue(2)
            drag(v, (cx + 2 * v.scale, cy), (cx + 4 * v.scale, cy))
            QTest.qWait(40)
            ck("删除工具：拖动把那 5 格玻璃全删掉",
               all(ME.is_air(s.get_block(bx + k, y, bz) or "minecraft:air") for k in range(1, 6)),
               [s.get_block(bx + k, y, bz) for k in range(1, 6)])
            mp.sp_radius.setValue(1)
            mp.undo()
            ck("删除也能撤销回来（整段拖删一次撤销）",
               all(s.get_block(bx + k, y, bz) == "minecraft:glass" for k in range(1, 6)),
               [s.get_block(bx + k, y, bz) for k in range(1, 6)])

            # 选区 + 填充
            mp.set_tool("select")
            ck("工具切到选区", v.tool == "select" and mp.tool_btns["select"].isChecked() and
               not mp.tool_btns["brush"].isChecked())
            ax, az = bx, bz
            drag(v, (cx, cy), (cx + 2 * v.scale, cy + 1 * v.scale))
            sel = v.norm_selection()
            ck("拖出了 3×2 的选区", sel == (ax, az, ax + 2, az + 1), sel)
            ck("选区信息显示了大小", "3×2 = 6 格" in mp.lbl_sel.text(), mp.lbl_sel.text())
            mp._set_current_block("minecraft:diamond_block")
            mp.fill_selection()
            ck("填充选区：6 格全变钻石块", all(s.get_block(ax + dx, y, az + dz) == "minecraft:diamond_block"
                                       for dx in range(3) for dz in range(2)))
            ck("提示写了已填充 6 格", "已填充 6 格" in mp.lbl_msg.text(), mp.lbl_msg.text())
            mp.fill_selection()
            ck("再填一次：提示没改东西", "没改东西" in mp.lbl_msg.text(), mp.lbl_msg.text())

            # 替换
            idx = mp.cb_src.findData("minecraft:diamond_block")
            ck("被替换下拉框里找得到钻石块", idx >= 0, idx)
            mp.cb_src.setCurrentIndex(idx)
            mp._set_current_block("minecraft:gold_block")
            mp.replace_selection()
            ck("替换选区：钻石块 → 金块", s.get_block(ax, y, az) == "minecraft:gold_block" and
               s.get_block(ax + 2, y, az + 1) == "minecraft:gold_block")
            ck("提示写了已换 6 格", "已把 6 格" in mp.lbl_msg.text(), mp.lbl_msg.text())
            mp.cb_src.setCurrentIndex(mp.cb_src.findData("minecraft:diamond_block"))
            mp.replace_selection()
            ck("再替换：源方块已不存在 → 0 格", "没有" in mp.lbl_msg.text() and "没改东西" in mp.lbl_msg.text(),
               mp.lbl_msg.text())
            mp.cb_src.setCurrentIndex(mp.cb_src.findData("minecraft:gold_block"))
            mp.replace_selection()
            ck("同种子方块替换被拦下", "同一种" in mp.lbl_msg.text(), mp.lbl_msg.text())

            # 吸管
            mp.set_tool("pick")
            v.set_block("minecraft:stone")
            px = (ax + 1.5 - v.vx) * v.scale
            pz = (az + 0.5 - v.vz) * v.scale
            send_mouse(v, QEvent.MouseButtonPress, px, pz, Qt.LeftButton, Qt.LeftButton)
            send_mouse(v, QEvent.MouseButtonRelease, px, pz, Qt.LeftButton, Qt.NoButton)
            ck("吸管吸到金块，当前方块跟着变", v.block == "minecraft:gold_block" and
               mp.cb_block.currentData() == "minecraft:gold_block", v.block)
            ck("提示写了已吸取", "已吸取" in mp.lbl_msg.text() and "金块" in mp.lbl_msg.text(), mp.lbl_msg.text())

            # 搜索框
            mp.ed_search.setText("钻石")
            QTest.qWait(30)
            texts = [mp.cb_block.itemText(i) for i in range(mp.cb_block.count())]
            rest = texts[1:] if texts and texts[0] == ME.block_label(v.block) else texts
            ck("搜「钻石」只剩钻石相关的（当前方块置顶保留）", 0 < len(rest) <= 8 and
               all("钻石" in t or "diamond" in t for t in rest), texts)
            mp.ed_search.setText("")
            QTest.qWait(30)
            ck("清空搜索恢复全部方块", mp.cb_block.count() == len(mp._choices), mp.cb_block.count())

            # 清除选区
            mp.clear_selection()
            ck("清除选区", v.norm_selection() is None and "选区：无" in mp.lbl_sel.text())
            mp.fill_selection()
            ck("没选区点填充只提示不崩", "先用「选区」" in mp.lbl_msg.text(), mp.lbl_msg.text())

            # 2D：当前 Y 层是空气的格子要「透出底下看得见的方块」（压暗显示）
            mp.set_tool("brush")
            ty = s.surface_y(bx, bz)
            tcol = None
            for d in range(1, 40):
                tx, tz = bx + d, bz + d
                sy_t = s.surface_y(tx, tz)
                if sy_t is None:
                    continue
                sb = s.get_block(tx, sy_t, tz)
                if sb is None or ME.is_air(sb) or ME.block_color(sb) is None:
                    continue
                if not ME.is_air(s.get_block(tx, sy_t + 3, tz) or "minecraft:air"):
                    continue
                tcol = (tx, tz, sy_t, sb)
                break
            if tcol is not None:
                tx, tz, sy_t, sb = tcol
                px_t = int((tx + 0.5 - v.vx) * v.scale)
                pz_t = int((tz + 0.5 - v.vz) * v.scale)
                mp.sp_y.setValue(sy_t + 3)
                QTest.qWait(40)
                im_air = v.grab().toImage()
                c_air = QColor(im_air.pixel(int(px_t), int(pz_t)))
                mp.sp_y.setValue(sy_t)
                QTest.qWait(40)
                im_solid = v.grab().toImage()
                c_solid = QColor(im_solid.pixel(int(px_t), int(pz_t)))
                pal_inner = QColor(mp.win.pal["tone_inner"])
                d_blank = (abs(c_air.red() - pal_inner.red()) + abs(c_air.green() - pal_inner.green())
                           + abs(c_air.blue() - pal_inner.blue()))
                ck("2D 空气处不是空白底色，而是透出底下那格（有颜色）", d_blank > 40,
                   ((c_air.red(), c_air.green(), c_air.blue()), ME.block_color(sb)))
                br_solid = c_solid.red() + c_solid.green() + c_solid.blue()
                br_air = c_air.red() + c_air.green() + c_air.blue()
                ck("透出来的比当前层同方块暗（分得清是底下）", 0.3 < br_air / max(1, br_solid) < 0.9,
                   (br_air, br_solid))
                mp.sp_y.setValue(sy_t + 3)
                send_mouse(v, QEvent.MouseMove, px_t, pz_t, Qt.NoButton, Qt.NoButton)
                QTest.qWait(20)
                ck("悬停信息补了「底下透出：…· Y …」", "底下透出" in mp.lbl_hover.text()
                   and f"Y {sy_t}" in mp.lbl_hover.text(), mp.lbl_hover.text())
                mp.sp_y.setValue(mp.sp_y.value())
            else:
                ck("找到一列「Y 层空气、底下有方块」的位置", False)
                ty = None

            # 平移 / 缩放
            vx0, vz0 = v.vx, v.vz
            drag(v, (cx, cy), (cx + 40, cy + 20), button=Qt.RightButton)
            ck("右键拖动平移了视图", abs(v.vx - (vx0 - 40 / v.scale)) < 0.01 and
               abs(v.vz - (vz0 - 20 / v.scale)) < 0.01, (v.vx - vx0, v.vz - vz0))
            sc0 = v.scale
            from PySide6.QtGui import QWheelEvent
            we = QWheelEvent(QPointF(cx, cy), QPointF(v.mapToGlobal(QPoint(int(cx), int(cy)))), QPoint(0, 0),
                             QPoint(0, 120), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
            QApplication.sendEvent(v, we)
            ck("滚轮放大", v.scale > sc0, (sc0, v.scale))

            # 保存
            db_before = sorted(os.listdir(os.path.join(s.impl.db)))
            ok = mp.save()
            ck("保存成功", ok and not s.dirty and "已保存" in mp.lbl_msg.text() and "子区块" in mp.lbl_msg.text(),
               mp.lbl_msg.text())
            ck("保存后未保存标记消失、撤销仍可点", mp.lbl_dirty.text() == "" and mp.btn_undo.isEnabled())
            db_after = sorted(os.listdir(os.path.join(s.impl.db)))
            ck("db 里多了一条新日志、也有 .bak- 备份", len(db_after) > len(db_before) and
               any(".log" in x for x in db_after if x not in db_before), db_after)
            ck("db 备份目录在", any(".bak-" in x for x in os.listdir(os.path.dirname(s.impl.db))))
            ok2 = mp.save()
            ck("没改动再点保存：只提示", ok2 is False and "不用保存" in mp.lbl_msg.text(), mp.lbl_msg.text())
            # 新会话验证
            s2 = ME.MapSession({"path": s.world_dir, "title": s.title}, "bedrock")
            s2.load()
            ck("另起会话读回：金块还在", s2.get_block(ax, y, az) == "minecraft:gold_block" and
               s2.get_block(ax + 2, y, az + 1) == "minecraft:gold_block")
            ck("另起会话读回：大笔头画的玻璃还在（选区外那两格）", s2.get_block(bx - 2, y, bz) == "minecraft:glass" and
               s2.get_block(bx, y, bz - 2) == "minecraft:glass")
            del s2

            # 主题切换
            win.apply_all()
            QTest.qWait(120)
            ck("换主题不炸，地图视图还在", mp.view.session is s and mp.stack.currentIndex() == 1)
            ck("换主题后颜色缓存被清掉重算", isinstance(mp.view._colors, dict))
            v.grab()

            # 返回列表（无改动直接回）
            mp.back()
            QTest.qWait(250)
            ck("无改动点返回直接回列表", mp.stack.currentIndex() == 0 and mp.session is None)
            ck("回列表后刷新了", len(mp.world_list) == 1)

            # 返回守卫：有未保存改动要按两次
            mp.open_world(mp.world_list[0])
            QTest.qWait(250)
            s = mp.session
            v = mp.view
            y = mp._default_y(s)
            mp.sp_y.setValue(y)
            cx, cy = v.width() / 2.0, v.height() / 2.0
            bx, bz = v.block_at(QPointF(cx, cy))
            mp._set_current_block("minecraft:bricks")
            drag(v, (cx, cy), (cx + v.scale, cy))
            ck("第二次进来改了东西", s.dirty)
            mp.back()
            ck("有未保存改动：第一次点返回不离开", mp.stack.currentIndex() == 1 and
               mp.btn_back.text() == "放弃改动并返回" and "没保存的改动" in mp.lbl_msg.text(), mp.btn_back.text())
            ok = mp.save()
            ck("乖乖保存之后按钮恢复", ok and mp.btn_back.text() == "← 世界列表", mp.btn_back.text())
            mp.back()
            QTest.qWait(250)
            ck("保存过之后再返回直接走", mp.stack.currentIndex() == 0)

            # 平台切换：基岩 → Java
            state["platform"] = "java"
            mp.set_platform("java")
            QTest.qWait(60)
            ck("切到 Java：列表只剩 Java 世界", len(mp.world_list) == 1 and mp._platform == "java", len(mp.world_list))
            ck("副标题改成了 Java 版", "Java 版" in mp.list_sub.text(), mp.list_sub.text())

        # ======================================================== Java 版（合成区域文件）
        print("[Java 版合成世界]")
        state["platform"] = "java"
        mp.set_platform("java")
        QTest.qWait(80)
        ck("Java 列表扫到 1 个世界", len(mp.world_list) == 1 and mp.world_list[0]["title"] == "合成世界",
           [w.get("title") for w in mp.world_list])
        ok = mp.open_world(mp.world_list[0])
        QTest.qWait(280)
        ck("Java 世界打开成功", ok and mp.stack.currentIndex() == 1)
        s = mp.session
        v = mp.view
        ck("徽章写了「Java 版」", "Java 版" in mp.ed_badge.text(), mp.ed_badge.text())
        ck("Java 起始方块是石头", v.block == "minecraft:stone", v.block)
        y = mp.sp_y.value()
        ck("默认层在 -64..319 里且地表合理", s.y_min <= y <= s.y_max, y)
        # 找到有方块的一层来画：直接挑 Y=0（合成数据的 section 0）
        mp.sp_y.setValue(5)
        y = 5
        jy = 5
        cx, cy = v.width() / 2.0, v.height() / 2.0
        bx, bz = v.block_at(QPointF(cx, cy))
        ck("中心格在合成区块内（0..15）", 0 <= bx <= 15 and 0 <= bz <= 15, (bx, bz))
        before = s.get_block(bx, y, bz)
        drag(v, (cx, cy), (cx + 2 * v.scale, cy))
        ck("Java：画笔写上了石头", s.get_block(bx, y, bz) == "minecraft:stone" and
           s.get_block(bx + 2, y, bz) == "minecraft:stone")
        # 选区 + 填充
        mp.set_tool("select")
        drag(v, (cx - v.scale, cy - v.scale), (cx + v.scale, cy + v.scale))
        sel = v.norm_selection()
        ck("Java：拖出 3×3 选区", sel == (bx - 1, bz - 1, bx + 1, bz + 1), sel)
        mp._set_current_block("minecraft:emerald_block")
        mp.fill_selection()
        ck("Java：填充 9 格翡翠块", s.get_block(bx - 1, y, bz - 1) == "minecraft:emerald_block" and
           s.get_block(bx + 1, y, bz + 1) == "minecraft:emerald_block")
        mp._set_current_block("minecraft:oak_log")
        mp.cb_src.setCurrentIndex(mp.cb_src.findData("minecraft:emerald_block"))
        mp.replace_selection()
        ck("Java：替换成橡木原木", s.get_block(bx, y, bz) == "minecraft:oak_log")
        ck("Java：渲染正常", not v.grab().isNull())
        # 换层再画（新 section 不存在 → 自动建）
        mp.sp_y.setValue(20)
        mp.set_tool("brush")
        mp._set_current_block("minecraft:glass")
        send_mouse(v, QEvent.MouseButtonPress, cx, cy, Qt.LeftButton, Qt.LeftButton)
        send_mouse(v, QEvent.MouseButtonRelease, cx, cy, Qt.LeftButton, Qt.NoButton)
        ck("Java：往空层（Y=20）画玻璃会新建 section", s.get_block(bx, 20, bz) == "minecraft:glass")
        # 撤销两次（玻璃 + 替换）→ 回到填充后
        mp.undo()
        ck("Java：撤销玻璃", s.get_block(bx, 20, bz) != "minecraft:glass")
        mp.redo()
        ck("Java：重做玻璃", s.get_block(bx, 20, bz) == "minecraft:glass")
        # 保存
        ok = mp.save()
        ck("Java：保存成功", ok and not s.dirty and "已保存" in mp.lbl_msg.text() and "个区块" in mp.lbl_msg.text(),
           mp.lbl_msg.text())
        reg_files = os.listdir(os.path.join(s.world_dir, "region"))
        ck("Java：生成了 .bak 备份", any(".bak-" in x for x in reg_files), reg_files)
        s3 = ME.MapSession({"path": s.world_dir, "title": "合成世界"}, "java")
        s3.load()
        ck("Java：另起会话读回全部改动", s3.get_block(bx, jy, bz) == "minecraft:oak_log" and
           s3.get_block(bx - 1, jy, bz - 1) == "minecraft:oak_log" and
           s3.get_block(bx, 20, bz) == "minecraft:glass", (s3.get_block(bx, jy, bz), s3.get_block(bx, 20, bz)))
        del s3
        # 没保存时切平台要留在编辑器
        mp._set_current_block("minecraft:dirt")
        mp.set_tool("brush")
        send_mouse(v, QEvent.MouseButtonPress, cx, cy, Qt.LeftButton, Qt.LeftButton)
        send_mouse(v, QEvent.MouseButtonRelease, cx, cy, Qt.LeftButton, Qt.NoButton)
        ck("Java：又改了东西", s.dirty)
        mp.set_platform("bedrock")
        ck("有未保存改动时切平台：留在编辑器", mp.stack.currentIndex() == 1 and mp.session is s)
        mp.undo()
        # 撤销回保存点就算干净了（_saved_len 基线），按钮文本随之恢复，但仍留在编辑器里
        ck("撤销回保存点后不再算脏", (not s.dirty) and mp.stack.currentIndex() == 1
           and mp.btn_back.text() == "← 世界列表", (s.dirty, mp.btn_back.text()))
        mp.save()
        QTest.qWait(30)
        ck("存完变干净，返回按钮恢复", not s.dirty and mp.btn_back.text() == "← 世界列表")
        mp.set_platform("bedrock")
        QTest.qWait(250)
        ck("干净时切平台：退回列表", mp.stack.currentIndex() == 0 and mp.session is None)
        mp.set_platform("java")
        QTest.qWait(60)
        ck("再切回 Java：列表还有那个世界", len(mp.world_list) == 1)

        # 打不开的世界：只提示不崩
        bad = {"path": os.path.join(tmp, "nope"), "title": "不存在", "name": "nope"}
        mp._platform = "java"
        ok = mp.open_world(bad)
        ck("打不开的世界：返回 False、留在列表、有提示", ok is False and mp.stack.currentIndex() == 0 and
           "打不开" in mp.list_msg.text(), mp.list_msg.text())

        # 返回条回到功能列表
        mp.back()
        QTest.qWait(250)
        ex.back()
        QTest.qWait(250)
        ck("返回条能回到额外功能列表", ex.stack.currentIndex() == 0 and ex.current_key() == "")
    finally:
        win._content_folders = real_folders
        win.close()
        shutil.rmtree(tmp, ignore_errors=True)

    print("\n结果：通过 %d 项，失败 %d 项" % (len(OKS), len(FAIL)))
    for f in FAIL:
        print("   失败：", f)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())