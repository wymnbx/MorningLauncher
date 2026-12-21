"""可读可写的 NBT 树（用于改存档）。

和 `core/nbt.py` 的分工：
* `nbt.py` 只读，永远不抛异常，给列表页扫描用；
* 本模块保留「标签类型 / 压缩方式 / 基岩版 8 字节头」，改完能原样写回，
  不会把 long 写成 int、不会把 gzip 变成裸数据。

字符串按 Java 的 modified UTF-8 存取（emoji 走代理对），未改动的字符串
直接沿用原始字节，避免"只改个世界名却把别的字段重编码坏了"。
"""
from __future__ import annotations

import gzip
import io
import os
import struct
import zlib

from .nbt import (
    MAX_COLLECTION,
    MAX_DEPTH,
    MAX_FILE,
    TAG_BYTE,
    TAG_BYTE_ARRAY,
    TAG_COMPOUND,
    TAG_DOUBLE,
    TAG_END,
    TAG_FLOAT,
    TAG_INT,
    TAG_INT_ARRAY,
    TAG_LIST,
    TAG_LONG,
    TAG_LONG_ARRAY,
    TAG_SHORT,
    TAG_STRING,
    NbtError,
)

_NUM_FMT = {
    TAG_BYTE: "b",
    TAG_SHORT: "h",
    TAG_INT: "i",
    TAG_LONG: "q",
    TAG_FLOAT: "f",
    TAG_DOUBLE: "d",
}


class Tag:
    """一个 NBT 标签：type 是标签类型，value 是 Python 值。"""

    __slots__ = ("type", "value", "raw")

    def __init__(self, t: int, value, raw: bytes | None = None):
        self.type = t
        self.value = value
        self.raw = raw

    # ---- 小工具
    def as_int(self, default: int = 0) -> int:
        if isinstance(self.value, bool):
            return int(self.value)
        if isinstance(self.value, (int, float)):
            return int(self.value)
        return default

    def as_bool(self, default: bool = False) -> bool:
        if isinstance(self.value, (int, float, bool)):
            return bool(self.value)
        return default

    def as_text(self, default: str = "") -> str:
        return self.value if isinstance(self.value, str) else default

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return f"Tag({self.type}, {self.value!r})"


def byte(v) -> Tag:
    return Tag(TAG_BYTE, int(bool(v)) if isinstance(v, bool) else int(v))


def short(v: int) -> Tag:
    return Tag(TAG_SHORT, int(v))


def int_tag(v: int) -> Tag:
    return Tag(TAG_INT, int(v))


def long_tag(v: int) -> Tag:
    return Tag(TAG_LONG, int(v))


def float_tag(v: float) -> Tag:
    return Tag(TAG_FLOAT, float(v))


def double_tag(v: float) -> Tag:
    return Tag(TAG_DOUBLE, float(v))


def string(v: str) -> Tag:
    return Tag(TAG_STRING, str(v))


def compound(v: dict | None = None) -> Tag:
    return Tag(TAG_COMPOUND, dict(v or {}))


def list_tag(elem_type: int, items: list | None = None) -> Tag:
    return Tag(TAG_LIST, (int(elem_type), list(items or [])))


def byte_array(v: bytes) -> Tag:
    return Tag(TAG_BYTE_ARRAY, bytes(v))


def int_array(v: list[int]) -> Tag:
    return Tag(TAG_INT_ARRAY, [int(x) for x in v])


def long_array(v: list[int]) -> Tag:
    return Tag(TAG_LONG_ARRAY, [int(x) for x in v])


# ---------------------------------------------------------------- 字符串编码

