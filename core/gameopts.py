"""游戏内设置文件（options.txt）的小工具：只管语言，不碰别的设置。"""
from __future__ import annotations

import os
import re


def lang_value(mc: str = "") -> str:
    """该版本该用的语言代码。1.12 之前是 zh_CN，现在都是 zh_cn。"""
    m = re.match(r"^1\.(\d+)", str(mc or ""))
    if m and int(m.group(1)) < 12:
        return "zh_CN"
    return "zh_cn"


def ensure_chinese_lang(game_dir: str, mc: str = "") -> str:
    """第一次进这个实例时把语言设成简体中文。

    - 没有 options.txt：写一个只有 lang 的
    - 有、但没有 lang 行：末尾追加一行
    - 有 lang 但值是空的：把那行补上中文
    - 已经有 lang 且非空（不管值是啥）：不动，尊重玩家自己选的
    返回 created / appended / fixed / kept / skipped / failed。
    """
    if not game_dir:
        return "skipped"
    path = os.path.join(game_dir, "options.txt")
    want = lang_value(mc)
    try:
        if not os.path.isfile(path):
            os.makedirs(game_dir, exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(f"lang:{want}\n")
            return "created"

        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            raw = fh.read()
        lines = raw.splitlines()

        found = False
        empty_at = -1
        for i, line in enumerate(lines):
            key, sep, val = line.partition(":")
            if sep and key.strip().lower() == "lang":
                found = True
                if not val.strip():
                    empty_at = i
                    break
                return "kept"          # 玩家自己设过语言，别动

        if found and empty_at >= 0:     # 只有 "lang:" 这种空值行 → 原地补上
            lines[empty_at] = f"lang:{want}"
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write("\n".join(lines) + "\n")
            return "fixed"

        with open(path, "a", encoding="utf-8", newline="\n") as fh:
            if raw and not raw.endswith("\n"):
                fh.write("\n")
            fh.write(f"lang:{want}\n")
        return "appended"
    except OSError:
        return "failed"
