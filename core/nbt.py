"""最小可用的 NBT 读取器（只读）。

Minecraft 的 level.dat 是「gzip 压缩的 NBT」：
* Java 版用大端（big-endian），字符串是 modified UTF-8；
* 基岩版用小端（little-endian），字符串是普通 UTF-8。

这里只做读取，且所有入口都不抛异常——存档坏了就返回 None，
让上层界面显示「无法读取」，而不是整个列表崩掉。
"""
from __future__ import annotations

import gzip
import os
import struct
import zlib

MAX_DEPTH = 64            # 嵌套层数上限，防止恶意/损坏文件把栈打爆
MAX_COLLECTION = 2_000_000  # 单个数组/列表元素数上限
MAX_FILE = 64 * 1024 * 1024  # level.dat 正常只有几 KB，超过这个直接放弃

# 标签类型
TAG_END = 0
TAG_BYTE = 1
TAG_SHORT = 2
TAG_INT = 3
TAG_LONG = 4
TAG_FLOAT = 5
TAG_DOUBLE = 6
TAG_BYTE_ARRAY = 7
TAG_STRING = 8
TAG_LIST = 9
TAG_COMPOUND = 10
TAG_INT_ARRAY = 11
TAG_LONG_ARRAY = 12


class NbtError(ValueError):
    """NBT 数据不合法（内部使用，外部一律吞掉）。"""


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

    def string(self) -> str:
        ln = self.num("H")
        return self.take(ln).decode("utf-8", "replace")


def _check_len(r: _Reader, n: int, unit: int) -> None:
    if n < 0 or n > MAX_COLLECTION:
        raise NbtError(f"长度异常：{n}")
    if n * unit > (r.n - r.i):
        raise NbtError("数组长度超过剩余数据")


def _payload(r: _Reader, t: int, depth: int):
    if depth > MAX_DEPTH:
        raise NbtError("嵌套过深")
    if t == TAG_BYTE:
        return r.num("b")
    if t == TAG_SHORT:
        return r.num("h")
    if t == TAG_INT:
        return r.num("i")
    if t == TAG_LONG:
        return r.num("q")
    if t == TAG_FLOAT:
        return r.num("f")
    if t == TAG_DOUBLE:
        return r.num("d")
    if t == TAG_BYTE_ARRAY:
        n = r.num("i")
        _check_len(r, n, 1)
        return r.take(n)
    if t == TAG_STRING:
        return r.string()
    if t == TAG_LIST:
        et = r.u1()
        n = r.num("i")
        if n < 0 or n > MAX_COLLECTION:
            raise NbtError(f"列表长度异常：{n}")
        # 每个元素至少 1 字节（compound 只有结束符），据此挡住伪造的超大列表
        if n > (r.n - r.i) + 1:
            raise NbtError("列表长度超过剩余数据")
        if et == TAG_END or n == 0:
            return []
        return [_payload(r, et, depth + 1) for _ in range(n)]
    if t == TAG_COMPOUND:
        out: dict = {}
        while True:
            tt = r.u1()
            if tt == TAG_END:
                return out
            name = r.string()
            out[name] = _payload(r, tt, depth + 1)
    if t == TAG_INT_ARRAY:
        n = r.num("i")
        _check_len(r, n, 4)
        vals = list(struct.unpack_from(r.end + f"{n}i", r.d, r.i)) if n else []
        r.i += n * 4
        return vals
    if t == TAG_LONG_ARRAY:
        n = r.num("i")
        _check_len(r, n, 8)
        vals = list(struct.unpack_from(r.end + f"{n}q", r.d, r.i)) if n else []
        r.i += n * 8
        return vals
    raise NbtError(f"未知标签类型 {t}")


def parse(data: bytes, little: bool = False) -> dict:
    """解析一段（已解压的）NBT，返回根 compound。"""
    if not data:
        raise NbtError("空数据")
    r = _Reader(data, little)
    t = r.u1()
    if t != TAG_COMPOUND:
        raise NbtError(f"根标签不是 compound（是 {t}）")
    r.string()  # 根名字，通常是空串
    val = _payload(r, TAG_COMPOUND, 0)
    if not isinstance(val, dict):
        raise NbtError("根标签内容异常")
    return val


def decompress(blob: bytes) -> bytes:
    """自动识别 gzip / zlib / 未压缩。"""
    if blob[:2] == b"\x1f\x8b":
        return gzip.decompress(blob)
    if blob[:1] == b"\x78":
        try:
            return zlib.decompress(blob)
        except zlib.error:
            pass
    return blob


def loads(blob: bytes) -> tuple[dict, str]:
    """从原始字节解析，返回 (数据, "java"/"bedrock")。失败抛 NbtError。"""
    raw = decompress(blob)
    try:
        return parse(raw, little=False), "java"
    except (NbtError, struct.error, IndexError, UnicodeDecodeError):
        pass
    return parse(raw, little=True), "bedrock"


def load(path: str) -> tuple[dict, str]:
    """读 level.dat，返回 (数据, 版本)；读不了返回 ({}, "")。"""
    try:
        if not path or not os.path.isfile(path):
            return {}, ""
        size = os.path.getsize(path)
        if size <= 0 or size > MAX_FILE:
            return {}, ""
        with open(path, "rb") as f:
            blob = f.read(MAX_FILE + 1)
        if len(blob) > MAX_FILE:
            return {}, ""
        return loads(blob)
    except (OSError, NbtError, struct.error, IndexError, UnicodeDecodeError,
            MemoryError, EOFError, zlib.error, gzip.BadGzipFile):
        return {}, ""


def get(data, path: str, default=None):
    """按 "Data.LevelName" 这种点号路径取值，取不到返回 default。"""
    cur = data
    if not path:
        return default
    for part in path.split("."):
        if isinstance(cur, dict):
            if part not in cur:
                return default
            cur = cur[part]
        elif isinstance(cur, list):
            try:
                idx = int(part)
            except ValueError:
                return default
            if idx < 0 or idx >= len(cur):
                return default
            cur = cur[idx]
        else:
            return default
    return cur


def text(data, *paths: str, default: str = "") -> str:
    """依次尝试多个路径，返回第一个可用的字符串值。"""
    for p in paths:
        v = get(data, p)
        if isinstance(v, str) and v.strip():
            return v.strip()
        if isinstance(v, bytes):
            try:
                s = v.decode("utf-8", "replace").strip()
            except Exception:  # noqa: BLE001
                s = ""
            if s:
                return s
    return default


def as_int(data, path: str, default: int = 0) -> int:
    v = get(data, path)
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def as_time(data, *paths: str) -> float:
    """LastPlayed 之类的毫秒/秒时间戳，统一成秒（本地时间展示交给上层）。"""
    for p in paths:
        v = get(data, p)
        try:
            n = float(v)
        except (TypeError, ValueError):
            continue
        if n <= 0:
            continue
        return n / 1000.0 if n > 10_000_000_000 else n
    return 0.0
