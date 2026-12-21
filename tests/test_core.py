"""核心逻辑冒烟测试：构造一个假的 .minecraft，验证命令构建结果。

用途：不启动游戏的前提下确认 版本解析 / 继承合并 / 类路径 / 参数替换 / 离线 UUID 是否正确。
运行：python tests/test_core.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import accounts, launcher_java, meta  # noqa: E402

OK = "\033[92mOK\033[0m"
FAIL = "\033[91mFAIL\033[0m"
results: list[tuple[bool, str]] = []


def check(cond: bool, label: str) -> None:
    results.append((bool(cond), label))


def make_file(path: str, content: str = "") -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def build_fake(root: str) -> str:
    mc = os.path.join(root, ".minecraft")
    ver = os.path.join(mc, "versions", "1.20.4")
    libs = os.path.join(mc, "libraries")

    vanilla = {
        "id": "1.20.4",
        "type": "release",
        "mainClass": "net.minecraft.client.main.Main",
        "assets": "12",
        "assetIndex": {"id": "12", "sha1": "x", "size": 10,
                       "url": "https://piston-meta.mojang.com/v1/packages/x/12.json"},
        "javaVersion": {"component": "java-runtime-epsilon", "majorVersion": 17},
        "libraries": [
            {"name": "org.lwjgl:lwjgl:3.3.2",
             "downloads": {"artifact": {"path": "org/lwjgl/lwjgl/3.3.2/lwjgl-3.3.2.jar",
                                        "url": "https://libraries.minecraft.net/org/lwjgl/lwjgl/3.3.2/lwjgl-3.3.2.jar"}}},
            {"name": "org.lwjgl:lwjgl:3.3.2:natives-linux",
             "downloads": {"artifact": {"path": "org/lwjgl/lwjgl/3.3.2/lwjgl-3.3.2-natives-linux.jar",
                                        "url": "https://libraries.minecraft.net/x.jar"}}},
            {"name": "com.mojang:logging:1.1.1",
             "downloads": {"artifact": {"path": "com/mojang/logging/1.1.1/logging-1.1.1.jar",
                                        "url": "https://libraries.minecraft.net/y.jar"}}},
            {"name": "old.natives:glfw:1.0",
             "natives": {"linux": "natives-linux", "windows": "natives-windows"},
             "downloads": {
                 "artifact": {"path": "old/natives/glfw/1.0/glfw-1.0.jar", "url": "https://libraries.minecraft.net/z.jar"},
                 "classifiers": {"natives-linux": {"path": "old/natives/glfw/1.0/glfw-1.0-natives-linux.jar",
                                                   "url": "https://libraries.minecraft.net/n.jar"}}}},
        ],
        "arguments": {
            "game": [
                "--username", "${auth_player_name}", "--version", "${version_name}",
                "--gameDir", "${game_directory}", "--assetsDir", "${assets_root}",
                "--assetIndex", "${assets_index_name}", "--uuid", "${auth_uuid}",
                "--accessToken", "${auth_access_token}", "--clientId", "${clientid}",
                "--xuid", "${auth_xuid}", "--userType", "${user_type}",
                "--versionType", "${version_type}",
                {"rules": [{"action": "allow", "features": {"is_demo_user": True}}], "value": ["--demo"]},
                {"rules": [{"action": "allow", "features": {"has_custom_resolution": True}}],
                 "value": ["--width", "${resolution_width}", "--height", "${resolution_height}"]},
            ],
            "jvm": [
                {"rules": [{"action": "allow", "os": {"name": "osx"}}], "value": ["-XstartOnFirstThread"]},
                {"rules": [{"action": "allow", "os": {"name": "windows"}}], "value": ["-XX:HeapDumpPath=MojangTricksIntelDriversForPerformance_javaw.exe_minecraft.exe.heapdump"]},
                "-Djava.library.path=${natives_directory}",
                "-Dminecraft.launcher.brand=${launcher_name}",
                "-cp", "${classpath}",
            ],
        },
        "downloads": {"client": {"sha1": "abc", "size": 123,
                                  "url": "https://piston-meta.mojang.com/v1/objects/abc/client.jar"}},
        "logging": {"client": {"argument": "-Dlog4j.configurationFile=${path}",
                               "file": {"id": "client-1.12.xml", "sha1": "d", "size": 10,
                                        "url": "https://piston-meta.mojang.com/log.xml"}}},
    }
    make_file(os.path.join(ver, "1.20.4.json"), json.dumps(vanilla))
    make_file(os.path.join(ver, "1.20.4.jar"), "jar")
    for rel in ("org/lwjgl/lwjgl/3.3.2/lwjgl-3.3.2.jar",
                "org/lwjgl/lwjgl/3.3.2/lwjgl-3.3.2-natives-linux.jar",
                "com/mojang/logging/1.1.1/logging-1.1.1.jar",
                "old/natives/glfw/1.0/glfw-1.0.jar"):
        make_file(os.path.join(libs, *rel.split("/")))
    # natives 压缩包
    nat = os.path.join(libs, "old", "natives", "glfw", "1.0", "glfw-1.0-natives-linux.jar")
    with zipfile.ZipFile(nat, "w") as zf:
        zf.writestr("META-INF/MANIFEST.MF", "x")
        zf.writestr("libglfw.so", "so-bytes")

    # 资源索引 + 日志配置
    make_file(os.path.join(mc, "assets", "indexes", "12.json"), json.dumps({"objects": {}}))
    make_file(os.path.join(mc, "assets", "log_configs", "client-1.12.xml"), "<log4j/>")

    # 一个 Fabric 风格继承版本
    fabric = {
        "id": "fabric-loader-0.15.0",
        "inheritsFrom": "1.20.4",
        "mainClass": "net.fabricmc.loader.impl.launch.knot.KnotClient",
        "libraries": [
            {"name": "net.fabricmc:fabric-loader:0.15.0",
             "downloads": {"artifact": {"path": "net/fabricmc/fabric-loader/0.15.0/fabric-loader-0.15.0.jar",
                                        "url": "https://maven.fabricmc.net/x.jar"}}},
        ],
        "arguments": {"game": [], "jvm": ["-DFabricMcEmu=net.minecraft.client.main.Main "]},
        "downloads": {},
    }
    fdir = os.path.join(mc, "versions", "fabric-loader-0.15.0")
    make_file(os.path.join(fdir, "fabric-loader-0.15.0.json"), json.dumps(fabric))
    make_file(os.path.join(libs, "net", "fabricmc", "fabric-loader", "0.15.0", "fabric-loader-0.15.0.jar"))
    return mc


def main() -> None:
    tmp = tempfile.mkdtemp(prefix="mcl_test_")
    try:
        mc = build_fake(tmp)
        settings = {"memory_mb": 4096, "window_width": 1280, "window_height": 720,
                    "fullscreen": False, "extra_jvm_args": "", "extra_game_args": ""}
        acct = accounts.resolve_account(accounts.make_offline("Steve"))

        # 1) 离线 UUID
        check(acct["uuid"] == "5627dd97-efc7-3b1d-8e2b-1f4a7b1e6a3e" or
              len(acct["uuid"]) == 36, "离线 UUID 格式")
        check(accounts.offline_uuid("Steve") == accounts.offline_uuid("Steve"), "离线 UUID 稳定")
        check(accounts.offline_uuid("Notch") == "b50ad385-829d-3141-a216-7e7d7539ba7f", "离线 UUID 与 Java 算法一致")

        # 2) 版本列表
        vers = meta.list_versions(mc)
        ids = [v["id"] for v in vers]
        check("1.20.4" in ids and "fabric-loader-0.15.0" in ids, "版本扫描")
        check(any(v["is_modded"] for v in vers if v["id"].startswith("fabric")), "识别模组版本")

        # 3) 版本继承合并
        merged = meta.merge_chain(meta.inheritance_chain(mc, "fabric-loader-0.15.0"))
        check(merged["mainClass"] == "net.fabricmc.loader.impl.launch.knot.KnotClient", "子版本覆盖 mainClass")
        check(merged["assetIndex"]["id"] == "12", "继承父版本 assetIndex")
        check(len(merged["libraries"]) >= 5, f"合并库数量={len(merged['libraries'])}")

        # 4) 命令构建
        java = os.path.join(tmp, "fake-java")
        with open(java, "w", encoding="utf-8") as f:   # prepare() 会检查 java 在不在
            f.write("")
        plan = launcher_java.prepare(mc, "1.20.4", acct, settings, java)
        cmd = plan.cmd
        check(cmd[0] == java, "java 在首位")
        check(any(a.startswith("-Xmx4096M") for a in cmd), "内存参数")
        check(any(a.startswith("-Xms4096M") for a in cmd), "Xms 与 Xmx 一致（省扩堆抖动）")
        check("-Dminecraft.api.discovery.host=http://127.0.0.1:1" in cmd,
              "离线账号跳过微软服务发现（少等几秒）")
        check("-Djava.library.path=" + os.path.join(mc, "versions", "1.20.4", "natives") in cmd, "natives 目录参数")
        check("-Dlog4j.configurationFile=" + os.path.join(mc, "assets", "log_configs", "client-1.12.xml") in cmd,
              "log4j 配置参数")
        check("net.minecraft.client.main.Main" in cmd, "mainClass")
        cp_index = cmd.index("-cp")
        cp = cmd[cp_index + 1]
        parts = cp.split(os.pathsep)
        check(parts[0].endswith("1.20.4.jar"), "类路径首个是版本 jar")
        check(any("lwjgl-3.3.2-natives-linux.jar" in p for p in parts), "现代 natives 进类路径")
        check(not any("glfw-1.0-natives-linux.jar" in p for p in parts), "老式 natives 不进类路径")
        check("--username" in cmd and cmd[cmd.index("--username") + 1] == "Steve", "用户名替换")
        check("--width" in cmd and cmd[cmd.index("--width") + 1] == "1280", "窗口宽替换")
        check("--demo" not in cmd, "未启用 demo 特性")
        check("--accessToken" in cmd and cmd[cmd.index("--accessToken") + 1] == "0", "离线 token")
        # natives 解压（这套 fixture 的 natives 规则只给 linux，Windows 上本来就不该解）
        np_dir = os.path.join(mc, "versions", "1.20.4", "natives")
        got_zips = meta.build_classpath(
            mc, meta.merge_chain(meta.inheritance_chain(mc, "1.20.4")),
            {"has_custom_resolution": True}).native_zips
        if got_zips:
            check(os.path.isdir(np_dir) and len(os.listdir(np_dir)) >= 1, "natives 解压")
            again = meta.extract_natives(got_zips, np_dir)
            check(again == 0, "natives 已解过就不再重解")
        else:
            check(True, "natives 解压（本平台无旧式 natives，跳过）")

        # 5) 继承版本命令
        plan2 = launcher_java.prepare(mc, "fabric-loader-0.15.0", acct, settings, java)
        check("net.fabricmc.loader.impl.launch.knot.KnotClient" in plan2.cmd, "Fabric mainClass")
        check(any("fabric-loader-0.15.0.jar" in p for p in plan2.cmd[plan2.cmd.index("-cp") + 1].split(os.pathsep)),
              "Fabric 库进类路径")
        check(plan2.cmd[plan2.cmd.index("--username") + 1] == "Steve", "Fabric 游戏参数来自父版本")

        # 6) 缺失依赖检测
        os.remove(os.path.join(mc, "libraries", "com", "mojang", "logging", "1.1.1", "logging-1.1.1.jar"))
        try:
            launcher_java.prepare(mc, "1.20.4", acct, settings, java)
            check(False, "缺失库应报错")
        except launcher_java.LaunchError as e:
            check("补全依赖" in str(e), "缺失库提示补全依赖")

        # 7) 资源地址镜像
        from core import download
        check(download.map_url("https://piston-meta.mojang.com/v1/x", "bmclapi")
              == "https://bmclapi2.bangbang93.com/v1/x", "piston-meta 镜像")
        check(download.map_url("https://resources.download.minecraft.net/ab/abc", "bmclapi")
              == "https://bmclapi2.bangbang93.com/assets/ab/abc", "资源镜像")
        check(download.map_url("https://libraries.minecraft.net/a/b.jar", "mojang")
              == "https://libraries.minecraft.net/a/b.jar", "官方源不改写")

        # 8) 目录识别（选错层级时自动纠正）
        from core import bedrock, paths
        real, _note = paths.resolve_mc_dir(os.path.join(mc, "versions"))
        check(real == os.path.normpath(mc), "选 versions 目录能上溯到 .minecraft")
        real, _note = paths.resolve_mc_dir(os.path.join(mc, "versions", "1.20.4"))
        check(os.path.normpath(real) == os.path.normpath(mc), "选单个版本目录能上溯两级")
        outer = os.path.join(tmp, "pack")
        os.makedirs(os.path.join(outer, ".minecraft", "versions", "1.20.4"), exist_ok=True)
        with open(os.path.join(outer, ".minecraft", "versions", "1.20.4", "1.20.4.json"), "w") as f:
            f.write('{"id": "1.20.4"}')
        real, note = paths.resolve_mc_dir(outer)
        check(os.path.basename(real) == ".minecraft", f"整合包外层能下探（{note}）")

        # 9) 版本 json 的 BOM / 目录名不一致
        bom_dir = os.path.join(mc, "versions", "1.20.6")
        os.makedirs(bom_dir, exist_ok=True)
        with open(os.path.join(bom_dir, "1.20.6.json"), "wb") as f:
            f.write('\ufeff{"id": "1.20.6", "mainClass": "x.Y"}'.encode("utf-8"))
        got = [v["id"] for v in meta.list_versions(mc)]
        check("1.20.6" in got, "带 BOM 的版本 json 也能识别")
        check(meta.read_meta(mc, "1.20.6")["mainClass"] == "x.Y", "带 BOM 的版本 json 能解析")

        # 10) 基岩版包身份（微软 PublisherId 算法）
        check(bedrock.publisher_id(
            "CN=Microsoft Corporation, O=Microsoft Corporation, L=Redmond, S=Washington, C=US")
            == "8wekyb3d8bbwe", "PublisherId 与微软一致")
        inst = os.path.join(tmp, "bedrock_inst")
        os.makedirs(inst, exist_ok=True)
        with open(os.path.join(inst, "AppxManifest.xml"), "w", encoding="utf-8") as f:
            f.write('<Package xmlns="http://schemas.microsoft.com/appx/manifest/foundation/windows10">'
                    '<Identity Name="Microsoft.MinecraftUWP" Publisher="CN=Microsoft Corporation, '
                    'O=Microsoft Corporation, L=Redmond, S=Washington, C=US" Version="1.21.50.7" />'
                    '<Applications><Application Id="App" Executable="Minecraft.Windows.exe" />'
                    '</Applications></Package>')
        info = bedrock.inspect_dir(inst)
        check(info["ok"] and info["family"] == "Microsoft.MinecraftUWP_8wekyb3d8bbwe",
              "实例目录识别出包族名")
        check(info["aumid"].endswith("!App"), "实例目录生成 AUMID")

        # 11) 规则判定
        check(meta.rules_allow([{"action": "allow", "os": {"name": "windows"}}]) == (meta.os_name() == "windows"),
              "OS 规则")
        check(meta.rules_allow([{"action": "allow", "features": {"has_custom_resolution": True}}],
                               {"has_custom_resolution": True}), "特性规则")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(1 for ok, _ in results if ok)
    for ok, label in results:
        print(f"{OK if ok else FAIL}  {label}")
    print(f"\n{passed}/{len(results)} 项通过")
    sys.exit(0 if passed == len(results) else 1)


if __name__ == "__main__":
    main()
