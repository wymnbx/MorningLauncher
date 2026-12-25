# -*- coding: utf-8 -*-
"""让基岩版游戏自己执行命令：找窗口 → 置前 → 逐条打进聊天框。

这条路不碰游戏内存、不注入 DLL、不改游戏文件，就是模拟你手动敲键盘，
所以不存在封号或存档损坏的风险。代价是游戏窗口必须在前台、而且人得在游戏里
（站在世界里，不是在主菜单或 ESC 菜单）。
"""
from __future__ import annotations

import ctypes
import time

_user32 = ctypes.WinDLL("user32", use_last_error=True)
try:
    _imm32 = ctypes.WinDLL("imm32", use_last_error=True)
except OSError:      # 极老的系统没有 imm32，退化成不禁用输入法
    _imm32 = None

INPUT_KEYBOARD = 1
KEYEVENTF_UNICODE = 0x0004
KEYEVENTF_KEYUP = 0x0002
VK_RETURN = 0x0D
SW_RESTORE = 9

# 这几段标题片段都能认出基岩版窗口；类名也认一下，标题被本地化时还能兜住
_TITLE_HINTS = ("minecraft", "我的世界", "我的世界：")
_CLASS_HINTS = ("minecraftwindows", "minecraft.windows", "applicationframewindow")


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort),
                ("dwFlags", ctypes.c_uint32), ("time", ctypes.c_uint32),
                ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("padding", ctypes.c_byte * 32)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint32), ("u", _INPUTUNION)]


def _send_inputs(items) -> None:
    """items: [(flags, code)]；带 KEYEVENTF_UNICODE 的走 wScan（直接给字符），
    否则当虚拟键码发（更像真键盘，游戏和输入法都不会吞掉）。"""
    arr = (INPUT * len(items))()
    for i, (flags, code) in enumerate(items):
        arr[i].type = INPUT_KEYBOARD
        if flags & KEYEVENTF_UNICODE:
            arr[i].u.ki.wVk = 0
            arr[i].u.ki.wScan = code
        else:
            arr[i].u.ki.wVk = code
            # 扫描码也要填：只给 wVk 时，不少窗口（尤其 DirectInput / SDL 那些）
            # 会当成"不明按键"直接丢掉
            arr[i].u.ki.wScan = _user32.MapVirtualKeyW(code, 0)
        arr[i].u.ki.dwFlags = flags
        arr[i].u.ki.time = 0
        arr[i].u.ki.dwExtraInfo = None
    _user32.SendInput(len(items), arr, ctypes.sizeof(INPUT))


VK_SHIFT = 0x10
VK_SPACE = 0x20
VK_OEM_1 = 0xBA        # ; :
VK_OEM_PLUS = 0xBB     # = +
VK_OEM_COMMA = 0xBC    # , <
VK_OEM_MINUS = 0xBD    # - _
VK_OEM_PERIOD = 0xBE   # . >
VK_OEM_2 = 0xBF        # / ?
VK_OEM_3 = 0xC0        # ` ~
VK_OEM_4 = 0xDB        # [ {
VK_OEM_5 = 0xDC        # \ |
VK_OEM_6 = 0xDD        # ] }
VK_OEM_7 = 0xDE        # ' "

# 命令里只会出现这些字符；用虚拟键码发，比 unicode 稳（输入法开着也不会被吞）
_VK = {
    "/": (VK_OEM_2, False), " ": (VK_SPACE, False), ".": (VK_OEM_PERIOD, False),
    "-": (VK_OEM_MINUS, False), "_": (VK_OEM_MINUS, True),
    ":": (VK_OEM_1, True), ";": (VK_OEM_1, False),
    "=": (VK_OEM_PLUS, False), "+": (VK_OEM_PLUS, True),
    ",": (VK_OEM_COMMA, False), "<": (VK_OEM_COMMA, True),
    ">": (VK_OEM_PERIOD, True), "?": (VK_OEM_2, True),
    "!": ("1", True), "@": ("2", True), "#": ("3", True), "$": ("4", True),
    "%": ("5", True), "^": ("6", True), "&": ("7", True), "*": ("8", True),
    "(": ("9", True), ")": ("0", True),
}


def _vk_of(ch: str):
    """字符 → (虚拟键码, 要不要按 Shift)；不认识的返回 None。"""
    if "a" <= ch <= "z":
        return (ord(ch.upper()), False)
    if "A" <= ch <= "Z":
        return (ord(ch), True)
    if "0" <= ch <= "9":
        return (ord(ch), False)
    hit = _VK.get(ch)
    if hit is None:
        return None
    vk, shift = hit
    if isinstance(vk, str):          # 上面用数字字符代表主键盘数字键
        return (ord(vk), shift)
    return (vk, shift)


def press_key(vk: int, shift: bool = False) -> None:
    items = []
    if shift:
        items.append((0, VK_SHIFT))
    items.append((0, vk))
    items.append((KEYEVENTF_KEYUP, vk))
    if shift:
        items.append((KEYEVENTF_KEYUP, VK_SHIFT))
    _send_inputs(items)


def type_text(text: str) -> None:
    """逐字符敲进去：ASCII 走虚拟键码，非 ASCII 才退化成 unicode。"""
    for ch in text:
        hit = _vk_of(ch)
        if hit is not None:
            press_key(hit[0], hit[1])
        else:
            code = ord(ch)
            _send_inputs([(KEYEVENTF_UNICODE, code), (KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, code)])
        time.sleep(0.006)


def press_enter() -> None:
    _send_inputs([(0, VK_RETURN)])
    time.sleep(0.02)
    _send_inputs([(KEYEVENTF_KEYUP, VK_RETURN)])


