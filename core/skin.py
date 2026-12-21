"""皮肤处理：解析 PNG 皮肤、取头部 8×8 像素、按账号下载并缓存。

只依赖标准库（zlib + urllib），不引入 Pillow。
Tk 的 PhotoImage 无法可靠读取 alpha，所以这里自己解码 PNG。
"""
from __future__ import annotations

import base64
import json
import os
import struct
import urllib.request
import zlib

UA = "MCL-DualLauncher/1.0 (+skin-fetch)"
HEAD_BOX = (8, 8, 8, 8)     # x, y, w, h —— 头部正面
HAT_BOX = (40, 8, 8, 8)     # 1.8+ 皮肤的帽子图层

# 没有皮肤时的兜底（Steve 头部 8×8，与旧版手绘头像一致）
DEFAULT_STEVE = [
    ["#4a3423", "#4a3423", "#4a3423", "#4a3423", "#4a3423", "#4a3423", "#4a3423", "#4a3423"],
    ["#4a3423", "#4a3423", "#4a3423", "#3b2a1d", "#3b2a1d", "#4a3423", "#4a3423", "#4a3423"],
    ["#c69b76", "#c69b76", "#c69b76", "#c69b76", "#c69b76", "#c69b76", "#c69b76", "#c69b76"],
    ["#c69b76", "#f1efea", "#3a4a63", "#c69b76", "#c69b76", "#3a4a63", "#f1efea", "#c69b76"],
    ["#c69b76", "#c69b76", "#c69b76", "#c69b76", "#c69b76", "#c69b76", "#c69b76", "#c69b76"],
    ["#c69b76", "#c69b76", "#c69b76", "#8a6a50", "#8a6a50", "#c69b76", "#c69b76", "#c69b76"],
    ["#c69b76", "#c69b76", "#c69b76", "#c69b76", "#c69b76", "#c69b76", "#c69b76", "#c69b76"],
    ["#a87c5c", "#a87c5c", "#a87c5c", "#a87c5c", "#a87c5c", "#a87c5c", "#a87c5c", "#a87c5c"],
]


# ---------------------------------------------------------------- PNG 解码
def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def load_png(path: str):
    """返回 (width, height, rows) —— rows[y][x] = (r, g, b, a)。失败抛异常。"""
    with open(path, "rb") as f:
        data = f.read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("不是 PNG 文件")
    pos = 8
    width = height = depth = ctype = 0
    idat = bytearray()
    while pos + 8 <= len(data):
        length, tag = struct.unpack(">I4s", data[pos:pos + 8])
        pos += 8
        body = data[pos:pos + length]
        pos += length + 4  # 跳过 CRC
        if tag == b"IHDR":
            width, height, depth, ctype = struct.unpack(">IIBB", body[:10])
        elif tag == b"IDAT":
            idat += body
        elif tag == b"IEND":
            break
    if depth != 8 or ctype not in (2, 6):
        raise ValueError(f"只支持 8 位 RGB/RGBA PNG（depth={depth}, type={ctype}）")
    channels = 3 if ctype == 2 else 4
    raw = zlib.decompress(bytes(idat))
    stride = width * channels
    rows = []
    prev = bytearray(stride)
    p = 0
    for _ in range(height):
        ft = raw[p]
        p += 1
        line = bytearray(raw[p:p + stride])
        p += stride
        if ft == 1:
            for i in range(channels, stride):
                line[i] = (line[i] + line[i - channels]) & 0xFF
        elif ft == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif ft == 3:
            for i in range(stride):
                a = line[i - channels] if i >= channels else 0
                line[i] = (line[i] + ((a + prev[i]) >> 1)) & 0xFF
        elif ft == 4:
            for i in range(stride):
                a = line[i - channels] if i >= channels else 0
                c = prev[i - channels] if i >= channels else 0
                line[i] = (line[i] + _paeth(a, prev[i], c)) & 0xFF
        out = []
        for x in range(width):
            i = x * channels
            if channels == 4:
                out.append((line[i], line[i + 1], line[i + 2], line[i + 3]))
            else:
                out.append((line[i], line[i + 1], line[i + 2], 255))
        rows.append(out)
        prev = line
    return width, height, rows


def _hex(px) -> str:
    return "#%02x%02x%02x" % (px[0], px[1], px[2])


