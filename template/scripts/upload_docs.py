#!/usr/bin/env python3
"""Attach the application's CV and cover letter to the form open in the browser.

Does the whole upload without the model reading the page:
  1. stops if the document sources were edited after the last build;
  2. copies the newest <PREFIX>_ PDFs from upload_ready/ to /tmp/openclaw/uploads/;
  3. finds the form's real file fields (skipping autofill/import-resume boxes);
  4. sets each file straight into its field;
  5. verifies attachment and prints one line per file.

    python3 upload_docs.py applications/<folder> [--profile openclaw] [--target <tab>]
    python3 upload_docs.py applications/<folder> --list
    python3 upload_docs.py applications/<folder> --cv-input 2 --letter-input 3
    python3 upload_docs.py applications/<folder> --file <path> --input 4
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from approval import refuse_if_submitted
from config import candidate_first_name, file_prefix

try:
    import civil_service
except ImportError:
    civil_service = None

UPLOADS_DIR = Path("/tmp/openclaw/uploads")
UPLOAD_TIMEOUT_MS = 30000
SOURCE_SUFFIXES = (".html", ".css", ".tex", ".bib", ".sty")

SKIP_PATTERN = re.compile(r"\b(auto-?fill|auto fill|import|imports|importing|parse|parsing|populate|pre-?fill)\b")
CV_PATTERN = re.compile(r"\b(resume|résumé|cv|curriculum vitae)\b|resume")
LETTER_PATTERN = re.compile(r"\bcover(ing)?[ _-]?letter\b|coverletter")

LIST_INPUTS_JS = r"""
const clean = (text) => (text || '').replace(/\s+/g, ' ').trim();
const inputs = Array.from(document.querySelectorAll('input[type="file"]'));
const selectorFor = (el, i) => {
  if (el.id && document.querySelectorAll('#' + CSS.escape(el.id)).length === 1) return '#' + CSS.escape(el.id);
  const byName = el.name && 'input[type="file"][name="' + CSS.escape(el.name) + '"]';
  if (byName && document.querySelectorAll(byName).length === 1) return byName;
  el.setAttribute('data-jh-upload', String(i));
  return 'input[type="file"][data-jh-upload="' + i + '"]';
};
const fields = inputs.map((el, i) => {
  const parts = Array.from(el.labels || []).map((l) => l.textContent);
  for (const id of (el.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean)) {
    parts.push(document.getElementById(id)?.textContent);
  }
  parts.push(el.getAttribute('aria-label'), el.getAttribute('title'));
  let context = '';
  let box = el.parentElement;
  for (let depth = 0; box && depth < 6; depth++, box = box.parentElement) {
    if (box.querySelectorAll('input[type="file"]').length > 1) break;
    const text = clean(box.innerText);
    if (text.length > 300) break;
    if (text) context = text;
  }
  return {
    number: i + 1, selector: selectorFor(el, i), id: el.id || '', name: el.name || '',
    label: clean(parts.filter(Boolean).join(' ')), context,
    accept: el.accept || '', files: Array.from(el.files || []).map((f) => f.name),
  };
});
const framed = Array.from(document.querySelectorAll('iframe')).length;
return { url: location.href, fields, framed, pageText: document.body.innerText };
"""

CHECK_JS = r"""
const field = document.querySelector(@SELECTOR@);
const name = @NAME@;
const text = document.body.innerText;
return {
  inField: field ? Array.from(field.files || []).map((f) => f.name).includes(name) : false,
  onPage: text.split(name).length - 1,
  startOnPage: text.includes(name.slice(0, 24)),
};
"""


def fail(message):
    sys.exit(f"STOP: {message}")


def browser_command(args, extra):
    command = ["openclaw", "browser", *extra]
    if args.profile:
        command += ["--browser-profile", args.profile]
    if args.target:
        command += ["--target-id", args.target]
    return command


def evaluate(args, js, expected_key):
    command = browser_command(args, ["evaluate", "--fn", js, "--json"])
    result = subprocess.run(command, capture_output=True, text=True, timeout=90)
    if result.returncode != 0:
        fail("could not read the page: " + (result.stderr or result.stdout).strip()[-300:])
    output = result.stdout
    data = json.loads(output[output.index("{"):])
    while isinstance(data, dict) and expected_key not in data:
        inner = data.get("result", data.get("value"))
        if inner is None:
            fail("unexpected browser output: " + output[:200])
        data = json.loads(inner) if isinstance(inner, str) else inner
    return data


def newest(folder, pattern):
    if not folder.exists():
        return None
    files = sorted(folder.glob(pattern), key=lambda p: p.stat().st_mtime, reverse=True)
    if len(files) > 1:
        print(f"note: several {pattern} files; using the newest, {files[0].name}")
    return files[0] if files else None


def check_built_after_edits(folder, pdf):
    """The PDF must be newer than every HTML/CSS or LaTeX source file."""
    changed = []
    for sub in ("docs", "latex"):
        src_dir = folder / sub
        if src_dir.is_dir():
            changed += [
                p.name
                for p in src_dir.glob("*")
                if p.suffix in SOURCE_SUFFIXES and p.stat().st_mtime > pdf.stat().st_mtime
            ]
    if changed:
        who = candidate_first_name()
        fail(
            f"{', '.join(sorted(changed))} changed after {pdf.name} was built. Run "
            f"application_docs.py build first (and send the new PDFs to {who} if the old ones were approved)."
        )


def kind_of(field):
    text = f"{field['label']} {field['context']}".lower()
    hints = f"{field['id']} {field['name']}".lower()
    if SKIP_PATTERN.search(text):
        return "skip"
    is_letter = bool(LETTER_PATTERN.search(text) or LETTER_PATTERN.search(hints))
    is_cv = bool(CV_PATTERN.search(text) or CV_PATTERN.search(hints))
    if is_letter and is_cv:
        return "unclear"
    return "letter" if is_letter else "cv" if is_cv else "other"


def describe(fields):
    lines = []
    for field in fields:
        name = field["label"] or field["context"][:80] or "(no label)"
        attached = f"; attached now: {', '.join(field['files'])}" if field["files"] else ""
        lines.append(f"  {field['number']}. \"{name}\" [{field['selector']}] -> {field['kind']}{attached}")
    return "\n".join(lines)


def pick(fields, kind, chosen_number):
    if chosen_number:
        matches = [f for f in fields if f["number"] == chosen_number]
        if not matches:
            fail(f"there is no file field number {chosen_number}.\n" + describe(fields))
        return matches[0]
    matches = [f for f in fields if f["kind"] == kind]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        fail(
            f"several fields look like the {kind} field. Run again with "
            f"--{'cv' if kind == 'cv' else 'letter'}-input <number>:\n" + describe(fields)
        )
    usable = [f for f in fields if f["kind"] != "skip"]
    if kind == "cv" and len(usable) == 1 and usable[0]["kind"] in ("other", "unclear"):
        return usable[0]
    return None


def attach(args, path, field):
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    staged = UPLOADS_DIR / path.name
    shutil.copyfile(path, staged)
    command = browser_command(
        args,
        ["upload", str(staged), "--element", field["selector"], "--timeout-ms", str(UPLOAD_TIMEOUT_MS)],
    )
    result = subprocess.run(command, capture_output=True, text=True, timeout=UPLOAD_TIMEOUT_MS / 1000 + 30)
    if result.returncode != 0:
        return "FAILED", (result.stderr or result.stdout).strip()[-300:]
    check_js = CHECK_JS.replace("@SELECTOR@", json.dumps(field["selector"])).replace("@NAME@", json.dumps(path.name))
    for _ in range(6):
        time.sleep(2)
        state = evaluate(args, check_js, "inField")
        if state["inField"] or state["onPage"]:
            where = "in the file field" if state["inField"] else "by name on the page"
            warning = ""
            if state["onPage"] > 1:
                warning = " WARNING: the name appears more than once; remove any older copy in the portal."
            return "ATTACHED", f"checked {where}.{warning}"
        if state["startOnPage"]:
            return "ATTACHED", "checked: the start of the file name is shown on the page."
    return "NOT CONFIRMED", "the upload command succeeded but the page does not show the file."


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", help="the application folder, e.g. applications/1234_acme_analyst")
    parser.add_argument("--profile", help="browser profile (e.g. openclaw or chrome)")
    parser.add_argument("--target", help="tab id or label, if more than one tab is open")
    parser.add_argument("--list", action="store_true", help="only show the file fields; upload nothing")
    parser.add_argument("--cv-input", type=int, help="field number for the CV (from --list)")
    parser.add_argument("--letter-input", type=int, help="field number for the cover letter (from --list)")
    parser.add_argument("--replace", action="store_true", help="upload again a file the page already shows")
    parser.add_argument("--file", help="another document to attach (a paper, a transcript)")
    parser.add_argument("--input", type=int, help="with --file: the field number to attach it to")
    args = parser.parse_args()

    folder = Path(args.folder).resolve()
    if not folder.is_dir():
        fail(f"{folder} is not an application folder.")
    refuse_if_submitted(folder)

    page = evaluate(args, LIST_INPUTS_JS, "fields")
    fields = page["fields"]
    for field in fields:
        field["kind"] = kind_of(field)
    if not fields:
        frames = " The page has frames; the field may be inside one." if page.get("framed") else ""
        fail(
            "no file field on this page. If files are added with an Upload button that creates the field "
            "only when clicked, use the browser upload action with paths from /tmp/openclaw/uploads/ and "
            f"ref = that button, in one call.{frames}"
        )

    if args.list:
        print(f"File fields on {page['url'].split('?')[0]}:\n{describe(fields)}")
        return
    if civil_service:
        civil_service.check_upload_page(folder, page["url"])

    prefix = file_prefix()
    jobs = []
    if args.file:
        if not args.input:
            fail("--file needs --input <field number> (see --list).")
        path = Path(args.file)
        if not path.is_file():
            fail(f"{path} not found.")
        jobs.append(("Document", path, pick(fields, None, args.input)))
    else:
        upload_ready = folder / "upload_ready"
        cv = newest(upload_ready, f"{prefix}_CV_*.pdf")
        if not cv:
            fail(f"no {prefix}_CV_*.pdf in {upload_ready}. Build the documents first.")
        letter = newest(upload_ready, f"{prefix}_Cover_Letter_*.pdf")
        check_built_after_edits(folder, cv)
        cv_field = pick(fields, "cv", args.cv_input)
        if not cv_field:
            fail("no field for the CV found. Run again with --cv-input <number>:\n" + describe(fields))
        jobs.append(("CV", cv, cv_field))
        letter_field = pick(fields, "letter", args.letter_input) if letter else None
        if letter_field and letter_field["number"] == cv_field["number"]:
            fail("the CV and the cover letter would go into the same field:\n" + describe(fields))
        if letter_field:
            jobs.append(("Cover letter", letter, letter_field))
        elif letter:
            print(
                "note: no cover-letter upload field. If the form has a text box for it, paste the .txt "
                "from upload_ready/."
            )

    for label, path, field in jobs:
        field_name = field["label"] or field["context"][:60] or f"field {field['number']}"
        if (path.name in field["files"] or path.name in page["pageText"]) and not args.replace:
            print(
                f"ALREADY ATTACHED {label}: {path.name} -> \"{field_name}\". Not uploaded again "
                "(after a rebuild: remove the old file in the portal, then run with --replace)."
            )
            continue
        status, detail = attach(args, path, field)
        print(f"{status} {label}: {path.name} -> \"{field_name}\" ({detail})")
        if status != "ATTACHED":
            sys.exit(1)


if __name__ == "__main__":
    main()
