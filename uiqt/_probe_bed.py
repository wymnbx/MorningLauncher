"""临时探针：基岩平台的四大内容标签能不能安全填充。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402

from core import config as core_config  # noqa: E402
from uiqt.app import ML, init_root  # noqa: E402

app = QApplication(sys.argv)
cfg = core_config.Config(os.path.join(os.environ["TEMP"], "_probe_bed.json"))
cfg.load()
init_root(cfg)
w = ML(cfg)
w.resize(1200, 820)
w.show()
for _ in range(30):
    app.processEvents()

w.platform = "bedrock"
w._sync_platform()
for _ in range(20):
    app.processEvents()
print("content folders:", w._content_folders())
w.go(2)
for key in ("saves", "mods", "resourcepacks", "shaderpacks"):
    w.content_tab(key)
for _ in range(30):
    app.processEvents()
print("saves meta:", w.content_meta["saves"].text())
print("mods meta:", w.content_meta["mods"].text())
w.grab().save(os.path.join(os.path.dirname(os.path.abspath(__file__)), "_probe_bed_content.png"))
w.cfg.save = lambda *a, **k: None
w.close()
print("done")
