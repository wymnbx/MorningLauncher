"""统一的子进程入口：GUI 程序里绝不弹控制台窗口。

打包后是 `--windowed`（没有控制台），子进程只要本身是控制台程序
（java、pwsh、cmd、tasklist…）Windows 就会给它新开一个黑窗口。
所以所有子进程都从这里走，别直接抄起 subprocess.Popen。
"""
import subprocess
import sys

WINDOWS = sys.platform == "win32"
CREATE_NO_WINDOW = 0x08000000 if WINDOWS else 0


def _kwargs(kw: dict) -> dict:
    """补上「不建窗口」的两件套，调用方自己传了的就不覆盖。"""
    flags = kw.get("creationflags") or 0
    if WINDOWS:
        kw["creationflags"] = flags | CREATE_NO_WINDOW
        if "startupinfo" not in kw:
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            si.wShowWindow = subprocess.SW_HIDE
            kw["startupinfo"] = si
    elif not flags:
        kw.pop("creationflags", None)
    return kw


def popen(cmd, **kw):
    return subprocess.Popen(cmd, **_kwargs(kw))


def run(cmd, **kw):
    return subprocess.run(cmd, **_kwargs(kw))


def call(cmd, **kw):
    return subprocess.call(cmd, **_kwargs(kw))


def check_output(cmd, **kw):
    return subprocess.check_output(cmd, **_kwargs(kw))
