"""基岩版 DLL 模组：管理 + 启动时注入（BedrockBoot 的 preload 目录）。

- 模组目录：<实例>/preload/*.dll（BedrockBoot 的 preload 就放这里，两边可以互搬）
- 启用状态：<实例>/preload/mods.json，{文件名: {"enabled": bool}}
- 注入方式：OpenProcess → VirtualAllocEx → WriteProcessMemory → CreateRemoteThread
  调用远程进程里的 kernel32!LoadLibraryW，把 DLL 的 DllMain 跑起来。
  GDK / 便携实例用 CREATE_SUSPENDED 起进程，先注入再恢复运行，等于真正的
  「预加载」，DLL 在游戏主线程跑起来之前就已经在进程里了。
  只支持 64 位游戏进程（基岩版 Windows 版就是 x64）。
"""

from __future__ import annotations

import ctypes
import json
import os
import shutil
import subprocess
import threading
import time
from ctypes import wintypes

WINDOWS = os.name == "nt"
CREATE_NO_WINDOW = 0x08000000 if WINDOWS else 0
CREATE_SUSPENDED = 0x00000004

MODS_PARTS = ("preload",)
STATE_NAME = "mods.json"

# ---- Win32 常量 / 结构
TH32CS_SNAPPROCESS = 0x00000002
PROCESS_VM_OPERATION = 0x0008
PROCESS_VM_WRITE = 0x0020
PROCESS_VM_READ = 0x0010
PROCESS_CREATE_THREAD = 0x0002
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_SUSPEND_RESUME = 0x0800
MEM_COMMIT = 0x1000
MEM_RESERVE = 0x2000
MEM_RELEASE = 0x8000
PAGE_READWRITE = 0x04
STILL_ACTIVE = 259
MAX_PATH = 260


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_void_p),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * MAX_PATH),
    ]


# ============================================================ 模组目录与管理
def mods_dir(instance: str, create: bool = True) -> str:
    """实例的 DLL 模组目录。"""
    path = os.path.join(instance or "", *MODS_PARTS)
    if create and instance:
        try:
            os.makedirs(path, exist_ok=True)
        except OSError:
            pass
    return path


def state_path(instance: str) -> str:
    return os.path.join(mods_dir(instance, create=False), STATE_NAME)


