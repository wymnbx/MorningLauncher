"""Java 运行时（JRE）自动下载：装到 <mc_dir>/runtime/<名字>/，和 Mojang 官方布局一致。

为什么不直接下 Mojang 的 java-runtime：那个 manifest 一堆小文件、全程走 piston-data，
国内几十 KB/s；这里改成按大版本拉 Adoptium Temurin 的 JRE 单 zip（约 50 MB），
优先走高校镜像（南京大学镜像实测 1.5 MB/s，清华/中科大经常 403），最后回 GitHub 原链。

`javaruntime.scan()` 本来就会扫 `<mc_dir>/runtime/*`，所以装完立刻能被认出来。
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
import urllib.parse
import urllib.request
import zipfile

API = ("https://api.adoptium.net/v3/assets/latest/{major}/hotspot"
       "?architecture=x64&image_type=jre&os=windows&vendor=eclipse")
UA = "MorningLauncher/1.0 (JRE fetcher)"

# 下载镜像：{base}/{major}/jre/x64/windows/{文件名}
MIRRORS = (
    "https://mirror.nju.edu.cn/adoptium",
    "https://mirrors.tuna.tsinghua.edu.cn/Adoptium",
    "https://mirrors.ustc.edu.cn/adoptium",
)

_CACHE: dict[int, tuple[float, dict]] = {}
_TTL = 3600.0


class JreError(RuntimeError):
    pass


def _open(url: str, timeout: float = 30.0):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    return urllib.request.urlopen(req, timeout=timeout)


def latest(major: int, log=None) -> dict:
    """查某个大版本最新的 Temurin JRE：{file, url, sha256, size, version}。"""
    major = int(major)
    hit = _CACHE.get(major)
    if hit and time.time() - hit[0] < _TTL:
        return hit[1]
    try:
        with _open(API.format(major=major)) as resp:
            data = json.loads(resp.read().decode("utf-8", "ignore"))
    except Exception as e:  # noqa: BLE001
        raise JreError(f"查不到 Java {major} 的下载地址：{e}") from e
    if not isinstance(data, list) or not data:
        raise JreError(f"Adoptium 没有 Java {major} 的 Windows JRE")
    pkg = ((data[0].get("binary") or {}).get("package") or {})
    url = pkg.get("link") or ""
    if not url:
        raise JreError(f"Java {major} 的下载链接为空")
    name = urllib.parse.unquote(url.rsplit("/", 1)[-1])
    ck = pkg.get("checksum") or ""
    if isinstance(ck, dict):
        ck = ck.get("checksum") or ""
    out = {
        "file": name,
        "url": url,
        "sha256": str(ck).lower(),
        "size": int(pkg.get("size") or 0),
        "version": str((data[0].get("release") or {}).get("version") or ""),
    }
    _CACHE[major] = (time.time(), out)
    if log:
        log(f"[Java] 找到 Java {major}：{name}（{out['size'] / 1048576:.0f} MB）")
    return out


def runtime_dir(mc_dir: str) -> str:
    return os.path.join(mc_dir, "runtime")


def _java_exe(folder: str) -> str:
    for root, dirs, files in os.walk(folder):
        if "java.exe" in files and os.path.basename(root).lower() == "bin":
            return os.path.join(root, "java.exe")
        if "java.exe" in files:
            return os.path.join(root, "java.exe")
    return ""


def installed(mc_dir: str, major: int) -> str:
    """已经在 runtime/ 里的、大版本对得上的 java.exe；没有返回空串。"""
    from . import javaruntime

    root = runtime_dir(mc_dir)
    if not os.path.isdir(root):
        return ""
    for name in os.listdir(root):
        folder = os.path.join(root, name)
        if not os.path.isdir(folder) or name.startswith("."):
            continue
        exe = _java_exe(folder)
        if not exe:
            continue
        info = javaruntime.inspect_java(exe)
        if info is not None and info.major == int(major):
            return exe
    return ""


def _download(url: str, dest: str, sha256: str, size: int, progress, cancel) -> None:
    """分块并行下载（镜像都支持 Range）：8 条连接，比单流快 3~6 倍。

    不支持 Range / 拿不到总大小就退回单流。
    """
    import threading

    os.makedirs(os.path.dirname(dest), exist_ok=True)
    tmp = dest + ".part"
    total = int(size or 0)
    if total <= 0:
        try:
            with _open(url, timeout=20) as resp:
                total = int(resp.headers.get("Content-Length") or 0)
        except Exception:  # noqa: BLE001
            total = 0

    workers = 8 if total >= 8 * 1024 * 1024 else 1
    if workers > 1:
        try:
            _parallel(url, tmp, total, workers, progress, cancel)
        except JreError:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise
        except Exception:                       # 分段下载不成就退回单流
            try:
                os.remove(tmp)
            except OSError:
                pass
            workers = 1
    if workers == 1:
        _single(url, tmp, progress, cancel)

    h = hashlib.sha256()
    with open(tmp, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    if sha256 and h.hexdigest().lower() != sha256:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise JreError("下载的文件校验不通过（sha256 不一致）")
    os.replace(tmp, dest)


def _single(url: str, tmp: str, progress, cancel) -> None:
    got = 0
    t0 = time.time()
    with _open(url, timeout=20) as resp, open(tmp, "wb") as fh:
        total = int(resp.headers.get("Content-Length") or 0)
        while True:
            if cancel is not None and cancel.is_set():
                raise JreError("已取消")
            chunk = resp.read(262144)
            if not chunk:
                break
            fh.write(chunk)
            got += len(chunk)
            if progress:
                pct = int(got * 100 / total) if total else 0
                speed = got / max(1e-3, time.time() - t0) / 1048576
                progress(pct, f"{got / 1048576:.1f}/{total / 1048576:.1f} MB"
                               f" · {speed:.1f} MB/s")


def _parallel(url: str, tmp: str, total: int, workers: int, progress, cancel) -> None:
    import threading

    step = (total + workers - 1) // workers
    parts = [(i * step, min(total, (i + 1) * step) - 1) for i in range(workers)]
    parts = [p for p in parts if p[0] <= p[1]]
    lock = threading.Lock()
    fh = open(tmp, "wb")
    fh.truncate(total)
    state = {"got": 0}
    errors: list = []
    t0 = time.time()

    def report(force: bool = False) -> None:
        with lock:
            got = state["got"]
        if progress and (force or got % (1 << 20) < 262144):
            pct = int(got * 100 / total) if total else 0
            speed = got / max(1e-3, time.time() - t0) / 1048576
            progress(pct, f"{got / 1048576:.1f}/{total / 1048576:.1f} MB"
                           f" · {speed:.1f} MB/s")

    def one(start: int, end: int) -> None:
        pos = start
        tries = 0
        while pos <= end and tries < 3:
            if cancel is not None and cancel.is_set():
                errors.append(JreError("已取消"))
                return
            try:
                req = urllib.request.Request(
                    url, headers={"User-Agent": UA,
                                  "Range": f"bytes={pos}-{end}"})
                with urllib.request.urlopen(req, timeout=20) as resp:
                    while pos <= end:
                        chunk = resp.read(min(262144, end - pos + 1))
                        if not chunk:
                            break
                        with lock:
                            fh.seek(pos)
                            fh.write(chunk)
                            state["got"] += len(chunk)
                        pos += len(chunk)
                        report()
                tries = 0
            except Exception as e:  # noqa: BLE001
                tries += 1
                if tries >= 3:
                    errors.append(e)
                    return

    threads = [threading.Thread(target=one, args=p, daemon=True) for p in parts]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    report(True)
    fh.close()
    if errors:
        raise JreError(f"分段下载失败：{errors[0]}")


def _extract(zip_path: str, into: str) -> str:
    tmp = into + ".tmp"
    if os.path.isdir(tmp):
        shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(tmp)
    return tmp


def ensure(mc_dir: str, major: int, log=None, progress=None,
           cancel=None) -> str:
    """保证 <mc_dir>/runtime 里有一个大版本为 major 的 Java，返回 java.exe 路径。"""
    import threading

    log = log or (lambda *_a, **_k: None)
    cancel = cancel or threading.Event()
    major = int(major)
    have = installed(mc_dir, major)
    if have:
        return have

    info = latest(major, log)
    root = runtime_dir(mc_dir)
    os.makedirs(root, exist_ok=True)
    zip_path = os.path.join(root, ".dl", info["file"])
    if not (os.path.isfile(zip_path) and os.path.getsize(zip_path) == (info["size"] or -1)):
        last = None
        for base in MIRRORS:
            url = f"{base}/{major}/jre/x64/windows/{urllib.parse.quote(info['file'])}"
            try:
                log(f"[Java] 从镜像下载：{base}")
                _download(url, zip_path, info["sha256"], info["size"], progress, cancel)
                last = None
                break
            except JreError:
                raise
            except Exception as e:  # noqa: BLE001
                last = e
                log(f"[Java] 镜像失败（{base}）：{e}")
        if last is not None or not os.path.isfile(zip_path):
            log("[Java] 镜像都不行，回 GitHub 原链（可能很慢）")
            _download(info["url"], zip_path, info["sha256"], info["size"],
                      progress, cancel)

    folder = os.path.join(root, f"temurin-{major}")
    if os.path.isdir(folder):
        shutil.rmtree(folder, ignore_errors=True)
    tmp = _extract(zip_path, folder)
    exe = _java_exe(tmp)
    if not exe:
        shutil.rmtree(tmp, ignore_errors=True)
        raise JreError("解压后没找到 java.exe")
    src = os.path.dirname(os.path.dirname(exe))       # 压缩包里那层 jdk-21…-jre 目录
    if os.path.normcase(os.path.abspath(src)) == os.path.normcase(os.path.abspath(tmp)):
        src = tmp                                      # 压缩包没有顶层目录，整份搬
    shutil.move(src, folder)
    if os.path.isdir(tmp):
        shutil.rmtree(tmp, ignore_errors=True)
    exe = _java_exe(folder)
    from . import javaruntime

    got = javaruntime.inspect_java(exe) if exe else None
    if got is None or got.major != major:
        raise JreError(f"装好的 Java 版本不对（要 {major}，实际 {getattr(got, 'major', '?')}）")
    try:
        os.remove(zip_path)
    except OSError:
        pass
    log(f"[Java] 已装好 Java {major}：{exe}")
    return exe
