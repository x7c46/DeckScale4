// SPDX-License-Identifier: BSD-3-Clause
// Copyright (c) 2026 x7c46

import React from "react";
import * as DFL from "@decky/ui";
import type { LangCode } from "./types";
import type { Strings } from "./i18n";

type NoteBlock =
  | { kind: "heading"; text: string }
  | { kind: "item"; text: string }
  | { kind: "para"; text: string };

const STOP_SECTION_RE = /^(?:downloads?|checksums?|sha-?256|bundled|下载|内置|组件版本)/i;
const UPGRADE_BOILERPLATE_RE = /手动检查插件更新|Check for plugin update/i;

function cleanHeading(raw: string, lang: LangCode): string {
  // Strip leading markdown hashes and leading emoji/symbols
  let s = raw.replace(/^#+\s*/, "").replace(/^[\p{Extended_Pictographic}\uFE0F\u200D\s]+/gu, "").trim();
  // Bilingual "改进内容 / Improvements" -> pick active UI language
  const slash = s.split(/\s+\/\s+/);
  if (slash.length === 2) {
    const hasCjk = (t: string) => /[\u4e00-\u9fff]/.test(t);
    if (lang === "zh" && hasCjk(slash[0]) && !hasCjk(slash[1])) s = slash[0].trim();
    else if (lang === "en" && hasCjk(slash[0]) && !hasCjk(slash[1])) s = slash[1].trim();
  }
  return s;
}

export function parseReleaseNotes(raw: string, lang: LangCode): NoteBlock[] {
  const blocks: NoteBlock[] = [];
  const lines = raw.replace(/\r\n/g, "\n").split("\n");
  for (const line of lines) {
    const trimmed = line.trim();
    if (!trimmed || /^---+$/.test(trimmed)) continue;
    // Stop before download/SHA-256 tables, bundled component footers, or credit blockquotes
    if (trimmed.startsWith("|") || trimmed.startsWith(">")) {
      if (blocks.some((b) => b.kind === "item")) break;
      continue;
    }
    const h = trimmed.match(/^(#{1,4})\s+(.+)$/);
    if (h) {
      const level = h[1].length;
      const title = cleanHeading(h[2], lang);
      if (level <= 2 && /DeckScale\s*4|FSR4Lite/i.test(title)) continue; // Card title already shows version
      if (STOP_SECTION_RE.test(title)) break;
      if (title) blocks.push({ kind: "heading", text: title });
      continue;
    }
    const bullet = line.match(/^\s*(?:[-*•]|\d+[.)])\s+(.+)$/);
    if (bullet) {
      const text = bullet[1].trim();
      if (text) blocks.push({ kind: "item", text });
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

function renderInline(text: string): React.ReactNode[] {
  // Replace markdown links [label](url) with label first
  const normalized = text.replace(/\[([^\]]+)\]\([^)]+\)/g, "$1");
  const out: React.ReactNode[] = [];
  // Tokenize **bold** and `code` (including `code` inside **bold**)
  const re = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let last = 0;
  let m: RegExpExecArray | null;
  let k = 0;
  while ((m = re.exec(normalized)) !== null) {
    if (m.index > last) out.push(normalized.slice(last, m.index));
    const tok = m[0];
    if (tok.startsWith("**") && tok.endsWith("**")) {
      const inner = tok.slice(2, -2).trim();
      out.push(
        <strong key={`b${k++}`} className="ds4-relb">
          {renderCodeOnly(inner)}
        </strong>,
      );
    } else if (tok.startsWith("`") && tok.endsWith("`")) {
      out.push(
        <code key={`c${k++}`} className="ds4-relcode">
          {tok.slice(1, -1)}
        </code>,
      );
    }
    last = re.lastIndex;
  }
  if (last < normalized.length) out.push(normalized.slice(last));
  return out;
}

function renderCodeOnly(text: string): React.ReactNode[] {
  const out: React.ReactNode[] = [];
  const re = /`([^`]+)`/g;
  let last = 0;
  let m: RegExpExecArray | null;
  let k = 0;
  while ((m = re.exec(text)) !== null) {
    if (m.index > last) out.push(text.slice(last, m.index));
    out.push(
      <code key={`ic${k++}`} className="ds4-relcode">
        {m[1]}
      </code>,
    );
    last = re.lastIndex;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

const DEFAULT_VISIBLE_ITEMS = 4;

export const ReleaseNotesBox: React.FC<{
  raw: string;
  lang: LangCode;
  L: Strings;
  onFocus?: (e: { target: EventTarget | null }) => void;
}> = ({ raw, lang, L, onFocus }) => {
  const [expanded, setExpanded] = React.useState(false);
  const blocks = React.useMemo(() => parseReleaseNotes(raw, lang), [raw, lang]);
  if (!blocks.length) return null;

  const totalItems = blocks.filter((b) => b.kind === "item").length;
  const hiddenCount = !expanded && totalItems > DEFAULT_VISIBLE_ITEMS ? totalItems - DEFAULT_VISIBLE_ITEMS : 0;

  let seenItems = 0;
  const visible: NoteBlock[] = [];
  for (const b of blocks) {
    if (b.kind === "item") {
      seenItems += 1;
      if (!expanded && seenItems > DEFAULT_VISIBLE_ITEMS) continue;
    }
    visible.push(b);
  }
  while (visible.length && visible[visible.length - 1].kind === "heading") {
    visible.pop();
  }

  // Group consecutive list items into <ul> elements
  const rendered: React.ReactNode[] = [];
  let pendingItems: string[] = [];
  const flushItems = (keyPrefix: number) => {
    if (!pendingItems.length) return;
    rendered.push(
      <ul key={`ul${keyPrefix}`} className="ds4-rellist">
        {pendingItems.map((it, idx) => (
          <li key={idx} className="ds4-relitem">
            {renderInline(it)}
          </li>
        ))}
      </ul>,
    );
    pendingItems = [];
  };

  visible.forEach((b, i) => {
    if (b.kind === "item") {
      pendingItems.push(b.text);
      return;
    }
    flushItems(i);
    if (b.kind === "heading") {
      rendered.push(
        <div key={`h${i}`} className="ds4-relhdr">
          {b.text}
        </div>,
      );
    } else {
      rendered.push(
        <p key={`p${i}`} className="ds4-relp">
          {renderInline(b.text)}
        </p>,
      );
    }
  });
  flushItems(visible.length);

  return (
    <div className="ds4-relnotes">
      {rendered}
      {(hiddenCount > 0 || (expanded && totalItems > DEFAULT_VISIBLE_ITEMS)) && (
        <DFL.DialogButton
          onGamepadFocus={onFocus}
          className="ds4-textbtn ds4-reltoggle"
          onClick={() => setExpanded((v) => !v)}
        >
          {expanded ? L.releaseNotesLess : L.releaseNotesMore(hiddenCount)}
        </DFL.DialogButton>
      )}
    </div>
  );
};
