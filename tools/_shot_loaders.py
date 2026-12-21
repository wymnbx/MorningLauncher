"""抓「Java 版详情页（选加载器）」和顶部任务条两张实图。

跑法：python tools/_shot_loaders.py
"""
import os
import sys
import time

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJ not in sys.path:
    sys.path.insert(0, PROJ)

from PySide6.QtWidgets import QApplication

from core import config as core_config
from uiqt.app import ML, init_root

OUT = os.path.join(PROJ, "uiqt")


def pump(app, sec: float) -> None:
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents()
        time.sleep(0.02)


def main() -> int:
    app = QApplication(sys.argv)
    p = os.path.join(OUT, "_shot_loaders.json")
    if os.path.exists(p):
        os.remove(p)
    cfg = core_config.Config(p)
    cfg.load()
    cfg.set("bg_image", r"C:/Windows/Web/4K/Wallpaper/Windows/img0_2560x1600.jpg")
    cfg.set("theme_mode", "light")
    cfg.set("glass_mode", "semi")
    cfg.set("glass_alpha", 45)
    cfg.set("glass_radius", 14)
    init_root(cfg)
    w = ML(cfg)
    w.resize(1200, 820)
    w.show()
    pump(app, 6.0)

    # 任务条（手动喂一个假进度，只为出图）
    w._task_start("Java 1.20.1 · Fabric")
    w._task_step(62, "Java 1.20.1 · Fabric 62%")
    pump(app, 1.0)
    w.grab().save(os.path.join(OUT, "qt-task-bar.png"))
    w._task_end("")

    w.go(3)
    w.dl_tab(1)
    pump(app, 3.0)
    w._jv_open_detail({"id": "1.20.1", "type": "release"})
    t0 = time.time()
    while time.time() - t0 < 70:
        app.processEvents()
        if not w._jv_loading:
            break
        time.sleep(0.03)
    pump(app, 1.0)
    w.jv_radios["optifine"].setChecked(True)
    pump(app, 1.0)
    w.grab().save(os.path.join(OUT, "qt-java-loaders.png"))
    print("saved:", os.path.join(OUT, "qt-java-loaders.png"),
          os.path.join(OUT, "qt-task-bar.png"))
    return 0


if __name__ == "__main__":
    sys.exit(main())


