#!/usr/bin/env python3
"""Automated OpenClaw CLI & prerequisite bootstrap helpers."""

import shutil
import subprocess
import sys

from os_detect import install_hint


def run_cmd(cmd, dry_run=False):
    pretty = " ".join(cmd)
    if dry_run:
        print(f"  [dry-run] would run: {pretty}")
        return True
    print(f"  Running: {pretty}")
    res = subprocess.run(cmd)
    return res.returncode == 0


def bootstrap_openclaw(env, dry_run=False):
    """Install OpenClaw automatically via Homebrew or npm when missing."""
    if env["openclaw"]:
        print(f"  OK: openclaw found at {env['openclaw']}")
        return True
    print("  openclaw CLI not found.")
    if env["brew"]:
        if run_cmd(["brew", "install", "openclaw"], dry_run=dry_run):
            env["openclaw"] = shutil.which("openclaw") or ("openclaw" if dry_run else None)
            return bool(env["openclaw"])
    if env["npm"] and (env["node_major"] or 0) >= 20:
        if run_cmd(["npm", "install", "-g", "openclaw"], dry_run=dry_run):
            env["openclaw"] = shutil.which("openclaw") or ("openclaw" if dry_run else None)
            return bool(env["openclaw"])
    print("  Could not auto-install openclaw (requires Homebrew or Node.js 20+ with npm).")
    print(f"  Manual install: {install_hint('openclaw', env['os'])}")
    return False


def bootstrap_poppler(env, dry_run=False):
    """Offer/attempt installing poppler-utils (pdftotext/pdfinfo) when missing."""
    if env["pdftotext"] and env["pdfinfo"]:
        print("  OK: pdftotext and pdfinfo found.")
        return True
    if env["os"] == "macos" and env["brew"]:
        return run_cmd(["brew", "install", "poppler"], dry_run=dry_run)
    if env["os"] in ("linux", "wsl2") and env["apt"]:
        return run_cmd(["sudo", "apt-get", "update"], dry_run=dry_run) and run_cmd(
            ["sudo", "apt-get", "install", "-y", "poppler-utils"], dry_run=dry_run
        )
    print(f"  Install poppler manually: {install_hint('poppler', env['os'])}")
    return False


def run_openclaw_memory_index(openclaw_bin, agent_id, openclaw_home=None, dry_run=False):
    if dry_run:
        print(f"  [dry-run] would run: openclaw memory index --agent {agent_id}")
        return True
    if not openclaw_bin:
        return False
    cmd = [openclaw_bin, "memory", "index", "--agent", agent_id]
    env = None
    if openclaw_home:
        import os
        env = dict(os.environ, OPENCLAW_HOME=str(openclaw_home))
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=180, env=env)
        if res.returncode == 0:
            print(f"  OK: memory index updated for agent '{agent_id}'.")
            return True
        print(f"  NOTE: memory index returned exit {res.returncode} (run after gateway/API key setup): "
              + (res.stderr or res.stdout).strip()[-200:])
        return False
    except Exception as exc:
        print(f"  NOTE: skipped memory index ({exc}).")
        return False
