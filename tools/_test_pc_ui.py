"""联机页跟平台切换 + 模组内容跟平台切换（PaperConnect / CurseForge）。

跑法：py -3 tools\\_test_pc_ui.py
不联网、不开房，只查界面接线和状态机。
"""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ML_QUIET", "1")
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from PySide6.QtTest import QTest                                # noqa: E402
from PySide6.QtWidgets import QApplication                      # noqa: E402

import uiqt.app as A                                            # noqa: E402
from core import config as core_config                          # noqa: E402
from core import paperconnect as P                              # noqa: E402

FAIL = []
OKS = []


def ck(name, ok, info=""):
    print(("  OK   " if ok else "  FAIL ") + name + (("  " + str(info)) if info else ""))
    if ok:
        OKS.append(name)
    else:
        FAIL.append(name)


def wait(ms=250):
    QTest.qWait(ms)


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    cfg = core_config.Config()
    cfg.load()
    cfg.set("ui_anim", True)
    cfg.set("ui_anim_ms", 190)
    A.init_root(cfg)
    win = A.ML(cfg)
    win.resize(1280, 860)
    win.show()
    wait(150)

    # --- 联机页：两端各一页，跟着平台走
    ck("联机页是内外两层（link_stack）",
       isinstance(getattr(win, "link_stack", None), A.SmoothStack))
    ck("联机页里有陶瓦那一页", getattr(win, "link_page", None) is not None)
    ck("联机页里有 PaperConnect 那一页", getattr(win, "paper_page", None) is not None)

    win.set_platform("java")
    wait(260)
    ck("Java 平台下联机页是陶瓦", win.link_stack.currentIndex() == 0,
       win.link_stack.currentIndex())
    win.set_platform("bedrock")
    wait(300)
    ck("基岩平台下联机页是 PaperConnect", win.link_stack.currentIndex() == 1,
       win.link_stack.currentIndex())
    win.set_platform("java")
    wait(260)
    ck("切回 Java 又回陶瓦", win.link_stack.currentIndex() == 0,
       win.link_stack.currentIndex())

    # --- 模组内容上方的 Java / 基岩 跟着平台走
    win.set_platform("bedrock")
    wait(300)
    ck("基岩平台下 模组内容上方 = 基岩版", win.plat_box.currentData() == "bedrock",
       win.plat_box.currentData())
    ck("基岩平台下内容来源自动切 CurseForge", win._dl_src == "curseforge", win._dl_src)
    kinds = [win.kind_combo.itemData(i) for i in range(win.kind_combo.count())]
    ck("基岩平台下类型是基岩那四种",
       kinds == ["addon", "rpack", "skin", "world"], kinds)

    win.set_platform("java")
    wait(300)
    ck("回 Java 后 模组内容上方 = Java 版", win.plat_box.currentData() == "java",
       win.plat_box.currentData())
    ck("回 Java 后类型恢复成 Java 的",
       win.kind_combo.itemData(0) in ("mod", "rpack", "shader", "world"),
       [win.kind_combo.itemData(i) for i in range(win.kind_combo.count())])

    # --- 手动点上面那个下拉 = 切整个启动器的平台
    win.go(3)
    wait(200)
    win.dl_tab(0)
    wait(150)
    idx = win.plat_box.findData("bedrock")
    win.plat_box.setCurrentIndex(idx)
    wait(400)
    ck("手点「基岩版」等于切全局平台", win.platform == "bedrock", win.platform)
    ck("手点之后联机页也跟着变",
       win.link_stack.currentIndex() == 1, win.link_stack.currentIndex())

    win.set_platform("java")
    wait(300)

    # --- PaperConnect 面板的静态行为
    pp = win.paper_page
    pp._state = P.status()
    pp.stage = "idle"
    pp._render(pp._state)
    ck("空状态下地址是破折号", pp.addr_lab.text() == "—", pp.addr_lab.text())
    ck("空状态下房间码是破折号", pp.room_lab.text() == "—", pp.room_lab.text())
    ck("空状态下「复制」不可点", not pp.btn_copy.isEnabled())
    ck("空状态下能看到「创建房间」", pp.btn_host.isEnabled())

    room = P.gen_room()
    pp.ed_room.setText(room)
    ck("面板认得出合法联机码", P.norm_room(pp.ed_room.text()) == room)
    pp.ed_room.setText("P/AAAA-AAAA-AAAA-AAAA")
    ck("校验位不对的码也照样能识别形状",
       P.norm_room(pp.ed_room.text()) == "P/AAAA-AAAA-AAAA-AAAA",
       P.norm_room(pp.ed_room.text()))
    pp.ed_room.setText("乱写的")
    ck("乱写的码会被挡下", P.norm_room(pp.ed_room.text()) == "")

    # --- 有房间码时按钮/文字的状态
    pp._state = dict(P.status(), room=room, stage="host-ok", role="host",
                     host_ip=P.HOST_IP, game_port=19132, players=[
                         {"player": "小明", "isRoomHost": True},
                         {"player": "小红", "isRoomHost": False}])
    pp.stage = "host-ok"
    pp._render(pp._state)
    ck("开房后房间码显示出来", room in pp.room_lab.text(), pp.room_lab.text())
    ck("开房后地址是 虚拟IP:19132", pp.addr_lab.text() == "10.144.144.1:19132",
       pp.addr_lab.text())
    ck("玩家名单两人", "小明" in pp.mem_lab.text() and "小红" in pp.mem_lab.text(),
       pp.mem_lab.text())
    ck("开房后「退出联机」可点", pp.btn_quit.isEnabled())
    ck("开房后空提示消失", not pp.empty_lab.isVisible())

    # --- 后台线程回主线程：失败要冒出来
    ck("PaperConnect 有跨线程信号", hasattr(win.bus, "pcDone") and pp._done is not None)
    pp._on_done("host", False, "测试失败")
    ck("失败信息进了状态栏", "测试失败" in win.status.text(), win.status.text())

    P._set(stage="idle", role="", room="", host_ip="", players=[], msg="")

    win.close()
    print("\n结果：通过 %d 项，失败 %d 项" % (len(OKS), len(FAIL)))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
