// SPDX-License-Identifier: BSD-3-Clause
// Copyright (c) 2026 x7c46

export type LangCode = "zh" | "en";
export type LangSetting = "auto" | "zh" | "en";
export type PluginVariant = "full" | "lite";

export interface Settings {
  session_toast: boolean;
  watermark: boolean;
  overlay: boolean;
  overlay_size: string;
  overlay_pos: string;
  freeze_catcher: boolean;
  language: LangSetting;
  experimental?: boolean;
}

export interface DownloadState {
  state: "idle" | "running" | "done" | "error";
  done: number;
  total: number;
  error: string;
}

export interface BridgeInfo {
  mod?: string;
  dx11?: boolean;
  engine_ini?: boolean;
  in_game_aa?: boolean;
  upscaling?: "yes" | "dlaa" | string;
  force_taa?: boolean;
  not_rec?: boolean;
  online?: string;
  motion_fix?: boolean;
}

export interface GameView {
  appid: number;
  name: string;
  exe_name: string;
  upscalers: string[];
  anticheat: string;
  nonsteam: boolean;
  manual_optiscaler: boolean;
  installed: boolean;
  sharpness: number | null;
  fsr4_nl?: string;
  non_linear?: boolean;
  ue_dx11?: boolean;
  ue_dx11_fix?: boolean;
  overlay_menu?: boolean | null;
  ubisoft?: boolean;
  hdr?: string;
  unity?: string;
  unity_bridge?: boolean;
  unity_force_taa?: boolean;
  bridge_kind?: "" | "unity" | "luma_ue" | "mod";
  bridge_info?: BridgeInfo;
  bridge_tip?: string;
  recommended_arg?: string;
  recommended_arg_required?: boolean;
  broken: string;
  tip: string;
  install_tip?: string;
  compat: string;
  verdict: string;
  detail: string;
  turned_off: string;
  proxy?: string;
  pending_uninstall?: boolean;
  native_vk?: boolean;
  native_profile?: string;
  native_deploy?: string;
  native_env_var?: string;
  native_experimental?: boolean;
  native_ready?: boolean;
}

export interface AppState {
  version: string;
  variant: PluginVariant;
  lang: LangCode;
  home: string;
  assets_ready: boolean;
  native_vk_ready: boolean;
  native_residual?: Array<{ appid: number; name: string; pending_uninstall?: boolean }>;
  pending_cleanups?: Array<{
    appid: number;
    name: string;
    kind?: "uninstall" | "sync";
    native_vk?: boolean;
    target_launch_options?: string;
    reason?: string;
  }>;
  download: DownloadState;
  settings: Settings;
  scanned: boolean;
  games: GameView[];
  legacy: number[];
  linux: number[];
  linux_note: string;
  optiscaler: string;
  optipatcher: string;
  unity_bridge?: string;
  unity_bridge_cached?: boolean;
  compat_count?: number;
  compat_bridges?: number;
  compat_total?: number;
  compat_date?: string;
  compat_rules?: number;
}

export interface LiveTelemetry {
  source: string;
  render: string;
  display: string;
  mode: string;
}

export interface LiveStatus {
  appid: number;
  status: string;
  detail: string;
  telemetry?: LiveTelemetry | null;
}

export interface DiagReport {
  appid: number;
  name: string;
  installed: boolean;
  exe_dir: string;
  exe_name: string;
  exe_rel?: string;
  exe_candidates?: Array<{ rel: string; mb: number }>;
  proxy: string;
  proton: string;
  upscalers: string[];
  files_ok: boolean;
  missing: string[];
  verdict: string;
  detail: string;
  opti_build: string;
  opti_current: string;
  rdr2_vulkan?: boolean;
  compat_dx12?: string;
  compat_fsr4_nl?: string;
  recommended_arg?: string;
  recommended_arg_required?: boolean;
  added_args?: string[];
  pending_uninstall?: boolean;
  non_linear?: boolean;
  hdr?: string;
  luma?: boolean;
  unity?: string;
  unity_bridge?: string;
  unity_force_taa?: boolean;
  native_vk?: boolean;
  native_profile?: string;
  native_deploy?: string;
  native_env_var?: string;
  native_target_so?: string;
  native_log_path?: string;
  native_game_log?: string;
  log_lines: string[];
}

export interface PluginUpdateView {
  ok: boolean;
  current_version?: string;
  latest_version?: string;
  variant?: PluginVariant;
  update_available?: boolean;
  download_available?: boolean;
  no_release?: boolean;
  asset_name?: string;
  size?: number;
  message?: string;
  release_notes?: string;
  error?: string;
}

export interface PluginDownloadResult {
  ok: boolean;
  path?: string;
  version?: string;
  asset_name?: string;
  variant?: PluginVariant;
  reused?: boolean;
  sha256?: string;
  cleaned_old?: string[];
  error?: string;
}

export interface ComponentUpdateResult {
  ok: boolean;
  state?: AppState;
  summary?: string;
  synced?: number;
  skipped_running?: number;
  freed_bytes?: number;
  cleaned_items?: number;
  error?: string;
}

export interface RpcBase {
  ok: boolean;
  error?: string;
  state?: AppState;
}
