"""启动前自检 + 按版本挑 Java + 缺 Java 自动装 的验收（不真开游戏、不真下载）。

跑法：python tools/_test_launch.py
"""
import os
import sys
import tempfile
import time
import types

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJ not in sys.path:
    sys.path.insert(0, PROJ)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from core import config as core_config
from core import doctor, jre, javaruntime, launcher_java
from core.javaruntime import JavaInfo
from uiqt.app import ML, init_root

FAIL = 0


def check(name, ok, extra=""):
    global FAIL
    print(("  OK   " if ok else "  FAIL ") + name + (" " + str(extra) if extra else ""))
    if not ok:
        FAIL += 1


def pump(app, sec):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents()
        time.sleep(0.02)


def pump_until(app, cond, limit=30.0):
    t0 = time.time()
    while time.time() - t0 < limit:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.05)
    return cond()


def main():
    app = QApplication(sys.argv)
    cfg_path = os.path.join(tempfile.mkdtemp(prefix="ml-launch-"), "config.json")
    cfg = core_config.Config(cfg_path)
    cfg.load()
    cfg.set("mc_root", os.path.join(os.path.dirname(cfg_path), ".minecraft"))
    init_root(cfg)

    # ---------------- 1) 版本 → Java 大版本
    check("1.12.2 要 8", doctor.java_need(cfg.get("mc_root"), "1.12.2") == 8)
    check("1.17.1 要 16", doctor.java_need(cfg.get("mc_root"), "1.17.1") == 16)
    check("1.20.1 要 17", doctor.java_need(cfg.get("mc_root"), "1.20.1") == 17)
    check("1.21.4 要 21", doctor.java_need(cfg.get("mc_root"), "1.21.4") == 21)
    check("26.4 要 21", doctor.java_need(cfg.get("mc_root"), "26.4") == 21)

    # ---------------- 2) 挑选规则：满足条件里取最小
    js = [JavaInfo(path="a", major=8, version="1.8", vendor="x", arch="64"),
          JavaInfo(path="b", major=17, version="17", vendor="x", arch="64"),
          JavaInfo(path="c", major=21, version="21", vendor="x", arch="64"),
          JavaInfo(path="d", major=25, version="25", vendor="x", arch="64")]
    check("要 21 挑 21", javaruntime.pick(js, 21).major == 21)
    check("要 8 挑 8", javaruntime.pick(js, 8).major == 8)
    check("要 33 挑不到", javaruntime.pick(js, 33) is None)
    check("没有 Java 挑不到", javaruntime.pick([], 21) is None)

    # ---------------- 3) 自检能抓到缺文件
    md = cfg.get("mc_root")
    vdir = os.path.join(md, "java_versions", "自检测试")
    os.makedirs(vdir, exist_ok=True)
    with open(os.path.join(vdir, "自检测试.json"), "w", encoding="utf-8") as f:
        f.write('{"id":"自检测试","type":"release","mainClass":"net.minecraft.client.main.Main",'
                '"javaVersion":{"majorVersion":17},'
                '"downloads":{"client":{"url":"https://example.invalid/a.jar","sha1":"00","size":1}},'
                '"libraries":[{"name":"org.x:y:1.0","downloads":{"artifact":'
                '{"path":"org/x/y/1.0/y-1.0.jar","url":"https://example.invalid/y.jar","sha1":"00","size":1}}}]}')
    info = doctor.inspect(md, "自检测试")
    check("自检读到 Java 17", info["need"] == 17, info["need"])
    check("自检抓到缺 jar+库", len(info["missing"]) >= 2, len(info["missing"]))
    check("自检判不健康", info["ok"] is False)

    # ---------------- 4) runtime 里已有的 Java 认得出来
    fake = os.path.join(tempfile.mkdtemp(prefix="ml-jre-"), "runtime", "temurin-21", "bin")
    os.makedirs(fake, exist_ok=True)
    exe = os.path.join(fake, "java.exe")
    open(exe, "wb").close()
    real_inspect = javaruntime.inspect_java
    javaruntime.inspect_java = lambda p: (JavaInfo(path=p, major=21, version="21", vendor="t", arch="64")
                                          if os.path.abspath(p) == os.path.abspath(exe) else None)
    try:
        check("runtime 里找到 Java 21", jre.installed(os.path.dirname(os.path.dirname(os.path.dirname(fake))), 21) != "")
        check("要 17 时不会拿 21 凑", jre.installed(os.path.dirname(os.path.dirname(os.path.dirname(fake))), 17) == "")
    finally:
        javaruntime.inspect_java = real_inspect

    # ---------------- 5) 启动流程：自检 ok + 挑对的 Java + prepare 收到路径
    w = ML(cfg)
    w.resize(1100, 760)
    w.show()
    pump(app, 2.0)

    got = {}
    w.javas = [JavaInfo(path="I:\\fake\\java8.exe", major=8, version="1.8", vendor="x", arch="64"),
               JavaInfo(path="H:\\fake\\java21.exe", major=21, version="21", vendor="x", arch="64")]

    def fake_prepare(mc_dir, vid, runtime, settings, java_path=""):
        got["vid"] = vid
        got["java"] = java_path
        got["settings"] = dict(settings)
        return types.SimpleNamespace(command_line=lambda: "java -version")

    class FakeGame:
        def __init__(self, on_line=None, on_exit=None):
            got["game"] = True

        def start(self, plan):
            got["started"] = True

    orig_prepare, orig_game, orig_inspect = launcher_java.prepare, launcher_java.JavaGame, doctor.inspect
    launcher_java.prepare = fake_prepare
    launcher_java.JavaGame = FakeGame
    doctor.inspect = lambda *a, **k: {"need": 21, "missing": [], "index_missing": False,
                                     "notes": [], "ok": True, "version_ok": True}
    try:
        w.cfg.set("accounts", [{"type": "offline", "name": "Tester"}])
        w._fill_accounts()
        # 造一个版本行，直接塞进下拉框
        w.ver_combo.clear()
        w.ver_combo.addItem("测试 1.21", "1.21")
        w.launch()
        ok = pump_until(app, lambda: got.get("started"), 15)
        check("启动跑到底", ok, got.get("java"))
        check("用的是 Java 21 而不是第一个 Java 8", str(got.get("java", "")).endswith("java21.exe"),
              got.get("java"))
        check("settings 带内存", got.get("settings", {}).get("memory_mb", 0) >= 1024)

        # 没有可用 Java → 自动装（这里把下载替换掉）
        got.pop("started", None)
        w.javas = [JavaInfo(path="I:\\fake\\java8.exe", major=8, version="1.8", vendor="x", arch="64")]
        called = {}

        def fake_ensure(mc_dir, major, log=None, progress=None, cancel=None):
            called["major"] = major
            return "H:\\fake\\auto-java21.exe"

        orig_ensure = jre.ensure
        jre.ensure = fake_ensure
        try:
            w.launch()
            ok = pump_until(app, lambda: got.get("started"), 15)
            check("缺 Java 时自动装", called.get("major") == 21, called)
            check("装完继续启动", ok and str(got.get("java", "")).endswith("auto-java21.exe"),
                  got.get("java"))
            check("任务条收尾", w._task is None)
        finally:
            jre.ensure = orig_ensure
    finally:
        launcher_java.prepare, launcher_java.JavaGame, doctor.inspect = orig_prepare, orig_game, orig_inspect

    print(f"\nFAIL={FAIL}")
    w.close()
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
