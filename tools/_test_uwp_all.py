"""验证：UWP 老版本也能拿到直链（FE3 按 UpdateID 反查，BedrockBoot 同款路子）。"""
import os
import sys
import time

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJ)

from core import bedrock  # noqa: E402

FAIL = 0


def check(name, ok, extra=""):
    global FAIL
    print(("  OK   " if ok else "  FAIL ") + name + ((" " + str(extra)) if extra else ""))
    if not ok:
        FAIL += 1


def head(url):
    import urllib.request
    req = urllib.request.Request(url, method="HEAD")
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.status, int(r.headers.get("Content-Length") or 0)


def main():
    t0 = time.time()
    avail = bedrock.available()
    print("目录：Release %d 条 / Preview %d 条，用时 %.1fs"
          % (len(avail["Release"]), len(avail["Preview"]), time.time() - t0))
    check("Release 全量可见", len(avail["Release"]) > 100, len(avail["Release"]))
    check("每页展示时不需要直链", all(not v.get("url") for v in avail["Release"]))

    cases = [("1.21.11301.0", "Release"), ("1.21.9201.0", "Release"),
             (avail["Release"][0]["version"], "Release"),
             (avail["Preview"][0]["version"], "Preview")]
    for ver, kind in cases:
        t0 = time.time()
        try:
            url, name = bedrock.resolve_url(ver, kind, "x64")
        except Exception as e:  # noqa: BLE001
            check(f"{kind} {ver} 取直链", False, str(e)[:80])
            continue
        dt = time.time() - t0
        if not url:
            check(f"{kind} {ver} 取直链", False, "空")
            continue
        st, size = head(url)
        check(f"{kind} {ver} 直链可下", st == 200 and size > 50 * 1048576,
              "%.1fs · %s · %.0fMB" % (dt, st, size / 1048576))
        print("        ", name)


if __name__ == "__main__":
    main()
    print("\nFAIL =", FAIL)
