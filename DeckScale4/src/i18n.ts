// SPDX-License-Identifier: BSD-3-Clause
// Copyright (c) 2026 x7c46

import type { LangCode, LangSetting, PluginVariant } from "./types";

export const PLUGIN_DISPLAY_NAME = "DeckScale 4";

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
  steamSaveOptsPending: (kind?: "set_failed" | "timeout" | "mismatch") => string;
  pendingCleanupTitle: string;
  pendingCleanupDesc: (n: number, names: string, hasSync?: boolean, hasUninstall?: boolean) => string;
  retryPendingCleanupBtn: string;
  pendingCleanupDoneToast: (n: number) => string;
  pendingCleanupIncompleteToast: string;
  back: string;
  homeBack: string;
  retry: string;
  cancel: string;
  starting: string;
  ready: string;
  needsSetup: string;
  activeCountSuffix: (n: number) => string;
  compatStripCount: (n: number) => string;
  editionBadge: (v: PluginVariant) => string;
  editionShort: (v: PluginVariant) => string;
  // Tabs
  tabOverview: string;
  tabLibrary: string;
  tabSettings: string;
  // Telemetry boxes
  metricChannel: string;
  metricUpscale: string;
  metricCapability: string;
  metricProxy: string;
  channelProtonTop: string;
  channelProtonBottom: string;
  channelNativeTop: string;
  channelNativeBottom: string;
  channelUnityTop: string;
  channelUnityBottom: string;
  channelLumaTop: string;
  channelLumaBottom: string;
  unityUpscaleYes: string;
  unityUpscaleDlaa: string;
  unityUpscaleUnknown: string;
  nativeEnvLabel: string;
  nativeDropInLabel: string;
  // Channel badges
  badgeProton: string;
  badgeNative: string;
  badgeUnity: string;
  badgeLuma: string;
  badgeMod: string;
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
  pillUnityEligible: string;
  pillLumaReady: string;
  chipFsr4NonLite: string;
  chipPickUpscaler: string;
  chipNeedFix: string;
  chipPendingUninstall: string;
  chipUnplayed: string;
  // Legacy / initial setup cards
  beforeStart: string;
  cleanLegacyTitle: string;
  cleanLegacyDesc: (n: number) => string;
  cleaning: string;
  cleanNow: string;
  legacyKeptToast: (files: string) => string;
  legacyConflictToast: (files: string) => string;
  nativeResidualTitle: string;
  nativeResidualDesc: (n: number, names: string) => string;
  cleanNativeResidualBtn: string;
  nativeResidualCleanedToast: (n: number) => string;
  nativeResidualIncompleteToast: string;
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
  defaultUnityInstallTip: string;
  noStandaloneDll: string;
  metaMethod: string;
  metaProxy: string;
  working: string;
  uninstallBtn: string;
  uninstallNativeBtn: string;
  installBtn: string;
  installWithUnityBtn: string;
  removeOldOptiBtn: string;
  restartingBtn: string;
  restartNowBtn: string;
  addLaunchArgBtn: (arg: string, required: boolean) => string;
  addLaunchArgRestartHint: string;
  updatingLaunchArgBtn: string;
  launchArgAddedToast: (arg: string) => string;
  launchArgRemovedToast: (arg: string) => string;
  quickLaunchArgsHint: string;
  checkSetupLink: string;
  liveMonitorHint: string;
  restartConfirmTitle: (name: string) => string;
  restartConfirmDesc: string;
  restartConfirmOk: string;
  restartFailedToast: (name: string) => string;
  removedOldToast: (name: string) => string;
  // Pick upscaler helper
  orWord: string;
  listSep: string;
  notBuiltInFsr: (list: string) => string;
  // Quick tuning & Unity Bridge
  quickTuningHeader: string;
  customSharpness: string;
  sharpnessOffDesc: string;
  sharpnessOnDesc: string;
  sharpnessLevel: string;
  nonLinearLabel: (mode: string) => string;
  nonLinearOffDesc: string;
  nonLinearOnDesc: (key: string) => string;
  ueDx11FixLabel: string;
  ueDx11FixOffDesc: string;
  ueDx11FixOnDesc: string;
  overlayMenuLabel: string;
  overlayMenuOnDesc: string;
  overlayMenuOffDesc: string;
  unitySectionHeader: string;
  unityBridgeLabel: string;
  unityBridgeDesc: string;
  unityForceTaaLabel: string;
  unityForceTaaDesc: string;
  // How to use
  howToUse: string;
  step1: string;
  step2: string;
  step3: string;
  // Library tab
  yourGames: string;
  installedCount: (installed: number, active: number) => string;
  scanningLibrary: string;
  noCompatibleGames: string;
  totalCompatibleGames: (n: number) => string;
  noneSetUpYet: string;
  nonSteamTag: string;
  rowAutoTurnedOff: string;
  installedSection: (n: number) => string;
  availableSection: (n: number) => string;
  moreGamesToggle: (open: boolean, n: number) => string;
  moreGamesDesc: string;
  // Settings tab
  settingsHeader: string;
  languageLabel: string;
  languageOptions: Array<[LangSetting, string]>;
  sessionToastLabel: string;
  overlayLabel: string;
  overlaySizeLabel: string;
  overlaySizes: Array<[string, string]>;
  overlayPosLabel: string;
  overlayCorners: Array<[string, string]>;
  watermarkLabel: string;
  // Experimental features hub
  experimentalHeader: string;
  experimentalToggleLabel: string;
  experimentalToggleDesc: string;
  experimentalSummaryNote: string;
  // Maintenance & manual updates
  moreHeader: string;
  updateComponentsLabel: string;
  updatingComponentsLabel: string;
  updateComponentsDesc: (
    opti: string,
    op: string,
    ub?: string,
    compatTotal?: number,
    compatDate?: string,
  ) => string;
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
  targetExeLabel: string;
  targetExeDesc: (rel: string) => string;
  targetExeSwitchedNote: (rel: string) => string;
  launchOptsTitle: string;
  launchOptsDesc: string;
  launchOptsEmpty: string;
  nativeLogTitle: string;
  nativeLogDesc: string;
  optiLogTitle: string;
  optiLogDesc: string;
  // Check items
  chkNotInstalledTitle: string;
  chkNotInstalledDesc: string;
  chkPendingUninstallTitle: string;
  chkPendingUninstallDesc: string;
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
  chkConflictTitle: (hits: string) => string;
  chkConflictDesc: (hits: string) => string;
  chkLumaOkTitle: string;
  chkLumaOkDesc: string;
  chkUnityOkTitle: (tag: string) => string;
  chkUnityOkDesc: (forceTaa: boolean) => string;
  chkRdr2VulkanTitle: string;
  chkRdr2VulkanDesc: string;
  chkCompatDx12ReqTitle: string;
  chkCompatDx12ReqDesc: string;
  chkCompatDx12RecTitle: (arg: string) => string;
  chkCompatDx12RecDesc: (arg: string) => string;
  chkCompatDx12OkTitle: (arg: string) => string;
  chkCompatDx12OkDesc: string;
  chkCompatDx11RecTitle: string;
  chkCompatDx11RecDesc: string;
  chkCompatDx11OkTitle: string;
  chkCompatDx11OkDesc: string;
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
  creditUbTitle: string;
  creditUbDesc: (tag: string) => string;
  creditCompatTitle: string;
  creditCompatDesc: (count?: number, bridges?: number, date?: string, rules?: number) => string;
  creditLicenseTitle: string;
  creditLicenseDesc: string;
  creditEditionSwitchTitle: string;
  creditEditionSwitchDesc: string;
  // Compact SteamOS notifications
  toastActiveTitle: (minutes: number) => string;
  toastActiveFallback: (name: string) => string;
  toastNotActiveTitle: (name: string) => string;
  toastTurnedOffTitle: string;
  toastTurnedOffFallback: string;
  toastRetryTitle: string;
  toastRetryFallback: string;
  toastLaunchSaveFailedTitle: string;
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
  steamSaveOptsPending: (kind) =>
    kind === "timeout"
      ? "等待 Steam 回读启动选项超时，已保留待清理记录，请稍后重试。"
      : kind === "mismatch"
        ? "Steam 启动选项回读与预期不一致，已保留待清理记录，请重试。"
        : "调用 Steam 保存启动选项失败，已保留待清理记录，请重试。",
  pendingCleanupTitle: "有未完成的启动项同步 / 清理",
  pendingCleanupDesc: (n, names, hasSync, hasUninstall) =>
    hasSync && !hasUninstall
      ? `${n} 款游戏（${names}）的 Steam 启动选项尚未保存成功，已保留待同步记录。点击下方按钮重试同步。`
      : hasSync && hasUninstall
        ? `${n} 款游戏（${names}）存在未完成的卸载清理或启动项同步。点击下方按钮一次性重试完成。`
        : `${n} 款游戏（${names}）的文件已还原，但 Steam 启动选项尚未保存成功。点击下方按钮重试完成清理。`,
  retryPendingCleanupBtn: "重试完成启动项清理",
  pendingCleanupDoneToast: (n) => `已完成 ${n} 款游戏的待清理启动项恢复。`,
  pendingCleanupIncompleteToast: "仍有游戏启动选项未能保存成功，已保留待清理记录以便稍后重试。",
  back: "返回",
  homeBack: "返回",
  retry: "重试",
  cancel: "取消",
  starting: "正在启动…",
  ready: "已就绪",
  needsSetup: "需要初始化",
  activeCountSuffix: (n) => `· ${n} 款生效`,
  compatStripCount: (n) => `兼容库 ${n} 款`,
  editionBadge: (v) => (v === "full" ? "完整版" : "轻量版"),
  editionShort: (v) => (v === "full" ? "Full" : "Lite"),
  tabOverview: "概览",
  tabLibrary: "游戏库",
  tabSettings: "设置",
  metricChannel: "运行通道",
  metricUpscale: "当前超分",
  metricCapability: "支持能力",
  metricProxy: "代理 / 配置",
  channelProtonTop: "Proton",
  channelProtonBottom: "OptiScaler",
  channelNativeTop: "Linux 原生",
  channelNativeBottom: "fsr4up-vk",
  channelUnityTop: "Unity Bridge",
  channelUnityBottom: "OptiScaler v10",
  channelLumaTop: "Luma UE",
  channelLumaBottom: "ReShade64 串联",
  unityUpscaleYes: "支持降分超分",
  unityUpscaleDlaa: "原生抗锯齿 1.0x",
  unityUpscaleUnknown: "按需实验桥接",
  nativeEnvLabel: "环境变量",
  nativeDropInLabel: "同目录部署",
  badgeProton: "Proton",
  badgeNative: "Linux 原生",
  badgeUnity: "Unity 桥接",
  badgeLuma: "Luma UE",
  badgeMod: "需 Mod",
  pillActive: "生效中",
  pillPaused: "已关闭超分",
  pillRestart: "请重启游戏",
  pillStarting: "检测中",
  pillInactive: "未生效",
  pillOff: "未开启",
  pillBlocked: "已拦截",
  pillUnsupported: "不支持",
  pillLiteEdition: "轻量版限制",
  pillLinuxNative: "Linux 原生版",
  pillScanning: "扫描中",
  pillNotFound: "未找到",
  pillUnityEligible: "Unity 可桥接",
  pillLumaReady: "Luma 共存",
  chipFsr4NonLite: "FSR 4",
  chipPickUpscaler: "请选择超分",
  chipNeedFix: "需要修复",
  chipPendingUninstall: "待清理",
  chipUnplayed: "尚未游玩",
  beforeStart: "开始之前",
  cleanLegacyTitle: "清理 1.x 旧版残留",
  cleanLegacyDesc: (n) => `检测到 ${n} 款游戏残留 1.x 旧版文件，点击下方按钮将自动清理并恢复原始启动选项。`,
  cleaning: "正在清理…",
  cleanNow: "立即清理",
  legacyKeptToast: (files) => `已安全保留存在冲突的旧版文件/备份，请手动确认：${files}`,
  legacyConflictToast: (files) => `旧版恢复存在文件冲突，已保留两份文件与恢复记录，请手动保留其一后重试：${files}`,
  nativeResidualTitle: "检测到完整版（Full）残留的原生 Vulkan 配置",
  nativeResidualDesc: (n, names) =>
    `当前为轻量版（Lite），但仍有 ${n} 款原生 Linux 游戏（${names}）保留着 fsr4up-vk 组件或环境变量。建议点击下方按钮一键清理残留，或重新安装 Full 完整版继续管理。`,
  cleanNativeResidualBtn: "清理原生组件残留",
  nativeResidualCleanedToast: (n) => `已清理 ${n} 款原生 Linux Vulkan 游戏的残留组件与启动项。`,
  nativeResidualIncompleteToast: "部分原生残留未能完全清理，请检查对应游戏启动选项或切回 Full 版卸载。",
  firstSetup: "首次设置",
  downloadingTitle: (done, total) => `正在下载… ${done} / ${total}`,
  downloadTitle: "下载 OptiScaler 与 FSR 4",
  downloadDesc: (total) => `首次使用需下载约 ${total}（OptiScaler 官方版与 AMD FSR 4.1.2 模型），点击即同意 AMD FSR 许可协议。`,
  cancelDownload: "取消下载",
  acceptAndDownload: "同意并下载",
  lastDownloadFailed: (err) => `上次下载失败：${err}`,
  nowPlaying: "正在运行",
  noGameRunning: "当前未运行游戏",
  noGameRunningNote: "请先启动一款游戏，再打开本面板即可一键安装 FSR 4.1 Lite。",
  scanningGameNote: "正在游戏库中查找此游戏…",
  notFoundGameNote: "扫描中未找到此游戏目录。若刚安装或更新过游戏，请前往「设置」重新扫描游戏库。",
  antiCheatBlockedMeta: (ac) => `已拦截：${ac}`,
  antiCheatBlockedNote: (ac) => `检测到 ${ac} 反作弊。注入 OptiScaler 可能导致封号，已自动阻止安装。`,
  unsupportedNativeMeta: "暂不支持原生 FSR 4",
  incompatibleMeta: "已拦截：与 OptiScaler 不兼容",
  liteEditionNativeNote: "当前为轻量版（Lite，仅 Proton），未内置 Linux 原生 Vulkan 库。如需适配原生重编译游戏，请前往 GitHub Releases 安装完整版（Full）ZIP，或手动将 amd_fidelityfx_upscaler_vk.so 放入 assets/ 目录。",
  manualOptiNote: "检测到此游戏目录已手动安装过其他 OptiScaler，请先点击下方按钮将其安全移出（仅备份，绝不删除）。",
  defaultNativeInstallTip: "安装后请重启游戏，并在画面设置中选择 FSR 4。",
  defaultProtonInstallTip: (pick) =>
    `安装后请重启游戏，并在画面设置中选择 ${pick}。联机/多人游戏存在反作弊封号风险，建议仅用于单机或离线模式。`,
  defaultUnityInstallTip:
    "已检测到 64 位 Unity 游戏，安装并重启后请启用 TAA（若无 TAA 选项可开启下方 ForceTaa）。联机/多人游戏存在反作弊封号风险，建议仅用于单机或离线模式。",
  noStandaloneDll: "未检测到独立超分 DLL",
  metaMethod: "方式",
  metaProxy: "代理",
  working: "处理中…",
  uninstallBtn: "卸载 FSR 4.1 Lite",
  uninstallNativeBtn: "卸载原生 FSR 4",
  installBtn: "安装 FSR 4.1 Lite",
  installWithUnityBtn: "安装 FSR 4.1 Lite + Unity 桥接",
  removeOldOptiBtn: "移出旧版 OptiScaler",
  restartingBtn: "正在重启…",
  restartNowBtn: "立即重启游戏",
  addLaunchArgBtn: (arg, req) => `一键添加 ${arg} 启动项${req ? "（必需）" : ""}`,
  addLaunchArgRestartHint: "提示：写入或修改启动项后，请重启游戏使其生效。",
  updatingLaunchArgBtn: "正在写入启动项…",
  launchArgAddedToast: (arg) => `已添加 ${arg} 启动项（已完整保留 Mako / CheatDeck / LSFG 等原有参数），请重启游戏生效。`,
  launchArgRemovedToast: (arg) => `已移除 ${arg} 启动项，请重启游戏生效。`,
  quickLaunchArgsHint: "一键切换后端参数（仅追加在 %command% 后，不影响 Mako / CheatDeck / LSFG；修改后请重启游戏）：",
  checkSetupLink: "检查配置与日志 ›",
  liveMonitorHint: "实时监测中",
  restartConfirmTitle: (name) => `确定重启《${name}》？`,
  restartConfirmDesc: "请先确认已保存游戏进度，重启将关闭当前游戏进程。",
  restartConfirmOk: "立即重启",
  restartFailedToast: (name) => `无法自动重启《${name}》，请手动退出后重新启动。`,
  removedOldToast: (name) => `已将《${name}》中的旧版 OptiScaler 移出备份，现在可以安装 FSR 4.1 Lite。`,
  orWord: " 或 ",
  listSep: "、",
  notBuiltInFsr: (list) => `${list}（勿选游戏内置的旧版 FSR）`,
  quickTuningHeader: "画面微调（仅当前游戏）",
  customSharpness: "自定义锐化 (RCAS)",
  sharpnessOffDesc: "当前跟随游戏默认锐化",
  sharpnessOnDesc: "0% 关闭锐化，重启游戏生效",
  sharpnessLevel: "锐化强度",
  nonLinearLabel: (mode) => `FSR 4 抗闪烁 (Non-Linear ${mode})`,
  nonLinearOffDesc: "过场闪屏时开启，重启生效",
  nonLinearOnDesc: (key) => `已启用 ${key}=true（重启生效），若鬼影加重请关闭`,
  ueDx11FixLabel: "UE DX11 防闪烁 (Engine.ini)",
  ueDx11FixOffDesc: "自动留存安全备份并仅写入 DilateMotionVectors=0，关闭或卸载时精准还原该项（不覆盖你的其他修改），重启生效",
  ueDx11FixOnDesc: "已写入 r.NGX.DLSS.DilateMotionVectors=0（重启生效，关闭或卸载仅还原此项，保留后续自定参数）",
  overlayMenuLabel: "OptiScaler 调试菜单 (Insert)",
  overlayMenuOnDesc: "允许游戏中按 Insert 呼出菜单；如遇覆层闪退请关闭（重启生效）",
  overlayMenuOffDesc: "已禁用游戏内菜单，可避免覆层冲突闪退（重启生效）",
  unitySectionHeader: "Unity 桥接选项（实验性）",
  unityBridgeLabel: "启用 UnityUpscalerBridge",
  unityBridgeDesc: "按需下载 320 KB · 接管 Unity TAA 管线",
  unityForceTaaLabel: "强制开启 TAA (ForceTaa)",
  unityForceTaaDesc: "游戏设置无 TAA 选项时勾选",
  howToUse: "使用步骤",
  step1: "1. 启动游戏并进入主菜单。",
  step2: "2. 打开「概览」页点击安装 FSR 4.1 Lite。",
  step3: "3. 重启游戏，在画面设置中选择 FSR、DLSS 或 XeSS。",
  yourGames: "游戏库",
  installedCount: (inst, act) => `${inst} 款已配置${act ? ` · ${act} 款生效` : ""}`,
  scanningLibrary: "正在扫描游戏库…",
  noCompatibleGames: "暂未检测到带超分或社区桥接支持的游戏。",
  totalCompatibleGames: (n) => `共检测到 ${n} 款游戏`,
  noneSetUpYet: "尚未配置任何游戏，启动游戏后在「概览」页一键安装。",
  nonSteamTag: "非 Steam",
  rowAutoTurnedOff: "已自动关闭：启动后立即退出",
  installedSection: (n) => `已配置（${n}）`,
  availableSection: (n) => `可适配游戏（${n}）`,
  moreGamesToggle: (open, n) => `${open ? "收起" : "展开"}其余 ${n} 款游戏`,
  moreGamesDesc: "启动任意游戏即可在「概览」页一键安装。",
  settingsHeader: "显示与提醒",
  languageLabel: "界面语言",
  languageOptions: [["auto", "跟随系统"], ["zh", "简体中文"], ["en", "English"]],
  sessionToastLabel: "生效时弹出通知",
  overlayLabel: "性能浮层 (FPS & 分辨率)",
  overlaySizeLabel: "浮层大小",
  overlaySizes: [["small", "小"], ["medium", "中"], ["large", "大"], ["max", "最大"]],
  overlayPosLabel: "浮层位置",
  overlayCorners: [["topleft", "左上角"], ["topright", "右上角"], ["bottomleft", "左下角"], ["bottomright", "右下角"]],
  watermarkLabel: "显示 AMD 水印",
  experimentalHeader: "实验性功能（小样本 / 持续验证中）",
  experimentalToggleLabel: "启用实验性功能区",
  experimentalToggleDesc: "集中开关 UnityUpscalerBridge、第三方 Mod 扩展列表及实验性原生重编译适配（如 totk-pc-recomp）。",
  experimentalSummaryNote: "已解锁：Unity 2019.4+ TAA 桥接、Wiki 桥接/Mod 扩展库及实验性原生 Vulkan 配置（已安装游戏关闭本开关后仍可正常卸载管理）。",
  moreHeader: "组件与维护（仅手动点击联网）",
  updateComponentsLabel: "手动更新组件与兼容库",
  updatingComponentsLabel: "正在更新组件、兼容库并清理旧缓存…",
  updateComponentsDesc: (opti, op, ub, compatTotal, compatDate) =>
    `${opti} · ${op}${ub ? ` · Unity ${ub}` : ""}${compatTotal ? ` · 兼容库 ${compatTotal} 款${compatDate ? ` (${compatDate})` : ""}` : ""}`,
  checkPluginUpdateLabel: "手动检查插件更新",
  checkingPluginUpdateLabel: "正在查询 GitHub Releases…",
  checkPluginUpdateDesc: (v, ver) => `当前 v${ver} · ${v === "full" ? "完整版 (Full)" : "轻量版 (Lite)"}（仅匹配同版本）`,
  pluginUpToDate: (v, ver) => `当前已是最新${v === "full" ? "完整版 (Full)" : "轻量版 (Lite)"}（v${ver}）。`,
  pluginUpdateFoundTitle: (ver, v) => `发现新版本 v${ver}（${v === "full" ? "完整版 Full" : "轻量版 Lite"}）`,
  downloadPluginUpdateBtn: (ver, sizeMb) => `下载 v${ver} 到 Downloads（${sizeMb}）`,
  downloadingPluginUpdateBtn: "正在下载并校验 SHA-256…",
  pluginDownloadedNote: (p, reused, cleanedOld) =>
    `${reused ? "已复用本地已校验安装包" : "已下载并校验通过"}：${p}${cleanedOld ? `（已自动清理 ${cleanedOld} 个旧版安装包）` : ""}。请在 Decky → 开发者 → 从 ZIP 安装插件覆盖安装。`,
  releaseNotesMore: (n) => `展开其余 ${n} 条变更 ▾`,
  releaseNotesLess: "收起变更列表 ▴",
  rescanLabel: "重新扫描游戏库",
  rescanningLabel: "正在扫描…",
  uninstallAllLabel: "全部游戏卸载还原",
  uninstallingAllLabel: (prog) => `正在卸载… ${prog}`,
  uninstallAllDesc: "彻底卸载插件前请先点击此处还原全部游戏（覆盖更新插件无需卸载）。",
  uninstallAllIncompleteToast: "部分游戏未能完全恢复，请检查对应卡片和 Steam 启动选项。",
  uninstallAllDoneToast: (n) => `已卸载并恢复 ${n} 款游戏。`,
  aboutLabel: "关于",
  aboutVersionDesc: (ver, v) => `v${ver} · ${v === "full" ? "完整版 (Full)" : "轻量版 (Lite)"}`,
  checkSetupTitle: "检查配置",
  checkLoadError: "无法读取该游戏的配置信息。",
  checkFailedLabel: "检查失败",
  currentGameLabel: "当前游戏",
  allChecksOk: "全部正常",
  checksNeedAttention: (n) => `${n} 项提醒`,
  fixing: "修复中…",
  fixSetupBtn: "修复配置",
  saveReportBtn: "导出报告",
  recheckBtn: "重新检查",
  savedToPrefix: "已保存至：",
  diagDetailsHeader: "诊断明细",
  targetExeLabel: "目标主程序 (.exe)",
  targetExeDesc: (rel) => `当前目标：${rel}。若自动识别到了启动器，可在此手动切换并自动迁移。`,
  targetExeSwitchedNote: (rel) => `已切换目标主程序为 ${rel}，请重启游戏使其生效。`,
  launchOptsTitle: "当前启动选项预览",
  launchOptsDesc: "点击展开查看完整 Steam 启动参数。",
  launchOptsEmpty: "（无自定义启动选项）",
  nativeLogTitle: "原生 FSR 4 日志",
  nativeLogDesc: "FSR4UP_LOG 与游戏日志关键记录（已自动折叠路径）。",
  optiLogTitle: "OptiScaler 关键日志",
  optiLogDesc: "上次游玩关键日志（游戏根目录已折叠为 <GameDir>）。",
  chkNotInstalledTitle: "尚未安装",
  chkNotInstalledDesc: "请先在「概览」页为此游戏安装 FSR 4.1 Lite。",
  chkPendingUninstallTitle: "正在等待完成卸载清理",
  chkPendingUninstallDesc: "该游戏文件已还原，仅剩 Steam 启动选项待同步。请先返回「概览」页点击重试完成清理。",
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
  chkNativeLogWarnDesc: "不影响 FSR 4 运行，但缺少此项无法实时核验绿灯；点击「修复配置」可补回。",
  chkNativeModeTitle: "运行模式：Linux 原生 Vulkan",
  chkNativeModeDesc: "通过 fsr4up-vk 直接调用 AMD FSR 4.1.2，无需 Proton 或 OptiScaler。",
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
  chkOptiFilesOkDesc: (exe, proxy) => `位于 ${exe} 同目录，代理 ${proxy}。`,
  chkOptiFilesBad: "缺少插件文件",
  chkOptiFilesBadDesc: "游戏更新或文件校验可能移除了文件，请点击上方「修复配置」。",
  chkOptiBuildMatch: "当前与本地缓存的 OptiScaler 版本一致。",
  chkOptiBuildDiff: (cur) => `本地缓存版本为 ${cur}（可在「设置」点击「手动更新组件与兼容库」同步）。`,
  chkLaunchOk: "启动选项已配置",
  chkLaunchOkDesc: "Proton 会自动加载 OptiScaler。",
  chkLaunchBad: "缺少启动选项",
  chkLaunchBadDesc: "没有启动选项时 Proton 会忽略 OptiScaler，请点击上方「修复配置」。",
  chkConflictTitle: (hits) => `检测到启动项包含 ${hits}`,
  chkConflictDesc: (hits) => `外部渲染/补帧层（${hits}）与 OptiScaler 同时启用容易引发启动闪退（尤其是 R 星游戏）。如遇闪退请先在游戏属性中暂时移除测试。`,
  chkLumaOkTitle: "已配置 Luma Mod 串联",
  chkLumaOkDesc: "已通过 ReShade64.dll 串联并锁定 OptiScaler v10 安全参数（LoadReShade=true、CreateD3D12DeviceForLuma=false）。",
  chkUnityOkTitle: (tag) => `已启用 UnityUpscalerBridge（${tag}）`,
  chkUnityOkDesc: (ft) => (ft ? "ForceTaa 已开启（强行接管无 TAA 选项的 Unity 游戏）。" : "ForceTaa 关闭（使用游戏自带 TAA 管线）。"),
  chkRdr2VulkanTitle: "《荒野大镖客 2》为 Vulkan 模式",
  chkRdr2VulkanDesc: "检测到 system.xml 仍设为 Vulkan（加载插件会闪退）。请先关闭插件将图形 API 改为 DirectX 12，再开启插件并选择 FSR 2。",
  chkCompatDx12ReqTitle: "缺少 SteamOS 必需的 -dx12 启动参数",
  chkCompatDx12ReqDesc: "社区兼容库注明此游戏在 Linux / SteamOS 下必须加 -dx12 启动参数，否则开场画面易闪退。请在 Steam 游戏属性 → 启动选项末尾追加 -dx12。",
  chkCompatDx12RecTitle: (arg) => `建议添加 ${arg} 启动参数`,
  chkCompatDx12RecDesc: (arg) => `未检测到 ${arg}。SteamOS RADV 下 DX11 互操作易掉帧或闪烁，建议在 %command% 后添加 ${arg}。`,
  chkCompatDx12OkTitle: (arg) => `已配置 DX12 启动参数（${arg}）`,
  chkCompatDx12OkDesc: "游戏将优先以原生 DirectX 12 运行 FSR 4.1 Lite。",
  chkCompatDx11RecTitle: "建议添加 -dx11 启动参数（Luma / Mod）",
  chkCompatDx11RecDesc: "检测到 Luma 或社区 Mod 规则建议以 DX11 运行，点击上方一键添加按钮即可写入 %command% 后。",
  chkCompatDx11OkTitle: "已配置 DX11 启动参数（-dx11）",
  chkCompatDx11OkDesc: "游戏将以 DirectX 11 运行以配合 Luma / Mod 串联。",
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
  aboutSummary: "由 x7c46 维护的 SteamOS / Steam Deck 开源多通道超分工具，整合 OptiScaler（Proton）、UnityUpscalerBridge（Unity TAA 桥接）、Luma 共存串联与 fsr4up-vk（Linux 原生 Vulkan），一键启用 AMD FSR 4.1.2。",
  creditsHeader: "组件与开源致谢",
  creditOptiScaler: (opti) => `${opti}，由 cdozdil 及贡献者开发（GPL-3.0），从官方 GitHub 原版按需下载。`,
  creditFsr4upTitle: "fsr4up-vk (Linux 原生)",
  creditFsr4upDesc: "基于 auz466/fsr4up-vk（MIT，Copyright Austin）与 AMD FidelityFX SDK 2.4.0（MIT）构建，支持 Steam Deck 与 RDNA 2/3/4 原生运行 FSR 4.1.2。",
  creditFsr4ModelTitle: "FSR 4 模型文件",
  creditFsr4ModelDesc: "AMD 官方签名版 FSR 4.1.2 DLL，从独立 GitHub 资源仓（x7c46/deckscale4-assets）拉取，全程大小与 SHA-256 校验。",
  creditRefTitle: "REFramework",
  creditRefDesc: "由 praydog 开发（MIT）。已内置离线版 nightly-01482，仅在 RE 引擎游戏需要时按需启用。",
  creditOpTitle: "OptiPatcher",
  creditOpDesc: (tag) => `由 OptiScaler 团队开发（MIT）。当前：${tag}，用于为部分游戏在 AMD 显卡上解锁 DLSS 选项。`,
  creditUbTitle: "UnityUpscalerBridge",
  creditUbDesc: (tag) => `由 cdozdil 开发（GPL-3.0）。当前：${tag}，按需从官方 GitHub 下载，将 64 位 Unity 2019.4+ 游戏 TAA 管线桥接到 OptiScaler。`,
  creditCompatTitle: "OptiScaler 社区兼容库",
  creditCompatDesc: (count, bridges, date, rules) =>
    `来源：OptiScaler Wiki Compatibility-List。已同步 ${count || 0} 款主表 + ${bridges || 0} 款桥接/Mod 扩展表${date ? `（${date}）` : ""}${rules ? `，含 ${rules} 款 SteamOS / FSR 4 自动规则` : ""}。`,
  creditLicenseTitle: "开源协议与声明",
  creditLicenseDesc: "BSD-3-Clause（x7c46/DeckScale4，详见 LICENSE 与 NOTICE）。7-Zip 作者 Igor Pavlov（LGPL）。独立开源项目，与 AMD、Valve、OptiScaler 无官方关联。",
  creditEditionSwitchTitle: "Full / Lite 版本切换提醒",
  creditEditionSwitchDesc: "从完整版（Full）切换为轻量版（Lite）前，请先卸载所有原生 Linux Vulkan 游戏，避免残留的 amd_fidelityfx_upscaler_vk.so 与启动环境变量继续生效；若已直接覆盖，Lite 版概览页会自动提示一键清理残留。",
  toastActiveTitle: (m) => (m ? `FSR 4.1.2 Lite 已生效 · ${m} 分钟后` : "FSR 4.1.2 Lite 已生效"),
  toastActiveFallback: (name) => `${name} · FSR 4.1.2 Lite`,
  toastNotActiveTitle: (name) => `FSR4 尚未生效 · ${name}`,
  toastTurnedOffTitle: `${PLUGIN_DISPLAY_NAME} 已自动关闭`,
  toastTurnedOffFallback: "游戏启动后立即退出，已自动为您关闭该游戏的 FSR 4.1 Lite。",
  toastRetryTitle: `${PLUGIN_DISPLAY_NAME}：请再试一次`,
  toastRetryFallback: "请重新启动一次游戏。",
  toastLaunchSaveFailedTitle: `${PLUGIN_DISPLAY_NAME}：启动项保存失败`,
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
  steamSaveOptsPending: (kind) =>
    kind === "timeout"
      ? "Timed out waiting for Steam launch options readback; kept pending cleanup record so you can retry."
      : kind === "mismatch"
        ? "Steam launch options readback did not match expected value; kept pending cleanup record so you can retry."
        : "Failed to save Steam launch options; kept pending cleanup record so you can retry.",
  pendingCleanupTitle: "Pending launch-option sync / cleanup",
  pendingCleanupDesc: (n, names, hasSync, hasUninstall) =>
    hasSync && !hasUninstall
      ? `Steam launch options for ${n} game(s) (${names}) were not saved yet. Click below to retry syncing them.`
      : hasSync && hasUninstall
        ? `${n} game(s) (${names}) have pending uninstall cleanups or launch-option syncs. Click below to retry.`
        : `Files for ${n} game(s) (${names}) were restored, but Steam launch options were not saved yet. Click below to retry cleanup.`,
  retryPendingCleanupBtn: "Retry launch-option cleanup",
  pendingCleanupDoneToast: (n) => `Finished pending launch-option cleanup for ${n} game(s).`,
  pendingCleanupIncompleteToast: "Some Steam launch options still could not be saved; kept pending cleanup records for retry.",
  back: "Back",
  homeBack: "Back",
  retry: "Try again",
  cancel: "Cancel",
  starting: "Starting…",
  ready: "Ready",
  needsSetup: "Setup needed",
  activeCountSuffix: (n) => `· ${n} active`,
  compatStripCount: (n) => `${n} compat entries`,
  editionBadge: (v) => (v === "full" ? "Full" : "Lite"),
  editionShort: (v) => (v === "full" ? "Full" : "Lite"),
  tabOverview: "Overview",
  tabLibrary: "Library",
  tabSettings: "Settings",
  metricChannel: "Pipeline",
  metricUpscale: "Upscaling",
  metricCapability: "Support",
  metricProxy: "Proxy / Mode",
  channelProtonTop: "Proton",
  channelProtonBottom: "OptiScaler",
  channelNativeTop: "Linux Native",
  channelNativeBottom: "fsr4up-vk",
  channelUnityTop: "Unity Bridge",
  channelUnityBottom: "OptiScaler v10",
  channelLumaTop: "Luma UE",
  channelLumaBottom: "ReShade64 Chain",
  unityUpscaleYes: "Downscale FSR 4",
  unityUpscaleDlaa: "Native AA 1.0x",
  unityUpscaleUnknown: "Experimental Bridge",
  nativeEnvLabel: "Env Hook",
  nativeDropInLabel: "Drop-in .so",
  badgeProton: "Proton",
  badgeNative: "Native",
  badgeUnity: "Unity Bridge",
  badgeLuma: "Luma UE",
  badgeMod: "3rd-Party Mod",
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
  pillUnityEligible: "Unity Bridge",
  pillLumaReady: "Luma Chain",
  chipFsr4NonLite: "FSR 4",
  chipPickUpscaler: "Pick upscaler",
  chipNeedFix: "Needs fix",
  chipPendingUninstall: "Pending cleanup",
  chipUnplayed: "Not played",
  beforeStart: "Before you start",
  cleanLegacyTitle: "Clean up 1.x leftovers",
  cleanLegacyDesc: (n) => `Found ${n} game(s) still carrying legacy 1.x files. Click below to remove them and restore launch options.`,
  cleaning: "Cleaning…",
  cleanNow: "Clean up now",
  legacyKeptToast: (files) => `Preserved conflicting legacy file(s)/backup(s) for review: ${files}`,
  legacyConflictToast: (files) => `Legacy restore conflict — kept both files and recovery record. Keep one manually and retry: ${files}`,
  nativeResidualTitle: "Native Vulkan configs left from Full edition",
  nativeResidualDesc: (n, names) =>
    `You are running the Lite edition, but ${n} native Linux game(s) (${names}) still have fsr4up-vk files or launch env vars configured. Clean them up below or reinstall the Full edition to keep managing them.`,
  cleanNativeResidualBtn: "Clean native leftovers",
  nativeResidualCleanedToast: (n) => `Cleaned native Vulkan leftovers and launch options for ${n} game(s).`,
  nativeResidualIncompleteToast: "Some native leftovers could not be cleaned. Check launch options or switch back to Full.",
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
  notFoundGameNote: "Game folder not found in the scan. Use Rescan library under Settings if recently installed.",
  antiCheatBlockedMeta: (ac) => `Blocked: ${ac}`,
  antiCheatBlockedNote: (ac) => `${ac} anti-cheat detected. Injecting OptiScaler could trigger a ban, so installs are blocked.`,
  unsupportedNativeMeta: "Native FSR 4 not supported",
  incompatibleMeta: "Blocked: incompatible with OptiScaler",
  liteEditionNativeNote: "You are using the Lite (Proton-only) edition without the native Linux Vulkan library. Install the Full edition ZIP from GitHub Releases or place amd_fidelityfx_upscaler_vk.so in assets/.",
  manualOptiNote: "Another OptiScaler installation was detected in this game folder. Move it out first (files are backed up, never deleted).",
  defaultNativeInstallTip: "Restart the game after installing, then select FSR 4 in graphics settings.",
  defaultProtonInstallTip: (pick) =>
    `Restart the game after installing, then pick ${pick} in graphics settings. Online/multiplayer games risk anti-cheat bans—use for single-player or offline mode only.`,
  defaultUnityInstallTip:
    "64-bit Unity game detected. After installing & restarting, enable TAA (or toggle ForceTaa below if no TAA option exists). Online/multiplayer games risk anti-cheat bans—use for single-player or offline mode only.",
  noStandaloneDll: "No standalone upscaler DLL",
  metaMethod: "Mode",
  metaProxy: "Proxy",
  working: "Working…",
  uninstallBtn: "Uninstall FSR 4.1 Lite",
  uninstallNativeBtn: "Uninstall Native FSR 4",
  installBtn: "Install FSR 4.1 Lite",
  installWithUnityBtn: "Install FSR 4.1 Lite + Unity Bridge",
  removeOldOptiBtn: "Move out old OptiScaler",
  restartingBtn: "Restarting…",
  restartNowBtn: "Restart game now",
  addLaunchArgBtn: (arg, req) => `Add ${arg} launch option${req ? " (Required)" : ""}`,
  addLaunchArgRestartHint: "Note: Please restart the game after adding or changing launch options.",
  updatingLaunchArgBtn: "Updating launch options…",
  launchArgAddedToast: (arg) => `Added ${arg} launch option (Mako / CheatDeck / LSFG prefixes preserved). Please restart the game.`,
  launchArgRemovedToast: (arg) => `Removed ${arg} launch option. Please restart the game.`,
  quickLaunchArgsHint: "One-click backend flags (appended after %command%, safe with Mako / CheatDeck / LSFG; restart game to apply):",
  checkSetupLink: "Check setup & logs ›",
  liveMonitorHint: "Live monitor",
  restartConfirmTitle: (name) => `Restart ${name}?`,
  restartConfirmDesc: "Save your progress first—closing the game loses unsaved data.",
  restartConfirmOk: "Restart now",
  restartFailedToast: (name) => `Could not automatically restart ${name}. Please close and launch it manually.`,
  removedOldToast: (name) => `Moved old OptiScaler out of ${name}. You can install FSR 4.1 Lite now.`,
  orWord: " or ",
  listSep: ", ",
  notBuiltInFsr: (list) => `${list} (not the game's built-in FSR)`,
  quickTuningHeader: "Per-game tuning",
  customSharpness: "Custom sharpness (RCAS)",
  sharpnessOffDesc: "Using game's own sharpening",
  sharpnessOnDesc: "0% disables sharpening (restart game to apply)",
  sharpnessLevel: "Sharpness",
  nonLinearLabel: (mode) => `FSR 4 anti-flicker (Non-Linear ${mode})`,
  nonLinearOffDesc: "Enable if cutscenes flicker (restart to apply)",
  nonLinearOnDesc: (key) => `${key}=true active (restart to apply); turn off if ghosting rises`,
  ueDx11FixLabel: "UE DX11 anti-shimmer (Engine.ini)",
  ueDx11FixOffDesc: "Saves a safety backup & sets only DilateMotionVectors=0; disabling/uninstalling reverts only this key (preserves later edits)",
  ueDx11FixOnDesc: "r.NGX.DLSS.DilateMotionVectors=0 active (restart to apply; disable/uninstall reverts only this key)",
  overlayMenuLabel: "OptiScaler debug menu (Insert)",
  overlayMenuOnDesc: "Allow opening menu in-game via Insert; turn off if overlay crashes (restart to apply)",
  overlayMenuOffDesc: "In-game menu disabled to avoid overlay conflicts (restart to apply)",
  unitySectionHeader: "Unity Bridge (Experimental)",
  unityBridgeLabel: "Enable UnityUpscalerBridge",
  unityBridgeDesc: "On-demand 320 KB · hooks Unity TAA pipeline",
  unityForceTaaLabel: "Force TAA (ForceTaa)",
  unityForceTaaDesc: "Enable when the game offers no TAA setting",
  howToUse: "How to use",
  step1: "1. Launch a game and wait for its main menu.",
  step2: "2. Open Overview and click Install FSR 4.1 Lite.",
  step3: "3. Restart the game and pick FSR, DLSS, or XeSS in graphics settings.",
  yourGames: "Library",
  installedCount: (inst, act) => `${inst} set up${act ? ` · ${act} active` : ""}`,
  scanningLibrary: "Scanning library…",
  noCompatibleGames: "No upscaler or bridge-supported games detected yet.",
  totalCompatibleGames: (n) => `${n} game(s) detected`,
  noneSetUpYet: "None set up yet. Launch a game to install from Overview.",
  nonSteamTag: "Non-Steam",
  rowAutoTurnedOff: "Auto-disabled: exited right after launch",
  installedSection: (n) => `Set up (${n})`,
  availableSection: (n) => `Compatible (${n})`,
  moreGamesToggle: (open, n) => `${open ? "Hide" : "Show"} ${n} more game(s)`,
  moreGamesDesc: "Launch a game to install from the Overview tab.",
  settingsHeader: "Display & alerts",
  languageLabel: "Language / 语言",
  languageOptions: [["auto", "Auto (System)"], ["zh", "简体中文"], ["en", "English"]],
  sessionToastLabel: "Notify when active",
  overlayLabel: "Performance overlay (FPS & res)",
  overlaySizeLabel: "Overlay size",
  overlaySizes: [["small", "Small"], ["medium", "Medium"], ["large", "Large"], ["max", "Max"]],
  overlayPosLabel: "Overlay position",
  overlayCorners: [["topleft", "Top left"], ["topright", "Top right"], ["bottomleft", "Bottom left"], ["bottomright", "Bottom right"]],
  watermarkLabel: "Show AMD watermark",
  experimentalHeader: "Experimental features (small sample)",
  experimentalToggleLabel: "Enable experimental features",
  experimentalToggleDesc: "Unlocks UnityUpscalerBridge, 3rd-party bridge/mod listings, and experimental native profiles (e.g. totk-pc-recomp).",
  experimentalSummaryNote: "Unlocked: Unity 2019.4+ TAA bridge, Wiki bridge/mod listings, and experimental native Vulkan profiles (already-installed games stay manageable even if turned off).",
  moreHeader: "Components & maintenance (manual only)",
  updateComponentsLabel: "Update components & compat list",
  updatingComponentsLabel: "Updating components, compat list & cleaning caches…",
  updateComponentsDesc: (opti, op, ub, compatTotal, compatDate) =>
    `${opti} · ${op}${ub ? ` · Unity ${ub}` : ""}${compatTotal ? ` · ${compatTotal} compat${compatDate ? ` (${compatDate})` : ""}` : ""}`,
  checkPluginUpdateLabel: "Check for plugin update",
  checkingPluginUpdateLabel: "Checking GitHub Releases…",
  checkPluginUpdateDesc: (v, ver) => `Installed: v${ver} (${v === "full" ? "Full" : "Lite"} — same edition only)`,
  pluginUpToDate: (v, ver) => `Already on the latest ${v === "full" ? "Full" : "Lite"} edition (v${ver}).`,
  pluginUpdateFoundTitle: (ver, v) => `Update available: v${ver} (${v === "full" ? "Full" : "Lite"})`,
  downloadPluginUpdateBtn: (ver, sizeMb) => `Download v${ver} ZIP (${sizeMb})`,
  downloadingPluginUpdateBtn: "Downloading & verifying SHA-256…",
  pluginDownloadedNote: (p, reused, cleanedOld) =>
    `${reused ? "Reused verified ZIP" : "Saved verified ZIP"}: ${p}${cleanedOld ? ` (removed ${cleanedOld} older ZIP(s))` : ""}. Install via Decky → Developer → Install Plugin from ZIP.`,
  releaseNotesMore: (n) => `Show ${n} more change(s) ▾`,
  releaseNotesLess: "Show less ▴",
  rescanLabel: "Rescan library",
  rescanningLabel: "Scanning…",
  uninstallAllLabel: "Uninstall from all games",
  uninstallingAllLabel: (prog) => `Uninstalling… ${prog}`,
  uninstallAllDesc: "Run this before permanently removing the plugin to restore every game (not needed for plugin updates).",
  uninstallAllIncompleteToast: "Some games could not be fully restored. Check their cards and Steam launch options.",
  uninstallAllDoneToast: (n) => `Uninstalled and restored ${n} game(s).`,
  aboutLabel: "About",
  aboutVersionDesc: (ver, v) => `v${ver} · ${v === "full" ? "Full edition" : "Lite edition"}`,
  checkSetupTitle: "Check setup",
  checkLoadError: "Could not read diagnostic info for this game.",
  checkFailedLabel: "Check failed",
  currentGameLabel: "Game",
  allChecksOk: "All OK",
  checksNeedAttention: (n) => `${n} alert(s)`,
  fixing: "Fixing…",
  fixSetupBtn: "Fix setup",
  saveReportBtn: "Save report",
  recheckBtn: "Recheck",
  savedToPrefix: "Saved to: ",
  diagDetailsHeader: "Diagnostic details",
  targetExeLabel: "Target executable (.exe)",
  targetExeDesc: (rel) => `Current: ${rel}. If auto-detection picked a launcher, switch here to migrate automatically.`,
  targetExeSwitchedNote: (rel) => `Switched target executable to ${rel}. Please restart the game.`,
  launchOptsTitle: "Current launch options",
  launchOptsDesc: "Tap to inspect full Steam launch options.",
  launchOptsEmpty: "(No custom launch options)",
  nativeLogTitle: "Native FSR 4 log",
  nativeLogDesc: "Key lines from FSR4UP_LOG and the game log (paths folded).",
  optiLogTitle: "OptiScaler key log",
  optiLogDesc: "Key lines from last session (game root folded as <GameDir>).",
  chkNotInstalledTitle: "Not installed",
  chkNotInstalledDesc: "Install FSR 4.1 Lite for this game from Overview first.",
  chkPendingUninstallTitle: "Uninstall cleanup pending",
  chkPendingUninstallDesc: "Files are already restored and only Steam launch options remain to be synced. Return to Overview and retry cleanup first.",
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
  chkNativeLogWarnDesc: "FSR 4 still works, but live status tracking needs FSR4UP_LOG. Click Fix setup to restore.",
  chkNativeModeTitle: "Mode: Native Linux Vulkan",
  chkNativeModeDesc: "Runs AMD FSR 4.1.2 directly via fsr4up-vk without Proton or OptiScaler.",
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
  chkOptiBuildDiff: (cur) => `Local cache is ${cur}. Use Update components & compat list under Settings to sync.`,
  chkLaunchOk: "Launch options configured",
  chkLaunchOkDesc: "Proton will load OptiScaler automatically.",
  chkLaunchBad: "Launch options missing",
  chkLaunchBadDesc: "Proton ignores OptiScaler without WINEDLLOVERRIDES. Click Fix setup above.",
  chkConflictTitle: (hits) => `Launch options contain ${hits}`,
  chkConflictDesc: (hits) => `External framegen/layer (${hits}) can conflict with OptiScaler and crash at launch (especially Rockstar games). Try removing it if crashing.`,
  chkLumaOkTitle: "Luma Mod chaining active",
  chkLumaOkDesc: "Chained via ReShade64.dll with v10-safe INI settings (LoadReShade=true, CreateD3D12DeviceForLuma=false).",
  chkUnityOkTitle: (tag) => `UnityUpscalerBridge active (${tag})`,
  chkUnityOkDesc: (ft) => (ft ? "ForceTaa is enabled (for Unity games without a TAA setting)." : "ForceTaa is off (uses the game's built-in TAA)."),
  chkRdr2VulkanTitle: "Red Dead Redemption 2 is set to Vulkan",
  chkRdr2VulkanDesc: "system.xml uses Vulkan, which crashes with OptiScaler. Switch Graphics API to DirectX 12 first, then enable FSR 2.",
  chkCompatDx12ReqTitle: "Missing required -dx12 launch option on SteamOS",
  chkCompatDx12ReqDesc: "The compatibility list notes this game requires -dx12 on Linux/SteamOS to avoid intro-screen crashes. Append -dx12 after %command% in Steam Properties → Launch Options.",
  chkCompatDx12RecTitle: (arg) => `Recommended launch option: ${arg}`,
  chkCompatDx12RecDesc: (arg) => `${arg} not found in launch options. DX11 interop can stutter or shimmer on SteamOS RADV; consider appending ${arg} after %command%.`,
  chkCompatDx12OkTitle: (arg) => `DX12 launch option configured (${arg})`,
  chkCompatDx12OkDesc: "The game will run native DirectX 12 for best FSR 4.1 Lite performance.",
  chkCompatDx11RecTitle: "Recommended -dx11 launch option (Luma / Mod)",
  chkCompatDx11RecDesc: "Luma / mod rules recommend running under DX11. Use the one-click button above to append -dx11 after %command%.",
  chkCompatDx11OkTitle: "DX11 launch option configured (-dx11)",
  chkCompatDx11OkDesc: "Game will run under DirectX 11 for Luma / mod chaining.",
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
  aboutSummary: "Independent open-source multi-pipeline upscaling toolkit for SteamOS & Steam Deck maintained by x7c46, combining OptiScaler (Proton), UnityUpscalerBridge (Unity TAA hook), Luma chaining, and fsr4up-vk (native Linux Vulkan) for AMD FSR 4.1.2.",
  creditsHeader: "Components & Open-Source Credits",
  creditOptiScaler: (opti) => `${opti} by cdozdil & contributors (GPL-3.0), downloaded unmodified from GitHub.`,
  creditFsr4upTitle: "fsr4up-vk (Native Linux)",
  creditFsr4upDesc: "Built from auz466/fsr4up-vk (MIT, Copyright Austin) & AMD FidelityFX SDK 2.4.0 (MIT) for Steam Deck and RDNA 2/3/4.",
  creditFsr4ModelTitle: "FSR 4 Model DLLs",
  creditFsr4ModelDesc: "Unmodified AMD-signed FSR 4.1.2 DLLs fetched from dedicated GitHub asset release (x7c46/deckscale4-assets), strictly size & SHA-256 verified.",
  creditRefTitle: "REFramework",
  creditRefDesc: "By praydog (MIT). Bundled offline nightly-01482, provisioned on demand for RE Engine games.",
  creditOpTitle: "OptiPatcher",
  creditOpDesc: (tag) => `By the OptiScaler team (MIT). Current: ${tag}; exposes DLSS on AMD GPUs where required.`,
  creditUbTitle: "UnityUpscalerBridge",
  creditUbDesc: (tag) => `By cdozdil (GPL-3.0). Current: ${tag}; fetched on demand from GitHub to bridge 64-bit Unity 2019.4+ TAA into OptiScaler.`,
  creditCompatTitle: "OptiScaler Compatibility List",
  creditCompatDesc: (count, bridges, date, rules) =>
    `From OptiScaler Wiki (${count || 0} main + ${bridges || 0} bridge/mod entries${date ? `, ${date}` : ""}${rules ? `, ${rules} SteamOS rules` : ""}).`,
  creditLicenseTitle: "License & Disclaimer",
  creditLicenseDesc: "BSD-3-Clause (x7c46/DeckScale4; see LICENSE & NOTICE). 7-Zip by Igor Pavlov (LGPL). Independent open-source project; not affiliated with AMD, Valve, or OptiScaler.",
  creditEditionSwitchTitle: "Switching Between Full & Lite",
  creditEditionSwitchDesc: "Before switching from Full to Lite, uninstall any configured native Linux Vulkan games first so amd_fidelityfx_upscaler_vk.so and launch env vars do not remain active. If you already switched directly, Lite automatically shows a one-click cleanup banner on Overview.",
  toastActiveTitle: (m) => (m ? `FSR 4.1.2 Lite Active · ${m}m` : "FSR 4.1.2 Lite Active"),
  toastActiveFallback: (name) => `${name} · FSR 4.1.2 Lite`,
  toastNotActiveTitle: (name) => `FSR4 Inactive · ${name}`,
  toastTurnedOffTitle: `${PLUGIN_DISPLAY_NAME} auto-disabled`,
  toastTurnedOffFallback: "The game exited right after launch; FSR 4.1 Lite was disabled automatically.",
  toastRetryTitle: `${PLUGIN_DISPLAY_NAME}: try once more`,
  toastRetryFallback: "Please launch the game once more.",
  toastLaunchSaveFailedTitle: `${PLUGIN_DISPLAY_NAME}: Launch options failed`,
  toastSessionInactiveTitle: `${PLUGIN_DISPLAY_NAME} did not activate`,
  toastSessionInactiveFallback: "Open Check setup to see why.",
  currentGameFallback: "Current game",
};

export function stringsFor(lang: LangCode): Strings {
  return lang === "en" ? EN : ZH;
}
