# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 x7c46
"""Native Linux Vulkan FSR 4.1.2 support via auz466/fsr4up-vk (amd_fidelityfx_upscaler_vk.so).

Completely separate from the Windows/Proton OptiScaler path:
- Matches supported native Linux Vulkan static recompilation games through a declarative PROFILES table.
- Supports two deployment modes:
    * "env": copies the bundled .so into the plugin runtime dir and injects an env var (e.g. SAVAGEWIND_FSR4_LIB)
      plus FSR4UP_LOG into Steam launch options.
    * "drop_in": copies the bundled .so next to the game binary (backing up any preexisting user .so first and
      verifying SHA-256 on uninstall so user files are never deleted) and injects FSR4UP_LOG for live verification
      across all AMD GPUs supported by fsr4up-vk (FSR4L-i8 / FSR4-i8-2 / FSR4-i8 / FP8).
    * "unsupported": recognized so the panel shows a clear explanation instead of trying to inject.
"""

import os
import posixpath
import re
import secrets
import shutil
import time

import dk_fs
import ds4_i18n

SO_NAME = "amd_fidelityfx_upscaler_vk.so"
LOG_ENV = "FSR4UP_LOG"
LOG_MAX_BYTES = 4 * 1024 * 1024

_NON_NATIVE_EXTS = (".exe", ".dll", ".bat", ".cmd", ".lnk", ".msi", ".com", ".so", ".ini", ".cfg",
                    ".json", ".txt", ".log", ".md", ".zip", ".7z", ".tar", ".gz", ".png", ".jpg", ".desktop")
_EMULATOR_NAMES = ("yuzu", "ryujinx", "suyu", "sudachi", "citron", "eden", "cemu", "retroarch",
                   "dolphin", "rpcs3", "pcsx2", "torzu", "emudeck", "steam-rom-manager", "srm")
_SAFE_UNQUOTED = re.compile(r"^[A-Za-z0-9_./:+@,-]+$")
_ENV_ASSIGN_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", re.S)


def _match_savagewind(exe_path, exe_dir, base_low, name_low, siblings_low):
    return bool(re.match(r"^savage[_-]?wind(?:$|[^a-z0-9])|^savagewind(?:$|[^a-z0-9])", base_low))


def _match_longshot(exe_path, exe_dir, base_low, name_low, siblings_low):
    return ("longshot_vk.so" in siblings_low
            and bool(re.match(r"^longshot(?:$|[._-])", base_low)))


def _match_ultratears(exe_path, exe_dir, base_low, name_low, siblings_low):
    dir_low = os.path.basename(exe_dir.rstrip("/\\")).lower()
    return (bool(re.search(r"ultra[_-]?tears", base_low))
            or bool(re.search(r"ultra[_-]?tears", dir_low))
            or bool(re.search(r"ultra[_-]?tears", name_low)))


def _match_totk_recomp(exe_path, exe_dir, base_low, name_low, siblings_low):
    if _match_ultratears(exe_path, exe_dir, base_low, name_low, siblings_low):
        return False
    if re.search(r"ultra[_-]?tears", name_low):
        return False
    if any(emu in base_low for emu in _EMULATOR_NAMES):
        return False
    if re.search(r"(?:^|[_.-])(setup|installer|xlate|config|updater)(?:$|[_.-])", base_low):
        return False
    if re.match(r"^totk(?:$|[_.-])", base_low):
        return True
    if "totk" in base_low and ("recomp" in base_low or "totk.ini" in siblings_low):
        return True
    return False


# Declarative native Vulkan game profiles, evaluated in order (ultratears BEFORE totk-recomp).
PROFILES = (
    {
        "id": "savagewind",
        "title": "《旷野之息》Savage Wind",
        "deploy": "env",
        "env_var": "SAVAGEWIND_FSR4_LIB",
        "supported": True,
        "experimental": False,
        "upscalers": ["FSR 4 (Linux 原生)"],
        "upscalers_en": ["FSR 4 (Native Linux)"],
        "proxy_label": "SAVAGEWIND_FSR4_LIB",
        "tip": "请在游戏内「视频 → 超分」中选择 FSR 4（插件已通过 SAVAGEWIND_FSR4_LIB 自动加载 FSR 4.1.2）。",
        "tip_en": "Pick FSR 4 under Video → Upscaling in-game (loaded automatically via SAVAGEWIND_FSR4_LIB).",
        "install_tip": "安装完成后请重启游戏，并在游戏内「视频 → 超分」中选择 FSR 4。",
        "install_tip_en": "Restart the game after installing, then select FSR 4 under Video → Upscaling.",
        "broken": "",
        "broken_en": "",
        "game_log_mode": "savagewind",
        "match": _match_savagewind,
    },
    {
        "id": "longshot",
        "title": "《时之笛》Longshot",
        "deploy": "drop_in",
        "env_var": "",
        "supported": True,
        "experimental": False,
        "upscalers": ["FSR 4 (Linux 原生)"],
        "upscalers_en": ["FSR 4 (Native Linux)"],
        "proxy_label": f"bin/{SO_NAME}",
        "tip": f"已放入 bin/{SO_NAME}，请在游戏设置中启用 FSR 4。",
        "tip_en": f"Placed bin/{SO_NAME}; enable FSR 4 in the game's graphics settings.",
        "install_tip": f"安装后会将 {SO_NAME} 放入主程序同级目录，重启游戏后在设置中启用 FSR 4 即可。",
        "install_tip_en": f"Installs {SO_NAME} next to the game binary; restart and enable FSR 4 in settings.",
        "broken": "",
        "broken_en": "",
        "game_log_mode": "none",
        "match": _match_longshot,
    },
    {
        "id": "ultratears",
        "title": "《王国之泪》UltraTears",
        "deploy": "unsupported",
        "env_var": "",
        "supported": False,
        "experimental": False,
        "upscalers": ["FSR 3.1 (内置静态)"],
        "upscalers_en": ["FSR 3.1 (built-in)"],
        "proxy_label": "",
        "tip": "请在 UltraTears 内置画面设置中直接使用 FSR 3.1。",
        "tip_en": "Use the built-in FSR 3.1 option inside UltraTears' graphics settings.",
        "install_tip": "",
        "install_tip_en": "",
        "broken": "《王国之泪》UltraTears 当前仅内置静态编译的 FSR 1 / FSR 3.1，不加载外部 FSR 4 .so，暂不支持原生 FSR 4。",
        "broken_en": "UltraTears currently ships statically compiled FSR 1 / FSR 3.1 only and does not load external FSR 4 .so libraries.",
        "game_log_mode": "none",
        "match": _match_ultratears,
    },
    {
        "id": "totk-recomp",
        "title": "《王国之泪》totk-pc-recomp",
        "deploy": "drop_in",
        "env_var": "",
        "supported": True,
        "experimental": True,
        "upscalers": ["FSR 4 (Linux 原生 · 实验性)"],
        "upscalers_en": ["FSR 4 (Native Linux · Experimental)"],
        "proxy_label": SO_NAME,
        "tip": (f"实验性支持：需对应版本已开启 Linux Vulkan FSR 4 加载。"
                f"已放入同级 {SO_NAME}，请在游戏内设置（F1）或 totk.ini 中将 scene_upscaler 设为 fsr4。"),
        "tip_en": (f"Experimental: requires a build with Linux Vulkan FSR 4 loading enabled. "
                   f"Placed {SO_NAME} beside the binary; set scene_upscaler=fsr4 in F1 settings or totk.ini."),
        "install_tip": (f"实验性支持：安装后会将 {SO_NAME} 放入程序同级目录，"
                        "请在游戏内设置（F1）或 totk.ini 中开启 FSR 4（需对应版本已支持 Linux Vulkan FSR 4 加载）。"),
        "install_tip_en": (f"Experimental: installs {SO_NAME} beside the binary; enable FSR 4 in F1 settings or totk.ini "
                           "(requires a build with Linux Vulkan FSR 4 support)."),
        "broken": "",
        "broken_en": "",
        "game_log_mode": "totk",
        "match": _match_totk_recomp,
    },
)

