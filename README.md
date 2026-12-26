# ML · Morning Launcher

> 一个窗口管 **Java 版 + 基岩版** 的 Minecraft 启动器，PCL 式界面。界面是 Qt（PySide6），逻辑层 `core/` 只用 Python 标准库；Windows 10/11 双击 `MorningLauncher.exe` 即用，不用装 Python。

- 左侧 52px 竖排图标导航（启动 / 实例 / 内容 / 下载 / 账号 / 设置 / 联机 / 额外功能 / 日志），按钮是 40px 正圆、图标是自绘的黑白线稿（`QPainter` 画，不用 emoji），选中项变成主题色圆底；名字放在悬停提示里。
- 顶部条：品牌 + 当前版本胶囊 + 刷新 / 目录诊断。
- 启动页左栏是账号与启动：「档案选择」入口 + 版本选择下拉、**Java / 基岩切换**。
- 两个平台共用一套界面，右上角点一下就切，不用开第二个窗口。
- Java 模式：左栏是档案入口 + 版本选择下拉 + 账号；右栏是版本详情 + 收起状态的基岩卡（只显示检测结果）。
- 基岩模式：左栏换成基岩图标与实例摘要；右栏铺满基岩卡，显示实例/包族名/AUMID、启动说明，主「启动基岩版」按钮落在卡片底部，存档目录、商店安装是次级操作。
- 两边的目录各存各的：切平台不改另一个平台的设置。

**实例与内容管理**

- **实例**：一个版本目录就是一个实例。可改显示名、单独分配内存、填 JVM 参数、指定 Java、写备注；支持复制（版本文件用硬链接，省空间）、重命名、删除到回收站。
- **实例隔离（默认开启）**：存档 / 模组 / 资源包 / 配置写进实例自己的 `versions/<id>`，不再落到 `.minecraft` 根目录，多个实例互不干扰；实例页的勾选框可以随时关掉，关掉后游戏回到共享的 `.minecraft`，实例目录里的文件不会删。首次开启（以及老实例第一次以隔离方式启动）会问一次是否把 `.minecraft` 里现有的存档 / 模组复制进来：只复制、不删除原件，也不覆盖实例目录里已有的文件；中途失败不写完成标记，下次会再问/重试。
- **基岩版本隔离（参考 BedrockBoot）**：每个实例一套自己的存档/世界/设置。开启时把 `%APPDATA%\Minecraft Bedrock*` 指到 `<实例>\config\BedrockBoot2\isolation`（目录联接，游戏无感），关掉就指回 `bedrock_data` 的共享目录；首次开启会把当前存档复制一份进隔离目录，世界不会丢。开关在 设置 → 基岩 → 「版本隔离」，配置项 `bedrock_isolate`（默认开）。UWP 实例与 BedrockBoot 一样不支持隔离。
- **基岩数据外置**：基岩版把存档/世界写在 `%APPDATA%\Minecraft Bedrock*`、临时缓存在 `%LOCALAPPDATA%\Temp\Minecraft Bedrock`，都在 C 盘。游戏按这段目录所在卷的剩余空间决定要不要弹「您的存储空间即将不足」，所以 C 盘一紧它就闹。设置 → 基岩 → 「基岩版数据目录」可一键搬到 `<根>\.minecraft\bedrock_data`，原位只留目录联接（junction），游戏照旧按原路径读写、空间算在大盘上；C 盘剩余不足 20 GB 时启动器启动时自动搬（`bedrock_data_external`，只搬一次）。启动日志会打印每个存档卷的剩余空间，出问题时一眼看清是哪个卷吃紧。
- **安装包解包不怕出错**：GDK 解包先进 `<目标>.staging-<时间戳>` 临时目录，成功后才替换；实例已存在时只并入游戏文件、保留 `config`（存档/隔离）与 `preload`（DLL 模组），失败则原实例原样不动。
- **内容**：Java 版管存档 / 模组 / 资源包 / 光影，基岩版管世界 / 行为包 / 资源包 / 皮肤包。支持导入、搜索、分页、启用/禁用（`xxx.jar.disabled`）、打开目录、回收站还原。
- **存档额外功能**：备份成 zip（跳过 `session.lock`，正在玩也能备份）、导出行 `.mcworld`（基岩版可直接导入游戏）、导入时自动识别套了几层文件夹、重名自动加序号。
- **额外功能**：侧栏「额外功能」进去先是一张功能清单，点哪张才进哪个功能（以后加功能就往这张清单里加一条）。目前三个：**指令生成器**（选指令、填参数、出命令，平台跟随启动器上方的 Java / 基岩开关）、**皮肤包制作**（选几张 64×64 皮肤 PNG、每张起中文名、给整包起名，生成 `.mcpack` 或者一键装进当前基岩实例，进游戏在「更衣室 → 皮肤包」里选）和**地图编辑器**（类似 Amulet 的缩小版，2D 俯视按 Y 层编辑）。列表页先选**游戏**再选世界：下拉里是「当前存档目录 + 每个开了版本隔离的 Java 实例 + 每个基岩实例 + 商店安装版 + `.minecraft/bedrock_data` 里的存档」，选哪个就改哪个，选过的会记住；编辑器里还有**维度**下拉（主世界 / 下界 / 末地，Java 没有那一维会标「（无）」，基岩没进过的维度会提示还没区块并自动退回）。2D 是俯视切片：画笔（1–9 格圆形笔头，拖动连续画）/ **删除**（工具行第二个按钮「删除」：点一下或拖动把当前 Y 层的方块删成空气，笔头大小照样生效，可撤销重做）/ 矩形选区（填充 / 替换成当前方块）/ 吸管 / 按 Y 层切片（「地面」一键跳到光标列地表）/ 右键或中键平移、滚轮以光标为中心缩放；**当前 Y 层是空气的格子会自动透出底下最近的非空气方块**（按差几层压暗显示、越深越暗，鼠标悬停的方块信息会多一行「底下透出：方块 · Y …」；只影响显示，点下去改的仍是当前 Y 层；每列结果按「存档 + Y + 撤销/重做次数 + 维度」缓存，重画一次 <15ms）。（只做 2D 俯视编辑，3D 视图已移除。）编辑支持 Ctrl+Z 撤销、Ctrl+Y 重做，未保存就返回要按两次防误触；**撤销回保存点后会自动变回「没有未保存改动」**。Java 版直接改 `region/r.x.z.mca`（1.18+ `block_states`、1.16–1.17 与 1.13–1.15 的调色板打包都认，gzip / zlib / 未压缩 / LZ4 / 外部 `.mcc` 都能读；**26.4 的新布局 `dimensions/minecraft/<维度>/region` 和字符串 / `{"":name}` / `{"id":..,"properties":..}` 三种新调色板也认，写回按原风格写，不会把存档改成老结构**），基岩版直接改 LevelDB 里的 `SubChunkPrefix` 记录（v8 / v9，NBT 调色板与运行时 ID 调色板都认；子区块里方块的存储顺序是 **XZY**：下标 = `(x<<8)|(z<<4)|y`（y 最快，跟 Java 的 YZX 相反）；主世界 10 字节键、下界/末地 14 字节键，写回时维度不会丢）。保存前自动备份：Java 把要改的 `.mca` 复制成 `.bak-时间`，基岩把整个 `db` 复制成 `db.bak-时间` 再把改动写成一条新的 WAL；存完当场回读校验，存坏了只会「没改成」，原存档不会半截被写坏）。
- **不覆盖、可后悔**：导入重名不覆盖原文件；删除一律进 `.recycle/<时间戳>/`；改配置是原子写入，界面和后台线程同时写也不会写坏。

**改存档（Java / 基岩都能改）**

在世界行点「详情 / 编辑」直接进下一页（不弹窗），不用进游戏：

