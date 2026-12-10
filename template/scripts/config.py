#!/usr/bin/env python3
"""Shared workspace configuration loader for OpenClaw Job Hunter scripts.

Reads config.json next to the workspace scripts and exposes clean accessors
with conservative fallbacks so no script hardcodes a candidate's name,
initials, Telegram ID, agent ID, or home country.
"""

import json
import os
import tempfile
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parent
CONFIG_FILE = WORKSPACE / "config.json"

DEFAULT_CONFIG = {
    "schema_version": 1,
    "candidate": {
        "full_name": "Candidate Name",
        "first_name": "the candidate",
        "file_prefix": "CV",
        "home_country": "UK",
    },
    "agent": {
        "id": "pakkun_robo_apply",
        "display_name": "Pakkun_robo_apply",
        "workspace": str(WORKSPACE),
        "openclaw_home": str(Path.home() / ".openclaw"),
    },
    "channel": {
        "type": "webchat",
        "telegram_account_id": "pakkun_robo_apply_bot",
        "telegram_chat_id": "",
    },
    "documents": {
        "engine": "html",
        "page_size": "A4",
        "default_cv_max_pages": 2,
        "cover_letter_max_pages": 2,
        "chromium_bin": "auto",
    },
    "secrets": {
        "backend": "auto",
        "service_name": "openclaw-pakkun_robo_apply",
    },
    "features": {
        "academic": False,
        "civil_service": False,
        "github_projects": False,
        "github_username": "",
    },
    "policies": {
        "salary_mode": "ask",
        "salary_cap": None,
        "salary_target": None,
        "auto_demographics": False,
        "standing_consents": {
            "privacy_and_terms": False,
            "talent_pool_matching": False,
            "ai_screening_notice": False,
            "ai_use_declaration": "ask",
        },
    },
    "onboarding": {
        "complete": False,
        "source_cv_path": None,
    },
}


def _deep_merge(base, override):
    merged = dict(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def load_config(path=None):
    target = Path(path) if path else CONFIG_FILE
    if not target.exists():
        return _deep_merge(DEFAULT_CONFIG, {})
    with open(target, encoding="utf-8") as handle:
        raw = json.load(handle)
    return _deep_merge(DEFAULT_CONFIG, raw)


def save_config(cfg, path=None):
    target = Path(path) if path else CONFIG_FILE
    fd, tmp_path = tempfile.mkstemp(dir=target.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(cfg, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    os.replace(tmp_path, target)


def candidate_full_name(cfg=None):
    cfg = cfg or load_config()
    return cfg["candidate"]["full_name"]


def candidate_first_name(cfg=None):
    cfg = cfg or load_config()
    return cfg["candidate"]["first_name"]


def file_prefix(cfg=None):
    cfg = cfg or load_config()
    return cfg["candidate"]["file_prefix"]


def home_country(cfg=None):
    cfg = cfg or load_config()
    return (cfg["candidate"].get("home_country") or "").strip().upper()


def agent_id(cfg=None):
    cfg = cfg or load_config()
    return cfg["agent"]["id"]


def channel_phrase(cfg=None):
    cfg = cfg or load_config()
    if cfg["channel"].get("type") == "telegram":
        return "on Telegram"
    return "in chat"


def doc_engine(cfg=None):
    cfg = cfg or load_config()
    return cfg["documents"].get("engine", "html")


def onboarding_complete(cfg=None):
    cfg = cfg or load_config()
    return bool(cfg.get("onboarding", {}).get("complete", False))


def mark_onboarding_complete(value=True, path=None):
    cfg = load_config(path)
    cfg.setdefault("onboarding", {})["complete"] = bool(value)
    save_config(cfg, path)
    return cfg
