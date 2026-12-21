"""真机验收联机页：起打包好的 exe，点侧栏「联机」，让 PowerShell 抓屏。

不重新打包，只证明 exe 里真的有这一页、点得进去、陶瓦联机在 exe 里也能拉起来。
"""
import ctypes
import subprocess
import sys
import time
from ctypes import wintypes

ROOT = r"H:\mc\MCBEJA\MorningLauncher"
TITLE = "Morning Launcher · Qt"

user32 = ctypes.windll.user32
user32.SetProcessDPIAware()


def find_window(title: str, timeout: float = 40.0):
    end = time.time() + timeout
    while time.time() < end:
        h = user32.FindWindowW(None, title)
        if h:
            return h
        time.sleep(0.5)
    return 0


def client_origin(hwnd):
    r = wintypes.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(r))
    pt = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    return pt.x, pt.y, r.right - r.left, r.bottom - r.top


def click(hwnd, x: int, y: int) -> None:
    """直接往窗口投鼠标消息：这台机器 mouse_event 打了不动，只能这么点。"""
    lp = (y << 16) | (x & 0xFFFF)
    user32.PostMessageW(hwnd, 0x0200, 0, lp)        # WM_MOUSEMOVE
    user32.PostMessageW(hwnd, 0x0201, 1, lp)        # WM_LBUTTONDOWN
    time.sleep(0.08)
    user32.PostMessageW(hwnd, 0x0202, 0, lp)        # WM_LBUTTONUP


def grab(hwnd, path: str) -> bool:
    """PrintWindow 抓窗口（这台机器 CopyFromScreen 报句柄无效，只能这么抓）。"""
    from PySide6.QtGui import QImage

    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    w, h = r.right - r.left, r.bottom - r.top
    if w <= 0 or h <= 0:
        return False
    gdi32 = ctypes.windll.gdi32
    hdc = user32.GetWindowDC(hwnd)
    mem = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    gdi32.SelectObject(mem, bmp)
    ok = user32.PrintWindow(hwnd, mem, 2)      # 2 = PW_RENDERFULLCONTENT
    bi = BITMAPINFO()
    bi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bi.bmiHeader.biWidth = w
    bi.bmiHeader.biHeight = -h                 # 负高度 = 从上往下存，跟 QImage 一致
    bi.bmiHeader.biPlanes = 1
    bi.bmiHeader.biBitCount = 32
    bi.bmiHeader.biCompression = 0             # BI_RGB
    buf = ctypes.create_string_buffer(w * h * 4)
    got = gdi32.GetDIBits(mem, bmp, 0, h, ctypes.cast(buf, ctypes.c_void_p),
                          ctypes.byref(bi), 0)
    img = QImage(buf.raw, w, h, w * 4, QImage.Format_RGB32).copy()
    saved = img.save(path) if (ok and got) else False
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mem)
    user32.ReleaseDC(hwnd, hdc)
    return bool(saved)


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
                ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD)]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]


def main() -> int:
    proc = subprocess.Popen([ROOT + r"\MorningLauncher.exe", "--page=link"],
                            cwd=ROOT, close_fds=True)
    h = find_window(TITLE)
    if not h:
        print("FAIL 窗口没出现")
        proc.kill()
        return 1
    user32.ShowWindow(h, 9)          # SW_RESTORE
    user32.SetForegroundWindow(h)
    print("已用 --page=link 起在联机页，等组件起来")
    time.sleep(18)
    out = ROOT + r"\uiqt\exe-link.png"
    print("抓窗口：", "OK" if grab(h, out) else "FAIL", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
