#!/usr/bin/env python3
"""Cross-platform OS, toolchain, and prerequisite detection for the installer."""

import os
import platform
import shutil
import subprocess
from pathlib import Path


def is_wsl():
    if platform.system() != "Linux":
        return False
    try:
        text = Path("/proc/version").read_text(encoding="utf-8", errors="ignore").lower()
        return "microsoft" in text or "wsl" in text
    except OSError:
        return False


def detect_os():
    system = platform.system()
    if system == "Darwin":
        return "macos"
    if system == "Linux":
        return "wsl2" if is_wsl() else "linux"
    return system.lower()


def find_chromium():
    candidates = [
        "google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        "/snap/bin/chromium",
    ]
    for cand in candidates:
        path = shutil.which(cand) or (cand if Path(cand).is_file() else None)
        if path:
            return path
    for base in (Path.home() / ".cache" / "ms-playwright", Path.home() / ".openclaw" / "browser"):
        if base.is_dir():
            for name in ("chrome", "chromium", "headless_shell"):
                for hit in sorted(base.rglob(name)):
                    if hit.is_file() and os.access(hit, os.X_OK):
                        return str(hit)
    return None


def detect_keyring(os_name):
    if os_name == "macos" and shutil.which("security"):
        return "keychain"
    if os_name == "linux" and shutil.which("secret-tool") and os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return "libsecret"
    if os_name == "wsl2" and shutil.which("powershell.exe"):
        return "wincred"
    return "file"


def node_major_version():
    node = shutil.which("node")
    if not node:
        return None
    try:
        out = subprocess.run([node, "-v"], capture_output=True, text=True, timeout=5).stdout.strip()
        return int(out.lstrip("v").split(".")[0])
    except Exception:
        return None


def probe_environment():
    os_name = detect_os()
    extra_path = f"{Path.home() / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}"
    return {
        "os": os_name,
        "openclaw": shutil.which("openclaw"),
        "node": shutil.which("node"),
        "node_major": node_major_version(),
        "npm": shutil.which("npm"),
        "brew": shutil.which("brew"),
        "apt": shutil.which("apt-get"),
        "chromium": find_chromium(),
        "pdftotext": shutil.which("pdftotext", path=extra_path),
        "pdfinfo": shutil.which("pdfinfo", path=extra_path),
        "latexmk": shutil.which("latexmk", path=extra_path),
        "xelatex": shutil.which("xelatex", path=extra_path),
        "gh": shutil.which("gh"),
        "keyring_backend": detect_keyring(os_name),
    }


def install_hint(tool, os_name):
    hints = {
        "poppler": {
            "macos": "brew install poppler",
            "linux": "sudo apt-get update && sudo apt-get install -y poppler-utils",
            "wsl2": "sudo apt-get update && sudo apt-get install -y poppler-utils",
        },
        "chromium": {
            "macos": "brew install --cask google-chrome",
            "linux": "sudo apt-get install -y chromium-browser  # or install Google Chrome",
            "wsl2": "sudo apt-get install -y chromium-browser  # or google-chrome-stable",
        },
        "latex": {
            "macos": "brew install --cask mactex-no-gui  # or TinyTeX: curl -sL https://yihui.org/tinytex/install-bin-unix.sh | sh",
            "linux": "sudo apt-get install -y texlive-xetex texlive-latex-extra latexmk biber  # or TinyTeX",
            "wsl2": "sudo apt-get install -y texlive-xetex texlive-latex-extra latexmk biber  # or TinyTeX",
        },
        "openclaw": {
            "macos": "brew install openclaw  # or: npm install -g openclaw",
            "linux": "npm install -g openclaw  # requires Node.js 22+",
            "wsl2": "npm install -g openclaw  # requires Node.js 22+",
        },
        "gh": {
            "macos": "brew install gh && gh auth login",
            "linux": "sudo apt-get install -y gh && gh auth login",
            "wsl2": "sudo apt-get install -y gh && gh auth login",
        },
    }
    return hints.get(tool, {}).get(os_name, f"Install {tool} using your system package manager.")
