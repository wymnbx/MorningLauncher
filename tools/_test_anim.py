"""换页转场：真的在动、动完真的收干净、连点不会留残影。

跑法：python tools/_test_anim.py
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

FAIL = []


def ck(name, ok, info=""):
    print(("  OK   " if ok else "  FAIL ") + name + (("  " + str(info)) if info else ""))
    if not ok:
        FAIL.append(name)


def fx(w):
    e = w.graphicsEffect()
    return e


def settled(win):
    """没有一页留着特效；当前页位置正确。

    隐藏的页本来就还是创建时的默认尺寸（Qt 不布局非当前页），这不是问题，
    所以几何只校验当前页 —— 一旦它偏移，画面上就会缺一块。
    """
    bad = []
    for name in ("stack", "content_stack", "dl_stack", "jv_stack", "set_stack"):
        st = getattr(win, name, None)
        if st is None:
            continue
        for i in range(st.count()):
            w = st.widget(i)
            if w is None:
                continue
            if w.graphicsEffect() is not None:
                bad.append(f"{name}[{i}] 还有特效")
        cur = st.currentWidget()
        if cur is not None and cur.isVisible() and cur.geometry() != st.rect():
            bad.append(f"{name} 当前页位置 {cur.geometry().getRect()} != {st.rect().getRect()}")
    return bad


def settle_wait(win, ms=2500):
    """等动画跑完（后台线程偶尔卡一下 GUI，别用固定 sleep 判）。"""
    t0 = time.time()
    while time.time() - t0 < ms / 1000.0:
        if settled(win) == []:
            return True
        QTest.qWait(20)
    return False


def saw_mid(page, ms=500):
    """轮询抓中间帧：只要出现过 0<opacity<0.98 就算真在动。"""
    t0 = time.time()
    seen = None
    while time.time() - t0 < ms / 1000.0:
        e = fx(page)
        if e is not None and 0.02 < e.opacity() < 0.98:
            seen = round(e.opacity(), 2)
            break
        QTest.qWait(8)
    return seen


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
    QTest.qWait(120)

    ck("主 stack 是 SmoothStack", isinstance(win.stack, A.SmoothStack), type(win.stack).__name__)
    ck("内层也都是 SmoothStack",
       all(isinstance(getattr(win, n), A.SmoothStack)
           for n in ("content_stack", "dl_stack", "jv_stack", "set_stack")))
    ck("启动时没有残留特效", settled(win) == [], settled(win)[:3])
    ck("启动停在「启动」页", win.stack.currentIndex() == 0, win.stack.currentIndex())

    # --- 一次正常切换：立刻切过去，但视觉上还在淡入
    win.go(3)
    win.stack.repaint()
    pg = win.stack.widget(3)
    e = fx(pg)
    ck("切页后 currentIndex 立刻是对的", win.stack.currentIndex() == 3, win.stack.currentIndex())
    ck("新页挂上了透明度特效", e is not None)
    ck("起始不透明度接近 0", e is not None and e.opacity() < 0.35,
       round(e.opacity(), 2) if e else None)
    ck("起始位置是偏移的（不是硬切到位）", pg.geometry() != win.stack.rect(),
       pg.geometry().getRect())

    mid = saw_mid(pg)
    ck("中途半透明（真的在做动画）", mid is not None, mid)

    ck("动画结束特效被摘掉", settle_wait(win))
    ck("动画结束位置归位", pg.geometry() == win.stack.rect(), pg.geometry().getRect())
    ck("其他页也没被弄歪", settled(win) == [], settled(win)[:3])

    # --- 连点：中间那几次不能留残影
    win.go(1)
    QTest.qWait(15)
    win.go(5)
    QTest.qWait(15)
    win.go(2)
    QTest.qWait(500)
    ck("连点后停在最后一页", win.stack.currentIndex() == 2, win.stack.currentIndex())
    ck("连点后状态干净", settle_wait(win), settled(win)[:3])
    ck("连点后当前页不透明", fx(win.stack.currentWidget()) is None)

    # --- 页内标签（内容 / 下载 / 设置）
    win.go(A.CONTENT_NAV)
    QTest.qWait(260)
    win.content_tab("mods")
    QTest.qWait(300)
    ck("内容页切到模组", win.content_stack.currentIndex() == 1,
       win.content_stack.currentIndex())
    win.dl_tab(1)
    QTest.qWait(300)
    ck("下载页切到 Java", win.dl_stack.currentIndex() == 1, win.dl_stack.currentIndex())
    win.set_tab(2)
    QTest.qWait(300)
    ck("设置页切到下载", win.set_stack.currentIndex() == 2, win.set_stack.currentIndex())
    ck("内层切完也干净", settled(win) == [], settled(win)[:3])

    # --- setCurrentWidget 这条路（存档详情用的）
    win.stack.setCurrentWidget(win.world_holder)
    QTest.qWait(60)
    ck("setCurrentWidget 也能切", win.stack.currentIndex() == 9, win.stack.currentIndex())
    # 这一条要等事件循环把动画收完再判，固定 sleep 在忙的时候会误报
    ck("setCurrentWidget 后干净", settle_wait(win), settled(win)[:3])
    win.go(A.CONTENT_NAV)
    QTest.qWait(300)

    # --- 关掉动效：立刻到位，不留任何临时状态
    win.set_anim(0)
    win.go(4)
    ck("关动效后立刻到位", win.stack.currentIndex() == 4, win.stack.currentIndex())
    ck("关动效后没有特效", fx(win.stack.widget(4)) is None)
    ck("关动效后几何正确", win.stack.widget(4).geometry() == win.stack.rect())
    ck("cfg 记下来了", cfg.get("ui_anim") is False and cfg.get("ui_anim_ms") == 0,
       (cfg.get("ui_anim"), cfg.get("ui_anim_ms")))
    ck("设置页按钮跟着高亮", getattr(win, "anim_btns", []) and
       [b.style_kind for m, b in win.anim_btns if m == 0] == ["accent"],
       [b.style_kind for m, b in getattr(win, "anim_btns", [])])

    win.set_anim(190)
    win.go(0)
    ck("重新打开动效又能动", settle_wait(win) and
       win.stack.widget(0).geometry() == win.stack.rect())

    # --- Java / 基岩互切：内容整体重画也要淡入
    win.go(3)
    QTest.qWait(300)
    win.set_platform("bedrock")
    e = fx(win.stack.currentWidget())
    ck("切基岩有过渡（不是硬切）", e is not None and e.opacity() < 0.95,
       round(e.opacity(), 2) if e else None)
    ck("切基岩后收干净", settle_wait(win) and fx(win.stack.currentWidget()) is None,
       settled(win)[:3])

    # --- 下载页只剩两栏，游戏栏跟着平台走
    ck("下载页只有「模组内容 / 游戏」两栏",
       [b.text() for b in win.dl_tab_btns] == ["模组内容", "游戏"],
       [b.text() for b in win.dl_tab_btns])
    ck("基岩下「游戏」落到基岩清单", win.dl_stack.currentIndex() == 2,
       win.dl_stack.currentIndex())
    win.set_platform("java")
    QTest.qWait(450)
    ck("切回 Java，「游戏」自动换成 Java 清单", win.dl_stack.currentIndex() == 1,
       win.dl_stack.currentIndex())
    ck("两栏高亮：游戏是第二个", [b.style_kind for b in win.dl_tab_btns] == ["soft", "accent"],
       [b.style_kind for b in win.dl_tab_btns])
    win.dl_tab(0)
    QTest.qWait(300)
    ck("点「模组内容」回到第一栏", win.dl_stack.currentIndex() == 0,
       win.dl_stack.currentIndex())
    win.set_platform("bedrock")
    QTest.qWait(400)
    ck("停在模组内容时切平台，不会乱跳", win.dl_stack.currentIndex() == 0,
       win.dl_stack.currentIndex())
    win.dl_tab(1)              # 显式要 Java 清单，截图脚本一直这么用
    QTest.qWait(300)
    ck("显式 dl_tab(1) 仍是 Java 清单", win.dl_stack.currentIndex() == 1,
       win.dl_stack.currentIndex())
    win.set_platform("java")
    QTest.qWait(450)

    # --- 关动效时平台切换也不留状态
    win.set_anim(0)
    win.set_platform("bedrock")
    ck("关动效后切平台是立刻的", fx(win.stack.currentWidget()) is None and settled(win) == [],
       settled(win)[:3])
    win.set_platform("java")
    win.set_anim(190)
    QTest.qWait(300)

    # --- 动效开着的时候改尺寸，不能让页卡在偏移位置
    win.go(7)
    QTest.qWait(30)
    win.resize(1120, 780)
    QTest.qWait(500)
    ck("动画中改尺寸后仍归位", win.stack.currentWidget().geometry() == win.stack.rect(),
       win.stack.currentWidget().geometry().getRect())
    ck("改尺寸后干净", settle_wait(win), settled(win)[:3])

    win.close()
    print("\n结果：", "全部通过" if not FAIL else f"{len(FAIL)} 项失败")
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
