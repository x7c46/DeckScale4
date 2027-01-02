// SPDX-License-Identifier: BSD-3-Clause
// Copyright (c) 2026 Steam Machine Life
// Copyright (c) 2026 x7c46 (DeckScale 4: exact conflict echo, launch preview & <GameDir> log path folding)

import * as React from "react";
import * as DFL from "@decky/ui";
import {
  confirmLaunchOptions,
  diagnose,
  readLaunchOptions,
  saveLaunchOptions,
  saveReport,
  setLaunchArg,
  setTargetExe,
} from "./api";
import type { Strings } from "./i18n";
import { keepInView } from "./steam";
import type { DiagReport } from "./types";

const LAUNCH_ARG_CHOICES = ["-dx12", "-force-d3d12", "-dx11"] as const;

type Tone = "good" | "warn" | "bad";
interface CheckItem {
  tone: Tone;
  title: string;
  detail: string;
  fixable?: boolean;
}

const ICON: Record<Tone, string> = { good: "✓", warn: "!", bad: "✕" };
const COLOR: Record<Tone, string> = { good: "#39996d", warn: "#d4a13e", bad: "#d96b75" };
const CONFLICT_CMD_RE = /^(mako-run|lsfg-vk|lsfg)$/i;
const ENV_ASSIGN_RE = /^([A-Za-z_][A-Za-z0-9_]*)=/;
const UNQUOTED_OVR_ENTRY_RE = /^[A-Za-z0-9_.,+-]+=[A-Za-z,]+$/;
const NATIVE_MODE_RE = /^(?:n|native)(?:$|[\s,])/i;

function escapeRe(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function splitCommand(options: string): { prefix: string; hasCmd: boolean; suffix: string } {
  const text = (options || "").trim();
  const re = /"(?:\\.|[^"\\])*"|'[^']*'|(?:^|\s)(%command%)(?=\s|$)/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(text)) !== null) {
    if (m[1]) {
      const idx = m.index + m[0].indexOf(m[1]);
      return {
        prefix: text.slice(0, idx).trim(),
        hasCmd: true,
        suffix: text.slice(idx + m[1].length).trim(),
      };
    }
  }
  return { prefix: "", hasCmd: false, suffix: text };
}

function unquoteShValue(raw: string): string {
  let out = "";
  let i = 0;
  const n = raw.length;
  while (i < n) {
    const ch = raw[i];
    if (ch === '"') {
      i += 1;
      while (i < n && raw[i] !== '"') {
        if (raw[i] === "\\" && i + 1 < n && '\\"$`\n'.includes(raw[i + 1])) {
          out += raw[i + 1];
          i += 2;
        } else {
          out += raw[i];
          i += 1;
        }
      }
      if (i < n) i += 1;
    } else if (ch === "'") {
      i += 1;
      const endQ = raw.indexOf("'", i);
      if (endQ < 0) {
        out += raw.slice(i);
        break;
      }
      out += raw.slice(i, endQ);
      i = endQ + 1;
    } else if (ch === "\\" && i + 1 < n) {
      out += raw[i + 1];
      i += 2;
    } else {
      out += ch;
      i += 1;
    }
  }
  return out;
}

function splitShellTokens(text: string): string[] {
  const tokens: string[] = [];
  let cur = "";
  let inTok = false;
  let i = 0;
  const n = text.length;
  while (i < n) {
    const ch = text[i];
    if (/\s/.test(ch)) {
      if (inTok) {
        tokens.push(cur);
        cur = "";
        inTok = false;
      }
      i += 1;
      continue;
    }
    inTok = true;
    if (ch === '"') {
      cur += ch;
      i += 1;
      while (i < n) {
        if (text[i] === "\\" && i + 1 < n) {
          cur += text.slice(i, i + 2);
          i += 2;
        } else {
          cur += text[i];
          const done = text[i] === '"';
          i += 1;
          if (done) break;
        }
      }
    } else if (ch === "'") {
      const endQ = text.indexOf("'", i + 1);
      if (endQ < 0) {
        cur += text.slice(i);
        break;
      }
      cur += text.slice(i, endQ + 1);
      i = endQ + 1;
    } else if (ch === "\\" && i + 1 < n) {
      cur += text.slice(i, i + 2);
      i += 2;
    } else {
      cur += ch;
      i += 1;
    }
  }
  if (inTok) tokens.push(cur);
  return tokens;
}

