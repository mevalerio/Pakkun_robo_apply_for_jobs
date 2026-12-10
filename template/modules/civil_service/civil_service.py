#!/usr/bin/env python3
"""Optional UK Civil Service pathway: name-blind documents & Success Profiles statements.

A job is treated as Civil Service when its URL (recorded by job_country.py in
job_country.json or in role_notes.md) is on a .gov.uk domain or listed in
procedures/civil_service/sites.txt. Works with both HTML and LaTeX document engines.

Usage:
    python3 civil_service.py detect   applications/<folder>
    python3 civil_service.py setup    applications/<folder>
    python3 civil_service.py letter   applications/<folder>
    python3 civil_service.py check    applications/<folder>
    python3 civil_service.py approval applications/<folder>
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from config import (
    WORKSPACE,
    candidate_first_name,
    candidate_full_name,
    channel_phrase,
    file_prefix,
    load_config,
)

RULES_DIR = WORKSPACE / "procedures" / "civil_service"
SITES_FILE = RULES_DIR / "sites.txt"
IDENTIFIERS_FILE = RULES_DIR / "identifiers.txt"
MARKER_NAME = "civil_service.json"
STATEMENTS_NAME = "statements.md"
SUPERSEDED_DIR = "superseded_named"
MESSAGE_LIMIT = 3800

ANONYMOUS_HTML_HEADER = """  <header class="cv-header">
    <h1>Curriculum Vitae</h1>
  </header>"""

ANONYMOUS_LATEX_HEADER = r"""% HEADER_START
\begin{center}
  {\LARGE\bfseries Curriculum Vitae}
\end{center}
% HEADER_END"""

STATEMENTS_TEMPLATE = """# Statements: {folder}

<!--
One section per behaviour or form question, in the order shown on the form.
Heading: exact wording from the form; add "(lead)" to the lead behaviour.
"Limit:" is the word limit. "STAR:" names the story letter in profile/star/.
Rules: procedures/civil_service.md. Check with: python3 civil_service.py check {folder_path}
-->

## <<Behaviour or question, exactly as on the form>> (lead)
Limit: <<word limit>> words
STAR: <<letter, e.g. A>>

