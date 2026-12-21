"""加载器安装模块的离线单测（网络接口全部打桩）。

运行：
    python tests/test_loaders.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  OK   {name} {detail}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {detail}")


def main():
    from core import loaders

    print("版本号排序")
    check("按数字比而不是按字符串", loaders._vkey("1.21.10") > loaders._vkey("1.21.9"),
          loaders._vkey("1.21.10"))
    check("带横线也能比", loaders._vkey("47.4.29") > loaders._vkey("47.2.0"))

    print("Fabric")
    stash = loaders.get_json

    def fake_json(url, timeout=25.0):
        if url.endswith("/versions/loader/1.20.1/0.16.9/profile/json"):
            return {"id": "fabric-loader-0.16.9-1.20.1", "libraries": [], "mainClass": "x"}
        if url.endswith("/versions/loader/1.20.1"):
            return [{"loader": {"version": "0.16.10", "stable": False}},
                    {"loader": {"version": "0.16.9", "stable": True}}]
        raise AssertionError(url)

    loaders.get_json = fake_json
    items = loaders.fabric_loaders("1.20.1")
    check("稳定版排在前面", items[0]["version"] == "0.16.9", items)
    mc = os.path.join(tempfile.mkdtemp(), "mc")
    os.makedirs(mc, exist_ok=True)
    info = loaders.install_fabric(mc, "1.20.1", "0.16.9")
    jp = os.path.join(mc, "versions", info["id"], info["id"] + ".json")
    check("写入版本 json", os.path.isfile(jp), jp)
    check("版本 id 用 profile 里的", info["id"] == "fabric-loader-0.16.9-1.20.1", info["id"])

    print("Forge / NeoForge / OptiFine 清单")

    def fake_lists(url, timeout=25.0):
        if "forge/minecraft" in url:
            return [{"version": "47.2.0"}, {"version": "47.4.29"}]
        if "neoforge/list" in url:
            return [{"version": "21.1.268",
                     "installerPath": "/maven/net/neoforged/neoforge/21.1.268/neoforge-21.1.268-installer.jar"}]
        if "/optifine/1.20.1" in url:
            return [{"type": "HD_U", "patch": "pre6",
                     "filename": "preview_OptiFine_1.20.1_HD_U_I6_pre6.jar"},
                    {"type": "HD_U", "patch": "I6", "filename": "OptiFine_1.20.1_HD_U_I6.jar"}]
        raise AssertionError(url)

    loaders.get_json = fake_lists
    fv = loaders.forge_versions("1.20.1")
    check("Forge 新版本在前", fv[0]["version"] == "47.4.29", fv[0]["version"])
    check("Forge 安装器地址拼对",
          fv[0]["installer"].endswith("/forge-1.20.1-47.4.29-installer.jar"), fv[0]["installer"])
    nv = loaders.neoforge_versions("1.21.1")
    check("NeoForge 走镜像", nv[0]["installer"].startswith("https://bmclapi"), nv[0]["installer"])
    ov = loaders.optifine_versions("1.20.1")
    check("OptiFine 正式版在前、预览版在后",
          (not ov[0]["preview"]) and ov[1]["preview"], [r["patch"] for r in ov])
    check("OptiFine 下载地址用 type/patch",
          ov[0]["url"].endswith("/optifine/1.20.1/HD_U/I6"), ov[0]["url"])

    loaders.get_json = stash

    print("安装器前置条件")
    loaders._ensure_launcher_profiles(mc)
    check("补出 launcher_profiles.json",
          os.path.isfile(os.path.join(mc, "launcher_profiles.json")))
    try:
        loaders.run_installer("", "nothing.jar", mc)
        check("缺 Java 应该报错", False)
    except loaders.LoaderError as exc:
        check("缺 Java 报中文错误", "Java" in str(exc), str(exc))
    try:
        loaders.run_installer(sys.executable, "nothing.jar", mc)
        check("缺安装器应该报错", False)
    except loaders.LoaderError as exc:
        check("缺安装器报错", "安装器" in str(exc), str(exc))

    print("版本目录查找")
    vdir = os.path.join(mc, "versions", "1.20.1-forge-47.4.29")
    os.makedirs(vdir, exist_ok=True)
    with open(os.path.join(vdir, "1.20.1-forge-47.4.29.json"), "w", encoding="utf-8") as f:
        json.dump({"id": "1.20.1-forge-47.4.29"}, f)
    check("按关键字找到 forge 目录",
          loaders.find_version_dir(mc, "forge").endswith("1.20.1-forge-47.4.29"),
          loaders.find_version_dir(mc, "forge"))
    check("找不到时返回空", loaders.find_version_dir(mc, "neoforge") == "")

    print(f"\n{PASS}/{PASS + FAIL} 项通过")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
