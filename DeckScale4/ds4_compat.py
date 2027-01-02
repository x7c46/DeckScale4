# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 x7c46
"""Shared OptiScaler Compatibility List parser, structured SteamOS/FSR 4 rule extractor, and runtime loader.

Used both offline (scripts/sync_compat.py) and on-demand inside the plugin (manual compat DB update in "Settings").
Parses https://github.com/optiscaler/OptiScaler/wiki/Compatibility-List (main table) into a compact compat.json
while filtering out Windows-only / Xbox Game Pass / Frame Generation noise."""

import datetime
import hashlib
import json
import os
import re

import ds4_i18n

SCHEMA_VERSION = 3
WIKI_SOURCE_URL = "https://github.com/optiscaler/OptiScaler/wiki/Compatibility-List"
WIKI_RAW_URL = "https://raw.githubusercontent.com/wiki/optiscaler/OptiScaler/Compatibility-List.md"
WIKI_HOSTS = frozenset({"raw.githubusercontent.com"})
MIN_GAMES = 400
MAX_WIKI_BYTES = 4 << 20
MAX_COMPAT_BYTES = 8 << 20
MAX_NOTE_CHARS = 4096
PROXY_VALID = ("dxgi.dll", "winmm.dll", "version.dll", "dbghelp.dll", "d3d12.dll", "wininet.dll", "winhttp.dll")

_XBOX_RE = re.compile(r"\b(?:xbox|gamepass|game\s+pass|ms\s+store|microsoft\s+store|windows\s+store)\b", re.I)
_LINUX_KW_RE = re.compile(r"(?:for\s+linux|on\s+linux|works\s+on\s+linux|linux\s*:|steamos)", re.I)
_GENERAL_PROXY_VERB_RE = re.compile(
    r"\b(?:must\s+be\s+renamed\s+to|requires?\s+(?:opti(?:scaler)?\s+)?as|use\s+opti(?:scaler)?\s+as|"
    r"install(?:\s+opti(?:scaler)?)?\s+as|recommended\s+to\s+use\s+opti(?:scaler)?\s+as|"
    r"might\s+require\s+using\s+opti(?:scaler)?\s+as)\b",
    re.I,
)
_PROXY_DLL_RE = re.compile(r"\b(dxgi|winmm|version|dbghelp|d3d12|wininet|winhttp)\.dll\b", re.I)
_MD_LINK_RE = re.compile(r"\[([^\[\]]+)\]\([^()\n]*\)")
_DX12_BAD_RE = re.compile(
    r"dx12\s+can(?:'t|not)\s+be\s+forced|dx12\s+can\s+be\s+forced\s+but\s+is\s+unstable|random(?:ly)?\s+crash",
    re.I,
)
_FORCING_DX12_RE = re.compile(r"\bforcing\s+dx12\b", re.I)
_FOR_LINUX_RE = re.compile(r"\bfor\s+linux\b", re.I)
_PROTON_11_RE = re.compile(r"\bproton\s+11\b", re.I)
_ONLINE_GAME_RE = re.compile(r"\bonline\s+game\b", re.I)
_OWN_RISK_RE = re.compile(r"\b(?:own\s+risk|own\s+discretion)\b", re.I)
_INGAME_AA_RE = re.compile(r"\b(?:aa|taa|txaa|antialiasing)\b", re.I)


def strip_md_link(cell):
    """Extract link label from '[Title](Page-(2023))', handling balanced brackets and nested parentheses."""
    s = (cell or "").strip()
    if s.startswith("[") and s.endswith(")"):
        depth = 0
        for i, ch in enumerate(s):
            if ch == "[":
                depth += 1
            elif ch == "]":
                depth -= 1
                if depth == 0 and i + 1 < len(s) and s[i + 1] == "(":
                    return s[1:i].strip()
    return s


def parse_inputs(cell):
    cleaned = re.sub(r"[*_`]", "", cell or "").strip()
    if not cleaned:
        return []
    out = []
    for part in cleaned.split(","):
        p = part.strip()
        if p and p not in out:
            out.append(p)
    return out