def encode_mutf8(s: str) -> bytes:
    """Java DataOutput.writeUTF 的 modified UTF-8。"""
    out = bytearray()
    for ch in s:
        c = ord(ch)
        if c >= 0x10000:  # 增补平面按代理对拆成两个 3 字节
            c -= 0x10000
            for part in (0xD800 + (c >> 10), 0xDC00 + (c & 0x3FF)):
                out.append(0xE0 | (part >> 12))
                out.append(0x80 | ((part >> 6) & 0x3F))
                out.append(0x80 | (part & 0x3F))
            continue
        if c == 0:
            out += b"\xc0\x80"
        elif c < 0x80:
            out.append(c)
        elif c < 0x800:
            out.append(0xC0 | (c >> 6))
            out.append(0x80 | (c & 0x3F))
        else:
            out.append(0xE0 | (c >> 12))
            out.append(0x80 | ((c >> 6) & 0x3F))
            out.append(0x80 | (c & 0x3F))
    return bytes(out)


def decode_mutf8(b: bytes) -> str:
    """modified UTF-8 解码；坏字节用 U+FFFD 顶替，不抛异常。"""
    out: list[str] = []
    i, n = 0, len(b)
    while i < n:
        c = b[i]
        if c < 0x80:
            out.append(chr(c))
            i += 1
        elif c & 0xE0 == 0xC0 and i + 1 < n:
            out.append(chr(((c & 0x1F) << 6) | (b[i + 1] & 0x3F)))
            i += 2
        elif c & 0xF0 == 0xE0 and i + 2 < n:
            out.append(chr(((c & 0x0F) << 12) | ((b[i + 1] & 0x3F) << 6)
                           | (b[i + 2] & 0x3F)))
            i += 3
        elif c & 0xF8 == 0xF0 and i + 3 < n:
            out.append(chr(((c & 0x07) << 18) | ((b[i + 1] & 0x3F) << 12)
                           | ((b[i + 2] & 0x3F) << 6) | (b[i + 3] & 0x3F)))
            i += 4
        else:
            out.append("\ufffd")
            i += 1
    s = "".join(out)
    # 把代理对合回真正的字符（emoji）
    try:
        return s.encode("utf-16", "surrogatepass").decode("utf-16")
    except (UnicodeDecodeError, UnicodeEncodeError):
        return s


# ---------------------------------------------------------------- 读取

class _Reader:
    __slots__ = ("d", "i", "little", "n", "end")

    def __init__(self, data: bytes, little: bool):
        self.d = data
        self.i = 0
        self.little = little
        self.n = len(data)
        self.end = "<" if little else ">"

    def need(self, k: int) -> None:
        if k < 0 or self.i + k > self.n:
            raise NbtError("数据提前结束")

    def take(self, k: int) -> bytes:
        self.need(k)
        b = self.d[self.i:self.i + k]
        self.i += k
        return b

    def u1(self) -> int:
        self.need(1)
        v = self.d[self.i]
        self.i += 1
        return v

    def num(self, fmt: str):
        size = struct.calcsize(fmt)
        self.need(size)
        v = struct.unpack_from(self.end + fmt, self.d, self.i)[0]
        self.i += size
        return v

    def string(self) -> tuple[str, bytes]:
        ln = self.num("H")
        raw = self.take(ln)
        return (decode_mutf8(raw) if not self.little else raw.decode("utf-8", "replace")), raw


def _check_len(r: _Reader, n: int, unit: int) -> None:
    if n < 0 or n > MAX_COLLECTION:
        raise NbtError(f"长度异常：{n}")
    if n * unit > (r.n - r.i):
        raise NbtError("数组长度超过剩余数据")


