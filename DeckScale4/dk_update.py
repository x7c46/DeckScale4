# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 Rayekkk
# Copyright (c) 2026 Steam Machine Life (DeckyKit dk_update)
# Copyright (c) 2026 x7c46 (variant-matched Full/Lite updates & bilingual messages)

"""Manual GitHub release check and verified ZIP download for DeckScale 4.

Guarantees:
- Triggered ONLY by explicit user action (never background-polled).
- Variant-locked: Full edition only checks/downloads `*-<version>-full.zip` (with native .so required);
  Lite edition only checks/downloads `*-<version>-lite.zip` (Proton-only, without native .so).
- Strict verification: stable X.Y.Z tag, exact repo URL, uploaded state, size cap, SHA-256 digest,
  safe ZIP structure (no traversal/symlinks/duplicates/encryption), required files, exact plugin.json
  name/version/variant/flags, and atomic save to ~/Downloads.
"""

import contextlib
import hashlib
import io
import os
import re
import stat
import threading
import time
import zipfile
import zlib

import dk_fs
import dk_net
import ds4_i18n

API_HOSTS = frozenset({"api.github.com"})
ASSET_HOSTS = frozenset({"github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com"})
REDIRECT_HOSTS = ASSET_HOSTS - {"github.com"}
MAX_METADATA = 1 << 20
METADATA_SECONDS = 20
DOWNLOAD_SECONDS = 240
CLICK_CACHE_SECONDS = 2
REQUIRED = ("main.py", "plugin.json", "package.json", "dist/index.js")
_VERSION = re.compile(r"(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})")
_DIGEST = re.compile(r"sha256:([0-9a-fA-F]{64})")
_XDG = re.compile(r'\s*XDG_DOWNLOAD_DIR="([^"\r\n]*)"\s*')


class UpdateError(Exception):
    """A refusal whose message is shown directly to the user."""


def _t(zh, en):
    return ds4_i18n.tr(zh, en)


def version_tuple(value):
    if not isinstance(value, str) or not _VERSION.fullmatch(value):
        raise UpdateError(_t("版本号必须是标准的 X.Y.Z 格式。", "The version must be a stable X.Y.Z number."))
    return tuple(int(part) for part in value.split("."))


_ZIP_VER_PART = re.compile(r"^(0|[1-9][0-9]{0,5})$")


def _parse_zip_version(value):
    """Parse a strict numeric dot-separated version from a release ZIP filename into an integer tuple, or None."""
    if not isinstance(value, str) or not value:
        return None
    parts = value.split(".")
    if not 2 <= len(parts) <= 4:
        return None
    if not all(_ZIP_VER_PART.fullmatch(p) for p in parts):
        return None
    return tuple(int(p) for p in parts)


def _version_lt(left, right):
    """Compare two integer version tuples semantically (padding shorter tuples with zeros)."""
    width = max(len(left), len(right))
    return left + (0,) * (width - len(left)) < right + (0,) * (width - len(right))


def _download_parts(text, home):
    for line in text.splitlines():
        match = _XDG.fullmatch(line)
        if not match:
            continue
        path = match.group(1)
        if path.startswith("$HOME/"):
            rel = path[6:]
        elif path.startswith(home.rstrip("/") + "/"):
            rel = path[len(home.rstrip("/")) + 1:]
        else:
            return None
        parts = rel.split("/")
        if any(c in rel for c in "$`\\\x00") or any(p in ("", ".", "..") for p in parts):
            return None
        return parts
    return None


def downloads_dir(home):
    try:
        text = dk_fs.read_bytes(os.path.join(home, ".config", "user-dirs.dirs"), 8192).decode("utf-8")
    except (OSError, ValueError):
        text = ""
    return os.path.join(home, *(_download_parts(text, home) or ["Downloads"]))