def extract_meta(notes):
    """Extract high-confidence, SteamOS-relevant structured rules and FSR 4 tips from the Wiki Notes column.
    Deliberately excludes Xbox/Game Pass-only rules, Windows 10 Agility SDK, and Frame Generation (OptiFG/HUDFix).
    Strictly linear-time O(N) against adversarial / oversized Wiki cell text (no catastrophic regex backtracking)."""
    meta = {}
    if not notes:
        return meta
    raw_notes = notes[:MAX_NOTE_CHARS]
    n = re.sub(r"<br\s*/?>", ". ", raw_notes, flags=re.I)
    n = _MD_LINK_RE.sub(r"\1", n)
    n = re.sub(r"[*_`]", "", n)
    nl = n.lower()

    # 1. Recommended proxy DLL (Linux-specific first, else unconditional non-Xbox rule)
    linux_dll = ""
    if ".dll" in nl:
        for clause in re.split(r"\.(?!dll\b)|[;\n]+", nl):
            if ".dll" not in clause:
                continue
            lm = _LINUX_KW_RE.search(clause)
            if lm:
                pm = _PROXY_DLL_RE.search(clause, lm.end())
                if pm:
                    linux_dll = pm.group(1).lower() + ".dll"
                    break
    if linux_dll:
        meta["proxy"] = linux_dll
        meta["proxy_linux"] = True
    elif ".dll" in nl:
        for sent in re.split(r"\.\s+|[!;\n]+", n):
            sl = sent.lower()
            if ".dll" not in sl or _XBOX_RE.search(sl) or " or " in sl:
                continue
            if _GENERAL_PROXY_VERB_RE.search(sl):
                m = _PROXY_DLL_RE.search(sl)
                if m:
                    dll = m.group(1).lower() + ".dll"
                    if dll != "dxgi.dll":
                        meta["proxy"] = dll
                        break

    # 2. High-confidence OptiScaler.ini stability / performance fixes (verified against official OptiScaler.ini)
    ini = []
    if re.search(r"\b(?:set\s+dxgi\s*=\s*false|recommended\s+to\s+disable\s+spoofing)\b", nl) and "dxgi=true" not in nl:
        ini.append(["Spoofing", "Dxgi", "false"])
    if re.search(r"\bfsr4\s+requires\s+autoexposure\s+on\b", nl):
        ini.append(["InitFlags", "AutoExposure", "true"])
    if re.search(r"\bfsr2pattern\s*=\s*true\b", nl):
        ini.append(["Inputs", "Fsr2Pattern", "true"])
    if re.search(r"\benablefsr3inputs\s*=\s*false\b", nl):
        ini.append(["Inputs", "EnableFsr3Inputs", "false"])
    if re.search(r"\busentdllhooks\s*=\s*false\b", nl):
        ini.append(["Hooks", "UseNtdllHooks", "false"])
    if re.search(r"\bcolorresourcebarrier\s*=\s*4\b", nl):
        ini.append(["Hotfix", "ColorResourceBarrier", "4"])
    if ini:
        meta["ini"] = ini

    # 3. REFramework requirement (Capcom RE Engine games)
    if re.search(r"\brequires\s+reframework\b", nl):
        meta["reframework"] = True

    # 4. DX12 recommendation (critical on SteamOS RADV where DX11->DX12 interop drops performance / shimmers)
    def _forcing_dx12_crashes(text):
        if "crash" not in text or "dx12" not in text:
            return False
        for sent in text.split("."):
            if "crash" in sent:
                fm = _FORCING_DX12_RE.search(sent)
                if fm and "crash" in sent[fm.end():]:
                    return True
        return False

    if "linux requires dx12" in nl:
        meta["dx12"] = "linux_required"
    elif not (_DX12_BAD_RE.search(nl) or _forcing_dx12_crashes(nl)):
        if re.search(r"-force-d3d12|\bforce-d3d12\b", nl):
            meta["dx12"] = "-force-d3d12"
        elif re.search(r"(?:^|[\s(])-dx12\b", nl):
            meta["dx12"] = "-dx12"
        else:
            m_dx12 = re.search(r"\b(?:use|run(?:\s+in)?|launch\s+with)\s+dx12\b", nl)
            if m_dx12:
                idx = m_dx12.start()
                if "dx11" not in nl[max(0, idx - 25):idx]:
                    meta["dx12"] = "settings"

    # 5. FSR 4 Non-Linear Color Space hint (flickering / black screen / ghosting fix)
    if re.search(r"non-?linear", nl) and ("fsr4" in nl or "fsr 4" in nl or "flicker" in nl or "flash" in nl):
        if "pq" in nl and "srgb" not in nl:
            meta["fsr4_nl"] = "pq"
        elif "srgb" in nl:
            meta["fsr4_nl"] = "srgb"
        else:
            meta["fsr4_nl"] = "auto"

    # 6. Unreal Engine DX11 dilated motion vector shimmer note
    if "fsr4-shimmering-on-ue-dx11" in raw_notes.lower() or "ue dx11 note" in nl:
        meta["ue_dx11"] = True

    # 7. Offline / anti-cheat / online-risk guidance
    if re.search(r"\boffline\s+mode\b", nl):
        meta["online"] = "offline"
    elif re.search(r"\b(?:disable\s+eac|eac\s+is\s+disabled|disabling\s+battleye|eac\s+bypass)\b", nl):
        meta["online"] = "disable_ac"
    elif "own " in nl:
        om = _ONLINE_GAME_RE.search(nl)
        if om and _OWN_RISK_RE.search(nl, om.end()):
            meta["online"] = "risk"

    # 8. Linux-specific Proton requirement note
    if "proton" in nl and "11" in nl:
        for sent in nl.split("."):
            fm = _FOR_LINUX_RE.search(sent)
            if fm and _PROTON_11_RE.search(sent, fm.end()):
                meta["linux_proton"] = "Proton 11+"
                break

    return meta


