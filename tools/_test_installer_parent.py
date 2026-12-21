"""Forge/NeoForge 安装器要的父版本：原版在 java_versions 时临时补到 versions。"""
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import loaders, paths

FAIL = 0


def check(name, ok, extra=""):
    global FAIL
    if not ok:
        FAIL += 1
    print(("  OK   " if ok else "  FAIL ") + name + (f"  {extra}" if extra else ""))


def main():
    tmp = tempfile.mkdtemp(prefix="ml-parent-")
    mc_dir = os.path.join(tmp, ".minecraft")
    paths.set_java_versions_sub("java_versions")
    vdir = os.path.join(mc_dir, "java_versions", "26.4")
    os.makedirs(vdir, exist_ok=True)
    with open(os.path.join(vdir, "26.4.json"), "w", encoding="utf-8") as fh:
        json.dump({"id": "26.4", "type": "release"}, fh)
    jar = os.path.join(vdir, "26.4.jar")
    with open(jar, "wb") as fh:
        fh.write(b"PK\x03\x04" + b"x" * 1024)

    print("[1] 父版本在 java_versions → 补一份到 versions")
    made = loaders._prepare_parent_version(mc_dir, "26.4")
    want = os.path.join(mc_dir, "versions", "26.4")
    check("补出来了", made == want, made)
    check("json 到位", os.path.isfile(os.path.join(want, "26.4.json")))
    check("jar 到位", os.path.isfile(os.path.join(want, "26.4.jar")))
    same_inode = False
    try:
        same_inode = os.stat(jar).st_ino == os.stat(os.path.join(want, "26.4.jar")).st_ino
    except OSError:
        pass
    check("jar 是硬链接（不占第二份空间）", same_inode)

    print("[2] 收掉临时目录，原版不动")
    shutil.rmtree(want, ignore_errors=True)
    check("临时目录已删", not os.path.exists(want))
    check("原版 json 还在", os.path.isfile(os.path.join(vdir, "26.4.json")))
    check("原版 jar 还在", os.path.isfile(jar))
    check("jar 大小没变", os.path.getsize(jar) == 1024 + 4)

    print("[3] versions 里本来就有 → 不动它")
    os.makedirs(want, exist_ok=True)
    with open(os.path.join(want, "26.4.json"), "w", encoding="utf-8") as fh:
        fh.write('{"id":"26.4"}')
    made2 = loaders._prepare_parent_version(mc_dir, "26.4")
    check("返回空串（没新建）", made2 == "", made2)
    with open(os.path.join(want, "26.4.json"), encoding="utf-8") as fh:
        check("原有文件没被覆盖", fh.read() == '{"id":"26.4"}')

    print("[4] 父版本根本不在 → 返回空")
    made3 = loaders._prepare_parent_version(mc_dir, "9.9")
    check("返回空串", made3 == "", made3)

    print("[5] 空 mc 名不炸")
    check("返回空串", loaders._prepare_parent_version(mc_dir, "") == "")

    shutil.rmtree(tmp, ignore_errors=True)
    print(f"\nFAIL={FAIL}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
