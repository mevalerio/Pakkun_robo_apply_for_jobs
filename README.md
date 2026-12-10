# Pakkun_robo_apply — Your Autonomous Job-Tracking Ninken for OpenClaw

<p align="center">
  <img src="assets/pakkun_robo_apply.png" alt="Pakkun_robo_apply avatar" width="190" />
</p>

> *"A good tracker never loses the scent—and never rushes in without checking the terrain."*

### Why **Pakkun**?

In *Naruto*, **Pakkun** is the sharp-nosed *ninken* (ninja tracker hound) summoned whenever a mission calls for precision, patience, and an unerring sense of direction. Calm, methodical, and fiercely loyal, Pakkun cuts through the noise, follows the right trail, and guides the team safely into the next chapter of their journey.

**`Pakkun_robo_apply`** brings that exact spirit to your career search on [OpenClaw](https://openclaw.ai). Instead of firing off generic CVs into the void, Pakkun tracks your ambition into your next adventure: it studies every vacancy requirement, sniffs out the strongest real evidence across your career history, builds a tailored ATS-ready CV and cover letter, fills out tedious portal forms carefully, and **always** pauses for your explicit sign-off before submitting a single application.

---

## What Pakkun Does for You

- **Vacancy-Tailored CVs & Cover Letters (`application_docs.py`):** Builds a fresh CV and cover letter per vacancy to pass Applicant Tracking Systems (ATS), enforcing page limits, checking keyword coverage, verifying your locked email address, and blocking unfinished placeholders or self-disqualifying disclaimers.
- **Dual Document Engine (No LaTeX Required by Default):**
  - **HTML/CSS → PDF via headless Chromium (Default):** Zero TeX installation needed—ideal when your existing CV is in `.docx` or `.pdf`.
  - **LaTeX (`latexmk` + `xelatex`):** Optional engine for `.tex` CV users and Academic posts (`--academic` with unlimited CV pages + research & teaching statements).
- **Single Source of Truth & Email Lock (`form_answers.py`):** Stores reusable form answers once and hashes every `*.email` address in a read-only lock file (`form_answers.lock.json`) so an email can never be silently mistyped or overwritten. Right-to-work answers are automatically scoped to each vacancy's country (`job_country.py`).
- **Searchable Application History & No-Resubmission Guard (`MEMORY.md` + `applications/`):** Logs every role (date, employer, role title, job ID, status, tailored PDFs, and page-by-page form records in `form_answers_submitted.txt`). You can search past applications anytime, answer *"Have you applied to us before?"* accurately, and rely on hard script guards that **refuse to redo or resubmit** any role already marked submitted.
- **Evidence Indexing Across Your Narrative CV & Public Work (`documents/source_material/`, `papers/`, `projects/`):** Indexes both your optional **Narrative CV** (a richer prose account of your roles, projects, decisions, and outcomes beyond what fits on a 2-page CV) and publicly available proof of your expertise—published papers (BibTeX + DOI links + PDF text), public reports/whitepapers, and open-source GitHub repositories—so semantic search surfaces concrete, verifiable detail whenever a job advert asks for a matching skill. *(Your base CV and `profile/` remain the canonical source of truth for dates and facts.)*
- **Compounding STAR Story Library (`profile/star/` + `star_examples.py`):** Captures your career achievements using the **STAR method** (*Situation, Task, Action, Result*)—one markdown file per story—so Pakkun retrieves the highest-scoring real example for cover letters, competency boxes, and interviews, growing smarter with every application you complete.
- **Two-Gate Human-in-the-Loop Approvals (`approval.py` & `form_record.py`):**
  1. **Approval 1 (Documents):** Sends the advert's requirements table, ATS keyword coverage, and generated PDFs before touching the application form.
  2. **Approval 2 (Form Answers):** Records every form field page by page, blocks empty required fields or country right-to-work contradictions, and submits **only** when you explicitly reply `SUBMIT <job id>`.
- **Cross-Platform Credential Hygiene (`portal_secrets.py`):** Stores job-portal passwords in your OS keyring (`secret-tool` on Linux, Keychain on macOS, Windows DPAPI on WSL2, or an opt-in `chmod 600` local fallback)—never in chat logs, notes, or `form_answers.json`.
- **Modular Career Tracks (Opt-In During Setup):**
  - **Core Industry Track** (enabled by default)
  - **Academic Track** (optional: BibTeX publications index, unlimited academic CV, research & teaching statements)
  - **UK Civil Service Track** (optional: `.gov.uk` auto-detection, name-blind PDFs & identifier blocking, Success Profiles statements)
  - **GitHub Software Projects Track** (optional: automated README/language/release evidence index via `gh`)

---

## Prerequisites Explained

`install.sh` automatically checks your machine (Linux, macOS, or Windows via WSL2) and helps bootstrap missing tools, but here is **what each prerequisite is and why Pakkun uses it**:

| Prerequisite | Required? | Why It Is Needed |
| --- | --- | --- |
| **Python 3.9+** | Required | Runs the guided installer and all workspace scripts (pure Python standard library—no `pip` packages needed). |
| **OpenClaw CLI & Gateway** | Required *(installer can auto-install via Homebrew or npm with Node.js 20+)* | Hosts the `Pakkun_robo_apply` agent, manages browser automation, semantic memory search, and Telegram/Webchat messaging. |
| **LLM Provider API Key** *(OpenAI, Anthropic, Google Gemini, or local Ollama)* | Required | Powers Pakkun's reasoning—analyzing job adverts, rewriting CV bullets honestly, drafting STAR-backed cover letters, and navigating forms. |
| **Embeddings API Key** *(e.g. Google Gemini `gemini-embedding-001` or OpenAI `text-embedding-3-small`)* | Strongly Recommended | Powers OpenClaw's `memory_search` vector index over your `profile/`, individual `profile/star/` stories, `MEMORY.md` application history, public `papers/INDEX.md`, `projects/INDEX.md`, and `documents/source_material/`. Without embeddings, Pakkun cannot semantically match vacancy wording to your past work and STAR stories. |
| **Google Chrome or Chromium** | Required | Drives live job portals in a **visible, interactive window** (`headless: false`) so you can step in for human-only CAPTCHAs and MFA prompts, **and** powers the default zero-LaTeX HTML/CSS → PDF document compiler. |
| **`poppler-utils` (`pdftotext`, `pdfinfo`)** | Required *(installer can auto-install)* | Extracts text from your existing PDF CV during onboarding, enforces PDF page limits, checks ATS keyword readability, and verifies email presence (or anonymity for Civil Service). |
| **Telegram Bot Token (`@BotFather`)** | Optional *(Recommended)* | Gives you instant mobile Approval 1 / Approval 2 notifications and alerts whenever Pakkun pauses at a human-only CAPTCHA or MFA gate. The installer verifies your token and auto-detects your numeric Chat ID. Skip if you prefer OpenClaw Webchat / Control UI only. |
| **LaTeX (`latexmk`, `xelatex`, `biber` or TinyTeX)** | Optional | Only needed if you maintain a `.tex` CV or opt into the **Academic** track. |
| **GitHub CLI (`gh`)** | Optional | Only needed if you opt into the **GitHub Software Projects** index so Pakkun can pull repository descriptions, languages, releases, and README summaries into `projects/INDEX.md`. |

> [!IMPORTANT]
> **Human-Only Gates — CAPTCHAs, MFA & Keeping the Browser Accessible**
>
> Even the sharpest *ninken* pauses at a sealed gate and calls the team leader. **CAPTCHAs, anti-bot challenges ("verify you are human"), and MFA/email verification codes must always be completed by a human**—Pakkun will never attempt to solve or bypass them automatically.
>
> For this reason, **the browser must remain visible and accessible to you (`headless: false`, set automatically by the installer)**. Run Pakkun on a machine with a desktop display you can interact with (Linux desktop, macOS, or Windows with WSLg/Chrome)—or ensure you have GUI/remote-desktop access to that browser window. Whenever a portal triggers a CAPTCHA or MFA check, Pakkun pauses cleanly, sends you an alert, and waits for you to solve it in the open window before resuming the trail.

---

## What to Have Ready Before You Start

Gathering these items takes ~10 minutes and makes onboarding effortless:

1. **Your Current CV** (`.docx`, `.pdf`, `.tex`, or `.md`) — Pakkun will parse it directly using `cv_ingest.py` without inventing a single date or figure.
2. **A Narrative CV *(Optional, Highly Recommended)*** — A longer prose document (e.g., 3–10 pages or a brain-dump of your career history, projects, challenges, and results written in full sentences). Standard 2-page CVs compress away rich context; dropping a Narrative CV into `documents/source_material/` gives `memory_search` deep, authentic material to draw from when tailoring cover letters and competency answers, while `CV/` and `profile/` stay authoritative for exact dates and titles.
3. **Your Primary Job-Application Email** — Choose carefully: Pakkun locks `contact.email` with a SHA-256 fingerprint (`form_answers.lock.json`) so it can never be accidentally mistyped.
4. **A Dedicated Default Portal Password** — A strong password you're comfortable reusing across job application portals (Workday, Greenhouse, Lever, etc.), stored strictly in your OS keyring.
5. **API Keys** — Your chosen LLM provider key + an embeddings API key (Gemini or OpenAI) for semantic search.
6. **Telegram Bot Token *(if using Telegram)*** — Open Telegram, message `@BotFather`, run `/newbot`, and keep the HTTP API token handy.
7. **Basic Application Logistics** — Street address & postcode, phone number, LinkedIn/portfolio URLs, citizenship & right-to-work / visa sponsorship status for your target countries, notice period, and referee details (if ready).
8. **Links or Files for Public Work *(Optional but Powerful)*** — Any publicly available papers (`.bib` + PDFs), whitepapers, reports, portfolio pages, or GitHub repository names you want Pakkun to cite as evidence.
9. **3–5 Career Wins for Starter STAR Stories** — Think of 3–5 projects or moments you're proud of (leadership, complex problem-solving, stakeholder alignment, technical delivery). For each, jot down:
   - **S**ituation — What was the context or challenge?
   - **T**ask — What were you specifically responsible for?
   - **A**ction — What did *you* concretely do (methods, tools, decisions)?
   - **R**esult — What measurable outcome did it produce?
   *(Don't worry if you don't have them all polished yet—Pakkun will interview you for them and save new stories automatically whenever future vacancies need one.)*

---

## How the Holistic Two-Stage Onboarding Works

Instead of asking you to hand-edit dozens of config files, setup is split into two guided stages:

### Stage 1 — Guided Terminal Setup (`./install.sh`)

```bash
git clone https://github.com/mevalerio/Pakkun_robo_apply_for_jobs.git
cd Pakkun_robo_apply_for_jobs
./install.sh
```

The interactive wizard walks you through 6 short steps:
1. **Preflight & Bootstrap:** Detects your OS (Linux / macOS / WSL2), checks Chrome/Chromium, and offers to install `openclaw` and `poppler-utils` if missing.
2. **Identity & Source CV:** Captures your name, PDF file prefix (e.g. `JD`), locked email, home country, and optional path to your existing `.docx`/`.pdf`/`.tex` CV.
3. **Engine & Career Tracks:** Selects HTML/CSS→PDF (default) or LaTeX, paper size (`A4`/`Letter`), and optional modules (Academic, UK Civil Service, GitHub Projects).
4. **Messaging Channel:** Connects your Telegram bot (auto-detecting your Chat ID when you tap `/start`) or configures Webchat/Control UI.
5. **Models, Embeddings & Policy Guardrails:** Sets up your LLM/embeddings providers and lets you opt into (or keep conservative "ask me" defaults for) salary rules, standing consents, and demographic auto-fill.
6. **Workspace, Avatar & Smoke Test:** Scaffolds `~/.openclaw/workspace-pakkun_robo_apply` with `IDENTITY.md` and the Pakkun mascot avatar, backs up and patches `~/.openclaw/openclaw.json` with strict cross-session tool isolation, stores your default portal password in your OS keyring, and runs verification smoke checks.

### Stage 2 — Conversational Onboarding with Pakkun

1. Start or restart OpenClaw (`openclaw gateway restart`).
2. Open your Telegram bot (or OpenClaw Control UI) and send: **`Start onboarding`**.
3. **CV & Narrative CV Extraction:** Drop your `.docx`, `.pdf`, or `.tex` CV if you didn't pass it in Stage 1, plus any optional **Narrative CV** (extended career story in prose). Pakkun runs `cv_ingest.py`, extracts your real facts, populates your base CV template (`CV_html/` or `CV_latex/`), canonical `profile/` files, and initial `form_answers.json` entries, and saves your Narrative CV in `documents/source_material/` for semantic retrieval. *(If UK Civil Service is enabled, it also populates `procedures/civil_service/identifiers.txt` for name-blind protection.)*
4. **Quick Structured Interview:** In 2–3 compact batches, Pakkun asks for non-CV essentials (address, right-to-work by country, notice period, target roles, referees) and walks through 3–5 starter **STAR stories**, saving each into `profile/star/` with `star_examples.py`.
5. **Optional Public Work Indexing:** Add public reports/career narratives to `documents/source_material/`, papers to `CV_latex/own-bib.bib` + `papers/` (`python3 papers/build_index.py`), or GitHub repos to `projects/manifest.json` (`python3 projects/build_index.py`).
6. **Baseline Verification & Memory Index:** Pakkun compiles a sample CV PDF and sends it for your visual sign-off, indexes everything into OpenClaw semantic memory (`openclaw memory index --agent pakkun_robo_apply`), flips `onboarding.complete = true`, and is ready for your first job link!

---

## Day-to-Day Workflow After Onboarding

Once onboarded, applying for a role is simple:
1. **Send Pakkun a job link** on Telegram (or Webchat).
2. Pakkun checks `MEMORY.md` to ensure you haven't already applied, verifies locked emails, inspects the advert, detects the job's country, and searches your `profile/`, STAR stories, papers, and projects for matching proof.
3. **Approval 1:** Pakkun builds a tailored CV + cover letter and sends the PDFs with a requirements table and ATS keyword score. Ask for tweaks or reply `Approved`.
4. Pakkun logs in (or registers) on the portal, fills the form from `form_answers.json`, uploads the verified PDFs, and records every page with `form_record.py`. If a CAPTCHA, anti-bot check, or MFA prompt appears, Pakkun pauses and pings you to complete it in the visible browser window before continuing.
5. **Approval 2:** Before clicking Submit, Pakkun sends every recorded answer page by page. Nothing is ever submitted until you explicitly reply **`SUBMIT <job id>`**.
6. Pakkun submits, saves `submission.md`, and updates your searchable `MEMORY.md` application log.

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