- 世界名、游戏模式（生存/创造/冒险，Java 还有旁观）、难度、允许作弊
- Java 的极限模式
- 常用游戏规则：保留物品、生物破坏、昼夜循环、天气循环、生物生成、火焰蔓延、自然回血、立即重生、死亡消息、命令方块输出、命令反馈、随机刻速度；基岩另有显示坐标、PVP、TNT 爆炸、摔落/火焰/溺水伤害、生物掉落、幻翼生成、重生点爆炸
- 保存前自动备份 `level.dat.bak-时间`，写文件走临时文件 + 替换；存档正在游戏里打开会直接拒绝，并提示先退出
- Java 1.21.11 起规则名改成下划线风格：世界里有这条规则就原地改，没有就新旧两套名字都写，两个时代的版本都能生效
- **基岩版玩家数据（物品栏 / 末影箱 / 生命 / 饥饿 / 等级 / 坐标）**：这些在存档 `db\` 的 LevelDB 里。启动器自己解析 LevelDB（Snappy、SSTable、WAL），取出 `~local_player` 的小端 NBT 改完，写进**一个新的 WAL 文件**（编号取现有最大 + 1，一定大于 MANIFEST 里的 `log_number`，游戏下次启动必然回放），记录头 crc 按 LevelDB 的规矩算（`mask(crc32c(type + 内容))`），seq 取全库最大 + 1。不重写 `.ldb`、不动 MANIFEST；写前整库备份成 `db.bak-<时间>`，写完立刻回读比对，对不上就当场报错。**游戏开着时拒绝写入**（运行时会把 db 盖回去），世界还没进过（没有 `~local_player`）则提示先进一次游戏

- **附魔编号两套表**：Java 和基岩的附魔数字 id 不一样（Java 锋利 = 16，基岩 16 = 精准采集、锋利 = 9），写基岩存档时按 `BED_ENCHANTS` 那张表换算，界面上只显示名字，不用记数字

**下载中心**

页面上方先分平台（Java 版 / 基岩版），再分来源（Modrinth / CurseForge），下面的分类跟着变：

| | Java 版 | 基岩版 |
|---|---|---|
| 分类 | 游戏 / 整合包 / 模组 / 资源包·光影 / 地图 | 附加包 / 地图 / 皮肤 / 材质包 |
| 数据源 | Modrinth（免 Key）+ CurseForge | CurseForge 的 Bedrock 专区 |

- **游戏**：官方 manifest 的 release 清单，点「安装」就地下载 client jar、libraries、assets 并校验 sha1；也能装 Fabric/Quilt。
- **整合包**：Modrinth 的 `.mrpack` 与 CurseForge 的 `manifest.json` 两种格式都能装——逐个下载模组、校验、展开 overrides，装完告诉你需要哪个游戏版本和加载器。
- **模组 / 资源包 / 光影**：按分类落到 `mods`、`resourcepacks`、`shaderpacks`。
- **地图**：CurseForge 有 Worlds 分类可直接下；Modrinth 没有地图检索，这一栏走文件导入（zip 自动找 `level.dat` 所在层，解到 `saves/<地图名>`）。
- **基岩版附加包 / 皮肤 / 材质**：从 CurseForge 下载 `.mcpack/.mcaddon/.mcworld`，复制到基岩实例目录；Windows 上还会交给 Minecraft 自己完成导入。
- **基岩 DLL 模组（preload）**：DLL 放实例的 `preload` 文件夹（BedrockBoot 的预加载目录就是它，两边可互搬）。启动时先用 `CREATE_SUSPENDED` 起游戏，把勾选的 DLL 全部 `LoadLibrary` 进去，再 `NtResumeProcess` 恢复运行——DLL 在游戏主线程跑起来之前就已经在进程里，等于真正的预加载。下载页「基岩 DLL 模组」卡片里可以勾选启用 / 添加 / 删除，注入开关存 `bedrock_inject`。

**CurseForge：默认走 MCIM 镜像，开箱即用**

CurseForge 官方接口不接受匿名请求（直接访问 401/403），所以程序**首次启动就把 API 地址默认设成 MCIM 镜像**（详见下一节）——不填任何 Key，切到 CurseForge 源就能搜索、能装，基岩专区也在。

什么时候需要自己申请 Key：

- 镜像挂了或限流（第三方免费服务，无法保证 100%）
- 你想走官方接口、要最稳的链路
- 你在大批量下载，需要自己的配额

申请地址 `console.curseforge.com`，拿到后填进「设置 → CurseForge」，把 API 地址清空即可。程序在**下载文件和整合包里的每个模组时都会带上 Key**——2026 年 7 月起 `edge.forgecdn.net` 也要求鉴权，只配检索不配下载会在中途 401。

### 用 MCIM 镜像：不用申请 Key 也能全功能

**默认就是它**：`config.json` 里的 `curseforge_base` 初值即 `https://mod.mcimirror.top/curseforge/v1`，老配置若两栏都空也会在启动时自动补上。设置里另有「用 MCIM 镜像」按钮，一键填好地址并清空 Key。这是国内社区维护的 CurseForge 转发服务（BedrockBoot 等项目也在用它），**搜索、基岩专区、整合包全都可用**。

实测（2026-11-30）：

| 项目 | 结果 |
|---|---|
| 分类接口 `/categories?gameId=` | Java 148 个、基岩 63 个，classId 与官方一致 |
| Java 模组搜索 | 正常，classId 6 / 4471 / 6552 / 12 / 17 |
| 基岩附加包搜索 | 1972 条命中，classId 4984 |
| 基岩地图 / 皮肤 / 材质 | 6913 / 6925 / 6929 |
| 文件下载 | 返回的 `edge.forgecdn.net` 直链常 404，自动换 `mediafilez.forgecdn.net` 即可下（PK 头正常） |

适配细节（都在 `core/curseforge.py`）：

- `classes()` 优先走 `/categories?gameId=`，因为镜像没有 `/games` 端点，原来那套反查会直接空掉
- `_raw()` 允许"没有 Key 但有自定义地址"，否则镜像请求会被本地拦住
- `fetch()` 在两个 CDN 域名之间自动回落
- `class_id()` 只在 `isClass=True` 的大类里匹配，避免 `Skins` 匹配到子分类

> 镜像毕竟是第三方服务，可能限流或临时故障；真遇到问题，填官方 Key 仍然是最稳的。

### 基岩版的免费资源站

基岩附加包不像 Java 模组那样有统一 API，内容主要散在几个第三方站。程序不硬抓这些页面（结构一变就废），而是在「下载 → 基岩版 → 地图/附加包」里放了一排入口：

| 站点 | 内容 | 特点 |
|---|---|---|
| MCPEDL | 附加包 / 地图 / 皮肤 / 材质 | 基岩内容最全，页面直给 `.mcpack/.mcaddon` |
| Bedrock Tweaks | 材质、性能与体验优化 | 分类清晰，适合原版增强 |
| Modbay | 附加包 / 地图 | 较新的站，更新快 |
| CurseForge 基岩 | 全部基岩分类 | 有 Key 可在程序内直接搜；没 Key 就到网页下 |

下完把文件**拖回「导入基岩附加包」**（已支持一次选多个），程序自动按扩展名分派：`.mcworld` 进 `minecraftWorlds`，其余进 `imports`，Windows 上还会调用 Minecraft 完成系统级导入。

> 说明：MCPEDL 前面挡着 Cloudflare，机房/代理 IP 访问会 403，我无法稳定验证抓取结果，所以做成了「入口 + 本地导入」而不是内建爬虫——这样页面改版也不会坏。

### 不想申请 Key？还有一条免 Key 通道

把 CurseForge 的项目链接（或项目 ID）粘进搜索框回车，程序会走两个不需要 Key 的公开入口把东西取回来：

- `api.cfwidget.com`：拿到项目详情和**全量文件列表**（版本、加载器、文件名、大小）
- `mediafilez.forgecdn.net` / `edge.forgecdn.net`：按 fileID 换算出的直链，匿名可下（哪个不通自动换另一个）

实测：JEI 的 `1.20.1 + Fabric` 版本，1,801,469 字节，从点「安装」到落进 `mods/` 完整可读，反复三次一致。

三个限制是硬性的：

1. **不能搜索**——cfwidget 没有关键词接口，只能"我知道要装哪个"直接给链接
2. **基岩版不支持**——cfwidget 不索引 Bedrock 项目
3. **整合包不行**——包内几十个模组要靠官方接口逐个解析，必须填 Key

另外 CDN 匿名下载不是官方承诺（官方 2026 年起在推强制鉴权），哪天收紧就会回落成"请填 Key"的提示，不会静默失败。

设置里还留了一个「API 地址」输入框：如果你不想自己申请，可以填一个自己搭建（或信任）的代理地址，由代理那边持 Key，本地两边都可以留空。

**中文简介**

项目名和简介都是英文，下载页右上角「中文简介」默认开启：**英文标题下面会多一行中文标题**，简介也换成中文；关掉就回到原文。

- 翻译按 有道 → MyMemory → Google 的顺序尝试，都不用 API Key，某个不可达自动换下一个；全失败时保留原文并在底部提示原因。
- 译文缓存在程序目录 `translate_cache.json`，翻过的不再请求（上限 3000 条）。
- 已经是中文的项目会跳过（按汉字占比判断），不会出现「中文翻中文」。
- 服务可在「设置 → 下载页简介翻译」里固定成某一个，或直接关闭。

- 左栏：**「档案选择」**入口、**版本选择下拉**、账号下拉、大「启动游戏」按钮（下方显示当前版本），再下来是「版本设置」。
- 右栏是版本详情（图标、版本名、切换版本、内存、窗口、Java、补全依赖/安装版本/游戏目录），下面挂一张紧凑的基岩版状态卡。
- 页头右上角是 **Java 版 / 基岩版** 分段选择框，切换后整页跟着换：账号头像区→基岩图标区、大按钮文案与动作、右栏内容全部切换，选择会记到配置里下次沿用。

**Java / 基岩切换**

- 两个平台共用一套界面，右上角点一下就切，不用开第二个窗口。
- Java 模式：左栏是档案入口 + 版本选择下拉 + 账号；右栏是版本详情 + 收起状态的基岩卡（只显示检测结果）。
- 基岩模式：左栏换成基岩图标与实例摘要；右栏铺满基岩卡，显示实例/包族名/AUMID、启动说明，主「启动基岩版」按钮落在卡片底部，存档目录、商店安装是次级操作。
- 两边的目录各存各的：切平台不改另一个平台的设置。

