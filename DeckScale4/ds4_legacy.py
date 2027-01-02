# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 Rayekkk
# Copyright (c) 2026 Steam Machine Life (changes)

"""Legacy v1.x cleanup: removes old amdxc64/AMD shim installs recorded in manifest.json."""

import os
import re

import dk_fs
from dk_fs import sha256_file
import ds4_i18n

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


def _safe_legacy_name(name):
    """True only for a flat single-file basename (no traversal, separators, drive letters, or NUL)."""
    return (isinstance(name, str) and bool(name) and "\x00" not in name
            and "/" not in name and "\\" not in name and ":" not in name
            and name not in (".", ".."))


def _check_manifest(data):
    """dk_fs's validate hook: flat {appid: entry} OR nested {'entries': {appid: entry}}."""
    dk_fs.require_object(data)
    source = data["entries"] if isinstance(data.get("entries"), dict) and not any(k.isdigit() for k in data) else data
    dk_fs.require_object(source)
    for appid, e in source.items():
        if (not appid.isdigit() or not isinstance(e, dict) or not isinstance(e.get("target_dir"), str)
                or not isinstance(e.get("files"), dict)
                or not all(_safe_legacy_name(k) and isinstance(v, str) for k, v in e["files"].items())
                or not isinstance(e.get("launch_original", ""), str)
                or not isinstance(e.get("launch_applied") or "", str)):
            raise ValueError(f"entry {appid!r} is not a game set up by this plugin")
        for list_k in ("backups", "kept_files", "conflict_backups"):
            if list_k in e:
                v = e[list_k]
                if not isinstance(v, list) or not all(_safe_legacy_name(x) for x in v):
                    raise ValueError(f"entry {appid!r} has invalid {list_k}")
        if "plugin_files" in e:
            pf = e["plugin_files"]
            if not isinstance(pf, dict) or not all(_safe_legacy_name(k) and isinstance(v, str) for k, v in pf.items()):
                raise ValueError(f"entry {appid!r} has invalid plugin_files")


class Manifest:
    """Legacy v1.x manifest.json reader/writer for cleanup_legacy."""

    def __init__(self, path):
        self.path, self.entries, self.problem, self.recovered = path, {}, "", ""
        self._wrapped = False
        try:
            loaded = dk_fs.load_json(path, {}, validate=_check_manifest)
        except OSError as e:
            self.problem = f"The list of games set up could not be read ({dk_fs.shown(e)})."
            return
        if loaded.status == "lost":
            self.problem = ("The list of games set up is damaged, so no game can be changed. It is kept as it is; "
                            "the Decky log has the details.")
        self.recovered = loaded.detail if loaded.status in ("lost", "recovered") else ""
        val = loaded.value if isinstance(loaded.value, dict) else {}
        if isinstance(val.get("entries"), dict) and not any(k.isdigit() for k in val):
            self._wrapped = True
            source = val["entries"]
        else:
            source = val
        self.entries = {int(k): v for k, v in source.items()}

    def save(self):
        if self.problem:
            raise InstallError(self.problem)
        payload = {str(k): v for k, v in self.entries.items()}
        if self._wrapped:
            payload = {"entries": payload}
        try:
            dk_fs.write_json(self.path, payload)
        except OSError as e:
            raise InstallError(ds4_i18n.tr(
                f"无法保存旧版清理记录（{dk_fs.shown(e)}）。",
                f"Could not save legacy cleanup record ({dk_fs.shown(e)}).",
            )) from e


def _split_shell_tokens(s):
    """Split a launch-option string on unquoted whitespace while keeping quoted substrings intact."""
    tokens, cur, quote = [], [], ""
    i, n = 0, len(s)
    while i < n:
        ch = s[i]
        if quote:
            cur.append(ch)
            if ch == "\\" and quote == '"' and i + 1 < n:
                i += 1
                cur.append(s[i])
            elif ch == quote:
                quote = ""
        elif ch in ('"', "'"):
            quote = ch
            cur.append(ch)
        elif ch.isspace():
            if cur:
                tokens.append("".join(cur))
                cur = []
        else:
            cur.append(ch)
        i += 1
    if cur:
        tokens.append("".join(cur))
    return tokens


