"""基岩存档写入的回归测试：在真实世界的副本上读 → 改 → 读 → 校验 WAL 记录。

不改动真存档，跑完删副本。
    & $py tools\\test_bed_write.py
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core import bdb, inv  # noqa: E402
from core.nbt import TAG_COMPOUND  # noqa: E402

inv._bed_running = lambda: False      # 副本上跑，绕过「游戏开着」的拦截

SRC = os.path.join(os.environ["APPDATA"], "Minecraft Bedrock", "Users", "Shared",
                   "games", "com.mojang", "minecraftWorlds", "我的世界")


def crc_bad(path: str) -> int:
    """这个 WAL 文件里有几条记录的 crc 对不上（游戏会因此丢弃整份日志）。"""
    data = open(path, "rb").read()
    pos = bad = 0
    while pos + 7 <= len(data):
        crc, length, kind = __import__("struct").unpack("<IHB", data[pos:pos + 7])
        if length == 0 and kind == 0:
            pos = ((pos - 1) // 32768 + 1) * 32768
            continue
        body = data[pos + 7:pos + 7 + length]
        if len(body) != length:
            break
        if bdb.record_crc(kind, body) != crc:
            bad += 1
        pos += 7 + length
    return bad


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="mlbed")
    dst = os.path.join(tmp, "w")
    fails = []
    try:
        shutil.copytree(SRC, dst)
        db = os.path.join(dst, "db")
        before = inv.read(dst, "bedrock")
        if not before.get("available"):
            print("跳过：这个存档还没有玩家数据（先进游戏一次）")
            return 0
        first = next((it for it in before["inventory"] if it), None)
        print("改之前第 0 格:", first and (first.get("id"), first.get("count")))

        res = inv.set_item(dst, 0, "minecraft:diamond_sword", 1,
                           [{"id": "sharpness", "lvl": 5}], "回归测试剑")
        after = inv.read(dst, "bedrock")
        got = next((it for it in after["inventory"] if it and it.get("slot") == 0), None)
        if not got or got.get("id") != "minecraft:diamond_sword":
            fails.append(f"写进去没读到：{got}")
        if not str(res.get("log", "")).endswith(".log"):
            fails.append(f"没生成新 log：{res}")
        if not os.path.isfile(os.path.join(db, res.get("log", "x"))):
            fails.append(f"log 文件不存在：{res.get('log')}")
        bad = crc_bad(os.path.join(db, res["log"]))
        if bad:
            fails.append(f"{res['log']} 有 {bad} 条 crc 错，游戏会丢掉整份日志")

        # 附魔 id 必须按基岩的编号表写（锋利 = 9，不是 Java 的 16）
        player, _db = inv._bed_player(dst)
        raw_id = None
        for one in inv._list_items(player.value.get("Inventory")):
            if one.type != TAG_COMPOUND:
                continue
            slot_tag = one.value.get("Slot")
            if slot_tag is None or slot_tag.as_int(-1) != 0:
                continue
            tag = one.value.get("tag")
            if tag is None or tag.type != TAG_COMPOUND:
                continue
            for e in inv._list_items(tag.value.get("ench")):
                if e.type == TAG_COMPOUND and e.value.get("id"):
                    raw_id = e.value.get("id").as_int(-1)
        if raw_id != inv.BED_ENCH_IDS["sharpness"]:
            fails.append(f"锋利写成了 id={raw_id}（基岩应为 9，Java 才是 16）")
        print("写的附魔 id:", raw_id, "（基岩锋利 =", inv.BED_ENCH_IDS["sharpness"], "）")
        seq_ok = bdb._next_seq(db) > 0
        if not seq_ok:
            fails.append("seq 算不出来")
        print("新 WAL:", res.get("log"), "crc 错记录:", bad, "备份:", os.path.basename(res.get("backup", "")))
        if fails:
            for one in fails:
                print("FAIL", one)
            return 1
        print("通过：写入 / 回读 / crc 都对")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
