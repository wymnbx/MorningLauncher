"""配置读写（config.json 与程序同目录，便于随身携带）。"""
from __future__ import annotations

import copy
import json
import os
import threading

from . import paths

CONFIG_NAME = "config.json"
_SAVE_LOCK = threading.RLock()

DEFAULTS = {
    # 当前平台：java / bedrock（顶部那个双端切换的记忆，重启后不再跳回 Java）
    "platform": "java",
    "mc_dir": "",
    "java_path": "",
    "memory_mb": 4096,
    "window_width": 1024,
    "window_height": 640,
    "fullscreen": False,
    "download_source": "bmclapi",
    "extra_jvm_args": "",
    "extra_game_args": "",
    "current_account": "",
    "bedrock_offline": True,
    # 基岩版启动时是否把实例里的 DLL 模组注入游戏进程
    "bedrock_inject": True,
    "bedrock_data_external": True,
    "bedrock_isolate": True,
    # 基岩版按实例的版本隔离开关：{规范化实例路径: True/False}；没记过的沿用 bedrock_isolate
    "bedrock_isolation": {},
    "accounts": [],
    "last_version": "",
    # 实例（版本）级设置：{版本名: {alias, memory_mb, jvm_args, java_path, isolated, notes}}
    "version_settings": {},
    "last_instance": "",
    # 1.3.0 一次性迁移标记：老实例默认切到隔离，之后尊重用户手动开关
    "isolate_default_v1": False,
    # 内容页每个平台上次停留的页签
    "content_tab": {},
    "bedrock_dir": "",
    "bedrock_aumid": "",
    "bedrock_auto_detect": True,
    # 手动指定的基岩版数据目录（.../games/com.mojang），留空自动找
    "bedrock_comj": "",
    # 启动器自己的 .minecraft 根目录（Java 放 java_versions、基岩放 bedrock_versions），空=程序目录下 .minecraft
    "mc_root": "",
    "use_managed_root": True,
    "bedrock_versions_dir": "",
    "ms_client_id": "00000000402b5328",
    "fetch_all_assets": False,
    "curseforge_key": "",
    # 默认走 MCIM 镜像：开箱即可检索 CurseForge（含基岩专区），不必自己申请 Key
    "curseforge_base": "https://mod.mcimirror.top/curseforge/v1",
    "translate_desc": True,
    "translate_backend": "auto",
    # 外观：主题色、背景色、背景图（空=纯色背景）、背景图暗化程度 0-90
    "accent": "#f0902e",
    # 深/浅色模式；bg_color 留空表示跟随模式默认底色。默认浅色。
    "theme_mode": "light",
    "bg_color": "",
    "bg_image": "",
    "bg_dim": 45,
    # 页面玻璃：off / semi / full；glass_alpha 是壁纸透出的百分比（10-90）
    "glass_mode": "semi",
    "glass_alpha": 45,
    # 卡片圆角（像素），0 = 直角
    "glass_radius": 14,
    # 换页转场：开关 + 时长（毫秒，0 = 关掉，直接硬切）
    "ui_anim": True,
    "ui_anim_ms": 190,
    # 界面自定义：侧边栏方位/宽度/字号，以及可自由摆放的按钮
    "ui": {"sidebar_side": "left", "sidebar_width": 88, "nav_font": 9},
    "custom_buttons": [],
    # 设置页上次停留的分类（java / bedrock / download / personalize / other）
    "settings_cat": "java",
    # 启动时自动从 GitHub Releases 检查新版本
    "auto_check_update": True,
}


class Config:
    def __init__(self, path: str | None = None):
        self.path = path or os.path.join(paths.app_dir(), CONFIG_NAME)
        self.data = copy.deepcopy(DEFAULTS)
        self.load()

    def load(self) -> None:
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                for k, v in raw.items():
                    if k in DEFAULTS:
                        self.data[k] = v
        except (OSError, ValueError):
            pass

    def save(self) -> None:
        """原子写入：先写临时文件再替换，避免后台线程和界面同时写坏 config.json。"""
        with _SAVE_LOCK:
            tmp = self.path + ".tmp"
            try:
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(self.data, f, ensure_ascii=False, indent=2)
                os.replace(tmp, self.path)
            except OSError:
                try:
                    if os.path.exists(tmp):
                        os.remove(tmp)
                except OSError:
                    pass

    def get(self, key, default=None):
        return self.data.get(key, DEFAULTS.get(key, default))

    def set(self, key, value, save: bool = True) -> None:
        self.data[key] = value
        if save:
            self.save()

    @property
    def mc_dir(self) -> str:
        d = (self.get("mc_dir") or "").strip()
        return d if d else paths.default_mc_dir()
