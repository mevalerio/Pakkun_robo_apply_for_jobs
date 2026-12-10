#!/usr/bin/env python3
"""Create and build the tailored CV and cover letter for one application.

Supports two document engines (configured in config.json -> documents.engine,
or overridden with --engine html|latex):

  - html  (default): zero-LaTeX HTML/CSS templates rendered to ATS-friendly
          PDF via headless Chromium/Chrome (--print-to-pdf).
  - latex: modular LaTeX templates compiled with latexmk + xelatex (and biber
          when academic bibliography is active).

Both engines share the exact same CLI and quality gates:
    python3 application_docs.py new   applications/<folder> [--academic]
    python3 application_docs.py build applications/<folder> \
        --company "Acme Corp" --position "Senior Analyst"

Outputs written to applications/<folder>/upload_ready/:
    <PREFIX>_CV_<Company>_<Position>.pdf
    <PREFIX>_Cover_Letter_<Company>_<Position>.pdf
    <PREFIX>_Cover_Letter_<Company>_<Position>.txt  (for paste boxes)

Academic posts (--academic): unlimited CV pages, plus research & teaching
statements. Name-blind posts (--anonymous or Civil Service): rejects direct
candidate identifiers instead of requiring the contact email.
"""

import argparse
import html as html_mod
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from approval import refuse_if_submitted
from config import (
    WORKSPACE,
    candidate_first_name,
    candidate_full_name,
    channel_phrase,
    doc_engine,
    file_prefix,
    load_config,
)

try:
    import civil_service
except ImportError:
    civil_service = None

BASE_HTML_DIR = WORKSPACE / "CV_html"
BASE_LATEX_DIR = WORKSPACE / "CV_latex"
ANSWERS_FILE = WORKSPACE / "form_answers.json"

UNCONFIRMED_MARK = "[CONFIRM"
PLACEHOLDER_MARK = "<<"

# Chat (Markdown) formatting that LaTeX or HTML would print literally.
MARKDOWN_MARKS = (
    (re.compile(r"\*\*|__"), "Markdown bold (** or __)", r"\textbf{...} or <strong>...</strong>"),
    (re.compile(r"^\s*#{1,6}\s"), "a Markdown heading (#)", r"\section{...} or <h2>...</h2>"),
    (re.compile(r"^\s*[-*]\s"), "a Markdown bullet (- or *)", r"\item or <li>...</li>"),
    (re.compile(r"\[[^\]]*\]\(https?://"), "a Markdown link [text](url)", r"\href{url}{text} or <a href>"),
)

DISCLAIMER_PATTERNS = (
    re.compile(r"\bI have not (?:worked|led|used|managed|held|had)\b[^.\n]*", re.IGNORECASE),
    re.compile(r"\bI do not have (?:experience|direct|hands-on|expertise)\b[^.\n]*", re.IGNORECASE),
    re.compile(r"\b(?:rather|without) (?:than )?claiming\b[^.\n]*", re.IGNORECASE),
    re.compile(r"\bwhile being clear that I have not\b[^.\n]*", re.IGNORECASE),
    re.compile(r"\bI lack\b[^.\n]*", re.IGNORECASE),
)

LATEX_BUILD_LEFTOVERS = (
    ".aux", ".bbl", ".bcf", ".blg", ".fdb_latexmk", ".fls", ".log",
    ".out", ".run.xml", ".xdv", ".synctex.gz",
)

STATEMENT_TEMPLATES = {
    "research_statement.tex": "research_statement_template.tex",
    "teaching_statement.tex": "teaching_statement_template.tex",
}

MUST_BE_TAILORED_LATEX = ("employment.tex", "tech_skills.tex")


def fail(message):
    sys.exit(f"STOP: {message}")


