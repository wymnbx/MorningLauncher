"""实例管理：一个版本目录 = 一个实例。

对标 PCL 的「版本管理 + 版本隔离」：
* 每个实例可以单独配置内存、JVM 参数、Java 路径、显示名、备注；
* 实例默认隔离：mods / saves / resourcepacks / config 都放进
  versions/<版本名>/ 里，几个实例共用同一个 .minecraft 也互不干扰；
* 新建 / 复制 / 重命名 / 删除，删除一律进 <.minecraft>/.recycle/，可以还原。
"""
from __future__ import annotations

import json
import os
import shutil
import time

from . import gamedata, meta, paths, worlds

SETTINGS_KEY = "version_settings"
DEFAULT = {
    "alias": "",
    "memory_mb": 0,          # 0 = 用全局设置
    "jvm_args": "",
    "java_path": "",
    "isolated": True,
    "notes": "",
    "created": 0.0,
}

# 版本目录里这些是「数据」，默认不随实例复制（避免把存档复制成两份）
_DATA_DIRS = {"saves", "mods", "resourcepacks", "shaderpacks", "config", "logs",
              "crash-reports", "backups", "backup", ".recycle", "screenshots"}


class InstanceError(Exception):
    pass


# ---------------------------------------------------------------- 设置读写

def all_settings(cfg) -> dict:
    raw = cfg.get(SETTINGS_KEY)
    return raw if isinstance(raw, dict) else {}


def settings(cfg, vid: str) -> dict:
    """取某个实例的设置（补齐默认值，绝不返回 None）。"""
    base = dict(DEFAULT)
    rec = all_settings(cfg).get(vid) or {}
    if isinstance(rec, dict):
        for k in DEFAULT:
            if k in rec:
                base[k] = rec[k]
    return base


def update(cfg, vid: str, patch: dict, save: bool = True) -> dict:
    if not vid:
        raise InstanceError("实例名为空")
    data = dict(all_settings(cfg))
    rec = data.get(vid)
    rec = dict(rec) if isinstance(rec, dict) else {}
    for k, v in (patch or {}).items():
        if k in DEFAULT:
            rec[k] = v
    rec.setdefault("created", time.time())
    data[vid] = rec
    cfg.set(SETTINGS_KEY, data, save=save)
    return settings(cfg, vid)


def drop_settings(cfg, vid: str, save: bool = True) -> None:
    data = dict(all_settings(cfg))
    if vid in data:
        data.pop(vid)
        cfg.set(SETTINGS_KEY, data, save=save)


def apply_default_isolation(cfg) -> list[str]:
    """1.3.0 升级：把老实例一次性切到默认隔离。

    只做一次（用 isolate_default_v1 记标记），之后用户手动关掉的实例
    不会被重新打开。
    """
    if cfg.get("isolate_default_v1"):
        return []
    changed = []
    data = dict(all_settings(cfg))
    for vid, rec in data.items():
        rec = dict(rec) if isinstance(rec, dict) else {}
        if rec.get("isolated") is not True:
            rec["isolated"] = True
            changed.append(vid)
        data[vid] = rec
    cfg.set(SETTINGS_KEY, data, save=False)
    cfg.set("isolate_default_v1", True, save=True)
    return changed


def rename_settings(cfg, old: str, new: str, save: bool = True) -> None:
    data = dict(all_settings(cfg))
    if old in data:
        data[new] = data.pop(old)
        cfg.set(SETTINGS_KEY, data, save=save)
    if (cfg.get("last_version") or "") == old:
        cfg.set("last_version", new, save=False)
    if (cfg.get("last_instance") or "") == old:
        cfg.set("last_instance", new, save=save)


# ---------------------------------------------------------------- 路径

def instance_path(mc_dir: str, vid: str) -> str:
    return paths.version_dir(mc_dir, vid)


def game_dir(mc_dir: str, cfg, vid: str) -> str:
    """实例的运行目录：隔离时是版本目录，否则是 .minecraft 根。"""
    if not vid:
        return mc_dir
    if settings(cfg, vid).get("isolated"):
        return instance_path(mc_dir, vid)
    return mc_dir


def content_base(mc_dir: str, cfg, vid: str) -> str:
    return game_dir(mc_dir, cfg, vid)


# 开启隔离时要搬进实例目录的内容（只复制，不删除 .minecraft 里的原件）
ISOLATE_ITEMS = (
    "saves", "mods", "resourcepacks", "shaderpacks", "config",
    "defaultconfigs", "options.txt", "optionsof.txt",
    "servers.dat", "servers.dat_old", "usercache.json",
)
ISOLATE_MARKER = ".ml_isolated"