**下载中心**

五个分类，全部装进当前游戏目录，不用自己挪文件：

- **游戏**：官方 manifest 的 release 清单（当前 100+ 个），点「安装」就地下载 client jar、libraries、assets 并校验 sha1；也能走「选择版本安装」装 Fabric/Quilt。
- **整合包**：Modrinth 检索，安装时按 `.mrpack` 规范逐个下载模组（sha1 校验，文件已存在且一致就跳过）、把 `overrides` 展开到实例根目录，并在完成提示里告诉你它需要哪个游戏版本和加载器。
- **模组**：检索后落到当前实例的 `mods`；关闭实例隔离时才是 `.minecraft/mods`。
- **资源包 / 光影**：按项目的 loaders 判断，落进 `resourcepacks` 或 `shaderpacks`。
- **地图 / 附加包**：Modrinth 没有地图检索，所以这一栏走文件导入——地图 zip 自动找 `level.dat` 所在层，解到 `saves/<地图名>`；基岩的 `.mcpack/.mcaddon/.mcworld` 复制到基岩实例目录，Windows 上还会交给 Minecraft 自己完成导入。

打开启动器后第一次进「下载」页会自动按下载量拉一遍热门模组，不用先点搜索。

检索支持按游戏版本和加载器过滤（版本默认取你当前选中的那个），列表显示下载量、支持的版本和加载器。所有网络请求都在后台线程，界面不卡；进度条在页面底部。

**中文简介**

项目名和简介都是英文，下载页右上角「中文简介」默认开启：**英文标题下面会多一行中文标题**，简介也换成中文；关掉就回到原文。

- 翻译按 有道 → MyMemory → Google 的顺序尝试，都不用 API Key，某个不可达自动换下一个；全失败时保留原文并在底部提示原因。
- 译文缓存在程序目录 `translate_cache.json`，翻过的不再请求（上限 3000 条）。
- 已经是中文的项目会跳过（按汉字占比判断），不会出现「中文翻中文」。
- 服务可在「设置 → 下载页简介翻译」里固定成某一个，或直接关闭。

**皮肤头像**

- 头像不再是画出来的假脸，而是直接读账号的皮肤 PNG：取头部正面 8×8 像素放大，1.8+ 皮肤的帽子/头巾层会按 alpha 叠加。
- 正版与 authlib 账号：从会话服务器 `session/minecraft/profile/<uuid>` 取 `SKIN` 地址下载，缓存在程序目录 `skins/`，下次直接读本地。
- 离线账号：在「账号」页点某个账号的「皮肤」，选一张 64×64（或 64×32）皮肤 PNG 即可。
- 没有皮肤、或下载失败，就用内置的 Steve 头像，不影响使用。

**Java 版** 和 **基岩版（Windows 商店版 / GDK 解包版）** 的我的世界启动器。
逻辑层 `core/` 只用 Python 标准库，界面是 Qt（PySide6）；发布时直接给 `MorningLauncher.exe`，双击就能用。

![启动页 · 基岩版](docs/qt-launch.png)
![下载页 · 两栏（模组内容 / 游戏）](docs/qt-download.png)
![模组内容 · 跟顶栏平台走](docs/qt-content.png)
![联机 · Java 陶瓦](docs/qt-link-java.png)
![联机 · 基岩 PaperConnect](docs/qt-paperconnect.png)

> 截图为界面预览（示例数据）。基岩版在非 Windows 系统会自动隐藏/置灰，这是设计行为。

布局参考 PCL（Plain Craft Launcher）：左侧窄图标栏、顶部品牌条、主界面「左边账号 + 大启动按钮，右边版本设置」，底部一条状态栏。默认浅色主题（可一键切深色）。**窗口是无边框自绘的**：没有系统那根白色标题栏，顶栏就是标题栏（按住能拖窗口、双击最大化/还原），右上角三个圆钮是最小化 / 最大化 / 关闭，窗口四角是圆的，边缘 7px 内可以直接拉伸改大小。

---

## 外观：明暗模式、主题色、背景

**深色 / 浅色**两套配色，设置 → 外观顶上一键切（点一下就生效，不用重开）：

- 深色：底 `#111318`，卡片微亮，文字近白（PCL 观感）
- 浅色：底 `#f2f3f6`，卡片纯白，正文用深色，日志区仍是浅底深字
- 两套的卡片/边框/次要按钮都由底色自动派生，不是写死的两套色值表；浅色下橙色主色会自动把按钮文字压成深色，避免白字压橙底看不清
- **默认是浅色**（新配置直接以浅色启动）；配置里 `theme_mode` 写 `dark` 才用深色

默认主题色是**晨橙 `#f0902e`**，按钮、导航高亮、滑块、进度条全部跟着走。

- **主题色**：设置 → 外观里有 8 个预设（晨橙 / 落日红 / 麦黄 / 草绿 / 湖蓝 / 青柠 / 藕紫 / 樱粉），也可以直接填 `#rrggbb`（`#f90` 这种三位缩写也认）。派生色（悬停亮色、暗态、按钮文字黑或白）由代码按亮度自动算，不用手配。
- **背景**：可选纯色（留空就跟随明暗模式：浅色 `#f2f3f6` / 深色 `#111318`），也可以挑一张本地图片（PNG / JPG）。图片会居中裁切铺满页面区域，**页面四周与顶栏会透出壁纸**，同时主色调自动取图片的暗化平均色，让卡片、侧栏跟壁纸一个色系，不会出现突兀的纯黑面板。
- **暗化 / 提亮**：0～90% 可调。深色模式下是压暗，浅色模式下是提亮并把整体往白里拉，保证文字对比度。
- **即时换肤**：点色块 / 切明暗立刻生效并写回配置，不用重开。只有背景色、背景图和暗化滑块点「应用背景并重开」，窗口原地重建（进程不退出，配置和登录态都保留）。

### 页面玻璃（半透明）

设置 → 自定义个性化 → 外观最下面一组：

- **关闭 / 半透明 / 全透明**三档，切换即生效，不用重开
- **半透明档**下面有 10%～90% 滑块：数值就是壁纸透出的比例，拖动时 120ms 防抖重算整页
- 配置项 `glass_mode`（`off` / `semi` / `full`）与 `glass_alpha`，新配置默认「半透明 45%」

实现方式：Qt 子控件吃 `background-color: rgba(...)`，是真的和底下的壁纸合成，不是贴一张近似色。
**整窗只有一块玻璃**：窗口本身（`Backdrop`）画壁纸 + 圆角裁切 + 一层玻璃，所以页面、顶栏、底栏都是透明的，
壁纸从它们背后直接透出来；真正有底色的是页面里的卡片和卡片内的小块，越往里越实、多一条 1px 边框，
文字始终躺在实底上，滚动、缩放都不用重算贴图。

## 功能

**界面（PCL 式布局）**

- 左侧 52px 竖排图标导航（启动 / 实例 / 内容 / 下载 / 账号 / 设置 / 联机 / 额外功能 / 日志），按钮是 40px 正圆、图标是自绘的黑白线稿（`QPainter` 画，不用 emoji），选中项变成主题色圆底；名字放在悬停提示里。
- 顶部条：品牌 + 当前版本胶囊 + 刷新 / 目录诊断。
- 启动页左栏是账号与启动：「档案选择」入口 + 版本选择下拉、**Java / 基岩切换**。
- 两个平台共用一套界面，右上角点一下就切，不用开第二个窗口。
- Java 模式：左栏是档案入口 + 版本选择下拉 + 账号；右栏是版本详情 + 收起状态的基岩卡（只显示检测结果）。
- 基岩模式：左栏换成基岩图标与实例摘要；右栏铺满基岩卡，显示实例/包族名/AUMID、启动说明，主「启动基岩版」按钮落在卡片底部，存档目录、商店安装是次级操作。
- 两边的目录各存各的：切平台不改另一个平台的设置。

**下载中心**

五个分类，全部装进当前游戏目录，不用自己挪文件：

- **游戏（Java 版）**：页面内直接内联「添加游戏版本」三步向导，不再弹窗 —— ① 选类型（原版 / Fabric / Forge / NeoForge / OptiFine）→ ② 选游戏版本（官方 manifest，先列最新 24 个，「显示更多」往下翻）→ ③ 选加载器构建，点「安装」当场开跑。进度条和日志就在卡片底部滚动。
  - 原版：拉 client jar、libraries、assets，逐个校验 sha1。
  - Fabric：取 `meta.fabricmc.net` 的 profile json 写成版本文件；没有对应原版会先自动装原版。
  - Forge / NeoForge：从 BMCLAPI 取安装器 jar，用本机 Java 无头跑 `--installClient`，装完自动补全库与资源。
  - OptiFine：从 BMCLAPI 直接下 jar 放进当前实例的 `mods`（它本身是补丁型 mod，不需要安装器）。
