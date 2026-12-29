// SPDX-License-Identifier: BSD-3-Clause
// Copyright (c) 2026 Steam Machine Life
// Copyright (c) 2026 x7c46 (native Vulkan diagnostics & bilingual UI)

import * as React from "react";
import * as DFL from "@decky/ui";
import { diagnose, readLaunchOptions, saveReport } from "./api";
import type { Strings } from "./i18n";
import { keepInView } from "./steam";
import type { DiagReport } from "./types";

type Tone = "good" | "warn" | "bad";
interface CheckItem {
  tone: Tone;
  title: string;
  detail: string;
  fixable?: boolean;
}

const ICON: Record<Tone, string> = { good: "✓", warn: "!", bad: "✕" };
const COLOR: Record<Tone, string> = { good: "#3fd68f", warn: "#f5c96b", bad: "#ff8a95" };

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
  const out: CheckItem[] = [];
  if (d.native_vk) {
    out.push(
      d.files_ok
        ? { tone: "good", title: L.chkNativeFilesOk, detail: L.chkNativeFilesOkDesc(d.native_target_so || "amd_fidelityfx_upscaler_vk.so") }
        : { tone: "bad", title: L.chkNativeFilesBad, detail: L.chkNativeFilesBadDesc, fixable: true },
    );
    if (d.native_env_var) {
      const envEsc = d.native_env_var.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      const hasEnv = new RegExp(`(?:^|\\s)${envEsc}=`, "i").test(options || "") && /%command%/.test(options || "");
      out.push(
        hasEnv
          ? { tone: "good", title: L.chkNativeEnvOk(d.native_env_var), detail: L.chkNativeEnvOkDesc }
          : { tone: "bad", title: L.chkNativeEnvBad(d.native_env_var), detail: L.chkNativeEnvBadDesc, fixable: true },
      );
    }
    const hasLog = /(?:^|\s)FSR4UP_LOG=/.test(options || "") && /%command%/.test(options || "");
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
  const name = d.proxy.replace(/\.dll$/i, "").replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  out.push(
    new RegExp(`WINEDLLOVERRIDES=["']?([^\\s"']*[;,])?${name}(,[^;="']*)*=n\\b`, "i").test(options)
      ? { tone: "good", title: L.chkLaunchOk, detail: L.chkLaunchOkDesc }
      : { tone: "bad", title: L.chkLaunchBad, detail: L.chkLaunchBadDesc, fixable: true },
  );
  if (/mako-run|\blsfg\b/i.test(options || "")) {
    out.push({ tone: "warn", title: L.chkThirdPartyLayerTitle, detail: L.chkThirdPartyLayerDesc });
  }
  if (d.rdr2_vulkan) {
    out.push({ tone: "bad", title: L.chkRdr2VulkanTitle, detail: L.chkRdr2VulkanDesc });
  }
  if (d.compat_dx12 === "linux_required") {
    const hasDx12 = /(?:^|\s)-dx12(?:\s|$)/i.test(options || "");
    out.push(
      hasDx12
        ? { tone: "good", title: L.chkCompatDx12OkTitle("-dx12"), detail: L.chkCompatDx12OkDesc }
        : { tone: "bad", title: L.chkCompatDx12ReqTitle, detail: L.chkCompatDx12ReqDesc },
    );
  } else if (d.compat_dx12 === "-dx12" || d.compat_dx12 === "-force-d3d12") {
    const arg = d.compat_dx12;
    const escaped = arg.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const hasArg = new RegExp(`(?:^|\\s)${escaped}(?:\\s|$)`, "i").test(options || "");
    out.push(
      hasArg
        ? { tone: "good", title: L.chkCompatDx12OkTitle(arg), detail: L.chkCompatDx12OkDesc }
        : { tone: "warn", title: L.chkCompatDx12RecTitle(arg), detail: L.chkCompatDx12RecDesc(arg) },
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

export const CheckPage: React.FC<{ appid: number; onFix: () => Promise<void>; L: Strings }> = ({ appid, onFix, L }) => {
  const [report, setReport] = React.useState<DiagReport | null>(null);
  const [options, setOptions] = React.useState("");
  const [error, setError] = React.useState("");
  const [working, setWorking] = React.useState(false);
  const [saved, setSaved] = React.useState("");
  const [details, setDetails] = React.useState(false);

  const load = React.useCallback(async () => {
    setError("");
    const [r, o] = await Promise.all([diagnose(appid), readLaunchOptions(appid).catch(() => "")]);
    if (r.ok && r.report) {
      setReport(r.report);
      setOptions(o);
    } else {
      setError(r.error ?? L.checkLoadError);
    }
  }, [appid, L.checkLoadError]);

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
  const fixable = report.installed && list.some((c) => c.fixable);
  const issues = list.filter((c) => c.tone !== "good").length;

  return (
    <>
      <DFL.PanelSection>
        <DFL.PanelSectionRow>
          <div className="sml-card">
            <div className="sml-cardlabel">{L.currentGameLabel}</div>
            <div className="sml-game">{report.name}</div>
            <div className="sml-note" style={{ marginBottom: 10 }}>
              {issues === 0 ? L.allChecksOk : L.checksNeedAttention(issues)}
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              {fixable && (
                <DFL.DialogButton
                  onGamepadFocus={keepInView}
                  className="sml-primary"
                  onClick={async () => {
                    if (working) return;
                    setWorking(true);
                    await onFix();
                    setWorking(false);
                    load();
                  }}
                >
                  {working ? L.fixing : L.fixSetupBtn}
                </DFL.DialogButton>
              )}
              <DFL.DialogButton
                onGamepadFocus={keepInView}
                className="sml-primary quiet"
                onClick={async () => {
                  const r = await saveReport(appid);
                  setSaved(r.ok ? (r.saved ?? "") : (r.error ?? ""));
                }}
              >
                {L.saveReportBtn}
              </DFL.DialogButton>
              <DFL.DialogButton onGamepadFocus={keepInView} className="sml-primary quiet" onClick={load}>
                {L.recheckBtn}
              </DFL.DialogButton>
            </div>
            {saved && (
              <div className="sml-note">
                {L.savedToPrefix}
                {saved.replace(/^\/home\/[^/]+/, "~")}
              </div>
            )}
          </div>
        </DFL.PanelSectionRow>
      </DFL.PanelSection>
      <div className="sml-sect">{L.diagDetailsHeader}</div>
      <DFL.PanelSection>
        {list.map((c, i) => (
          <DFL.PanelSectionRow key={i}>
            <DFL.Field
              focusable
              className="sml-inforow"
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
      </DFL.PanelSection>
      {report.log_lines.length > 0 && (
        <DFL.PanelSection>
          <DFL.PanelSectionRow key="log-head">
            <DFL.Field
              focusable
              highlightOnFocus
              className="sml-linkrow"
              onActivate={() => setDetails(!details)}
              label={report.native_vk ? L.nativeLogTitle : L.optiLogTitle}
              description={report.native_vk ? L.nativeLogDesc : L.optiLogDesc}
              childrenLayout="inline"
              childrenContainerWidth="min"
              verticalAlignment="center"
            >
              <span className="sml-chev" style={{ transform: details ? "rotate(90deg)" : "none" }}>
                {"\u203A"}
              </span>
            </DFL.Field>
          </DFL.PanelSectionRow>
          {details && (
            <DFL.PanelSectionRow key="log-body">
              <DFL.Field
                focusable
                className="sml-logrow"
                bottomSeparator="none"
                description={<div className="sml-logbox">{report.log_lines.join("\n")}</div>}
              />
            </DFL.PanelSectionRow>
          )}
        </DFL.PanelSection>
      )}
    </>
  );
};
