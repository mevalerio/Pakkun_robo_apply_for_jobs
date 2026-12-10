#!/usr/bin/env python3
"""Zero-dependency CV extractor for Stage-2 onboarding (.docx, .pdf, .tex, .md, .txt).

Converts a candidate's existing CV into clean plain text / markdown so the
Job Hunter agent can inspect it accurately and populate CV_html/ (or CV_latex/),
profile/, and form_answers.json without inventing any facts.

Usage:
    python3 cv_ingest.py /path/to/resume.docx
    python3 cv_ingest.py /path/to/resume.pdf --out documents/source_material/extracted_cv.md
"""

import argparse
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def fail(message):
    sys.exit(f"STOP: {message}")


def extract_docx(path):
    """Extract paragraphs, headings, tables, and hyperlinks from a .docx using Python stdlib."""
    if not zipfile.is_zipfile(path):
        fail(f"{path} is not a valid .docx archive.")

    lines = []
    links = []
    with zipfile.ZipFile(path, "r") as zf:
        # Read relationship targets so hyperlinks can be listed.
        rels = {}
        rels_name = "word/_rels/document.xml.rels"
        if rels_name in zf.namelist():
            rels_root = ET.fromstring(zf.read(rels_name))
            for rel in rels_root:
                rid = rel.attrib.get("Id")
                target = rel.attrib.get("Target")
                if rid and target and target.startswith(("http://", "https://", "mailto:")):
                    rels[rid] = target

        if "word/document.xml" not in zf.namelist():
            fail(f"{path} has no word/document.xml.")
        doc_root = ET.fromstring(zf.read("word/document.xml"))

        def paragraph_text(p_el):
            parts = []
            for elem in p_el.iter():
                if elem.tag == f"{W_NS}t" and elem.text:
                    parts.append(elem.text)
                elif elem.tag == f"{W_NS}tab":
                    parts.append("\t")
                elif elem.tag == f"{W_NS}br":
                    parts.append("\n")
                elif elem.tag == f"{W_NS}hyperlink":
                    rid = elem.attrib.get(f"{R_NS}id")
                    if rid and rid in rels and rels[rid] not in links:
                        links.append(rels[rid])
            return re.sub(r"[ \t]+", " ", "".join(parts)).strip()

        body = doc_root.find(f"{W_NS}body")
        if body is None:
            return ""

        for child in body:
            if child.tag == f"{W_NS}p":
                text = paragraph_text(child)
                if not text:
                    continue
                p_style = child.find(f"{W_NS}pPr/{W_NS}pStyle")
                style_val = (p_style.attrib.get(f"{W_NS}val", "") if p_style is not None else "").lower()
                is_list = child.find(f"{W_NS}pPr/{W_NS}numPr") is not None
                if "heading1" in style_val or style_val == "title":
                    lines.append(f"\n# {text}")
                elif "heading2" in style_val or "heading3" in style_val:
                    lines.append(f"\n## {text}")
                elif is_list:
                    lines.append(f"- {text}")
                else:
                    lines.append(text)
            elif child.tag == f"{W_NS}tbl":
                for row in child.findall(f".//{W_NS}tr"):
                    cells = []
                    for cell in row.findall(f"{W_NS}tc"):
                        cell_parts = [paragraph_text(p) for p in cell.findall(f".//{W_NS}p")]
                        cell_text = " / ".join(t for t in cell_parts if t)
                        if cell_text:
                            cells.append(cell_text)
                    if cells:
                        lines.append(" | ".join(cells))

    output = "\n".join(lines).strip()
    if links:
        output += "\n\n## Extracted Links\n" + "\n".join(f"- {url}" for url in links)
    return output + "\n"


def extract_pdf(path):
    """Extract text from a PDF via pdftotext (poppler-utils)."""
    pdftotext = shutil.which("pdftotext")
    if not pdftotext:
        fail(
            "pdftotext is required to extract PDF CVs. Install poppler-utils "
            "(Linux/WSL: `sudo apt install poppler-utils`, macOS: `brew install poppler`)."
        )
    res = subprocess.run(
        [pdftotext, "-layout", str(path), "-"],
        capture_output=True, text=True,
    )
    if res.returncode != 0:
        fail(f"pdftotext failed on {path}: {(res.stderr or res.stdout).strip()}")
    text = res.stdout.strip()
    if not text:
        fail(f"{path} produced no extractable text (it may be a scanned image PDF).")
    return text + "\n"


def extract_cv(path):
    path = Path(path)
    if not path.is_file():
        fail(f"{path} does not exist.")
    suffix = path.suffix.lower()
    if suffix == ".docx":
        return extract_docx(path)
    if suffix == ".pdf":
        return extract_pdf(path)
    if suffix in (".tex", ".md", ".txt", ".html", ".htm"):
        return path.read_text(encoding="utf-8", errors="replace")
    fail(f"unsupported CV format '{suffix}'. Supported: .docx, .pdf, .tex, .md, .txt, .html.")


def main():
    parser = argparse.ArgumentParser(description="Extract plain text/markdown from a candidate's CV.")
    parser.add_argument("cv_path", help="path to .docx, .pdf, .tex, .md, or .txt CV")
    parser.add_argument("--out", help="optional output file path (prints to stdout if omitted)")
    args = parser.parse_args()

    extracted = extract_cv(args.cv_path)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(extracted, encoding="utf-8")
        print(f"EXTRACTED {len(extracted)} chars from {args.cv_path} -> {out_path}")
    else:
        print(extracted)


if __name__ == "__main__":
    main()
