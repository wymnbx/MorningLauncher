"""PaperConnect：基岩版（Bedrock）联机。

PaperConnect 是 Round Studio（BedrockBoot / BMCBL）公开的基岩版联机协议，
本身只是一层约定：联机码 P/NNNN-NNNN-SSSS-SSSS 推出一个 EasyTier 网络
（网络名 paper-connect-NNNN-NNNN、网络密钥 SSSS-SSSS），房主的 EasyTier
主机名形如 paper-connect-server-<端口>，房客按主机名找到房主，再用 TCP 说
c:ping / c:player 拿到游戏端口和玩家名单。
规范：https://docs.roundstudio.top/docs/standard/paperconnect

我们这里只调用 EasyTier 官方命令行程序（Apache-2.0），自己实现联机码、
TCP 协议和房间状态，不重打包任何第三方二进制；EasyTier 首次使用才下载到
.minecraft/paperconnect/，所以 exe 不会被撑大。
"""
from __future__ import annotations

import atexit
import json
import os
import secrets
import socket
import subprocess
import threading
import time
import urllib.request
import zipfile

from . import paths, proc

VERSION = "2.6.4"
ASSET = "easytier-windows-x86_64-v{V}.zip"
# 国内直连 GitHub 基本不通，官方下载页给的就是这几个加速通道
MIRRORS = (
    "https://cdn.gh-proxy.com/https://github.com/EasyTier/EasyTier/releases/download/v{v}/{a}",
    "https://gh-proxy.com/https://github.com/EasyTier/EasyTier/releases/download/v{v}/{a}",
    "https://hk.gh-proxy.org/https://github.com/EasyTier/EasyTier/releases/download/v{v}/{a}",
    "https://edgeone.gh-proxy.org/https://github.com/EasyTier/EasyTier/releases/download/v{v}/{a}",
)
DOC_URL = "https://docs.roundstudio.top/docs/standard/paperconnect"
HOME_URL = "https://easytier.cn/"
UA = {"User-Agent": "MorningLauncher/1.0 (PaperConnect)"}

# 联机码字符表：0-9、A-H、J-N、P-Z（去掉 I 和 O），共 34 个，映射到 [0, 33]
ALPHABET = "0123456789ABCDEFGHJKLMNPQRSTUVWXYZ"
# 社区公共节点（EasyTier 官方 public.easytier.top 已经下线，这里换成还活着的）
PUBLIC_PEERS = ("tcp://47.103.35.100:11010", "tcp://96.9.229.212:11010")

HOST_IP = "10.144.144.1"          # 房主的虚拟 IP（固定，房客才好直连）
GUEST_IP = "10.144.144.2"         # 房客的虚拟 IP
GAME_PORT = 19132                 # 基岩版局域网默认端口
PROTO_PORT = 19131                # PaperConnect 协议端口（房主监听）
PLAYER_TIMEOUT = 10.0             # 规范：超过 10 秒没心跳就算退出
HEARTBEAT = 5.0                   # 规范：每 5 秒一次心跳

_HOST_PREFIX = "paper-connect-server-"

_LOCK = threading.RLock()
_STATE = {
    "role": "",            # "" / "host" / "guest"
    "stage": "idle",       # idle / preparing / waiting / host-ok / guest-connecting / guest-ok / error / closed
    "msg": "",
    "room": "",
    "host_ip": "",
    "proto_port": PROTO_PORT,
    "game_port": GAME_PORT,
    "players": [],         # [{"player": 名字, "clientId": ..., "isRoomHost": bool}]
    "lat": 0,              # 往返延迟 ms（房客）
    "lan": False,          # 本机 19132 上是不是已经有世界在开
}
_RT = {
    "core": None,          # easytier-core 进程
    "server": None,        # 房主的 TCP 服务
    "srv_thread": None,
    "stop": None,          # threading.Event
    "rpc": 0,
    "room": "",
    "clients": {},         # 房主：clientId -> 最后心跳时间
}


