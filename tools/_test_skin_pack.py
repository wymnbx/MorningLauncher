"""皮肤包：导入要落到 skin_packs、内容页能列出来、能删能还原。

跑法：python tools/_test_skin_pack.py
"""
import json
import os
import shutil
import sys
import tempfile
import zipfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from core import gamedata                                    # noqa: E402

FAIL = []


def ck(name: str, ok: bool, info: str = "") -> None:
    print(("  OK   " if ok else "  FAIL ") + name + (("  " + str(info)) if info else ""))
    if not ok:
        FAIL.append(name)


def make_skin_pack(path: str, pack_name: str, nested: bool = False) -> None:
    manifest = {
        "format_version": 2,
        "header": {"name": pack_name, "uuid": "0f1d2c33-1111-4222-8333-444455556666",
                   "version": [1, 0, 0]},
        "modules": [{"type": "skin_pack", "uuid": "0f1d2c33-7777-4222-8333-444455556666",
                     "version": [1, 0, 0]}],
    }
    prefix = "冰蓝皮肤/" if nested else ""
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr(prefix + "manifest.json", json.dumps(manifest, ensure_ascii=False))
        zf.writestr(prefix + "skins.json", json.dumps(
            {"skins": [{"geometry": "geometry.humanoid.custom",
                        "texture": "skin.png", "type": "free"}]}, ensure_ascii=False))
        zf.writestr(prefix + "skin.png", b"\x89PNG\r\n\x1a\n")


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="mlskin_")
    pack = os.path.join(tmp, "冰蓝皮肤.mcpack")
    make_skin_pack(pack, "冰蓝皮肤")
    comj = os.path.join(tmp, "com.mojang")
    os.makedirs(comj)

    got = gamedata.import_addon(pack, comj)
    ck("导入返回了包名", got == ["冰蓝皮肤"], got)
    ck("落在 skin_packs 而不是 resource_packs",
       os.path.isdir(os.path.join(comj, "skin_packs", "冰蓝皮肤")),
       ",".join(os.listdir(comj)))
    ck("resource_packs 里没有偷放的皮肤包",
       not os.path.isdir(os.path.join(comj, "resource_packs", "冰蓝皮肤")))
    ck("manifest 到了包根", os.path.isfile(os.path.join(comj, "skin_packs", "冰蓝皮肤", "manifest.json")))

    items = gamedata.scan(os.path.join(comj, "skin_packs"), "bedrock", "skin_packs")
    ck("内容页能扫到皮肤包", len(items) == 1 and items[0]["name"] == "冰蓝皮肤",
       [i["name"] for i in items])

    # 同名再导一次：不覆盖，自动改名
    gamedata.import_addon(pack, comj)
    items = gamedata.scan(os.path.join(comj, "skin_packs"), "bedrock", "skin_packs")
    ck("重名自动改名不覆盖", len(items) == 2, [i["name"] for i in items])

    # 禁用 / 启用（改后缀）
    first = [i for i in items if i["name"] == "冰蓝皮肤"][0]
    gamedata.set_enabled(first, False)
    items = gamedata.scan(os.path.join(comj, "skin_packs"), "bedrock", "skin_packs")
    off = [i for i in items if i["name"] == "冰蓝皮肤"]
    ck("能禁用（加 .disabled）", off and off[0]["enabled"] is False)
    ck("禁用后文件夹真的改名了",
       os.path.isdir(os.path.join(comj, "skin_packs", "冰蓝皮肤.disabled")))
    gamedata.set_enabled(off[0], True)
    ck("能再启用回来",
       os.path.isdir(os.path.join(comj, "skin_packs", "冰蓝皮肤"))
       and not os.path.isdir(os.path.join(comj, "skin_packs", "冰蓝皮肤.disabled")))

    # 删除 → 回收站 → 还原
    item = [i for i in gamedata.scan(os.path.join(comj, "skin_packs"), "bedrock", "skin_packs")
            if i["name"] == "冰蓝皮肤"][0]
    inst = os.path.join(tmp, "inst")
    os.makedirs(inst)
    gamedata.move_to_recycle([item["path"]], inst)
    ck("删除后原处没了", not os.path.isdir(item["path"]))
    ent = [e for e in gamedata.list_recycle(inst) if e.get("name") == "冰蓝皮肤"]
    ck("回收站里有这条", bool(ent))
    if ent:
        back = gamedata.restore_from_recycle(ent[0], os.path.join(comj, "skin_packs"))
        ck("能还原回 skin_packs", os.path.isdir(os.path.join(comj, "skin_packs", "冰蓝皮肤")), back)

    # 包里套一层目录的 .mcpack：解出来要把 manifest 提到包根
    nested = os.path.join(tmp, "套娃.mcpack")
    make_skin_pack(nested, "套娃皮肤", nested=True)
    gamedata.import_addon(nested, comj)
    ck("套娃包也能落到 skin_packs 根上",
       os.path.isfile(os.path.join(comj, "skin_packs", "套娃皮肤", "manifest.json")),
       os.listdir(os.path.join(comj, "skin_packs")) if os.path.isdir(os.path.join(comj, "skin_packs")) else "")

    # 资源包还是去 resource_packs（别被改成一律 skin_packs）
    rp = os.path.join(tmp, "材质.mcpack")
    with zipfile.ZipFile(rp, "w") as zf:
        zf.writestr("manifest.json", json.dumps({
            "format_version": 2,
            "header": {"name": "材质包", "uuid": "0f1d2c33-0000-4222-8333-444455556666",
                       "version": [1, 0, 0]},
            "modules": [{"type": "resources", "uuid": "0f1d2c33-0001-4222-8333-444455556666",
                         "version": [1, 0, 0]}]}, ensure_ascii=False))
    gamedata.import_addon(rp, comj)
    ck("资源包仍然进 resource_packs",
       os.path.isdir(os.path.join(comj, "resource_packs", "材质包")),
       os.listdir(os.path.join(comj, "resource_packs")))

    shutil.rmtree(tmp, ignore_errors=True)
    print("\n结果：", "全部通过" if not FAIL else f"{len(FAIL)} 项失败")
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
