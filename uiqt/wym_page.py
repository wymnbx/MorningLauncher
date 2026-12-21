"""额外功能：WYM 指令生成器（Qt 原生复刻版）。

数据与生成规则全部来自原页面导出的 core/wym_data.json + core/wym.py，
界面按原页面的排法重画：左栏指令树、右栏参数表单、底部生成结果。
平台跟随启动器（基岩/Java 不在这里另选），配色跟随主题与壁纸。
"""
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QDialog, QFrame,
                               QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QPlainTextEdit, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

from core import wym
from uiqt.app import GlassDialog   # 小窗外壳和主窗同一套圆角/底色/主题


def _rgba(hex_color: str, alpha: float) -> str:
    c = QColor(hex_color)
    return "rgba(%d,%d,%d,%d)" % (c.red(), c.green(), c.blue(), int(round(max(0.0, min(1.0, alpha)) * 255)))


def _mono(size: int = 10) -> QFont:
    f = QFont("Consolas", size)
    f.setStyleHint(QFont.Monospace)
    return f


def _plain_btn_qss(pal: dict, alpha: float, radius: int, aligned: bool = False) -> str:
    align = " text-align: left; padding-left: 11px;" if aligned else ""
    return (f"QPushButton {{ background: {_rgba(pal['tone_widget'], min(1.0, alpha + 0.22))};"
            f" color: {pal['text']}; border: 1px solid {pal['inner_edge']};"
            f" border-radius: {max(2, radius - 8)}px; padding: 5px 13px;{align} }}"
            f"QPushButton:hover {{ background: {pal['accent']}; color: {pal['accent_fg']}; }}")


class PickerDialog(GlassDialog):
    """通用列表选择：物品、方块、附魔、槽位、规则…… 一律点中文名。"""

    def __init__(self, win, title: str, rows: list, current: str = "", placeholder: str = "",
                 allow_empty: bool = False, custom_hint: str = ""):
        super().__init__(win, title, 640, 560)
        self.rows = rows
        self.picked = current or ""
        v = self.body
        v.setSpacing(8)

        self.search = QLineEdit()
        self.search.setPlaceholderText(placeholder or "搜中文名或 ID")
        v.addWidget(self.search)

        self.listw = QListWidget()
        v.addWidget(self.listw, 1)

        foot = QHBoxLayout()
        self.custom = QLineEdit()
        self.custom.setPlaceholderText(custom_hint or "找不到？直接填 ID")
        foot.addWidget(self.custom, 1)
        if allow_empty:
            b0 = QPushButton("留空")
            b0.clicked.connect(self._empty)
            foot.addWidget(b0)
        b1 = QPushButton("使用")
        b1.clicked.connect(self._use)
        foot.addWidget(b1)
        v.addLayout(foot)

        self.search.textChanged.connect(lambda _t: self._fill())
        self.listw.itemDoubleClicked.connect(lambda _i: self._use())
        self._fill()
        self._style()

    def _style(self) -> None:
        pal, a, r = self.win.pal, self.win.alpha, self.win.radius
        self.listw.setStyleSheet(
            f"QListWidget {{ background: {_rgba(pal['tone_inner'], min(1.0, a + 0.10))};"
            f" color: {pal['text']}; border: 1px solid {pal['edge']};"
            f" border-radius: {max(2, r - 8)}px; padding: 2px; }}"
            f"QListWidget::item {{ padding: 6px 9px; border-radius: 6px; }}"
            f"QListWidget::item:selected {{ background: {pal['accent']}; color: {pal['accent_fg']}; }}")
        for b in self.findChildren(QPushButton):
            if b is self.btn_x:
                continue
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(_plain_btn_qss(pal, a, r))

    def _fill(self) -> None:
        q = (self.search.text() or "").strip().lower()
        self.listw.clear()
        rows = self.rows
        if q:
            rows = [r for r in rows
                    if q in str(r[1]).lower() or q in str(r[0]).lower()
                    or (len(r) > 2 and q in str(r[2]).lower())]
            rows.sort(key=lambda r: (0 if str(r[1]).lower() == q else
                                     (1 if str(r[1]).lower().startswith(q) else 2), len(str(r[1]))))
        for r in rows[:400]:
            rid, nm = str(r[0]), str(r[1])
            extra = str(r[2]) if len(r) > 2 else ""
            it = QListWidgetItem("%s   %s%s" % (nm, rid, ("   " + extra) if extra else ""))
            it.setData(Qt.UserRole, rid)
            it.setForeground(QColor(self.win.pal["text"]))
            it.setToolTip((rid + "\n" + extra) if extra else rid)
            self.listw.addItem(it)
        if self.listw.count() == 0:
            it = QListWidgetItem("没有匹配项，试试下面的自定义 ID")
            it.setForeground(QColor(self.win.pal["faint"]))
            self.listw.addItem(it)

    def _empty(self) -> None:
        self.picked = ""
        super().accept()

    def _use(self) -> None:
        custom = (self.custom.text() or "").strip()
        if custom:
            self.picked = custom
        else:
            cur = self.listw.currentItem()
            if cur and cur.data(Qt.UserRole):
                self.picked = cur.data(Qt.UserRole)
            elif self.picked:
                self.picked = self.picked
        super().accept()

    def value(self) -> str:
        return self.picked


