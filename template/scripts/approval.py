#!/usr/bin/env python3
"""Prepare the two approval messages and refuse roles already submitted.

Every application goes through two approvals:

  1. Documents: the vacancy's requirements, ATS keyword coverage, and the
     CV and cover letter (plus academic statements when enabled) attached
     together in ONE message.
         python3 approval.py documents applications/<folder>
  2. Form answers: every answer entered in the online form (recorded page by
     page with form_record.py), the files to upload, and the request to reply
     "SUBMIT <job id>". Refused while any required field is empty.
         python3 approval.py answers applications/<folder>

Both print the message to send. Neither sends anything itself.

    python3 approval.py check applications/<folder>

checks whether the role is already recorded as submitted in MEMORY.md or via
submission.md.
"""

import argparse
import json
import re
import sys
from pathlib import Path

from config import WORKSPACE, candidate_first_name, file_prefix

LOG_FILE = WORKSPACE / "MEMORY.md"
RECORD_NAME = "form_answers_submitted.txt"
MISSING_MARK = "!! MISSING (required)"
MESSAGE_LIMIT = 3800  # Telegram cuts messages at 4096 characters


def fail(message):
    sys.exit(f"STOP: {message}")


# ---------- already submitted? ----------

def plain_id(text):
    return re.sub(r"[^a-z0-9]", "", text.lower())


def job_id_from_notes(folder):
    notes = folder / "role_notes.md"
    if notes.exists():
        found = re.search(r"Job ID\s*:?\**\s*:?\s*([A-Za-z0-9-]+)", notes.read_text(encoding="utf-8"))
        if found:
            return found.group(1)
    return folder.name.split("_")[0]


def same_job(log_id, folder_ids):
    wanted = plain_id(log_id)
    if not wanted:
        return False
    for folder_id in folder_ids:
        if plain_id(folder_id) == wanted:
            return True
        digits, log_digits = re.sub(r"\D", "", folder_id), re.sub(r"\D", "", log_id)
        if len(digits) >= 5 and digits == log_digits:
            return True
    return False


def submitted_row(folder):
    """The MEMORY.md log row showing this role as submitted, or None."""
    if not LOG_FILE.exists():
        return None
    folder_ids = {folder.name.split("_")[0], job_id_from_notes(folder)}
    for line in LOG_FILE.read_text(encoding="utf-8").splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 6 or cells[0] in ("Date", "---"):
            continue
        job_id, status, log_folder = cells[3], cells[4], cells[5].strip("`")
        if not status.lower().startswith(("submitted", "applied")):
            continue
        if log_folder == folder.name or same_job(job_id, folder_ids):
            return line.strip()
    return None


def submitted_elsewhere(folder):
    """Another application folder's submission.md for the same job ID, or None."""
    folder_ids = {folder.name.split("_")[0], job_id_from_notes(folder)}
    long_ids = [job_id for job_id in folder_ids if len(job_id) >= 5]
    for record in folder.parent.glob("*/submission.md"):
        if record.parent == folder:
            continue
        other_ids = (record.parent.name.split("_")[0], job_id_from_notes(record.parent))
        if any(same_job(other_id, folder_ids) for other_id in other_ids):
            return record
        text = record.read_text(encoding="utf-8")
        found = re.search(r"Job ID\s*:\s*(.+)", text)
        if found and any(same_job(part, folder_ids) for part in found.group(1).split("/")):
            return record
        for job_id in long_ids:
            if re.search(rf"(?<![A-Za-z0-9]){re.escape(job_id)}(?![A-Za-z0-9])", text, re.IGNORECASE):
                return record
    return None


def refuse_if_submitted(folder):
    """Stop any form work on a role that was already submitted."""
    who = candidate_first_name()
    row = submitted_row(folder)
    if row:
        fail(
            f"this role is already recorded as submitted in MEMORY.md:\n{row}\n"
            f"Never fill in, redo or submit an application for it again. Tell {who} and wait."
        )
    record = folder / "submission.md"
    if not record.exists():
        record = submitted_elsewhere(folder)
    if record:
        fail(
            f"{record} exists: this role was already submitted. "
            f"Never fill in, redo or submit an application for it again. Tell {who} and wait."
        )


# ---------- approval 1: documents ----------

def only_file(upload_dir, pattern):
    files = sorted(upload_dir.glob(pattern))
    if not files:
        fail(f"no {pattern} in {upload_dir}. Run application_docs.py build first.")
    if len(files) > 1:
        names = ", ".join(f.name for f in files)
        fail(
            f"several {pattern} files in {upload_dir}: {names}. Move the ones that are not "
            "for this submission into upload_ready/superseded/, then run this again."
        )
    return files[0]


def requirements(folder):
    """(wording, evidence) for each numbered requirement in role_notes.md."""
    notes = folder / "role_notes.md"
    if not notes.exists():
        fail(f"{notes} is missing. Write the requirements table first.")
    rows = []
    for line in notes.read_text(encoding="utf-8").splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if line.lstrip().startswith("|") and len(cells) >= 2 and cells[0].isdigit():
            rows.append((cells[1], cells[2] if len(cells) > 2 else ""))
        else:
            numbered = re.match(r"\s*\d+\.\s+(.*)", line)
            if numbered:
                wording, _, evidence = numbered.group(1).partition(": ")
                rows.append((wording, evidence))
    if not rows:
        fail(f"no numbered requirements found in {notes}. Write them as a numbered table.")
    return rows


