"""列出某个进程的所有顶层窗口（hwnd / 标题 / 矩形），给 exe 验收用。"""
import ctypes, ctypes.wintypes as wt, sys

u32 = ctypes.windll.user32
WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
EnumWindows = u32.EnumWindows
EnumWindows.argtypes = [WNDENUMPROC, wt.LPARAM]
GetWindowTextW = u32.GetWindowTextW
GetWindowThreadProcessId = u32.GetWindowThreadProcessId
IsWindowVisible = u32.IsWindowVisible


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


def main(pid: int):
    found = []

    def cb(hwnd, _l):
        p = wt.DWORD(0)
        GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        if p.value != pid:
            return True
        buf = ctypes.create_unicode_buffer(256)
        GetWindowTextW(hwnd, buf, 256)
        r = RECT()
        u32.GetWindowRect(hwnd, ctypes.byref(r))
        if buf.value:
            geo = (r.left, r.top, r.right - r.left, r.bottom - r.top)
            vis = bool(IsWindowVisible(hwnd))
            found.append((hwnd, buf.value, geo, vis))
        return True

    EnumWindows(WNDENUMPROC(cb), 0)
    for h, t, rc, vis in found:
        print("%d\t%s\t%s\t%s" % (h, t, rc, "visible" if vis else "hidden"))


if __name__ == "__main__":
    main(int(sys.argv[1]))