def _payload(r: _Reader, t: int, depth: int) -> Tag:
    if depth > MAX_DEPTH:
        raise NbtError("嵌套过深")
    if t in _NUM_FMT:
        return Tag(t, r.num(_NUM_FMT[t]))
    if t == TAG_BYTE_ARRAY:
        n = r.num("i")
        _check_len(r, n, 1)
        return Tag(t, r.take(n))
    if t == TAG_STRING:
        s, raw = r.string()
        return Tag(t, s, raw)
    if t == TAG_LIST:
        et = r.u1()
        n = r.num("i")
        if n < 0 or n > MAX_COLLECTION:
            raise NbtError(f"列表长度异常：{n}")
        if n > (r.n - r.i) + 1:
            raise NbtError("列表长度超过剩余数据")
        if et == TAG_END or n == 0:
            return Tag(t, (et, []))
        return Tag(t, (et, [_payload(r, et, depth + 1) for _ in range(n)]))
    if t == TAG_COMPOUND:
        out: dict[str, Tag] = {}
        while True:
            tt = r.u1()
            if tt == TAG_END:
                return Tag(t, out)
            name, _raw = r.string()
            out[name] = _payload(r, tt, depth + 1)
    if t == TAG_INT_ARRAY:
        n = r.num("i")
        _check_len(r, n, 4)
        vals = list(struct.unpack_from(r.end + f"{n}i", r.d, r.i)) if n else []
        r.i += n * 4
        return Tag(t, vals)
    if t == TAG_LONG_ARRAY:
        n = r.num("i")
        _check_len(r, n, 8)
        vals = list(struct.unpack_from(r.end + f"{n}q", r.d, r.i)) if n else []
        r.i += n * 8
        return Tag(t, vals)
    raise NbtError(f"未知标签类型 {t}")


def parse_payload(data: bytes, little: bool = False) -> tuple[Tag, int]:
    """解析一段（已解压）NBT，返回 (根标签, 消耗字节数)。"""
    if not data:
        raise NbtError("空数据")
    r = _Reader(data, little)
    t = r.u1()
    if t != TAG_COMPOUND:
        raise NbtError(f"根标签不是 compound（是 {t}）")
    r.string()
    root = _payload(r, TAG_COMPOUND, 0)
    return root, r.i


# ---------------------------------------------------------------- 写回

def _write_string(tag: Tag, little: bool) -> bytes:
    if tag.raw is not None:
        raw = tag.raw
    elif little:
        raw = str(tag.value).encode("utf-8", "replace")
    else:
        raw = encode_mutf8(str(tag.value))
    if len(raw) > 65535:
        raise NbtError("字符串太长")
    return struct.pack("<H" if little else ">H", len(raw)) + raw


def _dump_payload(tag: Tag, little: bool, depth: int = 0) -> bytes:
    if depth > MAX_DEPTH:
        raise NbtError("嵌套过深")
    end = "<" if little else ">"
    t = tag.type
    if t in _NUM_FMT:
        return struct.pack(end + _NUM_FMT[t], tag.value)
    if t == TAG_BYTE_ARRAY:
        b = bytes(tag.value)
        if len(b) > MAX_COLLECTION:
            raise NbtError("字节数组过长")
        return struct.pack(end + "i", len(b)) + b
    if t == TAG_STRING:
        return _write_string(tag, little)
    if t == TAG_LIST:
        et, items = tag.value
        if len(items) > MAX_COLLECTION:
            raise NbtError("列表过长")
        head = bytes([et]) + struct.pack(end + "i", len(items))
        return head + b"".join(_dump_payload(x, little, depth + 1) for x in items)
    if t == TAG_COMPOUND:
        out = bytearray()
        for name, child in tag.value.items():
            if child.type == TAG_END:
                continue
            out.append(child.type)
            out += _write_string(string(name), little)
            out += _dump_payload(child, little, depth + 1)
        out.append(TAG_END)
        return bytes(out)
    if t == TAG_INT_ARRAY:
        vals = [int(x) for x in tag.value]
        if len(vals) > MAX_COLLECTION:
            raise NbtError("数组过长")
        return struct.pack(end + "i", len(vals)) + struct.pack(end + f"{len(vals)}i", *vals)
    if t == TAG_LONG_ARRAY:
        vals = [int(x) for x in tag.value]
        if len(vals) > MAX_COLLECTION:
            raise NbtError("数组过长")
        return struct.pack(end + "i", len(vals)) + struct.pack(end + f"{len(vals)}q", *vals)
    raise NbtError(f"未知标签类型 {t}")


