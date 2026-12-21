"""存档（世界）管理：Java 的 saves/* 与基岩的 minecraftWorlds/*。

* 读 level.dat 拿世界名、游戏模式、版本、种子、最后游玩时间；
* 备份成 zip（默认放在 <根>/.backups/），可以再导入回来；
* 基岩版额外支持导出 .mcworld（本质就是世界文件夹的 zip，可直接分享）。
"""
from __future__ import annotations

import os
import time
import zipfile

from . import gamedata, nbt

GAME_MODES = {0: "生存", 1: "创造", 2: "冒险", 3: "旁观", 5: "默认", 6: "试玩"}

# 备份时跳过的文件：这些是运行期锁/临时文件，打包进去反而会损坏世界
SKIP_NAMES = {"session.lock", "lock", "lock.old", "log.old", ".lock"}


class WorldError(Exception):
    pass


def _mode_name(v) -> str:
    try:
        return GAME_MODES.get(int(v), f"模式 {int(v)}")
    except (TypeError, ValueError):
        return "—"


def _icon_in(path: str) -> str:
    for name in ("world_icon.jpeg", "world_icon.jpg", "world_icon.png", "icon.png"):
        p = os.path.join(path, name)
        if os.path.isfile(p):
            return p
    return ""


def read_world(path: str, edition: str = "") -> dict:
    """读取一个世界文件夹的元信息。读不出来也返回条目，只是信息为空。"""
    path = os.path.abspath(path)
    info = {
        "path": path,
        "name": os.path.basename(path.rstrip("\\/")),
        "title": "",
        "edition": edition,
        "size": -1,
        "mtime": 0,
        "icon": "",
        "game_mode": "—",
        "version": "",
        "seed": "",
        "last_played": 0.0,
        "has_level": False,
        "locked": False,
    }
    try:
        st = os.stat(path)
        info["mtime"] = st.st_mtime
    except OSError:
        return info

    level = os.path.join(path, "level.dat")
    info["has_level"] = os.path.isfile(level)
    info["locked"] = os.path.isfile(os.path.join(path, "session.lock"))
    data, kind = nbt.load(level)
    if kind and not info["edition"]:
        info["edition"] = kind
    if data:
        if info["edition"] == "bedrock":
            title = nbt.text(data, "LevelName")
            version = nbt.text(data, "InventoryVersion", "lastOpenedWithVersion")
            mode = nbt.get(data, "GameType")
            seed = nbt.get(data, "RandomSeed")
            played = nbt.as_time(data, "LastPlayed")
        else:
            title = nbt.text(data, "Data.LevelName", "LevelName")
            version = nbt.text(data, "Data.Version.Name", "Data.Version.Id")
            mode = nbt.get(data, "Data.GameType")
            seed = nbt.get(data, "Data.RandomSeed")
            played = nbt.as_time(data, "Data.LastPlayed")
        info["title"] = title
        info["version"] = version
        info["game_mode"] = _mode_name(mode)
        if isinstance(seed, int):
            info["seed"] = str(seed)
        elif isinstance(seed, str) and seed:
            info["seed"] = seed
        info["last_played"] = played or info["mtime"]
    else:
        info["last_played"] = info["mtime"]

    # 基岩有时把名字单独放在 levelname.txt
    if not info["title"]:
        try:
            with open(os.path.join(path, "levelname.txt"), "r", encoding="utf-8-sig") as f:
                info["title"] = f.read().strip()
        except (OSError, UnicodeDecodeError):
            pass
    info["icon"] = _icon_in(path)
    if not info["edition"]:
        info["edition"] = "bedrock" if os.path.isdir(os.path.join(path, "db")) else "java"
    return info


