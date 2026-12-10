"""Tests for cv_ingest.py (.docx extraction) and portal_secrets.py (file fallback)."""

import os
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "installer"))
from renderer import scaffold_workspace


def create_synthetic_docx(path):
    doc_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
            xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <w:body>
    <w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Morgan Lee</w:t></w:r></w:p>
    <w:p><w:r><w:t>Senior Product Manager</w:t></w:r></w:p>
    <w:p><w:pPr><w:numPr><w:ilvl w:val="0"/></w:numPr></w:pPr><w:r><w:t>Grew retention by 18% across EMEA.</w:t></w:r></w:p>
    <w:p><w:hyperlink r:id="rId1"><w:r><w:t>LinkedIn</w:t></w:r></w:hyperlink></w:p>
    <w:tbl><w:tr><w:tc><w:p><w:r><w:t>Python</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>SQL</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
  </w:body>
</w:document>"""
    rels_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" Target="https://linkedin.com/in/morganlee" TargetMode="External"/>
</Relationships>"""
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", doc_xml)
        zf.writestr("word/_rels/document.xml.rels", rels_xml)


class TestCvIngestAndSecrets(unittest.TestCase):
    def test_docx_ingest(self):
        script = REPO_ROOT / "template" / "scripts" / "cv_ingest.py"
        with tempfile.TemporaryDirectory(prefix="jh_docx_") as tmp:
            docx_path = Path(tmp) / "sample_cv.docx"
            create_synthetic_docx(docx_path)
            res = subprocess.run([sys.executable, str(script), str(docx_path)], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, msg=res.stderr)
            self.assertIn("# Morgan Lee", res.stdout)
            self.assertIn("- Grew retention by 18% across EMEA.", res.stdout)
            self.assertIn("Python | SQL", res.stdout)
            self.assertIn("https://linkedin.com/in/morganlee", res.stdout)

    def test_portal_secrets_file_fallback_permissions(self):
        with tempfile.TemporaryDirectory(prefix="jh_sec_") as tmp:
            ws = Path(tmp) / "ws"
            cfg = {
                "schema_version": 1,
                "candidate": {"full_name": "Morgan Lee", "first_name": "Morgan", "file_prefix": "ML", "home_country": "UK"},
                "agent": {"id": "job_hunter", "workspace": str(ws), "openclaw_home": str(Path(tmp) / "oc")},
                "channel": {"type": "webchat", "telegram_account_id": "", "telegram_chat_id": ""},
                "documents": {"engine": "html", "page_size": "A4", "default_cv_max_pages": 2, "cover_letter_max_pages": 2, "chromium_bin": "auto"},
                "secrets": {"backend": "file", "service_name": "openclaw-test"},
                "features": {"academic": False, "civil_service": False, "github_projects": False, "github_username": ""},
                "policies": {"salary_mode": "ask", "salary_cap": None, "salary_target": None, "auto_demographics": False, "standing_consents": {}},
                "onboarding": {"complete": False, "source_cv_path": None},
            }
            scaffold_workspace(ws, cfg, "morgan.lee@example.com")

            r_set = subprocess.run(
                [sys.executable, str(ws / "portal_secrets.py"), "set", "default-portal-login", "--stdin"],
                cwd=ws, input="S3cr3tPass!\n", capture_output=True, text=True,
            )
            self.assertEqual(r_set.returncode, 0, msg=r_set.stderr)
            store = ws / ".credentials" / "portal_secrets.json"
            self.assertTrue(store.is_file())
            self.assertEqual(stat.S_IMODE(store.stat().st_mode), 0o600)

            r_get = subprocess.run(
                [sys.executable, str(ws / "portal_secrets.py"), "get", "default-portal-login"],
                cwd=ws, capture_output=True, text=True,
            )
            self.assertEqual(r_get.returncode, 0)
            self.assertEqual(r_get.stdout.strip(), "S3cr3tPass!")

            r_del = subprocess.run(
                [sys.executable, str(ws / "portal_secrets.py"), "delete", "default-portal-login"],
                cwd=ws, capture_output=True, text=True,
            )
            self.assertEqual(r_del.returncode, 0)
            r_miss = subprocess.run(
                [sys.executable, str(ws / "portal_secrets.py"), "get", "default-portal-login"],
                cwd=ws, capture_output=True, text=True,
            )
            self.assertNotEqual(r_miss.returncode, 0)


if __name__ == "__main__":
    unittest.main()
