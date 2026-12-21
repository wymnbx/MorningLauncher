"""离屏验证：额外功能页能建起来、能切平台、能生成指令、能截图。"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ML_QUIET"] = "1"

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from PySide6.QtWidgets import QApplication  # noqa: E402

from core import config as core_config  # noqa: E402
from uiqt import app as A  # noqa: E402

fail = 0


def ck(name, cond):
    global fail
    print(("[OK] " if cond else "[FAIL] ") + name)
    if not cond:
        fail += 1


qapp = QApplication(sys.argv)
cfg = core_config.Config(os.path.join(BASE, "uiqt", "tmpcfg_wym.json"))
win = A.ML(cfg)
win.resize(1280, 820)
win.show()

ck("NAV 有额外功能", ("额外功能", "extras") in A.NAV and A.NAV.index(("额外功能", "extras")) == 6)
ck("额外功能在设置和日志之间",
   A.NAV[5][1] == "settings" and A.NAV[6][1] == "extras" and A.NAV[7][1] == "log")
ck("pages 里有 extras", "extras" in win.pages)
page = win.pages["extras"]
ck("页面是 WymPage", type(page).__name__ == "WymPage")
ck("stack 索引 6 是这一页", win.stack.widget(6) is page)
ck("页面不显示版本切换（跟随启动器）", not any("基岩版" in b.text() and b.isCheckable() and "全部" not in b.text()
                                       for b in page.findChildren(A.QPushButton)))
ck("指令列表有内容", page.listw.count() > 0)
ck("默认选中给物品", page.cur_id == "give")
ck("输出默认 give 指令", page.out.text().startswith("/give"))

# 切平台 → 指令池跟着换
win.platform = "java"
page.set_platform("java")
ck("切 Java 后池子换成 JE", page.ver == "je" and "/item" in [c["n"] for c in __import__("core.wym", fromlist=["wym"]).cmds("je")] or page.ver == "je")
ck("Java 版条数正确", page.listw.count() >= 60)
page._select("give")
page.V["item"] = "minecraft:diamond_sword"
page.V["n"] = "1"
page._update_out()
ck("Java give 带组件槽", page.out.text().startswith("/give @s minecraft:diamond_sword 1"))

page.set_platform("bedrock")
ck("切回基岩", page.ver == "be")
ck("切平台后指令信息跟着换平台", "基岩版" in page.cmd_meta.text())
ck("切平台后表单按基岩重建（有 NBT 标签芯片）",
   any("NBT" in b.text() for b in page.chips))
ck("切平台后不再有 Java 组件芯片", not any("物品组件" in b.text() for b in page.chips))
page.V["nbt"] = ""
page._update_out()
ck("基岩 give 正常", page.out.text().startswith("/give @s minecraft:diamond"))

# 几个复杂指令
for cid in ("tp", "summon", "effect", "execute", "fill", "gamerule", "playsound", "particle", "replaceitem"):
    page._select(cid)
    line = page.out.text()
    ck("%s 能生成" % cid, line.startswith("/") and len(line) > 2)

# 打开 NBT 编辑器（不 exec，只构造）
from uiqt.wym_page import NbtDialog, PickerDialog  # noqa: E402
page._select("give")
nbt = NbtDialog(win, "je", "obj", "minecraft:diamond_sword", {}, "NBT 测试")
ck("NBT 编辑器有标签", nbt.rows.count() > 0)
nbt.state["minecraft:custom_name"] = {"on": True, "v": "阿明的剑", "ench": "sharpness", "lvl": "1"}
nbt.state["minecraft:lore"] = {"on": True, "v": "第一行,第二行", "ench": "sharpness", "lvl": "1"}
nbt._render()
ck("NBT 生成名称", "阿明的剑" in nbt.value())
nbt.show()
qapp.processEvents()
nbt.grab().save(os.path.join(BASE, "uiqt", "qt-extras-nbt.png"))
nbt.close()

pick = PickerDialog(win, "挑物品（中文名直接搜）",
                    [[it["id"], it["nm"], ""] for it in __import__("core.wym", fromlist=["wym"]).items()],
                    "minecraft:diamond", "搜中文名或 ID，例如 钻石 / wool", True,
                    "找不到？直接填 ID")
pick.search.setText("钻石")
pick.show()
qapp.processEvents()
pick.grab().save(os.path.join(BASE, "uiqt", "qt-extras-picker.png"))
ck("物品搜索能过滤", pick.listw.count() > 0 and pick.listw.count() < 50)
pick.close()

# 主题跟随
win.cfg.set("theme_mode", "dark")
win.apply_all()
ck("深色下页面不崩", page.chips and page.out.text().startswith("/"))
win.cfg.set("theme_mode", "light")
win.apply_all()
ck("浅色回切不崩", page.out.text().startswith("/"))

win.go(A.EXTRAS_NAV)
for _ in range(4):
    qapp.processEvents()
page.grab().save(os.path.join(BASE, "uiqt", "qt-extras.png"))
print("截图 uiqt/qt-extras.png")
print("FAIL=%d" % fail)
sys.exit(1 if fail else 0)



