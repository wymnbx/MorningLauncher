"""PaperConnect 房主侧：开一个房间，把状态写到 json（给 _test_pc.py 用）。"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core import paperconnect as P  # noqa: E402

ROOM = sys.argv[1]
OUT = sys.argv[2]
MC = sys.argv[3]
SECS = float(sys.argv[4]) if len(sys.argv) > 4 else 90

ok, msg = P.host(MC, ROOM, player="房主测试")
print("host()", ok, msg, flush=True)
t0 = time.time()
while time.time() - t0 < SECS:
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(P.status(), f, ensure_ascii=False)
    time.sleep(0.5)
P.stop()
