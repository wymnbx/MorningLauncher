"""离屏验证：实例页不再只认 Java —— 切到基岩版也要能列、能选、能看、能删、能还原。"""
import json
import os
import shutil
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ML_QUIET"] = "1"

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from PySide6.QtWidgets import QApplication  # noqa: E402

from core import bedrock  # noqa: E402
from core import config as core_config  # noqa: E402
from core import gamedata, instances, paths  # noqa: E402
from uiqt import app as A  # noqa: E402

fail = 0


def ck(name, cond, extra=""):
    global fail
    print(("[OK]   " if cond else "[FAIL] ") + name + (("  → " + str(extra)) if extra and not cond else ""))
    if not cond:
        fail += 1


tmp = tempfile.mkdtemp(prefix="mlinstbed_")
mc = os.path.join(tmp, ".minecraft")
os.makedirs(mc)

# ---- Java 侧：一个正常版本 ----
jd = paths.version_dir(mc, "1.21-java")
os.makedirs(jd, exist_ok=True)
with open(os.path.join(jd, "1.21-java.json"), "w", encoding="utf-8") as f:
    json.dump({"id": "1.21-java", "type": "release"}, f)
open(os.path.join(jd, "1.21-java.jar"), "wb").write(b"PK\x03\x04")

# ---- 基岩侧：两个解包实例（GDK 形态：有 exe + .gdk_instance 标记）----
bed_root = os.path.join(tmp, "bed")
inst_base = bedrock.instances_dir(bed_root)


def make_gdk(name: str, exe_body: bytes = b"MZ") -> str:
    p = os.path.join(inst_base, name)
    os.makedirs(p, exist_ok=True)
    open(os.path.join(p, "Minecraft.Windows.exe"), "wb").write(exe_body)
    open(os.path.join(p, bedrock.GDK_MARKER), "w", encoding="utf-8").write("1\n")
    # 内容目录（com.mojang 布局）
    for folder in ("minecraftWorlds", "behavior_packs", "resource_packs", "skin_packs"):
        os.makedirs(os.path.join(p, "data", "com.mojang", folder), exist_ok=True)
    for i in range(2):
        os.makedirs(os.path.join(p, "data", "com.mojang", "minecraftWorlds", f"w{i}"), exist_ok=True)
    os.makedirs(os.path.join(p, "data", "com.mojang", "behavior_packs", "bp1"), exist_ok=True)
    return p


bed_a = make_gdk("1.21.90-gdk")
bed_b = make_gdk("1.20.80-gdk")
ck("基岩实例被识别出来", len(bedrock.list_instances(bed_root)) == 2, bedrock.list_instances(bed_root))

cfg = core_config.Config(os.path.join(tmp, "config.json"))
cfg.set("mc_dir", mc)
cfg.set("platform", "bedrock")
cfg.set("bedrock_versions_dir", bed_root)

A.ML.scan = lambda self: None            # 不联网、不扫真实目录
A.ML.load_hot = lambda self: None
A.instances.apply_default_isolation = lambda c: []
bedrock.versions_root = lambda root="": bed_root     # 基岩实例根指向测试目录

qapp = QApplication(sys.argv)
win = A.ML(cfg)
win.resize(1280, 820)
win.show()
win.versions = [{"id": "1.21-java", "has_jar": True, "is_modded": False}]

# ======================================================= 1. 基岩侧
win.platform = "bedrock"
win._refresh_instances()
rows = win.inst_data
ck("基岩侧列出 2 个实例", len(rows) == 2, [r["id"] for r in rows])
ck("实例被标成 bedrock", all(r.get("kind") == "bedrock" for r in rows))
ck("默认选中第一个", win.cur_inst == rows[0]["id"], win.cur_inst)
ck("副标题说明基岩实例", "基岩实例" in win.inst_sub.text(), win.inst_sub.text())
ck("左侧卡片数 = 实例数", win.inst_list.count() >= 2)

detail = win.inst_stats.text()
ck("详情在统计世界/包", ("世界" in detail) or ("正在统计" in detail), detail)
for _ in range(80):                     # 统计是后台线程，等它把数量填上（占位文案里也有「世界」两个字，别提前 break）
    qapp.processEvents()
    if "占用" in win.inst_stats.text():
        break
    time.sleep(0.05)
ck("统计到了世界数量", "世界 2 个" in win.inst_stats.text(), win.inst_stats.text())
ck("统计到了行为包数量", "行为包 1 个" in win.inst_stats.text(), win.inst_stats.text())
ck("统计里有占用", "占用" in win.inst_stats.text(), win.inst_stats.text())

# 选中第二个
win._select_inst(bed_b)
ck("选中第二个实例", win.cur_inst == bed_b)
ck("记到配置里的启动实例", str(cfg.get("last_bedrock_instance")) == bed_b, cfg.get("last_bedrock_instance"))
ck("记到配置里的实例名", str(cfg.get("bedrock_instance")) == os.path.basename(bed_b))

# 选中后内容页跟着换
combo = win.content_combo
ck("内容页下拉也认基岩实例", combo.count() == 2, [combo.itemText(i) for i in range(combo.count())])
ck("内容页指向同一个实例", str(combo.currentData()) == bed_b, combo.currentData())
folders = win._content_folders()
ck("内容页世界目录在实例里", bed_b in (folders.get("saves") or ""), folders.get("saves"))