function trimOverrideRaw(raw: string): string {
  let pos = 0;
  const n = raw.length;
  while (pos < n) {
    const ch = raw[pos];
    if (ch === '"') {
      pos += 1;
      while (pos < n) {
        if (raw[pos] === "\\" && pos + 1 < n) pos += 2;
        else if (raw[pos] === '"') {
          pos += 1;
          break;
        } else pos += 1;
      }
    } else if (ch === "'") {
      const endQ = raw.indexOf("'", pos + 1);
      pos = endQ < 0 ? n : endQ + 1;
    } else if (ch === "\\" && pos + 1 < n) {
      pos += 2;
    } else if (ch === "&" || ch === "|") {
      return raw.slice(0, pos);
    } else if (ch === ";") {
      const rest = raw.slice(pos + 1);
      if (!rest) return raw.slice(0, pos);
      const nextSeg = rest.split(";", 1)[0];
      if (UNQUOTED_OVR_ENTRY_RE.test(nextSeg)) pos += 1;
      else return raw.slice(0, pos);
    } else {
      pos += 1;
    }
  }
  return raw;
}

function lastStmtSepEnd(text: string): number {
  let i = 0;
  const n = text.length;
  let lastEnd = 0;
  while (i < n) {
    const ch = text[i];
    if (ch === '"') {
      i += 1;
      while (i < n) {
        if (text[i] === "\\" && i + 1 < n) i += 2;
        else if (text[i] === '"') {
          i += 1;
          break;
        } else i += 1;
      }
    } else if (ch === "'") {
      const endQ = text.indexOf("'", i + 1);
      i = endQ < 0 ? n : endQ + 1;
    } else if (ch === "\\" && i + 1 < n) {
      i += 2;
    } else if (ch === ";") {
      i += 1;
      lastEnd = i;
    } else if ((ch === "&" || ch === "|") && i + 1 < n && text[i + 1] === ch) {
      i += 2;
      lastEnd = i;
    } else {
      i += 1;
    }
  }
  return lastEnd;
}

export function hasNativeEnvVar(options: string, key: string): boolean {
  if (!key) return false;
  const { prefix, hasCmd } = splitCommand(options);
  if (!hasCmd || !prefix) return false;
  for (const tok of splitShellTokens(prefix)) {
    const m = ENV_ASSIGN_RE.exec(tok);
    if (m && m[1] === key) return true;
  }
  return false;
}

export function hasWineDllOverride(options: string, proxy: string): boolean {
  if (!proxy) return false;
  const { prefix, hasCmd } = splitCommand(options);
  if (!hasCmd || !prefix) return false;
  const target = proxy.replace(/\.dll$/i, "").toLowerCase();
  const re = /"(?:\\.|[^"\\])*"|'[^']*'|(?:^|[\s;&|])(WINEDLLOVERRIDES=(?:"(?:\\.|[^"\\])*"|'[^']*'|[^\s"'])*)/g;
  const spans: Array<{ start: number; end: number; raw: string }> = [];
  let m: RegExpExecArray | null;
  while ((m = re.exec(prefix)) !== null) {
    if (!m[1]) continue;
    const tokStart = m.index + m[0].indexOf(m[1]);
    const fullRaw = m[1].slice("WINEDLLOVERRIDES=".length);
    const trimmed = trimOverrideRaw(fullRaw);
    const tokEnd = tokStart + "WINEDLLOVERRIDES=".length + trimmed.length;
    spans.push({ start: tokStart, end: tokEnd, raw: trimmed });
    if (trimmed.length !== fullRaw.length) {
      re.lastIndex = tokEnd;
    }
  }
  if (!spans.length) return false;
  const sepEnd = lastStmtSepEnd(prefix);
  let effective: { start: number; end: number; raw: string } | null = null;
  if (sepEnd === 0) {
    effective = spans[spans.length - 1];
  } else {
    for (let i = spans.length - 1; i >= 0; i -= 1) {
      const sp = spans[i];
      if (sp.end >= sepEnd) {
        effective = sp;
        break;
      }
      const stmtStart = lastStmtSepEnd(prefix.slice(0, sp.start));
      if (/^\s*export(?:\s|$)/.test(prefix.slice(stmtStart, sp.start))) {
        effective = sp;
        break;
      }
    }
  }
  if (!effective) return false;
  for (const part of unquoteShValue(effective.raw).split(";")) {
    const trimmed = part.trim();
    if (!trimmed) continue;
    const eq = trimmed.indexOf("=");
    if (eq < 0) continue;
    const mode = trimmed.slice(eq + 1).trim();
    if (!NATIVE_MODE_RE.test(mode)) continue;
    const dlls = trimmed
      .slice(0, eq)
      .split(",")
      .map((d) => d.trim().replace(/\.dll$/i, "").toLowerCase())
      .filter(Boolean);
    if (dlls.includes(target)) return true;
  }
  return false;
}

