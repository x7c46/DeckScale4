# DeckScale 4

<p align="center">
  <b>简体中文</b> · <a href="README_EN.md">English</a>
</p>

> **声明**：**DeckScale 4** 是由 [x7c46](https://github.com/x7c46) 维护的独立开源项目，与 AMD、Valve 或 OptiScaler 无官方关联。

**DeckScale 4** 是一款专为 **Steam Deck / SteamOS** 掌机与主机打造的多通道 **Decky Loader** 超分工具，一站式启用 **AMD FSR 4.1.2**：
- **Windows / Proton 游戏（成熟主通道）**：通过 **OptiScaler** + **AMD FSR 4.1.2 Lite**（INT8）一键接管游戏内的 DLSS / FSR 2 / FSR 3.1 / XeSS，按需自动配置离线 **REFramework** 与 **OptiPatcher**；
- **Linux 原生 Vulkan 重编译游戏（Full 完整版）**：通过 [auz466/fsr4up-vk](https://github.com/auz466/fsr4up-vk) 原生共享库，不走 Proton 直接在 Steam Deck（`FSR4L-i8`）及 AMD RDNA 2 / 3 / 4 GPU 上运行 **AMD FSR 4.1.2**；
- **小样本 / 实验性引擎扩展**：集中整合 Unity TAA 桥接、Luma UE 共存串联、第三方超分 Mod 二段桥接等仍在持续验证中的特性（详见下方「实验性功能」专区）。

---

## 支持的游戏引擎与开启方法

能否开启 **AMD FSR 4.1.2 Lite**，核心取决于游戏渲染管线是否能输出**运动矢量与深度缓冲**（即是否内置 DLSS / FSR 2+ / XeSS，或有引擎级桥接）。以下是各主流引擎在 Steam Deck 上的实操方法：

| 游戏引擎 / 类型 | 典型游戏示例 | 状态 | 开启 FSR 4.1.2 Lite 的方法 |
| --- | --- | --- | --- |
| **自带 DLSS 2+ / FSR 2+ / XeSS 的任意 Windows 引擎**<br>（UE4 / UE5、REDengine、Decima、Creation、Anvil、Snowdrop、Northlight 等） | 《赛博朋克 2077》《死亡搁浅 DC》《巫师 3》《星空》《心灵杀手 2》 | ✅ 成熟主力 | 1. 启动游戏进入主菜单；<br>2. 在 DeckScale 4「概览」页点击 **安装**；<br>3. 重启游戏，在画面设置中选择 **DLSS**（首选）、**XeSS** 或 **FSR 2/3**（勿选旧版 FSR 1），插件会自动替换为 FSR 4.1.2 Lite。<br>· *提示：UE4 / UE5 若在 SteamOS DX11 下闪屏或掉帧，按「检查配置」提示在启动项末尾加 `-dx12`。* |
| **Capcom RE Engine** | 《怪物猎人：荒野》《生化危机 4 重制版》《龙之信条 2》《鬼泣 5》 | ✅ 成熟主力 | 插件内置离线 **REFramework**（`nightly-01482`），安装时自动部署 `dinput8.dll`、代理 DLL 与双引号 `WINEDLLOVERRIDES`，并按兼容库自动写入防崩 INI（如《怪猎：荒野》自动设 `Dxgi=false`）；**一键安装并重启后直接选择游戏内 FSR 2 / FSR 3.1 / DLSS 即可**，无需手动装 REFramework。 |
| **Rockstar RAGE 引擎** | 《荒野大镖客 2》《GTA V 增强版》 | ✅ 成熟主力 | · **《荒野大镖客 2》**：先在游戏图形设置中把 API 从 Vulkan 改为 **DirectX 12**（「检查配置」会自动核验 `system.xml`），再点安装（自动锁定 `winmm.dll` 代理），重启后选择 **FSR 2**。<br>· **《GTA V 增强版》（仅故事模式）**：点击安装后插件自动追加 `-nobattleye`，重启后选择 **DLSS** 或 **FSR 3**（在线模式不可用）。 |
| **Frostbite / 需解锁 DLSS 的引擎** | 《龙腾世纪：影障守护者》《极品飞车：不羁》等 | ✅ 成熟主力 | 插件按兼容库自动分配 Linux 验证代理（如 `winmm.dll` / `d3d12.dll`），并在需要时按需拉取 **OptiPatcher** 解锁 AMD 显卡上的 DLSS 选项；重启后在画面设置中选择 **DLSS** 或 **FSR**。 |
| **Linux 原生 Vulkan 重编译项目**（Full 版） | 《旷野之息》Savage Wind、《时之笛》Longshot | ✅ 成熟（按项目适配） | 安装 **Full 完整版**，将原生 `.AppImage` / ELF 加入非 Steam 游戏并启动一次 → 在「概览」页一键安装（自动注入 `SAVAGEWIND_FSR4_LIB` 环境变量或同目录放置 `amd_fidelityfx_upscaler_vk.so` + `FSR4UP_LOG`）→ 重启并在游戏画面设置中选择 **FSR 4**。 |
| **反作弊联机网游 / 无运动矢量老游戏 / 静态内置 FSR 1/3 原生移植** | 内核反作弊网游、早期 DX9/DX11 老游戏、UltraTears | ⛔ 暂不支持 | 反作弊游戏会被插件自动拦截以防封号；无运动矢量且无社区 Mod 的老游戏建议直接使用 SteamOS 自带的 Gamescope FSR 1。 |

> **通用排查技巧**：若游戏开启 FSR 4 后过场出现闪烁，可在「概览」页「画面微调」中开启 **FSR 4 抗闪烁（Non-Linear）**（约 42 款）、**UE DX11 防闪烁（自动备份并写 `Engine.ini`）** 或关闭 **OptiScaler 调试菜单 (`Insert`)**；若首次猜中了启动器，可在「检查配置」下拉切换 **目标主程序 (`.exe`)** 自动迁移；也可在「检查配置」查看冲突项与折叠日志。

### 一键启动 vs. 需手动输入启动项（按引擎与平台）

| 分类 | 适用引擎 / 平台 | 启动项要求与操作说明 |
| --- | --- | --- |
| **✅ 真正一键启动**<br>（插件自动写入，无需手输） | · **Steam 商店主流 Windows/Proton 游戏**（UE4/UE5、REDengine、Decima、Creation、Anvil、Snowdrop、Northlight 等自带 DLSS/FSR2+/XeSS 作品）<br>· **Capcom RE Engine**（自动配离线 REFramework 与双引号 `WINEDLLOVERRIDES`）<br>· **《GTA V 增强版》故事模式**（自动追加 `-nobattleye`）<br>· **Frostbite 等需 OptiPatcher 解锁 DLSS 的 Steam 游戏**<br>· **直接加入 Steam 的非 Steam 本地 `.exe`（Proton）**<br>· **已适配的 Linux 原生 Vulkan 重编译项目**（Savage Wind / Longshot，Full 版自动注入 `SAVAGEWIND_FSR4_LIB` 或部署同级 `.so` + `FSR4UP_LOG`） | 全程由 DeckScale 4 自动通过 SteamClient 写入并维护，**玩家无需手动编辑任何启动选项**，卸载时也会原样还原。 |
| **⚙️ 需额外启动项 / 额外配置**<br>（插件内可一键补齐 `-dx12` 等） | · **部分 UE4 / UE5 与 DX11/DX12 双后端游戏**（如 *Palworld* 安装时自动补 `-dx12`，*Ghostrunner 2* 等在插件内一键添加 `-dx12`，*Cities: Skylines II* 一键添加 `-force-d3d12`）<br>· **Luma UE 共存游戏（实验性）**（插件内一键添加 `-dx11`）<br>· **第三方平台客户端**（Heroic Games Launcher、Lutris、NonSteamLaunchers、独立 EA App / Ubisoft Connect）<br>· **《荒野大镖客 2》**（不需手输启动项，但需先在游戏内把 Vulkan 切为 **DirectX 12**） | · **插件内一键添加 / 切换**：对于 Steam 及非 Steam 快捷方式，DeckScale 4 在「概览」和「检查配置」页提供一键 **`-dx12` / `-force-d3d12` / `-dx11`** 切换按钮，严格只追加在 `%command%` 之后，**逐字节原样保留 Mako（`mako-run`）、CheatDeck（含带空格引号路径）与 LSFG（`ENABLE_LSFG=1` / `~/lsfg`）前缀**，卸载游戏时自动还原。<br>· **Heroic / Lutris 等第三方启动器**：外层启动器的 Steam 启动项通常无法透传给子游戏；请在 Heroic/Lutris 的单游戏环境变量中手动填入 `WINEDLLOVERRIDES=dxgi=n,b`（RE 引擎填 `dxgi=n,b;dinput8=n,b`，RDR2 填 `winmm=n,b`），或把游戏本体 `.exe` 直接加为独立非 Steam 游戏后再由插件一键接管。 |
| **⛔ 无法通过启动项强开** | · **主机模拟器**（Cemu、Eden、Ryujinx、RPCS3、Dolphin 等）<br>· **带内核反作弊的联机网游**（插件自动拦截）<br>· **无运动矢量老游戏 / 静态内置 FSR 1/3 的原生移植**（如 UltraTears） | 缺少 PC 渲染管线超分接口或存在封号风险，无法使用 OptiScaler / `fsr4up-vk`；建议使用 SteamOS 自带 Gamescope FSR 1。 |

---

## 🧪 实验性功能（小样本 / 持续验证中）

> 为保持主流程简洁稳定，以下样本量较少、依赖第三方桥接或上游仍在迭代的实验性适配统一归口在插件 **「设置 → 实验性功能」** 开关下（默认关闭，开启后在概览与游戏库显示；已安装游戏即使关闭开关仍可正常管理）。

1. **Unity 引擎无超分游戏 — `UnityUpscalerBridge`（兼容库样本：89 款）**
   - **适用条件**：64 位 Unity `2019.4+` 游戏，本身无 DLSS / FSR / XeSS（仅有 TAA 或无抗锯齿）。
   - **开启方法**：启动游戏后，在「概览」页开启 **「启用 UnityUpscalerBridge」**（首次自动从 [cdozdil/UnityUpscalerBridge](https://github.com/cdozdil/UnityUpscalerBridge) 拉取 320 KB `.asi` 并强制校验 SHA-256），点击安装并重启游戏，在画面设置中开启 **TAA**；若游戏没有 TAA 选项，再勾选 **「强制开启 TAA (ForceTaa)」**。
   - **局限说明**：目前社区实测样本中约 85% 仅支持 **原生抗锯齿（Native AA 1.0x，改善锯齿与清晰度、不降分辨率提帧）**，少数作品支持完整降分超分；游戏卡片会自动标出兼容库结论。启用前会自动备份用户已有 `UnityUpscalerBridge.ini`，关闭或卸载时无损还原。
2. **Unreal Engine 无超分游戏 — `Luma Unreal Engine` 共存串联（兼容库样本：25 款）**
   - **适用条件**：无内置超分的 UE4 / UE5 游戏，需先自行安装社区 Luma UE Mod（游戏目录含 `*luma*.addon64` + ReShade）。
   - **开启方法**：先装好 Luma UE Mod → 再使用 DeckScale 4 一键安装：插件自动识别 Luma 并通过 `ReShade64.dll` 串联，自动写入 OptiScaler v10 安全参数（`LoadReShade=true`、`CreateD3D12DeviceForLuma=false`、`DontUseNTShared=true`）。重启后按卡片提示运行（通常需 DX11）并在 Luma 菜单中选择 DLSS 转喂 FSR 4.1.2 Lite。
3. **第三方单游戏超分 Mod 二段桥接（兼容库样本：21 款）**
   - **适用条件**：本身无超分，但社区已有独立 Mod 导出运动矢量的特定老游戏（如《只狼：影逝二度》`SekiroTSR`、《艾尔登法环》`ERSS-FG` 等）。
   - **开启方法**：先按对应 Mod 说明装好第三方超分 Mod，再用 DeckScale 4 安装 OptiScaler 接在后级转喂 FSR 4.1.2 Lite；游戏库卡片会自动标明所需 Mod 名称。
4. **《王国之泪》Linux 原生重编译预留适配（`totk-pc-recomp`，Full 版）**
   - **适用条件**：仅针对 `valentderah/totk-pc-recomp` 的 Linux 原生游戏本体（自动忽略安装器 `TotK-Setup*.AppImage` 及辅助程序），需上游构建已开启外部 `amd_fidelityfx_upscaler_vk.so` 加载支持；Windows `.exe` + Proton 版本直接走常规 OptiScaler 主通道。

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
| **完整版（Full）** | `DeckScale4-<version>-full.zip` | ~37 MB | 同时需要 **Proton + Linux 原生 Vulkan 重编译游戏**（内置 `amd_fidelityfx_upscaler_vk.so`） |
| **轻量版（Lite）** | `DeckScale4-<version>-lite.zip` | ~15 MB | 仅需 **Windows / Proton 游戏**（含实验性 Unity / Luma 扩展），不含 69 MB 原生 `.so` |

> **说明**：`DeckScale 4` 使用独立插件目录 `DeckScale4/` 与独立包标识 `deckscale4`。若之前安装过早期旧版插件，请先在旧插件中执行「全部游戏卸载还原」并在 Decky 中卸载旧插件，再安装 `DeckScale 4`。

---

## 安装与使用

1. 前往 [GitHub Releases](https://github.com/x7c46/DeckScale4/releases/latest) 下载对应的 **Full** 或 **Lite** 安装包（`.zip`）。
2. 在 SteamOS 游戏模式下打开快速访问菜单 → **Decky 设置 → 开发者模式 → 从 ZIP 安装插件**。
3. 首次打开 **DeckScale 4** 点击 **「同意并下载」**（按固定 SHA-256 下载官方 OptiScaler 与 AMD FSR 4.1.2 核心文件；若 `~/Downloads/` 已提前放好通过 SHA-256 校验的 `amdxcffx64.dll` / `amdvkffx64.dll`，将自动离线本地导入）。
4. 先启动游戏进入主菜单，打开「概览」页点击安装，重启游戏并在画面设置中选择对应超分输入即可。

### 安全与卸载说明
- **强制 SHA-256 完整性校验**：所有联网下载的二进制组件（OptiScaler、OptiPatcher、UnityUpscalerBridge 与 AMD FSR 4 DLL）均**强制要求有效 64 位 SHA-256 摘要**，缺失或校验不匹配即拒绝使用。AMD FSR 4.1.2 DLL 托管于独立资源仓 [x7c46/deckscale4-assets](https://github.com/x7c46/deckscale4-assets/releases/tag/fsr4-4.1.2)，固定校验值如下（可与官方驱动文件独立比对）：
  - `amdxcffx64.dll`（85,684,104 B）：`c33a287f3048bf02311cae430b6a977500b94ca7b315cd7bff751e6b03e483e3`
  - `amdvkffx64.dll`（72,497,568 B）：`80e761f7c8c0ec8ead7b321df01911baaf917defae51388d29eaecb1d6bc58bd`
- **不误删用户配置与第三方 Mod**：卸载游戏配置时仅清理插件自身记录的文件与空目录，绝不递归删除非空 `reframework/` 内的用户 Mod；启用 Unity 桥接前会自动备份已有 `UnityUpscalerBridge.ini`，关闭或卸载时无损还原（若原始备份缺失，拒绝删文件并保持开启状态提醒用户）；UE DX11 防闪烁按稳定路径哈希建立安全快照并仅针对 `r.NGX.DLSS.DilateMotionVectors` 项做精准修改与还原，绝不覆盖你在开启后对 `Engine.ini` 做的其他画质/帧率调整，且恢复失败时保留记录并明确提示重试。
- **Full ↔ Lite 版本切换提醒**：若计划从**完整版（Full）**切换为**轻量版（Lite）**，请先在插件内卸载已配置的原生 Linux Vulkan 游戏，避免残留的 `amd_fidelityfx_upscaler_vk.so` 与启动环境变量继续生效；即使直接覆盖安装 Lite 版，概览页也会自动检测到原生残留并提供一键清理入口。另插件内更新自动清理仅删除**当前同规格**（Full 或 Lite）的旧安装包，不会误删另一规格 ZIP。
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
