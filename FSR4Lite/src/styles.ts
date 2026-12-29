// SPDX-License-Identifier: BSD-3-Clause
// Copyright (c) 2026 Steam Machine Life
// Copyright (c) 2026 x7c46 (SteamOS CJK/Latin typography & compact layout)

import * as DFL from "@decky/ui";

export const CSS = `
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

export function steamCss(): string {
  const c = (m: Record<string, string> | undefined, k: string) => {
    const v = m?.[k];
    return v ? `.${v.split(" ")[0]}` : "";
  };
  const gd = DFL.gamepadDialogClasses as unknown as Record<string, string> | undefined;
  const qa = DFL.quickAccessControlsClasses as unknown as Record<string, string> | undefined;
  const [toggle, on, rail, sw, field, inner, flabel, desc] = [
    "Toggle", "On", "ToggleRail", "ToggleSwitch", "Field", "FieldChildrenInner", "FieldLabel", "FieldDescription",
  ].map((k) => c(gd, k));
  const [pSect, pTitle, pRow] = ["PanelSection", "PanelSectionTitle", "PanelSectionRow"].map((k) => c(qa, k));
  const rules: string[] = [];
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
