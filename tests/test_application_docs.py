"""Tests for dual-engine application_docs.py (HTML->PDF & LaTeX) and approval.py."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "installer"))
from os_detect import probe_environment
from renderer import scaffold_workspace


def build_sandbox_workspace(tmp, engine="html"):
    ws = Path(tmp) / "ws"
    cfg = {
        "schema_version": 1,
        "candidate": {"full_name": "Jordan Taylor", "first_name": "Jordan", "file_prefix": "JT", "home_country": "UK"},
        "agent": {"id": "job_hunter", "workspace": str(ws), "openclaw_home": str(Path(tmp) / "oc")},
        "channel": {"type": "webchat", "telegram_account_id": "", "telegram_chat_id": ""},
        "documents": {
            "engine": engine, "page_size": "A4", "default_cv_max_pages": 2,
            "cover_letter_max_pages": 2, "chromium_bin": "auto",
        },
        "secrets": {"backend": "file", "service_name": "openclaw-test"},
        "features": {"academic": False, "civil_service": False, "github_projects": False, "github_username": ""},
        "policies": {
            "salary_mode": "ask", "salary_cap": None, "salary_target": None,
            "auto_demographics": False,
            "standing_consents": {"privacy_and_terms": False, "talent_pool_matching": False, "ai_screening_notice": False, "ai_use_declaration": "ask"},
        },
        "onboarding": {"complete": True, "source_cv_path": None},
    }
    scaffold_workspace(ws, cfg, "jordan.taylor@example.com")
    # Add phone & location to form_answers.json
    subprocess.run(
        [sys.executable, str(ws / "form_answers.py"), "add", "contact.phone",
         "--label", "Phone", "--value", "+44 7700 900123", "--source", "Test"],
        cwd=ws, check=True, capture_output=True,
    )
    subprocess.run(
        [sys.executable, str(ws / "form_answers.py"), "add", "contact.location",
         "--label", "Location", "--value", "Manchester, UK", "--source", "Test"],
        cwd=ws, check=True, capture_output=True,
    )
    return ws


class TestApplicationDocs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = probe_environment()

    def test_html_build_quality_gates_and_approval(self):
        if not (self.env["chromium"] and self.env["pdftotext"]):
            self.skipTest("Chromium or pdftotext not available")

        with tempfile.TemporaryDirectory(prefix="jh_docs_html_") as tmp:
            ws = build_sandbox_workspace(tmp, engine="html")
            app = ws / "applications" / "9001_acme_data-analyst"
            app.mkdir(parents=True)
            (app / "role_notes.md").write_text(
                "Job ID: 9001\n\n| # | Requirement | Evidence |\n| --- | --- | --- |\n"
                "| 1 | SQL and Python analytics | Built automated KPI pipelines in Python and SQL |\n",
                encoding="utf-8",
            )

            # 1. new
            res = subprocess.run([sys.executable, str(ws / "application_docs.py"), "new", str(app)], cwd=ws, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, msg=res.stderr)
            (app / "ats_keywords.txt").write_text("Python\nSQL\nKPI pipelines\n", encoding="utf-8")

            # 2. Must fail while cover letter still has <<...>> placeholders
            fail_ph = subprocess.run(
                [sys.executable, str(ws / "application_docs.py"), "build", str(app), "--company", "Acme", "--position", "Data Analyst"],
                cwd=ws, capture_output=True, text=True,
            )
            self.assertNotEqual(fail_ph.returncode, 0)
            self.assertIn("placeholder", (fail_ph.stderr + fail_ph.stdout).lower())

            # 3. Replace cover letter with gap-admitting disclaimer -> must fail
            cl = app / "docs" / "cover_letter.html"
            cl.write_text(
                cl.read_text(encoding="utf-8")
                .replace("&lt;&lt;", "").replace("&gt;&gt;", "")
                .replace("Opening paragraph:", "I have not worked in fintech before, however"),
                encoding="utf-8",
            )
            cv = app / "docs" / "cv.html"
            cv.write_text(
                cv.read_text(encoding="utf-8").replace(
                    "Replace this paragraph during onboarding with a concise 3–4 line summary grounded in confirmed career facts.",
                    "Analytics specialist building Python and SQL KPI pipelines across commercial teams.",
                ),
                encoding="utf-8",
            )
            fail_disc = subprocess.run(
                [sys.executable, str(ws / "application_docs.py"), "build", str(app), "--company", "Acme", "--position", "Data Analyst"],
                cwd=ws, capture_output=True, text=True,
            )
            self.assertNotEqual(fail_disc.returncode, 0)
            self.assertIn("disclaimer", (fail_disc.stderr + fail_disc.stdout).lower())

            # 4. Fix cover letter cleanly -> build succeeds
            cl.write_text(
                cl.read_text(encoding="utf-8").replace("I have not worked in fintech before, however", "Delivered Python and SQL KPI pipelines."),
                encoding="utf-8",
            )
            ok = subprocess.run(
                [sys.executable, str(ws / "application_docs.py"), "build", str(app), "--company", "Acme", "--position", "Data Analyst"],
                cwd=ws, capture_output=True, text=True,
            )
            self.assertEqual(ok.returncode, 0, msg=ok.stdout + "\n" + ok.stderr)
            self.assertIn("CV covers 3 of 3 keywords", ok.stdout)
            self.assertTrue((app / "upload_ready" / "JT_CV_Acme_Data-Analyst.pdf").is_file())
            self.assertTrue((app / "upload_ready" / "JT_Cover_Letter_Acme_Data-Analyst.pdf").is_file())
            self.assertTrue((app / "upload_ready" / "JT_Cover_Letter_Acme_Data-Analyst.txt").is_file())

            # 5. Approval 1 succeeds
            ap1 = subprocess.run([sys.executable, str(ws / "approval.py"), "documents", str(app)], cwd=ws, capture_output=True, text=True)
            self.assertEqual(ap1.returncode, 0, msg=ap1.stdout + "\n" + ap1.stderr)
            self.assertIn("APPROVAL 1 of 2", ap1.stdout)
            self.assertIn("JT_CV_Acme_Data-Analyst.pdf", ap1.stdout)

            # 6. Once submission.md exists, approval.py check refuses resubmission
            (app / "submission.md").write_text("Job ID: 9001\nSubmitted: 2026-12-10\n", encoding="utf-8")
            ap_ref = subprocess.run([sys.executable, str(ws / "approval.py"), "check", str(app)], cwd=ws, capture_output=True, text=True)
            self.assertNotEqual(ap_ref.returncode, 0)
            self.assertIn("already submitted", (ap_ref.stderr + ap_ref.stdout).lower())

    def test_latex_build_when_available(self):
        if not (self.env["latexmk"] and self.env["xelatex"] and self.env["pdftotext"]):
            self.skipTest("LaTeX toolchain or pdftotext not available")

        with tempfile.TemporaryDirectory(prefix="jh_docs_latex_") as tmp:
            ws = build_sandbox_workspace(tmp, engine="latex")
            app = ws / "applications" / "9002_beta_engineer"
            app.mkdir(parents=True)
            subprocess.run([sys.executable, str(ws / "application_docs.py"), "new", str(app)], cwd=ws, check=True, capture_output=True)
            (app / "ats_keywords.txt").write_text("Distributed Systems\nPython\n", encoding="utf-8")
            (app / "latex" / "employment.tex").write_text(
                "\\section*{Experience}\n\\textbf{Senior Engineer} --- Beta Labs \\hfill 2022 -- Present\n"
                "\\begin{itemize}\\item Built Distributed Systems in Python.\\end{itemize}\n",
                encoding="utf-8",
            )
            (app / "latex" / "tech_skills.tex").write_text(
                "\\section*{Technical Skills}\n\\textbf{Core:} Python, Distributed Systems, Linux.\n",
                encoding="utf-8",
            )
            (app / "latex" / "cover_letter.tex").unlink()

            ok = subprocess.run(
                [sys.executable, str(ws / "application_docs.py"), "build", str(app), "--company", "Beta", "--position", "Engineer"],
                cwd=ws, capture_output=True, text=True,
            )
            self.assertEqual(ok.returncode, 0, msg=ok.stdout + "\n" + ok.stderr)
            self.assertTrue((app / "upload_ready" / "JT_CV_Beta_Engineer.pdf").is_file())
            self.assertIn("CV covers 2 of 2 keywords", ok.stdout)


if __name__ == "__main__":
    unittest.main()
