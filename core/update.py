"""从 GitHub Releases 检查启动器更新并下载新版 exe。

- 版本号只在这里定义：`APP_VERSION`（界面、关于页、更新比较都用它）
- 检查：GET /repos/<repo>/releases/latest，直连失败时走 gh-proxy 镜像，
  再不行就用 releases/latest 的 302 跳转拿 tag（只有版本号，没有发布说明）
- 安装：下载 zip / exe 附件 → 解出 MorningLauncher.exe → 写一个等待进程退出的
  bat，自替换并重启（只有打包成 exe 运行时才自动替换；源码运行只下载到本地）
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
import zipfile

APP_VERSION = "1.0.0"
REPO = "wymnbx/MorningLauncher"
REPO_URL = f"https://github.com/{REPO}"
UA = f"MorningLauncher/{APP_VERSION} (update-check)"
PROXY = "https://gh-proxy.com/"


def parse_ver(s: str) -> tuple[int, ...] | None:
    """'v1.0.0' / '1.0.0-beta' → (1, 0, 0)；解析不出返回 None。"""
    if not s:
        return None
    m = re.search(r"(\d+(?:\.\d+)*)", str(s).strip().lstrip("vV"))
    if not m:
        return None
    return tuple(int(x) for x in m.group(1).split("."))


def is_newer(latest: str, current: str = APP_VERSION) -> bool:
    a, b = parse_ver(latest), parse_ver(current)
    if a is None or b is None:
        return False
    n = max(len(a), len(b))
    a = a + (0,) * (n - len(a))
    b = b + (0,) * (n - len(b))
    return a > b


def _get(url: str, timeout: float = 8.0) -> bytes:
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "application/vnd.github+json, application/json;q=0.9, */*;q=0.5",
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _api_urls() -> list[str]:
    api = f"https://api.github.com/repos/{REPO}/releases/latest"
    return [api, PROXY + api]


def _from_api(data: dict) -> dict:
    tag = str(data.get("tag_name") or "").strip()
    ver = ".".join(str(x) for x in (parse_ver(tag) or ())) or tag.lstrip("vV")
    assets = []
    for a in data.get("assets") or []:
        name = str(a.get("name") or "")
        url = str(a.get("browser_download_url") or "")
        if name and url:
            assets.append({"name": name, "url": url,
                           "size": int(a.get("size") or 0)})
    return {
        "ok": True,
        "tag": tag or ("v" + ver if ver else ""),
        "version": ver,
        "name": str(data.get("name") or tag or ""),
        "url": str(data.get("html_url") or f"{REPO_URL}/releases"),
        "notes": str(data.get("body") or ""),
        "published": str(data.get("published_at") or ""),
        "assets": assets,
        "newer": is_newer(ver),
    }


def _from_redirect(timeout: float = 8.0) -> dict | None:
    """API 不通时的兜底：/releases/latest 会 302 到 /releases/tag/<tag>。"""
    for base in (f"{REPO_URL}/releases/latest",
                 f"{PROXY}{REPO_URL}/releases/latest"):
        try:
            req = urllib.request.Request(base, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                final = resp.geturl() or ""
            m = re.search(r"/releases/tag/([^/?#]+)", final)
            if not m:
                continue
            tag = urllib.parse.unquote(m.group(1))
            ver = ".".join(str(x) for x in (parse_ver(tag) or ())) or tag.lstrip("vV")
            return {
                "ok": True, "tag": tag, "version": ver, "name": tag,
                "url": f"{REPO_URL}/releases/tag/{tag}", "notes": "",
                "published": "", "assets": [], "newer": is_newer(ver),
                "light": True,
            }
        except (urllib.error.URLError, OSError, ValueError):
            continue
    return None


def check(timeout: float = 8.0) -> dict:
    """查询最新 Release。总是返回 dict：ok=False 时带 err。"""
    err = ""
    for url in _api_urls():
        try:
            raw = _get(url, timeout)
            data = json.loads(raw.decode("utf-8", "replace"))
            if isinstance(data, dict) and data.get("tag_name"):
                return _from_api(data)
            err = "返回内容不是 Release 信息"
        except urllib.error.HTTPError as e:
            if e.code == 404:
                # 仓库还没发过任何 Release：当成「已是最新」，别当成检查失败
                return {
                    "ok": True, "tag": "", "version": APP_VERSION, "name": "",
                    "url": f"{REPO_URL}/releases", "notes": "", "published": "",
                    "assets": [], "newer": False, "empty": True,
                }
            err = f"HTTP {e.code}"
        except (urllib.error.URLError, OSError, ValueError) as e:
            err = str(e)
    red = _from_redirect(timeout)
    if red is not None:
        return red
    return {"ok": False, "err": err or "连接 GitHub 失败"}


def pick_asset(info: dict) -> dict | None:
    """从附件里挑启动器 exe（优先 MorningLauncher-exe.zip，其次任意含 exe/zip 的）。"""
    assets = info.get("assets") or []
    if not assets:
        return None

    def score(a: dict) -> tuple:
        n = a["name"].lower()
        return (not n.endswith(".zip"), "exe" not in n and "launcher" not in n,
                -int(a.get("size") or 0))
    cand = [a for a in assets if a["name"].lower().endswith((".zip", ".exe"))]
    if not cand:
        return None
    cand.sort(key=score)
    return cand[0]


def download_asset(url: str, dest: str, progress=None, timeout: float = 30.0) -> str:
    """下载附件（直连失败自动走 gh-proxy）。返回最终使用的 url。"""
    urls = [url]
    if not url.startswith(PROXY):
        urls.append(PROXY + url)
    last: Exception | None = None
    os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
    tmp = dest + ".part"
    for u in urls:
        try:
            req = urllib.request.Request(u, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                total = int(resp.headers.get("Content-Length") or 0)
                got = 0
                with open(tmp, "wb") as f:
                    while True:
                        chunk = resp.read(1 << 16)
                        if not chunk:
                            break
                        f.write(chunk)
                        got += len(chunk)
                        if progress:
                            progress(got, total)
            os.replace(tmp, dest)
            return u
        except (urllib.error.URLError, OSError) as e:
            last = e
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass
    raise RuntimeError(f"下载更新包失败：{last}")


def extract_exe(downloaded: str, out_dir: str) -> str:
    """zip 里找 MorningLauncher.exe 解出来；下载的就是 exe 则直接返回。"""
    if downloaded.lower().endswith(".exe"):
        return downloaded
    os.makedirs(out_dir, exist_ok=True)
    with zipfile.ZipFile(downloaded) as z:
        names = [n for n in z.namelist() if n.lower().endswith(".exe")]
        if not names:
            raise RuntimeError("更新包里没有 exe")
        # 优先名字就叫 MorningLauncher.exe 的
        names.sort(key=lambda n: (os.path.basename(n).lower() != "morninglauncher.exe",
                                  len(n)))
        target = os.path.join(out_dir, "MorningLauncher.exe")
        with z.open(names[0]) as src, open(target, "wb") as dst:
            shutil.copyfileobj(src, dst)
    return target


def running_exe() -> str | None:
    """打包运行（PyInstaller）时返回当前 exe 的路径，源码运行返回 None。"""
    import sys
    if getattr(sys, "frozen", False):
        p = os.path.abspath(sys.executable)
        if os.path.basename(p).lower() == "morninglauncher.exe":
            return p
    return None


def apply_update(new_exe: str, target_exe: str | None = None, pid: int | None = None) -> tuple[bool, str]:
    """把新 exe 放到目标旁边，写自替换 bat。返回 (ok, bat路径或错误信息)。

    调方拿到 ok 后应立刻退出启动器；bat 会等这个进程结束、覆盖 exe、重新打开。
    """
    target = os.path.abspath(target_exe or running_exe() or "")
    if not target or not os.path.exists(target):
        return False, "不是 exe 运行，无法自动替换（可手动把下载的文件改名替换）"
    src = os.path.abspath(new_exe)
    if not os.path.exists(src):
        return False, "更新文件不存在"
    folder = os.path.dirname(target)
    staged = os.path.join(folder, "_update_new.exe")
    bat = os.path.join(folder, "_update.bat")
    try:
        if os.path.normcase(src) != os.path.normcase(staged):
            shutil.copy2(src, staged)
    except OSError as e:
        return False, f"无法写入启动器目录：{e}"
    my_pid = int(pid or os.getpid())
    # 等旧进程退出（最多 60 秒）→ 反复尝试覆盖 exe（最多 10 次）→ 重开 → 删掉自己
    content = (
        "@echo off\r\n"
        "chcp 65001 >nul\r\n"
        "set /a N=0\r\n"
        ":wait\r\n"
        f'tasklist /FI "PID eq {my_pid}" 2>nul | find "{my_pid}" >nul\r\n'
        "if errorlevel 1 goto do_it\r\n"
        "set /a N+=1\r\n"
        "if %N% GEQ 60 goto do_it\r\n"
        "ping -n 2 127.0.0.1 >nul\r\n"
        "goto wait\r\n"
        ":do_it\r\n"
        "set /a T=0\r\n"
        ":mv\r\n"
        f'move /Y "{staged}" "{target}" >nul 2>nul\r\n'
        "if not errorlevel 1 goto start_it\r\n"
        "set /a T+=1\r\n"
        "if %T% GEQ 10 goto start_it\r\n"
        "ping -n 2 127.0.0.1 >nul\r\n"
        "goto mv\r\n"
        ":start_it\r\n"
        f'start "" "{target}"\r\n'
        'del "%~f0"\r\n'
    )
    try:
        with open(bat, "w", encoding="utf-8", newline="") as f:
            f.write(content)
    except OSError as e:
        return False, f"无法写入更新脚本：{e}"
    return True, bat


def launch_bat(bat: str) -> None:
    """脱离当前进程启动替换脚本（不弹黑窗）。"""
    flags = 0
    if os.name == "nt":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    subprocess.Popen(["cmd", "/c", bat], creationflags=flags, close_fds=True)