def _split_table_row(line):
    raw = line.strip()
    if raw.startswith("|"):
        raw = raw[1:]
    if raw.endswith("|"):
        raw = raw[:-1]
    return [p.strip() for p in raw.split("|")]


def _clean_notes(notes):
    n = re.sub(r"<br\s*/?>", ". ", (notes or "")[:MAX_NOTE_CHARS], flags=re.I)
    n = _MD_LINK_RE.sub(r"\1", n)
    return re.sub(r"[*_`]", "", n).strip()


def _extract_mod_name(notes):
    n = _clean_notes(notes)
    nl = n.lower()
    for pattern, label in (
        (r"erss-?fg", "ERSS-FG"),
        (r"sekirotsr", "SekiroTSR"),
        (r"warhammer3dlss", "Warhammer3DLSS"),
        (r"p3r\s+enhanced", "P3R Enhanced"),
        (r"pd-?upscaler|pdupscaler", "REFramework pd-upscaler + PDUpscaler"),
        (r"prey\s+luma\s+remastered", "Prey Luma Remastered"),
        (r"ff7\s+remake\s+luma", "FF7 Remake Luma"),
        (r"luma(?:\s+framework)?\s+mod", "Luma Framework"),
        (r"\bdlss\s+mod\b", "DLSS Mod"),
    ):
        if re.search(pattern, nl):
            return label
    return "3rd-party Upscaler Mod"


