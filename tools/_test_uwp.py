"""UWP 通道冒烟：列表能拉、直链能通、切回 GDK 不丢。跑法：python tools/_test_uwp.py"""
import os
import sys
import time
import urllib.request

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJ not in sys.path:
    sys.path.insert(0, PROJ)

from PySide6.QtWidgets import QApplication

from core import bedrock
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


def wait_for(app, cond, timeout=60.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.05)
    return False


def main():
    print("—— 先看核心：商店包清单 ——")
    t = time.time()
    av = bedrock.available(limit=8)
    rel, pre = av.get("Release") or [], av.get("Preview") or []
    print(f"available: Release {len(rel)} / Preview {len(pre)}  用时 {time.time()-t:.1f}s")
    check("有正式版条目", len(rel) > 0, f"{len(rel)} 条")
    if rel:
        v = rel[0]
        print("  首条:", v.get("version"), v.get("arch"))
        t = time.time()
        url, name = bedrock.resolve_url(v["version"], "Release", v.get("arch") or "x64")
        print("  FE3 直链:", (url or "")[:110], f"({time.time()-t:.1f}s)")
        check("首条能现取直链", bool(url), name)
        if url:
            try:
                req = urllib.request.Request(url, method="HEAD",
                                             headers={"User-Agent": "MCLauncher/1.0"})
                with urllib.request.urlopen(req, timeout=25) as r:
                    size = int(r.headers.get("Content-Length") or 0)
                check("直链 HEAD 200", True, f"HTTP {r.status} · {size/1024/1024:.0f} MB")
            except Exception as e:  # noqa: BLE001
                check("直链 HEAD 200", False, f"{type(e).__name__}: {e}")

    print("—— 再看界面 ——")
    app = QApplication(sys.argv)
    cfg = core_config.Config(os.path.join(PROJ, "uiqt", "tmpcfg_uwp.json"))
    cfg.load()
    cfg.set("theme_mode", "light")
    cfg.set("auto_hot", False)
    A.init_root(cfg)
    w = A.ML(cfg)
    w.resize(1200, 820)
    w.show()
    wait_for(app, lambda: True, timeout=1)
    time.sleep(2)
    app.processEvents()
    w.go(3)
    app.processEvents()
    w.dl_tab(2)

    ok = wait_for(app, lambda: len(w._gd_rows) > 0, timeout=90)
    check("UWP 默认通道有列表", ok, f"{len(w._gd_rows)} 条")
    check("状态写的是 UWP", "UWP" in w.gd_state.text(), w.gd_state.text())
    check("行里有安装按钮或去商店",
          any((b.text() in ("下载并安装", "切 GDK 装老版")) for b in w.gd_list.parentWidget().findChildren(A.Btn)),
          "查完")

    # 切 GDK（条数会随微软发版变，只要求"一批"而不是写死 34）
    w.gd_ch.setCurrentIndex(w.gd_ch.findData("GDK"))
    ok2 = wait_for(app, lambda: len(w._gd_rows) >= 25, timeout=60)
    check("GDK 通道有一批条目", ok2, f"{len(w._gd_rows)} 条")
    check("GDK 状态对", "GDK" in w.gd_state.text(), w.gd_state.text())

    # 切预览
    w.gd_kind.setCurrentIndex(w.gd_kind.findData("Preview"))
    wait_for(app, lambda: len(w._gd_rows) > 0, timeout=60)
    check("GDK 预览版有列表", len(w._gd_rows) >= 30, f"{len(w._gd_rows)} 条")

    w.close()
    print("FAIL =", FAIL)
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
