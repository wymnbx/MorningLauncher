"""额外功能 · 皮肤包制作：选几张皮肤 PNG、每张起个中文名，一键生成 .mcpack。

生成逻辑全在 core/skinpack.py（纯标准库），这里只负责界面：
包名、皮肤列表（缩略图 + 名字输入 + 移除）、导出、直接装进基岩版。
"""
from __future__ import annotations

import os
import tempfile

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QFileDialog, QFrame, QHBoxLayout, QLineEdit,
                               QScrollArea, QVBoxLayout, QWidget)

from core import gamedata, skinpack as SP
from uiqt.app import Btn, Card, rgba


class SkinRow(QFrame):
    """一张皮肤一行：头像 + 名字输入框 + 尺寸/文件名 + 移除。"""

    def __init__(self, page: "SkinPackPage", png: str, name: str = ""):
        super().__init__()
        self.page = page
        self.png = png
        self.win = page.win
        self.setObjectName("skinRow")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedHeight(58)          # 头像 46 + 上下各 6，别让列表把它拉长
        h = QHBoxLayout(self)
        h.setContentsMargins(8, 6, 8, 6)
        h.setSpacing(8)

        self.face = self.win.lab("", "text", 9)
        self.face.setFixedSize(46, 46)
        self.face.setAlignment(Qt.AlignCenter)
        h.addWidget(self.face)

        mid = QVBoxLayout()
        mid.setSpacing(2)
        self.ed = QLineEdit(name)
        self.ed.setPlaceholderText("皮肤名字（游戏里显示的就是这个）")
        mid.addWidget(self.ed)

        info = SP.check_png(png)
        note = (f"{info['w']}×{info['h']} · {os.path.basename(png)}"
                if info["ok"] else f"{os.path.basename(png)} · {info['msg']}")
        self.meta = self.win.lab(note, "faint" if info["ok"] else "faint", 8)
        self.meta.setWordWrap(True)
        mid.addWidget(self.meta)
        h.addLayout(mid, 1)

        self.btn_del = Btn(self.win, "移除", "ghost", small=True)
        self.btn_del.setMinimumWidth(52)
        self.btn_del.clicked.connect(lambda: page.remove(self))
        h.addWidget(self.btn_del)

        self._face()
        self.restyle()

    def _face(self) -> None:
        """拿皮肤的脸（8×8）放大当缩略图，像素风不糊。"""
        pm = QPixmap(self.png)
        if pm.isNull() or pm.width() < 16 or pm.height() < 16:
            self.face.setText("?")
            return
        crop = pm.copy(8, 8, 8, 8)
        self.face.setPixmap(crop.scaled(44, 44, Qt.IgnoreAspectRatio, Qt.FastTransformation))

    def name(self) -> str:
        return (self.ed.text() or "").strip()

    def restyle(self) -> None:
        pal, a, r = self.win.pal, self.win.alpha, self.win.radius
        self.setStyleSheet(
            f"QFrame#skinRow {{ background: {rgba(pal['tone_widget'], min(1.0, a + 0.12))};"
            f" border: 1px solid {pal['inner_edge']}; border-radius: {max(2, r - 8)}px; }}")
        self.ed.setStyleSheet(
            f"QLineEdit {{ background: {rgba(pal['tone_inner'], min(1.0, a + 0.20))};"
            f" color: {pal['text']}; border: 1px solid {pal['edge']};"
            f" border-radius: {max(2, r - 10)}px; padding: 4px 9px; }}"
            f"QLineEdit:focus {{ border: 1px solid {pal['accent']}; }}")
        info = SP.check_png(self.png)
        self.meta.setStyleSheet(
            f"background: transparent; border: none; color: "
            f"{pal['faint'] if info['ok'] else pal['accent']};")


