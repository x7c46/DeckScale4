// SPDX-License-Identifier: BSD-3-Clause
// Copyright (c) 2026 Rayekkk
// Copyright (c) 2026 Steam Machine Life (changes)
// Copyright (c) 2026 x7c46 (DeckScale 4: Unity Bridge, telemetry, manual updates & i18n)

import { callable } from "@decky/api";
import type {
  ComponentUpdateResult,
  DiagReport,
  DownloadState,
  LiveTelemetry,
  PluginDownloadResult,
  PluginUpdateView,
  RpcBase,
} from "./types";

export function errorText(e: unknown, fallback = "Unknown error"): string {
  const text =
    e === undefined || e === null
      ? ""
      : typeof e !== "object"
        ? String(e)
        : "message" in e
          ? String((e as { message?: unknown }).message)
          : "";
  return text.trim() || fallback;
}

export function settle<R extends RpcBase>(call: Promise<R>): Promise<R> {
  return call.then(
    (r) => (r && typeof r === "object" ? r : ({ ok: false, error: "Backend returned no response." } as R)),
    (e) => ({ ok: false, error: errorText(e) }) as R,
  );
}

function rpc<Args extends unknown[], R extends RpcBase>(name: string) {
  const call = callable<Args, R>(name);
  return (...args: Args) => settle(call(...args));
}

export const getState = rpc<[client_locale?: string], RpcBase>("get_state");
export const scanGames = rpc<[], RpcBase>("scan_games");
export const downloadAssets = rpc<[], RpcBase>("download_assets");
export const downloadProgress = rpc<[], RpcBase & { download?: DownloadState; assets_ready?: boolean }>("download_progress");
export const cancelDownload = rpc<[], RpcBase>("cancel_download");
export const enableGame = rpc<[number, string], RpcBase & { launch_options?: string; pending_confirm?: boolean }>("enable_game");
export const disableGame = rpc<[number, string], RpcBase & { launch_options?: string; pending_confirm?: boolean }>("disable_game");
export const confirmDisableGame = rpc<[number, string], RpcBase>("confirm_disable_game");
export const retryLaunchSync = rpc<[number, string], RpcBase & { launch_options?: string; pending_confirm?: boolean }>("retry_launch_sync");
export const confirmLaunchOptions = rpc<[number, string], RpcBase>("confirm_launch_options");
export const cleanupLegacy = rpc<
  [number, string],
  RpcBase & {
    launch_options?: string;
    kept?: string[];
    conflicts?: string[];
    status?: string;
    unresolved?: boolean;
    message?: string;
    pending_confirm?: boolean;
  }
>("cleanup_legacy");
export const confirmCleanupLegacy = rpc<[number, string], RpcBase>("confirm_cleanup_legacy");
export const removeManual = rpc<[number], RpcBase & { moved?: string[]; backup?: string }>("remove_manual");
export const setSetting = rpc<[string, unknown], RpcBase>("set_setting");
export const setSharpness = rpc<[number, number | null], RpcBase>("set_sharpness");
export const setNonLinear = rpc<[number, boolean], RpcBase>("set_non_linear");
export const setUeDx11Fix = rpc<[number, boolean], RpcBase>("set_ue_dx11_fix");
export const setOverlayMenu = rpc<[number, boolean], RpcBase>("set_overlay_menu");
export const setUnityBridge = rpc<[number, boolean], RpcBase>("set_unity_bridge");
export const setUnityForceTaa = rpc<[number, boolean], RpcBase>("set_unity_force_taa");
export const setLaunchArg = rpc<[number, string, boolean, string], RpcBase & { launch_options?: string; pending_confirm?: boolean }>("set_launch_arg");
export const setTargetExe = rpc<[number, string, string], RpcBase & { launch_options?: string; pending_confirm?: boolean }>("set_target_exe");
export const note = rpc<[string], RpcBase>("note");
export const resolveRunning = rpc<[number], RpcBase & { appid?: number }>("resolve_running");
export const diagnose = rpc<[number], RpcBase & { report?: DiagReport }>("diagnose");
export const saveReport = rpc<[number], RpcBase & { saved?: string }>("save_report");
export const sessionStarted = rpc<[number], RpcBase & { managed?: boolean; appid?: number; name?: string; session_toast?: boolean }>("session_started");
export const liveStatus = rpc<[number], RpcBase & { status?: string; detail?: string; telemetry?: LiveTelemetry | null }>("live_status");
export const sessionCheck = rpc<[number], RpcBase & { lite?: boolean; done?: boolean; summary?: string; minutes?: number; hint?: string }>("session_check");
export const sessionEnded = rpc<[number, string | null], RpcBase & { managed?: boolean; verdict?: string; detail?: string; turned_off?: boolean; retry?: string; launch_options?: string; pending_confirm?: boolean }>("session_ended");
export const checkPluginUpdate = rpc<[], PluginUpdateView>("check_plugin_update");
export const downloadPluginUpdate = rpc<[string], PluginDownloadResult>("download_plugin_update");
export const updateComponents = rpc<[], ComponentUpdateResult>("update_components");

export function off(u: unknown): void {
  if (typeof u === "function") (u as () => void)();
  else (u as { unregister?: () => void } | null | undefined)?.unregister?.();
}

export function readLaunchOptions(appid: number, expected?: string): Promise<string> {
  return new Promise((resolve, reject) => {
    let done = false;
    let last: string | undefined;
    let settleTimer: ReturnType<typeof setTimeout> | undefined;
    let reg: unknown;
    const finish = () => {
      if (done) return;
      done = true;
      clearTimeout(timer);
      if (settleTimer !== undefined) clearTimeout(settleTimer);
      setTimeout(() => off(reg), 0);
      if (last === undefined) reject(new Error("Steam did not return launch options"));
      else resolve(last);
    };
    const timer = setTimeout(finish, 3000);
    try {
      reg = SteamClient.Apps.RegisterForAppDetails(appid, (details) => {
        if (done) return;
        last = details?.strLaunchOptions ?? "";
        const matched =
          expected === undefined || last === expected || (!last.trim() && !expected.trim());
        if (matched) finish();
        else if (settleTimer === undefined) settleTimer = setTimeout(finish, 1000);
      });
    } catch (err) {
      done = true;
      clearTimeout(timer);
      if (settleTimer !== undefined) clearTimeout(settleTimer);
      reject(err instanceof Error ? err : new Error("Steam did not return launch options"));
    }
  });
}

export interface SaveLaunchResult {
  ok: boolean;
  actual: string | null;
  errorKind?: "set_failed" | "timeout" | "mismatch";
}

export async function saveLaunchOptions(appid: number, options: string): Promise<SaveLaunchResult> {
  note(`saving launch options for ${appid}`);
  try {
    SteamClient.Apps.SetAppLaunchOptions(appid, options);
  } catch {
    return { ok: false, actual: null, errorKind: "set_failed" };
  }
  const actual = await readLaunchOptions(appid, options).catch(() => null);
  if (actual === null) return { ok: false, actual: null, errorKind: "timeout" };
  if (actual !== options && (actual.trim() || options.trim())) {
    return { ok: false, actual, errorKind: "mismatch" };
  }
  return { ok: true, actual };
}
