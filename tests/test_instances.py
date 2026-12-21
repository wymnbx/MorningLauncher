"""实例管理测试：复制/重命名/删除/隔离/设置迁移/统计。

运行：python tests/test_instances.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import config, instances, launcher_java, meta  # noqa: E402
from tests.test_core import build_fake  # noqa: E402

OK = "\033[92mOK\033[0m"
FAIL = "\033[91mFAIL\033[0m"
results: list[tuple[bool, str]] = []


def check(cond: bool, label: str) -> None:
    results.append((bool(cond), label))


def make_version(mc: str, vid: str, jar_mb: int = 2) -> str:
    d = os.path.join(mc, "versions", vid)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, vid + ".json"), "w", encoding="utf-8") as f:
        json.dump({"id": vid, "type": "release", "mainClass": "net.minecraft.client.main.Main"}, f)
    if jar_mb:
        with open(os.path.join(d, vid + ".jar"), "wb") as f:
            f.write(b"\0" * (jar_mb * 1024 * 1024))
    return d


def main() -> None:
    tmp = tempfile.mkdtemp(prefix="ml_inst_")
    try:
        mc = os.path.join(tmp, ".minecraft")
        cfg = config.Config(os.path.join(tmp, "config.json"))
        cfg.set("mc_dir", mc, save=False)
        cfg.save()
        v1 = make_version(mc, "1.20.1")

        # ---------- 列表
        lst = instances.list_instances(mc, cfg)
        check(len(lst) == 1 and lst[0]["id"] == "1.20.1", "扫描出实例")
        check(lst[0]["isolated"] is True, "默认开启隔离")
        check(lst[0]["game_dir"] == v1, "默认隔离时运行目录是实例目录")

        # ---------- 设置
        instances.update(cfg, "1.20.1", {"alias": "原版生存", "memory_mb": 6144,
                                         "jvm_args": "-XX:+UseG1GC", "notes": "测试"})
        st = instances.settings(cfg, "1.20.1")
        check(st["alias"] == "原版生存" and st["memory_mb"] == 6144, "实例设置写入并读回")
        check(instances.display_name(cfg, "1.20.1") == "原版生存", "别名优先展示")
        check(instances.settings(cfg, "不存在的版本")["memory_mb"] == 0, "未知实例返回默认值")
        check(instances.settings(cfg, "不存在的版本")["isolated"] is True,
              "未知实例默认隔离")

        # 隔离
        instances.update(cfg, "1.20.1", {"isolated": True})
        check(instances.game_dir(mc, cfg, "1.20.1") == v1, "隔离后运行目录是版本目录")
        check(instances.content_base(mc, cfg, "1.20.1") == v1, "隔离后内容目录跟随实例")
        folders = instances.content_folders(mc, cfg, "1.20.1")
        check(folders["mods"] == os.path.join(v1, "mods"), "隔离后 mods 在实例里")
        instances.update(cfg, "1.20.1", {"isolated": False})
        check(instances.game_dir(mc, cfg, "1.20.1") == mc, "关闭隔离后回到 .minecraft")
        instances.update(cfg, "1.20.1", {"isolated": True})

        # ---------- 首次迁移
        os.makedirs(os.path.join(mc, "saves", "RootWorld"), exist_ok=True)
        with open(os.path.join(mc, "saves", "RootWorld", "level.dat"), "wb") as f:
            f.write(b"root")
        os.makedirs(os.path.join(mc, "mods"), exist_ok=True)
        with open(os.path.join(mc, "mods", "root.jar"), "wb") as f:
            f.write(b"jar")
        with open(os.path.join(mc, "options.txt"), "w", encoding="utf-8") as f:
            f.write("root-options")
        check(instances.shared_data_exists(mc), "能发现 .minecraft 里可迁移的内容")
        res = instances.copy_shared_to_instance(mc, v1)
        check(res["files"] == 3 and not res["errors"], "迁移复制文件成功")
        check(os.path.isfile(os.path.join(v1, "saves", "RootWorld", "level.dat")),
              "迁移后存档在实例目录")
        check(os.path.isfile(os.path.join(v1, "mods", "root.jar")), "迁移后模组在实例目录")
        check(instances.isolation_ready(v1), "迁移后写入完成标记")

        # 不覆盖实例自己的文件；overwrite=True 才覆盖
        with open(os.path.join(v1, "options.txt"), "w", encoding="utf-8") as f:
            f.write("instance-options")
        instances.copy_shared_to_instance(mc, v1)
        with open(os.path.join(v1, "options.txt"), encoding="utf-8") as f:
            check(f.read() == "instance-options", "迁移默认不覆盖实例已有文件")
        instances.copy_shared_to_instance(mc, v1, overwrite=True)
        with open(os.path.join(v1, "options.txt"), encoding="utf-8") as f:
            check(f.read() == "root-options", "overwrite=True 时覆盖")

        # ---------- 校验
        for bad in ("a/b", "con", "", "..", "versions"):
            ok, _ = instances.valid_id(bad)
            check(not ok, f"拒绝非法实例名 {bad!r}")

        # ---------- 复制
        new_id = instances.create(mc, cfg, "1.20.1", "1.20.1-副本")
        nd = os.path.join(mc, "versions", new_id)
        check(os.path.isdir(nd), "复制出实例目录")
        check(os.path.isfile(os.path.join(nd, new_id + ".json")), "版本 json 改成新名字")
        with open(os.path.join(nd, new_id + ".json"), encoding="utf-8") as f:
            data = json.load(f)
        check(data["id"] == new_id, "json 内部 id 已改写")
        check(os.path.isfile(os.path.join(nd, new_id + ".jar")), "jar 也改成新名字")
        # 大 jar 用硬链接（同盘），不额外占空间
        same_inode = os.stat(os.path.join(nd, new_id + ".jar")).st_ino == \
            os.stat(os.path.join(v1, "1.20.1.jar")).st_ino
        check(same_inode, "大 jar 用硬链接复制（省空间）")
        # 修改副本的 json 不应该影响原版
        with open(os.path.join(nd, new_id + ".json"), "w", encoding="utf-8") as f:
            json.dump({"id": new_id, "type": "release", "marker": 1}, f)
        with open(os.path.join(v1, "1.20.1.json"), encoding="utf-8") as f:
            orig = json.load(f)
        check("marker" not in orig, "复制后的 json 是独立文件")

        clash = False
        try:
            instances.create(mc, cfg, "1.20.1", "1.20.1")
        except instances.InstanceError:
            clash = True
        check(clash, "复制到已存在的名字时报错")

        # 复制时可以带上存档
        os.makedirs(os.path.join(v1, "saves", "World1"), exist_ok=True)
        instances.create(mc, cfg, "1.20.1", "带存档", copy_data=True)
        check(os.path.isdir(os.path.join(mc, "versions", "带存档", "saves", "World1")),
              "copy_data=True 时连存档一起复制")
        shutil.rmtree(os.path.join(mc, "versions", "带存档"), ignore_errors=True)

        # ---------- 重命名
        instances.update(cfg, new_id, {"alias": "副本", "memory_mb": 2048})
        cfg.set("last_version", new_id)
        renamed = instances.rename(mc, cfg, new_id, "正式版")
        check(renamed == "正式版" and os.path.isdir(os.path.join(mc, "versions", "正式版")),
              "重命名实例目录")
        check(not os.path.exists(nd), "旧目录已不存在")
        check(os.path.isfile(os.path.join(mc, "versions", "正式版", "正式版.json")), "json 跟着改名")
        check(instances.settings(cfg, "正式版")["memory_mb"] == 2048, "设置跟着迁移")
        check(cfg.get("last_version") == "正式版", "last_version 同步更新")

        # ---------- 统计
        iroot = os.path.join(mc, "versions", "正式版")
        os.makedirs(os.path.join(iroot, "mods"), exist_ok=True)
        open(os.path.join(iroot, "mods", "a.jar"), "w").close()
        open(os.path.join(iroot, "mods", "b.jar"), "w").close()
        os.makedirs(os.path.join(iroot, "saves", "W"), exist_ok=True)
        instances.update(cfg, "正式版", {"isolated": True})
        st = instances.stats(mc, cfg, "正式版")
        check(st["mods"] == 2 and st["saves"] == 1, "实例统计 mods/存档数量")
        check(st["size"] > 0, "实例统计占用空间")

        # ---------- doctor
        os.remove(os.path.join(mc, "versions", "正式版", "正式版.jar"))
        issues = instances.doctor(mc, cfg)
        check(any("缺少客户端 jar" in i["text"] for i in issues), "doctor 能指出缺 jar")

        # ---------- 删除（进回收站）
        cfg.set("last_version", "正式版")
        dst = instances.delete(mc, cfg, "正式版")
        check(dst and os.path.isdir(dst), "删除后进入回收站")
        check(not os.path.exists(os.path.join(mc, "versions", "正式版")), "版本目录已移走")
        check(instances.settings(cfg, "正式版")["memory_mb"] == 0, "删除后设置被清理")
        check(cfg.get("last_version") == "", "last_version 被清空")
        # 还原回 versions 后能重新扫描到
        shutil.move(dst, os.path.join(mc, "versions", "正式版"))
        ids = [v["id"] for v in meta.list_versions(mc)]
        check("正式版" in ids, "从回收站搬回来可再次识别")

        # ---------- 删除不存在的实例
        bad = False
        try:
            instances.delete(mc, cfg, "根本没有")
        except instances.InstanceError:
            bad = True
        check(bad, "删除不存在的实例给出明确错误")

        # ---------- 隔离目录真的会传给游戏
        mc2 = build_fake(os.path.join(tmp, "prepare"))
        iso = os.path.join(mc2, "versions", "1.20.4")
        acct = {"name": "Steve", "uuid": "5627ddde9e6be3c21b8a8e92344183641",
                "access_token": "0", "user_type": "legacy"}
        plan = launcher_java.prepare(mc2, "1.20.4", acct,
                                     {"game_dir": iso, "memory_mb": 2048}, sys.executable)
        check(plan.cwd == iso, "启动计划的工作目录是隔离目录")
        args = plan.cmd
        idx = args.index("--gameDir") if "--gameDir" in args else -1
        check(idx > 0 and args[idx + 1] == iso, "--gameDir 指向隔离目录")
        check("-Xmx2048M" in args, "实例内存写进启动参数")
        plain = launcher_java.prepare(mc2, "1.20.4", acct, {"memory_mb": 2048}, sys.executable)
        check(plain.cwd == mc2, "不隔离时工作目录仍是 .minecraft")

        # ---------- 1.3.0 老配置一次性切默认隔离
        mcfg = config.Config(os.path.join(tmp, "migrate.json"))
        mcfg.set("version_settings", {
            "oldA": {"isolated": False},
            "oldB": {},
            "oldC": {"isolated": True},
        }, save=False)
        changed = instances.apply_default_isolation(mcfg)
        check(set(changed) == {"oldA", "oldB"}, "老实例一次性切到默认隔离")
        check(instances.settings(mcfg, "oldA")["isolated"] is True, "显式关闭过的老实例也切到隔离")
        check(mcfg.get("isolate_default_v1") is True, "迁移标记已写入")
        instances.update(mcfg, "oldA", {"isolated": False})
        check(instances.apply_default_isolation(mcfg) == [], "迁移只做一次")
        check(instances.settings(mcfg, "oldA")["isolated"] is False, "迁移后尊重用户手动关闭")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(1 for ok, _ in results if ok)
    for ok, label in results:
        print(f"{OK if ok else FAIL}  {label}")
    print(f"\n{passed}/{len(results)} 项通过")
    sys.exit(0 if passed == len(results) else 1)


if __name__ == "__main__":
    main()