# ---------------------------------------------------------------- 联机码
def gen_room() -> str:
    """生成 P/NNNN-NNNN-SSSS-SSSS 联机码（16 位 34 进制小端数能被 7 整除）。"""
    d = [secrets.randbelow(34) for _ in range(15)]
    total = 0
    for i, v in enumerate(d):
        total += v * pow(34, i, 7 * 34)      # 只需要低位，模 7 就够
    # 34 ≡ -1 (mod 7)，第 16 位的权重 ≡ -1，所以 d15 ≡ total (mod 7)
    d.append(total % 7)
    s = "".join(ALPHABET[v] for v in d)
    return f"P/{s[0:4]}-{s[4:8]}-{s[8:12]}-{s[12:16]}"


def room_body(code: str) -> str:
    """只留 16 位字符（前面的 P/ 是固定前缀，不算在数里）。"""
    text = (code or "").strip()
    if "/" in text:                       # P/XXXX-XXXX-XXXX-XXXX
        text = text.rsplit("/", 1)[1]
    s = "".join(ch for ch in text.upper() if ch in ALPHABET)
    return s[:16]


def room_ok(code: str) -> bool:
    s = room_body(code)
    if len(s) != 16:
        return False
    v = 0
    for i, ch in enumerate(s):
        v += ALPHABET.index(ch) * pow(34, i, 7 * 34)
    return v % 7 == 0


def norm_room(text: str) -> str:
    """把用户随便贴的东西整理成 P/XXXX-XXXX-XXXX-XXXX；认不出就返回空串。"""
    s = room_body(text)
    if len(s) != 16:
        return ""
    return f"P/{s[0:4]}-{s[4:8]}-{s[8:12]}-{s[12:16]}"


def net_name(code: str) -> str:
    s = room_body(code)
    return f"paper-connect-{s[0:4]}-{s[4:8]}"


def net_secret(code: str) -> str:
    s = room_body(code)
    return f"{s[8:12]}-{s[12:16]}"


# ---------------------------------------------------------------- 组件
def bin_dir(mc_dir: str) -> str:
    return os.path.join(mc_dir, "paperconnect")


def core_exe(mc_dir: str) -> str:
    return os.path.join(bin_dir(mc_dir), "easytier-core.exe")


def cli_exe(mc_dir: str) -> str:
    return os.path.join(bin_dir(mc_dir), "easytier-cli.exe")


def installed(mc_dir: str) -> bool:
    return os.path.isfile(core_exe(mc_dir)) and os.path.isfile(cli_exe(mc_dir))


def version_text(mc_dir: str) -> str:
    try:
        with open(os.path.join(bin_dir(mc_dir), "version.txt"), encoding="utf-8") as f:
            return (f.read() or "").strip()
    except OSError:
        return ""


_NEED = ("easytier-core.exe", "easytier-cli.exe", "wintun.dll", "Packet.dll", "WinDivert64.sys")


def _download(url: str, dest: str, progress=None, cancel=None) -> None:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        got = 0
        while True:
            if cancel is not None and cancel.is_set():
                raise RuntimeError("已取消")
            chunk = r.read(262144)
            if not chunk:
                break
            f.write(chunk)
            got += len(chunk)
            if progress and total:
                progress(got, total)


def _extract(zip_path: str, dest: str) -> None:
    """只挑要用的几个文件，web 控制台那两个（46 MB）不要。"""
    with zipfile.ZipFile(zip_path) as z:
        for m in z.namelist():
            base = os.path.basename(m).lower()
            if base not in _NEED:
                continue
            out_path = os.path.join(dest, base)
            tmp = out_path + ".part"
            with z.open(m) as src, open(tmp, "wb") as out:
                out.write(src.read())
            os.replace(tmp, out_path)


def install(mc_dir: str, log=None, progress=None, cancel=None) -> tuple[bool, str]:
    """下载并解出 EasyTier（已经装好就直接返回）。"""
    d = bin_dir(mc_dir)
    paths.ensure_dir(d)
    if installed(mc_dir):
        return True, ""
    part = os.path.join(d, "download.part")
    errs: list[str] = []
    for tpl in MIRRORS:
        url = tpl.format(v=VERSION, a=ASSET.format(V=VERSION))
        if cancel is not None and cancel.is_set():
            return False, "已取消"
        if log:
            log("下载 EasyTier " + url)
        try:
            _download(url, part, progress, cancel)
            _extract(part, d)
        except Exception as e:  # noqa: BLE001
            errs.append(f"{url.split('/')[2]}: {e}")
            continue
        finally:
            try:
                os.remove(part)
            except OSError:
                pass
        if installed(mc_dir):
            try:
                with open(os.path.join(d, "version.txt"), "w", encoding="utf-8") as f:
                    f.write(VERSION)
            except OSError:
                pass
            return True, ""
    return False, "下载 EasyTier 失败：" + ("；".join(errs[-2:]) or "没有可用下载源")


