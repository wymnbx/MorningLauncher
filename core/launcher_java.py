"""Java 版启动：构建命令行、启动进程、转发日志。"""
from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import threading

from . import meta, paths

WINDOWS = os.name == "nt"
CREATE_NO_WINDOW = 0x08000000 if WINDOWS else 0

LAUNCHER_NAME = "MorningLauncher"
LAUNCHER_VERSION = "1.3.1"


class LaunchError(Exception):
    pass


class LaunchPlan:
    def __init__(self, cmd, cwd, java_path, version_id, missing=None, notes=None):
        self.cmd = cmd
        self.cwd = cwd
        self.java_path = java_path
        self.version_id = version_id
        self.missing = missing or []
        self.notes = notes or []

    def command_line(self) -> str:
        return subprocess.list2cmdline(self.cmd) if WINDOWS else " ".join(shlex.quote(c) for c in self.cmd)


def _split_legacy(template: str) -> list[str]:
    try:
        return shlex.split(template, posix=not WINDOWS)
    except ValueError:
        return template.split()


def prepare(mc_dir: str, version_id: str, account: dict, settings: dict,
            java_path: str, injector_jar: str | None = None,
            injector_api: str = "") -> LaunchPlan:
    """构建可执行的启动计划。account 为 accounts.resolve_account 的结果。"""
    seq = meta.inheritance_chain(mc_dir, version_id)
    merged = meta.merge_chain(seq)

    w = int(settings.get("window_width") or 1024)
    h = int(settings.get("window_height") or 640)
    features = {"has_custom_resolution": True, "is_demo_user": False}
    if settings.get("fullscreen"):
        features["has_custom_resolution"] = False

    cp = meta.build_classpath(mc_dir, merged, features)
    if cp.missing:
        raise LaunchError(
            f"缺少 {len(cp.missing)} 个游戏文件（客户端/依赖库），请先在启动页点“补全依赖”下载。\n"
            f"第一个缺失文件：{os.path.basename(cp.missing[0]['path'])}"
        )
    if not cp.client_jars:
        raise LaunchError(
            f"缺少客户端 jar（versions/{version_id}/{version_id}.jar），请先点“补全依赖”下载。")
    if not cp.entries:
        raise LaunchError("没有找到任何可用的游戏 jar，版本可能没有安装完整")

    natives_dir = os.path.join(paths.version_dir(mc_dir, version_id), "natives")
    paths.ensure_dir(natives_dir)
    if cp.native_zips:
        meta.extract_natives(cp.native_zips, natives_dir)

    sep = ";" if WINDOWS else ":"
    classpath = sep.join(cp.entries)

    index_id = (merged.get("assetIndex") or {}).get("id") or merged.get("assets") or ""
    log_file = meta.logging_config_path(mc_dir, merged)

    assets_root = paths.assets_dir(mc_dir)
    index_path = os.path.join(assets_root, "indexes", index_id + ".json") if index_id else ""
    if index_id and not os.path.isfile(index_path):
        raise LaunchError(
            f"缺少资源索引 indexes/{index_id}.json，请先点“补全依赖”下载资源文件。")
    notes: list[str] = []
    if index_path:
        try:
            with open(index_path, "r", encoding="utf-8") as f:
                probe = json.load(f)
            if probe.get("virtual"):
                assets_root = os.path.join(assets_root, "virtual", index_id)
                notes.append("该版本使用虚拟资源目录（1.7 及更早）")
        except (OSError, ValueError):
            pass

    # 实例隔离时，saves / mods / options.txt 都落在版本目录里
    run_dir = (settings.get("game_dir") or "").strip() or mc_dir
    if not os.path.isdir(run_dir):
        try:
            os.makedirs(run_dir, exist_ok=True)
        except OSError as e:
            raise LaunchError(f"无法创建实例目录：{run_dir}（{e}）") from e

    values = {
        "auth_player_name": account.get("name", "Player"),
        "version_name": version_id,
        "game_directory": run_dir,
        "assets_root": assets_root,
        "game_assets": assets_root if assets_root != paths.assets_dir(mc_dir)
        else os.path.join(paths.assets_dir(mc_dir), "virtual", index_id),
        "assets_index_name": index_id,
        "auth_uuid": account.get("uuid", ""),
        "auth_access_token": account.get("access_token", "0"),
        "auth_session": f"token:{account.get('access_token', '0')}:{account.get('uuid', '')}",
        "user_type": account.get("user_type", "legacy"),
        "version_type": merged.get("type", "release"),
        "natives_directory": natives_dir,
        "launcher_name": LAUNCHER_NAME,
        "launcher_version": LAUNCHER_VERSION,
        "classpath": classpath,
        "classpath_separator": sep,
        "library_directory": paths.libraries_dir(mc_dir),
        "resolution_width": str(w),
        "resolution_height": str(h),
        "user_properties": "{}",
        "auth_xuid": "",
        "clientid": "",
        "primary_jar": "",
        "path": log_file or "",
    }
    # primary_jar：部分老 Forge 需要
    for vid in merged.get("chain_ids") or []:
        jar = os.path.join(paths.version_dir(mc_dir, vid), vid + ".jar")
        if os.path.isfile(jar):
            values["primary_jar"] = jar
            break

    cmd: list[str] = [java_path]

    mem = int(settings.get("memory_mb") or 4096)
    # Xms 直接给到 Xmx：省掉进游戏时反复扩堆的抖动（PCL/HMCL 也是这么给的）
    startup_args = [f"-Xms{mem}M", f"-Xmx{mem}M", "-Dfile.encoding=UTF-8",
                    # 慢 DNS + TLS 下，游戏启动阶段那几个 HTTP 请求能白等好几秒，先限个超时
                    "-Djava.net.preferIPv4Stack=true",
                    "-Dsun.net.client.defaultConnectTimeout=2000",
                    "-Dsun.net.client.defaultReadTimeout=3000",
                    "-XX:+UseG1GC", "-XX:+ParallelRefProcEnabled", "-XX:MaxGCPauseMillis=100"]
    # 离线账号：authlib 6 起来一定会去拉 discovery → 用户属性 → Realms，
    # 三个请求串下来实测多等 2 秒左右，还会在日志里刷 401 / Realms 报错。
    # 把 discovery 指到本机空端口（连接立刻被拒），失败即返回，纯离线玩没有副作用。
    token = str(account.get("access_token") or "0")
    if token in ("", "0", "null", "None"):
        startup_args.append("-Dminecraft.api.discovery.host=http://127.0.0.1:1")
    cmd += startup_args

    if injector_jar and injector_api:
        cmd.append(f"-javaagent:{injector_jar}={injector_api.rstrip('/')}")

    jvm_args = meta.render_args(merged.get("jvm_args") or [], features, values)
    if log_file and os.path.isfile(log_file):
        argument = ((merged.get("logging") or {}).get("client") or {}).get("argument")
        if argument:
            cmd.append(meta._substitute(argument, values))
    else:
        notes.append("缺少日志配置（不影响启动）")

    cmd += jvm_args
    has_cp = any(a in ("-cp", "-classpath") for a in jvm_args)
    if not has_cp:
        cmd += ["-cp", classpath]

    main_class = merged.get("mainClass")
    if not main_class:
        raise LaunchError("版本配置缺少 mainClass，无法启动")

    game_args: list[str] = []
    if merged.get("game_args"):
        game_args += meta.render_args(merged["game_args"], features, values)
    elif merged.get("minecraftArguments"):
        for token in _split_legacy(merged["minecraftArguments"]):
            game_args.append(meta._substitute(token, values))
    if not settings.get("fullscreen"):
        if "--width" not in game_args and "--height" not in game_args:
            game_args += ["--width", str(w), "--height", str(h)]

    extra = (settings.get("extra_game_args") or "").strip()
    if extra:
        game_args += _split_legacy(extra)

    cmd += [main_class] + game_args

    extra_jvm = (settings.get("extra_jvm_args") or "").strip()
    if extra_jvm:
        # 追加到 java 之后、-cp 之前，便于覆盖内存等参数
        extra_tokens = _split_legacy(extra_jvm)
        cp_index = next((i for i, a in enumerate(cmd) if a in ("-cp", "-classpath")), len(cmd))
        cmd[cp_index:cp_index] = extra_tokens

    if not os.path.isfile(java_path):
        raise LaunchError(f"Java 路径不存在：{java_path}")

    return LaunchPlan(cmd, run_dir, java_path, version_id, cp.missing, notes)


