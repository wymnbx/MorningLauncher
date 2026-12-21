"""拖进来的东西是什么：只看文件名和包里的几个标志文件，不下全量解压。

认得的 kind 跟下载页/内容页共用一套：
    mcaddon  基岩附加包 / 资源包 / 皮肤包（.mcpack .mcaddon，或含 manifest.json 的 zip）
    world    存档（.mcworld，或含 level.dat 的 zip/目录）
    mod      Java 模组（.jar）
    resourcepack / shader   Java 资源包 / 光影（含 pack.mcmeta 的 zip 或目录）
    modpack  整合包（.mrpack，或含 modrinth.index.json 的 zip）
    unknown  不认识
"""
import json
import os
import zipfile

ADDON_EXT = (".mcaddon", ".mcpack")
WORLD_EXT = (".mcworld",)
MODPACK_EXT = (".mrpack",)


def _zip_names(path: str, limit: int = 4000) -> list[str]:
    out: list[str] = []
    try:
        with zipfile.ZipFile(path) as zf:
            for n in zf.namelist()[:limit]:
                out.append(n.replace("\\", "/"))
    except (OSError, zipfile.BadZipFile):
        return []
    return out


def _has(names: list[str], target: str) -> bool:
    """zip 里有没有 target —— 允许套一层目录。"""
    target = target.lower()
    for n in names:
        low = n.lower().lstrip("/")
        if low == target or low.endswith("/" + target) and low.count("/") == 1:
            return True
    return False


def _has_dir(names: list[str], folder: str) -> bool:
    folder = folder.lower().rstrip("/")
    for n in names:
        low = n.lower().lstrip("/")
        if low.startswith(folder + "/") or ("/" + folder + "/") in low:
            return True
    return False


def _detect_zip(path: str) -> tuple[str, str]:
    names = _zip_names(path)
    if not names:
        return "unknown", "这个压缩包读不出来（可能下坏了）"
    low = [n.lower() for n in names]
    if any(n.endswith("modrinth.index.json") for n in low):
        return "modpack", "Modrinth 整合包"
    if _has(names, "manifest.json") and not _has(names, "pack.mcmeta"):
        kind = _bedrock_kind(path, names)
        return "mcaddon", f"基岩{kind}"
    if _has(names, "pack.mcmeta"):
        if _has_dir(names, "shaders"):
            return "shader", "Java 光影包"
        return "resourcepack", "Java 资源包"
    if _has(names, "level.dat"):
        return "world", "存档"
    if _has(names, "manifest.json"):
        return "mcaddon", "基岩包"
    return "unknown", "压缩包里找不到 manifest.json / pack.mcmeta / level.dat"


def _bedrock_kind(path: str, names: list[str]) -> str:
    """从 zip 里的 manifest.json 读模块类型，只为了在日志里说人话。"""
    try:
        with zipfile.ZipFile(path) as zf:
            key = next((n for n in zf.namelist()
                        if n.replace("\\", "/").lower().endswith("manifest.json")), "")
            if not key:
                return "包"
            data = json.loads(zf.read(key).decode("utf-8-sig"))
        types = [str((m or {}).get("type") or "").lower() for m in (data.get("modules") or [])]
        if any("skin" in t for t in types):
            return "皮肤包"
        if any("behavior" in t or "script" in t or "data" in t for t in types):
            return "行为包"
        if any("resources" in t or "resource" in t for t in types):
            return "资源包"
    except (OSError, ValueError, KeyError, zipfile.BadZipFile):
        pass
    return "包"


def _detect_dir(path: str) -> tuple[str, str]:
    if os.path.isfile(os.path.join(path, "manifest.json")):
        return "mcaddon", "基岩包（文件夹）"
    if os.path.isfile(os.path.join(path, "pack.mcmeta")):
        if os.path.isdir(os.path.join(path, "shaders")):
            return "shader", "Java 光影包（文件夹）"
        return "resourcepack", "Java 资源包（文件夹）"
    if os.path.isfile(os.path.join(path, "level.dat")):
        return "world", "存档（文件夹）"
    return "unknown", "这个文件夹不像 Minecraft 内容"


def quick_label(path: str) -> str:
    """拖进来时先只按后缀报个名字（不看 zip 内容，免得大包卡住拖动）。"""
    low = str(path).lower()
    if os.path.isdir(path):
        return "文件夹"
    if low.endswith(ADDON_EXT):
        return "基岩包"
    if low.endswith(WORLD_EXT):
        return "存档"
    if low.endswith(MODPACK_EXT):
        return "整合包"
    if low.endswith(".jar"):
        return "模组"
    if low.endswith(".zip"):
        return "压缩包"
    return "文件"


def detect(path: str) -> tuple[str, str]:
    """→ (kind, 人话说明)。"""
    if not path or not os.path.exists(path):
        return "unknown", "文件不见了"
    if os.path.isdir(path):
        return _detect_dir(path)
    low = path.lower()
    if low.endswith(ADDON_EXT):
        return "mcaddon", "基岩" + _bedrock_kind(path, _zip_names(path, 200))
    if low.endswith(WORLD_EXT):
        return "world", "存档"
    if low.endswith(MODPACK_EXT):
        return "modpack", "整合包（Modrinth）"
    if low.endswith(".jar"):
        return "mod", "Java 模组"
    if low.endswith(".zip"):
        return _detect_zip(path)
    return "unknown", "不认识这种文件"
