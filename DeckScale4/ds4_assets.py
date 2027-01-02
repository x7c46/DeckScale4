# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 Steam Machine Life
# Copyright (c) 2026 x7c46 (changes)
"""What DeckScale 4 downloads. Nothing from AMD or OptiScaler ships inside the plugin.
- OptiScaler: downloaded on first setup or explicit manual update from optiscaler/OptiScaler-nightly (or pinned
  fallback OPTISCALER), unpacked with bundled 7-Zip (bin/7zz) and verified by SHA-256. Never polled in the background.
- AMD's FSR 4.1.2 files for DirectX 12 and Vulkan, downloaded from the dedicated x7c46/deckscale4-assets GitHub
  Release (AMD-signed, unmodified), strictly verified by exact size and SHA-256.
- REFramework: nightly 01482 is bundled for offline setup (bootstrap_reframework) and provisioned on demand without
  network access when a Capcom RE Engine game needs it.
- OptiPatcher: downloaded on demand (or on explicit manual update) from optiscaler/OptiPatcher (or pinned fallback
  OPTIPATCHER), verified by size and SHA-256. Never polled in the background."""
import base64
import hashlib
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import tempfile
import urllib.parse
import zipfile
import zlib
from datetime import datetime

import dk_fs
import dk_net
import dk_process
import ds4_compat
import ds4_i18n

HOSTS = frozenset({"github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com"})
REDIRECTS = HOSTS - {"github.com"}
MIRRORS = (  # Dedicated GitHub asset release (AMD-signed, exact size & SHA-256 verified)
    ("https://github.com/x7c46/deckscale4-assets/releases/download/fsr4-4.1.2/", HOSTS, REDIRECTS),
)
API_HOSTS = frozenset({"api.github.com"})
API_HEADERS = {"Accept": "application/vnd.github+json", "User-Agent": "DeckScale4"}
OPTI_API = "https://api.github.com/repos/optiscaler/OptiScaler-nightly/releases?per_page=10"
OPTI_DOWNLOADS = "https://github.com/optiscaler/OptiScaler-nightly/releases/download/"
OP_API = "https://api.github.com/repos/optiscaler/OptiPatcher/releases?per_page=10"
OP_DOWNLOADS = "https://github.com/optiscaler/OptiPatcher/releases/download/"
UB_API = "https://api.github.com/repos/cdozdil/UnityUpscalerBridge/releases?per_page=10"
UB_DOWNLOADS = "https://github.com/cdozdil/UnityUpscalerBridge/releases/download/"
COMPAT_API_FALLBACK = "https://api.github.com/repos/x7c46/DeckScale4/contents/DeckScale4/compat.json?ref=main"
MAX_ASI = 16 << 20
MAX_ARCHIVE = 256 << 20
MAX_OPTI_EXPANDED = 512 << 20
MAX_OPTI_MEMBERS = 4096
LITE_KEYS = ("Fsr4GpuSupport", "Fsr4Model")  # without them OptiScaler can't be told to run the Lite model

# The fallback for the first download when GitHub's API can't be reached (rate limit, outage): a known-good nightly.
OPTISCALER = {
    "name": "OptiScaler_v10.0.1-pre1_20270101_6112cd5c",
    "url": "https://github.com/optiscaler/OptiScaler-nightly/releases/download/nightly-20270101/"
           "OptiScaler_v10.0.1-pre1_20270101_6112cd5c.7z",
    "size": 73089834,
    "sha256": "f69a703440b6fbe3be11459c128224b04fbcf53155cfe409a6758728ff5854d2",
    "folder": "optiscaler-20261024",  # where plugins before 2.2.17 kept it
}
FSR4_FILES = {
    "amdxcffx64.dll": {"size": 85684104,
                       "sha256": "c33a287f3048bf02311cae430b6a977500b94ca7b315cd7bff751e6b03e483e3"},
    "amdvkffx64.dll": {"size": 72497568,
                       "sha256": "80e761f7c8c0ec8ead7b321df01911baaf917defae51388d29eaecb1d6bc58bd"},
}
TOTAL = OPTISCALER["size"] + sum(f["size"] for f in FSR4_FILES.values())
# REFramework (praydog, MIT) for the RE Engine games OptiScaler needs it in. Only its dinput8.dll is used, as its
# release notes say for non-VR use. The same verified archive is bundled offline and is the fallback without the API.
REFRAMEWORK = {
    "tag": "nightly-01482-f9bd6498fe44658329ed1486b26f7941a872520a",
    "url": "https://github.com/praydog/REFramework-nightly/releases/download/"
           "nightly-01482-f9bd6498fe44658329ed1486b26f7941a872520a/REFramework.zip",
    "size": 13190968,
    "sha256": "bfdfc92e675bad0f8abae0e3d5491e86b08aa0a05368a95353d852c67b8fb757",
}

# OptiPatcher (OptiScaler's ASI plugin): shows DLSS on AMD in the games the Compatibility List marks, without spoofing
# an NVIDIA card. The newest release is used; this one is the fallback when GitHub's API can't be reached.
OPTIPATCHER = {
    "tag": "v0.45",
    "url": "https://github.com/optiscaler/OptiPatcher/releases/download/v0.45/OptiPatcher_v0.45.asi",
    "size": 124928,
    "sha256": "55ff83c1f9c22aa2f57ac55d140edbdab7ddd506fa46d988861077407034fc04",
}

# UnityUpscalerBridge (cdozdil/UnityUpscalerBridge, GPL-3.0): optional ASI plugin fetched on demand to hook Unity
# 2019.4+ TAA/render pipelines into OptiScaler without bundling GPL binaries into this BSD-3-Clause plugin.
UNITY_BRIDGE = {
    "tag": "v0.5.2",
    "url": "https://github.com/cdozdil/UnityUpscalerBridge/releases/download/v0.5.2/UnityUpscalerBridge-0.5.2-fc63235.zip",
    "size": 320600,
    "sha256": "907200e6e9cb5430c0fee8f3e2852a0ffca3bacf6470b80c8864b9d021c20616",
}


# ---- small helpers ----