class SkinPackPage(QWidget):
    """额外功能里的「皮肤包制作」。"""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.rows: list[SkinRow] = []
        self.setStyleSheet("background: transparent;")
        self.setAcceptDrops(True)
        self._build()
        self._reindex()

    # ---------------------------------------------------------------- 结构
    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        page = Card(self.win, tier="page")
        outer.addWidget(page)
        v = QVBoxLayout(page)
        v.setContentsMargins(12, 12, 12, 12)
        v.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(8)
        ht = QVBoxLayout()
        ht.setSpacing(0)
        ht.addWidget(self.win.lab("皮肤包制作", "text", 14, True))
        self.sub = self.win.lab("挑几张 64×64 的皮肤 PNG，起好名字，生成 .mcpack（基岩版）", "faint", 9)
        self.sub.setMinimumHeight(24)     # 9 号字会被下一张卡片挤到裁掉一截
        ht.addWidget(self.sub)
        head.addLayout(ht)
        head.addStretch(1)
        v.addLayout(head)

        # 包名
        info = Card(self.win, tier="card")
        iv = QVBoxLayout(info)
        iv.setContentsMargins(12, 10, 12, 10)
        iv.setSpacing(4)
        iv.addWidget(self.win.lab("包名（装进游戏后显示的名字）", "dim", 9))
        line = QHBoxLayout()
        line.setSpacing(8)
        self.name_in = QLineEdit(SP.default_name())
        self.name_in.setPlaceholderText("我的皮肤包")
        line.addWidget(self.name_in, 1)
        self.btn_add = Btn(self.win, "添加皮肤…", "soft")
        self.btn_add.clicked.connect(self.pick_files)
        line.addWidget(self.btn_add)
        iv.addLayout(line)
        v.addWidget(info)

        # 列表
        list_card = Card(self.win, tier="card")
        lv = QVBoxLayout(list_card)
        lv.setContentsMargins(10, 8, 10, 8)
        lv.setSpacing(6)
        self.count_lab = self.win.lab("还没加皮肤", "faint", 9)
        lv.addWidget(self.count_lab)

        self.sa = QScrollArea()
        self.sa.setWidgetResizable(True)
        self.sa.setFrameShape(QFrame.NoFrame)
        self.sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.sa.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.sa.viewport().setStyleSheet("background: transparent;")
        host = QWidget()
        host.setStyleSheet("background: transparent;")
        self.rows_lay = QVBoxLayout(host)
        self.rows_lay.setContentsMargins(0, 0, 0, 0)
        self.rows_lay.setSpacing(6)
        self.rows_lay.addStretch(1)      # 皮肤少的时候别把行撑高，空白留在下面
        self.sa.setWidget(host)
        lv.addWidget(self.sa, 1)

        # 空列表时这句要显示在卡片里、居中，别丢到卡片外面去
        self.empty = self.win.lab("把皮肤 PNG 拖进这个窗口，或者点上面的「添加皮肤…」", "dim", 10)
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setWordWrap(True)
        lv.addWidget(self.empty, 1)
        v.addWidget(list_card, 1)

        # 底部
        foot = QHBoxLayout()
        foot.setSpacing(8)
        self.hint = self.win.lab("", "dim", 9)
        self.hint.setWordWrap(True)
        foot.addWidget(self.hint, 1)
        self.btn_export = Btn(self.win, "生成 .mcpack…", "accent")
        self.btn_export.clicked.connect(self.export)
        foot.addWidget(self.btn_export)
        self.btn_install = Btn(self.win, "直接装进基岩版", "soft")
        self.btn_install.clicked.connect(self.install)
        foot.addWidget(self.btn_install)
        v.addLayout(foot)

    # ---------------------------------------------------------------- 皮肤列表
    def pick_files(self) -> None:
        start = self.win.cfg.get("skin_pick_dir") or os.path.expanduser("~")
        files, _f = QFileDialog.getOpenFileNames(
            self, "选皮肤 PNG（可多选）", str(start), "皮肤 PNG (*.png)")
        if not files:
            return
        try:
            self.win.cfg.set("skin_pick_dir", os.path.dirname(files[0]))
            self.win.cfg.save()
        except Exception:  # noqa: BLE001
            pass
        self.add_paths(files)

    def add_paths(self, paths) -> int:
        """加一批 PNG；不合法的不加，返回真正加进去的张数。"""
        added, bad = 0, []
        for p in paths or []:
            p = str(p)
            if not p.lower().endswith(".png"):
                bad.append(f"{os.path.basename(p)}（不是 PNG）")
                continue
            info = SP.check_png(p)
            if not info["ok"]:
                bad.append(f"{os.path.basename(p)}（{info['msg']}）")
                continue
            default_name = os.path.splitext(os.path.basename(p))[0]
            row = SkinRow(self, p, default_name)
            self.rows.append(row)
            self.rows_lay.insertWidget(max(0, self.rows_lay.count() - 1), row)  # 插在 stretch 前面
            added += 1
        if bad:
            self.hint.setText("没加进去：" + "；".join(bad[:3])
                              + ("…" if len(bad) > 3 else ""))
            self.win.log("[皮肤包] 跳过 " + "；".join(bad[:3]), "dim")
        self._reindex()
        return added

    def remove(self, row: SkinRow) -> None:
        if row in self.rows:
            self.rows.remove(row)
        row.setParent(None)
        row.deleteLater()
        self._reindex()

    def clear(self) -> None:
        for row in list(self.rows):
            self.remove(row)

    def _reindex(self) -> None:
        n = len(self.rows)
        self.count_lab.setText(f"皮肤：{n} 张" + ("（最多 40 张）" if n else " · 还没加皮肤"))
        self.empty.setVisible(n == 0)
        self.sa.setVisible(n > 0)
        self.btn_export.setEnabled(n > 0)
        self.btn_install.setEnabled(n > 0)
        if n:
            self.hint.setText("名字留空就用文件名；游戏里选皮肤时看到的就是这些名字")

    def skins(self) -> list:
        return [{"name": r.name(), "png": r.png} for r in self.rows]

    # ---------------------------------------------------------------- 生成
    def _build_to(self, path: str) -> dict:
        return SP.build(self.name_in.text(), self.skins(), path)

    def export(self) -> None:
        if not self.rows:
            self.win.status.setText("先加至少一张皮肤")
            return
        pack = (self.name_in.text() or "").strip() or SP.default_name()
        start = self.win.cfg.get("skin_pack_dir") or os.path.expanduser("~")
        guess = os.path.join(str(start), pack + ".mcpack")
        path, _f = QFileDialog.getSaveFileName(self, "保存皮肤包", guess,
                                              "基岩皮肤包 (*.mcpack)")
        if not path:
            return
        try:
            res = self._build_to(path)
        except SP.SkinPackError as e:
            self.hint.setText(str(e))
            self.win.log(f"[皮肤包] {e}", "err")
            self.win.status.setText(f"皮肤包没生成：{e}")
            return
        try:
            self.win.cfg.set("skin_pack_dir", os.path.dirname(res["path"]))
            self.win.cfg.save()
        except Exception:  # noqa: BLE001
            pass
        kb = max(1, res["size"] // 1024)
        self.hint.setText(f"已生成：{res['path']}（{res['count']} 张皮肤，{kb} KB）")
        self.win.log(f"[皮肤包] 已生成 {os.path.basename(res['path'])}"
                     f"（{res['count']} 张：{'、'.join(res['skins'])}）", "ok")
        self.win.status.setText(f"皮肤包已生成：{os.path.basename(res['path'])}")

    def install(self) -> None:
        if not self.rows:
            self.win.status.setText("先加至少一张皮肤")
            return
        try:
            comj = self.win._bed_comj()
        except Exception as e:  # noqa: BLE001
            self.hint.setText(f"装不了：{e}")
            self.win.status.setText(f"装不了：{e}")
            return
        pack = (self.name_in.text() or "").strip() or SP.default_name()
        tmp = os.path.join(tempfile.mkdtemp(prefix="ml_skp_"),
                           (pack.replace("/", "_").replace("\\", "_") or "pack") + ".mcpack")
        try:
            res = self._build_to(tmp)
        except SP.SkinPackError as e:
            self.hint.setText(str(e))
            self.win.log(f"[皮肤包] {e}", "err")
            return
        try:
            got = gamedata.import_addon(res["path"], comj,
                                        log=lambda m: self.win.log(m, "dim"))
        except Exception as e:  # noqa: BLE001
            self.hint.setText(f"导入失败：{e}")
            self.win.log(f"[皮肤包] 导入失败：{e}", "err")
            self.win.status.setText(f"导入失败：{e}")
            return
        finally:
            try:
                os.remove(res["path"])
                os.rmdir(os.path.dirname(res["path"]))
            except OSError:
                pass
        place = "、".join(got) or pack
        self.hint.setText(f"已装进基岩版：{place}（游戏里「更衣室 → 皮肤包」就能选）")
        self.win.log(f"[皮肤包] 已装进基岩版：{place}", "ok")
        self.win.status.setText(f"皮肤包已装进基岩版：{place}")
        try:
            self.win._refresh_content_all()
        except Exception:  # noqa: BLE001
            pass

    # ---------------------------------------------------------------- 拖入
    def dragEnterEvent(self, ev):        # noqa: N802
        if any(u.lower().endswith(".png") for u in self._urls(ev)):
            ev.acceptProposedAction()
            return
        super().dragEnterEvent(ev)

    def dropEvent(self, ev):             # noqa: N802
        files = [u for u in self._urls(ev) if u.lower().endswith(".png")]
        if files:
            n = self.add_paths(files)
            if n:
                self.win.status.setText(f"已加入 {n} 张皮肤")
            ev.acceptProposedAction()
            return
        super().dropEvent(ev)

    @staticmethod
    def _urls(ev) -> list:
        out = []
        try:
            for u in ev.mimeData().urls():
                p = u.toLocalFile()
                if p:
                    out.append(p)
        except (AttributeError, RuntimeError):
            pass
        return out

    # ---------------------------------------------------------------- 主题
    def apply_theme(self) -> None:
        for row in self.rows:
            try:
                row.restyle()
            except RuntimeError:
                pass
        self.win.style_widgets(self)
        pal = self.win.pal
        self.empty.setStyleSheet(f"background: transparent; border: none; color: {pal['dim']};")
        self.sub.setStyleSheet(f"background: transparent; border: none; color: {pal['faint']};")
        self.hint.setStyleSheet(f"background: transparent; border: none; color: {pal['dim']};")
        self.count_lab.setStyleSheet(
            f"background: transparent; border: none; color: {pal['faint']};")

    def set_platform(self, platform: str) -> None:
        """皮肤包只服务基岩版；在 Java 平台下给一句提示，不影响做包。"""
        if str(platform) == "bedrock":
            self.sub.setText("挑几张 64×64 的皮肤 PNG，起好名字，生成 .mcpack（基岩版）")
        else:
            self.sub.setText("当前是 Java 平台：皮肤包是基岩版的，这里做完照样能生成/装进基岩实例")
