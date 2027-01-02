# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 Rayekkk
# Copyright (c) 2026 Steam Machine Life (changes)

"""Steam library and non-Steam shortcut parsing used by main.py."""

import os
import re

_KV = re.compile(r'"((?:\\.|[^"\\])*)"\s+"((?:\\.|[^"\\])*)"')


def _values(text, key):
    return [v.replace('\\"', '"') for k, v in _KV.findall(text) if k.lower() == key]


def libraries(steam_root):
    """Steam library roots, the main one first."""
    roots = [steam_root]
    try:
        with open(os.path.join(steam_root, "steamapps", "libraryfolders.vdf"), encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return roots
    for path in _values(text, "path"):
        path = path.replace("\\\\", "\\")
        if os.path.realpath(path) not in map(os.path.realpath, roots):
            roots.append(path)
    return roots


def library_apps(steam_root):
    """Library root -> the app ids Steam lists in it ("apps" in libraryfolders.vdf), by real path. When a game's
    manifest is in two libraries (moved to an SD card, with the old one left behind), this says which one Steam runs
    it from. Empty when the file can't be read."""
    try:
        with open(os.path.join(steam_root, "steamapps", "libraryfolders.vdf"), encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return {}
    out = {}
    # each library block: "path" "<root>" ... "apps" { "<appid>" "<size>" ... }
    for block in re.split(r'(?=^\s*"path"\s)', text, flags=re.M | re.I)[1:]:
        path = _values(block, "path")
        apps = re.search(r'"apps"\s*\{([^}]*)\}', block, re.I)
        if path and apps:
            out[os.path.realpath(path[0].replace("\\\\", "\\"))] = {k for k, _ in _KV.findall(apps.group(1))
                                                                    if k.isdigit()}
    return out


def _binary_map(data, i):
    """One map of Steam's binary VDF (shortcuts.vdf) from offset i: (dict with lower-case keys, offset after it)."""
    out = {}
    n = len(data)
    while data[i] != 0x08:
        kind, end = data[i], data.index(b"\0", i + 1)
        key, i = data[i + 1:end].decode("utf-8", "replace").lower(), end + 1
        if kind == 0x00:
            out[key], i = _binary_map(data, i)
        elif kind == 0x01:
            end = data.index(b"\0", i)
            out[key], i = data[i:end].decode("utf-8", "replace"), end + 1
        elif kind in (0x02, 0x03, 0x05):
            # 0x02 uint32 (appids are unsigned 32-bit), 0x03 float32, 0x05 ptr
            if i + 4 > n:
                raise ValueError("truncated binary VDF 32-bit field")
            out[key], i = int.from_bytes(data[i:i + 4], "little"), i + 4
        elif kind == 0x06:
            # UTF-16LE null-terminated wide string
            pos = i
            while pos + 1 < n and not (data[pos] == 0 and data[pos + 1] == 0):
                pos += 2
            if pos + 1 >= n:
                raise ValueError("truncated binary VDF wstring")
            out[key], i = data[i:pos].decode("utf-16-le", "replace"), pos + 2
        elif kind in (0x07, 0x0A):
            # 0x07 uint64, 0x0A int64
            if i + 8 > n:
                raise ValueError("truncated binary VDF 64-bit field")
            out[key], i = int.from_bytes(data[i:i + 8], "little", signed=(kind == 0x0A)), i + 8
        else:
            raise ValueError(f"binary VDF type {kind}")
    return out, i + 1


def _raw_shortcuts(steam_root):
    """Yield parsed shortcut dicts from every Steam user's shortcuts.vdf."""
    userdata = os.path.join(steam_root, "userdata")
    try:
        users = os.listdir(userdata)
    except OSError:
        return
    for user in users:
        try:
            with open(os.path.join(userdata, user, "config", "shortcuts.vdf"), "rb") as f:
                entries = _binary_map(f.read(), 0)[0].get("shortcuts", {})
        except (OSError, ValueError, IndexError, RecursionError):
            continue
        for e in entries.values() if isinstance(entries, dict) else ():
            if isinstance(e, dict) and isinstance(e.get("appid"), int) and isinstance(e.get("exe"), str):
                yield e


def shortcuts(steam_root):
    """Windows games added to Steam ("Add a Non-Steam Game"), for every Steam user: [(appid, name, exe)]."""
    found = []
    for e in _raw_shortcuts(steam_root):
        exe = e["exe"].strip().strip('"')
        # Proton runs only .exe shortcuts; Linux launchers (Heroic, Lutris, scripts) would point the walk at
        # their own folders or the home directory
        if os.path.isabs(exe) and exe.lower().endswith(".exe"):
            name = e.get("appname") if isinstance(e.get("appname"), str) else ""
            found.append((e["appid"], name or os.path.splitext(os.path.basename(exe))[0], exe))
    return found


def native_shortcuts(steam_root):
    """Non-Steam native Linux shortcuts (non-.exe absolute paths), for every Steam user:
    [(appid, name, exe, startdir, launchoptions)]. Filtering to supported Vulkan recomp profiles happens in
    ds4_native_vk.analyze so arbitrary launchers/emulators are never touched."""
    found = []
    for e in _raw_shortcuts(steam_root):
        exe = e["exe"].strip().strip('"')
        if os.path.isabs(exe) and not exe.lower().endswith(".exe") and os.path.isfile(exe):
            name = e.get("appname") if isinstance(e.get("appname"), str) else ""
            startdir = e.get("startdir", "").strip().strip('"') if isinstance(e.get("startdir"), str) else ""
            launchopts = e.get("launchoptions", "").strip() if isinstance(e.get("launchoptions"), str) else ""
            found.append((e["appid"], name or os.path.basename(exe), exe, startdir, launchopts))
    return found
