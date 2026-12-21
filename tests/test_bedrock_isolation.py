"""版本隔离（参考 BedrockBoot）的回归：隔离 ↔ 共享 来回切、播种旧存档、通道命名。

运行：python tests/test_bedrock_isolation.py
全程在临时目录里做，APPDATA 临时指到一个 tmp 目录，不碰真实环境。
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from core import bedrock  # noqa: E402

PASS = 0
FAIL = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  OK   {name} {detail}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {detail}")


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="ml-iso-")
    old_appdata = os.environ.get("APPDATA")
    old_running = bedrock._game_running
    bedrock._game_running = lambda: False  # 别让真在跑的游戏影响测试
    root = os.path.join(tmp, "mcroot")
    inst = os.path.join(root, "bedrock_versions", "1.26.7003.0")
    os.makedirs(inst)
    with open(os.path.join(inst, "MicrosoftGame.Config"), "w", encoding="utf-8") as f:
        f.write('<Identity Name="Microsoft.MinecraftUWP" />\n')
    with open(os.path.join(inst, "Minecraft.Windows.exe"), "wb") as f:
        f.write(b"MZ")

    appdata = os.path.join(tmp, "Roaming")
    os.makedirs(appdata)
    os.environ["APPDATA"] = appdata

    try:
        check("正式版目录名", bedrock.data_names(inst) ==
              ["Minecraft Bedrock.default", "Minecraft Bedrock"])
        check("实例根识别", bedrock.instance_root(inst) == root,
              bedrock.instance_root(inst))
        check("隔离目录路径", bedrock.isolation_dir(inst) ==
              os.path.join(inst, "config", "BedrockBoot2", "isolation"))

        # 先摆成共享：两个名字都指向 bedrock_data\Roaming\<name>，其中放一个"旧世界"
        shared = os.path.join(bedrock.data_store_root(root), "Roaming", "Minecraft Bedrock.default")
        os.makedirs(os.path.join(shared, "Users", "Shared", "games", "com.mojang", "minecraftWorlds", "w1"))
        with open(os.path.join(shared, "Users", "Shared", "games", "com.mojang",
                               "minecraftWorlds", "w1", "levelname.txt"), "w", encoding="utf-8") as f:
            f.write("旧世界")
        link = os.path.join(appdata, "Minecraft Bedrock.default")
        ok, msg = bedrock.make_junction(link, shared)
        check("搭好共享联接", ok, msg)
        plain = os.path.join(appdata, "Minecraft Bedrock")
        os.makedirs(plain)
        with open(os.path.join(plain, "bootstrap_settings.json"), "w", encoding="utf-8") as f:
            f.write("{}")

        # 开隔离：两处都指到 isolation，且旧存档被复制过去
        ok, msg = bedrock.prepare_data(inst, True)
        check("开启隔离", ok, msg)
        iso = bedrock.isolation_dir(inst)
        check("默认目录指向隔离", bedrock.link_target(link) == iso, bedrock.link_target(link))
        check("另一写法也指向隔离",
              bedrock.link_target(plain) == iso, bedrock.link_target(plain))
        check("旧世界复制进隔离目录", os.path.isfile(os.path.join(
            iso, "Users", "Shared", "games", "com.mojang", "minecraftWorlds", "w1", "levelname.txt")))
        check("重复开启不报错", bedrock.prepare_data(inst, True)[0])

        # 再开隔离：状态查询应显示 isolation=True
        st = bedrock.isolation_state(inst)
        check("状态：隔离中", all(i["isolation"] for i in st["items"] if i["target"]), str(st))

        # 关隔离：指回共享目录，隔离目录内容不删
        ok, msg = bedrock.prepare_data(inst, False)
        check("关闭隔离", ok, msg)
        check("默认目录指回共享", bedrock.link_target(link) == shared, bedrock.link_target(link))
        check("隔离目录数据保留", os.path.isdir(os.path.join(iso, "Users")))

        # 预览版目录名
        inst2 = os.path.join(root, "bedrock_versions", "1.26.7026.0")
        os.makedirs(inst2)
        with open(os.path.join(inst2, "MicrosoftGame.Config"), "w", encoding="utf-8") as f:
            f.write('<Identity Name="Microsoft.MinecraftWindowsBeta" />\n')
        check("预览版目录名", bedrock.data_names(inst2) ==
              ["Minecraft Bedrock Preview.default", "Minecraft Bedrock Preview"])
    finally:
        if old_appdata is None:
            os.environ.pop("APPDATA", None)
        else:
            os.environ["APPDATA"] = old_appdata
        bedrock._game_running = old_running
        # 先拆联接再删临时目录，别让 rmtree 顺着联接把真数据删了
        for name in ("Minecraft Bedrock.default", "Minecraft Bedrock"):
            p = os.path.join(appdata, name)
            if bedrock.is_external(p):
                bedrock.remove_junction(p)
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n{PASS}/{PASS + FAIL} 项通过")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
