"""精查：切类型后 search 到底跑没跑、结果有没有被丢掉。"""
import os
import sys
import time

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJ)

from PySide6.QtWidgets import QApplication  # noqa: E402

from core import config as core_config  # noqa: E402

from uiqt import app as A  # noqa: E402


def pump(app, t):
    t0 = time.time()
    while time.time() - t0 < t:
        app.processEvents()
        time.sleep(0.03)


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
    pump(app, 2)
    w.go(3)
    w.dl_tab(0)
    pump(app, 8)
    print("初始:", len(w.hits), "| seq", w._dl_seq, "|", w.dl_hint.text()[:40])

    emits = []
    w.bus.hits.connect(lambda hits, kind: emits.append((len(hits), kind)))

    print("\n切到整合包（kind_combo）")
    w.kind_combo.setCurrentIndex(w.kind_combo.findData("modpack"))
    print("  切换瞬间 seq", w._dl_seq, "| hint", w.dl_hint.text()[:30])
    pump(app, 1)
    print("  1s 后 seq", w._dl_seq, "| emits", emits, "| hint", w.dl_hint.text()[:30])
    pump(app, 8)
    print("  9s 后 seq", w._dl_seq, "| emits", emits, "| hits", len(w.hits),
          "| hint", w.dl_hint.text()[:30])

    print("\n手动 search(0)")
    w.search(0)
    print("  调用后 seq", w._dl_seq, "| hint", w.dl_hint.text()[:30])
    pump(app, 8)
    print("  8s 后 emits", emits, "| hits", len(w.hits), "| hint", w.dl_hint.text()[:30])
    w.close()


if __name__ == "__main__":
    main()