PROFILES_BY_ID = {p["id"]: p for p in PROFILES}


def get_profile(profile_id):
    return PROFILES_BY_ID.get(profile_id or "")


def profile_texts(profile_id):
    """Return localized (upscalers, tip, install_tip, broken) for a native profile."""
    p = get_profile(profile_id)
    if not p:
        return [], "", "", ""
    if ds4_i18n.is_en():
        return (
            list(p.get("upscalers_en") or p["upscalers"]),
            p.get("tip_en", p["tip"]),
            p.get("install_tip_en", p["install_tip"]),
            p.get("broken_en", p["broken"]),
        )
    return list(p["upscalers"]), p["tip"], p["install_tip"], p["broken"]


def source_ready(so_src):
    return bool(so_src and os.path.isfile(so_src))


def is_linux_native_binary(path):
    """True for an AppImage or Linux ELF binary (excludes Windows executables and non-binaries)."""
    if not path or not os.path.isfile(path):
        return False
    low = path.lower()
    if low.endswith(".appimage"):
        return True
    if low.endswith(_NON_NATIVE_EXTS):
        return False
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"\x7fELF"
    except OSError:
        return False


def match_profile(exe_path, shortcut_name=""):
    """Return matching profile dict for a native Linux shortcut, or None if not a known native Vulkan target."""
    if not is_linux_native_binary(exe_path):
        return None
    exe_dir = os.path.dirname(exe_path)
    base_low = os.path.basename(exe_path).lower()
    name_low = (shortcut_name or "").lower()
    try:
        siblings_low = {n.lower() for n in os.listdir(exe_dir)}
    except OSError:
        siblings_low = set()
    for profile in PROFILES:
        if profile["match"](exe_path, exe_dir, base_low, name_low, siblings_low):
            return profile
    return None


def analyze(exe_path, shortcut_name="", start_dir="", launch_options=""):
    """Analyze a non-Steam native Linux shortcut. Returns a game-info dict or None if not matched."""
    profile = match_profile(exe_path, shortcut_name)
    if not profile:
        return None
    exe_dir = os.path.dirname(exe_path)
    return {
        "exe_dir": exe_dir,
        "exe_name": os.path.basename(exe_path),
        "upscalers": list(profile["upscalers"]),
        "anticheat": "",
        "manual_optiscaler": False,
        "bits32": False,
        "ubisoft": False,
        "hdr": "",
        "mode": "native_vk",
        "native_vk": True,
        "native_profile": profile["id"],
        "native_deploy": profile["deploy"],
        "native_env_var": profile["env_var"],
        "native_experimental": profile["experimental"],
        "broken": profile["broken"],
        "tip": profile["tip"],
        "install_tip": profile["install_tip"],
        "start_dir": start_dir or exe_dir,
        "shortcut_launch_options": launch_options or "",
    }


# ---- POSIX shell launch options manipulation (quote-aware, preserves spaces and user variables) ----

def split_shell_tokens(text):
    """Split a POSIX shell launch-options string into raw tokens while keeping quoting intact."""
    tokens = []
    cur = []
    quote = None
    esc = False
    for ch in (text or ""):
        if esc:
            cur.append(ch)
            esc = False
            continue
        if quote == "'":
            cur.append(ch)
            if ch == "'":
                quote = None
            continue
        if quote == '"':
            cur.append(ch)
            if ch == "\\":
                esc = True
            elif ch == '"':
                quote = None
            continue
        if ch == "\\":
            cur.append(ch)
            esc = True
        elif ch in ("'", '"'):
            cur.append(ch)
            quote = ch
        elif ch.isspace():
            if cur:
                tokens.append("".join(cur))
                cur = []
        else:
            cur.append(ch)
    if cur:
        tokens.append("".join(cur))
    return tokens


def unquote_value(raw):
    """Unquote a single shell value (POSIX rules: inside double quotes only \\", \\\\, \\$, \\`, \\<nl> unescape)."""
    out = []
    quote = None
    esc = False
    for ch in (raw or ""):
        if esc:
            if quote == '"' and ch not in ('"', "\\", "$", "`", "\n"):
                out.append("\\")
            out.append(ch)
            esc = False
            continue
        if quote == "'":
            if ch == "'":
                quote = None
            else:
                out.append(ch)
            continue
        if quote == '"':
            if ch == "\\":
                esc = True
            elif ch == '"':
                quote = None
            else:
                out.append(ch)
            continue
        if ch == "\\":
            esc = True
        elif ch in ("'", '"'):
            quote = ch
        else:
            out.append(ch)
    if esc:
        out.append("\\")
    return "".join(out)


def parse_env_token(token):
    """Return (KEY, unquoted_value) if token is a POSIX KEY=VALUE assignment, else (None, None)."""
    m = _ENV_ASSIGN_RE.match(token or "")
    if not m:
        return None, None
    return m.group(1), unquote_value(m.group(2))


