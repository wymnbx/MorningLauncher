"""启动进度条：阶段顺序、状态文字、等待窗口（Java + 基岩）。

全部走离屏 + 打桩，不真的启动游戏：
- doctor/accounts/launcher_java 打桩，验证 launch() 发出的任务阶段单调递增、文案齐全
- winwait 打桩返回「窗口已出现」，验证 100% + 任务收尾
- 基岩同理，验证 progress 回调被接到任务条上
- 顺带测 winwait 真实现（假 pid）不会卡死

跑法：QT_QPA_PLATFORM=offscreen python tools/_test_launch_progress.py
"""
import os
import sys
import tempfile
import time
import types

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJ not in sys.path:
    sys.path.insert(0, PROJ)

from PySide6.QtWidgets import QApplication

from core import config as core_config

FAIL = 0


def check(name: str, cond: bool, detail: str = "") -> None:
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


def wait_done(app, events, timeout=20.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        app.processEvents()
        if events and events[-1][0] == "":
            return True
        time.sleep(0.05)
    return False


def main() -> int:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication(sys.argv)
    tmp = tempfile.mkdtemp(prefix="ml_prog_")
    cfg = core_config.Config(os.path.join(tmp, "cfg.json"))
    cfg.load()
    cfg.set("accounts", [{"name": "Steve", "uuid": "0" * 32, "access_token": "0",
                          "user_type": "legacy"}])
    cfg.set("last_version", "26.4")
    # 别用真实 .minecraft：启动流程会写 options.txt
    cfg.set("mc_root", os.path.join(tmp, ".minecraft"))

    import uiqt.app as appmod
    from uiqt.app import ML, init_root
    init_root(cfg)
    w = ML(cfg)
    w.resize(1100, 760)
    w.show()
    pump(app, 3.0)

    print("[1] winwait 真实现（假 pid 超时）")
    t0 = time.time()
    got, _title = appmod.winwait.wait_window(pid=999999, timeout=0.6, poll=0.2)
    check("假 pid 等不到", got is False, str(got))
    check("没卡死（<3s）", time.time() - t0 < 3.0, f"{time.time() - t0:.1f}s")

    print("[2] Java 启动阶段")
    # 打桩：不碰真实版本/Java/进程
    appmod.doctor.inspect = lambda *a, **k: {"version_ok": True, "missing": [],
                                             "index_missing": False, "notes": []}
    appmod.accounts.resolve_account = lambda *a, **k: {"name": "Steve", "uuid": "0" * 32,
                                                      "access_token": "0", "user_type": "legacy"}
    appmod.jre.ensure = lambda *a, **k: "C:/fake/java.exe"

    class FakePlan:
        def command_line(self):
            return "java -version"

    appmod.launcher_java.prepare = lambda *a, **k: FakePlan()

    class FakeGame:
        def __init__(self, on_line=None, on_exit=None):
            self.proc = types.SimpleNamespace(pid=4242)

        def start(self, plan):
            pass

        def is_running(self):
            return True

        def stop(self):
            pass

    appmod.launcher_java.JavaGame = FakeGame
    appmod.winwait.wait_window = lambda **k: (True, "Minecraft 26.4")

    if not w.ver_combo.currentData() or w.ver_combo.currentData() == "":
        w.ver_combo.clear()
        w.ver_combo.addItem("26.4", "26.4")
        w.ver_combo.setCurrentIndex(0)
    print("    ver_combo:", w.ver_combo.count(), repr(w.ver_combo.currentData()),
          repr(w.ver_combo.currentText()))
    events = []
    w.bus.task.connect(lambda n, p, t: events.append((n, p, t)))
    w.launch()
    done = wait_done(app, events)
    print("    status:", w.status.text())
    check("任务跑到收尾", done, str(events[-3:] if events else "无事件"))
    texts = " | ".join(f"{p}% {t}" for _n, p, t in events)
    check("有检查版本", "正在检查版本文件" in texts, texts[:160])
    check("有部署阶段", "部署" in texts or "补齐" in texts)
    check("有拉起进程", "拉起游戏进程" in texts)
    check("有等待窗口", "等待游戏窗口" in texts)
    check("窗口出现后 100%", any(p == 100 and "窗口已出现" in t for _n, p, t in events),
          str([e for e in events if e[1] == 100]))
    pcts = [p for _n, p, _t in events if p > 0]   # 收尾事件 pct=0 不算倒退
    check("进度不倒退", all(a <= b for a, b in zip(pcts, pcts[1:])), str(pcts))

    from core import paths as _paths, gameopts as _go
    inst = _paths.version_dir(cfg.get("mc_dir"), "26.4")
    opt = os.path.join(inst, "options.txt")
    check("第一次启动写了 options.txt", os.path.isfile(opt), opt)
    if os.path.isfile(opt):
        with open(opt, encoding="utf-8") as fh:
            body = fh.read()
        check("语言是简体中文", _go.lang_value("26.4") in body and "lang:" in body, body.strip())
        check("只有一行 lang（不会越写越多）", body.count("lang:") == 1, body.strip())

    print("[3] 基岩启动阶段（打桩）")
    if not hasattr(w, "bed_combo"):
        w.go(7) if hasattr(w, "go") else None
        pump(app, 1.0)
    bed_ok = hasattr(w, "bed_combo")
    check("基岩页控件在", bed_ok)
    if bed_ok:
        w.bed_combo.clear()
        w.bed_combo.addItem("测试实例", tmp)
        w.bed_combo.setCurrentIndex(0)

        def fake_launch_dir(path, log=None, offline=False, inject_dlls=None,
                            isolate=None, progress=None):
            for pct, msg in ((8, "正在检查实例目录…"), (22, "正在部署存档目录…"),
                             (40, "正在准备启动方式（包身份 / 便携）…"),
                             (55, "正在注入 DLL（2 个）…"), (70, "游戏已唤起，等待窗口…")):
                progress(pct, msg)
            return True, ""

        appmod.bedrock.launch_dir = fake_launch_dir
        appmod.winwait.wait_window = lambda **k: (True, "Minecraft")
        w._preload_list = lambda p: ["a.dll"]
        ev2 = []
        w.bus.task.connect(lambda n, p, t: ev2.append((n, p, t)))
        w._start_bedrock()
        done2 = wait_done(app, ev2, timeout=10)
        check("基岩任务收尾", done2, str(ev2[-2:]))
        t2 = " | ".join(t for _n, _p, t in ev2)
        check("基岩有注入 DLL 状态", "注入 DLL" in t2, t2[:160])
        check("基岩等窗口", "等待游戏窗口" in t2)
        check("基岩窗口出现 100%", any(p == 100 and "窗口已出现" in t for _n, p, t in ev2))

    print("[4] 任务弹窗状态字段")
    w._task = {"name": "启动 26.4", "pct": 40, "text": "正在注入 DLL（2 个）…"}
    check("任务里存着状态文字", w._task.get("text") == "正在注入 DLL（2 个）…")
    w._task_end("")
    check("收尾后没任务", w._task is None)

    print("[5] 弹窗里建 Btn 不炸（QDialog 没有 btns/pal）")
    from PySide6.QtWidgets import QDialog
    dlg = QDialog(w)
    try:
        appmod.Btn(dlg, "关闭", "soft")
        ok, err = True, ""
    except Exception as e:                     # noqa: BLE001
        ok, err = False, f"{type(e).__name__}: {e}"
    check("QDialog 里 Btn 不崩", ok, err)
    dlg.deleteLater()

    w.close()
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"\nFAIL={FAIL}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