class NbtDialog(GlassDialog):
    """NBT 编辑器：勾标签 → 填值 → 自动拼出组件串，键名完全不用手打。"""

    def __init__(self, win, ver: str, mode: str, item_id: str, state: dict, title: str):
        super().__init__(win, title or "NBT 编辑器", 660, 620)
        self.ver, self.mode, self.item_id = ver, mode, item_id
        self.state = state
        tabs = wym.nbt_tabs(ver)
        self.tab = tabs[0][0] if tabs else "item"
        v = self.body
        v.setSpacing(8)
        self.tabbar = QHBoxLayout()
        self.tabbar.setSpacing(6)
        v.addLayout(self.tabbar)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.scroll.viewport().setStyleSheet("background: transparent;")
        self.host = QWidget()
        self.host.setStyleSheet("background: transparent;")
        self.rows = QVBoxLayout(self.host)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(6)
        self.scroll.setWidget(self.host)
        v.addWidget(self.scroll, 1)
        self.preview = QLabel("")
        self.preview.setWordWrap(True)
        self.preview.setFont(_mono(9))
        v.addWidget(self.preview)
        foot = QHBoxLayout()
        b_clear = QPushButton("全部清空")
        b_clear.clicked.connect(self._clear)
        b_ok = QPushButton("用这个")
        b_ok.clicked.connect(self.accept)
        foot.addWidget(b_clear)
        foot.addStretch(1)
        foot.addWidget(b_ok)
        v.addLayout(foot)
        self._build_tabs()
        self._render()
        self._style()

    def _style(self) -> None:
        pal, a, r = self.win.pal, self.win.alpha, self.win.radius
        for b in self.findChildren(QPushButton):
            if b is self.btn_x:
                continue
            b.setCursor(Qt.PointingHandCursor)
            if b.property("mltab"):
                b.setStyleSheet(
                    f"QPushButton {{ background: {_rgba(pal['tone_widget'], min(1.0, a + 0.14))};"
                    f" color: {pal['dim']}; border: 1px solid {pal['inner_edge']};"
                    f" border-radius: {max(2, r - 10)}px; padding: 4px 12px; }}"
                    f"QPushButton:checked {{ background: {pal['accent']}; color: {pal['accent_fg']};"
                    " font-weight: bold; }")
            else:
                b.setStyleSheet(_plain_btn_qss(pal, a, r))
        self.preview.setStyleSheet(self._preview_qss())

    def _preview_qss(self) -> str:
        pal, a, r = self.win.pal, self.win.alpha, self.win.radius
        return (f"color: {pal['dim']}; background: {_rgba(pal['tone_inner'], min(1.0, a + 0.12))};"
                f" border: 1px solid {pal['edge']}; border-radius: {max(2, r - 8)}px; padding: 8px;")

    def _build_tabs(self) -> None:
        while self.tabbar.count():
            w = self.tabbar.takeAt(0).widget()
            if w:
                w.deleteLater()
        group = QButtonGroup(self)
        for key, label in wym.nbt_tabs(self.ver):
            b = QPushButton(label)
            b.setProperty("mltab", True)
            b.setCheckable(True)
            b.setChecked(key == self.tab)
            b.clicked.connect(lambda _=False, k=key: self._switch(k))
            group.addButton(b)
            self.tabbar.addWidget(b)
        self.tabbar.addStretch(1)
        self._style()

    def _switch(self, tab: str) -> None:
        self.tab = tab
        self._build_tabs()
        self._render()

    def _entry(self, d: dict) -> dict:
        e = self.state.get(d["k"])
        if e is None:
            e = wym.new_nbt_entry(d)
            self.state[d["k"]] = e
        if d.get("t") == "attrs" and not e.get("attrs"):
            e["attrs"] = [{"t": "minecraft:attack_damage", "a": "10",
                           "o": "add_value", "s": "mainhand"}]
        return e

    def _clear_rows(self) -> None:
        while self.rows.count():
            item = self.rows.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()

    def _def(self, k: str):
        for d in wym.nbt_all(self.ver):
            if d["k"] == k:
                return d
        return None

    def _render(self) -> None:
        self._clear_rows()
        pal = self.win.pal
        defs = wym.nbt_list(self.ver, self.tab)
        if not defs:
            lb = QLabel("这个版本用不到这一类 NBT")
            lb.setStyleSheet(f"color: {pal['faint']}; border: none;")
            self.rows.addWidget(lb)
        for d in defs:
            e = self._entry(d)
            card = QFrame()
            on = bool(e.get("on"))
            card.setStyleSheet(
                f"QFrame {{ background: {_rgba(pal['tone_card'], min(1.0, self.win.alpha + 0.16))};"
                f" border: 1px solid {(_rgba(pal['accent'], 0.55) if on else pal['inner_edge'])};"
                f" border-radius: 8px; }}")
            h = QHBoxLayout(card)
            h.setContentsMargins(8, 7, 8, 7)
            h.setSpacing(8)
            tick = QPushButton("✓" if on else "+")
            tick.setFixedSize(26, 26)
            tick.clicked.connect(lambda _=False, k=d["k"]: self._toggle(k))
            h.addWidget(tick)
            col = QVBoxLayout()
            col.setSpacing(1)
            t1 = QLabel(d.get("n") or d["k"])
            t1.setFont(QFont("Microsoft YaHei UI", 10, QFont.Bold))
            t1.setStyleSheet(f"color: {pal['text']}; border: none; background: transparent;")
            t2 = QLabel(d["k"])
            t2.setFont(_mono(8))
            t2.setStyleSheet(f"color: {pal['faint']}; border: none; background: transparent;")
            t3 = QLabel(d.get("d") or "")
            t3.setWordWrap(True)
            t3.setStyleSheet(f"color: {pal['dim']}; border: none; background: transparent;")
            col.addWidget(t1)
            col.addWidget(t2)
            col.addWidget(t3)
            h.addLayout(col, 1)
            if on:
                h.addWidget(self._editor(d, e))
            self.rows.addWidget(card)
        self.rows.addStretch(1)
        self._preview()

    def _editor(self, d: dict, e: dict) -> QWidget:
        t = d.get("t")
        box = QWidget()
        box.setStyleSheet("background: transparent; border: none;")
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(5)
        if t == "bool":
            for label, val in (("开", "1"), ("关", "0")):
                b = QPushButton(label)
                b.setCheckable(True)
                b.setChecked((str(e.get("v")) != "0") if val == "1" else (str(e.get("v")) == "0"))
                b.clicked.connect(lambda _=False, v=val, k=d["k"]: self._setv(k, v))
                h.addWidget(b)
            return box
        if t == "ench":
            opt = wym.find_opt("enchList", e.get("ench") or "sharpness")
            b = QPushButton("附 · " + str(opt[1]))
            b.clicked.connect(lambda _=False, k=d["k"]: self._pick_ench(k))
            h.addWidget(b)
            lvl = QLineEdit(str(e.get("lvl") or "1"))
            lvl.setFixedWidth(62)
            lvl.setPlaceholderText("等级")
            lvl.textChanged.connect(lambda v, k=d["k"]: self._set_lvl(k, v))
            h.addWidget(lvl)
            return box
        if t == "opt":
            for code, label in d.get("o") or []:
                b = QPushButton(str(label))
                b.setCheckable(True)
                b.setChecked(str(e.get("v") or d.get("def")) == str(code))
                b.clicked.connect(lambda _=False, k=d["k"], v=str(code): self._setv(k, v))
                h.addWidget(b)
            return box
        if t == "blocklist":
            v = QVBoxLayout()
            v.setSpacing(4)
            chips = QHBoxLayout()
            chips.setSpacing(4)
            for bid in wym._split_list(str(e.get("v") or "")):
                cb = QPushButton(str(wym.find_item(bid)["nm"]) + " ✕")
                cb.setToolTip(bid)
                cb.clicked.connect(lambda _=False, k=d["k"], x=bid: self._drop_block(k, x))
                chips.addWidget(cb)
            add = QPushButton("+ 加方块")
            add.clicked.connect(lambda _=False, k=d["k"]: self._pick_block(k))
            chips.addWidget(add)
            chips.addStretch(1)
            v.addLayout(chips)
            h.addLayout(v, 1)
            return box
        if t == "attrs":
            v = QVBoxLayout()
            v.setSpacing(4)
            for i, r in enumerate(e.get("attrs") or []):
                row = QHBoxLayout()
                row.setSpacing(4)
                ab = QPushButton(str(wym.find_opt("jAttrList", r.get("t"))[1]))
                ab.clicked.connect(lambda _=False, k=d["k"], idx=i: self._pick_attr(k, idx))
                row.addWidget(ab)
                inp = QLineEdit(str(r.get("a") if r.get("a") is not None else "10"))
                inp.setFixedWidth(66)
                inp.textChanged.connect(lambda val, k=d["k"], idx=i: self._set_attr(k, idx, "a", val))
                row.addWidget(inp)
                op = QComboBox()
                for code, label in wym.lists().get("attrOpList") or []:
                    op.addItem(str(label), code)
                op.setCurrentIndex(max(0, op.findData(r.get("o") or "add_value")))
                op.currentIndexChanged.connect(
                    lambda _i, k=d["k"], idx=i, cb=op: self._set_attr(k, idx, "o", cb.currentData()))
                row.addWidget(op)
                sl = QComboBox()
                for code, label in wym.lists().get("attrSlotList") or []:
                    sl.addItem(str(label), code)
                sl.setCurrentIndex(max(0, sl.findData(r.get("s") or "mainhand")))
                sl.currentIndexChanged.connect(
                    lambda _i, k=d["k"], idx=i, cb=sl: self._set_attr(k, idx, "s", cb.currentData()))
                row.addWidget(sl)
                del_b = QPushButton("✕")
                del_b.setFixedWidth(32)
                del_b.clicked.connect(lambda _=False, k=d["k"], idx=i: self._del_attr(k, idx))
                row.addWidget(del_b)
                v.addLayout(row)
            add = QPushButton("+ 加一条属性")
            add.clicked.connect(lambda _=False, k=d["k"]: self._add_attr(k))
            v.addWidget(add)
            h.addLayout(v, 1)
            return box
        if t == "none":
            return box
        inp = QLineEdit("" if e.get("v") is None else str(e.get("v")))
        inp.setPlaceholderText("数字" if t == "num" else ("多个用逗号隔开" if t == "list" else "值"))
        inp.textChanged.connect(lambda val, k=d["k"]: self._setv(k, val))
        h.addWidget(inp, 1)
        return box

    def _toggle(self, k: str) -> None:
        d = self._def(k)
        e = self.state.get(k)
        if not e:
            e = wym.new_nbt_entry(d or {})
            self.state[k] = e
        e["on"] = not e.get("on")
        if e["on"] and not str(e.get("v") or "").strip() and d and d.get("def"):
            e["v"] = d["def"]
        self._render()

    def _setv(self, k: str, v) -> None:
        self.state.setdefault(k, {})["v"] = v
        self._preview()

    def _set_lvl(self, k: str, v: str) -> None:
        self.state.setdefault(k, {})["lvl"] = v
        self._preview()

    def _pick_ench(self, k: str) -> None:
        rows = wym.lists().get("enchList") or []
        dlg = PickerDialog(self.win, "挑一个附魔", rows,
                           self.state.get(k, {}).get("ench") or "sharpness", "搜附魔中文名")
        if dlg.exec():
            self.state.setdefault(k, {})["ench"] = dlg.value()
            self._render()

    def _drop_block(self, k: str, bid: str) -> None:
        e = self.state.setdefault(k, {})
        e["v"] = ",".join(x for x in wym._split_list(str(e.get("v") or "")) if x != bid)
        self._render()

    def _add_block(self, k: str, bid: str) -> None:
        e = self.state.setdefault(k, {})
        cur = wym._split_list(str(e.get("v") or ""))
        if bid and bid not in cur:
            cur.append(bid)
        e["v"] = ",".join(cur)
        self._render()

    def _pick_block(self, k: str) -> None:
        rows = wym.lists().get("blockList") or []
        dlg = PickerDialog(self.win, "挑方块（可逐个加）", rows, "", "搜中文方块名")
        if dlg.exec() and dlg.value():
            self._add_block(k, dlg.value())

    def _pick_attr(self, k: str, idx: int) -> None:
        rows = wym.lists().get("jAttrList") or []
        e = self.state.setdefault(k, {})
        attrs = e.get("attrs") or []
        if idx >= len(attrs):
            return
        cur = str(attrs[idx].get("t") or "minecraft:attack_damage").replace("minecraft:", "")
        dlg = PickerDialog(self.win, "挑属性", rows, cur, "搜属性中文名")
        if dlg.exec() and dlg.value():
            val = dlg.value()
            attrs[idx]["t"] = val if ":" in val else "minecraft:" + val
            self._render()

    def _set_attr(self, k: str, idx: int, field: str, v) -> None:
        e = self.state.setdefault(k, {})
        attrs = e.get("attrs") or []
        if idx < len(attrs):
            attrs[idx][field] = v
            self._preview()

    def _add_attr(self, k: str) -> None:
        e = self.state.setdefault(k, {})
        e.setdefault("attrs", []).append({"t": "minecraft:attack_damage", "a": "1",
                                          "o": "add_value", "s": "mainhand"})
        self._render()

    def _del_attr(self, k: str, idx: int) -> None:
        e = self.state.setdefault(k, {})
        attrs = e.get("attrs") or []
        if idx < len(attrs):
            attrs.pop(idx)
            self._render()

    def _clear(self) -> None:
        self.state.clear()
        self._render()

    def _preview(self) -> None:
        text, warn = wym.nbt_build(self.state, self.ver, self.mode, self.item_id)
        shown = text or "（还没勾选任何标签）"
        self.preview.setText("生成：%s%s" % (shown, ("   ⚠ " + warn) if warn else ""))
        self.preview.setStyleSheet(self._preview_qss())

    def value(self) -> str:
        return wym.nbt_build(self.state, self.ver, self.mode, self.item_id)[0]