export function hasLaunchArg(options: string, arg: string): boolean {
  if (!arg) return false;
  const { suffix } = splitCommand(options);
  const re = new RegExp(`"(?:\\\\.|[^"\\\\])*"|'[^']*'|(?:^|\\s)(${escapeRe(arg)})(?=\\s|$)`, "gi");
  let m: RegExpExecArray | null;
  while ((m = re.exec(suffix)) !== null) {
    if (m[1]) return true;
  }
  return false;
}

function splitPrefixWordsForConflict(text: string): string[] {
  const words: string[] = [];
  let cur = "";
  let inTok = false;
  let i = 0;
  const n = text.length;
  while (i < n) {
    const ch = text[i];
    if (/\s/.test(ch) || ch === ";" || ch === "&" || ch === "|") {
      if (inTok) {
        words.push(cur);
        cur = "";
        inTok = false;
      }
      i += 1;
      continue;
    }
    inTok = true;
    if (ch === '"') {
      cur += ch;
      i += 1;
      while (i < n) {
        if (text[i] === "\\" && i + 1 < n) {
          cur += text.slice(i, i + 2);
          i += 2;
        } else {
          cur += text[i];
          const done = text[i] === '"';
          i += 1;
          if (done) break;
        }
      }
    } else if (ch === "'") {
      const endQ = text.indexOf("'", i + 1);
      if (endQ < 0) {
        cur += text.slice(i);
        break;
      }
      cur += text.slice(i, endQ + 1);
      i = endQ + 1;
    } else if (ch === "\\" && i + 1 < n) {
      cur += text.slice(i, i + 2);
      i += 2;
    } else {
      cur += ch;
      i += 1;
    }
  }
  if (inTok) words.push(cur);
  return words;
}

export function findConflictTokens(options: string): string[] {
  const { prefix, hasCmd } = splitCommand(options);
  if (!hasCmd || !prefix) return [];
  const seen = new Set<string>();
  const out: string[] = [];
  for (const tok of splitPrefixWordsForConflict(prefix)) {
    const envM = ENV_ASSIGN_RE.exec(tok);
    if (envM) {
      const key = envM[1];
      if (CONFLICT_CMD_RE.test(key) && !seen.has(key.toLowerCase())) {
        seen.add(key.toLowerCase());
        out.push(key);
      }
      continue;
    }
    const clean = unquoteShValue(tok);
    const base = clean.split("/").pop() || "";
    const m = CONFLICT_CMD_RE.exec(base);
    if (m) {
      const low = m[1].toLowerCase();
      if (!seen.has(low)) {
        seen.add(low);
        out.push(m[1]);
      }
    }
  }
  return out;
}

