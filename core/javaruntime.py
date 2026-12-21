"""Java 运行时探测与选择。"""
from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass

WINDOWS = os.name == "nt"
_SAFE_FLAGS = 0
if WINDOWS:
    _SAFE_FLAGS = 0x08000000  # CREATE_NO_WINDOW


@dataclass
class JavaInfo:
    path: str
    major: int
    version: str
    vendor: str
    arch: str

    @property
    def label(self) -> str:
        bits = "64 位" if self.arch == "64" else "32 位"
        return f"Java {self.major}（{self.vendor} {self.version} · {bits}）"


def _run(program: str, *args) -> str:
    try:
        proc = subprocess.Popen(
            [program, *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            creationflags=_SAFE_FLAGS,
            encoding="utf-8",
            errors="replace",
        )
        out, _ = proc.communicate(timeout=8)
        return out or ""
    except (OSError, subprocess.SubprocessError):
        return ""


def parse_java_version(output: str) -> tuple[int, str, str]:
    """从 java -version 输出里解析 (major, version, vendor)。"""
    version = ""
    m = re.search(r'version\s+"([^"]+)"', output)
    if m:
        version = m.group(1)
    elif re.search(r'openjdk\s+(\d[\w.+-]*)', output):
        version = re.search(r'openjdk\s+(\d[\w.+-]*)', output).group(1)
    major = 0
    if version:
        parts = version.split(".")
        if parts[0] == "1" and len(parts) > 1 and parts[1].isdigit():
            major = int(parts[1])
        elif parts[0].isdigit():
            major = int(parts[0])
    vendor = ""
    for key, name in (
        ("Temurin", "Adoptium"), ("AdoptOpenJDK", "AdoptOpenJDK"), ("Eclipse", "Adoptium"),
        ("Oracle", "Oracle"), ("Microsoft", "Microsoft"), ("Zulu", "Azul"),
        ("Corretto", "Amazon"), ("GraalVM", "GraalVM"), ("OpenJDK", "OpenJDK"),
        ("BellSoft", "BellSoft"), ("Tencent", "Tencent"), ("Alibaba", "Alibaba"),
    ):
        if key in output:
            vendor = name
            break
    if not vendor:
        vendor = "JDK" if "64-Bit" in output or "64 位" in output else "Java"
    return major, version, vendor


def inspect_java(path: str) -> JavaInfo | None:
    if not path or not os.path.isfile(path):
        return None
    out = _run(path, "-XshowSettings:properties", "-version")
    if not out:
        out = _run(path, "-version")
    if "version" not in out and "openjdk" not in out.lower():
        return None
    major, version, vendor = parse_java_version(out)
    arch = "64"
    m = re.search(r"os\.arch = (\S+)", out)
    if m:
        val = m.group(1).lower()
        if val in ("x86", "i386", "i486", "i586", "x86_32", "arm32") or val.endswith("_32"):
            arch = "32"
    elif "32-Bit" in out and "64-Bit" not in out:
        arch = "32"
    return JavaInfo(path=path, major=major or 0, version=version or "?", vendor=vendor, arch=arch)


def _java_exe_name() -> str:
    return "java.exe" if WINDOWS else "java"


def candidate_paths(mc_dir: str = "") -> list[str]:
    """列出常见的 java 可执行文件路径。"""
    exe = _java_exe_name()
    found: list[str] = []

    def add(p: str | None):
        if p and os.path.isfile(p) and p not in found:
            found.append(p)

    home = os.path.expanduser("~")
    local = os.environ.get("LOCALAPPDATA", "")
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    java_home = os.environ.get("JAVA_HOME", "")
    if java_home:
        add(os.path.join(java_home, "bin", exe))

    which = shutil.which("java")
    if which:
        add(which)

    roots = []
    if WINDOWS:
        roots += [
            os.path.join(pf, "Java"), os.path.join(pf86, "Java"),
            os.path.join(pf, "Eclipse Adoptium"), os.path.join(pf, "Eclipse Foundation"),
            os.path.join(pf, "Microsoft"), os.path.join(pf, "Zulu"),
            os.path.join(pf, "BellSoft"), os.path.join(pf, "Amazon Corretto"),
            os.path.join(pf, "Semeru"), os.path.join(pf, "GraalVM"),
            os.path.join(local, "Programs", "Eclipse Adoptium"),
            os.path.join(local, "Programs", "Microsoft"),
            os.path.join(home, ".jdks"), os.path.join(home, "jdks"),
            os.path.join(pf, "JetBrains"),
        ]
    else:
        roots += ["/usr/lib/jvm", "/opt/java", "/opt/jdk", os.path.join(home, ".jdks")]

    for root in roots:
        if not os.path.isdir(root):
            continue
        for entry in glob.glob(os.path.join(root, "*")):
            if os.path.isdir(entry):
                add(os.path.join(entry, "bin", exe))
                add(os.path.join(entry, "Contents", "Home", "bin", exe))  # macOS 风格
    # 官方启动器自带的运行时
    if mc_dir:
        for entry in glob.glob(os.path.join(mc_dir, "runtime", "*", "*", "*", "bin", exe)):
            add(entry)
        for entry in glob.glob(os.path.join(mc_dir, "runtime", "*", "*", "bin", exe)):
            add(entry)
    return found


def scan(mc_dir: str = "", extra: list[str] | None = None) -> list[JavaInfo]:
    """扫描并校验所有可用 Java，按 major 升序返回。"""
    result: list[JavaInfo] = []
    seen: set[str] = set()
    for p in candidate_paths(mc_dir) + [e for e in (extra or []) if e]:
        key = os.path.normcase(os.path.realpath(p))
        if key in seen or not os.path.isfile(p):
            continue
        seen.add(key)
        info = inspect_java(p)
        if info:
            result.append(info)
    result.sort(key=lambda j: (j.major, j.path))
    return result


def pick(javas: list[JavaInfo], required: int) -> JavaInfo | None:
    """挑选 >= required 且最接近 required 的版本；没有满足条件的返回 None。"""
    if not javas:
        return None
    ok = [j for j in javas if j.major >= required]
    if ok:
        return min(ok, key=lambda j: j.major)
    return None
