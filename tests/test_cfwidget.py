"""免 Key 通道（cfwidget + CDN 直链）测试：输入解析、文件挑选、直链拼接、下载回落。"""
import io
import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from core import cfwidget as W  # noqa: E402

PASS = FAIL = 0
SEEN = []


def ok(name, cond, info=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  OK   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {info}")


FILES = [
    {"id": 1001, "name": "jei-1.20.1-fabric.jar", "display": "15.0 for Fabric 1.20.1",
     "type": "release", "versions": ["1.20.1", "Fabric"], "filesize": 11,
     "uploaded_at": "2025-05-01T00:00:00Z"},
    {"id": 1002, "name": "jei-1.20.1-fabric-new.jar", "display": "15.9 for Fabric 1.20.1",
     "type": "release", "versions": ["1.20.1", "Fabric"], "filesize": 11,
     "uploaded_at": "2026-08-01T00:00:00Z"},
    {"id": 1003, "name": "jei-1.21.1-neoforge-beta.jar", "display": "19.0 beta for NeoForge 1.21.1",
     "type": "beta", "versions": ["1.21.1", "NeoForge"], "filesize": 11,
     "uploaded_at": "2026-09-01T00:00:00Z"},
    {"id": 1004, "name": "jei-1.21.1-neoforge.jar", "display": "19.1 for NeoForge 1.21.1",
     "type": "release", "versions": ["1.21.1", "NeoForge"], "filesize": 11,
     "uploaded_at": "2026-07-01T00:00:00Z"},
]

PROJECT = {
    "id": 238222, "title": "Just Enough Items (JEI)", "summary": "View Items and Recipes",
    "description": "<p>JEI is an item and recipe viewing mod</p>",
    "urls": {"curseforge": "https://www.curseforge.com/minecraft/mc-mods/jei"},
    "thumbnail": "https://media.forgecdn.net/avatars/thumbnails/29/69/256/256/x.jpeg",
    "downloads": {"monthly": 0, "total": 652887892},
    "categories": ["Map and Information", "API and Library"],
    "files": FILES,
    "versions": {"1.20.1": [{"id": 1002}], "1.21.1": [{"id": 1004}]},
}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        SEEN.append((self.headers.get("Host"), u.path))
        if u.path == "/238222":
            return self._json(PROJECT)
        if u.path == "/minecraft/mc-mods/jei":
            return self._json(PROJECT)
        if u.path == "/v1/notfound":
            return self._json({}, 404)
        if u.path == "/v1/ratelimited":
            return self._json({}, 429)
        if u.path.startswith("/files/"):
            # 第一个 CDN 故意 403，用来验证回落到第二个
            if "bad" in u.path:
                self.send_response(403)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            body = b"PK\x03\x04fakejar"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        return self._json({"data": []})


PORT = 0


def main():
    global PORT
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    PORT = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    root = f"http://127.0.0.1:{PORT}"
    W.API = root
    tmp = tempfile.mkdtemp(prefix="cfw_")
    try:
        # ---------------- 输入解析
        ok("纯数字当项目 ID", W.parse_ref("238222")["path"] == "/238222")
        ok("数字解析出 project_id", W.parse_ref("238222")["project_id"] == 238222)
        r = W.parse_ref("https://www.curseforge.com/minecraft/mc-mods/jei")
        ok("完整链接解析成路径", r["path"] == "/minecraft/mc-mods/jei", r)
        ok("链接解析出 slug", r["slug"] == "jei")
        r2 = W.parse_ref("https://www.curseforge.com/minecraft/mc-mods/jei/files/9938845")
        ok("带 /files/ 的链接解析出 file_id", r2["file_id"] == 9938845, r2)
        ok("裸 slug 当 Java 模组", W.parse_ref("sodium")["path"] == "/minecraft/mc-mods/sodium")
        ok("空输入返回 None", W.parse_ref("  ") is None)
        ok("乱输入返回 None", W.parse_ref("!!! not a ref !!!") is None)

        # ---------------- 项目与归一化
        d = W.project("238222")
        hit = W.to_hit(d)
        ok("拉到项目标题", hit["title"].startswith("Just Enough Items"))
        ok("project_id 是字符串", hit["project_id"] == "238222")
        ok("slug 从 urls 提取", hit["slug"] == "jei", hit["slug"])
        ok("下载量取 total", hit["downloads"] == 652887892, hit["downloads"])
        ok("分类是字符串列表", hit["categories"][0] == "Map and Information", hit["categories"])
        ok("文件列表带回来", len(hit["files"]) == 4)
        ok("source 标记为 curseforge", hit["source"] == "curseforge")
        ok("via 标记为 cfwidget", hit["via"] == "cfwidget")
        ok("描述去掉了 HTML 标签", "<p>" not in hit["description"], hit["description"])

        # ---------------- 文件挑选
        f = W.pick_file(FILES, "1.20.1", "fabric")
        ok("按版本+加载器挑到最新 release", f["id"] == 1002, f and f["id"])
        f = W.pick_file(FILES, "1.21.1", "neoforge")
        ok("release 优先于更新的 beta", f["id"] == 1004, f and f["id"])
        f = W.pick_file(FILES, "1.20.1", "")
        ok("不限定加载器也能挑", f["id"] == 1002)
        f = W.pick_file(FILES, "", "neoforge")
        ok("不限定版本也能挑", f["id"] == 1004, f and f["id"])
        ok("没有匹配返回 None", W.pick_file(FILES, "1.8.9", "fabric") is None)
        f = W.pick_file(FILES, "1.21.1", "neoforge", file_id=1003)
        ok("指定 file_id 时直取", f["id"] == 1003)

        # ---------------- 直链
        urls = W.cdn_urls(FILES[0])
        ok("拼出两个 CDN 候选", len(urls) == 2, urls)
        ok("路径按 id//1000 分片", "/files/1/001/jei-1.20.1-fabric.jar" in urls[0], urls[0])
        ok("mediafilez 在首位", "mediafilez.forgecdn.net" in urls[0])
        ok("edge 作为回落", "edge.forgecdn.net" in urls[1])
        ok("没有 id 时拼不出链接", W.cdn_urls({"name": "x.jar"}) == [])

        # ---------------- 下载
        W.CDN_HOSTS = (f"{root}/files/bad", f"{root}/files/good")
        dest = os.path.join(tmp, "jei.jar")
        got = W.download(FILES[0], dest, log=lambda m: None)
        ok("第一个 CDN 403 时自动回落", os.path.exists(got))
        ok("下载内容完整", open(got, "rb").read() == b"PK\x03\x04fakejar")
        ok("没留下 .part 临时文件", not os.path.exists(dest + ".part"))

        W.CDN_HOSTS = (f"{root}/files/bad",)
        try:
            W.download(FILES[0], os.path.join(tmp, "fail.jar"), log=lambda m: None)
            ok("全部 CDN 失败时抛错", False)
        except W.CFWidgetError as exc:
            ok("全部 CDN 失败时抛错", "Key" in str(exc), str(exc))

        # ---------------- 错误处理
        try:
            W._get_json("/v1/notfound")
            ok("404 报「项目不存在」", False)
        except W.CFWidgetError as exc:
            ok("404 报「项目不存在」", "不存在" in str(exc), str(exc))
        try:
            W._get_json("/v1/ratelimited")
            ok("429 报「限流」", False)
        except W.CFWidgetError as exc:
            ok("429 报「限流」", "限流" in str(exc), str(exc))

        print(f"\n{PASS}/{PASS + FAIL} 项通过")
        return 0 if FAIL == 0 else 1
    finally:
        srv.shutdown()


if __name__ == "__main__":
    sys.exit(main())
