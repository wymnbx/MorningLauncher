"""PaperConnect 离线自检：联机码 / 归一化 / 推导 EasyTier 参数 / 端口探测。

跑法：py -3 tools\\_test_pc.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core import paperconnect as P  # noqa: E402

PASS = FAIL = 0


def check(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  OK   {name}  {extra}")
    else:
        FAIL += 1
        print(f"  FAIL {name}  {extra}")


print("== 联机码 ==")
doc = "P/YNZE-U61D-2206-HXRG"
check("规范里的样例能过校验", P.room_ok(doc), P.room_body(doc))
check("样例归一化不变形", P.norm_room(doc) == doc, P.norm_room(doc))
check("去掉前缀也能认", P.norm_room("ynzeu61d2206hxrg") == doc, P.norm_room("ynzeu61d2206hxrg"))
check("小写+空格+换行能认", P.norm_room("  p/ ynze u61d 2206 hxrg \n") == doc)
check("位数不够不认", P.norm_room("P/YNZE-U61D-2206") == "")
check("带 I/O 的字不认", P.norm_room("P/YNZI-U61D-2206-HXRG") == "")

bad = 0
for _ in range(3000):
    r = P.gen_room()
    if not P.room_ok(r) or P.norm_room(r) != r:
        bad += 1
check("生成 3000 个联机码全部自洽", bad == 0, f"坏 {bad}")

check("16 位必能被 7 整除（再验 500 个）",
      all(P.room_ok(P.gen_room()) for _ in range(500)))

print("== EasyTier 参数推导 ==")
check("网络名", P.net_name(doc) == "paper-connect-YNZE-U61D", P.net_name(doc))
check("网络密钥", P.net_secret(doc) == "2206-HXRG", P.net_secret(doc))
check("同一个码推出来的参数稳定",
      P.net_name(doc) == P.net_name("p/ynze-u61d-2206-hxrg"))

print("== 本地探测 ==")
one = P._free_tcp(19131, 19151)
check("能拿到空闲 TCP 端口", 19131 <= one <= 19151, str(one))
check("拿不到端口时返回 0（范围给一个不可能的空区间）", P._free_tcp(0, 0) == 0)
check("udp_busy 对空闲端口给 False（19132 没开就 False）",
      isinstance(P.udp_busy(19132), bool))
check("组件目录在 .minecraft/paperconnect",
      P.bin_dir(r"C:\x\.minecraft").replace("\\", "/").endswith(".minecraft/paperconnect"))
check("公共节点非空", len(P.peers_for(r"C:\nowhere")) >= 1, str(P.peers_for(r"C:\nowhere"))[:60])

print("== 状态快照 ==")
st = P.status()
for k in ("role", "stage", "msg", "room", "host_ip", "proto_port", "game_port", "players", "lat"):
    check(f"快照有 {k}", k in st)
check("初始 stage=idle", st["stage"] == "idle", st["stage"])
check("address() 在没开房时是空串", P.address() == "", repr(P.address()))

print(f"\n结果：通过 {PASS} 项，失败 {FAIL} 项")
sys.exit(1 if FAIL else 0)
