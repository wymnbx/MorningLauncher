"""验收：切类型后立刻有反馈（旧列表清空 + 提示），网络回来后再填满。"""
import os
import sys
import time

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJ)

from PySide6.QtWidgets import QApplication  # noqa: E402

from core import config as core_config  # noqa: E402
from uiqt import app as A  # noqa: E402

FAIL = 0


def check(name, ok, extra=""):
    global FAIL
    print(("  OK   " if ok else "  FAIL ") + name + (" " + str(extra) if extra else ""))
    if not ok:
        FAIL += 1


def main():
    app = QApplication(sys.argv)
    cfg = core_config.Config(os.path.join(PROJ, "uiqt", "tmpcfg_probe.json"))
    cfg.load()
    cfg.set("theme_mode", "light")
    cfg.set("auto_hot", False)
    A.init_root(cfg)
    w = A.ML(cfg)
    w.resize(1200, 820)
    w.show()

    def pump(t):
        t0 = time.time()
        while time.time() - t0 < t:
            app.processEvents()
            time.sleep(0.03)

    pump(2)
    w.go(3)
    w.dl_tab(0)
    pump(10)
    print("初始：", len(w.hits), "条 |", w.dl_hint.text()[:40])
    check("初始有结果", len(w.hits) > 0)

    w.kind_combo.setCurrentIndex(w.kind_combo.findData("modpack"))
    pump(0.3)
    # 开屏预取过的栏目会直接铺出来；没预取到的才走「搜索中…」
    instant = "预取" in w.dl_hint.text()
    check("切换后立刻有反馈", instant or "搜索中" in w.dl_hint.text(),
          w.dl_hint.text()[:40])
    check("切换后不残留旧条目", instant or len(w.hits) == 0,
          f"hits={len(w.hits)} 控件={w.dl_list.count()}")
    check("切换后停在第 1 页", w.dl_pinfo.text().split("/")[0].strip() == "第 1",
          w.dl_pinfo.text())
    w.grab().save(os.path.join(PROJ, "uiqt", "qt-dl-switch-loading.png"))

    ok = False
    t0 = time.time()
    while time.time() - t0 < 40:
        pump(0.2)
        if w.hits and w.hits[0].get("_kind", "modpack") in ("modpack",) or (
                w.hits and w.hits[0].get("title")):
            ok = True
            break
    print("等待网络：%.1fs 后填充 %d 条" % (time.time() - t0, len(w.hits)))
    check("网络回来后有结果", len(w.hits) > 0, len(w.hits))
    check("列表不是占位提示", w.dl_list.count() >= len(w.hits))
    w.grab().save(os.path.join(PROJ, "uiqt", "qt-dl-switch-done.png"))
    print("\nFAIL =", FAIL)
    w.close()


if __name__ == "__main__":
    main()
