# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 Rayekkk
# Copyright (c) 2026 Steam Machine Life (changes)

"""Legacy v1.x cleanup: removes old amdxc64/AMD shim installs recorded in manifest.json."""

import os
import re

import dk_fs
from dk_fs import sha256_file

STATUS = "fsr4injector.status.json"
_OVERRIDES = re.compile(r"""^WINEDLLOVERRIDES=(["']?)(.*)\1$""")
WATERMARK = "FSR_WATERMARK=1"
PROTON_OFF = "PROTON_FSR4_UPGRADE=0"
LITE = "fsr4lite_amdxcffx64.dll"
BACKUP = ".sml-backup"
PROTON_LOG = "PROTON_LOG=1"
LIB_OFF = ".off"
PLAIN = "FSR4I_PLAIN_PROVIDER=1"


class InstallError(Exception):
    pass


def _check_manifest(data):
    """dk_fs's validate hook: app id -> an entry with the fields everything here relies on."""
    dk_fs.require_object(data)
    for appid, e in data.items():
        if (not appid.isdigit() or not isinstance(e, dict) or not isinstance(e.get("target_dir"), str)
                or not isinstance(e.get("files"), dict)
                or not all(isinstance(k, str) and isinstance(v, str) for k, v in e["files"].items())
                or not isinstance(e.get("launch_original", ""), str)
                or not isinstance(e.get("launch_applied") or "", str)):
            raise ValueError(f"entry {appid!r} is not a game set up by this plugin")


class Manifest:
    """Legacy v1.x manifest.json reader/writer for cleanup_legacy."""

    def __init__(self, path):
        self.path, self.entries, self.problem, self.recovered = path, {}, "", ""
        try:
            loaded = dk_fs.load_json(path, {}, validate=_check_manifest)
        except OSError as e:
            self.problem = f"The list of games set up could not be read ({dk_fs.shown(e)})."
            return
        if loaded.status == "lost":
            self.problem = ("The list of games set up is damaged, so no game can be changed. It is kept as it is; "
                            "the Decky log has the details.")
        self.recovered = loaded.detail if loaded.status in ("lost", "recovered") else ""
        self.entries = {int(k): v for k, v in loaded.value.items()}

    def save(self):
        if self.problem:
            raise InstallError(self.problem)
        dk_fs.write_json(self.path, {str(k): v for k, v in self.entries.items()})


def _override_entries(word):
    match = _OVERRIDES.match(word)
    return [e for e in match.group(2).split(";") if e] if match else None


def _without_amdxc64(entries):
    kept = []
    for entry in entries:
        dlls, sep, mode = entry.partition("=")
        rest = [d for d in dlls.split(",") if d and d.lower() != "amdxc64"]
        if rest:
            kept.append(",".join(rest) + sep + mode)
    return kept


def _overrides_word(entries):
    value = ";".join(entries)
    return f'WINEDLLOVERRIDES="{value}"' if ";" in value else f"WINEDLLOVERRIDES={value}"


def _without_ours(words):
    out = []
    for word in words:
        entries = _override_entries(word)
        if entries is not None:
            kept = _without_amdxc64(entries)
            if not kept:
                continue
            word = _overrides_word(kept)
        out.append(word)
    return out


def without_token(current, original, applied):
    current = (current or "").strip()
    if current == applied:
        return original
    users_watermark = WATERMARK in (original or "").split()
    users_off = PROTON_OFF in (original or "").split()
    users_log = PROTON_LOG in (original or "").split()
    original_words = (original or "").split()
    words = [w for w in _without_ours(current.split())
             if (w != WATERMARK or users_watermark)
             and (w != PROTON_OFF or users_off)
             and (w != PROTON_LOG or users_log)
             and w != PLAIN
             and (not w.startswith(("FSR4I_FAMILY=", "FSR4I_REV=")) or w in original_words)]
    if words == ["%command%"] and "%command%" not in original:
        return original
    return " ".join(words)


def disable(manifest, appid, launch_options):
    """Remove legacy v1.x files. Returns {launch_options, kept: [files left because they changed]}."""
    entry = manifest.entries.get(appid)
    if not entry:
        return {"launch_options": (launch_options or "").strip(), "kept": []}
    kept = []
    for name, digest in entry["files"].items():
        path = os.path.join(entry["target_dir"], name)
        try:
            if not os.path.exists(path):
                continue
            if sha256_file(path) == digest:
                os.remove(path)
            else:
                kept.append(name)
        except OSError:
            kept.append(name)
    for name in entry.get("backups", []):
        path = os.path.join(entry["target_dir"], name)
        try:
            if os.path.exists(path + BACKUP) and not os.path.exists(path):
                os.rename(path + BACKUP, path)
            elif os.path.exists(path + BACKUP):
                # Conflict: current file was modified/replaced so it stays; never delete the user's backup!
                kept.append(name + BACKUP)
        except OSError:
            kept.append(name + BACKUP)
    try:
        os.remove(os.path.join(entry["target_dir"], LITE + LIB_OFF))
    except OSError:
        pass
    for name in (STATUS, STATUS + ".tmp"):
        try:
            os.remove(os.path.join(entry["target_dir"], name))
        except OSError:
            pass
    if entry.get("launch_applied") is not None:
        restored = without_token(launch_options, entry.get("launch_original", ""), entry["launch_applied"])
    else:
        restored = (launch_options or "").strip()
    del manifest.entries[appid]
    manifest.save()
    return {"launch_options": restored, "kept": kept}
