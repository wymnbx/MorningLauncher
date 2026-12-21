"""一次性脚本：跑完整的 GDK 安装（下载 → md5 → 解包 → 建实例）。

    python tools/install_gdk_once.py                 # 装 Release 最新
    python tools/install_gdk_once.py --kind Preview
    python tools/install_gdk_once.py --version 1.26.6501.0

日志同时打到 stdout 和 tools\install_gdk.log。
"""

from __future__ import annotations

import argparse
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from core import bedrock  # noqa: E402
from core import config as core_config  # noqa: E402

LOG_PATH = os.path.join(ROOT, "tools", "install_gdk.log")


def say(msg: str) -> None:
    line = time.strftime("%H:%M:%S ") + str(msg)
    print(line, flush=True)
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kind", default="Release", choices=("Release", "Preview"))
    ap.add_argument("--version", default="")
    args = ap.parse_args()

    cfg = core_config.Config()
    cfg.load()
    root = str(cfg.get("mc_root") or os.path.join(ROOT, ".minecraft")).strip()
    bedrock.set_packages_root(os.path.join(root, "packages"))
    bedrock.log = say

    say(f"gdk_ready={bedrock.gdk_ready()} pwsh={bedrock.pwsh7_path()}")
    if not bedrock.gdk_ready():
        say("缺少 vendor 解码组件，终止")
        return 2

    rows = bedrock.gdk_available(limit=8).get(args.kind) or []
    if not rows:
        say("取不到 GDK 目录，终止")
        return 2
    entry = rows[0]
    if args.version:
        entry = next((r for r in rows if str(r.get("version")) == args.version), entry)
    ver = entry.get("version")
    say(f"目标：{ver}（{args.kind}，arch {entry.get('arch')}）")

    seen = [-1]

    def prog(done: int, total: int, text: str = "") -> None:
        pct = int(done * 100 / total) if total else 0
        bucket = pct // 10 * 10
        if bucket != seen[0]:
            seen[0] = bucket
            say(f"{text} {pct}%（{done / 1048576:.0f}/{total / 1048576:.0f} MB）")

    t0 = time.time()
    ok, msg, info = bedrock.install_gdk(entry, args.kind, progress=prog, root=root)
    say(f"结果：{ok} {msg} 用时 {int(time.time() - t0)} 秒")
    if ok:
        say(f"实例目录：{info.get('path')}")
        for k, v in sorted((info or {}).items()):
            if k != "path":
                say(f"  {k} = {v}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
