// SPDX-License-Identifier: BSD-3-Clause
// Copyright (c) 2026 x7c46

import type { LangCode, LangSetting, PluginVariant } from "./types";

export const PLUGIN_DISPLAY_NAME = "FSR4Lite On SteamOS";

export function detectClientLocale(): string {
  try {
    const lm = (window as unknown as { LocalizationManager?: { GetPreferredLanguage?: () => string } }).LocalizationManager;
    const steamLang = lm?.GetPreferredLanguage?.();
    if (steamLang) return steamLang;
  } catch {
    /* ignore */
  }
  try {
    if (navigator.language) return navigator.language;
  } catch {
    /* ignore */
  }
  return "zh-CN";
}

export function resolveLang(setting?: LangSetting, clientLocale?: string): LangCode {
  if (setting === "zh" || setting === "en") return setting;
  const raw = (clientLocale || detectClientLocale()).toLowerCase();
  if (raw.startsWith("zh") || raw.includes("chinese")) return "zh";
  return "en";
}

export interface Strings {
  langAttr: string;
  unknownError: string;
  noBackendReply: string;
  steamNoLaunchOpts: string;
  steamLaunchOptsFail: string;
  steamSaveOptsFail: string;
  back: string;
  retry: string;
  cancel: string;
  starting: string;
  ready: string;
  needsSetup: string;
  activeCountSuffix: (n: number) => string;
  editionBadge: (v: PluginVariant) => string;
  // Pills & chips
  pillActive: string;
  pillPaused: string;
  pillRestart: string;
  pillStarting: string;
  pillInactive: string;
  pillOff: string;
  pillBlocked: string;
  pillUnsupported: string;
  pillLiteEdition: string;
  pillLinuxNative: string;
  pillScanning: string;
  pillNotFound: string;
  chipFsr4NonLite: string;
  chipPickUpscaler: string;
  chipNeedFix: string;
  chipUnplayed: string;
  // Legacy / initial setup cards
  beforeStart: string;
  cleanLegacyTitle: string;
  cleanLegacyDesc: (n: number) => string;
  cleaning: string;
  cleanNow: string;
  firstSetup: string;
  downloadingTitle: (done: string, total: string) => string;
  downloadTitle: string;
  downloadDesc: (total: string) => string;
  cancelDownload: string;
  acceptAndDownload: string;
  lastDownloadFailed: (err: string) => string;
  // Now playing card
  nowPlaying: string;
  noGameRunning: string;
  noGameRunningNote: string;
  scanningGameNote: string;
  notFoundGameNote: string;
  antiCheatBlockedMeta: (ac: string) => string;
  antiCheatBlockedNote: (ac: string) => string;
  unsupportedNativeMeta: string;
  incompatibleMeta: string;
  liteEditionNativeNote: string;
  manualOptiNote: string;
  defaultNativeInstallTip: string;
  defaultProtonInstallTip: (pick: string) => string;
  noStandaloneDll: string;
  metaMethod: string;
  metaProxy: string;
  working: string;
  uninstallBtn: string;
  installBtn: string;
  removeOldOptiBtn: string;
  restartingBtn: string;
  restartNowBtn: string;
  checkSetupLink: string;
  restartConfirmTitle: (name: string) => string;
  restartConfirmDesc: string;
  restartConfirmOk: string;
  restartFailedToast: (name: string) => string;
  removedOldToast: (name: string) => string;
  // Pick upscaler helper
  orWord: string;
  listSep: string;
  notBuiltInFsr: (list: string) => string;
  // Sharpness
  customSharpness: string;
  sharpnessOffDesc: string;
  sharpnessOnDesc: string;
  sharpnessLevel: string;
  nonLinearLabel: (mode: string) => string;
  nonLinearOffDesc: string;
  nonLinearOnDesc: (key: string) => string;
  // How to use
  howToUse: string;
  step1: string;
  step2: string;
  step3: string;
  // Your games
  yourGames: string;
  installedCount: (installed: number, active: number) => string;
  scanningLibrary: string;
  noCompatibleGames: string;
  totalCompatibleGames: (n: number) => string;
  noneSetUpYet: string;
  nonSteamTag: string;
  rowAutoTurnedOff: string;
  moreGamesToggle: (open: boolean, n: number) => string;
  moreGamesDesc: string;
  // Settings
  settingsHeader: string;
  languageLabel: string;
  languageDesc: string;
  languageOptions: Array<[LangSetting, string]>;
  sessionToastLabel: string;
  sessionToastDesc: string;
  overlayLabel: string;
  overlayDesc: string;
  overlaySizeLabel: string;
  overlaySizeDesc: string;
  overlaySizes: Array<[string, string]>;
  overlayPosLabel: string;
  overlayCorners: Array<[string, string]>;
  watermarkLabel: string;
  watermarkDesc: string;
  // More & manual updates
  moreHeader: string;
  updateComponentsLabel: string;
  updatingComponentsLabel: string;
  updateComponentsDesc: (opti: string, op: string, compatCount?: number, compatDate?: string) => string;
  checkPluginUpdateLabel: string;
  checkingPluginUpdateLabel: string;
  checkPluginUpdateDesc: (v: PluginVariant, ver: string) => string;
  pluginUpToDate: (v: PluginVariant, ver: string) => string;
  pluginUpdateFoundTitle: (ver: string, v: PluginVariant) => string;
  downloadPluginUpdateBtn: (ver: string, sizeMb: string) => string;
  downloadingPluginUpdateBtn: string;
  pluginDownloadedNote: (path: string, reused: boolean, cleanedOld?: number) => string;
  releaseNotesMore: (n: number) => string;
  releaseNotesLess: string;
  rescanLabel: string;
  rescanningLabel: string;
  uninstallAllLabel: string;
  uninstallingAllLabel: (progress: string) => string;
  uninstallAllDesc: string;
  uninstallAllIncompleteToast: string;
  uninstallAllDoneToast: (n: number) => string;
  aboutLabel: string;
  aboutVersionDesc: (ver: string, v: PluginVariant) => string;
  // CheckPage
  checkSetupTitle: string;
  checkLoadError: string;
  checkFailedLabel: string;
  currentGameLabel: string;
  allChecksOk: string;
  checksNeedAttention: (n: number) => string;
  fixing: string;
  fixSetupBtn: string;
  saveReportBtn: string;
  recheckBtn: string;
  savedToPrefix: string;
  diagDetailsHeader: string;
  nativeLogTitle: string;
  nativeLogDesc: string;
  optiLogTitle: string;
  optiLogDesc: string;
  // Check items
  chkNotInstalledTitle: string;
  chkNotInstalledDesc: string;
  chkNativeFilesOk: string;
  chkNativeFilesOkDesc: (p: string) => string;
  chkNativeFilesBad: string;
  chkNativeFilesBadDesc: string;
  chkNativeEnvOk: (v: string) => string;
  chkNativeEnvOkDesc: string;
  chkNativeEnvBad: (v: string) => string;
  chkNativeEnvBadDesc: string;
  chkNativeLogOk: string;
  chkNativeLogOkDesc: string;
  chkNativeLogWarn: string;
  chkNativeLogWarnDesc: string;
  chkNativeModeTitle: string;
  chkNativeModeDesc: string;
  chkNativeLiteTitle: string;
  chkNativeLiteDesc: string;
  chkNativeFsr4Title: string;
  chkNativeFsr4Desc: string;
  chkNativeWaitTitle: string;
  chkNativeWaitDesc: string;
  chkNativeUnsupTitle: string;
  chkNativeNoneTitle: string;
  chkNativeNoneDesc: string;
  chkUnplayedTitle: string;
  chkNativeUnplayedDesc: string;
  chkOptiFilesOk: string;
  chkOptiFilesOkDesc: (exe: string, proxy: string) => string;
  chkOptiFilesBad: string;
  chkOptiFilesBadDesc: string;
  chkOptiBuildMatch: string;
  chkOptiBuildDiff: (cur: string) => string;
  chkLaunchOk: string;
  chkLaunchOkDesc: string;
  chkLaunchBad: string;
  chkLaunchBadDesc: string;
  chkThirdPartyLayerTitle: string;
  chkThirdPartyLayerDesc: string;
  chkRdr2VulkanTitle: string;
  chkRdr2VulkanDesc: string;
  chkCompatDx12ReqTitle: string;
  chkCompatDx12ReqDesc: string;
  chkCompatDx12RecTitle: (arg: string) => string;
  chkCompatDx12RecDesc: (arg: string) => string;
  chkCompatDx12OkTitle: (arg: string) => string;
  chkCompatDx12OkDesc: string;
  chkProtonNever: string;
  chkProtonNeverDesc: string;
  chkProtonSupported: string;
  chkProtonOldDesc: string;
  chkGameUpscalers: (list: string) => string;
  chkGameUpscalersDesc: string;
  chkOptiLiteTitle: string;
  chkOptiLiteDesc: string;
  chkOptiFsr4Title: string;
  chkOptiFsr4Desc: string;
  chkOptiFsr3Title: string;
  chkOptiWaitTitle: string;
  chkOptiUnsupTitle: string;
  chkOptiNoneTitle: string;
  chkOptiNoneDesc: string;
  chkOptiUnplayedDesc: string;
  // About page
  aboutTitle: string;
  aboutEyebrow: (v: PluginVariant) => string;
  aboutSummary: string;
  creditsHeader: string;
  creditOptiScaler: (opti: string) => string;
  creditFsr4upTitle: string;
  creditFsr4upDesc: string;
  creditFsr4ModelTitle: string;
  creditFsr4ModelDesc: string;
  creditRefTitle: string;
  creditRefDesc: string;
  creditOpTitle: string;
  creditOpDesc: (tag: string) => string;
  creditCompatTitle: string;
  creditCompatDesc: (count?: number, date?: string, rules?: number) => string;
  creditUpstreamTitle: string;
  creditUpstreamDesc: string;
  creditLicenseTitle: string;
  creditLicenseDesc: string;
  // Background session notifications
  toastActiveTitle: (name: string, minutes: number) => string;
  toastActiveFallback: (name: string) => string;
  toastNotActiveTitle: (name: string) => string;
  toastTurnedOffTitle: string;
  toastTurnedOffFallback: string;
  toastRetryTitle: string;
  toastRetryFallback: string;
  toastSessionInactiveTitle: string;
  toastSessionInactiveFallback: string;
  currentGameFallback: string;
}

