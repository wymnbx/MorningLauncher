"""一键把 Qt 版启动器（uiqt/app.py）打包成 exe。

产物就落在本目录（和 启动器.bat、打包exe.bat 同一个文件夹）：
    MorningLauncher.exe      ← 每次打包直接覆盖，不再进 dist/
    MorningLauncher-exe.zip  ← 分发用（exe + assets + README）

用法：双击 打包exe.bat，或在 cmd 里 python 打包exe.py
全程日志：build.log
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import zipfile

BASE = os.path.dirname(os.path.abspath(__file__))
ENTRY = os.path.join("uiqt", "app.py")            # Qt 版入口
EXE_NAME = "MorningLauncher.exe"
EXE = os.path.join(BASE, EXE_NAME)
LOG = os.path.join(BASE, "build.log")
ICON = os.path.join("assets", "icon.ico")
LAST: list[str] = []


class BuildError(RuntimeError):
    """打包失败。"""


def say(msg: str) -> None:
    try:
        print(msg, flush=True)
    except UnicodeEncodeError:
        print(msg.encode("gbk", "replace").decode("gbk"), flush=True)


def _decode(raw: bytes) -> str:
    for enc in (getattr(sys.stdout, "encoding", None), "utf-8",
                "mbcs" if os.name == "nt" else "utf-8"):
        if not enc:
            continue
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", "replace")


def _log(text: str) -> None:
    try:
        with open(LOG, "a", encoding="utf-8", errors="replace") as f:
            f.write(text)
    except OSError:
        pass


def run(cmd: list[str], quiet: bool = False) -> int:
    if not quiet:
        say("  > " + " ".join(cmd))
    try:
        p = subprocess.Popen(cmd, cwd=BASE, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, bufsize=0)
    except FileNotFoundError:
        _log("找不到命令：" + cmd[0] + "\n")
        LAST.append("找不到命令：" + cmd[0])
        return 127
    with open(LOG, "a", encoding="utf-8", errors="replace") as lf:
        lf.write("\n> " + " ".join(cmd) + "\n")
        lf.flush()
        while True:
            raw = p.stdout.readline()
            if not raw:
                break
            line = _decode(raw)
            lf.write(line)
            lf.flush()
            if not quiet:
                sys.stdout.write(line)
                sys.stdout.flush()
            if line.strip():
                LAST.append(line.rstrip())
                del LAST[:-40]
        code = p.wait()
        lf.write(f"\n[退出码 {code}]\n")
    return code


def fail(msg: str) -> int:
    say("\n" + "=" * 46)
    say("[失败] " + msg)
    if LAST:
        say("\n[最近输出]")
        for line in LAST[-8:]:
            say("  " + line)
    say(f"\n[日志] {LOG}")
    say("=" * 46)
    _log("\n[FAIL] " + msg + "\n")
    if sys.gettrace() is not None:
        raise BuildError(msg + ("\n" + "\n".join(LAST[-6:]) if LAST else ""))
    return 1


def probe(expr: str, timeout: float = 30.0, wait: float = 3.0) -> tuple[bool, str]:
    """在子进程里执行 expr，用标记文件确认真的跑成功（只看退出码会误判）。"""
    fd, marker = tempfile.mkstemp(prefix="ml_probe_", suffix=".txt", dir=BASE)
    os.close(fd)
    try:
        os.unlink(marker)
    except OSError:
        pass
    code = ("import pathlib\n" + expr
            + f"\npathlib.Path({marker!r}).write_text('OK', encoding='utf-8')\n")
    out = ""
    try:
        p = subprocess.run([sys.executable, "-c", code], cwd=BASE,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           timeout=timeout)
        out = _decode(p.stdout)
    except subprocess.TimeoutExpired as e:
        out = _decode(e.stdout or b"") + f"\n[探测超时 {timeout:.0f}s]"
    except OSError as e:
        out = f"[无法启动 Python] {e}"
    ok = os.path.exists(marker)
    deadline = time.time() + max(wait, 0)
    while not ok and time.time() < deadline:
        time.sleep(0.1)
        ok = os.path.exists(marker)
    try:
        os.unlink(marker)
    except OSError:
        pass
    _log(f"\n[探测] {expr.splitlines()[0]}\n{out}" + ("[标记] OK\n" if ok else "[标记] 未生成\n"))
    return ok, out


def pip_install(pkg: str) -> bool:
    if run([sys.executable, "-m", "pip", "install", "--upgrade", pkg]) == 0:
        return True
    say("      官方源失败，换清华镜像重试 ...")
    return run([sys.executable, "-m", "pip", "install", "--upgrade", pkg,
                "-i", "https://pypi.tuna.tsinghua.edu.cn/simple"]) == 0


def exe_locked() -> str:
    """根目录的 exe 能不能覆盖：能覆盖返回空串。"""
    if os.path.isfile(EXE):
        try:
            os.remove(EXE)
        except OSError as e:
            return (f"{EXE_NAME} 删不掉（{getattr(e, 'strerror', e) or e}）。"
                    "先关掉正在运行的启动器；杀软也可能锁住它。")
    if os.name == "nt":
        try:
            out = subprocess.run(
                ["tasklist", "/FI", f"IMAGENAME eq {EXE_NAME}"],
                capture_output=True, text=True, timeout=10,
                encoding="mbcs", errors="replace").stdout
            if EXE_NAME in out:
                return f"检测到 {EXE_NAME} 还在运行，先退出它再打包。"
        except (OSError, subprocess.SubprocessError):
            pass
    return ""


def main() -> int:
    os.chdir(BASE)
    global LAST
    LAST = []
    try:
        open(LOG, "w", encoding="utf-8").close()
    except OSError:
        pass
    say("=" * 46)
    say("  ML · Qt 版打包（产物就在本目录）")
    say("=" * 46)
    say(f"Python {sys.version.split()[0]}  ({sys.executable})")
    say(f"入口：{ENTRY}    →    {EXE_NAME}")
    say(f"日志：{LOG}")

    if not os.path.isfile(os.path.join(BASE, ENTRY)):
        return fail(f"找不到 Qt 入口 {ENTRY}")

    say("\n[0/5] 检查 pip ...")
    ok, out = probe("import pip; print('pip', pip.__version__)", timeout=20)
    if not ok:
        run([sys.executable, "-m", "ensurepip", "--upgrade", "--default-pip"])
        ok, out = probe("import pip; print('pip', pip.__version__)", timeout=120, wait=60)
    if not ok:
        return fail("pip 不可用，先修 pip 再打包。")
    say("      就绪：" + (out.strip().splitlines()[-1] if out.strip() else "pip"))

    say("\n[1/5] 自检源码 ...")
    ok, out = probe("import PySide6, core, core.wym, uiqt.app, uiqt.wym_page; "
                    "print('PySide6', PySide6.__version__, '指令', len(core.wym.cmds('be')))", timeout=90)
    if not ok:
        if out.strip():
            say(out.rstrip())
        return fail("源码/PySide6 导入失败（真正的报错在上面）。"
                    f"先用 \"{sys.executable}\" uiqt\\app.py 确认能开窗。")
    say("      就绪：" + (out.strip().splitlines()[-1] if out.strip() else ""))

    say("\n[2/5] 检查 PyInstaller ...")
    expr = "import PyInstaller; print('PyInstaller', PyInstaller.__version__)"
    ok, out = probe(expr)
    if not ok:
        say("      没装或导入失败，开始安装 ...")
        pip_install("pyinstaller")
        ok, out = probe(expr, timeout=120, wait=60)
    if not ok:
        return fail("PyInstaller 安装/导入失败。")
    say("      就绪：" + (out.strip().splitlines()[-1] if out.strip() else "PyInstaller"))

    say("\n[3/5] 检查 Pillow（可选）...")
    ok, out = probe("import PIL; print('Pillow', PIL.__version__)")
    if not ok:
        pip_install("pillow")
        ok, out = probe("import PIL; print('Pillow', PIL.__version__)", timeout=120, wait=60)
    say("      " + (("就绪：" + out.strip().splitlines()[-1]) if ok
                   else "未安装（不影响打包）"))

    say("\n[4/5] 开始打包（Qt 版，单文件，直接覆盖根目录 exe）...")
    lock = exe_locked()
    if lock:
        return fail(lock)
    build = os.path.join(BASE, "build")
    if os.path.isdir(build):
        shutil.rmtree(build, ignore_errors=True)

    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
           "--onefile", "--windowed", "--name", "MorningLauncher",
           "--distpath", BASE, "--workpath", build, "--specpath", build,
           "--collect-submodules", "core"]
    if os.path.isfile(os.path.join(BASE, ICON)):
        cmd += ["--icon", os.path.join(BASE, ICON)]
    else:
        say("      [提示] 没有 assets/icon.ico，不带图标打包")
    # 绝对路径：spec 放在 build/ 里，相对路径会被它按自己的目录去解析
    # core/wym_data.json 是额外功能（指令生成器）的数据表，必须一起打进去
    cmd += ["--add-data", os.path.join(BASE, "assets") + os.pathsep + "assets",
            "--add-data", os.path.join(BASE, "core", "wym_data.json") + os.pathsep + "core",
            ENTRY]
    t0 = time.time()
    run(cmd)

    if not os.path.isfile(EXE):
        return fail("PyInstaller 没生成 exe，真正的报错在日志最后。")
    size = os.path.getsize(EXE) / 1024 / 1024
    say(f"\n[完成] {EXE_NAME}  ({size:.1f} MB, {time.time() - t0:.0f}s)")
    say(f"       {EXE}")

    zpath = os.path.join(BASE, "MorningLauncher-exe.zip")
    try:
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(EXE, EXE_NAME)
            adir = os.path.join(BASE, "assets")
            if os.path.isdir(adir):
                for name in os.listdir(adir):
                    p = os.path.join(adir, name)
                    if os.path.isfile(p):
                        z.write(p, "assets/" + name)
            readme = os.path.join(BASE, "README.md")
            if os.path.isfile(readme):
                z.write(readme, "README.md")
        say(f"[附加] 已生成 {os.path.basename(zpath)}")
    except OSError as e:  # noqa: BLE001
        say(f"[提示] zip 生成失败（不影响 exe）：{e}")

    say("       首次运行可能被 SmartScreen 拦：更多信息 → 仍要运行。")
    return 0


if __name__ == "__main__":
    try:
        _code = main()
    except BuildError:
        raise
    except SystemExit:
        raise
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        _code = 1
    sys.exit(_code)
