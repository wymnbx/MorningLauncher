import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication, QScrollArea

from core import worlds
from uiqt import app as A

INST = (r"H:\mc\MCBEJA\MorningLauncher\.minecraft\bedrock_versions\1.26.7003.0")

p = os.path.join(A.PROJ, "uiqt", "_shot_world.json")
if os.path.exists(p):
    os.remove(p)
cfg = A.core_config.Config(p)
cfg.load()
cfg.set("bg_image", r"C:/Windows/Web/4K/Wallpaper/Windows/img0_2560x1600.jpg")
cfg.set("theme_mode", "light")
cfg.set("glass_mode", "semi")
cfg.set("glass_alpha", 45)
cfg.set("glass_radius", 14)
cfg.set("bg_dim", 45)
cfg.set("last_bedrock_instance", INST)
A.init_root(cfg)
qa = QApplication(sys.argv)
w = A.ML(cfg)
w.resize(1200, 820)
w.show()
t0 = time.time()
while time.time() - t0 < 8:
    qa.processEvents()
    time.sleep(0.03)

def shot(name):
    """整窗 grab 会把滚动区画歪，直接截窗口在屏幕上的样子。"""
    for _ in range(25):
        qa.processEvents()
        time.sleep(0.02)
    w.raise_()
    w.activateWindow()
    for _ in range(10):
        qa.processEvents()
        time.sleep(0.02)
    pix = w.screen().grabWindow(w.winId())
    pix.save(os.path.join(A.PROJ, "uiqt", name))

w.cfg.set("bedrock_instance", INST)
w.set_platform("bedrock")
try:
    w._fill_bedrock()
except Exception as e:  # noqa: BLE001
    print("bedrock fill err", e)
w.go(2)
t0 = time.time()
while time.time() - t0 < 6:
    qa.processEvents()
    time.sleep(0.03)

for s in w.findChildren(QScrollArea):
    s.viewport().repaint()
for _ in range(20):
    qa.processEvents()
shot("qt-content-bed.png")
print("saved qt-content-bed.png")

folders = w._content_folders()
rows = worlds.scan(folders.get("saves") or "", "bedrock")
print("世界:", [worlds.world_title(r) for r in rows])
if rows:
    w._open_world(rows[-1])
    t0 = time.time()
    while time.time() - t0 < 3:
        qa.processEvents()
        time.sleep(0.03)
    for s in w.findChildren(QScrollArea):
        s.viewport().repaint()
    for _ in range(20):
        qa.processEvents()
    shot("qt-world.png")
    print("saved qt-world.png（含规则页）")
    w._world_page.set_tab(1)
    for _ in range(20):
        qa.processEvents()
    shot("qt-world-player.png")
    print("saved qt-world-player.png")

# 有玩家数据的世界：物品栏 + 展开的编辑面板
RICH = (r"H:\mc\MCBEJA\MorningLauncher\.minecraft\bedrock_versions\1.26.7003.0"
        r"\config\BedrockBoot2\isolation\Users\9647337429840522698\games\com.mojang"
        r"\minecraftWorlds\kbiUmT8SvcU=")
w._open_world({"path": RICH, "name": "kbiUmT8SvcU=", "title": "测试存档",
               "edition": "bedrock", "version": "", "icon": "", "last_played": 0,
               "size": 0})
t0 = time.time()
while time.time() - t0 < 2:
    qa.processEvents()
    time.sleep(0.03)
w._world_page.set_tab(1)
t0 = time.time()
while time.time() - t0 < 2:
    qa.processEvents()
    time.sleep(0.03)

w._world_page.set_tab(2)
w._world_page._edit_item(0, "main")
t0 = time.time()
while time.time() - t0 < 2:
    qa.processEvents()
    time.sleep(0.03)
for s in w.findChildren(QScrollArea):
    s.viewport().repaint()
for _ in range(20):
    qa.processEvents()
shot("qt-world-inv.png")
print("saved qt-world-inv.png")

w.close_sub_page()
t0 = time.time()
while time.time() - t0 < 2:
    qa.processEvents()
    time.sleep(0.03)
w._recycle_dialog()
t0 = time.time()
while time.time() - t0 < 2:
    qa.processEvents()
    time.sleep(0.03)
for s in w.findChildren(QScrollArea):
    s.viewport().repaint()
for _ in range(15):
    qa.processEvents()
shot("qt-recycle.png")
print("saved qt-recycle.png")

# 基岩三个包页：行为包 / 资源包 / 皮肤包
for key, out in (("mods", "qt-content-bed-bp.png"),
                 ("resourcepacks", "qt-content-bed-rp.png"),
                 ("shaderpacks", "qt-content-bed-skin.png")):
    w.content_tab(key)
    for _ in range(20):
        qa.processEvents()
    for s in w.findChildren(QScrollArea):
        s.viewport().repaint()
    for _ in range(15):
        qa.processEvents()
    shot(out)
    print("saved", out, "项数:", len(w.content_items.get(key, [])))

w.cfg.save = lambda *a, **k: None
