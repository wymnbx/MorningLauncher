"""catalog 模块测试：整合包装载、地图安装、模组/资源包落盘、接口参数编码。"""
import json
import os
import shutil
import sys
import tempfile
import zipfile
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from core import catalog  # noqa: E402

PASS = 0
FAIL = 0


def ok(name, cond, info=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  OK   {name} ")
    else:
        FAIL += 1
        print(f"  FAIL {name} {info}")


def make_mrpack(path, payload_path, payload_bytes, bad_sha=False):
    import hashlib
    sha1 = hashlib.sha1(payload_bytes).hexdigest()
    if bad_sha:
        sha1 = "0" * 40
    index = {
        "formatVersion": 1,
        "game": "minecraft",
        "versionId": "1.0.0",
        "name": "示例整合包",
        "files": [{
            "path": "mods/demo-mod.jar",
            "hashes": {"sha1": sha1, "sha512": "00"},
            "env": {"client": "required", "server": "required"},
            "downloads": ["file://" + payload_path],
            "fileSize": len(payload_bytes),
        }],
        "dependencies": {"minecraft": "1.21.1", "fabric-loader": "0.15.11"},
    }
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("modrinth.index.json", json.dumps(index))
        zf.writestr("overrides/config/demo.toml", "key = 1\n")
        zf.writestr("overrides/options.txt", "lang:zh_cn\n")


def main():
    tmp = tempfile.mkdtemp(prefix="catalog_")
    try:
        payload = os.path.join(tmp, "demo.jar")
        data = b"PK\x03\x04fake-jar-bytes" * 40
        with open(payload, "wb") as fh:
            fh.write(data)

        # --- 整合包
        mrpack = os.path.join(tmp, "demo.mrpack")
        make_mrpack(mrpack, payload, data)
        inst = os.path.join(tmp, "inst")
        seen = []
        info = catalog.install_mrpack(mrpack, inst, cb=lambda d, t, n: seen.append((d, t)))
        ok("整合包：写出模组", os.path.isfile(os.path.join(inst, "mods", "demo-mod.jar")))
        # overrides 里的内容按规范合并到实例根目录
        ok("整合包：overrides 合并到实例根",
           os.path.isfile(os.path.join(inst, "options.txt"))
           and os.path.isfile(os.path.join(inst, "config", "demo.toml")))
        ok("整合包：读取依赖", info["minecraft"] == "1.21.1" and "fabric" in info["loader"],
           str(info))
        ok("整合包：进度回调", bool(seen))
        ok("整合包：名字", info["name"] == "示例整合包")

        # 重复安装应命中 sha1 跳过
        info2 = catalog.install_mrpack(mrpack, inst)
        ok("整合包：已存在则跳过", info2["files"] == 1)

        # --- sha1 不匹配
        bad_pack = os.path.join(tmp, "bad.mrpack")
        make_mrpack(bad_pack, payload, data, bad_sha=True)
        err = ""
        try:
            catalog.install_mrpack(bad_pack, os.path.join(tmp, "bad"))
        except catalog.CatalogError as exc:
            err = str(exc)
        ok("整合包：sha1 校验失败报错", "校验失败" in err, err)

        # --- 非 mrpack
        plain = os.path.join(tmp, "plain.zip")
        with zipfile.ZipFile(plain, "w") as zf:
            zf.writestr("a.txt", "x")
        err = ""
        try:
            catalog.install_mrpack(plain, os.path.join(tmp, "plain"))
        except catalog.CatalogError as exc:
            err = str(exc)
        ok("整合包：识别非 mrpack", "mrpack" in err, err)

        # --- 地图
        wzip = os.path.join(tmp, "MyWorld.zip")
        with zipfile.ZipFile(wzip, "w") as zf:
            zf.writestr("MyWorld/level.dat", b"\x00level")
            zf.writestr("MyWorld/region/r.0.0.mca", b"region")
            zf.writestr("__MACOSX/junk", b"x")
        mc = os.path.join(tmp, "mc")
        winfo = catalog.install_world(wzip, mc)
        ok("地图：目录名取自 level.dat 所在层", winfo["name"] == "MyWorld", str(winfo))
        ok("地图：level.dat 落位", os.path.isfile(os.path.join(mc, "saves", "MyWorld", "level.dat")))
        ok("地图：区域文件落位",
           os.path.isfile(os.path.join(mc, "saves", "MyWorld", "region", "r.0.0.mca")))
        ok("地图：跳过无关目录",
           not os.path.exists(os.path.join(mc, "saves", "MyWorld", "__MACOSX")))

        # 平铺 zip（level.dat 在根）
        flat = os.path.join(tmp, "Flat.zip")
        with zipfile.ZipFile(flat, "w") as zf:
            zf.writestr("level.dat", b"\x00level")
            zf.writestr("data/x.dat", b"d")
        finfo = catalog.install_world(flat, mc)
        ok("地图：平铺包用文件名", finfo["name"] == "Flat", str(finfo))

        err = ""
        bad_world = os.path.join(tmp, "notworld.zip")
        with zipfile.ZipFile(bad_world, "w") as zf:
            zf.writestr("readme.txt", "x")
        try:
            catalog.install_world(bad_world, mc)
        except catalog.CatalogError as exc:
            err = str(exc)
        ok("地图：无 level.dat 报错", "level.dat" in err, err)

        # --- 模组 / 资源包
        jar = os.path.join(tmp, "sodium.jar")
        open(jar, "wb").write(b"jar")
        modpath = catalog.install_mod(jar, mc)
        ok("模组：进 mods 目录", modpath.endswith(os.path.join("mods", "sodium.jar")))

        rp = os.path.join(tmp, "pack.zip")
        open(rp, "wb").write(b"zip")
        rpath = catalog.install_pack(rp, mc, "resourcepack")
        ok("资源包：进 resourcepacks", os.path.basename(os.path.dirname(rpath)) == "resourcepacks")
        sp = os.path.join(tmp, "shader.zip")
        open(sp, "wb").write(b"zip")
        spath = catalog.install_pack(sp, mc, "shader")
        ok("光影：进 shaderpacks", os.path.basename(os.path.dirname(spath)) == "shaderpacks")

        # --- 基岩附加包
        bed = os.path.join(tmp, "bed")
        mcp = os.path.join(tmp, "addon.mcpack")
        open(mcp, "wb").write(b"zip")
        binfo = catalog.import_bedrock_pack(mcp, bed)
        ok("基岩包：复制到实例", os.path.isfile(binfo["path"]))
        ok("基岩包：识别类型", binfo["kind"] == "mcpack")
        mcw = os.path.join(tmp, "world.mcworld")
        open(mcw, "wb").write(b"zip")
        winfo2 = catalog.import_bedrock_pack(mcw, bed)
        ok("基岩世界：进 minecraftWorlds",
           "minecraftWorlds" in winfo2["path"].replace("\\", "/"))
        err = ""
        try:
            bad_ext = os.path.join(tmp, "x.exe")
            open(bad_ext, "wb").write(b"exe")
            catalog.import_bedrock_pack(bad_ext, bed)
        except catalog.CatalogError as exc:
            err = str(exc)
        ok("基岩包：拒绝不支持的扩展名", "不支持" in err, err)
        ok("基岩包：接受 zip", catalog.import_bedrock_pack(
            (lambda p: (open(p, "wb").write(b"zip"), p)[1])(os.path.join(tmp, "ok.zip")), bed)["kind"] == "zip")

        # --- 接口参数
        captured = {}

        def fake_json(url, timeout=25.0):
            captured["url"] = url
            return {"hits": [{"title": "Sodium"}], "total_hits": 7}

        orig = catalog.get_json
        catalog.get_json = fake_json
        try:
            hits, total = catalog.search("pack", "shader", "1.21.1", "iris", limit=5)
        finally:
            catalog.get_json = orig
        qs = parse_qs(urlparse(captured["url"]).query)
        facets = json.loads(qs["facets"][0])
        ok("搜索：结果解析", total == 7 and hits[0]["title"] == "Sodium")
        ok("搜索：类型是 OR 组", facets[0] == ["project_type:resourcepack", "project_type:shader"],
           str(facets))
        ok("搜索：版本与加载器过滤", ["versions:1.21.1"] in facets and ["categories:iris"] in facets,
           str(facets))
        ok("搜索：limit 生效", qs["limit"] == ["5"])

        # 空关键词 = 热门，按下载量排
        captured.clear()
        catalog.get_json = fake_json
        try:
            catalog.search("mod", "", limit=5)
        finally:
            catalog.get_json = orig
        hot_qs = parse_qs(urlparse(captured["url"]).query)
        ok("搜索：空关键词按下载量排热门", hot_qs.get("index") == ["downloads"],
           str(hot_qs.get("index")))

        # --- 版本挑选
        def fake_versions(project, gv="", ld=""):
            if gv == "1.21.1" and ld == "fabric":
                return []
            if gv == "1.21.1":
                return [{"version_number": "2.0", "files": [{"url": "u", "primary": True}]}]
            return [{"version_number": "1.0", "files": [{"url": "u2"}]}]

        orig_v = catalog.versions
        catalog.versions = fake_versions
        try:
            ver = catalog.best_version("sodium", "1.21.1", "fabric")
            ok("版本：条件不满足时放宽", ver and ver["version_number"] == "2.0", str(ver))
            f = catalog.pick_file({"files": [{"url": "a"}, {"url": "b", "primary": True}]})
            ok("版本：优先 primary 文件", f["url"] == "b")
        finally:
            catalog.versions = orig_v

        ok("大小格式化", catalog.human_size(1536) == "1.5 KB", catalog.human_size(1536))

        # --- 路径穿越
        err = ""
        try:
            catalog._safe_join("/tmp/base", "../../etc/passwd")
        except catalog.CatalogError as exc:
            err = str(exc)
        ok("路径穿越被拦", "非法路径" in err, err)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n{PASS}/{PASS + FAIL} 项通过")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
