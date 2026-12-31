# DeckScale 4

<p align="center">
  <b>简体中文</b> · <a href="README_EN.md">English</a>
</p>

> **声明**：**DeckScale 4** 是由 [x7c46](https://github.com/x7c46) 维护的独立开源项目，与 AMD、Valve 或 OptiScaler 无官方关联。

**DeckScale 4** 是一款专为 **Steam Deck / SteamOS** 掌机与主机打造的多通道 **Decky Loader** 超分工具，一站式启用 **AMD FSR 4.1.2**：
- **Windows / Proton 游戏**：通过 **OptiScaler** + **AMD FSR 4.1.2 Lite**（INT8）一键接管游戏内的 FSR 2 / FSR 3.1 / DLSS / XeSS，按需自动配置离线 **REFramework** 与 **OptiPatcher**；
- **Unity 引擎无超分游戏（按需桥接）**：自动检测 64 位 Unity 2019.4+ 游戏，按需从官方 GitHub 拉取 [cdozdil/UnityUpscalerBridge](https://github.com/cdozdil/UnityUpscalerBridge)（GPL-3.0，320 KB）接管 TAA 管线，支持一键开关与 `ForceTaa` 切换；
- **Luma UE 共存串联**：自动识别已安装的 Luma Mod（`*luma*.addon64` + ReShade），通过 `ReShade64.dll` 自动串联并锁定 OptiScaler v10 安全参数（`LoadReShade=true`、`CreateD3D12DeviceForLuma=false`、`DontUseNTShared=true`）；
- **Linux 原生 Vulkan 重编译游戏（完整版 Full）**：通过 [auz466/fsr4up-vk](https://github.com/auz466/fsr4up-vk) 原生共享库，不走 Proton 直接在 Steam Deck（`FSR4L-i8`）及 AMD RDNA 2 / 3 / 4 GPU 上运行 **AMD FSR 4.1.2**。

---

## 核心特性

1. **SteamOS 微立体青绿质感 + 三标签掌机 UI**：
   - 顶栏单行展示 `DeckScale 4`，子页直接合并到顶栏右侧 `返回`（支持手柄 B 键返回），无重复二级返回栏，在 800p 掌机屏上释放更多有效可视面积；
   - 顶部三标签分段导航（`概览 / 游戏库 / 设置`），概览页采用沉降式双行居中箭头数据槽（`运行通道` / `当前超分`）与实时自定义锐化（RCAS）滑块；
   - 紧凑型 SteamOS Toast（`FSR 4.1.2 Lite 已生效` / `DLSS → FSR4 · 640×360 → 1280×720 (性能)`），窄通知框内完整呈现输入源、分辨率与档位；
   - 设置页支持自由切换 **跟随系统 / 简体中文 / English**，统一 SteamOS 原生字体（`Motiva Sans` + `Noto Sans CJK SC`），浮层大小精简为 4 档（小 / 中 / 大 / 最大）。
2. **实时句柄级监测与掌机友好「检查配置」**：
   - 游玩时约 3 秒低开销刷新真实激活状态；游戏内中途关闭超分时自动切为琥珀色 **`已关闭超分`**，重新开启自动恢复绿灯；
   - 精确点名外部渲染/补帧冲突项（如 `检测到启动项包含 mako-run` / `lsfg`），附带可折叠的完整启动选项预览；
   - 屏幕日志自动将超长路径折叠为 `<GameDir>`，导出到 `~/Downloads/deckscale4-report-<appid>.txt` 的报告保留完整路径；
   - 内置 RDR2 Vulkan 检测、SteamOS `-dx12` 启动项核验、Luma 串联与 Unity 桥接状态检查。
3. **Schema v3 社区兼容库规则引擎（816 款）**：
   - 覆盖 OptiScaler Wiki 主表（681 款）与三张扩展桥接表（Unity Bridge / Luma UE / 第三方 Mod 共 135 款），自动应用 Linux 专属代理 DLL 与防崩 INI，为支持的约 42 款游戏提供按需 FSR 4 抗闪烁（`Non-Linear`）开关。
4. **零后台联网 + 纯手动更新与缓存清理**：
   - 初始化完成后零后台定时联网，所有检查与更新均由用户在「设置」页手动触发；
   - 支持 Full / Lite 同规格自更新（严格校验 SHA-256 并自动清理 `~/Downloads` 旧安装包）；组件更新同步刷新 OptiScaler、OptiPatcher、已缓存的 Unity 桥接器及社区兼容库，自动清理历史缓存与孤立旧文件。

---

## 两个发行版本

每次 GitHub Release 会同时发布两个 Decky 安装包，插件内手动更新会自动严格匹配同版本：

| 版本 | 文件名 | 体积 | 适用人群 |
| --- | --- | --- | --- |
| **完整版（Full）** | `DeckScale4-<version>-full.zip` | ~37 MB | 同时需要 **Proton / Unity 桥接 + Linux 原生 Vulkan 重编译游戏**（内置 `amd_fidelityfx_upscaler_vk.so`） |
| **轻量版（Lite）** | `DeckScale4-<version>-lite.zip` | ~15 MB | 仅需 **Windows / Proton / Unity 桥接游戏**，不含 69 MB 原生 `.so` |

> **说明**：`DeckScale 4` 使用独立插件目录 `DeckScale4/` 与独立包标识 `deckscale4`。若之前安装过早期旧版插件，请先在旧插件中执行「全部游戏卸载还原」并在 Decky 中卸载旧插件，再安装 `DeckScale 4`。

---

## 安装与使用

1. 前往 [GitHub Releases](https://github.com/x7c46/DeckScale4/releases/latest) 下载对应的 **Full** 或 **Lite** 安装包（`.zip`）。
2. 在 SteamOS 游戏模式下打开快速访问菜单 → **Decky 设置 → 开发者模式 → 从 ZIP 安装插件**。
3. 首次打开 **DeckScale 4** 点击 **「同意并下载」**（按固定 SHA-256 下载官方 OptiScaler 与 AMD FSR 4.1.2 核心文件）。
4. 先启动游戏进入主菜单，打开「概览」页点击安装，重启游戏并在画面设置中选择 FSR / DLSS / XeSS（Unity 桥接游戏选择 TAA）即可。

### 安全与卸载说明
- **强制 SHA-256 完整性校验**：所有联网下载的二进制组件（OptiScaler、OptiPatcher、UnityUpscalerBridge 与 AMD FSR 4 DLL）均**强制要求有效 64 位 SHA-256 摘要**，缺失或校验不匹配即拒绝使用。AMD FSR 4.1.2 DLL 固定校验值如下（可与官方驱动文件独立比对）：
  - `amdxcffx64.dll`（85,684,104 B）：`c33a287f3048bf02311cae430b6a977500b94ca7b315cd7bff751e6b03e483e3`
  - `amdvkffx64.dll`（72,497,568 B）：`80e761f7c8c0ec8ead7b321df01911baaf917defae51388d29eaecb1d6bc58bd`
- **不误删用户配置与第三方 Mod**：卸载游戏配置时仅清理插件自身记录的文件与空目录，绝不递归删除非空 `reframework/` 内的用户 Mod；启用 Unity 桥接前会自动备份已有 `UnityUpscalerBridge.ini`，关闭或卸载时无损还原。
- **彻底卸载插件的正确顺序**：因 Decky 覆盖升级插件时也会触发 `_uninstall()`，为避免升级清空已配置游戏，直接从 Decky 卸载会保留游戏修改；如需**彻底移除**，请先在插件 **设置 → 全部游戏卸载还原** 恢复全部游戏，再在 Decky 中卸载插件。

---

## 从源码构建与测试

依赖：`Node.js >= 20`、`Python >= 3.10`。

```bash
# 1. 构建前端 TypeScript -> dist/index.js
cd DeckScale4
npm ci --no-audit --no-fund
npm run typecheck
npm run build

# 2. （可选）从 OptiScaler Wiki 同步最新社区兼容库（含三张桥接扩展表）
cd ..
python scripts/sync_compat.py

# 3. 运行全部后端与前端校验测试
python -W error scripts/test_all.py

# 4. 打包轻量版 / 完整版（若本地缺少 REFramework.zip 会自动按固定 SHA-256 拉取）
python scripts/package_zip.py --variant lite
python scripts/package_zip.py --variant full   # 需先放入编译好的 DeckScale4/assets/amd_fidelityfx_upscaler_vk.so
```

### 自行编译原生 `amd_fidelityfx_upscaler_vk.so`
本仓库源码树不包含提取自 AMD DLL 的二进制产物。如需复现完整版内置的 `.so`：
1. 克隆 [auz466/fsr4up-vk](https://github.com/auz466/fsr4up-vk)（基准 commit `bef010431d77`）；
2. 应用本仓库补丁：`git apply patches/fsr4up-vk-realtime-log.patch`（为 `ffxCreateContext` / `ffxDestroyContext` / `dispatch_upscale` 增加上下文 ID 与实际分辨率日志）；
3. 按 `fsr4up-vk` 官方步骤基于 AMD FidelityFX SDK 2.4.0 编译，并将生成的 `amd_fidelityfx_upscaler_vk.so` 放入 `DeckScale4/assets/`。

---

## 开源协议与组件致谢

- 本项目源码采用 **BSD-3-Clause** 协议，完整版权与第三方声明见 [LICENSE](LICENSE) 与 [NOTICE](NOTICE)。
- 维护与开发：
  - 项目维护与产品设计：[x7c46](https://github.com/x7c46)
  - 开发协助：Antigravity（AI 编程助手）
- 核心开源组件：
  - [OptiScaler](https://github.com/optiscaler/OptiScaler)（GPL-3.0）、[OptiPatcher](https://github.com/optiscaler/OptiPatcher)（MIT）、[UnityUpscalerBridge](https://github.com/cdozdil/UnityUpscalerBridge)（GPL-3.0）
  - [auz466/fsr4up-vk](https://github.com/auz466/fsr4up-vk)（MIT）与 [AMD FidelityFX SDK 2.4.0](https://github.com/GPUOpen-LibrariesAndSDKs/FidelityFX-SDK)（MIT）
  - [REFramework](https://github.com/praydog/REFramework)（MIT，praydog）与 [7-Zip](https://www.7-zip.org)（LGPL，Igor Pavlov）
