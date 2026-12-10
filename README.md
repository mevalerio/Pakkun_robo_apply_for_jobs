# Pakkun_robo_apply — OpenClaw Job Application Agent

<p align="center">
  <img src="assets/pakkun_robo_apply.png" alt="Pakkun_robo_apply avatar" width="180" />
</p>

A standalone, privacy-first **Job Application Agent** (`Pakkun_robo_apply`) for [OpenClaw](https://openclaw.ai), packaged with a guided two-stage installation for new users on **Linux, macOS, and Windows (WSL2)**.

## What It Does

- **Vacancy-specific CVs & cover letters (`application_docs.py`):** Builds a fresh, ATS-checked PDF per application with enforced page limits, placeholder/Markdown safety nets, gap-disclaimer blocking, and email verification.
- **Dual document engine:**
  - **HTML/CSS → PDF via headless Chromium (Default):** Zero LaTeX install required—ideal when starting from a `.docx` or `.pdf` CV.
  - **LaTeX (`latexmk` + `xelatex`):** Optional engine for `.tex` CV users and Academic posts (`--academic` with unlimited CV pages + research & teaching statements).
- **Single source of truth (`form_answers.py`):** Reusable form answers with SHA-256 locked immutable email addresses (`form_answers.lock.json`) and country-scoped right-to-work checks (`job_country.py`).
- **Two-gate human-in-the-loop approvals (`approval.py`):**
  1. **Approval 1 (Documents):** Sends requirements mapping, ATS keyword coverage, and generated PDFs before touching any form.
  2. **Approval 2 (Form Answers):** Records every form page (`form_record.py`), blocks empty required fields or right-to-work contradictions, and submits **only** after an explicit `SUBMIT <job id>` reply.
- **Cross-platform credential hygiene (`portal_secrets.py`):** Uses Linux `secret-tool`, macOS Keychain, or WSL2 Windows DPAPI (with an opt-in `chmod 600` local fallback). Passwords are never written into notes or chat.
- **Modular career tracks (opt-in):**
  - Core Industry track (default)
  - Optional **Academic** track (BibTeX paper index, research & teaching statements)
  - Optional **UK Civil Service** name-blind pathway (`.gov.uk` auto-detection, identifier redaction, Success Profiles statements)
  - Optional **GitHub Software Projects** evidence index

---

## Quick Start (Two-Stage Guided Install)

### Stage 1 — Guided CLI Setup

```bash
git clone https://github.com/mevalerio/Pakkun_robo_apply_for_jobs.git
cd Pakkun_robo_apply_for_jobs
./install.sh
```

The interactive wizard will:
1. Detect your OS (Linux, macOS, or WSL2) and bootstrap `openclaw` and `poppler-utils` if missing.
2. Ask for your name, file prefix, locked email, home country, optional existing CV (`.docx`, `.pdf`, or `.tex`), PDF engine, optional modules, messaging channel (**Telegram** with guided `@BotFather` + chat ID auto-detect, or **Webchat**), and conservative policy opt-ins.
3. Scaffold an isolated `Pakkun_robo_apply` workspace (`~/.openclaw/workspace-pakkun_robo_apply`) with its `IDENTITY.md` and Pakkun avatar, back up and safely patch `~/.openclaw/openclaw.json`, store your default portal password in your OS keyring, and run post-install smoke checks.

### Stage 2 — Conversational Onboarding

1. Restart or start OpenClaw (`openclaw gateway restart`).
2. Open your Telegram bot (or OpenClaw Control UI) and send: **`Start onboarding`**.
3. Upload your existing CV (`.docx`, `.pdf`, or `.tex`). `Pakkun_robo_apply` will extract your facts via `cv_ingest.py`, build your base CV & `profile/` knowledge base, interview you briefly for logistics and starter STAR stories, compile a sample PDF for sign-off, and index memory.

---

## Useful Installer Flags

```bash
# Preview every action without modifying disk
./install.sh --dry-run

# Test in a completely isolated OpenClaw directory
./install.sh --openclaw-home /tmp/openclaw-sandbox --skip-bootstrap

# Non-interactive install from a JSON spec
python3 installer/install.py --non-interactive --config my_spec.json
```

---

## Running the Test Suite

All tests run in isolated temporary directories and never touch `~/.openclaw`:

```bash
python3 -m unittest discover -s tests -v
```

## License

MIT — see [LICENSE](LICENSE).
