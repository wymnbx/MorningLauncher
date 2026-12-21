"""联机页：把 Terracotta | 陶瓦联机 接进启动器。

陶瓦联机是个独立的开源程序（AGPL-3.0，基于 EasyTier），我们不改它、只通过它
在 127.0.0.1 上开的 HTTP 接口开房 / 加入 / 读房间状态 —— 这是它许可证里明确
允许的用法，条件是在界面上明显标注版权（下面那行署名就是干这个的）。
首次进来会自己下载到 .minecraft/terracotta/，所以不会把 exe 撑大。
文档：https://burningtnt.github.io/Terracotta/
"""
import threading

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLineEdit, QVBoxLayout,
                               QWidget)

from core import terracotta
from uiqt.app import Btn, Card, rgba

EXCEPTION_TEXT = {
    0: "连不上房主：房间可能已经关了，或者网络不稳",
    1: "和房主的连接断了",
    2: "你这边 EasyTier 崩了，点「重新连接」再来一次",
    3: "房主那边 EasyTier 崩了，让房主重开房间",
    4: "房主退出了存档，房间自动关闭",
    5: "陶瓦联机的协议出错，这个得反馈给它的作者",
}

BADGE = {
    "idle": ("未连接", "plain"),
    "preparing": ("正在准备…", "plain"),
    "waiting": ("待机", "plain"),
    "host-scanning": ("正在找你的世界", "hot"),
    "host-starting": ("正在创建房间", "hot"),
    "host-ok": ("房间已开", "hot"),
    "guest-connecting": ("正在加入…", "hot"),
    "guest-starting": ("正在组网…", "hot"),
    "guest-ok": ("已加入", "hot"),
    "exception": ("出错了", "bad"),
    "error": ("没能起来", "bad"),
    "closed": ("已关闭", "plain"),
}

TIPS = {
    "preparing": "正在准备联机组件，稍等一下就好。",
    "waiting": "房主先在游戏里对局域网开放；加入者把邀请码填进来。"
               "陶瓦联机只服务 Java 版，正版和离线都能用。",
    "host-scanning": "正在扫你本机的 Minecraft 局域网端口 —— 记得先进存档，按 Esc，"
                     "点「对局域网开放」，扫到就自动开房。",
    "host-starting": "已经扫到你的世界，正在开房间…",
    "host-ok": "房间开好了，把房间码发给朋友。有人在服务器里进进出出时，名单会自动刷新。",
    "guest-connecting": "正在连房主…",
    "guest-starting": "正在和房主组网，NAT 越难等得越久，别急着关。",
    "guest-ok": "已经进房间了，回游戏的「多人游戏」列表刷新一下，会出现「陶瓦联机大厅」。",
    "closed": "联机组件已经关掉了，点「重新连接」可以重新拉起来。",
}


