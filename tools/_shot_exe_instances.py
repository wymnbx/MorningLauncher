"""真机验收实例页：起打包好的 exe，直接停在实例页；先抓 Java 版，再点「基岩版」抓基岩实例。"""
import ctypes
import os
import subprocess
import sys
import time
from ctypes import wintypes

sys.path.insert(0, r"H:\mc\MCBEJA\MorningLauncher\tools")
import _shot_exe_link as S

ROOT = r"H:\mc\MCBEJA\MorningLauncher"
TITLE = S.TITLE
user32 = S.user32


def all_windows(title):
    found = []
    CB = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _):
        n = user32.GetWindowTextLengthW(hwnd)
        if n:
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            if buf.value.strip() == title:
                found.append(hwnd)
        return True

    user32.EnumWindows(CB(cb), 0)
    return found


def main() -> int:
    subprocess.run(["taskkill", "/IM", "MorningLauncher.exe", "/F"],
                   capture_output=True)
    time.sleep(2)
    proc = subprocess.Popen([ROOT + r"\MorningLauncher.exe", "--page=instances"],
                            cwd=ROOT, close_fds=True)
    h = 0
    end = time.time() + 50
    while time.time() < end:
        for cand in all_windows(TITLE):
            r = wintypes.RECT()
            user32.GetWindowRect(cand, ctypes.byref(r))
            if r.left > -30000 and (r.right - r.left) > 300:
                h = cand
                break
        if h:
            break
        time.sleep(1)
    if not h:
        print("FAIL 没找到正常大小的窗口")
        proc.kill()
        return 1
    print("窗口句柄", h)

    def sane(hw):
        r = wintypes.RECT()
        user32.GetWindowRect(hw, ctypes.byref(r))
        return r.left > -30000 and (r.right - r.left) > 300

    for i in range(15):                      # 这台机器 exe 偶尔自我最小化，反复还原直到尺寸正常
        if sane(h):
            break
        user32.ShowWindow(h, 9)
        user32.SetWindowPos(h, -1, 40, 40, 1280, 820, 0x0040)   # HWND_TOPMOST + SHOWWINDOW
        time.sleep(1)
    user32.SetWindowPos(h, 0, 40, 40, 1280, 820, 0x0040)
    time.sleep(8)
    r = wintypes.RECT()
    user32.GetWindowRect(h, ctypes.byref(r))
    print("摆位后", r.left, r.top, r.right - r.left, r.bottom - r.top)
    if not sane(h):
        print("FAIL 窗口还是没出来")
        subprocess.run(["taskkill", "/IM", "MorningLauncher.exe", "/F"], capture_output=True)
        return 1

    out = ROOT + r"\uiqt\exe-instances-java.png"
    print("抓 Java 版：", "OK" if S.grab(h, out) else "FAIL", out)

    S.click(h, 804, 49)          # 顶栏「基岩版」（客户区坐标，截图里 y=80 要减掉标题栏 31px）
    time.sleep(8)
    out2 = ROOT + r"\uiqt\exe-instances-bed.png"
    print("抓基岩版：", "OK" if S.grab(h, out2) else "FAIL", out2)
    time.sleep(1)
    subprocess.run(["taskkill", "/IM", "MorningLauncher.exe", "/F"],
                   capture_output=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
