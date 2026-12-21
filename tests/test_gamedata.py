"""内容管理测试：扫描、启用禁用、导入去重、压缩包安全、回收站。

运行：python tests/test_gamedata.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import gamedata  # noqa: E402

OK = "\033[92mOK\033[0m"
FAIL = "\033[91mFAIL\033[0m"
results: list[tuple[bool, str]] = []


def check(cond: bool, label: str) -> None:
    results.append((bool(cond), label))


def touch(path: str, data: str = "") -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(data)
    return path


def make_zip(path: str, entries: dict, symlink: str = "") -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
        if symlink:
            info = zipfile.ZipInfo(symlink)
            info.external_attr = (0o120777 << 16)
            zf.writestr(info, "/etc/passwd")
    return path


def main() -> None:
    tmp = tempfile.mkdtemp(prefix="ml_data_")
    try:
        # ---------- 扫描
        mods = os.path.join(tmp, "mods")
        touch(os.path.join(mods, "sodium.jar"), "x" * 10)
        touch(os.path.join(mods, "old.jar.disabled"), "y" * 20)
        touch(os.path.join(mods, "readme.txt"), "not a mod")
        touch(os.path.join(mods, ".hidden.jar"), "")
        os.makedirs(os.path.join(mods, "folder.jar"), exist_ok=True)

        items = gamedata.scan(mods, "java", "mods")
        check(len(items) == 2, f"只列出 jar（实际 {len(items)}）")
        names = [i["name"] for i in items]
        check("sodium.jar" in names, "正常模组被列出")
        check("old.jar" in names, "禁用模组显示原名（去掉 .disabled）")
        disabled = next(i for i in items if i["name"] == "old.jar")
        check(disabled["enabled"] is False, "禁用状态识别正确")
        check(items[0]["enabled"] is True, "启用的排在前面")

        # ---------- 启用 / 禁用
        enabled = gamedata.set_enabled(disabled, True)
        check(enabled["path"].endswith("old.jar") and os.path.isfile(enabled["path"]),
              "启用后去掉 .disabled")
        back = gamedata.set_enabled(enabled, False)
        check(back["path"].endswith(".disabled"), "禁用后加回 .disabled")
        # 同名冲突：再造一个 old.jar，再禁用会撞名
        touch(os.path.join(mods, "old.jar"), "dup")
        clash = False
        try:
            gamedata.set_enabled(next(i for i in gamedata.scan(mods, "java", "mods")
                                      if i["name"] == "old.jar" and i["enabled"]), False)
        except gamedata.ContentError:
            clash = True
        check(clash, "启用/禁用遇到同名文件时明确报错，不覆盖")

        # ---------- 文件名校验
        for bad in ("", "..", "a/b", "a:b", "con", "x."):
            ok, _ = gamedata.valid_filename(bad)
            check(not ok, f"拒绝非法名 {bad!r}")
        for good in ("我的整合包", "1.20.1-Fabric", "a b"):
            ok, _ = gamedata.valid_filename(good)
            check(ok, f"接受合法名 {good!r}")

        # ---------- 不覆盖改名
        p = touch(os.path.join(tmp, "dup", "a.jar"))
        touch(os.path.join(tmp, "dup", "a (2).jar"))
        u = gamedata.unique_path(os.path.join(tmp, "dup"), "a.jar")
        check(os.path.basename(u) == "a (3).jar", "重名自动递增到 (3)")

        # ---------- 压缩包安全
        evil = make_zip(os.path.join(tmp, "evil.zip"), {"../evil.txt": "bad"})
        blocked = False
        try:
            gamedata.safe_extract(evil, os.path.join(tmp, "ex1"))
        except gamedata.ContentError:
            blocked = True
        check(blocked, "拒绝 ../ 路径穿越")
        check(not os.path.exists(os.path.join(tmp, "evil.txt")), "穿越文件没有落盘")

        abs_zip = make_zip(os.path.join(tmp, "abs.zip"), {"/abs.txt": "bad"})
        blocked = False
        try:
            gamedata.safe_extract(abs_zip, os.path.join(tmp, "ex2"))
        except gamedata.ContentError:
            blocked = True
        check(blocked, "拒绝绝对路径")

        link_zip = make_zip(os.path.join(tmp, "link.zip"), {"a.txt": "ok"}, symlink="link")
        blocked = False
        try:
            gamedata.safe_extract(link_zip, os.path.join(tmp, "ex3"))
        except gamedata.ContentError:
            blocked = True
        check(blocked, "拒绝符号链接")

        good_zip = make_zip(os.path.join(tmp, "good.zip"), {"pack/a.txt": "ok", "pack/b.txt": "ok"})
        n = gamedata.safe_extract(good_zip, os.path.join(tmp, "ex4"))
        check(n == 2 and os.path.isfile(os.path.join(tmp, "ex4", "pack", "a.txt")), "正常压缩包可解")

        # ---------- 导入
        src = touch(os.path.join(tmp, "import_src", "sodium.jar"), "jar")
        r1 = gamedata.import_items([src], mods, "java", "mods")
        check(r1[0]["ok"] and os.path.isfile(os.path.join(mods, "sodium (2).jar")),
              "导入重名文件自动改名，不覆盖原文件")
        r2 = gamedata.import_items([p], mods, "java", "mods")
        check(r2[0]["ok"], "导入普通 jar 成功")

        txt = touch(os.path.join(tmp, "import_src", "note.txt"), "x")
        r3 = gamedata.import_items([txt], mods, "java", "mods")
        check(not r3[0]["ok"], "类型不符的文件被拒绝")

        # mcpack：解压成文件夹
        pack = make_zip(os.path.join(tmp, "import_src", "CoolPack.mcpack"),
                        {"manifest.json": json.dumps({"modules": [{"type": "resources"}]}),
                         "pack_icon.png": "png"})
        rp = gamedata.dir_for(os.path.join(tmp, "comj"), "bedrock", "resource_packs")
        r4 = gamedata.import_items([pack], rp, "bedrock", "resource_packs")
        check(r4[0]["ok"] and os.path.isfile(os.path.join(rp, "CoolPack", "manifest.json")),
              ".mcpack 解压成文件夹")

        # mcaddon：行为包 + 资源包分别落位
        addon = os.path.join(tmp, "import_src", "Addon.mcaddon")
        with zipfile.ZipFile(addon, "w") as zf:
            zf.writestr("BP/manifest.json", json.dumps({"modules": [{"type": "data"}]}))
            zf.writestr("BP/a.json", "{}")
            zf.writestr("RP/manifest.json", json.dumps({"modules": [{"type": "resources"}]}))
            zf.writestr("RP/b.json", "{}")
        r5 = gamedata.import_items([addon], rp, "bedrock", "resource_packs",
                                   comj=os.path.join(tmp, "comj"))
        check(all(x["ok"] for x in r5), ".mcaddon 导入成功")
        check(os.path.isfile(os.path.join(tmp, "comj", "behavior_packs", "BP", "manifest.json")),
              "行为包落到 behavior_packs")
        check(os.path.isfile(os.path.join(tmp, "comj", "resource_packs", "RP", "manifest.json")),
              "资源包落到 resource_packs")

        # ---------- 回收站
        victim = os.path.join(mods, "sodium.jar")
        res = gamedata.move_to_recycle([{"path": victim}], tmp)
        check(res[0]["ok"] and not os.path.exists(victim), "删除是移动到回收站")
        rec = gamedata.list_recycle(tmp)
        check(len(rec) == 1, "回收站里能看到条目")
        restored = gamedata.restore_from_recycle(rec[0], mods)
        check(os.path.isfile(restored) and os.path.basename(restored) == "sodium.jar", "可以从回收站还原")
        check(not gamedata.list_recycle(tmp), "还原后回收站空桶被清理")

        # 彻底删除
        res = gamedata.move_to_recycle([{"path": os.path.join(mods, "sodium (2).jar")}], tmp)
        entry = gamedata.list_recycle(tmp)[0]
        gamedata.purge_recycle_item(entry)
        check(not os.path.exists(entry["path"]), "彻底删除只在明确要求时发生")

        # ---------- 统计
        s = gamedata.summarize(items)
        check(s["count"] == 2 and s["disabled"] == 1, "统计数量正确")

        # ---------- 目录大小
        size = gamedata.dir_size(mods)
        check(size > 0, "目录大小统计")

        # ---------- 不存在的目录不报错
        check(gamedata.scan(os.path.join(tmp, "nope"), "java", "mods") == [], "目录不存在返回空列表")
        check(gamedata.list_recycle(os.path.join(tmp, "nope")) == [], "回收站不存在返回空列表")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(1 for ok, _ in results if ok)
    for ok, label in results:
        print(f"{OK if ok else FAIL}  {label}")
    print(f"\n{passed}/{len(results)} 项通过")
    sys.exit(0 if passed == len(results) else 1)


if __name__ == "__main__":
    main()