export function foldLogLine(line: string, exeDir: string): string {
  let out = line;
  const cleanDir = (exeDir || "").replace(/[\\/]+$/, "");
  if (cleanDir) {
    const posixDir = cleanDir.replace(/\\/g, "/");
    const winDir = (posixDir.startsWith("/") ? `Z:${posixDir}` : posixDir).replace(/\//g, "\\");
    // Fold Windows Z:\... path and POSIX /... path to <GameDir>
    out = out.replace(new RegExp(escapeRe(winDir), "gi"), "<GameDir>");
    out = out.replace(new RegExp(escapeRe(posixDir), "gi"), "<GameDir>");
    // Also fold alternate Proton drive letters (e.g. S:\steamapps\common\<Folder>\...)
    const saIdx = posixDir.toLowerCase().indexOf("/steamapps/common/");
    if (saIdx >= 0) {
      const tailWin = posixDir.slice(saIdx + 1).replace(/\//g, "\\");
      out = out.replace(new RegExp(`[A-Za-z]:\\\\${escapeRe(tailWin)}`, "gi"), "<GameDir>");
    }
  }
  // Fallback shortening for any remaining Steam root paths
  out = out.replace(/[A-Za-z]:\\home\\[^\\]+\\.local\\share\\Steam\\steamapps\\common\\/gi, "<Steam>\\");
  out = out.replace(/\/home\/[^/]+\/\.local\/share\/Steam\/steamapps\/common\//gi, "<Steam>/");
  return out;
}

function protonCheck(proton: string, L: Strings): CheckItem {
  const p = proton.toLowerCase();
  if (!p) return { tone: "warn", title: L.chkProtonNever, detail: L.chkProtonNeverDesc };
  if (p.includes("experimental")) return { tone: "good", title: `Proton: ${proton}`, detail: L.chkProtonSupported };
  const m = p.match(/(?:ge-)?proton[ -]?(\d+)/);
  if (m && Number(m[1]) < 10) {
    return { tone: "warn", title: `Proton: ${proton}`, detail: L.chkProtonOldDesc };
  }
  return { tone: "good", title: `Proton: ${proton}`, detail: L.chkProtonSupported };
}

function buildChecks(d: DiagReport, options: string, L: Strings): CheckItem[] {
  if (!d.installed) {
    return [{ tone: "bad", title: L.chkNotInstalledTitle, detail: L.chkNotInstalledDesc }];
  }
  if (d.pending_uninstall) {
    return [{ tone: "warn", title: L.chkPendingUninstallTitle, detail: L.chkPendingUninstallDesc }];
  }
  const out: CheckItem[] = [];
  if (d.native_vk) {
    out.push(
      d.files_ok
        ? { tone: "good", title: L.chkNativeFilesOk, detail: L.chkNativeFilesOkDesc(d.native_target_so || "amd_fidelityfx_upscaler_vk.so") }
        : { tone: "bad", title: L.chkNativeFilesBad, detail: L.chkNativeFilesBadDesc, fixable: true },
    );
    if (d.native_env_var) {
      const hasEnv = hasNativeEnvVar(options, d.native_env_var);
      out.push(
        hasEnv
          ? { tone: "good", title: L.chkNativeEnvOk(d.native_env_var), detail: L.chkNativeEnvOkDesc }
          : { tone: "bad", title: L.chkNativeEnvBad(d.native_env_var), detail: L.chkNativeEnvBadDesc, fixable: true },
      );
    }
    const hasLog = hasNativeEnvVar(options, "FSR4UP_LOG");
    out.push(
      hasLog
        ? { tone: "good", title: L.chkNativeLogOk, detail: L.chkNativeLogOkDesc }
        : { tone: "warn", title: L.chkNativeLogWarn, detail: L.chkNativeLogWarnDesc, fixable: true },
    );
    out.push({ tone: "good", title: L.chkNativeModeTitle, detail: L.chkNativeModeDesc });
    const nlast: Record<string, CheckItem> = {
      lite: { tone: "good", title: L.chkNativeLiteTitle, detail: d.detail || L.chkNativeLiteDesc },
      fsr4: { tone: "good", title: L.chkNativeFsr4Title, detail: d.detail || L.chkNativeFsr4Desc },
      waiting: { tone: "warn", title: L.chkNativeWaitTitle, detail: d.detail || L.chkNativeWaitDesc },
      unsupported: { tone: "bad", title: L.chkNativeUnsupTitle, detail: d.detail },
      none: { tone: "bad", title: L.chkNativeNoneTitle, detail: d.detail || L.chkNativeNoneDesc, fixable: true },
    };
    out.push(nlast[d.verdict] ?? { tone: "warn", title: L.chkUnplayedTitle, detail: L.chkNativeUnplayedDesc });
    return out;
  }

  out.push(
    d.files_ok
      ? { tone: "good", title: L.chkOptiFilesOk, detail: L.chkOptiFilesOkDesc(d.exe_name, d.proxy) }
      : { tone: "bad", title: L.chkOptiFilesBad, detail: L.chkOptiFilesBadDesc, fixable: true },
  );
  if (d.opti_build) {
    out.push(
      d.opti_build === d.opti_current
        ? { tone: "good", title: d.opti_build, detail: L.chkOptiBuildMatch }
        : { tone: "good", title: d.opti_build, detail: L.chkOptiBuildDiff(d.opti_current) },
    );
  }
  out.push(
    hasWineDllOverride(options, d.proxy)
      ? { tone: "good", title: L.chkLaunchOk, detail: L.chkLaunchOkDesc }
      : { tone: "bad", title: L.chkLaunchBad, detail: L.chkLaunchBadDesc, fixable: true },
  );
  const conflicts = findConflictTokens(options);
  if (conflicts.length) {
    const joined = conflicts.join(L.listSep);
    out.push({ tone: "warn", title: L.chkConflictTitle(joined), detail: L.chkConflictDesc(joined) });
  }
  if (d.luma) {
    out.push({ tone: "good", title: L.chkLumaOkTitle, detail: L.chkLumaOkDesc });
  }
  if (d.unity_bridge) {
    out.push({
      tone: "good",
      title: L.chkUnityOkTitle(d.unity_bridge),
      detail: L.chkUnityOkDesc(!!d.unity_force_taa),
    });
  }
  if (d.rdr2_vulkan) {
    out.push({ tone: "bad", title: L.chkRdr2VulkanTitle, detail: L.chkRdr2VulkanDesc });
  }
  if (d.compat_dx12 === "linux_required") {
    const hasDx12 = hasLaunchArg(options, "-dx12");
    out.push(
      hasDx12
        ? { tone: "good", title: L.chkCompatDx12OkTitle("-dx12"), detail: L.chkCompatDx12OkDesc }
        : { tone: "bad", title: L.chkCompatDx12ReqTitle, detail: L.chkCompatDx12ReqDesc },
    );
  } else if (d.compat_dx12 === "-dx12" || d.compat_dx12 === "-force-d3d12") {
    const arg = d.compat_dx12;
    const hasArg = hasLaunchArg(options, arg);
    out.push(
      hasArg
        ? { tone: "good", title: L.chkCompatDx12OkTitle(arg), detail: L.chkCompatDx12OkDesc }
        : { tone: "warn", title: L.chkCompatDx12RecTitle(arg), detail: L.chkCompatDx12RecDesc(arg) },
    );
  } else if (d.recommended_arg === "-dx11") {
    const hasDx11 = hasLaunchArg(options, "-dx11");
    out.push(
      hasDx11
        ? { tone: "good", title: L.chkCompatDx11OkTitle, detail: L.chkCompatDx11OkDesc }
        : { tone: "warn", title: L.chkCompatDx11RecTitle, detail: L.chkCompatDx11RecDesc },
    );
  }
  out.push(protonCheck(d.proton, L));
  if (d.upscalers.length) {
    out.push({
      tone: "good",
      title: L.chkGameUpscalers(d.upscalers.join(L.listSep)),
      detail: L.chkGameUpscalersDesc,
    });
  }
  const last: Record<string, CheckItem> = {
    lite: { tone: "good", title: L.chkOptiLiteTitle, detail: L.chkOptiLiteDesc },
    fsr4: { tone: "warn", title: L.chkOptiFsr4Title, detail: L.chkOptiFsr4Desc, fixable: true },
    fsr3: { tone: "warn", title: L.chkOptiFsr3Title, detail: d.detail },
    waiting: { tone: "warn", title: L.chkOptiWaitTitle, detail: d.detail },
    unsupported: { tone: "bad", title: L.chkOptiUnsupTitle, detail: d.detail },
    none: { tone: "bad", title: L.chkOptiNoneTitle, detail: d.detail || L.chkOptiNoneDesc },
  };
  out.push(last[d.verdict] ?? { tone: "warn", title: L.chkUnplayedTitle, detail: L.chkOptiUnplayedDesc });
  return out;
}

export const CheckPage: React.FC<{
  appid: number;
  onFix: () => Promise<string>;
  onMutated?: () => Promise<void> | void;
  L: Strings;
}> = ({ appid, onFix, onMutated, L }) => {
  const [report, setReport] = React.useState<DiagReport | null>(null);
  const [options, setOptions] = React.useState("");
  const [error, setError] = React.useState("");
  const [working, setWorking] = React.useState(false);
  const [argBusy, setArgBusy] = React.useState(false);
  const [argNote, setArgNote] = React.useState<{ ok: boolean; text: string } | null>(null);
  const [saved, setSaved] = React.useState<{ ok: boolean; text: string } | null>(null);
  const [launchOpen, setLaunchOpen] = React.useState(false);
  const [details, setDetails] = React.useState(false);
  const loadSeqRef = React.useRef(0);
  const mountedRef = React.useRef(true);

  React.useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const load = React.useCallback(async () => {
    const seq = ++loadSeqRef.current;
    setError("");
    const [r, o] = await Promise.all([diagnose(appid), readLaunchOptions(appid).catch(() => "")]);
    if (!mountedRef.current || seq !== loadSeqRef.current) return;
    if (r.ok && r.report) {
      setReport(r.report);
      setOptions(o);
    } else {
      setError(r.error ?? L.checkLoadError);
    }
  }, [appid, L.checkLoadError]);

  const toggleArg = React.useCallback(
    async (arg: string, enable: boolean) => {
      if (argBusy || working) return;
      setArgBusy(true);
      setArgNote(null);
      try {
        let currentOpts: string;
        try {
          currentOpts = await readLaunchOptions(appid);
        } catch {
          if (mountedRef.current) setArgNote({ ok: false, text: L.steamLaunchOptsFail });
          return;
        }
        const r = await setLaunchArg(appid, arg, enable, currentOpts);
        if (!r.ok || r.launch_options === undefined) {
          if (mountedRef.current) setArgNote({ ok: false, text: r.error || L.unknownError });
          return;
        }
        let verifiedOpts = currentOpts;
        if (r.launch_options !== currentOpts) {
          const savedRes = await saveLaunchOptions(appid, r.launch_options);
          if (!savedRes.ok) {
            if (mountedRef.current) {
              setArgNote({
                ok: false,
                text: r.pending_confirm ? L.steamSaveOptsPending(savedRes.errorKind) : L.steamSaveOptsFail,
              });
            }
            await onMutated?.();
            return;
          }
          verifiedOpts = savedRes.actual ?? r.launch_options;
        }
        if (r.pending_confirm) {
          const fin = await confirmLaunchOptions(appid, verifiedOpts);
          if (!fin.ok) {
            if (mountedRef.current) setArgNote({ ok: false, text: fin.error || L.steamSaveOptsPending("mismatch") });
            await onMutated?.();
            return;
          }
        }
        loadSeqRef.current += 1;
        if (mountedRef.current) setOptions(verifiedOpts);
        await onMutated?.();
        if (mountedRef.current) {
          setArgNote({ ok: true, text: enable ? L.launchArgAddedToast(arg) : L.launchArgRemovedToast(arg) });
        }
      } catch {
        if (mountedRef.current) setArgNote({ ok: false, text: L.steamLaunchOptsFail });
      } finally {
        if (mountedRef.current) setArgBusy(false);
      }
    },
    [appid, argBusy, working, onMutated, L],
  );

  const switchExe = React.useCallback(
    async (relExe: string) => {
      if (argBusy || working) return;
      setArgBusy(true);
      setArgNote(null);
      try {
        let currentOpts: string;
        try {
          currentOpts = await readLaunchOptions(appid);
        } catch {
          if (mountedRef.current) setArgNote({ ok: false, text: L.steamLaunchOptsFail });
          return;
        }
        const r = await setTargetExe(appid, relExe, currentOpts);
        if (r.launch_options !== undefined && r.launch_options !== currentOpts) {
          const savedRes = await saveLaunchOptions(appid, r.launch_options);
          if (!savedRes.ok) {
            const errTxt = r.ok
              ? L.steamSaveOptsPending(savedRes.errorKind)
              : `${r.error || L.unknownError} (${L.steamSaveOptsPending(savedRes.errorKind)})`;
            if (mountedRef.current) setArgNote({ ok: false, text: errTxt });
            await onMutated?.();
            await load();
            return;
          }
          const verifiedOpts = savedRes.actual ?? r.launch_options;
          if (r.pending_confirm) {
            const fin = await confirmLaunchOptions(appid, verifiedOpts);
            if (!fin.ok && r.ok) {
              if (mountedRef.current) {
                setArgNote({ ok: false, text: fin.error || L.steamSaveOptsPending("mismatch") });
              }
              await onMutated?.();
              await load();
              return;
            }
          }
          loadSeqRef.current += 1;
          if (mountedRef.current) setOptions(verifiedOpts);
        }
        await onMutated?.();
        await load();
        if (!mountedRef.current) return;
        if (!r.ok) {
          setArgNote({ ok: false, text: r.error || L.unknownError });
          return;
        }
        setArgNote({ ok: true, text: L.targetExeSwitchedNote(relExe) });
      } finally {
        if (mountedRef.current) setArgBusy(false);
      }
    },
    [appid, argBusy, working, onMutated, load, L],
  );

  React.useEffect(() => {
    load();
  }, [load]);

  if (error) {
    return (
      <DFL.PanelSection>
        <DFL.PanelSectionRow>
          <DFL.Field focusable label={L.checkFailedLabel} description={error} />
        </DFL.PanelSectionRow>
      </DFL.PanelSection>
    );
  }
  if (!report) {
    return (
      <DFL.PanelSection>
        <DFL.PanelSectionRow>
          <DFL.Spinner />
        </DFL.PanelSectionRow>
      </DFL.PanelSection>
    );
  }

  const list = buildChecks(report, options, L);
  const fixable = report.installed && !report.pending_uninstall && list.some((c) => c.fixable);
  const missingRecArg =
    !report.native_vk && !report.pending_uninstall && report.recommended_arg && !hasLaunchArg(options, report.recommended_arg)
      ? report.recommended_arg
      : "";
  const issues = list.filter((c) => c.tone !== "good").length;
  const cardTone = issues === 0 ? "good" : list.some((c) => c.tone === "bad") ? "bad" : "warn";
  const foldedLogs = report.log_lines.map((line) => foldLogLine(line, report.exe_dir));

  return (
    <>
      <DFL.PanelSection>
        <DFL.PanelSectionRow>
          <div className={`ds4-card ${cardTone}`}>
            <div className="ds4-nowtop">
              <div className="ds4-game" style={{ flex: 1, minWidth: 0 }}>{report.name}</div>
              <span className={`ds4-state ${issues === 0 ? "good" : cardTone}`}>
                {issues === 0 ? L.allChecksOk : L.checksNeedAttention(issues)}
              </span>
            </div>
            {fixable && (
              <DFL.DialogButton
                onGamepadFocus={keepInView}
                className="ds4-primary next"
                disabled={working || argBusy}
                onClick={async () => {
                  if (working || argBusy) return;
                  setWorking(true);
                  setArgNote(null);
                  try {
                    const fixErr = await onFix();
                    if (fixErr && mountedRef.current) setArgNote({ ok: false, text: fixErr });
                    await onMutated?.();
                    await load();
                  } finally {
                    if (mountedRef.current) setWorking(false);
                  }
                }}
              >
                {working ? L.fixing : L.fixSetupBtn}
              </DFL.DialogButton>
            )}
            {missingRecArg && (
              <>
                <DFL.DialogButton
                  onGamepadFocus={keepInView}
                  className={`ds4-primary next${!report.recommended_arg_required && fixable ? " quiet" : ""}`}
                  disabled={argBusy || working}
                  onClick={() => toggleArg(missingRecArg, true)}
                >
                  {argBusy ? L.updatingLaunchArgBtn : L.addLaunchArgBtn(missingRecArg, !!report.recommended_arg_required)}
                </DFL.DialogButton>
                <div className="ds4-tipbox">{L.addLaunchArgRestartHint}</div>
              </>
            )}
            <DFL.Focusable flow-children="horizontal" className="ds4-btn-grid">
              <DFL.DialogButton
                onGamepadFocus={keepInView}
                className="ds4-primary quiet ds4-btn-sm"
                disabled={working || argBusy}
                onClick={() => {
                  if (working || argBusy) return;
                  load();
                }}
              >
                {L.recheckBtn}
              </DFL.DialogButton>
              <DFL.DialogButton
                onGamepadFocus={keepInView}
                className="ds4-primary quiet ds4-btn-sm"
                onClick={async () => {
                  const r = await saveReport(appid);
                  if (!mountedRef.current) return;
                  setSaved(
                    r.ok
                      ? { ok: true, text: `${L.savedToPrefix}${(r.saved ?? "").replace(/^\/home\/[^/]+/, "~")}` }
                      : { ok: false, text: r.error || L.unknownError },
                  );
                }}
              >
                {L.saveReportBtn}
              </DFL.DialogButton>
            </DFL.Focusable>
            {argNote && <div className={`ds4-note ${argNote.ok ? "good" : "bad"}`}>{argNote.text}</div>}
            {saved && <div className={`ds4-note ${saved.ok ? "good" : "bad"}`}>{saved.text}</div>}
          </div>
        </DFL.PanelSectionRow>
      </DFL.PanelSection>

      <div className="ds4-sect">{L.diagDetailsHeader}</div>
      <DFL.PanelSection>
        {list.map((c, i) => (
          <DFL.PanelSectionRow key={i}>
            <DFL.Field
              focusable
              className="ds4-inforow"
              label={
                <span>
                  <span style={{ color: COLOR[c.tone], fontWeight: 500, marginRight: 8 }}>{ICON[c.tone]}</span>
                  {c.title}
                </span>
              }
              description={c.detail}
            />
          </DFL.PanelSectionRow>
        ))}

        {!report.native_vk && !report.pending_uninstall && report.exe_candidates && report.exe_candidates.length > 1 && (
          <DFL.PanelSectionRow key="target-exe">
            <DFL.DropdownItem
              label={L.targetExeLabel}
              description={L.targetExeDesc(report.exe_rel || report.exe_name)}
              disabled={argBusy || working}
              rgOptions={report.exe_candidates.map((c) => ({
                data: c.rel,
                label: c.mb > 0 ? `${c.rel} (${c.mb} MB)` : c.rel,
              }))}
              selectedOption={report.exe_rel || report.exe_candidates[0].rel}
              onChange={(o) => {
                if (o.data && o.data !== report.exe_rel) switchExe(o.data);
              }}
            />
          </DFL.PanelSectionRow>
        )}

        <DFL.PanelSectionRow key="launch-head">
          <DFL.Field
            focusable
            highlightOnFocus
            className="ds4-linkrow"
            onActivate={() => setLaunchOpen(!launchOpen)}
            label={L.launchOptsTitle}
            description={L.launchOptsDesc}
            childrenLayout="inline"
            childrenContainerWidth="min"
            verticalAlignment="center"
          >
            <span className="ds4-chev" style={{ transform: launchOpen ? "rotate(90deg)" : "none" }}>
              {"\u203A"}
            </span>
          </DFL.Field>
        </DFL.PanelSectionRow>
        {launchOpen && (
          <DFL.PanelSectionRow key="launch-body">
            <DFL.Field
              focusable
              className="ds4-logrow"
              bottomSeparator="none"
              description={
                <div>
                  {!report.native_vk && !report.pending_uninstall && (
                    <>
                      <div className="ds4-arg-hint">{L.quickLaunchArgsHint}</div>
                      <DFL.Focusable flow-children="horizontal" className="ds4-arg-grid">
                        {LAUNCH_ARG_CHOICES.map((arg) => {
                          const active = hasLaunchArg(options, arg);
                          return (
                            <DFL.DialogButton
                              key={arg}
                              onGamepadFocus={keepInView}
                              className={`ds4-arg-btn${active ? " active" : ""}`}
                              disabled={argBusy || working}
                              onClick={() => toggleArg(arg, !active)}
                            >
                              {active ? `✓ ${arg}` : `+ ${arg}`}
                            </DFL.DialogButton>
                          );
                        })}
                      </DFL.Focusable>
                      <div className="ds4-arg-hint">{L.addLaunchArgRestartHint}</div>
                    </>
                  )}
                  <div className="ds4-logbox">{options.trim() || L.launchOptsEmpty}</div>
                </div>
              }
            />
          </DFL.PanelSectionRow>
        )}
      </DFL.PanelSection>

      {foldedLogs.length > 0 && (
        <DFL.PanelSection>
          <DFL.PanelSectionRow key="log-head">
            <DFL.Field
              focusable
              highlightOnFocus
              className="ds4-linkrow"
              onActivate={() => setDetails(!details)}
              label={report.native_vk ? L.nativeLogTitle : L.optiLogTitle}
              description={report.native_vk ? L.nativeLogDesc : L.optiLogDesc}
              childrenLayout="inline"
              childrenContainerWidth="min"
              verticalAlignment="center"
            >
              <span className="ds4-chev" style={{ transform: details ? "rotate(90deg)" : "none" }}>
                {"\u203A"}
              </span>
            </DFL.Field>
          </DFL.PanelSectionRow>
          {details && (
            <DFL.PanelSectionRow key="log-body">
              <DFL.Field
                focusable
                className="ds4-logrow"
                bottomSeparator="none"
                description={<div className="ds4-logbox">{foldedLogs.join("\n")}</div>}
              />
            </DFL.PanelSectionRow>
          )}
        </DFL.PanelSection>
      )}
    </>
  );
};