def head_grid(path: str, size: int = 8):
    """取头部 8×8（或 size×size）颜色网格，叠加帽子图层。失败返回 None。"""
    try:
        w, h, rows = load_png(path)
    except Exception:  # noqa: BLE001
        return None
    if w < 32 or h < 16:
        return None
    sx, sy, sw, sh = HEAD_BOX
    if sy + sh > h or sx + sw > w:
        return None
    grid = []
    for y in range(sh):
        line = []
        for x in range(sw):
            line.append(rows[sy + y][sx + x])
        grid.append(line)
    # 帽子层（64×64 皮肤才有）
    hx, hy, hw, hh = HAT_BOX
    if w >= 64 and h >= 64:
        for y in range(hh):
            for x in range(hw):
                over = rows[hy + y][hx + x]
                if over[3] == 0:
                    continue
                base = grid[y][x]
                a = over[3] / 255.0
                grid[y][x] = (
                    int(over[0] * a + base[0] * (1 - a)),
                    int(over[1] * a + base[1] * (1 - a)),
                    int(over[2] * a + base[2] * (1 - a)),
                    255,
                )
    if size != 8:
        scaled = []
        for y in range(size):
            src = grid[min(7, y * 8 // size)]
            scaled.append([src[min(7, x * 8 // size)] for x in range(size)])
        grid = scaled
    return [[_hex(px) for px in line] for line in grid]


def head_colors(path: str | None):
    """返回 8×8 的 #rrggbb 网格；无皮肤时返回内置 Steve。"""
    if path and os.path.isfile(path):
        grid = head_grid(path)
        if grid:
            return grid
    return DEFAULT_STEVE


# ---------------------------------------------------------------- 取皮肤
def cache_dir(app_dir: str) -> str:
    """皮肤缓存目录；程序目录不可写（只读介质、从压缩包运行）时退回 TEMP。"""
    d = os.path.join(app_dir, "skins")
    try:
        os.makedirs(d, exist_ok=True)
        return d
    except OSError:
        import tempfile
        alt = os.path.join(tempfile.gettempdir(), "MorningLauncher", "skins")
        try:
            os.makedirs(alt, exist_ok=True)
            return alt
        except OSError:
            return tempfile.gettempdir()


def _get(url: str, timeout: float = 8.0) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _skin_url_from_profile(payload: dict) -> str:
    for prop in payload.get("properties") or []:
        if prop.get("name") != "textures":
            continue
        try:
            raw = base64.b64decode(prop.get("value") or "")
            tex = json.loads(raw.decode("utf-8")).get("textures") or {}
            skin = (tex.get("SKIN") or {}).get("url") or ""
        except Exception:  # noqa: BLE001
            continue
        if skin:
            # 官方的 http://textures.minecraft.net 现在也能用 https
            return skin.replace("http://", "https://")
    return ""


def fetch_skin_url(uuid: str, api_root: str = "https://sessionserver.mojang.com") -> str:
    if not uuid:
        return ""
    url = f"{api_root.rstrip('/')}/session/minecraft/profile/{uuid.replace('-', '')}"
    try:
        payload = json.loads(_get(url).decode("utf-8"))
    except Exception:  # noqa: BLE001
        return ""
    return _skin_url_from_profile(payload)


def ensure_skin(rec: dict, app_dir: str, log=None) -> str | None:
    """确保账号皮肤在本地：返回本地 png 路径，失败返回 None。"""
    def note(msg):
        if log:
            log(msg)

    custom = (rec.get("skin_file") or "").strip()
    if custom and os.path.isfile(custom):
        return custom

    uuid = (rec.get("uuid") or "").replace("-", "")
    kind = rec.get("type")
    if not uuid:
        return None
    key = f"{kind}_{uuid}"
    path = os.path.join(cache_dir(app_dir), f"{key}.png")
    if os.path.isfile(path) and os.path.getsize(path) > 100:
        return path

    if kind == "msa":
        skin = fetch_skin_url(uuid)
    elif kind == "authlib":
        skin = fetch_skin_url(uuid, rec.get("api") or "https://sessionserver.mojang.com")
    else:
        return None
    if not skin:
        note(f"[皮肤] {rec.get('name')} 没有公开皮肤，使用默认头像")
        return None
    try:
        blob = _get(skin)
        if len(blob) < 100:
            return None
        with open(path, "wb") as f:
            f.write(blob)
        note(f"[皮肤] 已缓存 {rec.get('name')} 的皮肤")
        return path
    except Exception as e:  # noqa: BLE001
        note(f"[皮肤] 下载失败：{e}")
        return None
