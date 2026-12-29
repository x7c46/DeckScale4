# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 x7c46

"""Lightweight bilingual (Simplified Chinese / English) localization for FSR4Lite On SteamOS backend."""

import os

VALID_SETTINGS = ("auto", "zh", "en")
_lang = "zh"


def detect_system_lang(client_locale=""):
    """Resolve 'auto' from client locale (Steam/browser) or POSIX environment. Defaults to 'zh' when unset."""
    raw = (client_locale or "").strip().lower()
    if not raw:
        raw = (os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or "").strip().lower()
    if not raw:
        return "zh"
    if raw.startswith(("zh", "schinese", "tchinese", "chinese")):
        return "zh"
    if raw.startswith(("en", "english")):
        return "en"
    return "en"


def resolve_lang(setting="auto", client_locale=""):
    if setting in ("zh", "en"):
        return setting
    return detect_system_lang(client_locale)


def set_lang(lang):
    global _lang
    _lang = "en" if lang == "en" else "zh"
    return _lang


def get_lang():
    return _lang


def is_en(lang=None):
    return (lang or _lang) == "en"


def tr(zh_text, en_text, lang=None):
    return en_text if is_en(lang) else zh_text
