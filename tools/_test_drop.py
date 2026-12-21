"""拖进来就导入：事件接得住、认得准、落对地方。

跑法：python tools/_test_drop.py
"""
import json
import os
import sys
import tempfile
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ML_QUIET", "1")
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl    # noqa: E402
from PySide6.QtGui import QDragEnterEvent, QDropEvent              # noqa: E402
from PySide6.QtWidgets import QApplication                          # noqa: E402

import uiqt.app as A                                                # noqa: E402
from core import config as core_config, dropdetect                  # noqa: E402

FAIL = []


def ck(name, ok, info=""):
    print(("  OK   " if ok else "  FAIL ") + name + (("  " + str(info)) if info else ""))
    if not ok:
        FAIL.append(name)


def write_zip(path, files):
    with zipfile.ZipFile(path, "w") as zf:
        for n, data in files.items():
            zf.writestr(n, data)


def manifest(name, mtype):
    return json.dumps({"format_version": 2,
                       "header": {"name": name, "uuid": "1" * 8, "version": [1, 0, 0]},
                       "modules": [{"type": mtype, "uuid": "2" * 8, "version": [1, 0, 0]}]},
                      ensure_ascii=False)


def mime(paths):
    md = QMimeData()
    md.setUrls([QUrl.fromLocalFile(p) for p in paths])
    return md


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="mldrop_")
    comj = os.path.join(tmp, "com.mojang")
    saves = os.path.join(comj, "minecraftWorlds")
    mc = os.path.join(tmp, "java")
    os.makedirs(comj, exist_ok=True)
    os.makedirs(saves, exist_ok=True)
    os.makedirs(mc, exist_ok=True)

    # ---- 各种样本
    skin = os.path.join(tmp, "冰蓝皮肤.mcpack")
    write_zip(skin, {"manifest.json": manifest("冰蓝皮肤", "skin_pack"),
                     "skins.json": json.dumps({"skins": [{"texture": "s.png"}]})})
    addon = os.path.join(tmp, "双包.mcaddon")
    write_zip(addon, {"BP/manifest.json": manifest("行为包A", "data"),
                      "BP/pack_icon.png": b"x",
                      "RP/manifest.json": manifest("资源包B", "resources")})
    world_mc = os.path.join(tmp, "我的世界.mcworld")
    write_zip(world_mc, {"level.dat": b"\x00", "levelname.txt": "我的世界".encode()})
    rp = os.path.join(tmp, "材质.zip")
    write_zip(rp, {"pack.mcmeta": json.dumps({"pack": {"pack_format": 15}}), "assets/a.txt": "a"})
    shader = os.path.join(tmp, "光影.zip")
    write_zip(shader, {"pack.mcmeta": json.dumps({"pack": {"pack_format": 15}}),
                       "shaders/final.fsh": "x"})
    jar = os.path.join(tmp, "sodium.jar")
    write_zip(jar, {"fabric.mod.json": json.dumps({"id": "sodium"})})
    unknown = os.path.join(tmp, "readme.txt")
    with open(unknown, "w", encoding="utf-8") as f:
        f.write("hi")

    # ---- 认类型
    ck("认得出皮肤包", dropdetect.detect(skin)[0] == "mcaddon", dropdetect.detect(skin))
    ck("认得出 .mcworld", dropdetect.detect(world_mc)[0] == "world", dropdetect.detect(world_mc))
    ck("认得出资源包", dropdetect.detect(rp)[0] == "resourcepack", dropdetect.detect(rp))
    ck("认得出光影", dropdetect.detect(shader)[0] == "shader", dropdetect.detect(shader))
    ck("认得出模组", dropdetect.detect(jar)[0] == "mod", dropdetect.detect(jar))
    ck("认不出 txt", dropdetect.detect(unknown)[0] == "unknown", dropdetect.detect(unknown))

    app = QApplication.instance() or QApplication(sys.argv)
    cfg = core_config.Config()
    cfg.load()
    A.init_root(cfg)
    win = A.ML(cfg)
    win.resize(1280, 820)
    win.show()
    app.processEvents()

    # 把落点指到临时目录，别碰真机数据
    win._bed_comj = lambda: comj
    win._content_folders = lambda: {"saves": saves, "mods": os.path.join(mc, "mods"),
                                    "resourcepacks": os.path.join(mc, "resourcepacks"),
                                    "shaderpacks": os.path.join(mc, "shaderpacks"),
                                    "root": mc, "comj": comj, "platform": "bedrock"}
    win.mc_dir = lambda: mc
    win.current_vid = lambda: ""
    ck("整窗开了接收拖放", win.acceptDrops())

    # ---- 拖进来：先看提示层
    md = mime([skin, world_mc])
    enter = QDragEnterEvent(QPoint(200, 200), Qt.CopyAction, md, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(win, enter)
    app.processEvents()
    ck("拖动进来被接受", enter.isAccepted())
    ck("提示层弹出来了", win.drop_hint.isVisible())
    ck("提示写了数量", "2 个项目" in win.drop_hint.lab.text(), win.drop_hint.lab.text())

    drop = QDropEvent(QPointF(200, 200), Qt.CopyAction, md, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(win, drop)
    for _ in range(30):
        app.processEvents()
    ck("松手后提示层收起", not win.drop_hint.isVisible())
    ck("皮肤包落进 skin_packs",
       os.path.isdir(os.path.join(comj, "skin_packs", "冰蓝皮肤")),
       os.listdir(comj) if os.path.isdir(comj) else "")
    ck("存档落进 minecraftWorlds", any(os.scandir(saves)), [e.name for e in os.scandir(saves)])

    # ---- 直接调导入：一次塞一堆
    got = win._import_paths([addon, rp, shader, jar, unknown], "拖入")
    for _ in range(20):
        app.processEvents()
    ck("四个能认的都导了、txt 被跳过", got == 4, got)
    ck("mcaddon 里的行为包进 behavior_packs",
       os.path.isdir(os.path.join(comj, "behavior_packs", "行为包A")),
       os.listdir(os.path.join(comj, "behavior_packs")) if os.path.isdir(os.path.join(comj, "behavior_packs")) else "")
    ck("mcaddon 里的资源包进 resource_packs",
       os.path.isdir(os.path.join(comj, "resource_packs", "资源包B")))
    ck("Java 资源包进 resourcepacks",
       os.path.isfile(os.path.join(mc, "resourcepacks", "材质.zip")))
    ck("光影进 shaderpacks", os.path.isfile(os.path.join(mc, "shaderpacks", "光影.zip")))
    ck("模组进 mods", os.path.isfile(os.path.join(mc, "mods", "sodium.jar")),
       os.listdir(os.path.join(mc, "mods")) if os.path.isdir(os.path.join(mc, "mods")) else "")

    # ---- 文件夹也能拖：包目录、资源包目录
    packdir = os.path.join(tmp, "直接拖的皮肤包")
    os.makedirs(packdir)
    with open(os.path.join(packdir, "manifest.json"), "w", encoding="utf-8") as f:
        f.write(manifest("直接拖的皮肤包", "skin_pack"))
    with open(os.path.join(packdir, "skins.json"), "w", encoding="utf-8") as f:
        f.write(json.dumps({"skins": [{"texture": "s.png"}]}))
    rpdir = os.path.join(tmp, "Java材质目录")
    os.makedirs(rpdir)
    with open(os.path.join(rpdir, "pack.mcmeta"), "w", encoding="utf-8") as f:
        f.write(json.dumps({"pack": {"pack_format": 15}}))
    got = win._import_paths([packdir, rpdir], "拖入")
    for _ in range(20):
        app.processEvents()
    ck("拖文件夹也认", got == 2, got)
    ck("包目录进 skin_packs", os.path.isdir(os.path.join(comj, "skin_packs", "直接拖的皮肤包")))
    ck("资源包目录进 resourcepacks", os.path.isdir(os.path.join(mc, "resourcepacks", "Java材质目录")))

    win.close()
    print("\n结果：", "全部通过" if not FAIL else f"{len(FAIL)} 项失败")
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
