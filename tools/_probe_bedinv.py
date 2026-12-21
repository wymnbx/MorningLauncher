import os
import shutil
import sys
import tempfile

sys.path.insert(0, r"H:\mc\MCBEJA\MorningLauncher")

from core import inv

SRC = (r"H:\mc\MCBEJA\MorningLauncher\.minecraft\bedrock_versions\1.26.7003.0"
       r"\config\BedrockBoot2\isolation\Users\9647337429840522698\games\com.mojang"
       r"\minecraftWorlds\kbiUmT8SvcU=")

tmp = tempfile.mkdtemp(prefix="bdb_test_")
world = os.path.join(tmp, "w")
os.makedirs(world)
shutil.copytree(os.path.join(SRC, "db"), os.path.join(world, "db"))
for name in ("level.dat", "levelname.txt", "world_icon.jpeg"):
    src = os.path.join(SRC, name)
    if os.path.isfile(src):
        shutil.copy2(src, os.path.join(world, name))

print("1) 读：", [(i["slot"], i["id"], i["count"]) for i in inv.read(world, "bedrock")["inventory"]])

out = inv.set_item(world, 0, "minecraft:diamond_sword", 1,
                   [{"id": "sharpness", "lvl": 5}], "测试剑")
print("2) 写回：", out)

d = inv.read(world, "bedrock")
print("3) 再读：", [(i["slot"], i["id"], i["count"], i["custom"],
                   [(e["id"], e["lvl"]) for e in i["enchants"]]) for i in d["inventory"]])

inv.set_item(world, 0, "", 0, [], "")
print("4) 清空后：", [(i["slot"], i["id"], i["count"]) for i in inv.read(world, "bedrock")["inventory"]])

print("5) 原始 NBT 前 6 行：")
print("\n".join(inv.dump_text(world, limit=40).splitlines()[:6]))
shutil.rmtree(tmp, ignore_errors=True)
print("临时存档已删：", tmp)
