// SPDX-License-Identifier: BSD-3-Clause
// Copyright (c) 2026 Steam Machine Life
// Copyright (c) 2026 x7c46 (DeckScale 4: SteamOS tactile emerald UI, segmented 3-tab bar & 800p layout)

import * as DFL from "@decky/ui";

export const CSS = `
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

export function steamCss(): string {
  const c = (m: Record<string, string> | undefined, k: string) => {
    const v = m?.[k];
    return v ? `.${v.split(" ")[0]}` : "";
  };
  const gd = DFL.gamepadDialogClasses as unknown as Record<string, string> | undefined;
  const qa = DFL.quickAccessControlsClasses as unknown as Record<string, string> | undefined;
  const gs = DFL.gamepadSliderClasses as unknown as Record<string, string> | undefined;
  const [toggle, on, rail, sw, field, inner, flabel, desc] = [
    "Toggle", "On", "ToggleRail", "ToggleSwitch", "Field", "FieldChildrenInner", "FieldLabel", "FieldDescription",
  ].map((k) => c(gd, k));
  const [pSect, pTitle, pRow] = ["PanelSection", "PanelSectionTitle", "PanelSectionRow"].map((k) => c(qa, k));
  const sTrack = c(gs, "SliderTrack");
  const rules: string[] = [];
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
