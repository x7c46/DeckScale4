// SPDX-License-Identifier: BSD-3-Clause
// Copyright (c) 2026 Rayekkk
// Copyright (c) 2026 Steam Machine Life (changes)
// Copyright (c) 2026 x7c46 (FSR4Lite On SteamOS: bilingual UI, native Vulkan, real-time status, manual updates)

import * as React from "react";
import * as DFL from "@decky/ui";
import { addEventListener, definePlugin, removeEventListener, toaster, useQuickAccessVisible } from "@decky/api";
import {
  cancelDownload,
  checkPluginUpdate,
  cleanupLegacy,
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
  saveLaunchOptions,
  scanGames,
  sessionCheck,
  sessionEnded,
  sessionStarted,
  setNonLinear,
  setSetting,
  setSharpness,
  updateComponents,
} from "./api";
import { CheckPage } from "./CheckPage";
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
  RpcBase,
} from "./types";

const colors = { error: "#ff9ca6" };
const SHARPNESS_START = 0.3;
const MB = (b: number) => `${(b / 2 ** 20).toFixed(b < 10 * 2 ** 20 ? 1 : 0)} MB`;
let lastState: AppState | null = null;
const GAMES_OPEN = "fsr4lite.gamesOpen";

const readGamesOpen = (): boolean => {
  try {
    return window.localStorage?.getItem(GAMES_OPEN) !== "0";
  } catch {
    return true;
  }
};
const writeGamesOpen = (open: boolean): void => {
  try {
    window.localStorage?.setItem(GAMES_OPEN, open ? "1" : "0");
  } catch {
    /* ignore */
  }
};

const infoRow = (label: string, description: string) => (
  <DFL.PanelSectionRow key={label}>
    <DFL.Field focusable className="sml-inforow" label={label} description={description} />
  </DFL.PanelSectionRow>
);

const ActionButton: React.FC<React.ComponentProps<typeof DFL.ButtonItem>> = (props) => (
  <DFL.ButtonItem {...props} layout="below" childrenContainerWidth="max" />
);

function PageHeader({
  title,
  back,
  onBack,
  focus = false,
}: {
  title: string;
  back: string;
  onBack: () => void;
  focus?: boolean;
}) {
  const ref = React.useRef<HTMLDivElement>(null);
  React.useEffect(() => {
    if (focus) ref.current?.querySelector<HTMLButtonElement>("button")?.focus();
  }, []);
  return (
    <div className="sml-pagebar" ref={ref}>
      <DFL.DialogButton className="sml-backbtn" onGamepadFocus={keepInView} onClick={onBack}>
        {"\u2039 "}
        {back}
      </DFL.DialogButton>
      <span className="sml-pagetitle">{title}</span>
    </div>
  );
}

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

const listed = (g: GameView) => g.upscalers.length > 0 || g.installed;

function chipFor(g: GameView, L: Strings): [string, string] {
  if (!g.installed) return ["", ""];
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
  <div className={`sml-live ${tone}`}>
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
      <span className={`sml-dot ${tone}${tone === "good" ? " live" : ""}`} />
    )}
    {label}
  </div>
);

const rowChip = (g: GameView, live: LiveStatus | null, L: Strings): [string, string] =>
  (g.installed && live?.appid === g.appid ? livePill(live.status, L) : null) ?? chipFor(g, L);

