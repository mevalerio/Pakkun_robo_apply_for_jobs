#!/usr/bin/env python3
"""Record what is filled in on the current application form page.

Reads every field of the page open in the browser (labels and current values)
without the model reading the page, and appends them to:
    applications/<folder>/form_answers_submitted.txt

Run it once per form page, after filling it and before moving on, and once
more on the portal's review page before submitting:

    python3 form_record.py applications/<folder> --page "Personal details" \
        [--profile openclaw] [--target <tab id or label>]

Passwords are never recorded. Required fields left empty are marked
"!! MISSING (required)" and the script exits with an error. Right-to-work and
sponsorship yes/no answers are cross-checked against form_answers.json for the
job's country.
"""

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from approval import MISSING_MARK, refuse_if_submitted
from config import WORKSPACE, candidate_first_name

try:
    import civil_service
except ImportError:
    civil_service = None

OUTPUT_NAME = "form_answers_submitted.txt"
ANSWERS_FILE = WORKSPACE / "form_answers.json"

COLLECT_FIELDS_JS = r"""
const clean = (text) => (text || '').replace(/\s+/g, ' ').trim();
const docs = [document];
for (const frame of document.querySelectorAll('iframe')) {
  try { if (frame.contentDocument) docs.push(frame.contentDocument); } catch (e) {}
}
const visible = (el) => {
  const style = el.ownerDocument.defaultView.getComputedStyle(el);
  const box = el.getBoundingClientRect();
  return style.display !== 'none' && style.visibility !== 'hidden' && (box.width > 0 || box.height > 0);
};
const labelOf = (el) => {
  const doc = el.ownerDocument;
  const ids = (el.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean);
  const byIds = clean(ids.map((id) => doc.getElementById(id)?.textContent).join(' '));
  if (byIds) return byIds;
  if (el.getAttribute('aria-label')) return clean(el.getAttribute('aria-label'));
  if (el.id) {
    const forLabel = doc.querySelector('label[for="' + CSS.escape(el.id) + '"]');
    if (forLabel) return clean(forLabel.textContent);
  }
  const wrapping = el.closest('label');
  if (wrapping) return clean(wrapping.textContent);
  const group = el.closest('[role="group"], [role="radiogroup"], fieldset');
  const legend = group?.querySelector('legend, [id$="label"], label');
  if (legend) return clean(legend.textContent);
  return clean(el.getAttribute('placeholder') || el.getAttribute('title') || el.name || el.id);
};
const sectionOf = (el) => {
  const fieldset = el.closest('fieldset');
  const legend = fieldset?.querySelector('legend');
  return legend ? clean(legend.textContent) : '';
};
const isRequired = (el, label) => {
  if (el.required || el.getAttribute('aria-required') === 'true') return true;
  if (el.closest('[aria-required="true"]')) return true;
  return /\*/.test(label);
};
const PLACEHOLDER = /^(select|please select|choose|start typing|search)\b/i;
const shownChoice = (el, label) => {
  const multi = el.closest('[data-automation-id="multiSelectContainer"], [data-automation-id="multiselectInputContainer"]');
  if (multi) {
    const selected = Array.from(multi.querySelectorAll('[data-automation-id="selectedItem"], [data-automation-id="promptOption"]'))
      .map((x) => clean(x.textContent)).filter(Boolean);
    if (selected.length) return selected.join(', ');
  }
  let box = el.parentElement;
  for (let depth = 0; box && depth < 4; depth++, box = box.parentElement) {
    const text = clean(box.innerText).replace(label, '').replace(/^\*\s*/, '').trim();
    if (text.length > 200) break;
    if (text) return PLACEHOLDER.test(text) ? '' : text;
  }
  return '';
};
const optionsOf = (el, type) => {
  const doc = el.ownerDocument;
  const sameName = el.name ? Array.from(doc.querySelectorAll('input[type="' + type + '"][name="' + CSS.escape(el.name) + '"]')) : [];
  if (sameName.length > 1) return sameName;
  const container = el.closest('[role="group"], [role="radiogroup"], fieldset');
  const inContainer = container ? Array.from(container.querySelectorAll('input[type="' + type + '"]')) : [];
  return inContainer.length > 1 ? inContainer : [el];
};
const fields = [];
const seenOptions = new Set();
for (const doc of docs) {
  for (const el of doc.querySelectorAll('input, select, textarea, [contenteditable="true"], [role="combobox"], [role="listbox"], button[aria-haspopup="listbox"], [role="button"][aria-haspopup="listbox"]')) {
    const tag = el.tagName.toLowerCase();
    const type = (el.getAttribute('type') || '').toLowerCase();
    if (type === 'hidden' || type === 'submit' ||
        (type === 'button' && !el.matches('button[aria-haspopup="listbox"], [role="button"][aria-haspopup="listbox"]')) ||
        type === 'reset' || type === 'image') continue;
    if (type !== 'file' && !visible(el)) continue;
    let value = '';
    if (type === 'password') value = '[password, not recorded]';
    else if (type === 'checkbox') {
      if (seenOptions.has(el)) continue;
      const group = el.required ? [el] : optionsOf(el, 'checkbox').filter((x) => !x.required);
      group.forEach((x) => seenOptions.add(x));
      const selected = group.filter((x) => x.checked).map((x) => labelOf(x) || x.value);
      const container = el.closest('[role="group"], fieldset');
      const question = (group.length > 1 && clean(container?.querySelector('legend, [id$="label"]')?.textContent)) || labelOf(el);
      const groupRequired = group.some((x) => isRequired(x, labelOf(x)));
      fields.push([sectionOf(el), question, selected.join(', ') || '(none selected)', groupRequired]);
      continue;
    }
    else if (type === 'radio') {
      if (seenOptions.has(el)) continue;
      const options = optionsOf(el, 'radio');
      options.forEach((x) => seenOptions.add(x));
      const checked = options.find((x) => x.checked);
      const group = el.closest('[role="radiogroup"], fieldset');
      const question = clean(group?.querySelector('legend')?.textContent || group?.getAttribute('aria-label')) || labelOf(el);
      const groupRequired = isRequired(el, question) || options.some((x) => x.required);
      if (!checked) { fields.push([sectionOf(el), question, '(none selected)', groupRequired]); continue; }
      const optionLabel = checked.id && doc.querySelector('label[for="' + CSS.escape(checked.id) + '"]');
      value = clean(optionLabel?.textContent || checked.closest('label')?.textContent || checked.value);
      fields.push([sectionOf(el), question, value, groupRequired]);
      continue;
    }
    else if (type === 'file') {
      value = Array.from(el.files || []).map((f) => f.name).join(', ');
      if (!value) {
        const upload = el.closest('[data-automation-id="attachments-FileUpload"], [data-automation-id="file-upload-drop-zone"], [data-automation-id^="formField-"]');
        value = Array.from(upload?.querySelectorAll('[data-automation-id="file-upload-item-name"]') || [])
          .map((x) => clean(x.textContent)).filter(Boolean).join(', ');
      }
      if (!value) {
        const dropzone = el.closest('[class*="dropzone"], [role="status"]') || el.parentElement;
        value = clean(dropzone?.querySelector('[role="status"]')?.textContent || '');
      }
      if (!value) value = '(no file chosen)';
    }
    else if (tag === 'select') value = Array.from(el.selectedOptions).map((o) => clean(o.textContent)).join(', ');
    else if (tag === 'input' || tag === 'textarea') {
      value = el.value;
      if (!value && (el.getAttribute('role') === 'combobox' || el.hasAttribute('aria-autocomplete') || el.closest('[data-automation-id="multiSelectContainer"], [data-automation-id="multiselectInputContainer"]'))) {
        value = shownChoice(el, labelOf(el));
      }
    }
    else if (tag === 'button' || el.getAttribute('role') === 'button') {
      const label = labelOf(el);
      value = clean(el.textContent).replace(label, '').trim() || clean(el.getAttribute('aria-label')).replace(label, '').trim();
      if (el.closest('[role="combobox"]')) continue;
    }
    else value = clean(el.getAttribute('aria-valuetext') || el.textContent);
    const label = labelOf(el);
    fields.push([sectionOf(el), label, (value || '').trim() || '(empty)', isRequired(el, label)]);
  }
}
if (!fields.length) {
  for (const doc of docs) {
    for (const term of doc.querySelectorAll('dt')) {
      const definition = term.nextElementSibling;
      if (!definition || definition.tagName.toLowerCase() !== 'dd') continue;
      fields.push(['', clean(term.textContent), clean(definition.textContent), false]);
    }
  }
}
return { url: location.href, title: document.title, fields };
"""


