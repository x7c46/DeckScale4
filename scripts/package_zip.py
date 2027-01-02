import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import sys
import urllib.request
import zipfile

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
BUILD_DIR = os.path.abspath(os.path.join(SCRIPTS_DIR, "..", "DeckScale4"))
OUT_DIR = os.path.abspath(os.path.join(SCRIPTS_DIR, "..", ".."))
ASSET_PREFIX = "DeckScale4"
ZIP_FOLDER = "DeckScale4"

sys.path.insert(0, BUILD_DIR)
import ds4_assets  # noqa: E402

NATIVE_ONLY_FILES = {
    "assets/amd_fidelityfx_upscaler_vk.so",
    "assets/fsr4up-vk-LICENSE.txt",
    "assets/fsr4up-vk-THIRD_PARTY_NOTICES.md",
}

EXCLUDE_DIRS = {"__pycache__", "node_modules", ".git"}
EXCLUDE_TOP_DIRS = {"src"}
EXCLUDE_FILES = {"rollup.config.mjs", "tsconfig.json", "package-lock.json"}


def ensure_reframework():
    """Ensure assets/REFramework.zip exists and matches pinned size + SHA-256 (downloads automatically in clean CI)."""
    target = os.path.join(BUILD_DIR, "assets", "REFramework.zip")
    spec = ds4_assets.REFRAMEWORK
    if os.path.isfile(target) and os.path.getsize(target) == spec["size"]:
        with open(target, "rb") as f:
            h = hashlib.sha256(f.read()).hexdigest()
        if h == spec["sha256"]:
            return
    os.makedirs(os.path.dirname(target), exist_ok=True)
    print(f"Downloading REFramework {spec['tag']}...")
    req = urllib.request.Request(spec["url"], headers={"User-Agent": "DeckScale4"})
    with urllib.request.urlopen(req, timeout=180) as resp:
        data = resp.read()
    if len(data) != spec["size"] or hashlib.sha256(data).hexdigest() != spec["sha256"]:
        raise RuntimeError("Downloaded REFramework.zip failed size/SHA-256 verification")
    with open(target, "wb") as f:
        f.write(data)


def normalize_tree():
    for dp, dirs, files in os.walk(BUILD_DIR):
        for skip in list(dirs):
            if skip == "__pycache__":
                shutil.rmtree(os.path.join(dp, skip))
                dirs.remove(skip)
            elif skip in ("node_modules", ".git"):
                dirs.remove(skip)
        for fn in files:
            if fn.endswith((".py", ".json", ".js", ".ts", ".tsx", ".mjs", ".md", ".txt")) or fn in ("LICENSE", "NOTICE"):
                p = os.path.join(dp, fn)
                with open(p, "rb") as f:
                    raw = f.read()
                if b"\r\n" in raw:
                    with open(p, "wb") as f:
                        f.write(raw.replace(b"\r\n", b"\n"))


def package_variant(variant, out_dir):
    with open(os.path.join(BUILD_DIR, "plugin.json"), encoding="utf-8") as f:
        plugin_meta = json.load(f)
    with open(os.path.join(BUILD_DIR, "package.json"), encoding="utf-8") as f:
        pkg = json.load(f)
    assert plugin_meta["version"] == pkg["version"], (
        f"Version mismatch: plugin.json={plugin_meta['version']} vs package.json={pkg['version']}"
    )
    version = plugin_meta["version"]

    so_path = os.path.join(BUILD_DIR, "assets", "amd_fidelityfx_upscaler_vk.so")
    if variant == "full" and not os.path.isfile(so_path):
        raise RuntimeError(f"Full variant requires {so_path}; build fsr4up-vk first or pass --variant lite.")

    forbidden = [re.compile(pat, re.I) for pat in pkg["decky"]["forbidden"]]
    out_zip = os.path.join(out_dir, f"{ASSET_PREFIX}-{version}-{variant}.zip")
    if os.path.exists(out_zip):
        os.remove(out_zip)

    now_dt = datetime.datetime.now()
    dt_tuple = (now_dt.year, now_dt.month, now_dt.day, now_dt.hour, now_dt.minute, now_dt.second)
    count = 0

    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for dp, dirs, files in os.walk(BUILD_DIR):
            is_top = os.path.normpath(dp) == os.path.normpath(BUILD_DIR)
            dirs[:] = sorted(d for d in dirs if d not in EXCLUDE_DIRS and not (is_top and d in EXCLUDE_TOP_DIRS))
            for fn in sorted(files):
                if fn in EXCLUDE_FILES:
                    continue
                full = os.path.join(dp, fn)
                rel = os.path.relpath(full, BUILD_DIR).replace("\\", "/")
                if variant == "lite" and rel in NATIVE_ONLY_FILES:
                    continue
                for pat in forbidden:
                    if pat.search(rel):
                        raise RuntimeError(f"Forbidden file matched ({pat.pattern}): {rel}")
                arcname = f"{ZIP_FOLDER}/{rel}"
                zi = zipfile.ZipInfo(arcname)
                zi.create_system = 3  # Unix
                mode = 0o100755 if rel in ("bin/7zz", "assets/amd_fidelityfx_upscaler_vk.so") else 0o100644
                zi.external_attr = mode << 16
                zi.compress_type = zipfile.ZIP_DEFLATED
                zi.date_time = dt_tuple
                if rel == "plugin.json":
                    meta_copy = dict(plugin_meta)
                    meta_copy["variant"] = variant
                    payload = (json.dumps(meta_copy, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
                else:
                    with open(full, "rb") as f:
                        payload = f.read()
                zf.writestr(zi, payload)
                count += 1

    with open(out_zip, "rb") as f:
        sha = hashlib.sha256(f.read()).hexdigest()
    print(f"\n=== Packaged [{variant.upper()}] {out_zip} ===")
    print(f"Files: {count}, Size: {os.path.getsize(out_zip):,} bytes, SHA-256: {sha}")
    with zipfile.ZipFile(out_zip) as zf:
        bad = zf.testzip()
        assert bad is None, f"Corrupt zip entry: {bad}"
        for info in zf.infolist():
            perm = oct((info.external_attr >> 16) & 0o777)
            print(f"  {perm}  {info.file_size:10,d}  {info.filename}")
    return out_zip


def main():
    parser = argparse.ArgumentParser(description="Package DeckScale 4 Decky ZIP(s)")
    parser.add_argument("--variant", choices=("full", "lite", "both"), default="both")
    parser.add_argument("--out-dir", default=OUT_DIR)
    args = parser.parse_args()

    ensure_reframework()
    normalize_tree()
    os.makedirs(args.out_dir, exist_ok=True)
    variants = ("full", "lite") if args.variant == "both" else (args.variant,)
    for v in variants:
        package_variant(v, args.out_dir)


if __name__ == "__main__":
    main()