def read_state(instance: str) -> dict:
    try:
        with open(state_path(instance), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_state(instance: str, data: dict) -> None:
    try:
        with open(state_path(instance), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
    except OSError:
        pass


def list_mods(instance: str) -> list[dict]:
    """列出实例里的 DLL 模组（默认全部启用，除非状态里明确关了）。"""
    folder = mods_dir(instance)
    state = read_state(instance)
    items: list[dict] = []
    if not folder or not os.path.isdir(folder):
        return items
    for name in sorted(os.listdir(folder), key=str.lower):
        if not name.lower().endswith(".dll"):
            continue
        full = os.path.join(folder, name)
        if not os.path.isfile(full):
            continue
        meta = state.get(name) or {}
        items.append({
            "name": name,
            "path": full,
            "enabled": bool(meta.get("enabled", True)),
            "size": os.path.getsize(full),
        })
    return items


def _inject_order(m: dict) -> tuple:
    """注入顺序：前置框架（Cosmos / preload / loader）必须先于补丁本体加载。"""
    name = (m.get("name") or "").lower()
    front = 0 if ("preload" in name or "cosmos" in name or "loader" in name) else 1
    return (front, name)


def enabled_dlls(instance: str) -> list[str]:
    items = [m for m in list_mods(instance) if m["enabled"]]
    return [m["path"] for m in sorted(items, key=_inject_order)]


def set_enabled(instance: str, name: str, on: bool) -> None:
    state = read_state(instance)
    state.setdefault(name, {})["enabled"] = bool(on)
    write_state(instance, state)


def add_mod(instance: str, src: str) -> tuple[bool, str]:
    """把外部 DLL 复制进实例模组目录（同名覆盖）。"""
    src = (src or "").strip().strip('"')
    if not os.path.isfile(src):
        return False, "没有这个文件"
    if not src.lower().endswith(".dll"):
        return False, "只支持 .dll"
    folder = mods_dir(instance)
    if not folder:
        return False, "实例目录不可用"
    try:
        shutil.copy2(src, os.path.join(folder, os.path.basename(src)))
    except OSError as e:
        return False, f"复制失败：{e}"
    state = read_state(instance)
    state.setdefault(os.path.basename(src), {})["enabled"] = True
    write_state(instance, state)
    return True, os.path.basename(src)


def remove_mod(instance: str, name: str) -> tuple[bool, str]:
    full = os.path.join(mods_dir(instance, create=False), name)
    try:
        if os.path.isfile(full):
            os.remove(full)
    except OSError as e:
        return False, f"删除失败：{e}"
    state = read_state(instance)
    state.pop(name, None)
    write_state(instance, state)
    return True, name


# ============================================================ 进程 / 注入
def is_64bit() -> bool:
    return ctypes.sizeof(ctypes.c_void_p) == 8


def game_pids(exe_name: str = "Minecraft.Windows.exe") -> set[int]:
    """按可执行文件名找进程号（不用 wmic / tasklist，直接 Toolhelp）。"""
    if not WINDOWS:
        return set()
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or int(snap) == -1:
        return set()
    pids: set[int] = set()
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = k32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            if entry.szExeFile and entry.szExeFile.lower() == exe_name.lower():
                pids.add(int(entry.th32ProcessID))
            ok = k32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snap)
    return pids


def process_is_64(pid: int) -> bool:
    """目标进程是不是 64 位（32 位进程没法被 64 位 LoadLibraryW 注入）。"""
    if not WINDOWS:
        return False
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    h = k32.OpenProcess(PROCESS_QUERY_INFORMATION, False, int(pid))
    if not h:
        return False
    wow = wintypes.BOOL(0)
    try:
        if not k32.IsWow64Process(h, ctypes.byref(wow)):
            return False
        # 64 位 Python 里：目标 IsWow64=True 说明是 32 位子系统进程
        return not bool(wow.value)
    finally:
        k32.CloseHandle(h)


def inject(pid: int, dll_path: str, timeout: float = 20.0) -> tuple[bool, str]:
    """把 dll_path 塞进 pid 里跑 LoadLibraryW，返回 (成功?, 说明)。"""
    if not WINDOWS:
        return False, "仅支持 Windows"
    if not is_64bit():
        return False, "需要用 64 位 Python 才能注入 64 位游戏"
    dll = os.path.abspath(dll_path)
    if not os.path.isfile(dll):
        return False, "DLL 不存在"
    if not process_is_64(pid):
        return False, "游戏进程不是 64 位（或没有权限打开）"

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.VirtualAllocEx.restype = ctypes.c_void_p
    k32.VirtualAllocEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_size_t,
                                   wintypes.DWORD, wintypes.DWORD]
    k32.VirtualFreeEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_size_t,
                                  wintypes.DWORD]
    k32.WriteProcessMemory.restype = wintypes.BOOL
    k32.WriteProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_void_p,
                                       ctypes.c_void_p, ctypes.c_size_t,
                                       ctypes.POINTER(ctypes.c_size_t)]
    k32.CreateRemoteThread.restype = wintypes.HANDLE
    k32.CreateRemoteThread.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_size_t,
                                       ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD,
                                       ctypes.POINTER(wintypes.DWORD)]
    k32.GetExitCodeThread.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]

    access = (PROCESS_CREATE_THREAD | PROCESS_QUERY_INFORMATION | PROCESS_VM_OPERATION
              | PROCESS_VM_WRITE | PROCESS_VM_READ)
    h = k32.OpenProcess(access, False, int(pid))
    if not h:
        return False, f"打不开游戏进程（错误码 {ctypes.get_last_error()}）"

    remote = None
    thread = None
    try:
        data = (dll + "\0").encode("utf-16-le")
        remote = k32.VirtualAllocEx(h, None, len(data), MEM_COMMIT | MEM_RESERVE,
                                    PAGE_READWRITE)
        if not remote:
            return False, f"申请远程内存失败（错误码 {ctypes.get_last_error()}）"
        written = ctypes.c_size_t(0)
        if not k32.WriteProcessMemory(h, remote, data, len(data), ctypes.byref(written)):
            return False, f"写远程内存失败（错误码 {ctypes.get_last_error()}）"

        load_library = ctypes.cast(k32.LoadLibraryW, ctypes.c_void_p).value
        tid = wintypes.DWORD(0)
        thread = k32.CreateRemoteThread(h, None, 0, load_library, remote, 0,
                                        ctypes.byref(tid))
        if not thread:
            return False, f"创建远程线程失败（错误码 {ctypes.get_last_error()}）"

        k32.WaitForSingleObject(thread, int(timeout * 1000))
        code = wintypes.DWORD(0)
        k32.GetExitCodeThread(thread, ctypes.byref(code))
        if code.value in (0, STILL_ACTIVE):
            return False, f"LoadLibrary 没返回模块句柄（线程退出码 {code.value}）"
        return True, f"模块句柄 0x{code.value:X}"
    finally:
        if thread:
            k32.CloseHandle(thread)
        if remote:
            k32.VirtualFreeEx(h, remote, 0, MEM_RELEASE)
        k32.CloseHandle(h)


