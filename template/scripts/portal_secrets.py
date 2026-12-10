#!/usr/bin/env python3
"""Cross-platform portal password helper for OpenClaw Job Hunter.

Stores and retrieves job-portal passwords without putting them in workspace
notes, form_answers.json, or chat history.

Backends (auto-detected unless configured in config.json -> secrets.backend):
  - libsecret : Linux desktop keyring via `secret-tool`
  - keychain  : macOS Keychain via `security`
  - wincred   : WSL2 bridge to Windows DPAPI-encrypted user credential store
  - file      : Opt-in chmod-600 local store in .credentials/portal_secrets.json

Usage:
    python3 portal_secrets.py status
    python3 portal_secrets.py set default-portal-login
    python3 portal_secrets.py get default-portal-login
    python3 portal_secrets.py set workday.example.com --stdin
    python3 portal_secrets.py delete workday.example.com
"""

import argparse
import base64
import getpass
import json
import os
import platform
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from config import WORKSPACE, load_config

FALLBACK_DIR = WORKSPACE / ".credentials"
FALLBACK_FILE = FALLBACK_DIR / "portal_secrets.json"
WINCRED_DIR_PS = r"$env:LOCALAPPDATA\OpenClawJobHunter\secrets"


def fail(message):
    sys.exit(f"STOP: {message}")


def is_wsl():
    if platform.system() != "Linux":
        return False
    try:
        release = Path("/proc/version").read_text(encoding="utf-8", errors="ignore").lower()
        return "microsoft" in release or "wsl" in release
    except OSError:
        return False


def has_libsecret():
    if not shutil.which("secret-tool"):
        return False
    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return False
    try:
        res = subprocess.run(
            ["secret-tool", "search", "service", "__openclaw_probe__"],
            capture_output=True, text=True, timeout=5,
        )
        return res.returncode in (0, 1)
    except Exception:
        return False


def has_keychain():
    return platform.system() == "Darwin" and bool(shutil.which("security"))


def has_wincred():
    return is_wsl() and bool(shutil.which("powershell.exe"))


def detect_backend(cfg=None):
    cfg = cfg or load_config()
    configured = (cfg.get("secrets", {}).get("backend") or "auto").lower()
    if configured != "auto":
        return configured
    if has_keychain():
        return "keychain"
    if has_libsecret():
        return "libsecret"
    if has_wincred():
        return "wincred"
    return "file"


def service_name(cfg=None):
    cfg = cfg or load_config()
    return cfg.get("secrets", {}).get("service_name") or "openclaw-job-hunter"


# ---------- backend: libsecret ----------

def libsecret_get(service, account):
    res = subprocess.run(
        ["secret-tool", "lookup", "service", service, "account", account],
        capture_output=True, text=True, timeout=15,
    )
    if res.returncode != 0 or not res.stdout.strip():
        return None
    return res.stdout.rstrip("\n")


def libsecret_set(service, account, secret):
    res = subprocess.run(
        ["secret-tool", "store", f"--label=OpenClaw Job Hunter: {account}",
         "service", service, "account", account],
        input=secret, capture_output=True, text=True, timeout=15,
    )
    if res.returncode != 0:
        fail(f"secret-tool store failed: {(res.stderr or res.stdout).strip()}")


def libsecret_delete(service, account):
    subprocess.run(
        ["secret-tool", "clear", "service", service, "account", account],
        capture_output=True, text=True, timeout=15,
    )


# ---------- backend: macOS Keychain ----------

def keychain_get(service, account):
    res = subprocess.run(
        ["security", "find-generic-password", "-s", service, "-a", account, "-w"],
        capture_output=True, text=True, timeout=15,
    )
    if res.returncode != 0:
        return None
    return res.stdout.rstrip("\n")


def keychain_set(service, account, secret):
    res = subprocess.run(
        ["security", "add-generic-password", "-U", "-s", service, "-a", account, "-w", secret],
        capture_output=True, text=True, timeout=15,
    )
    if res.returncode != 0:
        fail(f"macOS Keychain store failed: {(res.stderr or res.stdout).strip()}")


def keychain_delete(service, account):
    subprocess.run(
        ["security", "delete-generic-password", "-s", service, "-a", account],
        capture_output=True, text=True, timeout=15,
    )


# ---------- backend: WSL2 Windows DPAPI user store ----------

def _wincred_filename(service, account):
    safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in f"{service}__{account}")
    return f"{safe}.dpapi"


def wincred_get(service, account):
    fname = _wincred_filename(service, account)
    script = (
        f"$p = Join-Path {WINCRED_DIR_PS} '{fname}'; "
        "if (-not (Test-Path $p)) { exit 3 }; "
        "$enc = Get-Content -Raw $p; "
        "$sec = ConvertTo-SecureString $enc; "
        "$bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec); "
        "try { [Console]::Out.Write([Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)) } "
        "finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }"
    )
    res = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True, text=True, timeout=20,
    )
    if res.returncode != 0:
        return None
    return res.stdout