def find_disclaimers(text):
    """Return matched self-disqualifying gap-admitting phrases in text."""
    hits = []
    for pattern in DISCLAIMER_PATTERNS:
        for match in pattern.finditer(text):
            snippet = match.group(0).strip()
            if len(snippet) > 120:
                snippet = snippet[:117] + "..."
            hits.append(snippet)
    return hits


def stored_answer(key, default=""):
    if not ANSWERS_FILE.exists():
        return default
    answers = json.loads(ANSWERS_FILE.read_text(encoding="utf-8")).get("answers", {})
    entry = answers.get(key)
    return entry["value"] if entry else default


def confirmed_email():
    email = stored_answer("contact.email")
    if not email:
        fail("contact.email is missing from form_answers.json. Complete onboarding or add it first.")
    return email


def without_scheme(url):
    return re.sub(r"^https?://(www\.)?", "", url or "").rstrip("/")


def contact_values(cfg=None, escape_html=False):
    """Contact details for document headers, drawn from config.json & form_answers.json."""
    cfg = cfg or load_config()
    linkedin = stored_answer("links.linkedin")
    website = stored_answer("links.website")
    orcid = stored_answer("links.orcid")
    raw = {
        "@FULL_NAME@": stored_answer("contact.full_name") or candidate_full_name(cfg),
        "@EMAIL@": stored_answer("contact.email"),
        "@PHONE@": stored_answer("contact.phone"),
        "@LOCATION@": stored_answer("contact.location"),
        "@LINKEDIN_URL@": linkedin,
        "@LINKEDIN_TEXT@": without_scheme(linkedin),
        "@WEBSITE_URL@": website,
        "@WEBSITE_TEXT@": without_scheme(website),
        "@ORCID@": orcid,
    }
    if escape_html:
        return {k: html_mod.escape(v, quote=True) for k, v in raw.items()}
    return raw


def fill_contact_values(text, cfg=None, escape_html=False):
    values = contact_values(cfg, escape_html=escape_html)
    for placeholder, value in values.items():
        text = text.replace(placeholder, value)
    # Clean up optional HTML contact spans whose URL/text was empty.
    if escape_html:
        text = re.sub(r'<span class="opt-contact">\s*<a href="">[^<]*</a>\s*</span>', "", text)
        text = re.sub(r'<span class="opt-contact">\s*</span>', "", text)
    return text


def file_name_part(text):
    words = re.findall(r"[A-Za-z0-9]+", text)
    if not words:
        fail(f"'{text}' has no letters or digits to build a file name from.")
    return "-".join(words)


def resolve_engine(folder=None, override=None, academic=False, cfg=None):
    cfg = cfg or load_config()
    if override:
        return override
    if academic:
        return "latex"
    if folder:
        if (folder / "latex" / "cv.tex").exists():
            return "latex"
        if (folder / "docs" / "cv.html").exists():
            return "html"
    return doc_engine(cfg)


# ---------------------------------------------------------------- new

def new_html(folder, cfg):
    docs_dir = folder / "docs"
    if docs_dir.exists():
        fail(f"{docs_dir} already exists. Edit the files there; do not start again.")
    if not BASE_HTML_DIR.is_dir():
        fail(f"{BASE_HTML_DIR} not found.")
    folder.mkdir(parents=True, exist_ok=True)
    docs_dir.mkdir()
    page_size = cfg["documents"].get("page_size", "A4")
    for source in sorted(BASE_HTML_DIR.iterdir()):
        if not source.is_file():
            continue
        text = source.read_text(encoding="utf-8")
        if source.suffix == ".css":
            text = text.replace("@PAGE_SIZE@", page_size)
        elif source.suffix == ".html":
            text = fill_contact_values(text, cfg, escape_html=True)
        (docs_dir / source.name).write_text(text, encoding="utf-8")
    return docs_dir


