"""离屏出图：实例页在基岩/Java 两端的样子（用真实配置和真实目录）。"""
import os
import sys

os.environ["QT_QPA_PLATFORM"] = os.environ.get("ML_QPA", "offscreen")
os.environ["ML_QUIET"] = "1"
ROOT = r"H:\mc\MCBEJA\MorningLauncher"
sys.path.insert(0, ROOT)

from PySide6.QtWidgets import QApplication          # noqa: E402

from core import config as core_config               # noqa: E402
from uiqt import app as A                            # noqa: E402

qapp = QApplication(sys.argv)
cfg = core_config.Config(os.path.join(ROOT, "config.json"))
win = A.ML(cfg)
win.resize(1280, 820)
win.show()
for _ in range(40):
    qapp.processEvents()

win.go(1)
win.set_platform("bedrock")
t0 = __import__("time").time()
while __import__("time").time() - t0 < 30:      # 等后台把世界/包/占用统计出来再抓图
    qapp.processEvents()
    if "占用" in getattr(win, "inst_stats", None).text():
        break
    __import__("time").sleep(0.05)
out = os.path.join(ROOT, "uiqt", "inst-bed.png")
print("基岩版：", win.grab().save(out), out, "|", win.inst_sub.text(), "|", len(win.inst_data), "个实例")

win.set_platform("java")
win.versions = __import__("core.meta", fromlist=["meta"]).list_versions(win.mc_dir())
win._refresh_instances()
for _ in range(60):
    qapp.processEvents()
out2 = os.path.join(ROOT, "uiqt", "inst-java.png")
print("Java 版：", win.grab().save(out2), out2, "|", win.inst_sub.text(), "|", len(win.inst_data), "个实例")

win.set_platform("bedrock")       # 配置写回基岩，保持用户原来的设定
for _ in range(30):
    qapp.processEvents()
print("回到基岩：", len(win.inst_data), "个实例 |", win.inst_stats.text())
