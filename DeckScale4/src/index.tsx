// SPDX-License-Identifier: BSD-3-Clause
// Copyright (c) 2026 Rayekkk
// Copyright (c) 2026 Steam Machine Life (changes)
// Copyright (c) 2026 x7c46 (DeckScale 4: SteamOS tactile emerald UI, 3-tab layout, Unity Bridge, Luma chain & native Vulkan)

import * as React from "react";
import * as DFL from "@decky/ui";
import { addEventListener, definePlugin, removeEventListener, toaster, useQuickAccessVisible } from "@decky/api";
import {
  cancelDownload,
  checkPluginUpdate,
  cleanupLegacy,
  confirmCleanupLegacy,
  confirmDisableGame,
  confirmLaunchOptions,
  disableGame,
  downloadAssets,
  downloadPluginUpdate,
  downloadProgress,
  enableGame,
  errorText,
  getState,
  liveStatus,
  note,
  off,
  readLaunchOptions,
  removeManual,
  resolveRunning,
  retryLaunchSync,
  saveLaunchOptions,
  scanGames,
  sessionCheck,
  sessionEnded,
  sessionStarted,
  setLaunchArg,
  setNonLinear,
  setOverlayMenu,
  setSetting,
  setSharpness,
  setUeDx11Fix,
  setUnityBridge,
  setUnityForceTaa,
  updateComponents,
} from "./api";
import { CheckPage, hasLaunchArg } from "./CheckPage";
import { ReleaseNotesBox } from "./ReleaseNotes";
import {
  detectClientLocale,
  PLUGIN_DISPLAY_NAME,
  resolveLang,
  stringsFor,
  type Strings,
} from "./i18n";
import { keepInView, onFocusReveal, restartGame, toTop } from "./steam";
import { CSS, steamCss } from "./styles";
import type {
  AppState,
  GameView,
  LiveStatus,
  PluginDownloadResult,
  PluginUpdateView,
  PluginVariant,
  RpcBase,
} from "./types";

const colors = { error: "#d96b75" };
const SHARPNESS_START = 0.3;
const MB = (b: number) => `${(b / 2 ** 20).toFixed(b < 10 * 2 ** 20 ? 1 : 0)} MB`;
let lastState: AppState | null = null;

type TabId = "overview" | "library" | "settings";
type SubPage = "check" | "about" | null;

// Reactive header bridge so Decky's sticky titleView updates live with subpages, edition & version
interface HeaderState {
  subpage: SubPage;
  title: string;
  backLabel: string;
  variant: PluginVariant;
  version: string;
  onBack: (() => void) | null;
}

const headerStore = {
  value: {
    subpage: null as SubPage,
    title: PLUGIN_DISPLAY_NAME,
    backLabel: "返回",
    variant: "full" as PluginVariant,
    version: "",
    onBack: null as (() => void) | null,
  },
  listeners: new Set<() => void>(),
  set(next: HeaderState) {
    const cur = this.value;
    if (
      cur.subpage === next.subpage &&
      cur.title === next.title &&
      cur.backLabel === next.backLabel &&
      cur.variant === next.variant &&
      cur.version === next.version &&
      cur.onBack === next.onBack
    ) {
      return;
    }
    this.value = next;
    this.listeners.forEach((fn) => fn());
  },
};

const TitleBar: React.FC = () => {
  const [, force] = React.useState(0);
  React.useEffect(() => {
    const fn = () => force((n) => n + 1);
    headerStore.listeners.add(fn);
    return () => {
      headerStore.listeners.delete(fn);
    };
  }, []);
  const h = headerStore.value;
  return (
    <div
      className="ds4-titlebar"
      style={{
        display: "flex",
        alignItems: "center",
        justifyContent: "space-between",
        gap: 6,
        flex: 1,
        minWidth: 0,
      }}
    >
      <div className="ds4-title-left" style={{ display: "inline-flex", alignItems: "center", gap: 6, minWidth: 0 }}>
        <span
          className="ds4-title-text"
          style={{
            fontSize: 15,
            fontWeight: 500,
            color: "#f0f4f8",
            whiteSpace: "nowrap",
            overflow: "hidden",
            textOverflow: "ellipsis",
          }}
        >
          {h.title}
        </span>
      </div>
      {h.subpage && h.onBack ? (
        <DFL.DialogButton className="ds4-title-back" onClick={h.onBack}>
          {h.backLabel}
        </DFL.DialogButton>
      ) : (
        h.version && <span className="ds4-title-ver">{`v${h.version}`}</span>
      )}
    </div>
  );
};

const ShortDownArrow: React.FC = () => (
  <span className="ds4-metric-arrow" aria-hidden="true">
    <svg viewBox="0 0 12 15" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      <path d="M6 1.5v11" />
      <path d="M3.1 9.8 6 12.8l2.9-3" />
    </svg>
  </span>
);

const infoRow = (label: string, description: string) => (
  <DFL.PanelSectionRow key={label}>
    <DFL.Field focusable className="ds4-inforow" label={label} description={description} />
  </DFL.PanelSectionRow>
);

const ActionButton: React.FC<React.ComponentProps<typeof DFL.ButtonItem>> = (props) => (
  <DFL.ButtonItem {...props} layout="below" childrenContainerWidth="max" />
);

function statusPlaceholder({
  title,
  label,
  error,
  onRetry,
  retryLabel,
}: {
  title: string;
  label: string;
  error: string;
  onRetry: () => void;
  retryLabel: string;
}) {
  return (
    <DFL.PanelSection title={title}>
      <DFL.PanelSectionRow>
        {error ? (
          <DFL.Field focusable label={label} description={<div role="alert">{error}</div>} />
        ) : (
          <DFL.Spinner />
        )}
      </DFL.PanelSectionRow>
      {error && (
        <DFL.PanelSectionRow>
          <ActionButton onClick={onRetry}>{retryLabel}</ActionButton>
        </DFL.PanelSectionRow>
      )}
    </DFL.PanelSection>
  );
}

function confirmAction(
  title: string,
  description: string,
  ok: string,
  cancelText: string,
  onOK: () => void,
  destructive = false,
) {
  DFL.showModal(
    <DFL.ConfirmModal
      strTitle={title}
      strDescription={description}
      strOKButtonText={ok}
      strCancelButtonText={cancelText}
      bDestructiveWarning={destructive}
      onOK={onOK}
    />,
  );
}

function notify(title: string, body: string): void {
  try {
    toaster.toast({
      title,
      body,
      ...(/[.!?…。！？]\s*\S/.test(body.trim()) ? { duration: 5000 } : {}),
    });
  } catch {
    console.error(`[${title}] toast failed`);
  }
}

const reason = (r: RpcBase, fallback: string) => r.error?.trim() || errorText(r, fallback);
const failure = (text?: string) => (text ? <div style={{ color: colors.error }}>{text}</div> : null);

function pickText(upscalers: string[], L: Strings): string {
  const names = [...new Set(upscalers.map((u) => (u.startsWith("FSR") ? "FSR" : u)))];
  if (!names.length) return "FSR";
  const list =
    names.length === 1 ? names[0] : `${names.slice(0, -1).join(L.listSep)}${L.orWord}${names[names.length - 1]}`;
  return names.includes("FSR") ? list : L.notBuiltInFsr(list);
}

const listed = (g: GameView, experimental: boolean) => {
  if (g.installed) return true;
  if (g.native_experimental && !experimental) return false;
  if (g.upscalers.length > 0 || g.hdr === "luma") return true;
  return experimental && Boolean(g.bridge_kind);
};

function channelBadge(g: GameView, L: Strings): [string, string] {
  if (g.native_vk) return ["good", L.badgeNative];
  if (g.hdr === "luma" || g.bridge_kind === "luma_ue") return ["warn", L.badgeLuma];
  if (g.unity_bridge || g.bridge_kind === "unity") return ["info", L.badgeUnity];
  if (g.bridge_kind === "mod") return ["warn", L.badgeMod];
  return ["crimson", L.badgeProton];
}

function chipFor(g: GameView, L: Strings): [string, string] {
  if (!g.installed) return ["", ""];
  if (g.pending_uninstall) return ["warn", L.chipPendingUninstall];
  switch (g.verdict) {
    case "lite":
      return ["good", L.pillActive];
    case "fsr4":
      return ["warn", L.chipFsr4NonLite];
    case "fsr3":
    case "waiting":
      return ["warn", L.chipPickUpscaler];
    case "unsupported":
      return ["bad", L.pillUnsupported];
    case "none":
      return ["bad", L.chipNeedFix];
    default:
      return ["", L.chipUnplayed];
  }
}

function livePill(live: string | undefined, L: Strings): [string, string] | null {
  switch (live) {
    case "active":
      return ["good", L.pillActive];
    case "paused":
      return ["warn", L.pillPaused];
    case "restart":
      return ["warn", L.pillRestart];
    case "starting":
      return ["", L.pillStarting];
    case "inactive":
      return ["bad", L.pillInactive];
    case "off":
      return ["", L.pillOff];
    default:
      return null;
  }
}

const StatusPill: React.FC<{ tone: string; label: string; isRestart: boolean }> = ({ tone, label, isRestart }) => (
  <div className={`ds4-live ${tone}`}>
    {isRestart ? (
      <svg
        aria-hidden="true"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d="M20 12a8 8 0 1 1-2.34-5.66" />
        <path d="M20 4v5h-5" />
      </svg>
    ) : (
      <span className={`ds4-dot ${tone}${tone === "good" ? " live" : ""}`} />
    )}
    {label}
  </div>
);