# ---- 版本隔离开关（详情页）：默认隔离，关了写进配置、路径跟着换 ----
bedrock._game_running = lambda: True      # 测试里别真去动 %APPDATA% 的目录联接
ck("基岩详情有版本隔离开关", hasattr(win, "bed_iso_chk") and win.bed_iso_chk.isChecked(),
   getattr(win, "bed_iso_chk", None))
ck("基岩列表行标了隔离", any(r.get("isolated") for r in win.inst_data if r["id"] == bed_b))
ck("默认隔离时内容页指向这个实例自己的数据",
   bed_b in (folders.get("saves") or "") and os.path.join("data", "com.mojang") in (folders.get("saves") or ""),
   folders.get("saves"))
win.bed_iso_chk.setChecked(False)
qapp.processEvents()
ck("关掉隔离写进配置", bedrock.is_isolated(cfg, bed_b) is False)
ck("配置按实例记", bedrock.iso_key(bed_b) in (cfg.get("bedrock_isolation") or {}),
   cfg.get("bedrock_isolation"))
ck("状态栏说明这次没切成（游戏在跑）", "版本隔离" in win.status.text() and "没切换成功" in win.status.text(),
   win.status.text())
ck("开关跟着变成关", hasattr(win, "bed_iso_chk") and not win.bed_iso_chk.isChecked())
ck("列表行的隔离标记没了", not any(r.get("isolated") for r in win.inst_data if r["id"] == bed_b))
folders_off = win._content_folders()
ck("关掉后内容页仍认实例自带的数据目录",
   bed_b in (folders_off.get("saves") or ""), folders_off.get("saves"))
# 没有自带 com.mojang 的实例：隔离 → isolation，不隔离 → 启动器共享目录
bare = os.path.join(inst_base, "1.22.0-nodata")
os.makedirs(bare, exist_ok=True)
on_dirs = bedrock.instance_comj_dirs(bare, True)
off_dirs = bedrock.instance_comj_dirs(bare, False)
ck("隔离时存档目录在实例 isolation 里",
   bool(on_dirs) and "isolation" in on_dirs[0] and bare in on_dirs[0], on_dirs)
ck("不隔离时存档目录在启动器共享 bedrock_data 里",
   bool(off_dirs) and "bedrock_data" in off_dirs[0] and bare not in off_dirs[0], off_dirs)
shutil.rmtree(bare, ignore_errors=True)
win.bed_iso_chk.setChecked(True)
qapp.processEvents()
ck("再打开隔离写回配置", bedrock.is_isolated(cfg, bed_b) is True)

# 复制/重命名被挡
win._inst_copy()
ck("基岩实例不给复制", "复制" in win.status.text(), win.status.text())
win._inst_rename()
ck("基岩实例不给重命名", "改名" in win.status.text() or "不支持" in win.status.text(), win.status.text())

# ======================================================= 2. 删除 + 回收站
win._select_inst(bed_a)
win._inst_delete()
moved = os.path.join(mc, gamedata.RECYCLE)
ck("实例目录真的移走了", not os.path.isdir(bed_a))
ck("回收站目录存在", os.path.isdir(moved))
rows = gamedata.list_recycle(mc)
inst_rows = [r for r in rows if (r.get("instance") or {}).get("kind") == "bedrock"]
ck("回收站认得这是基岩实例", len(inst_rows) == 1, rows)
ck("回收站里那条是目录", bool(inst_rows[0]["is_dir"]))
ck("到期删完只剩 1 个实例", len(win._bedrock_inst_rows()) == 1, win._bedrock_inst_rows())

# 还原：要回到 bedrock_versions，不能塞进 saves
page = A.RecyclePage(win, mc)
page._restore(inst_rows[0])
ck("还原回 bedrock_versions", os.path.isdir(bed_a), bed_a)
ck("没被塞进 saves", not os.path.exists(os.path.join(mc, "saves", os.path.basename(bed_a))))
ck("还原后列表又有 2 个", len(win._bedrock_inst_rows()) == 2)

# ======================================================= 3. Java 侧不受影响
win.platform = "java"
win.cur_inst = ""
win._refresh_instances()
ck("Java 侧还是列 Java 版本", len(win.inst_data) == 1, win.inst_data)
ck("Java 实例不带 bedrock 标记", win.inst_data[0].get("kind") is None)
ck("Java 副标题没串成基岩", "基岩实例" not in win.inst_sub.text(), win.inst_sub.text())
ck("Java 侧详情是模组/存档", "模组" in win.inst_stats.text() or "正在统计" in win.inst_stats.text(),
   win.inst_stats.text())

# Java 实例删除也会打标记（不然回收站会把它当存档还原到 saves 里）
instances.delete(mc, cfg, "1.21-java", recycle=True)
jrows = [r for r in gamedata.list_recycle(mc) if (r.get("instance") or {}).get("kind") == "java"]
ck("Java 实例删除后回收站有标记", len(jrows) == 1, gamedata.list_recycle(mc))

# ======================================================= 4. 空状态
win.platform = "bedrock"
shutil.rmtree(inst_base, ignore_errors=True)
win.cur_inst = ""
win._refresh_instances()
ck("没有基岩实例时列表为空", win.inst_data == [])
ck("空状态提示去下载页", "基岩实例" in win.inst_sub.text())

print("\n结果：", "全部通过" if not fail else f"{fail} 项失败")
shutil.rmtree(tmp, ignore_errors=True)
sys.exit(1 if fail else 0)