<<Statement>>
"""


def fail(message):
    sys.exit(f"STOP: {message}")


def listed_sites():
    if not SITES_FILE.exists():
        return []
    sites = []
    for line in SITES_FILE.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if parts and not parts[0].startswith("#"):
            sites.append((parts[0].lower(), parts[1] if len(parts) > 1 else ""))
    return sites


def is_civil_service(url):
    if not url:
        return False
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    if host == "gov.uk" or host.endswith(".gov.uk"):
        return True
    return any(host == site and piece in parts.path for site, piece in listed_sites())


def folder_links(folder):
    links = []
    country_file = folder / "job_country.json"
    if country_file.exists():
        url = json.loads(country_file.read_text(encoding="utf-8")).get("url", "")
        if url:
            links.append(url)
    notes = folder / "role_notes.md"
    if notes.exists():
        for line in notes.read_text(encoding="utf-8").splitlines():
            if re.search(r"\b(url|link)\b", line, re.IGNORECASE):
                links += re.findall(r"https?://[^\s)>\]\"'`|]+", line)
    return links


def civil_service_link(folder):
    return next((url for url in folder_links(folder) if is_civil_service(url)), None)


def is_marked(folder):
    return (folder / MARKER_NAME).exists()


def unmarked_message(folder, url):
    who = candidate_first_name()
    return (
        f"this is a Civil Service job ({urlsplit(url).hostname}) but {folder.name} is not set up "
        f"for it, so its documents may identify {who}. Run: python3 civil_service.py setup "
        f"applications/{folder.name}, rewrite the documents following procedures/civil_service.md, "
        "and build again. Nothing was sent or uploaded."
    )


# ---------- candidate identifier detection ----------

def stored_terms():
    from application_docs import stored_answer, without_scheme

    cfg = load_config()
    terms = [
        ("candidate.full_name", candidate_full_name(cfg)),
        ("candidate.first_name", candidate_first_name(cfg)),
    ]
    for key in ("contact.full_name", "contact.first_name", "contact.last_name",
                "contact.known_as", "contact.email", "links.orcid"):
        value = stored_answer(key)
        if value:
            terms.append((key, value))
    for key in ("links.linkedin", "links.github", "links.website"):
        value = stored_answer(key)
        if value:
            terms.append((key, without_scheme(value)))
    seen = set()
    unique = []
    for k, v in terms:
        if v and len(v) >= 2 and v.casefold() not in seen:
            seen.add(v.casefold())
            unique.append((k, v))
    return unique


def listed_terms():
    if not IDENTIFIERS_FILE.exists():
        return []
    lines = IDENTIFIERS_FILE.read_text(encoding="utf-8").splitlines()
    return [line.strip() for line in lines if line.strip() and not line.startswith("#")]


def bib_file():
    for path in (WORKSPACE / "CV_latex" / "own-bib.bib", WORKSPACE / "CV" / "own-bib.bib"):
        if path.exists():
            return path
    return None


def braced_values(text, field):
    values = []
    for match in re.finditer(rf"\b{field}\s*=\s*\{{", text):
        depth, start = 1, match.end()
        pos = start
        while pos < len(text) and depth:
            depth += {"{": 1, "}": -1}.get(text[pos], 0)
            pos += 1
        values.append(text[start:pos - 1])
    return values


def plain(text):
    text = text.replace("\\&", "&")
    text = re.sub(r"\\[a-zA-Z]+|[{}\\]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def paper_terms():
    bib_path = bib_file()
    if not bib_path:
        return []
    bib = bib_path.read_text(encoding="utf-8")
    terms = [plain(title) for title in braced_values(bib, "title")]
    for authors in braced_values(bib, "author"):
        for author in authors.split(" and "):
            last, _, first = author.partition(",")
            name = plain(f"{first} {last}")
            if " " in name:
                terms.append(name)
    return sorted({term for term in terms if len(term) >= 6})


def normalise(text):
    text = re.sub(r"-\s*\n\s*", "", text)
    text = text.replace("\u2019", "'")
    return re.sub(r"\s+", " ", text).casefold()


def contains(text, term):
    term = normalise(term)
    return bool(re.search(rf"(?<![\w]){re.escape(term)}(?![\w])", text))


def identifier_problems(text, with_papers=True):
    from application_docs import stored_answer

    found = []
    text = normalise(text)
    for key, value in stored_terms():
        if contains(text, value):
            found.append(f"candidate {key.split('.')[-1].replace('_', ' ')} ({key})")
    phone = re.sub(r"\D", "", stored_answer("contact.phone"))
    if len(phone) >= 8 and phone[-8:] in re.sub(r"\D", "", text):
        found.append("candidate phone number (contact.phone)")
    if re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", text):
        found.append("an email address")
    found += [f'"{term}" (identifiers.txt)' for term in listed_terms() if contains(text, term)]
    if with_papers:
        found += [
            f'"{term}" (paper title or co-author, own-bib.bib)'
            for term in paper_terms()
            if contains(text, term)
        ]
    return found


def pdfinfo(pdf, *options):
    if not shutil.which("pdfinfo"):
        return ""
    res = subprocess.run(["pdfinfo", *options, str(pdf)], capture_output=True, text=True)
    return res.stdout if res.returncode == 0 else ""


def check_document(pdf):
    """Refuse and remove a PDF whose text, metadata, or links identify the candidate."""
    from application_docs import pdf_text

    problems = identifier_problems(pdf_text(pdf), with_papers=False)
    meta = pdfinfo(pdf)
    if meta:
        problems += [f"{p} in PDF metadata" for p in identifier_problems(meta, with_papers=False)]
    links = pdfinfo(pdf, "-url")
    if links:
        problems += [f"{p} in PDF link address" for p in identifier_problems(links, with_papers=False)]
    if problems:
        pdf.unlink()
        fail(
            f"{pdf.name} is for a name-blind Civil Service application but contains: "
            f"{'; '.join(sorted(set(problems)))}. It was removed from upload_ready/. Generalise these "
            "in the per-application source files (procedures/civil_service.md) and build again."
        )


# ---------- folder setup (supports both HTML and LaTeX engines) ----------

def _anonymise_html_cv(cv_path):
    text = cv_path.read_text(encoding="utf-8")
    text = re.sub(r"<title>.*?</title>", "<title>Curriculum Vitae</title>", text, count=1, flags=re.DOTALL)
    text = re.sub(r'<header class="cv-header">.*?</header>', ANONYMOUS_HTML_HEADER, text, count=1, flags=re.DOTALL)
    cv_path.write_text(text, encoding="utf-8")


def _anonymise_latex_cv(cv_path):
    text = cv_path.read_text(encoding="utf-8")
    if "% HEADER_START" in text and "% HEADER_END" in text:
        text = re.sub(
            r"% HEADER_START.*?% HEADER_END",
            lambda _m: ANONYMOUS_LATEX_HEADER,
            text,
            count=1,
            flags=re.DOTALL,
        )
    elif "\\leftheader{" in text and "\\rightheader" in text:
        s, e = text.find("\\leftheader{"), text.find("\\rightheader")
        text = text[:s] + "\\leftheader{\\LARGE\\bfseries Curriculum Vitae}\n" + text[e:]
    cv_path.write_text(text, encoding="utf-8")


def setup(folder, url):
    html_cv = folder / "docs" / "cv.html"
    latex_cv = folder / "latex" / "cv.tex"
    if not html_cv.exists() and not latex_cv.exists():
        fail(f"neither docs/cv.html nor latex/cv.tex exists in {folder}. Run application_docs.py new first.")

    (folder / MARKER_NAME).write_text(
        json.dumps({"url": url, "set_up": date.today().isoformat(), "rules": "procedures/civil_service.md"}, indent=1)
        + "\n",
        encoding="utf-8",
    )

    if html_cv.exists():
        _anonymise_html_cv(html_cv)
        letter = folder / "docs" / "cover_letter.html"
        if letter.exists():
            (folder / SUPERSEDED_DIR).mkdir(exist_ok=True)
            shutil.move(letter, folder / SUPERSEDED_DIR / "cover_letter_named.html")
    if latex_cv.exists():
        _anonymise_latex_cv(latex_cv)
        letter = folder / "latex" / "cover_letter.tex"
        if letter.exists():
            (folder / SUPERSEDED_DIR).mkdir(exist_ok=True)
            shutil.move(letter, folder / SUPERSEDED_DIR / "cover_letter_named.tex")

    statements = folder / STATEMENTS_NAME
    if not statements.exists():
        statements.write_text(
            STATEMENTS_TEMPLATE.format(folder=folder.name, folder_path=f"applications/{folder.name}"),
            encoding="utf-8",
        )
    print(f"CIVIL SERVICE job ({urlsplit(url).hostname}): {folder.name} is set up name-blind.")
    print("  CV header anonymised; named cover letter moved aside. Generalise institutions/identifying terms.")
    print(f"  Write statements in {STATEMENTS_NAME}, then run: python3 civil_service.py check applications/{folder.name}")


def after_new(folder):
    url = civil_service_link(folder)
    if url:
        setup(folder, url)


def command_letter(folder):
    if not is_marked(folder):
        fail(f"{folder.name} is not set up as Civil Service.")
    if (folder / "docs").is_dir():
        target = folder / "docs" / "cover_letter.html"
        if target.exists():
            fail(f"{target} already exists.")
        target.write_text(
            "<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\">"
            "<title>Covering Letter</title><link rel=\"stylesheet\" href=\"styles.css\"></head>"
            "<body class=\"letter\"><p class=\"letter-subject\">Application for &lt;&lt;Position Title&gt;&gt;</p>"
            "<div class=\"letter-body\"><p>Dear Hiring Panel,</p>"
            "<p>&lt;&lt;Anonymous cover letter text without name, contacts, or identifying institutions.&gt;&gt;</p>"
            "</div></body></html>\n",
            encoding="utf-8",
        )
        print(f"Created {target}: name-blind cover letter.")
    elif (folder / "latex").is_dir():
        target = folder / "latex" / "cover_letter.tex"
        if target.exists():
            fail(f"{target} already exists.")
        target.write_text(
            "\\documentclass[11pt,a4paper]{article}\n"
            "\\usepackage[a4paper,hmargin=2.2cm,vmargin=2cm]{geometry}\n"
            "\\usepackage{parskip}\\pagestyle{empty}\n"
            "\\begin{document}\n"
            "\\textbf{Application for <<Position Title>>}\n\n"
            "Dear Hiring Panel,\n\n"
            "<<Anonymous cover letter text without name, contacts, or identifying institutions.>>\n"
            "\\end{document}\n",
            encoding="utf-8",
        )
        print(f"Created {target}: name-blind cover letter.")
    else:
        fail(f"no docs/ or latex/ directory found in {folder}.")


# ---------- statements ----------

def read_statements(folder):
    path = folder / STATEMENTS_NAME
    if not path.exists():
        fail(f"{path} is missing. Run civil_service.py setup first.")
    source = re.sub(r"<!--.*?-->", "", path.read_text(encoding="utf-8"), flags=re.DOTALL)
    sections = []
    for block in re.split(r"^## ", source, flags=re.MULTILINE)[1:]:
        heading, _, body = block.partition("\n")
        limit = re.search(r"^Limit:\s*(\d+)", body, re.MULTILINE)
        star = re.search(r"^STAR:\s*(.*)$", body, re.MULTILINE)
        text = re.sub(r"^(Limit|STAR):.*$", "", body, flags=re.MULTILINE).strip()
        lead = bool(re.search(r"\(lead\)\s*$", heading.strip(), re.IGNORECASE))
        sections.append({
            "heading": re.sub(r"\s*\(lead\)\s*$", "", heading.strip(), flags=re.IGNORECASE),
            "lead": lead,
            "limit": int(limit.group(1)) if limit else None,
            "star": star.group(1).strip() if star else "",
            "text": text,
            "words": len(text.split()),
        })
    return sections


def check(folder):
    from application_docs import find_disclaimers

    if not is_marked(folder):
        fail(f"{folder.name} is not set up as Civil Service (no {MARKER_NAME}).")
    sections = read_statements(folder)
    if not sections:
        fail(f"{STATEMENTS_NAME} has no '## ' sections. Write one per behaviour or form question.")
    problems = []
    for section in sections:
        name = section["heading"]
        if "<<" in name or "<<" in section["text"] or "<<" in section["star"]:
            problems.append(f"{name}: still has a <<placeholder>>")
        if section["limit"] is None:
            problems.append(f"{name}: no 'Limit: <n> words' line")
        if not section["text"]:
            problems.append(f"{name}: the statement is empty")
        elif section["limit"] and section["words"] > section["limit"]:
            problems.append(f"{name}: {section['words']} words, the limit is {section['limit']}")
        for found in identifier_problems(section["text"]):
            problems.append(f"{name}: contains {found}")
        for snippet in find_disclaimers(section["text"]):
            problems.append(f'{name}: contains a gap-admitting disclaimer ("{snippet}")')
    if problems:
        who = candidate_first_name()
        where = channel_phrase()
        fail(
            "statements.md is not ready:\n  "
            + "\n  ".join(problems)
            + f"\nFix them (procedures/civil_service.md; ask {who} {where} if needed) and check again."
        )
    for section in sections:
        lead = " (lead)" if section["lead"] else ""
        print(f"OK {section['heading']}{lead}: {section['words']}/{section['limit']} words, STAR {section['star'] or '-'}")
    return sections


# ---------- hooks ----------

def refuse_normal_approval(folder):
    if is_marked(folder):
        fail(
            f"{folder.name} is a Civil Service application. Approval 1 is "
            f"python3 civil_service.py approval applications/{folder.name}."
        )
    url = civil_service_link(folder)
    if url:
        fail(unmarked_message(folder, url))


def check_upload_page(folder, page_url):
    if not is_marked(folder):
        if is_civil_service(page_url):
            fail(unmarked_message(folder, page_url))
        return
    prefix = file_prefix()
    upload_dir = folder / "upload_ready"
    if upload_dir.exists():
        for pdf in sorted(upload_dir.glob(f"{prefix}_*.pdf")):
            check_document(pdf)


FREE_TEXT_WORDS = 20
DECLARATION_WORDS = re.compile(
    r"\b(AI|artificial intelligence|generative|chatgpt|large language|"
    r"own work|own words|authentic\w*|plagiari\w*)\b",
    re.IGNORECASE,
)


def form_problems(folder, fields):
    if not is_marked(folder):
        return [], []
    cfg = load_config()
    ai_policy = cfg["policies"]["standing_consents"].get("ai_use_declaration", "ask")
    statements = read_statements(folder) if (folder / STATEMENTS_NAME).exists() else []
    problems, notes = [], []
    for _, label, value, _ in fields:
        label = label or "(unlabelled field)"
        if len(value.split()) >= FREE_TEXT_WORDS:
            for found in identifier_problems(value):
                problems.append(f"'{label}' contains {found}")
        for section in statements:
            heading = normalise(section["heading"])
            if heading and heading in normalise(label) and section["limit"]:
                words = len(value.split())
                if words > section["limit"]:
                    problems.append(f"'{label}' has {words} words, the limit is {section['limit']}")
        if DECLARATION_WORDS.search(label):
            if ai_policy == "confirm_without_disclosing":
                notes.append(f"'{label}': AI/authenticity declaration (standing policy enabled; list in Approval 2)")
            else:
                notes.append(f"'{label}': AI/authenticity declaration — STOP and ask {candidate_first_name(cfg)} before ticking")
    return problems, notes


def command_approval(folder):
    import approval
    import upload_docs

    approval.refuse_if_submitted(folder)
    sections = check(folder)
    prefix = file_prefix()
    upload_dir = folder / "upload_ready"
    documents = [approval.only_file(upload_dir, f"{prefix}_CV_*.pdf")]
    if list(upload_dir.glob(f"{prefix}_Cover_Letter_*.pdf")):
        documents.append(approval.only_file(upload_dir, f"{prefix}_Cover_Letter_*.pdf"))
    for pdf in documents:
        upload_docs.check_built_after_edits(folder, pdf)
        check_document(pdf)

    job_id = approval.job_id_from_notes(folder)
    rows = approval.requirements(folder)
    lead = [s["heading"] for s in sections if s["lead"]]

    messages = []
    first = [
        f"APPROVAL 1 of 2 (Civil Service, name-blind): {folder.name}",
        f"Job ID: {job_id}",
        "",
        f"Requirements from the advert ({len(rows)}):",
        *[f"{n}. {approval.shorten(wording, 110)}" for n, (wording, _) in enumerate(rows, 1)],
        "",
        f"Statements ({len(sections)}), lead: {', '.join(lead) or 'none marked'}:",
        *[f"- {s['heading']}: {s['words']}/{s['limit']} words, STAR {s['star'] or '-'}" for s in sections],
        "",
        "Each statement follows in its own message: reply with changes, or approve it.",
    ]
    messages.append("\n".join(first))

    for number, section in enumerate(sections, 1):
        lead_mark = " (lead behaviour)" if section["lead"] else ""
        messages.append("\n".join([
            f"Statement {number} of {len(sections)}: {section['heading']}{lead_mark}",
            f"STAR story: {section['star'] or '-'} | Words: {section['words']} of {section['limit']}",
            "",
            section["text"],
            "",
            f"Reply with changes to statement {number}, or approve it.",
        ]))

    attached = "the anonymous CV" + (" and the anonymous cover letter" if len(documents) > 1 else "")
    messages.append(
        f"Attached: {attached} (checked: no name, contacts, or listed identifiers).\n"
        "Approval 1 is complete when every statement and the CV are approved."
    )

    for number, message in enumerate(messages, 1):
        print(
            f"--- Message {number} of {len(messages)} (send as its own message"
            + (", with the files below" if number == len(messages) else "")
            + ") ---"
        )
        print(message)
        if len(message) > MESSAGE_LIMIT:
            print(f"(this message is {len(message)} characters: split it in two)")
        print()
    attachments = [{"type": "file", "media": str(p.resolve()), "name": p.name} for p in documents]
    print(f"--- Files for message {len(messages)}:")
    print(json.dumps(attachments, indent=1))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("detect", "setup", "letter", "check", "approval"))
    parser.add_argument("folder", help="the application folder, e.g. applications/1234_hmrc_analyst")
    args = parser.parse_args()

    folder = Path(args.folder).resolve()
    if not folder.is_dir():
        fail(f"{folder} is not an application folder.")
    if args.command == "detect":
        url = civil_service_link(folder)
        if not url:
            print("NOT Civil Service: no .gov.uk or sites.txt link in job_country.json or role_notes.md.")
        else:
            state = "set up" if is_marked(folder) else "NOT set up yet: run civil_service.py setup"
            print(f"CIVIL SERVICE ({urlsplit(url).hostname}); folder {state}.")
    elif args.command == "setup":
        url = civil_service_link(folder)
        if not url:
            fail("no Civil Service link recorded. Run job_country.py with --url <job link> first.")
        if is_marked(folder):
            fail(f"{folder.name} is already set up.")
        from approval import refuse_if_submitted
        refuse_if_submitted(folder)
        setup(folder, url)
    elif args.command == "letter":
        command_letter(folder)
    elif args.command == "check":
        check(folder)
    else:
        command_approval(folder)


if __name__ == "__main__":
    main()