def peers_for(mc_dir: str) -> list[str]:
    """公共节点：paperconnect/nodes.txt 一行一个；没有就用内置的那两个。"""
    p = os.path.join(bin_dir(mc_dir), "nodes.txt")
    try:
        with open(p, encoding="utf-8") as f:
            got = [ln.strip() for ln in f if ln.strip() and not ln.strip().startswith("#")]
        if got:
            return got
    except OSError:
        pass
    return list(PUBLIC_PEERS)


# ---------------------------------------------------------------- 小工具
def _port_free(port: int) -> bool:
    t = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        t.bind(("0.0.0.0", port))
        u.bind(("0.0.0.0", port))
        return True
    except OSError:
        return False
    finally:
        t.close()
        u.close()


def _free_tcp(start: int, end: int, limit: int = 200) -> int:
    """在 [start, end] 里随机试一个 TCP+UDP 都空着的端口。"""
    for p in range(start, min(end, start + limit - 1) + 1):
        if p >= 1 and _port_free(p):
            return p
    return 0


def _rand_port() -> int:
    for _ in range(60):
        p = 20000 + secrets.randbelow(30000)
        if _port_free(p) and _port_free(p + 1):
            return p
    return 0


def udp_busy(port: int = GAME_PORT) -> bool:
    """19132 被占着 = 本机已经有基岩世界在开。"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.bind(("0.0.0.0", port))
        return False
    except OSError:
        return True
    finally:
        s.close()


def _set(**kw) -> None:
    with _LOCK:
        _STATE.update(kw)


def status() -> dict:
    with _LOCK:
        out = dict(_STATE)
        out["players"] = list(_STATE.get("players") or [])
        out["lan"] = udp_busy(GAME_PORT)
        return out


def log_lines() -> list[str]:
    """房主/房客共用的一份简易日志（UI 里能看）。"""
    with _LOCK:
        return list(_STATE.get("lines") or [])


def _note(msg: str) -> None:
    with _LOCK:
        lines = list(_STATE.get("lines") or [])
        lines.append(msg)
        _STATE["lines"] = lines[-80:]


# ---------------------------------------------------------------- 启动 EasyTier
def _start_core(mc_dir: str, room: str, ipv4: str, hostname: str, extra=(),
                listen: bool = True) -> tuple[bool, str, int]:
    """拉起 easytier-core，返回 (成功, 提示, rpc 端口)。"""
    core = core_exe(mc_dir)
    if not os.path.isfile(core):
        return False, "EasyTier 还没下载好", 0
    rpc = _rand_port()
    if not rpc:
        return False, "没有空闲的本地端口给 EasyTier 用", 0
    cmd = [core,
           "--network-name", net_name(room),
           "--network-secret", net_secret(room),
           "--ipv4", ipv4,
           "--hostname", hostname,
           "--instance-name", "morning-launcher",
           "--rpc-portal", f"127.0.0.1:{rpc}",
           "--disable-ipv6", "true"]
    if listen:
        port = _rand_port()
        if not port:
            return False, "没有空闲端口给 EasyTier 监听", 0
        cmd += ["--listeners", f"tcp://0.0.0.0:{port}"]
    else:
        cmd += ["--no-listener"]
    for p in (extra or peers_for(mc_dir)):
        cmd += ["-p", p]
    logp = os.path.join(bin_dir(mc_dir), "easytier-host.log" if ipv4 == HOST_IP
                        else "easytier-guest.log")
    try:
        out = open(logp, "w", encoding="utf-8", errors="replace")
    except OSError:
        out = subprocess.DEVNULL
    try:
        p = proc.popen(cmd, cwd=bin_dir(mc_dir), stdout=out, stderr=subprocess.STDOUT)
    except OSError as e:
        return False, f"启动 EasyTier 失败：{e}", 0
    with _LOCK:
        _RT["core"] = p
        _RT["rpc"] = rpc
        _RT["room"] = room
        _RT["logp"] = logp
    _note(f"EasyTier 已启动（rpc {rpc}）")
    return True, "", rpc


def core_dead_reason() -> str:
    """EasyTier 起来没多久就退了：把日志最后一行有用的东西捞出来给用户看。"""
    core = _RT.get("core")
    if core is None or core.poll() is None:
        return ""
    path = str(_RT.get("logp") or "")
    tail = ""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = [ln.strip() for ln in f if ln.strip()]
        for ln in reversed(lines):
            if "ERROR" in ln or "error" in ln:
                tail = ln
                break
        if not tail and lines:
            tail = lines[-1]
    except OSError:
        pass
    if "10048" in tail or "只允许使用一次" in tail:
        tail = "端口被别的程序占了"
    return f"EasyTier 退出了：{tail or '虚拟网卡没装起来'}"


def _cli(mc_dir: str, *args, timeout: float = 6.0) -> str:
    rpc = int(_RT.get("rpc") or 0)
    if not rpc:
        return ""
    cmd = [cli_exe(mc_dir), "-p", f"127.0.0.1:{rpc}", *args]
    try:
        r = proc.run(cmd, capture_output=True, text=True, encoding="utf-8",
                     errors="replace", timeout=timeout)
        return r.stdout or ""
    except (OSError, subprocess.SubprocessError):
        return ""


def peers(mc_dir: str) -> list[dict]:
    """当前 EasyTier 网络里能看到的所有节点。"""
    raw = _cli(mc_dir, "-o", "json", "peer")
    if not raw.strip():
        return []
    try:
        data = json.loads(raw)
    except ValueError:
        return []
    return [d for d in data if isinstance(d, dict)]


def _wait_ready(mc_dir: str, timeout: float = 12.0) -> bool:
    t0 = time.time()
    while time.time() - t0 < timeout:
        core = _RT.get("core")
        if core is not None and core.poll() is not None:
            return False
        if _cli(mc_dir, "-o", "json", "node", timeout=3).strip():
            return True
        time.sleep(0.4)
    return False


# ---------------------------------------------------------------- 房主：TCP 协议服务
def _reply(obj) -> bytes:
    return (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")


class _Handler:
    """一个连接上按行收 `c:xxx\\0{json}`，回一行 JSON。"""

    def __init__(self, sock):
        self.sock = sock
        self.buf = b""

    def read_line(self) -> str:
        while b"\n" not in self.buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                return ""
            self.buf += chunk
        line, self.buf = self.buf.split(b"\n", 1)
        return line.decode("utf-8", "replace").strip()

    def send(self, obj) -> None:
        self.sock.sendall(_reply(obj))


def _players_now() -> list[dict]:
    now = time.time()
    with _LOCK:
        clients = dict(_RT.get("clients") or {})
        for cid, item in list(clients.items()):
            if now - float(item.get("t") or 0) > PLAYER_TIMEOUT:
                clients.pop(cid, None)
        _RT["clients"] = clients
        return [{"player": v.get("player") or "", "clientId": k,
                 "isRoomHost": bool(v.get("host"))} for k, v in clients.items()]


def _serve_client(conn: socket.socket) -> None:
    h = _Handler(conn)
    try:
        while True:
            line = h.read_line()
            if not line:
                return
            ns, _, body = line.partition("\0")
            ns = ns.strip()
            try:
                req = json.loads(body) if body.strip() else {}
            except ValueError:
                req = {}
            if not isinstance(req, dict):
                req = {}
            now = int(time.time() * 1000)
            if ns == "c:ping":
                h.send({"time": req.get("time") or now, "returnTime": now,
                        "gameType": "MinecraftBedrock", "gameProtocolType": "UDP",
                        "gamePort": int(_STATE.get("game_port") or GAME_PORT)})
            elif ns == "c:player":
                cid = str(req.get("clientId") or "MorningLauncher-1.0")
                with _LOCK:
                    clients = dict(_RT.get("clients") or {})
                    clients[cid] = {"player": str(req.get("playerName") or ""),
                                    "t": time.time(), "host": False}
                    _RT["clients"] = clients
                    _STATE["players"] = _players_now()
                h.send({"returnTime": now, "players": _players_now()})
            else:
                h.send({"returnTime": now, "players": _players_now()})
    except OSError:
        pass
    finally:
        try:
            conn.close()
        except OSError:
            pass


def _accept_loop(server: socket.socket, stop: threading.Event) -> None:
    server.settimeout(0.5)
    while not stop.is_set():
        try:
            conn, _addr = server.accept()
        except socket.timeout:
            continue
        except OSError:
            break
        threading.Thread(target=_serve_client, args=(conn,), daemon=True).start()


def _start_server(port: int) -> tuple[bool, str]:
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        srv.bind(("0.0.0.0", port))
        srv.listen(16)
    except OSError as e:
        try:
            srv.close()
        except OSError:
            pass
        return False, f"协议端口 {port} 打不开：{e}"
    stop = threading.Event()
    th = threading.Thread(target=_accept_loop, args=(srv, stop), daemon=True)
    th.start()
    with _LOCK:
        _RT["server"] = srv
        _RT["stop"] = stop
    return True, ""


# ---------------------------------------------------------------- 房主 / 房客
def host(mc_dir: str, room: str = "", player: str = "") -> tuple[bool, str]:
    """开房：生成/沿用联机码，拉起 EasyTier 和协议服务。"""
    ok, msg = install(mc_dir)
    if not ok:
        _set(stage="error", msg=msg, role="host")
        return False, msg
    room = norm_room(room) or gen_room()
    if not room_ok(room):
        room = gen_room()
    _set(role="host", stage="preparing", msg="", room=room, host_ip=HOST_IP,
         game_port=GAME_PORT, players=[], lat=0)
    port = _free_tcp(PROTO_PORT, PROTO_PORT + 20)
    if not port:
        msg = "没有空闲端口给联机协议用（19131-19151 都占着）"
        _set(stage="error", msg=msg)
        return False, msg
    ok, msg = _start_server(port)
    if not ok:
        _set(stage="error", msg=msg)
        return False, msg
    ok, msg, _rpc = _start_core(mc_dir, room, HOST_IP, f"{_HOST_PREFIX}{port}", listen=True)
    if not ok:
        _stop_server()
        _set(stage="error", msg=msg)
        return False, msg
    with _LOCK:
        _STATE["proto_port"] = port
        clients = dict(_RT.get("clients") or {})
        clients["MorningLauncher-host"] = {"player": player or "房主", "t": time.time(), "host": True}
        _RT["clients"] = clients
        _STATE["players"] = _players_now()
        _STATE["stage"] = "host-ok"
        _STATE["msg"] = ""
    _note(f"房间已开：{room}（协议端口 {port}）")
    return True, ""


def _stop_server() -> None:
    stop = _RT.get("stop")
    if stop is not None:
        stop.set()
    srv = _RT.get("server")
    if srv is not None:
        try:
            srv.close()
        except OSError:
            pass
    with _LOCK:
        _RT["server"] = None
        _RT["stop"] = None


def _jc_ping(ip: str, port: int, timeout: float = 4.0) -> dict:
    """房客：c:ping 拿游戏端口。"""
    t0 = time.time()
    with socket.create_connection((ip, port), timeout=timeout) as s:
        h = _Handler(s)
        s.sendall(("c:ping\0" + json.dumps({"time": int(t0 * 1000)}) + "\n").encode("utf-8"))
        line = h.read_line()
    if not line:
        raise OSError("房主没有回话")
    data = json.loads(line)
    data["_ms"] = int((time.time() - t0) * 1000)
    return data


class _GuestSession(threading.Thread):
    """房客：心跳线程（c:player，每 5 秒一次）。"""

    def __init__(self, ip: str, port: int, player: str, stop: threading.Event):
        super().__init__(daemon=True)
        self.ip, self.port, self.player, self.stop = ip, port, player, stop

    def run(self) -> None:
        sock = None
        while not self.stop.is_set():
            try:
                if sock is None:
                    sock = socket.create_connection((self.ip, self.port), timeout=5)
                h = _Handler(sock)
                sock.sendall(("c:player\0" + json.dumps(
                    {"clientId": "MorningLauncher-1.0", "playerName": self.player},
                    ensure_ascii=False) + "\n").encode("utf-8"))
                line = h.read_line()
                if not line:
                    raise OSError("连接被房主断开")
                data = json.loads(line)
                with _LOCK:
                    _STATE["players"] = list(data.get("players") or [])
                    _STATE["stage"] = "guest-ok"
                self.stop.wait(HEARTBEAT)
            except (OSError, ValueError, json.JSONDecodeError):
                try:
                    if sock is not None:
                        sock.close()
                except OSError:
                    pass
                sock = None
                self.stop.wait(1.0)
        try:
            if sock is not None:
                sock.close()
        except OSError:
            pass


def join(mc_dir: str, code: str, player: str = "") -> tuple[bool, str]:
    """加入房间：拉起 EasyTier，按主机名找到房主，再 ping 一下。"""
    room = norm_room(code)
    if not room:
        msg = "联机码不对，样子是 P/XXXX-XXXX-XXXX-XXXX"
        _set(stage="error", msg=msg, role="guest")
        return False, msg
    ok, msg = install(mc_dir)
    if not ok:
        _set(stage="error", msg=msg, role="guest")
        return False, msg
    _set(role="guest", stage="preparing", msg="", room=room,
         players=[], lat=0, host_ip="")
    ok, msg, _rpc = _start_core(mc_dir, room, GUEST_IP,
                                f"MorningLauncher-{secrets.token_hex(2)}", listen=False)
    if not ok:
        _set(stage="error", msg=msg)
        return False, msg
    _set(stage="guest-connecting")

    def work() -> None:
        deadline = time.time() + 60
        host_ip, proto, last_err = "", 0, ""
        while time.time() < deadline:
            core = _RT.get("core")
            if core is not None and core.poll() is not None:
                last_err = core_dead_reason()
                break
            for p in peers(mc_dir):
                hn = str(p.get("hostname") or "")
                ip = str(p.get("ipv4") or "")
                if hn.startswith(_HOST_PREFIX) and ip:
                    try:
                        proto = int(hn[len(_HOST_PREFIX):])
                    except ValueError:
                        proto = PROTO_PORT
                    host_ip = ip
                    break
            if host_ip:
                break
            time.sleep(1.0)
        if not host_ip:
            _set(stage="error", msg=last_err or "没找到房主：联机码不对，或者房主还没连上网")
            return
        _set(host_ip=host_ip, proto_port=proto)
        try:
            info = _jc_ping(host_ip, proto)
        except (OSError, ValueError) as e:
            _set(stage="error", msg=f"找到房主 {host_ip} 了，但连不上协议端口 {proto}：{e}")
            return
        _set(game_port=int(info.get("gamePort") or GAME_PORT), lat=int(info.get("_ms") or 0),
             stage="guest-ok", msg="")
        _note(f"已连上房主 {host_ip}:{proto}")
        stop = threading.Event()
        with _LOCK:
            _RT["gstop"] = stop
        _GuestSession(host_ip, proto, player or "玩家", stop).start()

    threading.Thread(target=work, daemon=True).start()
    return True, ""


def stop(wait: float = 3.0) -> None:
    """退出联机：关协议服务、让 EasyTier 收摊。"""
    with _LOCK:
        stop_ev = _RT.get("gstop")
    if stop_ev is not None:
        stop_ev.set()
        with _LOCK:
            _RT["gstop"] = None
    _stop_server()
    core = _RT.get("core")
    if core is not None and core.poll() is None:
        try:
            core.terminate()
        except OSError:
            pass
        t0 = time.time()
        while time.time() - t0 < wait and core.poll() is None:
            time.sleep(0.1)
        if core.poll() is None:
            try:
                core.kill()
            except OSError:
                pass
    with _LOCK:
        _RT["core"] = None
        _RT["rpc"] = 0
        _RT["clients"] = {}
    _set(role="", stage="closed", msg="", players=[], lat=0, room="", host_ip="")
    _note("联机已退出")


atexit.register(stop)


def address() -> str:
    """给玩家看的「地址:端口」。"""
    st = status()
    ip = st.get("host_ip") or ""
    if not ip:
        return ""
    return f"{ip}:{int(st.get('game_port') or GAME_PORT)}"