const rowChip = (g: GameView, live: LiveStatus | null, L: Strings): [string, string] =>
  (g.installed && !g.pending_uninstall && live?.appid === g.appid ? livePill(live.status, L) : null) ?? chipFor(g, L);

function buildTelemetry(g: GameView, now: LiveStatus | null, L: Strings): {
  chTop: string;
  chBottom: string;
  m2Label: string;
  m2Top: string;
  m2Bottom: string;
} {
  let chTop = L.channelProtonTop;
  let chBottom = L.channelProtonBottom;
  if (g.native_vk) {
    chTop = L.channelNativeTop;
    chBottom = L.channelNativeBottom;
  } else if (g.hdr === "luma") {
    chTop = L.channelLumaTop;
    chBottom = L.channelLumaBottom;
  } else if (g.unity_bridge || (g.unity && !g.upscalers.length)) {
    chTop = L.channelUnityTop;
    chBottom = L.channelUnityBottom;
  }

  const tel = now?.telemetry;
  if (g.installed && !g.pending_uninstall && now?.status === "active" && tel?.render && tel?.display) {
    return {
      chTop,
      chBottom,
      m2Label: L.metricUpscale,
      m2Top: tel.source ? `${tel.render} (${tel.source})` : tel.render,
      m2Bottom: tel.mode ? `${tel.display} (${tel.mode})` : tel.display,
    };
  }
  if (g.installed) {
    const [, statusLbl] = (!g.pending_uninstall ? livePill(now?.status, L) : null) ?? chipFor(g, L);
    const proxyTop = g.native_vk
      ? g.native_deploy === "env"
        ? L.nativeEnvLabel
        : L.nativeDropInLabel
      : g.proxy || "dxgi.dll";
    return {
      chTop,
      chBottom,
      m2Label: L.metricProxy,
      m2Top: proxyTop,
      m2Bottom: statusLbl || L.chipUnplayed,
    };
  }
  if (g.unity && !g.upscalers.length) {
    const up = g.bridge_info?.upscaling;
    const cap =
      up === "yes" ? L.unityUpscaleYes : up === "dlaa" ? L.unityUpscaleDlaa : L.unityUpscaleUnknown;
    return {
      chTop,
      chBottom,
      m2Label: L.metricCapability,
      m2Top: `Unity ${g.unity}`,
      m2Bottom: cap,
    };
  }
  return {
    chTop,
    chBottom,
    m2Label: L.metricCapability,
    m2Top: g.upscalers.length ? g.upscalers.slice(0, 2).join(" / ") : L.noStandaloneDll,
    m2Bottom: "FSR 4.1.2 Lite",
  };
}

const stateRefreshListeners = new Set<() => void>();

