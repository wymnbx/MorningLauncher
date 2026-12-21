"""PaperConnect 联网自检：两个进程在本机各跑一个 EasyTier 实例，房主开房、房客加入。

跑法：py -3 tools\\_test_pc_link.py [--fast]
会真的拉起 easytier-core（会建虚拟网卡），跑完把进程收掉。
"""
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from core import paperconnect as P  # noqa: E402

PY = sys.executable
TOOLS = os.path.join(ROOT, "tools")
MC = os.path.join(ROOT, ".minecraft")
TMP = os.path.join(ROOT, "uiqt")
HOST_JSON = os.path.join(TMP, "_pc_host.json")
GUEST_JSON = os.path.join(TMP, "_pc_guest.json")

PASS = FAIL = 0


def check(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  OK   {name}  {extra}", flush=True)
    else:
        FAIL += 1
        print(f"  FAIL {name}  {extra}", flush=True)


def read_state(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def wait_stage(path, stage, timeout, procs=()):
    t0 = time.time()
    while time.time() - t0 < timeout:
        st = read_state(path)
        if st.get("stage") == stage:
            return st
        for p in procs:
            if p is not None and p.poll() is not None:
                return read_state(path)
        time.sleep(0.5)
    return read_state(path)


def main():
    for f in (HOST_JSON, GUEST_JSON):
        try:
            os.remove(f)
        except OSError:
            pass
    subprocess.run(["taskkill", "/IM", "easytier-core.exe", "/F"],
                   capture_output=True)
    room = P.gen_room()
    print("联机码", room, flush=True)
    check("联机码本身合法", P.room_ok(room))

    host = subprocess.Popen([PY, os.path.join(TOOLS, "_pc_host.py"), room, HOST_JSON, MC, "150"],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    st = wait_stage(HOST_JSON, "host-ok", 90, (host,))
    check("房主开房成功", st.get("stage") == "host-ok", str(st.get("stage")) + " " + str(st.get("msg")))
    check("房主状态里带联机码", st.get("room") == room, str(st.get("room")))
    check("房主虚拟 IP 固定", st.get("host_ip") == P.HOST_IP, str(st.get("host_ip")))
    proto = int(st.get("proto_port") or 0)
    check("房主协议端口落在 19131-19151", 19131 <= proto <= 19151, str(proto))

    guest = subprocess.Popen([PY, os.path.join(TOOLS, "_pc_guest.py"), room, GUEST_JSON, MC, "120"],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    t0 = time.time()
    gst = {}
    while time.time() - t0 < 120:
        gst = read_state(GUEST_JSON)
        if gst.get("stage") in ("guest-ok", "error"):
            break
        if guest.poll() is not None:
            break
        time.sleep(1.0)
    check("房客加房成功", gst.get("stage") == "guest-ok",
          f"{gst.get('stage')} {gst.get('msg')}")
    check("房客发现了房主 IP", gst.get("host_ip") == P.HOST_IP, str(gst.get("host_ip")))
    check("房客拿到游戏端口 19132", int(gst.get("game_port") or 0) == 19132,
          str(gst.get("game_port")))
    check("房客测到了延迟", int(gst.get("lat") or 0) >= 0, f"{gst.get('lat')} ms")

    time.sleep(7)                      # 等一次心跳
    st2 = read_state(HOST_JSON)
    names = [p.get("player") for p in (st2.get("players") or [])]
    check("房主看到房客进房间", "房客测试" in names, str(names))
    gst2 = read_state(GUEST_JSON)
    gnames = [p.get("player") for p in (gst2.get("players") or [])]
    check("房客看到房主在房间里", "房主测试" in gnames, str(gnames))

    for p in (host, guest):
        try:
            p.terminate()
        except OSError:
            pass
    time.sleep(1.5)
    subprocess.run(["taskkill", "/IM", "easytier-core.exe", "/F"], capture_output=True)
    print(f"\n结果：通过 {PASS} 项，失败 {FAIL} 项", flush=True)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