def wincred_set(service, account, secret):
    fname = _wincred_filename(service, account)
    encoded = base64.b64encode(secret.encode("utf-8")).decode("ascii")
    script = (
        f"$dir = {WINCRED_DIR_PS}; "
        "New-Item -ItemType Directory -Force -Path $dir | Out-Null; "
        f"$p = Join-Path $dir '{fname}'; "
        f"$plain = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{encoded}')); "
        "$sec = ConvertTo-SecureString $plain -AsPlainText -Force; "
        "$enc = ConvertFrom-SecureString $sec; "
        "Set-Content -Path $p -Value $enc -NoNewline"
    )
    res = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True, text=True, timeout=20,
    )
    if res.returncode != 0:
        fail(f"Windows DPAPI store failed: {(res.stderr or res.stdout).strip()}")


def wincred_delete(service, account):
    fname = _wincred_filename(service, account)
    script = (
        f"$p = Join-Path {WINCRED_DIR_PS} '{fname}'; "
        "if (Test-Path $p) { Remove-Item -Force $p }"
    )
    subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True, text=True, timeout=20,
    )


# ---------- backend: local chmod-600 file fallback ----------

def _load_fallback():
    if not FALLBACK_FILE.exists():
        return {}
    mode = stat.S_IMODE(FALLBACK_FILE.stat().st_mode)
    if mode & 0o077:
        os.chmod(FALLBACK_FILE, 0o600)
    return json.loads(FALLBACK_FILE.read_text(encoding="utf-8"))


def _save_fallback(data):
    FALLBACK_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(FALLBACK_DIR, 0o700)
    fd, tmp = tempfile.mkstemp(dir=FALLBACK_DIR, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, sort_keys=True)
        handle.write("\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, FALLBACK_FILE)


def file_get(service, account):
    return _load_fallback().get(service, {}).get(account)


def file_set(service, account, secret):
    data = _load_fallback()
    data.setdefault(service, {})[account] = secret
    _save_fallback(data)


def file_delete(service, account):
    data = _load_fallback()
    if service in data and account in data[service]:
        del data[service][account]
        _save_fallback(data)


# ---------- dispatch ----------

BACKENDS = {
    "libsecret": (libsecret_get, libsecret_set, libsecret_delete),
    "keychain": (keychain_get, keychain_set, keychain_delete),
    "wincred": (wincred_get, wincred_set, wincred_delete),
    "file": (file_get, file_set, file_delete),
}


def get_secret(account, cfg=None):
    cfg = cfg or load_config()
    backend = detect_backend(cfg)
    return BACKENDS[backend][0](service_name(cfg), account)


def set_secret(account, secret, cfg=None):
    cfg = cfg or load_config()
    backend = detect_backend(cfg)
    BACKENDS[backend][1](service_name(cfg), account, secret)
    return backend


def delete_secret(account, cfg=None):
    cfg = cfg or load_config()
    backend = detect_backend(cfg)
    BACKENDS[backend][2](service_name(cfg), account)
    return backend


def main():
    parser = argparse.ArgumentParser(description="Store and retrieve job-portal passwords securely.")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="show detected credential backend and service name")

    p_get = sub.add_parser("get", help="print a stored password (use only when typing into a portal)")
    p_get.add_argument("account", help="account key, e.g. default-portal-login or portal hostname")

    p_set = sub.add_parser("set", help="store a password securely")
    p_set.add_argument("account", help="account key, e.g. default-portal-login or portal hostname")
    p_set.add_argument("--stdin", action="store_true", help="read password from stdin instead of prompt")

    p_del = sub.add_parser("delete", help="remove a stored password")
    p_del.add_argument("account")

    args = parser.parse_args()
    cfg = load_config()
    backend = detect_backend(cfg)
    svc = service_name(cfg)

    if args.command == "status":
        print(f"Backend: {backend}")
        print(f"Service: {svc}")
        if backend == "file":
            print(f"Path: {FALLBACK_FILE} (chmod 600 local fallback)")
        return

    if args.command == "get":
        value = get_secret(args.account, cfg)
        if value is None:
            fail(f"no password stored for '{args.account}' (backend={backend}, service={svc}).")
        print(value)
    elif args.command == "set":
        if args.stdin:
            secret = sys.stdin.read().rstrip("\r\n")
        else:
            secret = getpass.getpass(f"Password for {args.account}: ")
        if not secret:
            fail("password cannot be empty.")
        used = set_secret(args.account, secret, cfg)
        print(f"STORED '{args.account}' in {used} (service={svc}).")
    elif args.command == "delete":
        used = delete_secret(args.account, cfg)
        print(f"DELETED '{args.account}' from {used} (service={svc}).")


if __name__ == "__main__":
    main()
