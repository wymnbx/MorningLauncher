"""自己搓一个基岩版皮肤包：给包起名、塞几张皮肤 PNG、每张起个中文名。

基岩皮肤包（skin_pack 模块）的结构很小：

    manifest.json      header{name,uuid,version} + modules[{type:"skin_pack"}]
    skins.json         geometry / serialize_name / localization_name / skins[]
    skin_1.png ...     每张皮肤原始贴图（64×64 或 64×32）
    texts/en_US.lang   skinpack.<本地化名>=包名 ; skin.<本地化名>.<键>=皮肤名
    texts/zh_CN.lang   同上（中文）
    pack_icon.png      包图标（这里拿第一张皮肤的脸放大 8 倍当图标）

只依赖标准库：PNG 读写都用 zlib。包本身就是个 zip（.mcpack）。
"""
from __future__ import annotations

import json
import os
import struct
import uuid
import zipfile
import zlib

from . import skin as skinmod

PACK_LOC_KEY = "skin_pack"          # texts 里的本地化键前缀，ASCII，不能带中文
GEOMETRY = "geometry.humanoid.custom"


class SkinPackError(Exception):
    """皮肤包做不下去（PNG 不对、名字空、写盘失败）。"""


# ---------------------------------------------------------------- PNG 读写
def _chunk(tag: bytes, body: bytes) -> bytes:
    return (struct.pack(">I", len(body)) + tag + body
            + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF))


def write_png(path: str, width: int, height: int, rows: list) -> None:
    """rows[y][x] = (r,g,b,a) → 8 位 RGBA PNG。"""
    raw = bytearray()
    for y in range(height):
        raw.append(0)                       # filter: none
        line = rows[y]
        for x in range(width):
            px = line[x]
            raw += bytes((px[0] & 0xFF, px[1] & 0xFF, px[2] & 0xFF,
                          (px[3] if len(px) > 3 else 255) & 0xFF))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    blob = (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr)
            + _chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + _chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(blob)


def check_png(path: str) -> dict:
    """能不能当皮肤用：返回 {ok, w, h, msg}。"""
    if not path or not os.path.isfile(path):
        return {"ok": False, "w": 0, "h": 0, "msg": "文件不存在"}
    try:
        w, h, _rows = skinmod.load_png(path)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "w": 0, "h": 0, "msg": f"读不了这张 PNG：{e}"}
    if (w, h) not in ((64, 64), (64, 32), (128, 128)):
        return {"ok": False, "w": w, "h": h,
                "msg": f"尺寸 {w}×{h} 不对，皮肤贴图要 64×64（或旧版 64×32）"}
    return {"ok": True, "w": w, "h": h, "msg": ""}


