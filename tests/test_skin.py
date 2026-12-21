"""皮肤解析测试：自造 PNG → 取头部像素 → 与预期比对。

运行：python tests/test_skin.py
"""
from __future__ import annotations

import os
import struct
import sys
import tempfile
import zlib

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from core import skin  # noqa: E402

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  OK   {name} {detail}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {detail}")


def write_png(path, width, height, pixel_fn):
    """最简 PNG 写入器（RGBA，filter=0）。"""
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        for x in range(width):
            raw.extend(pixel_fn(x, y))

    def chunk(tag, body):
        return (struct.pack(">I", len(body)) + tag + body
                + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(chunk(b"IHDR", ihdr))
        f.write(chunk(b"IDAT", zlib.compress(bytes(raw), 6)))
        f.write(chunk(b"IEND", b""))


def main():
    tmp = tempfile.mkdtemp(prefix="mcl_skin_")
    png = os.path.join(tmp, "skin.png")

    # 头部正面 (8..15, 8..15) 填成可识别的渐变；其余区域填黑色
    def px(x, y):
        if 8 <= x < 16 and 8 <= y < 16:
            return (20 * (x - 8), 20 * (y - 8), 128, 255)
        if 40 <= x < 48 and 8 <= y < 16:      # 帽子层：只在左上两格画半透明红
            if x < 42 and y < 10:
                return (255, 0, 0, 255)
            return (0, 0, 0, 0)
        return (0, 0, 0, 255)

    write_png(png, 64, 64, px)

    w, h, rows = skin.load_png(png)
    check("PNG 尺寸", (w, h) == (64, 64), f"{w}x{h}")
    check("头部首像素", rows[8][8][:3] == (0, 0, 128), str(rows[8][8]))
    check("头部末像素", rows[15][15][:3] == (140, 140, 128), str(rows[15][15]))

    grid = skin.head_grid(png)
    check("网格 8×8", grid is not None and len(grid) == 8 and len(grid[0]) == 8)
    check("帽子层覆盖左上角", grid[0][0] == "#ff0000", grid[0][0])
    check("未覆盖处保留皮肤色", grid[5][5] == "#646480", grid[5][5])

    check("无皮肤时用 Steve", skin.head_colors(None) == skin.DEFAULT_STEVE)
    check("坏文件不崩溃", skin.head_colors(os.path.join(tmp, "not-exist.png")) == skin.DEFAULT_STEVE)

    bad = os.path.join(tmp, "bad.png")
    with open(bad, "wb") as f:
        f.write(b"not a png at all")
    check("非 PNG 返回 None", skin.head_grid(bad) is None)

    small = os.path.join(tmp, "small.png")
    write_png(small, 16, 16, lambda x, y: (1, 2, 3, 255))
    check("尺寸太小返回 None", skin.head_grid(small) is None)

    print()
    print(f"{PASS}/{PASS + FAIL} 项通过")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
