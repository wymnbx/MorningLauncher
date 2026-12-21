"""额外功能页：先列功能，点进去才是那个功能。

以前这一页直接就是指令生成器，往里加功能没地方放。现在是一层壳：
0 = 功能列表（卡片，点「进入」），1..n = 各个功能自己的整页。
功能页各自独立（指令生成器 WymPage / 皮肤包制作 SkinPackPage），壳只负责切换和返回。
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QScrollArea, QVBoxLayout, QWidget
from PySide6.QtWidgets import QFrame

from uiqt.app import Btn, Card, SmoothStack


class ExtrasPage(QWidget):
    """额外功能：功能列表 + 各功能子页。"""

    FEATURES = [
        ("wym", "指令生成器",
         "WYM 指令页复刻：左边挑指令、右边填参数，一键生成 /give、/tp 这类指令，"
         "Java / 基岩跟随启动器上方那个平台开关。"),
        ("skin", "皮肤包制作",
         "自己拼一个基岩版皮肤包：加皮肤 PNG、给每张起中文名、给整包起名，"
         "生成 .mcpack 分享，或者一键装进当前基岩实例。"),
        ("mapedit", "地图编辑器",
         "类似 Amulet 的存档编辑器：先选是哪个游戏的存档（当前目录 / 各隔离实例 / 各基岩实例），"
         "2D 俯视和 3D 立体两套视图随意切，主世界 / 下界 / 末地都能改，保存前自动备份。"),
    ]

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.sub_pages: dict[str, QWidget] = {}
        self.wrappers: dict[str, QWidget] = {}
        self.setStyleSheet("background: transparent;")
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.stack = SmoothStack(self, scale=0.88, slide=14)
        self.stack.setStyleSheet("QStackedWidget { background: transparent; }")
        v.addWidget(self.stack)

        self.list_page = self._build_list()
        self.stack.addWidget(self.list_page)
        self.wym_page = None
        self.skin_page = None
        self.mapedit_page = None

    # ---------------------------------------------------------------- 列表页
    def _build_list(self) -> QWidget:
        outer = QWidget()
        outer.setStyleSheet("background: transparent;")
        v = QVBoxLayout(outer)
        v.setContentsMargins(0, 0, 0, 0)
        page = Card(self.win, tier="page")
        v.addWidget(page)
        pv = QVBoxLayout(page)
        pv.setContentsMargins(12, 12, 12, 12)
        pv.setSpacing(8)

        head = QVBoxLayout()
        head.setSpacing(0)
        head.addWidget(self.win.lab("额外功能", "text", 14, True))
        self.list_sub = self.win.lab("先选一个功能，再进去用", "faint", 9)
        head.addWidget(self.list_sub)
        pv.addLayout(head)

        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.NoFrame)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sa.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        sa.viewport().setStyleSheet("background: transparent;")
        host = QWidget()
        host.setStyleSheet("background: transparent;")
        self.cards_lay = QVBoxLayout(host)
        self.cards_lay.setContentsMargins(0, 0, 0, 0)
        self.cards_lay.setSpacing(8)
        sa.setWidget(host)
        pv.addWidget(sa, 1)

        self.feature_cards = []
        for key, title, desc in self.FEATURES:
            self.feature_cards.append(self._feature_card(host, key, title, desc))
        self.cards_lay.addStretch(1)
        return outer

    def _feature_card(self, parent, key: str, title: str, desc: str):
        card = Card(self.win, tier="card", parent=parent)
        self.cards_lay.addWidget(card)
        h = QHBoxLayout(card)
        h.setContentsMargins(14, 12, 14, 12)
        h.setSpacing(10)
        txt = QVBoxLayout()
        txt.setSpacing(1)
        name = self.win.lab(title, "text", 12, True)
        sub = self.win.lab(desc, "dim", 9)
        sub.setWordWrap(True)
        txt.addWidget(name)
        txt.addWidget(sub)
        h.addLayout(txt, 1)
        btn = Btn(self.win, "进入", "soft")
        btn.setMinimumWidth(76)
        btn.clicked.connect(lambda _=False, k=key: self.open_feature(k))
        h.addWidget(btn)
        return {"key": key, "card": card, "btn": btn, "sub": sub}

    # ---------------------------------------------------------------- 切换
    def _wrapper(self, key: str, sub: QWidget) -> QWidget:
        """给功能页套一个「← 功能列表 / 功能名」的返回条。"""
        wrap = QWidget()
        wrap.setStyleSheet("background: transparent;")
        v = QVBoxLayout(wrap)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)

        bar = Card(self.win, tier="soft")
        h = QHBoxLayout(bar)
        h.setContentsMargins(8, 6, 10, 6)
        h.setSpacing(8)
        back = Btn(self.win, "← 功能列表", "ghost", small=True)
        back.setMinimumWidth(96)
        back.clicked.connect(self.back)
        h.addWidget(back)
        title = next((t for k, t, _d in self.FEATURES if k == key), key)
        # 功能页自己带标题，这里只留一句淡的面包屑，别重复大字
        h.addWidget(self.win.lab("额外功能 › " + title, "faint", 9))
        h.addStretch(1)
        v.addWidget(bar)
        v.addWidget(sub, 1)
        self.sub_pages[key] = sub
        return wrap

    def _ensure(self, key: str) -> int:
        """按需建子页，返回它在 stack 里的下标。"""
        if key in self.wrappers:
            return self.stack.indexOf(self.wrappers[key])
        if key == "wym":
            from uiqt.wym_page import WymPage
            self.wym_page = WymPage(self.win)
            sub = self.wym_page
        elif key == "skin":
            from uiqt.skinpack_page import SkinPackPage
            self.skin_page = SkinPackPage(self.win)
            sub = self.skin_page
        elif key == "mapedit":
            from uiqt.mapedit_page import MapEditPage
            self.mapedit_page = MapEditPage(self.win)
            sub = self.mapedit_page
        else:
            return 0
        wrap = self._wrapper(key, sub)
        self.wrappers[key] = wrap
        self.stack.addWidget(wrap)
        return self.stack.indexOf(wrap)

    def open_feature(self, key: str) -> None:
        idx = self._ensure(key)
        self.stack.setCurrentIndex(idx)
        sub = self.sub_pages.get(key)
        if sub is not None and hasattr(sub, "apply_theme"):
            try:
                sub.apply_theme()
            except RuntimeError:
                pass

    def back(self) -> None:
        self.stack.setCurrentIndex(0)

    def current_key(self) -> str:
        idx = self.stack.currentIndex()
        if idx <= 0:
            return ""
        for key, wrap in self.wrappers.items():
            if self.stack.widget(idx) is wrap:
                return key
        return ""

    # ---------------------------------------------------------------- 转发
    def apply_theme(self) -> None:
        for key in ("wym", "skin", "mapedit"):
            sub = self.sub_pages.get(key)
            if sub is not None and hasattr(sub, "apply_theme"):
                try:
                    sub.apply_theme()
                except RuntimeError:
                    pass
        pal = self.win.pal
        self.list_sub.setStyleSheet(
            f"background: transparent; border: none; color: {pal['faint']};")

    def set_platform(self, platform: str) -> None:
        for key in ("wym", "skin", "mapedit"):
            sub = self.sub_pages.get(key)
            if sub is not None and hasattr(sub, "set_platform"):
                try:
                    sub.set_platform(platform)
                except RuntimeError:
                    pass