def dump_payload(root: Tag, little: bool = False) -> bytes:
    if root.type != TAG_COMPOUND:
        raise NbtError("根标签必须是 compound")
    head = bytes([TAG_COMPOUND]) + _write_string(string(""), little)
    return head + _dump_payload(root, little)


# ---------------------------------------------------------------- 文件

class Container:
    """记录一个 level.dat 的外壳：字节序、压缩、基岩 8 字节头。"""

    __slots__ = ("little", "comp", "header")

    def __init__(self, little: bool, comp: str | None = None, header: bytes | None = None):
        self.little = little
        self.comp = comp          # None / "gzip" / "zlib"
        self.header = header      # 基岩版前 8 字节（版本号 + 负载长度）

    def label(self) -> str:
        if self.header:
            return "基岩版（小端 + 头）"
        if self.comp == "gzip":
            return "Java 版（gzip）"
        if self.comp == "zlib":
            return "Java 版（zlib）"
        return "未压缩"


def _decompress_capped(blob: bytes, wbits: int, limit: int) -> bytes:
    d = zlib.decompressobj(wbits)
    out = d.decompress(blob, limit + 1)
    if len(out) > limit:
        raise NbtError("解压后体积过大")
    out += d.flush()
    if len(out) > limit:
        raise NbtError("解压后体积过大")
    return out


def read_bytes(blob: bytes) -> tuple[Tag, Container]:
    """从原始字节读出树和外壳信息。"""
    if not blob:
        raise NbtError("空数据")
    comp: str | None = None
    body = blob
    if blob[:2] == b"\x1f\x8b":
        comp = "gzip"
        body = _decompress_capped(blob, 16 + zlib.MAX_WBITS, MAX_FILE * 4)
    elif blob[:1] == b"\x78":
        try:
            body = _decompress_capped(blob, zlib.MAX_WBITS, MAX_FILE * 4)
            comp = "zlib"
        except NbtError:
            raise
        except zlib.error:
            body = blob
    header = None
    if comp is None and len(body) >= 12:
        ver, ln = struct.unpack_from("<ii", body, 0)
        if 1 <= ver <= 1000 and ln == len(body) - 8:
            header = body[:8]
            body = body[8:]
    tries = [False, True] if comp else ([True, False] if header else [False, True])
    last: Exception | None = None
    for little in tries:
        try:
            root, used = parse_payload(body, little)
        except (NbtError, struct.error, IndexError, UnicodeDecodeError) as e:
            last = e
            continue
        if used != len(body):
            last = NbtError("文件尾部有多余数据")
            continue
        return root, Container(little, comp, header)
    raise NbtError(f"无法解析 NBT：{last}")


def read_file(path: str) -> tuple[Tag, Container]:
    if not path or not os.path.isfile(path):
        raise NbtError("文件不存在")
    size = os.path.getsize(path)
    if size <= 0 or size > MAX_FILE:
        raise NbtError("文件大小异常")
    with open(path, "rb") as f:
        blob = f.read(MAX_FILE + 1)
    if len(blob) > MAX_FILE:
        raise NbtError("文件太大")
    return read_bytes(blob)


def dump_bytes(root: Tag, container: Container) -> bytes:
    body = dump_payload(root, container.little)
    if container.header:
        ver = container.header[:4]
        body = ver + struct.pack("<i", len(body)) + body
    if container.comp == "gzip":
        buf = io.BytesIO()
        with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
            gz.write(body)
        return buf.getvalue()
    if container.comp == "zlib":
        return zlib.compress(body, 6)
    return body


def write_file(path: str, root: Tag, container: Container) -> None:
    """原子写：先写同目录临时文件，再 os.replace。失败不会留下半个文件。"""
    data = dump_bytes(root, container)
    folder = os.path.dirname(os.path.abspath(path)) or "."
    tmp = os.path.join(folder, f".{os.path.basename(path)}.tmp-{os.getpid()}")
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