- **游戏（基岩版）**：和 Java 一样在本页解决，不弹窗 —— 「安装 / 更新」卡片显示已装版本，「下载基岩版版本」卡片直接列正式版 / 预览版的版本与日期（数据来自商店版本库 `data.mcappx.com`，与 BedrockBoot 同源，含 667 个历史版本），点「下载并安装」就自己下带签名的 `.appx`（断线自动 Range 续传）再 `Add-AppxPackage`；已下架的版本只能「去商店」，本地 `.appx/.msix` 也能直接装。同一页还能登录 XBOX 账号（设备码授权，取 Gamertag / XUID），不必先进游戏。GDK 版（26.x 的 `.msixvc` 包）按 BedrockBoot 的做法下载到 `.minecraft/packages` 并校验 MD5，再用 BedrockLauncher.Core 的解码库解包成 `bedrock_versions/<版本>` 实例。启动走「注入补丁 → 跑 exe」：`preload\` 里的 `gdk_patch.dll`、`BedrockBoot.Cosmos.Preload.dll` 这类补丁会在游戏主线程起来之前被 `LoadLibrary` 进进程，这样进的是完整版；一个都不注入就是 Demo。启动页的基岩卡有「离线模式」开关：勾上就不注册包、不联网、不校验账号，直接起 exe（补丁照样注入），适合单机/断网。基岩没有加载器接口，附加包走「附加包」分类导入。
- **整合包**：Modrinth 检索，安装时按 `.mrpack` 规范逐个下载模组（sha1 校验，文件已存在且一致就跳过）、把 `overrides` 展开到实例根目录，并在完成提示里告诉你它需要哪个游戏版本和加载器。
- **模组**：检索后落到当前实例的 `mods`；关闭实例隔离时才是 `.minecraft/mods`。
- **资源包 / 光影**：按项目的 loaders 判断，落进 `resourcepacks` 或 `shaderpacks`。
- **地图 / 附加包**：Modrinth 没有地图检索，所以这一栏走文件导入 —— 地图 zip 自动找 `level.dat` 所在层，解到 `saves/<地图名>`；基岩的 `.mcpack/.mcaddon/.mcworld` 复制到基岩实例目录，Windows 上还会交给 Minecraft 自己完成导入。

**热门自动预取**：启动器一启动就在后台按下载量预取模组 / 资源包·光影 / 整合包三份热门（各前 24 个），进「下载」页直接铺满，不用先点搜索；之后每次进下载页还会静默刷新一次。搜索框、版本与加载器筛选、手动「热门」按钮全部保留。

检索支持按游戏版本和加载器过滤（版本默认取你当前选中的那个），列表显示下载量、支持的版本和加载器。所有网络请求都在后台线程，界面不卡；进度条在页面底部。

**中文简介**

项目名和简介都是英文，下载页右上角「中文简介」默认开启：**英文标题下面会多一行中文标题**，简介也换成中文；关掉就回到原文。

- 翻译按 有道 → MyMemory → Google 的顺序尝试，都不用 API Key，某个不可达自动换下一个；全失败时保留原文并在底部提示原因。
- 译文缓存在程序目录 `translate_cache.json`，翻过的不再请求（上限 3000 条）。
- 已经是中文的项目会跳过（按汉字占比判断），不会出现「中文翻中文」。
- 服务可在「设置 → 下载页简介翻译」里固定成某一个，或直接关闭。

**启动页**

- 左栏：**「档案选择」**入口（原来分开的账号/档案两个按钮已合并成一个）、**版本选择下拉**、账号下拉、大「启动游戏」按钮（下方显示当前版本），再往下一行是「版本设置」。
- 右栏是版本详情（图标、版本名、切换版本、内存、窗口、Java、补全依赖/安装版本/游戏目录），下面挂一张紧凑的基岩版状态卡。
- 页头右上角是 **Java 版 / 基岩版** 分段选择框，切换后整页跟着换：账号头像区→基岩图标区、大按钮文案与动作、右栏内容全部切换，选择会记到配置里下次沿用。

**Java / 基岩切换**

- 两个平台共用一套界面，右上角点一下就切，不用开第二个窗口。
- Java 模式：左栏是档案入口 + 版本选择下拉 + 账号；右栏是版本详情 + 收起状态的基岩卡（只显示检测结果）。
- 基岩模式：左栏换成基岩图标与实例摘要；右栏铺满基岩卡，显示实例/包族名/AUMID、启动说明，主「启动基岩版」按钮落在卡片底部，存档目录、商店安装是次级操作。
- 两边的目录各存各的：切平台不改另一个平台的设置。

**皮肤头像**

- 头像不再是画出来的假脸，而是直接读账号的皮肤 PNG：取头部正面 8×8 像素放大，1.8+ 皮肤的帽子/头巾层会按 alpha 叠加。
- 正版与 authlib 账号：从会话服务器 `session/minecraft/profile/<uuid>` 取 `SKIN` 地址下载，缓存在程序目录 `skins/`，下次直接读本地。
- 离线账号：在「账号」页点某个账号的「皮肤」，选一张 64×64（或 64×32）皮肤 PNG 即可。
- 没有皮肤、或下载失败，就用内置的 Steve 头像，不影响使用。

**Java 版**

- 按官方 `version.json` 启动：自动合并 `inheritsFrom` 继承链（Forge / Fabric / Quilt / NeoForge / OptiFine 的剖层配置都能正确套用），构建 classpath、解压 natives、按 `rules`（操作系统、架构、特性）逐条判定参数与库。
- 同时支持 1.13+ 的新格式和 1.6~1.12 的 `minecraftArguments` 老格式；`-Dlog4j.configurationFile` 自动补上。
- 版本列表来自官方 manifest 或 BMCLAPI 镜像（默认镜像，国内下载快；镜像不可达时自动回落到官方源），支持一键**安装版本**：拉 client jar、libraries、assets，逐个校验 sha1 与大小，1.7 及更早的 virtual assets 自动物化。
- **补全依赖**：只补齐已有版本缺的库/资源，不动已有文件。
- Java 运行时自动扫描 + 按版本要求挑选（1.17+ 要 17，1.20.5+ 要 21）；没有合适运行时会在启动前直接拦住并说明原因。
- 内存滑杆、窗口尺寸、全屏、附加 JVM/游戏参数、实时日志、失败原因提示。
- **游戏目录可独立设置**：Java 用 `.minecraft`，基岩版用实例目录，两者互不影响，各自保存。选完目录立即生效并重扫，不用再点保存；识别不到会弹诊断框说明哪里不对。

**基岩版（Windows 10/11，参考 BedrockBoot 的做法）**

- **两种来源，目录单独设置**：
  - 商店安装版：PowerShell 读 `Get-AppxPackage`，识别正式版 / 预览版 / 教育版，用 `explorer shell:AppsFolder\<AUMID>` 唤起；
  - 解包实例目录：指向含 `AppxManifest.xml`（或 `Minecraft.Windows.exe`）的目录，启动器解析包身份（Name / Publisher / Version → PackageFamilyName / AUMID），用 `Add-AppxPackage -Register` 注册后从 AppsFolder 激活。一个目录就是一个实例，放在哪个盘都行。
- 注册前会检查包身份冲突：如果系统里已经装了同名的商店版，会明确提示“注册会顶掉商店版”，确认后才继续，不会偷偷替换。
- 支持 GDK / 便携版：目录里只有 `Minecraft.Windows.exe` 时直接运行 exe。
- 「打开游戏目录」「打开存档目录」：按包族名定位 `%LOCALAPPDATA%\Packages\<PFN>\LocalState\games\com.mojang`（存档、资源包、行为包都在这里）。
- 不修改游戏文件、不注入 DLL、不做资源隔离（UWP 的数据目录由包身份决定）。

**账号（三种）**

| 方式 | 说明 |
| --- | --- |
| 离线 | 用户名生成 Java 同款 UUID（`OfflinePlayer:` + MD5），单机/局域网可用 |
| authlib 外置登录 | 填验证服务器地址，自动下载 authlib-injector 并注入启动 |
| 微软正版 | 设备码流程：弹窗给码 → 浏览器授权 → Xbox Live / XSTS → MC 令牌 → 拉取皮肤与 UUID |
| 基岩 XBOX | 下载页「安装 / 更新」卡上单独登录，只走到 Xbox Live / XSTS 并读 Gamertag、XUID；不走 Java 版那套 MC 令牌 |

账号只保存在本地 `config.json`，令牌用于刷新，**密码从不落盘、也不上传**。

**界面自定义（长按编辑）**

- **按住任意自定义按钮约 0.4 秒（或右键单击）**进入编辑：按钮变色，旁边浮出小窗，可实时改 文字 / X / Y / 宽 / 高 / 字号；按住按钮拖动可直接挪位置。改完点浮窗右上角「完成」退出，或点「删除」移除该按钮。
- **按住侧边栏的品牌区或底部账号区**（空白处、文字上都行，也可右键）可改：侧栏宽度、导航字号、贴左还是贴右，改完即时生效。
- 设置页「界面自定义」卡片**只负责添加按钮**（文字 + 动作，可先定好宽高/字号）；列表只做展示。要改要删，都在启动页按住那个按钮（或右键）的浮窗里。
- 按钮动作支持 `open:<路径>`（打开文件或文件夹）和系统命令，路径里可用 `%MC_DIR%` 指代当前游戏目录，例如 `open:%MC_DIR%\saves`。

**设置页分类**

设置页顶部（品牌条下面）一排标签把设置分成五类，点一下就只剩那一类的卡片，其它卡片只是藏起来、不销毁，改了一半的值不会丢；停在哪个分类会记进 `config.json` 的 `settings_cat`，下次打开还是它。

| 分类 | 包含 |
| --- | --- |
| Java 版 | 游戏目录（`.minecraft`）、Java 运行时、额外启动参数 |
| 基岩版 | 基岩版实例目录（解包实例 / 商店版） |
| 下载 | 下载源（BMCLAPI / Mojang）、CurseForge 与 MCIM 镜像、下载页简介翻译 |
| 自定义个性化 | 明暗模式、主题色、背景、界面自定义按钮 |
| 其他 | 微软登录 client_id、程序目录与配置文件 |

「保存设置」和配置文件路径固定在底部，任何分类下都能直接用。

---

## 快速开始

1. 安装 **Python 3.9 或更高**（安装时勾选 “Add Python to PATH”），再 `pip install PySide6`（只有 Qt 界面要它）。
2. 把整个文件夹放到任意位置，双击 **`启动器.bat`**；或命令行 `python uiqt\app.py`（直接双击 `MorningLauncher.exe` 也行，不用装 Python）。
3. 打开「设置」页，分别设置两个目录：
   - **游戏目录**：指向已有的 `.minecraft`（含 versions / libraries / assets 的那一层；留空则自动探测 `%APPDATA%\.minecraft`）。选错层级也没关系，选完会立刻解析并纠正，识别不到会弹诊断。
   - **基岩版目录**（可选）：指向解包的基岩版实例；留空就用 Microsoft Store 安装版。
4. 启动页选版本 → 选账号 → 点「启动 Java 版」。
   - 列表里没有版本：点「安装版本」，选原版 / Fabric / Quilt 版本号下载。
   - 有版本但缺文件：点「补全依赖」。
   - 基岩版要先在 Microsoft Store 安装，装好后这一栏会自动变成「已安装」。
5. 想要自己的按钮或更宽的侧栏：长按界面上的按钮 / 侧栏空白处直接调，也可以在「设置 → 界面自定义」里加。

命令行直接跑源码（排查环境问题最快，报错会打在控制台）：

```bat
python uiqt\app.py
```

会打印：游戏目录、识别到的版本、每个版本需要的 Java 版本、扫描到的 Java 运行时、基岩版包信息。

---

## 目录结构

启动器首次运行会在程序目录下建自己的 `.minecraft`（可在「设置 → 下载 → 启动器目录」换位置或关掉）：

```
.minecraft/            启动器自己的游戏根目录（默认从这里启动）
├─ java_versions/      Java 版实例，一个版本一个目录（PCL2 式隔离）
├─ bedrock_versions/   基岩版实例，一个目录一个解包实例（BedrockBoot 式：UWP 注册启动，GDK 直接跑 exe）
├─ packages/           下载下来的安装包（appx / msixvc），装完可以手动删
├─ assets/ libraries/  原版资源与库
└─ mods/               共用模组（未开隔离时）
```

```
MorningLauncher/
├─ uiqt/                   Qt（PySide6）界面，唯一的一套界面代码
│  ├─ app.py               入口：窗口、导航、启动页/实例/内容/下载/账号/设置/联机/额外功能/日志
│  ├─ pc_page.py           基岩版联机（PaperConnect）那一页
│  └─ …
├─ 启动器.bat              Windows 双击启动（有 exe 就跑 exe，没有就跑源码）
├─ 打包exe.bat             一键 PyInstaller 打包（产物覆盖本目录的 MorningLauncher.exe）
├─ 打包exe.py              打包脚本本体
├─ version_info.txt        exe 的版本资源（产品名 / 版本号 / 版权）
├─ assets/                 程序图标（png + ico）
├─ core/                   逻辑层，不依赖界面
│  ├─ paths.py             程序目录 / 默认 .minecraft 探测
│  ├─ config.py            config.json 读写（便携模式，配置跟程序走）
│  ├─ meta.py              版本 JSON、继承合并、rules、maven、classpath、natives、参数渲染
│  ├─ javaruntime.py       Java 扫描与挑选
│  ├─ accounts.py          离线 UUID、authlib、微软设备码登录
│  ├─ launcher_java.py     组装启动计划 + 子进程与日志泵
│  ├─ bedrock.py           基岩版检测与 AUMID 唤起
│  ├─ skin.py              皮肤 PNG 解码、头部像素、皮肤下载与缓存
│  ├─ skinpack.py          基岩皮肤包生成（manifest + skins.json + 三语 lang + 图标，输出 .mcpack）
│  ├─ bdb.py               LevelDB 只读解析 + 追加写（新 WAL 文件 / 一条 WriteBatch）
│  ├─ mapedit.py           地图编辑器核心：Anvil 区域文件读写（Java）+ 基岩子区块 v8/v9 读写 + 维度 + 撤销重做/备份保存
│  ├─ mapsource.py         存档来源枚举：每个隔离实例 / 公共 saves / 各基岩实例 / 商店安装版 / bedrock_data 目录
│  ├─ download.py          镜像、并发下载、sha1 校验、安装版本
│  ├─ catalog.py           Modrinth 检索、整合包/模组/资源包/地图/基岩包安装
│  ├─ curseforge.py        CurseForge 检索（含 Bedrock 专区）、文件、整合包安装
│  ├─ cfwidget.py          免 Key 通道：按链接直取项目 + CDN 直链下载
│  ├─ translate.py         项目简介中英翻译（有道/MyMemory/Google + 本地缓存）
│  ├─ injector.py          authlib-injector 获取与缓存
│  ├─ nbt.py               只读 NBT（Java 大端 / 基岩小端，坏了不崩）
│  ├─ nbttree.py           可写 NBT 树（保留类型、压缩、基岩 8 字节头）
│  ├─ gamedata.py          模组/资源包/光影/基岩包扫描、导入、回收站
│  ├─ worlds.py            世界识别、备份、导入导出 .mcworld
│  ├─ worldedit.py         改世界名/模式/难度/规则（写前备份 + 占用检测）
│  └─ instances.py         实例 CRUD、版本隔离、统计
├─ tests/                  核心层冒烟测试（NBT / 目录 / 下载 / 实例 / 世界 / 皮肤…）
├─ tools/                  自检与抓图脚本（exe 外部验收、动画、联机双进程对打）
└─ docs/                   界面截图
```

---

## 打包成 exe

**方式一：`python 打包exe.py`**（最稳，不受编码/换行影响）

Windows 上在该目录执行 `python 打包exe.py`，它会自己检查 pip → 自检源码能否导入 → 装 PyInstaller → 装 Pillow → 打包 → 生成 `dist\MorningLauncher.exe` 和 `MorningLauncher-exe.zip`。全程输出同时写进项目根目录的 **`build.log`**。

- 打包前会先删一次 `dist\MorningLauncher.exe`：删不掉就直接报「启动器还开着 / 被杀软锁住」，不再让 PyInstaller 去撞权限错误。
- 失败时控制台会打印最后几行输出 + `build.log` 路径；在 PyCharm 里跑会直接抛 `BuildError: 具体原因`，不用再翻上面的滚动区。
- 检测依赖用的是 `importlib.util.find_spec`，不会 import 失败抛异常，所以在 PyCharm/VSCode 调试器里也不会莫名弹出 `ModuleNotFoundError`。
- 装依赖时官方源失败会自动换清华镜像重试；Python 缺 pip 会先 `ensurepip` 引导。

**方式二：双击 `打包exe.bat`**（Windows 上）

只负责找到 Python，然后调用同一个 `打包exe.py`，失败会停住并提示去看 `build.log`。前提只有一条：机器上装了 Python 3.9+ 且勾了 "Add Python to PATH"。

产物：`dist\MorningLauncher.exe`，单文件约 20 MB，拷到任何 Windows 10/11 都能直接跑，不需要目标机器装 Python。`config.json` 会生成在 exe 旁边，所以连配置一起带走。

**方式三：命令行**

```bat
python -m pip install pyinstaller pillow PySide6-Essentials
python -m PyInstaller --noconfirm --clean --onefile --windowed --name MorningLauncher ^
  --collect-submodules core --icon assets\icon.ico ^
  --add-data "assets;assets" --add-data "core/wym_data.json;core" ^
  --version-file version_info.txt uiqt\app.py
