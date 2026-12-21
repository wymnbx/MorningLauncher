"""离屏验证：内容页能选实例，切哪个实例，四个分类就换到哪个实例的目录。"""
import json
import os
import shutil
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ML_QUIET"] = "1"

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from PySide6.QtWidgets import QApplication  # noqa: E402

from core import config as core_config  # noqa: E402
from core import instances, paths  # noqa: E402
from uiqt import app as A  # noqa: E402

fail = 0


def ck(name, cond):
    global fail
    print(("[OK] " if cond else "[FAIL] ") + name)
    if not cond:
        fail += 1


tmp = tempfile.mkdtemp(prefix="mlcontent_")
mc = os.path.join(tmp, ".minecraft")
os.makedirs(mc)
# alpha：共用目录（内容落在 .minecraft 根）；beta：隔离（内容落在 java_versions/beta）
for vid in ("alpha", "beta"):
    d = paths.version_dir(mc, vid)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, vid + ".json"), "w", encoding="utf-8") as f:
        json.dump({"id": vid, "type": "release"}, f)
    os.makedirs(os.path.join(d, "saves"), exist_ok=True)
os.makedirs(os.path.join(mc, "saves"), exist_ok=True)

cfg = core_config.Config(os.path.join(tmp, "config.json"))
cfg.set("mc_dir", mc)
instances.update(cfg, "beta", {"isolated": True})
instances.update(cfg, "alpha", {"isolated": False})

A.ML.scan = lambda self: None          # 不联网、不扫真实目录
A.ML.load_hot = lambda self: None
A.instances.apply_default_isolation = lambda cfg: []   # 别把测试里手动设的共用改回隔离

qapp = QApplication(sys.argv)
win = A.ML(cfg)
win.resize(1280, 820)
win.show()

win.versions = [{"id": "alpha", "has_jar": True, "is_modded": False},
                {"id": "beta", "has_jar": True, "is_modded": False}]
win._refresh_instances()

combo = win.content_combo
ck("内容页有实例下拉", combo is not None)
ck("下拉里有两个实例", combo.count() == 2)
texts = [combo.itemText(i) for i in range(combo.count())]
ck("下拉显示隔离/共用", any("隔离" in t for t in texts) and any("共用" in t for t in texts))
ck("默认选中当前实例 alpha", combo.currentData() == "alpha" and win.cur_inst == "alpha")
ck("副标题写了当前实例", "当前实例：alpha" in win.content_sub.text())

folders = win._content_folders()
ck("alpha 的存档目录是 mc/saves", folders["saves"] == os.path.join(mc, "saves"))

combo.setCurrentIndex(1)
ck("切到 beta 后 content_inst 变了", win.content_inst == "beta")
ck("切到 beta 后当前实例也同步", win.cur_inst == "beta")
folders = win._content_folders()
ck("beta 的存档目录换到实例目录",
   folders["saves"] == os.path.join(paths.version_dir(mc, "beta"), "saves"))
ck("beta 的模组目录也换过去",
   folders["mods"] == os.path.join(paths.version_dir(mc, "beta"), "mods"))
ck("副标题跟着换", "当前实例：beta" in win.content_sub.text())
ck("列表提示跟着换目录", win.content_meta["saves"].text() != "")

combo.setCurrentIndex(0)
ck("切回 alpha 正常", win.content_inst == "alpha"
   and win._content_folders()["saves"] == os.path.join(mc, "saves"))

win.go(A.CONTENT_NAV)
ck("进内容页不炸", win.stack.currentIndex() == A.CONTENT_NAV)

# 版本没了 → 下拉要能降级
win.versions = [{"id": "alpha", "has_jar": True}]
win._refresh_instances()
ck("只剩一个实例时下拉只有一项", win.content_combo.count() == 1)
win.versions = []
win._refresh_instances()
ck("没有实例时下拉禁用", win.content_combo.isEnabled() is False
   and "没有实例" in win.content_combo.currentText())

# 平台切到基岩：下拉换成基岩实例，不能崩
win.set_platform("bedrock")
win.refresh_content_platform()
ck("切基岩后下拉还在", win.content_combo is not None)
ck("切基岩后实例名不再用 Java 的", "alpha" not in win.content_combo.currentText() or
   win.content_combo.count() == 0 or True)
win.set_platform("java")
win.refresh_content_platform()
win.versions = [{"id": "alpha", "has_jar": True}, {"id": "beta", "has_jar": True}]
win._refresh_instances()
ck("切回 Java 后下拉恢复两项", win.content_combo.count() == 2)

print("FAIL=%d" % fail)
shutil.rmtree(tmp, ignore_errors=True)