def new_latex(folder, academic, cfg):
    latex_dir = folder / "latex"
    if latex_dir.exists():
        fail(f"{latex_dir} already exists. Edit the files there; do not start again.")
    if not BASE_LATEX_DIR.is_dir():
        fail(f"{BASE_LATEX_DIR} not found.")
    folder.mkdir(parents=True, exist_ok=True)
    latex_dir.mkdir()
    for source in sorted(BASE_LATEX_DIR.iterdir()):
        if source.is_file() and not source.name.endswith("_template.tex"):
            target_name = "cv.tex" if source.name == "cv-llt.tex" else source.name
            text = source.read_text(encoding="utf-8")
            if source.suffix == ".tex":
                text = fill_contact_values(text, cfg, escape_html=False)
            (latex_dir / target_name).write_text(text, encoding="utf-8")
    cover_src = BASE_LATEX_DIR / "cover_letter_template.tex"
    if cover_src.exists():
        letter = fill_contact_values(cover_src.read_text(encoding="utf-8"), cfg, escape_html=False)
        (latex_dir / "cover_letter.tex").write_text(letter, encoding="utf-8")
    if academic:
        for doc_name, tmpl_name in STATEMENT_TEMPLATES.items():
            tmpl_path = BASE_LATEX_DIR / tmpl_name
            if not tmpl_path.exists():
                fail(f"{tmpl_path} not found. Enable the Academic module to build academic statements.")
            text = fill_contact_values(tmpl_path.read_text(encoding="utf-8"), cfg, escape_html=False)
            (latex_dir / doc_name).write_text(text, encoding="utf-8")
    return latex_dir


def command_new(args):
    cfg = load_config()
    folder = Path(args.folder).resolve()
    refuse_if_submitted(folder)
    engine = resolve_engine(override=args.engine, academic=args.academic, cfg=cfg)
    if engine == "html":
        if args.academic:
            fail("--academic requires the LaTeX engine (--engine latex).")
        src_dir = new_html(folder, cfg)
    else:
        src_dir = new_latex(folder, args.academic, cfg)

    keywords_file = folder / "ats_keywords.txt"
    if not keywords_file.exists():
        keywords_file.write_text(
            "# One keyword or phrase per line, copied exactly from the job advert.\n"
            "# Lines starting with # are ignored.\n",
            encoding="utf-8",
        )
    print(f"Created {src_dir} (engine={engine}; tailor the CV and cover letter for this vacancy)")
    print(f"Created {keywords_file} (fill it from the advert)")
    print("Read procedures/documents.md before writing the documents.")
    if civil_service:
        civil_service.after_new(folder)


# -------------------------------------------------------------- compilers

def find_chromium(cfg=None):
    cfg = cfg or load_config()
    configured = cfg["documents"].get("chromium_bin", "auto")
    if configured and configured != "auto":
        found = shutil.which(configured) or (configured if Path(configured).is_file() else None)
        if found:
            return found
        fail(f"configured chromium_bin '{configured}' not found.")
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
    # Also check Playwright / OpenClaw cached Chromium binaries
    for base in (Path.home() / ".cache" / "ms-playwright", Path.home() / ".openclaw" / "browser"):
        if base.is_dir():
            for name in ("chrome", "chromium", "headless_shell"):
                hits = sorted(base.rglob(name))
                for hit in hits:
                    if hit.is_file() and os.access(hit, os.X_OK):
                        return str(hit)
    fail(
        "no Chromium/Chrome binary found for HTML->PDF rendering. Install Google Chrome or Chromium, "
        "or set documents.chromium_bin in config.json."
    )