```

**方式四：不装 Python，用 GitHub Actions 云端打包**

把整个目录推到 GitHub，`.github/workflows/build-windows.yml` 会自动在 `windows-latest` 上跑打包，去 Actions 页面下载 `MorningLauncher-exe` 这个 Artifact 就是一个现成的 exe。

打包细节：

- 打包参数写在 `打包exe.py` 里：`--onefile --windowed`、图标 `assets/icon.ico`、`assets/` 与
  `core/wym_data.json` 随包、版本资源 `version_info.txt`（右键 exe 属性能看到产品名和版本号）。
  不再用项目根目录的 `.spec` 文件（2026-12-20 随 tk 版一起删了，参数以脚本为准）。
- 排除了 numpy / PyQt / Jupyter / setuptools 等用不到的大件，体积从 60 MB+ 压到 20 MB 左右。
- 单文件模式运行时会把自身解到临时目录，`%TEMP%\_MEIxxxx`，退出后自动清理；游戏目录、配置、皮肤缓存都写在 exe 所在目录，不受影响。
- 想调试启动问题，把 spec 里的 `console=False` 改成 `True` 重新打包，就能看到控制台输出和 traceback。
- 两个 `.bat` 都是 **GBK 编码 + CRLF 换行**。早先的版本存成了 UTF-8 + LF，cmd 会把多行 `if (...)` 块解析错、窗口一闪而过；现在改成 `call :main` + 结尾 `pause` 的结构，即使中途报错窗口也会停住。

**打包失败怎么查**

IDE 里只看到 `SystemExit: 1` / `sys.exit(main())`，那只是脚本的退出码，真正原因在它上面几十行。按顺序看 `build.log`：

1. 日志里有 `No module named pip` / `No module named PyInstaller`：这个 Python 的 site-packages 被清过或缺依赖。脚本会先 `ensurepip` 再装 PyInstaller；如果自动修复失败，手动执行：
   ```bat
   "C:\路径\Python315\python.exe" -m ensurepip --upgrade --default-pip
   "C:\路径\Python315\python.exe" -m pip install --upgrade pyinstaller pillow
   ```
2. 日志末尾是 `Permission denied` / `Access is denied` / `另一个程序正在使用此文件`：`dist\MorningLauncher.exe` 还开着。关掉启动器（任务管理器里也确认一下 `MorningLauncher.exe`），或把项目目录加进杀软白名单。
3. 日志里是 `ModuleNotFoundError` / `ImportError` / `SyntaxError`：源码本身导入失败，脚本第 `[1/5]` 步会拦下并打印 traceback，先修那个模块。
4. 日志里是 `Python 3.15 is not supported` 或 bootloader 相关：换 Python 3.12/3.13 建虚拟环境再打包。
5. 日志显示 `Build complete` 但 `dist` 里没有 exe：杀软把产物删了，看隔离区并加白名单。
6. 磁盘不足：留 2 GB 以上；`build` 目录在打包时会重建，不要手动占着它。

脚本的依赖检查不看退出码，而是在子进程里真的 `import` 一次并写标记文件确认——Windows 上出现过「报 `No module named pip` 但退出码是 0」的情况，只看退出码会误判成依赖已装好。

还定位不了，就把 `build.log` 整个发出来（不要只发最后一行异常）。

---

## 已知限制 / 注意

- **只支持 Windows 10/11。** Java 版在 Linux/macOS 上理论上能跑（路径与进程逻辑是通用的），但没有实机验证；基岩版仅 Windows 商店版。
- **微软登录是实验性功能。** 旧的 `00000000402b5328`（Minecraft Launcher 的 Live 应用）已被微软下线，直接申请设备码会返回 `AADSTS700016`。启动器现在会依次尝试几个公开客户端 ID（Office / Graph CLI），能发出设备码就用那个，并把能用的 ID 记进配置；全被拒时按提示到「设置 → 其他 → 微软登录 client_id」填自己的 Azure 应用 ID（免费注册，账户类型选「个人 Microsoft 账户」，允许公共客户端）。
- **加载器安装现在内置了，但要 Java 和网速。** Forge / NeoForge 走官方安装器（经 BMCLAPI 镜像取 jar），需要本机 Java 8+ 与稳定网络：首次装 1.20.1 Forge 会连库带资源下约 700MB，慢网可能要十几分钟；OptiFine 直接下 jar 进 `mods`，不跑安装器。NeoForge 安装器自身仍会连 `maven.neoforged.net`，该域名国内常超时，失败时按提示重试或先用 Forge。
- **镜像偶尔会挂。** 下载已内置“镜像失败自动改用官方源”的兜底，但官方源在国内可能较慢；遇到大面积失败可以稍后重试。
- **Java 版需要本机已有版本文件。** 纯新目录请先「安装版本」。启动器不会偷偷改你的 `.minecraft`。
- 老版本（≤1.12）的 natives 与 virtual assets 已适配，Alpha/Beta 这类远古版本未逐一测试。
- 中文路径、超长 classpath 已做兼容处理，但只在 Linux 上跑过测试，Windows 侧请以实际表现为准。
- **改存档只动 `level.dat`**：世界名、模式、难度、作弊、游戏规则。不改区块、不改玩家背包/坐标；改之前一定先备份，且存档正在游戏里打开时会拒绝写入。
- **基岩版只能直下商店当前在架的包。** 版本表来自商店版本库（`data.mcappx.com`，BedrockBoot 同源），但微软只给「当前上架版本」发带签名的下载地址（`tlu.dl.delivery.mp.microsoft.com` 上带 P1~P4 签名的 886MB `.appx`），旧版本在列表里只能跳商店；26.x 的 GDK 版是另一套加密 `msixvc`（约 1.7GB），由 Xbox 应用更新，启动器不碰。安装走 `Add-AppxPackage`，若该账号没买过基岩版，装完也进不去游戏（仍要商店许可）。
- **解包实例需要允许旁加载**：注册 `AppxManifest.xml` 要求系统开启“开发人员模式”（设置 → 隐私和安全性 → 开发者选项），或者包本身是受信任签名的。没开会在启动时明确报错。
- **同一包身份不能并存**：解包实例和商店版用同一个 `Identity Name` 时只能留一个，注册会替换商店版，启动器会先弹确认。想要两套并存需要改包身份并重新签名（BedrockBoot 的做法，本启动器未内置签名能力）。

---

- 背景图用的是 tk 自带的 `PhotoImage`，无第三方库时只认 PNG/GIF；装了 Pillow 才能读 JPG/WebP 并做高质量缩放与亮度调整。
- 明暗模式与主题色是**即时换肤**：改完整套配色按旧色值原地替换，滑块、导航、ttk 样式一起重画，不用重开。
- 背景色 / 背景图 / 暗化仍点「应用背景并重开」（进程不退出）。

## 常见问题

**选了 .minecraft 还是识别不到版本**
点启动页右上角「识别不到？」看诊断框，它会告诉你：解析到的是哪个目录、versions 在不在、里面每个文件夹缺什么。
常见原因与处理：
- 选到了整合包目录（只有 mods / config / saves）——里面没有游戏本体，需要「安装版本」或选到真正的 `.minecraft`；
- 选到了 `versions` 或某个版本文件夹——启动器会自动换算成根目录，不必手改；
- 版本文件夹里只有 jar 没有 json——这个版本装坏了，用「补全依赖」或重装；
- 目录其实没问题，但之前点完「浏览」没点「保存设置」——现在选完即生效，不用再点保存。

**按钮想换位置、改大小或字号**
按住这个按钮约 0.4 秒（按住别松），浮窗出来就能改；嫌长按麻烦也可以直接**右键单击**按钮。拖动按钮也能挪位置，改完点「完成」。侧栏的宽度、字号、左右位置同理，按住侧栏品牌区/账号区或右键。要加新按钮去「设置 → 界面自定义」，那里只有「添加按钮」一个入口。

**长按没反应**
首选**右键单击**按钮或侧栏，这个一定进编辑。用左键时按住约 0.4 秒别松手，按住期间轻微抖动（14 像素内）不影响；按一下就松开算普通点击（会执行按钮动作）。若按住时移动超过 14 像素，会当成拖动而非长按。

**“没检测到可用 Java 运行时”**
装一个 Java 17（1.20.5+ 需要 21），或在「设置 → Java 运行时」里手动指定 `javaw.exe`。

**“缺少客户端 jar / 缺少资源索引”**
点「补全依赖」。如果这个版本不是从本启动器装的，补全也能处理。

**点启动后闪退 / 没有任何窗口**
看「运行日志」页，点「保存到文件」把日志发给别人看；日志里通常是 mod 不兼容或内存不足。程序自身的异常会写 `launcher_error.log`。

**报 `ImportError: DLL load failed while importing QtCore` / `No module named PySide6`**
说明跑源码的那个 Python 没装 Qt 绑定，或者位数不对：`pip install PySide6-Essentials`，或直接用打包好的 `MorningLauncher.exe`（里面自带，不用装 Python）。

**下载很慢或超时**
「设置 → 下载源」在 BMCLAPI 镜像和官方源之间切换。镜像对国内网络友好，官方源更“原汁原味”。

**微软登录一直等待**
浏览器里完成授权后回到启动器即可，通常十几秒。若反复失败，先删掉该账号重新登录；仍失败说明 client_id 不被接受，按上面的方式换 client_id。

---

## 开发与测试

```bash
python tests/test_core.py       # 假 .minecraft 冒烟测试（38 项）
python tests/test_process.py    # 子进程启动 + 日志泵
python tests/test_hold.py       # 长按/右键编辑的交互测试（需要图形环境，无显示会跳过）
python tests/test_skin.py       # 皮肤 PNG 解析（自造 64×64 皮肤比对像素）
python tests/test_theme.py      # 主题色校验/派生、深浅模式、背景默认值（不需要图形环境）
python tests/test_light_hover.py # 悬停配色：浅色下不变深、深色下不变白（需要图形环境）
python tests/test_nbt.py        # NBT 只读解析：大小端、压缩、坏文件不崩（27 项）
python tests/test_nbttree.py    # NBT 写回往返：类型、gzip、基岩头、emoji（17 项）
python tests/test_worldedit.py  # 改存档：Java/基岩规则、备份、占用、坏文件（59 项）
python tests/test_gamedata.py   # 内容扫描/解压防护/不覆盖导入/回收站（39 项）
python tests/test_worlds.py     # 世界识别/备份/导入导出 .mcworld（39 项）
python tests/test_instances.py  # 实例复制改名/默认隔离/迁移复制/隔离目录传给游戏（54 项）
python tests/test_content_ui.py # 实例页/内容页/下载页自动热门回归（需要图形环境，42 项）
python tests/test_glass.py      # 页面玻璃：贴图/百分比/全透明/关掉还原（需要图形环境，36 项）
```

界面截图（Linux 下用 Xvfb，纯开发用途）：

```bash
Xvfb :88 -screen 0 1440x900x24 &
DISPLAY=:88 SHOT_OUT=/tmp/mcl_shots /usr/bin/python3 tests/screenshot.py
```

> 注意：截图必须用系统自带的 `/usr/bin/python3`（3.10）；某些自编译 Python 的 Tk 在 Xvfb 下创建中文控件会 xcb 崩溃。

设置 `MCL_CONFIG` 环境变量可指定配置文件路径，测试时不会污染项目目录：

```bash
MCL_CONFIG=/tmp/test-config.json python uiqt/app.py
```

---

## 安全说明

- 启动器不联网上传账号信息，所有网络请求只指向：版本 manifest / 资源与库下载（官方或 BMCLAPI）、authlib 验证服务器（你填的那个）、authlib-injector 发布页、微软 OAuth 与 Xbox Live。
- `config.json` 里保存 access/refresh token，请勿把它分享给别人；换机前可先在「账号」页删除账号。

---

## Qt 界面（uiqt，真透明玻璃）

Qt 子控件的 `background-color: rgba(...)` 是真的和底下壁纸合成，所以文字、按钮是真透明，没有色块
（老 tkinter 版做不到，已经在 2026-12-20 从仓库移除，只留 Qt 这一套界面）。

- 代码：`uiqt/app.py`（界面）、`uiqt/test_app.py`（冒烟测试）
- 启动：双击 `启动器.bat`（有 `MorningLauncher.exe` 就直接跑它），或
  `python uiqt\app.py`（要用装了 PySide6 的那个解释器）
- 依赖：`PySide6-Essentials`（6.12.1，cp310-abi3 轮子，Python 3.15 可用）
- 抓图：`python uiqt\app.py --shot`，输出 `qt-launch / qt-instances / qt-content / qt-download /
  qt-download-java / qt-download-gdk / qt-settings / qt-log / qt-bedrock / qt-dark-launch /
  qt-dark-download / qt-versions / qt-plain`

已经搬过来的页：启动（双栏，左版本/账号/大启动键，右版本详情 + 基岩卡）、实例（左列表右详情）、
内容（存档 / 模组 / 资源包 / 光影四标签 + 分页 + 存档编辑 + 回收站）、
下载（模组内容 / 游戏两栏，游戏栏随顶栏平台换 Java / 基岩清单）、
账号（离线 / 外置 authlib / 微软设备码，设为当前、删除）、
设置（六个分类：外观 / 启动 / 下载 / 路径 / 高级 / 关于）、日志（复制 / 导出 / 清空）。
业务逻辑全部复用 `core/`；界面只有 Qt 这一套（tk 版已于 2026-12-20 删除，
备份在 `H:\mc\MCBEJA\_tk_removed_20261220.zip`）。

### 风格：扁平 2D + 圆角

不做阴影、不做渐变、不做高光。每个面板就是「底色 + 1px 细边框 + 圆角」，
圆角由设置里的滑杆统一控制（0 = 直角），窗口四角跟着一起变。层次靠颜色深浅分，不靠立体感分：

| 层 | 是什么 | 浅色 | 深色 | 不透明度（semi，滑块 0%/100%） |
|---|---|---|---|---|
| base | 窗口底 / 壁纸 | `#dfe5ee` | `#05070a` | — |
| page | 整窗那一块玻璃（页面本身透明） | `#ffffff` | `#161b23` | 0.94 → 0.42 |
| nav | 左侧栏 | `#c9d4e3` | `#1f252e` | 0.98 → 0.82 |
| card | 卡里的一级分区 | `#f8fbfe` | `#1a2028` | 0.96 → 0.70 |
| inner | 卡里的小块（搜索条、条目） | `#eff4fa` | `#232b36` | 0.99 → 0.87 |