def shorten(text, length):
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= length else text[:length - 1].rstrip() + "…"


def command_documents(folder):
    import application_docs
    import upload_docs

    refuse_if_submitted(folder)
    try:
        import civil_service
        civil_service.refuse_normal_approval(folder)
    except ImportError:
        pass

    prefix = file_prefix()
    upload_dir = folder / "upload_ready"
    cv = only_file(upload_dir, f"{prefix}_CV_*.pdf")
    letter = only_file(upload_dir, f"{prefix}_Cover_Letter_*.pdf")
    documents = [cv, letter]
    for pattern in (f"{prefix}_Research_Statement_*.pdf", f"{prefix}_Teaching_Statement_*.pdf"):
        if list(upload_dir.glob(pattern)):
            documents.append(only_file(upload_dir, pattern))
    for pdf in documents:
        upload_docs.check_built_after_edits(folder, pdf)

    keywords = application_docs.read_keywords(folder)
    cv_text = application_docs.normalise(application_docs.pdf_text(cv))
    missing = [k for k in keywords if application_docs.normalise(k) not in cv_text]

    rows = requirements(folder)
    evidence_length = 110
    while True:
        lines = [
            f"APPROVAL 1 of 2: CV and cover letter for {folder.name}",
            "",
            f"Job ID: {job_id_from_notes(folder)}",
            "",
            f"Requirements from the advert ({len(rows)}) and how the documents answer them:",
        ]
        for number, (wording, evidence) in enumerate(rows, 1):
            line = f"{number}. {shorten(wording, 120)}"
            if evidence and evidence_length:
                line += f" → {shorten(evidence, evidence_length)}"
            lines.append(line)
        lines += ["", f"ATS: the CV covers {len(keywords) - len(missing)} of {len(keywords)} keywords."]
        if missing:
            lines.append("Not in the CV: " + "; ".join(missing))
        attached = (
            "the CV and the cover letter"
            if len(documents) == 2
            else "the CV, the cover letter, the research statement and the teaching statement"
        )
        lines += ["", f"Attached: {attached}. Reply with changes, or approve them."]
        message = "\n".join(lines)
        if len(message) <= MESSAGE_LIMIT or evidence_length == 0:
            break
        evidence_length = evidence_length - 30 if evidence_length > 30 else 0

    print(message)
    attachments = [{"type": "file", "media": str(p.resolve()), "name": p.name} for p in documents]
    print(f"\n--- Send the text above in ONE message tool call with all {len(documents)} files attached:")
    print(json.dumps(attachments, indent=1))


# ---------- approval 2: form answers ----------

def recorded_pages(folder):
    """The latest recording of each form page, in the order the pages were first seen."""
    record = folder / RECORD_NAME
    if not record.exists():
        fail(f"{record} is missing. Record every form page with form_record.py first.")
    pages = {}
    for block in record.read_text(encoding="utf-8").split("=== Page: ")[1:]:
        header, _, body = block.partition("\n")
        name = header.split(" | ")[0].strip()
        pages.pop(name, None)
        pages[name] = [line for line in body.splitlines() if line.strip() and not line.startswith("Title: ")]
    if not pages:
        fail(f"{record} has no recorded pages.")
    return pages


def command_answers(folder):
    refuse_if_submitted(folder)
    pages = recorded_pages(folder)
    missing = [
        f"{name}: {line.replace(MISSING_MARK, '').strip()}"
        for name, lines in pages.items()
        for line in lines
        if MISSING_MARK in line
    ]
    if missing:
        fail(
            "required fields are still empty. Fill them, record the page again with "
            "form_record.py, then run this again. Do not submit.\n  " + "\n  ".join(missing)
        )
    checks = [
        f"{name}: {line}"
        for name, lines in pages.items()
        for line in lines
        if line.startswith("!! CHECK")
    ]
    if checks:
        fail(
            "right-to-work or compliance checks flagged issues. Fix the form, record the page "
            "again, then run this again.\n  " + "\n  ".join(checks)
        )

    prefix = file_prefix()
    job_id = job_id_from_notes(folder)
    upload_dir = folder / "upload_ready"
    files = sorted(p.name for p in upload_dir.glob(f"{prefix}_*.pdf")) if upload_dir.exists() else []
    lines = [f"APPROVAL 2 of 2: form answers for {folder.name}", f"Job ID: {job_id}", ""]
    for name, page_lines in pages.items():
        lines.append(f"== {name}")
        lines += [f"• {line}" for line in page_lines]
        lines.append("")
    lines.append("Files: " + (", ".join(files) if files else "none"))
    lines += ["", f"Check the answers. Reply SUBMIT {job_id} to submit, or tell me what to change."]
    message = "\n".join(lines)
    print(message)
    if len(message) > MESSAGE_LIMIT:
        print(
            f"\n--- The text is {len(message)} characters: send it as several messages, split "
            "between pages, in this order, with the SUBMIT line in the last one."
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("documents", "answers", "check"))
    parser.add_argument("folder", help="the application folder, e.g. applications/1234_acme_analyst")
    args = parser.parse_args()

    folder = Path(args.folder).resolve()
    if not folder.is_dir():
        fail(f"{folder} is not an application folder.")
    if args.command == "documents":
        command_documents(folder)
    elif args.command == "answers":
        command_answers(folder)
    else:
        refuse_if_submitted(folder)
        print(f"OK: {folder.name} is not recorded as submitted.")


if __name__ == "__main__":
    main()
