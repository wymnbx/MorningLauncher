"""额外功能页：先列表、再进功能；皮肤包制作能加皮肤、起名、生成包。

跑法：py -3 tools\\_test_extras_ui.py
不联网、不弹真实文件框（直接用 add_paths / _build_to 这些接口）。
"""
import os
import sys
import tempfile
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ML_QUIET", "1")
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from PySide6.QtTest import QTest                                # noqa: E402
from PySide6.QtWidgets import QApplication                      # noqa: E402

import uiqt.app as A                                            # noqa: E402
from core import config as core_config                          # noqa: E402
from core import skinpack as SP                                 # noqa: E402

FAIL, OKS = [], []


def ck(name, ok, info=""):
    print(("  OK   " if ok else "  FAIL ") + name + (("  " + str(info)) if info else ""))
    (OKS if ok else FAIL).append(name)


def make_skin(path, tint):
    rows = []
    for y in range(64):
        line = [(30, 30, 40, 255)] * 64 if y < 16 else (
            [(tint[0], tint[1], tint[2], 255)] * 64 if y < 32 else [(60, 90, 200, 255)] * 64)
        rows.append(line)
    for y in range(8, 12):
        for x in (9, 14):
            rows[y][x] = (255, 255, 255, 255)
    SP.write_png(path, 64, 64, rows)
    return path


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    cfg = core_config.Config()
    cfg.load()
    cfg.set("ui_anim", True)
    cfg.set("ui_anim_ms", 160)
    A.init_root(cfg)
    win = A.ML(cfg)
    win.resize(1280, 860)
    win.show()
    QTest.qWait(150)

    win.go(A.EXTRAS_NAV)
    QTest.qWait(320)

    # --- 第一屏：就是功能列表，不是任何功能
    ex = win.extras_page
    ck("额外功能页是新的壳（有功能列表）", isinstance(ex, object) and hasattr(ex, "open_feature"))
    ck("进来先停在功能列表", ex.stack.currentIndex() == 0, ex.stack.currentIndex())
    ck("列表里还没建任何功能页", ex.stack.count() == 1, ex.stack.count())
    ck("列表里有 3 个功能", len(ex.feature_cards) == 3, [c["key"] for c in ex.feature_cards])
    ck("三个功能名对得上",
       [c["key"] for c in ex.feature_cards] == ["wym", "skin", "mapedit"])
    ck("当前没有进入任何功能", ex.current_key() == "", ex.current_key())

    # --- 点「指令生成器」才进去
    ex.open_feature("wym")
    QTest.qWait(300)
    ck("进了指令生成器", ex.current_key() == "wym", ex.current_key())
    ck("指令生成器是原来那个 WymPage", type(ex.wym_page).__name__ == "WymPage")
    ck("指令生成器真的建出来了", ex.wym_page.listw.count() > 0, ex.wym_page.listw.count())

    ex.back()
    QTest.qWait(300)
    ck("返回回到功能列表", ex.stack.currentIndex() == 0, ex.stack.currentIndex())

    # --- 皮肤包制作
    ex.open_feature("skin")
    QTest.qWait(320)
    ck("进了皮肤包制作", ex.current_key() == "skin", ex.current_key())
    sp = ex.skin_page
    ck("一开始没有皮肤行", len(sp.rows) == 0)
    ck("没皮肤时「生成」不可点", not sp.btn_export.isEnabled())
    ck("空提示可见", sp.empty.isVisible())

    tmp = tempfile.mkdtemp(prefix="ml_ui_sk_")
    a = make_skin(os.path.join(tmp, "小红.png"), (210, 90, 90))
    b = make_skin(os.path.join(tmp, "blue.png"), (80, 120, 220))
    n = sp.add_paths([a, b, os.path.join(tmp, "notpng.txt")])
    QTest.qWait(120)
    ck("加了两张合法皮肤、跳过非 PNG", n == 2 and len(sp.rows) == 2, (n, len(sp.rows)))
    ck("默认名字取文件名", [r.name() for r in sp.rows] == ["小红", "blue"],
       [r.name() for r in sp.rows])
    ck("有皮肤后「生成」可点", sp.btn_export.isEnabled())
    ck("空提示消失了", not sp.empty.isVisible())
    ck("行上有 44px 头像", not sp.rows[0].face.pixmap().isNull())

    # 改名字
    sp.rows[0].ed.setText("小红帽")
    sp.rows[1].ed.setText("蓝精灵")
    sp.name_in.setText("测试皮肤包")
    ck("改名生效", [r.name() for r in sp.rows] == ["小红帽", "蓝精灵"])

    out = os.path.join(tmp, "ui.mcpack")
    res = sp._build_to(out)
    ck("界面上能生成包", os.path.isfile(out) and res["count"] == 2, res.get("size"))
    with zipfile.ZipFile(out) as z:
        lang = z.read("texts/zh_CN.lang").decode("utf-8")
        names = set(z.namelist())
    ck("包里带了改后的名字", "小红帽" in lang and "蓝精灵" in lang, lang.strip().replace("\n", " | "))
    ck("包里贴图齐全", {"skin_1.png", "skin_2.png", "pack_icon.png"} <= names)

    # --- 移除一行
    sp.remove(sp.rows[0])
    QTest.qWait(80)
    ck("移除后只剩一张", len(sp.rows) == 1 and sp.count_lab.text().startswith("皮肤：1"))

    # --- 主题 / 平台切换不炸
    win.apply_all()
    QTest.qWait(150)
    ck("换主题不炸（皮肤页还在）", len(sp.rows) == 1)
    ex.set_platform("java")
    ck("Java 平台下说的是「照样能生成」", "照样" in sp.sub.text(), sp.sub.text())
    ex.set_platform("bedrock")
    ck("基岩平台下说的是「基岩版」", "基岩版" in sp.sub.text())

    # 「装进基岩版」：把 com.mojang 指到临时目录，别往真实游戏目录里塞东西
    fake = os.path.join(tmp, "com.mojang")
    os.makedirs(fake, exist_ok=True)
    real_comj, real_refresh = win._bed_comj, win._refresh_content_all
    win._bed_comj = lambda: fake
    win._refresh_content_all = lambda *a, **k: None
    try:
        sp.install()
        QTest.qWait(150)
        got = os.path.join(fake, "skin_packs")
        dirs = os.listdir(got) if os.path.isdir(got) else []
        ck("能装进 com.mojang/skin_packs", len(dirs) == 1, dirs)
        ck("装完提示了去哪选", "更衣室" in sp.hint.text(), sp.hint.text())
    except Exception as e:  # noqa: BLE001
        ck("能装进 com.mojang/skin_packs", False, repr(e))

    # 没有基岩实例时只能提示，不能崩
    def boom():
        raise RuntimeError("先装一个基岩版实例，再往里面放包")
    win._bed_comj = boom
    try:
        sp.install()
        QTest.qWait(120)
        ck("没有基岩实例时只提示不崩", "装不了" in sp.hint.text(), sp.hint.text())
    except Exception as e:  # noqa: BLE001
        ck("没有基岩实例时只提示不崩", False, repr(e))
    win._bed_comj, win._refresh_content_all = real_comj, real_refresh

    win.close()
    print("\n结果：通过 %d 项，失败 %d 项" % (len(OKS), len(FAIL)))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
