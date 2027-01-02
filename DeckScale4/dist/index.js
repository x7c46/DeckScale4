var _manifest = {"name":"DeckScale 4"};

const manifest = _manifest;
const API_VERSION = 2;
const internalAPIConnection = window.__DECKY_SECRET_INTERNALS_DO_NOT_USE_OR_YOU_WILL_BE_FIRED_deckyLoaderAPIInit;
if (!internalAPIConnection) {
    throw new Error('[@decky/api]: Failed to connect to the loader as as the loader API was not initialized. This is likely a bug in Decky Loader.');
}
let api;
try {
    api = internalAPIConnection.connect(API_VERSION, manifest.name);
}
catch {
    api = internalAPIConnection.connect(1, manifest.name);
    console.warn(`[@decky/api] Requested API version ${API_VERSION} but the running loader only supports version 1. Some features may not work.`);
}
if (api._version != API_VERSION) {
    console.warn(`[@decky/api] Requested API version ${API_VERSION} but the running loader only supports version ${api._version}. Some features may not work.`);
}
api.call;
const callable = api.callable;
const addEventListener = api.addEventListener;
const removeEventListener = api.removeEventListener;
api.routerHook;
const toaster = api.toaster;
api.openFilePicker;
api.executeInTab;
api.injectCssIntoTab;
api.removeCssFromTab;
api.fetchNoCors;
api.getExternalResourceURL;
const useQuickAccessVisible = api.useQuickAccessVisible;
const definePlugin = (fn) => {
    return (...args) => {
        return fn(...args);
    };
};

// SPDX-License-Identifier: BSD-3-Clause
// Copyright (c) 2026 Rayekkk
// Copyright (c) 2026 Steam Machine Life (changes)
// Copyright (c) 2026 x7c46 (DeckScale 4: Unity Bridge, telemetry, manual updates & i18n)
function errorText(e, fallback = "Unknown error") {
    const text = e === undefined || e === null
        ? ""
        : typeof e !== "object"
            ? String(e)
            : "message" in e
                ? String(e.message)
                : "";
    return text.trim() || fallback;
}
function settle(call) {
    return call.then((r) => (r && typeof r === "object" ? r : { ok: false, error: "Backend returned no response." }), (e) => ({ ok: false, error: errorText(e) }));
}
function rpc(name) {
    const call = callable(name);
    return (...args) => settle(call(...args));
}
const getState = rpc("get_state");
const scanGames = rpc("scan_games");
const downloadAssets = rpc("download_assets");
const downloadProgress = rpc("download_progress");
const cancelDownload = rpc("cancel_download");
const enableGame = rpc("enable_game");
const disableGame = rpc("disable_game");
const confirmDisableGame = rpc("confirm_disable_game");
const retryLaunchSync = rpc("retry_launch_sync");
const confirmLaunchOptions = rpc("confirm_launch_options");
const cleanupLegacy = rpc("cleanup_legacy");
const confirmCleanupLegacy = rpc("confirm_cleanup_legacy");
const removeManual = rpc("remove_manual");
const setSetting = rpc("set_setting");
const setSharpness = rpc("set_sharpness");
const setNonLinear = rpc("set_non_linear");
const setUeDx11Fix = rpc("set_ue_dx11_fix");
const setOverlayMenu = rpc("set_overlay_menu");
const setUnityBridge = rpc("set_unity_bridge");
const setUnityForceTaa = rpc("set_unity_force_taa");
const setLaunchArg = rpc("set_launch_arg");
const setTargetExe = rpc("set_target_exe");
const note = rpc("note");
const resolveRunning = rpc("resolve_running");
const diagnose = rpc("diagnose");
const saveReport = rpc("save_report");
const sessionStarted = rpc("session_started");
const liveStatus = rpc("live_status");
const sessionCheck = rpc("session_check");
const sessionEnded = rpc("session_ended");
const checkPluginUpdate = rpc("check_plugin_update");
const downloadPluginUpdate = rpc("download_plugin_update");
const updateComponents = rpc("update_components");
function off(u) {
    if (typeof u === "function")
        u();
    else
        u?.unregister?.();
}
function readLaunchOptions(appid, expected) {
    return new Promise((resolve, reject) => {
        let done = false;
        let last;
        let settleTimer;
        let reg;
        const finish = () => {
            if (done)
                return;
            done = true;
            clearTimeout(timer);
            if (settleTimer !== undefined)
                clearTimeout(settleTimer);
            setTimeout(() => off(reg), 0);
            if (last === undefined)
                reject(new Error("Steam did not return launch options"));
            else
                resolve(last);
        };
        const timer = setTimeout(finish, 3000);
        try {
            reg = SteamClient.Apps.RegisterForAppDetails(appid, (details) => {
                if (done)
                    return;
                last = details?.strLaunchOptions ?? "";
                const matched = expected === undefined || last === expected || (!last.trim() && !expected.trim());
                if (matched)
                    finish();
                else if (settleTimer === undefined)
                    settleTimer = setTimeout(finish, 1000);
            });
        }
        catch (err) {
            done = true;
            clearTimeout(timer);
            if (settleTimer !== undefined)
                clearTimeout(settleTimer);
            reject(err instanceof Error ? err : new Error("Steam did not return launch options"));
        }
    });
}
async function saveLaunchOptions(appid, options) {
    note(`saving launch options for ${appid}`);
    try {
        SteamClient.Apps.SetAppLaunchOptions(appid, options);
    }
    catch {
        return { ok: false, actual: null, errorKind: "set_failed" };
    }
    const actual = await readLaunchOptions(appid, options).catch(() => null);
    if (actual === null)
        return { ok: false, actual: null, errorKind: "timeout" };
    if (actual !== options && (actual.trim() || options.trim())) {
        return { ok: false, actual, errorKind: "mismatch" };
    }
    return { ok: true, actual };
}

// SPDX-License-Identifier: BSD-3-Clause
// Copyright (c) 2026 Steam Machine Life
const HEADER = 110;
function revealIfHidden(el) {
    try {
        if (!el || !el.getBoundingClientRect)
            return;
        const r = el.getBoundingClientRect();
        if (r.top < HEADER || r.bottom > window.innerHeight - 16) {
            el.scrollIntoView({ block: "center" });
        }
    }
    catch {
        /* older engines */
    }
}
function keepInView(e) {
    revealIfHidden((e.currentTarget ?? e.target));
}
function toTop(root) {
    try {
        if (!root)
            return;
        const first = root.querySelector("button, [tabindex]:not([tabindex='-1'])");
        first?.focus({ preventScroll: true });
        for (let el = root; el; el = el.parentElement) {
            if (el.scrollTop)
                el.scrollTop = 0;
        }
    }
    catch {
        /* older engines */
    }
}
function onFocusReveal(e) {
    revealIfHidden(e.target);
}
function gameId(appid) {
    const o = appStore.GetAppOverviewByAppID(appid);
    return o?.m_gameid || o?.gameid || String(appid);
}
async function restartGame(appid, running, wait = (ms) => new Promise((r) => window.setTimeout(r, ms))) {
    const apps = SteamClient.Apps;
    if (!apps.TerminateApp || !apps.RunGame)
        return false;
    const id = gameId(appid);
    apps.TerminateApp(id, false);
    for (let i = 0; i < 120 && running(); i++) {
        await wait(500);
    }
    if (running())
        return false;
    await wait(2000);
    apps.RunGame(id, "", -1, 100);
    return true;
}

const LAUNCH_ARG_CHOICES = ["-dx12", "-force-d3d12", "-dx11"];
const ICON = { good: "✓", warn: "!", bad: "✕" };
const COLOR = { good: "#39996d", warn: "#d4a13e", bad: "#d96b75" };
const CONFLICT_CMD_RE = /^(mako-run|lsfg-vk|lsfg)$/i;
const ENV_ASSIGN_RE = /^([A-Za-z_][A-Za-z0-9_]*)=/;
const UNQUOTED_OVR_ENTRY_RE = /^[A-Za-z0-9_.,+-]+=[A-Za-z,]+$/;
const NATIVE_MODE_RE = /^(?:n|native)(?:$|[\s,])/i;
function escapeRe(s) {
    return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}
