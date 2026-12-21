"""POC：用系统 Edge 的 --app 窗口，SetParent 嵌进 Qt 容器，验证是否可行。"""
import ctypes
import os
import subprocess
import sys
import tempfile
import time

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

user32 = ctypes.windll.user32
GWL_STYLE = -16
WS_CAPTION = 0x00C00000
WS_THICKFRAME = 0x00040000
WS_SYSMENU = 0x00080000
WS_MINIMIZEBOX = 0x00020000
WS_MAXIMIZEBOX = 0x00010000
SWP_FRAMECHANGED = 0x0020
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010

HTML = r"C:\Users\Administrator\Doubao\chats\2026-12-05\new-chat\WYM指令生成器.html"


def edge_path():
    for p in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
              r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"):
        if os.path.isfile(p):
            return p
    return ""


def find_window(pid: int) -> int:
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def cb(hwnd, _l):
        p = ctypes.c_uint()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        if p.value == pid:
            buf = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, buf, 256)
            if buf.value.startswith("Chrome_WidgetWin"):
                found.append(hwnd)
        return True

    user32.EnumWindows(cb, None)
    return found[0] if found else 0


def main():
    app = QApplication(sys.argv)
    win = QWidget()
    win.resize(900, 640)
    lay = QVBoxLayout(win)
    lay.setContentsMargins(0, 0, 0, 0)
    host = QWidget(win)
    lay.addWidget(host)
    head = QLabel("容器", win)
    head.setFont(QFont("Microsoft YaHei UI", 12))
    win.show()
    time.sleep(0.4)

    exe = edge_path()
    if not exe:
        print("没有 Edge")
        return 1
    profile = tempfile.mkdtemp(prefix="edge-poc-")
    url = "file:///" + HTML.replace("\\", "/")
    proc = subprocess.Popen([exe, "--app=" + url, "--window-size=880,560",
                             "--window-position=40,40", "--user-data-dir=" + profile,
                             "--no-first-run", "--disable-features=Translate"])
    time.sleep(4)
    hwnd = find_window(proc.pid)
    print("edge pid", proc.pid, "hwnd", hwnd)
    if not hwnd:
        proc.kill()
        return 1

    style = user32.GetWindowLongW(hwnd, GWL_STYLE)
    style &= ~(WS_CAPTION | WS_THICKFRAME | WS_SYSMENU | WS_MINIMIZEBOX | WS_MAXIMIZEBOX)
    user32.SetWindowLongW(hwnd, GWL_STYLE, style)
    user32.SetParent(hwnd, int(host.winId()))
    user32.SetWindowPos(hwnd, 0, 0, 0, host.width(), host.height(),
                        SWP_FRAMECHANGED | SWP_NOZORDER | SWP_NOACTIVATE)
    time.sleep(3)
    win.activateWindow()
    win.raise_()
    time.sleep(0.6)
    shot_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "poc-edge.png")
    from PySide6.QtGui import QGuiApplication
    QGuiApplication.primaryScreen().grabWindow(0).save(shot_path)
    print("全屏截图已存 tools/poc-edge.png  size", os.path.getsize(shot_path))
    proc.kill()
    return 0


if __name__ == "__main__":
    sys.exit(main())