def _override_entries(word):
    match = _OVERRIDES.match(word)
    return [e.strip() for e in match.group(2).split(";") if e.strip()] if match else None


def _without_amdxc64(entries):
    kept = []
    for entry in entries:
        dlls, sep, mode = entry.partition("=")
        rest = [d.strip() for d in dlls.split(",") if d.strip() and d.strip().lower() not in ("amdxc64", "amdxc64.dll")]
        if rest:
            kept.append(",".join(rest) + sep + mode.strip())
    return kept


def _overrides_word(entries):
    value = ";".join(entries)
    return f'WINEDLLOVERRIDES="{value}"' if (";" in value or any(c.isspace() for c in value)) else f"WINEDLLOVERRIDES={value}"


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
    orig_tokens = _split_shell_tokens(original or "")
    users_watermark = WATERMARK in orig_tokens
    users_off = PROTON_OFF in orig_tokens
    users_log = PROTON_LOG in orig_tokens
    words = [w for w in _without_ours(_split_shell_tokens(current))
             if (w != WATERMARK or users_watermark)
             and (w != PROTON_OFF or users_off)
             and (w != PROTON_LOG or users_log)
             and w != PLAIN
             and (not w.startswith(("FSR4I_FAMILY=", "FSR4I_REV=")) or w in orig_tokens)]
    if words == ["%command%"] and "%command%" not in (original or ""):
        return original
    return " ".join(words)