def _window_text(hwnd) -> tuple[str, str]:
    n = _user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    _user32.GetWindowTextW(hwnd, buf, n + 1)
    cls = ctypes.create_unicode_buffer(256)
    _user32.GetClassNameW(hwnd, cls, 256)
    return buf.value, cls.value


_ENUM = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)


def find_window() -> int:
    """找基岩版主窗口；没开就返回 0。"""
    hits: list[int] = []

    def cb(hwnd, _lparam):
        if not _user32.IsWindowVisible(hwnd):
            return True
        title, cls = _window_text(hwnd)
        t, c = (title or "").lower(), (cls or "").lower()
        if any(h in t for h in _TITLE_HINTS) or any(h in c for h in _CLASS_HINTS):
            # 只要顶层窗口（有标题的那种），子窗口一堆重名的
            if _user32.GetParent(hwnd) == 0:
                hits.append(hwnd)
        return True

    _user32.EnumWindows(_ENUM(cb), 0)
    if not hits:
        return 0
    # 取面积最大的那个，正常游戏窗口肯定比什么小提示窗大
    best, best_area = 0, -1
    for hwnd in hits:
        r = _RECT()
        _user32.GetWindowRect(hwnd, ctypes.byref(r))
        area = max(0, r.right - r.left) * max(0, r.bottom - r.top)
        if area > best_area:
            best, best_area = hwnd, area
    return best


class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


def is_minimized(hwnd: int) -> bool:
    return bool(_user32.IsIconic(hwnd))


VK_MENU = 0x12


def _tid_of(hwnd: int) -> int:
    pid = ctypes.c_ulong(0)
    return int(_user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)))


def activate(hwnd: int) -> bool:
    """把游戏窗口弄到前台。

    Windows 只允许"当前前台进程"抢焦点，后台进程直接 SetForegroundWindow 会被忽略。
    常用解法：先假装按一下 Alt（系统会因此允许改前台），再挂到前台线程上设置。
    """
    if not hwnd:
        return False
    if is_minimized(hwnd):
        _user32.ShowWindow(hwnd, SW_RESTORE)
        time.sleep(0.3)
    for _ in range(3):
        if _user32.GetForegroundWindow() == hwnd:
            return True
        # 按一下 Alt：解除前台锁（不成对按下，不会真的打开菜单）
        _send_inputs([(0, VK_MENU)])
        _send_inputs([(KEYEVENTF_KEYUP, VK_MENU)])
        time.sleep(0.05)
        fg = _user32.GetForegroundWindow()
        cur_tid, tgt_tid = _tid_of(fg), _tid_of(hwnd)
        attached = False
        if cur_tid and tgt_tid and cur_tid != tgt_tid:
            attached = bool(_user32.AttachThreadInput(cur_tid, tgt_tid, True))
        try:
            _user32.BringWindowToTop(hwnd)
            _user32.SetForegroundWindow(hwnd)
            _user32.SetActiveWindow(hwnd)
            _user32.SetFocus(hwnd)
            _user32.SwitchToThisWindow(hwnd, True)
        finally:
            if attached:
                _user32.AttachThreadInput(cur_tid, tgt_tid, False)
        time.sleep(0.25)
    return _user32.GetForegroundWindow() == hwnd


def _ime_off(hwnd: int):
    """临时把这个窗口的输入法摘掉。

    中文输入法开着的时候，字母会被输入法截走（变成拼音候选），根本到不了窗口 ——
    表现就是「回车能进、字母进不去」。游戏窗口同理，所以打字前统一先摘。
    """
    if _imm32 is None or not hwnd:
        return None
    try:
        return _imm32.ImmAssociateContext(hwnd, 0)
    except Exception:  # noqa: BLE001
        return None


def _ime_on(hwnd: int, old) -> None:
    if _imm32 is None or not hwnd or old is None:
        return
    try:
        _imm32.ImmAssociateContext(hwnd, old)
    except Exception:  # noqa: BLE001
        pass


def send_commands(cmds, per_cmd_delay: float = 0.55, wait_first: float = 0.45) -> dict:
    """把一串 /命令 打进游戏。返回 {ok, hwnd, sent, error}。

    游戏里按 `/` 会直接打开聊天并带上斜杠，所以先发一个 `/`，再发剩下的部分。
    """
    res = {"ok": False, "hwnd": 0, "sent": 0, "error": ""}
    hwnd = find_window()
    res["hwnd"] = hwnd
    if not hwnd:
        res["error"] = "没找到正在运行的基岩版窗口"
        return res
    if not activate(hwnd):
        res["error"] = "游戏窗口切不到前台（可能被别的窗口占着）"
        return res
    time.sleep(wait_first)
    old_ime = _ime_off(hwnd)
    try:
        for cmd in cmds:
            # 每条命令前看一眼：中间要是被别的窗口抢了前台，先抢回来再打，
            # 不然字会跑到别人的输入框里（这是模拟键盘最脏的地方）
            for _ in range(3):
                if _user32.GetForegroundWindow() == hwnd:
                    break
                activate(hwnd)
            else:
                res["error"] = "打字途中游戏窗口被抢走了前台，已停下"
                return res
            text = cmd if cmd.startswith("/") else "/" + cmd
            type_text("/")
            time.sleep(0.08)
            type_text(text[1:])
            time.sleep(0.05)
            press_enter()
            res["sent"] += 1
            time.sleep(per_cmd_delay)
    finally:
        _ime_on(hwnd, old_ime)
    res["ok"] = True
    return res
