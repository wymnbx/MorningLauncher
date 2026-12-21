"""联机页（基岩版）：PaperConnect。

Java 版走陶瓦联机（link_page.py），基岩版没有「对局域网开放」这种按钮，联机
方案换成 PaperConnect：房主把本机 19132 上的世界挂进一个 EasyTier 网络，房客
按联机码进同一个网络，然后在游戏里「服务器 → 添加服务器」填虚拟地址。

这一页只做三件事：显示联机码/地址、开房、加入；所有联网动作都在
core/paperconnect.py 的后台线程里，界面 0.6 秒轮询一次状态。
"""
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from core import paperconnect as P
from uiqt.app import Btn, Card, rgba

BADGE = {
    "idle": ("未开始", "plain"),
    "preparing": ("正在准备…", "plain"),
    "waiting": ("待机", "plain"),
    "host-ok": ("房间已开", "hot"),
    "guest-connecting": ("正在找房主…", "hot"),
    "guest-ok": ("已进房间", "hot"),
    "error": ("出错了", "bad"),
    "closed": ("已关闭", "plain"),
}

TIPS = {
    "idle": "房主点「创建房间」拿联机码；加入者把联机码填到右边。",
    "preparing": "第一次会下载 EasyTier（约 35 MB），装一次以后就不下了。",
    "waiting": "先把游戏进到世界里（多人游戏要开着），再点「创建房间」。",
    "host-ok": "联机码发给朋友；你自己在游戏里保持世界开着就行，基岩版会自动在 19132 上广播。",
    "guest-connecting": "正在和房主组网，NAT 难的时候要等十几秒，别急着关。",
    "guest-ok": "进游戏 → 服务器 → 添加服务器，地址填下面这个，然后连。",
    "closed": "已经退出了，点「重新连接」可以重新拉起来。",
}