def compile_html(docs_dir, html_file, cfg=None):
    chrome = find_chromium(cfg)
    src = (docs_dir / html_file).resolve()
    pdf = src.with_suffix(".pdf")
    if pdf.exists():
        pdf.unlink()
    cmd = [
        chrome,
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--no-pdf-header-footer",
        f"--print-to-pdf={pdf}",
        src.as_uri(),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
    if result.returncode != 0 or not pdf.exists() or pdf.stat().st_size == 0:
        # Retry with legacy --headless in case of older Chromium builds
        cmd[1] = "--headless"
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
    if result.returncode != 0 or not pdf.exists() or pdf.stat().st_size == 0:
        fail(f"Chromium could not render {html_file} to PDF:\n{(result.stderr or result.stdout)[-600:]}")
    return pdf


def compile_tex(latex_dir, main_file):
    env = dict(os.environ, PATH=f"{Path.home() / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}")
    if not shutil.which("latexmk", path=env["PATH"]):
        fail("latexmk not found in PATH. Install TeX Live / TinyTeX / MacTeX, or switch documents.engine to 'html'.")
    result = subprocess.run(
        ["latexmk", "-g", "-xelatex", "-interaction=nonstopmode", "-halt-on-error", main_file],
        cwd=latex_dir, capture_output=True, text=True, env=env,
    )
    if result.returncode != 0:
        errors = [line for line in result.stdout.splitlines() if line.startswith("!")]
        detail = "\n".join(errors[:5]) or result.stdout[-800:]
        fail(f"LaTeX could not compile {main_file}:\n{detail}\nFull log: {latex_dir / (Path(main_file).stem + '.log')}")
    return latex_dir / (Path(main_file).stem + ".pdf")


# -------------------------------------------------------------- PDF helpers

def pdf_text(pdf_path):
    if not shutil.which("pdftotext"):
        fail("pdftotext not found. Install poppler-utils (Linux/WSL) or poppler (macOS).")
    return subprocess.run(
        ["pdftotext", "-layout", str(pdf_path), "-"],
        capture_output=True, text=True, check=True,
    ).stdout


def pdf_pages(pdf_path):
    if not shutil.which("pdfinfo"):
        # Fallback: count /Type /Page tokens roughly in PDF binary if pdfinfo missing
        raw = Path(pdf_path).read_bytes()
        return len(re.findall(rb"/Type\s*/Page\b", raw))
    output = subprocess.run(
        ["pdfinfo", str(pdf_path)], capture_output=True, text=True, check=True
    ).stdout
    match = re.search(r"^Pages:\s+(\d+)", output, re.MULTILINE)
    return int(match.group(1)) if match else 0


def section_titles_html(docs_dir):
    titles = set()
    cv_file = docs_dir / "cv.html"
    if cv_file.exists():
        text = cv_file.read_text(encoding="utf-8")
        for m in re.findall(r"<h2[^>]*>(.*?)</h2>", text, re.IGNORECASE | re.DOTALL):
            clean = re.sub(r"<[^>]+>", "", m).strip()
            if clean:
                titles.add(clean)
    return titles


def section_titles_latex(latex_dir):
    titles = set()
    for tex_file in latex_dir.glob("*.tex"):
        text = tex_file.read_text(encoding="utf-8")
        titles.update(re.findall(r"\\section\*?\{([^}]+)\}", text))
        titles.update(re.findall(r"\\begin\{rubric\}\{([^}]+)\}", text))
        titles.update(re.findall(r"\\makerubrichead\{([^}]+)\}", text))
    return {re.sub(r"\\[a-z]+|[{}\\]", "", title).strip() for title in titles}


def sections_per_page(pdf_path, titles, pages):
    if not shutil.which("pdftotext"):
        return f"  ({pages} pages)"
    lines = []
    lower_titles = {t.lower(): t for t in titles}
    for page in range(1, pages + 1):
        text = subprocess.run(
            ["pdftotext", "-f", str(page), "-l", str(page), str(pdf_path), "-"],
            capture_output=True, text=True, check=True,
        ).stdout
        found = []
        for line in text.splitlines():
            s = line.strip()
            if s.lower() in lower_titles and lower_titles[s.lower()] not in found:
                found.append(lower_titles[s.lower()])
        lines.append(f"  page {page}: {', '.join(found) if found else '(continued)'}")
    return "\n".join(lines)


def normalise(text):
    text = re.sub(r"-\s*\n\s*", "", text)
    return re.sub(r"\s+", " ", text).lower()


def read_keywords(folder):
    keywords_file = folder / "ats_keywords.txt"
    if not keywords_file.exists():
        fail(f"{keywords_file} is missing. List the advert's keywords there first.")
    lines = keywords_file.read_text(encoding="utf-8").splitlines()
    keywords = [line.strip() for line in lines if line.strip() and not line.startswith("#")]
    if not keywords:
        fail(f"{keywords_file} is empty. Copy the advert's keywords and phrases into it.")
    return keywords


# -------------------------------------------------------------- quality gates

def same_text(first, second):
    return re.sub(r"\s+", " ", first).strip() == re.sub(r"\s+", " ", second).strip()


def check_tailored_html(docs_dir, cfg):
    base_cv = BASE_HTML_DIR / "cv.html"
    cur_cv = docs_dir / "cv.html"
    if base_cv.exists() and cur_cv.exists():
        filled_base = fill_contact_values(base_cv.read_text(encoding="utf-8"), cfg, escape_html=True)
        if same_text(cur_cv.read_text(encoding="utf-8"), filled_base):
            fail(
                "docs/cv.html still matches the base CV word for word. Tailor the summary, "
                "experience bullets, and skills for this vacancy before building."
            )


def check_tailored_latex(latex_dir, academic=False):
    cv_source = (latex_dir / "cv.tex").read_text(encoding="utf-8")
    active = set(re.findall(r"^\s*\\(?:input|makerubric)\{([^}]+)\}", cv_source, re.MULTILINE))
    untouched = []
    for section in sorted(active):
        fname = section if section.endswith(".tex") else f"{section}.tex"
        tailored, base = latex_dir / fname, BASE_LATEX_DIR / fname
        if tailored.exists() and base.exists() and same_text(
            tailored.read_text(encoding="utf-8"), base.read_text(encoding="utf-8")
        ):
            untouched.append(fname)
    must_fix = [] if academic else [name for name in untouched if name in MUST_BE_TAILORED_LATEX]
    if must_fix:
        fail(
            f"{', '.join(must_fix)} still match the base CV word for word. Rewrite them "
            "for this vacancy before building."
        )
    for name in untouched:
        print(f"NOTE: {name} is unchanged from the base CV. Fine only if it already fits this vacancy.")


def strip_html_comments(text):
    return re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)


