var _manifest = {"name":"FSR4Lite On SteamOS"};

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
// Copyright (c) 2026 x7c46 (manual updates & i18n locale handoff)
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
const cleanupLegacy = rpc("cleanup_legacy");
const removeManual = rpc("remove_manual");
const setSetting = rpc("set_setting");
const setSharpness = rpc("set_sharpness");
const setNonLinear = rpc("set_non_linear");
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
        const reg = SteamClient.Apps.RegisterForAppDetails(appid, (details) => {
            if (done)
                return;
            last = details?.strLaunchOptions ?? "";
            if (expected === undefined || last === expected)
                finish();
            else if (settleTimer === undefined)
                settleTimer = setTimeout(finish, 1000);
        });
    });
}
async function saveLaunchOptions(appid, options) {
    note(`saving launch options for ${appid}`);
    SteamClient.Apps.SetAppLaunchOptions(appid, options);
    const actual = await readLaunchOptions(appid, options).catch(() => null);
    return actual === options;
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

const ICON = { good: "✓", warn: "!", bad: "✕" };
const COLOR = { good: "#3fd68f", warn: "#f5c96b", bad: "#ff8a95" };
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
    const out = [];
    if (d.native_vk) {
        out.push(d.files_ok
            ? { tone: "good", title: L.chkNativeFilesOk, detail: L.chkNativeFilesOkDesc(d.native_target_so || "amd_fidelityfx_upscaler_vk.so") }
            : { tone: "bad", title: L.chkNativeFilesBad, detail: L.chkNativeFilesBadDesc, fixable: true });
        if (d.native_env_var) {
            const envEsc = d.native_env_var.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
            const hasEnv = new RegExp(`(?:^|\\s)${envEsc}=`, "i").test(options || "") && /%command%/.test(options || "");
            out.push(hasEnv
                ? { tone: "good", title: L.chkNativeEnvOk(d.native_env_var), detail: L.chkNativeEnvOkDesc }
                : { tone: "bad", title: L.chkNativeEnvBad(d.native_env_var), detail: L.chkNativeEnvBadDesc, fixable: true });
        }
        const hasLog = /(?:^|\s)FSR4UP_LOG=/.test(options || "") && /%command%/.test(options || "");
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
    const name = d.proxy.replace(/\.dll$/i, "").replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    out.push(new RegExp(`WINEDLLOVERRIDES=["']?([^\\s"']*[;,])?${name}(,[^;="']*)*=n\\b`, "i").test(options)
        ? { tone: "good", title: L.chkLaunchOk, detail: L.chkLaunchOkDesc }
        : { tone: "bad", title: L.chkLaunchBad, detail: L.chkLaunchBadDesc, fixable: true });
    if (/mako-run|\blsfg\b/i.test(options || "")) {
        out.push({ tone: "warn", title: L.chkThirdPartyLayerTitle, detail: L.chkThirdPartyLayerDesc });
    }
    if (d.rdr2_vulkan) {
        out.push({ tone: "bad", title: L.chkRdr2VulkanTitle, detail: L.chkRdr2VulkanDesc });
    }
    if (d.compat_dx12 === "linux_required") {
        const hasDx12 = /(?:^|\s)-dx12(?:\s|$)/i.test(options || "");
        out.push(hasDx12
            ? { tone: "good", title: L.chkCompatDx12OkTitle("-dx12"), detail: L.chkCompatDx12OkDesc }
            : { tone: "bad", title: L.chkCompatDx12ReqTitle, detail: L.chkCompatDx12ReqDesc });
    }
    else if (d.compat_dx12 === "-dx12" || d.compat_dx12 === "-force-d3d12") {
        const arg = d.compat_dx12;
        const escaped = arg.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
        const hasArg = new RegExp(`(?:^|\\s)${escaped}(?:\\s|$)`, "i").test(options || "");
        out.push(hasArg
            ? { tone: "good", title: L.chkCompatDx12OkTitle(arg), detail: L.chkCompatDx12OkDesc }
            : { tone: "warn", title: L.chkCompatDx12RecTitle(arg), detail: L.chkCompatDx12RecDesc(arg) });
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
const CheckPage = ({ appid, onFix, L }) => {
    const [report, setReport] = SP_REACT.useState(null);
    const [options, setOptions] = SP_REACT.useState("");
    const [error, setError] = SP_REACT.useState("");
    const [working, setWorking] = SP_REACT.useState(false);
    const [saved, setSaved] = SP_REACT.useState("");
    const [details, setDetails] = SP_REACT.useState(false);
    const load = SP_REACT.useCallback(async () => {
        setError("");
        const [r, o] = await Promise.all([diagnose(appid), readLaunchOptions(appid).catch(() => "")]);
        if (r.ok && r.report) {
            setReport(r.report);
            setOptions(o);
        }
        else {
            setError(r.error ?? L.checkLoadError);
        }
    }, [appid, L.checkLoadError]);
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
    const fixable = report.installed && list.some((c) => c.fixable);
    const issues = list.filter((c) => c.tone !== "good").length;
    return (SP_JSX.jsxs(SP_JSX.Fragment, { children: [SP_JSX.jsx(DFL.PanelSection, { children: SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsxs("div", { className: "sml-card", children: [SP_JSX.jsx("div", { className: "sml-cardlabel", children: L.currentGameLabel }), SP_JSX.jsx("div", { className: "sml-game", children: report.name }), SP_JSX.jsx("div", { className: "sml-note", style: { marginBottom: 10 }, children: issues === 0 ? L.allChecksOk : L.checksNeedAttention(issues) }), SP_JSX.jsxs("div", { style: { display: "flex", flexDirection: "column", gap: 6 }, children: [fixable && (SP_JSX.jsx(DFL.DialogButton, { onGamepadFocus: keepInView, className: "sml-primary", onClick: async () => {
                                            if (working)
                                                return;
                                            setWorking(true);
                                            await onFix();
                                            setWorking(false);
                                            load();
                                        }, children: working ? L.fixing : L.fixSetupBtn })), SP_JSX.jsx(DFL.DialogButton, { onGamepadFocus: keepInView, className: "sml-primary quiet", onClick: async () => {
                                            const r = await saveReport(appid);
                                            setSaved(r.ok ? (r.saved ?? "") : (r.error ?? ""));
                                        }, children: L.saveReportBtn }), SP_JSX.jsx(DFL.DialogButton, { onGamepadFocus: keepInView, className: "sml-primary quiet", onClick: load, children: L.recheckBtn })] }), saved && (SP_JSX.jsxs("div", { className: "sml-note", children: [L.savedToPrefix, saved.replace(/^\/home\/[^/]+/, "~")] }))] }) }) }), SP_JSX.jsx("div", { className: "sml-sect", children: L.diagDetailsHeader }), SP_JSX.jsx(DFL.PanelSection, { children: list.map((c, i) => (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { focusable: true, className: "sml-inforow", label: SP_JSX.jsxs("span", { children: [SP_JSX.jsx("span", { style: { color: COLOR[c.tone], fontWeight: 500, marginRight: 8 }, children: ICON[c.tone] }), c.title] }), description: c.detail }) }, i))) }), report.log_lines.length > 0 && (SP_JSX.jsxs(DFL.PanelSection, { children: [SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { focusable: true, highlightOnFocus: true, className: "sml-linkrow", onActivate: () => setDetails(!details), label: report.native_vk ? L.nativeLogTitle : L.optiLogTitle, description: report.native_vk ? L.nativeLogDesc : L.optiLogDesc, childrenLayout: "inline", childrenContainerWidth: "min", verticalAlignment: "center", children: SP_JSX.jsx("span", { className: "sml-chev", style: { transform: details ? "rotate(90deg)" : "none" }, children: "\u203A" }) }) }, "log-head"), details && (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { focusable: true, className: "sml-logrow", bottomSeparator: "none", description: SP_JSX.jsx("div", { className: "sml-logbox", children: report.log_lines.join("\n") }) }) }, "log-body"))] }))] }));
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
            if (level <= 2 && /FSR4Lite/i.test(title))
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
            out.push(SP_JSX.jsx("strong", { className: "sml-relb", children: renderCodeOnly(inner) }, `b${k++}`));
        }
        else if (tok.startsWith("`") && tok.endsWith("`")) {
            out.push(SP_JSX.jsx("code", { className: "sml-relcode", children: tok.slice(1, -1) }, `c${k++}`));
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
        out.push(SP_JSX.jsx("code", { className: "sml-relcode", children: m[1] }, `ic${k++}`));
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
        rendered.push(SP_JSX.jsx("ul", { className: "sml-rellist", children: pendingItems.map((it, idx) => (SP_JSX.jsx("li", { className: "sml-relitem", children: renderInline(it) }, idx))) }, `ul${keyPrefix}`));
        pendingItems = [];
    };
    visible.forEach((b, i) => {
        if (b.kind === "item") {
            pendingItems.push(b.text);
            return;
        }
        flushItems(i);
        if (b.kind === "heading") {
            rendered.push(SP_JSX.jsx("div", { className: "sml-relhdr", children: b.text }, `h${i}`));
        }
        else {
            rendered.push(SP_JSX.jsx("p", { className: "sml-relp", children: renderInline(b.text) }, `p${i}`));
        }
    });
    flushItems(visible.length);
    return (SP_JSX.jsxs("div", { className: "sml-relnotes", children: [rendered, (hiddenCount > 0 || (expanded && totalItems > DEFAULT_VISIBLE_ITEMS)) && (SP_JSX.jsx(DFL.DialogButton, { onGamepadFocus: onFocus, className: "sml-textbtn sml-reltoggle", onClick: () => setExpanded((v) => !v), children: expanded ? L.releaseNotesLess : L.releaseNotesMore(hiddenCount) }))] }));
};