class WymPage(QWidget):
    """额外功能页：指令生成器。"""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.V, self.ADV = {}, {}
        self.ENS = []
        self.nbt_states = {}
        self.cur_id = ""
        self.cur_cat = "all"
        self.ver = "be" if str(getattr(win, "platform", "java")) == "bedrock" else "je"
        self.chips = []
        self.fixed_chips = []
        self.extra_chips = []
        self.setStyleSheet("background: transparent;")
        self._build()
        self.reload()

    # ---------------------------------------------------------------- 结构
    def _card(self, tier: str = "card"):
        """用主窗那份 Card（同一个模块里的类），避免重复 import 出两套类。"""
        mod = sys.modules.get(type(self.win).__module__) or sys.modules.get("uiqt.app")
        return getattr(mod, "Card")(self.win, tier=tier)

    def _build(self) -> None:
        from uiqt.app import Card
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        page = self._card("page")
        outer.addWidget(page)
        v = QVBoxLayout(page)
        v.setContentsMargins(12, 12, 12, 12)
        v.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(8)
        ht = QVBoxLayout()
        ht.setSpacing(0)
        ht.addWidget(self.win.lab("额外功能 · 指令生成器", "text", 14, True))
        self.sub = self.win.lab("", "faint", 9)
        ht.addWidget(self.sub)
        head.addLayout(ht)
        head.addStretch(1)
        v.addLayout(head)

        body = QHBoxLayout()
        body.setSpacing(8)
        v.addLayout(body, 1)

        left = self._card("card")
        left.setFixedWidth(272)
        lv = QVBoxLayout(left)
        lv.setContentsMargins(10, 10, 10, 10)
        lv.setSpacing(6)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜指令，例如 give / 传送 / 附魔 / 属性")
        self.search.textChanged.connect(lambda _t: self._fill_cmds(self.cur_id))
        lv.addWidget(self.search)
        grid = QGridLayout()
        grid.setSpacing(4)
        self.cat_group = QButtonGroup(self)
        self.cat_group.setExclusive(True)
        self.cat_btns = {}
        for i, (code, label) in enumerate(wym.cats()):
            b = QPushButton(label)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, c=code: self._pick_cat(c))
            self.cat_group.addButton(b)
            self.cat_btns[code] = b
            grid.addWidget(b, i // 2, i % 2)
        self.cat_btns["all"].setChecked(True)
        lv.addLayout(grid)
        self.listw = QListWidget()
        lv.addWidget(self.listw, 1)
        body.addWidget(left)
        self.listw.currentItemChanged.connect(lambda cur, _p: self._on_pick(cur))

        right = QVBoxLayout()
        right.setSpacing(8)
        body.addLayout(right, 1)

        top = self._card("card")
        tv = QVBoxLayout(top)
        tv.setContentsMargins(12, 10, 12, 10)
        tv.setSpacing(2)
        self.cmd_title = self.win.lab("", "text", 13, True)
        self.cmd_meta = self.win.lab("", "faint", 8)
        self.cmd_desc = self.win.lab("", "dim", 9)
        self.cmd_desc.setWordWrap(True)
        tv.addWidget(self.cmd_title)
        tv.addWidget(self.cmd_meta)
        tv.addWidget(self.cmd_desc)
        right.addWidget(top)

        fc = self._card("card")
        right.addWidget(fc, 1)
        fv = QVBoxLayout(fc)
        fv.setContentsMargins(4, 4, 4, 4)
        fv.setSpacing(0)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        sc.viewport().setStyleSheet("background: transparent;")
        host = QWidget()
        host.setStyleSheet("background: transparent;")
        self.form = QVBoxLayout(host)
        self.form.setContentsMargins(10, 8, 10, 8)
        self.form.setSpacing(8)
        sc.setWidget(host)
        fv.addWidget(sc)
        self.form_scroll = sc

        out = self._card("card")
        ov = QVBoxLayout(out)
        ov.setContentsMargins(12, 9, 12, 9)
        ov.setSpacing(6)
        orow = QHBoxLayout()
        orow.setSpacing(6)
        self.out = QLineEdit()
        self.out.setReadOnly(True)
        self.out.setFont(_mono(11))
        orow.addWidget(self.out, 1)
        b_copy = QPushButton("复制指令")
        b_copy.clicked.connect(self._copy)
        orow.addWidget(b_copy)
        b_reset = QPushButton("重置")
        b_reset.clicked.connect(lambda: self._select(self.cur_id, force=True))
        orow.addWidget(b_reset)
        self.fixed_chips = [b_copy, b_reset]
        ov.addLayout(orow)
        self.len_lab = self.win.lab("", "faint", 8)
        ov.addWidget(self.len_lab)
        self.extras = QVBoxLayout()
        self.extras.setSpacing(4)
        ov.addLayout(self.extras)
        right.addWidget(out)

        self._restyle_lib()

    # ---------------------------------------------------------------- 主题
    def _btn_qss(self, aligned: bool = False) -> str:
        pal = self.win.pal
        return _plain_btn_qss(pal, self.win.alpha, self.win.radius, aligned)

    def _seg_qss(self) -> str:
        pal, a, r = self.win.pal, self.win.alpha, self.win.radius
        return (f"QPushButton {{ background: {_rgba(pal['tone_widget'], min(1.0, a + 0.14))};"
                f" color: {pal['dim']}; border: 1px solid {pal['inner_edge']};"
                f" border-radius: {max(2, r - 10)}px; padding: 3px 10px; }}"
                f"QPushButton:checked {{ background: {pal['accent']}; color: {pal['accent_fg']};"
                " font-weight: bold; }")

    def _restyle_lib(self) -> bool:
        pal, a, r = self.win.pal, self.win.alpha, self.win.radius
        self.listw.setStyleSheet(
            f"QListWidget {{ background: {_rgba(pal['tone_inner'], min(1.0, a + 0.10))};"
            f" color: {pal['text']}; border: 1px solid {pal['edge']};"
            f" border-radius: {max(2, r - 8)}px; padding: 3px; }}"
            f"QListWidget::item {{ padding: 6px 8px; border-radius: 6px; }}"
            f"QListWidget::item:selected {{ background: {pal['accent']}; color: {pal['accent_fg']}; }}")
        for code, b in getattr(self, "cat_btns", {}).items():
            b.setStyleSheet(
                f"QPushButton {{ background: {_rgba(pal['tone_widget'], min(1.0, a + 0.14))};"
                f" color: {pal['dim']}; border: 1px solid {pal['inner_edge']};"
                f" border-radius: {max(2, r - 10)}px; padding: 3px 2px; font-size: 9pt; }}"
                f"QPushButton:checked {{ background: {pal['accent']}; color: {pal['accent_fg']};"
                " font-weight: bold; }")
        for b in self.chips:
            try:
                b.setStyleSheet(self._btn_qss(True))
            except RuntimeError:
                pass
        for b in self.fixed_chips:
            try:
                b.setStyleSheet(self._btn_qss())
            except RuntimeError:
                pass
        for it in range(self.listw.count()):
            self.listw.item(it).setForeground(QColor(pal["text"]))
        return True

    def apply_theme(self) -> None:
        self._build_form()
        self._restyle_lib()

    # ---------------------------------------------------------------- 平台
    def set_platform(self, platform: str) -> None:
        ver = "be" if str(platform) == "bedrock" else "je"
        if ver == self.ver:
            return
        self.ver = ver
        self.reload()

    def ver_label(self) -> str:
        return "基岩版" if self.ver == "be" else "Java 版"

    def reload(self) -> None:
        keep = self.cur_id
        if not wym.find_cmd(self.ver, keep):
            pool = wym.cmds(self.ver)
            keep = pool[0]["id"] if pool else ""
        self.sub.setText("当前：%s · 跟随启动器平台 · 共 %d 条指令"
                         % (self.ver_label(), len(wym.cmds(self.ver))))
        self._fill_cmds(keep)
        # 切换平台后同名指令（如 /give）参数不同，必须强制按新平台重建表单与输出
        if keep:
            self._select(keep, force=True)

    # ---------------------------------------------------------------- 指令列表
    def _pick_cat(self, cat: str) -> None:
        self.cur_cat = cat
        self._fill_cmds(self.cur_id)

    def _fill_cmds(self, keep: str = "") -> None:
        q = (self.search.text() or "").strip().lower()
        self.listw.blockSignals(True)
        self.listw.clear()
        want = []
        for c in wym.cmds(self.ver):
            if self.cur_cat == "hot":
                if not c.get("hot"):
                    continue
            elif self.cur_cat != "all" and c.get("cat") != self.cur_cat:
                continue
            if q and not (q in c["n"].lower() or q in str(c.get("d") or "").lower()):
                continue
            want.append(c)
        for c in want:
            it = QListWidgetItem("/" + c["n"])
            it.setData(Qt.UserRole, c["id"])
            it.setToolTip(str(c.get("d") or "")[:220])
            self.listw.addItem(it)
        self.listw.blockSignals(False)
        if not self.listw.count():
            return
        row = 0
        for i in range(self.listw.count()):
            if self.listw.item(i).data(Qt.UserRole) == keep:
                row = i
                break
        if self.listw.currentRow() == row and self.cur_id == keep:
            return
        self.listw.setCurrentRow(row)
        if row == 0 and self.listw.currentRow() == 0:
            self._on_pick(self.listw.currentItem())

    def _on_pick(self, cur) -> None:
        if not cur:
            return
        cid = cur.data(Qt.UserRole)
        if cid and cid != self.cur_id:
            self._select(cid)

    def _select(self, cid: str, force: bool = False) -> None:
        cmd = wym.find_cmd(self.ver, cid)
        if not cmd:
            return
        if not force and cmd["id"] == self.cur_id and self.V:
            return
        self.cur_id = cmd["id"]
        self.V, self.ADV, self.ENS = {}, {}, []
        for p in cmd["p"]:
            if p["k"] not in self.V:
                self.V[p["k"]] = p.get("v", "")
            if p.get("advDef"):
                d = p["advDef"]
                self.ADV[p["k"]] = {k: str(d.get(k) or "") for k in ("r", "type", "m", "name", "tag", "c")}
                self.ADV[p["k"]]["raw"] = ""
        self._build_form()
        self._update_out()

    # ---------------------------------------------------------------- 表单
    def _visible(self, p: dict) -> bool:
        return wym.visible(p, self.V, self.ver)

    def _drop_layout(self, lay) -> None:
        while lay.count():
            item = lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
            sub = item.layout()
            if sub:
                self._drop_layout(sub)

    def _clear_form(self) -> None:
        while self.form.count():
            item = self.form.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
            lay = item.layout()
            if lay:
                self._drop_layout(lay)
        self.chips = []

    def _build_form(self) -> None:
        if not self.cur_id:
            return
        cmd = wym.find_cmd(self.ver, self.cur_id)
        if not cmd:
            return
        self.cmd_title.setText("/" + cmd["n"])
        self.cmd_meta.setText("%s · %s" % (wym.cat_name(cmd.get("cat")), self.ver_label()))
        self.cmd_desc.setText(cmd.get("d") or "")
        self._clear_form()
        for p in cmd["p"]:
            if not self._visible(p):
                continue
            row = QVBoxLayout()
            row.setSpacing(3)
            head = QHBoxLayout()
            head.setSpacing(8)
            lb = self.win.lab(p.get("l") or p["k"], "dim", 9)
            lb.setFixedWidth(96)
            head.addWidget(lb, 0, Qt.AlignTop)
            ctrl = self._control(p)
            if ctrl.property("mlleft"):
                head.addWidget(ctrl, 0, Qt.AlignLeft)
                head.addStretch(1)
            else:
                head.addWidget(ctrl, 1)
            row.addLayout(head)
            if p.get("hint"):
                hint = self.win.lab(p["hint"], "faint", 8)
                hint.setWordWrap(True)
                hint.setContentsMargins(104, 0, 0, 0)
                row.addWidget(hint)
            holder = QWidget()
            holder.setStyleSheet("background: transparent;")
            holder.setLayout(row)
            self.form.addWidget(holder)
        self.form.addStretch(1)
        self._restyle_lib()

    def _chip(self, text: str, tip: str = "", track: bool = True) -> QPushButton:
        b = QPushButton(text)
        b.setCursor(Qt.PointingHandCursor)
        b.setMinimumHeight(30)
        b.setToolTip(tip)
        b.setStyleSheet(self._btn_qss(True))
        if track:
            self.chips.append(b)
        return b

    def _seg_button(self, text: str, checked: bool, slot) -> QPushButton:
        b = QPushButton(text)
        b.setCheckable(True)
        b.setChecked(checked)
        b.setCursor(Qt.PointingHandCursor)
        b.setMinimumHeight(28)
        b.setStyleSheet(self._seg_qss())
        b.clicked.connect(slot)
        self.chips.append(b)
        return b

    def _control(self, p: dict) -> QWidget:
        t = p["t"]
        k = p["k"]
        if t == "sel":
            return self._ctl_sel(p)
        if t == "item":
            b = self._chip("", p.get("hint") or "")
            self._paint_item_chip(b, k)
            b.clicked.connect(lambda _=False, key=k: self._pick_item(key))
            return b
        if t == "data":
            b = self._chip("", "")
            self._paint_data_chip(b, k)
            b.clicked.connect(lambda _=False, key=k: self._pick_data(key))
            return b
        if t == "pick":
            b = self._chip("", "")
            self._paint_pick_chip(b, p)
            b.clicked.connect(lambda _=False, pp=p: self._pick_list(pp))
            return b
        if t in ("pos", "pos2"):
            return self._ctl_pos(p, 2 if (t == "pos2" or p.get("n") == 2) else 3)
        if t == "seg":
            return self._ctl_seg(p)
        if t == "area":
            ed = QPlainTextEdit()
            ed.setPlainText(str(self.V.get(k, "")))
            ed.setFixedHeight(66)
            ed.textChanged.connect(lambda key=k, e=ed: self._set(key, e.toPlainText()))
            return ed
        if t == "nbt":
            b = self._chip("", "")
            self._paint_nbt_chip(b, p)
            b.clicked.connect(lambda _=False, pp=p: self._open_nbt(pp))
            return b
        if t == "enchm":
            return self._ctl_enchm(p)
        ed = QLineEdit(str(self.V.get(k, "")))
        ed.setPlaceholderText(str(p.get("ph") or ""))
        if t in ("num", "combo"):
            ed.setFixedWidth(220)
            ed.setProperty("mlleft", True)
        ed.textChanged.connect(lambda v, key=k: self._set(key, v))
        return ed

    # ---- 选择器
    def _ctl_sel(self, p: dict) -> QWidget:
        k = p["k"]
        box = QWidget()
        box.setStyleSheet("background: transparent;")
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(6)
        cb = QComboBox()
        for o in wym.sel_base():
            cb.addItem("%s  %s" % (o["nm"], o["v"]), o["v"])
        cur = str(self.V.get(k) or "@s")
        idx = cb.findData(cur)
        cb.setCurrentIndex(idx if idx >= 0 else 0)
        cb.currentIndexChanged.connect(lambda _i, c=cb, key=k: self._set(key, c.currentData()))
        top.addWidget(cb, 1)
        adv = self.ADV.setdefault(k, {"r": "", "type": "", "m": "", "name": "", "tag": "", "c": "", "raw": ""})
        panel = QWidget()
        panel.setStyleSheet("background: transparent;")
        g = QGridLayout(panel)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(4)
        fields = [("raw", "直接写选择器（填了就忽略上面）", 3), ("type", "type 生物类型（@e 用）", 1),
                  ("r", "r 半径", 1), ("m", "m 模式（!c 排除创造）", 1),
                  ("name", "name 名字", 1), ("tag", "tag 标签", 1), ("c", "c 数量上限", 1)]

        def adv_set(key: str, val: str) -> None:
            adv[key] = val
            self._update_out()

        r = c = 0
        for key, ph, span in fields:
            ed = QLineEdit(str(adv.get(key) or ""))
            ed.setPlaceholderText(ph)
            ed.textChanged.connect(lambda val, key=key: adv_set(key, val))
            g.addWidget(ed, r, c, 1, span)
            c += span
            if c >= 3:
                c = 0
                r += 1
        shown = any(str(adv.get(x) or "").strip() for x in adv)
        panel.setVisible(shown)
        b_adv = self._chip("高级筛选 ▾" if not shown else "高级筛选 ▴", "选择器高级参数：类型、半径、名字、标签")
        b_adv.setFixedHeight(30)
        b_adv.clicked.connect(lambda _=False, pnl=panel, b=b_adv: self._toggle_adv(pnl, b))
        top.addWidget(b_adv)
        v.addLayout(top)
        v.addWidget(panel)
        return box

    def _toggle_adv(self, panel, b) -> None:
        on = not panel.isVisible()
        panel.setVisible(on)
        b.setText("高级筛选 ▴" if on else "高级筛选 ▾")

    def _paint_item_chip(self, b: QPushButton, k: str) -> None:
        item = str(self.V.get(k) or "")
        if not item:
            b.setText("∅   点这里选择物品（可留空）    ▾")
        else:
            it = wym.find_item(item)
            b.setText("%s   %s    ▾" % (it["nm"], it["id"]))

    def _pick_item(self, k: str) -> None:
        rows = [[it["id"], it["nm"], ""] for it in wym.items()]
        dlg = PickerDialog(self.win, "挑物品（中文名直接搜）", rows, str(self.V.get(k) or ""),
                           "搜中文名或 ID，例如 钻石 / wool / 合金", True,
                           "找不到？直接填 ID，例如 minecraft:command_block")
        if dlg.exec():
            self._set(k, dlg.value())
            self._build_form()
            self._update_out()

    def _paint_data_chip(self, b: QPushButton, k: str) -> None:
        val = str(self.V.get(k) or "")
        rule = wym.dv_rule_for(str(self.V.get("item") or ""))
        if val:
            label = val
            for o in (rule["list"] if rule else []):
                if str(o[0]) == val:
                    label = str(o[1])
                    break
            b.setText("数 · %s   %s    ▾" % (label, val))
        else:
            b.setText("数 · " + (("点这里选：%s    ▾" % rule["note"]) if rule else "点这里选数据值    ▾"))

    def _pick_data(self, k: str) -> None:
        rows = wym.dv_list_for(str(self.V.get("item") or ""))
        dlg = PickerDialog(self.win, "挑数据值", rows, str(self.V.get(k) or ""),
                           "搜颜色或变种", True, "也可以直接填数字，例如 15")
        if dlg.exec():
            self._set(k, dlg.value())
            self._build_form()
            self._update_out()

    def _paint_pick_chip(self, b: QPushButton, p: dict) -> None:
        k, val = p["k"], str(self.V.get(p["k"]) or "")
        if val:
            opt = wym.find_opt(p.get("list") or "", val)
            b.setText("%s   %s    ▾" % (opt[1], val))
        else:
            b.setText("点这里选择（可留空）    ▾")

    def _pick_list(self, p: dict) -> None:
        rows = wym.lists().get(p.get("list") or "") or []
        dlg = PickerDialog(self.win, "挑一个", rows, str(self.V.get(p["k"]) or ""), "搜中文名", True)
        if dlg.exec():
            self._set(p["k"], dlg.value())
            self._build_form()
            self._update_out()

    def _ctl_pos(self, p: dict, n: int) -> QWidget:
        k = p["k"]
        box = QWidget()
        box.setStyleSheet("background: transparent;")
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(5)
        parts = str(self.V.get(k) or "").split()
        while len(parts) < n:
            parts.append("~")
        parts = parts[:n]
        axes = ["x", "z"] if n == 2 else ["x", "y", "z"]
        eds = []
        for i in range(n):
            ed = QLineEdit(parts[i])
            ed.setPlaceholderText(axes[i])
            eds.append(ed)
            h.addWidget(ed, 1)
        for ed in eds:
            ed.textChanged.connect(lambda _v=None, es=eds, key=k: self._set(
                key, " ".join((e.text() or "~") for e in es)))
        return box

    def _ctl_seg(self, p: dict) -> QWidget:
        box = QWidget()
        box.setStyleSheet("background: transparent;")
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(5)
        k = p["k"]
        group = QButtonGroup(box)
        group.setExclusive(True)
        cur = str(self.V.get(k) or "")
        for code, label in p.get("o") or []:
            b = self._seg_button(str(label), cur == str(code),
                                 lambda _=False, v=str(code), key=k: self._set(key, v))
            group.addButton(b)
            h.addWidget(b)
        h.addStretch(1)
        return box

    def _ctl_enchm(self, p: dict) -> QWidget:
        box = QWidget()
        box.setStyleSheet("background: transparent;")
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        for i, e in enumerate(self.ENS):
            row = QHBoxLayout()
            row.setSpacing(4)
            opt = wym.find_opt("enchList", e["id"])
            b = self._chip("附 · %s   %s" % (opt[1], e["id"]), "点这里换附魔")
            b.clicked.connect(lambda _=False, idx=i: self._pick_ench(idx))
            row.addWidget(b)
            lvl = QLineEdit(str(e.get("lvl") or "1"))
            lvl.setFixedWidth(60)
            lvl.setPlaceholderText("1-255")
            lvl.textChanged.connect(lambda val, idx=i: self._set_ench_lvl(idx, val))
            row.addWidget(lvl)
            del_b = self._seg_button("✕ 删", False, lambda _=False, idx=i: self._del_ench(idx))
            row.addWidget(del_b)
            v.addLayout(row)
        add = self._chip("+ 加附魔（列表里挑）" if not self.ENS else "+ 再加一个附魔", "")
        add.clicked.connect(lambda _=False: self._add_ench())
        v.addWidget(add)
        return box

    def _add_ench(self) -> None:
        rows = wym.lists().get("enchList") or []
        dlg = PickerDialog(self.win, "挑附魔", rows, "sharpness", "搜附魔中文名")
        if dlg.exec() and dlg.value():
            self.ENS.append({"id": dlg.value(), "lvl": "1"})
            self._build_form()
            self._update_out()

    def _pick_ench(self, idx: int) -> None:
        rows = wym.lists().get("enchList") or []
        dlg = PickerDialog(self.win, "挑附魔", rows, self.ENS[idx]["id"], "搜附魔中文名")
        if dlg.exec() and dlg.value():
            self.ENS[idx]["id"] = dlg.value()
            self._build_form()
            self._update_out()

    def _set_ench_lvl(self, idx: int, val: str) -> None:
        if 0 <= idx < len(self.ENS):
            self.ENS[idx]["lvl"] = val
            self._update_out()

    def _del_ench(self, idx: int) -> None:
        if 0 <= idx < len(self.ENS):
            self.ENS.pop(idx)
            self._build_form()
            self._update_out()

    # ---- NBT
    def _paint_nbt_chip(self, b: QPushButton, p: dict) -> None:
        val = str(self.V.get(p["k"]) or "")
        if val:
            short = val if len(val) <= 44 else val[:44] + "…"
            b.setText("N · " + short + "    ▾")
        else:
            b.setText("N · 点这里挑 NBT 标签，键名不用手打    ▾")

    def _open_nbt(self, p: dict) -> None:
        key = (self.cur_id, p["k"])
        state = self.nbt_states.setdefault(key, {})
        label = {"item": "物品组件", "entity": "实体 NBT", "block": "方块实体 NBT"}.get(
            p.get("nbt") or "item", "NBT")
        dlg = NbtDialog(self.win, self.ver, p.get("nmode") or "obj",
                        str(self.V.get("item") or ""), state, "NBT · " + label)
        if dlg.exec():
            self.V[p["k"]] = dlg.value()
            self._build_form()
            self._update_out()

    # ---- 值变化
    def _set(self, key: str, val: str) -> None:
        self.V[key] = val
        self._update_out()

    # ---------------------------------------------------------------- 输出
    def _clear_extras(self) -> None:
        for b in self.extra_chips:
            if b in self.chips:
                self.chips.remove(b)
        self.extra_chips = []
        while self.extras.count():
            item = self.extras.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()

    def _update_out(self) -> None:
        cmd = wym.find_cmd(self.ver, self.cur_id)
        if not cmd:
            return
        line = wym.build(cmd, self.V, self.ADV, self.ver)
        self.out.setText(line)
        lim = wym.limit(self.ver)
        self.len_lab.setText("%d / %d 字（%s聊天框上限）"
                             % (len(line), lim, "Java" if self.ver == "je" else "基岩"))
        self.len_lab.setStyleSheet(
            f"color: {self.win.pal['accent'] if len(line) > lim else self.win.pal['faint']};")
        self._clear_extras()
        if len(line) > lim:
            note = self.win.lab("⚠ 这条 %d 字，超过%s上限；直接粘聊天框会被截断，可以粘到命令方块里执行。"
                                % (len(line), "Java 的 256 字" if self.ver == "je" else "基岩的 512 字"),
                                "dim", 8)
            note.setWordWrap(True)
            self.extras.addWidget(note)
            if self.ver == "je":
                short = wym.simplified(line)
                if len(short) <= lim and short != line:
                    b = self._chip("精简版（%d 字）：%s" % (len(short), short), "点击复制", track=False)
                    self.extra_chips.append(b)
                    b.clicked.connect(lambda _=False, s=short: QApplication.clipboard().setText(s))
                    self.extras.addWidget(b)
        extra = wym.extra_cmds(cmd, self.V, self.ADV, self.ver, self.ENS)
        if extra:
            t = self.win.lab("基岩版 give 带不了附魔 —— 拿着刚给的物品，再执行下面几条：", "dim", 8)
            t.setWordWrap(True)
            self.extras.addWidget(t)
            for one in extra:
                b = self._chip(one + "    点击复制", one, track=False)
                self.extra_chips.append(b)
                b.clicked.connect(lambda _=False, s=one: QApplication.clipboard().setText(s))
                self.extras.addWidget(b)

    def _copy(self) -> None:
        QApplication.clipboard().setText(self.out.text())
        self.win.status.setText("已复制到剪贴板")