def format_env_token(key, value, always_quote=True):
    """Format KEY=VALUE safely for POSIX /bin/sh."""
    value = str(value)
    if not always_quote and value and _SAFE_UNQUOTED.match(value):
        return f"{key}={value}"
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$").replace("`", "\\`")
    return f'{key}="{escaped}"'


_UPPER_ENV_RE = re.compile(r"^[A-Z_][A-Z0-9_]*=")


def extract_env_var(options, key):
    """Return the effective (last) unquoted value of KEY before %command%, or "" if absent."""
    tokens = split_shell_tokens(options)
    cmd_idx = tokens.index("%command%") if "%command%" in tokens else len(tokens)
    result = ""
    for tok in tokens[:cmd_idx]:
        k, v = parse_env_token(tok)
        if k == key:
            result = v
    return result


def has_env_var(options, key):
    """True when KEY=... is assigned before %command% in launch options."""
    tokens = split_shell_tokens(options)
    if "%command%" not in tokens:
        return False
    cmd_idx = tokens.index("%command%")
    return any(parse_env_token(tok)[0] == key for tok in tokens[:cmd_idx])


def _token_ends_stmt(tok):
    """True when shell token tok ends with an unquoted statement separator (; / && / ||)."""
    if tok in (";", "&&", "||"):
        return True
    i, n = 0, len(tok)
    last_sep = False
    while i < n:
        ch = tok[i]
        if ch == '"':
            i += 1
            while i < n:
                if tok[i] == "\\" and i + 1 < n:
                    i += 2
                elif tok[i] == '"':
                    i += 1
                    break
                else:
                    i += 1
            last_sep = False
        elif ch == "'":
            end_q = tok.find("'", i + 1)
            i = n if end_q < 0 else end_q + 1
            last_sep = False
        elif ch == "\\" and i + 1 < n:
            i += 2
            last_sep = False
        elif ch == ";":
            i += 1
            last_sep = (i == n)
        elif ch in ("&", "|") and i + 1 < n and tok[i + 1] == ch:
            i += 2
            last_sep = (i == n)
        else:
            i += 1
            last_sep = False
    return last_sep


def with_env_vars(options, env_map):
    """Insert or update KEY="VALUE" assignments before wrappers and %command%, deduplicating existing keys
    and preserving all other user options, prior shell statements (e.g. `cmd1; %command%`), and game arguments."""
    if not env_map:
        return (options or "").strip()
    tokens = split_shell_tokens((options or "").strip())
    if "%command%" in tokens:
        cmd_idx = tokens.index("%command%")
        prefix = list(tokens[:cmd_idx])
        suffix = list(tokens[cmd_idx + 1:])
    else:
        # Without %command%, only promote leading uppercase POSIX ENV=VALUE assignments; lowercase game flags
        # like `scene_upscaler=fsr4 -fullscreen` stay after %command% so Steam passes them to the executable.
        prefix = []
        suffix = []
        in_prefix = True
        for tok in tokens:
            if in_prefix and _UPPER_ENV_RE.match(tok):
                prefix.append(tok)
            else:
                in_prefix = False
                suffix.append(tok)

    # Keep any preceding shell statements (`mkdir -p /tmp/x; ...`) before our env vars so the env vars apply to %command%
    stmt_head_end = 0
    for idx, tok in enumerate(prefix):
        if _token_ends_stmt(tok):
            stmt_head_end = idx + 1
    stmt_head = prefix[:stmt_head_end]
    stmt_tail = prefix[stmt_head_end:]

    # Split final statement prefix into leading env assignments and wrapper commands (~/lsfg, mako-run, gamescope, etc.)
    split_at = 0
    while split_at < len(stmt_tail) and parse_env_token(stmt_tail[split_at])[0] is not None:
        split_at += 1
    env_part = stmt_tail[:split_at]
    wrap_part = stmt_tail[split_at:]

    # Deduplicate all existing occurrences of env_map keys in env_part (and any misplaced KEY=... in wrap_part)
    # and place updated/new assignments cleanly before wrappers so /bin/sh exports them to the wrapper chain.
    keys = set(env_map.keys())
    emitted = set()
    new_env = []
    for tok in env_part:
        k, _ = parse_env_token(tok)
        if k in keys:
            if k not in emitted:
                new_env.append(format_env_token(k, env_map[k]))
                emitted.add(k)
            continue
        new_env.append(tok)
    clean_wrap = [tok for tok in wrap_part if parse_env_token(tok)[0] not in keys]
    for k, v in env_map.items():
        if k not in emitted:
            new_env.append(format_env_token(k, v))
            emitted.add(k)

    return " ".join(stmt_head + new_env + clean_wrap + ["%command%"] + suffix).strip()


def without_env_vars(options, env_keys, original=None, applied=None):
    """Remove plugin-added env vars, restoring any original values the user had before enabling."""
    current = (options or "").strip()
    orig = (original or "").strip() if original is not None else None
    if applied is not None and current == (applied or "").strip() and orig is not None:
        return original
    keys = set(env_keys or ())
    if not keys:
        return current

    # Record any original assignments for these keys so user-defined values are restored on uninstall.
    orig_tokens = split_shell_tokens(orig or "")
    orig_has_cmd = "%command%" in orig_tokens
    orig_prefix = orig_tokens[:orig_tokens.index("%command%")] if orig_has_cmd else orig_tokens
    orig_map = {}
    for tok in orig_prefix:
        k, _ = parse_env_token(tok)
        if k in keys:
            orig_map[k] = tok

    tokens = split_shell_tokens(current)
    has_cmd = "%command%" in tokens
    if has_cmd:
        cmd_idx = tokens.index("%command%")
        prefix = tokens[:cmd_idx]
        suffix = tokens[cmd_idx + 1:]
    else:
        prefix = tokens
        suffix = []

    kept_prefix = []
    restored_keys = set()
    for tok in prefix:
        k, _ = parse_env_token(tok)
        if k in keys:
            if k in orig_map and k not in restored_keys:
                kept_prefix.append(orig_map[k])
                restored_keys.add(k)
            continue
        kept_prefix.append(tok)

    if not kept_prefix:
        if orig is not None and not orig_has_cmd:
            return " ".join(suffix).strip()
        if not suffix:
            return orig if orig in ("", "%command%") else ""
        return " ".join(["%command%"] + suffix).strip() if has_cmd else " ".join(suffix).strip()

    if has_cmd:
        return " ".join(kept_prefix + ["%command%"] + suffix).strip()
    return " ".join(kept_prefix + suffix).strip()