class LinkPage(QWidget):
    """联机页。下载/启动/HTTP 全在后台线程，界面只做 0.6 秒一次的轮询。"""

    _ready = Signal(object)

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.port = 0
        self.stage = "idle"
        self.stage_msg = ""
        self.room = ""
        self.direct = ""
        self.profiles = []
        self.last_index = -1
        self.fails = 0
        self.busy = False
        self.dl_hint = ""
        self.setStyleSheet("background: transparent;")
        self._build()
        self._ready.connect(self._on_ready)
        self.timer = QTimer(self)
        self.timer.setInterval(600)
        self.timer.timeout.connect(self._tick)
        self.timer.start()
        self._render()

    # ---------------------------------------------------------------- 结构
    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        page = Card(self.win, tier="page")
        outer.addWidget(page)
        v = QVBoxLayout(page)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(8)
        ht = QVBoxLayout()
        ht.setSpacing(0)
        ht.addWidget(self.win.lab("联机 · 陶瓦联机", "text", 14, True))
        self.sub = self.win.lab("", "faint", 9)
        ht.addWidget(self.sub)
        head.addLayout(ht)
        head.addStretch(1)
        self.badge = self.win.lab("未连接", "faint", 9, True)
        head.addWidget(self.badge)
        self.btn_home = Btn(self.win, "返回待机", "soft", small=True)
        self.btn_home.clicked.connect(self._back_home)
        head.addWidget(self.btn_home)
        self.btn_re = Btn(self.win, "重新连接", "soft")
        self.btn_re.clicked.connect(self._restart)
        head.addWidget(self.btn_re)
        self.btn_quit = Btn(self.win, "退出联机", "soft")
        self.btn_quit.clicked.connect(self._quit)
        head.addWidget(self.btn_quit)
        v.addLayout(head)

        self.tip = self.win.lab("", "dim", 9)
        self.tip.setWordWrap(True)
        v.addWidget(self.tip)

        cols = QHBoxLayout()
        cols.setSpacing(8)
        v.addLayout(cols)

        host_card = Card(self.win, tier="card")
        cols.addWidget(host_card, 1)
        hv = QVBoxLayout(host_card)
        hv.setContentsMargins(12, 10, 12, 10)
        hv.setSpacing(6)
        hv.addWidget(self.win.lab("我想当房主", "text", 11, True))
        hint = self.win.lab("先在游戏里进存档，按 Esc → 对局域网开放，再点下面这个按钮。",
                            "faint", 8)
        hint.setWordWrap(True)
        hv.addWidget(hint)
        self.btn_host = Btn(self.win, "创建房间", "accent")
        self.btn_host.clicked.connect(self._do_host)
        hv.addWidget(self.btn_host)
        hv.addStretch(1)

        guest_card = Card(self.win, tier="card")
        cols.addWidget(guest_card, 1)
        gv = QVBoxLayout(guest_card)
        gv.setContentsMargins(12, 10, 12, 10)
        gv.setSpacing(6)
        gv.addWidget(self.win.lab("我想当加入者", "text", 11, True))
        gh = self.win.lab("把房主给你的邀请码贴进来，进房间后回「多人游戏」列表刷一下。",
                          "faint", 8)
        gh.setWordWrap(True)
        gv.addWidget(gh)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.ed_room = QLineEdit()
        self.ed_room.setPlaceholderText("U/XXXX-XXXX-XXXX-XXXX")
        self.ed_room.returnPressed.connect(self._do_join)
        row.addWidget(self.ed_room, 1)
        self.btn_join = Btn(self.win, "加入", "accent")
        self.btn_join.clicked.connect(self._do_join)
        row.addWidget(self.btn_join)
        gv.addLayout(row)
        gv.addStretch(1)

        room_card = Card(self.win, tier="card")
        v.addWidget(room_card, 1)
        rv = QVBoxLayout(room_card)
        rv.setContentsMargins(12, 10, 12, 10)
        rv.setSpacing(4)
        rrow = QHBoxLayout()
        rrow.setSpacing(8)
        rrow.addWidget(self.win.lab("房间码", "faint", 9))
        self.room_lab = self.win.lab("—", "text", 14, True)
        self.room_lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
        rrow.addWidget(self.room_lab)
        self.btn_copy = Btn(self.win, "复制", "ghost", small=True)
        self.btn_copy.clicked.connect(self._copy)
        rrow.addWidget(self.btn_copy)
        rrow.addStretch(1)
        rv.addLayout(rrow)
        self.mem_lab = self.win.lab("", "dim", 9)
        self.mem_lab.setWordWrap(True)
        rv.addWidget(self.mem_lab)
        # 待机时这块是空的，放一句居中的话，别留一大片白
        self.empty_lab = self.win.lab(
            "还没有房间 —— 左边点「创建房间」，或者右边把邀请码填进来。", "faint", 10)
        self.empty_lab.setAlignment(Qt.AlignCenter)
        rv.addWidget(self.empty_lab, 1)
        self.note_lab = self.win.lab(
            "进游戏后没看到「陶瓦联机大厅」？回多人游戏列表按一下刷新（F5）。"
            "房主退出存档，房间会自动关。",
            "faint", 8)
        self.note_lab.setWordWrap(True)
        rv.addWidget(self.note_lab)

        foot = QHBoxLayout()
        foot.setSpacing(6)
        credit = self.win.lab(
            "联机由 Terracotta | 陶瓦联机 提供 © burningtnt · AGPL-3.0 · 基于 EasyTier 开源项目",
            "dim", 8)
        credit.setWordWrap(True)
        foot.addWidget(credit, 1)
        b_doc = Btn(self.win, "项目文档", "ghost", small=True)
        b_doc.clicked.connect(
            lambda _=False: QDesktopServices.openUrl(QUrl(terracotta.HOME_URL)))
        foot.addWidget(b_doc)
        b_dir = Btn(self.win, "打开目录", "ghost", small=True)
        b_dir.clicked.connect(self._open_dir)
        foot.addWidget(b_dir)
        v.addLayout(foot)

    def apply_theme(self) -> None:
        self._render()

    def _open_dir(self) -> None:
        try:
            self.win._open_dir(terracotta.bin_dir(self.win.mc_dir()))
        except Exception as e:  # noqa: BLE001
            self.win.status.setText(f"打不开目录：{e}")

    # ---------------------------------------------------------------- 生命周期
    def showEvent(self, ev):
        super().showEvent(ev)
        if not self.port and not self.busy and self.stage in ("idle", "closed"):
            self._ensure()

    def _ensure(self) -> None:
        if self.busy or self.port:
            return
        self.busy = True
        self.stage = "preparing"
        self.stage_msg = ""
        self.dl_hint = ""
        self._render()
        threading.Thread(target=self._worker, daemon=True).start()

    def _restart(self) -> None:
        if self.port:
            terracotta.goodbye(self.port)
        self.port = 0
        self.fails = 0
        self.last_index = -1
        self.room = ""
        self.direct = ""
        self.profiles = []
        self.busy = False
        self.stage = "idle"
        self._ensure()

    def _worker(self) -> None:
        lines = []
        mc = self.win.mc_dir()

        def note(m: str) -> None:
            lines.append(m)

        def prog(got: int, total: int) -> None:
            pct = int(got * 100 / total) if total else 0
            self.dl_hint = (f"正在下载陶瓦联机 {pct}%"
                            f"（{got / 1048576:.1f}/{total / 1048576:.1f} MB）")

        ok, err = False, ""
        port = 0
        try:
            ok, err = terracotta.install(mc, log=note, progress=prog)
            if ok:
                ok, err, port = terracotta.start(mc, log=note)
        except Exception as e:  # noqa: BLE001
            ok, err, port = False, str(e), 0
        self._ready.emit({"ok": ok, "msg": err, "port": port, "lines": lines})

    def _on_ready(self, d: dict) -> None:
        self.busy = False
        self.dl_hint = ""
        for ln in d.get("lines") or []:
            self.win.log(f"[陶瓦联机] {ln}", "dim")
        if d.get("ok"):
            self.port = int(d.get("port") or 0)
            self.stage = "waiting"
            self.stage_msg = ""
            self.last_index = -1
            self.fails = 0
            self.win.log(f"[陶瓦联机] 已就绪，端口 {self.port}", "ok")
            self.win.status.setText("陶瓦联机已就绪")
        else:
            self.port = 0
            self.stage = "error"
            self.stage_msg = str(d.get("msg") or "启动失败")
            self.win.log(f"[陶瓦联机] {self.stage_msg}", "err")
            self.win.status.setText(self.stage_msg)
        self._render()

    # ---------------------------------------------------------------- 轮询
    def _tick(self) -> None:
        if not self.isVisible():
            return
        if self.busy:
            if self.dl_hint:
                self.sub.setText(self.dl_hint)
            return
        if not self.port:
            return
        s = terracotta.state(self.port)
        if s is None:
            self.fails += 1
            if self.fails >= 5:
                self.port = 0
                self.stage = "error"
                self.stage_msg = "陶瓦联机没响应了（被关掉或崩了），点「重新连接」"
                self._render()
            return
        self.fails = 0
        try:
            idx = int(s.get("index") or 0)
        except (TypeError, ValueError):
            idx = 0
        if idx == self.last_index:
            return
        self.last_index = idx
        self._apply_state(s)

    def _apply_state(self, s: dict) -> None:
        st = str(s.get("state") or "waiting")
        self.stage = st
        if s.get("room"):
            self.room = str(s.get("room"))
        if st == "waiting":            # 回待机了，旧房间码不能再挂在那儿
            self.room = ""
            self.direct = ""
            self.profiles = []
        else:
            self.direct = str(s.get("url") or "")
            self.profiles = list(s.get("profiles") or [])
        if st == "exception":
            try:
                kind = int(s.get("type") or 0)
            except (TypeError, ValueError):
                kind = 0
            self.stage_msg = EXCEPTION_TEXT.get(kind, "未知异常")
        else:
            self.stage_msg = ""
        if st in ("host-scanning", "host-starting", "host-ok"):
            self.win.status.setText("陶瓦联机：房主模式")
        elif st in ("guest-connecting", "guest-starting", "guest-ok"):
            self.win.status.setText("陶瓦联机：加入者模式")
        self._render()

    # ---------------------------------------------------------------- 动作
    def _player(self) -> str:
        try:
            return str(self.win.cfg.get("current_account") or "").strip()
        except Exception:  # noqa: BLE001
            return ""

    def _do_host(self) -> None:
        if not self.port:
            self.win.status.setText("陶瓦联机还没起来")
            return
        ok, msg = terracotta.host(self.port, player=self._player(),
                                  nodes=terracotta.nodes_for(self.win.mc_dir()))
        if ok:
            self.win.log("[陶瓦联机] 开始扫本机的局域网世界", "dim")
            self.win.status.setText("正在扫描你的 Minecraft 世界…")
            self.last_index = -1
        else:
            self.win.status.setText(msg)
            self.win.log("[陶瓦联机] " + msg, "err")

    def _do_join(self) -> None:
        room = (self.ed_room.text() or "").strip().replace(" ", "")
        if not room:
            self.win.status.setText("先填邀请码")
            return
        if not self.port:
            self.win.status.setText("陶瓦联机还没起来")
            return
        ok, msg = terracotta.join(self.port, room, player=self._player(),
                                  nodes=terracotta.nodes_for(self.win.mc_dir()))
        if ok:
            self.win.log(f"[陶瓦联机] 正在加入 {room}", "dim")
            self.win.status.setText("正在加入房间…")
            self.last_index = -1
        else:
            self.win.status.setText(msg)
            self.win.log("[陶瓦联机] " + msg, "err")

    def _back_home(self) -> None:
        if not self.port:
            return
        ok, msg = terracotta.home(self.port)
        self.win.status.setText("已回到待机" if ok else msg)
        self.room = ""
        self.direct = ""
        self.profiles = []
        self.last_index = -1
        self.stage = "waiting"
        self.stage_msg = ""
        self._render()

    def _quit(self) -> None:
        if self.port:
            terracotta.goodbye(self.port)
        self.port = 0
        self.stage = "closed"
        self.room = ""
        self.direct = ""
        self.profiles = []
        self.last_index = -1
        self.win.status.setText("已退出陶瓦联机")
        self._render()

    def _copy(self) -> None:
        if self.room:
            QApplication.clipboard().setText(self.room)
            self.win.status.setText("房间码已复制")

    # ---------------------------------------------------------------- 渲染
    def _render(self) -> None:
        pal = self.win.pal
        dark = pal["text"] == "#ffffff"
        label, tone = BADGE.get(self.stage, ("未知", "plain"))
        self.badge.setText(label)
        if tone == "bad":
            bg = rgba("#ff8a8a", 0.22) if dark else rgba("#d62828", 0.12)
            fg = "#ffb4b4" if dark else "#8f1418"
        elif tone == "hot":
            bg = rgba(pal["accent"], 0.22)
            fg = pal["text"]
        else:
            bg = rgba(pal["tone_widget"], min(1.0, self.win.alpha + 0.18))
            fg = pal["faint"]
        self.badge.setStyleSheet(
            f"QLabel {{ background: {bg}; color: {fg};"
            f" border-radius: {max(2, self.win.radius - 10)}px; padding: 3px 9px; }}")

        if self.stage == "preparing":
            self.sub.setText(self.dl_hint or "正在准备陶瓦联机（首次会下载约 8 MB）…")
        elif self.stage == "waiting":
            self.sub.setText(f"联机组件已就绪（端口 {self.port}）· 开房和加入都在下面")
        elif self.stage == "closed":
            self.sub.setText("联机组件已关闭，点「重新连接」再拉起来")
        elif self.port:
            self.sub.setText(f"联机组件在跑（端口 {self.port}）")
        elif self.stage == "error":
            self.sub.setText(self.stage_msg or "启动失败")
        else:
            self.sub.setText("第一次进这一页会自动下载陶瓦联机")

        if self.stage in ("exception", "error"):
            self.tip.setText(self.stage_msg)
        else:
            self.tip.setText(TIPS.get(self.stage, ""))

        self.room_lab.setText(self.room or "—")
        self.btn_copy.setEnabled(bool(self.room))
        if self.profiles:
            names = []
            for p in self.profiles:
                kind = {"HOST": "房主", "LOCAL": "本机", "GUEST": "加入者"}.get(
                    str(p.get("kind") or ""), "玩家")
                names.append(f"{p.get('name') or '匿名'}（{kind}）")
            extra = f"　直连地址：{self.direct}" if self.direct else ""
            self.mem_lab.setText("在房间里：" + "、".join(names) + extra)
        elif self.stage == "exception":
            self.mem_lab.setText(self.stage_msg)
        else:
            self.mem_lab.setText("")
        self.empty_lab.setVisible(not (self.room or self.profiles))

        can_start = bool(self.port) and self.stage in ("waiting", "exception")
        self.btn_host.setEnabled(can_start)
        self.btn_join.setEnabled(can_start)
        self.btn_quit.setEnabled(bool(self.port))
        self.btn_home.setVisible(self.stage == "exception")
