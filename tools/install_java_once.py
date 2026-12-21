"""一次性脚本：把 Java 版完整装一遍（清单 → jar → 依赖库 → assets → 日志配置）。

    python tools/install_java_once.py                 # 装最新正式版
    python tools/install_java_once.py --id 1.21.9     # 指定版本
    python tools/install_java_once.py --no-assets     # 先只拉版本文件，不拉资源

日志同时打到 stdout 和 tools 下的 install_java.log。
"""

from __future__ import annotations

import argparse
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from core import config as core_config  # noqa: E402
from core import download  # noqa: E402
from core import meta  # noqa: E402
from core import paths  # noqa: E402

LOG_PATH = os.path.join(ROOT, "tools", "install_java.log")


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
    ap.add_argument("--id", default="", help="版本号，留空取最新正式版")
    ap.add_argument("--source", default="bmclapi", choices=("bmclapi", "mojang"))
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--no-assets", action="store_true")
    args = ap.parse_args()

    cfg = core_config.Config()
    cfg.load()
    mc_dir = str(cfg.get("mc_dir") or os.path.join(ROOT, ".minecraft"))

    dl = download.Downloader(source=args.source, workers=args.workers, log=say)
    say(f"游戏目录：{mc_dir}　下载源：{args.source}")

    t0 = time.time()
    rows = download.fetch_manifest(dl)
    say(f"版本清单 {len(rows)} 条（{int(time.time() - t0)} 秒）")

    pick = None
    if args.id:
        pick = next((r for r in rows if r.get("id") == args.id), None)
    else:
        pick = next((r for r in rows if r.get("type") == "release"), None)
    if not pick:
        say("没找到要装的版本")
        return 2
    say(f"目标：{pick['id']}（{pick.get('type')}，{pick.get('releaseTime')}）")

    marks = [-1]

    def prog(done: int, total: int, name: str = "") -> None:
        pct = int(done * 100 / total) if total else 0
        bucket = pct // 10 * 10
        if bucket != marks[0]:
            marks[0] = bucket
            say(f"下载 {pct}%（{done / 1048576:.0f}/{total / 1048576:.0f} MB）")

    dl.progress = prog
    res = download.install_version(mc_dir, pick, dl, want_assets=not args.no_assets, log=say)
    say(f"结果：成功 {res.get('ok')} 个文件，失败 {res.get('fail')} 个，"
        f"资源文件 {res.get('assets')}，用时 {int(time.time() - t0)} 秒")

    vid = pick["id"]
    vdir = paths.version_dir(mc_dir, vid)      # 版本本体在 versions/<id>，不是 java_versions
    jar = os.path.join(vdir, vid + ".jar")
    say(f"版本目录：{vdir}")
    if os.path.isfile(jar):
        say(f"jar：{os.path.getsize(jar) / 1048576:.1f} MB，在")
    else:
        say("jar 缺失")
    seen = [v.get("id") for v in meta.list_versions(mc_dir)]
    say(f"扫描到的版本：{seen}")
    return 0 if res.get("fail") in (0, None) else 1


if __name__ == "__main__":
    raise SystemExit(main())
