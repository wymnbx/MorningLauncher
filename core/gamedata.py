"""内容管理：模组 / 资源包 / 光影 / 行为包 / 皮肤包 的扫描与导入。

设计原则（为了不把用户的文件弄坏）：
* 删除一律「移到回收站目录」，不做真正删除，随时能还原；
* 导入一律用「不覆盖 + 自动改名」，同名文件永远不会被顶掉；
* 解压 zip 一律做路径穿越、软链接、体积炸弹防护；
* 任何函数失败只抛 ContentError 或返回错误项，不留下半截文件。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import time
import zipfile

# 各平台的内容类型。dirs=True 表示允许以文件夹形式存在。
KINDS: dict[str, dict[str, dict]] = {
    "java": {
        "saves": {"label": "存档", "exts": (), "dirs": True, "toggle": False,
                  "hint": "world 文件夹", "folder": "saves"},
        "mods": {"label": "模组", "exts": (".jar",), "dirs": False,
                 "toggle": True, "hint": ".jar", "folder": "mods"},
        "resourcepacks": {"label": "资源包", "exts": (".zip",), "dirs": True,
                          "toggle": True, "hint": ".zip", "folder": "resourcepacks"},
        "shaderpacks": {"label": "光影", "exts": (".zip",), "dirs": True,
                        "toggle": True, "hint": ".zip", "folder": "shaderpacks"},
    },
    "bedrock": {
        "worlds": {"label": "世界", "exts": (), "dirs": True, "toggle": False,
                   "hint": "world 文件夹", "folder": "minecraftWorlds"},
        "behavior_packs": {"label": "行为包", "exts": (".mcpack", ".zip"), "dirs": True,
                           "toggle": True, "hint": ".mcpack / .mcaddon", "folder": "behavior_packs"},
        "resource_packs": {"label": "资源包", "exts": (".mcpack", ".zip"), "dirs": True,
                           "toggle": True, "hint": ".mcpack / .mcaddon", "folder": "resource_packs"},
        "skin_packs": {"label": "皮肤包", "exts": (".mcpack", ".zip"), "dirs": True,
                       "toggle": True, "hint": ".mcpack", "folder": "skin_packs"},
    },
}

DISABLED = ".disabled"
RECYCLE = ".recycle"
TRASH_FILE = "recycled.json"
# 版本/实例目录进回收站时，在桶里留一张小纸条说明「这是整个实例」。
# 不加这个标记的话，回收站会把一整个版本目录当成存档还原到 saves 里去。
INSTANCE_MARK = ".instance.json"

# Windows 文件名禁区
_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
             *(f"lpt{i}" for i in range(1, 10))}


class ContentError(Exception):
    pass


# ---------------------------------------------------------------- 通用工具

def human_size(n: float) -> str:
    if n is None or n < 0:
        return "—"
    units = ("B", "KB", "MB", "GB", "TB")
    i = 0
    v = float(n)
    while v >= 1024 and i < len(units) - 1:
        v /= 1024.0
        i += 1
    if i == 0:
        return f"{int(v)} {units[i]}"
    return f"{v:.1f} {units[i]}" if v < 100 else f"{v:.0f} {units[i]}"


def fmt_time(ts: float) -> str:
    if not ts or ts <= 0:
        return "—"
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))
    except (OSError, ValueError, OverflowError):
        return "—"


def valid_filename(name: str, maxlen: int = 64) -> tuple[bool, str]:
    """校验将作为文件/文件夹名使用的字符串（实例名、新建文件夹名）。"""
    name = (name or "").strip()
    if not name:
        return False, "名字不能为空"
    if len(name) > maxlen:
        return False, f"名字太长（最多 {maxlen} 个字符）"
    if name in (".", ".."):
        return False, "名字不合法"
    if _BAD_CHARS.search(name):
        return False, '不能包含 \\ / : * ? " < > | 这些字符'
    if name.endswith(".") or name.endswith(" "):
        return False, "名字不能以点或空格结尾"
    if name.split(".")[0].lower() in _RESERVED:
        return False, f"「{name}」是 Windows 保留名，换一个"
    return True, ""


def unique_path(dest_dir: str, name: str) -> str:
    """在 dest_dir 下找一个不冲突的路径：foo.jar → foo (2).jar。"""
    name = name.strip() or "未命名"
    target = os.path.join(dest_dir, name)
    if not os.path.exists(target):
        return target
    stem, ext = os.path.splitext(name)
    if not stem:
        stem, ext = name, ""
    for i in range(2, 1000):
        cand = os.path.join(dest_dir, f"{stem} ({i}){ext}")
        if not os.path.exists(cand):
            return cand
    return os.path.join(dest_dir, f"{stem} ({int(time.time())}){ext}")


def kind_spec(platform: str, kind: str) -> dict:
    spec = (KINDS.get(platform) or {}).get(kind)
    if not spec:
        raise ContentError(f"未知的内容类型：{platform}/{kind}")
    return spec


def dir_for(base_dir: str, platform: str, kind: str) -> str:
    """内容目录（mods / resourcepacks / minecraftWorlds …）。"""
    spec = kind_spec(platform, kind)
    return os.path.join(base_dir, spec["folder"])


def ensure_dir(path: str) -> str:
    try:
        os.makedirs(path, exist_ok=True)
    except OSError as e:
        raise ContentError(f"无法创建目录：{path}（{e}") from e
    return path


def dir_size(path: str, max_files: int = 200_000) -> int:
    """统计目录大小（带文件数上限，避免卡在超大目录上）。"""
    total = 0
    count = 0
    for root, dirs, files in os.walk(path, onerror=lambda _e: None):
        # 不跟进回收站和符号链接
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(root, d))]
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
            count += 1
            if count >= max_files:
                return total
    return total


# ---------------------------------------------------------------- 扫描

def scan(folder: str, platform: str, kind: str, limit: int = 0) -> list[dict]:
    """列出目录内容。返回项：name/path/is_dir/size/mtime/enabled。"""
    spec = kind_spec(platform, kind)
    out: list[dict] = []
    if not folder or not os.path.isdir(folder):
        return out
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return out
    for name in names:
        if name.startswith("."):
            continue
        path = os.path.join(folder, name)
        try:
            st = os.stat(path)
        except OSError:
            continue
        is_dir = os.path.isdir(path)
        if is_dir and not spec["dirs"]:
            continue
        if not is_dir:
            low = name.lower()
            enabled = True
            if low.endswith(DISABLED):
                enabled = False
                low = low[:-len(DISABLED)]
            if spec["exts"] and not low.endswith(tuple(spec["exts"])):
                continue
        else:
            enabled = True
            if name.lower().endswith(DISABLED):
                enabled = False
        shown = name[:-len(DISABLED)] if (not enabled and name.lower().endswith(DISABLED)) else name
        out.append({
            "name": shown,
            "raw": name,
            "path": path,
            "is_dir": is_dir,
            "size": -1 if is_dir else st.st_size,
            "mtime": st.st_mtime,
            "enabled": enabled,
            "kind": kind,
            "platform": platform,
        })
    out.sort(key=lambda x: (not x["enabled"], x["name"].lower()))
    return out[:limit] if limit else out


def set_enabled(item: dict, enabled: bool) -> dict:
    """启用/禁用（改扩展名）。返回更新后的项。"""
    path = item.get("path") or ""
    if not os.path.exists(path):
        raise ContentError("文件已经不在原处，刷新一下列表")
    raw = item.get("raw") or os.path.basename(path)
    is_disabled = raw.lower().endswith(DISABLED)
    if enabled and not is_disabled:
        return item
    if not enabled and is_disabled:
        return item
    target = path[:-len(DISABLED)] if enabled else path + DISABLED
    if os.path.exists(target):
        raise ContentError(f"目标已存在，无法改名：{os.path.basename(target)}")
    try:
        os.rename(path, target)
    except OSError as e:
        raise ContentError(f"改名失败（文件可能被游戏占用）：{e}") from e
    new = dict(item)
    new["path"] = target
    new["raw"] = os.path.basename(target)
    new["enabled"] = enabled
    new["name"] = new["name"][:-len(DISABLED)] if (not enabled and new["name"].lower().endswith(DISABLED)) else new["name"]
    return new


# ---------------------------------------------------------------- 回收站

def recycle_root(base_dir: str) -> str:
    return os.path.join(base_dir, RECYCLE)


def move_to_recycle(items: list[dict] | list[str], base_dir: str) -> list[dict]:
    """把文件/文件夹移到 <base>/.recycle/<时间戳>/ 下，返回移动结果。

    返回项：{"ok": bool, "src": str, "dst": str, "error": str}
    """
    root = ensure_dir(recycle_root(base_dir))
    stamp = time.strftime("%Y%m%d-%H%M%S")
    bucket = unique_path(root, stamp)
    ensure_dir(bucket)
    results = []
    for it in items:
        src = it.get("path") if isinstance(it, dict) else str(it)
        name = os.path.basename(src.rstrip("\\/")) or "item"
        dst = unique_path(bucket, name)
        try:
            shutil.move(src, dst)
            results.append({"ok": True, "src": src, "dst": dst, "error": ""})
        except (OSError, shutil.Error) as e:
            results.append({"ok": False, "src": src, "dst": "", "error": str(e)})
    return results


def list_recycle(base_dir: str) -> list[dict]:
    """回收站里的条目（按时间倒序）。

    带 instance 字段的是「整个实例」：kind 为 java / bedrock，
    还原时要放回 versions / bedrock_versions，不能当成存档塞进 saves。
    """
    root = recycle_root(base_dir)
    out: list[dict] = []
    if not os.path.isdir(root):
        return out
    for bucket in sorted(os.listdir(root), reverse=True):
        bpath = os.path.join(root, bucket)
        if not os.path.isdir(bpath):
            continue
        try:
            names = os.listdir(bpath)
        except OSError:
            continue
        marker = read_instance_marker(bpath)
        for name in names:
            if name == INSTANCE_MARK:
                continue
            p = os.path.join(bpath, name)
            try:
                st = os.stat(p)
            except OSError:
                continue
            out.append({"name": name, "path": p, "bucket": bucket,
                        "is_dir": os.path.isdir(p), "size": dir_size(p) if os.path.isdir(p) else st.st_size,
                        "mtime": st.st_mtime, "instance": marker})
    return out


def mark_instance_bucket(bucket: str, kind: str, name: str = "") -> None:
    """标记这个回收站桶里放的是整个实例（java / bedrock）。"""
    if not bucket or not os.path.isdir(bucket):
        return
    try:
        with open(os.path.join(bucket, INSTANCE_MARK), "w", encoding="utf-8") as f:
            json.dump({"kind": kind, "name": name}, f, ensure_ascii=False)
    except OSError:
        pass


def read_instance_marker(bucket: str) -> dict:
    """读桶里的实例标记，没有就返回 {}。"""
    p = os.path.join(bucket or "", INSTANCE_MARK)
    if not bucket or not os.path.isfile(p):
        return {}
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def recycle_instance(path: str, base_dir: str, kind: str, name: str = "") -> dict:
    """把一整个实例目录移到回收站并打标记。返回 move_to_recycle 的结果项。"""
    res = move_to_recycle([path], base_dir)[0]
    if res.get("ok"):
        mark_instance_bucket(os.path.dirname(res["dst"]), kind, name)
    return res


def restore_from_recycle(entry: dict, dest_dir: str) -> str:
    """把回收站条目还原到 dest_dir，返回还原后的路径。"""
    src = entry.get("path") or ""
    if not os.path.exists(src):
        raise ContentError("回收站里已经没有这个文件了")
    ensure_dir(dest_dir)
    dst = unique_path(dest_dir, os.path.basename(src.rstrip("\\/")))
    try:
        shutil.move(src, dst)
    except (OSError, shutil.Error) as e:
        raise ContentError(f"还原失败：{e}") from e
    # 清掉空的桶目录
    bucket = os.path.dirname(src)
    try:
        if os.path.isdir(bucket) and not os.listdir(bucket):
            os.rmdir(bucket)
    except OSError:
        pass
    return dst


def purge_recycle_item(entry: dict) -> None:
    """彻底删除某一条回收站内容（用户明确要求时才用）。"""
    path = entry.get("path") or ""
    if not path or not os.path.exists(path):
        return
    try:
        if os.path.isdir(path):
            shutil.rmtree(path)
        else:
            os.remove(path)
    except OSError as e:
        raise ContentError(f"删除失败：{e}") from e
    bucket = os.path.dirname(path)
    try:
        if os.path.isdir(bucket) and not os.listdir(bucket):
            os.rmdir(bucket)
    except OSError:
        pass


# ---------------------------------------------------------------- 安全解压

def safe_extract(zip_path: str, dest: str, max_bytes: int = 4 * 1024 ** 3,
                 max_files: int = 50_000) -> int:
    """解压 zip 到 dest，防路径穿越 / 软链接 / 体积炸弹。返回文件数。"""
    ensure_dir(dest)
    dest_abs = os.path.abspath(dest)
    total = 0
    count = 0
    try:
        with zipfile.ZipFile(zip_path) as zf:
            infos = zf.infolist()
            if len(infos) > max_files:
                raise ContentError(f"压缩包内文件太多（{len(infos)} 个），已中止")
            for info in infos:
                name = info.filename.replace("\\", "/")
                if not name or name.endswith("/"):
                    continue
                if name.startswith("/") or re.match(r"^[a-zA-Z]:", name):
                    raise ContentError(f"压缩包内含绝对路径，已中止：{name}")
                parts = [p for p in name.split("/") if p not in ("", ".")]
                if any(p == ".." for p in parts):
                    raise ContentError(f"压缩包试图写到目录外，已中止：{name}")
                mode = (info.external_attr >> 16) & 0o170000
                if mode == 0o120000:
                    raise ContentError(f"压缩包内含符号链接，已中止：{name}")
                total += max(0, info.file_size)
                if total > max_bytes:
                    raise ContentError("压缩包解压后体积过大，已中止")
                target = os.path.join(dest_abs, *parts)
                if os.path.commonpath([dest_abs, os.path.abspath(target)]) != dest_abs:
                    raise ContentError(f"压缩包路径越界，已中止：{name}")
                os.makedirs(os.path.dirname(target) or dest_abs, exist_ok=True)
                with zf.open(info) as src, open(target, "wb") as out:
                    shutil.copyfileobj(src, out, 1024 * 1024)
                count += 1
    except (zipfile.BadZipFile, OSError) as e:
        raise ContentError(f"压缩包无法解压：{e}") from e
    return count


# ---------------------------------------------------------------- 导入

def _zip_top_has_manifest(zip_path: str) -> bool:
    try:
        with zipfile.ZipFile(zip_path) as zf:
            return any(n.lower().strip("/").endswith("manifest.json") for n in zf.namelist()[:400])
    except (zipfile.BadZipFile, OSError):
        return False


def _copy_file(src: str, dest_dir: str) -> str:
    ensure_dir(dest_dir)
    target = unique_path(dest_dir, os.path.basename(src))
    try:
        shutil.copy2(src, target)
    except (OSError, shutil.Error) as e:
        raise ContentError(f"复制失败：{e}") from e
    return target


def _copy_dir(src: str, dest_dir: str) -> str:
    ensure_dir(dest_dir)
    target = unique_path(dest_dir, os.path.basename(src.rstrip("\\/")))
    try:
        shutil.copytree(src, target)
    except (OSError, shutil.Error) as e:
        raise ContentError(f"复制文件夹失败：{e}") from e
    return target


def import_items(srcs: list[str], dest_dir: str, platform: str, kind: str,
                 comj: str = "", log=None) -> list[dict]:
    """导入一批文件到内容目录。

    * 普通文件：按不覆盖规则复制；
    * .mcpack：解压成同名文件夹；
    * .mcaddon：拆成行为包和资源包，分别放进 comj 下的两个目录；
    * 文件夹：递归复制（仅允许 dirs=True 的类型）。
    """
    spec = kind_spec(platform, kind)
    results: list[dict] = []
    ensure_dir(dest_dir)

    for src in srcs:
        src = src or ""
        name = os.path.basename(src.rstrip("\\/"))
        try:
            if not os.path.exists(src):
                raise ContentError("文件不存在")
            low = name.lower()

            if os.path.isdir(src):
                if not spec["dirs"]:
                    raise ContentError(f"{spec['label']}只支持文件，不支持文件夹")
                target = _copy_dir(src, dest_dir)
                results.append({"ok": True, "name": os.path.basename(target),
                                "path": target, "error": ""})
                continue

            if low.endswith(".mcaddon"):
                got = import_addon(src, comj or os.path.dirname(dest_dir), log=log)
                if not got:
                    raise ContentError("压缩包里没有找到可用的包")
                for g in got:
                    results.append({"ok": True, "name": g, "path": "", "error": ""})
                continue

            if low.endswith(".mcpack") and platform == "bedrock" and kind != "worlds":
                stem = os.path.splitext(name)[0]
                target = unique_path(dest_dir, stem)
                safe_extract(src, target)
                results.append({"ok": True, "name": os.path.basename(target),
                                "path": target, "error": ""})
                continue

            if spec["exts"] and not low.endswith(tuple(spec["exts"])):
                raise ContentError(f"{spec['label']}只支持 {' / '.join(spec['exts'])}")
            target = _copy_file(src, dest_dir)
            results.append({"ok": True, "name": os.path.basename(target),
                            "path": target, "error": ""})
        except (ContentError, OSError) as e:
            results.append({"ok": False, "name": name, "path": "", "error": str(e)})
            if log:
                log(f"导入失败 {name}：{e}")
    return results


ADDON_FOLDERS = {"behavior": "behavior_packs", "resource": "resource_packs",
                 "skin": "skin_packs"}


def _pack_display_name(pkg_dir: str, fallback: str) -> str:
    """包目录名：优先 manifest 里的 header.name，取不到就用文件名，顺便洗掉非法字符。"""
    name = ""
    try:
        with open(os.path.join(pkg_dir, "manifest.json"), "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        name = str(((data.get("header") or {}).get("name")) or "").strip()
    except (OSError, ValueError):
        name = ""
    name = _BAD_CHARS.sub("_", name).strip(" .") or (fallback or "pack")
    return name[:64]


def normalize_pack_dir(pack_dir: str) -> str:
    """包解出来后 manifest 可能躺在一层子目录里（很多 .mcpack 都这样），把内容提上来。

    只在不破坏结构的前提下动手：根目录已经有 manifest 就什么都不做；
    只有一个子目录且有 manifest 才把它挪上来。
    """
    if not os.path.isdir(pack_dir) or os.path.isfile(os.path.join(pack_dir, "manifest.json")):
        return pack_dir
    try:
        subs = [n for n in os.listdir(pack_dir) if not n.startswith(".")]
    except OSError:
        return pack_dir
    if len(subs) != 1:
        return pack_dir
    inner = os.path.join(pack_dir, subs[0])
    if not os.path.isfile(os.path.join(inner, "manifest.json")):
        return pack_dir
    import tempfile
    holder = tempfile.mkdtemp(prefix="ml_hoist_")
    try:
        staged = os.path.join(holder, "pack")
        shutil.move(inner, staged)
        for name in os.listdir(pack_dir):       # 子目录之外剩下的零碎先清掉
            p = os.path.join(pack_dir, name)
            shutil.rmtree(p, ignore_errors=True) if os.path.isdir(p) else os.remove(p)
        for name in os.listdir(staged):
            shutil.move(os.path.join(staged, name), os.path.join(pack_dir, name))
    except (OSError, shutil.Error):
        return pack_dir
    finally:
        shutil.rmtree(holder, ignore_errors=True)
    return pack_dir


def _place_pack(pkg_dir: str, comj: str, fallback: str) -> str:
    """把已经解好的一个包目录放进 comj 下对应的分类目录，返回放好后的目录名。"""
    kind = _addon_kind(pkg_dir)
    dest_root = os.path.join(comj, ADDON_FOLDERS.get(kind, "resource_packs"))
    ensure_dir(dest_root)
    name = _pack_display_name(pkg_dir, fallback)
    target = unique_path(dest_root, name)
    shutil.copytree(pkg_dir, target)
    return os.path.basename(target)


def import_pack_dir(src: str, comj: str, log=None) -> list[str]:
    """直接导入一个「已经是包」的文件夹（拖进来的目录走这条）。"""
    if not os.path.isfile(os.path.join(src, "manifest.json")):
        raise ContentError("这个文件夹里没有 manifest.json，不是基岩的包")
    try:
        got = _place_pack(src, comj, os.path.basename(src.rstrip("\\/")) or "pack")
    except (ContentError, OSError, shutil.Error) as e:
        if log:
            log(f"附加包导入失败：{e}")
        raise ContentError(str(e)) from e
    if log:
        log(f"已导入附加包：{got}")
    return [got]


def import_addon(path: str, comj: str, log=None) -> list[str]:
    """导入 .mcpack / .mcaddon：解到临时目录，按 manifest 里的模块类型分发。

    皮肤包以前被当成资源包扔进 resource_packs，内容页「皮肤包」里永远看不到，
    这里按模块类型分开落盘（behavior / resource / skin）。
    """
    import tempfile

    imported: list[str] = []
    fallback = os.path.splitext(os.path.basename(path))[0]
    tmp = tempfile.mkdtemp(prefix="ml_addon_")
    try:
        safe_extract(path, tmp)
        # 顶层可能是包目录，也可能是散落的 manifest.json
        candidates: list[str] = []
        for root, dirs, files in os.walk(tmp):
            if "manifest.json" in [f.lower() for f in files]:
                candidates.append(root)
                dirs[:] = []  # 找到包根就不再往下找
        if not candidates and os.path.isfile(os.path.join(tmp, "manifest.json")):
            candidates.append(tmp)
        for pkg in candidates:
            imported.append(_place_pack(pkg, comj, fallback))
        if log and imported:
            log(f"已导入附加包：{'、'.join(imported)}")
    except (ContentError, OSError, shutil.Error) as e:
        if log:
            log(f"附加包导入失败：{e}")
        raise ContentError(str(e)) from e
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return imported


def skin_count(folder: str) -> int:
    """皮肤包里到底有几款皮肤（读 skins.json），读不到返回 0。"""
    p = os.path.join(folder, "skins.json")
    if not os.path.isfile(p):
        return 0
    try:
        with open(p, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        skins = data.get("skins") if isinstance(data, dict) else None
        return len(skins) if isinstance(skins, list) else 0
    except (OSError, ValueError):
        return 0


def pack_title(folder: str) -> str:
    """包在游戏里显示的名字（manifest 的 header.name），读不到返回空串。"""
    p = os.path.join(folder, "manifest.json")
    if not os.path.isfile(p):
        return ""
    try:
        with open(p, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        return str(((data.get("header") or {}).get("name")) or "").strip()
    except (OSError, ValueError, AttributeError):
        return ""


def _addon_kind(pkg_dir: str) -> str:
    """看 manifest.json 的 modules.type 决定是行为包、资源包还是皮肤包。"""
    import json
    try:
        with open(os.path.join(pkg_dir, "manifest.json"), "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        types = [str((m or {}).get("type") or "").lower() for m in (data.get("modules") or [])]
        if any("behavior" in t or "script" in t or "data" in t for t in types):
            return "behavior"
        if any("skin" in t for t in types):
            return "skin"
    except (OSError, ValueError):
        pass
    return "resource"


# ---------------------------------------------------------------- 统计

def summarize(items: list[dict]) -> dict:
    return {
        "count": len(items),
        "enabled": sum(1 for i in items if i.get("enabled")),
        "disabled": sum(1 for i in items if not i.get("enabled")),
        "size": sum(i.get("size") or 0 for i in items if (i.get("size") or 0) > 0),
    }