def _parse_bridge_tables(md_text):
    """Parse the 3 bridge/mod tables below '## Upscaler mods support' into compact [name, kind, info] rows:
    - kind='mod':   Upscaler mods support (ERSS-FG, SekiroTSR, Luma game mods, etc.)
    - kind='luma_ue': Luma Unreal Engine generic DX11 mod
    - kind='unity': Unity Upscaler Bridge (cdozdil/UnityUpscalerBridge)"""
    bridges = []
    seen = {}
    section = ""
    for line in md_text.splitlines():
        s = line.strip()
        if s.startswith("## "):
            hdr = s[3:].strip().lower()
            if hdr.startswith("upscaler mods support"):
                section = "mod"
            elif hdr.startswith("luma unreal engine"):
                section = "luma_ue"
            elif hdr.startswith("unity upscaler bridge"):
                section = "unity"
            else:
                section = ""
            continue
        if not section or "|" not in line:
            continue
        parts = _split_table_row(line)
        if len(parts) < 4:
            continue
        name_raw, status_raw = parts[0], parts[1]
        if name_raw in ("Game", "GAME NAME") or set(name_raw) <= {"-", " ", ":"}:
            continue
        if status_raw not in ("✅", "➖"):
            continue
        name = strip_md_link(name_raw)
        if not name:
            continue

        info = {}
        if section == "mod":
            notes_raw = parts[3] if len(parts) > 3 else ""
            nl = _clean_notes(notes_raw).lower()
            info["mod"] = _extract_mod_name(notes_raw)
            if "-dx11" in nl:
                info["dx11"] = True
        elif section == "luma_ue":
            notes_raw = parts[3] if len(parts) > 3 else ""
            nl = _clean_notes(notes_raw).lower()
            if "-dx11" in nl:
                info["dx11"] = True
            if "engine.ini" in nl:
                info["engine_ini"] = True
            ig_idx = nl.find("in-game:")
            if ig_idx >= 0 and (ig_idx == 0 or not nl[ig_idx - 1].isalnum()) and _INGAME_AA_RE.search(nl, ig_idx + 8):
                info["in_game_aa"] = True
        elif section == "unity":
            if len(parts) < 6:
                continue
            upscaling_low = _clean_notes(parts[2]).lower()
            inputs_low = _clean_notes(parts[3]).lower()
            notes_low = _clean_notes(parts[5]).lower()
            if "yes" in upscaling_low:
                info["upscaling"] = "yes"
            elif "dlaa" in upscaling_low:
                info["upscaling"] = "dlaa"
            if "force taa" in inputs_low or "force taa on required" in notes_low:
                info["force_taa"] = True
            if "not recommended" in notes_low:
                info["not_rec"] = True
            if "anti-cheat" in notes_low or "own risk" in notes_low:
                info["online"] = "risk"
            if "objectmotion" in notes_low or "camera motion vectors" in notes_low:
                info["motion_fix"] = True

        key = (section, name.lower())
        row = [name, section, info] if info else [name, section]
        if key in seen:
            idx = seen[key]
            if len(info) > len(bridges[idx][2] if len(bridges[idx]) > 2 else {}):
                bridges[idx] = row
            continue
        seen[key] = len(bridges)
        bridges.append(row)
    return bridges


def parse_wiki_markdown(md_text, date_str=""):
    """Parse OptiScaler Compatibility-List.md into a validated schema v3 compat.json dictionary
    (main 'games' table + separate 'bridges' table for Unity Upscaler Bridge, Luma UE, and 3rd-party mods)."""
    if not isinstance(md_text, str) or "Compatibility" not in md_text:
        raise ValueError("Compatibility-List markdown appears invalid or truncated")
    main_section = md_text.split("## Upscaler mods support")[0]
    games = []
    seen = {}
    for line in main_section.splitlines():
        if "|" not in line:
            continue
        parts = _split_table_row(line)
        if len(parts) < 4:
            continue
        name_raw, status_raw, inputs_raw, op_raw = parts[:4]
        notes_raw = parts[4] if len(parts) > 4 else ""
        if name_raw in ("Game", "GAME NAME") or set(name_raw) <= {"-", " ", ":"}:
            continue
        if status_raw not in ("✅", "❌", "➖"):
            continue
        name = strip_md_link(name_raw)
        if not name:
            continue
        inputs = parse_inputs(inputs_raw)
        optipatcher = bool(op_raw.strip())
        nl = notes_raw.lower()
        if status_raw == "✅":
            status = "working"
        elif status_raw == "❌":
            status = "not_working"
        else:
            # Linux-aware interpretation of partial (➖) rows (e.g. Wolfenstein: Youngblood works on Linux;
            # Minecraft RTX is UWP Windows-only and incompatible with Linux)
            if "linux: ✅" in nl or "linux:✅" in nl:
                status = "working"
            elif "incompatible with linux" in nl:
                status = "not_working"
            else:
                status = "partial"
        meta = extract_meta(notes_raw) if status != "not_working" else {}
        row = [name, status, inputs, optipatcher, meta] if meta else [name, status, inputs, optipatcher]
        if name in seen:
            # Keep the richer entry if the wiki lists a duplicate row
            idx = seen[name]
            if len(row) > len(games[idx]) or (len(inputs) > len(games[idx][2])):
                games[idx] = row
            continue
        seen[name] = len(games)
        games.append(row)

    if len(games) < MIN_GAMES:
        raise ValueError(f"Parsed only {len(games)} games from Compatibility-List (expected >= {MIN_GAMES})")

    bridges = _parse_bridge_tables(md_text)
    day = date_str or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    out = {
        "schema": SCHEMA_VERSION,
        "source": WIKI_SOURCE_URL,
        "date": day,
        "games": games,
    }
    if bridges:
        out["bridges"] = bridges
    return out