class JavaGame:
    """子进程 + 日志流。"""

    def __init__(self, on_line=None, on_exit=None):
        self.on_line = on_line or (lambda *_: None)
        self.on_exit = on_exit or (lambda *_: None)
        self.proc: subprocess.Popen | None = None
        self._reader: threading.Thread | None = None

    def is_running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def start(self, plan: LaunchPlan) -> None:
        paths.ensure_dir(plan.cwd)
        env = os.environ.copy()
        env.setdefault("JAVA_TOOL_OPTIONS", "")
        popen_kwargs = dict(
            cwd=plan.cwd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=CREATE_NO_WINDOW,
        )
        if WINDOWS:
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            si.wShowWindow = 0
            popen_kwargs["startupinfo"] = si
        self.proc = subprocess.Popen(plan.cmd, **popen_kwargs)
        t = threading.Thread(target=self._pump, daemon=True)
        t.start()

    def _pump(self) -> None:
        proc = self.proc
        assert proc is not None
        try:
            for line in proc.stdout:  # type: ignore[union-attr]
                self.on_line(line.rstrip("\n"))
        except (ValueError, OSError):
            pass
        code = proc.wait()
        self.on_exit(code)

    def stop(self) -> None:
        if self.is_running():
            try:
                self.proc.terminate()
            except OSError:
                pass