内层永远比外层实、比外层有边界（1px 边框），壁纸只从最外层透出来。
「全透明」档是另一套固定值（page 0.56 / card 0.80 / nav 0.90 / inner 0.95），滑块在这一档不参与。
侧栏按钮是正圆、实底色，不再是压在壁纸上看不见的透明块。

### 下载页（两栏）

顶部只有「模组内容 / 游戏」两栏——Java 还是基岩，直接看顶栏那个平台开关，
下载页不再自己选端，「游戏」栏会跟着平台换清单；「模组内容」上方的 Java/基岩 下拉
也跟顶栏联动（点它会直接切整个启动器的平台，等价于点顶栏），基岩的内容按 CurseForge
的附加包/材质包/皮肤包/地图搜，Java 走 Modrinth（必要时 CurseForge）。右上角统一切下载源
（`download_source`：BMCLAPI 镜像 / Mojang 官方，影响 Java 原版文件；
设置页「下载」里改也会立刻同步过来）：

| 栏 | 内容 |
|---|---|
| 模组内容 | Modrinth 搜索（模组/资源包/光影/整合包/存档），缩略图 + 全部版本 + 装最新 |
| 游戏 · Java | 官方版本清单（932 条），按正式/快照/旧版筛，可再按版本号过滤；点「安装」直接下载并补全资源，已装的标「已安装」 |
| 游戏 · 基岩 | 按 BedrockBoot 的流程：下 `.msixvc` → md5 校验 → 解包 → 建实例到 `bedrock_versions/`，可切正式/预览版、按版本号筛选 |