def fail(message):
    sys.exit(f"STOP: {message}")


def read_page(profile, target):
    command = ["openclaw", "browser", "evaluate", "--fn", COLLECT_FIELDS_JS, "--json"]
    if profile:
        command += ["--browser-profile", profile]
    if target:
        command += ["--target-id", target]
    result = subprocess.run(command, capture_output=True, text=True, timeout=90)
    if result.returncode != 0:
        fail("could not read the page: " + (result.stderr or result.stdout).strip()[-300:])
    output = result.stdout
    data = json.loads(output[output.index("{"):])
    while isinstance(data, dict) and "fields" not in data:
        inner = data.get("result", data.get("value"))
        if inner is None:
            fail("unexpected browser output: " + output[:200])
        data = json.loads(inner) if isinstance(inner, str) else inner
    return data


EMPTY_VALUES = re.compile(
    r"^(\(empty\)|\(none selected\)|\(no file chosen\)|not ticked|-+|"
    r"(please )?(select|choose)( one| an option| \.\.\.)?\.*)$",
    re.IGNORECASE,
)


def is_empty(value):
    return bool(EMPTY_VALUES.match(value.strip()))


def missing_required(fields):
    return [
        label or "(unlabelled field)"
        for _, label, value, required in fields
        if required and is_empty(value)
    ]


