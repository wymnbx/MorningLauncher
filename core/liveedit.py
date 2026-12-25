# -*- coding: utf-8 -*-
r"""Java 版实时编辑：连游戏里那个模组开的本地端口，把方块改动直接推进去。

模组（F:\MOD\JavaLiveEdit）一进世界就在 127.0.0.1:25588 上等，收到 SET 就改内存里的世界，
所以不用退出世界、不用等自动保存、也不用重载区块 —— 画完立刻能看见。
"""
from __future__ import annotations

import socket

HOST = "127.0.0.1"
PORT = 25588


class LiveEditError(Exception):
    """连上了但对面不配合（或者游戏里报错）。"""


def _name(block) -> str:
    b = str(block or "minecraft:air").strip()
    if b.startswith("minecraft:"):
        return b
    return "minecraft:" + b


def ping(timeout: float = 0.8) -> str:
    """端口开着就返回模组版本串，没开返回空串。"""
    try:
        with socket.create_connection((HOST, PORT), timeout=timeout) as s:
            s.settimeout(timeout)
            s.sendall(b"PING\n")
            data = s.recv(128)
            return data.decode("utf-8", "replace").strip()
    except OSError:
        return ""


def push(changes, timeout: float = 15.0, chunk: int = 2000) -> int:
    """changes: {(x, y, z): block} → 推给游戏，返回真正发出去的格数。"""
    items = sorted(changes.items(), key=lambda kv: (kv[0][1], kv[0][0], kv[0][2]))
    if not items:
        return 0
    sent = 0
    with socket.create_connection((HOST, PORT), timeout=timeout) as s:
        s.settimeout(timeout)
        f = s.makefile("rwb")
        for i in range(0, len(items), chunk):
            part = items[i:i + chunk]
            buf = [f"BATCH {len(part)}"]
            for (x, y, z), block in part:
                buf.append(f"SET {int(x)} {int(y)} {int(z)} {_name(block)}")
            f.write(("\n".join(buf) + "\n").encode("utf-8"))
            f.flush()
            line = f.readline().decode("utf-8", "replace").strip()
            if not line.startswith("DONE"):
                raise LiveEditError(line or "游戏那边没回执")
            sent += len(part)
    return sent
