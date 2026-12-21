"""主题色：十六进制编号。

覆盖：
- #RRGGBB / RRGGBB / #RGB / 0xRRGGBB 都要认；乱填不生效、不写配置
- 应用后 pal.accent / accent_fg（亮底配深字）和设置页输入框、色块一致
- 读配置时非法值退回默认，不把界面刷成黑的

跑法：QT_QPA_PLATFORM=offscreen python tools/_test_theme.py
"""
import os
import sys
import tempfile

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJ not in sys.path:
    sys.path.insert(0, PROJ)

from PySide6.QtWidgets import QApplication

from core import config as core_config

FAIL = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global FAIL
    if cond:
        print(f"  OK   {name} {detail}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {detail}")


def main() -> int:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication(sys.argv)
    tmp = tempfile.mkdtemp(prefix="ml_theme_")
    cfg = core_config.Config(os.path.join(tmp, "cfg.json"))
    cfg.load()

    from uiqt.app import ML, init_root      # noqa: E402
    init_root(cfg)
    w = ML(cfg)
    w.resize(1000, 700)
    # 把设置页建出来（外观控件都在那儿）
    w.stack.addWidget(w._page_settings())
    for _ in range(40):
        app.processEvents()

    print("[1] 编号规范化")
    norm = w._norm_hex
    check("#RRGGBB", norm("#f0902e") == "#f0902e")
    check("不带 #", norm("F0902E") == "#f0902e")
    check("#RGB 简写", norm("#f90") == "#ff9900")
    check("0x 前缀", norm("0xff9900") == "#ff9900")
    check("空格", norm("  #37A86B ") == "#37a86b")
    check("5 位不认", norm("#f0902") == "")
    check("非法字符不认", norm("#gggggg") == "")
    check("空不认", norm("") == "")

    print("[2] 应用与前景色")
    w._apply_hex_accent_safe = None
    w.accent_hex.setText("#f90")
    w._apply_hex_accent()
    check("配置写成规范值", cfg.get("accent") == "#ff9900", str(cfg.get("accent")))
    check("pal 跟着变", w.pal["accent"] == "#ff9900", w.pal["accent"])
    check("亮色配深字", w.pal["accent_fg"] == "#0f1115", w.pal["accent_fg"])
    check("输入框回填规范值", w.accent_hex.text() == "#ff9900", w.accent_hex.text())
    check("说明文字提示已应用", "已应用" in w.accent_hex_note.text(), w.accent_hex_note.text())

    w.accent_hex.setText("#123456")
    w._apply_hex_accent()
    check("暗色配白字", w.pal["accent_fg"] == "#ffffff", w.pal["accent_fg"])

    print("[3] 乱填不生效")
    before = cfg.get("accent")
    w.accent_hex.setText("#zz")
    w._apply_hex_accent()
    check("配置没被改", cfg.get("accent") == before, str(cfg.get("accent")))
    check("有红框提示", "d64545" in w.accent_hex.styleSheet(), w.accent_hex.styleSheet())
    check("说明文字报错", "不对" in w.accent_hex_note.text(), w.accent_hex_note.text())

    print("[4] 读配置时也规范化")
    cfg.set("accent", "37A86B")
    w.apply_all()
    check("旧配置被接受", w.pal["accent"] == "#37a86b", w.pal["accent"])
    cfg.set("accent", "#gggggg")
    cfg2 = core_config.Config(os.path.join(tmp, "cfg2.json"))
    cfg2.load()
    cfg2.set("accent", "#gggggg")
    w2 = ML(cfg2)
    check("非法配置退回默认", w2.pal["accent"] in ("#f0902e", "#ffa64d"), w2.pal["accent"])

    w.close()
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"\nFAIL={FAIL}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