实测（2026-12-13）：`1.26.7003.0`（Release，`.msixvc` 2.08 GB）完整跑通——下载 → 解包 192 秒 →
实例 2 076 MB 落在 `.minecraft\bedrock_versions\1.26.7003.0`。实例名/版本号取目录名（`1.26.7003.0`），
不再显示空白。

**GDK 是完整版还是 Demo，取决于 preload 里的补丁 DLL 有没有注入**（实测）：实例 `preload\` 放
`gdk_patch.dll`、`BedrockBoot.Cosmos.Preload.dll` 这类补丁，启动时 `CREATE_SUSPENDED` 起进程 →
`LoadLibrary` 注入 → 恢复运行，进的是完整版主菜单（有 Realms / 档案 / 更衣室，没有「解锁完整游戏」）；
一个都不注入、直接跑 `Minecraft.Windows.exe`，同一份游戏就是试玩版。所以 GDK 实例的默认启动路径是
「注入 → 跑 exe」，`preload` 空了启动器会在日志里明说「会以 Demo 启动」。商店安装的 UWP 版仍按账号授权。

GDK 解包要 PowerShell 7（`.NET 8` 程序集 + WinRT 投影，Windows 自带 5.1 跑不了）。
程序会自动找 `pwsh.exe`（PATH、`Program Files\PowerShell\7`、WindowsApps），
找不到就在基岩栏里直接提示 `winget install Microsoft.PowerShell`，不再报莫名的 `TypeNotFound`。
（2026-12-13 已在本机装好 PowerShell 7.7.1：`winget install --id Microsoft.PowerShell`。）

### 内容页（分页 + 编辑）

存档 / 模组 / 资源包 / 光影 四个标签各自分页（存档 6 条一页，其余 12 条一页），
顶栏是「游戏目录 / 回收站 / 导入 / 刷新」。

- 存档行：详情（`WorldDialog`：世界规则 / 玩家 / 物品栏 / 末影箱 / 原始 NBT 五个标签）、
  备份、导出 `.mcworld`、删除（进回收站）
- 模组行：启用/禁用（改后缀）、删除（进回收站）
- 回收站自己一个窗口：还原 / 彻底删除 / 清空，列表分页
- 基岩平台下同一套界面走 `com.mojang`：存档读 `minecraftWorlds`，附加包进
  `behavior_packs` / `resource_packs`，存档编辑同样开 `WorldDialog`（platform=bedrock）

### 联机：Java 陶瓦 / 基岩 PaperConnect

「联机」一页跟着顶栏平台开关换：Java 是陶瓦联机，基岩是 PaperConnect，不用在这一页里再选端。

- 基岩版：`core/paperconnect.py` + `uiqt/pc_page.py`。按 [PaperConnect 规范]
  （Round Studio · BedrockBoot/BMCBL）走 EasyTier P2P：联机码 `P/NNNN-NNNN-SSSS-SSSS`
  16 位（字母表去掉 I、O），最后一位是校验位（按 34 进制小端序取整后必须能被 7 整除）；
  网络名 `paper-connect-NNNN-NNNN`、密钥 `SSSS-SSSS`；房主虚拟 IP `10.144.144.1`、
  房客 `10.144.144.2`，游戏端口固定 `19132`，协议端口 `19131..19151` 取首个空闲，
  房主主机名 `paper-connect-server-<port>` 让房客发现。
- 协议：TCP，行式 JSON。`c:ping\0{...}` 拿延迟/游戏端口；`c:player\0{...}` 每 5 秒心跳，
  超 10 秒算退出。房客后台线程用 `easytier-cli -o json peer` 找房主的虚拟 IP 再探延迟。
- EasyTier 不打包进 exe（体积），首次点开基岩联机时自动下到
  `.minecraft\paperconnect\`（`easytier-core.exe` / `easytier-cli.exe` / `wintun.dll` /
  `Packet.dll` / `WinDivert64.sys`），GitHub 直连不通时走 `cdn.gh-proxy.com` 镜像。
  公共节点默认 `47.103.35.100:11010`、`96.9.229.212:11010`，可用
  `.minecraft\paperconnect\nodes.txt` 覆盖。
- 自检：`py -3 tools\_test_pc.py`（27 项，离线）、`py -3 tools\_test_pc_link.py`
  （11 项，本机真起两个 easytier-core 对打）、`py -3 tools\_test_pc_ui.py`
  （24 项，联机页/模组内容跟着平台换）。

### 版本隔离

`instances.game_dir(mc, cfg, vid)`：实例开了隔离就用版本目录当运行目录
（`java_versions/<实例>/` 里各有一份 saves / mods / resourcepacks / shaderpacks / config），
关掉就回 `.minecraft` 根。设置 → 启动 里有「新建实例默认开启版本隔离」（`isolate_default`），
每个实例还能在实例页单独开关。启动时 `launch()` 把 `game_dir` 传给 `launcher_java`，
所以存档、模组、配置都跟着实例走。

### 圆角

设置 → 设置页 → 「圆角」滑块，`0`～`26` px，配置项 `glass_radius`（默认 14）。
拖动时所有卡片、页面、侧栏、顶栏底栏一起变，`0` 就是直角。圆角只影响玻璃面板，
文字和背景壁纸不受影响。

### 换页转场

侧栏切页、页内标签（内容 / 下载 / 设置 / 存档详情）都不是硬切了：新页 0→1 淡入，
同时从点击方向平移十几像素就位，缓动 OutCubic。实现在 `uiqt/app.py` 的
`SmoothStack(QStackedWidget)`，只动 opacity 和平移，不缩放、不重排，页里的滚动位置不会跳；
连点导航会先把上一段动画收干净，不会留半透明残影；窗口还没显示时（启动那一下）直接切，
不会拖慢开屏。

设置 → 外观 → 「页面转场」：关闭 / 快 120 ms / 标准 190 ms / 慢 280 ms，配置项
`ui_anim`、`ui_anim_ms`。内层小标签按 0.72–0.86 倍时长错开，观感是"整页慢、标签快"。

沿用老配置 `glass_mode`（off / semi / full）与 `glass_alpha`（10–90，壁纸透出的百分比）：

- `off`：不画壁纸，整页实心主题色
- `semi`：按上表的基础值 + 剩余量的一部分透壁纸，内层几乎不透，字始终清楚
- `full`：四层都压到 0.44 / 0.54 / 0.64 / 0.86，壁纸最明显，文字按脚下亮度自动换深/浅色

与 tk 版的差别：滚动时 Qt 自己移像素，不需要"冻结 + 停手 180ms 重切"，也没有贴图上限。

### 2D 地图画布为什么必须 alpha=255

画布是一整块 `QImage(Format_RGB32)` 一次性贴上去的。这层图在**半透明窗口**里会被 Qt 转成带
alpha 的格式再缩放合成，所以每个像素第 4 个字节（`Format_RGB32` 里那个「不用」的填充位）必须写
`255`。写 `0` 的时候：`grab()` / `render()` 截出来的图完全正常，但屏幕上整块画布是透明的 ——
直接透到桌面、鼠标也点不中（`WindowFromPoint` 会返回桌面窗口）。排查时别被截图骗了，
要用 `ImageGrab` 抓真实屏幕像素。

另外画布是**懒创建**的（`MapEditPage._make_view`）：等编辑器页真的切出来以后才 new `MapView`，
藏在 `QStackedWidget` 里的时候不建。

### 2D 地图为什么用原版贴图

`core/textures.py` 直接从游戏 jar（`assets/minecraft/textures/block/*.png`）里抽方块贴图，
`find_pack()` 会扫 `.minecraft/java_versions/*/*.jar` 和 `.minecraft/versions/*/*.jar`，挑版本号
最高、体积最像完整资源的那一个（实测 26.4 的 jar 里有 1322 张方块图）。找不到 jar 时自动退回
`core/mapedit.py` 的纯色，不会画不出图。

新版（1.21.4 以后）草、树叶、水、红石线这些贴图是**灰阶**的，颜色靠运行时按生物群系 tint。
所以 `MapView._tint()` 有一张 `TINT` 表做乘法着色：草 (124,189,89)、树叶 (89,168,48)、水
(63,118,228)、红石线 (200,34,34)……。乘色必须用 `CompositionMode_Multiply` 之后再跟一遍
`DestinationIn` 按原图 alpha 削，否则透明区域会被涂满 —— 红石线会变成一整块红方块。

### 普通模式 / 俯视模式

画布右上角的小框切换，互斥：

- **普通模式**：只看当前 Y 层，`高度 Y 层` 输入框可改；空气格会把底下最近的一块压暗透出来
  （压暗 96/255 的黑），一眼能分出「这格是空的」和「这格真有方块」。
- **俯视模式**：相当于从天上往下看，画笔/删除/吸管都作用在那一列最上面的一块；Y 输入框临时
  禁用。选区、填充、替换在俯视模式下作用于整根柱子（`session.y_min..y_max`）。

贴图按格子像素尺寸预缩放好缓存成 `QPixmap`（`tile(block, size)`，缓存上限 1200 项）。整张底图
另外有一层帧缓存（`MapView._base_frame`），键是「存档 id + 撤销/重做次数 + 维度 + 模式 + Y +
视口 + 缩放 + 画布尺寸 + 贴图包」：平移、拖鼠标、改选区都不会重贴几千格，只有真正动数据或改
视口时才重画。实测平移 3 ms、缩放 16 ms 一帧。

### Java 版：直接把改动刷进正在运行的存档

基岩版靠「导出 `.mcfunction` + 模拟键盘敲 `/function`」，Java 版走另一条路：一个自制的
Fabric 模组（`F:\MOD\JavaLiveEdit`，mod id `ml_liveedit`）。

- 进了世界，模组在 `127.0.0.1:25588` 上开一个只收本机连接的 socket，每 tick 从队列里取最多
  6000 格写进世界（`level.setBlock(pos, state, 3)`），区块没加载的格子先跳过。
- 编辑器点「应用到游戏」→ `core/liveedit.py` 连上去，按 `y` 从低到高分批发
  `BATCH n` + n 行 `SET x y z minecraft:xxx`，收到 `DONE` 再发下一批。
- 好处：**不用退出世界**、不用等自动保存、不用重进，画完走回去就看见了；退出世界时游戏自己
  会把这批改动存进存档。
- 游戏里 `/mllive status` 看「待处理 / 已写入」计数，`/mllive stop` 关掉监听。
- 依赖 Fabric API；jar 已放进
  `.minecraft\java_versions\fabric-loader-0.20.1-26.4\mods\`（`ml_liveedit-1.0.0.jar` +
  `fabric-api-0.169.4+26.4.jar`）。换实例的话把这两个 jar 拷过去就行。

#### 其他加载器

- **Forge 26.4（67.0.4）**：`F:\MOD\ForgeLiveEdit` 是同一套协议的 Forge 版，
  mods.toml 里 modId 同样是 `ml_liveedit`、loaderVersion `[67,)`。用的是新版事件总线
  （`ServerStartedEvent.BUS` / `TickEvent.ServerTickEvent.Post.BUS` / `RegisterCommandsEvent.BUS`），
  端口、命令、批量写入逻辑与 Fabric 版完全一致，编辑器那边不用区分。
  jar 在 `.minecraft\java_versions\26.4-forge-67.0.4\mods\ml_liveedit-1.0.0.jar`（9,396 B）。
- **Quilt**：Quilt Loader 本身兼容 Fabric 模组，装 Fabric 版 jar + Quilted Fabric API 即可，
  不用另做一份。
- **NeoForge**：`maven.neoforged.net` 与 `files.neoforged.net` 在这里都连不上（curl 超时，
  国内镜像没有这个包），所以这轮没做出来。
