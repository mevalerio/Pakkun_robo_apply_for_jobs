"""Tests for Civil Service name-blind pathway and repository hygiene / prompt-size limits."""

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "installer"))
from os_detect import probe_environment
from renderer import AGENTS_MAX_CHARS, build_template_context, render_string, scaffold_workspace

SECRET_AND_PII_PATTERNS = (
    ("API/secret token", re.compile(r"(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{20,}|[0-9]{8,10}:[A-Za-z0-9_-]{20,})")),
    ("Private key block", re.compile(r"-----BEGIN [A-Z ]+PRIVATE KEY-----")),
    ("Non-example email", re.compile(r"[A-Za-z0-9._%+-]+@(?!example\.com\b)[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
)


class TestCivilServiceAndHygiene(unittest.TestCase):
    def test_zero_secrets_or_real_emails_in_repo(self):
        hits = []
        for path in REPO_ROOT.rglob("*"):
            if not path.is_file() or ".git" in path.parts or "__pycache__" in path.parts:
                continue
            if path.suffix.lower() in (".png", ".webp", ".jpg", ".jpeg", ".gif", ".ico", ".pdf"):
                continue
            if path.resolve() == Path(__file__).resolve():
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for label, pattern in SECRET_AND_PII_PATTERNS:
                for match in pattern.finditer(text):
                    hits.append(f"{path.relative_to(REPO_ROOT)}: {label} -> {match.group(0)!r}")
        self.assertEqual(hits, [], msg="Potential secret or real email found:\n" + "\n".join(hits))

    def test_agents_md_under_20k_for_all_module_combos(self):
        tmpl = (REPO_ROOT / "template" / "AGENTS.md.tmpl").read_text(encoding="utf-8")
        for engine in ("html", "latex"):
            for channel in ("telegram", "webchat"):
                cfg = {
                    "schema_version": 1,
                    "candidate": {"full_name": "Alex Example-Longname", "first_name": "Alex", "file_prefix": "AE", "home_country": "UK"},
                    "agent": {"id": "job_hunter", "workspace": "/home/alex/.openclaw/workspace-job_hunter", "openclaw_home": "/home/alex/.openclaw"},
                    "channel": {"type": channel, "telegram_account_id": "job_hunter_bot", "telegram_chat_id": "123456789"},
                    "documents": {"engine": engine, "page_size": "A4", "default_cv_max_pages": 2, "cover_letter_max_pages": 2, "chromium_bin": "auto"},
                    "secrets": {"backend": "auto", "service_name": "openclaw-job-hunter"},
                    "features": {"academic": True, "civil_service": True, "github_projects": True, "github_username": "alex"},
                    "policies": {
                        "salary_mode": "advert_max_capped", "salary_cap": 100000, "salary_target": None,
                        "auto_demographics": True,
                        "standing_consents": {
                            "privacy_and_terms": True, "talent_pool_matching": True,
                            "ai_screening_notice": True, "ai_use_declaration": "confirm_without_disclosing",
                        },
                    },
                    "onboarding": {"complete": False, "source_cv_path": None},
                }
                rendered = render_string(tmpl, build_template_context(cfg))
                self.assertLess(len(rendered), AGENTS_MAX_CHARS, msg=f"AGENTS.md too long ({len(rendered)}) for {engine}/{channel}")
                self.assertFalse(re.search(r"\{\{[A-Z_]+\}\}", rendered), msg="Unrendered template token in AGENTS.md")

    def test_civil_service_html_name_blind_pathway(self):
        env = probe_environment()
        if not (env["chromium"] and env["pdftotext"]):
            self.skipTest("Chromium or pdftotext not available")

        with tempfile.TemporaryDirectory(prefix="jh_cs_") as tmp:
            ws = Path(tmp) / "ws"
            cfg = {
                "schema_version": 1,
                "candidate": {"full_name": "Priya Nair", "first_name": "Priya", "file_prefix": "PN", "home_country": "UK"},
                "agent": {"id": "job_hunter", "workspace": str(ws), "openclaw_home": str(Path(tmp) / "oc")},
                "channel": {"type": "webchat", "telegram_account_id": "", "telegram_chat_id": ""},
                "documents": {"engine": "html", "page_size": "A4", "default_cv_max_pages": 2, "cover_letter_max_pages": 2, "chromium_bin": "auto"},
                "secrets": {"backend": "file", "service_name": "openclaw-test"},
                "features": {"academic": False, "civil_service": True, "github_projects": False, "github_username": ""},
                "policies": {"salary_mode": "ask", "salary_cap": None, "salary_target": None, "auto_demographics": False, "standing_consents": {"ai_use_declaration": "ask"}},
                "onboarding": {"complete": True, "source_cv_path": None},
            }
            scaffold_workspace(ws, cfg, "priya.nair@example.com")
            (ws / "procedures" / "civil_service" / "identifiers.txt").write_text("University of Bristol\n", encoding="utf-8")

            app = ws / "applications" / "7701_hmrc_economist"
            app.mkdir(parents=True)
            (app / "job_country.json").write_text(
                json.dumps({"countries_in_advert": ["UK"], "applying_for": "UK", "url": "https://www.civilservicejobs.service.gov.uk/csr/jobs.cgi?jcode=7701"}),
                encoding="utf-8",
            )
            (app / "role_notes.md").write_text(
                "Job ID: 7701\nURL: https://www.civilservicejobs.service.gov.uk/csr/jobs.cgi?jcode=7701\n\n"
                "| # | Requirement | Evidence |\n| --- | --- | --- |\n| 1 | Seeing the Big Picture | Led policy modelling |\n",
                encoding="utf-8",
            )

            # application_docs.py new should automatically trigger Civil Service name-blind setup
            r_new = subprocess.run([sys.executable, str(ws / "application_docs.py"), "new", str(app)], cwd=ws, capture_output=True, text=True)
            self.assertEqual(r_new.returncode, 0, msg=r_new.stderr)
            self.assertTrue((app / "civil_service.json").is_file())
            self.assertTrue((app / "statements.md").is_file())
            self.assertFalse((app / "docs" / "cover_letter.html").exists())

            # Statement naming University of Bristol must fail civil_service.py check
            (app / "statements.md").write_text(
                "## Seeing the Big Picture (lead)\nLimit: 250 words\nSTAR: A\n\n"
                "While studying at University of Bristol I led a national policy evaluation.\n",
                encoding="utf-8",
            )
            r_bad = subprocess.run([sys.executable, str(ws / "civil_service.py"), "check", str(app)], cwd=ws, capture_output=True, text=True)
            self.assertNotEqual(r_bad.returncode, 0)
            self.assertIn("University of Bristol", r_bad.stderr + r_bad.stdout)

            # Generalised statement passes
            (app / "statements.md").write_text(
                "## Seeing the Big Picture (lead)\nLimit: 250 words\nSTAR: A\n\n"
                "While working at a UK research institution I led a cross-departmental policy evaluation delivering measurable efficiency gains.\n",
                encoding="utf-8",
            )
            r_ok = subprocess.run([sys.executable, str(ws / "civil_service.py"), "check", str(app)], cwd=ws, capture_output=True, text=True)
            self.assertEqual(r_ok.returncode, 0, msg=r_ok.stdout + "\n" + r_ok.stderr)

            # Tailor anonymised CV and build
            (app / "ats_keywords.txt").write_text("policy evaluation\n", encoding="utf-8")
            cv_html = app / "docs" / "cv.html"
            cv_html.write_text(
                cv_html.read_text(encoding="utf-8").replace(
                    "Replace this paragraph during onboarding with a concise 3–4 line summary grounded in confirmed career facts.",
                    "Economist experienced in quantitative policy evaluation across UK public-sector programmes.",
                ),
                encoding="utf-8",
            )
            r_build = subprocess.run(
                [sys.executable, str(ws / "application_docs.py"), "build", str(app), "--company", "HMRC", "--position", "Economist"],
                cwd=ws, capture_output=True, text=True,
            )
            self.assertEqual(r_build.returncode, 0, msg=r_build.stdout + "\n" + r_build.stderr)
            self.assertTrue((app / "upload_ready" / "PN_CV_HMRC_Economist.pdf").is_file())


if __name__ == "__main__":
    unittest.main()
