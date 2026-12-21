"""自检：地图编辑器的「存档来源」枚举（多游戏实例 / 公共目录 / 基岩实例）。

跑法：py -3 tools\\_test_mapsource.py
全部在临时目录里造假目录结构，不碰真实 .minecraft。
"""
import os
import shutil
import sys
import tempfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from core import mapsource as MS      # noqa: E402

FAIL = []
OKS = []


def ck(name, ok, info=""):
    ok = bool(ok)
    print(("  OK   " if ok else "  FAIL ") + name + (("  " + str(info)) if info else ""))
    (OKS if ok else FAIL).append(name)


class FakeCfg:
    """instances 只用到 cfg.get，给个最小实现。"""

    def __init__(self, data=None):
        self.data = dict(data or {})

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value, save=True):
        self.data[key] = value


def touch_dir(path):
    os.makedirs(path, exist_ok=True)
    return path


def main():
    tmp = tempfile.mkdtemp(prefix="ml_mapsrc_")
    try:
        mc = os.path.join(tmp, ".minecraft")
        # 版本目录
        touch_dir(os.path.join(mc, "versions", "1.20.1"))
        touch_dir(os.path.join(mc, "versions", "1.21.4"))
        # 公共 saves + 两个世界；隔离实例自己的 saves + 一个世界
        for name in ("公共世界A", "公共世界B"):
            touch_dir(os.path.join(mc, "saves", name))
            open(os.path.join(mc, "saves", name, "level.dat"), "wb").close()
        inst_saves = os.path.join(mc, "versions", "1.20.1", "saves")
        touch_dir(os.path.join(inst_saves, "隔离世界"))
        open(os.path.join(inst_saves, "隔离世界", "level.dat"), "wb").close()
        cfg = FakeCfg({"version_settings": {
            "1.20.1": {"isolated": True},
            "1.21.4": {"isolated": False},
        }})
        versions = [{"id": "1.20.1"}, {"id": "1.21.4"}]

        print("[Java 来源]")
        srcs = MS.java_sources(mc, cfg, versions)
        keys = [s["key"] for s in srcs]
        ck("公共目录永远排第一", keys and keys[0] == "java:shared", keys)
        ck("公共 + 1 个隔离实例 = 2 条", len(srcs) == 2, len(srcs))
        shared = MS.find_source(srcs, "java:shared")
        ck("公共目录指到 .minecraft/saves",
           os.path.normcase(shared["saves"]) == os.path.normcase(os.path.join(mc, "saves")),
           shared["saves"])
        ck("公共目录 2 个世界", shared["count"] == 2, shared["count"])
        ck("没隔离的 1.21.4 归到公共目录", shared["shared_vids"] == ["1.21.4"], shared["shared_vids"])
        inst = MS.find_source(srcs, "java:1.20.1")
        ck("隔离实例单独一条", inst is not None and inst["isolated"] is True)
        ck("隔离实例的 saves 在实例目录里",
           os.path.normcase(inst["saves"]) == os.path.normcase(inst_saves), inst["saves"])
        ck("隔离实例 1 个世界", inst["count"] == 1, inst["count"])
        ck("隔离实例标签带「版本隔离」", "版本隔离" in inst["label"], inst["label"])

        worlds = MS.worlds_of(inst, with_size=False)
        ck("能扫出隔离实例里的世界", len(worlds) == 1 and worlds[0]["name"] == "隔离世界",
           [w.get("name") for w in worlds])

        print("[基岩来源]")
        inst_dir = os.path.join(tmp, "bedrock_versions", "1.21.114")
        worlds_dir = os.path.join(inst_dir, "games", "com.mojang", "minecraftWorlds")
        for name in ("我的项目", "基岩世界2"):
            touch_dir(os.path.join(worlds_dir, name))
        bs = MS.bedrock_sources([{"path": inst_dir, "version": "1.21.114"}], mc_dir=mc)
        ck("基岩实例被识别", any(s["key"].startswith("bed:") for s in bs), [s["key"] for s in bs])
        hit = [s for s in bs if s["saves"] and os.path.normcase(s["saves"]) == os.path.normcase(worlds_dir)]
        ck("基岩关注到 minecraftWorlds", bool(hit), [s["saves"] for s in bs])
        ck("基岩世界数 2", hit and hit[0]["count"] == 2, hit[0]["count"] if hit else "-")
        ck("基岩来源全部标 platform=bedrock", all(s["platform"] == "bedrock" for s in bs))

        # 启动器托管目录（.minecraft/bedrock_data/.../minecraftWorlds）
        deep = os.path.join(mc, "bedrock_data", "Roaming", "Minecraft Bedrock.default",
                            "Users", "Shared", "games", "com.mojang", "minecraftWorlds")
        touch_dir(os.path.join(deep, "托管的档"))
        bs2 = MS.bedrock_sources([], mc_dir=mc)
        ck("能浅扫到启动器托管的基岩世界",
           any(os.path.normcase(s["saves"]) == os.path.normcase(deep) for s in bs2),
           [s["saves"] for s in bs2])

        print("[汇总 / 容错]")
        allsrc = MS.all_sources(mc, cfg, versions, [{"path": inst_dir, "version": "1.21.114"}])
        ck("汇总里 Java + 基岩都有",
           any(s["platform"] == "java" for s in allsrc) and any(s["platform"] == "bedrock" for s in allsrc),
           len(allsrc))
        ck("每条都有 count", all("count" in s for s in allsrc))
        ck("空目录不炸", MS.java_sources("", None, []) == [{
            "key": "java:shared", "platform": "java", "vid": "",
            "label": "公共存档目录（.minecraft/saves，不隔离）", "short": "公共目录",
            "saves": "", "root": "", "isolated": False, "exists": False,
            "shared_vids": [], "note": "没开版本隔离的版本共用这一份",
        }] or MS.java_sources("", None, [])[0]["saves"] == "")
        ck("find_source 找不到返回 None", MS.find_source(allsrc, "不存在的键") is None)
        ck("worlds_of 空来源返回空", MS.worlds_of({}) == [])

        print("[维度]")
        jworld = os.path.join(mc, "saves", "公共世界A")
        touch_dir(os.path.join(jworld, "region"))
        open(os.path.join(jworld, "region", "r.0.0.mca"), "wb").close()
        dims = MS.dims_for(jworld, "java")
        ck("Java 主世界可用", dims[0]["key"] == "overworld" and dims[0]["available"] is True, dims)
        ck("Java 没有下界/末地时标 False",
           dims[1]["available"] is False and dims[2]["available"] is False, dims)
        touch_dir(os.path.join(jworld, "DIM-1", "region"))
        open(os.path.join(jworld, "DIM-1", "region", "r.0.0.mca"), "wb").close()
        dims = MS.dims_for(jworld, "java")
        ck("造了下界之后标 True", dims[1]["available"] is True, dims)
        bd = MS.dims_for(jworld, "bedrock")
        ck("基岩维度 available 未知（None）", all(d["available"] is None for d in bd), bd)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    print(f"通过 {len(OKS)} / {len(OKS) + len(FAIL)}")
    if FAIL:
        print("失败：" + "、".join(FAIL))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