def canonical_games_sha256(games):
    payload = json.dumps(games, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def canonical_compat_sha256(data):
    """Canonical hash across both main games and bridge entries so updates to either table trigger a refresh."""
    core = {
        "games": (data or {}).get("games", []),
        "bridges": (data or {}).get("bridges", []),
    }
    payload = json.dumps(core, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def compat_schema(data):
    """Return strictly validated positive integer schema version from a compat.json dict, or 0 if invalid."""
    if not isinstance(data, dict):
        return 0
    raw = data.get("schema", 1)
    return raw if type(raw) is int and raw >= 1 else 0


def validate_compat_data(data):
    """Strict structural validation for compat.json payloads (guards startup & remote updates against malformed JSON)."""
    if not isinstance(data, dict):
        return False
    if "schema" in data and not (type(data["schema"]) is int and data["schema"] >= 1):
        return False
    games = data.get("games")
    if not isinstance(games, list) or len(games) < MIN_GAMES:
        return False
    for g in games:
        if not (isinstance(g, list) and len(g) >= 3 and isinstance(g[0], str) and g[0]
                and isinstance(g[1], str) and isinstance(g[2], list)
                and all(isinstance(x, str) for x in g[2])):
            return False
        if len(g) >= 4 and not isinstance(g[3], bool):
            return False
        if len(g) >= 5 and not isinstance(g[4], dict):
            return False
    bridges = data.get("bridges")
    if bridges is not None:
        if not isinstance(bridges, list):
            return False
        for b in bridges:
            if not (isinstance(b, list) and len(b) >= 2 and isinstance(b[0], str) and b[0]
                    and isinstance(b[1], str)):
                return False
            if len(b) >= 3 and not isinstance(b[2], dict):
                return False
    return True


def load_compat_file(path):
    """Read and validate a compat.json file (size-bounded, schema & row validated). Returns dict or None."""
    if not path or os.path.islink(path) or not os.path.isfile(path):
        return None
    try:
        if os.path.getsize(path) > MAX_COMPAT_BYTES:
            return None
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if not validate_compat_data(data):
            return None
        return data
    except (OSError, ValueError, TypeError, RecursionError):
        return None


def pick_best_compat_path(bundled_path, data_dir=None):
    """Choose between the plugin's bundled compat.json and a manually-updated runtime copy in data_dir.
    Always prefers a newer plugin-bundled schema/date after plugin upgrades."""
    if not data_dir:
        return bundled_path
    user_path = os.path.join(data_dir, "compat.json")
    user_data = load_compat_file(user_path)
    if not user_data:
        return bundled_path
    bundled_data = load_compat_file(bundled_path)
    if not bundled_data:
        return user_path
    u_schema = compat_schema(user_data)
    b_schema = compat_schema(bundled_data)
    if u_schema < b_schema:
        return bundled_path
    if u_schema > b_schema:
        return user_path
    u_date = str(user_data.get("date") or "")
    b_date = str(bundled_data.get("date") or "")
    if u_date > b_date:
        return user_path
    if u_date == b_date and canonical_compat_sha256(user_data) != canonical_compat_sha256(bundled_data):
        return user_path
    return bundled_path


def compat_info(path):
    """Summary metadata for UI display: {date, count, bridges_count, total_count, schema, rules_count}."""
    data = load_compat_file(path)
    if not data:
        return {"date": "", "count": 0, "bridges_count": 0, "total_count": 0, "schema": 0, "rules_count": 0}
    games = data.get("games", [])
    bridges = data.get("bridges", []) if isinstance(data.get("bridges"), list) else []
    rules_count = sum(1 for g in games if isinstance(g, list) and len(g) >= 5 and isinstance(g[4], dict) and g[4])
    return {
        "date": str(data.get("date") or ""),
        "count": len(games),
        "bridges_count": len(bridges),
        "total_count": len(games) + len(bridges),
        "schema": compat_schema(data),
        "rules_count": rules_count,
    }


def format_bridge_tip(kind, info=None):
    """Render concise bilingual card tip for a Wiki bridge/mod table entry ('unity', 'luma_ue', 'mod')."""
    info = info if isinstance(info, dict) else {}
    en = ds4_i18n.is_en()
    if kind == "unity":
        parts = []
        up = info.get("upscaling")
        if up == "yes":
            parts.append(
                "Community tested with UnityUpscalerBridge (supports downscaled FSR 4 upscaling)."
                if en else
                "社区实测支持 UnityUpscalerBridge（支持完整降分辨率 FSR 4 超分）。"
            )
        elif up == "dlaa":
            parts.append(
                "Community tested with UnityUpscalerBridge (Native AA 1.0x only—improves sharpness/AA, does not boost FPS)."
                if en else
                "社区实测支持 UnityUpscalerBridge（仅原生抗锯齿 1.0x，提升清晰度而非提帧）。"
            )
        else:
            parts.append(
                "Community tested with UnityUpscalerBridge."
                if en else
                "社区实测支持 UnityUpscalerBridge 桥接。"
            )
        if info.get("force_taa"):
            parts.append(
                "Requires Force TAA enabled in Unity Bridge options."
                if en else
                "需开启下方「强制开启 TAA (ForceTaa)」开关。"
            )
        if info.get("not_rec"):
            parts.append(
                "Note: Wiki does not recommend upscaling here due to artstyle changes."
                if en else
                "提示：Wiki 标注此游戏画风受影响，不推荐强开。"
            )
        if info.get("online") == "risk":
            parts.append(
                "Warning: online game with anti-cheat—use at your own risk."
                if en else
                "警告：含反作弊网游，存在封号风险，请谨慎使用。"
            )
        return " ".join(parts)

    if kind == "luma_ue":
        extras = []
        if info.get("dx11"):
            extras.append("-dx11" if en else "需加 -dx11 启动项")
        if info.get("engine_ini"):
            extras.append("extra Engine.ini commands" if en else "需按 Luma 文档改 Engine.ini")
        if info.get("in_game_aa"):
            extras.append("in-game TAA enabled" if en else "游戏内需开启 TAA")
        tail = (f" ({', '.join(extras)})" if en else f"（{'，'.join(extras)}）") if extras else ""
        if en:
            return f"No built-in upscaler; community supports Luma Unreal Engine (DX11) + OptiScaler chaining{tail}. Once Luma is placed in the game folder, DeckScale 4 chains it automatically."
        return f"原版无超分；社区支持通过 Luma Unreal Engine（DX11）串联 OptiScaler{tail}。手动放入 Luma 后本插件会自动串联并写入安全配置。"

    if kind == "mod":
        mod = info.get("mod") or "3rd-party Upscaler Mod"
        dx11_note = (" (requires -dx11)" if en else "（需加 -dx11 启动项）") if info.get("dx11") else ""
        if en:
            return f"Requires external community mod ({mod}){dx11_note} to provide DLSS/FSR/XeSS inputs before OptiScaler can convert them to FSR 4."
        return f"原版无超分，需先安装第三方社区 Mod（{mod}）{dx11_note} 提供超分输入，再由本插件转为 FSR 4。"
    return ""


def format_meta_tips(meta, skip_ini_note=False, skip_proxy_note=False):
    """Render structured SteamOS/FSR 4 metadata into concise bilingual tip sentences."""
    if not isinstance(meta, dict) or not meta:
        return []
    parts = []
    # Auto-applied proxy / INI confirmation
    proxy = meta.get("proxy")
    if proxy and not skip_proxy_note and proxy in PROXY_VALID and proxy != "dxgi.dll":
        if meta.get("proxy_linux"):
            parts.append(ds4_i18n.tr(
                f"已按 Linux 社区兼容库优先选用代理 {proxy}。",
                f"Auto-selected Linux-recommended proxy {proxy}.",
            ))
        else:
            parts.append(ds4_i18n.tr(
                f"已按社区兼容库优先选用代理 {proxy}。",
                f"Auto-selected community-recommended proxy {proxy}.",
            ))
    ini = meta.get("ini")
    if isinstance(ini, list) and ini and not skip_ini_note:
        valid_ini = [row for row in ini if isinstance(row, (list, tuple)) and len(row) == 3
                     and all(isinstance(x, str) for x in row)]
        if valid_ini:
            summary = ("、".join(f"{k}={v}" for _, k, v in valid_ini)
                       if not ds4_i18n.is_en() else ", ".join(f"{k}={v}" for _, k, v in valid_ini))
            parts.append(ds4_i18n.tr(
                f"已自动写入社区推荐稳定项（{summary}）。",
                f"Auto-applied community stability setting(s): {summary}.",
            ))
    # DX12 guidance (critical on SteamOS RADV)
    dx12 = meta.get("dx12")
    if dx12 == "linux_required":
        parts.append(ds4_i18n.tr(
            "SteamOS 下必须在游戏启动选项中添加 -dx12，否则开场画面可能闪退。",
            "SteamOS requires -dx12 in Steam launch options to prevent intro-screen crashes.",
        ))
    elif dx12 in ("-dx12", "-force-d3d12"):
        parts.append(ds4_i18n.tr(
            f"建议在 Steam 启动选项添加 {dx12}（SteamOS 下 DX11 互操作易掉帧或闪烁）。",
            f"Tip: add {dx12} to Steam launch options (DX11 interop can drop FPS or shimmer on SteamOS).",
        ))
    elif dx12 == "settings":
        parts.append(ds4_i18n.tr(
            "建议在游戏画面设置中选择 DirectX 12 模式以获得最佳 FSR 4 性能。",
            "Tip: select DirectX 12 in graphics settings for best FSR 4 performance.",
        ))
    # FSR 4 Non-Linear Color Space hint
    nl = meta.get("fsr4_nl")
    if nl == "srgb":
        parts.append(ds4_i18n.tr(
            "若 FSR 4 出现闪屏、黑屏或鬼影，可在 OptiScaler.ini 的 [FSR] 开启 FsrNonLinearSRGB=true（或在菜单勾选 Non-Linear sRGB）。",
            "If FSR 4 flickers or flashes, set FsrNonLinearSRGB=true under [FSR] in OptiScaler.ini (or enable Non-Linear sRGB in the menu).",
        ))
    elif nl == "pq":
        parts.append(ds4_i18n.tr(
            "若 FSR 4 画面闪烁或暗部异常，可在 OptiScaler.ini 的 [FSR] 开启 FsrNonLinearPQ=true（或在菜单勾选 Non-Linear PQ）。",
            "If FSR 4 flickers or shows artifacts, set FsrNonLinearPQ=true under [FSR] in OptiScaler.ini (or enable Non-Linear PQ in the menu).",
        ))
    elif nl == "auto":
        parts.append(ds4_i18n.tr(
            "若 FSR 4 出现闪屏或黑屏，可在 OptiScaler.ini 的 [FSR] 开启 FsrNonLinearColorSpace=true。",
            "If FSR 4 flickers or black-screens, set FsrNonLinearColorSpace=true under [FSR] in OptiScaler.ini.",
        ))
    # Unreal Engine DX11 shimmer note
    if meta.get("ue_dx11"):
        parts.append(ds4_i18n.tr(
            "若在 DX11 模式下画面闪烁，可在游戏 Engine.ini 添加 r.NGX.DLSS.DilateMotionVectors=0。",
            "If DX11 mode shimmers, add r.NGX.DLSS.DilateMotionVectors=0 to Engine.ini.",
        ))
    # Linux Proton requirement
    if meta.get("linux_proton"):
        parts.append(ds4_i18n.tr(
            "SteamOS 下建议使用最新 Proton Experimental（或 Proton 11+）以支持 Vulkan 桥接 FSR 4。",
            "On SteamOS, use the latest Proton Experimental (or Proton 11+) for Vulkan-to-DX12 FSR 4.",
        ))
    # Online / anti-cheat warnings
    online = meta.get("online")
    if online == "offline":
        parts.append(ds4_i18n.tr(
            "注意：仅限离线模式使用，联机可能触发反作弊。",
            "Note: offline mode only; online play may trigger anti-cheat.",
        ))
    elif online == "disable_ac":
        parts.append(ds4_i18n.tr(
            "注意：需先关闭反作弊（EAC / BattlEye）才可加载 OptiScaler。",
            "Note: disable anti-cheat (EAC / BattlEye) first before loading OptiScaler.",
        ))
    elif online == "risk":
        parts.append(ds4_i18n.tr(
            "警告：此为在线网游，注入 OptiScaler 存在封号风险，请谨慎使用。",
            "Warning: online game—using OptiScaler carries ban risk; use at your own discretion.",
        ))
    return parts