def face_icon(src_png: str, size: int = 64) -> list | None:
    """把皮肤的脸（8×8，含帽子层）放大成 size×size 的像素网格，当包图标。"""
    try:
        w, h, rows = skinmod.load_png(src_png)
    except Exception:  # noqa: BLE001
        return None
    if w < 32 or h < 16:
        return None
    grid = []
    for y in range(8):
        line = []
        for x in range(8):
            line.append(rows[8 + y][8 + x])
        grid.append(line)
    if w >= 64 and h >= 64:                 # 1.8+ 皮肤的帽子/头巾层
        for y in range(8):
            for x in range(8):
                over = rows[8 + y][40 + x]
                if over[3] == 0:
                    continue
                a = over[3] / 255.0
                base = grid[y][x]
                grid[y][x] = (int(over[0] * a + base[0] * (1 - a)),
                              int(over[1] * a + base[1] * (1 - a)),
                              int(over[2] * a + base[2] * (1 - a)), 255)
    scale = max(1, size // 8)
    out = []
    for y in range(8):
        line = []
        for x in range(8):
            line.extend([grid[y][x]] * scale)
        for _ in range(scale):
            out.append(list(line))
    return out


# ---------------------------------------------------------------- 生成
def _safe_ver(ver) -> list:
    try:
        parts = [int(v) for v in (ver or (1, 0, 0))][:3]
    except (TypeError, ValueError):
        parts = [1, 0, 0]
    while len(parts) < 3:
        parts.append(0)
    return parts


def build(pack_name: str, skins: list, out_path: str, version=(1, 0, 0),
          desc: str = "") -> dict:
    """生成 .mcpack。skins = [{"name": 显示名, "png": 本地 PNG 路径}, ...]"""
    name = (pack_name or "").strip() or "我的皮肤包"
    picks = [s for s in (skins or []) if s and s.get("png")]
    if not picks:
        raise SkinPackError("至少加一张皮肤 PNG")
    if len(picks) > 40:
        raise SkinPackError("一次最多 40 张皮肤，先分两个包吧")
    for s in picks:
        info = check_png(str(s.get("png") or ""))
        if not info["ok"]:
            label = s.get("name") or os.path.basename(str(s.get("png") or ""))
            raise SkinPackError(f"{label}：{info['msg']}")
    out_path = os.path.abspath(out_path)
    if not out_path.lower().endswith(".mcpack"):
        out_path += ".mcpack"
    parent = os.path.dirname(out_path)
    if parent:
        os.makedirs(parent, exist_ok=True)

    ver = _safe_ver(version)
    entries = []
    for i, s in enumerate(picks, start=1):
        label = (str(s.get("name") or "").strip()
                 or os.path.splitext(os.path.basename(str(s["png"])))[0]
                 or f"皮肤 {i}")
        entries.append({"key": f"skin_{i}", "file": f"skin_{i}.png",
                        "name": label[:48], "png": str(s["png"])})

    manifest = {
        "format_version": 2,
        "header": {
            "name": name,
            "description": (desc or name),
            "uuid": str(uuid.uuid4()),
            "version": ver,
            "min_engine_version": [1, 20, 0],
        },
        "modules": [{
            "type": "skin_pack",
            "uuid": str(uuid.uuid4()),
            "version": ver,
            "description": (desc or name),
        }],
    }
    skins_json = {
        "geometry": GEOMETRY,
        "serialize_name": name,
        "localization_name": PACK_LOC_KEY,
        "skins": [{"localize_name": e["key"], "texture": e["file"],
                   "geometry": GEOMETRY} for e in entries],
    }
    lines = [f"skinpack.{PACK_LOC_KEY}={name}"]
    lines += [f"skin.{PACK_LOC_KEY}.{e['key']}={e['name']}" for e in entries]
    lang = "\n".join(lines) + "\n"

    tmp = out_path + ".part"
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            z.writestr("skins.json", json.dumps(skins_json, ensure_ascii=False, indent=2))
            z.writestr("texts/en_US.lang", lang)
            z.writestr("texts/zh_CN.lang", lang)
            z.writestr("texts/zh_TW.lang", lang)
            for e in entries:
                with open(e["png"], "rb") as f:
                    z.writestr(e["file"], f.read())
            icon = face_icon(entries[0]["png"], 64)
            if icon:
                import tempfile
                holder = os.path.join(tempfile.gettempdir(), "ml_skin_icon.png")
                try:
                    write_png(holder, 64, 64, icon)
                    with open(holder, "rb") as f:
                        z.writestr("pack_icon.png", f.read())
                finally:
                    try:
                        os.remove(holder)
                    except OSError:
                        pass
        os.replace(tmp, out_path)
    except (OSError, zipfile.BadZipFile) as e:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise SkinPackError(f"写文件失败：{e}") from e

    return {"ok": True, "path": out_path, "size": os.path.getsize(out_path),
            "count": len(entries), "pack": name,
            "skins": [e["name"] for e in entries]}


def read_pack(path: str) -> dict:
    """读一个已有的皮肤包（给界面回显用，也用来做自检）。"""
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            manifest = json.loads(z.read("manifest.json").decode("utf-8-sig")) \
                if "manifest.json" in names else {}
            skins = json.loads(z.read("skins.json").decode("utf-8-sig")) \
                if "skins.json" in names else {}
    except (OSError, zipfile.BadZipFile, ValueError) as e:
        raise SkinPackError(f"读不了这个包：{e}") from e
    mods = [m.get("type") for m in (manifest.get("modules") or [])]
    return {"pack": str((manifest.get("header") or {}).get("name") or ""),
            "modules": mods, "skins": (skins.get("skins") or []),
            "files": sorted(names)}


def default_name() -> str:
    return "我的皮肤包"
