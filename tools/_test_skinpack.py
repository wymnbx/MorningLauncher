"""自检：皮肤包生成（结构、lang、图标、坏 PNG 拒绝、读回）。

跑法：py -3 tools\\_test_skinpack.py
"""
import json
import os
import sys
import tempfile
import zipfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from core import skin as skinmod          # noqa: E402
from core import skinpack as SP           # noqa: E402

FAIL = []
OKS = []


def ck(name, ok, info=""):
    print(("  OK   " if ok else "  FAIL ") + name + (("  " + str(info)) if info else ""))
    (OKS if ok else FAIL).append(name)


def make_skin(path: str, w=64, h=64, tint=(200, 120, 90)) -> str:
    """刷一张能用的皮肤：上半身一块色，脸的位置画点区别，帽子层留透明。"""
    rows = []
    for y in range(h):
        line = []
        for x in range(w):
            if y < 16:
                line.append((30, 30, 40, 255))          # 头发/头
            elif y < 32:
                line.append((tint[0], tint[1], tint[2], 255))
            else:
                line.append((60, 90, 200, 255))
        rows.append(line)
    for y in range(8, 16):                               # 脸：眼睛
        for x in (9, 14):
            rows[y][x] = (255, 255, 255, 255)
    if w >= 64 and h >= 64:
        for y in range(8, 11):                           # 帽子层：只盖住额头上三行
            for x in range(8, 16):
                rows[y][40 + x - 8] = (10, 200, 200, 140)
    SP.write_png(path, w, h, rows)
    return path


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="ml_sp_")
    a = make_skin(os.path.join(tmp, "小红.png"), tint=(210, 90, 90))
    b = make_skin(os.path.join(tmp, "蓝.png"), tint=(80, 120, 220))

    # --- PNG 检查
    ck("64×64 皮肤通过检查", SP.check_png(a)["ok"], SP.check_png(a))
    small = os.path.join(tmp, "bad.png")
    SP.write_png(small, 16, 16, [[(1, 2, 3, 255)] * 16 for _ in range(16)])
    ck("16×16 被拒绝", not SP.check_png(small)["ok"], SP.check_png(small)["msg"])
    ck("不存在的文件被拒绝", not SP.check_png(os.path.join(tmp, "nope.png"))["ok"])

    # --- 生成
    out = os.path.join(tmp, "t.mcpack")
    res = SP.build("我的第一包", [{"name": "小红", "png": a},
                                  {"name": "小蓝", "png": b}], out)
    ck("生成成功", res["ok"] and os.path.isfile(out), res.get("size"))
    ck("自动补 .mcpack 后缀", SP.build("x", [{"png": a}], os.path.join(tmp, "noext"))["path"]
       .lower().endswith(".mcpack"))

    with zipfile.ZipFile(out) as z:
        names = set(z.namelist())
        man = json.loads(z.read("manifest.json").decode("utf-8"))
        sk = json.loads(z.read("skins.json").decode("utf-8"))
        lang = z.read("texts/zh_CN.lang").decode("utf-8")
        en = z.read("texts/en_US.lang").decode("utf-8")
        icon = z.read("pack_icon.png") if "pack_icon.png" in names else b""

    ck("manifest 的模块类型是 skin_pack",
       [m["type"] for m in man["modules"]] == ["skin_pack"], man["modules"])
    ck("header 带名字/uuid/版本",
       man["header"]["name"] == "我的第一包" and len(man["header"]["uuid"]) == 36
       and man["header"]["version"] == [1, 0, 0], man["header"])
    ck("两个皮肤都进了 skins.json", len(sk["skins"]) == 2, sk["skins"])
    ck("geometry 是 humanoid.custom",
       all(s["geometry"] == "geometry.humanoid.custom" for s in sk["skins"]))
    ck("贴图文件都在包里",
       {"skin_1.png", "skin_2.png"} <= names, sorted(n for n in names if n.endswith(".png")))
    ck("中文名写进 zh_CN.lang",
       "skin.skin_pack.skin_1=小红" in lang and "skin.skin_pack.skin_2=小蓝", lang.strip())
    ck("包名写进 lang", "skinpack.skin_pack=我的第一包" in lang)
    ck("en_US.lang 也有（英文设备不掉字）", en == lang)
    ck("图标是 64×64 PNG", icon[:8] == b"\x89PNG\r\n\x1a\n" and len(icon) > 100, len(icon))

    # --- 读回
    back = SP.read_pack(out)
    ck("读回包名", back["pack"] == "我的第一包", back["pack"])
    ck("读回模块类型", back["modules"] == ["skin_pack"], back["modules"])
    ck("读回皮肤数", len(back["skins"]) == 2)

    # --- 名字留空的兜底
    res2 = SP.build("", [{"name": "", "png": a}], os.path.join(tmp, "auto.mcpack"))
    with zipfile.ZipFile(res2["path"]) as z:
        man2 = json.loads(z.read("manifest.json").decode("utf-8"))
        sk2 = json.loads(z.read("skins.json").decode("utf-8"))
    ck("包名留空有默认值", man2["header"]["name"] == "我的皮肤包", man2["header"]["name"])
    ck("皮肤名留空就用文件名", res2["skins"] == ["小红"], res2["skins"])

    # --- 不该生成的情况
    try:
        SP.build("坏包", [{"name": "小图", "png": small}], os.path.join(tmp, "bad.mcpack"))
        ck("坏尺寸不给生成", False)
    except SP.SkinPackError as e:
        ck("坏尺寸不给生成", "尺寸" in str(e), str(e))
    try:
        SP.build("空包", [], os.path.join(tmp, "empty.mcpack"))
        ck("一张都没有不给生成", False)
    except SP.SkinPackError as e:
        ck("一张都没有不给生成", "至少" in str(e), str(e))

    # --- 64×32 旧皮肤也能进包
    legacy = make_skin(os.path.join(tmp, "legacy.png"), 64, 32)
    r3 = SP.build("旧皮肤", [{"name": "旧版", "png": legacy}],
                  os.path.join(tmp, "legacy.mcpack"))
    ck("64×32 旧皮肤能打包", r3["ok"] and r3["count"] == 1)

    # --- 脸图标不是纯色（说明真的取了头）
    grid = SP.face_icon(a, 64)
    ck("脸图标 64×64", grid is not None and len(grid) == 64 and len(grid[0]) == 64)
    colors = {px[:3] for line in grid for px in line}
    ck("脸图标有多种颜色（真的取了头部）", len(colors) >= 3, len(colors))

    print("\n结果：通过 %d 项，失败 %d 项" % (len(OKS), len(FAIL)))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
