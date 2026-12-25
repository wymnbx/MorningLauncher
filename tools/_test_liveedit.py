# -*- coding: utf-8 -*-
"""自检 core/liveedit.py：用一个假的 socket 服务器冒充游戏里的模组。"""
import socket
import sys
import threading
import time

sys.path.insert(0, r"H:\mc\MCBEJA\MorningLauncher")
from core import liveedit  # noqa: E402

got = []
ready = threading.Event()


def fake_server():
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", liveedit.PORT))
    srv.listen(4)
    ready.set()
    while True:
        conn, _ = srv.accept()
        f = conn.makefile("rwb")
        pending = 0
        while True:
            raw = f.readline()
            if not raw:
                break
            line = raw.decode().strip()
            if not line:
                continue
            got.append(line)
            if line == "PING":
                f.write(b"PONG ml_liveedit 1.0\n")
            elif line.startswith("BATCH "):
                pending = int(line.split()[1])
                # 跟真模组一致：先不回话，等这一批 SET 收齐了才回 DONE
            elif line.startswith("SET "):
                pending -= 1
                if pending <= 0:
                    f.write(b"DONE\n")
            f.flush()
        conn.close()


def main():
    ok = 0
    fail = 0

    def check(name, cond, extra=""):
        nonlocal ok, fail
        if cond:
            ok += 1
            print(f"  ok  {name}")
        else:
            fail += 1
            print(f"  FAIL {name} {extra}")

    # 端口没开时要安静地返回空串，不能抛异常
    check("没开端口时 ping 返回空", liveedit.ping(timeout=0.3) == "")

    threading.Thread(target=fake_server, daemon=True).start()
    ready.wait(2.0)
    time.sleep(0.1)

    check("ping 拿到版本", liveedit.ping() == "PONG ml_liveedit 1.0")

    changes = {(0, -60, 0): "bedrock", (1, -60, 0): "minecraft:stone", (2, 65, 3): "redstone_wire"}
    n = liveedit.push(changes)
    check("push 返回格数", n == 3, n)
    check("发了 BATCH", any(g.startswith("BATCH 3") for g in got), got)
    check("方块名补了 minecraft 前缀",
          "SET 0 -60 0 minecraft:bedrock" in got, got)
    check("已有前缀不重复加", "SET 1 -60 0 minecraft:stone" in got, got)
    check("按 y 从低到高发", [g for g in got if g.startswith("SET")][0].split()[2] == "-60")

    check("空的改动直接返回 0", liveedit.push({}) == 0)

    print(f"\n{ok} 项通过 / {fail} 项失败")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
