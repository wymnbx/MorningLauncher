"""开屏预取 + .minecraft 目录结构的验收。

跑法：python tools/_test_prefetch.py
"""
import os
import sys
import tempfile
import time

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJ not in sys.path:
    sys.path.insert(0, PROJ)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from core import config as core_config
from core import hotcache, paths
from uiqt.app import ML, init_root

FAIL = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global FAIL
    if cond:
        print(f"  OK   {name} {detail}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {detail}")


def pump(app, sec: float) -> None:
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents()
        time.sleep(0.02)


def pump_until(app, cond, limit: float = 60.0) -> bool:
    t0 = time.time()
    while time.time() - t0 < limit:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.05)
    return cond()


def main() -> int:
    # ---------------------------------------------------------- 1) .minecraft 结构
    root = os.path.join(tempfile.mkdtemp(prefix="ml-layout-"), ".minecraft")
    created = paths.bootstrap_layout(root)
    want = ("java_versions", "versions", "libraries", "assets", "mods",
            "resourcepacks", "shaderpacks", "saves", "config", "logs",
            "crash-reports", "bedrock_versions", "packages")
    missing = [d for d in want if not os.path.isdir(os.path.join(root, d.replace("/", os.sep)))]
    check(".minecraft 目录铺齐", not missing, f"缺={missing}")
    check("assets/indexes 与 objects", os.path.isdir(os.path.join(root, "assets", "indexes"))
          and os.path.isdir(os.path.join(root, "assets", "objects")))
    prof = os.path.join(root, "launcher_profiles.json")
    check("launcher_profiles.json 落盘", os.path.isfile(prof))
    again = paths.bootstrap_layout(root)
    check("第二次是幂等的", again == [], f"又动了={again}")

    # ---------------------------------------------------------- 2) 开屏预取
    app = QApplication(sys.argv)
    cfg_path = os.path.join(tempfile.mkdtemp(prefix="ml-pre-"), "config.json")
    cfg = core_config.Config(cfg_path)
    cfg.load()
    cfg.set("mc_root", os.path.join(os.path.dirname(cfg_path), ".minecraft"))
    init_root(cfg)
    w = ML(cfg)
    w.resize(1100, 760)
    w.show()
    pump(app, 2.0)
    check("预取已启动", getattr(w, "_pre_go", False))

    ok = pump_until(app, lambda: len(w._pre) >= 9, 70)
    keys = sorted(w._pre.keys())
    print("     预取栏目", keys)
    check("9 个栏目都有结果", ok and len(w._pre) >= 9, f"{len(w._pre)} 个")

    def has(plat, src, kind):
        e = w._pre.get(hotcache.key_of(plat, src, kind)) or {}
        return len(e.get("hits") or []) > 0

    check("Java 模组", has("java", "modrinth", "mod"))
    check("Java 整合包", has("java", "modrinth", "modpack"))
    check("Java 资源包", has("java", "modrinth", "resourcepack"))
    check("Java 光影", has("java", "modrinth", "shader"))
    check("Java 地图", has("java", "modrinth", "world"))
    check("基岩附加包", has("bedrock", "curseforge", "addon"))
    check("基岩材质包", has("bedrock", "curseforge", "rpack"))
    check("基岩皮肤包", has("bedrock", "curseforge", "skin"))
    check("基岩地图", has("bedrock", "curseforge", "world"))
    check("Java 原版清单也预取", len(w._jv_rows) > 50, f"{len(w._jv_rows)} 条")
    check("基岩原版清单也预取", len(w._gd_rows) > 0, f"{len(w._gd_rows)} 条")

    # 切到下载页 → 立刻有东西（走缓存，不再等网络）
    t0 = time.time()
    w.go(3)
    pump(app, 0.5)
    first = time.time() - t0
    check("切到下载页立刻出列表", len(w.hits) > 0, f"{len(w.hits)} 条，{first:.2f}s")
    check("列表里没有「搜索中」", "搜索中" not in w.dl_hint.text(), w.dl_hint.text())

    # 切平台（Java → 基岩）也应该是缓存直接铺
    w.plat_box.setCurrentIndex(w.plat_box.findData("bedrock"))
    pump(app, 0.5)
    check("切基岩也是缓存直出", len(w.hits) > 0 and "预取" in w.dl_hint.text(),
          f"{len(w.hits)} 条 / {w.dl_hint.text()}")

    # 缓存文件确实写了
    cpath = hotcache.cache_path(cfg.get("mc_root"))
    check("缓存文件已落盘", os.path.isfile(cpath), cpath)

    # 关窗口 → 缓存删掉
    w.close()
    pump(app, 0.3)
    check("关闭后缓存被删", not os.path.isfile(cpath), cpath)

    print(f"\nFAIL={FAIL}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
