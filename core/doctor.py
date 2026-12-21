"""启动前自检：本地几秒内跑完，找出「一启动就崩」的硬毛病，能修的直接修掉。

monkey 不用管网络：只看本地文件在不在、Java 对不对、内存给得夸不夸张。
修的文件走 `download.ensure_files`（sha1 校验 + 补全），修 Java 走 `jre.ensure`。
"""
from __future__ import annotations

import os

from . import meta, paths


def _physical_mb() -> int:
    if os.name != "nt":
        return 0
    try:
        import ctypes

        class MS(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

        st = MS()
        st.dwLength = ctypes.sizeof(MS)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
            return int(st.ullTotalPhys // 1048576)
    except Exception:  # noqa: BLE001
        pass
    return 0


def java_need(mc_dir: str, vid: str) -> int:
    """这个版本要的 Java 大版本：优先版本 JSON 的 javaVersion.majorVersion。"""
    from . import loaders

    try:
        merged = meta.merge_chain(meta.inheritance_chain(mc_dir, vid))
        got = (merged.get("javaVersion") or {}).get("majorVersion")
        if got:
            return int(got)
        return loaders.required_java(merged.get("id") or vid)
    except Exception:  # noqa: BLE001
        return loaders.required_java(vid)


def inspect(mc_dir: str, vid: str, settings: dict | None = None) -> dict:
    """返回 {"need": int, "missing": [...], "index_missing": bool, "notes": [...],
    "ok": bool, "kind": "version"|""}。只看本地，不联网。"""
    out = {"need": java_need(mc_dir, vid), "missing": [], "index_missing": False,
           "notes": [], "ok": True, "version_ok": True}
    try:
        seq = meta.inheritance_chain(mc_dir, vid)
        merged = meta.merge_chain(seq)
    except Exception as e:  # noqa: BLE001
        out["ok"] = False
        out["version_ok"] = False
        out["notes"].append(f"版本文件读不出来：{e}")
        return out

    # 版本 jar：继承链上每一层都得有，缺了客户端根本跑不起来
    for m in seq:
        if not ((m.get("downloads") or {}).get("client") or {}).get("url"):
            continue
        jar = os.path.join(paths.version_dir(mc_dir, m.get("id") or ""),
                           (m.get("id") or "") + ".jar")
        if not os.path.isfile(jar) or os.path.getsize(jar) < 1000:
            out["missing"].append({"path": jar, "what": f"{m.get('id')} 客户端 jar"})

    cp = meta.build_classpath(mc_dir, merged, {})
    for miss in cp.missing:
        out["missing"].append({"path": miss.get("path") or "",
                               "what": "库文件 " + os.path.basename(miss.get("path") or "")})

    index = merged.get("assetIndex") or {}
    index_id = index.get("id") or merged.get("assets")
    if index_id:
        ip = os.path.join(paths.assets_dir(mc_dir), "indexes", str(index_id) + ".json")
        if not os.path.isfile(ip):
            out["index_missing"] = True

    mem = int((settings or {}).get("memory_mb") or 0)
    phys = _physical_mb()
    if mem and phys and mem > phys * 0.8:
        out["notes"].append(f"内存给了 {mem} MB，物理内存只有 {phys} MB，容易卡死或 OOM")

    if out["missing"] or out["index_missing"]:
        out["ok"] = False
    return out


def summary(info: dict) -> str:
    """一行话，给日志和状态栏用。"""
    bits = []
    if not info.get("version_ok", True):
        bits.append("版本文件缺失")
    if info.get("missing"):
        bits.append(f"缺 {len(info['missing'])} 个文件")
    if info.get("index_missing"):
        bits.append("缺资源索引")
    if info.get("need"):
        bits.append(f"要 Java {info['need']}")
    return " · ".join(bits)