class Updates:
    def __init__(self, *, repo, folder, asset_prefix, variant, plugin_name, current, home, package_name=None,
                 required=REQUIRED, forbidden_paths=(), max_download=96 << 20, max_expanded=192 << 20,
                 max_members=1024, logger=None, flags=None):
        """repo: 'owner/name'; folder: top-level folder inside ZIP ('DeckScale4');
        asset_prefix: release ZIP prefix (e.g. 'DeckScale4'); variant: 'full' or 'lite'."""
        if variant not in ("full", "lite"):
            raise ValueError(f"variant must be 'full' or 'lite', got {variant!r}")
        self.repo = repo
        self.folder = folder
        self.asset_prefix = asset_prefix
        self.variant = variant
        self.plugin_name = plugin_name
        self.package_name = package_name
        self.current = current
        self.home = home
        self.required = tuple(required)
        self.forbidden_paths = tuple(p.lower() for p in forbidden_paths)
        self.flags = None if flags is None else list(flags)
        self.max_download = max_download
        self.max_expanded = max_expanded
        self.max_members = max_members
        self.logger = logger
        self.api_url = f"https://api.github.com/repos/{repo}/releases/latest"
        self.release_base = f"https://github.com/{repo}/releases"
        self._lock = threading.Lock()
        self._publishing = threading.Lock()
        self._closed = threading.Event()
        self._downloading = False
        self._cached = None
        self._cached_at = 0.0
        self._release = None
        self.reused = False

    def close(self):
        with self._publishing:
            self._closed.set()

    def _log(self, text, warning=False):
        if self.logger:
            (self.logger.warning if warning else self.logger.info)(f"plugin update: {text}")

    def _alive(self):
        if self._closed.is_set():
            raise UpdateError(_t("插件正在停止，已取消更新。", "The update was cancelled because the plugin is stopping."))

    def expected_asset_name(self, version):
        return f"{self.asset_prefix}-{version}-{self.variant}.zip"

    def _parse(self, data, current):
        if data.get("draft") or data.get("prerelease"):
            raise UpdateError(_t("最新 Release 不是正式稳定版。", "The latest release is not a published stable release."))
        tag = data.get("tag_name")
        if not isinstance(tag, str) or not tag:
            raise UpdateError(_t("GitHub 返回的 Release 缺少版本号标签。", "The latest release has no tag name."))
        version = tag[1:] if tag.startswith("v") else tag
        latest_t = version_tuple(version)
        cur_t = version_tuple(current)
        if data.get("html_url") != f"{self.release_base}/tag/{tag}":
            raise UpdateError(_t("Release 地址不属于当前仓库。", "The release URL does not belong to this repository."))

        available = latest_t > cur_t
        notes = (data.get("body") or "").strip()[:2400]
        view = {
            "ok": True,
            "current_version": current,
            "latest_version": version,
            "variant": self.variant,
            "update_available": available,
            "download_available": False,
            "release_notes": notes,
        }
        assets = data.get("assets")
        if not isinstance(assets, list):
            if available:
                view["message"] = _t("该 Release 暂无可下载的附件。", "The release has no readable assets.")
            return view, None

        name = self.expected_asset_name(version)
        matching = [a for a in assets if isinstance(a, dict) and a.get("name") == name]
        if len(matching) != 1:
            if available:
                vlabel = _t("完整版（Full）" if self.variant == "full" else "轻量版（Lite）",
                            "Full" if self.variant == "full" else "Lite")
                view["message"] = _t(
                    f"新版本 {version} 尚未上传对应的{vlabel}安装包（{name}）。",
                    f"Release {version} does not have a single {vlabel} asset ({name}) yet.",
                )
            return view, None

        asset = matching[0]
        url = f"{self.release_base}/download/{tag}/{name}"
        size, digest = asset.get("size"), asset.get("digest")
        m_dig = _DIGEST.fullmatch(digest) if isinstance(digest, str) else None
        if (asset.get("browser_download_url") != url or asset.get("state") != "uploaded"
                or type(size) is not int or not 0 < size <= self.max_download or not m_dig):
            if available:
                view["message"] = _t(
                    "该 Release 安装包缺少受信任的大小、下载地址或 SHA-256 校验值。",
                    "The release ZIP has no trusted size, address, or SHA-256 digest yet.",
                )
            return view, None

        view.update(asset_name=name, size=size, download_available=available)
        return view, {
            "version": version,
            "name": name,
            "url": url,
            "size": size,
            "sha256": m_dig.group(1).lower(),
        }

    def _fetch_release(self):
        try:
            raw = dk_net.get(
                self.api_url,
                MAX_METADATA,
                hosts=API_HOSTS,
                redirects=False,
                headers={
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2022-11-28",
                    "User-Agent": "DeckScale4-SteamOS",
                },
                deadline=METADATA_SECONDS,
                cancel=self._closed.is_set,
            )
        except dk_net.NetError as e:
            if e.status == 404:
                return None
            self._alive()
            if e.status in (403, 429):
                raise UpdateError(_t("GitHub API 请求受限，请稍后再试。",
                                     "GitHub's request limit was reached. Try again later.")) from e
            if e.status:
                raise UpdateError(_t(f"无法检查 GitHub Release（HTTP {e.status}），请稍后再试。",
                                     f"GitHub could not check releases (HTTP {e.status}). Try again later.")) from e
            raise UpdateError(_t("无法安全连接到 GitHub，请检查网络后重试。",
                                 "Could not connect securely to GitHub. Check your network and try again.")) from e
        try:
            return dk_fs.parse_json(raw, dk_fs.require_object)
        except ValueError as e:
            raise UpdateError(_t("GitHub 返回的 Release 数据无法解析。", "GitHub returned unreadable release data.")) from e

    def _check_locked(self, force=False):
        if (not force and self._cached is not None
                and time.monotonic() - self._cached_at < CLICK_CACHE_SECONDS
                and not self._closed.is_set()):
            return dict(self._cached)
        self._release = None
        try:
            self._alive()
            version_tuple(self.current)
            data = self._fetch_release()
            if data is None:
                view = {
                    "ok": True,
                    "current_version": self.current,
                    "variant": self.variant,
                    "update_available": False,
                    "download_available": False,
                    "no_release": True,
                    "message": _t("当前仓库尚未发布任何 Release。",
                                  "No release has been published yet."),
                }
            else:
                view, self._release = self._parse(data, self.current)
            self._log(f"variant={self.variant} latest={view.get('latest_version', 'none')} installed={self.current}")
        except UpdateError as e:
            self._log(str(e), warning=True)
            view = {
                "ok": False,
                "current_version": self.current,
                "variant": self.variant,
                "update_available": False,
                "download_available": False,
                "error": str(e),
            }
        view["checked_at"] = time.time()
        self._cached, self._cached_at = dict(view), time.monotonic()
        return view

    def check(self, force=False):
        with self._lock:
            return self._check_locked(force=force)

    # ---- ZIP verification ----

    def validate(self, data, version):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                self._validate(archive, version)
        except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError) as e:
            raise UpdateError(_t("下载的安装包不是有效的 ZIP 文件。", "The downloaded release is not a valid ZIP.")) from e

    def _validate(self, archive, version):
        infos = archive.infolist()
        if not infos or len(infos) > self.max_members:
            raise UpdateError(_t("安装包文件数量异常，已拒绝保存。", "The release ZIP has an unexpected number of entries."))
        prefix = self.folder + "/"
        seen_files = set()
        seen_dirs = set()
        explicit_dirs = set()
        total_expanded = 0
        found_required = {}

        for info in infos:
            name = info.filename
            if ("\\" in name or ":" in name or any(ord(c) < 32 for c in name)
                    or not name.startswith(prefix)):
                raise UpdateError(_t("安装包包含非法路径，已拒绝保存。", "The release ZIP contains an unsafe path."))
            rel = name[len(prefix):]
            if info.flag_bits & 0x1:
                raise UpdateError(_t("安装包被加密，已拒绝保存。", "The release ZIP is encrypted."))
            if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                raise UpdateError(_t("安装包使用了不支持的压缩方式。", "The release ZIP uses an unsupported compression method."))
            mode = (info.external_attr >> 16) & 0o170000
            if mode and mode not in (stat.S_IFREG, stat.S_IFDIR):
                raise UpdateError(_t("安装包包含符号链接或特殊文件，已拒绝保存。", "The release ZIP contains links or special files."))
            if info.is_dir():
                drel = rel.rstrip("/")
                if drel:
                    parts = drel.split("/")
                    if any(p in ("", ".", "..") for p in parts):
                        raise UpdateError(_t("安装包包含非法目录路径。", "The release ZIP contains an unsafe directory path."))
                    low = drel.lower()
                    if low in explicit_dirs:
                        raise UpdateError(_t("安装包存在重复目录条目。", "The release ZIP has duplicate directory entries."))
                    explicit_dirs.add(low)
                    for idx in range(1, len(parts) + 1):
                        parent = "/".join(parts[:idx]).lower()
                        if parent in seen_files:
                            raise UpdateError(_t("安装包存在文件与目录重名冲突。", "The release ZIP has a file/folder clash."))
                        seen_dirs.add(parent)
                continue
            parts = rel.split("/")
            if any(p in ("", ".", "..") for p in parts):
                raise UpdateError(_t("安装包包含非法文件路径。", "The release ZIP contains an unsafe file path."))
            low = rel.lower()
            if low in seen_files or low in seen_dirs:
                raise UpdateError(_t("安装包存在重复文件条目。", "The release ZIP has duplicate entries."))
            for forb in self.forbidden_paths:
                if low == forb:
                    raise UpdateError(_t("安装包版本类型不匹配（包含不应存在的文件）。",
                                         "The release ZIP does not match this edition."))
            seen_files.add(low)
            for idx in range(1, len(parts)):
                parent = "/".join(parts[:idx]).lower()
                if parent in seen_files:
                    raise UpdateError(_t("安装包存在文件与目录重名冲突。", "The release ZIP has a file/folder clash."))
                seen_dirs.add(parent)

            read_size = 0
            capture = rel in ("plugin.json", "package.json")
            buf = bytearray() if capture else None
            with archive.open(info, "r") as stream:
                while True:
                    chunk = stream.read(65536)
                    if not chunk:
                        break
                    read_size += len(chunk)
                    total_expanded += len(chunk)
                    if total_expanded > self.max_expanded:
                        raise UpdateError(_t("安装包解压体积超过安全上限。", "The release ZIP expands beyond the safety limit."))
                    if capture:
                        buf.extend(chunk)
            if read_size != info.file_size:
                raise UpdateError(_t("安装包文件校验大小不一致。", "A file in the release ZIP did not match its declared size."))
            if rel in self.required and read_size > 0:
                found_required[rel] = bytes(buf) if capture else True

        for req in self.required:
            if req not in found_required:
                raise UpdateError(_t(f"安装包缺少必需文件：{req}。", f"The release ZIP is missing required file: {req}."))

        try:
            pmeta = dk_fs.parse_json(found_required["plugin.json"], dk_fs.require_object)
            pkg = dk_fs.parse_json(found_required["package.json"], dk_fs.require_object)
        except ValueError as e:
            raise UpdateError(_t("安装包内的清单文件损坏。", "A manifest inside the release ZIP is unreadable.")) from e

        if pmeta.get("name") != self.plugin_name:
            raise UpdateError(_t("安装包中的插件名称不匹配。", "The release ZIP is for a different plugin name."))
        if pmeta.get("main") != "main.py" or pmeta.get("bin") != "dist/index.js":
            raise UpdateError(_t("安装包入口配置异常。", "The release ZIP has unexpected entry points."))
        if pmeta.get("version") != version or pkg.get("version") != version:
            raise UpdateError(_t("安装包内部版本号与 Release 不一致。", "The version inside the release ZIP does not match the release."))
        if self.package_name and pkg.get("name") != self.package_name:
            raise UpdateError(_t("安装包 package.json 名称不匹配。", "The package.json name inside the release ZIP does not match."))
        if self.flags is not None and pmeta.get("flags") != self.flags:
            raise UpdateError(_t("安装包权限标志发生变化，已拒绝自动保存。", "The release ZIP requests different plugin flags."))
        zip_variant = pmeta.get("variant")
        if zip_variant != self.variant:
            raise UpdateError(_t("安装包版本类型（Full / Lite）缺失或与当前插件不一致。",
                                 "The release ZIP edition (Full / Lite) is missing or does not match this install."))

    @contextlib.contextmanager
    def _commit(self):
        with self._publishing:
            self._alive()
            yield

    def _saved(self, data_of, release):
        try:
            data = data_of()
        except (OSError, ValueError):
            return False
        if data is None or len(data) != release["size"] or hashlib.sha256(data).hexdigest() != release["sha256"]:
            return False
        self.validate(data, release["version"])
        return True

    def _cleanup_old_zips(self, keep_name, current_version=None):
        """Remove older downloaded ZIP packages of this plugin matching ONLY the current edition (full or lite)
        and STRICTLY lower semantic version than current_version (never deleting equal, higher, opposite-edition,
        unparseable, symlink, or unrelated files)."""
        prefixes = "|".join(re.escape(p) for p in dict.fromkeys((self.asset_prefix, "FSR4Lite-On-SteamOS")))
        pat = re.compile(rf"^(?:{prefixes})-([0-9]+(?:\.[0-9]+)+)-{re.escape(self.variant)}\.zip$", re.I)
        if current_version is None:
            km = pat.fullmatch(keep_name or "")
            current_version = km.group(1) if km else ""
        target_ver = _parse_zip_version(current_version)
        if target_ver is None:
            return []
        folder = downloads_dir(self.home)
        removed = []
        try:
            names = os.listdir(folder)
        except OSError:
            return removed
        for name in names:
            if name == keep_name:
                continue
            m = pat.fullmatch(name)
            if not m:
                continue
            cand_ver = _parse_zip_version(m.group(1))
            if cand_ver is None or not _version_lt(cand_ver, target_ver):
                continue
            p = os.path.join(folder, name)
            try:
                if os.path.isfile(p) and not os.path.islink(p):
                    os.remove(p)
                    removed.append(name)
            except OSError:
                pass
        return removed

    def _save(self, release, fetch):
        name = release["name"]
        folder = downloads_dir(self.home)
        path = os.path.join(folder, name)
        if (os.path.islink(folder) or (os.path.exists(folder) and not os.path.isdir(folder))
                or os.path.islink(path) or os.path.isdir(path)):
            raise UpdateError(_t(
                "Downloads 目标路径不安全（符号链接或同名目录），已拒绝保存安装包。",
                "Refused to save the release ZIP because the destination in Downloads is a symlink or directory.",
            ))

        def existing():
            try:
                return dk_fs.read_bytes(path, release["size"] + 1, no_links=False)
            except FileNotFoundError:
                return None

        if self._saved(existing, release):
            self.reused = True
        else:
            dk_fs.write_atomic(path, fetch(), 0o644, folder_mode=0o700, commit=self._commit)
        return path

    def download(self, expected_version):
        with self._lock:
            if self._downloading:
                return {"ok": False, "error": _t("已有更新正在下载中。", "A plugin update download is already running.")}
            self._downloading = True
        self.reused = False
        try:
            version_tuple(expected_version)
            with self._lock:
                view = self._check_locked(force=True)
                release = dict(self._release) if self._release else None
            if not view["ok"]:
                raise UpdateError(view["error"])
            if view.get("latest_version") != expected_version:
                raise UpdateError(_t("最新版本已变化，请重新检查更新。", "The latest release changed. Check for updates again."))
            if not view["download_available"] or not release:
                raise UpdateError(view.get("message") or _t("暂无可下载的匹配安装包。", "No verified update ZIP is available."))

            def fetch():
                try:
                    data = dk_net.get(
                        release["url"],
                        release["size"],
                        release["sha256"],
                        hosts=ASSET_HOSTS,
                        redirects=REDIRECT_HOSTS,
                        headers={"User-Agent": "DeckScale4"},
                        deadline=DOWNLOAD_SECONDS,
                        cancel=self._closed.is_set,
                    )
                except dk_net.NetError as e:
                    self._alive()
                    raise UpdateError(_t(f"无法下载安装包（{e}）。", f"Could not download the release ZIP ({e}).")) from e
                self.validate(data, release["version"])
                return data

            try:
                path = self._save(release, fetch)
            except OSError as e:
                raise UpdateError(_t(
                    f"无法保存到 Downloads 目录（{e.strerror or type(e).__name__}）。",
                    f"Could not save the release ZIP to Downloads ({e.strerror or type(e).__name__}).",
                )) from e
            cleaned_old = self._cleanup_old_zips(release["name"], release["version"])
            if cleaned_old:
                self._log(f"cleaned old release ZIP(s) in Downloads: {', '.join(cleaned_old)}")
            self._log(f"{release['version']} ({self.variant}) saved to Downloads ({release['size']} bytes)")
            return {
                "ok": True,
                "path": path,
                "version": release["version"],
                "asset_name": release["name"],
                "variant": self.variant,
                "reused": self.reused,
                "sha256": release["sha256"],
                "cleaned_old": cleaned_old,
            }
        except UpdateError as e:
            self._log(str(e), warning=True)
            return {"ok": False, "error": str(e)}
        finally:
            with self._lock:
                self._downloading = False