def format_block(page_name, data):
    parts = urlsplit(data.get("url", ""))
    where = f"{parts.netloc}{parts.path}"
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [f"=== Page: {page_name} | {stamp} | {where}"]
    if data.get("title"):
        lines.append(f"Title: {data['title']}")
    for section, label, value, required in data["fields"]:
        label = label or "(unlabelled field)"
        if section and section != label:
            label = f"{section} > {label}"
        value = value.replace("\n", " / ")
        mark = f" {MISSING_MARK}" if required and is_empty(value) else ""
        lines.append(f"{label}: {value}{mark}")
    lines.append("")
    return "\n".join(lines) + "\n"


RIGHT_TO_WORK_PATTERNS = tuple(
    re.compile(pattern)
    for pattern in (
        r"\bright to work\b",
        r"\b(?:authorised|authorized) to work\b",
        r"\beligible to work\b",
        r"\bwork permit\b",
        r"\bpermit to work\b",
        r"\bentitled to work\b",
    )
)


def _yn(value):
    low = str(value or "").strip().lower()
    if low.startswith("yes"):
        return "yes"
    if low.startswith("no"):
        return "no"
    return None


def expected_work_answers(country):
    """Derive expected yes/no right-to-work & sponsorship answers from form_answers.json."""
    if not country or not ANSWERS_FILE.exists():
        return {}
    answers = json.loads(ANSWERS_FILE.read_text(encoding="utf-8")).get("answers", {})
    prefix = f"{country.lower()}_work."
    expected = {}
    for key, entry in answers.items():
        if not key.startswith(prefix):
            continue
        suffix = key[len(prefix):]
        yn = _yn(entry.get("value"))
        if not yn:
            continue
        if "right_to_work" in suffix or "authorized" in suffix or "authorised" in suffix:
            expected.setdefault("right_to_work", yn)
        elif "sponsor" in suffix:
            expected.setdefault("sponsorship", yn)
    return expected


def right_to_work_warnings(folder, fields):
    """Flag yes/no answers that contradict stored answers for the job's country."""
    country_file = folder / "job_country.json"
    if not country_file.exists():
        return ["job country not recorded (run job_country.py); right-to-work answers not checked"]
    country = json.loads(country_file.read_text(encoding="utf-8")).get("applying_for")
    expected = expected_work_answers(country)
    if not expected:
        return []
    warnings = []
    for _, label, value, _ in fields:
        question = label.lower()
        if any(pattern.search(question) for pattern in RIGHT_TO_WORK_PATTERNS):
            kind = "right_to_work"
        elif "sponsor" in question:
            kind = "sponsorship"
        else:
            continue
        if kind not in expected:
            continue
        given = _yn(value)
        if given and given != expected[kind]:
            warnings.append(
                f"'{label}: {value}' contradicts the {country} answer (expected {expected[kind].title()})"
            )
    return warnings


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", help="the application folder, e.g. applications/1234_acme_analyst")
    parser.add_argument("--page", required=True, help="name of the form page or step, e.g. 'My Experience'")
    parser.add_argument("--profile", help="browser profile (e.g. openclaw or chrome)")
    parser.add_argument("--target", help="tab id or label, if more than one tab is open")
    args = parser.parse_args()

    folder = Path(args.folder).resolve()
    if not folder.is_dir():
        fail(f"{folder} is not an application folder.")
    refuse_if_submitted(folder)
    data = read_page(args.profile, args.target)
    if not data["fields"]:
        fail("no form fields found on this page; is the right tab active?")
    output = folder / OUTPUT_NAME
    warnings = right_to_work_warnings(folder, data["fields"])
    civil_problems, civil_notes = civil_service.form_problems(folder, data["fields"]) if civil_service else ([], [])
    warnings += civil_problems

    block = format_block(args.page, data)
    if warnings:
        block = block.rstrip("\n") + "\n" + "".join(f"!! CHECK: {w}\n" for w in warnings) + "\n"
    if civil_notes:
        block = block.rstrip("\n") + "\n" + "".join(f"NOTE: {n}\n" for n in civil_notes) + "\n"
    with open(output, "a", encoding="utf-8") as handle:
        handle.write(block)
    print(f"saved {len(data['fields'])} fields from page '{args.page}' to {output}")
    for warning in warnings:
        print(f"CHECK: {warning}. Fix the form before continuing.")
    who = candidate_first_name()
    for note in civil_notes:
        print(f"NOTE: {note}")
    if civil_problems:
        fail(
            f"this Civil Service page identifies {who} or is over a word limit (see CHECK above). "
            "Fix the text in the form, then record this page again."
        )
    missing = missing_required(data["fields"])
    if missing:
        fail(
            f"{len(missing)} required field(s) on this page are empty: {'; '.join(missing)}. "
            "Fill them (look the answers up with form_answers.py), then record this page again. "
            "Do not move on or submit while a required field is empty."
        )


if __name__ == "__main__":
    main()