class PaperPage(QWidget):
    """基岩版联机页。"""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.busy = False
        self.stage = "idle"
        self.msg = ""
        self._build()
        self.timer = QTimer(self)
        self.timer.setInterval(600)
        self.timer.timeout.connect(self._tick)
        self.timer.start()
        bus = getattr(self.win, "bus", None)
        self._done = getattr(bus, "pcDone", None)
        if self._done is not None:
            self._done.connect(self._on_done)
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
        ht.addWidget(self.win.lab("联机 · PaperConnect", "text", 14, True))
        self.sub = self.win.lab("", "faint", 9)
        ht.addWidget(self.sub)
        head.addLayout(ht)
        head.addStretch(1)
        self.badge = self.win.lab("未开始", "faint", 9, True)
        head.addWidget(self.badge)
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
        hint = self.win.lab("先把游戏进到世界里（多人游戏开着），再点下面这个按钮。"
                            "基岩版的世界默认就在 19132 上广播，不用手动开放。", "faint", 8)
        hint.setWordWrap(True)
        hv.addWidget(hint)
        self.btn_host = Btn(self.win, "创建房间", "accent")
        self.btn_host.clicked.connect(self._do_host)
        hv.addWidget(self.btn_host)
        self.lan_lab = self.win.lab("", "faint", 8)
        self.lan_lab.setWordWrap(True)
        hv.addWidget(self.lan_lab)
        hv.addStretch(1)

        guest_card = Card(self.win, tier="card")
        cols.addWidget(guest_card, 1)
        gv = QVBoxLayout(guest_card)
        gv.setContentsMargins(12, 10, 12, 10)
        gv.setSpacing(6)
        gv.addWidget(self.win.lab("我想当加入者", "text", 11, True))
        gh = self.win.lab("把房主给你的联机码贴进来，连上后在游戏里加个服务器就能进。", "faint", 8)
        gh.setWordWrap(True)
        gv.addWidget(gh)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.ed_room = QLineEdit()
        self.ed_room.setPlaceholderText("P/XXXX-XXXX-XXXX-XXXX")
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
        rrow.addWidget(self.win.lab("联机码", "faint", 9))
        self.room_lab = self.win.lab("—", "text", 14, True)
        self.room_lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
        rrow.addWidget(self.room_lab)
        self.btn_copy = Btn(self.win, "复制", "ghost", small=True)
        self.btn_copy.clicked.connect(self._copy_room)
        rrow.addWidget(self.btn_copy)
        rrow.addStretch(1)
        rv.addLayout(rrow)

        arow = QHBoxLayout()
        arow.setSpacing(8)
        arow.addWidget(self.win.lab("服务器地址", "faint", 9))
        self.addr_lab = self.win.lab("—", "text", 12, True)
        self.addr_lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
        arow.addWidget(self.addr_lab)
        self.btn_copy_addr = Btn(self.win, "复制地址", "ghost", small=True)
        self.btn_copy_addr.clicked.connect(self._copy_addr)
        arow.addWidget(self.btn_copy_addr)
        arow.addStretch(1)
        rv.addLayout(arow)

        self.mem_lab = self.win.lab("", "dim", 9)
        self.mem_lab.setWordWrap(True)
        rv.addWidget(self.mem_lab)
        self.empty_lab = self.win.lab(
            "还没有房间 —— 左边点「创建房间」，或者右边把联机码填进来。", "faint", 10)
        self.empty_lab.setAlignment(Qt.AlignCenter)
        rv.addWidget(self.empty_lab, 1)
        self.note_lab = self.win.lab(
            "加入者进游戏后：服务器 → 添加服务器 → 服务器地址填上面这行 → 保存并进服。"
            "房主退出世界，房间就没了。", "faint", 8)
        self.note_lab.setWordWrap(True)
        rv.addWidget(self.note_lab)

        foot = QHBoxLayout()
        foot.setSpacing(6)
        credit = self.win.lab(
            "基岩版联机由 PaperConnect 协议（Round Studio · BedrockBoot/BMCBL）"
            " + EasyTier（Apache-2.0）提供", "dim", 8)
        credit.setWordWrap(True)
        foot.addWidget(credit, 1)
        b_doc = Btn(self.win, "协议文档", "ghost", small=True)
        b_doc.clicked.connect(lambda _=False: QDesktopServices.openUrl(QUrl(P.DOC_URL)))
        foot.addWidget(b_doc)
        b_dir = Btn(self.win, "打开目录", "ghost", small=True)
        b_dir.clicked.connect(self._open_dir)
        foot.addWidget(b_dir)
        v.addLayout(foot)

    def apply_theme(self) -> None:
        self._render()

    def _open_dir(self) -> None:
        try:
            self.win._open_dir(P.bin_dir(self.win.mc_dir()))
        except Exception as e:  # noqa: BLE001
            self.win.status.setText(f"打不开目录：{e}")

    # ---------------------------------------------------------------- 生命周期
    def showEvent(self, ev):
        super().showEvent(ev)
        self._tick()

    def _tick(self) -> None:
        if not self.isVisible():
            return
        st = P.status()
        changed = (st.get("stage") != self.stage or st.get("msg") != self.msg)
        self.stage = str(st.get("stage") or "idle")
        self.msg = str(st.get("msg") or "")
        self._state = st
        if changed:
            self._render()
        else:
            self._render_light(st)

    # ---------------------------------------------------------------- 动作
    def _player(self) -> str:
        try:
            return str(self.win.cfg.get("current_account") or "").strip()
        except Exception:  # noqa: BLE001
            return ""

    def _do_host(self) -> None:
        if self.busy:
            return
        self.busy = True
        self.stage = "preparing"
        self._render()
        self.win.status.setText("正在开房…")

        def work() -> None:
            ok, msg = P.host(self.win.mc_dir(), "", self._player())
            self._done.emit("host", ok, msg)

        import threading
        threading.Thread(target=work, daemon=True).start()

    def _on_done(self, action: str, ok: bool, msg: str) -> None:
        """后台线程开完房/加完房间，回到主线程再动界面。"""
        self.busy = False
        st = P.status()
        self.stage = str(st.get("stage") or "idle")
        self.msg = str(st.get("msg") or "")
        if action == "host":
            if ok:
                self.win.log(f"[PaperConnect] 房间已开 {st.get('room')}", "ok")
                self.win.status.setText("PaperConnect：房间已开")
            else:
                self.win.log(f"[PaperConnect] {msg}", "err")
                self.win.status.setText(msg)
        else:
            if ok:
                self.win.log(f"[PaperConnect] 已加入 {st.get('room') or ''}", "ok")
                self.win.status.setText("PaperConnect：已进房间")
            else:
                self.win.log(f"[PaperConnect] {msg}", "err")
                self.win.status.setText(msg)
        self._render(st)

    def _do_join(self) -> None:
        if self.busy:
            return
        code = (self.ed_room.text() or "").strip()
        room = P.norm_room(code)
        if not room:
            self.win.status.setText("联机码不对，样子是 P/XXXX-XXXX-XXXX-XXXX")
            return
        if not P.room_ok(room):
            self.win.log("[PaperConnect] 联机码校验位不对，还是按你填的试一下", "dim")
        self.busy = True
        self.stage = "guest-connecting"
        self._render()
        self.win.status.setText("正在找房主…")

        def work() -> None:
            ok, msg = P.join(self.win.mc_dir(), room, self._player())
            self._done.emit("join", ok, msg)

        import threading
        threading.Thread(target=work, daemon=True).start()

    def _restart(self) -> None:
        P.stop()
        self.stage = "idle"
        self.msg = ""
        self._render()

    def _quit(self) -> None:
        P.stop()
        self.win.status.setText("已退出 PaperConnect 联机")
        self._render()

    def _copy_room(self) -> None:
        room = str((self._state or {}).get("room") or "")
        if room:
            QApplication.clipboard().setText(room)
            self.win.status.setText("联机码已复制")

    def _addr(self, st: dict | None = None) -> str:
        """从状态快照里算「服务器地址」，别去问模块要（界面上的可能是旧快照）。"""
        st = st if isinstance(st, dict) else (getattr(self, "_state", None) or {})
        ip = str(st.get("host_ip") or "")
        if not ip:
            return ""
        return f"{ip}:{int(st.get('game_port') or P.GAME_PORT)}"

    def _copy_addr(self) -> None:
        addr = self._addr()
        if addr:
            QApplication.clipboard().setText(addr)
            self.win.status.setText(f"服务器地址已复制：{addr}")

    # ---------------------------------------------------------------- 渲染
    def _tone(self, tone: str) -> tuple[str, str]:
        pal = self.win.pal
        dark = pal["text"] == "#ffffff"
        if tone == "bad":
            return (rgba("#ff8a8a", 0.22) if dark else rgba("#d62828", 0.12),
                    "#ffb4b4" if dark else "#8f1418")
        if tone == "hot":
            return rgba(pal["accent"], 0.22), pal["text"]
        return (rgba(pal["tone_widget"], min(1.0, self.win.alpha + 0.18)), pal["faint"])

    def _render(self, st: dict | None = None) -> None:
        # 一定要拿最新快照：房主/房客刚开完那一刻，界面可能是旧快照（房间码还是空的）
        if not isinstance(st, dict) or not st:
            st = P.status()
        self._state = st
        label, tone = BADGE.get(self.stage, ("未知", "plain"))
        self.badge.setText(label)
        bg, fg = self._tone(tone)
        self.badge.setStyleSheet(
            f"QLabel {{ background: {bg}; color: {fg};"
            f" border-radius: {max(2, self.win.radius - 10)}px; padding: 3px 9px; }}")

        role = str(st.get("role") or "")
        if self.stage == "preparing":
            self.sub.setText("正在准备 PaperConnect（首次会下载 EasyTier 约 35 MB）…")
        elif self.stage == "host-ok":
            self.sub.setText("房间已开 · 把联机码发给朋友，地址让他们填进「添加服务器」")
        elif self.stage == "guest-ok":
            self.sub.setText(f"已进房间 · 延迟 {int(st.get('lat') or 0)} ms · 游戏端口 "
                             f"{int(st.get('game_port') or P.GAME_PORT)}")
        elif self.stage == "guest-connecting":
            self.sub.setText("正在和房主组网并握手…")
        elif self.stage == "error":
            self.sub.setText(self.msg or "出错了")
        elif self.stage == "closed":
            self.sub.setText("已退出，点「重新连接」再拉起来")
        else:
            self.sub.setText("基岩版联机：PaperConnect + EasyTier（只服务基岩版）")

        self.tip.setText(self.msg if self.stage == "error" else TIPS.get(self.stage, ""))
        self.room_lab.setText(str(st.get("room") or "—"))
        addr = self._addr(st)
        self.addr_lab.setText(addr or "—")
        self.btn_copy.setEnabled(bool(st.get("room")))
        self.btn_copy_addr.setEnabled(bool(addr))
        self.lan_lab.setText("本机 19132：已检测到世界在广播" if st.get("lan")
                             else "本机 19132：还没检测到世界（先进存档把世界开着）")
        players = st.get("players") or []
        if players:
            names = []
            for p in players:
                names.append(f"{p.get('player') or '匿名'}"
                             f"（{'房主' if p.get('isRoomHost') else '加入者'}）")
            self.mem_lab.setText("在房间里：" + "、".join(names))
        else:
            self.mem_lab.setText("")
        self.empty_lab.setVisible(not (st.get("room") or players))
        can_start = self.stage in ("idle", "closed", "waiting", "error") and not self.busy
        self.btn_host.setEnabled(can_start)
        self.btn_join.setEnabled(can_start)
        self.btn_quit.setEnabled(bool(role))
        self.btn_re.setEnabled(self.stage in ("closed", "error"))

    def _render_light(self, st: dict) -> None:
        """状态没变时只刷新会变的那几个字（玩家名单、延迟、19132 探测）。"""
        players = st.get("players") or []
        if players:
            names = []
            for p in players:
                names.append(f"{p.get('player') or '匿名'}"
                             f"（{'房主' if p.get('isRoomHost') else '加入者'}）")
            self.mem_lab.setText("在房间里：" + "、".join(names))
        self.lan_lab.setText("本机 19132：已检测到世界在广播" if st.get("lan")
                             else "本机 19132：还没检测到世界（先进存档把世界开着）")
        self.addr_lab.setText(self._addr(st) or "—")
