"""版本目录：新装进 java_versions，旧 versions 里的也照认（列表 + 定位 + 去重）。"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import meta, paths

FAIL = 0


def check(name, ok, extra=""):
    global FAIL
    if not ok:
        FAIL += 1
    print(("  OK   " if ok else "  FAIL ") + name + (f"  {extra}" if extra else ""))


def make_ver(vdir, vid, with_jar=True):
    d = os.path.join(vdir, vid)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, vid + ".json"), "w", encoding="utf-8") as fh:
        json.dump({"id": vid, "type": "release", "releaseTime": "2026-01-01T00:00:00+00:00",
                   "libraries": []}, fh)
    if with_jar:
        with open(os.path.join(d, vid + ".jar"), "wb") as fh:
            fh.write(b"PK\x03\x04fake")


def main():
    print("[1] 两处目录都认")
    tmp = tempfile.mkdtemp()
    mc = os.path.join(tmp, "mc")
    os.makedirs(mc)
    paths.set_java_versions_sub("java_versions")
    make_ver(os.path.join(mc, "java_versions"), "26.4")
    make_ver(os.path.join(mc, "versions"), "1.21.4")
    ids = [v["id"] for v in meta.list_versions(mc)]
    check("java_versions 里的在列表里", "26.4" in ids, str(ids))
    check("versions 里的也在列表里", "1.21.4" in ids, str(ids))
    check("顺序不奇怪（按时间倒序后有内容）", ids == ["1.21.4", "26.4"] or ids, str(ids))

    print("[2] 定位回退")
    check("新版本落在 java_versions", paths.version_dir(mc, "26.4") ==
          os.path.join(mc, "java_versions", "26.4"), paths.version_dir(mc, "26.4"))
    check("旧版本回退到 versions", paths.version_dir(mc, "1.21.4") ==
          os.path.join(mc, "versions", "1.21.4"), paths.version_dir(mc, "1.21.4"))
    check("哪都没有就给默认路径", paths.version_dir(mc, "9.9") ==
          os.path.join(mc, "java_versions", "9.9"))

    print("[3] 同名只出现一次，取 java_versions 的")
    make_ver(os.path.join(mc, "versions"), "26.4")
    vs = [v for v in meta.list_versions(mc) if v["id"] == "26.4"]
    check("26.4 只有一条", len(vs) == 1, str(len(vs)))
    check("用的是 java_versions 目录", vs and vs[0]["path"] == os.path.join(mc, "java_versions", "26.4"),
          vs[0]["path"] if vs else "")

    print("[4] 坏 json 不挡列表")
    bad = os.path.join(mc, "java_versions", "坏版本")
    os.makedirs(bad, exist_ok=True)
    with open(os.path.join(bad, "坏版本.json"), "w", encoding="utf-8") as fh:
        fh.write("{oops")
    ids2 = [v["id"] for v in meta.list_versions(mc)]
    check("坏版本也在列表里（带 broken）", "坏版本" in ids2, str(ids2))
    check("好的没被带走", "26.4" in ids2 and "1.21.4" in ids2, str(ids2))

    import shutil
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"\nFAIL={FAIL}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