def check_ready_to_build(src_dir, engine, cfg=None):
    """Refuse unconfirmed marks, placeholders, Markdown leakage, and gap-admitting disclaimers."""
    who = candidate_first_name(cfg)
    where = channel_phrase(cfg)
    glob_pattern = "*.html" if engine == "html" else "*.tex"
    for src_file in sorted(src_dir.glob(glob_pattern)):
        raw = src_file.read_text(encoding="utf-8")
        if engine == "html":
            raw = strip_html_comments(raw)
        for number, line in enumerate(raw.splitlines(), 1):
            if engine == "latex" and line.lstrip().startswith("%"):
                continue
            if UNCONFIRMED_MARK in line:
                fail(
                    f"{src_file.name} line {number} has {UNCONFIRMED_MARK}...]. Unconfirmed text never "
                    f"goes into a document: ask {who} {where}, wait for confirmation, and write only confirmed facts."
                )
            if PLACEHOLDER_MARK in line or "&lt;&lt;" in line:
                fail(f"{src_file.name} line {number} still has a <<...>> placeholder.")
            text = re.split(r"(?<!\\)%", line)[0] if engine == "latex" else re.sub(r"<[^>]+>", " ", line)
            for pattern, found, instead in MARKDOWN_MARKS:
                if pattern.search(text):
                    fail(
                        f"{src_file.name} line {number} has {found}, which prints literally. "
                        f"Use {instead} instead."
                    )
            for snippet in find_disclaimers(text):
                fail(
                    f'{src_file.name} line {number} contains a gap-admitting disclaimer ("{snippet}"). '
                    f"Never admit lacking a requirement: remove it, reframe with confirmed transferable "
                    f"evidence, or quote this exact text to {who} {where} so they can advise."
                )


