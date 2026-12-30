# FSR4Lite On SteamOS

<p align="center">
  <b>简体中文</b> · <a href="README_EN.md">English</a>
</p>

> **声明**：本项目是由 [x7c46](https://github.com/x7c46) 维护的非官方开源衍生版（Fork），基于 Steam Machine Life 的 [drew1522/fsr4-lite-steamos](https://github.com/drew1522/fsr4-lite-steamos) 与 Rayekkk 的 [FSR4Injector](https://github.com/Rayekkk/FSR4Injector) 进行深度优化与扩展，与 AMD、Valve、OptiScaler 及 Steam Machine Life 无官方关联。

**FSR4Lite On SteamOS** 是一款面向 **Steam Deck / SteamOS** 掌机与主机的 **Decky Loader** 插件：
- **Windows / Proton 游戏**：通过 **OptiScaler** + **AMD FSR 4.1.2 Lite**（INT8）一键替换游戏内的 FSR 2 / FSR 3.1 / DLSS / XeSS 超分，按需自动配置离线 **REFramework** 与 **OptiPatcher**；
- **Linux 原生 Vulkan 重编译游戏（完整版 Full）**：通过 [auz466/fsr4up-vk](https://github.com/auz466/fsr4up-vk) 原生 Vulkan 共享库，不走 Proton 直接为 Steam Deck（`FSR4L-i8`）及 RDNA 2 / 3 / 4 GPU 启用 **AMD FSR 4.1.2**。

---

## 与上游原版（`drew1522/fsr4-lite-steamos`）的主要区别

本衍生版在保留原版核心易用性的基础上，针对 Steam Deck / SteamOS 与原生 Linux 重编译生态做了以下扩展与调整（如需自动后台更新体验，也欢迎使用原作者的 [drew1522/fsr4-lite-steamos](https://github.com/drew1522/fsr4-lite-steamos)）：

| 维度 | 上游原版（`drew1522/fsr4-lite-steamos`） | 本衍生版（`FSR4Lite On SteamOS`） |
| --- | --- | --- |
| **Linux 原生 Vulkan 游戏** | 仅支持 Proton Windows `.exe` | **Full 版**内置 `fsr4up-vk` 共享库，支持旷野之息 Savage Wind、时之笛 Longshot、王国之泪 totk-pc-recomp（实验性）等原生重编译项目，兼容 Steam Deck 与 AMD RDNA 2/3/4；另提供 **Lite 轻量版** |
| **实时状态与分辨率监控** | 开局激活后保持绿灯，不展示实时分辨率 | 句柄级时间线状态机（约 3 秒刷新）：中途关闭超分切琥珀色 **`已关闭超分`**，实时显示当前输入、渲染 → 输出分辨率与档位（含原生抗锯齿识别） |
| **界面语言与字体** | 英文 + 随 Steam 切简体中文（`v2.2.53` 起，内嵌 Barlow 字体） | **设置页自由切换**（跟随系统 / 简体中文 / English），前后端全双语 + SteamOS 原生中英字体（`Motiva Sans` + `Noto Sans CJK SC`） |
| **联网与更新策略** | 后台定时检查插件与组件更新（1h / 6h / 24h） | **零后台定时联网**；改为「更多」页**纯手动触发**（Full/Lite 同规格自更新 + 一键手动更新 OptiScaler / OptiPatcher / 社区兼容库并**自动清理历史缓存与旧版孤立文件**） |
| **社区兼容库利用** | 仅读取超分输入与 OptiPatcher 标记（静态快照） | **结构化规则引擎（`sml_compat.py` + `scripts/sync_compat.py`）**：自动应用 Linux 专属代理 DLL 与防崩 INI（如怪猎荒野 `Dxgi=false`、Avowed `AutoExposure`），并在卡片展示 FSR 4 防闪屏、`-dx12`、离线防封等中英避坑提示，支持插件内手动刷新 |
| **AMD 文件源** | GitLab + 原作者 Cloudflare R2 备选源 | 仅使用公开 GitLab 源（`db1261/fsr4-files`），全程大小与 SHA-256 校验 |
| **Steam Deck 专项优化与修复** | 默认 2160p 浮层字号、256 MB 日志上限、默认开启卡死轮询 | 默认 800p 掌机浮层、32 MB 日志上限、卡死捕获默认关闭；新增 GTA 5 增强版故事模式支持、RDR2 Vulkan 诊断与代理锁定、双 DLL `WINEDLLOVERRIDES` 引号修复、`lite_ran()` 与 `sml_watch.py` 缓冲修复，以及 6 项扫描/轮询性能优化 |

---

## 核心特性

1. **中英双语界面（跟随系统 / 简体中文 / English）**：设置页支持随时切换，前后端状态与诊断说明同步切换；针对 SteamOS 800p 屏幕优化字体（`Motiva Sans` + `Noto Sans CJK SC`，禁用伪粗体）。
2. **近实时运行状态与分辨率监控（约 3 秒刷新）**：
   - OptiScaler 与 `fsr4up-vk` 双通道句柄级状态机，实时显示当前超分输入、渲染 → 输出分辨率与档位（含原生抗锯齿识别）；
   - 游戏内中途关闭超分时，状态灯自动从绿灯 **`已生效`** 切为琥珀色 **`已关闭超分`**；退出游戏时正常记录整局生效状态。
3. **Linux 原生 Vulkan 重编译游戏支持（完整版 Full）**：
   - 支持 **《旷野之息》Savage Wind**（`SAVAGEWIND_FSR4_LIB` 环境变量模式）、**《时之笛》Longshot**（同目录 `drop_in` 模式）、**《王国之泪》totk-pc-recomp**（实验性，已防误匹配安装器/辅助程序），并对暂不支持外部 FSR 4 的 **UltraTears** 给出清晰提示；
   - 自动识别 Steam Deck（`FSR4L-i8`）、RDNA 2（`FSR4-i8-2`）、RDNA 3（`FSR4-i8`）、RDNA 4（`FP8`）网络。
4. **零后台联网 + 纯手动更新与自动清理历史缓存**：
   - 彻底取消后台定时轮询；仅在用户主动点击「更多」里的手动按钮时联网：
     - **手动检查插件更新**：按当前安装规格严格匹配更新（**Full 只更新 Full，Lite 只更新 Lite**），校验 SHA-256 与 ZIP 完整性后保存至 `~/Downloads`；
     - **手动更新组件与兼容库**：一键更新 OptiScaler、OptiPatcher 与 OptiScaler Wiki 社区兼容库（`compat.json`），更新后**自动清理全部旧版本缓存与中断残留临时目录**，自动同步至未运行的已安装游戏（保留各自 `OptiScaler.ini` 锐化/浮层配置并清理旧版孤立文件）。
5. **结构化社区兼容规则引擎（681 款游戏 / 161 款专项规则）**：
   - 自动识别并优先使用 Linux/社区验证代理 DLL（如《龙腾世纪：影障守护者》《狂野之心》`winmm.dll`、《极品飞车：不羁》《魔咒之地》`d3d12.dll`）与防崩 INI（如《怪物猎人：荒野》`Dxgi=false`、《Avowed》`AutoExposure=true`）；
   - 游戏卡片提供针对 SteamOS 的中英避坑提示：约 42 款游戏的 FSR 4 `Non-Linear sRGB/PQ` 防闪屏提示、75 款游戏的 `-dx12` / `-force-d3d12` 建议（规避 SteamOS RADV DX11 互操作掉帧与闪烁），以及离线/反作弊风险提醒。
6. **SteamOS 专项性能优化与底层修复**：
   - 修复多 DLL `WINEDLLOVERRIDES` 缺少双引号导致 Linux shell 截断的 Bug；
   - 修复 `lite_ran()` 误判、`sml_watch.py` WebSocket 缓冲、RDR2 Vulkan 诊断与固定代理保护、GTA 5 增强版故事模式 `-nobattleye` 支持；
   - 6 项 I/O 与轮询性能优化：单遍扫描、inode 去重、快速 `stat()` 跳过冗余修复遍历、O(1) 日志状态缓存、32 MB 日志截断护盘、默认 800p 浮层字号。

---

## 两个发行版本的区别

每次 GitHub Release 会同时发布两个 Decky 安装包，**后续插件内手动更新会自动严格匹配同版本**：

| 版本 | 文件名 | 体积 | 适用人群 |
| --- | --- | --- | --- |
| **完整版（Full）** | `FSR4Lite-On-SteamOS-<version>-full.zip` | ~37 MB | 同时需要 **Proton 游戏 + Linux 原生 Vulkan 重编译游戏**（内置交叉编译的 `amd_fidelityfx_upscaler_vk.so`） |
| **轻量版（Lite）** | `FSR4Lite-On-SteamOS-<version>-lite.zip` | ~14 MB | 仅需 **Windows / Proton 游戏**（OptiScaler），不含 69 MB 原生 `.so` |

> 两个版本压缩包顶层目录均为 `FSR4Lite/`，升级或切换版本不会丢失已配置的游戏、AMD DLL 缓存与启动选项。

---

## 安装与使用

1. 前往 [GitHub Releases](https://github.com/x7c46/FSR4Lite-On-SteamOS/releases/latest) 下载对应的 **Full** 或 **Lite** 安装包（`.zip`）。
2. 在 SteamOS 游戏模式下打开快速访问菜单 → **Decky 设置 → 开发者模式 → 从 ZIP 安装插件**。
3. 首次打开插件点击 **「同意并下载」**（仅需下载官方 OptiScaler 与来自公开 GitLab 镜像的 AMD FSR 4.1.2 核心文件，全程 SHA-256 校验）。
4. 先启动游戏进入主菜单，再打开插件面板点击 **「安装 FSR 4.1 Lite」**，重启游戏并在画面设置中选择 FSR / DLSS / XeSS 即可。

---

## 从源码构建与测试

依赖：`Node.js >= 20`、`Python >= 3.10`。

```bash
# 1. 构建前端 TypeScript -> dist/index.js
cd FSR4Lite
npm ci --no-audit --no-fund
npm run typecheck
npm run build

# 2. （可选）从 OptiScaler Wiki 同步最新社区兼容库
cd ..
python scripts/sync_compat.py

# 3. 运行全部后端与前端校验测试
python -W error scripts/test_all.py

# 4. 打包轻量版 / 完整版（若本地缺少 REFramework.zip 会自动按固定 SHA-256 拉取）
python scripts/package_zip.py --variant lite
python scripts/package_zip.py --variant full   # 需先放入编译好的 FSR4Lite/assets/amd_fidelityfx_upscaler_vk.so
```

### 自行编译原生 `amd_fidelityfx_upscaler_vk.so`
本仓库源码树不包含提取自 AMD DLL 的二进制产物。如需复现完整版内置的 `.so`：
1. 克隆 [auz466/fsr4up-vk](https://github.com/auz466/fsr4up-vk)（基准 commit `bef010431d77`）；
2. 应用本仓库补丁：`git apply patches/fsr4up-vk-realtime-log.patch`（为 `ffxCreateContext` / `ffxDestroyContext` / `dispatch_upscale` 增加上下文 ID 与实际分辨率日志）；
3. 按 `fsr4up-vk` 官方步骤基于 AMD FidelityFX SDK 2.4.0 编译，并将生成的 `amd_fidelityfx_upscaler_vk.so` 放入 `FSR4Lite/assets/`。

---

## 开源协议与致谢

- 插件源码采用 **BSD-3-Clause** 协议（见 [LICENSE](FSR4Lite/LICENSE) 与 [NOTICE](FSR4Lite/NOTICE)）。
- 维护与开发：
  - 项目维护与需求设计：[x7c46](https://github.com/x7c46)
  - 开发协助：Antigravity（AI 编程助手，协助完成架构重构、Linux 原生 Vulkan 适配、实时状态监控、自动化测试与双语文档编写）
- 致谢上游与开源组件作者：
  - [Steam Machine Life (`drew1522/fsr4-lite-steamos`)](https://github.com/drew1522/fsr4-lite-steamos) & [Rayekkk (`FSR4Injector`)](https://github.com/Rayekkk/FSR4Injector)（BSD-3-Clause）
  - [OptiScaler](https://github.com/optiscaler/OptiScaler)（GPL-3.0）与 [OptiPatcher](https://github.com/optiscaler/OptiPatcher)（MIT）
  - [auz466/fsr4up-vk](https://github.com/auz466/fsr4up-vk)（MIT，Copyright Austin）与 AMD FidelityFX SDK 2.4.0（MIT）
  - [REFramework](https://github.com/praydog/REFramework)（MIT，praydog）
  - [7-Zip](https://www.7-zip.org)（LGPL，Igor Pavlov）与 TheRazerMD / `db1261/fsr4-files`
