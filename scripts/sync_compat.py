#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 x7c46
"""Sync DeckScale4/compat.json from OptiScaler's community Compatibility List Wiki.

Usage:
  python scripts/sync_compat.py                          # fetch live Wiki raw markdown
  python scripts/sync_compat.py --file path/to/List.md   # parse local markdown file
  python scripts/sync_compat.py --date 2026-12-25        # pin date explicitly
"""

import argparse
import json
import os
import sys
import urllib.request

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
PLUGIN_DIR = os.path.abspath(os.path.join(SCRIPTS_DIR, "..", "DeckScale4"))
DEFAULT_OUT = os.path.join(PLUGIN_DIR, "compat.json")

sys.path.insert(0, PLUGIN_DIR)
import ds4_compat  # noqa: E402


def fetch_markdown(url):
    req = urllib.request.Request(url, headers={"User-Agent": "DeckScale4"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        if resp.status != 200:
            raise RuntimeError(f"HTTP {resp.status} fetching {url}")
        raw = resp.read(ds4_compat.MAX_WIKI_BYTES + 1)
    if len(raw) > ds4_compat.MAX_WIKI_BYTES:
        raise RuntimeError("Compatibility-List markdown exceeded size limit")
    return raw.decode("utf-8", errors="replace")


def main():
    parser = argparse.ArgumentParser(description="Generate enhanced DeckScale4/compat.json from OptiScaler Wiki")
    parser.add_argument("--file", help="Read Compatibility-List.md from a local file instead of GitHub")
    parser.add_argument("--url", default=ds4_compat.WIKI_RAW_URL, help="Wiki markdown URL")
    parser.add_argument("--date", default="", help="Override YYYY-MM-DD date field (default: UTC today)")
    parser.add_argument("--out", default=DEFAULT_OUT, help="Output compat.json path")
    args = parser.parse_args()

    if args.file:
        with open(args.file, encoding="utf-8") as f:
            md_text = f.read()
    else:
        print(f"Fetching {args.url} ...")
        md_text = fetch_markdown(args.url)

    data = ds4_compat.parse_wiki_markdown(md_text, date_str=args.date)
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
    tmp = args.out + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(payload)
    os.replace(tmp, args.out)

    info = ds4_compat.compat_info(args.out)
    print(
        f"Wrote {args.out}: {info['count']} main games + {info['bridges_count']} bridge entries "
        f"(schema v{info['schema']}, date={info['date']}, {info['rules_count']} SteamOS/FSR 4 rules, "
        f"{len(payload.encode('utf-8')):,} bytes)"
    )


if __name__ == "__main__":
    main()