def check_email(text, document_name, cfg=None):
    email = confirmed_email()
    found = set(re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", text))
    if email not in found:
        who = candidate_first_name(cfg)
        fail(f"{document_name} does not show {who}'s email {email}.")
    return found - {email}


def check_anonymous(text, document_name, cfg=None):
    """Reject direct candidate identifiers in a name-blind document."""
    lowered = text.casefold()
    check_values = [
        ("candidate.full_name", candidate_full_name(cfg)),
        ("candidate.first_name", candidate_first_name(cfg)),
    ]
    for key in ("contact.full_name", "contact.first_name", "contact.last_name", "contact.email", "links.orcid"):
        val = stored_answer(key)
        if val:
            check_values.append((key, val))
    for label, value in check_values:
        if value and len(value) >= 2 and value.casefold() in lowered:
            fail(f"{document_name} contains a candidate identifier ({label}).")
    phone_digits = re.sub(r"\D", "", stored_answer("contact.phone"))
    text_digits = re.sub(r"\D", "", text)
    if len(phone_digits) >= 8 and phone_digits[-8:] in text_digits:
        fail(f"{document_name} contains the candidate phone number.")
    if re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", text):
        fail(f"{document_name} contains an email address.")


# -------------------------------------------------------------- build

def command_build(args):
    cfg = load_config()
    folder = Path(args.folder).resolve()
    engine = resolve_engine(folder=folder, override=args.engine, academic=args.academic, cfg=cfg)
    src_dir = (folder / "docs") if engine == "html" else (folder / "latex")
    main_cv = "cv.html" if engine == "html" else "cv.tex"
    if not (src_dir / main_cv).exists():
        fail(f"{src_dir / main_cv} not found. Run 'new' first.")

    civil = bool(civil_service and civil_service.is_marked(folder))
    if civil:
        args.anonymous = True

    keywords = read_keywords(folder)
    check_ready_to_build(src_dir, engine, cfg)
    if not args.allow_untailored:
        if engine == "html":
            check_tailored_html(src_dir, cfg)
        else:
            check_tailored_latex(src_dir, args.academic)

    max_pages = args.max_pages or cfg["documents"].get("default_cv_max_pages", 2)
    if max_pages not in (1, 2, 3):
        fail("--max-pages must be 1, 2 or 3.")
    letter_limit = cfg["documents"].get("cover_letter_max_pages", 2)
    page_limits = {
        "CV": None if args.academic else max_pages,
        "Cover_Letter": letter_limit,
        "Research_Statement": None,
        "Teaching_Statement": None,
    }

    prefix = file_prefix(cfg)
    reference = f"{file_name_part(args.company)}_{file_name_part(args.position)}"
    upload_dir = folder / "upload_ready"
    upload_dir.mkdir(exist_ok=True)

    documents = {"CV": main_cv}
    cover_file = "cover_letter.html" if engine == "html" else "cover_letter.tex"
    if (src_dir / cover_file).exists():
        documents["Cover_Letter"] = cover_file
    elif not civil:
        print(f"WARNING: no {cover_file}. Most applications benefit from a tailored cover letter.")

    if args.academic:
        if engine != "latex":
            fail("--academic builds require the LaTeX engine.")
        for doc_name in STATEMENT_TEMPLATES:
            if not (src_dir / doc_name).exists():
                fail(f"{src_dir / doc_name} is missing (start with 'new --academic').")
            documents[doc_name.removesuffix(".tex").title()] = doc_name

    titles = section_titles_html(src_dir) if engine == "html" else section_titles_latex(src_dir)
    texts = {}
    for label, src_name in documents.items():
        built_pdf = compile_html(src_dir, src_name, cfg) if engine == "html" else compile_tex(src_dir, src_name)
        final_pdf = upload_dir / f"{prefix}_{label}_{reference}.pdf"
        pages = pdf_pages(built_pdf)
        if page_limits[label] is not None and pages > page_limits[label]:
            if final_pdf.exists():
                final_pdf.unlink()
            fail(
                f"{src_name} is {pages} pages; the limit is {page_limits[label]}. "
                "Nothing was written to upload_ready/. Where the sections fall:\n"
                + sections_per_page(built_pdf, titles, pages)
                + "\nCut or tighten entries that matter least for this vacancy, then build again."
            )
        shutil.copy2(built_pdf, final_pdf)
        texts[label] = pdf_text(final_pdf)
        if args.anonymous:
            if civil:
                civil_service.check_document(final_pdf)
            check_anonymous(texts[label], final_pdf.name, cfg)
            other_emails = set()
        else:
            other_emails = check_email(texts[label], final_pdf.name, cfg)
        print(f"BUILT {final_pdf.relative_to(folder)} ({pages} pages, engine={engine})")
        if label == "CV" and other_emails:
            print(f"  note: other email addresses in the CV (referees?): {sorted(other_emails)}")
        if label == "Cover_Letter":
            text_copy = final_pdf.with_suffix(".txt")
            text_copy.write_text(texts[label], encoding="utf-8")
            print(f"BUILT {text_copy.relative_to(folder)} (plain text for paste boxes)")

    if engine == "latex":
        for leftover in src_dir.iterdir():
            if leftover.name.endswith(LATEX_BUILD_LEFTOVERS):
                leftover.unlink()

    print("\nATS keyword check (exact phrases from ats_keywords.txt):")
    cv_text = normalise(texts["CV"])
    letter_text = normalise(texts.get("Cover_Letter", ""))
    missing_from_cv = []
    for keyword in keywords:
        wanted = normalise(keyword)
        in_cv, in_letter = wanted in cv_text, wanted in letter_text
        if not in_cv:
            missing_from_cv.append(keyword)
        print(f"  {'CV' if in_cv else '--'} {'LETTER' if in_letter else '------'}  {keyword}")
    found = len(keywords) - len(missing_from_cv)
    print(f"\nCV covers {found} of {len(keywords)} keywords.")
    if missing_from_cv:
        print("Missing from the CV: " + "; ".join(missing_from_cv))
        print("For each one: add it where it is true, or note in role_notes.md why it is left out.")

    print("\nFirst lines as an ATS reads the CV:")
    for line in [line for line in texts["CV"].splitlines() if line.strip()][:8]:
        print("  " + line.strip()[:110])


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)

    new_parser = commands.add_parser("new", help="copy the base CV and cover letter templates into an application folder")
    new_parser.add_argument("folder")
    new_parser.add_argument("--engine", choices=("html", "latex"), help="override documents.engine from config.json")
    new_parser.add_argument("--academic", action="store_true", help="academic post (LaTeX): full CV + research & teaching statements")

    build_parser = commands.add_parser("build", help="compile and check the tailored documents")
    build_parser.add_argument("folder")
    build_parser.add_argument("--company", required=True, help="employer name, used in the file names")
    build_parser.add_argument("--position", required=True, help="position title, used in the file names")
    build_parser.add_argument("--engine", choices=("html", "latex"), help="override documents.engine")
    build_parser.add_argument("--max-pages", type=int, help="CV page limit: 1, 2 (default), or 3")
    build_parser.add_argument("--academic", action="store_true", help="academic post: no CV page limit; also build statements")
    build_parser.add_argument("--anonymous", action="store_true", help="name-blind documents: reject candidate identifiers")
    build_parser.add_argument("--allow-untailored", action="store_true", help="allow building base CV (smoke test / onboarding only)")

    args = parser.parse_args()
    if args.command == "new":
        command_new(args)
    else:
        command_build(args)


if __name__ == "__main__":
    main()
