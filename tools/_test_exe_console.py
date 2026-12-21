"""真机验证：启动打包好的 exe，看它运行期间会不会冒出控制台窗口。

exe 启动时会扫描版本、探测 pwsh、tasklist 查基岩进程，正好把平时会闪黑框的
那些调用都跑一遍。
"""
import ctypes
import ctypes.wintypes as wt
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXE = ROOT / "MorningLauncher.exe"
user32 = ctypes.windll.user32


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
    if not EXE.exists():
        print("没有 exe")
        return 1
    before = consoles()
    p = subprocess.Popen([str(EXE)])
    seen = set()
    t0 = time.time()
    while time.time() - t0 < 22:
        if p.poll() is not None:
            break
        seen |= (consoles() - before)
        time.sleep(0.02)
    alive = p.poll() is None
    print(f"exe 运行 {time.time() - t0:.1f}s，仍在运行：{alive}")
    print(f"新冒出的控制台窗口：{len(seen - before)}")
    if not alive:
        print("!! exe 自己退出了")
    try:
        p.terminate()
    except OSError:
        pass
    fails = len(seen - before) + (0 if alive else 1)
    print(f"FAIL={fails}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
