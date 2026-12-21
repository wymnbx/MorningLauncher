"""DLL 模组（preload）的回归：目录、状态落盘、真注入。

运行：python tests/test_dllmods.py
不真的开游戏；注入环节拿 notepad.exe 当靶子验管道，失败只记为跳过。
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from core import dllmods  # noqa: E402

PASS = 0
FAIL = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  OK   {name} {detail}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {detail}")


def fake_dll(folder: str, name: str) -> str:
    path = os.path.join(folder, name)
    with open(path, "wb") as f:
        f.write(b"MZ" + b"\0" * 64)
    return path


def main() -> int:
    inst = tempfile.mkdtemp(prefix="ml-dllmods-")
    try:
        print("== 目录")
        folder = dllmods.mods_dir(inst)
        check("模组目录是实例\\preload", folder == os.path.join(inst, "preload"), folder)

        print("== 添加 / 列表 / 开关 / 删除")
        src_dir = tempfile.mkdtemp(prefix="ml-src-")
        src = fake_dll(src_dir, "示例模组.dll")
        ok, msg = dllmods.add_mod(inst, src)
        check("能添加 DLL", ok and msg == "示例模组.dll", msg)
        check("文件落到 preload", os.path.isfile(os.path.join(folder, "示例模组.dll")))
        mods = dllmods.list_mods(inst)
        check("列表里有一个", len(mods) == 1, str([m["name"] for m in mods]))
        check("默认启用", mods and mods[0]["enabled"] is True)
        check("注入列表非空", dllmods.enabled_dlls(inst) == [os.path.join(folder, "示例模组.dll")],
              str(dllmods.enabled_dlls(inst)))

        dllmods.set_enabled(inst, "示例模组.dll", False)
        check("关掉后不注入", dllmods.enabled_dlls(inst) == [])
        check("状态落盘", os.path.isfile(dllmods.state_path(inst)))
        dllmods.set_enabled(inst, "示例模组.dll", True)
        check("再打开又生效", len(dllmods.enabled_dlls(inst)) == 1)

        ok, _ = dllmods.remove_mod(inst, "示例模组.dll")
        check("能删除", ok and dllmods.list_mods(inst) == [])

        print("== 注入")
        target = r"C:\Windows\System32\version.dll"
        check("进程枚举可用", isinstance(dllmods.game_pids("explorer.exe"), set))
        if os.name == "nt" and os.path.isfile(target) and dllmods.is_64bit():
            proc = subprocess.Popen(["notepad.exe"])
            try:
                time.sleep(2.0)
                check("目标进程是 64 位", dllmods.process_is_64(proc.pid))
                ok, detail = dllmods.inject(proc.pid, target)
                check("远程 LoadLibrary 成功", ok, detail)
            finally:
                proc.kill()
        else:
            print("  SKIP 注入（环境不支持）")

        print("== 挂起启动 + 预加载 + 恢复")
        if os.name == "nt" and os.path.isfile(target) and dllmods.is_64bit():
            note = os.path.join(inst, "note.dll")
            shutil.copy2(target, note)
            ok, msg = dllmods.launch_preload("C:\\Windows\\System32\\notepad.exe", os.path.dirname(note),
                                             [note])
            check("挂起-注入-恢复 成功", ok, msg)
            time.sleep(1.0)
            alive = bool(dllmods.game_pids("notepad.exe"))
            check("恢复后进程还活着", alive)
            for pid in dllmods.game_pids("notepad.exe"):
                try:
                    subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
                except OSError:
                    pass
        else:
            print("  SKIP 预加载")
    finally:
        shutil.rmtree(inst, ignore_errors=True)

    print(f"\n{PASS}/{PASS + FAIL} 项通过")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
