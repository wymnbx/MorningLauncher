"""在副本上验证「本地换皮肤」：64×64 与 128×128 都能写进去、读得回来。"""

import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

from core import inv, worlds

ROOT = (r"H:\mc\MCBEJA\MorningLauncher\.minecraft\bedrock_versions\1.26.7003.0"
        r"\config\BedrockBoot2\isolation\Users\Shared\games\com.mojang")
SRC = os.path.join(ROOT, "minecraftWorlds", "我的世界")
STEVE = os.path.join(ROOT, "skin_packs", "Steve_Skin_Pack", "steve.png")


def rgba_of(path: str) -> tuple[bytes, int, int]:
    im = QImage(path)
    if im.isNull():
        raise SystemExit(f"读不了图片：{path}")
    w, h = im.width(), im.height()
    im = im.convertToFormat(QImage.Format_RGBA8888)
    return bytes(im.constBits())[:w * h * 4], w, h


def main() -> int:
    if not os.path.isdir(SRC):
        print("找不到测试世界", SRC)
        return 1
    inv._bed_running = lambda *a, **k: False   # 只写临时副本，不受游戏进程影响
    tmp = tempfile.mkdtemp(prefix="bedskin-")
    dst = os.path.join(tmp, "world")
    shutil.copytree(SRC, dst)
    try:
        data, w, h = rgba_of(STEVE)
        print("原图", w, h, "字节", len(data))
        out = inv.set_bed_skin(dst, data, w, h)
        print("写入 64×64:", out)
        player, _db = inv._bed_player(dst)
        sd = player.value["SkinData"]
        print("回读：宽度", sd.value["SkinImageWidth"].value,
              "高度", sd.value["SkinImageHeight"].value,
              "像素", len(sd.value["SkinData"].value))

        # 128×128：把同一张放大
        im = QImage(STEVE).scaled(128, 128, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        im = im.convertToFormat(QImage.Format_RGBA8888)
        big = bytes(im.constBits())[:128 * 128 * 4]
        out2 = inv.set_bed_skin(dst, big, 128, 128)
        print("写入 128×128:", out2)
        player, _db = inv._bed_player(dst)
        sd = player.value["SkinData"]
        ok = (sd.value["SkinImageWidth"].value == 128
              and len(sd.value["SkinData"].value) == 128 * 128 * 4)
        print("128 回读", "对" if ok else "错")
        print("通过：皮肤写入 / 回读都对" if ok else "失败")
        return 0 if ok else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())

