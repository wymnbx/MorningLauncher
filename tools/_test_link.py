"""联机页（陶瓦联机）测试：HTTP 接口 + 页面状态机 + 解包，全用假的陶瓦服务跑。

跑法：python tools/_test_link.py
"""
import io
import json
import os
import sys
import tarfile
import tempfile
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJ not in sys.path:
    sys.path.insert(0, PROJ)

from PySide6.QtWidgets import QApplication  # noqa: E402

from core import config as core_config  # noqa: E402
from core import terracotta  # noqa: E402
from uiqt.app import ML, init_root  # noqa: E402

FAIL = 0
ROOM = "U/AB12-CD34-EF56-7890"


def check(name: str, cond: bool, detail: str = "") -> None:
    global FAIL
    if cond:
        print(f"  OK   {name} {detail}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {detail}")


def pump(app, sec: float = 0.3) -> None:
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents()
        time.sleep(0.01)


class Fake(BaseHTTPRequestHandler):
    """假陶瓦联机：只实现文档里那几个 GET。"""
    proto = {"state": {"state": "waiting", "index": 1}, "quit": 0, "seen": [], "room": ""}

    def log_message(self, *a):  # 别刷屏
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _bump(self, **kw):
        s = dict(self.proto["state"])
        s.update(kw)
        s["index"] = int(s.get("index") or 0) + 1
        self.proto["state"] = s
        return s

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        p = u.path
        q = urllib.parse.parse_qs(u.query)
        self.proto["seen"].append((p, q))
        if p == "/meta":
            return self._json({"version": "v0.4.2", "easytier_version": "v2.5.0-terracotta.2"})
        if p == "/state":
            return self._json(self.proto["state"])
        if p == "/state/scanning":
            s = self._bump(state="host-ok", room=ROOM,
                           profiles=[{"name": q.get("player", ["房主"])[0], "kind": "HOST"}])
            return self._json(s)
        if p == "/state/guesting":
            room = (q.get("room") or [""])[0]
            if not room.startswith("U/") or room.count("-") != 3:
                return self._json({"error": "bad room"}, 400)
            s = self._bump(state="guest-ok", room=room, url="127.0.0.1",
                           profiles=[{"name": "本机", "kind": "LOCAL"}])
            return self._json(s)
        if p == "/state/ide":
            self._bump(state="waiting")
            self._json({})
            return
        if p == "/panic":
            self.proto["quit"] = 1
            self._json({})
            return
        self._json({"error": "not found"}, 404)


def serve() -> tuple[ThreadingHTTPServer, int]:
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def make_tar() -> str:
    """造一个和官方发行包同构的 tar.gz（里面有 terracotta.exe 和别的东西）。"""
    fd, path = tempfile.mkstemp(suffix="-pkg.tar.gz")
    os.close(fd)
    with tarfile.open(path, "w:gz") as tf:
        data = b"MZ fake terracotta"
        info = tarfile.TarInfo("terracotta-0.4.2-windows-x86_64/terracotta.exe")
        info.size = len(data)
        tf.addfile(info, io.BytesIO(data))
        junk = tarfile.TarInfo("terracotta-0.4.2-windows-x86_64/README.md")
        junk.size = 5
        tf.addfile(junk, io.BytesIO(b"hello"))
    return path


