# NEXT · 从这继续

> 2026-12-13 中午更新。代码全部落盘在 `H:\mc\MCBEJA\MorningLauncher`，
> `uiqt\app.py` / `core\bedrock.py` 编译通过，冒烟测试 32 项全过。

## 2026-12-26 · Forge 版实时编辑模组

- 新建 `F:\MOD\ForgeLiveEdit`（Forge MDK 26.4-67.0.4 + ForgeGradle 7.0.17），
  同一个包名 `com.morninglauncher.liveedit`，`LiveEditServer` 直接复用（Mojmap 两边一致）。
- 入口 `LiveEditForge`：`@Mod("ml_liveedit")`，构造里挂
  `ServerStartedEvent.BUS` / `ServerStoppingEvent.BUS` / `TickEvent.ServerTickEvent.Post.BUS` /
  `RegisterCommandsEvent.BUS`；`/mllive status|stop` 与 Fabric 版同款。
- 首次构建要跑 mcmaven 反编译 MC，7 分钟；之后增量 14 秒。踩坑：把 Fabric 版的
  `ServerTickEvents` import 和 `start()` 里那句 tick 注册带过来了，删掉才过。
- 产物 `ml_liveedit-1.0.0.jar`（9,396 B），已装到
  `.minecraft\java_versions\26.4-forge-67.0.4\mods\`。
- Quilt 不用另做（兼容 Fabric 模组）；NeoForge 的 maven 连不上，暂缺。

## 2026-12-25 · v1.0.1：地图编辑器能直接改正在跑的世界

**改动**：

- 地图编辑器换成**原版贴图**：新增 `core/textures.py`，从游戏 jar 的
  `assets/minecraft/textures/block/*.png` 抽图（26.4 的 jar 里有 1322 张）。新版草、树叶、
  水、红石线这些是灰阶图，靠 `MapView._tint()` 按生物群系/方块乘色（草 124,189,89、水
  63,118,228、红石线 200,34,34），红石线这才显示成红色细条而不是一整块纯色。
- **普通模式 / 俯视模式**：画布右上角互斥小框。普通模式只看当前 Y 层，空格子会把下面最近的
  一块压暗透出来；俯视模式从天上往下看，画笔/吸管作用于那一列最上面一块，选区与填充作用于
  整根柱子。底图有帧缓存（平移 3 ms、缩放 16 ms 一帧）。
- **吸管**：候选表扩充 + 找不到时兜底，不再「吸什么都是石头」；方块名加中文
  （`_CN_WORDS` + `block_cn` 贪心拼词）。
- **Java 版刷档（新）**：自制 Fabric 模组 `ml_liveedit`（`F:\MOD\JavaLiveEdit`）。进了世界在
  `127.0.0.1:25588` 只收本机连接，编辑器点「应用到游戏」→ `core/liveedit.py` 按 y 从低到高
  发 `BATCH n` + `SET x y z minecraft:xxx`，模组每 tick 最多写 6000 格（`setBlock(...,3)`）。
  **不用退世界、不用保存、不用重进**，退出世界时游戏自己存盘。游戏里 `/mllive status` 看计数。
  依赖 Fabric API，jar 放 `.minecraft\java_versions\fabric-loader-0.20.1-26.4\mods\`。
- **基岩版刷档**：`core/mcfunc.py` 生成 `behavior_packs/ml_bridge` 与
  `functions/ml/applyN.mcfunction`，`core/winkey.py` 抢前台 + 摘输入法后敲 `/reload` 与
  `/function ml/applyN`（失败会降级成提示手动执行）。
- 底栏版本号不再硬编码（之前写死 `v1.4.0`），统一读 `core/update.py` 的 `APP_VERSION`。
- `version_info.txt`：1.0.0.0 → 1.0.1.0。
- 自检：`tools/_test_liveedit.py` 8 项、`_test_mcfunc.py` 21 项、`_test_apply.py` 12 项、
  `_test_mapedit_ui.py` 103 项，全过。
- 已重新打包：`MorningLauncher.exe`（50,505,897 B / MD5 `6F014D48D6BE324AD01C57F69434282D`）。

**注意**：Java 版实时刷档需要 26.4 + Fabric + 本模组，且必须**已经进入世界**（主菜单时端口不开）。

## 2026-12-21 · 图标换成太阳

- `assets/icon.png`（1024×1024，四角透明）与 `assets/icon.ico`（16–256 多尺寸）重新生成为
  「左上→右下渐变的浅蓝天空 + 少许白云 + 正中间一枚橙红渐变圆盘太阳（无光芒射线）」，替代原来的草方块。
- `uiqt/app.py`：新增 `ML._asset_path()`（源码运行找项目目录，PyInstaller 打包后找 `sys._MEIPASS`）；
  `__init__` 里 `setWindowIcon(QIcon(assets/icon.png))`，顶栏左侧 logo 从文字「ML」换成 36px 太阳图标。
- 重新打包：`MorningLauncher.exe`（47.2 MB，22:45）、`MorningLauncher-exe.zip`（50.5 MB）；
  已用 `ExtractAssociatedIcon` 核对 exe 内嵌图标就是太阳。

## 2026-12-21 · v1.0.0：GitHub 自动检查更新 + 弹窗提示 + 一键更新

**改动**：

- 新增 `core/update.py`：`APP_VERSION = "1.0.0"`、`REPO = "wymnbx/MorningLauncher"`。
  `check()` 先走 `api.github.com/repos/<repo>/releases/latest`，失败换 `gh-proxy.com` 镜像，
  再不行用 `releases/latest` 的 302 跳转拿 tag 兜底（只有版本号）；仓库还没发过 Release 时
  当成「已是最新」而不是报错。`parse_ver` / `is_newer` 做版本比较（支持 `v` 前缀、多段）。
  `pick_asset` 优先挑 `MorningLauncher-exe.zip`，其次任意 `.zip` / `.exe`；`download_asset`
  带进度回调、直连失败自动走 gh-proxy；`extract_exe` 从 zip 里解出 `MorningLauncher.exe`；
  `apply_update` 把新 exe 暂存为同目录 `_update_new.exe` 并写 `_update.bat`（等当前进程退出
  → 最多 10 次尝试覆盖 exe → 重新启动 → 删掉自己）；`launch_bat` 无窗口拉起。
- `uiqt/app.py`：新增 `UpdateDialog(GlassDialog)`——标题「发现新版本 vX.Y.Z」、当前→最新版本、
  发布日期、可滚动的发布说明、进度条、「一键更新 / 打开发布页 / 稍后再说」三个按钮；
  下载失败可重试；不是 exe 运行时只提示已下载路径。
  顶栏新增 `btn_update`（发现新版本时显示橙色「新版本 vX.Y.Z」，点击重开更新窗）。
  `ML.__init__` 启动 1.8 秒后自动 `_check_update(False)`（受 `auto_check_update` 开关控制，
  `ML_QUIET=1` 的截图/测试环境不自动查）；`_on_upd_done` 有新版本直接弹窗 + 写日志 + 状态栏提示。
  设置 → 关于：显示 `版本：v1.0.0`，新增「检查更新」区块（状态文字、检查更新按钮、
  「启动启动器时自动检查更新」勾选框、打开发布页 / GitHub 仓库按钮）。
  窗口标题改为 `Morning Launcher v1.0.0 · Qt`。
- `core/config.py`：DEFAULTS 新增 `auto_check_update: True`。
- `version_info.txt`：1.3.1.0 → 1.0.0.0（filevers / prodvers / FileVersion / ProductVersion）。
- 测试：`%TEMP%\ml_upd_e2e.py` 用本地 HTTP 服务模拟附件，验证下载进度、解压、
  `apply_update` 写 bat、bat 覆盖替换全通过；offscreen 冒烟验证弹窗构造、失败重试路径、
  关于页；实测 `update.check()` 直连 api.github.com 0.67s 返回 404（当前还没发 Release）。
- 已重新打包：`MorningLauncher.exe`（46.5 MB）、`MorningLauncher-exe.zip`（48.9 MB，21:47）。

**注意**：一键更新自动替换只在「打包成 exe 运行」时生效（`sys.frozen`）；源码运行时
只下载到 `%TEMP%\MorningLauncher_update\` 并提示手动替换。发版时 Release 必须挂上
`MorningLauncher-exe.zip`（或任意含 `MorningLauncher.exe` 的 zip / 直接 exe）附件，
「一键更新」才有东西可下。

## 2026-12-21 · 基岩版版本隔离：实例页开关 + 地图编辑器/内容页按隔离找存档

**现象**：额外功能 → 地图编辑器，基岩版实例 `1.26.7003.0` 显示 0 个存档，路径是
`%APPDATA%\Minecraft Bedrock\Users\Shared\...`。原因是旧 `comj_dir(实例)` 在实例目录里找不到
com.mojang，就回落去走 `%APPDATA%` 的目录联接；而这两个联接是旧实例 `26.30` 留下的**悬空联接**
（`bedrock_versions\26.30` 早删了），`Minecraft Bedrock` 断链后翻到 `Minecraft Bedrock Preview`
的空目录。真实数据一直在实例自己的隔离目录里：
`bedrock_versions\1.26.7003.0\config\BedrockBoot2\isolation\Users\{Shared,9647…}\games\com.mojang\minecraftWorlds`
（Shared 2 个世界：我的世界、QiaMY-+16b8=；账号 1 个：kbiUmT8SvcU=，另两个缺 level.dat/db 的半成品）。

**改动**：

- `core/config.py`：新增配置键 `bedrock_isolation`（{规范化实例路径: bool}），按实例记隔离开关；
  没记过的沿用老的 `bedrock_isolate`（默认开）。
- `core/bedrock.py`：
  - `is_isolated(cfg, path)` / `set_isolated(cfg, path, on)`：按实例读写隔离开关；
  - `instance_data_roots` / `instance_comj_dirs` / `instance_comj_dir`：按开关直接算数据目录——
    隔离 → `<实例>\config\BedrockBoot2\isolation`（Users\Shared 优先、再各账号，最后 `games\com.mojang`）；
    不隔离 → `<根>\bedrock_data\Roaming\<名>`；实例自带 `data\com.mojang` 这类永远优先；都没数据时给「以后会在」的路径。
  - `prepare_data(inst, True)` 播种修复：联接断掉/指向已删实例时不再空手建空隔离目录，退回拿共享目录当种子复制；
    路径比较统一用 `_same_path`（normcase）。
- `core/mapsource.py`：`bedrock_sources(…, cfg=None)` 按实例隔离开关列来源，标签写明「（版本隔离）」「（共享存档）」
  并区分「共享空间 / 账号存档」两条；只列真有 `minecraftWorlds` 的 com.mojang；「启动器数据目录」条目改成
  「共享数据目录（不隔离）」，空壳目录（预览版残留）不再塞进列表；`count` 改 `world_count()`（带 level.dat 或 db 的
  才算，全认不出时按子目录数），跟列表里真扫出来的一致。
- `uiqt/app.py`：基岩实例详情加「版本隔离」开关（UWP 实例置灰并说明不支持）+「游戏数据」一行直接显示隔离/共享后的真实
  com.mojang；列表行/标题打「隔离」「实例隔离」标记；拨开关立刻 `prepare_data`（游戏在跑就只记设置，下次启动生效）；
  启动、内容页、拖拽导入、下载安装、实例统计、打开数据目录全部改走 `_bed_comj_of()`（按开关找），不再赌 %APPDATA% 联接。
- `uiqt/mapedit_page.py`：空目录提示补上版本隔离说明；当前目录计数用 `MS.world_count`。
- 真机已执行一次 `prepare_data(1.26.7003.0, True)` 把悬空联接修好（两个联接现在都指向当前实例的 isolation）。

**验证**：`tests/test_bedrock_isolation.py` 14/14、`tools/_test_mapsource.py` 24/24、`tests/test_instances.py` 54/54、
`tools/_test_inst_bed.py` 全过（新增 10 项：隔离开关默认开/写配置/状态栏/列表标记/内容页 隔离↔共享 路径、裸实例两种路径）；
`_test_mapedit` 175、`_test_mapedit_ui` 103、`_test_mapedit_3d` 67、`_test_mapedit_26` 22、`_test_voxel3d` 86、
`_test_extras_ui` 30、`_test_content_inst`、`test_worlds` 39 全绿。
真窗口 `tools/_shot_bediso.py` → `uiqt/iso1.png`（实例页：实例隔离标记、版本隔离开关、游戏数据 = isolation 路径）、
`uiqt/iso2.png`（地图编辑器：默认选中「1.26.7003.0（版本隔离） · 2 个存档」，列表里 我的世界 / 我的项目）。

## 2026-12-21 · 修「3D 和 2D 场景是反的」：3D 相机基向量左右镜像

用户把 3D 压到俯视（朝向 266° / 俯角 89°）和 2D 同一个 Y 层对照：东西方向反了，整幅 3D 是镜像的。

- 根因：`core/voxel3d.py` `Camera.basis()` 里屏幕右向量写成了 `R = (sy, 0, -cy)`（= U × F，左手系），
  相对正确值差一个负号 → `R × U = F`，投影把画面左右镜像了。随机地形看不出来，和 2D 地图一对照就露馅；
  俯视时无论 yaw 取什么，都不可能同时做到「东在右、北在上」。
- 修：`R = (-sy, 0, cy)`（= F × U，右手系）。改完后 yaw 270° / 俯角 89° 的 3D 俯视和 2D 完全同向：
  +x（东）在屏幕右、−z（北）在上（并排离屏对比 `orient_both.png` 已验证：水湾 L 形、各处小岛位置一一对应）。
- 连带：`orbit()` 里 yaw 改成 `- dx * sens` —— 镜像被修掉后如果不反过来，右键往右拖画面会往左跑；
  改完保持原来的手感「右拖画面跟着鼠标往右走」（`pan` / `zoom_at` / `tex_matrix` / `pick` / 光标框都走同一套 basis，自动跟着对）。
- 自检：`_test_voxel3d.py` 82 → **86/86**（新增 4 条：右手系 R = F × U、俯视东在右、俯视北在上、右拖画面跟手往右）；
  `_test_mapedit_3d.py` 67/67、全量 13 套回归全过。真窗口 `uiqt\me3d1..4.png` 已重拍（默认 45°/38° 视角 = 旧图的水平镜像）。
- exe 已重打：`MorningLauncher.exe` 48,728,889 字节（2026-12-21 20:20:55）+ `MorningLauncher-exe.zip` 48,949,867 字节；冒烟启动正常。

## 2026-12-21 · 修「3D 渲染有问题」：不再粗采样糊块 + 3D 删除不再竖着挖穿

用户截图（基岩「我的世界」3D，删除工具 8 格）：红圈里的沙质阶梯 / 沙柱被画成一大坨粗墙粗柱，草地上还有几块大白洞。两处都修了：

- **不再粗采样糊块**（`core/voxel3d.py` `build_scene`）：
  - 以前列数一多（半径 96 → 193² 格 > 6000）就退成 **3 格粗采样**，1 格宽的沙柱 / 楼梯被抽成 3×3 的粗砖；
    现在**一格就是一格**：先按 1 格采高度场（3.7 万列也只 ~60ms），只在列数 > 16000 的大存档拉远时才整体退成 2 格
    （> 40000 才 3 格）；放大后半径变小、列数降下来自动回到 1 格；
  - 热路径本地化（直接算投影 / 深度，颜色按 (方块, 明暗) 缓存，去掉属性查找和多余函数调用）：基岩小存档 r=96 一次 50 → **30ms**；
    Java 26.4 大存档 r=96（37000+ 列 → 2 格）110–220ms、r=64 50ms、r=48 52ms；冷启动（首次建列段缓存）~3s，和以前一样；
  - HUD「步长 N 格」如实显示（正常都是 1 格）。
- **3D「删除」不再竖着挖穿**（`uiqt/mapedit_page.py` `MapView3D._place`）：
  - 原来删除走 `paint_face(..., "minecraft:air", radius, (0,0,0))`，法线 (0,0,0) 落进「法线沿 Z」分支，
    画笔 > 1 时竖着删出一条 15×15 竖片、一直挖到基岩，地面留下通到背景的大白洞（截图里那几块）；
  - 现在改成 `session.paint(x, z, y, "minecraft:air", radius)`：在**点中那一层**画水平圆，笔头多大删多大一圈，
    1 格笔头只删点中的那一格；下一层原样保留（离屏复现：8 格笔头删 100 格、全在同一 Y，下面泥土 / 基岩都在）。
- 自检：`_test_voxel3d.py` 77 → **82/82**（1 格宽沙柱顶面 / 侧壁都是 1×1、大场景自动退 2 格、近处保持 1 格）；
  `_test_mapedit_3d.py` 62 → **67/67**（3D 删除画笔 2：只删同一层、圆 13 格、下层石柱还在、圆外四角没误删、整笔能撤销）。
  全量回归 13 套全过（mapedit 175、mapedit_ui 103、mapedit_26 22、mapsource 24、extras_ui 30、core 40、nbt 27、worlds 39、worldedit 54、pc_ui 27、skinpack 24）。
  真窗口 3D 截图 `uiqt\me3d1..4.png` 已重拍（HUD「步长 1 格」、沙阶 / 沙柱一格一格）。
- exe 已重打：`MorningLauncher.exe` 48,725,789 字节（2026-12-21 20:03:58）+ `MorningLauncher-exe.zip` 48,946,603 字节；冒烟启动主窗口正常。

## 2026-12-21 · 地图编辑器 2D 视图「透出底下看得见的方块」

用户「2D 要可以显示底下看得见的」：以前 2D 按 Y 层切片，当前层是空气的格子只是空白底色（Y 设在半空时整张图白花花的）。

- `uiqt/mapedit_page.py`（`MapView`）：
  - 切片时若 `(x, y, z)` 是空气 → 往下找这一列最近的非空气方块显示出来；下探**到底**（不设固定层数上限），
    所以 Y 调到 200 也能看到 y≈64 的地表；
  - 透出来的颜色**压暗**以示「不是当前层」：`_dim_pair(block, depth)`，按差几层分 8 档（1 层 0.80 → 8 层及更远 0.45）；
  - 查找走 `MapView._see_below()`：先查 3D 那套 `session.column_segs()` 列段缓存（整列最高段；改动时
    `set_block` 会自动作废对应区块），命中就一次拿到地表；列段里没有（洞穴/截断）再一格一格往下扫到 `y_min`；
  - 显示结果按 `(id(session), Y, len(_undo), len(_redo), dim)` 缓存在 `self._below`：重画只查表（整屏 10–14ms）；
    自己画/删时 `_brush_at` 只清掉动过的那几列，撤销/重做/换维度/保存重载整表作废；
  - 悬停信息（`_on_hover`）在 2D 空气格上多一行「底下透出：方块 · Y …」；2D 提示语同步更新；
  - 只改显示：画笔 / 删除 / 选区 / 吸管 / 保存 仍作用在当前 Y 层。没生成的区块照旧是深色 void。
- 实测（880×610，offscreen 探针 `look2d.py`）：Java 26.4 大存档 Y=200 首画 46ms、再画 14ms；Y=80 首画 401ms
  （主要是 NBT 解析）再画 12ms；基岩超平坦 20–60ms / 10ms。
- 自检：`_test_mapedit_ui.py` 100 → **103/103**（透出的是有颜色的方块不是空白底色；比当前层同方块暗；
  悬停多出「底下透出…Y…」）。`_test_mapedit_3d.py` 62/62 不变。真窗口 `uiqt\me2.png` 已重拍。

## 2026-12-21 · 地图编辑器加「删除」工具（2D / 3D 都能直接删方块）

用户「要能删除方块」：以前只有 3D 里按住 Shift+左键才挖，2D 完全删不了、也没有可见的删除入口。现在：

- `uiqt/mapedit_page.py`：
  - 工具栏多一个 **「删除」** 按钮（顺序：画笔 / 删除 / 选区 / 吸管，`tool = "erase"`），2D、3D 通用；
  - 2D：点一下或拖动把**当前 Y 层**的方块删成空气（`paint(..., "minecraft:air", radius)`），画笔大小照样生效，
    悬停圆圈变红提示正在删；整段拖动算一笔，可 Ctrl+Z 一次撤回；
  - 3D：左键点中哪格删哪格（`paint_face(hit, "minecraft:air", radius, (0,0,0))`），按住拖动连删，光标框变红；
    原来的 Shift+左键快删保留；
  - 提示语、世界列表副标题、3D 类说明同步更新。
- 自检：`_test_mapedit_ui.py` 94 → **100/100**（2D 删除：切工具、点删变空气、进撤销栈、大笔头拖删 5 格、撤销整段回来）；
  `_test_mapedit_3d.py` 58 → **62/62**（3D 删除工具：能切过去、点删变空气、进撤销栈、能撤销回来）。
  其余回归不变（voxel3d 77、mapedit 175、mapedit_26 22、mapsource 24、extras_ui 30、core 40、nbt 27、worlds 39、worldedit 54、pc_ui 27、skinpack 24 全过）。

## 2026-12-21 · 地图编辑器 3D 渲染改成「尽量像原版 Minecraft」

用户一句「渲染尽量和我的世界一样」：原来的 3D 是「一根根竖柱」——每格地表往地下画 14 格厚的实心块，
水是一整块 14 格高的蓝色大方块，纯平色、没纹理。现在改成和原版看到的一样：

- `core/voxel3d.py`：`build_scene` 改成「高度场 + 只画露在外面的面」：
  - 每格只取**地表**那一个方块（花草/树苗/甘蔗这类 `DECOR` 薄片不算，往下压到脚下的实心方块）；
  - **顶面**按行合并同高同方块的一串；**侧壁**只在「本格比邻格高」时画那一截（`nh → h`），
    最上面 1 格用方块自己的侧面贴图（草方块 = 草+土），再往下换成「里面」的材质（草→土，`_SUB`）；
  - 采样范围外 / 没生成的区块边缘不画墙（像地图边一样断开，不再冒出一圈悬崖）；
  - 方向明暗照原版：顶 1.0、南北（±Z）0.8、东西（±X）0.6；原 `DEPTH_CAP = 14` 的竖柱子删了；
  - 面记录变成 `(depth, (r,g,b), pts, tex)`，`tex = (方块, "top"/"side", 平面 'y'/'x'/'z', 平面坐标, u0, v0, du, dv, 明暗)`
    （下标 0/1/2 没变，旧自检照旧能跑）；
  - 挤爆 `max_polys` 时改成**保近处**（`polys[-max_polys:]`；以前切掉的偏偏是近处、远处倒留着）；
  - 新 `tex_matrix(cam, plane, coord)` → `(m11, m12, m21, m22, dx, dy)`：贴图逻辑坐标（1 单位 = 1 像素，方块 = 16×16）→ 屏幕的仿射变换。
- 新 `core/blocktex.py`（纯计算、不读图片，exe 体积不涨）：`texture(block, face)` 现算 16×16 RGBA 像素贴图并全局缓存
  （52 张首算 28ms，之后纯查表 1µs）。石头/泥土/草（顶 / 侧）/沙/水（α=216 半透明）/熔岩/冰/雪/原木（竖纹 + 年轮）/木板/树叶/
  圆石/石砖/砖块/深板岩/基岩/玻璃（半透明）/砂岩/沙砾/矿石（石头底 + 矿点）/金属块（斜高光 + 倒角）/书架/TNT/南瓜/羊毛/混凝土……
  认不出的按基色加噪点。
- `uiqt/mapedit_page.py`（`MapView3D`）：每个面 `setTransform(tex_matrix)` + `fillRect(逻辑矩形, QBrush(贴图画刷))`——
  和原版一样把 16×16 贴图铺到面上（像素风，`SmoothPixmapTransform` 关，不糊）；明暗烘进画刷缓存 `(方块, 面, 明暗)`。
  性能：整张场景画进 `self._cache` 的 QPixmap，鼠标悬停只贴缓存（重画 1–4ms）；屏幕外的面直接跳过；
  **放大时采样半径跟着可见范围缩**（`radius = max(32, min(96, 屏/scale/2 + 24))`），放大后步长从 3 降到 2，反而更细；
  `resizeEvent` 尺寸没变就不重算。
- 实测（880×610）：我的项目 构建 31–38ms / 首画 1–2ms；我的世界（超平坦 51 区块）≈50ms；Java 26.4 大存档首次 ~3s 是解析 169 个区块的
  NBT（旧版同样要，和渲染无关），之后每帧 80ms（放大）～170ms（全图）；悬停重画 1–2ms。
- 自检：`tools\_test_voxel3d.py` 65 → **77/77**（新增「原版风渲染」12 条：贴图 16×16 RGBA / 确定性 / 草顶是绿的 /
  草侧草边在最上、下面是土 / 水半透明；`tex_matrix` 三个平面与 `cam.project` 严丝合缝；平地只有顶面、侧壁只有那格玻璃柱且
  高度 = 高差 7 格（不是 14）；每面 9 项贴图信息；明暗 1.0/0.8/0.6；花草不当地表；挖一格 → 坑壁露出来）。
  全量回归：`mapedit 175/175`、`mapedit_ui 94/94`、`mapedit_3d 58/58`、`mapedit_26 22/22`、`mapsource 24/24`、`extras_ui 30/30`、
  `test_core 40/40`、`test_nbt 27/27`、`test_worlds 39/39`、`test_worldedit 54/54`、`pc_ui 27/27`、`skinpack 24/24`。
- 截图：`uiqt\me3d2.png` / `me3d3.png`（我的项目 3D：草地台阶 + 草侧崖壁 + 水 + 树）、`me3d4.png`（切回 2D 照旧）
- 没动的：2D 俯视地图还是原来那套（1 像素 = 1 方块、按 Y 层切片），仍只用来画/改。

## 2026-12-21 · 基岩地图显示错位：子区块读成了 Java 的顺序（YZX）

用户截了基岩版「我的世界」（51 区块，超平坦）的地图：2D 是一排排白条、3D 是一堵堵 16 格高的「竖墙」。原因：

- 基岩 `SubChunkPrefix` 里 4096 格方块是 **XZY** 顺序：下标 = `(x<<8) | (z<<4) | y`（y 变化最快）；
  `BedSubChunk.get_block/set_block`、`BedChunk._idx` 却写成了 Java 的 `((y&15)<<8)|((z&15)<<4)|(x&15)` —— 把世界转了 90°，
  水平的地层变成竖直的墙。之前 3D 里看着「有点像地形」纯粹是转置后的巧合；保存也按同错顺序写回，
  游戏读起来同样是歪的（读了又写回还算自洽，所以自检没抓到）
- 修：三处下标改成 `x<<8 | z<<4 | y`；`BedChunk.section_spans` 的取列方式也跟着改（一列 = 从 `(x<<8)|(z<<4)` 起的连续 16 字节，
  返回下标仍是 `(z&15)*16 + (x&15)`，和 Java 那套接口不变）
- 新增回归断言（`tools\_test_mapedit.py`，168 → **175/175**）：
  - 按 XZY 手写子区块（不走被测编码器）：(5,1,3) 石头、(0,15,0) 泥土、(15,0,15) 草方块，解码必须一一对上；写回再读仍在原位
  - 真实存档（「我的项目」副本）：y=-64 必须 1024/1024 是基岩；地表高度至少 5 种（修前是一刀切在 16 的倍数边界）
- 修后实测：`我的项目` 地表 62~68、顶面是草/矮草/沙/水，y=-64 整层基岩；`我的世界`（超平坦）地表 -61 草方块，3D 是一片平地（243 面）
- exe 已重打（48.7 MB 字节数 48703520，2026-12-21 17:49）；真机验收：基岩版 → 我的世界 → 2D 一片绿、3D 平铺草地，
  切 2D/3D 不再跳平台。截图 `uiqt\me3d2.png`/`me3d3.png`（我的项目 3D）、`uiqt\fix_bed_flat2d.png`/`fix_bed_flat3d.png`（我的世界）
- 其它回归：`voxel3d 65/65`、`mapedit_ui 94/94`、`mapedit_3d 58/58`、`mapedit_26 22/22`、`mapsource 24/24`、`extras_ui 30/30`、
  `test_core 40/40`、`test_nbt 27/27`、`test_worlds 39/39`、`test_worldedit 54/54`、`pc_ui 27/27`、`skinpack 24/24`

## 2026-12-21 · 真机验收：26.4 存档打不开，两处兼容修掉

exe 里点「编辑地图 → 新的世界」报「这个存档的『主世界』还没有区块」。真实存档是 **Minecraft 26.4（`DataVersion=5136`）**，两处格式都变了：

- **目录布局**：不再是 `<存档>/region`，改成 `<存档>/dimensions/minecraft/overworld|the_nether|the_end/region`。
  `java_dim_dir()` 现在两种布局都认（`_has_mca()` 判存在：两边都有 mca 时优先新布局，都没有时返回老路径方便报错），
  `java_dim_available()` 同口径
- **调色板格式**：`block_states.palette` 的元素可能是 **TAG_String**（纯方块名）、也可能是 TAG_Compound 但键是
  `{"": "minecraft:deepslate"}`（无属性）或 `{"id": "minecraft:oak_fence", "properties": {...}}`；老的 `Name/Properties` 也没扔。
  新增 `_PAL_STRING / _PAL_NAME / _PAL_ID` + `_pal_style() / _pal_tag(entry, style)`：读的时候三种都认，
  **写回按原来的风格写**（`_JSection.pal_style`，`flush` 里按 style 选元素类型；`set_block` 新建节时继承同区块已有节的 style），
  不会把 26.x 的存档写成老结构
- 修完只读验证：1350 区块、中心地表 y=81、方块 `minecraft:grass_block`、`column_segs` 给出 `[(81, -64, 'minecraft:grass_block')]`
- 新 `tools\_test_mapedit_26.py`（**22/22**）：把真实存档复制到临时目录 → 读 → 地表上方放钻石块、深处 y=-33 放石头 → 保存
  → ① 直接解析写回的 `.mca`，确认那两节调色板仍是 26.x 格式（没有退化成 `Name`）且新方块名字在里面
  ② **没改过的 360 个区块字节完全一样**（整份重写只换改动那一个）③ 回读两块都在、区块数仍 1350
- 踩的坑：`MapSession.center()` 给的是**方块坐标**，测试里当区块坐标去算 Anvil 索引，结果读到了隔壁区块，
  假报「新方块不在调色板里」（`(cx>>4)&31` 才对）
- **exe 真机验收（已过）**：重打后进「额外功能 → 地图编辑器」，游戏下拉默认停在
  `fabric-loader-0.20.1-26.4（版本隔离）· 1 个存档`，存档目录是 `java_versions\fabric-loader-0.20.1-26.4\saves`；
  「新的世界」能打开（`Java 版 · 主世界 · 1350 个区块 · Y -64 ~ 319`），2D 出地表/水/沙，切 3D 出 7000 面森林河流；
  没改动时点「保存」只提示「还没有改动，不用保存」，不弹窗。截图 `uiqt\ex_map26_3d.png`
- 验收工具补充：`tools\_exe_grab.py` 的 `PrintWindow` 对这次打包的窗口会**永久阻塞**（点击脚本卡死），
  新写 `tools\_exe_ui.py`（屏幕 BitBlt 抓取）：`py -3 tools\_exe_ui.py <hwnd> step "x,y:等待;..."`
- 顺带：临时诊断脚本 `tools\_diag_*.py` 全部清掉

## 2026-12-21 · 地图编辑器：3D 视图 + 选哪个游戏的存档 + 维度

用户要 ① 列表里能选「哪个游戏的独立存档」（隔离实例要落到 `versions/<vid>/saves`，也要能选公共目录）
② 要 3D，选了 A 档（CPU 软渲染，不碰 OpenGL），**且 2D 必须保留**。

- 新 `core/mapsource.py`（纯标准库）：`java_sources` 第一条永远是公共 `saves`（不隔离的实例归到它的 `shared_vids`），
  其余每个隔离实例一条 `java:<vid>`；`bedrock_sources` 覆盖每个基岩实例 / 商店安装版（`Microsoft.MinecraftUWP_*` 与 `WindowsBeta_*`）/
  浅扫 `<mc>/bedrock_data` 里的 `minecraftWorlds`（真实路径埋 7 层，`MAX_DEPTH=8`、`MAX_VISITS=4000`）；
  `dims_for` Java 给 True/False，基岩给 None（未知，交给编辑器试载）
- 新 `core/voxel3d.py`（纯计算、不依赖 Qt）：`Camera` 正交投影（`project/ray/plane_point/orbit/pan/zoom_at(锚点不动)/look_at`）、
  `build_scene` 把地形压成竖柱（顶面 + 朝相机的两个侧面，同行同 key 横向合并，`(span/step)²>6000` 时退成 2/3/4 格粗采样）、
  `pick` 用 Amanatides-Woo DDA（跳过未生成格，实测基岩真实世界一次 1ms）、`paint_face` 按命中面法线在垂直平面里画圆
- `core/mapedit.py` 扩：`DIMS / dim_label / java_dim_dir / java_dim_available / bed_dim_id`；
  `JavaWorld/RJavaChunk` 按维度取 region；两个 `Chunk.section_spans(yi)` 把一节压成 256 列的实心段；
  基岩下界/末地子区块键是 14 字节（`<ii`+dim+tag+y），`encode_dirty` 带上 `world.dim`，`_bed_keep_key` 放宽到 13/14 字节；
  `MapSession` 加 `dim / set_dim(失败全字段回滚) / dim_available / column_segs / drop_cols / card_height / paint_face`；
  脏判断改成「撤销栈深度 vs `_saved_len`」→ **撤销回保存点自动变干净**；`card_height` 中心列是空的时候向外找一圈（不然 3D 相机一头扎到 y_min）
- `uiqt/mapedit_page.py`：列表页加「游戏」下拉（记住到 `cfg["mapedit_source"]`，启动器当前生效的目录排第一），
  编辑器加「维度」下拉 + 顶栏 2D / 3D 按钮（互斥，同一个 `QStackedWidget` 里切 `view` / `view3d`）；
  3D 下 Y 层 / 地面 / 选区 / 填充 / 替换禁用，提示语换成 3D 操作；`MapView3D` 左上角小字垫一层半透明底
- 3D 视觉：一开始把每列从地表一路画到 y_min，出来像「柱林」→ 改 `DEPTH_CAP = 14`，只画地表以下 14 格，
  变成 Amulet 那种一层起伏的地皮（面数不变，好看很多）
- 自检：`tools\_test_mapsource.py` 24/24、`tools\_test_voxel3d.py` 65/65（含三维度切换与 `set_dim` 回滚、基岩下界写回仍是 14 字节键）、
  `tools\_test_mapedit.py` 168/168、`tools\_test_mapedit_ui.py` 94/94（撤销回保存点那条按新语义改了断言）、
  新 `tools\_test_mapedit_3d.py` 58/58（游戏下拉切来源 / 维度标「（无）」并回滚 / 2D⇄3D / 3D 放方块·Shift 挖·右键转·中键移·滚轮缩放·R 复位·吸管 / build_scene 与 pick 耗时）
- 截图：`uiqt\me3d1.png`（列表 + 游戏下拉）、`me3d2.png`（3D 真实基岩地形）、`me3d3.png`（3D 里放了金块/钻石块、未保存标记）、`me3d4.png`(切回 2D 照旧)
- 踩过的坑：`__slots__` 的 `Camera` 忘了初始化 `_basis`；`_emit_box` 里 `fx/fz` 没解包；合成测试区块中心列可能是空气 →
  测试里先自己堆一根柱子再点；`_content_folders()["saves"]` 是启动器当前目录，必须并进来源列表才不影响原来那套注入测试

## 2026-12-20 · 额外功能 + 地图编辑器（类似 Amulet）

- 新增 `core/mapedit.py`（纯标准库）：
  - Java：`JavaRegion` / `JavaChunk` / `JavaWorld` 直接读写 `region/r.x.z.mca`。1.18+ 的 `sections[].block_states`、
    1.16–1.17 的 `Sections[].Palette/BlockStates`（按 long 对齐）、1.13–1.15（跨 long 打包）都认；
    区块压缩 gzip(1) / zlib(2) / 未压缩(3) / LZ4(4，自带块解码器) 与外部 `c.x.z.mcc` 都能读，保存后并回 `.mca`。
    没动过的区块按原压缩字节原样搬；改过的区块 zlib 重压、整区 temp + `os.replace` 原子替换；写前备份 `.mca.bak-时间`
  - 基岩：`BedWorld` 读 `db` 目录里主世界的 `SubChunkPrefix`(0x2F) / `Version`(0x2C) 记录（`bdb.records(keep=…)` 过滤），
    子区块版本 8/9、NBT 调色板（1.21.x，带方块名）和运行时 ID 调色板（老世界）都认；保存时**不碰旧日志**，
    用 `bdb.append_batch` 把改动的子区块写成一条新 WAL（`000004.log` 之类），存完 `bdb.read_log` 回读逐条核对；
    写前把整个 `db` 复制成 `db.bak-时间`；检测到基岩在运行（`inv._bed_running()`）就拒绝保存
  - `MapSession`：`get_block / set_block / paint(x,z,y,block,radius) / fill / replace / stroke_begin·end（拖拽合成一步撤销） / undo / redo / save`；
    Java 存档被游戏占用时（`worldedit.in_use`）拒绝保存；`center()` 取离包围盒中心最近的真实区块
  - `core/bdb.py` 上一轮预留的 `append_batch` 这次用上了，`tests/test_nbt.py` 27/27、`tests/test_core.py` 40/40 回归通过
- 新界面 `uiqt/mapedit_page.py`（`MapEditPage(win)`，接进 `ExtrasPage.FEATURES` 第三项 `mapedit`）：
  - 第 0 页世界列表：读 `win._content_folders()["saves"]`（Java 实例隔离 saves 或 `mc/saves`；基岩 `comj/minecraftWorlds`）用 `worlds.scan` 列卡片，点「编辑地图」进编辑器
  - 编辑器：`MapView(QWidget)` 自绘（1 格 1 像素的 `QImage` 按整数倍最近邻放大；空气 = 主题 `tone_inner` 平铺、未生成区块 = 深色 `#22252b`、真实方块用 `BLOCK_COLORS` + 棋盘微差）；
    左键三工具（画笔圆形笔头 1–9 格、拖动 Bresenham 连续画；选区拖矩形；吸管）、右键/中键平移、滚轮以光标为中心缩放（2–24 像素/格，一屏上限 220×150 格防卡）、
    Y 层 spin + 「地面」、当前方块搜索下拉 + 颜色块、被替换方块下拉、填充/替换/清除选区、撤销/重做（按钮禁用态用 `SoftBtn`）、保存；
    返回带守卫：有未保存改动时第一次点只提示并把按钮改成「放弃改动并返回」，再点才丢；切平台时干净就退列表、有改动就留在编辑器
  - 踩过的坑：视图在还没显示时 `center_on` 拿到的宽高是旧值 → 加 `_pending`，`resizeEvent` 时按真实尺寸重新居中；
    打开新世界时工具要重置回画笔；`_shot` 第一次截出来「空气底色带棋盘格」看着像透明背景 → 空气去掉棋盘、未生成区块改成固定深色
- 自检：`tools\_test_mapedit.py` 168 项全过（合成 Java 1.18/1.16/1.13 区域、各压缩类型、外部 mcc、新建 section、调色板扩容、损坏区块、基岩 v8/v9 合成子区块 + 真实存档副本读改存回读、坐标/颜色小工具）；
  `tools\_test_mapedit_ui.py` 94 项全过（列表→编辑器→三工具→填充/替换→撤销重做→保存→回读→主题→返回守卫→平台切换→打不开的世界）；
  `tools\_test_extras_ui.py` 30/30（列表改成 3 个功能）
- 截图：`uiqt\me1.png`（世界列表）、`uiqt\me2.png`（编辑器刚打开，真实基岩地形 Y=63）、`uiqt\me3.png`（选区 + 填充 24 格钻石块、未保存标记）
- 说明：`tools\_test_wym_page.py` 是「额外功能直接是 WymPage」那个年代的旧脚本，上一轮改壳后就过期了，本轮没动它

## 2026-12-20 · 额外功能页 = 先选功能再进 + 自己拼皮肤包

- 侧栏「额外功能」不再是直接进指令生成器：新壳 `uiqt/extras_page.py`（`ExtrasPage`）里
  `SmoothStack` 第 0 页是功能清单（两张大卡：指令生成器 / 皮肤包制作），点「进入」才建对应子页，
  子页上面一条 `← 功能列表` + 淡面包屑。加新功能 = 往 `ExtrasPage.FEATURES` 加一条 + `_ensure()` 里接一个类
- 子页按需创建（不点就不建），`apply_theme()` / `set_platform()` 由壳转发给已建好的子页，
  所以 `app.py` 里 `apply_all()`、`set_platform()` 那两处调用没改
- 新功能「皮肤包制作」：`core/skinpack.py`（纯标准库，manifest/skins.json/三语 lang/pack_icon 全自己写）
  + `uiqt/skinpack_page.py`（头像缩略图、每张皮肤单独起名、拖 PNG 直接加、生成 `.mcpack`、一键装进基岩版）
- 踩过的坑（都是界面层）：功能卡建好了忘了 `addWidget` 到列表布局 → 全叠在左上角；
  皮肤行没限高、列表底部没有 stretch → 三行被拉成一百多像素高。两处都修了并复测
- 自检：`tools\_test_skinpack.py` 24 项（核心）、`tools\_test_extras_ui.py` 30 项（列表/进出/加皮肤/生成/装进 com.mojang/主题/平台）
- 截图：`uiqt\ex1.png`（功能清单）、`uiqt\ex0.png`（指令生成器子页）、`uiqt\ex2.png`（皮肤包制作）
- exe 已重打覆盖，见根目录时间戳

## 2026-12-20 · 基岩联机 = PaperConnect，两处跟着顶栏平台走

- 联机页拆成壳（`PageShell` + `link_stack`）：Java → `LinkPage`（陶瓦），基岩 → `PaperPage`（PaperConnect）
- 「模组内容」上方的 Java/基岩 下拉跟顶栏联动；手点这个下拉等于切整个启动器的平台
- 修了一个真BUG：开完房界面还显示「联机码 —」「还没有房间」，空提示也不消失——
  根因是 `_render()` 用上一帧旧的 `_state`，且后台线程直接改控件；现在
  `_render()` 自己取最新 `P.status()`，开房/加房结果走 `Bus.pcDone` 信号回主线程（`_on_done`）
- 自检：`tools\_test_pc.py` 27 项、`tools\_test_pc_link.py` 11 项（真起两个 easytier-core）、
  `tools\_test_pc_ui.py` 27 项（联机页/模组内容跟平台、房主/房客渲染、跨线程回调）
- exe 已重打（20:05 那版），根目录 `MorningLauncher.exe` / `MorningLauncher-exe.zip` 覆盖完成
- 顺手删了 `.minecraft\paperconnect` 里的 `et.zip` 和两个 web 组件（省 79 MB，安装逻辑只挑 5 个文件）

## 2026-12-13 下午补的一轮

- 存档详情、回收站改成独立页（不再弹窗），列表点「详情」直接进页
- 存档缩略图 88 → 124，详情页 176；存档一页 4 项
- 基岩四标签=世界/行为包/资源包/皮肤包，切平台立刻刷新（`refresh_content_platform`）
- 附魔等级框上限 32767（原来 255），数量 127（基岩单字节硬上限）
- 内容页顶部提示行之前漏了 `addLayout`，现在「N 项 · 第 x/y 页」会显示
- 物品编辑改成浮窗（Qt.Tool 无边框），高度跟着附魔行数长，700 封顶后内部滚动，底栏固定
- 物品格子 104×78，只写中文名 + ×N + 「✦ N 条附魔」，不再裁字
- 抓图脚本改用 `screen().grabWindow()`，`w.grab()` 会把滚动区画歪（别信那种图）

## 2026-12-13 傍晚 · 本地换皮肤

- 基岩玩家页多了一张「皮肤」卡片：左边 128 方框显示整张贴图，右边下拉列本地皮肤包里的图
  （`skin_packs` 下所有子包，排掉 cape/icon，只收 64×64、128×128 正方形），默认选 Steve
- 「从文件选…」可以临时挑一张任意 PNG；「换上」调 `core/inv.set_bed_skin`
- 写入逻辑：`~local_player` 没有 `SkinData` 就新建 compound，写 `SkinId` / `SkinData`(RGBA byte_array) /
  `SkinImageWidth|Height` / `SkinColor` / `ArmSize`，披风和外观部件用 setdefault 保住原值；
  走 `_bed_backup` + `_bed_write`（游戏在跑会拒写），写完回读校验像素长度
- Java 版那一页不给皮肤栏，只留一句「皮肤跟微软账号走」
- 副本回环测试：`python tools\test_bed_skin.py`（64×64 与 128×128 都过，2 次写入 2 次回读）
- 抓图：`uiqt\qt-world-skin.png`
- 注意：基岩更衣室皮肤列表/市场走的是账号+商店凭证，这套 Cosmos 的 http patch 拦了那块，
  Demo 下本来就没列表（蓝位是锁图标，解锁后消失）—— 跟 DLL 注入无关，日志每次都 SUCCESS

## 2026-12-13 傍晚 · 皮肤按参考重画（v2）

- 参考图 `I:\皮肤\pmcskin3d-steve (3).png`（64×64，作者留了不少空面）
- `tools\make_skin2.py`：空面用同部件镜像面补 → 头发整圈做 hat 叠层并提亮一档 →
  袖口/靴帮叠层保留 → 眼睛照参考的「上排深瞳 + 下排反光」两行结构，最亮那格压一档（不然像翻白眼）
- 输出 `skins\清冷黑白男.png`（128×128，64 布局 ×2），旧版自动备份成 `清冷黑白男_v1.png`
- 同时更新 `Steve_Skin_Pack\qingleng.png`，下拉直接能选
- `uiqt\app.py` 新增 `skin_figure()`：皮肤卡片预览改成拼小人（脸/身/臂/腿 + 头发/袖口/靴帮叠层一起画），
  不再是裸贴图；`_skin_show` 改用它
- 校验：可读 128×128 / 65536 字节；副本存档写入 128 回读 65536；冒烟 33 项连跑 3 次 0 失败

## 现状

- Qt 版界面：`uiqt\app.py`；入口双击 `启动器.bat`（有 exe 就跑 exe）
- tk 版（`mc_launcher.py` + `ui/`）已于 2026-12-20 删除，备份在 `H:\mc\MCBEJA\_tk_removed_20261220.zip`
- 解释器必须用完整路径：`C:\Users\Administrator\AppData\Local\Programs\Python\Python315\python.exe`
- 本机 Java：`I:\java\bin\java.EXE`（Oracle 25.0.4）
- PowerShell 7.7.1 已装（`winget install --id Microsoft.PowerShell`），`pwsh7_path()` 现在指向它

## 已经验完的

1. **Java 版整条链路** —— 下载页清单 → `download.install_version` → jar（41 MB）→ 78 个库 →
   5404 个资源（589 MB）→ natives 解压 → `launcher_java.prepare` → 离线账号启动 → 真的进到了
   「Welcome to Minecraft!」主界面。用时 808 秒，0 失败。版本在 `versions\26.4`（`has_jar=True`）。
   命令行装：`python tools\install_java_once.py`。
2. **DLL 预加载** —— `实例\preload` 里丢 DLL，`CREATE_SUSPENDED` 起 exe → 逐个 `LoadLibrary` →
   `NtResumeProcess`，实测三个 DLL 都进去了（`Get-Process.Modules` 里看得到）。
3. **GDK 完整版的关键结论** —— GDK 是完整版还是 Demo，取决于 `preload` 里的补丁 DLL 有没有注入。
   注入 `gdk_patch.dll` + `BedrockBoot.Cosmos.Preload.dll` 后主菜单有 Realms / 档案 / 更衣室、
   没有「解锁完整游戏」；不注入直接跑 exe 就是 Demo。启动器默认走「注入 → 跑 exe」，`preload` 空时日志会提醒。
4. **GDK 实例本体** —— `1.26.7003.0` 装好（2 076 MB），实例名取目录名，`bed_inst_dir()` 跟下拉一致。
5. **PowerShell 7** —— 已从沙盒 runtime 换成系统真装的 7.7.1，GDK 解包不再依赖会话环境。
6. **基岩 LevelDB 读写** —— `core\bdb.py` 纯 Python 解析（Snappy 解压 / SSTable / WAL），
   `core\inv.py` 的基岩分支读 `db\~local_player` 的小端 NBT，写回只追加 WAL 记录。
   临时副本上验证过：读 `glass ×64` → 写 `钻石剑 + 锋利 V + 自定义名` → 再读一致 → 清空为 `[]`。
7. **界面全部页面化，不再弹窗** —— 存档详情 `WorldPage`、物品编辑 `ItemPanel`、回收站
   `RecyclePage` 都嵌进内容页（`show_sub_page` 推一页、左上「← 存档列表 / 返回内容」退回来），
   世界缩略图 88 px 方形裁切、无图用世界名首字占位。

## 还没做的

1. **基岩存档写玩家数据** —— 已做，三个坑都填了：
   ① WAL 记录头的 crc 是 `mask(crc32c(type 字节 + 内容))`，漏掉 type 会被游戏
   判「checksum mismatch」、整份日志丢弃 —— 这就是「点了保存不生效」的真因；
   ② 不能追加到旧 `.log`，改为新开 `<最大编号+1>.log`（编号一定 ≥ MANIFEST 的
   `log_number`，恢复时必定回放）；③ seq 取全库最大（WAL 分片记录 + SST 内部键）
   + 1，算小了新值会比旧值「更旧」，读的时候被旧值盖住。
   游戏开着时一律拒绝写（会被游戏盖回去）。`python tools\test_bed_write.py`
   在副本上跑「改 → 读 → 校验 crc → 校验附魔 id」，不动真存档。
   ④ **基岩的附魔编号是另一套表**：Java 锋利 = 16，基岩 16 = 精准采集、锋利 = 9。
   读写基岩都必须走 `inv.BED_ENCHANTS`（0–37 完整表），用 Java 的 `ENCHANTS`
   会把锋利写成精准采集。
2. **GDK 其它版本** —— 只装了 Release `1.26.7003.0`，其它 11 个版本、Preview 通道都没装过。
   `python tools\install_gdk_once.py --version 1.26.6501.0`（2 GB，约 4 分钟）。
3. **Java 版正版登录**（authlib / 微软设备码）没在这台机器上跑完，只用了离线档案。

## 命令

``powershell
cd H:\mc\MCBEJA\MorningLauncher
$py = "C:\Users\Administrator\AppData\Local\Programs\Python\Python315\python.exe"
$env:QT_QPA_PLATFORM = "offscreen"; & $py uiqt\test_app.py    # 32 项冒烟
& $py uiqt\app.py --shot                                       # 全套截图 → uiqt\qt-*.png
& $py tools\install_java_once.py                               # 命令行装最新 Java 版
& $py tools\install_gdk_once.py --kind Release                 # 命令行装 GDK（日志 tools\install_gdk.log）
``

## 别动

- `uiqt/`：唯一的界面代码（tk 版已删，别再从备份里拿回来覆盖）
- 配置里的 `bg_image`、`glass_*`、`accent`：用户自己调好的外观
- `.minecraft\bedrock_versions\1.26.7003.0`：真装好的实例，删了要重下 2 GB
- 该实例的 `preload\gdk_patch.dll`、`BedrockBoot.Cosmos.Preload.dll`：**删了就变 Demo**

## 傍晚 · 皮肤第四版（128 原生重画）

- 旧版是 64 网格画完再放大 2 倍，头面只有 8×8，五官挤成色块 —— 这是"和预想严重不符"的根因。
- 第四版 `tools/make_skin4.py` 直接在 128×128 上按标准布局落位：脸 16×16、身体 16×24，所有 6 个面（含顶/底/侧/后）逐个画满，不再靠镜像糊过去。
- 眼：淡眉 + 中灰上睑 + 眼白(外)/黑瞳(内) 一行，细长冷淡；鼻影 2px；小嘴 2px。
- 头发：银白分层（HL/H/HS）+ 发际阴影；hat 叠层只压刘海与鬓角，头顶留出厚度。
- 衣服：黑高领 + 白衬 V 领 + 左右襟亮边 + 中缝 + 胸袋口 + 白徽 + 腰带（扣 2×1）+ 长风衣下摆（更深一档，开衩）。
- 叠层：头发壳 5 面 + 袖口翻边 8 处 + 靴帮翻边 8 处。
- 校验：128×128、65536 字节；`core.inv.set_bed_skin` 在存档副本上写入并回读逐字节一致；各面 alpha 全满。
- 启动器：`skin_figure()` 自绘深灰底 + 地面柔光，`_skin_show` 改 KeepAspectRatio（原来强制拉成 128×128 把人压扁了）。
- 预览：`tools/make_skin_preview.py` 出全身 + 半身两张（560×860 / 760×820）。

## 12-13 夜 | 本地换皮肤功能整体移除

皮肤自绘几轮未通过，用户决定不要这个功能。

- `uiqt/app.py`：删掉 `skin_pixels`、`skin_figure`、`_skin_candidates`、`_skin_card`、`_skin_show`、`_pick_skin`、`_apply_skin`，以及玩家页 `if bed:` 挂载块（Java 版那句提示一并去掉）。
- `core/inv.py`：删掉 `SKIN_SIZES` 与 `set_bed_skin`（含存档 SkinData 写入、回读校验）。
- 删除 `skins/` 目录与其副本、皮肤包里的 `qingleng.png`、各版皮肤生成脚本（`tools/make_skin*.py`）。
- `tools/_shot_world.py` 去掉切皮肤下拉的旧逻辑；冒烟抓图全部通过，玩家页只剩经验/维度/坐标。
- 备份：`uiqt/app.py.bak-skinrm`、`core/inv.py.bak-skinrm`（要恢复随时可从这两份取回）。

## 12-13 夜 | 下载页翻页 + 基岩老版本

- 基岩 GDK 列表原来 `gdk_available(limit=12)`，Release 只有 34 条却只给看 12 条 → 改 `limit=200`，Release 34 / Preview 62 全量进列表。
- 内容搜索固定 `limit=24` 无翻页 → 加 `DL_PAGE=24` 分页：`search(page)` 带 `offset`，底部「上一页 / 第 x/y 页 · 共 N 个 / 下一页」。
- 基岩 GDK 加 `GD_PAGE=30` 分页 + 底部翻页；版本筛选框改动时页码回第 1 页。
- 顺带修 `btn_search.clicked.connect(self.search)`：Qt 的 clicked 会传 checked bool，接上去 page 成了 False。
- 离线测试 `tools/_test_pager.py`（打桩 catalog/bedrock）17 项全过；真网 Modrinth total 80688、两页无重复；`uiqt/test_app.py` 冒烟全过。

## 12-13 夜 | CurseForge 接进 Qt（镜像可用，已端到端跑通）

- 上面的"镜像已挂"是误判：只有 `/games` 404，`/mods/search`、`/categories`、`/mods/{id}/files` 全通。`config.json` 里 `curseforge_base` 就是这个镜像、`curseforge_key` 空着——**无 Key 也能用**。
- `core/curseforge.py`：`CFClient.game_id` 加 `_games_dead`，`/games` 失败一次不再重试，直接用 `GAME_FALLBACK`（432 基岩 / 78022 Java）。
- 下载页新增来源下拉（Modrinth / CurseForge）+ 平台下拉（Java / 基岩）：切基岩强制把来源锁回 CurseForge，类型变 4 项（附加包 / 材质包 / 皮肤包 / 地图）；Java 仍是原 5 项。
- 加 `self._dl_seq` 序号：切来源/平台后旧请求回来直接丢弃，不会再出现"切到 CF 却显示 80688（Modrinth 热门）"。
- CF 版本行要过两层转换：`CFClient.detail_files()` 返回 `normalize_file`，还得再过模块级 `curseforge.detail_files()` 才是 catalog 版本。
- 安装：Java 走 `cli.best_file(pid, platform)` + `cli.fetch`；基岩走 `_install_bedrock`，按 addon→behavior_packs / rpack→resource_packs / skin→skin_packs / world→minecraftWorlds 落目录，zip 解压、否则拷贝。
- 修既有 bug：`_install` 里两处 `_sh.copy2`（全文件没有 `_sh` 别名，跑到就 NameError）→ `shutil.copy2`。
- 渲染 bug：CF 一页 24 条时行卡被压成 10px 细条。修法 `row.setSizePolicy(Preferred, Fixed)` + `setMinimumHeight(sizeHint)`，`_fill_download` 末尾把 `dl_card` 的 minimumHeight 顶到内容高。CF 首卡 94px / dl_card 2404，Modrinth 82px / 2348。
- 真网验证 `tools/_test_cf.py`：基岩附加包 24 条 / 共 10000、材质包有结果、页码 1/417、全部版本文档 100 行、切回 Java 仍 CF 5 项；FAIL=0。

## 12-13 夜 | 基岩原版 UWP 通道

- 第三条栏改名「基岩版原版」，副标题「模组内容 · Java 游戏本体 · 基岩版原版（UWP / GDK）」，通道下拉 UWP 商店包 / GDK .msixvc。
- UWP 走 tk 版老路：`bedrock.available(limit)`（对每条 `resolve_url` 探商店直链）→ `download_appx` → `install_instance`（解包到 `bedrock_versions/<ver>` + `register_dir`，需 Windows 开发人员模式）。
- 关键限制（已解决）：rg-adguard 只给**当前**商店版本直链（1.21.11401.0 x64 / 887 MB）。老版本一度显示「商店已下架」。
- 现在的路子（BedrockBoot 同款）：mcappx 目录里每一版都带 PackageUpdateID，拿它去 Windows Update 的 FE3 接口 `fe3cr.delivery.mp.microsoft.com` 调 `GetExtendedUpdateInfo2`，就能拿到微软签好名的 `tlu.dl.delivery...` 直链，无需登录/无需 Key。
  - 实现在 `core/bedrock.py`：`_fe3_soap` / `_fe3_cookie`（匿名 cookie 复用 30 分钟）/ `_fe3_pick_appx`（优先 tlu 直链，`dl.delivery` 那条只有 1MB 是 BlockMap，选错必装失败）/ `fe3_url(update_id)`（按 UpdateID 现取，缓存 25 分钟）。
  - `resolve_url(version, kind, arch)` 先查目录取 UpdateID 走 FE3，失败再退回 rg-adguard 当前版本清单。
  - `available(limit=0)` 不再逐条探直链（以前 8 条要 5 秒），现在 UWP 全量 185（Release）/ 174（Preview）秒开，直链等点「下载并安装」时现取（约 1–3 秒）。
  - UI：UWP 每行都有「下载并安装」，翻页 7 页；`_dl_install_uwp` 在 worker 里先 `resolve_url` 再下载。
- 验证 `tools/_test_uwp_all.py`：Release 185 / Preview 174；1.21.11301.0（887MB）、1.21.9201.0（874MB）、1.21.11401.0（887MB）、Preview 1.21.12020.0（903MB）直链 HEAD 全 200，FAIL=0。

## 12-13 夜 | 下载页切换后「没反应」

- 现象：切来源/平台/类型后列表不动，非要点「搜索」才出现。根因有两个：
  1. 「搜索中」时旧列表原样留在那儿（只有一行小字提示），加上 Modrinth 抽风时要等 80 秒，看起来就是死的；
  2. `catalog.search` 默认 25 秒超时 + 2 次重试 = 最坏 79 秒。
- 修法：
  - `search()` 一进来先 `_dl_clear()`：旧卡片立刻清掉（`hide()` + `setParent(None)`，只 deleteLater 会残留叠在新内容上），换成「正在取第 x 页…」，页码复位、翻页按钮禁用。
  - 搜索期间 `_dl_timer` 每秒刷新「搜索中… Ns」，不再是一个静止的提示。
  - `catalog.search(timeout=10, retries=1)`：最坏 20 秒必出结果（成功或明确报错）。
  - 基岩页 `gdRows` 加 `_gd_seq` 序号：切通道时把上一次（UWP 185 条）迟到的结果丢掉，不会再盖掉 GDK 的 34 条。
  - Java 游戏页：版本清单只在第一次拉，切「正式版/快照/全部」纯本地过滤（原来每次都重拉 manifest，也要等几秒）；「刷新清单」按钮才是强制重拉。
- 验证 `tools/_test_switch.py`：切类型瞬间旧列表清空、提示「正在取第 1 页…」、页码复位，网络回来后 24 条填满，FAIL=0；`_test_pager` / `_test_cf` / `_test_uwp` / `uiqt/test_app` 全过。

## 12-13 夜 | Java 加载器（Fabric / Quilt / Forge / NeoForge / OptiFine）

- Java 游戏页改成两级：版本行「选择加载器」→ 详情页（`jv_stack` 第 2 页）→ 单选加载器/原版 → 右下「安装」。不再弹窗。
- 详情页六行：原版、Fabric、Quilt、Forge、NeoForge、OptiFine，单选用 QRadioButton，选中哪行才露出它的版本下拉；OptiFine 行额外给「同时安装它要求的 Forge X」勾选框（默认勾上）。
- 不可用的组合不写「不适用」，直接把那一行的单选置灰；顶部提示汇总「这些加载器在这个版本上不可选：Fabric / Quilt / NeoForge」。
- `core/loaders.py` 新增：`QUILT` 常量、`quilt_loaders()`、`install_quilt()`（meta.quiltmc.org 的 profile 直接写成版本 JSON）、`required_java()`、`pick_java()`（按「够用的最小版本」挑，老版本只认 Java 8）、`forge_hint()` + `pick_forge()`（把 OptiFine 的 `Forge 47.0.35` / `Forge #2493` / `Forge N/A` 三种写法洗成可匹配值）。
- 清单缓存：Fabric/Quilt/Forge/NeoForge/OptiFine 每个版本 10 分钟复用（`_cached`）。Fabric 优先走 BMCL 镜像 `fabric-meta/v2`（0.6s，官方要 4–6s 且常抽风），失败再回官方；`get_json` 对 4xx 不重试（1.12.2 这种「没有」的组合秒回，不再白等 30 秒）。
- 安装链路：原版先 `download.install_version` → Fabric/Quilt 写 profile 再 `download.ensure_files` 补 inheritsFrom 依赖 → Forge/NeoForge 用 `install_loader` 跑官方安装器（Java 由 `pick_java` 挑）→ OptiFine 先装配套 Forge（可选）再把 jar 放进 mods。
- 顶部任务条：标题栏「任务」按钮 + 名字/细进度条（有任务才显示）；点「任务」弹窗看详细进度，空闲显示「当前无任务」。Java 安装、基岩 UWP/GDK 下载全部接进 `bus.task`，完成/失败都收尾（`_task_end`）。
- 验证 `tools/_test_loaders.py`：任务条出现/收起、失败任务收尾、1.20.1 五个加载器都有版本（255/310/138/21/14）、OptiFine 带 `47.0.35` 勾选框、1.12.2 的 Fabric/Quilt 灰掉、Fabric/Quilt profile 落盘带 inheritsFrom、`build_tasks` 能展开 75 个文件；FAIL=0。实图 `uiqt/qt-java-loaders.png`、`uiqt/qt-task-bar.png`。
- 已知：Forge/NeoForge 没做过一次真装（要跑官方安装器、下载库，几分钟），首次实际安装时留意安装器日志；Forbric 未接入（0.3.0 只支持 26.2，且没有版本枚举接口）。
- 修：详情页六个单选同时点亮 —— 每行在各自 Card 里，QRadioButton 的自动互斥只在同一父控件内生效；改成自建 `QButtonGroup(exclusive=True)` 统一管理，重开详情页时旧 group `deleteLater()`。
- 修：「任务」弹窗点开没反应并抛 `AttributeError: 'QDialog' object has no attribute 'btns'` —— 弹窗里的关闭键原来用了 `Btn`（它要求 ML 窗口的 `btns/pal/alpha`），改成普通 `QPushButton` + 自带样式。
- 验收补两条：`_test_loaders.py` 里先点 Fabric 再点 Forge，断言只剩 Forge 亮；`QDialog.exec` 打桩后调 `_task_open()`（有任务/无任务各一次）不许抛异常。FAIL=0。

## 12-13 夜 | 开屏预取下载页全栏目 + .minecraft 骨架 + Qt 版打 exe

- 开屏预取：`ML.__init__` 末尾 `load_hot()` → 读 `hotcache`（`<mc_root>/.cache/dl_hot.json`）有多少铺多少，然后 `_prefetch_start()` 后台开搜。
  - 9 个栏目：`java/modrinth` 的 mod / modpack / resourcepack / shader / world；`bedrock/curseforge` 的 addon / rpack / skin / world；顺带触发 `_dl_java_versions()`、`_dl_gdk_versions()`（Java 932 条、基岩 185 条）。
  - Modrinth 5 个栏目走 `ThreadPoolExecutor(4)` 并行、每 0.2s 错开；CurseForge 4 个串行（共用一个客户端，避免并发抢分类缓存）。全部完成后 `_pre_save()` 落盘。
  - `search()` 新增缓存分支：`page==0 && q==""` 且 `_pre` 里有这个栏目 → 直接 `_fill_download`，提示「N 个结果 · 开屏已预取」，不再等网络；切平台/类型也是瞬间出列表。
  - `closeEvent` 先 `_pre_dead = True`（防止后台线程关窗后又把缓存写回来），再删 `hotcache.cache_path(root)`：每次开启动器都是新搜一遍。
- 顺手修：Java「地图 / 附加包」栏原来是空的 —— Modrinth 根本没有 `project_type:world`，`catalog.search("world")` 返回 0/0。改成 Java 的 world 自动走 CurseForge（24 条 / 6785 个），提示里写明「地图只有 CurseForge 收录」。
- `.minecraft` 骨架（tk 版逻辑 + 补全）：`core/paths.bootstrap_layout()` 幂等铺 17 个目录（java_versions、versions、libraries、assets(+indexes/objects)、mods、resourcepacks、shaderpacks、datapacks、saves、config、logs、crash-reports、screenshots、bedrock_versions、packages）+ 空的 `launcher_profiles.json`（Forge 安装器要）；`init_root()` 每次启动都调，用户改了 mc_root 也会补齐。
- 打包改成 Qt 版：`打包exe.py` 全量重写 —— 入口 `uiqt/app.py`，`--onefile --windowed`，`--distpath` 直接指项目根，产物 `H:\mc\MCBEJA\MorningLauncher\MorningLauncher.exe` 每次覆盖；`build/` 只放中间产物，`--specpath build`（datas 必须给绝对路径，否则会被按 spec 目录解析成 build\assets 而报错）。同时生成 `MorningLauncher-exe.zip`（exe + assets + README）。
- 验收 `tools/_test_prefetch.py`：17 个目录 + launcher_profiles.json 落盘、第二次幂等；9 个栏目全部有结果、Java 932/基岩 185、切下载页 0.5s 内出 24 条且提示「开屏已预取」、切基岩同样直出、缓存落盘、关窗后被删。FAIL=0。
- 回归：`_test_loaders`、`_test_switch`（改成「预取直出或搜索中」两态断言）、`_test_pager`、`uiqt/test_app` 全过。

## 12-13 夜（二）| 启动页按钮收口 + 商店链接修复 + Java 自动下载 + 启动自检

- 启动页「启动游戏」下面只留「商店安装」：
  - 删「版本设置」：它连的是 `go(5)`，5 号页就是设置页（外观），点进去当然跳到外观，纯错连。
  - 删「存档目录」：它连的是 `_open_bedrock_data`（基岩数据目录），跟 Java 存档完全不是一个地方，所以“乱飘”。内容页已经有存档入口，不留重复。
- 修「商店安装」：旧代码用的是 `ms-windows-store://pdp/?productid=9NBLGGH4R315`，这个产品页已经下架（apps.microsoft.com 返回 410）。商店客户端找不到页面就弹它自己的那句「你搜索的内容不在此处…」——不是启动器报的错。改成 `9NBLGGH537BL`（Minecraft 正页），先走商店协议，失败再退回浏览器 `https://apps.microsoft.com/detail/...`，返回打不开时状态栏提示手动搜。
- Java 运行时自动下载（`core/jre.py`）：按版本需要的 Java 大版本，拉 Adoptium Temurin JRE（约 47 MB），装到 `<mc_dir>/runtime/temurin-<major>/`，和 `javaruntime.scan()` 的 runtime 探测天然对接。下载走 8 线程分块（镜像支持 Range），实测 47 MB 从 100 秒降到 **16.7 秒**；镜像顺序 南京大学 → 清华 → 中科大 → GitHub 原链，sha256 校验。
- 启动自检（`core/doctor.py`）：`java_need()` 优先读版本 JSON 的 `javaVersion.majorVersion`；`inspect()` 查版本 jar、classpath 缺失、assets index、内存是否超过物理内存 80%，全本地、不联网。
- 启动流程重写（`launch()`）：以前无脑 `self.javas[0]`，1.21 撞上 Java 8 必崩；现在 `javaruntime.pick(javas, need)` 挑「够用且最小」的，缺文件先用 `download.build_tasks + sync` 补（任务条「修复 xxx」），没有可用 Java 就自动装（任务条「下载 Java 21 运行时」带百分比），装完刷新列表继续启动。
- 修 `loaders.required_java()`：1.21.x 之前被算成 17（判断只认 1.20.5+），实际 1.21 全系要 21，补上 `(major,minor) >= (1,21)` 分支。
- 验收 `tools/_test_launch.py`：版本→Java（8/16/17/21/26.4）、挑选规则（8/21/33/空）、自检抓缺 jar+库、runtime 里认得出 21 且不会拿 21 凑 17、启动走到底用的是 21 而不是第一个 Java 8、缺 Java 自动装后继续启动、任务条收尾。FAIL=0；`_test_loaders/_test_switch/_test_pager/_test_prefetch/test_app` 全过。
- 待办：下载队列（统一排队/暂停/取消）与启动器自更新，这两块要动所有下载入口，单独一轮做并单独验。

## 12-13 夜（三）| 存档物品：中文填报 + 任意 NBT

- 物品栏编辑面板（`ItemPanel`）改成「可编辑下拉 + 中文名联想」：
  - 输入框是 `QComboBox(editable)` + `QCompleter(MatchContains)`，列表 2799 条（`core/items.py` 从 jar/镜像建表，缓存 `.minecraft/.cache/items_26.4.json`），显示成「钻石剑 · diamond_sword」，选谁就往里写 `minecraft:diamond_sword`。
  - 手打中文/英文/片段都认（`items.resolve`）；片段命中多个（比如只打「剑」）**不猜**，直接提示「从下拉里选一个」，不落盘。
  - 打开面板时先吃现成缓存（`items.cached`，不联网），真表在后台线程补，面板不卡。
- NBT 从「只能附魔」扩到任意标签：
  - 勾选框「无法破坏」、数字「损耗值」(Damage)、「药水」(`Potion`)、「头颅主人」(`SkullOwner`)、多行「Lore」（自动写成灰色小字 component）；
  - 兜底一栏「自定义 NBT」JSON，写什么进什么（`_py_tag` 负责 bool/int/float/str/list/嵌套 dict → NBT）。
  - 读侧 `_read_items` 现在把整棵 `tag` 读成 Python dict 带回来（除 `Enchantments`、`display.Name`），打开旧物品再保存不会把 `Unbreakable`/`Damage`/`Lore`/`RepairCost` 这些丢掉。
  - 写侧 `inv.set_item(..., extra)` 合并 `display` 时保留 `Name`，附魔仍走原逻辑。
- 顺手修两个会咬人的：
  - `_ench_list` 旧格式（数字 id）反查不认带命名空间的 `minecraft:sharpness`，会写成 0（保护）；现在先剥命名空间。
  - 空背包时附魔格式原来默认按「旧版数字 id」写，现代版本会认不出；现在按 `level.dat` 的 `Version.Name` 判断：1.13 以下才用数字。
- 验收 `tools/_test_item_panel.py`（27 项，FAIL=0）：中文解析/多义不猜、NBT 写入→读回全等、面板回填、改中文保存后 id 变英文且旧 NBT 不丢、坏 JSON/多义不落盘。`test_app`+其余回归全过。
- 已重打 `MorningLauncher.exe`（39.9 MB，22:46）和 `MorningLauncher-exe.zip`。
- 说明：基岩版物品格仍只写物品/附魔，NBT 扩展在基岩侧不生效，保存后会明确提示，不装作成功。
- 待办不变：下载队列、启动器自更新。

## 12-13 夜（四）| 物品 NBT 改「新手向导」，不再甩 JSON

- 面板顺序改成：物品 → 数量/显示名 → 附魔 → 无法破坏/损耗/药水 → Lore → 头颅主人 → 「其它 NBT」向导 → 高级。
- 「其它 NBT」= 下拉选中文标签 + 一行一个值，键名不用记：
  - 修复成本 `RepairCost`（整数）
  - 自定义模型数据 `CustomModelData`（整数）
  - 隐藏提示 `HideFlags`（0 显示 / 63 全隐藏）
  - 可破坏方块 `CanDestroy`（逗号分隔，**认中文**：橡木原木 → `minecraft:oak_log`）
  - 可放置于 `CanPlaceOn`（同上）
  - 药水颜色 `CustomPotionColor`（十进制）
- 留空 / 填 0 不写进存档；重复加同一项会提示改现有行；方块名认不出唯一物品就提示是哪一项、不落盘。
- 打开旧物品：认识的自动变成一行并回填，认识的但没做的、以及复杂结构（`AttributeModifiers` 等）**自动展开高级框原样保留**，保存时并回去，不会丢。
- 修一个会裁控件的 BUG：`QComboBox` 默认按最长条目撑宽（附魔下拉一度把滚动内容撑到 964px，面板只有 560，右侧等级/删除按钮全被裁掉、还看不见横向滚动条）。改成 `AdjustToMinimumContentsLengthWithIcon` + 最小字符数，内层宽度现在实测 558 = 面板宽，测试里加了「内容没撑破面板」这条防回归。
- 验收 `tools/_test_item_panel.py`：向导加项、中文方块名转 id、0 值不写、复杂标签保留、内容不溢出，全过；`test_app` 及回归全过。
- 已重打 `MorningLauncher.exe`（39.9 MB，23:12）与 zip。


## 12-13 夜（五）| 主题 16 进制 + 启动进度条进「任务」

- 主题色不再只有 8 个色块：色块下面新增 `#RRGGBB` 输入框（回车即应用）、34×26 实时预览、非法输入红框 + 提示且不写配置。
- 新增 `ML._norm_hex`：去 `#`/`0x` 前缀、3 位自动展开（`#f90` → `#ff9900`）、校验 6 位，认不出返回空；旧配置 `37A86B` 照样能读，坏值退默认。
- 新增 `ML._fg_for`：按亮度决定按钮字用深色 `#0f1115` 还是白色，浅色主题（如 `#ffeb3b`）文字不会糊。
- 启动进度条接入「任务」体系（Java + 基岩都有）：
  - Java `launch()` 分阶段：5 检查版本文件 → 12/45 部署缺失文件（按字节映射）→ 46 准备 Java → 48 查 Java 下载（映射到 84）→ 85 装好 → 86 部署运行环境 → 90 装配启动参数 → 94 拉起进程 → 96 等待游戏窗口 → 100 窗口出现（带窗口标题）。
  - 基岩 `core/bedrock.py::launch_dir(progress=...)`：8 检查实例目录 → 22 部署存档 → 40 准备启动方式 → 45 注册包身份 → 55 注入 DLL（n 个）→ 58 唤起 → 62 后台注入 → 70 已唤起；商店版后台线程 10 → 75 等窗口 → 100。
  - 新建 `core/winwait.py`：`EnumWindows` 找可见且有标题的顶层窗口，`wait_window(pid=/exe_name=, timeout=90)` 轮询，进程一退出就提前返回，非 Windows 直接 False。
  - 任务弹窗 `_task_open()` 百分比下加「当前状态」+ 粗体状态行，300ms 刷新；收尾写「完成」，顶部任务条照旧显示状态文字。
- 修的 BUG（截图那个）：`AttributeError: 'QDialog' object has no attribute 'btns'`。弹窗里 `Btn(dlg, ...)` 会在构造里无脑 `win.btns.append()`，QDialog 没这属性 → 点任务就崩、窗口弹不出来。现在 `Btn` 先探测 `pal`/`btns` 再挂主题（`_themed`）；测试第 [5] 项防回归。
- 验收：`tools/_test_launch_progress.py` FAIL=0；全量回归 loaders/switch/pager/prefetch/launch/item_panel/theme/test_app 全过；`tools/_test_theme.py` FAIL=0（19 项）。
- 已重打 `MorningLauncher.exe` 与 zip（覆盖）。
- 备注：Java 走 javaagent，本来没有「注入 DLL」这一步，所以写的是「正在装配启动参数」；基岩才有「正在注入 DLL（n 个）」。
- 待办不变：下载队列、启动器自更新。

## 12-14 | Java 版本统一进 java_versions，旧 versions 也照认

- 新装（原版下载、Forge/NeoForge 安装器搬目录）统一落到 `<程序目录>\.minecraft\java_versions\<版本>`；这是 `use_managed_root` 打开时的默认，`paths.set_java_versions_sub("java_versions")` 在 `init_root` 里设。
- 修一个「装在 versions 里、列表却说没版本」的坑：`meta.list_versions` 以前只扫 `paths.versions_dir`（= java_versions，空目录就直接返回空列表）。现在 `paths.versions_dirs()` 把 java_versions 和 versions 都列出来，列表按 id 去重、先出现的（java_versions）为准。
- 定位跟着兼容：`paths.version_dir` 当前目录没有就回退到另一处命名；`version_json_paths` / `find_version_json` 两处都找；`paths.default_mc_dir` 认 java_versions 或 versions 任一存在就算 .minecraft 根。
- `loaders.find_version_dir` 也从单目录改成遍历两处，装完加载器不会找不到父版本。
- 本机数据迁移：`versions\26.4` → `java_versions\26.4`（58.6 MB，隔离目录里的 saves/options.txt 一起搬）。`doctor.inspect("26.4")` version_ok=True、missing=[]、index_missing=False；`list_versions` 仍列出 26.4，路径为 java_versions\26.4。
- 新增 `tools/_test_version_dirs.py`（13 项 FAIL=0）：两处目录都能列、定位回退、同名去重取 java_versions、坏 json 不挡列表。
- 回归：loaders / launch / switch / item_panel / test_app 全过。已重打 `MorningLauncher.exe`（39.9 MB，18:34）。zip 当时被别的进程占用，仍为 23:35 版，下次打包前关掉占用即可。

## 12-14（二）| 修「加载器装不上、只剩原版」

- 根因：Forge / NeoForge 安装器写死只读 `<mc_dir>\versions\<mc>` 找父版本；上一轮把 Java 版本统一搬进 `java_versions` 后，安装器找不到 26.4 → 直接报错退出。原版是安装流程里先下的，所以用户看到的就只剩原版。
- 修法：`loaders._prepare_parent_version()` 在跑安装器前，把父版本的 `<mc>.json` 和 `<mc>.jar` 放到 `versions\<mc>`（同盘硬链接，不占空间，不行才复制）；`run_installer(..., mc=)` 新增 mc 参数，装完/异常都在 finally 收掉，`versions` 下不留垃圾。
- 顺手修：`install_loader` / `install_optifine` 没传 `progress` 时会 `TypeError: 'NoneType' object is not callable`，现在默认成空函数。
- UI 判断「原版装没装」从 `paths.version_json_path`（只认当前目录）改成 `paths.find_version_json`（两处都认），旧版本不会重复下原版。
- 真实环境验收（不是打桩）：Forge 67.0.4 装成 `java_versions\26.4-forge-67.0.4`，安装器日志里能看到读的是 `versions\26.4\26.4.jar`，装完临时目录已清；`doctor.inspect` 两个版本都 version_ok=True、missing=[]。Fabric 0.20.1 也真装成 `fabric-loader-0.20.1-26.4`（`ensure_files` 正常）。
- 新增 `tools/_test_installer_parent.py`（9 项 FAIL=0）：补父版本、硬链接、收掉后原版不动、已有不动、不存在返回空。
- 回归 loaders / launch / version_dirs / installer_parent / item_panel / theme / pager / test_app 全过（test_app 首次 1 项时序抖动，复跑 0）。已重打 `MorningLauncher.exe`（39.9 MB，19:03）与 zip。

## 12-14（三）| 第一次进游戏自动设简体中文

- 新增 `core/gameopts.py`：`ensure_chinese_lang(game_dir, mc)` 只碰 `options.txt` 的 `lang` 行。
  - 没有 options.txt → 写 `lang:zh_cn`
  - 有文件但没 lang 行 → 末尾追加（原有设置一行不动）
  - 有 `lang:` 空值 → 原地补成中文，不写第二行
  - 已有非空 lang（玩家自己设过英文等）→ 原地不动，尊重玩家
  - 1.12 之前用 `zh_CN`，之后用 `zh_cn`（`lang_value`）
- `launch()` 在「检查版本文件」(5%) 之后加 6%「正在设置游戏语言为简体中文…」，写成功才显示；写不进去只警告不挡启动。
- 作用范围跟着实例：隔离版本写到 `java_versions\<版本>\options.txt`，共用模式写到 `.minecraft\options.txt`，下次启动同样的实例仍有 lang 就不再改。
- 新增 `tools/_test_lang.py`（18 项 FAIL=0）：新建/追加/不重复/保留玩家设置/空值修正/1.8 用 zh_CN/空路径不炸。
- `_test_launch_progress.py` 加了「第一次启动写了 options.txt / 语言是中文 / 只有一行 lang」，并把测试的 mc_root 改到临时目录（以前会写到真实 .minecraft）。
- 回归全过（lang / launch_progress / loaders / launch / version_dirs / installer_parent / item_panel / theme / prefetch / test_app）。已重打 exe（39.9 MB，20:04）与 zip。
- 备注：只做了 Java 版（读的是实例里的 options.txt）。基岩版语言存在 app 数据包里，格式没验证过，这次没动，避免写坏。

## 12-14（四）| 新增「额外功能」页：内置 WYM 指令生成器（Qt 原生复刻）

- 定位：`WYM指令生成器` 原先是独立的 pywebview/HTML 程序。用户要求"打进 exe 本体、不要弹窗、完全复刻但体积要小"，所以没有塞 WebEngine（Python 3.15 根本没有 QtWebEngine，Edge `--app` + SetParent 实测白屏），改成**纯 Qt 原生重写**。
- 数据：`tools/_wym_extract.js` 用 Node 直接执行原 HTML 里的 `<script>`（Proxy 假 DOM 桩），导出 `core/wym_data.json`（216 KB）：指令 76 条（基岩）/ 71 条（Java）、物品 898 条、列表 42 个、数据值规则 10 组、中文 NBT 表（Java 物品 12 / 实体 18 / 方块 8，基岩物品 4）、分类与色板全量。
- 逻辑：`core/wym.py` 复刻原 JS 的 `visible / value_of / build / extra_cmds / limit / simplified` 和 NBT 的 `nbt_value / nbt_str / nbt_build`，并保留 `_2` 后缀自动去重、`max_stack_size` 与耐久冲突剔除等边角。用 `tools/_wym_parity.js` 从原 HTML 导出 731 条指令 + 352 条 NBT 期望值，`tools/_test_wym_parity.py` 复算 **1083 项 FAIL=0**。
- 界面：`uiqt/wym_page.py`（约 1100 行）= 左栏搜索 + 8 个分类 + 指令列表，右栏指令信息 / 表单 / 输出。12 种参数控件全部复刻：`sel`（含高级筛选 raw/type/r/m/name/tag/c）、`item`（中文搜索 898 条 + 自定义 ID）、`data`（按物品规则联动颜色）、`pick`（42 个列表，可留空）、`pos`（全 `~` 才拼）、`seg` 互斥组、`area`、`nbt`（物品/实体/方块实体三 tab，bool/附魔/方块组/属性/多值行）、`enchm`（附魔行，基岩 give 自动追加 `/enchant`）。
- 接入：`NAV` 在设置与日志之间插入 `("额外功能","extras")`（`EXTRAS_NAV = 6`），`_page_extras()` 懒加载页面；`set_platform()` 末尾通知本页换平台；`apply_all()` 末尾调 `apply_theme()`，主题色/深色/壁纸/玻璃全跟着主窗走；页面内**没有**平台选择按钮（跟随顶部切换）。
- 顺手修的真 BUG：`core/config.py` 的 DEFAULTS 里漏了 `platform` 键，`cfg.set("platform", ...)` 存盘后被 DEFAULTS 过滤掉，重启永远回 Java。已补 `"platform": "java"`。
- 体积：exe 从 39.9 MB → 46.2 MB（`wym_data.json` 必须 `--add-data` 进包，`打包exe.py` 已加，自检 probe 也加了 `core.wym` / `uiqt.wym_page`）。

## 12-14（五）| 修「切平台后额外功能页表单不跟着换」

- 现象（打包 exe 实测）：顶部点「基岩版」，左栏确实变成 76 条、出现 `/ride` `/remove`，但右侧指令信息还写"物品 · Java 版"，表单还是 Java 的"物品组件 N"（带 `{comp}`），跟基岩版 give 的实际参数（数据值 + 四种组件 + 附魔）完全对不上。
- 根因：`WymPage.reload()` 只重建列表，`_fill_cmds()` 选中同名指令时走的是 `_on_pick` → `cid == self.cur_id` 直接返回，`_select()` 从不执行，所以 `_build_form()` 没被调用。主题切换时 `apply_theme()` 会重建一次，把症状随机"治好"，更难发现。
- 修法：`reload()` 末尾显式 `self._select(keep, force=True)`，强制按新平台重置参数默认值并重建表单与输出。
- 测试补强：`tools/_test_wym_page.py` 原来切平台后手动 `_select("give")` 掩盖了 BUG，改成直接断言 `cmd_meta` 含"基岩版"、表单芯片里有 NBT 标签、且不再有"物品组件"。全套 24 项 FAIL=0。
- 真实 exe 验收（`tools/_exe_grab.py` 截窗 + 模拟点击，不经 Qt）：启动 → 点「额外功能」→ give 输出 `/give @s minecraft:diamond 1`；点「基岩版」→ 76 条 + 数据值/四种组件/附魔行 + 512 字上限；点回「Java 版」→ 71 条 + 物品组件 + 256 字上限；设置里切深色 → 整页跟着变暗、壁纸仍透出、无控件残留；切回浅色后 config 仍是 `theme_mode: light`、`platform: java`。
- 已重打 `MorningLauncher.exe`（46.2 MB，21:38）与 `MorningLauncher-exe.zip`。截图：`uiqt/exe-v2-extras.png`（基岩）、`exe-v2-extras-je.png`（Java）、`exe-v2-dark.png`（深色）。

## 12-14（六）| 修「小窗不透明、一块黑」

- 现象：「下载 → 全部版本」开出来的版本列表窗，是普通系统边框 + 实色 `dialog_qss`（`QDialog { background: pal['page'] }`），深色主题下整块纯黑，跟半透明玻璃的主窗完全两个画风。
- 新增 `uiqt/app.py: GlassDialog`：`Dialog | FramelessWindowHint | NoDropShadowWindowHint` + `WA_TranslucentBackground`，内部套一个 `Card(tier="card")` 当外壳，自绘标题行（标题 + `×`），标题/面板空白处按住就能拖窗口，`show_centered()` 落在主窗中心。底色走 `win.tier_alpha`，所以玻璃档、深色、accent、圆角全部跟主窗一起变。
- `VersionDialog` 改成继承它（去掉 `setStyleSheet(win.dialog_qss())` 和系统边框），底部「关闭」按钮改成右对齐；修 `fill()` 重填时旧行只 `deleteLater()` 不隐藏、网络回调来第二次会叠出双倍行的残留问题（补 `hide() + setParent(None)`）。
- `uiqt/wym_page.py` 的 `PickerDialog`（物品/附魔/方块选择）和 `NbtDialog` 原本也是同一块黑底，一并改成 `GlassDialog`（标题栏自带 `×`，主题按钮遍历时跳过它以免被覆盖）。
- 新增 `tools/_test_dialog.py`（18 项 FAIL=0）：玻璃基类、`WA_TranslucentBackground`、无边框、卡片底色是 rgba 且 alpha<255、`×` 按钮、标题进自绘栏、重复 fill 不叠行、深色下仍透明、两个子对话框同款。
- 真机验收（打包 exe，`tools/_exe_grab.py` + `tools/_exe_wins.py` 找子窗口 HWND）：exe 里点「下载 → 全部版本」，小窗无系统边框、浅色/深色都跟主题，屏幕上实拍能看到后面下载列表透过面板（`uiqt/exe-dlg-real.png`）。
- 回归：`test_app.py` 0 失败、`_test_wym_page.py` FAIL=0、`_test_dialog.py` FAIL=0。已重打 exe（46.2 MB，23:18）与 zip。截图：`uiqt/exe-dlg.png`（浅）、`exe-dlg-dark.png`（深）、`qt-dialog-light.png` / `qt-dialog-dark.png`（源码）。

## 12-15（一）| 内容页能选实例

- 需求：内容页（存档/模组/资源包/光影，基岩是世界/行为包/资源包/皮肤包）以前只能看「当前实例」，想翻别人的存档得先回启动页切版本。现在内容页自己带实例下拉。
- 位置：分类标签那一行的右端（`实例 [下拉]`），不跟右上角四个按钮抢位置；第一行只留标题+副标题+游戏目录/回收站/导入/刷新。
- 数据：Java 用 `instances.list_instances` 的列表，条目显示 `id（显示名）· 隔离/共用`；基岩用 `bedrock.list_instances(versions_root())`，显示 `名字 · 版本 · GDK/UWP`。下拉宽 240px，长 id 不会截断。
- 联动：Java 侧切换 = 切换整个启动器的当前实例（`cur_inst`、`last_instance`、实例页高亮一起走），四个分类目录立刻换成该实例的（`instances.content_folders`）；基岩侧切换会同时改 `last_bedrock_instance` 并同步启动页 `bed_combo`，因为基岩没有「共用目录」那套概念，跟着启动页选的那个走更省事。
- 副标题现在带「当前实例：xxx」，切实例时状态栏提示「内容页切到实例：xxx」，分页回到第 1 页。
- 顺手修：内容页面板原来被拉成一整片空白（QFrame 默认可伸展），空目录时半屏白板。卡片后加 `addStretch(1)`，卡片按内容高度长。
- 新增 `tools/_test_content_inst.py`（19 项 FAIL=0）：临时 .minecraft 造 alpha（共用）/beta（隔离）两个实例，验下拉条数、隔离/共用文案、默认选当前实例、切实例后 `content_folders` 的 saves/mods 真换成另一个目录、副标题跟随、实例没了降级、没实例禁用、切基岩不崩。
- 回归：`test_app.py` 0 失败、`_test_dialog.py` / `_test_wym_page.py` FAIL=0。真机 exe 验收：进内容页 → 下拉列出三个实例 → 切到 `fabric-loader-0.20.1-26.4` → 存档列表出现「新的世界」，状态栏与副标题同步（`uiqt/exe-content-final.png`）。已重打 exe（46.2 MB，18:24）与 zip。
- 工具补充：`tools/_exe_grab.py` 加了 `restore`（窗口被最小化到 -32000 时拉回来）、`clickn`（不抢焦点点下拉项）、`key`（发虚拟键码，切下拉项可靠）；`tools/_exe_wins.py` 枚举进程窗口找子窗口 HWND。

## 2026-12-15（二）隐藏 CMD 窗口

- 现象：启动器（尤其打包后的 `--windowed` exe）跑外部命令时会闪黑框/挂个黑窗。
- 原因：打包后启动器进程没有控制台，子进程自己一旦是控制台程序（java、pwsh、cmd、tasklist、curl），Windows 就给它新建一个控制台窗口。Java 启动那条路（`core/launcher_java.py`）早就同时设了 `creationflags=CREATE_NO_WINDOW` 和 `STARTUPINFO(wShowWindow=0)`，所以问题不在它，在其余零散调用。
- 新增 `core/proc.py`：统一入口 `popen/run/call/check_output`，自动补 `CREATE_NO_WINDOW`（调用方传了 flags 就按位或，不乱覆盖）+ `STARTUPINFO(SW_HIDE)`，非 Windows 上不传 `creationflags`。
- 补齐调用点：`core/inv.py` 的 `tasklist`（扫基岩状态、编辑存档时都会跑，最容易闪）、`core/loaders.py` 的 Forge/NeoForge 安装器（装加载器时那个黑窗最显眼）、`core/bedrock.py` 的 pwsh 版本探测 / curl / GDK 解包 pwsh / Linux xdg-open。`bedrock.py` 里本来就有 `CREATE_NO_WINDOW` 的几处（UWP 激活、GDK 启动、mklink、tasklist）保持原样。
- 防回归：`tools/_test_nowindow.py` 扫源码里每个 `subprocess.Popen/run/call/check_output` 调用串，必须出现 `creationflags`/`startupinfo`（走 `core.proc` 或 `**kwargs` 的放行），并测 `core.proc._kwargs` 的注入与按位或（18 项 FAIL=0）。
- 真机验证：`tools/_test_nowindow_real.py` 用 `pythonw.exe`（等价于 --windowed，无控制台）跑 12 轮 `tasklist` + `cmd`，另一进程盯桌面枚举 `ConsoleWindowClass`，新窗口 0 个；`tools/_test_exe_console.py` 直接起打包好的 exe 监控 22 秒，新窗口 0 个。
- 回归 `uiqt/test_app.py` 全通过（0 项失败）。已重打 exe（46.2 MB，21:54）与 zip。

## 2026-12-15（二）联机页 · 陶瓦联机

- 新增「联机」页，导航排在「设置」和「额外功能」中间（`NAV` 现在 9 项：启动/实例/内容/下载/账号/设置/联机/额外功能/日志，`LINK_NAV=6`、`EXTRAS_NAV=7`）。
- 新 `core/terracotta.py`：只通过陶瓦联机的本机 HTTP 接口干活，不改它的程序。`install()` 从 gitee 优先下 `terracotta-0.4.2-windows-x86_64-pkg.tar.gz`（8.1 MB，实测 4.9 s），只解出包里的 `terracotta.exe` 和 `VCRUNTIME140.DLL` 落到 `.minecraft\terracotta\`（其余成员不落盘）；`start()` 用 `--hmcl <port文件>` 起进程，端口从 `%TEMP%\ml-terracotta-port.json` 读，读前还会先试 `%TEMP%\terracotta\terracotta.lock`（2 字节大端）复用已跑的实例；HTTP 侧 `meta/state/home/host/join/goodbye`，`goodbye` 以「端口真的不通」为准，因为 panic 进程直接收摊来不及回 200。
- 新 `uiqt/link_page.py`：头部状态徽章 + 副标题 + 「返回待机 / 重新连接 / 退出联机」，两列卡（创建房间 / 填邀请码加入），房间卡显示房间码（可选中 + 复制）与成员名单（房主 / 本机 / 加入者 + 直连地址），底部 AGPL 署名与文档入口。下载与启动全在后台线程，界面 0.6 s 轮询 `/state` 只在 index 变大才刷新，进程没了 5 次失败即判掉线。
- 页面跟着主题走：`apply_all` 里调 `link.apply_theme()`，徽章底色用 accent 22% / 红色 22%，跟随 `alpha` 与 `radius`。
- 首次进页自动准备，装好后不再重复下载；组件只服务 Java 版，页面提示里写明了。
- 顺手修掉两个会炸的老 BUG：`ItemPanel._load_items` 的 `log` lambda 只收 1 个参数而 `core/items.py` 传 2 个（改 `quiet = lambda m, *a: ...` 并给错误分支包 try/except）；`Card`/`Btn` 被 Qt 删掉后还留在 `win.cards`/`win.btns`，切主题时 `restyle()` 抛 `RuntimeError: Internal C++ object already deleted`（构造函数里 `destroyed.connect(self._forget)` 自动摘除 + 循环里兜底 try/except）。
- 新增 `tools/_test_link.py`（43 项）：自带假 Terracotta（`ThreadingHTTPServer` 实现 `/meta /state /state/scanning /state/guesting /state/ide /panic`），覆盖 HTTP 封装、解包只落 exe、`file://` 全流程安装、lock 文件解析（真实例占用时 SKIP）、页面状态渲染与按钮可用性、主题切换。`uiqt/test_app.py` 同步改成「九页都翻过」，全通过 0 失败。
- 真实链路直测：下载 4.9 s → 启动拿到端口 → `/meta` 回 `0.4.2`（EasyTier v2.5.0-terracotta.2）→ `host()` 进 `host-scanning` → `home()` 回 `waiting` → `goodbye()` 后 `Get-Process terracotta` 已无进程。游戏里没开局域网时停在 `host-scanning` 是正常。
- 新增 `--page=<key>` 启动参数（如 `MorningLauncher.exe --page=link` 直接开在联机页），给自动化验收和快捷方式用，平时没人传。
- 真机验收：`tools/_shot_link.py` 抓浅色/深色（`uiqt/qt-link-light.png`、`qt-link-dark.png`），`tools/_shot_exe_link.py` 起打包好的 exe 开在联机页用 `PrintWindow` 抓图（`uiqt/exe-link.png`，这台机器 `CopyFromScreen` 报句柄无效，只能 PrintWindow）：侧栏「设置 → 联机 → 额外功能」顺序正确，exe 里陶瓦联机也能起来到待机（端口 62723 / 62938），署名行可见。
- 已重打 exe（46.2 MB，2026-12-16 00:00）与 `MorningLauncher-exe.zip`。

## 2026-12-18（五）实例页支持基岩版（修「实例只可以管理 java 版」）

- 根因：实例页只喂了 `meta.list_versions(mc_dir)`（纯 Java），基岩实例（`.minecraft\bedrock_versions\<名字>` 的解包目录）完全没走这条路，所以基岩平台下实例页还是列 Java 版本。
- 实例页改为**跟着顶栏 Java / 基岩 切换**（跟内容页一致，两种实例控件差别太大，不混排）：新增 `_bedrock_inst_rows()` 把 `bedrock.list_instances(versions_root())` 转成统一字典（`id`=目录路径、`kind="bedrock"`、GDK/UWP、包身份、版本），`_refresh_instances()` 按平台分支，`inst_sub` 副标题同步换文案；`_select_inst()` 基岩分支写 `last_bedrock_instance`/`bedrock_instance` 并同步启动页下拉与内容页实例下拉，内容页四个分类立刻跟着换目录。
- 基岩详情 `_render_bed_detail()`：标题 + 「基岩版 / GDK 实例 / UWP 实例」徽章、路径、后台统计行、实例信息网格（版本 / 目录名 / 包身份 / 游戏数据）、说明（改名复制不支持——包注册名跟目录绑死）、按钮「打开目录 / 设为启动实例 / 删除」。改名前后的复制/重命名在基岩侧直接拦下并给提示，不再静默失败。
- 顺手修掉两个会伤数据的 BUG：①`instances.delete()` 原来手写 `shutil.move` 把**整个版本目录**扔进回收站，还原时又被当存档塞进 `saves`；现统一走 `gamedata.recycle_instance()` 并在桶里写 `.instance.json` 标记，`list_recycle()` 把 `instance` 挂回条目，回收站页显示「Java 实例 / 基岩实例」，还原时 Java 回 `versions`、基岩回 `bedrock_versions`。②`bedrock.inspect_dir` 单次实测 1.43 s、`guess_family_from_dir` 2.85 s（每次起 PowerShell 读 FileVersion），实例页一刷新就卡死；改成按「绝对路径 + 目录 mtime」缓存（`_INSPECT_CACHE`，超 64 条清空），统计线程也不再在里面调 `bed_family`。
- `set_platform()` 补一句 `_refresh_instances()`：以前切平台只换内容页，实例页留在上一端的列表和详情里——真机截图抓到的就是这个（点「基岩版」后底部还是 3 个 Java 实例）。
- 新增 `tools/_test_inst_bed.py`（34 项，全通过）：基岩识别/列出/默认选中/副标题/卡片数/后台统计出世界与包数量与占用/选中同步到配置与内容页下拉/基岩不给复制改名/删除真移走/回收站标 bedrock/还原回 `bedrock_versions` 且没塞进 `saves`/Java 侧不受影响/空状态提示。
- 回归：`_test_content_inst` `_test_link` `_test_launch_progress` `_test_theme` `_test_switch` `_test_item_panel` 全 FAIL=0；`uiqt/test_app.py` 只剩「全部版本窗口 rows=0」一项，是当前网络请求失败（状态栏 `version_manifest_v2.json` 请求失败）导致，与本改动无关。
- 真机验收：`tools/_shot_exe_instances.py`（起 exe 开实例页抓 Java/基岩两张）与 `tools/_shot_inst_bed.py`（`ML_QPA=windows` 出图，`uiqt/inst-bed.png` / `inst-java.png`）——基岩平台下实例页只列 1 个 `1.26.7003.0`（GDK 实例），详情是版本/目录名/包身份/游戏数据，按钮三个。
- 顺手把后台统计线程的 self.bus.stats.emit(...) 包了 try/except RuntimeError：窗口关掉时 Qt 已经把 bus 删了，旧写法会喷「Signal source has been deleted」。已重打 exe（46.2 MB，2026-12-18 20:32）与 MorningLauncher-exe.zip，回归全绿。

## 2026-12-19（六）删掉两句会误导人的提示

- 设置页基岩小贴士「GDK 实例靠 preload 里的补丁 DLL 才以完整版启动，一个都不注入就是 Demo」→ 去掉后半句，只留「…才以完整版启动」。
- 启动页基岩注入说明：`preload` 为空时原来写「preload 是空的：GDK 实例会以 Demo 启动，把补丁 DLL 放进实例的 preload 文件夹」，改成「preload 是空的，把补丁 DLL 放进实例的 preload 文件夹」；`core/bedrock.py` 启动时的同类日志也一起去掉 Demo 说法。
- 下载页搜索中提示里的「CurseForge 走镜像，慢一点」两处（`_dl_tick` 的计时行、`search()` 的起手行）删除，只留「搜索中… Ns（第 N 页）」。`cf` 变量仍在用于分支请求，没有动逻辑。
- `py_compile` 通过；`_test_inst_bed`（34 项）、`_test_content_inst`、`_test_link` 回归全绿；实测 `dl_hint` 文本为「搜索中… 0s（第 1 页）」，`uiqt/ui/core` 里已搜不到 Demo 与「走镜像，慢一点」。
- 已重打 exe（46.2 MB，2026-12-19 13:48）与 `MorningLauncher-exe.zip`。

## 2026-12-19（六）Java 版启动提速

先量了一遍，别猜：点「启动游戏」→ 进程拉起，启动器自己只花 **0.11~0.18 s**（`doctor.inspect` 0.37 s 里大头是一次性的 `java_need`，其余都是 `isfile`）。真正的时间全在游戏进程里，实测（26.4 原版，Java 25，H 盘 HDD，GTX650）：
`0 s 拉起 → 4~5 s 数据修复器 → 12 s Setting user → 13.8 s 窗口`。

- 关掉离线时的微软服务发现：authlib 6（26.x）启动必拉 `discovery → 用户属性 → Realms`，本机 DNS 单次 1.2 s，串起来白等 ~2 s 还刷 401/Realms 报错。`launcher_java.prepare` 现在给**离线账号**（token 为 0）加 `-Dminecraft.api.discovery.host=http://127.0.0.1:1`，连接立刻被拒、失败即返回；online 账号不加。实测 12.9 s → 11.0 s（同一台机器、同一版本）。
- `-Xms` 直接等于 `-Xmx`（原来是 min(内存,1024)），进游戏时不再反复扩堆；补 `-XX:+UseG1GC -XX:+ParallelRefProcEnabled -XX:MaxGCPauseMillis=100`、`-Djava.net.preferIPv4Stack=true`、`sun.net.client.default*Timeout=2000/3000`（慢 DNS 下不让别的 HTTP 也干等）。
- `meta.extract_natives` 不再每次启动清空重解：写 `.natives.stamp`（源 zip 路径+大小+mtime），没变就直接用（1.12 及更早版本每次本来要重写几十 MB）。
- 等待窗口的轮询 0.8 s → 0.3 s；进度条不再是「卡在 96%」：按游戏日志关键字推进到 `游戏已启动，正在初始化数据修复… / 正在装配玩家与资源索引… / 正在创建图形后端… / 窗口已创建 / 正在加载资源包…`，同时每 3 秒追加「游戏正在加载…（已等 N 秒）」，Java 和基岩一样能看到真实阶段。
- 试过但**没采用**：AppCDS（`-XX:+AutoCreateSharedArchive` 首跑 120 秒都没出窗口，放弃）、`-XX:TieredStopAtLevel=1`（13.4 s vs 14.2 s，在噪声内且会拖低帧率）。
- 顺手修了 `tests/test_core.py` 两处只在 Linux 下成立的断言（`/usr/bin/java` 不存在导致 prepare 直接抛、只认 `libglfw.so`），并补了「Xms=Xmx」「离线跳过服务发现」「natives 已解过不重解」三条断言：`test_core` 40/40、`test_loaders` 15/15、`_test_launch_progress` `_test_nowindow` `_test_inst_bed` `_test_content_inst` 全绿。
- 已重打 exe（46.2 MB，2026-12-19 16:2x）与 `MorningLauncher-exe.zip`。

## 2026-12-19（六）基岩「皮肤包」能管了

用户一句「皮肤包无法管理」，查出来是三个叠在一起的毛病：

- **第四个标签被禁用**：`_sync_platform()` 里还留着「基岩没有光影」的老逻辑，`content_tabs[3].setEnabled(not bed)` —— 基岩下「皮肤包」按钮是灰的，点不动，页面永远停在「世界」。现在第四个分类两端都有内容（Java 光影 / 基岩皮肤包），直接不禁用了。
- **导入落到错误目录**：`gamedata.import_addon()` 只分 behavior / 其它，`.mcpack` 皮肤包被扔进 `resource_packs`，所以「皮肤包」里永远看不到刚装的东西。改为 `ADDON_FOLDERS = {behavior, resource, skin}` 三分，皮肤包进 `skin_packs`；包目录名取 manifest 的 `header.name`（以前是 `ml_addon_xxxx` 这种临时名），重名自动加 `(2)`。
- **导入后不刷新**：`_import_content` / `_import_bedrock_addon` 只刷「存档 + 模组」，现在统一 `_refresh_content_all()` 刷四个分类；下载页 `_install_bedrock` 装完也刷。

顺手：
- 新增 `gamedata.normalize_pack_dir()`：`.mcpack` 里 manifest 躺在一层子目录时把内容提上来（不然游戏也认不出）；下载页装包同样走它。
- 新增 `gamedata.skin_count()` / `pack_title()`：皮肤包行显示游戏里的真名 + 「N 款皮肤」。
- 皮肤包行不再给「禁用/启用」（基岩皮肤没有开关，改 `.disabled` 后缀只是骗自己），换成「目录 + 删除」。

验证：`tools/_test_skin_pack.py` 14 项（落到 skin_packs、扫得到、重名不覆盖、禁用/启用、删进回收站再还原、套娃包、资源包仍进 resource_packs 全部 OK）；`tools/_test_content_tab.py` 7 项（基岩第四个标签可点、点了页面真切过去、高亮跟手、切回 Java 变「光影」仍可点）；`_test_inst_bed` / `_test_content_inst` / `_test_switch` / `test_core` 40/40 / `_test_nowindow` 18 项全绿。真机 exe 抓图 `uiqt/exe-content-skin.png`：皮肤包页列出 `wym（6 款皮肤）`、`Steve 皮肤包（3 款皮肤）`，带「目录 / 删除」。

已重打 exe（46.2 MB，2026-12-19 20:25）+ `MorningLauncher-exe.zip` 覆盖根目录。

## 2026-12-19（六）拖进来就导入

窗口现在整块接住拖进来的东西（`ML.setAcceptDrops(True)` + `dragEnter/dragMove/dragLeave/drop`），松手先认类型再落到该去的地方，跟点「导入」走同一条路 `_import_paths()`。

认类型是新模块 `core/dropdetect.py`，只读文件名和包里几个标志文件，不解压：

| 拖进来 | 判定依据 | 落到哪 |
|---|---|---|
| `.mcpack` `.mcaddon` / 含 `manifest.json` 的文件夹 | manifest 的 `modules[].type` | 基岩 comj 下 `behavior_packs` / `resource_packs` / `skin_packs`（按模块分） |
| `.mcworld` / 含 `level.dat` 的 zip | `level.dat` | 当前平台的存档目录（基岩是 `minecraftWorlds`） |
| `.jar` | 后缀 | 当前 Java 实例的 `mods` |
| 含 `pack.mcmeta` 的 zip/文件夹 | 有 `shaders/` 就是光影 | `shaderpacks` / `resourcepacks` |
| `.mrpack` / 含 `modrinth.index.json` | 索引文件 | 后台线程 `catalog.install_mrpack`，进度打进日志 |
| 其它 | — | 跳过并在日志说明原因 |

顺手修的：
- **`.mrpack` 之前点了没反应**：`_import_content` 调 `self._install_pack()` 这个方法根本不存在，异常被吞成「导入失败」。现在走 `_drop_modpack`（后台线程 + 进度），这条老坑一起没了。
- 拖拽时有反馈：`DropHint` 盖一层虚线 + 「松手就导入：N 个项目（基岩包 等）」，离开窗口自动收起。
- 输入框不再抢文件拖放（`QLineEdit`/`QPlainTextEdit` 关掉 acceptDrops），存档详情、回收站这类后建的页面也会再扫一遍。
- `gamedata` 抽出 `_place_pack()` / `import_pack_dir()`，解包和「直接拖一个包目录」共用一套落盘逻辑。

验证：`tools/_test_drop.py` 21 项全过（六种类型认得准、拖拽事件被接受、提示层出现又收起、皮肤包进 `skin_packs`、mcaddon 里行为包/资源包各进各的、存档进 `minecraftWorlds`、资源包/光影/模组各进各的、txt 被跳过、文件夹也能拖）。回归 `_test_skin_pack` / `_test_content_tab` / `_test_inst_bed` / `_test_content_inst` / `test_core` 40/40 / `_test_nowindow` 18 项全绿。`_test_switch.py` 有一项「初始有结果」失败，是开屏热门列表的网络时序（2 秒内还没回落），同一脚本后半段「网络回来后有结果 24」是过的，跟这次改动无关。

已重打 exe（46.3 MB，2026-12-19 20:43）+ `MorningLauncher-exe.zip`，冒烟起进程正常。


## 2026-12-20 换页不再硬切：淡入 + 轻微横移

新增 `uiqt/app.py` 里的 `SmoothStack(QStackedWidget)`，替掉原来 6 个裸 `QStackedWidget`
（主 stack、内容页、下载页、Java 版本详情、设置页、存档详情里的小标签）。切页那一刻
`currentIndex` 立刻就是新页（逻辑、数据、日志都不受影响），视觉上新页 0→1 淡入、
同时从点击方向平移 12–18 px 就位，缓动 OutCubic，默认 190 ms；内层小标签按 0.72–0.86
倍时长错开，看起来是"大页慢、小标签快"。

三条保命规矩（写进类注释了）：
- 窗口没显示 / 页不可见 / 动效关掉 → 直接切，启动一点不拖慢（`go(0)` 在建界面时就跑，那时 stack 还没 show）；
- 每次切换先 `_tidy()`：停旧动画、摘 `QGraphicsOpacityEffect`、把页摆回 layout 算的位置，连点导航不会留半透明残影；
- 只动 opacity 和平移，不缩放不重排，页里的滚动位置和列表内容不会被重置。

设置 → 外观 多了「页面转场」：关闭 / 快 120 / 标准 190 / 慢 280，配置项 `ui_anim`、`ui_anim_ms`
（`core/config.py` 已补默认值）。关掉就是纯硬切。

实测单帧渲染（1280×860，本机）：下载 4.3 ms、内容 6.4 ms、设置 7.9 ms、联机 22.4 ms，
最重的联机页也还有约 45 fps，够丝滑。

验证：`tools/_test_anim.py` 29 项全过（含"起始不透明度≈0"、"中途 0.05<op<0.98"、
"结束后特效被摘掉且位置归位"、连点、内层标签、`setCurrentWidget`、关动效、动画中改尺寸）。
回归 `_test_content_tab` / `_test_drop` / `_test_skin_pack` / `_test_switch` / `_test_theme` /
`_test_pager` / `_test_item_panel` / `tests/test_core` 40/40 全绿。
真窗口 + 打包后的 exe 都抓了中间帧：`uiqt/anim-real-mid.png`（真窗口）、`uiqt/exe-anim-mid.png`（exe，
下载页淡入到六成、24 条结果已在下面），到 `exe-anim-end.png` 完全不透明、位置正确。

已重打 exe（48.5 MB，2026-12-20 19:04）+ `MorningLauncher-exe.zip`，起进程点导航实测通过。


## 2026-12-20 下载页并成两栏（游戏跟平台走）+ Java/基岩互切也做动画

**下载页只有两栏**：`模组内容` / `游戏`。Java 还是基岩不再让下载页自己选一遍，
直接跟顶栏那个 Java 版 / 基岩版开关走：

- `dl_tab(key)`：0 = 模组内容，1 = Java 原版清单，2 = 基岩原版清单（1/2 仍可显式指定，截图和测试脚本一直这么用）；
- `dl_game()`：点「游戏」时按 `self.platform` 落到 1 或 2；
- `_dl_sync_platform()`：挂在 `_sync_platform()` 里，切平台时如果正停在「游戏」，自动换成那一端的清单；停在「模组内容」就不乱跳，只换副标题；
- 两块清单的控件原样保留（`jv_stack` / `gd_list` 等），只是外面少了一个标签，`_dl_source_changed` 现在 java / gdk 都会按当前页刷新。

**平台切换动画**：`SmoothStack.flash(start_op=0.32, rise=8)` —— 页面没换、只是内容整体重画时，
原地从 32% 不透明度淡入 + 上移 8px 就位，`set_platform()` 最后调用 `_flash_switch()`。
和换页那套共用 `_run()`（`_play` 现在也走它），所以收尾、连点、改尺寸的保护全都一样。

顺带：`uiqt/test_app.py` 的「下载三条栏」断言改成两条栏 + 游戏落到 Java 清单；
`tools/_test_uwp.py` 里写死的 GDK 条数（34 / 62）改成 ≥25 / ≥30 —— 微软这两个月又发版了，
实测现在是 35 / 62，跟本次改动无关。

验证：`_test_anim.py` 连跑三次全过（40 项，新增平台切换淡入、两栏、游戏跟平台、停模组内容不乱跳、关动效）；
`uiqt/test_app.py` 端到端全过（含「下载两条栏」「游戏按平台落到 Java 清单」「Java 清单 936 条」「基岩 UWP 185 条」「GDK 35 条」）；
`_test_pager` / `_test_uwp` / `_test_cf` / `_test_uwp_all` / `_test_switch` / `_test_content_tab` / `_test_inst_bed` / `_test_drop` / `test_core` 40/40 全绿。
截图：`uiqt/dl-java.png`（两栏 + Java 清单）、`uiqt/dl-flash.png`（切基岩那一下 32% 不透明度）、`uiqt/dl-bedrock.png`（基岩清单）。