const ZH: Strings = {
  langAttr: "zh-CN",
  unknownError: "未知错误",
  noBackendReply: "后端未返回响应。",
  steamNoLaunchOpts: "Steam 未返回启动选项",
  steamLaunchOptsFail: "Steam 未返回启动选项，请重试。",
  steamSaveOptsFail: "Steam 未保存启动选项，请在游戏属性中手动确认。",
  back: "返回",
  retry: "重试",
  cancel: "取消",
  starting: "正在启动…",
  ready: "已就绪",
  needsSetup: "需要初始化",
  activeCountSuffix: (n) => `· ${n} 款生效`,
  editionBadge: (v) => (v === "full" ? "完整版" : "轻量版"),
  pillActive: "已生效",
  pillPaused: "已关闭超分",
  pillRestart: "需重启游戏",
  pillStarting: "检测中",
  pillInactive: "未生效",
  pillOff: "未开启",
  pillBlocked: "已阻止",
  pillUnsupported: "暂不支持",
  pillLiteEdition: "仅 Proton 轻量版",
  pillLinuxNative: "Linux 原生版",
  pillScanning: "扫描中",
  pillNotFound: "未找到",
  chipFsr4NonLite: "FSR 4",
  chipPickUpscaler: "请开启超分",
  chipNeedFix: "需修复",
  chipUnplayed: "尚未游玩",
  beforeStart: "开始之前",
  cleanLegacyTitle: "清理 1.x 旧版残留",
  cleanLegacyDesc: (n) => `检测到 ${n} 款游戏仍保留 1.x 旧版文件，点击下方按钮可自动清理并恢复原启动选项。`,
  cleaning: "清理中…",
  cleanNow: "立即清理",
  firstSetup: "首次初始化",
  downloadingTitle: (done, total) => `下载中… ${done} / ${total}`,
  downloadTitle: "下载 OptiScaler 与 FSR 4",
  downloadDesc: (total) => `仅需首次下载约 ${total}（官方 OptiScaler 与 AMD FSR 4.1.2 核心文件）。下载即表示同意 AMD FSR 许可协议。`,
  cancelDownload: "取消下载",
  acceptAndDownload: "同意并下载",
  lastDownloadFailed: (err) => `上次下载失败：${err}`,
  nowPlaying: "正在游玩",
  noGameRunning: "当前未运行游戏",
  noGameRunningNote: "先启动一款游戏，再打开此插件面板一键安装。",
  scanningGameNote: "正在游戏库中查找此游戏…",
  notFoundGameNote: "扫描未找到此游戏目录。如刚刚安装或更新过游戏，请到下方「更多」里点「重新扫描游戏库」。",
  antiCheatBlockedMeta: (ac) => `已阻止：${ac}`,
  antiCheatBlockedNote: (ac) => `检测到 ${ac} 反作弊。注入 OptiScaler 可能导致封号，已自动阻止安装。`,
  unsupportedNativeMeta: "暂不支持原生 FSR 4",
  incompatibleMeta: "已阻止：OptiScaler 暂不兼容",
  liteEditionNativeNote: "当前安装的是轻量版（不含原生 Linux 共享库）。如需为原生 Linux Vulkan 重编译游戏启用 FSR 4，请从 GitHub Release 安装完整版（Full）ZIP，或手动将 amd_fidelityfx_upscaler_vk.so 放入插件的 assets/ 目录。",
  manualOptiNote: "检测到此游戏目录已有其他来源安装的 OptiScaler，请先移除后再安装（旧文件会备份移出，不会直接删除）。",
  defaultNativeInstallTip: "安装完成后请重启游戏，并在游戏设置中选择 FSR 4。",
  defaultProtonInstallTip: (pick) => `安装完成后请重启游戏，并在游戏画面设置中选择 ${pick}。`,
  noStandaloneDll: "未检出独立超分 DLL",
  metaMethod: "方式",
  metaProxy: "代理",
  working: "处理中…",
  uninstallBtn: "卸载 FSR 4.1 Lite",
  installBtn: "安装 FSR 4.1 Lite",
  removeOldOptiBtn: "移出旧版 OptiScaler",
  restartingBtn: "重启中…",
  restartNowBtn: "立即重启游戏",
  checkSetupLink: "检查配置 ›",
  restartConfirmTitle: (name) => `重启《${name}》？`,
  restartConfirmDesc: "请先保存游戏进度，关闭游戏会丢失未保存的内容。",
  restartConfirmOk: "立即重启",
  restartFailedToast: (name) => `无法自动重启《${name}》，请手动退出并重新启动游戏。`,
  removedOldToast: (name) => `已将旧版 OptiScaler 移出《${name}》，现在可以安装 FSR 4.1 Lite。`,
  orWord: " 或 ",
  listSep: "、",
  notBuiltInFsr: (list) => `${list}（不要选游戏自带的 FSR）`,
  customSharpness: "自定义锐化强度",
  sharpnessOffDesc: "关闭时使用游戏默认锐化；开启后可自定义强度（对无锐化滑块的 DLSS 游戏同样生效）。",
  sharpnessOnDesc: "0% 为完全不锐化，修改后需重启游戏生效。",
  sharpnessLevel: "锐化强度",
  nonLinearLabel: (mode) => `FSR 4 防闪屏（Non-Linear ${mode}）`,
  nonLinearOffDesc: "如过场或画面出现闪屏、黑屏或异常鬼影，可开启此项（修改后需重启游戏生效）。",
  nonLinearOnDesc: (key) => `已启用 ${key}=true（需重启游戏生效）。若感觉额外鬼影增加可随时关闭。`,
  howToUse: "使用步骤",
  step1: "1. 先启动游戏并等待进入主菜单。",
  step2: "2. 打开本插件面板，点击「安装 FSR 4.1 Lite」。",
  step3: "3. 重启游戏并在画面设置中选择 FSR、DLSS 或 XeSS，生效时会弹出提示。",
  yourGames: "我的游戏",
  installedCount: (inst, act) => `已装 ${inst} 款${act ? ` · ${act} 款生效` : ""}`,
  scanningLibrary: "正在扫描游戏库…",
  noCompatibleGames: "未检测到支持 FSR、DLSS 或 XeSS 的游戏。",
  totalCompatibleGames: (n) => `共 ${n} 款兼容游戏`,
  noneSetUpYet: "尚未安装，请先启动一款游戏进行安装。",
  nonSteamTag: "非 Steam",
  rowAutoTurnedOff: "已自动关闭：启动后立即退出",
  moreGamesToggle: (open, n) => `${open ? "收起" : "展开"}其余 ${n} 款游戏`,
  moreGamesDesc: "先启动游戏，即可在上方「正在游玩」卡片中安装。",
  settingsHeader: "设置",
  languageLabel: "界面语言 / Language",
  languageDesc: "默认跟随 Steam 系统语言，也可手动切换中文或英文。",
  languageOptions: [["auto", "跟随系统"], ["zh", "简体中文"], ["en", "English"]],
  sessionToastLabel: "生效时弹出通知",
  sessionToastDesc: "当 FSR 4.1 Lite 在游戏中成功激活时提醒。",
  overlayLabel: "显示 FPS 与分辨率浮层",
  overlayDesc: "在所有已启用游戏中开启 OptiScaler 简洁性能浮层。",
  overlaySizeLabel: "浮层字号",
  overlaySizeDesc: "已针对 SteamOS / 掌机屏幕缩放适配。",
  overlaySizes: [["small", "小"], ["medium", "中"], ["large", "大"], ["xlarge", "超大"], ["huge", "特大"], ["max", "最大"]],
  overlayPosLabel: "浮层位置",
  overlayCorners: [["topleft", "左上角"], ["topright", "右上角"], ["bottomleft", "左下角"], ["bottomright", "右下角"]],
  watermarkLabel: "显示 AMD 水印",
  watermarkDesc: "仅用于截图对比或核验 FSR 4 是否激活。",
  moreHeader: "更多",
  updateComponentsLabel: "手动更新组件与兼容库",
  updatingComponentsLabel: "正在更新组件、兼容库并清理缓存…",
  updateComponentsDesc: (opti, op, compatCount, compatDate) =>
    `仅点击时联网，同步 OptiScaler、OptiPatcher 与社区兼容库并自动清理旧缓存。当前：${opti} · ${op}${compatCount ? ` · 兼容库 ${compatCount} 款${compatDate ? `（${compatDate}）` : ""}` : ""}`,
  checkPluginUpdateLabel: "手动检查插件更新",
  checkingPluginUpdateLabel: "正在检查 GitHub Release…",
  checkPluginUpdateDesc: (v, ver) => `当前：v${ver}（${v === "full" ? "完整版 Full" : "轻量版 Lite"}，仅匹配同版本更新）`,
  pluginUpToDate: (v, ver) => `已是最新${v === "full" ? "完整版" : "轻量版"}（v${ver}）。`,
  pluginUpdateFoundTitle: (ver, v) => `发现新版本 v${ver}（${v === "full" ? "完整版 Full" : "轻量版 Lite"}）`,
  downloadPluginUpdateBtn: (ver, sizeMb) => `下载 v${ver} 安装包到 Downloads（${sizeMb}）`,
  downloadingPluginUpdateBtn: "正在下载并校验 SHA-256…",
  pluginDownloadedNote: (p, reused, cleanedOld) =>
    `${reused ? "已复用本地已校验安装包" : "已下载并校验完成"}：${p}${cleanedOld ? `（已自动清理 ${cleanedOld} 个旧版安装包）` : ""}。请前往 Decky → 开发者 → 从 ZIP 安装插件覆盖安装（已配置的游戏会完整保留）。`,
  releaseNotesMore: (n) => `展开其余 ${n} 项更新 ▾`,
  releaseNotesLess: "收起更新说明 ▴",
  rescanLabel: "重新扫描游戏库",
  rescanningLabel: "扫描中…",
  uninstallAllLabel: "从全部游戏中卸载",
  uninstallingAllLabel: (prog) => `卸载中… ${prog}`,
  uninstallAllDesc: "将所有游戏还原为安装前状态。",
  uninstallAllIncompleteToast: "部分游戏未能完全还原，请检查卡片提示与 Steam 启动选项。",
  uninstallAllDoneToast: (n) => `已从 ${n} 款游戏中卸载并还原。`,
  aboutLabel: "关于",
  aboutVersionDesc: (ver, v) => `v${ver} · ${v === "full" ? "完整版 (Full)" : "轻量版 (Lite)"}`,
  checkSetupTitle: "检查配置",
  checkLoadError: "无法读取该游戏的配置信息。",
  checkFailedLabel: "检查失败",
  currentGameLabel: "当前游戏",
  allChecksOk: "所有配置均正常。",
  checksNeedAttention: (n) => `下方有 ${n} 项需要注意。`,
  fixing: "修复中…",
  fixSetupBtn: "修复配置",
  saveReportBtn: "导出诊断报告到 Downloads",
  recheckBtn: "重新检查",
  savedToPrefix: "已保存至：",
  diagDetailsHeader: "诊断明细",
  nativeLogTitle: "原生 FSR 4 日志",
  nativeLogDesc: "FSR4UP_LOG 与游戏日志中与 FSR 4 相关的关键记录。",
  optiLogTitle: "OptiScaler 日志",
  optiLogDesc: "上次游玩与 FSR 4 相关的关键日志行。",
  chkNotInstalledTitle: "尚未安装",
  chkNotInstalledDesc: "请先为此游戏安装 FSR 4.1 Lite。",
  chkNativeFilesOk: "原生 FSR 4.1.2 文件完整",
  chkNativeFilesOkDesc: (p) => `库文件已就位：${p}。`,
  chkNativeFilesBad: "缺少原生 FSR 4.1.2 文件",
  chkNativeFilesBadDesc: "未找到已部署的 amd_fidelityfx_upscaler_vk.so，请点击上方「修复配置」。",
  chkNativeEnvOk: (v) => `启动选项已配置（${v}）`,
  chkNativeEnvOkDesc: "游戏启动时会自动加载原生 FSR 4.1.2 共享库。",
  chkNativeEnvBad: (v) => `缺少 ${v} 启动选项`,
  chkNativeEnvBadDesc: "未检测到环境变量或 %command%，请点击上方「修复配置」。",
  chkNativeLogOk: "日志验证已配置（FSR4UP_LOG）",
  chkNativeLogOkDesc: "可在游玩时实时监控 FSR 4.1.2 激活状态与分辨率。",
  chkNativeLogWarn: "未配置 FSR4UP_LOG 日志选项",
  chkNativeLogWarnDesc: "不影响 FSR 4 运行，但缺少此项将无法自动核验绿灯；点击上方「修复配置」可补回。",
  chkNativeModeTitle: "运行模式：Linux 原生 Vulkan",
  chkNativeModeDesc: "原生程序直接通过 fsr4up-vk 调用 AMD FSR 4.1.2（支持 Steam Deck / RDNA 2 / 3 / 4），无需 Proton 或 OptiScaler。",
  chkNativeLiteTitle: "原生 FSR 4.1.2 已生效",
  chkNativeLiteDesc: "上次游玩日志确认运行了 FSR 4.1.2。",
  chkNativeFsr4Title: "已加载原生 FSR 4.1.2",
  chkNativeFsr4Desc: "已加载 fsr4up-vk。",
  chkNativeWaitTitle: "尚未检测到 FSR 4 激活",
  chkNativeWaitDesc: "请在游戏设置中开启 FSR 4 后进游戏游玩一会儿。",
  chkNativeUnsupTitle: "当前 Vulkan 环境不支持 FSR 4.1.2",
  chkNativeNoneTitle: "原生 FSR 4.1.2 未加载",
  chkNativeNoneDesc: "请检查下方日志或点击上方「修复配置」。",
  chkUnplayedTitle: "尚未游玩检测",
  chkNativeUnplayedDesc: "请开启游戏内 FSR 4 后游玩一会儿，再回来查看结果。",
  chkOptiFilesOk: "OptiScaler 文件完整",
  chkOptiFilesOkDesc: (exe, proxy) => `位于 ${exe} 同目录，代理文件名 ${proxy}。`,
  chkOptiFilesBad: "缺少插件文件",
  chkOptiFilesBadDesc: "游戏更新或文件校验可能移除了文件，请点击上方「修复配置」。",
  chkOptiBuildMatch: "当前与本地缓存的 OptiScaler 版本一致。",
  chkOptiBuildDiff: (cur) => `本地缓存版本为 ${cur}（可在「更多」中点击「手动更新组件与兼容库」同步）。`,
  chkLaunchOk: "启动选项已配置",
  chkLaunchOkDesc: "Proton 会自动加载 OptiScaler。",
  chkLaunchBad: "缺少启动选项",
  chkLaunchBadDesc: "没有启动选项时 Proton 会忽略 OptiScaler，请点击上方「修复配置」。",
  chkThirdPartyLayerTitle: "检测到第三方补帧/渲染层启动项",
  chkThirdPartyLayerDesc: "当前启动选项包含 mako-run / lsfg 等外部渲染层，与 OptiScaler 同时启用容易引发启动崩溃（尤其是 R 星游戏）。如遇闪退请先在游戏属性中暂时移除测试。",
  chkRdr2VulkanTitle: "《荒野大镖客 2》为 Vulkan 模式",
  chkRdr2VulkanDesc: "检测到 system.xml 仍设为 Vulkan（加载插件会闪退）。请先关闭插件进游戏（或编辑 system.xml）把图形 API 改为 DirectX 12，再开启插件并选择 FSR 2。",
  chkCompatDx12ReqTitle: "缺少 SteamOS 必需的 -dx12 启动参数",
  chkCompatDx12ReqDesc: "社区兼容库注明此游戏在 Linux / SteamOS 下必须加 -dx12 启动参数，否则开场画面易闪退。请在 Steam 游戏属性 → 启动选项末尾追加 -dx12。",
  chkCompatDx12RecTitle: (arg) => `建议添加 ${arg} 启动参数`,
  chkCompatDx12RecDesc: (arg) => `未检测到 ${arg}。SteamOS RADV 下 DX11 互操作易掉帧或闪烁，建议在 Steam 启动选项的 %command% 后添加 ${arg}。`,
  chkCompatDx12OkTitle: (arg) => `已配置 DX12 启动参数（${arg}）`,
  chkCompatDx12OkDesc: "游戏将优先以原生 DirectX 12 运行 FSR 4.1 Lite。",
  chkProtonNever: "Proton：尚未启动过",
  chkProtonNeverDesc: "请先启动一次游戏，让 Steam 初始化 Proton 环境。",
  chkProtonSupported: "已支持。",
  chkProtonOldDesc: "版本低于 Proton 10。如果 FSR 4.1 Lite 未生效，请在游戏「属性 → 兼容性」中选择 Proton Experimental。",
  chkGameUpscalers: (list) => `游戏内置超分：${list}`,
  chkGameUpscalersDesc: "请在游戏画面设置中任选其一，OptiScaler 会自动将其替换为 FSR 4.1 Lite。",
  chkOptiLiteTitle: "FSR 4.1 Lite 已生效",
  chkOptiLiteDesc: "上次游玩的 OptiScaler 日志确认运行了 Lite 模型。",
  chkOptiFsr4Title: "运行了 FSR 4，但未确认 Lite",
  chkOptiFsr4Desc: "请点击上方「修复配置」后重试；若仍未解决可导出报告排查。",
  chkOptiFsr3Title: "游戏运行在 FSR 3",
  chkOptiWaitTitle: "超分器尚未启动",
  chkOptiUnsupTitle: "当前环境不支持 FSR 4",
  chkOptiNoneTitle: "OptiScaler 未加载",
  chkOptiNoneDesc: "请再次启动游戏，插件会自动检查或尝试其他代理文件名。",
  chkOptiUnplayedDesc: "请开启超分后进游戏玩一会儿，再回来查看结果。",
  aboutTitle: "关于",
  aboutEyebrow: (v) => (v === "full" ? "SteamOS 完整版 (Full)" : "SteamOS 轻量版 (Lite)"),
  aboutSummary: "由 x7c46 维护的非官方 SteamOS / Steam Deck 开源衍生版，通过 OptiScaler（Proton 游戏）与 fsr4up-vk（Linux 原生 Vulkan 重编译游戏）启用 AMD FSR 4.1.2。",
  creditsHeader: "组件与开源致谢",
  creditOptiScaler: (opti) => `${opti}，由 cdozdil 及贡献者开发（GPL-3.0），从官方 GitHub 原版下载。`,
  creditFsr4upTitle: "fsr4up-vk (Linux 原生)",
  creditFsr4upDesc: "基于 auz466/fsr4up-vk（MIT，Copyright Austin）与 AMD FidelityFX SDK 2.4.0（MIT）构建，支持 Steam Deck 与 RDNA 2/3/4 原生运行 FSR 4.1.2。",
  creditFsr4ModelTitle: "FSR 4 模型文件",
  creditFsr4ModelDesc: "AMD 官方签名版 FSR 4.1.2 DLL，来自公开 GitLab 社区镜像（db1261/fsr4-files，致谢 TheRazerMD），全程 SHA-256 校验。",
  creditRefTitle: "REFramework",
  creditRefDesc: "由 praydog 开发（MIT）。已内置离线版 nightly-01481，仅在 RE 引擎游戏需要时按需启用。",
  creditOpTitle: "OptiPatcher",
  creditOpDesc: (tag) => `由 OptiScaler 团队开发（MIT）。当前：${tag}，用于为部分游戏在 AMD 显卡上解锁 DLSS 选项。`,
  creditCompatTitle: "OptiScaler 社区兼容库",
  creditCompatDesc: (count, date, rules) =>
    `来源：OptiScaler Wiki Compatibility-List。已同步 ${count || 0} 款游戏${date ? `（${date}）` : ""}${rules ? `，含 ${rules} 款 SteamOS / FSR 4 自动规则与避坑提示` : ""}，可在「更多」中手动刷新。`,
  creditUpstreamTitle: "上游项目致谢",
  creditUpstreamDesc: "基于 Steam Machine Life（drew1522/fsr4-lite-steamos）与 Rayekkk（FSR4Injector）开源作品（BSD-3-Clause）衍生改进。",
  creditLicenseTitle: "开源协议与声明",
  creditLicenseDesc: "BSD-3-Clause（x7c46/FSR4Lite-On-SteamOS）。7-Zip 作者 Igor Pavlov（LGPL）。与 AMD、Valve、OptiScaler 及 Steam Machine Life 无官方关联。",
  toastActiveTitle: (name, m) => `${PLUGIN_DISPLAY_NAME} 已在《${name}》生效${m ? `（${m} 分钟后激活）` : ""}`,
  toastActiveFallback: (name) => `《${name}》正在运行 FSR 4.1.2 Lite。`,
  toastNotActiveTitle: (name) => `${PLUGIN_DISPLAY_NAME} 在《${name}》中尚未生效`,
  toastTurnedOffTitle: `${PLUGIN_DISPLAY_NAME} 已自动关闭`,
  toastTurnedOffFallback: "游戏启动后立即退出，已自动为您关闭该游戏的 FSR 4.1 Lite。",
  toastRetryTitle: `${PLUGIN_DISPLAY_NAME}：请再试一次`,
  toastRetryFallback: "请重新启动一次游戏。",
  toastSessionInactiveTitle: `${PLUGIN_DISPLAY_NAME} 尚未生效`,
  toastSessionInactiveFallback: "请打开「检查配置」查看原因。",
  currentGameFallback: "当前游戏",
};

