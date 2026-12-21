"""加载器二级页 + 顶部任务条的验收脚本。

跑法：python tools/_test_loaders.py（会抓 uiqt/qt-java-loaders.png）
"""
import json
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
from core import loaders, paths
from uiqt.app import ML, init_root

FAIL = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global FAIL
    if cond:
        print(f"  OK   {name} {detail}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {detail}")


def pump(app, sec: float = 0.2) -> None:
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents()
        time.sleep(0.01)


def pump_until(app, cond, limit: float = 25.0) -> bool:
    t0 = time.time()
    while time.time() - t0 < limit:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return cond()


def main() -> int:
    app = QApplication(sys.argv)
    cfg = core_config.Config(os.path.join(os.path.dirname(__file__), "tmpcfg_loaders.json"))
    cfg.load()
    cfg.set("bg_image", r"C:/Windows/Web/4K/Wallpaper/Windows/img0_2560x1600.jpg")
    init_root(cfg)
    w = ML(cfg)
    w.resize(1100, 760)
    w.show()
    pump(app, 3.0)

    # ---------------------------------------------------------- 1) 顶部任务条
    check("默认没有任务", not w.task_box.isVisible())
    w._task_start("Java 1.20.1 · Fabric")
    w._task_step(41, "Java 1.20.1 · Fabric 41%")
    check("任务条出现", w.task_box.isVisible())
    check("任务名带进度", "41%" in w.task_name.text(), w.task_name.text())
    check("进度条 41", w.task_bar.value() == 41)
    w._task_end("测试任务结束")
    check("任务条收起", not w.task_box.isVisible())
    check("状态栏收到结束语", "结束" in w.status.text(), w.status.text())

    # 「任务」弹窗不能崩（以前 Btn 往 QDialog 里塞会 AttributeError: btns）
    from PySide6.QtWidgets import QDialog
    orig_exec = QDialog.exec
    QDialog.exec = lambda self: 0
    err = ""
    try:
        w._task_open()                    # 无任务时
        w._task_start("测试任务")
        w._task_open()                    # 有任务时
    except Exception as e:  # noqa: BLE001
        err = f"{type(e).__name__}: {e}"
    finally:
        QDialog.exec = orig_exec
        w._task_end("")
    check("任务弹窗能打开", not err, err)

    # 真实跑一次会失败的任务：任务条要能自己收尾、busy 要放开
    w._dl_install_mc({"id": "9.9.9", "url": "", "type": "release"}, "vanilla")
    ok = pump_until(app, lambda: not w._dl_busy, 25)
    check("失败任务也收尾", ok and not w.task_box.isVisible(),
          f"busy={w._dl_busy} box={w.task_box.isVisible()}")

    # ---------------------------------------------------------- 2) 详情页
    entry = {"id": "1.20.1", "type": "release", "releaseTime": "2023-06-12T00:00:00+00:00"}
    w._jv_open_detail(entry)
    check("切到详情页", w.jv_stack.currentIndex() == 1)
    check("标题是版本", "1.20.1" in w.jv_d_title.text(), w.jv_d_title.text())
    ok = pump_until(app, lambda: not w._jv_loading, 30.0)
    check("加载器清单读完", ok, f"loading={w._jv_loading}")

    counts = {k: w.jv_combos[k].count() for k in ("fabric", "quilt", "forge", "neoforge", "optifine")}
    check("Fabric 有版本", counts["fabric"] > 0, str(counts["fabric"]))
    check("Quilt 有版本", counts["quilt"] > 0, str(counts["quilt"]))
    check("Forge 有版本", counts["forge"] > 0, str(counts["forge"]))
    check("OptiFine 有补丁", counts["optifine"] > 0, str(counts["optifine"]))
    print("     组合数量", counts)

    # 默认原版、五个都可点
    check("默认选原版", w.jv_radios["vanilla"].isChecked())
    check("Fabric 可点", w.jv_radios["fabric"].isEnabled())
    check("下拉默认藏起", w.jv_combos["fabric"].isHidden())

    # ---------------------------------------------------------- 3) OptiFine 配套 Forge
    w.jv_radios["optifine"].setChecked(True)
    pump(app, 0.3)
    check("OptiFine 选中", w._jv_sel == "optifine")
    w.jv_radios["fabric"].setChecked(True)
    w.jv_radios["forge"].setChecked(True)
    pump(app, 0.2)
    others = [k for k, r in w.jv_radios.items() if k != "forge" and r.isChecked()]
    check("单选互斥（只能亮一个）", not others, f"还亮着={others}")
    w.jv_radios["optifine"].setChecked(True)
    pump(app, 0.2)
    check("OptiFine 下拉出现", not w.jv_combos["optifine"].isHidden())
    check("Others 下拉收起", w.jv_combos["forge"].isHidden())
    rec = w._jv_optifine_rec()
    hint = loaders.forge_hint(rec or {})
    check("OptiFine 记录带 forge", bool(hint), f"hint={hint}")
    check("配套 Forge 勾选框出现", not w.jv_of_forge.isHidden(), w.jv_of_forge.text())
    check("勾选框默认勾上", w.jv_of_forge.isChecked())

    # ---------------------------------------------------------- 4) 不可兼容的版本：灰掉而不是写「不适用」
    w._jv_open_detail({"id": "1.12.2", "type": "release"})
    pump_until(app, lambda: not w._jv_loading, 30.0)
    check("1.12.2 Fabric 灰掉（Fabric 只到 1.11.2）", not w.jv_radios["fabric"].isEnabled())
    check("1.12.2 Quilt 灰掉", not w.jv_radios["quilt"].isEnabled())
    check("1.12.2 Forge 可点", w.jv_radios["forge"].isEnabled())
    check("没有任何行写「不适用」",
          "不适用" not in w.jv_d_hint.text() and
          "不适用" not in " ".join(r.text() for r in w.jv_radios.values()),
          w.jv_d_hint.text())

    # 回到 1.20.1 抓图（要看到 OptiFine + 配套 Forge）
    w._jv_open_detail(entry)
    pump_until(app, lambda: not w._jv_loading, 30.0)
    w.jv_radios["optifine"].setChecked(True)
    pump(app, 0.4)
    shot = os.path.join(PROJ, "uiqt", "qt-java-loaders.png")
    w.grab().save(shot)
    check("详情页截图", os.path.getsize(shot) > 100000, shot)

    # ---------------------------------------------------------- 5) profile 真能写出来
    tmp = tempfile.mkdtemp(prefix="ml-test-loader-")
    fab_ver = w.jv_combos["fabric"].itemData(0)
    info = loaders.install_fabric(tmp, "1.20.1", fab_ver, log=lambda m: None)
    path = os.path.join(paths.versions_dir(tmp), info["id"], info["id"] + ".json")
    check("Fabric profile 落盘", os.path.isfile(path), info["id"])
    if os.path.isfile(path):
        prof = json.load(open(path, encoding="utf-8"))
        check("profile 带 inheritsFrom", prof.get("inheritsFrom") == "1.20.1",
              str(prof.get("inheritsFrom")))

    quilt_ver = w.jv_combos["quilt"].itemData(0)
    qinfo = loaders.install_quilt(tmp, "1.20.1", quilt_ver, log=lambda m: None)
    qpath = os.path.join(paths.versions_dir(tmp), qinfo["id"], qinfo["id"] + ".json")
    check("Quilt profile 落盘", os.path.isfile(qpath), qinfo["id"])

    # ---------------------------------------------------------- 5b) 依赖链能展开
    from core import download
    dl = download.Downloader(source="bmclapi", workers=1)
    rows = download.fetch_manifest(dl)
    entry20 = next((r for r in rows if r.get("id") == "1.20.1"), None)
    if entry20:
        data = dl.get_json(entry20["url"])
        vpath = paths.version_json_path(tmp, "1.20.1")
        os.makedirs(os.path.dirname(vpath), exist_ok=True)
        with open(vpath, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        tasks, info = download.build_tasks(tmp, info["id"], True)
        check("Fabric 版本能展开依赖", len(tasks) > 10, f"{len(tasks)} 个文件")
        check("展开后的父版本是 1.20.1", str(info.get("parent") or "1.20.1") == "1.20.1",
              str(info.get("parent")))
    else:
        check("拿到 1.20.1 manifest 条目", False)

    # ---------------------------------------------------------- 6) Java 版本
    check("1.20.1 要 17", loaders.required_java("1.20.1") == 17)
    check("1.21.5 要 21", loaders.required_java("1.21.5") == 21)
    check("1.12.2 要 8", loaders.required_java("1.12.2") == 8)

    print(f"\nFAIL={FAIL}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())