def disable(manifest, appid, launch_options, staged=False):
    """Idempotently remove legacy v1.x files and compute restored launch options.
    Re-evaluates actual disk state on every retry to distinguish:
    - 'restored' / 'already_restored': all files & backups cleanly resolved;
    - 'conflict': target file and .sml-backup both exist with different contents (user file conflict) -> preserves
      BOTH files and keeps the manifest entry with files_cleaned=False & unresolved=True so user can resolve & retry;
    - 'missing_backup' / 'io_error': raises InstallError and preserves the manifest entry + remaining progress;
    - 'pending_launch_confirm': files cleanly resolved, awaiting Steam launch options save + readback confirmation."""
    entry = manifest.entries.get(appid)
    cur_opts = (launch_options or "").strip()
    if not entry:
        return {
            "launch_options": cur_opts, "kept": [], "conflicts": [],
            "status": "already_restored", "unresolved": False, "message": "", "pending_confirm": False,
        }
    target_dir = entry["target_dir"]
    orig_digests = dict(entry.get("plugin_files") or {})
    orig_digests.update(entry.get("files") or {})
    prev_conflict_backups = set(entry.get("conflict_backups") or [])
    tracked_backups = list(entry.get("backups", []))
    backup_related_names = set(tracked_backups) | {n + BACKUP for n in tracked_backups} | prev_conflict_backups | {n + BACKUP for n in prev_conflict_backups}
    # Preserve non-backup user-file notes across retries, but recompute backup conflicts fresh from disk every attempt
    conflicts = {n for n in entry.get("kept_files", []) if n not in backup_related_names}
    kept = sorted(conflicts)
    if not entry.get("files_cleaned"):
        if not os.path.lexists(target_dir):
            # Entire game folder was already uninstalled from Steam: nothing left on disk to restore.
            entry["files"] = {}
            entry["backups"] = []
            entry["conflict_backups"] = []
            entry["files_cleaned"] = True
        elif os.path.islink(target_dir) or not os.path.isdir(target_dir):
            raise InstallError(ds4_i18n.tr(
                "旧版清理目标目录无效或为符号链接，已中止操作。",
                "Legacy cleanup target folder is invalid or a symlink; aborted.",
            ))
    if not entry.get("files_cleaned"):
        errors = []
        missing_backup_err = False
        remaining_files = dict(entry.get("files", {}))
        tracked_backup_set = set(tracked_backups)
        for name in list(remaining_files) + list(tracked_backups):
            if not _safe_legacy_name(name):
                raise InstallError(ds4_i18n.tr(
                    f"旧版清理记录包含非法路径（{name}），已中止操作。",
                    f"Legacy cleanup record contains an unsafe path ({name}); aborted.",
                ))
        for name, digest in list(remaining_files.items()):
            path = os.path.join(target_dir, name)
            try:
                if not os.path.lexists(path):
                    remaining_files.pop(name, None)
                    continue
                if os.path.islink(path) or not os.path.isfile(path):
                    errors.append(ds4_i18n.tr(f"{name} 不是常规文件", f"{name} is not a regular file"))
                    continue
                if name in tracked_backup_set:
                    # NEVER delete a backed-up live file before verifying its .sml-backup exists & is valid:
                    # defer to Loop 2 so atomic os.replace(bk, path) swaps directly or aborts with live file intact!
                    remaining_files.pop(name, None)
                    continue
                if sha256_file(path) == digest:
                    os.remove(path)
                    remaining_files.pop(name, None)
                else:
                    conflicts.add(name)
                    remaining_files.pop(name, None)
            except OSError as e:
                errors.append(f"{name} ({e.strerror or e})")

        remaining_backups = []
        conflict_backups = []
        for name in tracked_backups:
            path = os.path.join(target_dir, name)
            bk = path + BACKUP
            if name in remaining_files:
                # Loop 1 hit an I/O error removing the live plugin shim: keep backup pending for retry
                remaining_backups.append(name)
                continue
            path_exists = os.path.lexists(path)
            bk_exists = os.path.lexists(bk)

            if path_exists and bk_exists:
                if os.path.islink(path) or not os.path.isfile(path) or os.path.islink(bk) or not os.path.isfile(bk):
                    errors.append(ds4_i18n.tr(
                        f"{name} 或其备份不是常规文件",
                        f"{name} or its backup is not a regular file",
                    ))
                    remaining_backups.append(name)
                    continue
                try:
                    path_hash = sha256_file(path)
                    bk_hash = sha256_file(bk)
                except OSError as e:
                    errors.append(f"{name} ({e.strerror or e})")
                    remaining_backups.append(name)
                    continue
                if path_hash == bk_hash:
                    # Identical contents: original file is already in place; remove redundant backup safely
                    try:
                        os.remove(bk)
                    except OSError as e:
                        errors.append(f"{name}{BACKUP} ({e.strerror or e})")
                        remaining_backups.append(name)
                    continue
                if orig_digests.get(name) and path_hash == orig_digests[name]:
                    # Confirmed plugin shim at target: safe to atomically restore original backup over it
                    try:
                        os.replace(bk, path)
                    except OSError as e:
                        errors.append(f"{name}{BACKUP} ({e.strerror or e})")
                        remaining_backups.append(name)
                    continue
                # Target belongs to user and differs from original backup: preserve BOTH & keep traceable record!
                conflicts.add(name)
                conflicts.add(name + BACKUP)
                conflict_backups.append(name)
                remaining_backups.append(name)
                continue

            if path_exists and not bk_exists:
                if os.path.islink(path) or not os.path.isfile(path):
                    errors.append(ds4_i18n.tr(f"{name} 不是常规文件", f"{name} is not a regular file"))
                    remaining_backups.append(name)
                    continue
                try:
                    path_hash = sha256_file(path)
                except OSError as e:
                    errors.append(f"{name} ({e.strerror or e})")
                    remaining_backups.append(name)
                    continue
                if orig_digests.get(name) and path_hash == orig_digests[name]:
                    missing_backup_err = True
                    errors.append(ds4_i18n.tr(
                        f"缺少旧版原始备份 {name}{BACKUP}",
                        f"missing legacy backup {name}{BACKUP}",
                    ))
                    remaining_backups.append(name)
                    continue
                # User resolved a prior conflict by removing .sml-backup (keeping their own target file),
                # or replaced target and removed .sml-backup beforehand -> preserve target and finish cleanly.
                if name not in prev_conflict_backups:
                    conflicts.add(name)
                continue

            # path does NOT exist
            if not bk_exists:
                missing_backup_err = True
                errors.append(ds4_i18n.tr(
                    f"缺少旧版原始备份 {name}{BACKUP}",
                    f"missing legacy backup {name}{BACKUP}",
                ))
                remaining_backups.append(name)
                continue
            if os.path.islink(bk) or not os.path.isfile(bk):
                errors.append(ds4_i18n.tr(
                    f"备份文件 {name}{BACKUP} 不是常规文件",
                    f"backup file {name}{BACKUP} is not a regular file",
                ))
                remaining_backups.append(name)
                continue
            try:
                os.replace(bk, path)
            except OSError as e:
                errors.append(f"{name}{BACKUP} ({e.strerror or e})")
                remaining_backups.append(name)

        kept = sorted(conflicts)
        conflict_list = sorted(set(conflict_backups))
        entry["files"] = remaining_files
        entry["backups"] = remaining_backups
        entry["plugin_files"] = orig_digests
        entry["conflict_backups"] = conflict_list
        entry["kept_files"] = kept

        if errors:
            entry["files_cleaned"] = False
            entry["status"] = "missing_backup" if missing_backup_err else "io_error"
            try:
                manifest.save()
            except (OSError, InstallError):
                pass
            detail = "; ".join(errors)
            raise InstallError(ds4_i18n.tr(
                f"旧版文件恢复失败（{detail}），已保留清理记录以便修复权限或补回备份后重试。",
                f"Legacy file restoration failed ({detail}); kept cleanup record so you can retry after fixing permissions or restoring backups.",
            ))

        if remaining_backups or remaining_files:
            # Unresolved user file conflict: NEVER mark files_cleaned=True or delete manifest entry!
            entry["files_cleaned"] = False
            entry["status"] = "conflict"
            manifest.save()
            restored = (
                without_token(launch_options, entry.get("launch_original", ""), entry["launch_applied"])
                if entry.get("launch_applied") is not None else cur_opts
            )
            msg = ds4_i18n.tr(
                f"旧版文件恢复存在冲突（{'、'.join(kept)}）：目标文件与原始备份内容不同，已保留两个文件与恢复记录。请手动保留需要的文件并移走另一个后再次点击清理。",
                f"Legacy restore conflict ({', '.join(kept)}): target file differs from the original backup. Kept both files and the recovery record; keep one manually and move/delete the other, then retry cleanup.",
            )
            return {
                "launch_options": restored,
                "kept": kept,
                "conflicts": conflict_list,
                "status": "conflict",
                "unresolved": True,
                "message": msg,
                "pending_confirm": False,
            }

        try:
            os.remove(os.path.join(target_dir, LITE + LIB_OFF))
        except OSError:
            pass
        for name in (STATUS, STATUS + ".tmp"):
            try:
                os.remove(os.path.join(target_dir, name))
            except OSError:
                pass
        entry["files_cleaned"] = True
        entry["conflict_backups"] = []

    if entry.get("launch_applied") is not None:
        restored = without_token(launch_options, entry.get("launch_original", ""), entry["launch_applied"])
    else:
        restored = cur_opts
    if staged and restored != cur_opts:
        entry["pending_uninstall"] = True
        entry["pending_launch_options"] = restored
        entry["status"] = "pending_launch_confirm"
        manifest.save()
        return {
            "launch_options": restored, "kept": kept, "conflicts": [],
            "status": "pending_launch_confirm", "unresolved": False, "message": "", "pending_confirm": True,
        }
    del manifest.entries[appid]
    manifest.save()
    return {
        "launch_options": restored, "kept": kept, "conflicts": [],
        "status": "restored", "unresolved": False, "message": "", "pending_confirm": False,
    }


def confirm_disable(manifest, appid, verified_launch_options):
    """Phase 2 of staged legacy cleanup: remove appid from manifest ONLY after Steam readback matches."""
    entry = manifest.entries.get(appid)
    if not entry:
        return True
    if not entry.get("pending_uninstall") or not entry.get("files_cleaned"):
        return False
    expected = (entry.get("pending_launch_options") or "").strip()
    if (verified_launch_options or "").strip() != expected:
        return False
    del manifest.entries[appid]
    manifest.save()
    return True