const Content: React.FC = () => {
  const visible = useQuickAccessVisible();
  const [state, setStateRaw] = React.useState<AppState | null>(lastState);
  const [tab, setTab] = React.useState<TabId>("overview");
  const [busy, setBusy] = React.useState<number | null>(null);
  const [scanning, setScanning] = React.useState(false);
  const [bulk, setBulk] = React.useState("");
  const [error, setError] = React.useState("");
  const [failed, setFailed] = React.useState<Record<string | number, string>>({});
  const [page, setPage] = React.useState<SubPage>(null);
  const [checkId, setCheckId] = React.useState<number | null>(null);
  const [moreOpen, setMoreOpen] = React.useState(false);
  const [live, setLive] = React.useState<LiveStatus | null>(null);
  const [updatingComp, setUpdatingComp] = React.useState(false);
  const [compNote, setCompNote] = React.useState<{ ok: boolean; text: string } | null>(null);
  const [checkingPlugin, setCheckingPlugin] = React.useState(false);
  const [pluginUpdate, setPluginUpdate] = React.useState<PluginUpdateView | null>(null);
  const [downloadingPlugin, setDownloadingPlugin] = React.useState(false);
  const [pluginSaved, setPluginSaved] = React.useState<PluginDownloadResult | null>(null);
  const [runningOpts, setRunningOpts] = React.useState<{ appid: number; opts: string } | null>(null);
  const [argBusy, setArgBusy] = React.useState(false);
  const [argNotice, setArgNotice] = React.useState<{ appid: number; text: string } | null>(null);

  const clientLocale = React.useMemo(() => detectClientLocale(), []);
  const lang = resolveLang(state?.settings?.language ?? "auto", clientLocale);
  const L = stringsFor(lang);

  const steamAppid = Number(DFL.Router.MainRunningApp?.appid ?? NaN);
  const [alias, setAlias] = React.useState<Record<number, number>>({});
  const runningAppid = alias[steamAppid] ?? steamAppid;

  const navigate = React.useCallback((next: SubPage) => setPage(next), []);
  const goHome = React.useCallback(() => setPage(null), []);

  // Sync single-line reactive Decky TitleBar whenever subpage / language / version changes
  React.useEffect(() => {
    headerStore.set({
      subpage: page,
      title: page === "check" ? L.checkSetupTitle : page === "about" ? L.aboutTitle : PLUGIN_DISPLAY_NAME,
      backLabel: L.homeBack,
      variant: state?.variant ?? "full",
      version: state?.version ?? "",
      onBack: page ? goHome : null,
    });
  }, [page, L.checkSetupTitle, L.aboutTitle, L.homeBack, state?.variant, state?.version, goHome]);

  // Real-time status polling while menu is open: 3s live (O(1) cached backend), 15s when restart needed.
  React.useEffect(() => {
    if (!visible || !Number.isFinite(runningAppid)) return;
    let stop = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const tick = async () => {
      const r = await liveStatus(runningAppid);
      if (stop) return;
      if (r.ok && r.status) {
        setLive({
          appid: runningAppid,
          status: r.status,
          detail: r.detail ?? "",
          telemetry: r.telemetry ?? null,
        });
      }
      const nextMs = r.ok && r.status === "restart" ? 15000 : 3000;
      timer = window.setTimeout(tick, nextMs);
    };
    tick();
    return () => {
      stop = true;
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [visible, runningAppid, state?.games.filter((g) => g.installed).length, lang]);

  const rootRef = React.useRef<HTMLDivElement>(null);
  React.useEffect(() => {
    if (!visible) return;
    setPage(null);
    const t = window.setTimeout(() => toTop(rootRef.current), 0);
    return () => window.clearTimeout(t);
  }, [visible]);

  const setState = React.useCallback((s: AppState) => {
    lastState = s;
    setStateRaw(s);
  }, []);

  const take = <R extends RpcBase>(r: R, key?: string | number): R => {
    if (r.state) setState(r.state);
    if (key !== undefined) setFailed((f) => ({ ...f, [key]: r.ok ? "" : reason(r, L.unknownError) }));
    return r;
  };

  const refresh = React.useCallback(async () => {
    const r = await getState(clientLocale);
    if (r.ok && r.state) {
      setState(r.state);
      setError("");
    } else {
      setError(reason(r, L.unknownError));
    }
  }, [setState, clientLocale, L.unknownError]);

  React.useEffect(() => {
    if (visible) refresh();
  }, [visible, refresh]);

  React.useEffect(() => {
    const onExternalRefresh = () => {
      if (visible) refresh();
    };
    stateRefreshListeners.add(onExternalRefresh);
    return () => {
      stateRefreshListeners.delete(onExternalRefresh);
    };
  }, [visible, refresh]);

  const prevPage = React.useRef<SubPage>(null);
  React.useEffect(() => {
    if (prevPage.current === "check" && page === null) {
      refresh();
    }
    prevPage.current = page;
  }, [page, refresh]);

  // Read current Steam launch options for the active Proton game when a recommended launch flag exists
  const runningRecArg = React.useMemo(() => {
    if (!Number.isFinite(runningAppid) || !state) return "";
    const g = state.games.find((x) => x.appid === runningAppid);
    return g && !g.native_vk ? g.recommended_arg || "" : "";
  }, [runningAppid, state]);

  React.useEffect(() => {
    if (!visible || page !== null || !Number.isFinite(runningAppid) || !runningRecArg) return;
    let stop = false;
    readLaunchOptions(runningAppid)
      .then((opts) => {
        if (!stop) setRunningOpts({ appid: runningAppid, opts });
      })
      .catch(() => {});
    return () => {
      stop = true;
    };
  }, [visible, page, runningAppid, runningRecArg, state?.games.find((g) => g.appid === runningAppid)?.installed]);

  React.useEffect(() => {
    if (state?.download.state !== "running") return;
    let stop = false;
    let inFlight = false;
    const t = window.setInterval(async () => {
      if (stop || inFlight) return;
      inFlight = true;
      try {
        const r = await downloadProgress();
        if (stop || !r.ok || !r.download) return;
        if (lastState) setState({ ...lastState, download: r.download, assets_ready: !!r.assets_ready });
        if (r.download.state !== "running") refresh();
      } finally {
        inFlight = false;
      }
    }, 400);
    return () => {
      stop = true;
      window.clearInterval(t);
    };
  }, [state?.download.state, refresh, setState]);

  const finishStagedDisable = async (appid: number): Promise<string> => {
    if (sharpTimer.current) {
      clearTimeout(sharpTimer.current);
      sharpTimer.current = null;
    }
    setSharpMoving((m) => (m?.appid === appid ? null : m));
    setArgNotice((n) => (n?.appid === appid ? null : n));
    let currentOpts: string;
    try {
      currentOpts = await readLaunchOptions(appid);
    } catch {
      setFailed((f) => ({ ...f, [appid]: L.steamLaunchOptsFail }));
      notify(PLUGIN_DISPLAY_NAME, L.steamLaunchOptsFail);
      return L.steamLaunchOptsFail;
    }
    const r = take(await disableGame(appid, currentOpts), appid);
    if (!r.ok) {
      const msg = reason(r, L.unknownError);
      notify(PLUGIN_DISPLAY_NAME, msg);
      return msg;
    }
    let verifiedOpts = currentOpts;
    if (r.launch_options !== undefined && r.launch_options !== currentOpts) {
      const saved = await saveLaunchOptions(appid, r.launch_options);
      if (!saved.ok) {
        const msg = L.steamSaveOptsPending(saved.errorKind);
        setFailed((f) => ({ ...f, [appid]: msg }));
        notify(PLUGIN_DISPLAY_NAME, msg);
        return msg;
      }
      verifiedOpts = saved.actual ?? r.launch_options;
    }
    if (r.pending_confirm) {
      const fin = take(await confirmDisableGame(appid, verifiedOpts), appid);
      if (!fin.ok) {
        const msg = reason(fin, L.unknownError);
        notify(PLUGIN_DISPLAY_NAME, msg);
        return msg;
      }
    }
    return "";
  };

  const apply = async (game: GameView, on: boolean): Promise<string> => {
    if (!on) return finishStagedDisable(game.appid);
    let currentOpts: string;
    try {
      currentOpts = await readLaunchOptions(game.appid);
    } catch {
      setFailed((f) => ({ ...f, [game.appid]: L.steamLaunchOptsFail }));
      return L.steamLaunchOptsFail;
    }
    const r = take(await enableGame(game.appid, currentOpts), game.appid);
    if (!r.ok) return reason(r, L.unknownError);
    let verifiedOpts = currentOpts;
    if (r.launch_options !== undefined && r.launch_options !== currentOpts) {
      const saved = await saveLaunchOptions(game.appid, r.launch_options);
      if (!saved.ok) {
        const msg = r.pending_confirm ? L.steamSaveOptsPending(saved.errorKind) : L.steamSaveOptsFail;
        setFailed((f) => ({ ...f, [game.appid]: msg }));
        notify(L.toastLaunchSaveFailedTitle, msg);
        return msg;
      }
      verifiedOpts = saved.actual ?? r.launch_options;
    }
    if (r.pending_confirm) {
      const fin = take(await confirmLaunchOptions(game.appid, verifiedOpts), game.appid);
      if (!fin.ok) {
        const msg = reason(fin, L.steamSaveOptsPending("mismatch"));
        notify(L.toastLaunchSaveFailedTitle, msg);
        return msg;
      }
    }
    return "";
  };

  const applyLaunchArg = async (game: GameView, arg: string, enable: boolean) => {
    if (argBusy || busy !== null) return;
    setArgBusy(true);
    try {
      let currentOpts: string;
      try {
        currentOpts = await readLaunchOptions(game.appid);
      } catch {
        setFailed((f) => ({ ...f, [game.appid]: L.steamLaunchOptsFail }));
        return;
      }
      const r = take(await setLaunchArg(game.appid, arg, enable, currentOpts), game.appid);
      if (r.ok && r.launch_options !== undefined) {
        let verifiedOpts = currentOpts;
        if (r.launch_options !== currentOpts) {
          const saved = await saveLaunchOptions(game.appid, r.launch_options);
          if (!saved.ok) {
            const msg = r.pending_confirm ? L.steamSaveOptsPending(saved.errorKind) : L.steamSaveOptsFail;
            setFailed((f) => ({ ...f, [game.appid]: msg }));
            return;
          }
          verifiedOpts = saved.actual ?? r.launch_options;
        }
        if (r.pending_confirm) {
          const fin = take(await confirmLaunchOptions(game.appid, verifiedOpts), game.appid);
          if (!fin.ok) {
            setFailed((f) => ({ ...f, [game.appid]: reason(fin, L.steamSaveOptsPending("mismatch")) }));
            return;
          }
        }
        setRunningOpts({ appid: game.appid, opts: verifiedOpts });
        const msg = enable ? L.launchArgAddedToast(arg) : L.launchArgRemovedToast(arg);
        setArgNotice({ appid: game.appid, text: msg });
        notify(PLUGIN_DISPLAY_NAME, msg);
      }
    } finally {
      setArgBusy(false);
    }
  };

  const toggle = async (game: GameView, on: boolean) => {
    if (busy !== null || argBusy) return;
    setBusy(game.appid);
    try {
      await apply(game, on);
    } finally {
      setBusy(null);
    }
  };

  const removeOld = async (game: GameView) => {
    if (busy !== null || argBusy) return;
    setBusy(game.appid);
    try {
      const r = take(await removeManual(game.appid), game.appid);
      if (r.ok) notify(PLUGIN_DISPLAY_NAME, L.removedOldToast(game.name));
    } finally {
      setBusy(null);
    }
  };

  const uninstallAll = async () => {
    if (busy !== null || argBusy || !state) return;
    const list = state.games.filter((g) => g.installed);
    setBusy(-1);
    let n = 0;
    let incomplete = false;
    try {
      for (const g of list) {
        setBulk(`${++n}/${list.length}`);
        if (await apply(g, false)) incomplete = true;
      }
    } finally {
      setBulk("");
      setBusy(null);
    }
    notify(PLUGIN_DISPLAY_NAME, incomplete ? L.uninstallAllIncompleteToast : L.uninstallAllDoneToast(n));
  };

  const [legacyNotice, setLegacyNotice] = React.useState("");

  const cleanLegacy = async () => {
    if (busy !== null || argBusy || !state) return;
    setBusy(-1);
    setLegacyNotice("");
    const preserved = new Set<string>();
    const unresolvedNotes: string[] = [];
    let incomplete = false;
    let launchFail = false;
    try {
      for (const appid of state.legacy) {
        const currentOpts = await readLaunchOptions(appid).catch(() => null);
        if (currentOpts === null) {
          incomplete = true;
          launchFail = true;
          continue;
        }
        const r = take(await cleanupLegacy(appid, currentOpts), appid);
        if (!r.ok) {
          incomplete = true;
          if (r.error) unresolvedNotes.push(r.error);
          continue;
        }
        if (r.kept?.length) r.kept.forEach((f) => preserved.add(f));
        if (r.unresolved) {
          incomplete = true;
          if (r.message) unresolvedNotes.push(r.message);
        }
        let verifiedOpts = currentOpts;
        if (r.launch_options !== undefined && r.launch_options !== currentOpts) {
          const saved = await saveLaunchOptions(appid, r.launch_options);
          if (!saved.ok) {
            incomplete = true;
            launchFail = true;
            const msg = L.steamSaveOptsPending(saved.errorKind);
            setFailed((f) => ({ ...f, [appid]: msg }));
            notify(L.toastLaunchSaveFailedTitle, msg);
            continue;
          }
          verifiedOpts = saved.actual ?? r.launch_options;
        }
        if (r.pending_confirm) {
          const fin = take(await confirmCleanupLegacy(appid, verifiedOpts), appid);
          if (!fin.ok) {
            incomplete = true;
            launchFail = true;
          }
        }
      }
    } finally {
      setBusy(null);
    }
    const keptList = Array.from(preserved);
    const uniqueNotes = Array.from(new Set(unresolvedNotes));
    if (uniqueNotes.length) setLegacyNotice(uniqueNotes.join(" "));
    if (keptList.length && uniqueNotes.length) {
      notify(PLUGIN_DISPLAY_NAME, L.legacyConflictToast(keptList.join(L.listSep)));
    } else if (keptList.length) {
      notify(PLUGIN_DISPLAY_NAME, L.legacyKeptToast(keptList.join(L.listSep)));
    } else if (incomplete) {
      notify(launchFail ? L.toastLaunchSaveFailedTitle : PLUGIN_DISPLAY_NAME, uniqueNotes[0] || L.pendingCleanupIncompleteToast);
    }
  };

  const cleanNativeResidual = async () => {
    if (busy !== null || argBusy || !state?.native_residual?.length) return;
    setBusy(-1);
    let cleaned = 0;
    let incomplete = false;
    try {
      for (const item of state.native_residual) {
        if (!(await finishStagedDisable(item.appid))) cleaned += 1;
        else incomplete = true;
      }
    } finally {
      setBusy(null);
    }
    notify(
      PLUGIN_DISPLAY_NAME,
      incomplete ? L.nativeResidualIncompleteToast : L.nativeResidualCleanedToast(cleaned),
    );
  };

  const cleanPendingCleanups = async () => {
    if (busy !== null || argBusy || !state?.pending_cleanups?.length) return;
    setBusy(-1);
    let cleaned = 0;
    let incomplete = false;
    try {
      for (const item of state.pending_cleanups) {
        if (item.kind === "sync") {
          // Always re-read live Steam launch options and merge ONLY the plugin delta so user edits are never overwritten
          const currentOpts = await readLaunchOptions(item.appid).catch(() => null);
          if (currentOpts === null) {
            incomplete = true;
            setFailed((f) => ({ ...f, [item.appid]: L.steamLaunchOptsFail }));
            notify(L.toastLaunchSaveFailedTitle, L.steamLaunchOptsFail);
            continue;
          }
          const r = take(await retryLaunchSync(item.appid, currentOpts), item.appid);
          if (!r.ok) {
            incomplete = true;
            notify(L.toastLaunchSaveFailedTitle, reason(r, L.unknownError));
            continue;
          }
          const target = r.launch_options ?? currentOpts;
          let verifiedOpts = currentOpts;
          if (target !== currentOpts) {
            const saved = await saveLaunchOptions(item.appid, target);
            if (!saved.ok) {
              incomplete = true;
              const msg = L.steamSaveOptsPending(saved.errorKind);
              setFailed((f) => ({ ...f, [item.appid]: msg }));
              notify(L.toastLaunchSaveFailedTitle, msg);
              continue;
            }
            verifiedOpts = saved.actual ?? target;
          }
          if (r.pending_confirm) {
            const fin = take(await confirmLaunchOptions(item.appid, verifiedOpts), item.appid);
            if (fin.ok) cleaned += 1;
            else incomplete = true;
          } else {
            cleaned += 1;
          }
        } else {
          if (!(await finishStagedDisable(item.appid))) cleaned += 1;
          else incomplete = true;
        }
      }
    } finally {
      setBusy(null);
    }
    notify(
      PLUGIN_DISPLAY_NAME,
      incomplete ? L.pendingCleanupIncompleteToast : L.pendingCleanupDoneToast(cleaned),
    );
  };

  const rescan = async () => {
    if (scanning) return;
    setScanning(true);
    take(await scanGames());
    setScanning(false);
  };

  const runComponentUpdate = async () => {
    if (updatingComp) return;
    setUpdatingComp(true);
    setCompNote(null);
    const r = take(await updateComponents());
    setUpdatingComp(false);
    if (r.ok) {
      const msg = r.summary || "OK";
      setCompNote({ ok: true, text: msg });
      notify(PLUGIN_DISPLAY_NAME, msg);
    } else {
      setCompNote({ ok: false, text: reason(r, L.unknownError) });
    }
  };

  const runCheckPluginUpdate = async () => {
    if (checkingPlugin) return;
    setCheckingPlugin(true);
    setPluginSaved(null);
    const r = await checkPluginUpdate();
    setCheckingPlugin(false);
    setPluginUpdate(r);
  };

  const runDownloadPluginUpdate = async (ver: string) => {
    if (downloadingPlugin) return;
    setDownloadingPlugin(true);
    const r = await downloadPluginUpdate(ver);
    setDownloadingPlugin(false);
    setPluginSaved(r);
    if (r.ok && r.path) {
      notify(
        PLUGIN_DISPLAY_NAME,
        L.pluginDownloadedNote(r.path.replace(/^\/home\/[^/]+/, "~"), !!r.reused, r.cleaned_old?.length || 0),
      );
    }
  };

  const rescannedFor = React.useRef<number | null>(null);
  React.useEffect(() => {
    if (!visible || !state?.scanned || scanning || !Number.isFinite(runningAppid)) return;
    if (state.games.some((g) => g.appid === runningAppid)) return;
    if (rescannedFor.current !== steamAppid) {
      rescannedFor.current = steamAppid;
      (async () => {
        const r = await resolveRunning(steamAppid);
        if (r.ok && r.appid !== undefined && r.appid !== steamAppid) {
          setAlias((a) => ({ ...a, [steamAppid]: r.appid! }));
        } else {
          rescan();
        }
      })();
    } else if (!(steamAppid in alias)) {
      resolveRunning(steamAppid).then((r) => {
        if (r.ok && r.appid !== undefined && r.appid !== steamAppid) {
          setAlias((a) => ({ ...a, [steamAppid]: r.appid! }));
        }
      });
    }
  }, [visible, runningAppid, state?.scanned, state?.games.length, scanning]);

  const [restarting, setRestarting] = React.useState(false);
  const [sharpMoving, setSharpMoving] = React.useState<{ appid: number; value: number } | null>(null);
  const sharpTimer = React.useRef<ReturnType<typeof setTimeout> | null>(null);
  React.useEffect(
    () => () => {
      if (sharpTimer.current) clearTimeout(sharpTimer.current);
    },
    [],
  );

  const styleEl = React.useMemo(() => <style>{CSS + steamCss()}</style>, []);

  const sharpen = (g: GameView, value: number | null, wait = 0) => {
    if (sharpTimer.current) clearTimeout(sharpTimer.current);
    setSharpMoving(value === null ? null : { appid: g.appid, value });
    sharpTimer.current = setTimeout(async () => {
      sharpTimer.current = null;
      if (lastState && !lastState.games.some((x) => x.appid === g.appid && x.installed && !x.pending_uninstall)) {
        setSharpMoving((m) => (m?.appid === g.appid ? null : m));
        return;
      }
      take(await setSharpness(g.appid, value), g.appid);
      setSharpMoving((m) => (m && m.appid === g.appid && m.value === value ? null : m));
    }, wait);
  };

  const restartNow = (g: GameView) => {
    if (restarting) return;
    confirmAction(L.restartConfirmTitle(g.name), L.restartConfirmDesc, L.restartConfirmOk, L.cancel, async () => {
      setRestarting(true);
      try {
        note(`Restart now: closing ${g.appid}`);
        const ok = await restartGame(g.appid, () => !!DFL.Router.MainRunningApp);
        note(ok ? `Restart now: started ${g.appid} again` : `Restart now: ${g.appid} didn't close`);
        if (!ok) notify(PLUGIN_DISPLAY_NAME, L.restartFailedToast(g.name));
      } finally {
        setRestarting(false);
      }
    });
  };

  const wrap = (body: React.ReactNode) => (
    <div className="ds4-root" lang={L.langAttr} ref={rootRef} onFocus={onFocusReveal}>
      {styleEl}
      {body}
    </div>
  );

  if (!state) {
    return wrap(
      statusPlaceholder({
        title: PLUGIN_DISPLAY_NAME,
        label: L.starting,
        error,
        onRetry: refresh,
        retryLabel: L.retry,
      }),
    );
  }

  // Subpage 1: Check Setup (top bar unified, no duplicate back bar!)
  if (page === "check" && checkId !== null) {
    const g = state.games.find((x) => x.appid === checkId);
    return wrap(
      <DFL.Focusable
        onCancelActionDescription={L.back}
        onCancelButton={(e) => {
          e.preventDefault();
          e.stopPropagation();
          navigate(null);
        }}
      >
        <CheckPage
          appid={checkId}
          L={L}
          onMutated={refresh}
          onFix={async () => {
            if (!g || busy !== null || argBusy) return "";
            setBusy(g.appid);
            try {
              if (g.installed) {
                const offErr = await apply(g, false);
                if (offErr) return offErr;
              }
              return await apply({ ...g, installed: false }, true);
            } finally {
              setBusy(null);
            }
          }}
        />
      </DFL.Focusable>,
    );
  }

  // Subpage 2: About (top bar unified, no duplicate back bar!)
  if (page === "about") {
    return wrap(
      <DFL.Focusable
        onCancelActionDescription={L.back}
        onCancelButton={(e) => {
          e.preventDefault();
          e.stopPropagation();
          navigate(null);
        }}
      >
        <DFL.PanelSection>
          <DFL.PanelSectionRow>
            <div className="ds4-now good ds4-aboutcard">
              <div className="ds4-nowtop">
                <span className="ds4-eyebrow">{L.aboutEyebrow(state.variant)}</span>
                <span className="ds4-state good">{`v${state.version}`}</span>
              </div>
              <div className="ds4-nowtitle">{PLUGIN_DISPLAY_NAME}</div>
              <div className="ds4-note">{L.aboutSummary}</div>
              <div className="ds4-note soft">
                {[
                  state.optiscaler,
                  state.native_vk_ready ? "fsr4up-vk 4.1.2" : "Proton Lite",
                  state.unity_bridge ? `Unity Bridge ${state.unity_bridge}` : "",
                  "REFramework 01482",
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </div>
            </div>
          </DFL.PanelSectionRow>
        </DFL.PanelSection>
        <div className="ds4-sect">{L.creditsHeader}</div>
        <DFL.PanelSection>
          {infoRow("OptiScaler", L.creditOptiScaler(state.optiscaler))}
          {infoRow(L.creditUbTitle, L.creditUbDesc(state.unity_bridge || "v0.5.2"))}
          {infoRow(L.creditFsr4upTitle, L.creditFsr4upDesc)}
          {infoRow(L.creditFsr4ModelTitle, L.creditFsr4ModelDesc)}
          {infoRow(L.creditRefTitle, L.creditRefDesc)}
          {infoRow(L.creditOpTitle, L.creditOpDesc(state.optipatcher))}
          {infoRow(
            L.creditCompatTitle,
            L.creditCompatDesc(state.compat_count, state.compat_bridges, state.compat_date, state.compat_rules),
          )}
          {infoRow(L.creditLicenseTitle, L.creditLicenseDesc)}
          {infoRow(L.creditEditionSwitchTitle, L.creditEditionSwitchDesc)}
        </DFL.PanelSection>
      </DFL.Focusable>,
    );
  }

  const settings = state.settings;
  const experimentalOn = Boolean(settings.experimental);
  const dl = state.download;
  const installed = state.games.filter((g) => g.installed);
  const library = state.games.filter((g) => listed(g, experimentalOn));
  const available = library.filter((g) => !g.installed);
  const running = DFL.Router.MainRunningApp;
  const current = running ? state.games.find((g) => g.appid === runningAppid) : undefined;
  const activeCount = state.games.filter((g) => g.installed && !g.pending_uninstall && g.verdict === "lite").length;
  const compatTotal = state.compat_total ?? (state.compat_count || 0) + (state.compat_bridges || 0);
  const overlaySizeVal = ["small", "medium", "large", "max"].includes(settings.overlay_size)
    ? settings.overlay_size
    : settings.overlay_size === "huge"
      ? "max"
      : "large";

  const quickTuningRows = (g: GameView) => {
    const moving = sharpMoving?.appid === g.appid ? sharpMoving.value : undefined;
    const value = moving ?? g.sharpness ?? null;
    const showNl = Boolean(g.fsr4_nl || g.non_linear);
    const showUeDx11 = Boolean(g.ue_dx11 || g.ue_dx11_fix);
    const nlMode = g.fsr4_nl || "auto";
    const nlModeLabel = nlMode === "srgb" ? "sRGB" : nlMode === "pq" ? "PQ" : "Color Space";
    const nlKey = nlMode === "srgb" ? "FsrNonLinearSRGB" : nlMode === "pq" ? "FsrNonLinearPQ" : "FsrNonLinearColorSpace";
    const locked = busy !== null || argBusy;
    return (
      <>
        <div className="ds4-sect">{L.quickTuningHeader}</div>
        <DFL.PanelSection>
          <DFL.PanelSectionRow key="sharp-toggle">
            <DFL.ToggleField
              label={L.customSharpness}
              checked={value !== null}
              disabled={locked}
              description={value === null ? L.sharpnessOffDesc : L.sharpnessOnDesc}
              onChange={(on) => {
                if (busy !== null || argBusy) return;
                sharpen(g, on ? SHARPNESS_START : null);
              }}
            />
          </DFL.PanelSectionRow>
          {value !== null && (
            <DFL.PanelSectionRow key="sharp-slider">
              <DFL.SliderField
                label={L.sharpnessLevel}
                value={Math.round(value * 100)}
                min={0}
                max={100}
                step={5}
                showValue
                disabled={locked}
                valueSuffix="%"
                onChange={(v) => {
                  if (busy !== null || argBusy) return;
                  sharpen(g, v / 100, 400);
                }}
              />
            </DFL.PanelSectionRow>
          )}
          {showNl && (
            <DFL.PanelSectionRow key="nl-toggle">
              <DFL.ToggleField
                label={L.nonLinearLabel(nlModeLabel)}
                checked={!!g.non_linear}
                disabled={locked}
                description={g.non_linear ? L.nonLinearOnDesc(nlKey) : L.nonLinearOffDesc}
                onChange={async (on) => {
                  if (busy !== null || argBusy) return;
                  setBusy(g.appid);
                  try {
                    take(await setNonLinear(g.appid, on), g.appid);
                  } finally {
                    setBusy(null);
                  }
                }}
              />
            </DFL.PanelSectionRow>
          )}
          {showUeDx11 && (
            <DFL.PanelSectionRow key="ue-dx11-toggle">
              <DFL.ToggleField
                label={L.ueDx11FixLabel}
                checked={!!g.ue_dx11_fix}
                disabled={locked}
                description={g.ue_dx11_fix ? L.ueDx11FixOnDesc : L.ueDx11FixOffDesc}
                onChange={async (on) => {
                  if (busy !== null || argBusy) return;
                  setBusy(g.appid);
                  try {
                    const r = take(await setUeDx11Fix(g.appid, on), g.appid);
                    if (!r.ok) notify(PLUGIN_DISPLAY_NAME, reason(r, L.unknownError));
                  } finally {
                    setBusy(null);
                  }
                }}
              />
            </DFL.PanelSectionRow>
          )}
          <DFL.PanelSectionRow key="overlay-menu-toggle">
            <DFL.ToggleField
              label={L.overlayMenuLabel}
              checked={g.overlay_menu ?? !g.ubisoft}
              disabled={locked}
              description={(g.overlay_menu ?? !g.ubisoft) ? L.overlayMenuOnDesc : L.overlayMenuOffDesc}
              onChange={async (on) => {
                if (busy !== null || argBusy) return;
                setBusy(g.appid);
                try {
                  take(await setOverlayMenu(g.appid, on), g.appid);
                } finally {
                  setBusy(null);
                }
              }}
            />
          </DFL.PanelSectionRow>
        </DFL.PanelSection>
      </>
    );
  };

  const unityBridgeRows = (g: GameView) => {
    const enabled = !!g.unity_bridge;
    return (
      <>
        <div className="ds4-sect">{L.unitySectionHeader}</div>
        <DFL.PanelSection>
          <DFL.PanelSectionRow key="ub-toggle">
            <DFL.ToggleField
              label={L.unityBridgeLabel}
              description={L.unityBridgeDesc}
              checked={enabled}
              disabled={busy !== null || argBusy}
              onChange={async (on) => {
                if (busy !== null || argBusy) return;
                setBusy(g.appid);
                try {
                  const r = take(await setUnityBridge(g.appid, on), g.appid);
                  if (!r.ok) notify(PLUGIN_DISPLAY_NAME, reason(r, L.unknownError));
                } finally {
                  setBusy(null);
                }
              }}
            />
          </DFL.PanelSectionRow>
          {enabled && (
            <DFL.PanelSectionRow key="ub-ftaa">
              <DFL.ToggleField
                label={L.unityForceTaaLabel}
                description={L.unityForceTaaDesc}
                checked={!!g.unity_force_taa}
                disabled={busy !== null || argBusy}
                onChange={async (on) => {
                  if (busy !== null || argBusy) return;
                  setBusy(g.appid);
                  try {
                    take(await setUnityForceTaa(g.appid, on), g.appid);
                  } finally {
                    setBusy(null);
                  }
                }}
              />
            </DFL.PanelSectionRow>
          )}
        </DFL.PanelSection>
      </>
    );
  };

  const gameCard = () => {
    const head = (title: string, pill: [string, string] | null, dim = false) => (
      <>
        <div className="ds4-nowtop">
          <span className="ds4-eyebrow">{L.nowPlaying}</span>
          {pill && <StatusPill tone={pill[0]} label={pill[1]} isRestart={pill[1] === L.pillRestart} />}
        </div>
        <div className={`ds4-nowtitle${dim ? " dim" : ""}`}>{title}</div>
      </>
    );

    if (!running) {
      return (
        <div className="ds4-now dim">
          {head(L.noGameRunning, null, true)}
          <div className="ds4-note">{L.noGameRunningNote}</div>
        </div>
      );
    }
    if (!current && !scanning && state.linux?.includes(runningAppid)) {
      return (
        <div className="ds4-now warn">
          {head(running.display_name, ["warn", L.pillLinuxNative])}
          <div className="ds4-note">{state.linux_note}</div>
        </div>
      );
    }
    if (!current) {
      return (
        <div className="ds4-now dim">
          {head(running.display_name, scanning ? ["", L.pillScanning] : ["", L.pillNotFound])}
          <div className="ds4-note">{scanning ? L.scanningGameNote : L.notFoundGameNote}</div>
        </div>
      );
    }

    const now = live && live.appid === current.appid ? live : null;
    const liteMissingNative = !!current.native_vk && !current.native_ready && !current.installed && !current.broken;
    const blocked =
      (!!(current.anticheat || current.broken) && !current.installed) ||
      (current.manual_optiscaler && !current.installed);
    const isUnityCandidate = !current.native_vk && !!current.unity && (!current.upscalers.length || !!current.unity_bridge);
    const pill: [string, string] | null =
      current.anticheat && !current.installed
        ? ["bad", L.pillBlocked]
        : current.broken && !current.installed
          ? [current.native_vk ? "warn" : "bad", current.native_vk ? L.pillUnsupported : L.pillBlocked]
          : liteMissingNative
            ? ["warn", L.pillLiteEdition]
            : current.installed
              ? ((!current.pending_uninstall ? livePill(now?.status, L) : null) ?? chipFor(current, L))
              : current.hdr === "luma"
                ? ["warn", L.pillLumaReady]
                : isUnityCandidate
                  ? ["info", L.pillUnityEligible]
                  : null;

    const noteText =
      current.anticheat && !current.installed
        ? L.antiCheatBlockedNote(current.anticheat)
        : current.broken && !current.installed
          ? current.broken
          : liteMissingNative
            ? L.liteEditionNativeNote
            : current.manual_optiscaler && !current.installed
              ? L.manualOptiNote
              : current.installed && !current.pending_uninstall && now?.detail
                ? now.detail
                : current.installed && current.detail
                  ? current.detail
                  : current.turned_off
                    ? current.turned_off
                    : current.native_vk
                      ? current.install_tip || current.tip || L.defaultNativeInstallTip
                      : isUnityCandidate && current.unity_bridge
                        ? L.defaultUnityInstallTip
                        : L.defaultProtonInstallTip(pickText(current.upscalers, L));

    const canInstall = current.native_vk ? !!current.native_ready : !!state.assets_ready;
    const showTip = !blocked && !liteMissingNative && current.tip && (!current.native_vk || current.installed);
    const compatIsWarn =
      current.compat.startsWith("OptiScaler 社区") || current.compat.startsWith("OptiScaler community");
    const tel = !blocked && !liteMissingNative ? buildTelemetry(current, now, L) : null;
    const installBtnText = current.installed
      ? current.native_vk
        ? L.uninstallNativeBtn
        : L.uninstallBtn
      : isUnityCandidate && current.unity_bridge
        ? L.installWithUnityBtn
        : L.installBtn;

    return (
      <div className={`ds4-now ${pill?.[0] ?? ""}`}>
        {head(current.name, pill && pill[1] ? pill : null)}
        {tel ? (
          <div className="ds4-metrics">
            <div className="ds4-metric">
              <div className="ds4-metric-lbl">{L.metricChannel}</div>
              <div className="ds4-metric-stack">
                <div className="ds4-metric-val">{tel.chTop}</div>
                <ShortDownArrow />
                <div className="ds4-metric-val sub">{tel.chBottom}</div>
              </div>
            </div>
            <div className="ds4-metric">
              <div className="ds4-metric-lbl">{tel.m2Label}</div>
              <div className="ds4-metric-stack">
                <div className="ds4-metric-val">{tel.m2Top}</div>
                <ShortDownArrow />
                <div className="ds4-metric-val sub">{tel.m2Bottom}</div>
              </div>
            </div>
          </div>
        ) : (
          <div className="ds4-nowmeta">
            {current.anticheat
              ? L.antiCheatBlockedMeta(current.anticheat)
              : current.broken && !current.installed
                ? current.native_vk
                  ? L.unsupportedNativeMeta
                  : L.incompatibleMeta
                : current.upscalers.join(" · ") || L.noStandaloneDll}
          </div>
        )}
        {!blocked && (
          <DFL.DialogButton
            onGamepadFocus={keepInView}
            className={`ds4-primary${current.installed ? " quiet" : ""}`}
            disabled={busy !== null || argBusy || (!current.installed && !canInstall)}
            onClick={() => toggle(current, !current.installed)}
          >
            {busy === current.appid ? L.working : installBtnText}
          </DFL.DialogButton>
        )}
        {current.manual_optiscaler && !current.installed && (
          <DFL.DialogButton
            onGamepadFocus={keepInView}
            className={`ds4-primary${blocked ? "" : " next"}`}
            disabled={busy !== null || argBusy}
            onClick={() => removeOld(current)}
          >
            {busy === current.appid ? L.working : L.removeOldOptiBtn}
          </DFL.DialogButton>
        )}
        {current.installed && !current.pending_uninstall && now?.status === "restart" && (
          <DFL.DialogButton
            onGamepadFocus={keepInView}
            className={`ds4-primary${blocked ? "" : " next"}`}
            disabled={restarting}
            onClick={() => restartNow(current)}
          >
            {restarting ? L.restartingBtn : L.restartNowBtn}
          </DFL.DialogButton>
        )}
        {!blocked &&
          !current.native_vk &&
          !current.pending_uninstall &&
          current.recommended_arg &&
          runningOpts?.appid === current.appid &&
          !hasLaunchArg(runningOpts.opts, current.recommended_arg) && (
            <>
              <DFL.DialogButton
                onGamepadFocus={keepInView}
                className={`ds4-primary next${current.recommended_arg_required ? "" : " quiet"}`}
                disabled={argBusy || busy !== null}
                onClick={() => applyLaunchArg(current, current.recommended_arg!, true)}
              >
                {argBusy
                  ? L.updatingLaunchArgBtn
                  : L.addLaunchArgBtn(current.recommended_arg, !!current.recommended_arg_required)}
              </DFL.DialogButton>
              <div className="ds4-tipbox">{L.addLaunchArgRestartHint}</div>
            </>
          )}
        {argNotice?.appid === current.appid && <div className="ds4-note good">{argNotice.text}</div>}
        {failed[current.appid] && <div className="ds4-note bad">{failed[current.appid]}</div>}
        <div
          className={`ds4-note${now?.status === "inactive" || (!current.installed && current.turned_off) ? " bad" : ""}`}
        >
          {noteText}
        </div>
        {showTip && <div className="ds4-tipbox">{current.tip}</div>}
        {current.compat && <div className={`ds4-tipbox${compatIsWarn ? " bad" : ""}`}>{current.compat}</div>}
        {current.installed && (
          <div className="ds4-cardfoot">
            <DFL.DialogButton
              onGamepadFocus={keepInView}
              className="ds4-textbtn"
              onClick={() => {
                setCheckId(current.appid);
                navigate("check");
              }}
            >
              {L.checkSetupLink}
            </DFL.DialogButton>
            {now?.status === "active" && <span className="ds4-eyebrow">{L.liveMonitorHint}</span>}
          </div>
        )}
      </div>
    );
  };

  const linkRow = (label: string, onActivate: () => void, description?: string, tone = "", key = label) => (
    <DFL.PanelSectionRow key={key}>
      <DFL.Field
        focusable
        highlightOnFocus
        onActivate={onActivate}
        className="ds4-linkrow"
        label={<span className={`ds4-linklabel ${tone}`}>{label}</span>}
        description={description}
        childrenLayout="inline"
        childrenContainerWidth="min"
        verticalAlignment="center"
      >
        <span className="ds4-chev">{"\u203A"}</span>
      </DFL.Field>
    </DFL.PanelSectionRow>
  );

  const gameRow = (g: GameView) => {
    const [tone, label] = rowChip(g, running && live?.appid === runningAppid ? live : null, L);
    const [bTone, bLabel] = channelBadge(g, L);
    const extra = [
      ...g.upscalers,
      ...(g.bridge_kind === "unity" && !g.upscalers.length
        ? [g.bridge_info?.upscaling === "yes" ? L.unityUpscaleYes : L.unityUpscaleDlaa]
        : []),
      ...(g.bridge_kind === "mod" && g.bridge_info?.mod ? [g.bridge_info.mod] : []),
      ...(g.nonsteam ? [L.nonSteamTag] : []),
    ].join(" · ");

    if (!g.installed) {
      const subText = g.anticheat
        ? L.antiCheatBlockedMeta(g.anticheat)
        : g.broken
          ? g.native_vk
            ? L.unsupportedNativeMeta
            : L.incompatibleMeta
          : g.turned_off
            ? L.rowAutoTurnedOff
            : g.native_vk && !g.native_ready
              ? `${L.pillLiteEdition} · ${extra}`
              : extra;
      return (
        <DFL.PanelSectionRow key={`r${g.appid}`}>
          <DFL.Field
            focusable
            className="ds4-gameoff"
            label={
              <span className="ds4-gamerow">
                <span>{g.name}</span>
              </span>
            }
            description={
              <span className={`ds4-gamesub${g.anticheat || g.broken || g.turned_off ? " bad" : ""}`}>
                <span className={`ds4-tag ${bTone}`}>{bLabel}</span>
                {subText && <span>{subText}</span>}
              </span>
            }
          />
        </DFL.PanelSectionRow>
      );
    }
    return (
      <DFL.PanelSectionRow key={`r${g.appid}`}>
        <DFL.ToggleField
          label={
            <span className="ds4-gamerow">
              <span>{g.name}</span>
            </span>
          }
          description={
            <>
              <span className="ds4-gamesub">
                <span className={`ds4-state ${tone}`}>{label}</span>
                <span className={`ds4-tag ${bTone}`}>{bLabel}</span>
                {extra && <span className="ds4-extra">{extra}</span>}
              </span>
              {failure(failed[g.appid])}
            </>
          }
          checked
          disabled={busy !== null || argBusy}
          onChange={(on) => {
            if (!on) toggle(g, false);
          }}
        />
      </DFL.PanelSectionRow>
    );
  };

  const pluginUpdateCard = () => {
    if (!pluginUpdate) return null;
    if (!pluginUpdate.ok) {
      return (
        <DFL.PanelSectionRow key="pu-err">
          <div className="ds4-note bad" style={{ padding: "0 14px 6px" }}>
            {pluginUpdate.error || L.unknownError}
          </div>
        </DFL.PanelSectionRow>
      );
    }
    if (!pluginUpdate.update_available) {
      return (
        <DFL.PanelSectionRow key="pu-same">
          <div className="ds4-note good" style={{ padding: "0 14px 6px" }}>
            {pluginUpdate.message || L.pluginUpToDate(state.variant, state.version)}
          </div>
        </DFL.PanelSectionRow>
      );
    }
    const ver = pluginUpdate.latest_version || "";
    return (
      <DFL.PanelSectionRow key="pu-new">
        <div className="ds4-card">
          <div className="ds4-cardlabel">{L.pluginUpdateFoundTitle(ver, state.variant)}</div>
          {pluginUpdate.release_notes && (
            <ReleaseNotesBox raw={pluginUpdate.release_notes} lang={lang} L={L} onFocus={keepInView} />
          )}
          {pluginUpdate.download_available ? (
            <DFL.DialogButton
              onGamepadFocus={keepInView}
              className="ds4-primary"
              disabled={downloadingPlugin}
              onClick={() => runDownloadPluginUpdate(ver)}
            >
              {downloadingPlugin
                ? L.downloadingPluginUpdateBtn
                : L.downloadPluginUpdateBtn(ver, MB(pluginUpdate.size || 0))}
            </DFL.DialogButton>
          ) : (
            <div className="ds4-note">{pluginUpdate.message}</div>
          )}
          {pluginSaved && (
            <div className={`ds4-note ${pluginSaved.ok ? "good" : "bad"}`}>
              {pluginSaved.ok && pluginSaved.path
                ? L.pluginDownloadedNote(
                    pluginSaved.path.replace(/^\/home\/[^/]+/, "~"),
                    !!pluginSaved.reused,
                    pluginSaved.cleaned_old?.length || 0,
                  )
                : pluginSaved.error || L.unknownError}
            </div>
          )}
        </div>
      </DFL.PanelSectionRow>
    );
  };

  const showUnitySection =
    !!current &&
    !current.native_vk &&
    !current.pending_uninstall &&
    !current.anticheat &&
    !current.broken &&
    !!current.unity &&
    ((current.installed && !!current.unity_bridge) ||
      (experimentalOn && (!current.upscalers.length || !!current.unity_bridge)));

  const tabsBar = (
    <div className="ds4-tabs-wrap">
      <DFL.Focusable flow-children="horizontal" className="ds4-seg">
        <DFL.DialogButton
          className={`ds4-seg-btn${tab === "overview" ? " active" : ""}`}
          onClick={() => setTab("overview")}
        >
          {L.tabOverview}
        </DFL.DialogButton>
        <DFL.DialogButton
          className={`ds4-seg-btn${tab === "library" ? " active" : ""}`}
          onClick={() => setTab("library")}
        >
          <span>{L.tabLibrary}</span>
          {library.length > 0 && <span className="ds4-tab-cnt">{library.length}</span>}
        </DFL.DialogButton>
        <DFL.DialogButton
          className={`ds4-seg-btn${tab === "settings" ? " active" : ""}`}
          onClick={() => setTab("settings")}
        >
          {L.tabSettings}
        </DFL.DialogButton>
      </DFL.Focusable>
    </div>
  );

  return wrap(
    <>
      {tabsBar}

      {tab === "overview" && (
        <>
          <div className="ds4-status">
            <span className={`ds4-dot ${state.assets_ready ? "good" : "warn"}`} />
            <span>{state.assets_ready ? L.ready : L.needsSetup}</span>
            {activeCount > 0 && <span className="ds4-statusn">{L.activeCountSuffix(activeCount)}</span>}
            {compatTotal > 0 && <span className="ds4-ver">{L.compatStripCount(compatTotal)}</span>}
          </div>

          {state.legacy.length > 0 && (
            <DFL.PanelSection>
              <DFL.PanelSectionRow>
                <div className="ds4-card warn">
                  <div className="ds4-cardlabel">{L.beforeStart}</div>
                  <div className="ds4-game">{L.cleanLegacyTitle}</div>
                  <div className="ds4-note" style={{ marginBottom: 10 }}>
                    {L.cleanLegacyDesc(state.legacy.length)}
                  </div>
                  {legacyNotice && (
                    <div className="ds4-note bad" style={{ marginBottom: 10 }}>
                      {legacyNotice}
                    </div>
                  )}
                  <DFL.DialogButton
                    onGamepadFocus={keepInView}
                    className="ds4-primary"
                    disabled={busy !== null || argBusy}
                    onClick={cleanLegacy}
                  >
                    {busy === -1 ? L.cleaning : L.cleanNow}
                  </DFL.DialogButton>
                </div>
              </DFL.PanelSectionRow>
            </DFL.PanelSection>
          )}

          {state.native_residual && state.native_residual.length > 0 && (
            <DFL.PanelSection>
              <DFL.PanelSectionRow>
                <div className="ds4-card warn">
                  <div className="ds4-cardlabel">{L.beforeStart}</div>
                  <div className="ds4-game">{L.nativeResidualTitle}</div>
                  <div className="ds4-note" style={{ marginBottom: 10 }}>
                    {L.nativeResidualDesc(
                      state.native_residual.length,
                      state.native_residual.map((x) => x.name).join(L.listSep),
                    )}
                  </div>
                  <DFL.DialogButton
                    onGamepadFocus={keepInView}
                    className="ds4-primary"
                    disabled={busy !== null || argBusy}
                    onClick={cleanNativeResidual}
                  >
                    {busy === -1 ? L.cleaning : L.cleanNativeResidualBtn}
                  </DFL.DialogButton>
                </div>
              </DFL.PanelSectionRow>
            </DFL.PanelSection>
          )}

          {state.pending_cleanups && state.pending_cleanups.length > 0 && (
            <DFL.PanelSection>
              <DFL.PanelSectionRow>
                <div className="ds4-card warn">
                  <div className="ds4-cardlabel">{L.beforeStart}</div>
                  <div className="ds4-game">{L.pendingCleanupTitle}</div>
                  <div className="ds4-note" style={{ marginBottom: 10 }}>
                    {L.pendingCleanupDesc(
                      state.pending_cleanups.length,
                      state.pending_cleanups.map((x) => x.name).join(L.listSep),
                      state.pending_cleanups.some((x) => x.kind === "sync"),
                      state.pending_cleanups.some((x) => x.kind !== "sync"),
                    )}
                  </div>
                  <DFL.DialogButton
                    onGamepadFocus={keepInView}
                    className="ds4-primary"
                    disabled={busy !== null || argBusy}
                    onClick={cleanPendingCleanups}
                  >
                    {busy === -1 ? L.cleaning : L.retryPendingCleanupBtn}
                  </DFL.DialogButton>
                </div>
              </DFL.PanelSectionRow>
            </DFL.PanelSection>
          )}

          {!state.assets_ready && (
            <DFL.PanelSection>
              <DFL.PanelSectionRow>
                <div className="ds4-card">
                  <div className="ds4-cardlabel">{L.firstSetup}</div>
                  <div className="ds4-game">
                    {dl.state === "running" ? L.downloadingTitle(MB(dl.done), MB(dl.total)) : L.downloadTitle}
                  </div>
                  <div className="ds4-note" style={{ marginBottom: 10 }}>
                    {L.downloadDesc(MB(dl.total))}
                  </div>
                  {dl.state === "running" ? (
                    <DFL.DialogButton
                      onGamepadFocus={keepInView}
                      className="ds4-primary quiet"
                      onClick={async () => take(await cancelDownload(), "download")}
                    >
                      {L.cancelDownload}
                    </DFL.DialogButton>
                  ) : (
                    <DFL.DialogButton
                      onGamepadFocus={keepInView}
                      className="ds4-primary"
                      onClick={async () => {
                        const prevDl = dl;
                        setState({ ...state, download: { ...dl, state: "running", error: "" } });
                        const r = take(await downloadAssets(), "download");
                        if (!r.ok && !r.state) {
                          setState({ ...(lastState ?? state), download: prevDl });
                        }
                      }}
                    >
                      {L.acceptAndDownload}
                    </DFL.DialogButton>
                  )}
                  {failed.download && <div className="ds4-note bad">{failed.download}</div>}
                  {dl.state === "error" && dl.error && dl.error !== failed.download && (
                    <div className="ds4-note bad">{L.lastDownloadFailed(dl.error)}</div>
                  )}
                </div>
              </DFL.PanelSectionRow>
            </DFL.PanelSection>
          )}

          <DFL.PanelSection>
            <DFL.PanelSectionRow>{gameCard()}</DFL.PanelSectionRow>
          </DFL.PanelSection>

          {current?.installed && !current.pending_uninstall && !current.native_vk && quickTuningRows(current)}
          {showUnitySection && current && unityBridgeRows(current)}

          {state.assets_ready && installed.length === 0 && !running && (
            <DFL.PanelSection>
              <DFL.PanelSectionRow>
                <div className="ds4-card ds4-howto">
                  <div className="ds4-cardlabel">{L.howToUse}</div>
                  <div className="ds4-note">{L.step1}</div>
                  <div className="ds4-note">{L.step2}</div>
                  <div className="ds4-note">{L.step3}</div>
                </div>
              </DFL.PanelSectionRow>
            </DFL.PanelSection>
          )}
        </>
      )}

      {tab === "library" && (
        <>
          <div className="ds4-status">
            <span className={`ds4-dot ${activeCount > 0 ? "good" : ""}`} />
            <span>
              {!state.scanned || scanning
                ? L.scanningLibrary
                : library.length
                  ? L.totalCompatibleGames(library.length)
                  : L.noCompatibleGames}
            </span>
            {installed.length > 0 && (
              <span className="ds4-ver">{L.installedCount(installed.length, activeCount)}</span>
            )}
          </div>

          {installed.length > 0 && (
            <>
              <div className="ds4-sect">{L.installedSection(installed.length)}</div>
              <DFL.PanelSection>
                {installed.flatMap((g) => [
                  gameRow(g),
                  <DFL.PanelSectionRow key={`c${g.appid}`}>
                    <DFL.Field
                      focusable
                      highlightOnFocus
                      className="ds4-sublink"
                      onActivate={() => {
                        setCheckId(g.appid);
                        navigate("check");
                      }}
                      label={<span className="ds4-sublabel">{L.checkSetupTitle}</span>}
                      childrenLayout="inline"
                      childrenContainerWidth="min"
                      verticalAlignment="center"
                    >
                      <span className="ds4-chev">{"\u203A"}</span>
                    </DFL.Field>
                  </DFL.PanelSectionRow>,
                ])}
              </DFL.PanelSection>
            </>
          )}

          {available.length > 0 && (
            <>
              <div className="ds4-sect">{L.availableSection(available.length)}</div>
              <DFL.PanelSection>
                {installed.length > 0 && !moreOpen ? (
                  <DFL.PanelSectionRow key="games-more">
                    <DFL.Field
                      focusable
                      highlightOnFocus
                      onActivate={() => setMoreOpen(true)}
                      className="ds4-morerow"
                      label={L.moreGamesToggle(false, available.length)}
                      description={L.moreGamesDesc}
                      childrenLayout="inline"
                      childrenContainerWidth="min"
                      verticalAlignment="center"
                    >
                      <span className="ds4-chev">{"\u203A"}</span>
                    </DFL.Field>
                  </DFL.PanelSectionRow>
                ) : (
                  available.map((g) => gameRow(g))
                )}
              </DFL.PanelSection>
            </>
          )}

          {state.scanned && !scanning && !library.length && (
            <DFL.PanelSection>
              <DFL.PanelSectionRow>
                <div className="ds4-card dim">
                  <div className="ds4-note" style={{ marginTop: 0 }}>{L.noneSetUpYet}</div>
                </div>
              </DFL.PanelSectionRow>
            </DFL.PanelSection>
          )}
        </>
      )}

      {tab === "settings" && (
        <>
          <div className="ds4-sect">{L.settingsHeader}</div>
          <DFL.PanelSection>
            <DFL.PanelSectionRow key="set-lang">
              <DFL.DropdownItem
                label={L.languageLabel}
                rgOptions={L.languageOptions.map(([data, label]) => ({ data, label }))}
                selectedOption={settings.language || "auto"}
                onChange={async (o) => take(await setSetting("language", o.data), "settings")}
              />
            </DFL.PanelSectionRow>
            <DFL.PanelSectionRow key="set-toast">
              <DFL.ToggleField
                label={L.sessionToastLabel}
                checked={settings.session_toast}
                onChange={async (on) => take(await setSetting("session_toast", on), "settings")}
              />
            </DFL.PanelSectionRow>
            <DFL.PanelSectionRow key="set-overlay">
              <DFL.ToggleField
                label={L.overlayLabel}
                checked={settings.overlay}
                onChange={async (on) => take(await setSetting("overlay", on), "settings")}
              />
            </DFL.PanelSectionRow>
            {settings.overlay && (
              <DFL.PanelSectionRow key="set-size">
                <DFL.DropdownItem
                  label={L.overlaySizeLabel}
                  rgOptions={L.overlaySizes.map(([data, label]) => ({ data, label }))}
                  selectedOption={overlaySizeVal}
                  onChange={async (o) => take(await setSetting("overlay_size", o.data), "settings")}
                />
              </DFL.PanelSectionRow>
            )}
            {settings.overlay && (
              <DFL.PanelSectionRow key="set-pos">
                <DFL.DropdownItem
                  label={L.overlayPosLabel}
                  rgOptions={L.overlayCorners.map(([data, label]) => ({ data, label }))}
                  selectedOption={settings.overlay_pos}
                  onChange={async (o) => take(await setSetting("overlay_pos", o.data), "settings")}
                />
              </DFL.PanelSectionRow>
            )}
            <DFL.PanelSectionRow key="set-watermark">
              <DFL.ToggleField
                label={L.watermarkLabel}
                checked={settings.watermark}
                onChange={async (on) => take(await setSetting("watermark", on), "settings")}
              />
            </DFL.PanelSectionRow>
            {failed.settings && (
              <DFL.PanelSectionRow key="set-err">
                <div className="ds4-note bad" style={{ padding: "0 14px 6px" }}>
                  {failed.settings}
                </div>
              </DFL.PanelSectionRow>
            )}
          </DFL.PanelSection>

          <div className="ds4-sect">{L.experimentalHeader}</div>
          <DFL.PanelSection>
            <DFL.PanelSectionRow key="set-exp">
              <DFL.ToggleField
                label={L.experimentalToggleLabel}
                description={L.experimentalToggleDesc}
                checked={experimentalOn}
                onChange={async (on) => take(await setSetting("experimental", on), "settings")}
              />
            </DFL.PanelSectionRow>
            {experimentalOn && (
              <DFL.PanelSectionRow key="set-exp-note">
                <div className="ds4-note soft" style={{ padding: "0 14px 6px", marginTop: 0 }}>
                  {L.experimentalSummaryNote}
                </div>
              </DFL.PanelSectionRow>
            )}
          </DFL.PanelSection>

          <div className="ds4-sect">{L.moreHeader}</div>
          <DFL.PanelSection>
            {linkRow(
              updatingComp ? L.updatingComponentsLabel : L.updateComponentsLabel,
              runComponentUpdate,
              L.updateComponentsDesc(
                state.optiscaler,
                state.optipatcher,
                state.unity_bridge_cached ? state.unity_bridge : undefined,
                compatTotal,
                state.compat_date,
              ),
              "",
              "more-update-comp",
            )}
            {compNote && (
              <DFL.PanelSectionRow key="comp-note">
                <div className={`ds4-note ${compNote.ok ? "good" : "bad"}`} style={{ padding: "0 14px 6px" }}>
                  {compNote.text}
                </div>
              </DFL.PanelSectionRow>
            )}
            {linkRow(
              checkingPlugin ? L.checkingPluginUpdateLabel : L.checkPluginUpdateLabel,
              runCheckPluginUpdate,
              L.checkPluginUpdateDesc(state.variant, state.version),
              "",
              "more-check-plugin",
            )}
            {pluginUpdateCard()}
            {linkRow(scanning ? L.rescanningLabel : L.rescanLabel, rescan, undefined, "", "more-rescan")}
            {installed.length > 0 &&
              linkRow(
                busy === -1 && bulk ? L.uninstallingAllLabel(bulk) : L.uninstallAllLabel,
                uninstallAll,
                L.uninstallAllDesc,
                "danger",
                "more-uninstall",
              )}
            {linkRow(L.aboutLabel, () => navigate("about"), L.aboutVersionDesc(state.version, state.variant), "", "more-about")}
          </DFL.PanelSection>
        </>
      )}
    </>,
  );
};

const DeckScaleIcon: React.FC = () => (
  <svg
    xmlns="http://www.w3.org/2000/svg"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth="2"
    strokeLinecap="round"
    strokeLinejoin="round"
    style={{ width: "1em", height: "1em" }}
  >
    <path d="M4 16V8l6-4 6 4" />
    <path d="M13 11l7-7" />
    <path d="M15 4h5v5" />
    <path d="M9 19v-7h5" />
    <path d="M14 19v-7" />
    <path d="M9 15.5h7" />
  </svg>
);

export default definePlugin(() => {
  const watching = new Map<number, ReturnType<typeof setTimeout>>();
  const hinted = new Set<number>();
  const getL = () => stringsFor(resolveLang(lastState?.settings?.language ?? "auto", detectClientLocale()));
  const unwatch = (appid: number) => {
    const t = watching.get(appid);
    if (t !== undefined) window.clearTimeout(t);
    watching.delete(appid);
    hinted.delete(appid);
  };

  const check = (appid: number, name: string, n = 0) => {
    const prev = watching.get(appid);
    if (prev !== undefined) window.clearTimeout(prev);
    watching.set(
      appid,
      window.setTimeout(
        async () => {
          const res = await sessionCheck(appid);
          if (!watching.has(appid) || res.done) {
            unwatch(appid);
            return;
          }
          const L = getL();
          if (res.lite) {
            unwatch(appid);
            notify(L.toastActiveTitle(res.minutes || 0), res.summary || L.toastActiveFallback(name));
            return;
          }
          if (res.hint && !hinted.has(appid)) {
            hinted.add(appid);
            notify(L.toastNotActiveTitle(name), res.hint);
          }
          check(appid, name, n + 1);
        },
        n < 36 ? 5000 : 30000,
      ),
    );
  };

  const games = new Map<number, number>();
  const lifetime = SteamClient.GameSessions.RegisterForAppLifetimeNotifications(async (n) => {
    if (n?.bRunning) {
      const res = await sessionStarted(n.unAppID);
      const id = res.appid ?? n.unAppID;
      games.set(n.unAppID, id);
      if (!res.managed) return;
      let toast = res.session_toast;
      let name = res.name;
      if (toast === undefined) {
        const r = await getState(detectClientLocale());
        if (r.state) lastState = r.state;
        toast = r.state?.settings.session_toast;
        name = r.state?.games.find((g) => g.appid === id)?.name;
      }
      if (!toast) return;
      unwatch(id);
      check(id, name || getL().currentGameFallback);
      return;
    }

    const cachedId = games.get(n.unAppID);
    games.delete(n.unAppID);
    const id =
      cachedId !== undefined && cachedId !== n.unAppID
        ? cachedId
        : ((await resolveRunning(n.unAppID)).appid ?? cachedId ?? n.unAppID);
    unwatch(id);
    note(`game ${id} closed: reading its launch options`);
    const options = await readLaunchOptions(id).catch(() => null);
    const res = await sessionEnded(n.unAppID, options);
    if (!res.managed) return;
    const L = getL();

    const syncSessionLaunchOpts = async (): Promise<boolean> => {
      if (res.launch_options === undefined || res.launch_options === options) {
        return true;
      }
      const saved = await saveLaunchOptions(id, res.launch_options);
      if (!saved.ok) {
        notify(L.toastLaunchSaveFailedTitle, L.steamSaveOptsPending(saved.errorKind));
        return false;
      }
      if (res.pending_confirm) {
        const fin = await confirmLaunchOptions(id, saved.actual ?? res.launch_options);
        if (!fin.ok) {
          notify(L.toastLaunchSaveFailedTitle, fin.error || L.steamSaveOptsPending("mismatch"));
          return false;
        }
      }
      return true;
    };

    try {
      if (res.turned_off) {
        if (await syncSessionLaunchOpts()) {
          notify(L.toastTurnedOffTitle, res.detail ?? L.toastTurnedOffFallback);
        }
      } else if (res.retry) {
        if (await syncSessionLaunchOpts()) {
          notify(L.toastRetryTitle, res.detail ?? L.toastRetryFallback);
        }
      } else {
        const synced = await syncSessionLaunchOpts();
        if (synced && res.verdict && !["lite", "unplayed"].includes(res.verdict)) {
          notify(L.toastSessionInactiveTitle, res.detail ?? L.toastSessionInactiveFallback);
        }
      }
    } finally {
      stateRefreshListeners.forEach((fn) => fn());
    }
  });

  const backendNotice = (title: string, body: string) => notify(title, body);
  addEventListener("game_repaired", backendNotice);
  addEventListener("freeze_report", backendNotice);

  return {
    name: PLUGIN_DISPLAY_NAME,
    titleView: <TitleBar />,
    content: <Content />,
    icon: <DeckScaleIcon />,
    onDismount() {
      off(lifetime);
      removeEventListener("game_repaired", backendNotice);
      removeEventListener("freeze_report", backendNotice);
      [...watching.keys()].forEach(unwatch);
    },
  };
});