def label(build):
    """"OptiScaler v10.0.0-pre1 (Nov 7, 2026)" for a build like "OptiScaler_v10.0.0-pre1_20261107" (the widget's
    OptiPackage.Label): nightlies share a version number, so the date tells them apart."""
    if not build:
        return ""
    name = build[len("OptiScaler_"):] if build.lower().startswith("optiscaler_") else build
    match = re.search(r"_(\d{8})(?:_[0-9a-fA-F]+)?$", name)
    if not match:
        return f"OptiScaler {name}"
    try:
        day = datetime.strptime(match.group(1), "%Y%m%d")
        return f"OptiScaler {name[:match.start()]} ({day.strftime('%b')} {day.day}, {day.year})"
    except ValueError:
        return f"OptiScaler {name}"


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def _safe_build_name(name):
    """True only for a single safe directory/build name (no traversal, separators, drive letters, or control chars)."""
    return (isinstance(name, str) and bool(name) and len(name) <= 128 and name not in (".", "..")
            and "/" not in name and "\\" not in name and ":" not in name
            and not any(ord(c) < 32 or ord(c) == 127 for c in name))


def _safe_download_url(url, prefix):
    """True only when url starts with prefix, passes dk_net.check_url(HOSTS), and has no path-traversal segments."""
    if not isinstance(url, str) or not url.startswith(prefix):
        return False
    try:
        dk_net.check_url(url, HOSTS)
        parts = urllib.parse.urlsplit(url)
    except (dk_net.NetError, ValueError):
        return False
    if parts.query or parts.fragment:
        return False
    rel_path = url[len(prefix):]
    low_rel = rel_path.lower()
    if not rel_path or "\\" in rel_path or "%2e" in low_rel or "%2f" in low_rel or "%5c" in low_rel:
        return False
    if any(seg in ("", ".", "..") for seg in rel_path.split("/")):
        return False
    return True


def _write(path, text):
    dk_fs.write_atomic(path, text.encode("utf-8"), 0o644)


def _api(url, cancelled=None):
    try:
        return json.loads(dk_net.get(url, 4 << 20, hosts=API_HOSTS, headers=API_HEADERS, deadline=15,
                                     cancel=cancelled))
    except (ValueError, RecursionError) as e:
        raise RuntimeError(ds4_i18n.tr("GitHub 返回了无效的 JSON 数据。", "GitHub returned invalid JSON data.")) from e


def _digest(asset):
    """The SHA-256 GitHub publishes for a release file ("sha256:<hex>"), or None."""
    d = str(asset.get("digest") or "")
    return d[7:].lower() if d.lower().startswith("sha256:") and re.fullmatch(r"[0-9a-fA-F]{64}", d[7:]) else None


def _require_sha256(spec, component):
    """Enforce mandatory 64-hex SHA-256 digest on every downloaded binary asset."""
    sha = str((spec or {}).get("sha256") or "").lower()
    if not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise RuntimeError(ds4_i18n.tr(
            f"{component} 缺少有效的 SHA-256 校验值，已拒绝下载。",
            f"{component} is missing a trusted SHA-256 digest; download refused.",
        ))
    return sha


# ---- OptiScaler ----

def _opti_root(data):
    return os.path.join(data, "optiscaler")


def _migrate(data):
    """Before 2.2.17 the one pinned build sat in data/optiscaler-20261024: it becomes the current build."""
    old = os.path.join(data, OPTISCALER["folder"])
    if os.path.isfile(os.path.join(old, "OptiScaler.dll")) and not _read(os.path.join(_opti_root(data), "latest.txt")):
        target = os.path.join(_opti_root(data), OPTISCALER["name"])
        os.makedirs(_opti_root(data), exist_ok=True)
        if not os.path.isdir(target):
            os.replace(old, target)
        _write(os.path.join(_opti_root(data), "latest.txt"), OPTISCALER["name"])


def current(data):
    """The OptiScaler build ready to install ("OptiScaler_v10.0.0-pre1_20261107"), or "" before the first download."""
    try:
        _migrate(data)
    except OSError:
        pass
    build = _read(os.path.join(_opti_root(data), "latest.txt")) or OPTISCALER["name"]
    if not _safe_build_name(build):
        return ""
    dll = os.path.join(_opti_root(data), build, "OptiScaler.dll")
    if os.path.isfile(dll) and not os.path.islink(dll):
        return build
    return ""


def package_dir(data):
    return os.path.join(_opti_root(data), current(data) or OPTISCALER["name"])


def fsr4_paths(data):
    return [os.path.join(data, "fsr4", name) for name in FSR4_FILES]


def _fsr4_verified(path, spec):
    """True only when path is a regular non-symlink file matching exact size and pinned SHA-256."""
    if not path or os.path.islink(path):
        return False
    try:
        st = os.lstat(path)
        if not stat.S_ISREG(st.st_mode) or st.st_size != spec["size"]:
            return False
        return dk_fs.sha256_file(path) == spec["sha256"]
    except OSError:
        return False


def ready(data):
    """True when OptiScaler is unpacked and both AMD files are present with exact verified sizes and SHA-256."""
    if not current(data):
        return False
    for path, name in zip(fsr4_paths(data), FSR4_FILES):
        if not _fsr4_verified(path, FSR4_FILES[name]):
            return False
    return True


def newest_nightly(releases):
    """The newest usable OptiScaler build in a list of nightly releases (the widget's GetLatestAssetAsync): a .7z named
    OptiScaler*, not a debug build, fully uploaded, from a release that isn't a draft. {name, url, size, sha256}."""
    best = None
    for release in releases if isinstance(releases, list) else []:
        if not isinstance(release, dict) or release.get("draft"):
            continue
        for a in release.get("assets") or []:
            if not isinstance(a, dict):
                continue
            raw_name, raw_url, size = a.get("name"), a.get("browser_download_url"), a.get("size")
            name = raw_name if isinstance(raw_name, str) else ""
            url = raw_url if isinstance(raw_url, str) else ""
            low = name.lower()
            if (not (low.startswith("optiscaler") and low.endswith(".7z")) or "debug" in low
                    or not _safe_build_name(name) or not _safe_build_name(name[:-3])):
                continue
            if a.get("state", "uploaded") != "uploaded" or not _safe_download_url(url, OPTI_DOWNLOADS):
                continue
            if type(size) is not int or not 0 < size <= MAX_ARCHIVE:
                continue
            digest = _digest(a)
            if not digest:
                continue
            raw_created = a.get("created_at")
            created = raw_created if isinstance(raw_created, str) else ""
            if best is None or created > best["created"]:
                best = {"name": name[:-3], "url": url, "size": size, "sha256": digest, "created": created}
    return best


def has_lite_settings(package):
    """The unpacked build's OptiScaler.ini still has the settings that force FSR 4's Lite model."""
    ini = os.path.join(package, "OptiScaler.ini")
    if os.path.islink(ini):
        return False
    try:
        with open(ini, encoding="utf-8-sig", errors="replace") as f:
            text = f.read()
    except OSError:
        return False
    return all(re.search(rf"^\s*{k}\s*=", text, re.I | re.M) for k in LITE_KEYS)


