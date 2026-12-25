# -*- coding: utf-8 -*-
import ctypes
import sys
import time
import tkinter as tk

sys.path.insert(0, r"H:\mc\MCBEJA\MorningLauncher")
from core import winkey

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
u32 = ctypes.WinDLL("user32", use_last_error=True)

sid = ctypes.c_ulong(0)
k32.ProcessIdToSessionId(k32.GetCurrentProcessId(), ctypes.byref(sid))
print("本进程 session:", sid.value)
print("活动控制台 session:", k32.WTSGetActiveConsoleSessionId())

root = tk.Tk()
root.title("Minecraft 诊断")
root.geometry("500x160+150+150")
t = tk.Text(root, font=("Consolas", 14))
t.pack(fill="both", expand=True)
root.update()
root.lift()
root.focus_force()
t.focus_force()
for _ in range(10):
    root.update()
    time.sleep(0.05)

hwnd = winkey.find_window()
print("窗口:", hwnd, "前台:", u32.GetForegroundWindow(), "一致:", hwnd == u32.GetForegroundWindow())

# 直接发一个 'a'
winkey.press_key(0x41)
root.update()
time.sleep(0.3)
root.update()
print("直接发 a 之后:", repr(t.get("1.0", "end")))

# 再看 SendInput 的返回值
n = winkey._user32.SendInput
n.restype = ctypes.c_uint
arr = (winkey.INPUT * 2)()
for i, flags in enumerate((0, winkey.KEYEVENTF_KEYUP)):
    arr[i].type = winkey.INPUT_KEYBOARD
    arr[i].u.ki.wVk = 0x42
    arr[i].u.ki.wScan = u32.MapVirtualKeyW(0x42, 0)
    arr[i].u.ki.dwFlags = flags
res = n(2, arr, ctypes.sizeof(winkey.INPUT))
print("SendInput 返回:", res, "err:", ctypes.get_last_error())
root.update()
time.sleep(0.3)
root.update()
print("再发 b 之后:", repr(t.get("1.0", "end")))

root.destroy()
