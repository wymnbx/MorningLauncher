"""第一次进实例时把游戏语言设成简体中文（不动玩家自己选的）。"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import gameopts

FAIL = 0


def check(name, ok, extra=""):
    global FAIL
    if not ok:
        FAIL += 1
    print(("  OK   " if ok else "  FAIL ") + name + (f"  {extra}" if extra else ""))


def read(p):
    with open(p, encoding="utf-8") as fh:
        return fh.read()


def main():
    tmp = tempfile.mkdtemp(prefix="ml-lang-")

    print("[1] 没有 options.txt → 新建并写 lang")
    d1 = os.path.join(tmp, "new")
    act = gameopts.ensure_chinese_lang(d1, "26.4")
    p1 = os.path.join(d1, "options.txt")
    check("返回 created", act == "created", act)
    check("文件建出来", os.path.isfile(p1))
    check("内容是 lang:zh_cn", read(p1).strip() == "lang:zh_cn", read(p1))

    print("[2] 有 options.txt 但没有 lang → 末尾追加，别的内容不丢")
    d2 = os.path.join(tmp, "append")
    os.makedirs(d2)
    p2 = os.path.join(d2, "options.txt")
    with open(p2, "w", encoding="utf-8") as fh:
        fh.write("fov:0.5\ngamma:0.6\n")
    act = gameopts.ensure_chinese_lang(d2, "26.4")
    txt = read(p2)
    check("返回 appended", act == "appended", act)
    check("原有设置还在", "fov:0.5" in txt and "gamma:0.6" in txt, txt)
    check("lang 加上了", "lang:zh_cn" in txt, txt)
    check("没把两行粘一起", "gamma:0.6\nlang:zh_cn" in txt, repr(txt))

    print("[3] 玩家自己设了英文 → 不动")
    d3 = os.path.join(tmp, "keep")
    os.makedirs(d3)
    p3 = os.path.join(d3, "options.txt")
    with open(p3, "w", encoding="utf-8") as fh:
        fh.write("lang:en_us\nfov:0.5\n")
    before = read(p3)
    act = gameopts.ensure_chinese_lang(d3, "26.4")
    check("返回 kept", act == "kept", act)
    check("文件一个字节没改", read(p3) == before, repr(read(p3)))

    print("[4] lang 行是空值 → 原地补中文，不重复写两行")
    d4 = os.path.join(tmp, "empty")
    os.makedirs(d4)
    p4 = os.path.join(d4, "options.txt")
    with open(p4, "w", encoding="utf-8") as fh:
        fh.write("lang:\nfov:0.5\n")
    act = gameopts.ensure_chinese_lang(d4, "26.4")
    txt = read(p4)
    check("返回 fixed", act == "fixed", act)
    check("变成 lang:zh_cn", "lang:zh_cn" in txt, txt)
    check("没有第二行 lang", txt.count("lang:") == 1, txt)

    print("[5] 1.8 用 zh_CN")
    d5 = os.path.join(tmp, "old")
    act = gameopts.ensure_chinese_lang(d5, "1.8.9")
    check("返回 created", act == "created", act)
    check("老版本写 zh_CN", read(os.path.join(d5, "options.txt")).strip() == "lang:zh_CN",
          read(os.path.join(d5, "options.txt")))
    check("1.12 起用 zh_cn", gameopts.lang_value("1.12.2") == "zh_cn")
    check("26.4 用 zh_cn", gameopts.lang_value("26.4") == "zh_cn")

    print("[6] 空目录名不炸")
    check("返回 skipped", gameopts.ensure_chinese_lang("", "26.4") == "skipped")

    shutil.rmtree(tmp, ignore_errors=True)
    print(f"\nFAIL={FAIL}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