# ---- install / uninstall ----

class NativeInstallError(Exception):
    pass


_SHA_CACHE = {}  # (abspath, mtime_ns, size) -> sha256 hex (avoids re-hashing 69 MB .so repeatedly)


def _sha256_cached(path):
    st = os.stat(path)
    key = (os.path.abspath(path), st.st_mtime_ns, st.st_size)
    digest = _SHA_CACHE.get(key)
    if digest is not None:
        return digest
    digest = dk_fs.sha256_file(path)
    if len(_SHA_CACHE) >= 16:
        _SHA_CACHE.pop(next(iter(_SHA_CACHE)))
    _SHA_CACHE[key] = digest
    return digest


def _copy_so_atomic(src, dst, src_hash=None, dst_hash=None):
    """Copy .so atomically with 0755 permissions (O_CREAT|O_EXCL|O_NOFOLLOW + fsync), refusing symlinks."""
    if os.path.islink(dst) or (os.path.lexists(dst) and not os.path.isfile(dst)):
        raise NativeInstallError(ds4_i18n.tr(
            f"目标 {os.path.basename(dst)} 不是常规文件，已拒绝修改。",
            f"Target {os.path.basename(dst)} is not a regular file; refused to modify.",
        ))
    src_hash = src_hash or _sha256_cached(src)
    if os.path.isfile(dst):
        cur = dst_hash if dst_hash is not None else dk_fs.sha256_file(dst)
        if cur == src_hash:
            try:
                os.chmod(dst, 0o755)
            except OSError:
                pass
            return src_hash
    parent = os.path.dirname(dst)
    os.makedirs(parent, exist_ok=True)
    tmp = os.path.join(parent, f".{os.path.basename(dst)}.{os.getpid()}.{secrets.token_hex(6)}.ds4-tmp")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(tmp, flags, 0o600)
        try:
            wf = os.fdopen(fd, "wb")
        except BaseException:
            try:
                os.close(fd)
            except OSError:
                pass
            raise
        try:
            with wf, open(src, "rb") as rf:
                shutil.copyfileobj(rf, wf, 1024 * 1024)
                wf.flush()
                try:
                    os.fsync(wf.fileno())
                except OSError:
                    pass
        except BaseException:
            if os.path.lexists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
            raise
        try:
            os.chmod(tmp, 0o755)
        except OSError:
            pass
        os.replace(tmp, dst)
    finally:
        if os.path.lexists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
    return src_hash


def shared_so_path(data_dir):
    return os.path.join(data_dir, "fsr4", SO_NAME)


def log_path_for(data_dir, appid):
    return os.path.join(data_dir, "native", "logs", f"fsr4up-{appid}.log")


def backup_path_for(data_dir, appid):
    return os.path.join(data_dir, "native", "backups", str(appid), SO_NAME)


def install(game, so_src, data_dir, launch_options, existing_entry=None):
    """Install native Vulkan FSR 4.1.2 Lite for one matched game.
    Returns (registry_entry, new_launch_options)."""
    profile = get_profile(game.get("native_profile"))
    if not profile or not profile["supported"]:
        raise NativeInstallError(game.get("broken") or ds4_i18n.tr(
            "此原生 Linux 游戏暂不支持 FSR 4。",
            "This native Linux game does not support external FSR 4 yet.",
        ))
    if not source_ready(so_src):
        raise NativeInstallError(ds4_i18n.tr(
            f"插件内缺少原生库文件 assets/{SO_NAME}，请重新安装完整版（Full）插件包。",
            f"Missing native library assets/{SO_NAME}. Install the Full edition ZIP to enable native Linux games.",
        ))

    appid = game["appid"]
    exe_dir = game["exe_dir"]
    log_file = log_path_for(data_dir, appid)

    prev = existing_entry or {}
    original_opts = prev.get("launch_original", launch_options)
    backup_so = prev.get("backup_so", "")
    env_map = {}

    try:
        os.makedirs(os.path.dirname(log_file), exist_ok=True)
        # Start a clean fsr4up log on fresh install/reinstall so stale history never leaks in.
        try:
            if os.path.exists(log_file):
                os.remove(log_file)
        except OSError:
            pass
        src_hash = _sha256_cached(so_src)
        if profile["deploy"] == "env":
            target_so = shared_so_path(data_dir)
            so_hash = _copy_so_atomic(so_src, target_so, src_hash=src_hash)
            env_map[profile["env_var"]] = target_so
            env_map[LOG_ENV] = log_file
        elif profile["deploy"] == "drop_in":
            target_so = os.path.join(exe_dir, SO_NAME)
            cur_hash = None
            backup_valid = bool(backup_so and os.path.isfile(backup_so) and not os.path.islink(backup_so))
            # Back up a preexisting user .so (never overwrite a valid earlier backup on reinstall,
            # never skip backup when target_so is unreadable, and reject symlinks/directories!).
            if os.path.lexists(target_so):
                if os.path.islink(target_so) or not os.path.isfile(target_so):
                    raise NativeInstallError(ds4_i18n.tr(
                        f"目标 {SO_NAME} 不是常规文件，已拒绝覆盖。",
                        f"Target {SO_NAME} is not a regular file; refused to overwrite.",
                    ))
                prev_installed = prev.get("so_sha256", "")
                cur_hash = dk_fs.sha256_file(target_so)
                if backup_so and not backup_valid:
                    if cur_hash not in (prev_installed, src_hash):
                        # Stale missing backup while user replaced target_so: back up user's current file cleanly!
                        backup_so = ""
                    else:
                        raise NativeInstallError(ds4_i18n.tr(
                            f"缺少原有 {SO_NAME} 备份文件，已拒绝覆盖重装，请先恢复备份后再试。",
                            f"Original {SO_NAME} backup is missing; refusing reinstall until backup is restored.",
                        ))
                if not backup_so and cur_hash not in (prev_installed, src_hash):
                    bpath = backup_path_for(data_dir, appid)
                    _copy_so_atomic(target_so, bpath, src_hash=cur_hash)
                    backup_so = bpath
            elif backup_so and not backup_valid:
                raise NativeInstallError(ds4_i18n.tr(
                    f"缺少原有 {SO_NAME} 备份文件，已拒绝覆盖重装，请先恢复备份后再试。",
                    f"Original {SO_NAME} backup is missing; refusing reinstall until backup is restored.",
                ))
            so_hash = _copy_so_atomic(so_src, target_so, src_hash=src_hash, dst_hash=cur_hash)
            env_map[LOG_ENV] = log_file
        else:
            raise NativeInstallError(ds4_i18n.tr(
                f"未知的原生部署模式：{profile['deploy']}",
                f"Unknown native deployment mode: {profile['deploy']}",
            ))
    except OSError as e:
        raise NativeInstallError(ds4_i18n.tr(
            f"无法部署 {SO_NAME}（{dk_fs.shown(e)}）。",
            f"Could not deploy {SO_NAME} ({dk_fs.shown(e)}).",
        )) from e

    new_opts = with_env_vars(launch_options, env_map)
    entry = {
        "mode": "native_vk",
        "native_profile": profile["id"],
        "native_deploy": profile["deploy"],
        "native_env_var": profile["env_var"],
        "exe_dir": exe_dir,
        "exe_name": game["exe_name"],
        "proxy": profile["proxy_label"],
        "target_so": target_so,
        "so_sha256": so_hash,
        "backup_so": backup_so,
        "env_keys": list(env_map.keys()),
        "log_path": log_file,
        "log_offset": 0,
        "launch_original": original_opts,
        "launch_applied": new_opts,
        "installed_at": time.time(),
        "verdict": "unplayed",
        "detail": "",
    }
    return entry, new_opts


