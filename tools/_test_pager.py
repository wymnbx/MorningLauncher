"""离线验下载页翻页 + 基岩老版本列表（不联网）。跑法：python tools/_test_pager.py"""
import os
import sys
import time

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJ not in sys.path:
    sys.path.insert(0, PROJ)

from PySide6.QtWidgets import QApplication

from core import bedrock, catalog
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


def pump(app, sec=0.6):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents()
        time.sleep(0.01)


def fake_row(i):
    return {"project_id": f"p{i}", "title": f"项目 {i}", "description": "d",
            "downloads": 100 - i, "icon_url": "", "versions": ["1.21"],
            "loaders": ["fabric"], "project_type": "mod"}


calls = []


def fake_search(kind, query="", game_version="", loader="", offset=0, limit=20,
                timeout=25.0, retries=2):
    calls.append((kind, query, offset, limit))
    total = 100
    items = [fake_row(i + offset) for i in range(min(limit, max(0, total - offset)))]
    return items, total


catalog.search = fake_search


def fake_gdk(limit=200):
    rel = [{"version": f"1.{21 + (i % 6)}.{(i * 7) % 90}", "build": "GDK",
            "type": "Release"} for i in range(34)]
    pre = [{"version": f"1.27.{i}", "build": "GDK", "type": "Preview"} for i in range(62)]
    return {"Release": rel[:limit], "Preview": pre[:limit]}


bedrock.gdk_available = fake_gdk


def main():
    app = QApplication(sys.argv)
    cfg = core_config.Config(os.path.join(PROJ, "uiqt", "tmpcfg_pager.json"))
    cfg.load()
    cfg.set("theme_mode", "light")
    cfg.set("auto_hot", False)
    A.init_root(cfg)
    w = A.ML(cfg)
    w.resize(1100, 760)
    w.show()
    pump(app, 3.0)
    w.go(3)
    pump(app, 0.6)

    # ---- 内容搜索翻页
    w.search(0)
    pump(app, 1.0)
    check("第1页有结果", len(w.hits) > 0, f"{len(w.hits)} 条")
    check("页码显示 1/5", "1/5" in w.dl_pinfo.text(), w.dl_pinfo.text())
    check("上一页在第1页禁用", not w.dl_prev.isEnabled())
    check("下一页可用", w.dl_next.isEnabled())
    check("请求带 offset=0", calls[-1][2] == 0, str(calls[-1]))

    w.dl_page(1)
    pump(app, 1.0)
    check("翻到第2页", "2/5" in w.dl_pinfo.text(), w.dl_pinfo.text())
    check("第2页 offset=24", calls[-1][2] == A.DL_PAGE, str(calls[-1]))
    check("第2页首条是第25个", w.hits and w.hits[0]["project_id"] == f"p{A.DL_PAGE}",
          w.hits[0]["project_id"] if w.hits else "-")

    w.dl_page(-1)
    pump(app, 1.0)
    check("翻回第1页", "1/5" in w.dl_pinfo.text(), w.dl_pinfo.text())

    # 末页上限
    for _ in range(6):
        w.dl_page(1)
        pump(app, 0.8)
    check("停在最后一页", "5/5" in w.dl_pinfo.text(), w.dl_pinfo.text())
    check("末页下一页禁用", not w.dl_next.isEnabled())

    # ---- 基岩 GDK 老版本
    w.dl_tab(2)
    w.gd_ch.setCurrentIndex(w.gd_ch.findData("GDK"))
    pump(app, 1.2)
    check("GDK Release 全量 34 条", len(w._gd_rows) == 34, f"{len(w._gd_rows)} 条")
    check("第1页渲染 30 个", w.gd_list.count() - 1 == A.GD_PAGE,
          f"{w.gd_list.count()} 项（含 stretch）")
    check("页码 1/2", "第 1/2 页" in w.gd_state.text(), w.gd_state.text())
    w.gd_page(1)
    pump(app, 0.6)
    check("第2页只剩 4 条", w.gd_list.count() - 1 == 4, f"{w.gd_list.count()} 项")
    check("老版本 1.21.x 可见", any(r["version"].startswith("1.21") for r in w._gd_rows),
          "")

    # 筛选重置页码
    w.gd_filter.setText("1.21")
    pump(app, 0.6)
    check("筛选后回第1页", "第 1/" in w.gd_state.text(), w.gd_state.text())
    w.gd_filter.setText("")
    pump(app, 0.4)

    w.close()
    print("FAIL =", FAIL)
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