const Content: React.FC = () => {
  const visible = useQuickAccessVisible();
  const [state, setStateRaw] = React.useState<AppState | null>(lastState);
  const [busy, setBusy] = React.useState<number | null>(null);
  const [scanning, setScanning] = React.useState(false);
  const [bulk, setBulk] = React.useState("");
  const [error, setError] = React.useState("");
  const [failed, setFailed] = React.useState<Record<string | number, string>>({});
  const [page, setPage] = React.useState<"check" | "about" | null>(null);
  const [checkId, setCheckId] = React.useState<number | null>(null);
  const [open, setOpen] = React.useState<Record<string, boolean>>({});
  const [live, setLive] = React.useState<LiveStatus | null>(null);
  // Manual updates state (strictly on-demand, zero background polling)
  const [updatingComp, setUpdatingComp] = React.useState(false);
  const [compNote, setCompNote] = React.useState<{ ok: boolean; text: string } | null>(null);
  const [checkingPlugin, setCheckingPlugin] = React.useState(false);
  const [pluginUpdate, setPluginUpdate] = React.useState<PluginUpdateView | null>(null);
  const [downloadingPlugin, setDownloadingPlugin] = React.useState(false);
  const [pluginSaved, setPluginSaved] = React.useState<PluginDownloadResult | null>(null);

  const clientLocale = React.useMemo(() => detectClientLocale(), []);
  const lang = resolveLang(state?.settings?.language ?? "auto", clientLocale);
  const L = stringsFor(lang);

  const steamAppid = Number(DFL.Router.MainRunningApp?.appid ?? NaN);
  const [alias, setAlias] = React.useState<Record<number, number>>({});
  const runningAppid = alias[steamAppid] ?? steamAppid;

  // Real-time status polling while menu is open: 3s for active/paused/starting/inactive (O(1) cached backend), 15s when restart needed.
  React.useEffect(() => {
    if (!visible || !Number.isFinite(runningAppid)) return;
    let stop = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const tick = async () => {
      const r = await liveStatus(runningAppid);
      if (stop) return;
      if (r.ok && r.status) {
        setLive({ appid: runningAppid, status: r.status, detail: r.detail ?? "" });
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

  const flip = (k: string) => setOpen((o) => ({ ...o, [k]: !o[k] }));
  const [gamesOpen, setGamesOpen] = React.useState(readGamesOpen);
  const toggleGames = () =>
    setGamesOpen((v) => {
      writeGamesOpen(!v);
      return !v;
    });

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
    if (state?.download.state !== "running") return;
    let stop = false;
    const t = window.setInterval(async () => {
      const r = await downloadProgress();
      if (stop || !r.ok || !r.download) return;
      if (lastState) setState({ ...lastState, download: r.download, assets_ready: !!r.assets_ready });
      if (r.download.state !== "running") refresh();
    }, 400);
    return () => {
      stop = true;
      window.clearInterval(t);
    };
  }, [state?.download.state, refresh, setState]);

  const apply = async (game: GameView, on: boolean): Promise<boolean> => {
    let current: string;
    try {
      current = await readLaunchOptions(game.appid);
    } catch {
      setFailed((f) => ({ ...f, [game.appid]: L.steamLaunchOptsFail }));
      return false;
    }
    const r = take(await (on ? enableGame(game.appid, current) : disableGame(game.appid, current)), game.appid);
    if (r.ok && r.launch_options !== undefined && r.launch_options !== current) {
      if (!(await saveLaunchOptions(game.appid, r.launch_options))) {
        setFailed((f) => ({ ...f, [game.appid]: L.steamSaveOptsFail }));
        return false;
      }
    }
    return r.ok;
  };

  const toggle = async (game: GameView, on: boolean) => {
    if (busy !== null) return;
    setBusy(game.appid);
    await apply(game, on);
    setBusy(null);
  };

  const removeOld = async (game: GameView) => {
    if (busy !== null) return;
    setBusy(game.appid);
    const r = take(await removeManual(game.appid), game.appid);
    setBusy(null);
    if (r.ok) notify(PLUGIN_DISPLAY_NAME, L.removedOldToast(game.name));
  };

  const uninstallAll = async () => {
    if (busy !== null || !state) return;
    const list = state.games.filter((g) => g.installed);
    setBusy(-1);
    let n = 0;
    let incomplete = false;
    for (const g of list) {
      setBulk(`${++n}/${list.length}`);
      if (!(await apply(g, false))) incomplete = true;
    }
    setBulk("");
    setBusy(null);
    notify(PLUGIN_DISPLAY_NAME, incomplete ? L.uninstallAllIncompleteToast : L.uninstallAllDoneToast(n));
  };

  const cleanLegacy = async () => {
    if (busy !== null || !state) return;
    setBusy(-1);
    for (const appid of state.legacy) {
      const current = await readLaunchOptions(appid).catch(() => null);
      if (current === null) continue;
      const r = take(await cleanupLegacy(appid, current));
      if (r.ok && r.launch_options !== undefined && r.launch_options !== current) {
        await saveLaunchOptions(appid, r.launch_options);
      }
    }
    setBusy(null);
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
      notify(PLUGIN_DISPLAY_NAME, L.pluginDownloadedNote(r.path.replace(/^\/home\/[^/]+/, "~"), !!r.reused));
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
      take(await setSharpness(g.appid, value), g.appid);
      setSharpMoving((m) => (m && m.appid === g.appid && m.value === value ? null : m));
    }, wait);
  };

  const restartNow = (g: GameView) =>
    confirmAction(L.restartConfirmTitle(g.name), L.restartConfirmDesc, L.restartConfirmOk, L.cancel, async () => {
      setRestarting(true);
      note(`Restart now: closing ${g.appid}`);
      const ok = await restartGame(g.appid, () => !!DFL.Router.MainRunningApp);
      note(ok ? `Restart now: started ${g.appid} again` : `Restart now: ${g.appid} didn't close`);
      setRestarting(false);
      if (!ok) notify(PLUGIN_DISPLAY_NAME, L.restartFailedToast(g.name));
    });

  const navigate = (next: "check" | "about" | null) => setPage(next);
  const wrap = (body: React.ReactNode) => (
    <div className="sml-root" lang={L.langAttr} ref={rootRef} onFocus={onFocusReveal}>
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
        <PageHeader title={L.checkSetupTitle} back={L.back} onBack={() => navigate(null)} focus={visible} />
        <CheckPage
          appid={checkId}
          L={L}
          onFix={async () => {
            if (!g || busy !== null) return;
            setBusy(g.appid);
            if (g.installed) await apply(g, false);
            await apply({ ...g, installed: false }, true);
            setBusy(null);
          }}
        />
      </DFL.Focusable>,
    );
  }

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
        <PageHeader title={L.aboutTitle} back={L.back} onBack={() => navigate(null)} focus={visible} />
        <DFL.PanelSection>
          <DFL.PanelSectionRow>
            <div className="sml-now good sml-aboutcard">
              <div className="sml-nowtop">
                <span className="sml-eyebrow">{L.aboutEyebrow(state.variant)}</span>
                <span className="sml-state good">{`v${state.version}`}</span>
              </div>
              <div className="sml-nowtitle">{PLUGIN_DISPLAY_NAME}</div>
              <div className="sml-note">{L.aboutSummary}</div>
              <div className="sml-note soft">
                {[state.optiscaler, state.native_vk_ready ? "fsr4up-vk 4.1.2" : "Proton Lite", "REFramework 01481"]
                  .filter(Boolean)
                  .join(" · ")}
              </div>
            </div>
          </DFL.PanelSectionRow>
        </DFL.PanelSection>
        <div className="sml-sect">{L.creditsHeader}</div>
        <DFL.PanelSection>
          {infoRow("OptiScaler", L.creditOptiScaler(state.optiscaler))}
          {infoRow(L.creditFsr4upTitle, L.creditFsr4upDesc)}
          {infoRow(L.creditFsr4ModelTitle, L.creditFsr4ModelDesc)}
          {infoRow(L.creditRefTitle, L.creditRefDesc)}
          {infoRow(L.creditOpTitle, L.creditOpDesc(state.optipatcher))}
          {infoRow(L.creditCompatTitle, L.creditCompatDesc(state.compat_count, state.compat_date, state.compat_rules))}
          {infoRow(L.creditUpstreamTitle, L.creditUpstreamDesc)}
          {infoRow(L.creditLicenseTitle, L.creditLicenseDesc)}
        </DFL.PanelSection>
      </DFL.Focusable>,
    );
  }

  const settings = state.settings;
  const dl = state.download;
  const installed = state.games.filter((g) => g.installed);
  const library = state.games.filter(listed);
  const running = DFL.Router.MainRunningApp;
  const current = running ? state.games.find((g) => g.appid === runningAppid) : undefined;
  const activeCount = state.games.filter((g) => g.installed && g.verdict === "lite").length;

  const sharpnessRows = (g: GameView) => {
    const moving = sharpMoving?.appid === g.appid ? sharpMoving.value : undefined;
    const value = moving ?? g.sharpness ?? null;
    const showNl = Boolean(g.fsr4_nl || g.non_linear);
    const nlMode = g.fsr4_nl || "auto";
    const nlModeLabel = nlMode === "srgb" ? "sRGB" : nlMode === "pq" ? "PQ" : "Color Space";
    const nlKey = nlMode === "srgb" ? "FsrNonLinearSRGB" : nlMode === "pq" ? "FsrNonLinearPQ" : "FsrNonLinearColorSpace";
    return (
      <DFL.PanelSection>
        <DFL.PanelSectionRow key="sharp-toggle">
          <DFL.ToggleField
            label={L.customSharpness}
            checked={value !== null}
            description={value === null ? L.sharpnessOffDesc : L.sharpnessOnDesc}
            onChange={(on) => sharpen(g, on ? SHARPNESS_START : null)}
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
              valueSuffix="%"
              onChange={(v) => sharpen(g, v / 100, 400)}
            />
          </DFL.PanelSectionRow>
        )}
        {showNl && (
          <DFL.PanelSectionRow key="nl-toggle">
            <DFL.ToggleField
              label={L.nonLinearLabel(nlModeLabel)}
              checked={!!g.non_linear}
              description={g.non_linear ? L.nonLinearOnDesc(nlKey) : L.nonLinearOffDesc}
              onChange={async (on) => take(await setNonLinear(g.appid, on), g.appid)}
            />
          </DFL.PanelSectionRow>
        )}
      </DFL.PanelSection>
    );
  };

  const gameCard = () => {
    const head = (title: string, pill: [string, string] | null, dim = false) => (
      <>
        <div className="sml-nowtop">
          <span className="sml-eyebrow">{L.nowPlaying}</span>
          {pill && <StatusPill tone={pill[0]} label={pill[1]} isRestart={pill[1] === L.pillRestart} />}
        </div>
        <div className={`sml-nowtitle${dim ? " dim" : ""}`}>{title}</div>
      </>
    );

    if (!running) {
      return (
        <div className="sml-now">
          {head(L.noGameRunning, null, true)}
          <div className="sml-note">{L.noGameRunningNote}</div>
        </div>
      );
    }
    if (!current && !scanning && state.linux?.includes(runningAppid)) {
      return (
        <div className="sml-now warn">
          {head(running.display_name, ["warn", L.pillLinuxNative])}
          <div className="sml-note">{state.linux_note}</div>
        </div>
      );
    }
    if (!current) {
      return (
        <div className="sml-now">
          {head(running.display_name, scanning ? ["", L.pillScanning] : ["", L.pillNotFound])}
          <div className="sml-note">{scanning ? L.scanningGameNote : L.notFoundGameNote}</div>
        </div>
      );
    }

    const now = live && live.appid === current.appid ? live : null;
    const liteMissingNative = !!current.native_vk && !current.native_ready && !current.installed && !current.broken;
    const blocked =
      (!!(current.anticheat || current.broken) && !current.installed) ||
      (current.manual_optiscaler && !current.installed);
    const pill: [string, string] | null =
      current.anticheat && !current.installed
        ? ["bad", L.pillBlocked]
        : current.broken && !current.installed
          ? [current.native_vk ? "warn" : "bad", current.native_vk ? L.pillUnsupported : L.pillBlocked]
          : liteMissingNative
            ? ["warn", L.pillLiteEdition]
            : current.installed
              ? (livePill(now?.status, L) ?? chipFor(current, L))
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
              : current.installed && now?.detail
                ? now.detail
                : current.installed && current.detail
                  ? current.detail
                  : current.turned_off
                    ? current.turned_off
                    : current.native_vk
                      ? current.install_tip || current.tip || L.defaultNativeInstallTip
                      : L.defaultProtonInstallTip(pickText(current.upscalers, L));

    const meta = [
      ...(current.upscalers.length ? current.upscalers : [L.noStandaloneDll]),
      ...(current.installed && current.proxy
        ? [`${current.native_vk ? L.metaMethod : L.metaProxy}: ${current.proxy}`]
        : []),
    ].join(" · ");

    const canInstall = current.native_vk ? !!current.native_ready : !!state.assets_ready;
    const showTip = !blocked && !liteMissingNative && current.tip && (!current.native_vk || current.installed);
    const compatIsWarn =
      current.compat.startsWith("OptiScaler 社区") || current.compat.startsWith("OptiScaler community");

    return (
      <div className={`sml-now ${pill?.[0] ?? ""}`}>
        {head(current.name, pill && pill[1] ? pill : null)}
        <div className="sml-nowmeta">
          {current.anticheat
            ? L.antiCheatBlockedMeta(current.anticheat)
            : current.broken && !current.installed
              ? current.native_vk
                ? L.unsupportedNativeMeta
                : L.incompatibleMeta
              : meta}
        </div>
        {!blocked && (
          <DFL.DialogButton
            onGamepadFocus={keepInView}
            className={`sml-primary${current.installed ? " quiet" : ""}`}
            disabled={!current.installed && !canInstall}
            onClick={() => toggle(current, !current.installed)}
          >
            {busy === current.appid ? L.working : current.installed ? L.uninstallBtn : L.installBtn}
          </DFL.DialogButton>
        )}
        {current.manual_optiscaler && !current.installed && (
          <DFL.DialogButton
            onGamepadFocus={keepInView}
            className={`sml-primary${blocked ? "" : " next"}`}
            onClick={() => removeOld(current)}
          >
            {busy === current.appid ? L.working : L.removeOldOptiBtn}
          </DFL.DialogButton>
        )}
        {current.installed && now?.status === "restart" && (
          <DFL.DialogButton
            onGamepadFocus={keepInView}
            className={`sml-primary${blocked ? "" : " next"}`}
            onClick={() => restartNow(current)}
          >
            {restarting ? L.restartingBtn : L.restartNowBtn}
          </DFL.DialogButton>
        )}
        {failed[current.appid] && <div className="sml-note bad">{failed[current.appid]}</div>}
        <div
          className={`sml-note${now?.status === "inactive" || (!current.installed && current.turned_off) ? " bad" : ""}`}
        >
          {noteText}
        </div>
        {showTip && <div className="sml-note soft">{current.tip}</div>}
        {current.compat && <div className={`sml-note soft${compatIsWarn ? " bad" : ""}`}>{current.compat}</div>}
        {current.installed && (
          <DFL.DialogButton
            onGamepadFocus={keepInView}
            className="sml-textbtn"
            onClick={() => {
              setCheckId(current.appid);
              navigate("check");
            }}
          >
            {L.checkSetupLink}
          </DFL.DialogButton>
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
        className="sml-linkrow"
        label={<span className={`sml-linklabel ${tone}`}>{label}</span>}
        description={description}
        childrenLayout="inline"
        childrenContainerWidth="min"
        verticalAlignment="center"
      >
        <span className="sml-chev">{"\u203A"}</span>
      </DFL.Field>
    </DFL.PanelSectionRow>
  );

  const gameRow = (g: GameView) => {
    const [tone, label] = rowChip(g, running && live?.appid === runningAppid ? live : null, L);
    const extra = [...g.upscalers, ...(g.nonsteam ? [L.nonSteamTag] : [])].join(" · ");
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
            className="sml-gameoff"
            label={
              <span className="sml-gamerow">
                <span>{g.name}</span>
              </span>
            }
            description={
              <span className={`sml-gamesub${g.anticheat || g.broken || g.turned_off ? " bad" : ""}`}>{subText}</span>
            }
          />
        </DFL.PanelSectionRow>
      );
    }
    return (
      <DFL.PanelSectionRow key={`r${g.appid}`}>
        <DFL.ToggleField
          label={
            <span className="sml-gamerow">
              <span>{g.name}</span>
            </span>
          }
          description={
            <>
              <span className="sml-gamesub">
                <span className={`sml-state ${tone}`}>{label}</span>
                {extra && <span className="sml-extra">{extra}</span>}
              </span>
              {failure(failed[g.appid])}
            </>
          }
          checked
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
          <div className="sml-note bad" style={{ padding: "0 14px 6px" }}>
            {pluginUpdate.error || L.unknownError}
          </div>
        </DFL.PanelSectionRow>
      );
    }
    if (!pluginUpdate.update_available) {
      return (
        <DFL.PanelSectionRow key="pu-same">
          <div className="sml-note good" style={{ padding: "0 14px 6px" }}>
            {pluginUpdate.message || L.pluginUpToDate(state.variant, state.version)}
          </div>
        </DFL.PanelSectionRow>
      );
    }
    const ver = pluginUpdate.latest_version || "";
    return (
      <DFL.PanelSectionRow key="pu-new">
        <div className="sml-card">
          <div className="sml-cardlabel">{L.pluginUpdateFoundTitle(ver, state.variant)}</div>
          {pluginUpdate.release_notes && (
            <ReleaseNotesBox raw={pluginUpdate.release_notes} lang={lang} L={L} onFocus={keepInView} />
          )}
          {pluginUpdate.download_available ? (
            <DFL.DialogButton
              onGamepadFocus={keepInView}
              className="sml-primary"
              disabled={downloadingPlugin}
              onClick={() => runDownloadPluginUpdate(ver)}
            >
              {downloadingPlugin
                ? L.downloadingPluginUpdateBtn
                : L.downloadPluginUpdateBtn(ver, MB(pluginUpdate.size || 0))}
            </DFL.DialogButton>
          ) : (
            <div className="sml-note">{pluginUpdate.message}</div>
          )}
          {pluginSaved && (
            <div className={`sml-note ${pluginSaved.ok ? "good" : "bad"}`}>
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

  return wrap(
    <>
      <div className="sml-status">
        <span className={`sml-dot ${state.assets_ready ? "good" : "warn"}`} />
        <span>{state.assets_ready ? L.ready : L.needsSetup}</span>
        {activeCount > 0 && <span className="sml-statusn">{L.activeCountSuffix(activeCount)}</span>}
        <span className="sml-ver">
          {`v${state.version} · ${L.editionBadge(state.variant)}`}
        </span>
      </div>

      {state.legacy.length > 0 && (
        <DFL.PanelSection>
          <DFL.PanelSectionRow>
            <div className="sml-card">
              <div className="sml-cardlabel">{L.beforeStart}</div>
              <div className="sml-game">{L.cleanLegacyTitle}</div>
              <div className="sml-note" style={{ marginBottom: 10 }}>
                {L.cleanLegacyDesc(state.legacy.length)}
              </div>
              <DFL.DialogButton onGamepadFocus={keepInView} className="sml-primary" onClick={cleanLegacy}>
                {busy === -1 ? L.cleaning : L.cleanNow}
              </DFL.DialogButton>
            </div>
          </DFL.PanelSectionRow>
        </DFL.PanelSection>
      )}

      {!state.assets_ready && (
        <DFL.PanelSection>
          <DFL.PanelSectionRow>
            <div className="sml-card">
              <div className="sml-cardlabel">{L.firstSetup}</div>
              <div className="sml-game">
                {dl.state === "running" ? L.downloadingTitle(MB(dl.done), MB(dl.total)) : L.downloadTitle}
              </div>
              <div className="sml-note" style={{ marginBottom: 10 }}>
                {L.downloadDesc(MB(dl.total))}
              </div>
              {dl.state === "running" ? (
                <DFL.DialogButton
                  onGamepadFocus={keepInView}
                  className="sml-primary quiet"
                  onClick={async () => take(await cancelDownload())}
                >
                  {L.cancelDownload}
                </DFL.DialogButton>
              ) : (
                <DFL.DialogButton
                  onGamepadFocus={keepInView}
                  className="sml-primary"
                  onClick={async () => take(await downloadAssets(), "download")}
                >
                  {L.acceptAndDownload}
                </DFL.DialogButton>
              )}
              {dl.state === "error" && <div className="sml-note bad">{L.lastDownloadFailed(dl.error)}</div>}
            </div>
          </DFL.PanelSectionRow>
        </DFL.PanelSection>
      )}

      <DFL.PanelSection>
        <DFL.PanelSectionRow>{gameCard()}</DFL.PanelSectionRow>
      </DFL.PanelSection>

      {current?.installed && !current.native_vk && sharpnessRows(current)}

      {state.assets_ready && installed.length === 0 && (
        <DFL.PanelSection>
          <DFL.PanelSectionRow>
            <div className="sml-card sml-howto">
              <div className="sml-cardlabel">{L.howToUse}</div>
              <div className="sml-note">{L.step1}</div>
              <div className="sml-note">{L.step2}</div>
              <div className="sml-note">{L.step3}</div>
            </div>
          </DFL.PanelSectionRow>
        </DFL.PanelSection>
      )}

      <DFL.PanelSection>
        <DFL.PanelSectionRow key="games-hdr">
          <DFL.Field
            focusable
            highlightOnFocus
            onActivate={toggleGames}
            className="sml-hdrrow"
            label={
              <span className="sml-hdr inrow">
                <span>{L.yourGames}</span>
                <span className={`sml-count ${activeCount ? "good" : ""}`}>
                  {L.installedCount(installed.length, activeCount)}
                </span>
              </span>
            }
            description={
              !state.scanned || scanning
                ? L.scanningLibrary
                : !library.length
                  ? L.noCompatibleGames
                  : !gamesOpen
                    ? L.totalCompatibleGames(library.length)
                    : installed.length
                      ? undefined
                      : L.noneSetUpYet
            }
            childrenLayout="inline"
            childrenContainerWidth="min"
            verticalAlignment="center"
          >
            <span className="sml-chev" style={{ transform: gamesOpen ? "rotate(90deg)" : "none" }}>
              {"\u203A"}
            </span>
          </DFL.Field>
        </DFL.PanelSectionRow>

        {gamesOpen &&
          installed.flatMap((g) => [
            gameRow(g),
            <DFL.PanelSectionRow key={`c${g.appid}`}>
              <DFL.Field
                focusable
                highlightOnFocus
                className="sml-sublink"
                onActivate={() => {
                  setCheckId(g.appid);
                  navigate("check");
                }}
                label={<span className="sml-sublabel">{L.checkSetupTitle}</span>}
                childrenLayout="inline"
                childrenContainerWidth="min"
                verticalAlignment="center"
              >
                <span className="sml-chev">{"\u203A"}</span>
              </DFL.Field>
            </DFL.PanelSectionRow>,
          ])}

        {gamesOpen && library.length > installed.length && (
          <DFL.PanelSectionRow key="games-more">
            <DFL.Field
              focusable
              highlightOnFocus
              onActivate={() => flip("games")}
              className="sml-morerow"
              label={L.moreGamesToggle(!!open.games, library.length - installed.length)}
              description={open.games ? L.moreGamesDesc : undefined}
              childrenLayout="inline"
              childrenContainerWidth="min"
              verticalAlignment="center"
            >
              <span className="sml-chev" style={{ transform: open.games ? "rotate(90deg)" : "none" }}>
                {"\u203A"}
              </span>
            </DFL.Field>
          </DFL.PanelSectionRow>
        )}

        {gamesOpen && open.games && library.filter((g) => !g.installed).map((g) => gameRow(g))}
      </DFL.PanelSection>

      <div className="sml-sect">{L.settingsHeader}</div>
      <DFL.PanelSection>
        <DFL.PanelSectionRow key="set-lang">
          <DFL.DropdownItem
            label={L.languageLabel}
            description={L.languageDesc}
            rgOptions={L.languageOptions.map(([data, label]) => ({ data, label }))}
            selectedOption={settings.language || "auto"}
            onChange={async (o) => take(await setSetting("language", o.data))}
          />
        </DFL.PanelSectionRow>
        <DFL.PanelSectionRow key="set-toast">
          <DFL.ToggleField
            label={L.sessionToastLabel}
            description={L.sessionToastDesc}
            checked={settings.session_toast}
            onChange={async (on) => take(await setSetting("session_toast", on))}
          />
        </DFL.PanelSectionRow>
        <DFL.PanelSectionRow key="set-overlay">
          <DFL.ToggleField
            label={L.overlayLabel}
            description={L.overlayDesc}
            checked={settings.overlay}
            onChange={async (on) => take(await setSetting("overlay", on))}
          />
        </DFL.PanelSectionRow>
        {settings.overlay && (
          <DFL.PanelSectionRow key="set-size">
            <DFL.DropdownItem
              label={L.overlaySizeLabel}
              description={L.overlaySizeDesc}
              rgOptions={L.overlaySizes.map(([data, label]) => ({ data, label }))}
              selectedOption={settings.overlay_size}
              onChange={async (o) => take(await setSetting("overlay_size", o.data))}
            />
          </DFL.PanelSectionRow>
        )}
        {settings.overlay && (
          <DFL.PanelSectionRow key="set-pos">
            <DFL.DropdownItem
              label={L.overlayPosLabel}
              rgOptions={L.overlayCorners.map(([data, label]) => ({ data, label }))}
              selectedOption={settings.overlay_pos}
              onChange={async (o) => take(await setSetting("overlay_pos", o.data))}
            />
          </DFL.PanelSectionRow>
        )}
        <DFL.PanelSectionRow key="set-watermark">
          <DFL.ToggleField
            label={L.watermarkLabel}
            description={L.watermarkDesc}
            checked={settings.watermark}
            onChange={async (on) => take(await setSetting("watermark", on))}
          />
        </DFL.PanelSectionRow>
      </DFL.PanelSection>

      <div className="sml-sect">{L.moreHeader}</div>
      <DFL.PanelSection>
        {linkRow(
          updatingComp ? L.updatingComponentsLabel : L.updateComponentsLabel,
          runComponentUpdate,
          L.updateComponentsDesc(state.optiscaler, state.optipatcher, state.compat_count, state.compat_date),
          "",
          "more-update-comp",
        )}
        {compNote && (
          <DFL.PanelSectionRow key="comp-note">
            <div className={`sml-note ${compNote.ok ? "good" : "bad"}`} style={{ padding: "0 14px 6px" }}>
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
    </>,
  );
};

const Fsr4Icon: React.FC = () => (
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
    <rect x="2.5" y="2.5" width="19" height="19" rx="4.5" />
    <path d="M14.5 6.5 8 14.5h9" />
    <path d="M14.5 6.5v11" />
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

  const check = (appid: number, name: string, n = 0) =>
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
            notify(L.toastActiveTitle(name, res.minutes || 0), res.summary || L.toastActiveFallback(name));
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
      check(id, name || getL().currentGameFallback);
      return;
    }

    const id = games.get(n.unAppID) ?? (await resolveRunning(n.unAppID)).appid ?? n.unAppID;
    games.delete(n.unAppID);
    unwatch(id);
    note(`game ${id} closed: reading its launch options`);
    const options = await readLaunchOptions(id).catch(() => null);
    const res = await sessionEnded(n.unAppID, options);
    if (!res.managed) return;
    const L = getL();
    if (res.turned_off && res.launch_options !== undefined) {
      await saveLaunchOptions(id, res.launch_options);
      notify(L.toastTurnedOffTitle, res.detail ?? L.toastTurnedOffFallback);
    } else if (res.retry && res.launch_options !== undefined) {
      await saveLaunchOptions(id, res.launch_options);
      notify(L.toastRetryTitle, res.detail ?? L.toastRetryFallback);
    } else if (res.verdict && !["lite", "unplayed"].includes(res.verdict)) {
      notify(L.toastSessionInactiveTitle, res.detail ?? L.toastSessionInactiveFallback);
    }
  });

  const backendNotice = (title: string, body: string) => notify(title, body);
  addEventListener("game_repaired", backendNotice);
  addEventListener("freeze_report", backendNotice);

  return {
    name: PLUGIN_DISPLAY_NAME,
    titleView: <div className={DFL.staticClasses.Title}>{PLUGIN_DISPLAY_NAME}</div>,
    content: <Content />,
    icon: <Fsr4Icon />,
    onDismount() {
      off(lifetime);
      removeEventListener("game_repaired", backendNotice);
      removeEventListener("freeze_report", backendNotice);
      [...watching.keys()].forEach(unwatch);
    },
  };
});
