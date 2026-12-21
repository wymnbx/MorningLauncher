"""CurseForge 客户端测试：本地假接口验证解析、分类映射、下载与整合包安装。"""
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from core import curseforge as CF  # noqa: E402

PASS = FAIL = 0
SEEN = []


def ok(name, cond, info=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  OK   {name} ")
    else:
        FAIL += 1
        print(f"  FAIL {name} {info}")


GAMES = {"data": [
    {"id": 432, "name": "Minecraft", "slug": "minecraft"},
    {"id": 78022, "name": "Minecraft Bedrock Edition", "slug": "minecraft-bedrock"},
]}
CLASSES = {
    432: {"data": {"id": 432, "categories": [
        {"id": 6, "name": "Mods", "slug": "mc-mods", "isClass": True},
        {"id": 4471, "name": "Modpacks", "slug": "modpacks", "isClass": True},
        {"id": 12, "name": "Resource Packs", "slug": "texture-packs", "isClass": True},
        {"id": 6552, "name": "Shaders", "slug": "shaders", "isClass": True},
        {"id": 17, "name": "Worlds", "slug": "worlds", "isClass": True},
        {"id": 999, "name": "Hardcore", "slug": "hardcore", "isClass": False},
    ]}},
    78022: {"data": {"id": 78022, "categories": [
        {"id": 6860, "name": "Add-ons", "slug": "addons", "isClass": True},
        {"id": 6861, "name": "Worlds", "slug": "worlds", "isClass": True},
        {"id": 6862, "name": "Skin Packs", "slug": "skin-packs", "isClass": True},
        {"id": 6863, "name": "Texture Packs", "slug": "texture-packs", "isClass": True},
    ]}},
}
MODS = {"data": [{
    "id": 238222, "slug": "jei", "name": "Just Enough Items",
    "summary": "View items and recipes",
    "downloadCount": 123456789, "classId": 6,
    "categories": [{"name": "API and Library"}, {"name": "Map and Information"}],
    "logo": {"thumbnailUrl": "https://example.com/jei.png"},
    "latestFilesIndexes": [{"gameVersion": "1.21.1", "modLoader": 4},
                           {"gameVersion": "1.20.1", "modLoader": 1}],
}], "pagination": {"totalCount": 1}}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        SEEN.append((u.path, q, self.headers.get("x-api-key")))
        if u.path == "/v1/games":
            return self._send(GAMES)
        if u.path.startswith("/v1/games/"):
            gid = int(u.path.rsplit("/", 1)[1])
            return self._send(CLASSES.get(gid, {"data": {"categories": []}}))
        if u.path == "/v1/mods/search":
            if q.get("classId") == ["6860"]:
                return self._send({"data": [], "pagination": {"totalCount": 0}})
            return self._send(MODS)
        if u.path.startswith("/v1/mods/") and "/files/" in u.path:
            return self._send({"data": {
                "id": 991, "fileName": "jei-1.21.1.jar",
                "downloadUrl": f"http://127.0.0.1:{PORT}/payload/jei.jar",
                "fileLength": 12, "gameVersions": ["1.21.1", "Fabric"],
                "fileDate": "2026-01-02T00:00:00Z"}})
        if u.path.startswith("/v1/mods/") and u.path.endswith("/files"):
            return self._send({"data": [{
                "id": 991, "fileName": "jei-1.21.1.jar", "downloadUrl": None,
                "fileLength": 12, "gameVersions": ["1.21.1"]}]})
        if u.path.startswith("/payload/"):
            if self.headers.get("x-api-key") != "test-key":
                self.send_response(401)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            body = b"fake-jar-123"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if u.path == "/forbidden":
            return self._send({"error": "nope"}, 401)
        return self._send({"data": []})


PORT = 0
SRV = None


def start_server():
    global PORT, SRV
    SRV = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    PORT = SRV.server_address[1]
    threading.Thread(target=SRV.serve_forever, daemon=True).start()


def main():
    start_server()
    base = f"http://127.0.0.1:{PORT}/v1"
    tmp = tempfile.mkdtemp(prefix="cf_")
    try:
        cli = CF.CFClient(api_key="test-key", base=base,
                          cache_path=os.path.join(tmp, "cf_cache.json"))
        ok("未配置 Key 时禁用", CF.CFClient(api_key="").enabled() is False)
        ok("只填代理地址也算启用", CF.CFClient(api_key="", base="https://proxy.example/v1").enabled())
        try:
            CF.CFClient(api_key="", base=base).fetch(
                f"http://127.0.0.1:{PORT}/payload/jei.jar", os.path.join(tmp, "nokey.jar"))
            ok("无 Key 下载被拒（401 报错）", False)
        except CF.CFError as exc:
            ok("无 Key 下载被拒（401 报错）", "Key" in str(exc), str(exc))
        got = CF.CFClient(api_key="test-key", base=base).fetch(
            f"http://127.0.0.1:{PORT}/payload/jei.jar", os.path.join(tmp, "ok.jar"))
        ok("带 Key 下载成功", os.path.getsize(got) == 12, str(os.path.getsize(got)))

        ok("游戏 ID 从 /games 反查（Java）", cli.game_id("java") == 432, cli.game_id("java"))
        ok("游戏 ID 从 /games 反查（基岩）", cli.game_id("bedrock") == 78022)
        ok("请求带了 API Key", any(s[2] == "test-key" for s in SEEN))

        ok("Java 模组 classId", cli.class_id("java", "mod") == 6)
        ok("Java 整合包 classId", cli.class_id("java", "modpack") == 4471)
        ok("Java 资源包 classId", cli.class_id("java", "resourcepack") == 12)
        ok("Java 光影 classId", cli.class_id("java", "shader") == 6552)
        ok("Java 地图 classId", cli.class_id("java", "world") == 17)
        ok("基岩附加包 classId", cli.class_id("bedrock", "addon") == 6860)
        ok("基岩地图 classId", cli.class_id("bedrock", "world") == 6861)
        ok("基岩皮肤 classId", cli.class_id("bedrock", "skin") == 6862)

        SEEN.clear()
        hits, total = cli.search("bedrock", "addon", "shader", "1.21", limit=5)
        path, q, _key = SEEN[-1]
        ok("检索走 /mods/search", path == "/v1/mods/search", path)
        ok("检索带 classId", q.get("classId") == ["6860"], str(q.get("classId")))
        ok("检索带关键词", q.get("searchFilter") == ["shader"])
        ok("检索带游戏版本", q.get("gameVersion") == ["1.21"])

        SEEN.clear()
        hits, total = cli.search("java", "mod", "jei", "1.21.1", "fabric")
        q = SEEN[-1][1]
        ok("Java 检索带 modLoaderType", q.get("modLoaderType") == ["4"], str(q.get("modLoaderType")))
        ok("结果被归一化", hits and hits[0]["title"] == "Just Enough Items", str(hits[:1]))
        ok("归一化带来源", hits[0]["source"] == "curseforge")
        ok("归一化版本与加载器", "1.21.1" in hits[0]["versions"] and "fabric" in hits[0]["categories"],
           str(hits[0]))
        ok("总数来自 pagination", total == 1)

        f = CF.normalize_file({"id": 991, "fileName": "jei.jar", "downloadUrl": None})
        ok("无 downloadUrl 时拼 CDN",
           f["url"] == "https://edge.forgecdn.net/files/0/991/jei.jar", f["url"])

        files = cli.files(238222, "1.21.1")
        ok("文件列表解析", files and files[0]["filename"] == "jei-1.21.1.jar")
        best = cli.best_file(238222, "1.21.1")
        ok("best_file 能拿到下载地址",
           best and best["url"].endswith("jei-1.21.1.jar"), str(best))

        # 整合包安装
        pack = os.path.join(tmp, "cfpack.zip")
        manifest = {"name": "测试整合包", "version": "1.0",
                    "minecraft": {"version": "1.21.1",
                                  "modLoaders": [{"id": "fabric-0.15.11", "primary": True}]},
                    "files": [{"projectID": 238222, "fileID": 991, "required": True}]}
        with zipfile.ZipFile(pack, "w") as zf:
            zf.writestr("manifest.json", json.dumps(manifest))
            zf.writestr("overrides/config/demo.toml", "k = 1\n")
        mc = os.path.join(tmp, "mc")
        info = cli.install_modpack(pack, mc)
        ok("整合包识别版本与加载器",
           info["minecraft"] == "1.21.1" and info["loader"] == "fabric", str(info))
        ok("整合包写入模组",
           os.path.isfile(os.path.join(mc, "mods", "jei-1.21.1.jar")),
           str(os.listdir(os.path.join(mc, "mods"))) if os.path.isdir(os.path.join(mc, "mods")) else "")
        ok("整合包展开 overrides",
           os.path.isfile(os.path.join(mc, "config", "demo.toml")))

        bad = os.path.join(tmp, "plain.zip")
        with zipfile.ZipFile(bad, "w") as zf:
            zf.writestr("a.txt", "x")
        err = ""
        try:
            cli.install_modpack(bad, os.path.join(tmp, "b"))
        except CF.CFError as exc:
            err = str(exc)
        ok("非 CF 整合包报错", "manifest.json" in err, err)

        # 401 处理
        cli2 = CF.CFClient(api_key="k", base=f"http://127.0.0.1:{PORT}")
        err = ""
        try:
            cli2._raw("/forbidden")
        except CF.CFError as exc:
            err = str(exc)
        ok("401 提示检查 Key", "API Key" in err, err)

        err = ""
        try:
            CF.CFClient(api_key="").search("java", "mod")
        except CF.CFError as exc:
            err = str(exc)
        ok("无 Key 时报错清楚", "API Key" in err, err)
    finally:
        if SRV:
            SRV.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n{PASS}/{PASS + FAIL} 项通过")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
