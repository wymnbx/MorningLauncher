"""真机验收：起打包好的 exe 停在内容页，点「皮肤包」，抓图。"""
import ctypes
import subprocess
import sys
import time
from ctypes import wintypes

sys.path.insert(0, r"H:\mc\MCBEJA\MorningLauncher\tools")
import _shot_exe_link as S          # noqa: E402
import _shot_exe_instances as I     # noqa: E402

ROOT = r"H:\mc\MCBEJA\MorningLauncher"
user32 = S.user32


def main() -> int:
    subprocess.run(["taskkill", "/IM", "MorningLauncher.exe", "/F"], capture_output=True)
    time.sleep(2)
    proc = subprocess.Popen([ROOT + r"\MorningLauncher.exe", "--page=content"],
                            cwd=ROOT, close_fds=True)
    h = 0
    end = time.time() + 50
    while time.time() < end:
        for cand in I.all_windows(S.TITLE):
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

    def sane(hw):
        r = wintypes.RECT()
        user32.GetWindowRect(hw, ctypes.byref(r))
        return r.left > -30000 and (r.right - r.left) > 300

    for _ in range(15):
        if sane(h):
            break
        user32.ShowWindow(h, 9)
        user32.SetWindowPos(h, -1, 40, 40, 1280, 820, 0x0040)
        time.sleep(1)
    user32.SetWindowPos(h, 0, 40, 40, 1280, 820, 0x0040)
    time.sleep(9)
    if not sane(h):
        print("FAIL 窗口还是没出来")
        subprocess.run(["taskkill", "/IM", "MorningLauncher.exe", "/F"], capture_output=True)
        return 1

    S.click(h, 364, 179)          # 第四个分类「皮肤包」（截图 y 减标题栏 31px）
    time.sleep(1)
    # 这排标签不吃 PostMessage，再补一次真鼠标
    pt = wintypes.POINT(364, 179)
    user32.ClientToScreen(h, ctypes.byref(pt))
    user32.SetForegroundWindow(h)
    time.sleep(0.3)
    user32.SetCursorPos(pt.x, pt.y)
    time.sleep(0.2)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.1)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(3)
    out = ROOT + r"\uiqt\exe-content-skin.png"
    print("抓皮肤包页：", "OK" if S.grab(h, out) else "FAIL", out)
    time.sleep(1)
    subprocess.run(["taskkill", "/IM", "MorningLauncher.exe", "/F"], capture_output=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
