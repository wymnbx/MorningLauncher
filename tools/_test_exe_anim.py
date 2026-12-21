"""验收用：点导航后立刻抓一帧，再等动画跑完抓一帧。

用法：py -3 tools\\_test_exe_anim.py <hwnd> <nav_x> <nav_y> <mid_png> <end_png>
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _exe_grab import click, grab                                # noqa: E402


def main() -> int:
    hwnd = int(sys.argv[1])
    x, y = int(sys.argv[2]), int(sys.argv[3])
    mid, end = sys.argv[4], sys.argv[5]
    click(hwnd, x, y)
    time.sleep(0.05)
    grab(hwnd, mid)
    time.sleep(0.6)
    grab(hwnd, end)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
