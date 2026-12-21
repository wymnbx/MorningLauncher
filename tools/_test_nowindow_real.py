"""真机验证：无控制台进程里跑 core.proc，确认不冒出任何控制台窗口。

做法是拿 pythonw.exe（没有控制台，和打包后的 --windowed exe 一样）去执行
tasklist / cmd 这类控制台程序，另一个进程盯着桌面枚举 ConsoleWindowClass
的可见窗口，看有没有新窗口冒出来。
"""
import ctypes
import ctypes.wintypes as wt
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
user32 = ctypes.windll.user32

CODE = r"""
import subprocess, sys, time
sys.path.insert(0, r"%s")
import core.proc as p
for _ in range(12):
    p.run(["tasklist", "/FI", "IMAGENAME eq NothingHere"], capture_output=True)
    p.popen(["cmd", "/c", "echo hi"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.05)
time.sleep(0.3)
print("DONE")
""" % str(ROOT)


def consoles() -> set:
    found = set()

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        buf = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(hwnd, buf, 128)
        if buf.value in ("ConsoleWindowClass", "PseudoConsoleWindow"):
            found.add(hwnd)
        return True

    user32.EnumWindows(cb, 0)
    return found


def main() -> int:
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    if not pythonw.exists():
        print("找不到 pythonw.exe，跳过真机验证")
        return 0
    before = consoles()
    p = subprocess.Popen([str(pythonw), "-c", CODE], cwd=str(ROOT),
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    seen = set()
    t0 = time.time()
    while p.poll() is None and time.time() - t0 < 20:
        seen |= (consoles() - before)
        time.sleep(0.02)
    out = p.stdout.read() if p.stdout else ""
    p.wait(timeout=5)
    extra = seen - before
    print(f"跑了 12 轮 tasklist + cmd，新冒出的控制台窗口：{len(extra)}")
    if "DONE" not in out:
        print("子进程输出异常：\n" + out[-800:])
    fails = 0
    if extra:
        fails += 1
        print(f"  - 仍有 {len(extra)} 个控制台窗口冒出来")
    if "DONE" not in out:
        fails += 1
    print(f"FAIL={fails}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
