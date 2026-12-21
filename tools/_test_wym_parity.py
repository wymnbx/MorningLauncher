"""对拍：core/wym.py 生成的指令必须与 WYM 原页面逐字一致。"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core import wym

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
with open(os.path.join(BASE, "tools", "_wym_parity.json"), encoding="utf-8") as f:
    ref = json.load(f)

fail = 0
checked = 0

for c in ref["cases"]:
    cmd = wym.find_cmd(c["ver"], c["id"])
    got = wym.build(cmd, c["V"], c["ADV"], c["ver"])
    if got != c["expect"]:
        fail += 1
        if fail <= 12:
            print("[CMD] %s/%s %s\n  期望 %r\n  实际 %r" % (c["ver"], c["id"], c.get("note", ""), c["expect"], got))
    ens = c.get("ens") or []
    got_extra = wym.extra_cmds(cmd, c["V"], c["ADV"], c["ver"], ens)
    if got_extra != (c.get("expectExtra") or []):
        fail += 1
        if fail <= 12:
            print("[EXTRA] %s/%s %r != %r" % (c["ver"], c["id"], got_extra, c.get("expectExtra")))
    checked += 1

for c in ref["nbt"]:
    if "dk" in c:
        d = None
        for tab in ("item", "entity", "block"):
            for x in wym.nbt_list(c["ver"], tab):
                if x["k"] == c["dk"] and x["t"] == c["t"]:
                    d = x
                    break
        if d is None:
            continue
        e = {"v": c["v"], "ench": "sharpness", "lvl": "3",
             "attrs": [{"t": "minecraft:attack_damage", "a": "10", "o": "add_value", "s": "mainhand"}]}
        got = wym.nbt_value(d, e)
        if got != c["expect"]:
            fail += 1
            if fail <= 12:
                print("[NBT-VAL] %s %s v=%r\n  期望 %r\n  实际 %r" % (c["ver"], c["dk"], c["v"], c["expect"], got))
    else:
        got = wym.nbt_build(c["state"], c["ver"], c["mode"], c["item"])[0]
        if got != c["expect"]:
            fail += 1
            if fail <= 12:
                print("[NBT-BUILD] %s %s\n  期望 %r\n  实际 %r" % (c["ver"], c["mode"], c["expect"], got))
    checked += 1

print("对拍 %d 项，FAIL=%d" % (checked, fail))
sys.exit(1 if fail else 0)
