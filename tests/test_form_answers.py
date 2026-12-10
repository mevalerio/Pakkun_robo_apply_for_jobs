"""Tests for form_answers.py locking, dynamic country scoping, and form_record checks."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "installer"))
from renderer import scaffold_workspace


class TestFormAnswersAndCountry(unittest.TestCase):
    def _make_ws(self, tmp, home_country="DE"):
        ws = Path(tmp) / "ws"
        cfg = {
            "schema_version": 1,
            "candidate": {"full_name": "Samira Patel", "first_name": "Samira", "file_prefix": "SP", "home_country": home_country},
            "agent": {"id": "job_hunter", "workspace": str(ws), "openclaw_home": str(Path(tmp) / "oc")},
            "channel": {"type": "webchat", "telegram_account_id": "", "telegram_chat_id": ""},
            "documents": {"engine": "html", "page_size": "A4", "default_cv_max_pages": 2, "cover_letter_max_pages": 2, "chromium_bin": "auto"},
            "secrets": {"backend": "file", "service_name": "openclaw-test"},
            "features": {"academic": False, "civil_service": False, "github_projects": False, "github_username": ""},
            "policies": {"salary_mode": "ask", "salary_cap": None, "salary_target": None, "auto_demographics": False, "standing_consents": {}},
            "onboarding": {"complete": False, "source_cv_path": None},
        }
        scaffold_workspace(ws, cfg, "samira.patel@example.com")
        return ws

    def test_country_scoping_and_email_lock(self):
        with tempfile.TemporaryDirectory(prefix="jh_fa_") as tmp:
            ws = self._make_ws(tmp, home_country="DE")

            # Add Germany and US work answers
            subprocess.run(
                [sys.executable, str(ws / "form_answers.py"), "add", "de_work.right_to_work",
                 "--label", "Right to work in Germany", "--value", "Yes", "--source", "Candidate"],
                cwd=ws, check=True, capture_output=True,
            )
            subprocess.run(
                [sys.executable, str(ws / "form_answers.py"), "add", "de_work.sponsorship",
                 "--label", "Require visa sponsorship in Germany", "--value", "No", "--source", "Candidate"],
                cwd=ws, check=True, capture_output=True,
            )
            subprocess.run(
                [sys.executable, str(ws / "form_answers.py"), "add", "us_work.right_to_work",
                 "--label", "Authorized to work in the US", "--value", "No", "--source", "Candidate"],
                cwd=ws, check=True, capture_output=True,
            )

            # Lookup without --application must refuse right-to-work keys
            no_app = subprocess.run(
                [sys.executable, str(ws / "form_answers.py"), "search", "right to work"],
                cwd=ws, capture_output=True, text=True,
            )
            self.assertNotEqual(no_app.returncode, 0)

            # Record job country = DE
            app = ws / "applications" / "101_siemens_analyst"
            app.mkdir(parents=True)
            jc = subprocess.run(
                [sys.executable, str(ws / "job_country.py"), str(app), "--set", "Germany", "--source", "advert"],
                cwd=ws, capture_output=True, text=True,
            )
            self.assertEqual(jc.returncode, 0, msg=jc.stderr)
            self.assertEqual(json.loads((app / "job_country.json").read_text())["applying_for"], "DE")

            # Search scoped to DE returns only de_work.*
            scoped = subprocess.run(
                [sys.executable, str(ws / "form_answers.py"), "search", "right to work", "--application", str(app)],
                cwd=ws, capture_output=True, text=True,
            )
            self.assertEqual(scoped.returncode, 0, msg=scoped.stderr)
            self.assertIn("de_work.right_to_work", scoped.stdout)
            self.assertNotIn("us_work.right_to_work", scoped.stdout)

            # Dynamic contradiction check in form_record.py
            sys.path.insert(0, str(ws))
            try:
                import importlib
                for mod in ("config", "approval", "form_record"):
                    sys.modules.pop(mod, None)
                import form_record
                warns = form_record.right_to_work_warnings(
                    app, [("", "Do you require visa sponsorship?", "Yes", True)]
                )
                self.assertTrue(warns and "contradicts the DE answer" in warns[0])
            finally:
                sys.path.remove(str(ws))

            # Attempting to correct locked contact.email must be refused
            ref = subprocess.run(
                [sys.executable, str(ws / "form_answers.py"), "correct", "contact.email",
                 "--value", "evil@example.com", "--reason", "test"],
                cwd=ws, capture_output=True, text=True,
            )
            self.assertNotEqual(ref.returncode, 0)
            self.assertIn("locked", (ref.stderr + ref.stdout).lower())

            # Tampering with form_answers.json directly must trigger LOCKED VALUE PROBLEM
            fa_path = ws / "form_answers.json"
            data = json.loads(fa_path.read_text(encoding="utf-8"))
            data["answers"]["contact.email"]["value"] = "tampered@example.com"
            fa_path.write_text(json.dumps(data), encoding="utf-8")
            tamper = subprocess.run(
                [sys.executable, str(ws / "form_answers.py"), "verify"],
                cwd=ws, capture_output=True, text=True,
            )
            self.assertNotEqual(tamper.returncode, 0)
            self.assertIn("LOCKED VALUE PROBLEM", tamper.stderr + tamper.stdout)


if __name__ == "__main__":
    unittest.main()