def scan(saves_root: str, edition: str = "", with_size: bool = True,
         limit: int = 0) -> list[dict]:
    """扫描世界列表，按最后游玩时间倒序。"""
    out: list[dict] = []
    if not saves_root or not os.path.isdir(saves_root):
        return out
    try:
        names = sorted(os.listdir(saves_root))
    except OSError:
        return out
    for name in names:
        if name.startswith(".") or name.lower() in ("readme.txt",):
            continue
        path = os.path.join(saves_root, name)
        if not os.path.isdir(path):
            continue
        # 只认带 level.dat 或 db 的目录，避免把随手放的文件夹当世界
        if not (os.path.isfile(os.path.join(path, "level.dat"))
                or os.path.isdir(os.path.join(path, "db"))):
            continue
        info = read_world(path, edition)
        if with_size:
            info["size"] = gamedata.dir_size(path, max_files=60_000)
        out.append(info)
        if limit and len(out) >= limit * 3:
            break
    out.sort(key=lambda w: (w.get("last_played") or w.get("mtime") or 0), reverse=True)
    return out[:limit] if limit else out


def world_title(w: dict) -> str:
    return (w.get("title") or "").strip() or w.get("name") or "未命名世界"


# ---------------------------------------------------------------- 备份 / 导出

def _walk_files(world: str) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for root, dirs, files in os.walk(world, onerror=lambda _e: None):
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(root, d))]
        for name in files:
            if name.lower() in SKIP_NAMES:
                continue
            full = os.path.join(root, name)
            if os.path.islink(full):
                continue
            rel = os.path.relpath(full, world)
            pairs.append((full, rel))
    return pairs


def backup(world: str, out_dir: str, label: str = "", progress=None,
           compress: bool = True) -> str:
    """把世界打包成 zip，返回 zip 路径。world 可以是路径或 scan() 的条目。"""
    path = world.get("path") if isinstance(world, dict) else str(world)
    if not path or not os.path.isdir(path):
        raise WorldError("世界目录不存在")
    gamedata.ensure_dir(out_dir)
    title = (world.get("title") if isinstance(world, dict) else "") or os.path.basename(path.rstrip("\\/"))
    safe = gamedata.valid_filename(title, 48)
    if not safe[0]:
        title = os.path.basename(path.rstrip("\\/")) or "world"
    stem = f"{label or title}-{time.strftime('%Y%m%d-%H%M%S')}"
    target = gamedata.unique_path(out_dir, stem + ".zip")

    pairs = _walk_files(path)
    total = len(pairs)
    mode = zipfile.ZIP_DEFLATED if compress else zipfile.ZIP_STORED
    tmp = target + ".part"
    try:
        with zipfile.ZipFile(tmp, "w", mode, compresslevel=6 if compress else None) as zf:
            for i, (full, rel) in enumerate(pairs, 1):
                try:
                    zf.write(full, rel)
                except OSError:
                    continue  # 单个文件被占用就跳过，不毁掉整个备份
                if progress and (i % 40 == 0 or i == total):
                    progress(i, total, rel)
            # 世界图标与名字也一并带上（有些版本没有 level.dat 名字）
            for extra in ("levelname.txt", "world_icon.jpeg"):
                p = os.path.join(path, extra)
                if os.path.isfile(p) and extra not in {r for _f, r in pairs}:
                    try:
                        zf.write(p, extra)
                    except OSError:
                        pass
        os.replace(tmp, target)
    except (OSError, zipfile.BadZipFile) as e:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        raise WorldError(f"备份失败：{e}") from e
    return target


def export_mcworld(world: dict, out_dir: str, progress=None) -> str:
    """导出基岩版 .mcworld（可以直接发给别人双击导入）。"""
    path = world.get("path") if isinstance(world, dict) else str(world)
    if not path or not os.path.isdir(path):
        raise WorldError("世界目录不存在")
    gamedata.ensure_dir(out_dir)
    title = world_title(world) if isinstance(world, dict) else os.path.basename(path)
    ok, _ = gamedata.valid_filename(title, 48)
    if not ok:
        title = "world"
    target = gamedata.unique_path(out_dir, title + ".mcworld")
    pairs = _walk_files(path)
    total = len(pairs)
    tmp = target + ".part"
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for i, (full, rel) in enumerate(pairs, 1):
                try:
                    zf.write(full, rel)
                except OSError:
                    continue
                if progress and (i % 40 == 0 or i == total):
                    progress(i, total, rel)
        os.replace(tmp, target)
    except (OSError, zipfile.BadZipFile) as e:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        raise WorldError(f"导出失败：{e}") from e
    return target