const EN: Strings = {
  langAttr: "en",
  unknownError: "Unknown error",
  noBackendReply: "Backend returned no response.",
  steamNoLaunchOpts: "Steam did not return launch options",
  steamLaunchOptsFail: "Steam did not return launch options. Please try again.",
  steamSaveOptsFail: "Steam did not save the launch options. Check the game's Properties.",
  back: "Back",
  retry: "Try again",
  cancel: "Cancel",
  starting: "Starting…",
  ready: "Ready",
  needsSetup: "Setup needed",
  activeCountSuffix: (n) => `· ${n} active`,
  editionBadge: (v) => (v === "full" ? "Full" : "Lite"),
  pillActive: "Active",
  pillPaused: "Upscaler Off",
  pillRestart: "Restart game",
  pillStarting: "Checking",
  pillInactive: "Not active",
  pillOff: "Off",
  pillBlocked: "Blocked",
  pillUnsupported: "Unsupported",
  pillLiteEdition: "Lite edition",
  pillLinuxNative: "Linux native",
  pillScanning: "Scanning",
  pillNotFound: "Not found",
  chipFsr4NonLite: "FSR 4",
  chipPickUpscaler: "Pick upscaler",
  chipNeedFix: "Needs fix",
  chipUnplayed: "Not played",
  beforeStart: "Before you start",
  cleanLegacyTitle: "Clean up 1.x leftovers",
  cleanLegacyDesc: (n) => `Found ${n} game(s) still carrying legacy 1.x files. Click below to remove them and restore launch options.`,
  cleaning: "Cleaning…",
  cleanNow: "Clean up now",
  firstSetup: "First-time setup",
  downloadingTitle: (done, total) => `Downloading… ${done} / ${total}`,
  downloadTitle: "Download OptiScaler & FSR 4",
  downloadDesc: (total) => `One-time download of ~${total} (official OptiScaler nightly + AMD FSR 4.1.2 DLLs). Downloading accepts AMD's FSR license.`,
  cancelDownload: "Cancel download",
  acceptAndDownload: "Accept & download",
  lastDownloadFailed: (err) => `Last download failed: ${err}`,
  nowPlaying: "Now playing",
  noGameRunning: "No game running",
  noGameRunningNote: "Launch a game first, then open this panel to install with one click.",
  scanningGameNote: "Searching your library for this game…",
  notFoundGameNote: "Game folder not found in the scan. If recently installed or updated, use Rescan library under More.",
  antiCheatBlockedMeta: (ac) => `Blocked: ${ac}`,
  antiCheatBlockedNote: (ac) => `${ac} anti-cheat detected. Injecting OptiScaler could trigger a ban, so installs are blocked.`,
  unsupportedNativeMeta: "Native FSR 4 not supported",
  incompatibleMeta: "Blocked: incompatible with OptiScaler",
  liteEditionNativeNote: "You are using the Lite (Proton-only) edition without the native Linux Vulkan library. To enable FSR 4 for native Linux recompilation games, install the Full edition ZIP from GitHub Releases or place amd_fidelityfx_upscaler_vk.so in assets/.",
  manualOptiNote: "Another OptiScaler installation was detected in this game folder. Move it out first (files are backed up, never deleted).",
  defaultNativeInstallTip: "Restart the game after installing, then select FSR 4 in graphics settings.",
  defaultProtonInstallTip: (pick) => `Restart the game after installing, then pick ${pick} in its graphics settings.`,
  noStandaloneDll: "No standalone upscaler DLL",
  metaMethod: "Mode",
  metaProxy: "Proxy",
  working: "Working…",
  uninstallBtn: "Uninstall FSR 4.1 Lite",
  installBtn: "Install FSR 4.1 Lite",
  removeOldOptiBtn: "Move out old OptiScaler",
  restartingBtn: "Restarting…",
  restartNowBtn: "Restart game now",
  checkSetupLink: "Check setup ›",
  restartConfirmTitle: (name) => `Restart ${name}?`,
  restartConfirmDesc: "Save your progress first—closing the game loses unsaved data.",
  restartConfirmOk: "Restart now",
  restartFailedToast: (name) => `Could not automatically restart ${name}. Please close and launch it manually.`,
  removedOldToast: (name) => `Moved old OptiScaler out of ${name}. You can install FSR 4.1 Lite now.`,
  orWord: " or ",
  listSep: ", ",
  notBuiltInFsr: (list) => `${list} (not the game's built-in FSR)`,
  customSharpness: "Custom sharpness",
  sharpnessOffDesc: "Off uses the game's own sharpening; On forces RCAS strength across FSR, DLSS, and XeSS.",
  sharpnessOnDesc: "0% disables sharpening. Restart the game to apply changes.",
  sharpnessLevel: "Sharpness",
  nonLinearLabel: (mode) => `FSR 4 anti-flicker (Non-Linear ${mode})`,
  nonLinearOffDesc: "Enable if cutscenes or gameplay flicker/flash with FSR 4 (restart game to apply).",
  nonLinearOnDesc: (key) => `${key}=true enabled (restart game to apply). Disable if ghosting increases.`,
  howToUse: "How to use",
  step1: "1. Launch a game and wait for its main menu.",
  step2: "2. Open this panel and click Install FSR 4.1 Lite.",
  step3: "3. Restart the game and pick FSR, DLSS, or XeSS in graphics settings.",
  yourGames: "Your games",
  installedCount: (inst, act) => `${inst} set up${act ? ` · ${act} active` : ""}`,
  scanningLibrary: "Scanning library…",
  noCompatibleGames: "No games with FSR, DLSS, or XeSS detected yet.",
  totalCompatibleGames: (n) => `${n} compatible game(s)`,
  noneSetUpYet: "None set up yet. Launch a game to install.",
  nonSteamTag: "Non-Steam",
  rowAutoTurnedOff: "Auto-disabled: exited right after launch",
  moreGamesToggle: (open, n) => `${open ? "Hide" : "Show"} ${n} more game(s)`,
  moreGamesDesc: "Launch a game to install from the Now playing card above.",
  settingsHeader: "Settings",
  languageLabel: "Language / 语言",
  languageDesc: "Follow Steam system language automatically, or switch between Chinese and English.",
  languageOptions: [["auto", "Auto (System)"], ["zh", "简体中文"], ["en", "English"]],
  sessionToastLabel: "Notify when active",
  sessionToastDesc: "Show a toast when FSR 4.1 Lite activates in-game.",
  overlayLabel: "Show FPS & resolution overlay",
  overlayDesc: "Enable OptiScaler's minimal performance HUD in installed games.",
  overlaySizeLabel: "Overlay size",
  overlaySizeDesc: "Scaled for Steam Deck & SteamOS screens.",
  overlaySizes: [["small", "Small"], ["medium", "Medium"], ["large", "Large"], ["xlarge", "XL"], ["huge", "Huge"], ["max", "Max"]],
  overlayPosLabel: "Overlay position",
  overlayCorners: [["topleft", "Top left"], ["topright", "Top right"], ["bottomleft", "Bottom left"], ["bottomright", "Bottom right"]],
  watermarkLabel: "Show AMD watermark",
  watermarkDesc: "Useful for screenshots or verifying FSR 4 activation.",
  moreHeader: "More",
  updateComponentsLabel: "Update components & compat list",
  updatingComponentsLabel: "Updating components, compat list & cleaning caches…",
  updateComponentsDesc: (opti, op, compatCount, compatDate) =>
    `On-demand only. Syncs OptiScaler, OptiPatcher & Wiki compat list and cleans old caches. Current: ${opti} · ${op}${compatCount ? ` · ${compatCount} games${compatDate ? ` (${compatDate})` : ""}` : ""}`,
  checkPluginUpdateLabel: "Check for plugin update",
  checkingPluginUpdateLabel: "Checking GitHub Releases…",
  checkPluginUpdateDesc: (v, ver) => `Installed: v${ver} (${v === "full" ? "Full" : "Lite"} edition — matches same edition only)`,
  pluginUpToDate: (v, ver) => `Already on the latest ${v === "full" ? "Full" : "Lite"} edition (v${ver}).`,
  pluginUpdateFoundTitle: (ver, v) => `Update available: v${ver} (${v === "full" ? "Full" : "Lite"})`,
  downloadPluginUpdateBtn: (ver, sizeMb) => `Download v${ver} ZIP to Downloads (${sizeMb})`,
  downloadingPluginUpdateBtn: "Downloading & verifying SHA-256…",
  pluginDownloadedNote: (p, reused, cleanedOld) =>
    `${reused ? "Reused verified ZIP" : "Saved verified ZIP"}: ${p}${cleanedOld ? ` (auto-removed ${cleanedOld} older ZIP(s))` : ""}. Install via Decky → Developer → Install Plugin from ZIP (your game setups stay intact).`,
  releaseNotesMore: (n) => `Show ${n} more change(s) ▾`,
  releaseNotesLess: "Show less ▴",
  rescanLabel: "Rescan library",
  rescanningLabel: "Scanning…",
  uninstallAllLabel: "Uninstall from all games",
  uninstallingAllLabel: (prog) => `Uninstalling… ${prog}`,
  uninstallAllDesc: "Restore every installed game to its original state.",
  uninstallAllIncompleteToast: "Some games could not be fully restored. Check their cards and Steam launch options.",
  uninstallAllDoneToast: (n) => `Uninstalled and restored ${n} game(s).`,
  aboutLabel: "About",
  aboutVersionDesc: (ver, v) => `v${ver} · ${v === "full" ? "Full edition" : "Lite edition"}`,
  checkSetupTitle: "Check setup",
  checkLoadError: "Could not read diagnostic info for this game.",
  checkFailedLabel: "Check failed",
  currentGameLabel: "Game",
  allChecksOk: "All checks passed.",
  checksNeedAttention: (n) => `${n} item(s) below need attention.`,
  fixing: "Fixing…",
  fixSetupBtn: "Fix setup",
  saveReportBtn: "Save diagnostic report to Downloads",
  recheckBtn: "Recheck",
  savedToPrefix: "Saved to: ",
  diagDetailsHeader: "Diagnostic details",
  nativeLogTitle: "Native FSR 4 log",
  nativeLogDesc: "Key lines from FSR4UP_LOG and the game log.",
  optiLogTitle: "OptiScaler log",
  optiLogDesc: "Key FSR 4 lines from the last session.",
  chkNotInstalledTitle: "Not installed",
  chkNotInstalledDesc: "Install FSR 4.1 Lite for this game first.",
  chkNativeFilesOk: "Native FSR 4.1.2 library intact",
  chkNativeFilesOkDesc: (p) => `Library in place: ${p}.`,
  chkNativeFilesBad: "Native FSR 4.1.2 library missing",
  chkNativeFilesBadDesc: "amd_fidelityfx_upscaler_vk.so was not found. Click Fix setup above.",
  chkNativeEnvOk: (v) => `Launch option set (${v})`,
  chkNativeEnvOkDesc: "The game loads the native FSR 4.1.2 library automatically at launch.",
  chkNativeEnvBad: (v) => `Missing ${v} launch option`,
  chkNativeEnvBadDesc: "Environment variable or %command% is missing. Click Fix setup above.",
  chkNativeLogOk: "Live log tracking set (FSR4UP_LOG)",
  chkNativeLogOkDesc: "Verifies real-time FSR 4.1.2 status and resolution during play.",
  chkNativeLogWarn: "FSR4UP_LOG not set",
  chkNativeLogWarnDesc: "FSR 4 still works, but live green-dot verification needs FSR4UP_LOG. Click Fix setup to restore it.",
  chkNativeModeTitle: "Mode: Native Linux Vulkan",
  chkNativeModeDesc: "Runs AMD FSR 4.1.2 directly via fsr4up-vk (Steam Deck & RDNA 2/3/4) without Proton or OptiScaler.",
  chkNativeLiteTitle: "Native FSR 4.1.2 verified",
  chkNativeLiteDesc: "The last session log confirmed FSR 4.1.2 ran.",
  chkNativeFsr4Title: "Native FSR 4.1.2 loaded",
  chkNativeFsr4Desc: "fsr4up-vk loaded.",
  chkNativeWaitTitle: "FSR 4 not activated yet",
  chkNativeWaitDesc: "Enable FSR 4 in the game's settings and play briefly.",
  chkNativeUnsupTitle: "Vulkan GPU/driver does not support FSR 4.1.2",
  chkNativeNoneTitle: "Native FSR 4.1.2 did not load",
  chkNativeNoneDesc: "Inspect the logs below or click Fix setup above.",
  chkUnplayedTitle: "Not played yet",
  chkNativeUnplayedDesc: "Enable FSR 4 in-game and play briefly, then check again.",
  chkOptiFilesOk: "OptiScaler files intact",
  chkOptiFilesOkDesc: (exe, proxy) => `Next to ${exe}, proxy ${proxy}.`,
  chkOptiFilesBad: "Plugin files missing",
  chkOptiFilesBadDesc: "A game update or file verification may have removed them. Click Fix setup above.",
  chkOptiBuildMatch: "Matches your local OptiScaler cache.",
  chkOptiBuildDiff: (cur) => `Local cache is ${cur}. Use Update components & compat list under More to sync.`,
  chkLaunchOk: "Launch options configured",
  chkLaunchOkDesc: "Proton will load OptiScaler automatically.",
  chkLaunchBad: "Launch options missing",
  chkLaunchBadDesc: "Proton ignores OptiScaler without WINEDLLOVERRIDES. Click Fix setup above.",
  chkThirdPartyLayerTitle: "Third-party framegen/layer launch option detected",
  chkThirdPartyLayerDesc: "mako-run / lsfg in launch options can conflict with OptiScaler and crash at launch (especially Rockstar games). Try removing it if crashing.",
  chkRdr2VulkanTitle: "Red Dead Redemption 2 is set to Vulkan",
  chkRdr2VulkanDesc: "system.xml uses Vulkan, which crashes with OptiScaler. Switch Graphics API to DirectX 12 first, then enable FSR 2.",
  chkCompatDx12ReqTitle: "Missing required -dx12 launch option on SteamOS",
  chkCompatDx12ReqDesc: "The compatibility list notes this game requires -dx12 on Linux/SteamOS to avoid intro-screen crashes. Append -dx12 after %command% in Steam Properties → Launch Options.",
  chkCompatDx12RecTitle: (arg) => `Recommended launch option: ${arg}`,
  chkCompatDx12RecDesc: (arg) => `${arg} not found in launch options. DX11 interop can stutter or shimmer on SteamOS RADV; consider appending ${arg} after %command%.`,
  chkCompatDx12OkTitle: (arg) => `DX12 launch option configured (${arg})`,
  chkCompatDx12OkDesc: "The game will run native DirectX 12 for best FSR 4.1 Lite performance.",
  chkProtonNever: "Proton: not launched yet",
  chkProtonNeverDesc: "Launch the game once so Steam initializes its Proton prefix.",
  chkProtonSupported: "Supported.",
  chkProtonOldDesc: "Older than Proton 10. If FSR 4.1 Lite doesn't activate, switch to Proton Experimental in Properties → Compatibility.",
  chkGameUpscalers: (list) => `Game upscalers: ${list}`,
  chkGameUpscalersDesc: "Pick any of these in graphics settings; OptiScaler replaces it with FSR 4.1 Lite.",
  chkOptiLiteTitle: "FSR 4.1 Lite verified",
  chkOptiLiteDesc: "OptiScaler's log confirmed the Lite model ran last session.",
  chkOptiFsr4Title: "FSR 4 ran, Lite not confirmed",
  chkOptiFsr4Desc: "Click Fix setup above and retry, or save a report.",
  chkOptiFsr3Title: "Game ran on FSR 3",
  chkOptiWaitTitle: "Upscaler did not start",
  chkOptiUnsupTitle: "FSR 4 not supported here",
  chkOptiNoneTitle: "OptiScaler did not load",
  chkOptiNoneDesc: "Play once more—the plugin will check or try another proxy DLL name.",
  chkOptiUnplayedDesc: "Enable upscaling in-game and play briefly, then check again.",
  aboutTitle: "About",
  aboutEyebrow: (v) => (v === "full" ? "SteamOS Full Edition" : "SteamOS Lite Edition"),
  aboutSummary: "Unofficial open-source SteamOS / Steam Deck fork by x7c46 bringing AMD FSR 4.1.2 via OptiScaler (Proton) and fsr4up-vk (native Linux Vulkan recompilation games).",
  creditsHeader: "Components & Open-Source Credits",
  creditOptiScaler: (opti) => `${opti} by cdozdil & contributors (GPL-3.0), downloaded unmodified from GitHub.`,
  creditFsr4upTitle: "fsr4up-vk (Native Linux)",
  creditFsr4upDesc: "Built from auz466/fsr4up-vk (MIT, Copyright Austin) & AMD FidelityFX SDK 2.4.0 (MIT) for Steam Deck and RDNA 2/3/4.",
  creditFsr4ModelTitle: "FSR 4 Model DLLs",
  creditFsr4ModelDesc: "Unmodified AMD-signed FSR 4.1.2 DLLs from public GitLab mirror (db1261/fsr4-files, thanks TheRazerMD), SHA-256 verified.",
  creditRefTitle: "REFramework",
  creditRefDesc: "By praydog (MIT). Bundled offline nightly-01481, provisioned on demand for RE Engine games.",
  creditOpTitle: "OptiPatcher",
  creditOpDesc: (tag) => `By the OptiScaler team (MIT). Current: ${tag}; exposes DLSS on AMD GPUs where required.`,
  creditCompatTitle: "OptiScaler Compatibility List",
  creditCompatDesc: (count, date, rules) =>
    `Sourced from OptiScaler Wiki (${count || 0} games${date ? `, ${date}` : ""}${rules ? `, ${rules} with SteamOS / FSR 4 auto-rules & tips` : ""}); manually updatable under More.`,
  creditUpstreamTitle: "Upstream Projects",
  creditUpstreamDesc: "Forked from Steam Machine Life (drew1522/fsr4-lite-steamos) & Rayekkk (FSR4Injector), BSD-3-Clause.",
  creditLicenseTitle: "License & Disclaimer",
  creditLicenseDesc: "BSD-3-Clause (x7c46/FSR4Lite-On-SteamOS). 7-Zip by Igor Pavlov (LGPL). Not affiliated with AMD, Valve, OptiScaler, or Steam Machine Life.",
  toastActiveTitle: (name, m) => `${PLUGIN_DISPLAY_NAME} active in ${name}${m ? ` (after ${m}m)` : ""}`,
  toastActiveFallback: (name) => `${name} is running FSR 4.1.2 Lite.`,
  toastNotActiveTitle: (name) => `${PLUGIN_DISPLAY_NAME} not active in ${name}`,
  toastTurnedOffTitle: `${PLUGIN_DISPLAY_NAME} auto-disabled`,
  toastTurnedOffFallback: "The game exited right after launch; FSR 4.1 Lite was disabled automatically.",
  toastRetryTitle: `${PLUGIN_DISPLAY_NAME}: try once more`,
  toastRetryFallback: "Please launch the game once more.",
  toastSessionInactiveTitle: `${PLUGIN_DISPLAY_NAME} did not activate`,
  toastSessionInactiveFallback: "Open Check setup to see why.",
  currentGameFallback: "Current game",
};

export function stringsFor(lang: LangCode): Strings {
  return lang === "en" ? EN : ZH;
}