// SPDX-License-Identifier: BSD-3-Clause
// Copyright (c) 2026 x7c46
const PLUGIN_DISPLAY_NAME = "FSR4Lite On SteamOS";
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
    updateComponentsDesc: (opti, op, compatCount, compatDate) => `仅点击时联网，同步 OptiScaler、OptiPatcher 与社区兼容库并自动清理旧缓存。当前：${opti} · ${op}${compatCount ? ` · 兼容库 ${compatCount} 款${compatDate ? `（${compatDate}）` : ""}` : ""}`,
    checkPluginUpdateLabel: "手动检查插件更新",
    checkingPluginUpdateLabel: "正在检查 GitHub Release…",
    checkPluginUpdateDesc: (v, ver) => `当前：v${ver}（${v === "full" ? "完整版 Full" : "轻量版 Lite"}，仅匹配同版本更新）`,
    pluginUpToDate: (v, ver) => `已是最新${v === "full" ? "完整版" : "轻量版"}（v${ver}）。`,
    pluginUpdateFoundTitle: (ver, v) => `发现新版本 v${ver}（${v === "full" ? "完整版 Full" : "轻量版 Lite"}）`,
    downloadPluginUpdateBtn: (ver, sizeMb) => `下载 v${ver} 安装包到 Downloads（${sizeMb}）`,
    downloadingPluginUpdateBtn: "正在下载并校验 SHA-256…",
    pluginDownloadedNote: (p, reused, cleanedOld) => `${reused ? "已复用本地已校验安装包" : "已下载并校验完成"}：${p}${cleanedOld ? `（已自动清理 ${cleanedOld} 个旧版安装包）` : ""}。请前往 Decky → 开发者 → 从 ZIP 安装插件覆盖安装（已配置的游戏会完整保留）。`,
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
    creditCompatDesc: (count, date, rules) => `来源：OptiScaler Wiki Compatibility-List。已同步 ${count || 0} 款游戏${date ? `（${date}）` : ""}${rules ? `，含 ${rules} 款 SteamOS / FSR 4 自动规则与避坑提示` : ""}，可在「更多」中手动刷新。`,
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
const EN = {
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
    updateComponentsDesc: (opti, op, compatCount, compatDate) => `On-demand only. Syncs OptiScaler, OptiPatcher & Wiki compat list and cleans old caches. Current: ${opti} · ${op}${compatCount ? ` · ${compatCount} games${compatDate ? ` (${compatDate})` : ""}` : ""}`,
    checkPluginUpdateLabel: "Check for plugin update",
    checkingPluginUpdateLabel: "Checking GitHub Releases…",
    checkPluginUpdateDesc: (v, ver) => `Installed: v${ver} (${v === "full" ? "Full" : "Lite"} edition — matches same edition only)`,
    pluginUpToDate: (v, ver) => `Already on the latest ${v === "full" ? "Full" : "Lite"} edition (v${ver}).`,
    pluginUpdateFoundTitle: (ver, v) => `Update available: v${ver} (${v === "full" ? "Full" : "Lite"})`,
    downloadPluginUpdateBtn: (ver, sizeMb) => `Download v${ver} ZIP to Downloads (${sizeMb})`,
    downloadingPluginUpdateBtn: "Downloading & verifying SHA-256…",
    pluginDownloadedNote: (p, reused, cleanedOld) => `${reused ? "Reused verified ZIP" : "Saved verified ZIP"}: ${p}${cleanedOld ? ` (auto-removed ${cleanedOld} older ZIP(s))` : ""}. Install via Decky → Developer → Install Plugin from ZIP (your game setups stay intact).`,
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
    creditCompatDesc: (count, date, rules) => `Sourced from OptiScaler Wiki (${count || 0} games${date ? `, ${date}` : ""}${rules ? `, ${rules} with SteamOS / FSR 4 auto-rules & tips` : ""}); manually updatable under More.`,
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
function stringsFor(lang) {
    return lang === "en" ? EN : ZH;
}

// SPDX-License-Identifier: BSD-3-Clause
// Copyright (c) 2026 Steam Machine Life
// Copyright (c) 2026 x7c46 (SteamOS CJK/Latin typography & compact layout)

const CSS = `
.sml-root { --bg: #0d1117; --raised: #131920; --raised2: #1a2332; --line: rgba(255,255,255,.08);
  --accent: #1b9aff; --accent-hi: #2aa8ff; --text: #eef3f9; --soft: #9cb0c7; --mute: #6f849e;
  --good: #3fd68f; --good-tint: rgba(63,214,143,.12); --warn: #f5c96b; --warn-tint: rgba(245,201,107,.12);
  --bad: #ff8a95; --bad-tint: rgba(255,138,149,.12);
  --font: "Motiva Sans", "Noto Sans CJK SC", "Noto Sans SC", "Source Han Sans SC", "Source Han Sans CN", "PingFang SC", "Microsoft YaHei", sans-serif;
  font-family: var(--font); font-weight: 400; font-synthesis: none; -webkit-font-smoothing: antialiased;
  color: var(--text); padding: 0 2px 12px; box-sizing: border-box; width: 100%; min-width: 0; overflow-wrap: anywhere; }
.sml-root * { scroll-margin-top: 110px; scroll-margin-bottom: 20px; font-synthesis: none; }
.sml-dot { width: 9px; height: 9px; border-radius: 50%; flex-shrink: 0; background: var(--mute); }
.sml-dot.good { background: var(--good); box-shadow: 0 0 0 3px var(--good-tint); }
.sml-dot.warn { background: var(--warn); box-shadow: 0 0 0 3px var(--warn-tint); }
.sml-dot.bad { background: var(--bad); box-shadow: 0 0 0 3px var(--bad-tint); }
.sml-dot.live { animation: sml-pulse 2.4s ease-in-out infinite; }
@keyframes sml-pulse { 50% { box-shadow: 0 0 0 6px rgba(63,214,143,0); } }
@media (prefers-reduced-motion: reduce) { .sml-dot.live { animation: none; } }
.sml-pagebar { display: flex; align-items: center; justify-content: space-between; gap: 8px;
  margin: 2px 16px 8px; padding-bottom: 8px; border-bottom: 1px solid var(--line); }
.sml-root .sml-backbtn { width: auto !important; min-width: 0 !important; min-height: 32px !important;
  padding: 5px 12px 5px 9px !important; border-radius: 8px !important; border: 1px solid var(--line) !important;
  background: rgba(255,255,255,.07) !important; color: var(--text) !important; font-family: var(--font) !important;
  font-size: 13.5px !important; font-weight: 500 !important; line-height: 1.25 !important; white-space: nowrap !important; }
.sml-root .sml-backbtn:hover, .sml-root .sml-backbtn.gpfocus, .sml-root .sml-backbtn:focus {
  background: var(--accent) !important; border-color: var(--accent-hi) !important; color: #fff !important;
  box-shadow: 0 0 0 2px rgba(255,255,255,.85) !important; }
.sml-pagetitle { font-family: var(--font); font-size: 13px; font-weight: 500; letter-spacing: .02em; color: var(--soft); white-space: nowrap; }
.sml-card { position: relative; margin: 0 0 2px; padding: 12px 14px 12px 16px; border-radius: 12px; overflow: hidden;
  background: linear-gradient(180deg, rgba(255,255,255,.055), rgba(255,255,255,.02)); border: 1px solid var(--line); }
.sml-card::before { content: ""; position: absolute; left: 0; top: 0; bottom: 0; width: 3px; background: var(--accent); }
.sml-howto .sml-note { margin-top: 6px; }
.sml-eyebrow, .sml-cardlabel { font-family: var(--font); font-size: 12.5px; font-weight: 400; letter-spacing: .02em;
  text-transform: none; color: var(--soft); line-height: 1.3; white-space: nowrap; }
.sml-cardlabel { margin-bottom: 4px; }
.sml-game { font-family: var(--font); font-weight: 500; font-size: 18px; line-height: 1.3; color: #fff; word-break: break-word; }
.sml-note { font-family: var(--font); font-size: 13px; font-weight: 400; color: #b6c5d8; line-height: 1.48; margin-top: 7px; }
.sml-note.bad { color: var(--bad); }
.sml-note.good { color: var(--good); }
.sml-note.soft { color: var(--soft); font-size: 12.5px; font-weight: 400; margin-top: 5px; }
.sml-root .sml-primary { width: 100% !important; min-height: 40px !important; padding: 8px 12px !important; border-radius: 8px !important;
  border: none !important; background: var(--accent) !important; color: #fff !important; font-family: var(--font) !important;
  font-weight: 500 !important; font-size: 15px !important; line-height: 1.3 !important; letter-spacing: .01em !important; }
.sml-root .sml-primary:hover, .sml-root .sml-primary.gpfocus, .sml-root .sml-primary:focus { background: var(--accent-hi) !important;
  box-shadow: 0 0 0 2px #fff !important; }
.sml-root .sml-primary.quiet { background: rgba(255,255,255,.09) !important; }
.sml-root .sml-primary.quiet.gpfocus, .sml-root .sml-primary.quiet:focus { background: rgba(255,255,255,.18) !important; }
.sml-root .sml-primary:disabled { opacity: .45 !important; }
.sml-root .sml-primary.next { margin-top: 6px !important; }
.sml-gamerow { display: inline-flex; align-items: center; gap: 8px; min-width: 0; font-family: var(--font); font-weight: 500; font-size: 14.5px; }
.sml-root .sml-status { display: flex; align-items: center; gap: 6px; margin: 2px 16px 8px; padding: 0; background: none; border: none;
  border-radius: 0; font-family: var(--font); font-size: 13px; font-weight: 400; color: var(--soft); white-space: nowrap; }
.sml-status > span { flex-shrink: 0; }
.sml-status .sml-dot { width: 8px; height: 8px; box-shadow: none; }
.sml-statusn { color: var(--good); }
.sml-status .sml-ver { margin-left: auto; flex-shrink: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; font-size: 12px; font-weight: 400; color: var(--mute); }
.sml-root .sml-sect, .sml-hdr { display: flex; align-items: center; gap: 8px; padding: 12px 16px 4px; font-family: var(--font);
  font-weight: 500; font-size: 13px; letter-spacing: .03em; text-transform: none; color: var(--soft); }
.sml-hdr.inrow { padding: 0; width: 100%; }
.sml-count { margin-left: auto; padding-right: 4px; text-transform: none; letter-spacing: 0; font-size: 12.5px; font-weight: 400; color: var(--mute); }
.sml-count.good { color: var(--good); }
.sml-now { position: relative; margin: 0 0 2px; padding: 12px 14px 12px 16px; border-radius: 12px; overflow: hidden;
  background: linear-gradient(180deg, rgba(255,255,255,.055), rgba(255,255,255,.02)); border: 1px solid var(--line); box-shadow: none; }
.sml-now::before { content: ""; position: absolute; left: 0; top: 0; bottom: 0; width: 3px; background: var(--mute); }
.sml-now.good::before { background: var(--good); }
.sml-now.warn::before { background: var(--warn); }
.sml-now.bad::before { background: var(--bad); }
.sml-aboutcard .sml-nowtitle { margin-top: 4px; }
.sml-nowtop { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 6px 8px; min-height: 22px; }
.sml-now .sml-nowtitle { margin: 4px 0 0; font-family: var(--font); font-weight: 500; font-size: 18px; line-height: 1.3; color: #fff; word-break: break-word; }
.sml-now .sml-nowtitle.dim { color: var(--text); font-size: 17px; }
.sml-nowmeta { margin: 4px 0 10px; font-family: var(--font); font-size: 12.5px; font-weight: 400; color: var(--soft); }
.sml-nowmeta + .sml-note { margin-top: 0; }
.sml-now .sml-note { margin-top: 7px; font-size: 13px; }
.sml-root .sml-textbtn { display: inline-block !important; margin-top: 8px !important; width: auto !important; min-width: 0 !important;
  min-height: 0 !important; padding: 3px 8px 3px 0 !important; background: none !important; border: none !important; box-shadow: none !important;
  color: var(--accent) !important; font-family: var(--font) !important; font-size: 13.5px !important; font-weight: 500 !important; text-align: left !important; }
.sml-root .sml-textbtn.gpfocus, .sml-root .sml-textbtn:focus, .sml-root .sml-textbtn:hover { color: #fff !important; text-decoration: underline; }
.sml-gamesub { display: inline-flex; align-items: center; flex-wrap: wrap; gap: 6px 8px; margin-top: 2px; font-family: var(--font); font-size: 12.5px; font-weight: 400; color: var(--soft); }
.sml-gamesub.bad { color: var(--bad); }
.sml-gameoff .sml-gamerow { color: var(--soft); font-weight: 400; }
.sml-root .sml-sublink { padding-top: 5px !important; padding-bottom: 6px !important; min-height: 0 !important; }
.sml-root .sml-inforow, .sml-root .sml-linkrow, .sml-root .sml-morerow, .sml-root .sml-hdrrow { padding-top: 8px !important; padding-bottom: 8px !important; }
.sml-root .sml-logrow { padding-top: 2px !important; padding-bottom: 8px !important; }
.sml-sublabel { padding-left: 14px; font-family: var(--font); font-size: 13px; font-weight: 500; color: var(--accent); }
.sml-linklabel { font-family: var(--font); font-size: 14.5px; font-weight: 500; }
.sml-linklabel.danger { color: var(--bad); }
.sml-logbox { font-family: monospace; font-size: 11px; font-weight: 400; line-height: 1.4; white-space: pre-wrap; overflow-wrap: anywhere;
  padding: 8px 10px; border-radius: 6px; background: rgba(0,0,0,.28); border: 1px solid var(--line); color: var(--text); }
.sml-relnotes { margin: 6px 0 10px; padding: 8px 10px; border-radius: 8px;
  background: rgba(0,0,0,.22); border: 1px solid var(--line); }
.sml-relhdr { font-family: var(--font); font-size: 12px; font-weight: 500; color: var(--text);
  letter-spacing: .02em; margin: 0 0 5px; }
.sml-relhdr:not(:first-child) { margin-top: 8px; }
.sml-relp { font-family: var(--font); font-size: 12.5px; font-weight: 400; color: var(--soft);
  line-height: 1.48; margin: 0 0 5px; }
.sml-relp:last-child { margin-bottom: 0; }
.sml-rellist { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.sml-relitem { position: relative; padding-left: 11px; font-family: var(--font); font-size: 12.5px;
  font-weight: 400; color: #b6c5d8; line-height: 1.48; }
.sml-relitem::before { content: ""; position: absolute; left: 0; top: 7px; width: 4px; height: 4px;
  border-radius: 50%; background: var(--accent); opacity: .85; }
.sml-relb { font-weight: 500; color: var(--text); }
.sml-relcode { font-family: monospace; font-size: 11.5px; color: #d6e6f7;
  background: rgba(255,255,255,.07); padding: 0 4px; border-radius: 4px; }
.sml-root .sml-reltoggle { margin-top: 6px !important; font-size: 12.5px !important; }
.sml-root .sml-live, .sml-root .sml-state { display: inline-flex; align-items: center; gap: 6px; white-space: nowrap; flex-shrink: 0;
  border-radius: 99px; font-family: var(--font); font-weight: 500; letter-spacing: .01em; line-height: 1; color: #d6e2f0;
  background: linear-gradient(180deg, rgba(255,255,255,.10), rgba(255,255,255,.035)); border: 1px solid rgba(255,255,255,.13);
  box-shadow: inset 0 1px 0 rgba(255,255,255,.08), 0 2px 8px rgba(0,0,0,.25); backdrop-filter: none; }
.sml-root .sml-live { position: static; height: 24px; padding: 0 10px 0 8px; font-size: 12px; }
.sml-root .sml-state { height: 20px; padding: 0 8px 0 7px; font-size: 12px; vertical-align: 1px; }
.sml-root .sml-state::before { content: ""; width: 6px; height: 6px; border-radius: 50%; background: currentColor;
  box-shadow: 0 0 6px currentColor; opacity: .95; }
.sml-root .sml-live.good, .sml-root .sml-state.good { color: #63e6a6;
  background: linear-gradient(180deg, rgba(63,214,143,.24), rgba(63,214,143,.09)); border-color: rgba(63,214,143,.40); }
.sml-root .sml-live.warn, .sml-root .sml-state.warn { color: #f8d57f;
  background: linear-gradient(180deg, rgba(245,201,107,.24), rgba(245,201,107,.08)); border-color: rgba(245,201,107,.42); }
.sml-root .sml-live.bad, .sml-root .sml-state.bad { color: #ff9ca6;
  background: linear-gradient(180deg, rgba(255,138,149,.24), rgba(255,138,149,.08)); border-color: rgba(255,138,149,.42); }
.sml-root .sml-live .sml-dot { width: 7px; height: 7px; background: currentColor; box-shadow: 0 0 8px currentColor; }
.sml-root .sml-live svg { width: 13px; height: 13px; flex-shrink: 0; }
.sml-extra { color: var(--soft); }
.sml-chev { display: inline-block; font-size: 20px; font-weight: 400; line-height: 1; color: var(--soft); transition: transform .15s; }
`;
function steamCss() {
    const c = (m, k) => {
        const v = m?.[k];
        return v ? `.${v.split(" ")[0]}` : "";
    };
    const gd = DFL.gamepadDialogClasses;
    const qa = DFL.quickAccessControlsClasses;
    const [toggle, on, rail, sw, field, inner, flabel, desc] = [
        "Toggle", "On", "ToggleRail", "ToggleSwitch", "Field", "FieldChildrenInner", "FieldLabel", "FieldDescription",
    ].map((k) => c(gd, k));
    const [pSect, pTitle, pRow] = ["PanelSection", "PanelSectionTitle", "PanelSectionRow"].map((k) => c(qa, k));
    const rules = [];
    if (toggle && on && rail)
        rules.push(`.sml-root ${toggle}${on} ${rail} { background: #1b9aff !important; }`);
    if (toggle && rail)
        rules.push(`.sml-root ${toggle} ${rail} { border-radius: 99px !important; }`);
    if (toggle && on && sw)
        rules.push(`.sml-root ${toggle}${on} ${sw} { background: #fff !important; box-shadow: 0 1px 4px rgba(0,0,0,.4) !important; }`);
    if (field) {
        rules.push(`.sml-root ${field} { font-family: var(--font) !important; }`);
        rules.push(`.sml-root ${field}.gpfocus, .sml-root ${field}:focus-within { background: rgba(27,154,255,.14) !important; }`);
        rules.push(`.sml-root ${field}.sml-sublink { padding-top: 5px !important; padding-bottom: 6px !important; min-height: 0 !important; }`);
        rules.push(`.sml-root ${field}.sml-inforow, .sml-root ${field}.sml-linkrow, .sml-root ${field}.sml-morerow, .sml-root ${field}.sml-hdrrow { padding-top: 8px !important; padding-bottom: 8px !important; }`);
        rules.push(`.sml-root ${field}.sml-logrow { padding-top: 2px !important; padding-bottom: 8px !important; }`);
    }
    if (flabel)
        rules.push(`.sml-root ${flabel} { font-family: var(--font) !important; font-size: 14.5px !important; font-weight: 500 !important; line-height: 1.35 !important; color: var(--text) !important; }`);
    if (desc)
        rules.push(`.sml-root ${desc} { font-family: var(--font) !important; font-size: 12.5px !important; font-weight: 400 !important; line-height: 1.48 !important; color: var(--soft) !important; }`);
    if (pSect) {
        rules.push(`.sml-root ${pSect} { margin-bottom: 4px !important; padding-bottom: 4px !important; font-family: var(--font) !important; font-weight: 400 !important; }`);
        rules.push(`.sml-root ${pSect}:last-child { margin-bottom: 0 !important; padding-bottom: 0 !important; }`);
        rules.push(`.sml-root ${pSect}:empty { display: none !important; }`);
    }
    if (pTitle)
        rules.push(`.sml-root ${pTitle} { margin-top: 4px !important; padding-top: 4px !important; font-family: var(--font) !important; font-weight: 500 !important; }`);
    if (pRow) {
        rules.push(`.sml-root ${pRow} { font-family: var(--font) !important; font-weight: 400 !important; }`);
        rules.push(`.sml-root ${pRow}:empty { display: none !important; }`);
    }
    if (inner) {
        rules.push(`.sml-root ${inner} button:not(.sml-primary):not(.sml-backbtn) { background: rgba(27,154,255,.12) !important; color: #e8edf4 !important;
      border-radius: 8px !important; font-family: var(--font) !important; font-weight: 500 !important;
      font-size: 14px !important; letter-spacing: .01em !important; }`);
        rules.push(`.sml-root ${inner} button:not(.sml-primary):not(.sml-backbtn).gpfocus, .sml-root ${inner} button:not(.sml-primary):not(.sml-backbtn):focus {
      background: #1b9aff !important; color: #fff !important; }`);
    }
    return rules.join("\n");
}

const colors = { error: "#ff9ca6" };
const SHARPNESS_START = 0.3;
const MB = (b) => `${(b / 2 ** 20).toFixed(b < 10 * 2 ** 20 ? 1 : 0)} MB`;
let lastState = null;
const GAMES_OPEN = "fsr4lite.gamesOpen";
const readGamesOpen = () => {
    try {
        return window.localStorage?.getItem(GAMES_OPEN) !== "0";
    }
    catch {
        return true;
    }
};
const writeGamesOpen = (open) => {
    try {
        window.localStorage?.setItem(GAMES_OPEN, open ? "1" : "0");
    }
    catch {
        /* ignore */
    }
};
const infoRow = (label, description) => (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { focusable: true, className: "sml-inforow", label: label, description: description }) }, label));
const ActionButton = (props) => (SP_JSX.jsx(DFL.ButtonItem, { ...props, layout: "below", childrenContainerWidth: "max" }));
function PageHeader({ title, back, onBack, focus = false, }) {
    const ref = SP_REACT.useRef(null);
    SP_REACT.useEffect(() => {
        if (focus)
            ref.current?.querySelector("button")?.focus();
    }, []);
    return (SP_JSX.jsxs("div", { className: "sml-pagebar", ref: ref, children: [SP_JSX.jsxs(DFL.DialogButton, { className: "sml-backbtn", onGamepadFocus: keepInView, onClick: onBack, children: ["\u2039 ", back] }), SP_JSX.jsx("span", { className: "sml-pagetitle", children: title })] }));
}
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
const listed = (g) => g.upscalers.length > 0 || g.installed;
function chipFor(g, L) {
    if (!g.installed)
        return ["", ""];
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
const StatusPill = ({ tone, label, isRestart }) => (SP_JSX.jsxs("div", { className: `sml-live ${tone}`, children: [isRestart ? (SP_JSX.jsxs("svg", { "aria-hidden": "true", viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: "2.6", strokeLinecap: "round", strokeLinejoin: "round", children: [SP_JSX.jsx("path", { d: "M20 12a8 8 0 1 1-2.34-5.66" }), SP_JSX.jsx("path", { d: "M20 4v5h-5" })] })) : (SP_JSX.jsx("span", { className: `sml-dot ${tone}${tone === "good" ? " live" : ""}` })), label] }));
const rowChip = (g, live, L) => (g.installed && live?.appid === g.appid ? livePill(live.status, L) : null) ?? chipFor(g, L);
const Content = () => {
    const visible = useQuickAccessVisible();
    const [state, setStateRaw] = SP_REACT.useState(lastState);
    const [busy, setBusy] = SP_REACT.useState(null);
    const [scanning, setScanning] = SP_REACT.useState(false);
    const [bulk, setBulk] = SP_REACT.useState("");
    const [error, setError] = SP_REACT.useState("");
    const [failed, setFailed] = SP_REACT.useState({});
    const [page, setPage] = SP_REACT.useState(null);
    const [checkId, setCheckId] = SP_REACT.useState(null);
    const [open, setOpen] = SP_REACT.useState({});
    const [live, setLive] = SP_REACT.useState(null);
    // Manual updates state (strictly on-demand, zero background polling)
    const [updatingComp, setUpdatingComp] = SP_REACT.useState(false);
    const [compNote, setCompNote] = SP_REACT.useState(null);
    const [checkingPlugin, setCheckingPlugin] = SP_REACT.useState(false);
    const [pluginUpdate, setPluginUpdate] = SP_REACT.useState(null);
    const [downloadingPlugin, setDownloadingPlugin] = SP_REACT.useState(false);
    const [pluginSaved, setPluginSaved] = SP_REACT.useState(null);
    const clientLocale = SP_REACT.useMemo(() => detectClientLocale(), []);
    const lang = resolveLang(state?.settings?.language ?? "auto", clientLocale);
    const L = stringsFor(lang);
    const steamAppid = Number(DFL.Router.MainRunningApp?.appid ?? NaN);
    const [alias, setAlias] = SP_REACT.useState({});
    const runningAppid = alias[steamAppid] ?? steamAppid;
    // Real-time status polling while menu is open: 3s for active/paused/starting/inactive (O(1) cached backend), 15s when restart needed.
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
                setLive({ appid: runningAppid, status: r.status, detail: r.detail ?? "" });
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
    const flip = (k) => setOpen((o) => ({ ...o, [k]: !o[k] }));
    const [gamesOpen, setGamesOpen] = SP_REACT.useState(readGamesOpen);
    const toggleGames = () => setGamesOpen((v) => {
        writeGamesOpen(!v);
        return !v;
    });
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
        if (state?.download.state !== "running")
            return;
        let stop = false;
        const t = window.setInterval(async () => {
            const r = await downloadProgress();
            if (stop || !r.ok || !r.download)
                return;
            if (lastState)
                setState({ ...lastState, download: r.download, assets_ready: !!r.assets_ready });
            if (r.download.state !== "running")
                refresh();
        }, 400);
        return () => {
            stop = true;
            window.clearInterval(t);
        };
    }, [state?.download.state, refresh, setState]);
    const apply = async (game, on) => {
        let current;
        try {
            current = await readLaunchOptions(game.appid);
        }
        catch {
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
    const toggle = async (game, on) => {
        if (busy !== null)
            return;
        setBusy(game.appid);
        await apply(game, on);
        setBusy(null);
    };
    const removeOld = async (game) => {
        if (busy !== null)
            return;
        setBusy(game.appid);
        const r = take(await removeManual(game.appid), game.appid);
        setBusy(null);
        if (r.ok)
            notify(PLUGIN_DISPLAY_NAME, L.removedOldToast(game.name));
    };
    const uninstallAll = async () => {
        if (busy !== null || !state)
            return;
        const list = state.games.filter((g) => g.installed);
        setBusy(-1);
        let n = 0;
        let incomplete = false;
        for (const g of list) {
            setBulk(`${++n}/${list.length}`);
            if (!(await apply(g, false)))
                incomplete = true;
        }
        setBulk("");
        setBusy(null);
        notify(PLUGIN_DISPLAY_NAME, incomplete ? L.uninstallAllIncompleteToast : L.uninstallAllDoneToast(n));
    };
    const cleanLegacy = async () => {
        if (busy !== null || !state)
            return;
        setBusy(-1);
        for (const appid of state.legacy) {
            const current = await readLaunchOptions(appid).catch(() => null);
            if (current === null)
                continue;
            const r = take(await cleanupLegacy(appid, current));
            if (r.ok && r.launch_options !== undefined && r.launch_options !== current) {
                await saveLaunchOptions(appid, r.launch_options);
            }
        }
        setBusy(null);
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
            notify(PLUGIN_DISPLAY_NAME, L.pluginDownloadedNote(r.path.replace(/^\/home\/[^/]+/, "~"), !!r.reused));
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
            take(await setSharpness(g.appid, value), g.appid);
            setSharpMoving((m) => (m && m.appid === g.appid && m.value === value ? null : m));
        }, wait);
    };
    const restartNow = (g) => confirmAction(L.restartConfirmTitle(g.name), L.restartConfirmDesc, L.restartConfirmOk, L.cancel, async () => {
        setRestarting(true);
        note(`Restart now: closing ${g.appid}`);
        const ok = await restartGame(g.appid, () => !!DFL.Router.MainRunningApp);
        note(ok ? `Restart now: started ${g.appid} again` : `Restart now: ${g.appid} didn't close`);
        setRestarting(false);
        if (!ok)
            notify(PLUGIN_DISPLAY_NAME, L.restartFailedToast(g.name));
    });
    const navigate = (next) => setPage(next);
    const wrap = (body) => (SP_JSX.jsxs("div", { className: "sml-root", lang: L.langAttr, ref: rootRef, onFocus: onFocusReveal, children: [styleEl, body] }));
    if (!state) {
        return wrap(statusPlaceholder({
            title: PLUGIN_DISPLAY_NAME,
            label: L.starting,
            error,
            onRetry: refresh,
            retryLabel: L.retry,
        }));
    }
    if (page === "check" && checkId !== null) {
        const g = state.games.find((x) => x.appid === checkId);
        return wrap(SP_JSX.jsxs(DFL.Focusable, { onCancelActionDescription: L.back, onCancelButton: (e) => {
                e.preventDefault();
                e.stopPropagation();
                navigate(null);
            }, children: [SP_JSX.jsx(PageHeader, { title: L.checkSetupTitle, back: L.back, onBack: () => navigate(null), focus: visible }), SP_JSX.jsx(CheckPage, { appid: checkId, L: L, onFix: async () => {
                        if (!g || busy !== null)
                            return;
                        setBusy(g.appid);
                        if (g.installed)
                            await apply(g, false);
                        await apply({ ...g, installed: false }, true);
                        setBusy(null);
                    } })] }));
    }
    if (page === "about") {
        return wrap(SP_JSX.jsxs(DFL.Focusable, { onCancelActionDescription: L.back, onCancelButton: (e) => {
                e.preventDefault();
                e.stopPropagation();
                navigate(null);
            }, children: [SP_JSX.jsx(PageHeader, { title: L.aboutTitle, back: L.back, onBack: () => navigate(null), focus: visible }), SP_JSX.jsx(DFL.PanelSection, { children: SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsxs("div", { className: "sml-now good sml-aboutcard", children: [SP_JSX.jsxs("div", { className: "sml-nowtop", children: [SP_JSX.jsx("span", { className: "sml-eyebrow", children: L.aboutEyebrow(state.variant) }), SP_JSX.jsx("span", { className: "sml-state good", children: `v${state.version}` })] }), SP_JSX.jsx("div", { className: "sml-nowtitle", children: PLUGIN_DISPLAY_NAME }), SP_JSX.jsx("div", { className: "sml-note", children: L.aboutSummary }), SP_JSX.jsx("div", { className: "sml-note soft", children: [state.optiscaler, state.native_vk_ready ? "fsr4up-vk 4.1.2" : "Proton Lite", "REFramework 01481"]
                                        .filter(Boolean)
                                        .join(" · ") })] }) }) }), SP_JSX.jsx("div", { className: "sml-sect", children: L.creditsHeader }), SP_JSX.jsxs(DFL.PanelSection, { children: [infoRow("OptiScaler", L.creditOptiScaler(state.optiscaler)), infoRow(L.creditFsr4upTitle, L.creditFsr4upDesc), infoRow(L.creditFsr4ModelTitle, L.creditFsr4ModelDesc), infoRow(L.creditRefTitle, L.creditRefDesc), infoRow(L.creditOpTitle, L.creditOpDesc(state.optipatcher)), infoRow(L.creditCompatTitle, L.creditCompatDesc(state.compat_count, state.compat_date, state.compat_rules)), infoRow(L.creditUpstreamTitle, L.creditUpstreamDesc), infoRow(L.creditLicenseTitle, L.creditLicenseDesc)] })] }));
    }
    const settings = state.settings;
    const dl = state.download;
    const installed = state.games.filter((g) => g.installed);
    const library = state.games.filter(listed);
    const running = DFL.Router.MainRunningApp;
    const current = running ? state.games.find((g) => g.appid === runningAppid) : undefined;
    const activeCount = state.games.filter((g) => g.installed && g.verdict === "lite").length;
    const sharpnessRows = (g) => {
        const moving = sharpMoving?.appid === g.appid ? sharpMoving.value : undefined;
        const value = moving ?? g.sharpness ?? null;
        const showNl = Boolean(g.fsr4_nl || g.non_linear);
        const nlMode = g.fsr4_nl || "auto";
        const nlModeLabel = nlMode === "srgb" ? "sRGB" : nlMode === "pq" ? "PQ" : "Color Space";
        const nlKey = nlMode === "srgb" ? "FsrNonLinearSRGB" : nlMode === "pq" ? "FsrNonLinearPQ" : "FsrNonLinearColorSpace";
        return (SP_JSX.jsxs(DFL.PanelSection, { children: [SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ToggleField, { label: L.customSharpness, checked: value !== null, description: value === null ? L.sharpnessOffDesc : L.sharpnessOnDesc, onChange: (on) => sharpen(g, on ? SHARPNESS_START : null) }) }, "sharp-toggle"), value !== null && (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.SliderField, { label: L.sharpnessLevel, value: Math.round(value * 100), min: 0, max: 100, step: 5, showValue: true, valueSuffix: "%", onChange: (v) => sharpen(g, v / 100, 400) }) }, "sharp-slider")), showNl && (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ToggleField, { label: L.nonLinearLabel(nlModeLabel), checked: !!g.non_linear, description: g.non_linear ? L.nonLinearOnDesc(nlKey) : L.nonLinearOffDesc, onChange: async (on) => take(await setNonLinear(g.appid, on), g.appid) }) }, "nl-toggle"))] }));
    };
    const gameCard = () => {
        const head = (title, pill, dim = false) => (SP_JSX.jsxs(SP_JSX.Fragment, { children: [SP_JSX.jsxs("div", { className: "sml-nowtop", children: [SP_JSX.jsx("span", { className: "sml-eyebrow", children: L.nowPlaying }), pill && SP_JSX.jsx(StatusPill, { tone: pill[0], label: pill[1], isRestart: pill[1] === L.pillRestart })] }), SP_JSX.jsx("div", { className: `sml-nowtitle${dim ? " dim" : ""}`, children: title })] }));
        if (!running) {
            return (SP_JSX.jsxs("div", { className: "sml-now", children: [head(L.noGameRunning, null, true), SP_JSX.jsx("div", { className: "sml-note", children: L.noGameRunningNote })] }));
        }
        if (!current && !scanning && state.linux?.includes(runningAppid)) {
            return (SP_JSX.jsxs("div", { className: "sml-now warn", children: [head(running.display_name, ["warn", L.pillLinuxNative]), SP_JSX.jsx("div", { className: "sml-note", children: state.linux_note })] }));
        }
        if (!current) {
            return (SP_JSX.jsxs("div", { className: "sml-now", children: [head(running.display_name, scanning ? ["", L.pillScanning] : ["", L.pillNotFound]), SP_JSX.jsx("div", { className: "sml-note", children: scanning ? L.scanningGameNote : L.notFoundGameNote })] }));
        }
        const now = live && live.appid === current.appid ? live : null;
        const liteMissingNative = !!current.native_vk && !current.native_ready && !current.installed && !current.broken;
        const blocked = (!!(current.anticheat || current.broken) && !current.installed) ||
            (current.manual_optiscaler && !current.installed);
        const pill = current.anticheat && !current.installed
            ? ["bad", L.pillBlocked]
            : current.broken && !current.installed
                ? [current.native_vk ? "warn" : "bad", current.native_vk ? L.pillUnsupported : L.pillBlocked]
                : liteMissingNative
                    ? ["warn", L.pillLiteEdition]
                    : current.installed
                        ? (livePill(now?.status, L) ?? chipFor(current, L))
                        : null;
        const noteText = current.anticheat && !current.installed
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
        const compatIsWarn = current.compat.startsWith("OptiScaler 社区") || current.compat.startsWith("OptiScaler community");
        return (SP_JSX.jsxs("div", { className: `sml-now ${pill?.[0] ?? ""}`, children: [head(current.name, pill && pill[1] ? pill : null), SP_JSX.jsx("div", { className: "sml-nowmeta", children: current.anticheat
                        ? L.antiCheatBlockedMeta(current.anticheat)
                        : current.broken && !current.installed
                            ? current.native_vk
                                ? L.unsupportedNativeMeta
                                : L.incompatibleMeta
                            : meta }), !blocked && (SP_JSX.jsx(DFL.DialogButton, { onGamepadFocus: keepInView, className: `sml-primary${current.installed ? " quiet" : ""}`, disabled: !current.installed && !canInstall, onClick: () => toggle(current, !current.installed), children: busy === current.appid ? L.working : current.installed ? L.uninstallBtn : L.installBtn })), current.manual_optiscaler && !current.installed && (SP_JSX.jsx(DFL.DialogButton, { onGamepadFocus: keepInView, className: `sml-primary${blocked ? "" : " next"}`, onClick: () => removeOld(current), children: busy === current.appid ? L.working : L.removeOldOptiBtn })), current.installed && now?.status === "restart" && (SP_JSX.jsx(DFL.DialogButton, { onGamepadFocus: keepInView, className: `sml-primary${blocked ? "" : " next"}`, onClick: () => restartNow(current), children: restarting ? L.restartingBtn : L.restartNowBtn })), failed[current.appid] && SP_JSX.jsx("div", { className: "sml-note bad", children: failed[current.appid] }), SP_JSX.jsx("div", { className: `sml-note${now?.status === "inactive" || (!current.installed && current.turned_off) ? " bad" : ""}`, children: noteText }), showTip && SP_JSX.jsx("div", { className: "sml-note soft", children: current.tip }), current.compat && SP_JSX.jsx("div", { className: `sml-note soft${compatIsWarn ? " bad" : ""}`, children: current.compat }), current.installed && (SP_JSX.jsx(DFL.DialogButton, { onGamepadFocus: keepInView, className: "sml-textbtn", onClick: () => {
                        setCheckId(current.appid);
                        navigate("check");
                    }, children: L.checkSetupLink }))] }));
    };
    const linkRow = (label, onActivate, description, tone = "", key = label) => (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { focusable: true, highlightOnFocus: true, onActivate: onActivate, className: "sml-linkrow", label: SP_JSX.jsx("span", { className: `sml-linklabel ${tone}`, children: label }), description: description, childrenLayout: "inline", childrenContainerWidth: "min", verticalAlignment: "center", children: SP_JSX.jsx("span", { className: "sml-chev", children: "\u203A" }) }) }, key));
    const gameRow = (g) => {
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
            return (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { focusable: true, className: "sml-gameoff", label: SP_JSX.jsx("span", { className: "sml-gamerow", children: SP_JSX.jsx("span", { children: g.name }) }), description: SP_JSX.jsx("span", { className: `sml-gamesub${g.anticheat || g.broken || g.turned_off ? " bad" : ""}`, children: subText }) }) }, `r${g.appid}`));
        }
        return (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ToggleField, { label: SP_JSX.jsx("span", { className: "sml-gamerow", children: SP_JSX.jsx("span", { children: g.name }) }), description: SP_JSX.jsxs(SP_JSX.Fragment, { children: [SP_JSX.jsxs("span", { className: "sml-gamesub", children: [SP_JSX.jsx("span", { className: `sml-state ${tone}`, children: label }), extra && SP_JSX.jsx("span", { className: "sml-extra", children: extra })] }), failure(failed[g.appid])] }), checked: true, onChange: (on) => {
                    if (!on)
                        toggle(g, false);
                } }) }, `r${g.appid}`));
    };
    const pluginUpdateCard = () => {
        if (!pluginUpdate)
            return null;
        if (!pluginUpdate.ok) {
            return (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx("div", { className: "sml-note bad", style: { padding: "0 14px 6px" }, children: pluginUpdate.error || L.unknownError }) }, "pu-err"));
        }
        if (!pluginUpdate.update_available) {
            return (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx("div", { className: "sml-note good", style: { padding: "0 14px 6px" }, children: pluginUpdate.message || L.pluginUpToDate(state.variant, state.version) }) }, "pu-same"));
        }
        const ver = pluginUpdate.latest_version || "";
        return (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsxs("div", { className: "sml-card", children: [SP_JSX.jsx("div", { className: "sml-cardlabel", children: L.pluginUpdateFoundTitle(ver, state.variant) }), pluginUpdate.release_notes && (SP_JSX.jsx(ReleaseNotesBox, { raw: pluginUpdate.release_notes, lang: lang, L: L, onFocus: keepInView })), pluginUpdate.download_available ? (SP_JSX.jsx(DFL.DialogButton, { onGamepadFocus: keepInView, className: "sml-primary", disabled: downloadingPlugin, onClick: () => runDownloadPluginUpdate(ver), children: downloadingPlugin
                            ? L.downloadingPluginUpdateBtn
                            : L.downloadPluginUpdateBtn(ver, MB(pluginUpdate.size || 0)) })) : (SP_JSX.jsx("div", { className: "sml-note", children: pluginUpdate.message })), pluginSaved && (SP_JSX.jsx("div", { className: `sml-note ${pluginSaved.ok ? "good" : "bad"}`, children: pluginSaved.ok && pluginSaved.path
                            ? L.pluginDownloadedNote(pluginSaved.path.replace(/^\/home\/[^/]+/, "~"), !!pluginSaved.reused, pluginSaved.cleaned_old?.length || 0)
                            : pluginSaved.error || L.unknownError }))] }) }, "pu-new"));
    };
    return wrap(SP_JSX.jsxs(SP_JSX.Fragment, { children: [SP_JSX.jsxs("div", { className: "sml-status", children: [SP_JSX.jsx("span", { className: `sml-dot ${state.assets_ready ? "good" : "warn"}` }), SP_JSX.jsx("span", { children: state.assets_ready ? L.ready : L.needsSetup }), activeCount > 0 && SP_JSX.jsx("span", { className: "sml-statusn", children: L.activeCountSuffix(activeCount) }), SP_JSX.jsx("span", { className: "sml-ver", children: `v${state.version} · ${L.editionBadge(state.variant)}` })] }), state.legacy.length > 0 && (SP_JSX.jsx(DFL.PanelSection, { children: SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsxs("div", { className: "sml-card", children: [SP_JSX.jsx("div", { className: "sml-cardlabel", children: L.beforeStart }), SP_JSX.jsx("div", { className: "sml-game", children: L.cleanLegacyTitle }), SP_JSX.jsx("div", { className: "sml-note", style: { marginBottom: 10 }, children: L.cleanLegacyDesc(state.legacy.length) }), SP_JSX.jsx(DFL.DialogButton, { onGamepadFocus: keepInView, className: "sml-primary", onClick: cleanLegacy, children: busy === -1 ? L.cleaning : L.cleanNow })] }) }) })), !state.assets_ready && (SP_JSX.jsx(DFL.PanelSection, { children: SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsxs("div", { className: "sml-card", children: [SP_JSX.jsx("div", { className: "sml-cardlabel", children: L.firstSetup }), SP_JSX.jsx("div", { className: "sml-game", children: dl.state === "running" ? L.downloadingTitle(MB(dl.done), MB(dl.total)) : L.downloadTitle }), SP_JSX.jsx("div", { className: "sml-note", style: { marginBottom: 10 }, children: L.downloadDesc(MB(dl.total)) }), dl.state === "running" ? (SP_JSX.jsx(DFL.DialogButton, { onGamepadFocus: keepInView, className: "sml-primary quiet", onClick: async () => take(await cancelDownload()), children: L.cancelDownload })) : (SP_JSX.jsx(DFL.DialogButton, { onGamepadFocus: keepInView, className: "sml-primary", onClick: async () => take(await downloadAssets(), "download"), children: L.acceptAndDownload })), dl.state === "error" && SP_JSX.jsx("div", { className: "sml-note bad", children: L.lastDownloadFailed(dl.error) })] }) }) })), SP_JSX.jsx(DFL.PanelSection, { children: SP_JSX.jsx(DFL.PanelSectionRow, { children: gameCard() }) }), current?.installed && !current.native_vk && sharpnessRows(current), state.assets_ready && installed.length === 0 && (SP_JSX.jsx(DFL.PanelSection, { children: SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsxs("div", { className: "sml-card sml-howto", children: [SP_JSX.jsx("div", { className: "sml-cardlabel", children: L.howToUse }), SP_JSX.jsx("div", { className: "sml-note", children: L.step1 }), SP_JSX.jsx("div", { className: "sml-note", children: L.step2 }), SP_JSX.jsx("div", { className: "sml-note", children: L.step3 })] }) }) })), SP_JSX.jsxs(DFL.PanelSection, { children: [SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { focusable: true, highlightOnFocus: true, onActivate: toggleGames, className: "sml-hdrrow", label: SP_JSX.jsxs("span", { className: "sml-hdr inrow", children: [SP_JSX.jsx("span", { children: L.yourGames }), SP_JSX.jsx("span", { className: `sml-count ${activeCount ? "good" : ""}`, children: L.installedCount(installed.length, activeCount) })] }), description: !state.scanned || scanning
                                ? L.scanningLibrary
                                : !library.length
                                    ? L.noCompatibleGames
                                    : !gamesOpen
                                        ? L.totalCompatibleGames(library.length)
                                        : installed.length
                                            ? undefined
                                            : L.noneSetUpYet, childrenLayout: "inline", childrenContainerWidth: "min", verticalAlignment: "center", children: SP_JSX.jsx("span", { className: "sml-chev", style: { transform: gamesOpen ? "rotate(90deg)" : "none" }, children: "\u203A" }) }) }, "games-hdr"), gamesOpen &&
                        installed.flatMap((g) => [
                            gameRow(g),
                            SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { focusable: true, highlightOnFocus: true, className: "sml-sublink", onActivate: () => {
                                        setCheckId(g.appid);
                                        navigate("check");
                                    }, label: SP_JSX.jsx("span", { className: "sml-sublabel", children: L.checkSetupTitle }), childrenLayout: "inline", childrenContainerWidth: "min", verticalAlignment: "center", children: SP_JSX.jsx("span", { className: "sml-chev", children: "\u203A" }) }) }, `c${g.appid}`),
                        ]), gamesOpen && library.length > installed.length && (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { focusable: true, highlightOnFocus: true, onActivate: () => flip("games"), className: "sml-morerow", label: L.moreGamesToggle(!!open.games, library.length - installed.length), description: open.games ? L.moreGamesDesc : undefined, childrenLayout: "inline", childrenContainerWidth: "min", verticalAlignment: "center", children: SP_JSX.jsx("span", { className: "sml-chev", style: { transform: open.games ? "rotate(90deg)" : "none" }, children: "\u203A" }) }) }, "games-more")), gamesOpen && open.games && library.filter((g) => !g.installed).map((g) => gameRow(g))] }), SP_JSX.jsx("div", { className: "sml-sect", children: L.settingsHeader }), SP_JSX.jsxs(DFL.PanelSection, { children: [SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.DropdownItem, { label: L.languageLabel, description: L.languageDesc, rgOptions: L.languageOptions.map(([data, label]) => ({ data, label })), selectedOption: settings.language || "auto", onChange: async (o) => take(await setSetting("language", o.data)) }) }, "set-lang"), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ToggleField, { label: L.sessionToastLabel, description: L.sessionToastDesc, checked: settings.session_toast, onChange: async (on) => take(await setSetting("session_toast", on)) }) }, "set-toast"), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ToggleField, { label: L.overlayLabel, description: L.overlayDesc, checked: settings.overlay, onChange: async (on) => take(await setSetting("overlay", on)) }) }, "set-overlay"), settings.overlay && (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.DropdownItem, { label: L.overlaySizeLabel, description: L.overlaySizeDesc, rgOptions: L.overlaySizes.map(([data, label]) => ({ data, label })), selectedOption: settings.overlay_size, onChange: async (o) => take(await setSetting("overlay_size", o.data)) }) }, "set-size")), settings.overlay && (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.DropdownItem, { label: L.overlayPosLabel, rgOptions: L.overlayCorners.map(([data, label]) => ({ data, label })), selectedOption: settings.overlay_pos, onChange: async (o) => take(await setSetting("overlay_pos", o.data)) }) }, "set-pos")), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ToggleField, { label: L.watermarkLabel, description: L.watermarkDesc, checked: settings.watermark, onChange: async (on) => take(await setSetting("watermark", on)) }) }, "set-watermark")] }), SP_JSX.jsx("div", { className: "sml-sect", children: L.moreHeader }), SP_JSX.jsxs(DFL.PanelSection, { children: [linkRow(updatingComp ? L.updatingComponentsLabel : L.updateComponentsLabel, runComponentUpdate, L.updateComponentsDesc(state.optiscaler, state.optipatcher, state.compat_count, state.compat_date), "", "more-update-comp"), compNote && (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx("div", { className: `sml-note ${compNote.ok ? "good" : "bad"}`, style: { padding: "0 14px 6px" }, children: compNote.text }) }, "comp-note")), linkRow(checkingPlugin ? L.checkingPluginUpdateLabel : L.checkPluginUpdateLabel, runCheckPluginUpdate, L.checkPluginUpdateDesc(state.variant, state.version), "", "more-check-plugin"), pluginUpdateCard(), linkRow(scanning ? L.rescanningLabel : L.rescanLabel, rescan, undefined, "", "more-rescan"), installed.length > 0 &&
                        linkRow(busy === -1 && bulk ? L.uninstallingAllLabel(bulk) : L.uninstallAllLabel, uninstallAll, L.uninstallAllDesc, "danger", "more-uninstall"), linkRow(L.aboutLabel, () => navigate("about"), L.aboutVersionDesc(state.version, state.variant), "", "more-about")] })] }));
};
const Fsr4Icon = () => (SP_JSX.jsxs("svg", { xmlns: "http://www.w3.org/2000/svg", viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: "2", strokeLinecap: "round", strokeLinejoin: "round", style: { width: "1em", height: "1em" }, children: [SP_JSX.jsx("rect", { x: "2.5", y: "2.5", width: "19", height: "19", rx: "4.5" }), SP_JSX.jsx("path", { d: "M14.5 6.5 8 14.5h9" }), SP_JSX.jsx("path", { d: "M14.5 6.5v11" })] }));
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
    const check = (appid, name, n = 0) => watching.set(appid, window.setTimeout(async () => {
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
    }, n < 36 ? 5000 : 30000));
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
            check(id, name || getL().currentGameFallback);
            return;
        }
        const id = games.get(n.unAppID) ?? (await resolveRunning(n.unAppID)).appid ?? n.unAppID;
        games.delete(n.unAppID);
        unwatch(id);
        note(`game ${id} closed: reading its launch options`);
        const options = await readLaunchOptions(id).catch(() => null);
        const res = await sessionEnded(n.unAppID, options);
        if (!res.managed)
            return;
        const L = getL();
        if (res.turned_off && res.launch_options !== undefined) {
            await saveLaunchOptions(id, res.launch_options);
            notify(L.toastTurnedOffTitle, res.detail ?? L.toastTurnedOffFallback);
        }
        else if (res.retry && res.launch_options !== undefined) {
            await saveLaunchOptions(id, res.launch_options);
            notify(L.toastRetryTitle, res.detail ?? L.toastRetryFallback);
        }
        else if (res.verdict && !["lite", "unplayed"].includes(res.verdict)) {
            notify(L.toastSessionInactiveTitle, res.detail ?? L.toastSessionInactiveFallback);
        }
    });
    const backendNotice = (title, body) => notify(title, body);
    addEventListener("game_repaired", backendNotice);
    addEventListener("freeze_report", backendNotice);
    return {
        name: PLUGIN_DISPLAY_NAME,
        titleView: SP_JSX.jsx("div", { className: DFL.staticClasses.Title, children: PLUGIN_DISPLAY_NAME }),
        content: SP_JSX.jsx(Content, {}),
        icon: SP_JSX.jsx(Fsr4Icon, {}),
        onDismount() {
            off(lifetime);
            removeEventListener("game_repaired", backendNotice);
            removeEventListener("freeze_report", backendNotice);
            [...watching.keys()].forEach(unwatch);
        },
    };
});

export { index as default };