def isolation_ready(target: str) -> bool:
    """实例目录是否已经处理过首次迁移（marker 由本启动器写入）。"""
    return bool(target) and os.path.isfile(os.path.join(target, ISOLATE_MARKER))


def mark_isolation_ready(target: str) -> None:
    """标记「这个实例已经决定过是否迁移」，避免每次启动都弹窗。"""
    try:
        os.makedirs(target, exist_ok=True)
        with open(os.path.join(target, ISOLATE_MARKER), "w", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S") + "\n")
    except OSError:
        pass


def shared_data_exists(mc_dir: str) -> bool:
    """.minecraft 根目录里有没有值得迁移的存档/模组/配置。"""
    for name in ISOLATE_ITEMS:
        p = os.path.join(mc_dir, name)
        try:
            if os.path.isfile(p):
                return True
            if os.path.isdir(p) and any(True for _ in os.scandir(p)):
                return True
        except OSError:
            continue
    return False


def _copy_one(src: str, dst: str, stats: dict, overwrite: bool) -> None:
    if os.path.exists(dst) and not overwrite:
        stats["skipped"] += 1
        return
    parent = os.path.dirname(dst)
    if parent:
        os.makedirs(parent, exist_ok=True)
    shutil.copy2(src, dst)
    stats["files"] += 1
    try:
        stats["bytes"] += os.path.getsize(dst)
    except OSError:
        pass


def copy_shared_to_instance(mc_dir: str, target: str, overwrite: bool = False,
                            progress=None) -> dict:
    """把 .minecraft 根目录的存档/模组等复制进实例目录。

    * 默认不覆盖实例目录里已有的文件（实例自己的内容优先）；
    * 只复制，不删除 .minecraft 里的原件，其他未隔离实例不受影响；
    * 有文件复制失败时不写 marker，下次启动会再次询问/重试。
    """
    stats = {"files": 0, "bytes": 0, "skipped": 0, "errors": []}
    os.makedirs(target, exist_ok=True)
    for name in ISOLATE_ITEMS:
        src = os.path.join(mc_dir, name)
        if not os.path.exists(src):
            continue
        dst = os.path.join(target, name)
        if os.path.isfile(src):
            if os.path.islink(src):
                stats["skipped"] += 1
                continue
            try:
                _copy_one(src, dst, stats, overwrite)
            except OSError as e:
                stats["errors"].append(f"{name}: {e}")
            continue
        for root, dirs, files in os.walk(src, onerror=lambda e: stats["errors"].append(str(e))):
            rel = os.path.relpath(root, src)
            dirs[:] = [d for d in dirs
                       if d != ".git" and not os.path.islink(os.path.join(root, d))]
            for fn in files:
                s = os.path.join(root, fn)
                if fn == "session.lock" or os.path.islink(s):
                    stats["skipped"] += 1
                    continue
                d = os.path.join(dst, fn) if rel == "." else os.path.join(dst, rel, fn)
                try:
                    _copy_one(s, d, stats, overwrite)
                except OSError as e:
                    if len(stats["errors"]) < 20:
                        stats["errors"].append(f"{name}/{os.path.relpath(s, src)}: {e}")
                if progress and stats["files"] and stats["files"] % 25 == 0:
                    progress(stats["files"], stats["bytes"], name)
    if not stats["errors"]:
        mark_isolation_ready(target)
    if progress:
        progress(stats["files"], stats["bytes"], "")
    return stats


def display_name(cfg, vid: str) -> str:
    alias = (settings(cfg, vid).get("alias") or "").strip()
    return alias or vid


# ---------------------------------------------------------------- 列表

def list_instances(mc_dir: str, cfg, versions: list[dict] | None = None) -> list[dict]:
    """把扫描到的版本包装成实例列表（带设置与统计）。"""
    if versions is None:
        versions = meta.list_versions(mc_dir)
    out: list[dict] = []
    for v in versions or []:
        vid = v.get("id") or ""
        if not vid:
            continue
        st = settings(cfg, vid)
        gdir = game_dir(mc_dir, cfg, vid)
        out.append({
            "id": vid,
            "name": display_name(cfg, vid),
            "version": vid,
            "version_info": v,
            "broken": v.get("broken") or "",
            "is_modded": bool(v.get("is_modded")),
            "isolated": bool(st.get("isolated")),
            "game_dir": gdir,
            "path": instance_path(mc_dir, vid),
            "memory_mb": int(st.get("memory_mb") or 0),
            "jvm_args": st.get("jvm_args") or "",
            "java_path": st.get("java_path") or "",
            "notes": st.get("notes") or "",
            "created": st.get("created") or 0,
        })
    return out


def stats(mc_dir: str, cfg, vid: str, deep: bool = True) -> dict:
    """实例的内容统计（数量 + 占用）。deep=False 时不算体积，快很多。"""
    base = content_base(mc_dir, cfg, vid)
    out = {"mods": 0, "resourcepacks": 0, "shaderpacks": 0, "saves": 0, "size": -1}
    if not base or not os.path.isdir(base):
        return out
    for kind in ("mods", "resourcepacks", "shaderpacks"):
        folder = gamedata.dir_for(base, "java", kind)
        try:
            out[kind] = len([n for n in os.listdir(folder) if not n.startswith(".")
                             and not n.lower().endswith(".txt")]) if os.path.isdir(folder) else 0
        except OSError:
            out[kind] = 0
    try:
        saves = os.path.join(base, "saves")
        out["saves"] = len([n for n in os.listdir(saves)
                            if os.path.isdir(os.path.join(saves, n))]) if os.path.isdir(saves) else 0
    except OSError:
        out["saves"] = 0
    if deep:
        out["size"] = gamedata.dir_size(base, max_files=40_000)
    return out


# ---------------------------------------------------------------- 新建 / 复制

def valid_id(name: str) -> tuple[bool, str]:
    ok, why = gamedata.valid_filename(name, 64)
    if not ok:
        return ok, why
    if name.lower() in ("versions", "mods", "saves"):
        return False, "这个名字会和游戏目录里的文件夹冲突"
    return True, ""


def _rewrite_json(json_path: str, new_id: str) -> None:
    """把版本 json 的 id 改成新名字（同时保留其他字段）。"""
    try:
        with open(json_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return
    data["id"] = new_id
    try:
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except OSError as e:
        raise InstanceError(f"写入版本配置失败：{e}") from e


def _copy_tree(src: str, dst: str, copy_data: bool) -> None:
    """复制版本目录：大文件尽量硬链接（省空间、快），json 之类照抄。"""
    os.makedirs(dst, exist_ok=True)
    for root, dirs, files in os.walk(src, onerror=lambda _e: None):
        rel = os.path.relpath(root, src)
        first = rel.split(os.sep)[0] if rel != "." else ""
        if not copy_data and first in _DATA_DIRS:
            dirs[:] = []
            continue
        target_root = dst if rel == "." else os.path.join(dst, rel)
        try:
            os.makedirs(target_root, exist_ok=True)
        except OSError as e:
            raise InstanceError(f"创建目录失败：{e}") from e
        for name in files:
            if name.lower().endswith((".lock", ".part")):
                continue
            s = os.path.join(root, name)
            d = os.path.join(target_root, name)
            low = name.lower()
            try:
                if low.endswith((".jar", ".zip")) and os.path.getsize(s) > 1024 * 1024:
                    try:
                        os.link(s, d)      # 同盘硬链接，几乎不占空间
                        continue
                    except OSError:
                        pass
                shutil.copy2(s, d)
            except OSError as e:
                raise InstanceError(f"复制 {name} 失败：{e}") from e


def create(mc_dir: str, cfg, src_id: str, new_id: str, copy_data: bool = False) -> str:
    """从已有版本复制出一个新实例，返回新实例 id。"""
    new_id = (new_id or "").strip()
    ok, why = valid_id(new_id)
    if not ok:
        raise InstanceError(why)
    src = instance_path(mc_dir, src_id)
    if not src_id or not os.path.isdir(src):
        raise InstanceError("源版本不存在")
    src_json = paths.find_version_json(mc_dir, src_id)
    if not src_json:
        raise InstanceError("源版本缺少版本 json，无法复制")
    dst = instance_path(mc_dir, new_id)
    if os.path.exists(dst):
        raise InstanceError(f"版本「{new_id}」已经存在")

    try:
        _copy_tree(src, dst, copy_data)
        # json 名字统一成 <new_id>.json，并改掉内部的 id
        new_json = os.path.join(dst, new_id + ".json")
        base_json = os.path.basename(src_json)
        copied_json = os.path.join(dst, base_json)
        if os.path.abspath(copied_json) != os.path.abspath(new_json):
            if os.path.exists(new_json):
                os.remove(new_json)
            os.replace(copied_json, new_json)
        _rewrite_json(new_json, new_id)
        # 复制过来的 jar 也顺手改成新名字（部分版本按 id 找 jar）
        old_jar = os.path.join(dst, os.path.splitext(base_json)[0] + ".jar")
        new_jar = os.path.join(dst, new_id + ".jar")
        if os.path.isfile(old_jar) and not os.path.exists(new_jar):
            try:
                os.replace(old_jar, new_jar)
            except OSError:
                pass
    except (OSError, InstanceError) as e:
        shutil.rmtree(dst, ignore_errors=True)
        raise InstanceError(str(e)) from e
    return new_id


# ---------------------------------------------------------------- 重命名

def rename(mc_dir: str, cfg, old: str, new: str) -> str:
    new = (new or "").strip()
    ok, why = valid_id(new)
    if not ok:
        raise InstanceError(why)
    if new == old:
        return new
    src = instance_path(mc_dir, old)
    dst = instance_path(mc_dir, new)
    if not os.path.isdir(src):
        raise InstanceError("要重命名的版本不存在")
    if os.path.exists(dst):
        raise InstanceError(f"版本「{new}」已经存在")
    try:
        os.rename(src, dst)
    except OSError as e:
        raise InstanceError(f"重命名失败（游戏可能正在运行）：{e}") from e

    # 版本的 json / jar 也改名，并改掉 json 里的 id
    for ext in (".json", ".jar"):
        for cand in os.listdir(dst):
            if cand.lower() == old.lower() + ext:
                try:
                    os.rename(os.path.join(dst, cand), os.path.join(dst, new + ext))
                except OSError:
                    pass
    target_json = os.path.join(dst, new + ".json")
    if not os.path.isfile(target_json):
        found = [n for n in os.listdir(dst) if n.lower().endswith(".json")
                 and n.lower() not in ("manifest.json", "modrinth.index.json")]
        if len(found) == 1:
            target_json = os.path.join(dst, found[0])
            try:
                os.rename(target_json, os.path.join(dst, new + ".json"))
                target_json = os.path.join(dst, new + ".json")
            except OSError:
                pass
    try:
        _rewrite_json(target_json, new)
    except InstanceError:
        pass

    rename_settings(cfg, old, new)
    return new


# ---------------------------------------------------------------- 删除

def delete(mc_dir: str, cfg, vid: str, recycle: bool = True) -> str:
    """删除实例：默认移到 .recycle/versions/ 下，返回移动后的路径。"""
    src = instance_path(mc_dir, vid)
    if not os.path.isdir(src):
        raise InstanceError("版本目录不存在")
    if not recycle:
        shutil.rmtree(src, ignore_errors=True)
        drop_settings(cfg, vid)
        if (cfg.get("last_version") or "") == vid:
            cfg.set("last_version", "")
        return ""
    res = gamedata.recycle_instance(src, mc_dir, "java", vid)
    if not res.get("ok"):
        raise InstanceError(f"删除失败（游戏可能正在运行）：{res.get('error') or ''}")
    dst = res["dst"]
    drop_settings(cfg, vid)
    if (cfg.get("last_version") or "") == vid:
        cfg.set("last_version", "")
    if (cfg.get("last_instance") or "") == vid:
        cfg.set("last_instance", "")
    return dst


# ---------------------------------------------------------------- 一致性检查

def doctor(mc_dir: str, cfg) -> list[dict]:
    """检查实例有没有明显问题，返回提醒列表（只读，不改文件）。"""
    issues: list[dict] = []
    try:
        versions = meta.list_versions(mc_dir)
    except Exception:  # noqa: BLE001
        versions = []
    ids = {v.get("id") for v in versions}
    for vid in list(all_settings(cfg).keys()):
        if vid not in ids:
            issues.append({"level": "info", "vid": vid,
                           "text": f"设置里还留着已不存在的版本「{vid}」，可以忽略或清理。"})
    for v in versions:
        if v.get("broken"):
            issues.append({"level": "warn", "vid": v.get("id"),
                           "text": f"{v.get('id')}：{v.get('broken')}"})
        elif not v.get("has_jar") and not v.get("inherits"):
            issues.append({"level": "warn", "vid": v.get("id"),
                           "text": f"{v.get('id')}：缺少客户端 jar，启动前需要补全依赖。"})
    return issues


def content_folders(mc_dir: str, cfg, vid: str) -> dict:
    """实例用到的各个内容目录（不存在也没关系）。"""
    base = content_base(mc_dir, cfg, vid)
    return {k: gamedata.dir_for(base, "java", k) for k in ("mods", "resourcepacks", "shaderpacks")} | {
        "saves": os.path.join(base, "saves"),
        "root": base,
    }


def saves_root(mc_dir: str, cfg, vid: str) -> str:
    return os.path.join(content_base(mc_dir, cfg, vid), "saves")


def world_list(mc_dir: str, cfg, vid: str, with_size: bool = True) -> list[dict]:
    return worlds.scan(saves_root(mc_dir, cfg, vid), "java", with_size=with_size)
