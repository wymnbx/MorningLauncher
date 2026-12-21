"""测试用的 NBT 编码器：能写出 Java（大端）与基岩（小端）的 level.dat。"""
from __future__ import annotations

import gzip
import struct

T_BYTE = 1
T_SHORT = 2
T_INT = 3
T_LONG = 4
T_FLOAT = 5
T_DOUBLE = 6
T_BYTE_ARRAY = 7
T_STRING = 8
T_LIST = 9
T_COMPOUND = 10
T_INT_ARRAY = 11
T_LONG_ARRAY = 12


def _s(text: str, little: bool) -> bytes:
    b = text.encode("utf-8")
    return struct.pack("<H" if little else ">H", len(b)) + b


def _payload(t: int, v, little: bool) -> bytes:
    e = "<" if little else ">"
    if t == T_BYTE:
        return struct.pack(e + "b", v)
    if t == T_SHORT:
        return struct.pack(e + "h", v)
    if t == T_INT:
        return struct.pack(e + "i", v)
    if t == T_LONG:
        return struct.pack(e + "q", v)
    if t == T_FLOAT:
        return struct.pack(e + "f", v)
    if t == T_DOUBLE:
        return struct.pack(e + "d", v)
    if t == T_BYTE_ARRAY:
        return struct.pack(e + "i", len(v)) + bytes(v)
    if t == T_STRING:
        return _s(v, little)
    if t == T_LIST:
        et, items = v
        out = bytes([et]) + struct.pack(e + "i", len(items))
        for it in items:
            out += _payload(et, it, little) if et != T_COMPOUND else _compound(it, little)
        return out
    if t == T_INT_ARRAY:
        return struct.pack(e + "i", len(v)) + struct.pack(e + f"{len(v)}i", *v)
    if t == T_LONG_ARRAY:
        return struct.pack(e + "i", len(v)) + struct.pack(e + f"{len(v)}q", *v)
    raise ValueError(t)


def _typed(v):
    if isinstance(v, dict):
        return T_COMPOUND, v
    if isinstance(v, bool):
        return T_BYTE, int(v)
    if isinstance(v, int):
        return T_INT, v
    if isinstance(v, float):
        return T_DOUBLE, v
    if isinstance(v, str):
        return T_STRING, v
    if isinstance(v, bytes):
        return T_BYTE_ARRAY, v
    if isinstance(v, tuple) and len(v) == 2 and isinstance(v[0], str):
        code, val = v
        table = {"B": T_BYTE, "s": T_SHORT, "i": T_INT, "l": T_LONG, "f": T_FLOAT,
                 "d": T_DOUBLE, "str": T_STRING, "ba": T_BYTE_ARRAY, "ia": T_INT_ARRAY,
                 "la": T_LONG_ARRAY, "list": T_LIST}
        return table[code], val
    raise TypeError(f"无法编码的类型 {type(v)!r}")


def _compound(d: dict, little: bool) -> bytes:
    out = b""
    for k, v in d.items():
        t, val = _typed(v)
        out += bytes([t]) + _s(k, little)
        if t == T_COMPOUND:
            out += _compound(val, little)
        else:
            out += _payload(t, val, little)
    return out + b"\x00"


def dump(d: dict, little: bool = False, gz: bool = True, root_name: str = "") -> bytes:
    body = bytes([T_COMPOUND]) + _s(root_name, little) + _compound(d, little)
    return gzip.compress(body) if gz else body


def write(path: str, d: dict, little: bool = False, gz: bool = True) -> str:
    with open(path, "wb") as f:
        f.write(dump(d, little=little, gz=gz))
    return path
