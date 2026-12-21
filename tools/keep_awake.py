"""压住黑屏与休眠：任务跑完之前屏幕不黑、系统不进睡眠。

用法：
    python tools/keep_awake.py                # 默认压 10 小时
    python tools/keep_awake.py --hours 4       # 只压 4 小时
    python tools/keep_awake.py --no-display    # 允许屏幕黑，但不许睡眠/休眠

原理：SetThreadExecutionState + ES_CONTINUOUS，进程活着就一直有效；
进程退出时恢复系统默认行为，不改电源计划里的任何设置。
Ctrl+C 或关掉窗口即释放。
"""

from __future__ import annotations

import argparse
import ctypes
import os
import sys
import time

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002

LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "keep_awake.log")


def say(msg: str) -> None:
    line = time.strftime("%H:%M:%S ") + msg
    print(line, flush=True)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=10.0, help="压多久（小时），默认 10")
    ap.add_argument("--no-display", action="store_true", help="只防睡眠，允许屏幕黑")
    args = ap.parse_args()

    if sys.platform != "win32":
        say("这个脚本只对 Windows 有效")
        return 2

    kernel32 = ctypes.windll.kernel32
    flags = ES_CONTINUOUS | ES_SYSTEM_REQUIRED
    if not args.no_display:
        flags |= ES_DISPLAY_REQUIRED

    limit = args.hours * 3600
    started = time.time()
    say(f"开始压住：{'屏幕+睡眠' if not args.no_display else '仅睡眠'}，PID {os.getpid()}，"
        f"最长 {args.hours:g} 小时")
    try:
        last_note = 0
        while time.time() - started < limit:
            # 每 20 秒重设一次：手动锁屏、显示器休眠等动作会清掉上一次的请求
            kernel32.SetThreadExecutionState(flags)
            if time.time() - last_note > 600:
                last_note = time.time()
                say(f"仍在压住，已 {int((time.time() - started) / 60)} 分钟")
            time.sleep(20)
    except KeyboardInterrupt:
        say("收到中断，释放")
    finally:
        kernel32.SetThreadExecutionState(ES_CONTINUOUS)
        say("已释放，系统恢复原来的超时设置")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
