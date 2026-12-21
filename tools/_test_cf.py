"""离线/真网混测：CurseForge 镜像接进下载页。跑法：python tools/_test_cf.py"""
import os
import sys
import time

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJ not in sys.path:
    sys.path.insert(0, PROJ)

from PySide6.QtWidgets import QApplication

from core import config as core_config
from uiqt import app as A

FAIL = 0


def check(name, cond, detail=""):
    global FAIL
    if cond:
        print(f"  OK   {name} {detail}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {detail}")


def pump(app, sec=1.0):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents()
        time.sleep(0.01)


def wait_for(app, cond, timeout=45.0, step=0.05):
    t0 = time.time()
    while time.time() - t0 < timeout:
        app.processEvents()
        if cond():
            return True
        time.sleep(step)
    return False


def main():
    app = QApplication(sys.argv)
    cfg = core_config.Config(os.path.join(PROJ, "uiqt", "tmpcfg_cf.json"))
    cfg.load()
    cfg.set("theme_mode", "light")
    cfg.set("auto_hot", False)
    A.init_root(cfg)
    w = A.ML(cfg)
    w.resize(1200, 820)
    w.show()
    pump(app, 3.0)
    w.go(3)
    pump(app, 0.5)
    w.dl_tab(0)
    pump(app, 0.4)

    check("默认 Modrinth/Java", w._dl_src == "modrinth" and w._dl_plat == "java",
          f"{w._dl_src}/{w._dl_plat}")
    check("类型是 Java 的 5 项", w.kind_combo.count() == 5, str(w.kind_combo.count()))

    # 切 CurseForge（镜像，无 Key）
    w.src_box.setCurrentIndex(w.src_box.findData("curseforge"))
    ok = wait_for(app, lambda: bool(w.hits) and w.hits[0].get("source") == "curseforge",
                  timeout=60)
    check("切到 CurseForge", w._dl_src == "curseforge", w._dl_src)
    check("拿到 CurseForge 结果", ok, f"{len(w.hits)} 条 / 共 {getattr(w, '_dl_total', 0)}")
    check("来源标记对", bool(w.hits) and w.hits[0].get("source") == "curseforge",
          w.hits[0].get("source") if w.hits else "-")

    # 切基岩版
    w.plat_box.setCurrentIndex(w.plat_box.findData("bedrock"))
    wait_for(app, lambda: w._dl_plat == "bedrock" and bool(w.hits), timeout=60)
    check("基岩平台", w._dl_plat == "bedrock", w._dl_plat)
    check("来源被锁到 CurseForge", w._dl_src == "curseforge", w._dl_src)
    check("类型变成基岩 4 项", w.kind_combo.count() == 4,
          ",".join(w.kind_combo.itemText(i) for i in range(w.kind_combo.count())))
    check("基岩附加包有结果", len(w.hits) > 0, f"{len(w.hits)} 条")

    # 基岩材质包
    w.kind_combo.setCurrentIndex(w.kind_combo.findData("rpack"))
    wait_for(app, lambda: bool(w.hits), timeout=60)
    pump(app, 1.0)
    check("材质包有结果", len(w.hits) > 0, f"{len(w.hits)} 条")
    check("页码显示", "共" in w.dl_pinfo.text(), w.dl_pinfo.text())

    # 全部版本（CF）
    if w.hits:
        hit = w.hits[0]
        w.open_versions(hit.get("project_id"), hit.get("title") or "", hit.get("versions"),
                        "curseforge")
        ok = wait_for(app, lambda: w.dlg is not None and w.dlg.rows.count() > 0, timeout=40)
        check("CF 全部版本有行", ok,
              f"{w.dlg.rows.count() if w.dlg else 0} 行 / {w.dlg.hint.text() if w.dlg else '-'}")
        if w.dlg:
            w.dlg.close()
            pump(app, 0.3)

    # 回 Java
    w.plat_box.setCurrentIndex(w.plat_box.findData("java"))
    wait_for(app, lambda: w._dl_plat == "java" and bool(w.hits), timeout=60)
    check("回 Java 仍是 CurseForge", w._dl_plat == "java" and w._dl_src == "curseforge",
          f"{w._dl_src}/{w._dl_plat}")
    check("Java 类型 5 项", w.kind_combo.count() == 5, str(w.kind_combo.count()))

    w.close()
    print("FAIL =", FAIL)
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
