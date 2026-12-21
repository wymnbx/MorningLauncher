"""对打包后的 exe 窗口做截图 / 点击（Win32，纯外部操作，不依赖 Qt）。"""
import ctypes, ctypes.wintypes as wt, sys, time
from PIL import Image

u32 = ctypes.windll.user32
g32 = ctypes.windll.gdi32


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


def rect(hwnd):
    r = RECT()
    u32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def grab(hwnd, path):
    l, t, w, h = rect(hwnd)
    hdc = u32.GetWindowDC(hwnd)
    mem = g32.CreateCompatibleDC(hdc)
    bmp = g32.CreateCompatibleBitmap(hdc, w, h)
    g32.SelectObject(mem, bmp)
    # PW_RENDERFULLCONTENT = 2，Qt 用 D3D 合成时需要它
    u32.PrintWindow(hwnd, mem, 2)
    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wt.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                    ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                    ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", ctypes.c_long),
                    ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]
    bi = BITMAPINFOHEADER()
    bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bi.biWidth = w
    bi.biHeight = -h
    bi.biPlanes = 1
    bi.biBitCount = 32
    bi.biCompression = 0
    buf = ctypes.create_string_buffer(w * h * 4)
    g32.GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(bi), 0)
    img = Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB")
    img.save(path)
    g32.DeleteObject(bmp)
    g32.DeleteDC(mem)
    u32.ReleaseDC(hwnd, hdc)
    print("saved", path, w, h)


def click(hwnd, rx, ry, focus=True):
    l, t, w, h = rect(hwnd)
    if focus:
        u32.SetForegroundWindow(hwnd)
        time.sleep(0.2)
    x, y = l + rx, t + ry
    u32.SetCursorPos(x, y)
    time.sleep(0.05)
    u32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.05)
    u32.mouse_event(0x0004, 0, 0, 0, 0)
    print("clicked", x, y)


if __name__ == "__main__":
    hwnd = int(sys.argv[1])
    cmd = sys.argv[2]
    if cmd == "grab":
        grab(hwnd, sys.argv[3])
    elif cmd == "click":
        click(hwnd, int(sys.argv[3]), int(sys.argv[4]))
    elif cmd == "clickn":                 # 不抢焦点：点下拉弹出的那个列表要用这个
        click(hwnd, int(sys.argv[3]), int(sys.argv[4]), focus=False)
    elif cmd == "key":                    # 逗号分隔的虚拟键码，例如 40,13（↓ 回车）
        for vk in str(sys.argv[3]).split(","):
            code = int(vk)
            u32.keybd_event(code, 0, 0, 0)
            time.sleep(0.05)
            u32.keybd_event(code, 0, 2, 0)
            time.sleep(0.15)
        print("keys", sys.argv[3])
    elif cmd == "restore":
        u32.ShowWindow(hwnd, 9)      # SW_RESTORE：最小化后从 -32000 拉回来
        time.sleep(0.3)
        u32.SetForegroundWindow(hwnd)
        print("restored", rect(hwnd))
