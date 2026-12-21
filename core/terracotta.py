"""陶瓦联机（Terracotta）：下载、启动，以及通过它的本地 HTTP API 开房 / 加入。

Terracotta 是 burningtnt 的开源项目（AGPL-3.0，基于 EasyTier）。它以
`terracotta --hmcl <file>` 启动时会在 127.0.0.1 上开一个随机端口的 HTTP 服务，
端口写进 <file>（先写 .tmp 再改名），已有实例在跑时端口也可以从
%TEMP%\\terracotta\\terracotta.lock（2 字节大端）读出来。

我们只用它的 HTTP 接口，不碰、也不重打包它的二进制；它的许可证里明确允许
「通过本作品提供的进程间通信接口（如 HTTP API）与未经修改的本作品应用程序
交互」，条件是在界面上明显标注版权信息 —— 联机页底部那一行就是干这个的。
接口文档：https://burningtnt.github.io/Terracotta/http-api/
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

from . import paths, proc

VERSION = "0.4.2"
ASSET = "terracotta-{v}-windows-x86_64-pkg.tar.gz"
MIRRORS = (
    "https://gitee.com/burningtnt/Terracotta/releases/download/v{v}/{asset}",
    "https://github.com/burningtnt/Terracotta/releases/download/v{v}/{asset}",
)
HOME_URL = "https://burningtnt.github.io/Terracotta/"
UA = {"User-Agent": "MorningLauncher/1.0 (Terracotta HTTP API)"}

_STATE = {"proc": None, "port": 0}


# ---------------------------------------------------------------- 路径与安装
def bin_dir(mc_dir: str) -> str:
    return os.path.join(mc_dir, "terracotta")


def exe_path(mc_dir: str) -> str:
    return os.path.join(bin_dir(mc_dir), "terracotta.exe")


def installed(mc_dir: str) -> bool:
    return os.path.isfile(exe_path(mc_dir))


def version_text(mc_dir: str) -> str:
    p = os.path.join(bin_dir(mc_dir), "version.txt")
    try:
        with open(p, encoding="utf-8") as f:
            return (f.read() or "").strip()
    except OSError:
        return ""


def _download(url: str, dest: str, progress=None, cancel=None) -> None:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        got = 0
        while True:
            if cancel is not None and cancel.is_set():
                raise RuntimeError("已取消")
            chunk = r.read(65536)
            if not chunk:
                break
            f.write(chunk)
            got += len(chunk)
            if progress and total:
                progress(got, total)


def _extract(tar_path: str, dest: str) -> None:
    """从发d行包里挑 exe 和 dll 出来，别的（README、metadata）一概不落盘。

    官方包里的 exe 叫 terracotta-<版本>-windows-x86_64.exe，还带一个
    VCRUNTIME140.DLL（系统缺 VC 运行库时要靠它），统一落地成 terracotta.exe。
    """
    target = os.path.join(dest, "terracotta.exe")
    with tarfile.open(tar_path, "r:gz") as tf:
        for m in tf.getmembers():
            if not m.isfile():
                continue
            base = os.path.basename(m.name.replace("\\", "/"))
            low = base.lower()
            if low.endswith(".exe") and "terracotta" in low:
                out_name = "terracotta.exe"
            elif low.endswith(".dll"):
                out_name = base
            else:
                continue
            src = tf.extractfile(m)
            if src is None:
                continue
            out_path = os.path.join(dest, out_name)
            tmp = out_path + ".part"
            with src, open(tmp, "wb") as out:
                shutil.copyfileobj(src, out)
            os.replace(tmp, out_path)
            try:
                os.chmod(out_path, 0o755)
            except OSError:
                pass
    if not os.path.isfile(target):
        raise RuntimeError("压缩包里没找到 terracotta 的可执行文件")


def _tag_num(tag: str) -> str:
    return tag[1:] if tag.startswith("v") else tag


def latest_tag(timeout: float = 8.0) -> str:
    """GitHub 上的最新发行版 tag；查不到（限流 / 被墙）就用内置版本。"""
    try:
        req = urllib.request.Request(
            "https://api.github.com/repos/burningtnt/Terracotta/releases/latest",
            headers=UA)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return str(json.loads(r.read().decode("utf-8")).get("tag_name") or "")
    except (OSError, urllib.error.URLError, ValueError):
        return ""


def candidates() -> list[tuple[str, str]]:
    """(下载地址, 版本标签) 的候选列表：先内置版本（快、不用查 API），
    内置版本下不动了再问 GitHub 拿最新版重试一遍。"""
    tags = ["v" + VERSION]
    out = []
    for tag in tags:
        num = _tag_num(tag)
        asset = ASSET.format(v=num)
        for tpl in MIRRORS:
            out.append((tpl.format(v=num, asset=asset), tag))
    return out


def candidates_with_latest() -> list[tuple[str, str]]:
    """内置版本全挂了，再拿最新版碰碰运气。"""
    base = candidates()
    tag = latest_tag()
    if not tag or tag == "v" + VERSION:
        return base
    num = _tag_num(tag)
    asset = ASSET.format(v=num)
    return base + [(tpl.format(v=num, asset=asset), tag) for tpl in MIRRORS]


def install(mc_dir: str, log=None, progress=None, cancel=None) -> tuple[bool, str]:
    """下载并解出 terracotta.exe（已经装好就直接返回）。"""
    d = bin_dir(mc_dir)
    paths.ensure_dir(d)
    exe = exe_path(mc_dir)
    if os.path.isfile(exe):
        return True, ""
    part = os.path.join(d, "download.part")
    errs: list[str] = []
    seen: set[str] = set()

    def attempt(items) -> str:
        for url, tag in items:
            if url in seen:
                continue
            seen.add(url)
            if cancel is not None and cancel.is_set():
                return ""
            if log:
                log("下载陶瓦联机 " + url)
            try:
                _download(url, part, progress, cancel)
                _extract(part, d)
            except (OSError, urllib.error.URLError, RuntimeError, tarfile.TarError) as e:
                errs.append(f"{urllib.parse.urlsplit(url).netloc} {tag}: {e}")
                continue
            finally:
                try:
                    os.remove(part)
                except OSError:
                    pass
            if os.path.isfile(exe):
                return tag
        return ""

    got_version = attempt(candidates()) or attempt(candidates_with_latest())
    if not got_version:
        return False, "下载失败：" + ("；".join(errs[-3:]) or "没有可用的下载源")
    try:
        with open(os.path.join(d, "version.txt"), "w", encoding="utf-8") as f:
            f.write(got_version)
    except OSError:
        pass
    return True, ""


# ---------------------------------------------------------------- 进程与端口
def port_file() -> str:
    return os.path.join(tempfile.gettempdir(), "ml-terracotta-port.json")


def lock_port() -> int:
    """已经在跑的陶瓦实例：端口在 %TEMP%\\terracotta\\terracotta.lock 里（2 字节大端）。"""
    p = os.path.join(tempfile.gettempdir(), "terracotta", "terracotta.lock")
    try:
        with open(p, "rb") as f:
            raw = f.read(2)
    except OSError:
        return 0
    if len(raw) < 2:
        return 0
    return int.from_bytes(raw[:2], "big")


def start(mc_dir: str, log=None, timeout: float = 14.0) -> tuple[bool, str, int]:
    """拉起陶瓦联机，返回 (成功, 提示, 端口)。已经在跑就直接复用。"""
    port = lock_port()
    if port and alive(port):
        _STATE["port"] = port
        return True, "", port
    exe = exe_path(mc_dir)
    if not os.path.isfile(exe):
        return False, "陶瓦联机还没下载好", 0
    pf = port_file()
    for p in (pf, pf + ".tmp"):
        try:
            os.remove(p)
        except OSError:
            pass
    try:
        _STATE["proc"] = proc.popen([exe, "--hmcl", pf],
                                    cwd=os.path.dirname(exe),
                                    stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
    except OSError as e:
        return False, f"启动陶瓦联机失败：{e}", 0
    if log:
        log("正在启动陶瓦联机…")
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            with open(pf, encoding="utf-8") as f:
                port = int(json.load(f).get("port") or 0)
        except (OSError, ValueError, TypeError):
            port = 0
        if port and alive(port):
            _STATE["port"] = port
            return True, "", port
        time.sleep(0.1)
    return False, "陶瓦联机没能起来（14 秒内没拿到端口）", 0


def alive(port: int) -> bool:
    return bool(port) and meta(port) is not None


# ---------------------------------------------------------------- HTTP API
def _get(port: int, path: str, timeout: float = 3.0) -> tuple[int, bytes]:
    url = f"http://127.0.0.1:{int(port)}{path}"
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except (urllib.error.URLError, OSError, ValueError):
        return 0, b""


def _json(port: int, path: str, timeout: float = 3.0):
    code, body = _get(port, path, timeout)
    if code != 200:
        return None
    try:
        return json.loads(body.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return None


def meta(port: int):
    """版本信息；也能当「还活着吗」的探针。"""
    return _json(port, "/meta", timeout=1.5)


def state(port: int):
    return _json(port, "/state")


def _q(**kw) -> str:
    parts = []
    for k, v in kw.items():
        if v is None or v == "":
            continue
        if isinstance(v, (list, tuple)):
            for item in v:
                if item:
                    parts.append(f"{k}={urllib.parse.quote(str(item), safe='')}")
            continue
        parts.append(f"{k}={urllib.parse.quote(str(v), safe='')}")
    return ("?" + "&".join(parts)) if parts else ""


def host(port: int, player: str = "", nodes=()) -> tuple[bool, str]:
    """以房主身份开房（room / player / public_nodes 都走 query）。"""
    code, body = _get(port, "/state/scanning" + _q(player=player, public_nodes=nodes), timeout=6.0)
    if code == 200:
        return True, ""
    return False, f"开房失败（HTTP {code or '连接不上'}）"


def join(port: int, room: str, player: str = "", nodes=()) -> tuple[bool, str]:
    code, body = _get(port, "/state/guesting" + _q(room=room, player=player, public_nodes=nodes),
                      timeout=6.0)
    if code == 200:
        return True, ""
    if code == 400:
        return False, "邀请码不对（形如 U/XXXX-XXXX-XXXX-XXXX），或者现在不在待机状态"
    return False, f"加入失败（HTTP {code or '连接不上'}）"


def home(port: int) -> tuple[bool, str]:
    """回到待机（房间码作废）。"""
    code, _ = _get(port, "/state/ide", timeout=4.0)
    return code == 200, "" if code == 200 else f"取消失败（HTTP {code or '连接不上'}）"


def goodbye(port: int, wait: float = 3.0) -> tuple[bool, str]:
    """让陶瓦联机自己退出。它收到 /panic 会直接收摊，响应可能来不及发完，
    所以以「端口真的不通了」为准。"""
    if not port:
        return True, ""
    _get(port, "/panic?peaceful=true", timeout=4.0)
    t0 = time.time()
    while time.time() - t0 < wait:
        if not alive(port):
            break
        time.sleep(0.2)
    _STATE["port"] = 0
    _STATE["proc"] = None
    return True, ""


def nodes_for(mc_dir: str) -> list[str]:
    """留给以后自定义公共节点：terracotta/nodes.txt，一行一个。"""
    p = os.path.join(bin_dir(mc_dir), "nodes.txt")
    try:
        with open(p, encoding="utf-8") as f:
            return [ln.strip() for ln in f if ln.strip() and not ln.strip().startswith("#")]
    except OSError:
        return []