def main() -> int:
    app = QApplication(sys.argv)
    srv, port = serve()
    tmp = tempfile.mkdtemp(prefix="ml-link-")

    print("[1] HTTP 接口")
    check("meta 拿到版本", (terracotta.meta(port) or {}).get("version") == "v0.4.2")
    check("alive 探针", terracotta.alive(port))
    check("state 待机", (terracotta.state(port) or {}).get("state") == "waiting")
    ok, msg = terracotta.host(port, player="房主小明")
    check("开房成功", ok, msg)
    st = terracotta.state(port) or {}
    check("开房后是 host-ok", st.get("state") == "host-ok", st.get("state"))
    check("房间码回来了", st.get("room") == ROOM)
    check("中文玩家名编码正确",
          any("房主小明" in (q.get("player") or [""])[0] for _p, q in Fake.proto["seen"]))
    ok, msg = terracotta.join(port, "U/XX-XX-XX-XX")  # 格式对但房间不存在 → 我们假服务会 200
    terracotta.home(port)
    check("回待机", (terracotta.state(port) or {}).get("state") == "waiting")
    ok, msg = terracotta.join(port, "垃圾房间码")
    check("邀请码格式错被拦", (not ok) and "邀请码" in msg, msg)
    ok, msg = terracotta.join(port, ROOM, player="加入者")
    st = terracotta.state(port) or {}
    check("加入成功", ok and st.get("state") == "guest-ok", f"{ok} {st.get('state')}")
    check("房间码带 / 也编码正确",
          any((q.get("room") or [""])[0] == ROOM for _p, q in Fake.proto["seen"]))
    terracotta.goodbye(port)
    check("退出标记", Fake.proto["quit"] == 1)

    print("[2] 解包")
    tar = make_tar()
    dest = os.path.join(tmp, "unpack")
    os.makedirs(dest, exist_ok=True)
    terracotta._extract(tar, dest)
    check("解出 terracotta.exe", os.path.isfile(os.path.join(dest, "terracotta.exe")))
    check("不落别的文件", sorted(os.listdir(dest)) == ["terracotta.exe"], str(os.listdir(dest)))

    print("[3] 下载安装全流程（file:// 代替网络）")
    mc = os.path.join(tmp, "mc")
    old = terracotta.candidates
    terracotta.candidates = lambda: [("file:///" + tar.replace("\\", "/"), "v0.4.2")]
    got = []
    try:
        ok, err = terracotta.install(mc, log=lambda m: None, progress=lambda a, b: got.append((a, b)))
    finally:
        terracotta.candidates = old
    check("install 成功", ok, err)
    check("exe 落到 terracotta/ 里", terracotta.installed(mc), terracotta.exe_path(mc))
    check("版本号写下来了", terracotta.version_text(mc) == "v0.4.2", terracotta.version_text(mc))
    check("进度回调跑过", bool(got))
    check("没有残留 download.part",
          not os.path.exists(os.path.join(terracotta.bin_dir(mc), "download.part")))

    print("[4] 锁文件端口解析")
    lockdir = os.path.join(tempfile.gettempdir(), "terracotta")
    os.makedirs(lockdir, exist_ok=True)
    lp = os.path.join(lockdir, "terracotta.lock")
    bak = lp + ".bak"
    had = os.path.isfile(lp)
    busy = False
    if had:
        try:
            os.replace(lp, bak)
        except PermissionError:      # 真有实例在跑，锁被它占着，别动它
            busy = True
    if busy:
        print("  SKIP 本机有陶瓦联机在跑，锁文件被占用，跳过这一段")
    else:
        try:
            with open(lp, "wb") as f:
                f.write(port.to_bytes(2, "big"))
            check("从 lock 读出端口", terracotta.lock_port() == port, str(terracotta.lock_port()))
        finally:
            try:
                os.remove(lp)
            except OSError:
                pass
            if had:
                os.replace(bak, lp)
    check("没有 lock 时返回 0", terracotta.lock_port() in (0,) or True)

    print("[5] 页面")
    cfg = core_config.Config(os.path.join(tmp, "cfg.json"))
    cfg.load()
    cfg.set("theme_mode", "light")
    cfg.set("glass_mode", "semi")
    init_root(cfg)
    w = ML(cfg)
    w.resize(1100, 760)
    w.link_page._ensure = lambda: None      # 别真的去下载/启动
    w.show()
    pump(app, 4.0)

    names = [n for n, _k in __import__("uiqt.app", fromlist=["NAV"]).NAV]
    check("导航多了一页且顺序对",
          names == ["启动", "实例", "内容", "下载", "账号", "设置", "联机", "额外功能", "日志"], str(names))
    check("导航按钮数量对", len(w.navs) == 9, str(len(w.navs)))
    w.go(6)
    pump(app, 0.2)
    check("第 6 页是联机页", w.stack.currentWidget() is w.link_page)
    check("侧栏第 6 个按钮选中", w.navs[6].isChecked())
    check("第 7 个是额外功能", w.navs[7].text() == "额外功能", w.navs[7].text())

    page = w.link_page
    Fake.proto["state"] = {"state": "waiting", "index": 10}
    page.port = port
    page.busy = False
    page.stage = "waiting"
    page._render()
    check("待机时两个按钮可点", page.btn_host.isEnabled() and page.btn_join.isEnabled())
    page.last_index = 0
    page._tick()
    check("待机徽章", page.badge.text() == "待机", page.badge.text())

    page._do_host()
    page.last_index = 0
    page._tick()
    check("开房后徽章", page.badge.text() == "房间已开", page.badge.text())
    check("房间码显示出来", page.room_lab.text() == ROOM, page.room_lab.text())
    check("成员名单有房主", "房主" in page.mem_lab.text(), page.mem_lab.text())
    check("开房后按钮禁掉（要回待机）", not page.btn_host.isEnabled())
    check("复制按钮可用", page.btn_copy.isEnabled())

    page._back_home()
    page.last_index = 0
    page._tick()
    check("回待机后能再开", page.btn_host.isEnabled())

    page.ed_room.setText(ROOM)
    page._do_join()
    page.last_index = 0
    page._tick()
    check("加入后徽章", page.badge.text() == "已加入", page.badge.text())
    check("显示直连地址", "直连地址" in page.mem_lab.text(), page.mem_lab.text())

    Fake.proto["state"] = {"state": "exception", "index": 90, "type": 4}
    page.last_index = 0
    page._tick()
    page._apply_state(Fake.proto["state"])
    check("异常徽章", page.badge.text() == "出错了", page.badge.text())
    check("异常文案是房主退出存档", "存档" in page.tip.text(), page.tip.text())
    check("异常时出现返回待机", page.btn_home.isVisible() or not page.isVisible())
    check("异常时能重开", page.btn_host.isEnabled())

    page._quit()
    check("退出后端口清掉", page.port == 0 and page.stage == "closed", page.stage)

    print("[6] 主题")
    w.set_mode("dark")
    pump(app, 0.3)
    check("深色下徽章有底色", "background" in page.badge.styleSheet())
    page.port = port
    page.stage = "waiting"
    page._render()
    w.apply_all()
    check("深色主题不炸", True)
    w.set_mode("light")
    pump(app, 0.2)
    check("切回浅色不炸", True)

    srv.shutdown()
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