def resume_process(pid: int) -> bool:
    """用 ntdll!NtResumeProcess 把一个 CREATE_SUSPENDED 起的进程恢复运行。"""
    if not WINDOWS:
        return False
    ntdll = ctypes.WinDLL("ntdll")
    ntdll.NtResumeProcess.restype = ctypes.c_ulong
    ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    h = k32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_OPERATION
                        | PROCESS_CREATE_THREAD | PROCESS_VM_WRITE
                        | PROCESS_SUSPEND_RESUME, False, int(pid))
    if not h:
        return False
    try:
        return ntdll.NtResumeProcess(h) == 0
    finally:
        k32.CloseHandle(h)


def launch_preload(exe: str, cwd: str, dlls: list[str], log=None) -> tuple[bool, str]:
    """挂起起进程 → 注入全部 DLL → 恢复运行。等于 BedrockBoot 的预加载。"""
    log = log or (lambda *_: None)
    dlls = [d for d in (dlls or []) if d and os.path.isfile(d)]
    if not WINDOWS:
        return False, "仅支持 Windows"
    flags = CREATE_NO_WINDOW | (CREATE_SUSPENDED if dlls else 0)
    try:
        proc = subprocess.Popen([exe], cwd=cwd, creationflags=flags)
    except OSError as e:
        return False, f"启动失败：{e}"
    if not dlls:
        return True, ""
    ok_all = True
    for dll in dlls:
        ok, msg = inject(proc.pid, dll)
        if not ok:
            ok_all = False
            log(f"DLL 模组注入失败：{os.path.basename(dll)}（{msg}）")
        else:
            log(f"DLL 模组预加载成功：{os.path.basename(dll)}")
    if not resume_process(proc.pid):
        try:
            proc.kill()
        except OSError:
            pass
        return False, "恢复游戏进程失败，已结束它（换用普通启动）"
    log(f"DLL 模组：已预加载 {len(dlls)} 个，游戏继续运行")
    return (True, "") if ok_all else (True, "部分 DLL 注入失败，详见日志")


def start_worker(dlls: list[str], log=None, before: set[int] | None = None,
                 delay: float = 6.0, timeout: float = 45.0,
                 exe_name: str = "Minecraft.Windows.exe") -> threading.Thread | None:
    """后台等游戏起来 → 等 delay 秒 → 依次注入。返回线程（没模组就返回 None）。"""
    dlls = [d for d in (dlls or []) if d and os.path.isfile(d)]
    if not dlls or not WINDOWS:
        return None
    log = log or (lambda *_: None)
    known = set(before or ())

    def run():
        deadline = time.time() + timeout
        pid = 0
        while time.time() < deadline:
            fresh = game_pids(exe_name) - known
            if fresh:
                pid = max(fresh)
                break
            time.sleep(0.6)
        if not pid:
            log("DLL 模组：没等到游戏进程，本次跳过注入")
            return
        time.sleep(max(0.0, delay))
        log(f"DLL 模组：向进程 {pid} 注入 {len(dlls)} 个")
        for dll in dlls:
            ok, msg = inject(pid, dll)
            log(f"DLL 模组{'注入成功' if ok else '注入失败'}：{os.path.basename(dll)}"
                f"{'' if ok else '（' + msg + '）'}")

    thread = threading.Thread(target=run, daemon=True, name="dll-inject")
    thread.start()
    return thread
