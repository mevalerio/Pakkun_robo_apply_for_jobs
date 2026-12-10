#!/usr/bin/env python3
"""Guided Telegram bot verification and automatic chat ID discovery."""

import json
import time
import urllib.error
import urllib.request


def telegram_api(token, method, params=None, timeout=15):
    url = f"https://api.telegram.org/bot{token}/{method}"
    if params:
        query = "&".join(f"{k}={v}" for k, v in params.items())
        url = f"{url}?{query}"
    req = urllib.request.Request(url, headers={"User-Agent": "openclaw-job-hunter-installer/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if not data.get("ok"):
        raise RuntimeError(data.get("description") or f"Telegram API {method} failed")
    return data["result"]


def verify_bot_token(token):
    """Validate a BotFather token and return bot info dict (username, first_name)."""
    return telegram_api(token.strip(), "getMe")


def wait_for_chat_id(token, timeout_seconds=90):
    """Poll getUpdates briefly until the user sends /start to their new bot."""
    token = token.strip()
    deadline = time.time() + timeout_seconds
    offset = 0
    while time.time() < deadline:
        try:
            updates = telegram_api(token, "getUpdates", {"offset": offset, "timeout": 5}, timeout=12)
        except (urllib.error.URLError, TimeoutError, RuntimeError):
            time.sleep(2)
            continue
        for upd in updates:
            offset = max(offset, upd.get("update_id", 0) + 1)
            msg = upd.get("message") or upd.get("edited_message") or {}
            chat = msg.get("chat") or {}
            if chat.get("type") == "private" and chat.get("id"):
                return str(chat["id"]), chat.get("username") or chat.get("first_name") or ""
        time.sleep(1.5)
    return None, None