function splitCommand(options) {
    const text = (options || "").trim();
    const re = /"(?:\\.|[^"\\])*"|'[^']*'|(?:^|\s)(%command%)(?=\s|$)/g;
    let m;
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
function unquoteShValue(raw) {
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
                }
                else {
                    out += raw[i];
                    i += 1;
                }
            }
            if (i < n)
                i += 1;
        }
        else if (ch === "'") {
            i += 1;
            const endQ = raw.indexOf("'", i);
            if (endQ < 0) {
                out += raw.slice(i);
                break;
            }
            out += raw.slice(i, endQ);
            i = endQ + 1;
        }
        else if (ch === "\\" && i + 1 < n) {
            out += raw[i + 1];
            i += 2;
        }
        else {
            out += ch;
            i += 1;
        }
    }
    return out;
}
function splitShellTokens(text) {
    const tokens = [];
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
                }
                else {
                    cur += text[i];
                    const done = text[i] === '"';
                    i += 1;
                    if (done)
                        break;
                }
            }
        }
        else if (ch === "'") {
            const endQ = text.indexOf("'", i + 1);
            if (endQ < 0) {
                cur += text.slice(i);
                break;
            }
            cur += text.slice(i, endQ + 1);
            i = endQ + 1;
        }
        else if (ch === "\\" && i + 1 < n) {
            cur += text.slice(i, i + 2);
            i += 2;
        }
        else {
            cur += ch;
            i += 1;
        }
    }
    if (inTok)
        tokens.push(cur);
    return tokens;
}
function trimOverrideRaw(raw) {
    let pos = 0;
    const n = raw.length;
    while (pos < n) {
        const ch = raw[pos];
        if (ch === '"') {
            pos += 1;
            while (pos < n) {
                if (raw[pos] === "\\" && pos + 1 < n)
                    pos += 2;
                else if (raw[pos] === '"') {
                    pos += 1;
                    break;
                }
                else
                    pos += 1;
            }
        }
        else if (ch === "'") {
            const endQ = raw.indexOf("'", pos + 1);
            pos = endQ < 0 ? n : endQ + 1;
        }
        else if (ch === "\\" && pos + 1 < n) {
            pos += 2;
        }
        else if (ch === "&" || ch === "|") {
            return raw.slice(0, pos);
        }
        else if (ch === ";") {
            const rest = raw.slice(pos + 1);
            if (!rest)
                return raw.slice(0, pos);
            const nextSeg = rest.split(";", 1)[0];
            if (UNQUOTED_OVR_ENTRY_RE.test(nextSeg))
                pos += 1;
            else
                return raw.slice(0, pos);
        }
        else {
            pos += 1;
        }
    }
    return raw;
}
function lastStmtSepEnd(text) {
    let i = 0;
    const n = text.length;
    let lastEnd = 0;
    while (i < n) {
        const ch = text[i];
        if (ch === '"') {
            i += 1;
            while (i < n) {
                if (text[i] === "\\" && i + 1 < n)
                    i += 2;
                else if (text[i] === '"') {
                    i += 1;
                    break;
                }
                else
                    i += 1;
            }
        }
        else if (ch === "'") {
            const endQ = text.indexOf("'", i + 1);
            i = endQ < 0 ? n : endQ + 1;
        }
        else if (ch === "\\" && i + 1 < n) {
            i += 2;
        }
        else if (ch === ";") {
            i += 1;
            lastEnd = i;
        }
        else if ((ch === "&" || ch === "|") && i + 1 < n && text[i + 1] === ch) {
            i += 2;
            lastEnd = i;
        }
        else {
            i += 1;
        }
    }
    return lastEnd;
}
function hasNativeEnvVar(options, key) {
    if (!key)
        return false;
    const { prefix, hasCmd } = splitCommand(options);
    if (!hasCmd || !prefix)
        return false;
    for (const tok of splitShellTokens(prefix)) {
        const m = ENV_ASSIGN_RE.exec(tok);
        if (m && m[1] === key)
            return true;
    }
    return false;
}
function hasWineDllOverride(options, proxy) {
    if (!proxy)
        return false;
    const { prefix, hasCmd } = splitCommand(options);
    if (!hasCmd || !prefix)
        return false;
    const target = proxy.replace(/\.dll$/i, "").toLowerCase();
    const re = /"(?:\\.|[^"\\])*"|'[^']*'|(?:^|[\s;&|])(WINEDLLOVERRIDES=(?:"(?:\\.|[^"\\])*"|'[^']*'|[^\s"'])*)/g;
    const spans = [];
    let m;
    while ((m = re.exec(prefix)) !== null) {
        if (!m[1])
            continue;
        const tokStart = m.index + m[0].indexOf(m[1]);
        const fullRaw = m[1].slice("WINEDLLOVERRIDES=".length);
        const trimmed = trimOverrideRaw(fullRaw);
        const tokEnd = tokStart + "WINEDLLOVERRIDES=".length + trimmed.length;
        spans.push({ start: tokStart, end: tokEnd, raw: trimmed });
        if (trimmed.length !== fullRaw.length) {
            re.lastIndex = tokEnd;
        }
    }
    if (!spans.length)
        return false;
    const sepEnd = lastStmtSepEnd(prefix);
    let effective = null;
    if (sepEnd === 0) {
        effective = spans[spans.length - 1];
    }
    else {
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
    if (!effective)
        return false;
    for (const part of unquoteShValue(effective.raw).split(";")) {
        const trimmed = part.trim();
        if (!trimmed)
            continue;
        const eq = trimmed.indexOf("=");
        if (eq < 0)
            continue;
        const mode = trimmed.slice(eq + 1).trim();
        if (!NATIVE_MODE_RE.test(mode))
            continue;
        const dlls = trimmed
            .slice(0, eq)
            .split(",")
            .map((d) => d.trim().replace(/\.dll$/i, "").toLowerCase())
            .filter(Boolean);
        if (dlls.includes(target))
            return true;
    }
    return false;
}
function hasLaunchArg(options, arg) {
    if (!arg)
        return false;
    const { suffix } = splitCommand(options);
    const re = new RegExp(`"(?:\\\\.|[^"\\\\])*"|'[^']*'|(?:^|\\s)(${escapeRe(arg)})(?=\\s|$)`, "gi");
    let m;
    while ((m = re.exec(suffix)) !== null) {
        if (m[1])
            return true;
    }
    return false;
}
function splitPrefixWordsForConflict(text) {
    const words = [];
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
                }
                else {
                    cur += text[i];
                    const done = text[i] === '"';
                    i += 1;
                    if (done)
                        break;
                }
            }
        }
        else if (ch === "'") {
            const endQ = text.indexOf("'", i + 1);
            if (endQ < 0) {
                cur += text.slice(i);
                break;
            }
            cur += text.slice(i, endQ + 1);
            i = endQ + 1;
        }
        else if (ch === "\\" && i + 1 < n) {
            cur += text.slice(i, i + 2);
            i += 2;
        }
        else {
            cur += ch;
            i += 1;
        }
    }
    if (inTok)
        words.push(cur);
    return words;
}
function findConflictTokens(options) {
    const { prefix, hasCmd } = splitCommand(options);
    if (!hasCmd || !prefix)
        return [];
    const seen = new Set();
    const out = [];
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
function foldLogLine(line, exeDir) {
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
function protonCheck(proton, L) {
    const p = proton.toLowerCase();
    if (!p)
        return { tone: "warn", title: L.chkProtonNever, detail: L.chkProtonNeverDesc };
    if (p.includes("experimental"))
        return { tone: "good", title: `Proton: ${proton}`, detail: L.chkProtonSupported };
    const m = p.match(/(?:ge-)?proton[ -]?(\d+)/);
    if (m && Number(m[1]) < 10) {
        return { tone: "warn", title: `Proton: ${proton}`, detail: L.chkProtonOldDesc };
    }
    return { tone: "good", title: `Proton: ${proton}`, detail: L.chkProtonSupported };
}
function buildChecks(d, options, L) {
    if (!d.installed) {
        return [{ tone: "bad", title: L.chkNotInstalledTitle, detail: L.chkNotInstalledDesc }];
    }
    if (d.pending_uninstall) {
        return [{ tone: "warn", title: L.chkPendingUninstallTitle, detail: L.chkPendingUninstallDesc }];
    }
    const out = [];
    if (d.native_vk) {
        out.push(d.files_ok
            ? { tone: "good", title: L.chkNativeFilesOk, detail: L.chkNativeFilesOkDesc(d.native_target_so || "amd_fidelityfx_upscaler_vk.so") }
            : { tone: "bad", title: L.chkNativeFilesBad, detail: L.chkNativeFilesBadDesc, fixable: true });
        if (d.native_env_var) {
            const hasEnv = hasNativeEnvVar(options, d.native_env_var);
            out.push(hasEnv
                ? { tone: "good", title: L.chkNativeEnvOk(d.native_env_var), detail: L.chkNativeEnvOkDesc }
                : { tone: "bad", title: L.chkNativeEnvBad(d.native_env_var), detail: L.chkNativeEnvBadDesc, fixable: true });
        }
        const hasLog = hasNativeEnvVar(options, "FSR4UP_LOG");
        out.push(hasLog
            ? { tone: "good", title: L.chkNativeLogOk, detail: L.chkNativeLogOkDesc }
            : { tone: "warn", title: L.chkNativeLogWarn, detail: L.chkNativeLogWarnDesc, fixable: true });
        out.push({ tone: "good", title: L.chkNativeModeTitle, detail: L.chkNativeModeDesc });
        const nlast = {
            lite: { tone: "good", title: L.chkNativeLiteTitle, detail: d.detail || L.chkNativeLiteDesc },
            fsr4: { tone: "good", title: L.chkNativeFsr4Title, detail: d.detail || L.chkNativeFsr4Desc },
            waiting: { tone: "warn", title: L.chkNativeWaitTitle, detail: d.detail || L.chkNativeWaitDesc },
            unsupported: { tone: "bad", title: L.chkNativeUnsupTitle, detail: d.detail },
            none: { tone: "bad", title: L.chkNativeNoneTitle, detail: d.detail || L.chkNativeNoneDesc, fixable: true },
        };
        out.push(nlast[d.verdict] ?? { tone: "warn", title: L.chkUnplayedTitle, detail: L.chkNativeUnplayedDesc });
        return out;
    }
    out.push(d.files_ok
        ? { tone: "good", title: L.chkOptiFilesOk, detail: L.chkOptiFilesOkDesc(d.exe_name, d.proxy) }
        : { tone: "bad", title: L.chkOptiFilesBad, detail: L.chkOptiFilesBadDesc, fixable: true });
    if (d.opti_build) {
        out.push(d.opti_build === d.opti_current
            ? { tone: "good", title: d.opti_build, detail: L.chkOptiBuildMatch }
            : { tone: "good", title: d.opti_build, detail: L.chkOptiBuildDiff(d.opti_current) });
    }
    out.push(hasWineDllOverride(options, d.proxy)
        ? { tone: "good", title: L.chkLaunchOk, detail: L.chkLaunchOkDesc }
        : { tone: "bad", title: L.chkLaunchBad, detail: L.chkLaunchBadDesc, fixable: true });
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
        out.push(hasDx12
            ? { tone: "good", title: L.chkCompatDx12OkTitle("-dx12"), detail: L.chkCompatDx12OkDesc }
            : { tone: "bad", title: L.chkCompatDx12ReqTitle, detail: L.chkCompatDx12ReqDesc });
    }
    else if (d.compat_dx12 === "-dx12" || d.compat_dx12 === "-force-d3d12") {
        const arg = d.compat_dx12;
        const hasArg = hasLaunchArg(options, arg);
        out.push(hasArg
            ? { tone: "good", title: L.chkCompatDx12OkTitle(arg), detail: L.chkCompatDx12OkDesc }
            : { tone: "warn", title: L.chkCompatDx12RecTitle(arg), detail: L.chkCompatDx12RecDesc(arg) });
    }
    else if (d.recommended_arg === "-dx11") {
        const hasDx11 = hasLaunchArg(options, "-dx11");
        out.push(hasDx11
            ? { tone: "good", title: L.chkCompatDx11OkTitle, detail: L.chkCompatDx11OkDesc }
            : { tone: "warn", title: L.chkCompatDx11RecTitle, detail: L.chkCompatDx11RecDesc });
    }
    out.push(protonCheck(d.proton, L));
    if (d.upscalers.length) {
        out.push({
            tone: "good",
            title: L.chkGameUpscalers(d.upscalers.join(L.listSep)),
            detail: L.chkGameUpscalersDesc,
        });
    }
    const last = {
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
const CheckPage = ({ appid, onFix, onMutated, L }) => {
    const [report, setReport] = SP_REACT.useState(null);
    const [options, setOptions] = SP_REACT.useState("");
    const [error, setError] = SP_REACT.useState("");
    const [working, setWorking] = SP_REACT.useState(false);
    const [argBusy, setArgBusy] = SP_REACT.useState(false);
    const [argNote, setArgNote] = SP_REACT.useState(null);
    const [saved, setSaved] = SP_REACT.useState(null);
    const [launchOpen, setLaunchOpen] = SP_REACT.useState(false);
    const [details, setDetails] = SP_REACT.useState(false);
    const loadSeqRef = SP_REACT.useRef(0);
    const mountedRef = SP_REACT.useRef(true);
    SP_REACT.useEffect(() => {
        mountedRef.current = true;
        return () => {
            mountedRef.current = false;
        };
    }, []);
    const load = SP_REACT.useCallback(async () => {
        const seq = ++loadSeqRef.current;
        setError("");
        const [r, o] = await Promise.all([diagnose(appid), readLaunchOptions(appid).catch(() => "")]);
        if (!mountedRef.current || seq !== loadSeqRef.current)
            return;
        if (r.ok && r.report) {
            setReport(r.report);
            setOptions(o);
        }
        else {
            setError(r.error ?? L.checkLoadError);
        }
    }, [appid, L.checkLoadError]);
    const toggleArg = SP_REACT.useCallback(async (arg, enable) => {
        if (argBusy || working)
            return;
        setArgBusy(true);
        setArgNote(null);
        try {
            let currentOpts;
            try {
                currentOpts = await readLaunchOptions(appid);
            }
            catch {
                if (mountedRef.current)
                    setArgNote({ ok: false, text: L.steamLaunchOptsFail });
                return;
            }
            const r = await setLaunchArg(appid, arg, enable, currentOpts);
            if (!r.ok || r.launch_options === undefined) {
                if (mountedRef.current)
                    setArgNote({ ok: false, text: r.error || L.unknownError });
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
                    if (mountedRef.current)
                        setArgNote({ ok: false, text: fin.error || L.steamSaveOptsPending("mismatch") });
                    await onMutated?.();
                    return;
                }
            }
            loadSeqRef.current += 1;
            if (mountedRef.current)
                setOptions(verifiedOpts);
            await onMutated?.();
            if (mountedRef.current) {
                setArgNote({ ok: true, text: enable ? L.launchArgAddedToast(arg) : L.launchArgRemovedToast(arg) });
            }
        }
        catch {
            if (mountedRef.current)
                setArgNote({ ok: false, text: L.steamLaunchOptsFail });
        }
        finally {
            if (mountedRef.current)
                setArgBusy(false);
        }
    }, [appid, argBusy, working, onMutated, L]);
    const switchExe = SP_REACT.useCallback(async (relExe) => {
        if (argBusy || working)
            return;
        setArgBusy(true);
        setArgNote(null);
        try {
            let currentOpts;
            try {
                currentOpts = await readLaunchOptions(appid);
            }
            catch {
                if (mountedRef.current)
                    setArgNote({ ok: false, text: L.steamLaunchOptsFail });
                return;
            }
            const r = await setTargetExe(appid, relExe, currentOpts);
            if (r.launch_options !== undefined && r.launch_options !== currentOpts) {
                const savedRes = await saveLaunchOptions(appid, r.launch_options);
                if (!savedRes.ok) {
                    const errTxt = r.ok
                        ? L.steamSaveOptsPending(savedRes.errorKind)
                        : `${r.error || L.unknownError} (${L.steamSaveOptsPending(savedRes.errorKind)})`;
                    if (mountedRef.current)
                        setArgNote({ ok: false, text: errTxt });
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
                if (mountedRef.current)
                    setOptions(verifiedOpts);
            }
            await onMutated?.();
            await load();
            if (!mountedRef.current)
                return;
            if (!r.ok) {
                setArgNote({ ok: false, text: r.error || L.unknownError });
                return;
            }
            setArgNote({ ok: true, text: L.targetExeSwitchedNote(relExe) });
        }
        finally {
            if (mountedRef.current)
                setArgBusy(false);
        }
    }, [appid, argBusy, working, onMutated, load, L]);
    SP_REACT.useEffect(() => {
        load();
    }, [load]);
    if (error) {
        return (SP_JSX.jsx(DFL.PanelSection, { children: SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { focusable: true, label: L.checkFailedLabel, description: error }) }) }));
    }
    if (!report) {
        return (SP_JSX.jsx(DFL.PanelSection, { children: SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Spinner, {}) }) }));
    }
    const list = buildChecks(report, options, L);
    const fixable = report.installed && !report.pending_uninstall && list.some((c) => c.fixable);
    const missingRecArg = !report.native_vk && !report.pending_uninstall && report.recommended_arg && !hasLaunchArg(options, report.recommended_arg)
        ? report.recommended_arg
        : "";
    const issues = list.filter((c) => c.tone !== "good").length;
    const cardTone = issues === 0 ? "good" : list.some((c) => c.tone === "bad") ? "bad" : "warn";
    const foldedLogs = report.log_lines.map((line) => foldLogLine(line, report.exe_dir));
    return (SP_JSX.jsxs(SP_JSX.Fragment, { children: [SP_JSX.jsx(DFL.PanelSection, { children: SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsxs("div", { className: `ds4-card ${cardTone}`, children: [SP_JSX.jsxs("div", { className: "ds4-nowtop", children: [SP_JSX.jsx("div", { className: "ds4-game", style: { flex: 1, minWidth: 0 }, children: report.name }), SP_JSX.jsx("span", { className: `ds4-state ${issues === 0 ? "good" : cardTone}`, children: issues === 0 ? L.allChecksOk : L.checksNeedAttention(issues) })] }), fixable && (SP_JSX.jsx(DFL.DialogButton, { onGamepadFocus: keepInView, className: "ds4-primary next", disabled: working || argBusy, onClick: async () => {
                                    if (working || argBusy)
                                        return;
                                    setWorking(true);
                                    setArgNote(null);
                                    try {
                                        const fixErr = await onFix();
                                        if (fixErr && mountedRef.current)
                                            setArgNote({ ok: false, text: fixErr });
                                        await onMutated?.();
                                        await load();
                                    }
                                    finally {
                                        if (mountedRef.current)
                                            setWorking(false);
                                    }
                                }, children: working ? L.fixing : L.fixSetupBtn })), missingRecArg && (SP_JSX.jsxs(SP_JSX.Fragment, { children: [SP_JSX.jsx(DFL.DialogButton, { onGamepadFocus: keepInView, className: `ds4-primary next${!report.recommended_arg_required && fixable ? " quiet" : ""}`, disabled: argBusy || working, onClick: () => toggleArg(missingRecArg, true), children: argBusy ? L.updatingLaunchArgBtn : L.addLaunchArgBtn(missingRecArg, !!report.recommended_arg_required) }), SP_JSX.jsx("div", { className: "ds4-tipbox", children: L.addLaunchArgRestartHint })] })), SP_JSX.jsxs(DFL.Focusable, { "flow-children": "horizontal", className: "ds4-btn-grid", children: [SP_JSX.jsx(DFL.DialogButton, { onGamepadFocus: keepInView, className: "ds4-primary quiet ds4-btn-sm", disabled: working || argBusy, onClick: () => {
                                            if (working || argBusy)
                                                return;
                                            load();
                                        }, children: L.recheckBtn }), SP_JSX.jsx(DFL.DialogButton, { onGamepadFocus: keepInView, className: "ds4-primary quiet ds4-btn-sm", onClick: async () => {
                                            const r = await saveReport(appid);
                                            if (!mountedRef.current)
                                                return;
                                            setSaved(r.ok
                                                ? { ok: true, text: `${L.savedToPrefix}${(r.saved ?? "").replace(/^\/home\/[^/]+/, "~")}` }
                                                : { ok: false, text: r.error || L.unknownError });
                                        }, children: L.saveReportBtn })] }), argNote && SP_JSX.jsx("div", { className: `ds4-note ${argNote.ok ? "good" : "bad"}`, children: argNote.text }), saved && SP_JSX.jsx("div", { className: `ds4-note ${saved.ok ? "good" : "bad"}`, children: saved.text })] }) }) }), SP_JSX.jsx("div", { className: "ds4-sect", children: L.diagDetailsHeader }), SP_JSX.jsxs(DFL.PanelSection, { children: [list.map((c, i) => (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { focusable: true, className: "ds4-inforow", label: SP_JSX.jsxs("span", { children: [SP_JSX.jsx("span", { style: { color: COLOR[c.tone], fontWeight: 500, marginRight: 8 }, children: ICON[c.tone] }), c.title] }), description: c.detail }) }, i))), !report.native_vk && !report.pending_uninstall && report.exe_candidates && report.exe_candidates.length > 1 && (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.DropdownItem, { label: L.targetExeLabel, description: L.targetExeDesc(report.exe_rel || report.exe_name), disabled: argBusy || working, rgOptions: report.exe_candidates.map((c) => ({
                                data: c.rel,
                                label: c.mb > 0 ? `${c.rel} (${c.mb} MB)` : c.rel,
                            })), selectedOption: report.exe_rel || report.exe_candidates[0].rel, onChange: (o) => {
                                if (o.data && o.data !== report.exe_rel)
                                    switchExe(o.data);
                            } }) }, "target-exe")), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { focusable: true, highlightOnFocus: true, className: "ds4-linkrow", onActivate: () => setLaunchOpen(!launchOpen), label: L.launchOptsTitle, description: L.launchOptsDesc, childrenLayout: "inline", childrenContainerWidth: "min", verticalAlignment: "center", children: SP_JSX.jsx("span", { className: "ds4-chev", style: { transform: launchOpen ? "rotate(90deg)" : "none" }, children: "\u203A" }) }) }, "launch-head"), launchOpen && (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { focusable: true, className: "ds4-logrow", bottomSeparator: "none", description: SP_JSX.jsxs("div", { children: [!report.native_vk && !report.pending_uninstall && (SP_JSX.jsxs(SP_JSX.Fragment, { children: [SP_JSX.jsx("div", { className: "ds4-arg-hint", children: L.quickLaunchArgsHint }), SP_JSX.jsx(DFL.Focusable, { "flow-children": "horizontal", className: "ds4-arg-grid", children: LAUNCH_ARG_CHOICES.map((arg) => {
                                                    const active = hasLaunchArg(options, arg);
                                                    return (SP_JSX.jsx(DFL.DialogButton, { onGamepadFocus: keepInView, className: `ds4-arg-btn${active ? " active" : ""}`, disabled: argBusy || working, onClick: () => toggleArg(arg, !active), children: active ? `✓ ${arg}` : `+ ${arg}` }, arg));
                                                }) }), SP_JSX.jsx("div", { className: "ds4-arg-hint", children: L.addLaunchArgRestartHint })] })), SP_JSX.jsx("div", { className: "ds4-logbox", children: options.trim() || L.launchOptsEmpty })] }) }) }, "launch-body"))] }), foldedLogs.length > 0 && (SP_JSX.jsxs(DFL.PanelSection, { children: [SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { focusable: true, highlightOnFocus: true, className: "ds4-linkrow", onActivate: () => setDetails(!details), label: report.native_vk ? L.nativeLogTitle : L.optiLogTitle, description: report.native_vk ? L.nativeLogDesc : L.optiLogDesc, childrenLayout: "inline", childrenContainerWidth: "min", verticalAlignment: "center", children: SP_JSX.jsx("span", { className: "ds4-chev", style: { transform: details ? "rotate(90deg)" : "none" }, children: "\u203A" }) }) }, "log-head"), details && (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { focusable: true, className: "ds4-logrow", bottomSeparator: "none", description: SP_JSX.jsx("div", { className: "ds4-logbox", children: foldedLogs.join("\n") }) }) }, "log-body"))] }))] }));
};

