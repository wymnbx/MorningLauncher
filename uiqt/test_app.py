"""Qt 版的冒烟测试：切明暗、切玻璃档、拖圆角、翻所有页、缩放窗口、下载页拉数据，都不许抛异常。
跑法：python uiqt/test_app.py
"""
import os
import sys
import time
import traceback

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJ not in sys.path:
    sys.path.insert(0, PROJ)

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from core import config as core_config
from core import instances
from uiqt.app import DARK, LIGHT, ML, Btn, ItemPanel, init_root

FAIL = 0
WALL = r"C:/Windows/Web/4K/Wallpaper/Windows/img0_2560x1600.jpg"


def check(name: str, cond: bool, detail: str = "") -> None:
    global FAIL
    if cond:
        print(f"  OK   {name} {detail}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {detail}")


def pump(app, sec: float = 0.25) -> None:
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents()
        time.sleep(0.01)


def main() -> int:
    app = QApplication(sys.argv)
    cfg = core_config.Config(os.path.join(os.path.dirname(__file__), "tmpcfg.json"))
    cfg.load()
    cfg.set("bg_image", WALL)
    cfg.set("theme_mode", "light")
    cfg.set("glass_mode", "semi")
    cfg.set("glass_alpha", 45)
    cfg.set("glass_radius", 14)
    init_root(cfg)
    try:
        w = ML(cfg)
        w.resize(1100, 760)
        w.show()
        pump(app, 6.0)

        check("窗口起来了", w.isVisible())
        check("扫描跑完了", w.status.text().startswith("就绪") or "Java" in w.head_hint.text(),
              f"versions={len(w.versions)} java={len(w.javas)}")

        # 圆角
        for v in (0, 8, 20):
            w._radius_changed(v)
            pump(app, 0.15)
            # 顶栏 / 页面现在是透明的（不再是一块板），找一个真正有底的卡片来看
            css = next((c.styleSheet() for c in w.cards if c.tier == "card"), "")
            check(f"圆角 {v}px 生效",
                  int(w.cfg.get("glass_radius")) == v and f"border-radius: {v}px" in css,
                  css.split("border-radius: ")[-1][:6])

        # 玻璃三档
        for mode in ("semi", "full", "off", "semi"):
            w.set_glass_mode(mode)
            pump(app, 0.2)
            check(f"玻璃 {mode} 不炸", w.alpha >= 0.0, f"alpha={w.alpha:.2f}")

        # 明暗：靠相对亮度判断，别写死色号
        dark_lum = QColor(DARK["base"]).lightness()
        light_lum = QColor(LIGHT["base"]).lightness()
        w.set_mode("dark")
        pump(app, 0.3)
        check("深色底够暗", QColor(w.pal["base"]).lightness() == dark_lum and dark_lum < 40,
              w.pal["base"])
        w.set_mode("light")
        pump(app, 0.3)
        check("浅色底够亮", QColor(w.pal["base"]).lightness() == light_lum and light_lum > 200,
              w.pal["base"])

        # 分层：内层(块) 比外层(页) 实；侧栏比页实
        check("内层比页面实", w.tier_alpha("inner") > w.tier_alpha("page") + 0.1,
              f"inner={w.tier_alpha('inner'):.2f} page={w.tier_alpha('page'):.2f}")
        check("侧栏比页面实", w.tier_alpha("nav") > w.tier_alpha("page") + 0.05,
              f"nav={w.tier_alpha('nav'):.2f}")
        # 侧栏按钮不再是透明底（之前透明 → 压在壁纸上看不见）
        nav_css = w.navs[0].styleSheet()
        check("侧栏按钮有底色", "rgba(" in nav_css and "background: transparent" not in nav_css,
              nav_css.split("background: ")[1][:24])

        # 下载页：数据真的回来了（网络慢就多等一会）
        w.search()
        for _ in range(30):
            pump(app, 0.5)
            if w.hits:
                break
        check("下载页有结果", len(w.hits) > 0, f"{len(w.hits)} 条")
        check("下载页有行卡", w.dl_list.count() > 1, str(w.dl_list.count()))
        check("行里有全部版本按钮",
              any(b.text() == "全部版本" for b in w.dl_card.findChildren(type(w.btn_search))),
              "")
        if w.hits:
            w.open_versions(w.hits[0].get("project_id") or "", "测试")
            pump(app, 10.0)
            check("全部版本窗口能开",
                  w.dlg is not None and w.dlg.isVisible() and w.dlg.rows.count() > 0,
                  f"rows={w.dlg.rows.count() if w.dlg else 0}")
            if w.dlg:
                w.dlg.close()
                w.dlg.deleteLater()
                w.dlg = None

        # 内容页：分页标签 + 游戏目录入口
        tabs = [b.text() for b in w.content_tabs]
        check("内容页分页标签", tabs == ["存档", "模组", "资源包", "光影"], ",".join(tabs))
        heads = [b.text() for b in w.findChildren(Btn) if b.parent() is not None
                 and b.text() in ("游戏目录", "回收站", "导入", "刷新")]
        check("内容页顶栏按钮", {"游戏目录", "回收站", "导入", "刷新"} <= set(heads),
              ",".join(sorted(set(heads))) or "无")

        # 下载页两栏：模组内容 / 游戏（Java 还是基岩跟上方平台开关走）
        check("下载两条栏", [b.text() for b in w.dl_tab_btns] ==
              ["模组内容", "游戏"], ",".join(b.text() for b in w.dl_tab_btns))
        check("「游戏」按平台落到 Java 清单", w.dl_game() or w.dl_stack.currentIndex() == 1,
              str(w.dl_stack.currentIndex()))
        w.dl_tab(1)
        for _ in range(40):
            pump(app, 0.5)
            if w._jv_rows:
                break
        if not w._jv_rows:              # 镜像偶尔限流，重试一次再判
            w._dl_java_versions()
            for _ in range(40):
                pump(app, 0.5)
                if w._jv_rows:
                    break
        check("Java 版本清单能拉到", len(w._jv_rows) > 50, f"{len(w._jv_rows)} 条")
        check("Java 行里有「选择加载器」按钮",
              any(b.text() == "选择加载器" for b in w.jv_list.parentWidget().findChildren(Btn)), "")
        w._jv_open_detail({"id": w._jv_rows[0].get("id"), "type": w._jv_rows[0].get("type")})
        pump(app, 0.4)
        check("点进去能到加载器详情页", w.jv_stack.currentIndex() == 1)
        w.jv_stack.setCurrentIndex(0)
        w.dl_tab(2)
        for _ in range(30):
            pump(app, 0.5)
            if w._gd_rows:
                break
        check("基岩原版 UWP 列表能拉到", len(w._gd_rows) > 0, f"{len(w._gd_rows)} 条")
        w.gd_ch.setCurrentIndex(w.gd_ch.findData("GDK"))
        for _ in range(30):
            pump(app, 0.5)
            if len(w._gd_rows) > 8:
                break
        check("基岩 GDK 列表能拉到", len(w._gd_rows) > 8, f"{len(w._gd_rows)} 条")
        if w._gd_rows:
            w.gd_filter.setText("26.")
            pump(app, 0.2)
            check("基岩版能按版本号筛选", w.gd_list.count() > 0, str(w.gd_list.count()))
        check("下载源能切换", w.dl_src.count() == 2 and w.cfg.get("download_source") in
              ("bmclapi", "mojang"), str(w.cfg.get("download_source")))

        # 分页
        for i in range(len(w.navs)):
            w.go(i)
            pump(app, 0.12)
        check("九页都翻过", w.stack.currentIndex() == len(w.navs) - 1, str(w.stack.currentIndex()))

        # 版本隔离：开着的实例读版本目录，关掉就回 .minecraft
        try:
            instances.update(w.cfg, "隔离测试", {"isolated": True})
            gd = instances.game_dir(w.mc_dir(), w.cfg, "隔离测试")
            check("版本隔离生效", "隔离测试" in gd and gd != w.mc_dir(), gd)
            instances.update(w.cfg, "隔离测试", {"isolated": False})
            gd2 = instances.game_dir(w.mc_dir(), w.cfg, "隔离测试")
            check("版本隔离可关", gd2 == w.mc_dir(), gd2)
        except Exception as e:  # noqa: BLE001
            check("版本隔离生效", False, str(e))

        # 缩放
        for size, hgt in ((980, 660), (1400, 900), (1100, 760)):
            w.resize(size, hgt)
            pump(app, 0.2)
        check("缩放不炸", w.width() == 1100, str(w.size()))

        # 没有版本时点启动：只提示，不崩
        w.ver_combo.clear()
        w.ver_combo.addItem("没有找到版本", "")
        w.launch()
        pump(app, 0.4)
        check("没版本时点启动只提示", "没有可启动的版本" in w.status.text(), w.status.text()[:30])

        check("账号已填进下拉框", w.acc_combo.count() >= 1, str(w.acc_combo.count()))

        # 切换平台后内容页标签立刻换名（不能还挂着 Java 的"模组"）
        try:
            w.set_platform("bedrock")
            pump(app, 0.3)
            bed_names = [b.text() for b in w.content_tabs]
            check("切基岩后标签变成世界/行为包/资源包/皮肤包",
                  bed_names == ["世界", "行为包", "资源包", "皮肤包"], str(bed_names))
            w.set_platform("java")
            pump(app, 0.3)
            java_names = [b.text() for b in w.content_tabs]
            check("切回 Java 标签复原",
                  java_names == ["存档", "模组", "资源包", "光影"], str(java_names))
            pan = ItemPanel(w, 0, "main")
            pan.open(0, None)
            pan._add_row("sharpness", 200)
            sp = pan.ench_rows[-1][2]
            check("附魔等级能填 200 以上",
                  sp.maximum() >= 200 and sp.value() == 200, str(sp.maximum()))
        except Exception as e:  # noqa: BLE001
            check("切换平台刷新内容页", False, str(e))

        w.close()
        check("关闭写盘", os.path.isfile(os.path.join(os.path.dirname(__file__), "tmpcfg.json")))
    except Exception:  # noqa: BLE001
        global FAIL
        FAIL += 1
        print("  FAIL 抛异常")
        traceback.print_exc()
    print()
    print(f"{'全部通过' if FAIL == 0 else '有失败'}：{FAIL} 项失败")
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())