def _validate_extracted_tree(root, max_bytes=MAX_OPTI_EXPANDED, max_members=MAX_OPTI_MEMBERS):
    """Verify an unpacked archive directory contains only regular files and subdirectories (no symlinks, hardlinks,
    special files, traversal names, or zip/7z-bomb expansion)."""
    root_real = os.path.realpath(root)
    members = 0
    total = 0
    stack = [root]
    while stack:
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                entries = list(it)
        except OSError as e:
            raise RuntimeError(ds4_i18n.tr(
                f"无法校验解压后的 OptiScaler 目录（{dk_fs.shown(e)}）。",
                f"Could not inspect unpacked OptiScaler folder ({dk_fs.shown(e)}).",
            )) from e
        for entry in entries:
            members += 1
            if members > max_members:
                raise RuntimeError(ds4_i18n.tr(
                    "OptiScaler 压缩包内文件数量超过安全上限。",
                    "OptiScaler archive exceeds the maximum allowed entry count.",
                ))
            if not _safe_build_name(entry.name):
                raise RuntimeError(ds4_i18n.tr(
                    "OptiScaler 压缩包包含非法文件名，已拒绝使用。",
                    "OptiScaler archive contains an unsafe filename.",
                ))
            full = entry.path
            try:
                st = os.lstat(full)
            except OSError as e:
                raise RuntimeError(ds4_i18n.tr(
                    f"无法检查解压文件（{dk_fs.shown(e)}）。",
                    f"Could not inspect extracted file ({dk_fs.shown(e)}).",
                )) from e
            if stat.S_ISLNK(st.st_mode):
                raise RuntimeError(ds4_i18n.tr(
                    "OptiScaler 压缩包包含符号链接，已拒绝使用。",
                    "OptiScaler archive contains a symbolic link and was rejected.",
                ))
            if stat.S_ISDIR(st.st_mode):
                stack.append(full)
            elif stat.S_ISREG(st.st_mode):
                if os.name == "posix" and st.st_nlink > 1:
                    raise RuntimeError(ds4_i18n.tr(
                        "OptiScaler 压缩包包含硬链接，已拒绝使用。",
                        "OptiScaler archive contains a hard link and was rejected.",
                    ))
                total += st.st_size
                if total > max_bytes:
                    raise RuntimeError(ds4_i18n.tr(
                        "OptiScaler 解压后体积超过安全上限。",
                        "OptiScaler archive expands beyond the safety limit.",
                    ))
            else:
                raise RuntimeError(ds4_i18n.tr(
                    "OptiScaler 压缩包包含特殊设备文件，已拒绝使用。",
                    "OptiScaler archive contains a special file and was rejected.",
                ))
            real = os.path.realpath(full)
            if real != root_real and not real.startswith(root_real + os.sep):
                raise RuntimeError(ds4_i18n.tr(
                    "OptiScaler 压缩包包含越界路径，已拒绝使用。",
                    "OptiScaler archive escapes its extraction directory.",
                ))


def _unpack_optiscaler(data, sevenzip, spec, progress=None, cancelled=None, base=0):
    """Downloads one OptiScaler build, checks it and makes it the current one. Older builds are removed: set-up games
    keep their own copies."""
    if not _safe_build_name((spec or {}).get("name")):
        raise RuntimeError(ds4_i18n.tr("OptiScaler 版本名称无效。", "Invalid OptiScaler build name."))
    sha256 = _require_sha256(spec, "OptiScaler")
    sevenzip = runnable(sevenzip, data)
    root = _opti_root(data)
    os.makedirs(root, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        archive = os.path.join(tmp, "optiscaler.7z")
        step = (lambda n: progress(base + n, base + spec["size"])) if progress else None
        dk_net.download(spec["url"], archive, spec["size"], sha256, hosts=HOSTS, redirects=REDIRECTS,
                        deadline=1800, cancel=cancelled, progress=step)
        if os.path.getsize(archive) != spec["size"]:
            raise RuntimeError(ds4_i18n.tr("OptiScaler 下载文件不完整。", "OptiScaler's download is incomplete."))
        out = os.path.join(tmp, "x")
        os.makedirs(out, exist_ok=True)
        try:
            r = dk_process.run([sevenzip, "x", "-y", "-bd", f"-o{out}", archive], 600,
                               capture_output=True, text=False)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise RuntimeError(ds4_i18n.tr(f"无法解压 OptiScaler（{e}）。", f"Couldn't unpack OptiScaler ({e}).")) from e
        if r.returncode != 0:
            err_tail = (r.stderr or b"").decode("utf-8", "replace")[-200:].strip()
            raise RuntimeError(ds4_i18n.tr(f"无法解压 OptiScaler：{err_tail}", f"Couldn't unpack OptiScaler: {err_tail}"))
        _validate_extracted_tree(out)
        dll_path = os.path.join(out, "OptiScaler.dll")
        if not os.path.isfile(dll_path) or os.path.islink(dll_path):
            raise RuntimeError(ds4_i18n.tr("无法解压 OptiScaler：缺少 OptiScaler.dll。",
                                           "Couldn't unpack OptiScaler: missing OptiScaler.dll."))
        try:
            with open(dll_path, "rb") as f:
                if f.read(2) != b"MZ":
                    raise RuntimeError(ds4_i18n.tr("解压的 OptiScaler.dll 不是有效的 Windows 动态库。",
                                                   "Extracted OptiScaler.dll is not a valid Windows DLL."))
        except OSError as e:
            raise RuntimeError(ds4_i18n.tr(f"无法校验 OptiScaler.dll（{dk_fs.shown(e)}）。",
                                           f"Could not verify OptiScaler.dll ({dk_fs.shown(e)}).")) from e
        if not has_lite_settings(out):
            lbl = label(spec["name"])
            raise RuntimeError(ds4_i18n.tr(
                f"{lbl} 缺少 FSR 4 Lite 模型配置项，已跳过使用。",
                f"{lbl} has no setting for FSR 4's Lite model, so it isn't used.",
            ))
        target = os.path.join(root, spec["name"])
        prev_bak = os.path.join(tmp, "prev")
        moved_prev = False
        if os.path.lexists(target):
            os.replace(target, prev_bak)
            moved_prev = True
        try:
            os.replace(out, target)
        except OSError:
            if moved_prev and not os.path.lexists(target) and os.path.lexists(prev_bak):
                try:
                    os.replace(prev_bak, target)
                except OSError:
                    pass
            raise
    _write(os.path.join(root, "latest.txt"), spec["name"])
    for name in os.listdir(root):  # older builds; another download's temporary folder (tmp...) is left to it
        if name != spec["name"] and not name.startswith("tmp") and os.path.isdir(os.path.join(root, name)):
            shutil.rmtree(os.path.join(root, name), ignore_errors=True)
    shutil.rmtree(os.path.join(data, OPTISCALER["folder"]), ignore_errors=True)
    return spec["name"]


# ---- REFramework ----

def _ref_root(data):
    return os.path.join(data, "reframework")


def reframework_path(data):
    return os.path.join(_ref_root(data), "dinput8.dll")


def reframework_build(data):
    """The REFramework nightly ready to install (its release tag), or ""."""
    tag = _read(os.path.join(_ref_root(data), "latest.txt"))
    return tag if tag and os.path.isfile(reframework_path(data)) else ""


def _safe_zip_member(info, max_bytes):
    """True only when a ZipInfo entry is an unencrypted, supported-compression, regular non-symlink file with safe path."""
    if info.is_dir() or (info.flag_bits & 0x1):
        return False
    if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        return False
    mode = (info.external_attr >> 16) & 0o170000
    if mode and mode != stat.S_IFREG:
        return False
    name = info.filename
    if (not name or "\\" in name or ":" in name or name.startswith("/")
            or any(ord(c) < 32 or ord(c) == 127 for c in name)):
        return False
    parts = name.split("/")
    if any(p in ("", ".", "..") for p in parts):
        return False
    return 0 <= info.file_size <= max_bytes


def _extract_zip_bounded(z, info, out, max_bytes, label_name):
    """Stream one verified ZIP member to out while strictly enforcing max_bytes against spoofed headers."""
    written = 0
    with z.open(info, "r") as src, open(out, "wb") as dst:
        while True:
            chunk = src.read(65536)
            if not chunk:
                break
            written += len(chunk)
            if written > max_bytes:
                raise RuntimeError(ds4_i18n.tr(
                    f"{label_name} 压缩包内文件解压大小超出安全上限。",
                    f"{label_name} archive member expands beyond the safety limit.",
                ))
            dst.write(chunk)
    return written


def _extract_reframework(archive, out):
    max_dll = 64 << 20
    try:
        with zipfile.ZipFile(archive) as z:
            found = sorted(
                (i for i in z.infolist()
                 if _safe_zip_member(i, max_dll) and i.filename.split("/")[-1].lower() == "dinput8.dll"),
                key=lambda i: i.filename.count("/"),
            )
            if not found:
                raise RuntimeError(ds4_i18n.tr("REFramework 压缩包中未找到可用的 dinput8.dll。",
                                               "REFramework's archive has no usable dinput8.dll."))
            _extract_zip_bounded(z, found[0], out, max_dll, "REFramework")
            with open(out, "rb") as f:
                if f.read(2) != b"MZ":
                    raise RuntimeError(ds4_i18n.tr("REFramework 压缩包中的 dinput8.dll 不是有效的 Windows 动态库。",
                                                   "REFramework's dinput8.dll is not a valid Windows DLL."))
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError) as e:
        raise RuntimeError(ds4_i18n.tr(f"无法解压 REFramework（{e}）。", f"Couldn't unpack REFramework ({e}).")) from e


