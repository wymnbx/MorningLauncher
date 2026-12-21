"""测 _fill_download 本身耗时：24 张卡片到底是「搜得慢」还是「画得慢」。"""
import os
import sys
import time

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJ)

from PySide6.QtWidgets import QApplication  # noqa: E402

from core import catalog  # noqa: E402
from core import config as core_config  # noqa: E402
from uiqt import app as A  # noqa: E402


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
    pump(8)

    t = time.time()
    hits, total = catalog.search("modpack", "", offset=0, limit=24)
    print(f"catalog.search  {time.time()-t:.2f}s  {len(hits)} 条")

    t = time.time()
    w.hits = []
    w._dl_total = total
    w._fill_download(hits, "modpack")
    print(f"_fill_download {time.time()-t:.2f}s（24 张卡片）")
    pump(1)
    w.close()


if __name__ == "__main__":
    main()