def uninstall(entry, launch_options):
    """Idempotently remove native Vulkan FSR 4.1.2 Lite and restore any backed-up user .so and launch options.
    - When entry['files_cleaned'] is already True (retry after a failed Steam launch-option save), skips file work.
    - Never deletes a user-replaced drop_in .so (hash mismatch).
    - If a recorded backup_so is missing before restoration, raises NativeInstallError and leaves files & record intact.
    Returns restored launch_options string."""
    deploy = entry.get("native_deploy", "")
    target_so = entry.get("target_so", "")
    backup_so = entry.get("backup_so", "")
    expected_hash = entry.get("so_sha256", "")

    if not entry.get("files_cleaned"):
        if deploy == "drop_in" and target_so:
            user_replaced = False
            if os.path.lexists(target_so):
                if os.path.islink(target_so) or not os.path.isfile(target_so):
                    raise NativeInstallError(ds4_i18n.tr(
                        f"目标 {SO_NAME} 不是常规文件，已拒绝修改并保留恢复记录。",
                        f"Target {SO_NAME} is not a regular file; refused to modify and kept recovery record.",
                    ))
                try:
                    cur_hash = dk_fs.sha256_file(target_so)
                except OSError as e:
                    raise NativeInstallError(ds4_i18n.tr(
                        f"无法校验 {SO_NAME}（{dk_fs.shown(e)}）。",
                        f"Could not verify {SO_NAME} ({dk_fs.shown(e)}).",
                    )) from e
                if expected_hash and cur_hash != expected_hash:
                    user_replaced = True

            # Pre-flight: if an original user .so backup was recorded and the user didn't replace target_so,
            # verify the backup exists BEFORE deleting or overwriting anything.
            target_dir = os.path.dirname(target_so)
            if user_replaced:
                # User intentionally replaced target_so with their own .so: preserve it and clean any orphaned backup.
                if backup_so and os.path.isfile(backup_so) and not os.path.islink(backup_so):
                    try:
                        os.remove(backup_so)
                        os.rmdir(os.path.dirname(backup_so))
                    except OSError:
                        pass
            elif not os.path.lexists(target_so) and not os.path.isdir(target_dir):
                # Entire game folder was deleted/uninstalled: don't recreate it just to drop a 69 MB backup.
                if backup_so and os.path.isfile(backup_so) and not os.path.islink(backup_so):
                    try:
                        os.remove(backup_so)
                        os.rmdir(os.path.dirname(backup_so))
                    except OSError:
                        pass
            elif backup_so:
                if not os.path.isfile(backup_so) or os.path.islink(backup_so):
                    raise NativeInstallError(ds4_i18n.tr(
                        f"缺少原始 {SO_NAME} 备份文件，已保留当前文件与恢复记录，请恢复备份后重试。",
                        f"Original {SO_NAME} backup is missing; kept current file and recovery record so you can retry.",
                    ))
                try:
                    bk_hash = dk_fs.sha256_file(backup_so)
                    _copy_so_atomic(backup_so, target_so, src_hash=bk_hash)
                    try:
                        os.remove(backup_so)
                        os.rmdir(os.path.dirname(backup_so))
                    except OSError:
                        pass
                except OSError as e:
                    raise NativeInstallError(ds4_i18n.tr(
                        f"无法恢复原 {SO_NAME} 备份（{dk_fs.shown(e)}）。",
                        f"Could not restore original {SO_NAME} backup ({dk_fs.shown(e)}).",
                    )) from e
            elif os.path.lexists(target_so):
                try:
                    os.remove(target_so)
                except OSError as e:
                    raise NativeInstallError(ds4_i18n.tr(
                        f"无法移除 {SO_NAME}（{dk_fs.shown(e)}）。",
                        f"Could not remove {SO_NAME} ({dk_fs.shown(e)}).",
                    )) from e

        # Clean up the plugin's per-game fsr4up log.
        log_file = entry.get("log_path", "")
        if log_file and os.path.isfile(log_file):
            try:
                os.remove(log_file)
            except OSError:
                pass

    return without_env_vars(
        launch_options,
        entry.get("env_keys", []),
        original=entry.get("launch_original"),
        applied=entry.get("launch_applied"),
    )


def sync_installed_so(entry, so_src):
    """Refresh a managed native .so copy when the bundled assets .so has been updated.
    Never overwrites a drop_in .so that the user replaced manually. Returns True when entry was updated."""
    if not entry or not source_ready(so_src):
        return False
    deploy = entry.get("native_deploy", "")
    target_so = entry.get("target_so", "")
    if not target_so or os.path.islink(target_so) or not os.path.isfile(target_so):
        return False
    try:
        src_hash = _sha256_cached(so_src)
        cur_hash = dk_fs.sha256_file(target_so)
    except OSError:
        return False
    if cur_hash == src_hash:
        if entry.get("so_sha256") != src_hash:
            entry["so_sha256"] = src_hash
            return True
        return False
    expected = entry.get("so_sha256", "")
    if deploy == "drop_in" and expected and cur_hash != expected:
        return False  # User replaced the drop_in .so manually; leave it untouched
    try:
        new_hash = _copy_so_atomic(so_src, target_so, src_hash=src_hash, dst_hash=cur_hash)
    except OSError:
        return False
    entry["so_sha256"] = new_hash
    return True


