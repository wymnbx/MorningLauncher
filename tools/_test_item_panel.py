"""存档物品编辑：中文物品 + 任意 NBT 往返。

覆盖三件容易出 BUG 的事：
1) items 表能解析中文/英文/片段；片段多义必须返回空而不是瞎猜。
2) inv.set_item 写入 Unbreakable/Damage/Potion/SkullOwner/Lore/自定义键，再读回来原样还在。
3) 打开旧物品 → 读出的 nbt 回填面板 → 保存后不丢已有 tag；面板不弹窗、离屏也能用。

跑法：QT_QPA_PLATFORM=offscreen python tools/_test_item_panel.py
"""
import json
import os
import shutil
import sys
import tempfile

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJ not in sys.path:
    sys.path.insert(0, PROJ)

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from core import config as core_config
from core import inv, items, nbttree

FAIL = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global FAIL
    if cond:
        print(f"  OK   {name} {detail}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {detail}")


def make_world(path: str) -> None:
    root = nbttree.compound({
        "Data": nbttree.compound({
            "LevelName": nbttree.string("中文物品测试"),
            "GameType": nbttree.int_tag(0),
            "Player": nbttree.compound({
                "Inventory": nbttree.list_tag(nbttree.TAG_COMPOUND, []),
                "Health": nbttree.float_tag(20.0),
                "foodLevel": nbttree.int_tag(20),
                "XpLevel": nbttree.int_tag(0),
            }),
        })
    })
    nbttree.write_file(os.path.join(path, "level.dat"), root, nbttree.Container(False, "gzip"))


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="ml_item_")
    world = os.path.join(tmp, "world")
    os.makedirs(world)
    make_world(world)

    mc = os.path.join(PROJ, ".minecraft")
    ver = "26.4"

    print("[1] 物品表")
    tbl = items.table(mc, ver, log=lambda m: None)
    check("表够大", len(tbl) >= 2000, f"n={len(tbl)}")
    check("中文全名", items.resolve(tbl, "钻石剑") == "minecraft:diamond_sword")
    check("中英混排", items.resolve(tbl, "下界合金锭") == "minecraft:netherite_ingot")
    check("英文 id", items.resolve(tbl, "diamond_sword") == "minecraft:diamond_sword")
    check("带命名空间", items.resolve(tbl, "minecraft:stone") == "minecraft:stone")
    check("多义片段不瞎猜", items.resolve(tbl, "剑") == "")
    check("空格子空文本", items.resolve(tbl, "") == "")

    print("[2] NBT 写入 → 读回")
    extra = {"Unbreakable": 1, "Damage": 37, "Potion": "minecraft:strong_healing",
             "SkullOwner": "Notch", "RepairCost": 9,
             "AttributeModifiers": [{"AttributeName": "generic.max_health", "Amount": 2}],
             "display": {"Lore": [json.dumps({"text": "第一行"}, ensure_ascii=False),
                                  json.dumps({"text": "第二行"}, ensure_ascii=False)]}}
    inv.set_item(world, 0, "minecraft:diamond_sword", 1,
                 [{"id": "minecraft:sharpness", "lvl": 5}], "神剑", extra)
    data = inv.read(world, "java")
    row = [x for x in data["inventory"] if x["slot"] == 0][0]
    got = row.get("nbt") or {}
    check("id 对", row["id"] == "minecraft:diamond_sword")
    check("显示名在", row["custom"] == "神剑", repr(row["custom"]))
    check("附魔在", row["enchants"] and row["enchants"][0]["lvl"] == 5)
    check("无法破坏回来", got.get("Unbreakable") == 1, repr(got.get("Unbreakable")))
    check("损耗值回来", got.get("Damage") == 37, repr(got.get("Damage")))
    check("药水回来", got.get("Potion") == "minecraft:strong_healing")
    check("头颅主人回来", got.get("SkullOwner") == "Notch")
    check("自定义键回来", got.get("RepairCost") == 9)
    check("复杂标签原样回来", got.get("AttributeModifiers") == extra["AttributeModifiers"],
          json.dumps(got.get("AttributeModifiers"), ensure_ascii=False))
    lore = (got.get("display") or {}).get("Lore") or []
    check("Lore 两条回来", len(lore) == 2, json.dumps(lore, ensure_ascii=False))
    check("附魔没混进 nbt", "Enchantments" not in got)
    check("display.Name 没混进 nbt", "Name" not in (got.get("display") or {}))

    print("[3] UI 面板（离屏）")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication(sys.argv)
    cfg = core_config.Config(os.path.join(tmp, "cfg.json"))
    cfg.load()
    cfg.set("last_version", ver)
    from uiqt.app import ML, ItemPanel, init_root      # noqa: E402
    init_root(cfg)
    w = ML(cfg)
    w.resize(1100, 760)
    w.show()
    for _ in range(60):
        app.processEvents()

    panel = ItemPanel(w, None, "main") if False else None
    # 只测面板本身：拿一个假的 page 够用（save_item 不参与）
    class FakePage:
        platform = "java"

        def save_item(self, kind, data):
            self.last = data
            return True, "ok"

    fp = FakePage()
    panel = ItemPanel(w, fp, "main")
    check("编辑框是下拉+可编辑", panel.id_in.isEditable(), type(panel.id_in).__name__)
    check("列表有东西", panel.id_in.count() >= 50, f"n={panel.id_in.count()}")

    panel.open(0, row)
    check("旧物品 id 回填", panel.id_in.currentText() == "minecraft:diamond_sword",
          panel.id_in.currentText())
    check("无法破坏勾上", panel.unbreak.isChecked())
    check("损耗值回填", panel.dmg.value() == 37, str(panel.dmg.value()))
    check("药水回填", panel.potion.text() == "minecraft:strong_healing")
    check("头颅回填", panel.skull.text() == "Notch")
    check("Lore 回填", panel.lore.toPlainText().splitlines() == ["第一行", "第二行"],
          repr(panel.lore.toPlainText()))
    rows_now = {k: (kind, (w.value() if kind in ("int", "flags") else w.text()))
                for _r, k, kind, w in panel.nbt_rows}
    check("常用项变成一行", rows_now.get("RepairCost") == ("int", 9), str(rows_now))
    check("复杂标签进高级框", "AttributeModifiers" in panel.extra.toPlainText())
    check("有复杂标签时高级框自动展开", panel.extra.isVisible())

    # 新人用法：下拉选「可破坏方块」→ 填中文/英文 id → 自动补命名空间
    panel._add_nbt("CanDestroy", None)
    can_row = next((w for _r, k, _kind, w in panel.nbt_rows if k == "CanDestroy"), None)
    check("向导加得进去", can_row is not None)
    can_row.setText("stone, 橡木原木")
    panel._add_nbt("HideFlags", None)          # 填 0 = 不写，别塞垃圾
    for _app in range(10):
        app.processEvents()
    check("内容没撑破面板（右侧控件不被裁）",
          panel._inner.width() <= panel.width() - 2,
          f"inner={panel._inner.width()} panel={panel.width()}")

    # 改中文名 → 保存 → 英文 id 和 NBT 都还在
    panel.id_in.setCurrentIndex(-1)
    panel.id_in.setEditText("金苹果")
    panel.dmg.setValue(11)
    panel.save = getattr(panel, "_save")
    panel._save()
    got = fp.last
    check("中文变英文", got["id"] == "minecraft:golden_apple", got["id"])
    check("NBT 透传到 page", (got.get("nbt") or {}).get("Damage") == 11, json.dumps(got.get("nbt")))
    check("旧自定义键没丢", (got.get("nbt") or {}).get("RepairCost") == 9)
    check("可破坏方块变成列表", (got.get("nbt") or {}).get("CanDestroy") ==
          ["minecraft:stone", "minecraft:oak_log"], str((got.get("nbt") or {}).get("CanDestroy")))
    check("空白项不写", "HideFlags" not in (got.get("nbt") or {}))
    check("复杂标签保存后不丢", (got.get("nbt") or {}).get("AttributeModifiers") ==
          extra["AttributeModifiers"])
    check("附魔仍带", got["enchants"] and
          str(got["enchants"][0]["id"]).split(":")[-1] == "sharpness", str(got["enchants"]))

    # 片段多义 → 不给结果，提示从列表选
    panel.id_in.setCurrentIndex(-1)
    panel.id_in.setEditText("剑")
    panel._save()
    check("多义不落盘", fp.last is got, panel.note.text())

    # JSON 写坏 → 不落盘，提示
    panel.id_in.setCurrentIndex(-1)
    panel.id_in.setEditText("钻石剑")
    panel.extra.setPlainText("{坏 json")
    panel._save()
    check("坏 JSON 不落盘", fp.last is got, panel.note.text())
    check("坏 JSON 有提示", "JSON" in panel.note.text(), panel.note.text())

    w.close()
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"\nFAIL={FAIL}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
