"""进程与日志流转发测试：用一个会打印并退出的解释器冒充 Java。"""
from __future__ import annotations

import os
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import launcher_java  # noqa: E402

lines: list[str] = []
codes: list[int] = []
done = threading.Event()


def on_line(line: str):
    lines.append(line)


def on_exit(code: int):
    codes.append(code)
    done.set()


def main() -> None:
    tmp = tempfile.mkdtemp(prefix="mcl_proc_")
    game = launcher_java.JavaGame(on_line=on_line, on_exit=on_exit)
    script = "print('game line 1');print('game line 2');raise SystemExit(3)"
    plan = launcher_java.LaunchPlan(
        [sys.executable, "-c", script], tmp, sys.executable, "test-version")
    game.start(plan)
    if not done.wait(15):
        print("FAIL  进程未在 15 秒内退出")
        sys.exit(1)
    ok = ("game line 1" in lines and "game line 2" in lines and codes == [3]
          and not game.is_running())
    print(("OK  " if ok else "FAIL") + f"  捕获输出 {lines} / 退出码 {codes}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