def files_status(entry):
    """Return (files_ok, missing_list) for diagnostics."""
    target_so = entry.get("target_so", "")
    if not target_so or os.path.islink(target_so) or not os.path.isfile(target_so):
        return False, [target_so or SO_NAME]
    return True, []


# ---- Linux native process detection (ELF + AppImage) ----

def process_running(exe_path, proc="/proc"):
    """True when a running Linux process matches exe_path (via cmdline, /proc/pid/exe, or AppImage APPIMAGE env)."""
    if not exe_path:
        return False
    norm_want = posixpath.normpath(exe_path.replace("\\", "/"))
    real_want = os.path.realpath(exe_path).replace("\\", "/")
    wants = {norm_want, real_want}
    is_appimage = norm_want.lower().endswith(".appimage")
    try:
        pids = [p for p in os.listdir(proc) if p.isdigit()]
    except OSError:
        return False
    for pid in pids:
        pdir = os.path.join(proc, pid)
        # 1. /proc/<pid>/cmdline
        try:
            with open(os.path.join(pdir, "cmdline"), "rb") as f:
                args = f.read(64 * 1024).split(b"\0")
            for raw in args:
                if not raw:
                    continue
                arg = posixpath.normpath(raw.decode("utf-8", "replace").replace("\\", "/"))
                if arg in wants:
                    return True
        except OSError:
            pass
        # 2. /proc/<pid>/exe symlink
        try:
            link = os.readlink(os.path.join(pdir, "exe")).replace("\\", "/")
            if link.endswith(" (deleted)"):
                link = link[:-10]
            if posixpath.normpath(link) in wants:
                return True
        except OSError:
            pass
        # 3. /proc/<pid>/environ APPIMAGE=... (FUSE or APPIMAGE_EXTRACT_AND_RUN=1)
        if is_appimage:
            try:
                with open(os.path.join(pdir, "environ"), "rb") as f:
                    env_bytes = f.read(128 * 1024)
                for item in env_bytes.split(b"\0"):
                    if item.startswith(b"APPIMAGE="):
                        val = posixpath.normpath(item[9:].decode("utf-8", "replace").replace("\\", "/"))
                        if val in wants:
                            return True
            except OSError:
                pass
    return False


# ---- logs & verdicts ----

def game_log_path(entry, home_dir, launch_options=""):
    """Resolve the game's own log file path for a native profile, or "" if none."""
    profile = get_profile(entry.get("native_profile"))
    if not profile:
        return ""
    mode = profile.get("game_log_mode", "none")
    if mode == "savagewind":
        opts = launch_options or entry.get("launch_applied") or entry.get("launch_original") or ""
        root = extract_env_var(opts, "SAVAGEWIND_DATA_ROOT")
        if root:
            root = os.path.expanduser(root)
        else:
            root = os.path.join(home_dir, ".local", "share", "savagewind")
        return os.path.join(root, "savagewind.log")
    if mode == "totk":
        exe_dir = entry.get("exe_dir", "")
        return os.path.join(exe_dir, "logs", "totk.log") if exe_dir else ""
    return ""


def read_fsr4up_log(path, offset=0, limit=256 * 1024):
    """Read new bytes from FSR4UP_LOG starting at offset. Returns (text, new_offset, mtime)."""
    try:
        st = os.stat(path)
    except OSError:
        return "", 0, 0.0
    start = offset if 0 <= offset <= st.st_size else 0
    try:
        with open(path, "rb") as f:
            if st.st_size - start > limit:
                f.seek(st.st_size - limit)
            else:
                f.seek(start)
            data = f.read(limit)
    except OSError:
        return "", st.st_size, st.st_mtime
    return data.decode("utf-8", "replace"), st.st_size, st.st_mtime


def read_tail(path, limit=128 * 1024):
    """Read up to the last limit bytes of a game log file. Returns (text, mtime)."""
    try:
        st = os.stat(path)
    except OSError:
        return "", 0.0
    try:
        with open(path, "rb") as f:
            if st.st_size > limit:
                f.seek(st.st_size - limit)
            data = f.read(limit)
    except OSError:
        return "", st.st_mtime
    return data.decode("utf-8", "replace"), st.st_mtime


def trim_log_if_huge(path, cap=LOG_MAX_BYTES):
    """Truncate FSR4UP_LOG if it ever grows past cap; returns True when truncated."""
    try:
        if os.path.getsize(path) <= cap:
            return False
        os.truncate(path, 0)
        return True
    except OSError:
        return False


_CTX_RE = re.compile(
    r"context:\s*(\d+)x(\d+)\s+from\s+up\s+to\s+(\d+)x(\d+).*?the\s+(.+?)\s+network(?:\s+for\s+up\s+to\s+\d+x\d+)?(?:\s*\(id\s+(0x[0-9a-f]+)\))?",
    re.I,
)
_PRESET_RE = re.compile(
    r"network\s*\(re\)started:\s*the\s+(.+?)\s+preset(?:\s*\((\d+)x(\d+)\s*->\s*(\d+)x(\d+)(?:,\s*id\s+(0x[0-9a-f]+))?\))?",
    re.I,
)
_DESTROY_RE = re.compile(r"context\s+destroyed(?:\s*\(id\s+(0x[0-9a-f]+)\))?", re.I)
_MISSING_RE = re.compile(r"no FSR 4\.1\.2 on this device:\s*it lacks\s+(.+)", re.I)
_MODES = ((1.0, "原生抗锯齿"), (1.5, "质量"), (1.7, "平衡"), (2.0, "性能"), (3.0, "超级性能"))
_MODES_SHORT = ((1.0, "原生AA"), (1.5, "质量"), (1.7, "平衡"), (2.0, "性能"), (3.0, "极速"))
_MODES_EN = ((1.0, "Native AA"), (1.5, "Quality"), (1.7, "Balanced"), (2.0, "Performance"), (3.0, "Ultra Performance"))
_MODES_SHORT_EN = ((1.0, "Native AA"), (1.5, "Quality"), (1.7, "Balanced"), (2.0, "Perf"), (3.0, "Ultra Perf"))
NATIVE_PAUSED_DETAIL = "游戏已关闭原生 FSR 4.1.2（如需恢复，请在游戏设置中重新开启 FSR 4）。"
NATIVE_PAUSED_DETAIL_EN = "Native FSR 4.1.2 was turned off in-game (re-enable FSR 4 in graphics settings to resume)."
_KNOWN_NETS = (
    ("FSR4L-i8", "FSR 4.1.2 Lite（FSR4L-i8）", "FSR 4.1.2 Lite (FSR4L-i8)"),
    ("FSR4-i8-2", "FSR 4.1.2 INT8（FSR4-i8-2）", "FSR 4.1.2 INT8 (FSR4-i8-2)"),
    ("FSR4-i8", "FSR 4.1.2 INT8（FSR4-i8）", "FSR 4.1.2 INT8 (FSR4-i8)"),
    ("FP8", "FSR 4.1.2 FP8", "FSR 4.1.2 FP8"),
)


