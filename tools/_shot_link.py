"""真机抓联机页：浅色/深色两张，顺便把「下载→启动→待机」真跑一遍。"""
import json
import os
import sys
import time

os.environ["QT_QPA_PLATFORM"] = "windows"

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from PySide6.QtWidgets import QApplication  # noqa: E402

from core import config as core_config  # noqa: E402
from uiqt import app as A  # noqa: E402

with open(os.path.join(BASE, "config.json"), encoding="utf-8") as f:
    src = json.load(f)
src["bg_image"] = "H:/ddd/图片/2026-08-20_16.32.10.png"
src["glass_mode"] = "full"
src["bg_dim"] = 0
src["theme_mode"] = "light"
src["platform"] = "java"
tmp = os.path.join(BASE, "uiqt", "tmpcfg_link_shot.json")
with open(tmp, "w", encoding="utf-8") as f:
    json.dump(src, f, ensure_ascii=False)

qapp = QApplication(sys.argv)
cfg = core_config.Config(tmp)
win = A.ML(cfg)
win.resize(1280, 820)
win.show()
A.ML.load_hot = lambda self: None
win.scan()
for _ in range(60):
    qapp.processEvents()
    time.sleep(0.1)

win.go(A.LINK_NAV)
page = win.link_page
# 让页面真的去准备（第一次会下载 8 MB，之后秒开）
t0 = time.time()
while time.time() - t0 < 90:
    qapp.processEvents()
    if page.port or page.stage in ("error",):
        break
    time.sleep(0.1)
for _ in range(60):
    qapp.processEvents()
    time.sleep(0.1)

win.grab().save(os.path.join(BASE, "uiqt", "qt-link-light.png"))
print("状态：", page.stage, "| 端口：", page.port, "| 副标题：", page.sub.text())
print("徽章：", page.badge.text(), "| 提示：", page.tip.text())

# 假造一个「房间已开」的样子（先把轮询停掉，免得被真实状态覆盖），抓深色
page.timer.stop()
page.stage = "host-ok"
page.room = "U/8F3A-QK2M-7XZP-4DCE"
page.direct = ""
page.profiles = [{"name": "RuoYi", "kind": "HOST"}, {"name": "Steve", "kind": "GUEST"}]
page.last_index = 0
page._render()
win.set_mode("dark")
for _ in range(20):
    qapp.processEvents()
    time.sleep(0.1)
win.grab().save(os.path.join(BASE, "uiqt", "qt-link-dark.png"))
print("深色徽章：", page.badge.text(), "| 成员：", page.mem_lab.text())
