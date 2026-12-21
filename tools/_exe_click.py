"""外部点按打包后的 exe：串起来做一次（拉回窗口 → 点 → 截图 → 再点）。

跑法：py -3 tools\\_exe_click.py <hwnd> <脚本>
脚本写法：x,y:w:... 形如 "62,524:2;1209,184:2;162,115:1.5"
每段 = 相对窗口坐标 + 点完等几秒，最后统一截图到 uiqt\\ex_<序号>.png
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _exe_grab import click, grab, rect, u32  # noqa: E402


def main() -> int:
    hwnd = int(sys.argv[1])
    steps = sys.argv[2]
    u32.ShowWindow(hwnd, 9)
    time.sleep(0.5)
    u32.SetForegroundWindow(hwnd)
    time.sleep(0.3)
    print("rect", rect(hwnd))
    for i, step in enumerate(steps.split(";")):
        if rect(hwnd)[0] < -1000:      # 又自己缩回去了，点之前先拉回来
            u32.ShowWindow(hwnd, 9)
            time.sleep(0.5)
            u32.SetForegroundWindow(hwnd)
            time.sleep(0.2)
        parts = step.split(":")
        x, y = parts[0].split(",")
        wait = parts[1] if len(parts) > 1 else "1.5"
        click(hwnd, int(x), int(y))
        time.sleep(float(wait))
        if rect(hwnd)[0] < -1000:      # 又自己缩回去了，拉回来
            u32.ShowWindow(hwnd, 9)
            time.sleep(0.4)
        out = os.path.join("uiqt", f"ex_step{i + 1}.png")
        grab(hwnd, out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