def _finish_reframework(data, tag):
    _write(os.path.join(_ref_root(data), "latest.txt"), tag)
    for name in os.listdir(data):  # pinned builds from before 2.2.17
        if name.startswith("reframework-"):
            shutil.rmtree(os.path.join(data, name), ignore_errors=True)
    return tag


def _unpack_reframework(data, spec, cancelled=None):
    sha256 = _require_sha256(spec, "REFramework")
    folder = _ref_root(data)
    os.makedirs(folder, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        archive = os.path.join(tmp, "REFramework.zip")
        dk_net.download(spec["url"], archive, spec["size"], sha256, hosts=HOSTS,
                        redirects=REDIRECTS, deadline=600, cancel=cancelled)
        out = os.path.join(tmp, "dinput8.dll")
        _extract_reframework(archive, out)
        os.replace(out, reframework_path(data))
    return _finish_reframework(data, spec["tag"])


def bootstrap_reframework(data, archive):
    """Install the bundled nightly without network access, unless the local one is the same or newer."""
    have = reframework_build(data)
    match = re.match(r"nightly-(\d+)-", have)
    bundled = re.match(r"nightly-(\d+)-", REFRAMEWORK["tag"])
    if have and (not match or not bundled or int(match.group(1)) >= int(bundled.group(1))):
        return have
    try:
        size = os.path.getsize(archive)
        digest = hashlib.sha256()
        with open(archive, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                digest.update(chunk)
    except OSError as e:
        raise RuntimeError(ds4_i18n.tr("无法读取内置 REFramework 压缩包。",
                                       "The bundled REFramework archive could not be read.")) from e
    if size != REFRAMEWORK["size"] or digest.hexdigest() != REFRAMEWORK["sha256"]:
        raise RuntimeError(ds4_i18n.tr("内置 REFramework 压缩包完整性校验失败。",
                                       "The bundled REFramework archive failed its integrity check."))
    folder = _ref_root(data)
    os.makedirs(folder, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        out = os.path.join(tmp, "dinput8.dll")
        _extract_reframework(archive, out)
        os.replace(out, reframework_path(data))
    return _finish_reframework(data, REFRAMEWORK["tag"])


def fetch_reframework(data, cancelled=None, bundled_archive=None):
    """REFramework's dinput8.dll, provisioned on demand the first time a game needs it (bundled offline archive first
    when available, else the pinned fallback); its path. Never checks GitHub for newer builds."""
    if bundled_archive and os.path.isfile(bundled_archive):
        try:
            bootstrap_reframework(data, bundled_archive)
        except (OSError, RuntimeError):
            pass
    if reframework_build(data):
        return reframework_path(data)
    os.makedirs(data, exist_ok=True)
    _unpack_reframework(data, REFRAMEWORK, cancelled)
    return reframework_path(data)


# ---- OptiPatcher ----

def _op_root(data):
    return os.path.join(data, "optipatcher")


def optipatcher_path(data):
    return os.path.join(_op_root(data), "OptiPatcher.asi")


def optipatcher_build(data):
    """The OptiPatcher release ready to install (its tag), or ""."""
    tag = _read(os.path.join(_op_root(data), "latest.txt"))
    return tag if tag and os.path.isfile(optipatcher_path(data)) else ""


def newest_optipatcher(releases):
    """The newest OptiPatcher in a list of releases: the .asi of the latest published release that isn't a draft or a
    pre-release. Rolling releases keep the same tag name across rebuilds, so their build id tracks the asset's SHA-256
    (or updated timestamp) to detect subsequent rolling updates. {tag, url, size, sha256}, or None."""
    best = None
    for release in releases if isinstance(releases, list) else []:
        if not isinstance(release, dict) or release.get("draft") or release.get("prerelease"):
            continue
        raw_tag = release.get("tag_name")
        tag = raw_tag if isinstance(raw_tag, str) else ""
        if not _safe_build_name(tag):
            continue
        raw_rel_when = release.get("published_at")
        rel_when = raw_rel_when if isinstance(raw_rel_when, str) else ""
        for a in release.get("assets") or []:
            if not isinstance(a, dict):
                continue
            raw_name, raw_url, size = a.get("name"), a.get("browser_download_url"), a.get("size")
            name = raw_name if isinstance(raw_name, str) else ""
            url = raw_url if isinstance(raw_url, str) else ""
            if not name.lower().endswith(".asi") or not _safe_build_name(name) or not _safe_download_url(url, OP_DOWNLOADS):
                continue
            if a.get("state", "uploaded") != "uploaded" or type(size) is not int or not 0 < size <= MAX_ASI:
                continue
            raw_upd = a.get("updated_at")
            when = (raw_upd if isinstance(raw_upd, str) else "") or rel_when
            digest = _digest(a)
            if not digest:
                continue
            build_id = f"{tag}-{digest[:12]}" if tag.lower() == "rolling" else tag
            if build_id and (best is None or when > best["when"]):
                best = {"tag": build_id, "url": url, "size": size, "sha256": digest, "when": when}
            break
    return best


def _unpack_optipatcher(data, spec, cancelled=None):
    sha256 = _require_sha256(spec, "OptiPatcher")
    folder = _op_root(data)
    os.makedirs(folder, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        out = os.path.join(tmp, "OptiPatcher.asi")
        dk_net.download(spec["url"], out, spec["size"], sha256, hosts=HOSTS, redirects=REDIRECTS,
                        deadline=300, cancel=cancelled)
        with open(out, "rb") as f:
            if f.read(2) != b"MZ":
                raise RuntimeError(ds4_i18n.tr("下载的 OptiPatcher 不是有效的 Windows 插件文件。",
                                               "OptiPatcher's download isn't a Windows plugin."))
        os.replace(out, optipatcher_path(data))
    _write(os.path.join(folder, "latest.txt"), spec["tag"])
    return spec["tag"]


def fetch_optipatcher(data, cancelled=None):
    """OptiPatcher.asi, downloaded once the first time a game needs it (newest release, else pinned fallback); its
    path. Once cached locally, never checks for updates."""
    if optipatcher_build(data):
        return optipatcher_path(data)
    os.makedirs(data, exist_ok=True)
    try:
        spec = newest_optipatcher(_api(OP_API, cancelled))
        if not spec:
            raise RuntimeError(ds4_i18n.tr("未在 OptiPatcher 发布列表中找到可用版本。",
                                           "No OptiPatcher in OptiPatcher's releases."))
    except (dk_net.NetError, RuntimeError):
        if cancelled and cancelled():
            raise
        spec = OPTIPATCHER
    try:
        _unpack_optipatcher(data, spec, cancelled)
    except (dk_net.NetError, RuntimeError):
        if spec is OPTIPATCHER or (cancelled and cancelled()):
            raise
        _unpack_optipatcher(data, OPTIPATCHER, cancelled)
    return optipatcher_path(data)


# ---- UnityUpscalerBridge (on-demand GPL-3.0 ASI plugin for 64-bit Unity 2019.4+ games) ----

def _ub_root(data):
    return os.path.join(data, "unity_bridge")


def unity_bridge_path(data):
    return os.path.join(_ub_root(data), "UnityUpscalerBridge.asi")


def unity_bridge_ini_path(data):
    return os.path.join(_ub_root(data), "UnityUpscalerBridge.ini")


def unity_bridge_build(data):
    """The UnityUpscalerBridge release ready to install (its tag), or ""."""
    tag = _read(os.path.join(_ub_root(data), "latest.txt"))
    return tag if tag and os.path.isfile(unity_bridge_path(data)) else ""


def newest_unity_bridge(releases):
    """The newest UnityUpscalerBridge .zip release from cdozdil/UnityUpscalerBridge. {tag, url, size, sha256}."""
    best = None
    for release in releases if isinstance(releases, list) else []:
        if not isinstance(release, dict) or release.get("draft") or release.get("prerelease"):
            continue
        raw_tag = release.get("tag_name")
        tag = raw_tag if isinstance(raw_tag, str) else ""
        if not _safe_build_name(tag):
            continue
        raw_rel_when = release.get("published_at")
        rel_when = raw_rel_when if isinstance(raw_rel_when, str) else ""
        for a in release.get("assets") or []:
            if not isinstance(a, dict):
                continue
            raw_name, raw_url, size = a.get("name"), a.get("browser_download_url"), a.get("size")
            name = raw_name if isinstance(raw_name, str) else ""
            url = raw_url if isinstance(raw_url, str) else ""
            low = name.lower()
            if not (low.startswith("unityupscalerbridge") and low.endswith(".zip")) or not _safe_build_name(name):
                continue
            if not _safe_download_url(url, UB_DOWNLOADS) or a.get("state", "uploaded") != "uploaded":
                continue
            if type(size) is not int or not 0 < size <= MAX_ASI:
                continue
            digest = _digest(a)
            if not digest:
                continue
            raw_upd = a.get("updated_at")
            when = (raw_upd if isinstance(raw_upd, str) else "") or rel_when
            if tag and (best is None or when > best["when"]):
                best = {"tag": tag, "url": url, "size": size, "sha256": digest, "when": when}
            break
    return best


def _extract_unity_bridge(archive, asi_out, ini_out):
    max_ini = 2 << 20
    try:
        with zipfile.ZipFile(archive) as z:
            asi_hits = []
            ini_hits = []
            for info in z.infolist():
                if _safe_zip_member(info, MAX_ASI) and info.filename.split("/")[-1].lower() == "unityupscalerbridge.asi":
                    asi_hits.append(info)
                elif _safe_zip_member(info, max_ini) and info.filename.split("/")[-1].lower() == "unityupscalerbridge.ini":
                    ini_hits.append(info)
            asi_hits.sort(key=lambda i: i.filename.count("/"))
            ini_hits.sort(key=lambda i: i.filename.count("/"))
            if not asi_hits:
                raise RuntimeError(ds4_i18n.tr(
                    "UnityUpscalerBridge 压缩包中未找到可用的 .asi 文件。",
                    "UnityUpscalerBridge archive has no usable .asi plugin.",
                ))
            _extract_zip_bounded(z, asi_hits[0], asi_out, MAX_ASI, "UnityUpscalerBridge")
            with open(asi_out, "rb") as f:
                if f.read(2) != b"MZ":
                    raise RuntimeError(ds4_i18n.tr(
                        "下载的 UnityUpscalerBridge 不是有效的 Windows 插件文件。",
                        "Downloaded UnityUpscalerBridge is not a valid Windows plugin.",
                    ))
            if ini_hits:
                _extract_zip_bounded(z, ini_hits[0], ini_out, max_ini, "UnityUpscalerBridge")
                return True
            return False
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError) as e:
        raise RuntimeError(ds4_i18n.tr(
            f"无法解压 UnityUpscalerBridge（{e}）。",
            f"Couldn't unpack UnityUpscalerBridge ({e}).",
        )) from e


def _unpack_unity_bridge(data, spec, cancelled=None):
    sha256 = _require_sha256(spec, "UnityUpscalerBridge")
    folder = _ub_root(data)
    os.makedirs(folder, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        archive = os.path.join(tmp, "UnityUpscalerBridge.zip")
        dk_net.download(spec["url"], archive, spec["size"], sha256, hosts=HOSTS, redirects=REDIRECTS,
                        deadline=300, cancel=cancelled)
        asi_out = os.path.join(tmp, "UnityUpscalerBridge.asi")
        ini_out = os.path.join(tmp, "UnityUpscalerBridge.ini")
        has_ini = _extract_unity_bridge(archive, asi_out, ini_out)
        os.replace(asi_out, unity_bridge_path(data))
        if has_ini:
            os.replace(ini_out, unity_bridge_ini_path(data))
    _write(os.path.join(folder, "latest.txt"), spec["tag"])
    return spec["tag"]


def fetch_unity_bridge(data, cancelled=None):
    """Fetch UnityUpscalerBridge.asi (and default .ini when provided) on demand. Returns (asi_path, ini_path_or_none)."""
    if unity_bridge_build(data):
        ini = unity_bridge_ini_path(data)
        return unity_bridge_path(data), ini if os.path.isfile(ini) else None
    os.makedirs(data, exist_ok=True)
    try:
        spec = newest_unity_bridge(_api(UB_API, cancelled))
        if not spec:
            raise RuntimeError(ds4_i18n.tr(
                "未在 UnityUpscalerBridge 发布列表中找到可用版本。",
                "No release found for UnityUpscalerBridge.",
            ))
    except (dk_net.NetError, RuntimeError):
        if cancelled and cancelled():
            raise
        spec = UNITY_BRIDGE
    try:
        _unpack_unity_bridge(data, spec, cancelled)
    except (dk_net.NetError, RuntimeError):
        if spec is UNITY_BRIDGE or (cancelled and cancelled()):
            raise
        _unpack_unity_bridge(data, UNITY_BRIDGE, cancelled)
    ini = unity_bridge_ini_path(data)
    return unity_bridge_path(data), ini if os.path.isfile(ini) else None


def cleanup_unity_bridge_cache(data):
    """Remove any stale tmp* folders or leftover files in data/unity_bridge."""
    root = _ub_root(data)
    freed = 0
    removed = 0
    if os.path.isdir(root):
        for name in list(os.listdir(root)):
            if name in ("UnityUpscalerBridge.asi", "UnityUpscalerBridge.ini", "latest.txt"):
                continue
            b, ok = _remove_entry(os.path.join(root, name))
            if ok:
                freed += b
                removed += 1
    return freed, removed


def manual_update_unity_bridge(data, cancelled=None, only_if_cached=True):
    """Manually check GitHub for a newer UnityUpscalerBridge release. When only_if_cached=True and the user has
    never enabled Unity Bridge, skips without downloading extra files."""
    prev = unity_bridge_build(data)
    if only_if_cached and not prev:
        freed, cleaned = cleanup_unity_bridge_cache(data)
        return {"updated": False, "previous": "", "current": "", "skipped": True, "freed_bytes": freed, "cleaned": cleaned}
    spec = newest_unity_bridge(_api(UB_API, cancelled))
    if spec is None:
        raise RuntimeError(ds4_i18n.tr(
            "未找到可用的 UnityUpscalerBridge 发布版本。",
            "No UnityUpscalerBridge release found.",
        ))
    updated = False
    cur = prev
    if spec["tag"] != prev or not os.path.isfile(unity_bridge_path(data)):
        cur = _unpack_unity_bridge(data, spec, cancelled)
        updated = True
    freed, cleaned = cleanup_unity_bridge_cache(data)
    return {
        "updated": updated,
        "previous": prev,
        "current": cur,
        "skipped": False,
        "freed_bytes": freed,
        "cleaned": cleaned,
    }


# ---- first download ----

def runnable(sevenzip, data):
    """The bundled 7-Zip, executable: plugin ZIPs don't keep the execute bit and Decky's plugin folder may not be
    ours to change, so a copy in the plugin's data folder is made executable when the original isn't."""
    if os.access(sevenzip, os.X_OK):
        return sevenzip
    try:
        os.chmod(sevenzip, 0o755)
        if os.access(sevenzip, os.X_OK):
            return sevenzip
    except OSError:
        pass
    copy = os.path.join(data, "7zz")
    shutil.copyfile(sevenzip, copy)
    os.chmod(copy, 0o755)
    return copy


def _import_local_fsr4(name, spec, dst, local_dirs):
    """If an unmodified, exact-size and SHA-256-verified copy of AMD's DLL is already in a local directory (e.g.
    ~/Downloads), stream it in a single TOCTOU-free pass into a unique temp file, verify size & SHA-256 on the
    exact bytes copied, and atomically publish into the plugin cache without hitting the network."""
    want_size = spec["size"]
    want_sha = _require_sha256(spec, name)
    dst_dir = os.path.dirname(dst)
    if os.path.islink(dst_dir) or (os.path.lexists(dst_dir) and not os.path.isdir(dst_dir)):
        raise dk_fs.UnsafePath(f"refusing symlink or non-directory cache folder {dst_dir}")
    if os.path.islink(dst):
        raise dk_fs.UnsafePath(f"refusing to overwrite symlink {dst}")
    for folder in local_dirs or ():
        if not folder or os.path.islink(folder) or not os.path.isdir(folder):
            continue
        cand = os.path.join(folder, name)
        if os.path.islink(cand):
            continue
        rflags = (os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                  | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0))
        rfd = None
        wfd = None
        rf_obj = None
        wf_obj = None
        tmp = os.path.join(dst_dir, f".{name}.ds4-import-{os.getpid()}-{secrets.token_hex(6)}")
        try:
            rfd = os.open(cand, rflags)
            st = os.fstat(rfd)
            if not stat.S_ISREG(st.st_mode) or st.st_size != want_size:
                continue
            wflags = (os.O_WRONLY | os.O_CREAT | os.O_EXCL
                      | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0))
            wfd = os.open(tmp, wflags, 0o600)
            rf_obj = os.fdopen(rfd, "rb")
            rfd = None  # owned by rf_obj now
            wf_obj = os.fdopen(wfd, "wb")
            wfd = None  # owned by wf_obj now
            h = hashlib.sha256()
            copied = 0
            with rf_obj as rf, wf_obj as wf:
                rf_obj = None
                wf_obj = None
                while True:
                    chunk = rf.read(1 << 20)
                    if not chunk:
                        break
                    copied += len(chunk)
                    if copied > want_size:
                        break
                    h.update(chunk)
                    wf.write(chunk)
                if copied != want_size or h.hexdigest() != want_sha:
                    continue
                wf.flush()
                try:
                    os.fsync(wf.fileno())
                except OSError:
                    pass
            try:
                os.chmod(tmp, 0o644)
            except OSError:
                pass
            if os.path.islink(dst):
                raise dk_fs.UnsafePath(f"refusing to overwrite symlink {dst}")
            os.replace(tmp, dst)
            return True
        except dk_fs.UnsafePath:
            raise
        except OSError:
            continue
        finally:
            if rf_obj is not None:
                try:
                    rf_obj.close()
                except OSError:
                    pass
            if wf_obj is not None:
                try:
                    wf_obj.close()
                except OSError:
                    pass
            if rfd is not None:
                try:
                    os.close(rfd)
                except OSError:
                    pass
            if wfd is not None:
                try:
                    os.close(wfd)
                except OSError:
                    pass
            if os.path.lexists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
    return False


def _fetch_fsr4(name, spec, path, cancelled, progress):
    """One of AMD's files from each of MIRRORS in turn. Raises the last source's error when none works."""
    sha256 = _require_sha256(spec, name)
    sources = [(base + name, hosts, redirects) for base, hosts, redirects in MIRRORS]
    for i, (url, hosts, redirects) in enumerate(sources):
        try:
            dk_net.download(url, path, spec["size"], sha256, hosts=hosts, redirects=redirects,
                            deadline=1800, cancel=cancelled, progress=progress)
            return
        except dk_net.NetError:
            if i == len(sources) - 1 or (cancelled and cancelled()):
                raise


def fetch(data, sevenzip, progress=None, cancelled=None, local_dirs=None):
    """Downloads and checks everything not there yet: AMD's files (importing verified local copies from local_dirs
    first when available), then OptiScaler's newest nightly (the fallback build when GitHub's API can't be reached).
    progress(done, total) along the way. Raises dk_net.NetError, OSError or RuntimeError (unpacking)."""
    os.makedirs(os.path.join(data, "fsr4"), exist_ok=True)
    done = 0

    def step(base):
        return (lambda n: progress(base + n, TOTAL)) if progress else None

    for path, name in zip(fsr4_paths(data), FSR4_FILES):
        spec = FSR4_FILES[name]
        if not _fsr4_verified(path, spec):
            if not _import_local_fsr4(name, spec, path, local_dirs):
                _fetch_fsr4(name, spec, path, cancelled, step(done))
        done += spec["size"]
        if progress:
            progress(done, TOTAL)
    if not current(data):
        try:
            spec = newest_nightly(_api(OPTI_API, cancelled))
            if spec is None:
                raise RuntimeError(ds4_i18n.tr("近期 nightly 发布中未找到可用的 OptiScaler 版本。",
                                               "No OptiScaler build in the recent nightly releases."))
        except (dk_net.NetError, RuntimeError):
            if cancelled and cancelled():
                raise
            spec = OPTISCALER
        try:
            _unpack_optiscaler(data, sevenzip, spec, progress, cancelled, base=done)
        except (dk_net.NetError, RuntimeError):
            if spec is OPTISCALER or (cancelled and cancelled()):
                raise
            _unpack_optiscaler(data, sevenzip, OPTISCALER, progress, cancelled, base=done)
    if progress:
        progress(TOTAL, TOTAL)


# ---- manual component updates & automatic historical cache cleanup (zero background polling) ----

def _path_size(path):
    """Total size in bytes of a file or directory tree (never follows symlinks)."""
    try:
        if os.path.islink(path) or os.path.isfile(path):
            return os.lstat(path).st_size
    except OSError:
        return 0
    total = 0
    for dp, _dirs, files in os.walk(path):
        for fn in files:
            try:
                total += os.lstat(os.path.join(dp, fn)).st_size
            except OSError:
                pass
    return total


def _remove_entry(path):
    freed = _path_size(path)
    try:
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path)
        else:
            os.remove(path)
        return freed, True
    except OSError:
        return 0, False


def cleanup_opti_cache(data, keep_name=None):
    """Remove all historical OptiScaler build folders, stale tmp* leftovers, and legacy optiscaler-* folders
    under data/optiscaler while preserving keep_name (default: current build) and latest.txt.
    Returns (freed_bytes, removed_count)."""
    keep = keep_name if keep_name is not None else current(data)
    root = _opti_root(data)
    freed = 0
    removed = 0
    if os.path.isdir(root):
        for name in list(os.listdir(root)):
            if name in ("latest.txt", keep):
                continue
            b, ok = _remove_entry(os.path.join(root, name))
            if ok:
                freed += b
                removed += 1
    if os.path.isdir(data):
        for name in list(os.listdir(data)):
            if name.startswith("optiscaler-") and os.path.isdir(os.path.join(data, name)):
                b, ok = _remove_entry(os.path.join(data, name))
                if ok:
                    freed += b
                    removed += 1
    return freed, removed


def cleanup_optipatcher_cache(data):
    """Remove any stale tmp* directories or leftover files in data/optipatcher besides OptiPatcher.asi and latest.txt.
    Returns (freed_bytes, removed_count)."""
    root = _op_root(data)
    freed = 0
    removed = 0
    if os.path.isdir(root):
        for name in list(os.listdir(root)):
            if name in ("OptiPatcher.asi", "latest.txt"):
                continue
            b, ok = _remove_entry(os.path.join(root, name))
            if ok:
                freed += b
                removed += 1
    return freed, removed


def manual_update_optiscaler(data, sevenzip, cancelled=None):
    """Manually check GitHub for a newer OptiScaler nightly, unpack it if newer, and always clean historical cache.
    Returns {updated, previous, current, label, freed_bytes, cleaned}."""
    prev = current(data)
    spec = newest_nightly(_api(OPTI_API, cancelled))
    if spec is None:
        raise RuntimeError(ds4_i18n.tr("近期 nightly 发布中未找到可用的 OptiScaler 版本。",
                                       "No OptiScaler build in the recent nightly releases."))
    updated = False
    cur = prev
    if spec["name"] != prev:
        cur = _unpack_optiscaler(data, sevenzip, spec, cancelled=cancelled)
        updated = True
    freed, cleaned = cleanup_opti_cache(data, keep_name=cur)
    return {
        "updated": updated,
        "previous": prev,
        "current": cur,
        "label": label(cur or OPTISCALER["name"]),
        "freed_bytes": freed,
        "cleaned": cleaned,
    }


def manual_update_optipatcher(data, cancelled=None):
    """Manually check GitHub for a newer OptiPatcher release, update cache if newer, and clean stale files.
    Returns {updated, previous, current, freed_bytes, cleaned}."""
    prev = optipatcher_build(data)
    spec = newest_optipatcher(_api(OP_API, cancelled))
    if spec is None:
        raise RuntimeError(ds4_i18n.tr("未找到可用的 OptiPatcher 发布版本。", "No OptiPatcher release found."))
    updated = False
    cur = prev
    if spec["tag"] != prev or not os.path.isfile(optipatcher_path(data)):
        cur = _unpack_optipatcher(data, spec, cancelled=cancelled)
        updated = True
    freed, cleaned = cleanup_optipatcher_cache(data)
    return {
        "updated": updated,
        "previous": prev,
        "current": cur,
        "freed_bytes": freed,
        "cleaned": cleaned,
    }


def cleanup_compat_cache(data):
    """Remove stale temporary compat.json.* files in data. Returns (freed_bytes, removed_count)."""
    freed = 0
    removed = 0
    if os.path.isdir(data):
        for name in list(os.listdir(data)):
            if name.startswith("compat.json.") and name != "compat.json":
                b, ok = _remove_entry(os.path.join(data, name))
                if ok:
                    freed += b
                    removed += 1
    return freed, removed


def _fetch_compat_fallback(cancelled=None):
    """Fallback compat.json via api.github.com (same host as OptiScaler/OptiPatcher) when raw.githubusercontent.com
    is unreachable or blocked."""
    obj = _api(COMPAT_API_FALLBACK, cancelled)
    if not isinstance(obj, dict) or obj.get("encoding") != "base64" or not isinstance(obj.get("content"), str):
        raise RuntimeError(ds4_i18n.tr("GitHub Contents API 返回的 compat.json 格式无效。",
                                       "Invalid GitHub Contents API response for compat.json."))
    try:
        decoded = base64.b64decode(obj["content"]).decode("utf-8")
        data = json.loads(decoded)
    except (ValueError, TypeError, RecursionError) as e:
        raise RuntimeError(ds4_i18n.tr("备选兼容库 compat.json 解码失败。",
                                       "Fallback compat.json payload could not be decoded.")) from e
    if not ds4_compat.validate_compat_data(data) or ds4_compat.compat_schema(data) < ds4_compat.SCHEMA_VERSION:
        raise RuntimeError(ds4_i18n.tr("备选兼容库 compat.json 结构校验失败。",
                                       "Fallback compat.json failed schema validation."))
    return data


def manual_update_compat(data, bundled_compat_path, cancelled=None):
    """Manually fetch OptiScaler's Compatibility-List.md from GitHub Wiki (falling back to api.github.com mirror
    when raw.githubusercontent.com is blocked/unreachable), parse into schema v3 compat.json, and persist to
    data/compat.json only when the parsed game/rule list actually changed.
    Returns {updated, count, date, rules_count, added, path, source, freed_bytes, cleaned}."""
    os.makedirs(data, exist_ok=True)
    source = "wiki"
    try:
        raw = dk_net.get(
            ds4_compat.WIKI_RAW_URL,
            ds4_compat.MAX_WIKI_BYTES,
            hosts=ds4_compat.WIKI_HOSTS,
            redirects=False,
            headers={"User-Agent": API_HEADERS["User-Agent"]},
            deadline=20,
            cancel=cancelled,
        )
        md_text = raw.decode("utf-8", errors="replace")
        new_data = ds4_compat.parse_wiki_markdown(md_text)
    except (dk_net.NetError, ValueError, RuntimeError) as primary_err:
        if cancelled and cancelled():
            raise
        try:
            new_data = _fetch_compat_fallback(cancelled)
            source = "api_fallback"
        except (dk_net.NetError, ValueError, RuntimeError):
            raise primary_err
    new_hash = ds4_compat.canonical_compat_sha256(new_data)

    cur_path = ds4_compat.pick_best_compat_path(bundled_compat_path, data)
    cur_data = ds4_compat.load_compat_file(cur_path)
    cur_hash = ds4_compat.canonical_compat_sha256(cur_data) if cur_data else ""
    cur_schema = ds4_compat.compat_schema(cur_data)
    old_names = {g[0] for g in (cur_data or {}).get("games", []) if isinstance(g, list) and g and isinstance(g[0], str)}
    new_names = {g[0] for g in new_data["games"] if isinstance(g, list) and g and isinstance(g[0], str)}
    rules_count = sum(1 for g in new_data["games"] if isinstance(g, list) and len(g) >= 5 and isinstance(g[4], dict) and g[4])
    bridges_count = len(new_data.get("bridges", []) if isinstance(new_data.get("bridges"), list) else [])

    user_path = os.path.join(data, "compat.json")
    updated = False
    active_path = cur_path
    date_out = str((cur_data or {}).get("date") or new_data.get("date") or "")
    added = 0
    if new_hash != cur_hash or cur_schema < ds4_compat.SCHEMA_VERSION:
        payload = json.dumps(new_data, ensure_ascii=False, separators=(",", ":")) + "\n"
        _write(user_path, payload)
        updated = True
        active_path = user_path
        date_out = str(new_data.get("date") or date_out)
        added = len(new_names - old_names)
    freed, cleaned = cleanup_compat_cache(data)
    return {
        "updated": updated,
        "count": len(new_data["games"]),
        "bridges_count": bridges_count,
        "date": date_out,
        "rules_count": rules_count,
        "added": added,
        "path": active_path,
        "source": source,
        "freed_bytes": freed,
        "cleaned": cleaned,
    }