// SPDX-License-Identifier: BSD-3-Clause
// Copyright (c) 2026 x7c46


const STOP_SECTION_RE = /^(?:downloads?|checksums?|sha-?256|bundled|下载|内置|组件版本)/i;
const UPGRADE_BOILERPLATE_RE = /手动检查插件更新|Check for plugin update/i;
function cleanHeading(raw, lang) {
    // Strip leading markdown hashes and leading emoji/symbols
    let s = raw.replace(/^#+\s*/, "").replace(/^[\p{Extended_Pictographic}\uFE0F\u200D\s]+/gu, "").trim();
    // Bilingual "改进内容 / Improvements" -> pick active UI language
    const slash = s.split(/\s+\/\s+/);
    if (slash.length === 2) {
        const hasCjk = (t) => /[\u4e00-\u9fff]/.test(t);
        if (lang === "zh" && hasCjk(slash[0]) && !hasCjk(slash[1]))
            s = slash[0].trim();
        else if (lang === "en" && hasCjk(slash[0]) && !hasCjk(slash[1]))
            s = slash[1].trim();
    }
    return s;
}
function parseReleaseNotes(raw, lang) {
    const blocks = [];
    const lines = raw.replace(/\r\n/g, "\n").split("\n");
    for (const line of lines) {
        const trimmed = line.trim();
        if (!trimmed || /^---+$/.test(trimmed))
            continue;
        // Stop before download/SHA-256 tables, bundled component footers, or credit blockquotes
        if (trimmed.startsWith("|") || trimmed.startsWith(">")) {
            if (blocks.some((b) => b.kind === "item"))
                break;
            continue;
        }
        const h = trimmed.match(/^(#{1,4})\s+(.+)$/);
        if (h) {
            const level = h[1].length;
            const title = cleanHeading(h[2], lang);
            if (level <= 2 && /DeckScale\s*4|FSR4Lite/i.test(title))
                continue; // Card title already shows version
            if (STOP_SECTION_RE.test(title))
                break;
            if (title)
                blocks.push({ kind: "heading", text: title });
            continue;
        }
        const bullet = line.match(/^\s*(?:[-*•]|\d+[.)])\s+(.+)$/);
        if (bullet) {
            const text = bullet[1].trim();
            if (text)
                blocks.push({ kind: "item", text });
            continue;
        }
        blocks.push({ kind: "para", text: trimmed });
    }
    // Drop redundant upgrade boilerplate paragraphs when concrete bullet items are present
    const hasItems = blocks.some((b) => b.kind === "item");
    const filtered = hasItems
        ? blocks.filter((b) => !(b.kind === "para" && UPGRADE_BOILERPLATE_RE.test(b.text)))
        : blocks;
    // Drop trailing orphan heading if nothing follows it
    while (filtered.length && filtered[filtered.length - 1].kind === "heading") {
        filtered.pop();
    }
    return filtered;
}
function renderInline(text) {
    // Replace markdown links [label](url) with label first
    const normalized = text.replace(/\[([^\]]+)\]\([^)]+\)/g, "$1");
    const out = [];
    // Tokenize **bold** and `code` (including `code` inside **bold**)
    const re = /(\*\*[^*]+\*\*|`[^`]+`)/g;
    let last = 0;
    let m;
    let k = 0;
    while ((m = re.exec(normalized)) !== null) {
        if (m.index > last)
            out.push(normalized.slice(last, m.index));
        const tok = m[0];
        if (tok.startsWith("**") && tok.endsWith("**")) {
            const inner = tok.slice(2, -2).trim();
            out.push(SP_JSX.jsx("strong", { className: "ds4-relb", children: renderCodeOnly(inner) }, `b${k++}`));
        }
        else if (tok.startsWith("`") && tok.endsWith("`")) {
            out.push(SP_JSX.jsx("code", { className: "ds4-relcode", children: tok.slice(1, -1) }, `c${k++}`));
        }
        last = re.lastIndex;
    }
    if (last < normalized.length)
        out.push(normalized.slice(last));
    return out;
}
function renderCodeOnly(text) {
    const out = [];
    const re = /`([^`]+)`/g;
    let last = 0;
    let m;
    let k = 0;
    while ((m = re.exec(text)) !== null) {
        if (m.index > last)
            out.push(text.slice(last, m.index));
        out.push(SP_JSX.jsx("code", { className: "ds4-relcode", children: m[1] }, `ic${k++}`));
        last = re.lastIndex;
    }
    if (last < text.length)
        out.push(text.slice(last));
    return out;
}
const DEFAULT_VISIBLE_ITEMS = 4;
const ReleaseNotesBox = ({ raw, lang, L, onFocus }) => {
    const [expanded, setExpanded] = SP_REACT.useState(false);
    const blocks = SP_REACT.useMemo(() => parseReleaseNotes(raw, lang), [raw, lang]);
    if (!blocks.length)
        return null;
    const totalItems = blocks.filter((b) => b.kind === "item").length;
    const hiddenCount = !expanded && totalItems > DEFAULT_VISIBLE_ITEMS ? totalItems - DEFAULT_VISIBLE_ITEMS : 0;
    let seenItems = 0;
    const visible = [];
    for (const b of blocks) {
        if (b.kind === "item") {
            seenItems += 1;
            if (!expanded && seenItems > DEFAULT_VISIBLE_ITEMS)
                continue;
        }
        visible.push(b);
    }
    while (visible.length && visible[visible.length - 1].kind === "heading") {
        visible.pop();
    }
    // Group consecutive list items into <ul> elements
    const rendered = [];
    let pendingItems = [];
    const flushItems = (keyPrefix) => {
        if (!pendingItems.length)
            return;
        rendered.push(SP_JSX.jsx("ul", { className: "ds4-rellist", children: pendingItems.map((it, idx) => (SP_JSX.jsx("li", { className: "ds4-relitem", children: renderInline(it) }, idx))) }, `ul${keyPrefix}`));
        pendingItems = [];
    };
    visible.forEach((b, i) => {
        if (b.kind === "item") {
            pendingItems.push(b.text);
            return;
        }
        flushItems(i);
        if (b.kind === "heading") {
            rendered.push(SP_JSX.jsx("div", { className: "ds4-relhdr", children: b.text }, `h${i}`));
        }
        else {
            rendered.push(SP_JSX.jsx("p", { className: "ds4-relp", children: renderInline(b.text) }, `p${i}`));
        }
    });
    flushItems(visible.length);
    return (SP_JSX.jsxs("div", { className: "ds4-relnotes", children: [rendered, (hiddenCount > 0 || (expanded && totalItems > DEFAULT_VISIBLE_ITEMS)) && (SP_JSX.jsx(DFL.DialogButton, { onGamepadFocus: onFocus, className: "ds4-textbtn ds4-reltoggle", onClick: () => setExpanded((v) => !v), children: expanded ? L.releaseNotesLess : L.releaseNotesMore(hiddenCount) }))] }));
};

// SPDX-License-Identifier: BSD-3-Clause
// Copyright (c) 2026 x7c46
const PLUGIN_DISPLAY_NAME = "DeckScale 4";
function detectClientLocale() {
    try {
        const lm = window.LocalizationManager;
        const steamLang = lm?.GetPreferredLanguage?.();
        if (steamLang)
            return steamLang;
    }
    catch {
        /* ignore */
    }
    try {
        if (navigator.language)
            return navigator.language;
    }
    catch {
        /* ignore */
    }
    return "zh-CN";
}
function resolveLang(setting, clientLocale) {
    if (setting === "zh" || setting === "en")
        return setting;
    const raw = (clientLocale || detectClientLocale()).toLowerCase();
    if (raw.startsWith("zh") || raw.includes("chinese"))
        return "zh";
    return "en";
}
const ZH = {
    langAttr: "zh-CN",
    unknownError: "未知错误",
    noBackendReply: "后端未返回响应。",
    steamNoLaunchOpts: "Steam 未返回启动选项",
    steamLaunchOptsFail: "Steam 未返回启动选项，请重试。",
    steamSaveOptsFail: "Steam 未保存启动选项，请在游戏属性中手动确认。",
    steamSaveOptsPending: (kind) => kind === "timeout"
        ? "等待 Steam 回读启动选项超时，已保留待清理记录，请稍后重试。"
        : kind === "mismatch"
            ? "Steam 启动选项回读与预期不一致，已保留待清理记录，请重试。"
            : "调用 Steam 保存启动选项失败，已保留待清理记录，请重试。",
    pendingCleanupTitle: "有未完成的启动项同步 / 清理",
    pendingCleanupDesc: (n, names, hasSync, hasUninstall) => hasSync && !hasUninstall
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
    nativeResidualDesc: (n, names) => `当前为轻量版（Lite），但仍有 ${n} 款原生 Linux 游戏（${names}）保留着 fsr4up-vk 组件或环境变量。建议点击下方按钮一键清理残留，或重新安装 Full 完整版继续管理。`,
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
    defaultProtonInstallTip: (pick) => `安装后请重启游戏，并在画面设置中选择 ${pick}。联机/多人游戏存在反作弊封号风险，建议仅用于单机或离线模式。`,
    defaultUnityInstallTip: "已检测到 64 位 Unity 游戏，安装并重启后请启用 TAA（若无 TAA 选项可开启下方 ForceTaa）。联机/多人游戏存在反作弊封号风险，建议仅用于单机或离线模式。",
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
    updateComponentsDesc: (opti, op, ub, compatTotal, compatDate) => `${opti} · ${op}${ub ? ` · Unity ${ub}` : ""}${compatTotal ? ` · 兼容库 ${compatTotal} 款${compatDate ? ` (${compatDate})` : ""}` : ""}`,
    checkPluginUpdateLabel: "手动检查插件更新",
    checkingPluginUpdateLabel: "正在查询 GitHub Releases…",
    checkPluginUpdateDesc: (v, ver) => `当前 v${ver} · ${v === "full" ? "完整版 (Full)" : "轻量版 (Lite)"}（仅匹配同版本）`,
    pluginUpToDate: (v, ver) => `当前已是最新${v === "full" ? "完整版 (Full)" : "轻量版 (Lite)"}（v${ver}）。`,
    pluginUpdateFoundTitle: (ver, v) => `发现新版本 v${ver}（${v === "full" ? "完整版 Full" : "轻量版 Lite"}）`,
    downloadPluginUpdateBtn: (ver, sizeMb) => `下载 v${ver} 到 Downloads（${sizeMb}）`,
    downloadingPluginUpdateBtn: "正在下载并校验 SHA-256…",
    pluginDownloadedNote: (p, reused, cleanedOld) => `${reused ? "已复用本地已校验安装包" : "已下载并校验通过"}：${p}${cleanedOld ? `（已自动清理 ${cleanedOld} 个旧版安装包）` : ""}。请在 Decky → 开发者 → 从 ZIP 安装插件覆盖安装。`,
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
    creditCompatDesc: (count, bridges, date, rules) => `来源：OptiScaler Wiki Compatibility-List。已同步 ${count || 0} 款主表 + ${bridges || 0} 款桥接/Mod 扩展表${date ? `（${date}）` : ""}${rules ? `，含 ${rules} 款 SteamOS / FSR 4 自动规则` : ""}。`,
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
const EN = {
    langAttr: "en",
    unknownError: "Unknown error",
    noBackendReply: "Backend returned no response.",
    steamNoLaunchOpts: "Steam did not return launch options",
    steamLaunchOptsFail: "Steam did not return launch options. Please try again.",
    steamSaveOptsFail: "Steam did not save the launch options. Check the game's Properties.",
    steamSaveOptsPending: (kind) => kind === "timeout"
        ? "Timed out waiting for Steam launch options readback; kept pending cleanup record so you can retry."
        : kind === "mismatch"
            ? "Steam launch options readback did not match expected value; kept pending cleanup record so you can retry."
            : "Failed to save Steam launch options; kept pending cleanup record so you can retry.",
    pendingCleanupTitle: "Pending launch-option sync / cleanup",
    pendingCleanupDesc: (n, names, hasSync, hasUninstall) => hasSync && !hasUninstall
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
    nativeResidualDesc: (n, names) => `You are running the Lite edition, but ${n} native Linux game(s) (${names}) still have fsr4up-vk files or launch env vars configured. Clean them up below or reinstall the Full edition to keep managing them.`,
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
    defaultProtonInstallTip: (pick) => `Restart the game after installing, then pick ${pick} in graphics settings. Online/multiplayer games risk anti-cheat bans—use for single-player or offline mode only.`,
    defaultUnityInstallTip: "64-bit Unity game detected. After installing & restarting, enable TAA (or toggle ForceTaa below if no TAA option exists). Online/multiplayer games risk anti-cheat bans—use for single-player or offline mode only.",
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
    updateComponentsDesc: (opti, op, ub, compatTotal, compatDate) => `${opti} · ${op}${ub ? ` · Unity ${ub}` : ""}${compatTotal ? ` · ${compatTotal} compat${compatDate ? ` (${compatDate})` : ""}` : ""}`,
    checkPluginUpdateLabel: "Check for plugin update",
    checkingPluginUpdateLabel: "Checking GitHub Releases…",
    checkPluginUpdateDesc: (v, ver) => `Installed: v${ver} (${v === "full" ? "Full" : "Lite"} — same edition only)`,
    pluginUpToDate: (v, ver) => `Already on the latest ${v === "full" ? "Full" : "Lite"} edition (v${ver}).`,
    pluginUpdateFoundTitle: (ver, v) => `Update available: v${ver} (${v === "full" ? "Full" : "Lite"})`,
    downloadPluginUpdateBtn: (ver, sizeMb) => `Download v${ver} ZIP (${sizeMb})`,
    downloadingPluginUpdateBtn: "Downloading & verifying SHA-256…",
    pluginDownloadedNote: (p, reused, cleanedOld) => `${reused ? "Reused verified ZIP" : "Saved verified ZIP"}: ${p}${cleanedOld ? ` (removed ${cleanedOld} older ZIP(s))` : ""}. Install via Decky → Developer → Install Plugin from ZIP.`,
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
    creditCompatDesc: (count, bridges, date, rules) => `From OptiScaler Wiki (${count || 0} main + ${bridges || 0} bridge/mod entries${date ? `, ${date}` : ""}${rules ? `, ${rules} SteamOS rules` : ""}).`,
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
function stringsFor(lang) {
    return lang === "en" ? EN : ZH;
}

// SPDX-License-Identifier: BSD-3-Clause
// Copyright (c) 2026 Steam Machine Life
// Copyright (c) 2026 x7c46 (DeckScale 4: SteamOS tactile emerald UI, segmented 3-tab bar & 800p layout)

const CSS = `
/* Single-line reactive Decky top bar — tactile SteamOS header */
.ds4-titlebar { display: flex; align-items: center; justify-content: space-between; gap: 8px;
  flex: 1; min-width: 0; padding: 0 2px; line-height: 1.2;
  font-family: "Motiva Sans", "Noto Sans CJK SC", "Noto Sans SC", "Source Han Sans SC", "PingFang SC", "Microsoft YaHei", sans-serif;
  font-synthesis: none; }
.ds4-title-left { display: inline-flex; align-items: center; gap: 6px; min-width: 0; flex: 1; }
.ds4-title-text { font-size: 15px; font-weight: 500; color: #f0f4f8; letter-spacing: .01em;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ds4-title-ver { font-size: 11.5px; font-weight: 400; color: #6c798a; white-space: nowrap; flex-shrink: 0;
  font-variant-numeric: tabular-nums; }
.ds4-title-back { width: auto !important; min-width: 0 !important; min-height: 27px !important; height: 27px !important;
  padding: 0 10px !important; border-radius: 6px !important; flex-shrink: 0 !important;
  border: 1px solid rgba(255,255,255,.10) !important; background: #242f3e !important; color: #eef2f7 !important;
  box-shadow: 0 1px 2px rgba(0,0,0,.22), inset 0 1px 0 rgba(255,255,255,.06) !important;
  font-size: 12px !important; font-weight: 500 !important; line-height: 1 !important; white-space: nowrap !important; }
.ds4-title-back:hover, .ds4-title-back.gpfocus, .ds4-title-back:focus {
  background: #eef2f7 !important; color: #0f151d !important; border-color: #eef2f7 !important; box-shadow: none !important; }

/* Root SteamOS tactile matte emerald palette — crisp 1px borders + subtle depth, zero neon glare */
.ds4-root { --bg: #0f151d; --surface: #19222e; --inset: #121923; --btn-quiet: #242f3e; --btn-quiet-hi: #2f3d50;
  --line: rgba(255,255,255,.09); --line-soft: rgba(255,255,255,.06);
  --accent: #2f855c; --accent-hi: #39996d; --accent-text: #6ec098;
  --text: #eef2f7; --soft: #93a0b0; --mute: #677485;
  --good: #39996d; --good-text: #73ba98; --good-bg: rgba(57,153,109,.14);
  --warn: #d4a13e; --warn-text: #e0b96b; --warn-bg: rgba(212,161,62,.14);
  --bad: #d96b75; --bad-bg: rgba(217,107,117,.14);
  --info: #7ea8df; --info-bg: rgba(126,168,223,.14);
  --font: "Motiva Sans", "Noto Sans CJK SC", "Noto Sans SC", "Source Han Sans SC", "Source Han Sans CN", "PingFang SC", "Microsoft YaHei", sans-serif;
  font-family: var(--font); font-weight: 400; font-synthesis: none; -webkit-font-smoothing: antialiased;
  color: var(--text); margin-top: -8px; padding: 0 2px 12px; box-sizing: border-box; width: 100%; min-width: 0; overflow-wrap: anywhere; }
.ds4-root * { scroll-margin-top: 96px; scroll-margin-bottom: 20px; font-synthesis: none; }

/* Tactile segmented 3-tab rail with raised active thumb + 2px matte emerald indicator */
.ds4-tabs-wrap { padding: 0 12px 9px; }
.ds4-seg { display: grid; grid-template-columns: repeat(3, 1fr); gap: 3px; padding: 3px;
  background: var(--inset); border: 1px solid var(--line-soft); border-radius: 8px;
  box-shadow: inset 0 1px 2px rgba(0,0,0,.35); }
.ds4-root .ds4-seg-btn { position: relative !important; width: 100% !important; min-width: 0 !important;
  min-height: 30px !important; height: 30px !important; padding: 0 4px !important; border-radius: 6px !important;
  border: 1px solid transparent !important; background: transparent !important; color: var(--soft) !important;
  font-family: var(--font) !important; font-size: 12.5px !important; font-weight: 500 !important; line-height: 1 !important;
  display: inline-flex !important; align-items: center !important; justify-content: center !important; gap: 4px !important;
  white-space: nowrap !important; box-shadow: none !important; }
.ds4-root .ds4-seg-btn.active { color: #fff !important; background: var(--btn-quiet) !important;
  border-color: rgba(255,255,255,.11) !important;
  box-shadow: 0 1px 3px rgba(0,0,0,.32), inset 0 1px 0 rgba(255,255,255,.07) !important; }
.ds4-root .ds4-seg-btn.active::after { content: ""; position: absolute; left: 26%; right: 26%; bottom: 2px;
  height: 2px; border-radius: 99px; background: var(--accent-hi); }
.ds4-root .ds4-seg-btn:hover, .ds4-root .ds4-seg-btn.gpfocus, .ds4-root .ds4-seg-btn:focus {
  color: #fff !important; background: var(--btn-quiet-hi) !important;
  box-shadow: 0 0 0 1.5px rgba(238,242,247,.55) !important; }
.ds4-tab-cnt { font-size: 11px; color: var(--mute); font-variant-numeric: tabular-nums; }
.ds4-root .ds4-seg-btn.active .ds4-tab-cnt { color: var(--soft); }

/* Plain solid status dots (zero neon halo) */
.ds4-dot { width: 6.5px; height: 6.5px; border-radius: 50%; flex-shrink: 0; background: var(--mute); }
.ds4-dot.good { background: var(--good); }
.ds4-dot.warn { background: var(--warn); }
.ds4-dot.bad { background: var(--bad); }
.ds4-dot.info { background: var(--info); }
.ds4-dot.live { opacity: 1; }

/* Elevated SteamOS matte cards (crisp 1px stroke + subtle top bevel + soft shadow) */
.ds4-card, .ds4-now { position: relative; margin: 0 0 2px; padding: 12px; border-radius: 9px;
  background: var(--surface); border: 1px solid var(--line);
  box-shadow: 0 2px 6px rgba(0,0,0,.24), inset 0 1px 0 rgba(255,255,255,.05); }

/* Sunken 2-column telemetry tray with centered slender downward arrow */
.ds4-metrics { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); margin: 10px 0 11px;
  padding: 8px 2px; background: var(--inset); border: 1px solid var(--line-soft); border-radius: 7px;
  box-shadow: inset 0 1px 3px rgba(0,0,0,.28); }
.ds4-metric { min-width: 0; padding: 0 6px; display: flex; flex-direction: column;
  align-items: center; text-align: center; justify-content: space-between; }
.ds4-metric + .ds4-metric { border-left: 1px solid var(--line); }
.ds4-metric-lbl { font-size: 11.5px; font-weight: 400; color: var(--mute); line-height: 1.2; text-align: center; }
.ds4-metric-stack { display: flex; flex-direction: column; align-items: center; justify-content: center;
  gap: 2px; margin-top: 5px; width: 100%; }
.ds4-metric-val { font-size: 12.5px; font-weight: 500; line-height: 1.24; color: var(--text);
  word-break: break-word; text-align: center; }
.ds4-metric-val.sub { color: #c2ccd9; }
.ds4-metric-arrow { display: inline-flex; align-items: center; justify-content: center; color: var(--soft); margin: 2px 0; }
.ds4-metric-arrow svg { width: 12px; height: 15px; display: block; }
.ds4-now.good .ds4-metric-arrow { color: var(--good); }
.ds4-now.info .ds4-metric-arrow { color: var(--info); }
.ds4-now.warn .ds4-metric-arrow { color: var(--warn); }

.ds4-howto .ds4-note { margin-top: 6px; }
.ds4-eyebrow, .ds4-cardlabel { font-family: var(--font); font-size: 12px; font-weight: 400; color: var(--soft);
  line-height: 1.3; white-space: nowrap; }
.ds4-cardlabel { margin-bottom: 4px; }
.ds4-game { font-family: var(--font); font-weight: 500; font-size: 15.5px; line-height: 1.3; color: #f2f5fa; word-break: break-word; }
.ds4-note { font-family: var(--font); font-size: 12.5px; font-weight: 400; color: #bcc7d4; line-height: 1.48; margin-top: 8px; }
.ds4-note.bad { color: var(--bad); }
.ds4-note.good { color: var(--good-text); }
.ds4-note.soft { color: var(--soft); font-size: 12px; font-weight: 400; margin-top: 5px; }
.ds4-tipbox { margin-top: 6px; font-size: 12px; line-height: 1.46; color: #8290a0; }
.ds4-tipbox.bad { color: var(--bad); }

/* Tactile console buttons (calm matte emerald primary, elevated slate quiet) */
.ds4-root .ds4-primary { width: 100% !important; min-height: 36px !important; padding: 8px 12px !important; border-radius: 6px !important;
  border: 1px solid rgba(255,255,255,.12) !important; background: var(--accent) !important; color: #fff !important;
  box-shadow: 0 1px 3px rgba(0,0,0,.28), inset 0 1px 0 rgba(255,255,255,.14) !important;
  font-family: var(--font) !important; font-weight: 500 !important; font-size: 13.5px !important; line-height: 1.25 !important; }
.ds4-root .ds4-primary:hover, .ds4-root .ds4-primary.gpfocus, .ds4-root .ds4-primary:focus {
  background: var(--accent-hi) !important; box-shadow: 0 0 0 2px #eef2f7 !important; }
.ds4-root .ds4-primary.quiet { background: var(--btn-quiet) !important; color: var(--text) !important;
  border: 1px solid var(--line) !important;
  box-shadow: 0 1px 2px rgba(0,0,0,.20), inset 0 1px 0 rgba(255,255,255,.05) !important; }
.ds4-root .ds4-primary.quiet:hover, .ds4-root .ds4-primary.quiet.gpfocus, .ds4-root .ds4-primary.quiet:focus {
  background: #eef2f7 !important; color: #0f151d !important; border-color: #eef2f7 !important; box-shadow: none !important; }
.ds4-root .ds4-primary:disabled { opacity: .45 !important; }
.ds4-root .ds4-primary.next { margin-top: 6px !important; }
.ds4-btn-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px; margin-top: 8px; }
.ds4-root .ds4-btn-sm { min-height: 32px !important; padding: 6px 8px !important; font-size: 12.5px !important; }
.ds4-arg-hint { font-size: 11.5px; font-weight: 400; color: var(--soft); line-height: 1.4; margin: 0 0 6px; }
.ds4-arg-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 5px; margin-bottom: 8px; }
.ds4-root .ds4-arg-btn { width: 100% !important; min-width: 0 !important; min-height: 29px !important; height: 29px !important;
  padding: 0 4px !important; border-radius: 6px !important; font-family: var(--font) !important;
  font-size: 11.5px !important; font-weight: 500 !important; line-height: 1 !important; white-space: nowrap !important;
  background: var(--btn-quiet) !important; color: var(--text) !important;
  border: 1px solid var(--line) !important; box-shadow: 0 1px 2px rgba(0,0,0,.20) !important; }
.ds4-root .ds4-arg-btn.active { background: var(--accent) !important; color: #fff !important;
  border-color: rgba(255,255,255,.16) !important; }
.ds4-root .ds4-arg-btn:hover, .ds4-root .ds4-arg-btn.gpfocus, .ds4-root .ds4-arg-btn:focus {
  background: #eef2f7 !important; color: #0f151d !important; border-color: #eef2f7 !important; box-shadow: none !important; }

.ds4-gamerow { display: inline-flex; align-items: center; gap: 7px; min-width: 0; font-family: var(--font); font-weight: 500; font-size: 13.5px; }
.ds4-root .ds4-status { display: flex; align-items: center; gap: 6px; margin: 0 16px 6px; padding: 0;
  font-family: var(--font); font-size: 12px; font-weight: 400; color: var(--soft); white-space: nowrap; }
.ds4-status > span { flex-shrink: 0; }
.ds4-statusn { color: var(--good-text); font-weight: 500; }
.ds4-status .ds4-ver { margin-left: auto; flex-shrink: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; font-size: 11.5px; color: var(--mute); }
.ds4-root .ds4-sect, .ds4-hdr { display: flex; align-items: center; gap: 8px; padding: 10px 16px 4px; font-family: var(--font);
  font-weight: 500; font-size: 11.5px; letter-spacing: .02em; color: var(--soft); }
.ds4-hdr.inrow { padding: 0; width: 100%; }
.ds4-count { margin-left: auto; padding-right: 4px; font-size: 12px; font-weight: 400; color: var(--mute); }
.ds4-count.good { color: var(--good-text); }
.ds4-aboutcard .ds4-nowtitle { margin-top: 4px; }
.ds4-nowtop { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 6px 8px; min-height: 22px; }
.ds4-now .ds4-nowtitle { margin: 5px 0 0; font-family: var(--font); font-weight: 500; font-size: 15.5px; line-height: 1.3; color: #f2f5fa; word-break: break-word; }
.ds4-now .ds4-nowtitle.dim { color: var(--text); font-size: 15px; }
.ds4-nowmeta { margin: 4px 0 8px; font-family: var(--font); font-size: 12px; font-weight: 400; color: var(--soft); }
.ds4-nowmeta + .ds4-note { margin-top: 0; }
.ds4-now .ds4-note { margin-top: 8px; font-size: 12.5px; }
.ds4-cardfoot { display: flex; align-items: center; justify-content: space-between; gap: 8px;
  margin-top: 9px; padding-top: 8px; border-top: 1px solid var(--line-soft); }
.ds4-root .ds4-textbtn { display: inline-block !important; margin-top: 0 !important; width: auto !important; min-width: 0 !important;
  min-height: 0 !important; padding: 2px 6px 2px 0 !important; background: none !important; border: none !important; box-shadow: none !important;
  color: var(--accent-text) !important; font-family: var(--font) !important; font-size: 12.5px !important; font-weight: 500 !important; text-align: left !important; }
.ds4-root .ds4-textbtn.gpfocus, .ds4-root .ds4-textbtn:focus, .ds4-root .ds4-textbtn:hover { color: #fff !important; text-decoration: underline; }
.ds4-gamesub { display: inline-flex; align-items: center; flex-wrap: wrap; gap: 6px 8px; margin-top: 3px; font-family: var(--font); font-size: 12px; font-weight: 400; color: var(--soft); }
.ds4-gamesub.bad { color: var(--bad); }
.ds4-gameoff .ds4-gamerow { color: #c5d0dd; font-weight: 400; }
.ds4-root .ds4-sublink { padding-top: 4px !important; padding-bottom: 5px !important; min-height: 0 !important; }
.ds4-root .ds4-inforow, .ds4-root .ds4-linkrow, .ds4-root .ds4-morerow, .ds4-root .ds4-hdrrow { padding-top: 7px !important; padding-bottom: 7px !important; }
.ds4-root .ds4-logrow { padding-top: 2px !important; padding-bottom: 8px !important; }
.ds4-sublabel { padding-left: 14px; font-family: var(--font); font-size: 12.5px; font-weight: 500; color: var(--accent-text); }
.ds4-linklabel { font-family: var(--font); font-size: 13.5px; font-weight: 500; }
.ds4-linklabel.danger { color: var(--warn-text); }
.ds4-logbox { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 11px; font-weight: 400; line-height: 1.44;
  white-space: pre-wrap; overflow-wrap: anywhere; padding: 8px 9px; border-radius: 6px;
  background: var(--inset); border: 1px solid var(--line-soft); color: #c8d4e3; }

/* Release Notes Box */
.ds4-relnotes { margin: 6px 0 10px; padding: 8px 10px; border-radius: 6px;
  background: var(--inset); border: 1px solid var(--line-soft); }
.ds4-relhdr { font-family: var(--font); font-size: 12px; font-weight: 500; color: var(--text); margin: 0 0 5px; }
.ds4-relhdr:not(:first-child) { margin-top: 8px; }
.ds4-relp { font-family: var(--font); font-size: 12px; font-weight: 400; color: var(--soft); line-height: 1.46; margin: 0 0 5px; }
.ds4-relp:last-child { margin-bottom: 0; }
.ds4-rellist { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.ds4-relitem { position: relative; padding-left: 10px; font-family: var(--font); font-size: 12px;
  font-weight: 400; color: #bcc7d4; line-height: 1.46; }
.ds4-relitem::before { content: ""; position: absolute; left: 0; top: 7px; width: 4px; height: 4px;
  border-radius: 50%; background: var(--good); }
.ds4-relb { font-weight: 500; color: var(--text); }
.ds4-relcode { font-family: monospace; font-size: 11px; color: #d0dce9;
  background: rgba(255,255,255,.07); padding: 0 4px; border-radius: 3px; }
.ds4-root .ds4-reltoggle { margin-top: 6px !important; font-size: 12px !important; }

/* Calm matte status badges (soft tint + crisp 1px edge, zero neon glow) */
.ds4-root .ds4-live, .ds4-root .ds4-state { display: inline-flex; align-items: center; gap: 5px; white-space: nowrap; flex-shrink: 0;
  height: 21px; padding: 0 8px; border-radius: 5px;
  font-family: var(--font); font-weight: 500; line-height: 1;
  color: var(--soft); background: rgba(255,255,255,.06); border: 1px solid var(--line-soft); }
.ds4-root .ds4-live { font-size: 11.5px; }
.ds4-root .ds4-state { height: 19px; padding: 0 6px; font-size: 11px; }
.ds4-root .ds4-state::before { content: ""; width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
.ds4-root .ds4-live.good, .ds4-root .ds4-state.good { color: var(--good-text); background: var(--good-bg); border-color: rgba(57,153,109,.26); }
.ds4-root .ds4-live.warn, .ds4-root .ds4-state.warn { color: var(--warn-text); background: var(--warn-bg); border-color: rgba(212,161,62,.28); }
.ds4-root .ds4-live.bad, .ds4-root .ds4-state.bad { color: var(--bad); background: var(--bad-bg); border-color: rgba(217,107,117,.28); }
.ds4-root .ds4-live.info, .ds4-root .ds4-state.info { color: var(--info); background: var(--info-bg); border-color: rgba(126,168,223,.26); }
.ds4-root .ds4-live .ds4-dot { width: 6.5px; height: 6.5px; background: currentColor; }
.ds4-root .ds4-live svg { width: 12px; height: 12px; flex-shrink: 0; }

/* Subtle matte tag chips */
.ds4-tag { display: inline-flex; align-items: center; height: 18px; padding: 0 6px; border-radius: 4px;
  font-family: var(--font); font-size: 11px; font-weight: 400; white-space: nowrap; flex-shrink: 0;
  color: var(--soft); background: rgba(255,255,255,.065); border: 1px solid var(--line-soft); }
.ds4-tag.good { color: var(--good-text); }
.ds4-tag.warn { color: var(--warn-text); }
.ds4-tag.info { color: var(--info); }
.ds4-tag.crimson { color: #c5ced9; }
.ds4-extra { color: var(--mute); }
.ds4-chev { display: inline-block; font-size: 18px; font-weight: 400; line-height: 1; color: var(--mute); transition: transform .15s; }
`;
function steamCss() {
    const c = (m, k) => {
        const v = m?.[k];
        return v ? `.${v.split(" ")[0]}` : "";
    };
    const gd = DFL.gamepadDialogClasses;
    const qa = DFL.quickAccessControlsClasses;
    const gs = DFL.gamepadSliderClasses;
    const [toggle, on, rail, sw, field, inner, flabel, desc] = [
        "Toggle", "On", "ToggleRail", "ToggleSwitch", "Field", "FieldChildrenInner", "FieldLabel", "FieldDescription",
    ].map((k) => c(gd, k));
    const [pSect, pTitle, pRow] = ["PanelSection", "PanelSectionTitle", "PanelSectionRow"].map((k) => c(qa, k));
    const sTrack = c(gs, "SliderTrack");
    const rules = [];
    if (toggle && on && rail)
        rules.push(`.ds4-root ${toggle}${on} ${rail} { background: #2f855c !important; }`);
    if (toggle && rail)
        rules.push(`.ds4-root ${toggle} ${rail} { border-radius: 99px !important; }`);
    if (toggle && on && sw)
        rules.push(`.ds4-root ${toggle}${on} ${sw} { background: #f2f5fa !important; box-shadow: 0 1px 2px rgba(0,0,0,.4) !important; }`);
    if (sTrack)
        rules.push(`.ds4-root ${sTrack} { --left-track-color: #39996d !important; }`);
    if (field) {
        rules.push(`.ds4-root ${field} { font-family: var(--font) !important; }`);
        rules.push(`.ds4-root ${field}.gpfocus, .ds4-root ${field}:focus-within { background: rgba(255,255,255,.07) !important; }`);
        rules.push(`.ds4-root ${field}.ds4-sublink { padding-top: 4px !important; padding-bottom: 5px !important; min-height: 0 !important; }`);
        rules.push(`.ds4-root ${field}.ds4-inforow, .ds4-root ${field}.ds4-linkrow, .ds4-root ${field}.ds4-morerow, .ds4-root ${field}.ds4-hdrrow { padding-top: 7px !important; padding-bottom: 7px !important; }`);
        rules.push(`.ds4-root ${field}.ds4-logrow { padding-top: 2px !important; padding-bottom: 8px !important; }`);
    }
    if (flabel)
        rules.push(`.ds4-root ${flabel} { font-family: var(--font) !important; font-size: 13.5px !important; font-weight: 500 !important; line-height: 1.32 !important; color: var(--text) !important; }`);
    if (desc)
        rules.push(`.ds4-root ${desc} { font-family: var(--font) !important; font-size: 12px !important; font-weight: 400 !important; line-height: 1.46 !important; color: var(--soft) !important; }`);
    if (pSect) {
        rules.push(`.ds4-root ${pSect} { margin-bottom: 4px !important; padding-bottom: 4px !important; font-family: var(--font) !important; font-weight: 400 !important; }`);
        rules.push(`.ds4-root ${pSect}:last-child { margin-bottom: 0 !important; padding-bottom: 0 !important; }`);
        rules.push(`.ds4-root ${pSect}:empty { display: none !important; }`);
    }
    if (pTitle)
        rules.push(`.ds4-root ${pTitle} { margin-top: 4px !important; padding-top: 4px !important; font-family: var(--font) !important; font-weight: 500 !important; }`);
    if (pRow) {
        rules.push(`.ds4-root ${pRow} { font-family: var(--font) !important; font-weight: 400 !important; }`);
        rules.push(`.ds4-root ${pRow}:empty { display: none !important; }`);
    }
    if (inner) {
        rules.push(`.ds4-root ${inner} button:not(.ds4-primary):not(.ds4-seg-btn):not(.ds4-title-back) { background: #242f3e !important; color: #eef2f7 !important;
      border: 1px solid rgba(255,255,255,.09) !important; border-radius: 6px !important;
      box-shadow: 0 1px 2px rgba(0,0,0,.22), inset 0 1px 0 rgba(255,255,255,.06) !important;
      font-family: var(--font) !important; font-weight: 500 !important; font-size: 13px !important; }`);
        rules.push(`.ds4-root ${inner} button:not(.ds4-primary):not(.ds4-seg-btn):not(.ds4-title-back).gpfocus, .ds4-root ${inner} button:not(.ds4-primary):not(.ds4-seg-btn):not(.ds4-title-back):focus {
      background: #eef2f7 !important; color: #0f151d !important; border-color: #eef2f7 !important; box-shadow: none !important; }`);
    }
    return rules.join("\n");
}

const colors = { error: "#d96b75" };
const SHARPNESS_START = 0.3;
const MB = (b) => `${(b / 2 ** 20).toFixed(b < 10 * 2 ** 20 ? 1 : 0)} MB`;
let lastState = null;
const headerStore = {
    value: {
        subpage: null,
        title: PLUGIN_DISPLAY_NAME,
        backLabel: "返回",
        variant: "full",
        version: "",
        onBack: null,
    },
    listeners: new Set(),
    set(next) {
        const cur = this.value;
        if (cur.subpage === next.subpage &&
            cur.title === next.title &&
            cur.backLabel === next.backLabel &&
            cur.variant === next.variant &&
            cur.version === next.version &&
            cur.onBack === next.onBack) {
            return;
        }
        this.value = next;
        this.listeners.forEach((fn) => fn());
    },
};
const TitleBar = () => {
    const [, force] = SP_REACT.useState(0);
    SP_REACT.useEffect(() => {
        const fn = () => force((n) => n + 1);
        headerStore.listeners.add(fn);
        return () => {
            headerStore.listeners.delete(fn);
        };
    }, []);
    const h = headerStore.value;
    return (SP_JSX.jsxs("div", { className: "ds4-titlebar", style: {
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 6,
            flex: 1,
            minWidth: 0,
        }, children: [SP_JSX.jsx("div", { className: "ds4-title-left", style: { display: "inline-flex", alignItems: "center", gap: 6, minWidth: 0 }, children: SP_JSX.jsx("span", { className: "ds4-title-text", style: {
                        fontSize: 15,
                        fontWeight: 500,
                        color: "#f0f4f8",
                        whiteSpace: "nowrap",
                        overflow: "hidden",
                        textOverflow: "ellipsis",
                    }, children: h.title }) }), h.subpage && h.onBack ? (SP_JSX.jsx(DFL.DialogButton, { className: "ds4-title-back", onClick: h.onBack, children: h.backLabel })) : (h.version && SP_JSX.jsx("span", { className: "ds4-title-ver", children: `v${h.version}` }))] }));
};
const ShortDownArrow = () => (SP_JSX.jsx("span", { className: "ds4-metric-arrow", "aria-hidden": "true", children: SP_JSX.jsxs("svg", { viewBox: "0 0 12 15", fill: "none", stroke: "currentColor", strokeWidth: "1.8", strokeLinecap: "round", strokeLinejoin: "round", children: [SP_JSX.jsx("path", { d: "M6 1.5v11" }), SP_JSX.jsx("path", { d: "M3.1 9.8 6 12.8l2.9-3" })] }) }));
const infoRow = (label, description) => (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { focusable: true, className: "ds4-inforow", label: label, description: description }) }, label));
const ActionButton = (props) => (SP_JSX.jsx(DFL.ButtonItem, { ...props, layout: "below", childrenContainerWidth: "max" }));
function statusPlaceholder({ title, label, error, onRetry, retryLabel, }) {
    return (SP_JSX.jsxs(DFL.PanelSection, { title: title, children: [SP_JSX.jsx(DFL.PanelSectionRow, { children: error ? (SP_JSX.jsx(DFL.Field, { focusable: true, label: label, description: SP_JSX.jsx("div", { role: "alert", children: error }) })) : (SP_JSX.jsx(DFL.Spinner, {})) }), error && (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(ActionButton, { onClick: onRetry, children: retryLabel }) }))] }));
}
function confirmAction(title, description, ok, cancelText, onOK, destructive = false) {
    DFL.showModal(SP_JSX.jsx(DFL.ConfirmModal, { strTitle: title, strDescription: description, strOKButtonText: ok, strCancelButtonText: cancelText, bDestructiveWarning: destructive, onOK: onOK }));
}
function notify(title, body) {
    try {
        toaster.toast({
            title,
            body,
            ...(/[.!?…。！？]\s*\S/.test(body.trim()) ? { duration: 5000 } : {}),
        });
    }
    catch {
        console.error(`[${title}] toast failed`);
    }
}
const reason = (r, fallback) => r.error?.trim() || errorText(r, fallback);
const failure = (text) => (text ? SP_JSX.jsx("div", { style: { color: colors.error }, children: text }) : null);
function pickText(upscalers, L) {
    const names = [...new Set(upscalers.map((u) => (u.startsWith("FSR") ? "FSR" : u)))];
    if (!names.length)
        return "FSR";
    const list = names.length === 1 ? names[0] : `${names.slice(0, -1).join(L.listSep)}${L.orWord}${names[names.length - 1]}`;
    return names.includes("FSR") ? list : L.notBuiltInFsr(list);
}
const listed = (g, experimental) => {
    if (g.installed)
        return true;
    if (g.native_experimental && !experimental)
        return false;
    if (g.upscalers.length > 0 || g.hdr === "luma")
        return true;
    return experimental && Boolean(g.bridge_kind);
};
function channelBadge(g, L) {
    if (g.native_vk)
        return ["good", L.badgeNative];
    if (g.hdr === "luma" || g.bridge_kind === "luma_ue")
        return ["warn", L.badgeLuma];
    if (g.unity_bridge || g.bridge_kind === "unity")
        return ["info", L.badgeUnity];
    if (g.bridge_kind === "mod")
        return ["warn", L.badgeMod];
    return ["crimson", L.badgeProton];
}
function chipFor(g, L) {
    if (!g.installed)
        return ["", ""];
    if (g.pending_uninstall)
        return ["warn", L.chipPendingUninstall];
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
function livePill(live, L) {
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
const StatusPill = ({ tone, label, isRestart }) => (SP_JSX.jsxs("div", { className: `ds4-live ${tone}`, children: [isRestart ? (SP_JSX.jsxs("svg", { "aria-hidden": "true", viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: "2.6", strokeLinecap: "round", strokeLinejoin: "round", children: [SP_JSX.jsx("path", { d: "M20 12a8 8 0 1 1-2.34-5.66" }), SP_JSX.jsx("path", { d: "M20 4v5h-5" })] })) : (SP_JSX.jsx("span", { className: `ds4-dot ${tone}${tone === "good" ? " live" : ""}` })), label] }));
const rowChip = (g, live, L) => (g.installed && !g.pending_uninstall && live?.appid === g.appid ? livePill(live.status, L) : null) ?? chipFor(g, L);
function buildTelemetry(g, now, L) {
    let chTop = L.channelProtonTop;
    let chBottom = L.channelProtonBottom;
    if (g.native_vk) {
        chTop = L.channelNativeTop;
        chBottom = L.channelNativeBottom;
    }
    else if (g.hdr === "luma") {
        chTop = L.channelLumaTop;
        chBottom = L.channelLumaBottom;
    }
    else if (g.unity_bridge || (g.unity && !g.upscalers.length)) {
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
        const cap = up === "yes" ? L.unityUpscaleYes : up === "dlaa" ? L.unityUpscaleDlaa : L.unityUpscaleUnknown;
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
const stateRefreshListeners = new Set();
const Content = () => {
    const visible = useQuickAccessVisible();
    const [state, setStateRaw] = SP_REACT.useState(lastState);
    const [tab, setTab] = SP_REACT.useState("overview");
    const [busy, setBusy] = SP_REACT.useState(null);
    const [scanning, setScanning] = SP_REACT.useState(false);
    const [bulk, setBulk] = SP_REACT.useState("");
    const [error, setError] = SP_REACT.useState("");
    const [failed, setFailed] = SP_REACT.useState({});
    const [page, setPage] = SP_REACT.useState(null);
    const [checkId, setCheckId] = SP_REACT.useState(null);
    const [moreOpen, setMoreOpen] = SP_REACT.useState(false);
    const [live, setLive] = SP_REACT.useState(null);
    const [updatingComp, setUpdatingComp] = SP_REACT.useState(false);
    const [compNote, setCompNote] = SP_REACT.useState(null);
    const [checkingPlugin, setCheckingPlugin] = SP_REACT.useState(false);
    const [pluginUpdate, setPluginUpdate] = SP_REACT.useState(null);
    const [downloadingPlugin, setDownloadingPlugin] = SP_REACT.useState(false);
    const [pluginSaved, setPluginSaved] = SP_REACT.useState(null);
    const [runningOpts, setRunningOpts] = SP_REACT.useState(null);
    const [argBusy, setArgBusy] = SP_REACT.useState(false);
    const [argNotice, setArgNotice] = SP_REACT.useState(null);
    const clientLocale = SP_REACT.useMemo(() => detectClientLocale(), []);
    const lang = resolveLang(state?.settings?.language ?? "auto", clientLocale);
    const L = stringsFor(lang);
    const steamAppid = Number(DFL.Router.MainRunningApp?.appid ?? NaN);
    const [alias, setAlias] = SP_REACT.useState({});
    const runningAppid = alias[steamAppid] ?? steamAppid;
    const navigate = SP_REACT.useCallback((next) => setPage(next), []);
    const goHome = SP_REACT.useCallback(() => setPage(null), []);
    // Sync single-line reactive Decky TitleBar whenever subpage / language / version changes
    SP_REACT.useEffect(() => {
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
    SP_REACT.useEffect(() => {
        if (!visible || !Number.isFinite(runningAppid))
            return;
        let stop = false;
        let timer;
        const tick = async () => {
            const r = await liveStatus(runningAppid);
            if (stop)
                return;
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
            if (timer !== undefined)
                window.clearTimeout(timer);
        };
    }, [visible, runningAppid, state?.games.filter((g) => g.installed).length, lang]);
    const rootRef = SP_REACT.useRef(null);
    SP_REACT.useEffect(() => {
        if (!visible)
            return;
        setPage(null);
        const t = window.setTimeout(() => toTop(rootRef.current), 0);
        return () => window.clearTimeout(t);
    }, [visible]);
    const setState = SP_REACT.useCallback((s) => {
        lastState = s;
        setStateRaw(s);
    }, []);
    const take = (r, key) => {
        if (r.state)
            setState(r.state);
        if (key !== undefined)
            setFailed((f) => ({ ...f, [key]: r.ok ? "" : reason(r, L.unknownError) }));
        return r;
    };
    const refresh = SP_REACT.useCallback(async () => {
        const r = await getState(clientLocale);
        if (r.ok && r.state) {
            setState(r.state);
            setError("");
        }
        else {
            setError(reason(r, L.unknownError));
        }
    }, [setState, clientLocale, L.unknownError]);
    SP_REACT.useEffect(() => {
        if (visible)
            refresh();
    }, [visible, refresh]);
    SP_REACT.useEffect(() => {
        const onExternalRefresh = () => {
            if (visible)
                refresh();
        };
        stateRefreshListeners.add(onExternalRefresh);
        return () => {
            stateRefreshListeners.delete(onExternalRefresh);
        };
    }, [visible, refresh]);
    const prevPage = SP_REACT.useRef(null);
    SP_REACT.useEffect(() => {
        if (prevPage.current === "check" && page === null) {
            refresh();
        }
        prevPage.current = page;
    }, [page, refresh]);
    // Read current Steam launch options for the active Proton game when a recommended launch flag exists
    const runningRecArg = SP_REACT.useMemo(() => {
        if (!Number.isFinite(runningAppid) || !state)
            return "";
        const g = state.games.find((x) => x.appid === runningAppid);
        return g && !g.native_vk ? g.recommended_arg || "" : "";
    }, [runningAppid, state]);
    SP_REACT.useEffect(() => {
        if (!visible || page !== null || !Number.isFinite(runningAppid) || !runningRecArg)
            return;
        let stop = false;
        readLaunchOptions(runningAppid)
            .then((opts) => {
            if (!stop)
                setRunningOpts({ appid: runningAppid, opts });
        })
            .catch(() => { });
        return () => {
            stop = true;
        };
    }, [visible, page, runningAppid, runningRecArg, state?.games.find((g) => g.appid === runningAppid)?.installed]);
    SP_REACT.useEffect(() => {
        if (state?.download.state !== "running")
            return;
        let stop = false;
        let inFlight = false;
        const t = window.setInterval(async () => {
            if (stop || inFlight)
                return;
            inFlight = true;
            try {
                const r = await downloadProgress();
                if (stop || !r.ok || !r.download)
                    return;
                if (lastState)
                    setState({ ...lastState, download: r.download, assets_ready: !!r.assets_ready });
                if (r.download.state !== "running")
                    refresh();
            }
            finally {
                inFlight = false;
            }
        }, 400);
        return () => {
            stop = true;
            window.clearInterval(t);
        };
    }, [state?.download.state, refresh, setState]);
    const finishStagedDisable = async (appid) => {
        if (sharpTimer.current) {
            clearTimeout(sharpTimer.current);
            sharpTimer.current = null;
        }
        setSharpMoving((m) => (m?.appid === appid ? null : m));
        setArgNotice((n) => (n?.appid === appid ? null : n));
        let currentOpts;
        try {
            currentOpts = await readLaunchOptions(appid);
        }
        catch {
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
    const apply = async (game, on) => {
        if (!on)
            return finishStagedDisable(game.appid);
        let currentOpts;
        try {
            currentOpts = await readLaunchOptions(game.appid);
        }
        catch {
            setFailed((f) => ({ ...f, [game.appid]: L.steamLaunchOptsFail }));
            return L.steamLaunchOptsFail;
        }
        const r = take(await enableGame(game.appid, currentOpts), game.appid);
        if (!r.ok)
            return reason(r, L.unknownError);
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
    const applyLaunchArg = async (game, arg, enable) => {
        if (argBusy || busy !== null)
            return;
        setArgBusy(true);
        try {
            let currentOpts;
            try {
                currentOpts = await readLaunchOptions(game.appid);
            }
            catch {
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
        }
        finally {
            setArgBusy(false);
        }
    };
    const toggle = async (game, on) => {
        if (busy !== null || argBusy)
            return;
        setBusy(game.appid);
        try {
            await apply(game, on);
        }
        finally {
            setBusy(null);
        }
    };
    const removeOld = async (game) => {
        if (busy !== null || argBusy)
            return;
        setBusy(game.appid);
        try {
            const r = take(await removeManual(game.appid), game.appid);
            if (r.ok)
                notify(PLUGIN_DISPLAY_NAME, L.removedOldToast(game.name));
        }
        finally {
            setBusy(null);
        }
    };
    const uninstallAll = async () => {
        if (busy !== null || argBusy || !state)
            return;
        const list = state.games.filter((g) => g.installed);
        setBusy(-1);
        let n = 0;
        let incomplete = false;
        try {
            for (const g of list) {
                setBulk(`${++n}/${list.length}`);
                if (await apply(g, false))
                    incomplete = true;
            }
        }
        finally {
            setBulk("");
            setBusy(null);
        }
        notify(PLUGIN_DISPLAY_NAME, incomplete ? L.uninstallAllIncompleteToast : L.uninstallAllDoneToast(n));
    };
    const [legacyNotice, setLegacyNotice] = SP_REACT.useState("");
    const cleanLegacy = async () => {
        if (busy !== null || argBusy || !state)
            return;
        setBusy(-1);
        setLegacyNotice("");
        const preserved = new Set();
        const unresolvedNotes = [];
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
                    if (r.error)
                        unresolvedNotes.push(r.error);
                    continue;
                }
                if (r.kept?.length)
                    r.kept.forEach((f) => preserved.add(f));
                if (r.unresolved) {
                    incomplete = true;
                    if (r.message)
                        unresolvedNotes.push(r.message);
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
        }
        finally {
            setBusy(null);
        }
        const keptList = Array.from(preserved);
        const uniqueNotes = Array.from(new Set(unresolvedNotes));
        if (uniqueNotes.length)
            setLegacyNotice(uniqueNotes.join(" "));
        if (keptList.length && uniqueNotes.length) {
            notify(PLUGIN_DISPLAY_NAME, L.legacyConflictToast(keptList.join(L.listSep)));
        }
        else if (keptList.length) {
            notify(PLUGIN_DISPLAY_NAME, L.legacyKeptToast(keptList.join(L.listSep)));
        }
        else if (incomplete) {
            notify(launchFail ? L.toastLaunchSaveFailedTitle : PLUGIN_DISPLAY_NAME, uniqueNotes[0] || L.pendingCleanupIncompleteToast);
        }
    };
    const cleanNativeResidual = async () => {
        if (busy !== null || argBusy || !state?.native_residual?.length)
            return;
        setBusy(-1);
        let cleaned = 0;
        let incomplete = false;
        try {
            for (const item of state.native_residual) {
                if (!(await finishStagedDisable(item.appid)))
                    cleaned += 1;
                else
                    incomplete = true;
            }
        }
        finally {
            setBusy(null);
        }
        notify(PLUGIN_DISPLAY_NAME, incomplete ? L.nativeResidualIncompleteToast : L.nativeResidualCleanedToast(cleaned));
    };
    const cleanPendingCleanups = async () => {
        if (busy !== null || argBusy || !state?.pending_cleanups?.length)
            return;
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
                        if (fin.ok)
                            cleaned += 1;
                        else
                            incomplete = true;
                    }
                    else {
                        cleaned += 1;
                    }
                }
                else {
                    if (!(await finishStagedDisable(item.appid)))
                        cleaned += 1;
                    else
                        incomplete = true;
                }
            }
        }
        finally {
            setBusy(null);
        }
        notify(PLUGIN_DISPLAY_NAME, incomplete ? L.pendingCleanupIncompleteToast : L.pendingCleanupDoneToast(cleaned));
    };
    const rescan = async () => {
        if (scanning)
            return;
        setScanning(true);
        take(await scanGames());
        setScanning(false);
    };
    const runComponentUpdate = async () => {
        if (updatingComp)
            return;
        setUpdatingComp(true);
        setCompNote(null);
        const r = take(await updateComponents());
        setUpdatingComp(false);
        if (r.ok) {
            const msg = r.summary || "OK";
            setCompNote({ ok: true, text: msg });
            notify(PLUGIN_DISPLAY_NAME, msg);
        }
        else {
            setCompNote({ ok: false, text: reason(r, L.unknownError) });
        }
    };
    const runCheckPluginUpdate = async () => {
        if (checkingPlugin)
            return;
        setCheckingPlugin(true);
        setPluginSaved(null);
        const r = await checkPluginUpdate();
        setCheckingPlugin(false);
        setPluginUpdate(r);
    };
    const runDownloadPluginUpdate = async (ver) => {
        if (downloadingPlugin)
            return;
        setDownloadingPlugin(true);
        const r = await downloadPluginUpdate(ver);
        setDownloadingPlugin(false);
        setPluginSaved(r);
        if (r.ok && r.path) {
            notify(PLUGIN_DISPLAY_NAME, L.pluginDownloadedNote(r.path.replace(/^\/home\/[^/]+/, "~"), !!r.reused, r.cleaned_old?.length || 0));
        }
    };
    const rescannedFor = SP_REACT.useRef(null);
    SP_REACT.useEffect(() => {
        if (!visible || !state?.scanned || scanning || !Number.isFinite(runningAppid))
            return;
        if (state.games.some((g) => g.appid === runningAppid))
            return;
        if (rescannedFor.current !== steamAppid) {
            rescannedFor.current = steamAppid;
            (async () => {
                const r = await resolveRunning(steamAppid);
                if (r.ok && r.appid !== undefined && r.appid !== steamAppid) {
                    setAlias((a) => ({ ...a, [steamAppid]: r.appid }));
                }
                else {
                    rescan();
                }
            })();
        }
        else if (!(steamAppid in alias)) {
            resolveRunning(steamAppid).then((r) => {
                if (r.ok && r.appid !== undefined && r.appid !== steamAppid) {
                    setAlias((a) => ({ ...a, [steamAppid]: r.appid }));
                }
            });
        }
    }, [visible, runningAppid, state?.scanned, state?.games.length, scanning]);
    const [restarting, setRestarting] = SP_REACT.useState(false);
    const [sharpMoving, setSharpMoving] = SP_REACT.useState(null);
    const sharpTimer = SP_REACT.useRef(null);
    SP_REACT.useEffect(() => () => {
        if (sharpTimer.current)
            clearTimeout(sharpTimer.current);
    }, []);
    const styleEl = SP_REACT.useMemo(() => SP_JSX.jsx("style", { children: CSS + steamCss() }), []);
    const sharpen = (g, value, wait = 0) => {
        if (sharpTimer.current)
            clearTimeout(sharpTimer.current);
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
    const restartNow = (g) => {
        if (restarting)
            return;
        confirmAction(L.restartConfirmTitle(g.name), L.restartConfirmDesc, L.restartConfirmOk, L.cancel, async () => {
            setRestarting(true);
            try {
                note(`Restart now: closing ${g.appid}`);
                const ok = await restartGame(g.appid, () => !!DFL.Router.MainRunningApp);
                note(ok ? `Restart now: started ${g.appid} again` : `Restart now: ${g.appid} didn't close`);
                if (!ok)
                    notify(PLUGIN_DISPLAY_NAME, L.restartFailedToast(g.name));
            }
            finally {
                setRestarting(false);
            }
        });
    };
    const wrap = (body) => (SP_JSX.jsxs("div", { className: "ds4-root", lang: L.langAttr, ref: rootRef, onFocus: onFocusReveal, children: [styleEl, body] }));
    if (!state) {
        return wrap(statusPlaceholder({
            title: PLUGIN_DISPLAY_NAME,
            label: L.starting,
            error,
            onRetry: refresh,
            retryLabel: L.retry,
        }));
    }
    // Subpage 1: Check Setup (top bar unified, no duplicate back bar!)
    if (page === "check" && checkId !== null) {
        const g = state.games.find((x) => x.appid === checkId);
        return wrap(SP_JSX.jsx(DFL.Focusable, { onCancelActionDescription: L.back, onCancelButton: (e) => {
                e.preventDefault();
                e.stopPropagation();
                navigate(null);
            }, children: SP_JSX.jsx(CheckPage, { appid: checkId, L: L, onMutated: refresh, onFix: async () => {
                    if (!g || busy !== null || argBusy)
                        return "";
                    setBusy(g.appid);
                    try {
                        if (g.installed) {
                            const offErr = await apply(g, false);
                            if (offErr)
                                return offErr;
                        }
                        return await apply({ ...g, installed: false }, true);
                    }
                    finally {
                        setBusy(null);
                    }
                } }) }));
    }
    // Subpage 2: About (top bar unified, no duplicate back bar!)
    if (page === "about") {
        return wrap(SP_JSX.jsxs(DFL.Focusable, { onCancelActionDescription: L.back, onCancelButton: (e) => {
                e.preventDefault();
                e.stopPropagation();
                navigate(null);
            }, children: [SP_JSX.jsx(DFL.PanelSection, { children: SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsxs("div", { className: "ds4-now good ds4-aboutcard", children: [SP_JSX.jsxs("div", { className: "ds4-nowtop", children: [SP_JSX.jsx("span", { className: "ds4-eyebrow", children: L.aboutEyebrow(state.variant) }), SP_JSX.jsx("span", { className: "ds4-state good", children: `v${state.version}` })] }), SP_JSX.jsx("div", { className: "ds4-nowtitle", children: PLUGIN_DISPLAY_NAME }), SP_JSX.jsx("div", { className: "ds4-note", children: L.aboutSummary }), SP_JSX.jsx("div", { className: "ds4-note soft", children: [
                                        state.optiscaler,
                                        state.native_vk_ready ? "fsr4up-vk 4.1.2" : "Proton Lite",
                                        state.unity_bridge ? `Unity Bridge ${state.unity_bridge}` : "",
                                        "REFramework 01482",
                                    ]
                                        .filter(Boolean)
                                        .join(" · ") })] }) }) }), SP_JSX.jsx("div", { className: "ds4-sect", children: L.creditsHeader }), SP_JSX.jsxs(DFL.PanelSection, { children: [infoRow("OptiScaler", L.creditOptiScaler(state.optiscaler)), infoRow(L.creditUbTitle, L.creditUbDesc(state.unity_bridge || "v0.5.2")), infoRow(L.creditFsr4upTitle, L.creditFsr4upDesc), infoRow(L.creditFsr4ModelTitle, L.creditFsr4ModelDesc), infoRow(L.creditRefTitle, L.creditRefDesc), infoRow(L.creditOpTitle, L.creditOpDesc(state.optipatcher)), infoRow(L.creditCompatTitle, L.creditCompatDesc(state.compat_count, state.compat_bridges, state.compat_date, state.compat_rules)), infoRow(L.creditLicenseTitle, L.creditLicenseDesc), infoRow(L.creditEditionSwitchTitle, L.creditEditionSwitchDesc)] })] }));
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
    const quickTuningRows = (g) => {
        const moving = sharpMoving?.appid === g.appid ? sharpMoving.value : undefined;
        const value = moving ?? g.sharpness ?? null;
        const showNl = Boolean(g.fsr4_nl || g.non_linear);
        const showUeDx11 = Boolean(g.ue_dx11 || g.ue_dx11_fix);
        const nlMode = g.fsr4_nl || "auto";
        const nlModeLabel = nlMode === "srgb" ? "sRGB" : nlMode === "pq" ? "PQ" : "Color Space";
        const nlKey = nlMode === "srgb" ? "FsrNonLinearSRGB" : nlMode === "pq" ? "FsrNonLinearPQ" : "FsrNonLinearColorSpace";
        const locked = busy !== null || argBusy;
        return (SP_JSX.jsxs(SP_JSX.Fragment, { children: [SP_JSX.jsx("div", { className: "ds4-sect", children: L.quickTuningHeader }), SP_JSX.jsxs(DFL.PanelSection, { children: [SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ToggleField, { label: L.customSharpness, checked: value !== null, disabled: locked, description: value === null ? L.sharpnessOffDesc : L.sharpnessOnDesc, onChange: (on) => {
                                    if (busy !== null || argBusy)
                                        return;
                                    sharpen(g, on ? SHARPNESS_START : null);
                                } }) }, "sharp-toggle"), value !== null && (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.SliderField, { label: L.sharpnessLevel, value: Math.round(value * 100), min: 0, max: 100, step: 5, showValue: true, disabled: locked, valueSuffix: "%", onChange: (v) => {
                                    if (busy !== null || argBusy)
                                        return;
                                    sharpen(g, v / 100, 400);
                                } }) }, "sharp-slider")), showNl && (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ToggleField, { label: L.nonLinearLabel(nlModeLabel), checked: !!g.non_linear, disabled: locked, description: g.non_linear ? L.nonLinearOnDesc(nlKey) : L.nonLinearOffDesc, onChange: async (on) => {
                                    if (busy !== null || argBusy)
                                        return;
                                    setBusy(g.appid);
                                    try {
                                        take(await setNonLinear(g.appid, on), g.appid);
                                    }
                                    finally {
                                        setBusy(null);
                                    }
                                } }) }, "nl-toggle")), showUeDx11 && (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ToggleField, { label: L.ueDx11FixLabel, checked: !!g.ue_dx11_fix, disabled: locked, description: g.ue_dx11_fix ? L.ueDx11FixOnDesc : L.ueDx11FixOffDesc, onChange: async (on) => {
                                    if (busy !== null || argBusy)
                                        return;
                                    setBusy(g.appid);
                                    try {
                                        const r = take(await setUeDx11Fix(g.appid, on), g.appid);
                                        if (!r.ok)
                                            notify(PLUGIN_DISPLAY_NAME, reason(r, L.unknownError));
                                    }
                                    finally {
                                        setBusy(null);
                                    }
                                } }) }, "ue-dx11-toggle")), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ToggleField, { label: L.overlayMenuLabel, checked: g.overlay_menu ?? !g.ubisoft, disabled: locked, description: (g.overlay_menu ?? !g.ubisoft) ? L.overlayMenuOnDesc : L.overlayMenuOffDesc, onChange: async (on) => {
                                    if (busy !== null || argBusy)
                                        return;
                                    setBusy(g.appid);
                                    try {
                                        take(await setOverlayMenu(g.appid, on), g.appid);
                                    }
                                    finally {
                                        setBusy(null);
                                    }
                                } }) }, "overlay-menu-toggle")] })] }));
    };
    const unityBridgeRows = (g) => {
        const enabled = !!g.unity_bridge;
        return (SP_JSX.jsxs(SP_JSX.Fragment, { children: [SP_JSX.jsx("div", { className: "ds4-sect", children: L.unitySectionHeader }), SP_JSX.jsxs(DFL.PanelSection, { children: [SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ToggleField, { label: L.unityBridgeLabel, description: L.unityBridgeDesc, checked: enabled, disabled: busy !== null || argBusy, onChange: async (on) => {
                                    if (busy !== null || argBusy)
                                        return;
                                    setBusy(g.appid);
                                    try {
                                        const r = take(await setUnityBridge(g.appid, on), g.appid);
                                        if (!r.ok)
                                            notify(PLUGIN_DISPLAY_NAME, reason(r, L.unknownError));
                                    }
                                    finally {
                                        setBusy(null);
                                    }
                                } }) }, "ub-toggle"), enabled && (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ToggleField, { label: L.unityForceTaaLabel, description: L.unityForceTaaDesc, checked: !!g.unity_force_taa, disabled: busy !== null || argBusy, onChange: async (on) => {
                                    if (busy !== null || argBusy)
                                        return;
                                    setBusy(g.appid);
                                    try {
                                        take(await setUnityForceTaa(g.appid, on), g.appid);
                                    }
                                    finally {
                                        setBusy(null);
                                    }
                                } }) }, "ub-ftaa"))] })] }));
    };
    const gameCard = () => {
        const head = (title, pill, dim = false) => (SP_JSX.jsxs(SP_JSX.Fragment, { children: [SP_JSX.jsxs("div", { className: "ds4-nowtop", children: [SP_JSX.jsx("span", { className: "ds4-eyebrow", children: L.nowPlaying }), pill && SP_JSX.jsx(StatusPill, { tone: pill[0], label: pill[1], isRestart: pill[1] === L.pillRestart })] }), SP_JSX.jsx("div", { className: `ds4-nowtitle${dim ? " dim" : ""}`, children: title })] }));
        if (!running) {
            return (SP_JSX.jsxs("div", { className: "ds4-now dim", children: [head(L.noGameRunning, null, true), SP_JSX.jsx("div", { className: "ds4-note", children: L.noGameRunningNote })] }));
        }
        if (!current && !scanning && state.linux?.includes(runningAppid)) {
            return (SP_JSX.jsxs("div", { className: "ds4-now warn", children: [head(running.display_name, ["warn", L.pillLinuxNative]), SP_JSX.jsx("div", { className: "ds4-note", children: state.linux_note })] }));
        }
        if (!current) {
            return (SP_JSX.jsxs("div", { className: "ds4-now dim", children: [head(running.display_name, scanning ? ["", L.pillScanning] : ["", L.pillNotFound]), SP_JSX.jsx("div", { className: "ds4-note", children: scanning ? L.scanningGameNote : L.notFoundGameNote })] }));
        }
        const now = live && live.appid === current.appid ? live : null;
        const liteMissingNative = !!current.native_vk && !current.native_ready && !current.installed && !current.broken;
        const blocked = (!!(current.anticheat || current.broken) && !current.installed) ||
            (current.manual_optiscaler && !current.installed);
        const isUnityCandidate = !current.native_vk && !!current.unity && (!current.upscalers.length || !!current.unity_bridge);
        const pill = current.anticheat && !current.installed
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
        const noteText = current.anticheat && !current.installed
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
        const compatIsWarn = current.compat.startsWith("OptiScaler 社区") || current.compat.startsWith("OptiScaler community");
        const tel = !blocked && !liteMissingNative ? buildTelemetry(current, now, L) : null;
        const installBtnText = current.installed
            ? current.native_vk
                ? L.uninstallNativeBtn
                : L.uninstallBtn
            : isUnityCandidate && current.unity_bridge
                ? L.installWithUnityBtn
                : L.installBtn;
        return (SP_JSX.jsxs("div", { className: `ds4-now ${pill?.[0] ?? ""}`, children: [head(current.name, pill && pill[1] ? pill : null), tel ? (SP_JSX.jsxs("div", { className: "ds4-metrics", children: [SP_JSX.jsxs("div", { className: "ds4-metric", children: [SP_JSX.jsx("div", { className: "ds4-metric-lbl", children: L.metricChannel }), SP_JSX.jsxs("div", { className: "ds4-metric-stack", children: [SP_JSX.jsx("div", { className: "ds4-metric-val", children: tel.chTop }), SP_JSX.jsx(ShortDownArrow, {}), SP_JSX.jsx("div", { className: "ds4-metric-val sub", children: tel.chBottom })] })] }), SP_JSX.jsxs("div", { className: "ds4-metric", children: [SP_JSX.jsx("div", { className: "ds4-metric-lbl", children: tel.m2Label }), SP_JSX.jsxs("div", { className: "ds4-metric-stack", children: [SP_JSX.jsx("div", { className: "ds4-metric-val", children: tel.m2Top }), SP_JSX.jsx(ShortDownArrow, {}), SP_JSX.jsx("div", { className: "ds4-metric-val sub", children: tel.m2Bottom })] })] })] })) : (SP_JSX.jsx("div", { className: "ds4-nowmeta", children: current.anticheat
                        ? L.antiCheatBlockedMeta(current.anticheat)
                        : current.broken && !current.installed
                            ? current.native_vk
                                ? L.unsupportedNativeMeta
                                : L.incompatibleMeta
                            : current.upscalers.join(" · ") || L.noStandaloneDll })), !blocked && (SP_JSX.jsx(DFL.DialogButton, { onGamepadFocus: keepInView, className: `ds4-primary${current.installed ? " quiet" : ""}`, disabled: busy !== null || argBusy || (!current.installed && !canInstall), onClick: () => toggle(current, !current.installed), children: busy === current.appid ? L.working : installBtnText })), current.manual_optiscaler && !current.installed && (SP_JSX.jsx(DFL.DialogButton, { onGamepadFocus: keepInView, className: `ds4-primary${blocked ? "" : " next"}`, disabled: busy !== null || argBusy, onClick: () => removeOld(current), children: busy === current.appid ? L.working : L.removeOldOptiBtn })), current.installed && !current.pending_uninstall && now?.status === "restart" && (SP_JSX.jsx(DFL.DialogButton, { onGamepadFocus: keepInView, className: `ds4-primary${blocked ? "" : " next"}`, disabled: restarting, onClick: () => restartNow(current), children: restarting ? L.restartingBtn : L.restartNowBtn })), !blocked &&
                    !current.native_vk &&
                    !current.pending_uninstall &&
                    current.recommended_arg &&
                    runningOpts?.appid === current.appid &&
                    !hasLaunchArg(runningOpts.opts, current.recommended_arg) && (SP_JSX.jsxs(SP_JSX.Fragment, { children: [SP_JSX.jsx(DFL.DialogButton, { onGamepadFocus: keepInView, className: `ds4-primary next${current.recommended_arg_required ? "" : " quiet"}`, disabled: argBusy || busy !== null, onClick: () => applyLaunchArg(current, current.recommended_arg, true), children: argBusy
                                ? L.updatingLaunchArgBtn
                                : L.addLaunchArgBtn(current.recommended_arg, !!current.recommended_arg_required) }), SP_JSX.jsx("div", { className: "ds4-tipbox", children: L.addLaunchArgRestartHint })] })), argNotice?.appid === current.appid && SP_JSX.jsx("div", { className: "ds4-note good", children: argNotice.text }), failed[current.appid] && SP_JSX.jsx("div", { className: "ds4-note bad", children: failed[current.appid] }), SP_JSX.jsx("div", { className: `ds4-note${now?.status === "inactive" || (!current.installed && current.turned_off) ? " bad" : ""}`, children: noteText }), showTip && SP_JSX.jsx("div", { className: "ds4-tipbox", children: current.tip }), current.compat && SP_JSX.jsx("div", { className: `ds4-tipbox${compatIsWarn ? " bad" : ""}`, children: current.compat }), current.installed && (SP_JSX.jsxs("div", { className: "ds4-cardfoot", children: [SP_JSX.jsx(DFL.DialogButton, { onGamepadFocus: keepInView, className: "ds4-textbtn", onClick: () => {
                                setCheckId(current.appid);
                                navigate("check");
                            }, children: L.checkSetupLink }), now?.status === "active" && SP_JSX.jsx("span", { className: "ds4-eyebrow", children: L.liveMonitorHint })] }))] }));
    };
    const linkRow = (label, onActivate, description, tone = "", key = label) => (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { focusable: true, highlightOnFocus: true, onActivate: onActivate, className: "ds4-linkrow", label: SP_JSX.jsx("span", { className: `ds4-linklabel ${tone}`, children: label }), description: description, childrenLayout: "inline", childrenContainerWidth: "min", verticalAlignment: "center", children: SP_JSX.jsx("span", { className: "ds4-chev", children: "\u203A" }) }) }, key));
    const gameRow = (g) => {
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
            return (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { focusable: true, className: "ds4-gameoff", label: SP_JSX.jsx("span", { className: "ds4-gamerow", children: SP_JSX.jsx("span", { children: g.name }) }), description: SP_JSX.jsxs("span", { className: `ds4-gamesub${g.anticheat || g.broken || g.turned_off ? " bad" : ""}`, children: [SP_JSX.jsx("span", { className: `ds4-tag ${bTone}`, children: bLabel }), subText && SP_JSX.jsx("span", { children: subText })] }) }) }, `r${g.appid}`));
        }
        return (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ToggleField, { label: SP_JSX.jsx("span", { className: "ds4-gamerow", children: SP_JSX.jsx("span", { children: g.name }) }), description: SP_JSX.jsxs(SP_JSX.Fragment, { children: [SP_JSX.jsxs("span", { className: "ds4-gamesub", children: [SP_JSX.jsx("span", { className: `ds4-state ${tone}`, children: label }), SP_JSX.jsx("span", { className: `ds4-tag ${bTone}`, children: bLabel }), extra && SP_JSX.jsx("span", { className: "ds4-extra", children: extra })] }), failure(failed[g.appid])] }), checked: true, disabled: busy !== null || argBusy, onChange: (on) => {
                    if (!on)
                        toggle(g, false);
                } }) }, `r${g.appid}`));
    };
    const pluginUpdateCard = () => {
        if (!pluginUpdate)
            return null;
        if (!pluginUpdate.ok) {
            return (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx("div", { className: "ds4-note bad", style: { padding: "0 14px 6px" }, children: pluginUpdate.error || L.unknownError }) }, "pu-err"));
        }
        if (!pluginUpdate.update_available) {
            return (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx("div", { className: "ds4-note good", style: { padding: "0 14px 6px" }, children: pluginUpdate.message || L.pluginUpToDate(state.variant, state.version) }) }, "pu-same"));
        }
        const ver = pluginUpdate.latest_version || "";
        return (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsxs("div", { className: "ds4-card", children: [SP_JSX.jsx("div", { className: "ds4-cardlabel", children: L.pluginUpdateFoundTitle(ver, state.variant) }), pluginUpdate.release_notes && (SP_JSX.jsx(ReleaseNotesBox, { raw: pluginUpdate.release_notes, lang: lang, L: L, onFocus: keepInView })), pluginUpdate.download_available ? (SP_JSX.jsx(DFL.DialogButton, { onGamepadFocus: keepInView, className: "ds4-primary", disabled: downloadingPlugin, onClick: () => runDownloadPluginUpdate(ver), children: downloadingPlugin
                            ? L.downloadingPluginUpdateBtn
                            : L.downloadPluginUpdateBtn(ver, MB(pluginUpdate.size || 0)) })) : (SP_JSX.jsx("div", { className: "ds4-note", children: pluginUpdate.message })), pluginSaved && (SP_JSX.jsx("div", { className: `ds4-note ${pluginSaved.ok ? "good" : "bad"}`, children: pluginSaved.ok && pluginSaved.path
                            ? L.pluginDownloadedNote(pluginSaved.path.replace(/^\/home\/[^/]+/, "~"), !!pluginSaved.reused, pluginSaved.cleaned_old?.length || 0)
                            : pluginSaved.error || L.unknownError }))] }) }, "pu-new"));
    };
    const showUnitySection = !!current &&
        !current.native_vk &&
        !current.pending_uninstall &&
        !current.anticheat &&
        !current.broken &&
        !!current.unity &&
        ((current.installed && !!current.unity_bridge) ||
            (experimentalOn && (!current.upscalers.length || !!current.unity_bridge)));
    const tabsBar = (SP_JSX.jsx("div", { className: "ds4-tabs-wrap", children: SP_JSX.jsxs(DFL.Focusable, { "flow-children": "horizontal", className: "ds4-seg", children: [SP_JSX.jsx(DFL.DialogButton, { className: `ds4-seg-btn${tab === "overview" ? " active" : ""}`, onClick: () => setTab("overview"), children: L.tabOverview }), SP_JSX.jsxs(DFL.DialogButton, { className: `ds4-seg-btn${tab === "library" ? " active" : ""}`, onClick: () => setTab("library"), children: [SP_JSX.jsx("span", { children: L.tabLibrary }), library.length > 0 && SP_JSX.jsx("span", { className: "ds4-tab-cnt", children: library.length })] }), SP_JSX.jsx(DFL.DialogButton, { className: `ds4-seg-btn${tab === "settings" ? " active" : ""}`, onClick: () => setTab("settings"), children: L.tabSettings })] }) }));
    return wrap(SP_JSX.jsxs(SP_JSX.Fragment, { children: [tabsBar, tab === "overview" && (SP_JSX.jsxs(SP_JSX.Fragment, { children: [SP_JSX.jsxs("div", { className: "ds4-status", children: [SP_JSX.jsx("span", { className: `ds4-dot ${state.assets_ready ? "good" : "warn"}` }), SP_JSX.jsx("span", { children: state.assets_ready ? L.ready : L.needsSetup }), activeCount > 0 && SP_JSX.jsx("span", { className: "ds4-statusn", children: L.activeCountSuffix(activeCount) }), compatTotal > 0 && SP_JSX.jsx("span", { className: "ds4-ver", children: L.compatStripCount(compatTotal) })] }), state.legacy.length > 0 && (SP_JSX.jsx(DFL.PanelSection, { children: SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsxs("div", { className: "ds4-card warn", children: [SP_JSX.jsx("div", { className: "ds4-cardlabel", children: L.beforeStart }), SP_JSX.jsx("div", { className: "ds4-game", children: L.cleanLegacyTitle }), SP_JSX.jsx("div", { className: "ds4-note", style: { marginBottom: 10 }, children: L.cleanLegacyDesc(state.legacy.length) }), legacyNotice && (SP_JSX.jsx("div", { className: "ds4-note bad", style: { marginBottom: 10 }, children: legacyNotice })), SP_JSX.jsx(DFL.DialogButton, { onGamepadFocus: keepInView, className: "ds4-primary", disabled: busy !== null || argBusy, onClick: cleanLegacy, children: busy === -1 ? L.cleaning : L.cleanNow })] }) }) })), state.native_residual && state.native_residual.length > 0 && (SP_JSX.jsx(DFL.PanelSection, { children: SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsxs("div", { className: "ds4-card warn", children: [SP_JSX.jsx("div", { className: "ds4-cardlabel", children: L.beforeStart }), SP_JSX.jsx("div", { className: "ds4-game", children: L.nativeResidualTitle }), SP_JSX.jsx("div", { className: "ds4-note", style: { marginBottom: 10 }, children: L.nativeResidualDesc(state.native_residual.length, state.native_residual.map((x) => x.name).join(L.listSep)) }), SP_JSX.jsx(DFL.DialogButton, { onGamepadFocus: keepInView, className: "ds4-primary", disabled: busy !== null || argBusy, onClick: cleanNativeResidual, children: busy === -1 ? L.cleaning : L.cleanNativeResidualBtn })] }) }) })), state.pending_cleanups && state.pending_cleanups.length > 0 && (SP_JSX.jsx(DFL.PanelSection, { children: SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsxs("div", { className: "ds4-card warn", children: [SP_JSX.jsx("div", { className: "ds4-cardlabel", children: L.beforeStart }), SP_JSX.jsx("div", { className: "ds4-game", children: L.pendingCleanupTitle }), SP_JSX.jsx("div", { className: "ds4-note", style: { marginBottom: 10 }, children: L.pendingCleanupDesc(state.pending_cleanups.length, state.pending_cleanups.map((x) => x.name).join(L.listSep), state.pending_cleanups.some((x) => x.kind === "sync"), state.pending_cleanups.some((x) => x.kind !== "sync")) }), SP_JSX.jsx(DFL.DialogButton, { onGamepadFocus: keepInView, className: "ds4-primary", disabled: busy !== null || argBusy, onClick: cleanPendingCleanups, children: busy === -1 ? L.cleaning : L.retryPendingCleanupBtn })] }) }) })), !state.assets_ready && (SP_JSX.jsx(DFL.PanelSection, { children: SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsxs("div", { className: "ds4-card", children: [SP_JSX.jsx("div", { className: "ds4-cardlabel", children: L.firstSetup }), SP_JSX.jsx("div", { className: "ds4-game", children: dl.state === "running" ? L.downloadingTitle(MB(dl.done), MB(dl.total)) : L.downloadTitle }), SP_JSX.jsx("div", { className: "ds4-note", style: { marginBottom: 10 }, children: L.downloadDesc(MB(dl.total)) }), dl.state === "running" ? (SP_JSX.jsx(DFL.DialogButton, { onGamepadFocus: keepInView, className: "ds4-primary quiet", onClick: async () => take(await cancelDownload(), "download"), children: L.cancelDownload })) : (SP_JSX.jsx(DFL.DialogButton, { onGamepadFocus: keepInView, className: "ds4-primary", onClick: async () => {
                                            const prevDl = dl;
                                            setState({ ...state, download: { ...dl, state: "running", error: "" } });
                                            const r = take(await downloadAssets(), "download");
                                            if (!r.ok && !r.state) {
                                                setState({ ...(lastState ?? state), download: prevDl });
                                            }
                                        }, children: L.acceptAndDownload })), failed.download && SP_JSX.jsx("div", { className: "ds4-note bad", children: failed.download }), dl.state === "error" && dl.error && dl.error !== failed.download && (SP_JSX.jsx("div", { className: "ds4-note bad", children: L.lastDownloadFailed(dl.error) }))] }) }) })), SP_JSX.jsx(DFL.PanelSection, { children: SP_JSX.jsx(DFL.PanelSectionRow, { children: gameCard() }) }), current?.installed && !current.pending_uninstall && !current.native_vk && quickTuningRows(current), showUnitySection && current && unityBridgeRows(current), state.assets_ready && installed.length === 0 && !running && (SP_JSX.jsx(DFL.PanelSection, { children: SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsxs("div", { className: "ds4-card ds4-howto", children: [SP_JSX.jsx("div", { className: "ds4-cardlabel", children: L.howToUse }), SP_JSX.jsx("div", { className: "ds4-note", children: L.step1 }), SP_JSX.jsx("div", { className: "ds4-note", children: L.step2 }), SP_JSX.jsx("div", { className: "ds4-note", children: L.step3 })] }) }) }))] })), tab === "library" && (SP_JSX.jsxs(SP_JSX.Fragment, { children: [SP_JSX.jsxs("div", { className: "ds4-status", children: [SP_JSX.jsx("span", { className: `ds4-dot ${activeCount > 0 ? "good" : ""}` }), SP_JSX.jsx("span", { children: !state.scanned || scanning
                                    ? L.scanningLibrary
                                    : library.length
                                        ? L.totalCompatibleGames(library.length)
                                        : L.noCompatibleGames }), installed.length > 0 && (SP_JSX.jsx("span", { className: "ds4-ver", children: L.installedCount(installed.length, activeCount) }))] }), installed.length > 0 && (SP_JSX.jsxs(SP_JSX.Fragment, { children: [SP_JSX.jsx("div", { className: "ds4-sect", children: L.installedSection(installed.length) }), SP_JSX.jsx(DFL.PanelSection, { children: installed.flatMap((g) => [
                                    gameRow(g),
                                    SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { focusable: true, highlightOnFocus: true, className: "ds4-sublink", onActivate: () => {
                                                setCheckId(g.appid);
                                                navigate("check");
                                            }, label: SP_JSX.jsx("span", { className: "ds4-sublabel", children: L.checkSetupTitle }), childrenLayout: "inline", childrenContainerWidth: "min", verticalAlignment: "center", children: SP_JSX.jsx("span", { className: "ds4-chev", children: "\u203A" }) }) }, `c${g.appid}`),
                                ]) })] })), available.length > 0 && (SP_JSX.jsxs(SP_JSX.Fragment, { children: [SP_JSX.jsx("div", { className: "ds4-sect", children: L.availableSection(available.length) }), SP_JSX.jsx(DFL.PanelSection, { children: installed.length > 0 && !moreOpen ? (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { focusable: true, highlightOnFocus: true, onActivate: () => setMoreOpen(true), className: "ds4-morerow", label: L.moreGamesToggle(false, available.length), description: L.moreGamesDesc, childrenLayout: "inline", childrenContainerWidth: "min", verticalAlignment: "center", children: SP_JSX.jsx("span", { className: "ds4-chev", children: "\u203A" }) }) }, "games-more")) : (available.map((g) => gameRow(g))) })] })), state.scanned && !scanning && !library.length && (SP_JSX.jsx(DFL.PanelSection, { children: SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx("div", { className: "ds4-card dim", children: SP_JSX.jsx("div", { className: "ds4-note", style: { marginTop: 0 }, children: L.noneSetUpYet }) }) }) }))] })), tab === "settings" && (SP_JSX.jsxs(SP_JSX.Fragment, { children: [SP_JSX.jsx("div", { className: "ds4-sect", children: L.settingsHeader }), SP_JSX.jsxs(DFL.PanelSection, { children: [SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.DropdownItem, { label: L.languageLabel, rgOptions: L.languageOptions.map(([data, label]) => ({ data, label })), selectedOption: settings.language || "auto", onChange: async (o) => take(await setSetting("language", o.data), "settings") }) }, "set-lang"), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ToggleField, { label: L.sessionToastLabel, checked: settings.session_toast, onChange: async (on) => take(await setSetting("session_toast", on), "settings") }) }, "set-toast"), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ToggleField, { label: L.overlayLabel, checked: settings.overlay, onChange: async (on) => take(await setSetting("overlay", on), "settings") }) }, "set-overlay"), settings.overlay && (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.DropdownItem, { label: L.overlaySizeLabel, rgOptions: L.overlaySizes.map(([data, label]) => ({ data, label })), selectedOption: overlaySizeVal, onChange: async (o) => take(await setSetting("overlay_size", o.data), "settings") }) }, "set-size")), settings.overlay && (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.DropdownItem, { label: L.overlayPosLabel, rgOptions: L.overlayCorners.map(([data, label]) => ({ data, label })), selectedOption: settings.overlay_pos, onChange: async (o) => take(await setSetting("overlay_pos", o.data), "settings") }) }, "set-pos")), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ToggleField, { label: L.watermarkLabel, checked: settings.watermark, onChange: async (on) => take(await setSetting("watermark", on), "settings") }) }, "set-watermark"), failed.settings && (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx("div", { className: "ds4-note bad", style: { padding: "0 14px 6px" }, children: failed.settings }) }, "set-err"))] }), SP_JSX.jsx("div", { className: "ds4-sect", children: L.experimentalHeader }), SP_JSX.jsxs(DFL.PanelSection, { children: [SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ToggleField, { label: L.experimentalToggleLabel, description: L.experimentalToggleDesc, checked: experimentalOn, onChange: async (on) => take(await setSetting("experimental", on), "settings") }) }, "set-exp"), experimentalOn && (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx("div", { className: "ds4-note soft", style: { padding: "0 14px 6px", marginTop: 0 }, children: L.experimentalSummaryNote }) }, "set-exp-note"))] }), SP_JSX.jsx("div", { className: "ds4-sect", children: L.moreHeader }), SP_JSX.jsxs(DFL.PanelSection, { children: [linkRow(updatingComp ? L.updatingComponentsLabel : L.updateComponentsLabel, runComponentUpdate, L.updateComponentsDesc(state.optiscaler, state.optipatcher, state.unity_bridge_cached ? state.unity_bridge : undefined, compatTotal, state.compat_date), "", "more-update-comp"), compNote && (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx("div", { className: `ds4-note ${compNote.ok ? "good" : "bad"}`, style: { padding: "0 14px 6px" }, children: compNote.text }) }, "comp-note")), linkRow(checkingPlugin ? L.checkingPluginUpdateLabel : L.checkPluginUpdateLabel, runCheckPluginUpdate, L.checkPluginUpdateDesc(state.variant, state.version), "", "more-check-plugin"), pluginUpdateCard(), linkRow(scanning ? L.rescanningLabel : L.rescanLabel, rescan, undefined, "", "more-rescan"), installed.length > 0 &&
                                linkRow(busy === -1 && bulk ? L.uninstallingAllLabel(bulk) : L.uninstallAllLabel, uninstallAll, L.uninstallAllDesc, "danger", "more-uninstall"), linkRow(L.aboutLabel, () => navigate("about"), L.aboutVersionDesc(state.version, state.variant), "", "more-about")] })] }))] }));
};
const DeckScaleIcon = () => (SP_JSX.jsxs("svg", { xmlns: "http://www.w3.org/2000/svg", viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: "2", strokeLinecap: "round", strokeLinejoin: "round", style: { width: "1em", height: "1em" }, children: [SP_JSX.jsx("path", { d: "M4 16V8l6-4 6 4" }), SP_JSX.jsx("path", { d: "M13 11l7-7" }), SP_JSX.jsx("path", { d: "M15 4h5v5" }), SP_JSX.jsx("path", { d: "M9 19v-7h5" }), SP_JSX.jsx("path", { d: "M14 19v-7" }), SP_JSX.jsx("path", { d: "M9 15.5h7" })] }));
var index = definePlugin(() => {
    const watching = new Map();
    const hinted = new Set();
    const getL = () => stringsFor(resolveLang(lastState?.settings?.language ?? "auto", detectClientLocale()));
    const unwatch = (appid) => {
        const t = watching.get(appid);
        if (t !== undefined)
            window.clearTimeout(t);
        watching.delete(appid);
        hinted.delete(appid);
    };
    const check = (appid, name, n = 0) => {
        const prev = watching.get(appid);
        if (prev !== undefined)
            window.clearTimeout(prev);
        watching.set(appid, window.setTimeout(async () => {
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
        }, n < 36 ? 5000 : 30000));
    };
    const games = new Map();
    const lifetime = SteamClient.GameSessions.RegisterForAppLifetimeNotifications(async (n) => {
        if (n?.bRunning) {
            const res = await sessionStarted(n.unAppID);
            const id = res.appid ?? n.unAppID;
            games.set(n.unAppID, id);
            if (!res.managed)
                return;
            let toast = res.session_toast;
            let name = res.name;
            if (toast === undefined) {
                const r = await getState(detectClientLocale());
                if (r.state)
                    lastState = r.state;
                toast = r.state?.settings.session_toast;
                name = r.state?.games.find((g) => g.appid === id)?.name;
            }
            if (!toast)
                return;
            unwatch(id);
            check(id, name || getL().currentGameFallback);
            return;
        }
        const cachedId = games.get(n.unAppID);
        games.delete(n.unAppID);
        const id = cachedId !== undefined && cachedId !== n.unAppID
            ? cachedId
            : ((await resolveRunning(n.unAppID)).appid ?? cachedId ?? n.unAppID);
        unwatch(id);
        note(`game ${id} closed: reading its launch options`);
        const options = await readLaunchOptions(id).catch(() => null);
        const res = await sessionEnded(n.unAppID, options);
        if (!res.managed)
            return;
        const L = getL();
        const syncSessionLaunchOpts = async () => {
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
            }
            else if (res.retry) {
                if (await syncSessionLaunchOpts()) {
                    notify(L.toastRetryTitle, res.detail ?? L.toastRetryFallback);
                }
            }
            else {
                const synced = await syncSessionLaunchOpts();
                if (synced && res.verdict && !["lite", "unplayed"].includes(res.verdict)) {
                    notify(L.toastSessionInactiveTitle, res.detail ?? L.toastSessionInactiveFallback);
                }
            }
        }
        finally {
            stateRefreshListeners.forEach((fn) => fn());
        }
    });
    const backendNotice = (title, body) => notify(title, body);
    addEventListener("game_repaired", backendNotice);
    addEventListener("freeze_report", backendNotice);
    return {
        name: PLUGIN_DISPLAY_NAME,
        titleView: SP_JSX.jsx(TitleBar, {}),
        content: SP_JSX.jsx(Content, {}),
        icon: SP_JSX.jsx(DeckScaleIcon, {}),
        onDismount() {
            off(lifetime);
            removeEventListener("game_repaired", backendNotice);
            removeEventListener("freeze_report", backendNotice);
            [...watching.keys()].forEach(unwatch);
        },
    };
});

export { index as default };