# ---------------------------------------------------------------- 导入 / 还原

def _world_prefix(names: list[str]) -> str:
    """找到 zip 里 level.dat 的前缀（支持根目录直接放，或套一层文件夹）。"""
    level = [n for n in names if n.replace("\\", "/").strip("/").lower() == "level.dat"]
    if level:
        return ""
    cands = {}
    for n in names:
        norm = n.replace("\\", "/").strip("/")
        parts = norm.split("/")
        if len(parts) == 2 and parts[1].lower() == "level.dat":
            cands[parts[0]] = True
        # 基岩世界有时没有 level.dat，但有 db/CURRENT
        if len(parts) == 3 and parts[1].lower() == "db" and parts[2].upper() == "CURRENT":
            cands[parts[0]] = True
    if len(cands) == 1:
        return f"{next(iter(cands))}/"
    return ""


def import_world(zip_path: str, saves_root: str, log=None) -> str:
    """把 zip / .mcworld 还原成 saves_root 下的新世界，返回新目录。

    不会覆盖任何已有世界：名字冲突时自动加 (2)。
    """
    if not zip_path or not os.path.isfile(zip_path):
        raise WorldError("文件不存在")
    try:
        with zipfile.ZipFile(zip_path) as zf:
            names = zf.namelist()
    except (zipfile.BadZipFile, OSError) as e:
        raise WorldError(f"不是有效的压缩包：{e}") from e
    if not names:
        raise WorldError("压缩包是空的")
    prefix = _world_prefix(names)
    if not prefix and not any(n.lower().endswith("level.dat") for n in names):
        raise WorldError("压缩包里没有 level.dat，不像是一个世界存档")

    base_name = os.path.splitext(os.path.basename(zip_path))[0] or "导入的世界"
    if prefix:
        base_name = prefix.rstrip("/").split("/")[-1] or base_name
    ok, _ = gamedata.valid_filename(base_name, 64)
    if not ok:
        base_name = "导入的世界"
    gamedata.ensure_dir(saves_root)
    dest = gamedata.unique_path(saves_root, base_name)

    # 解到临时目录，校验通过后再整体搬到位，避免留下半个世界
    tmp = dest + ".importing"
    try:
        with zipfile.ZipFile(zip_path) as zf:
            total = 0
            for info in zf.infolist():
                name = info.filename.replace("\\", "/")
                if not name or name.endswith("/"):
                    continue
                if prefix and not name.startswith(prefix):
                    continue
                rel = name[len(prefix):] if prefix else name
                parts = [p for p in rel.split("/") if p not in ("", ".")]
                if not parts or any(p == ".." for p in parts) or rel.startswith("/"):
                    continue
                mode = (info.external_attr >> 16) & 0o170000
                if mode == 0o120000:
                    continue
                total += max(0, info.file_size)
                if total > 8 * 1024 ** 3:
                    raise WorldError("存档解压后体积异常，已中止")
                target = os.path.join(tmp, *parts)
                os.makedirs(os.path.dirname(target) or tmp, exist_ok=True)
                with zf.open(info) as src, open(target, "wb") as out:
                    while True:
                        chunk = src.read(1024 * 1024)
                        if not chunk:
                            break
                        out.write(chunk)
        if not (os.path.isfile(os.path.join(tmp, "level.dat"))
                or os.path.isdir(os.path.join(tmp, "db"))):
            raise WorldError("解压后没有找到 level.dat，存档可能不完整")
        os.replace(tmp, dest)
    except (OSError, zipfile.BadZipFile) as e:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
        raise WorldError(f"导入失败：{e}") from e
    except WorldError:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    if log:
        log(f"已导入世界：{os.path.basename(dest)}")
    return dest


def delete(world: dict, base_dir: str) -> list[dict]:
    """把世界移到回收站（可还原），不直接删除。"""
    path = world.get("path") if isinstance(world, dict) else str(world)
    return gamedata.move_to_recycle([path], base_dir)