def _format_native_ctx(ctx, live=False):
    ow_i, oh_i, rw_i, rh_i = ctx["ow"], ctx["oh"], ctx["rw"], ctx["rh"]
    net_desc = ctx["net"]
    ratio = (ow_i / rw_i) if rw_i else 0.0
    en = ds4_i18n.is_en()
    modes = _MODES_EN if en else _MODES
    short_modes = _MODES_SHORT_EN if en else _MODES_SHORT
    mode_name = next((m for r, m in modes if abs(ratio - r) < 0.06), f"{ratio:.2f}x" if ratio else "")
    mode_short = next((m for r, m in short_modes if abs(ratio - r) < 0.06), f"{ratio:.2f}x" if ratio else "")
    res_part = f"{rw_i}×{rh_i} → {ow_i}×{oh_i}" + (f" ({mode_name})" if mode_name else "")
    toast_res = f"{rw_i}×{rh_i} → {ow_i}×{oh_i}" + (f" ({mode_short})" if mode_short else "")
    preset = ctx.get("preset") or ""
    preset_note = (f", {preset} preset" if en else f"，{preset} 预设") if preset else ""

    matched = next(((zh_n, en_n) for key, zh_n, en_n in _KNOWN_NETS if key in net_desc), None)
    if matched:
        zh_n, en_n = matched
        if en:
            verb = "active" if live else "ran"
            return (
                "lite",
                f"{en_n} {verb} ({res_part}{preset_note}).",
                f"Vulkan → FSR4 · {toast_res}",
            )
        verb = "正在运行" if live else "已生效"
        return (
            "lite",
            f"{zh_n}{verb}（{res_part}{preset_note}）。",
            f"Vulkan → FSR4 · {toast_res}",
        )
    if en:
        return (
            "fsr4",
            f"FSR 4.1.2 running ({net_desc}, {res_part}{preset_note}).",
            f"Vulkan → FSR4 · {toast_res}",
        )
    return (
        "fsr4",
        f"已运行 FSR 4.1.2（{net_desc}，{res_part}{preset_note}）。",
        f"Vulkan → FSR4 · {toast_res}",
    )


def _extract_native_telemetry(log_text, live=False):
    """Structured {source, render, display, mode} telemetry for the active native Vulkan session, or None."""
    if not (log_text or "").strip():
        return None
    active = {}
    untracked_ctx = None
    ever_ctx = None
    for line in log_text.splitlines():
        m_ctx = _CTX_RE.search(line)
        if m_ctx:
            ow, oh, rw, rh, net_desc, cid = m_ctx.groups()
            ctx = {"ow": int(ow), "oh": int(oh), "rw": int(rw), "rh": int(rh), "net": net_desc}
            ever_ctx = ctx
            if cid:
                active[cid.lower()] = ctx
                untracked_ctx = None
            else:
                untracked_ctx = ctx
            continue
        m_pre = _PRESET_RE.search(line)
        if m_pre:
            _p, prw, prh, pow_, poh_, pid = m_pre.groups()
            target = (active.get(pid.lower()) if pid else None) or (
                active[next(reversed(active))] if active else (untracked_ctx or ever_ctx)
            )
            if target is not None and prw and prh and pow_ and poh_:
                target["rw"], target["rh"] = int(prw), int(prh)
                target["ow"], target["oh"] = int(pow_), int(poh_)
                ever_ctx = target
            continue
        m_des = _DESTROY_RE.search(line)
        if m_des:
            pid = m_des.group(1)
            if pid:
                active.pop(pid.lower(), None)
            else:
                active.clear()
                untracked_ctx = None
    cur = active[next(reversed(active))] if active else (untracked_ctx if untracked_ctx is not None else (None if live else ever_ctx))
    if not cur:
        return None
    ratio = (cur["ow"] / cur["rw"]) if cur["rw"] else 0.0
    short_modes = _MODES_SHORT_EN if ds4_i18n.is_en() else _MODES_SHORT
    mode_short = next((m for r, m in short_modes if abs(ratio - r) < 0.06), f"{ratio:.2f}x" if ratio else "")
    return {
        "source": "Vulkan",
        "render": f"{cur['rw']}×{cur['rh']}",
        "display": f"{cur['ow']}×{cur['oh']}",
        "mode": mode_short,
    }


