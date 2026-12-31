// SPDX-License-Identifier: BSD-3-Clause
// Copyright (c) 2026 Steam Machine Life

const HEADER = 110;

export function revealIfHidden(el: Element | null | undefined): void {
  try {
    if (!el || !el.getBoundingClientRect) return;
    const r = el.getBoundingClientRect();
    if (r.top < HEADER || r.bottom > window.innerHeight - 16) {
      el.scrollIntoView({ block: "center" });
    }
  } catch {
    /* older engines */
  }
}

export function keepInView(e: { currentTarget?: EventTarget | null; target?: EventTarget | null }): void {
  revealIfHidden((e.currentTarget ?? e.target) as Element | null);
}

export function toTop(root: HTMLElement | null): void {
  try {
    if (!root) return;
    const first = root.querySelector<HTMLElement>("button, [tabindex]:not([tabindex='-1'])");
    first?.focus({ preventScroll: true });
    for (let el: HTMLElement | null = root; el; el = el.parentElement) {
      if (el.scrollTop) el.scrollTop = 0;
    }
  } catch {
    /* older engines */
  }
}

export function onFocusReveal(e: { target?: EventTarget | null }): void {
  revealIfHidden(e.target as Element | null);
}

export function gameId(appid: number): string {
  const o = appStore.GetAppOverviewByAppID(appid) as unknown as { m_gameid?: string; gameid?: string } | undefined;
  return o?.m_gameid || o?.gameid || String(appid);
}

export async function restartGame(
  appid: number,
  running: () => boolean,
  wait: (ms: number) => Promise<void> = (ms) => new Promise((r) => window.setTimeout(r, ms)),
): Promise<boolean> {
  const apps = SteamClient.Apps;
  if (!apps.TerminateApp || !apps.RunGame) return false;
  const id = gameId(appid);
  apps.TerminateApp(id, false);
  for (let i = 0; i < 120 && running(); i++) {
    await wait(500);
  }
  if (running()) return false;
  await wait(2000);
  apps.RunGame(id, "", -1, 100);
  return true;
}
