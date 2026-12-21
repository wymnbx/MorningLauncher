"""从屏幕上抓 exe 窗口（不用 PrintWindow —— 它对某些 Qt/D3D 窗口会永久阻塞）。

跑法：
  py -3 tools\\_exe_ui.py <hwnd> step  "62,524:1.2;1146,352:2.0"
  py -3 tools\\_exe_ui.py <hwnd> grab  out.png
  py -3 tools\\_exe_ui.py <hwnd> click 62,524
  py -3 tools\\_exe_ui.py <hwnd> key   40,13
截图落 uiqt\\ex_step<N>.png（step 模式）；先把窗口拉到最前，截完再点下一处。
"""
import ctypes
import ctypes.wintypes as wt
import os
import sys
import time

from PIL import Image

u32 = ctypes.windll.user32
g32 = ctypes.windll.gdi32
SRCCOPY = 0x00CC0020


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


def rect(hwnd):
    r = RECT()
    u32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def front(hwnd):
    if rect(hwnd)[0] < -1000:
        u32.ShowWindow(hwnd, 9)
        time.sleep(0.4)
    u32.SetForegroundWindow(hwnd)
    u32.BringWindowToTop(hwnd)
    time.sleep(0.35)


def grab(hwnd, path):
    front(hwnd)
    l, t, w, h = rect(hwnd)
    screen = u32.GetDC(0)
    mem = g32.CreateCompatibleDC(screen)
    bmp = g32.CreateCompatibleBitmap(screen, w, h)
    g32.SelectObject(mem, bmp)
    g32.BitBlt(mem, 0, 0, w, h, screen, l, t, SRCCOPY)

    class BIH(ctypes.Structure):
        _fields_ = [("biSize", wt.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                    ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                    ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", ctypes.c_long),
                    ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]

    bi = BIH()
    bi.biSize = ctypes.sizeof(BIH)
    bi.biWidth = w
    bi.biHeight = -h
    bi.biPlanes = 1
    bi.biBitCount = 32
    bi.biCompression = 0
    buf = ctypes.create_string_buffer(w * h * 4)
    g32.GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(bi), 0)
    Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB").save(path)
    g32.DeleteObject(bmp)
    g32.DeleteDC(mem)
    u32.ReleaseDC(0, screen)
    print("saved", path, w, h)


def click(hwnd, x, y):
    l, t, _w, _h = rect(hwnd)
    u32.SetCursorPos(l + x, t + y)
    time.sleep(0.08)
    u32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.06)
    u32.mouse_event(0x0004, 0, 0, 0, 0)
    print("clicked", l + x, t + y)


def keys(spec):
    for vk in str(spec).split(","):
        code = int(vk)
        u32.keybd_event(code, 0, 0, 0)
        time.sleep(0.06)
        u32.keybd_event(code, 0, 2, 0)
        time.sleep(0.18)
    print("keys", spec)


def main() -> int:
    hwnd = int(sys.argv[1])
    cmd = sys.argv[2]
    if cmd == "grab":
        grab(hwnd, sys.argv[3])
    elif cmd == "click":
        x, y = sys.argv[3].split(",")
        front(hwnd)
        click(hwnd, int(x), int(y))
    elif cmd == "key":
        front(hwnd)
        keys(sys.argv[3])
    elif cmd == "step":
        front(hwnd)
        for i, seg in enumerate(sys.argv[3].split(";")):
            parts = seg.split(":")
            x, y = parts[0].split(",")
            wait = float(parts[1]) if len(parts) > 1 else 1.5
            click(hwnd, int(x), int(y))
            time.sleep(wait)
            grab(hwnd, os.path.join("uiqt", f"ex_step{i + 1}.png"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