def parse_fsr4up_log(log_text, live=False):
    """Parse fsr4up-vk's FSR4UP_LOG lines chronologically. Returns (verdict, detail, summary).
    When live=True, tracks active context IDs so context destruction reports 'paused' in real time."""
    if not (log_text or "").strip():
        return "", "", ""

    active = {}  # id_hex -> ctx dict
    untracked_ctx = None
    ever_ctx = None

    for line in log_text.splitlines():
        m_ctx = _CTX_RE.search(line)
        if m_ctx:
            ow, oh, rw, rh, net_desc, cid = m_ctx.groups()
            ctx = {
                "ow": int(ow), "oh": int(oh),
                "rw": int(rw), "rh": int(rh),
                "net": net_desc, "preset": "",
            }
            ever_ctx = ctx
            if cid:
                active[cid.lower()] = ctx
                untracked_ctx = None
            else:
                untracked_ctx = ctx
            continue

        m_pre = _PRESET_RE.search(line)
        if m_pre:
            preset_name, prw, prh, pow_, poh_, pid = m_pre.groups()
            target = None
            if pid and pid.lower() in active:
                target = active[pid.lower()]
            elif active:
                target = active[next(reversed(active))]
            elif untracked_ctx is not None:
                target = untracked_ctx
            elif ever_ctx is not None:
                target = ever_ctx
            if target is not None:
                target["preset"] = preset_name
                if prw and prh and pow_ and poh_:
                    target["rw"], target["rh"] = int(prw), int(prh)
                    target["ow"], target["oh"] = int(pow_), int(poh_)
                ever_ctx = target
            continue

        m_des = _DESTROY_RE.search(line)
        if m_des:
            pid = m_des.group(1)
            if pid:
                active.pop(pid.lower(), None)
            else:
                active.clear()
                untracked_ctx = None

    if ever_ctx is not None:
        if live:
            if active:
                return _format_native_ctx(active[next(reversed(active))], live=True)
            if untracked_ctx is not None:
                return _format_native_ctx(untracked_ctx, live=True)
            return "paused", ds4_i18n.tr(NATIVE_PAUSED_DETAIL, NATIVE_PAUSED_DETAIL_EN), ""
        cur = active[next(reversed(active))] if active else (untracked_ctx or ever_ctx)
        return _format_native_ctx(cur, live=False)

    missing = _MISSING_RE.findall(log_text)
    if missing:
        miss = missing[-1].strip()
        return (
            "unsupported",
            ds4_i18n.tr(
                f"当前 Vulkan 设备或驱动不支持 FSR 4.1.2（缺少 {miss}）。",
                f"This Vulkan GPU/driver does not support FSR 4.1.2 (missing {miss}).",
            ),
            "",
        )
    low = log_text.lower()
    if "create failed" in low or "was not made" in low or "functions are not all there" in low:
        return (
            "none",
            ds4_i18n.tr(
                "FSR 4.1.2 Vulkan 上下文或着色器管线创建失败，请打开「检查配置」查看日志。",
                "FSR 4.1.2 Vulkan context or shader pipeline creation failed. Open Check setup for logs.",
            ),
            "",
        )
    return "", "", ""


def parse_game_log(game_log_text, profile_id=""):
    """Fallback parse of a game's own log (savagewind.log / logs/totk.log)."""
    if not (game_log_text or "").strip():
        return "", "", ""
    for key, zh_n, en_n in _KNOWN_NETS:
        if key in game_log_text:
            return (
                "lite",
                ds4_i18n.tr(f"游戏日志确认已运行 {zh_n}。", f"Game log confirmed {en_n} active."),
                ds4_i18n.tr(f"Linux 原生 Vulkan → {en_n}", f"Native Linux Vulkan → {en_n}"),
            )
    if "4.1.2 (fsr4up-vk)" in game_log_text:
        return (
            "fsr4",
            ds4_i18n.tr("游戏已加载 fsr4up-vk（4.1.2）。", "Game loaded fsr4up-vk (4.1.2)."),
            ds4_i18n.tr("Linux 原生 Vulkan → FSR 4.1.2 (fsr4up-vk)", "Native Linux Vulkan → FSR 4.1.2 (fsr4up-vk)"),
        )
    if re.search(r"fsr4.*(failed|error|unable|missing|not found)", game_log_text, re.I):
        return (
            "none",
            ds4_i18n.tr(
                "游戏日志报告 FSR 4 加载失败，请打开「检查配置」查看日志。",
                "Game log reported an FSR 4 load failure. Open Check setup for details.",
            ),
            "",
        )
    return "", "", ""


def evaluate_session(entry, home_dir, session_offset=0, started=0.0, launch_options="", live=False):
    """Evaluate native Vulkan FSR 4 session state from FSR4UP_LOG + game log.
    Returns dict {verdict, detail, summary, log_offset, fsr4up_log, game_log}."""
    _, tip, _, _ = profile_texts(entry.get("native_profile"))
    files_ok, _ = files_status(entry)
    log_file = entry.get("log_path", "")
    fsr_text, new_offset, _fsr_mtime = read_fsr4up_log(log_file, session_offset) if log_file else ("", 0, 0.0)
    glog_path = game_log_path(entry, home_dir, launch_options)
    glog_text, glog_mtime = read_tail(glog_path) if glog_path else ("", 0.0)
    glog_fresh = bool(glog_text) and (not started or glog_mtime >= started - 2)

    verdict, detail, summary = parse_fsr4up_log(fsr_text, live=live)
    if not verdict and glog_fresh:
        verdict, detail, summary = parse_game_log(glog_text, entry.get("native_profile", ""))

    if not verdict:
        if not files_ok:
            verdict = "none"
            detail = ds4_i18n.tr(
                f"缺少 {SO_NAME}，请打开「检查配置」点击「修复配置」。",
                f"Missing {SO_NAME}. Open Check setup and click Fix setup.",
            )
        elif entry.get("native_env_var") and launch_options and not has_env_var(launch_options, entry["native_env_var"]):
            verdict = "none"
            detail = ds4_i18n.tr(
                f"启动选项缺少 {entry['native_env_var']}，请打开「检查配置」点击「修复配置」。",
                f"Launch options are missing {entry['native_env_var']}. Open Check setup and click Fix setup.",
            )
        else:
            verdict = "waiting"
            detail = tip or ds4_i18n.tr(
                "尚未检测到 FSR 4.1.2 激活，请在游戏设置中启用 FSR 4。",
                "FSR 4.1.2 has not activated yet. Enable FSR 4 in the game's graphics settings.",
            )

    telemetry = _extract_native_telemetry(fsr_text, live=live) if verdict in ("lite", "fsr4") else None
    return {
        "verdict": verdict,
        "detail": detail,
        "summary": summary,
        "telemetry": telemetry,
        "log_offset": new_offset,
        "fsr4up_log": fsr_text,
        "game_log": glog_text if glog_fresh else "",
    }


def collect_diag_lines(entry, home_dir, launch_options=""):
    """Collect the most relevant native FSR 4 diagnostic log lines for CheckPage."""
    lines = []
    log_file = entry.get("log_path", "")
    if log_file and os.path.isfile(log_file):
        text, _ = read_tail(log_file, 32 * 1024)
        for line in text.splitlines()[-12:]:
            if line.strip():
                lines.append(f"[fsr4up] {line}")
    glog = game_log_path(entry, home_dir, launch_options)
    if glog and os.path.isfile(glog):
        text, _ = read_tail(glog, 64 * 1024)
        hits = [line for line in text.splitlines() if any(k in line.lower() for k in (
            "fsr", "upscal", "fidelityfx", "vulkan", "error", "warn"))]
        for line in hits[-10:]:
            lines.append(f"[{os.path.basename(glog)}] {line}")
    return lines[-16:]
