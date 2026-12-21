"""检查启动器里所有子进程调用都带了「不建控制台窗口」。

PyInstaller --windowed 打出来的进程没有控制台，子进程只要自己是控制台程序
（java / pwsh / cmd / tasklist / curl…）Windows 就会给它新开一个黑窗口。
这个脚本把源码里每个 subprocess.Popen/run/call/check_output 调用点的完整参数
捞出来，要求里面出现 creationflags 或 startupinfo（或改走 core.proc）。
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGETS = sorted((ROOT / "core").glob("*.py")) + sorted((ROOT / "uiqt").glob("*.py"))
SKIP = {"proc.py"}  # core/proc.py 就是那个统一入口，它自己不用绕

CALL = re.compile(r"subprocess\.(Popen|run|call|check_output)\(")

fails = []
checks = 0


def grab(text: str, start: int) -> str:
    """从 '(' 开始按括号配对，返回整个调用串。"""
    depth = 0
    for i in range(start, len(text)):
        ch = text[i]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
    return text[start:]


for path in TARGETS:
    if not path.exists() or path.name in SKIP:
        continue
    src = path.read_text(encoding="utf-8", errors="replace")
    for m in CALL.finditer(src):
        checks += 1
        call = grab(src, m.end() - 1)
        line = src.count("\n", 0, m.start()) + 1
        if "creationflags" in call or "startupinfo" in call:
            continue
        if "**" in call:  # 参数是拼好的 dict，上面已经有 creationflags
            continue
        fails.append(f"{path.relative_to(ROOT)}:{line}  {m.group(1)} 没有 creationflags/startupinfo")

# core.proc 自己真的注入了吗
sys.path.insert(0, str(ROOT))
from core import proc as core_proc  # noqa: E402

checks += 1
if sys.platform == "win32":
    kw = core_proc._kwargs({})
    if kw.get("creationflags") != 0x08000000:
        fails.append("core.proc 没注入 CREATE_NO_WINDOW")
    si = kw.get("startupinfo")
    if si is None or not (si.dwFlags & 1):
        fails.append("core.proc 没注入 STARTUPINFO(SW_HIDE)")
    checks += 1
    kw2 = core_proc._kwargs({"creationflags": 0x4})
    if kw2["creationflags"] != (0x08000000 | 0x4):
        fails.append("core.proc 覆盖了调用方自己的 creationflags（应做按位或）")
checks += 1
if sys.platform != "win32" and "creationflags" in core_proc._kwargs({}):
    fails.append("core.proc 在非 Windows 上传了 creationflags")

print(f"检查 {checks} 项，FAIL={len(fails)}")
for f in fails:
    print("  -", f)
sys.exit(1 if fails else 0)
