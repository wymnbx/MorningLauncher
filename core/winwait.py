"""等游戏窗口真的出现：给启动进度条一个「等待游戏窗口显现」阶段用。

只做一件事：按进程号（Java）或可执行文件名（基岩）轮询，直到看到有标题、
有尺寸、可见的顶层窗口。非 Windows 直接返回 False，调用方按「没等到」处理。
"""
from __future__ import annotations

import ctypes
import os
import time

from ctypes import wintypes

WINDOWS = os.name == "nt"

_iface = None


def _api():
    global _iface
    if _iface is not None:
        return _iface
    _iface = (ctypes.WinDLL("user32", use_last_error=True),
              ctypes.WinDLL("kernel32", use_last_error=True))
    return _iface


def _windows(pid: int | None = None, min_size: int = 80) -> dict[int, str]:
    """当前可见、有标题、有尺寸的顶层窗口 → {pid: 标题}。"""
    user32, _k32 = _api()
    out: dict[int, str] = {}
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _lparam):
        try:
            if not user32.IsWindowVisible(hwnd):
                return True
            n = user32.GetWindowTextLengthW(hwnd)
            if n <= 0:
                return True
            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            if (rect.right - rect.left) < min_size or (rect.bottom - rect.top) < min_size:
                return True          # 启动时的 1x1 占位窗口不算
            owner = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            if pid is not None and int(owner.value) != pid:
                return True
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            out[int(owner.value)] = buf.value
        except (OSError, ValueError):
            pass
        return True

    user32.EnumWindows(proc(cb), 0)
    return out


def wait_window(pid: int | None = None, exe_name: str = "",
                timeout: float = 90.0, poll: float = 1.0,
                cancel=None, alive=None) -> tuple[bool, str]:
    """等到窗口出现，返回 (是否等到, 标题)。

    pid：Java 版直接给子进程 pid；exe_name：基岩版按进程名找（Minecraft.Windows.exe）。
    alive：进程还活着的回调；游戏一启动就崩时别干等满 timeout。
    """
    if not WINDOWS:
        return False, "非 Windows 不等待窗口"
    started = time.time()
    wanted: set[int] = set()
    last = ""
    while time.time() - started < timeout:
        if cancel is not None and getattr(cancel, "is_set", lambda: False)():
            return False, "已取消"
        if alive is not None and not alive():
            return False, "进程已退出"
        if pid is not None:
            wanted = {int(pid)}
        elif exe_name:
            try:
                from . import dllmods
                wanted = set(dllmods.game_pids(exe_name))
            except Exception:       # noqa: BLE001
                wanted = set()
        if wanted:
            for one in _windows().items():
                if one[0] in wanted and one[1].strip():
                    last = one[1]
                    return True, last
        time.sleep(max(0.2, poll))
    return False, last
