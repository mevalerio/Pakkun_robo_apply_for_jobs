#!/usr/bin/env python3
"""Look up and maintain confirmed job-application form answers.

The answers live in form_answers.json next to this script.

Rules enforced here:
- Existing answers are never overwritten by "add".
- A value can only change through "correct", which needs a reason and
  keeps the old value in the entry's history.
- Locked answers can never change. Every email address is locked.
  A fingerprint of each locked value is kept in form_answers.lock.json.
  Every command checks the fingerprints first and refuses to run if a
  locked value was altered in any way.
- Right-to-work answers (<country>_work.*) are scoped to the job's country
  recorded by job_country.py.

Examples:
    python3 form_answers.py list
    python3 form_answers.py search postcode
    python3 form_answers.py get address.postcode
    python3 form_answers.py add salary.current --label "Current salary" \
        --value "..." --source "Candidate confirmed"
    python3 form_answers.py correct contact.phone --value "..." \
        --reason "Candidate updated phone number"
    python3 form_answers.py alias uk_work.right_to_work "Eligible to work in the UK"
    python3 form_answers.py verify
"""

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from datetime import date
from pathlib import Path

from config import (
    WORKSPACE,
    candidate_first_name,
    channel_phrase,
    doc_engine,
    load_config,
    onboarding_complete,
)

DATA_FILE = WORKSPACE / "form_answers.json"
LOCK_FILE = WORKSPACE / "form_answers.lock.json"

WORK_KEY_RE = re.compile(r"^([a-z]{2})_work\.")


def load_data():
    if not DATA_FILE.exists():
        return {"answers": {}}
    with open(DATA_FILE, encoding="utf-8") as handle:
        return json.load(handle)


def save_data(data):
    """Write to a temporary file first so a crash cannot corrupt the data."""
    file_descriptor, temp_path = tempfile.mkstemp(dir=DATA_FILE.parent, suffix=".tmp")
    with os.fdopen(file_descriptor, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    os.replace(temp_path, DATA_FILE)


def fingerprint(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def load_locks():
    if not LOCK_FILE.exists():
        return {}
    with open(LOCK_FILE, encoding="utf-8") as handle:
        return json.load(handle)


def save_locks(locks):
    """Same safe write as save_data; the lock file is kept read-only."""
    file_descriptor, temp_path = tempfile.mkstemp(dir=LOCK_FILE.parent, suffix=".tmp")
    with os.fdopen(file_descriptor, "w", encoding="utf-8") as handle:
        json.dump(locks, handle, indent=2, sort_keys=True)
        handle.write("\n")
    os.chmod(temp_path, 0o444)
    os.replace(temp_path, LOCK_FILE)


def is_email_key(key):
    return key == "email" or key.endswith(".email")


def check_locks(answers, locks):
    """Stop everything if a locked value is missing or was altered."""
    problems = []
    for key, expected in sorted(locks.items()):
        if key not in answers:
            problems.append(f"{key} is missing")
        elif fingerprint(answers[key]["value"]) != expected:
            problems.append(f"{key} was altered")
    for key in sorted(answers):
        if is_email_key(key) and key not in locks:
            problems.append(f"{key} is an email address but is not locked")
    if problems:
        who = candidate_first_name()
        where = channel_phrase()
        sys.exit(
            "LOCKED VALUE PROBLEM: " + "; ".join(problems) + ".\n"
            "STOP. Do not fill any form and do not try to repair this.\n"
            f"Tell {who} {where} exactly what this message says."
        )


def lock_key(key, answers, locks):
    locks[key] = fingerprint(answers[key]["value"])
    save_locks(locks)


def print_entry(key, entry, locked=False):
    print(f"{key}")
    print(f"  label: {entry['label']}")
    print(f"  value: {entry['value']}")
    for name in ("formats", "also_asked_as", "note", "confirmed", "source"):
        if entry.get(name):
            print(f"  {name}: {entry[name]}")
    if locked:
        print("  locked: yes, this value can never be changed")


def command_list(answers, _args):
    for key in sorted(answers):
        print(f"{key} = {answers[key]['value']}")


def is_work_key(key):
    return bool(WORK_KEY_RE.match(key))


def work_country_code(key):
    match = WORK_KEY_RE.match(key)
    return match.group(1).upper() if match else None


def job_country(application):
    """The country recorded by job_country.py for this application, or stop."""
    if not application:
        sys.exit(
            "STOP: right-to-work answers depend on the job's country. Run again with "
            "--application applications/<folder> (after python3 job_country.py)."
        )
    path = Path(application) / "job_country.json"
    if not path.exists():
        sys.exit(f"STOP: no job country recorded for {application}. Run python3 job_country.py first.")
    return json.loads(path.read_text(encoding="utf-8")).get("applying_for")


def filter_by_country(keys, application):
    """Keep only the right-to-work answers matching the job's country."""
    if not any(is_work_key(key) for key in keys):
        return keys
    country = job_country(application)
    country_upper = (country or "").strip().upper()
    kept = [
        key for key in keys
        if not is_work_key(key) or (country_upper and work_country_code(key) == country_upper)
    ]
    has_country_work = any(is_work_key(key) and work_country_code(key) == country_upper for key in kept)
    if not country_upper or not has_country_work:
        who = candidate_first_name()
        print(
            f"NOTE: job country is {country or 'not decided'}: no right-to-work answers are stored for it. "
            f"Infer from citizenship.nationalities only if certain; otherwise ask {who} once and store it."
        )
    else:
        print(f"Job country: {country_upper} (right-to-work answers for {country_upper} jobs only)")
    return kept


def command_get(answers, args):
    if args.key not in answers:
        who = candidate_first_name()
        where = channel_phrase()
        sys.exit(f"NOT FOUND: {args.key}. Do not guess. Ask {who} {where}.")
    if not filter_by_country([args.key], args.application):
        sys.exit(f"REFUSED: {args.key} is for jobs in another country than this application's.")
    print_entry(args.key, answers[args.key], args.key in load_locks())


STOP_WORDS = {
    "a", "all", "an", "and", "any", "are", "can", "currently", "do", "does", "for",
    "full", "have", "hold", "i", "if", "in", "is", "list", "of", "on", "or",
    "out", "please", "select", "the", "this", "to", "uk", "us", "what", "where",
    "which", "will", "you", "your", "with", "time",
}


def searchable_text(key, entry):
    return " ".join([
        key.replace(".", " ").replace("_", " "),
        entry["label"],
        " ".join(entry.get("also_asked_as", [])),
    ]).lower()


def command_search(answers, args):
    """Exact phrase first; if nothing matches, every significant word must match."""
    wanted = args.text.lower().strip()
    matches = [key for key in sorted(answers) if wanted in searchable_text(key, answers[key])]
    if not matches:
        words = [word for word in re.findall(r"[a-z0-9]+", wanted) if word not in STOP_WORDS]
        if words:
            matches = [
                key for key in sorted(answers)
                if all(word in searchable_text(key, answers[key]) for word in words)
            ]
        if not matches and len(words) >= 2:
            scores = {
                key: sum(word in searchable_text(key, answers[key]) for word in words)
                for key in answers
            }
            best = max(scores.values(), default=0)
            if best >= 2:
                matches = [key for key in sorted(answers) if scores[key] == best]
    if not matches:
        who = candidate_first_name()
        sys.exit(
            f"NOT FOUND: '{args.text}'. Try once with other words (for example the key "
            f"topic only, such as 'sponsorship' or 'notice'). If still not found, infer the "
            f"answer from {who}'s material (CV/, profile/, stored answers), "
            "store it with 'add --source \"Inferred from <file>\"', and list it in the "
            "approval message. Handle salary per AGENTS.md."
        )
    for key in filter_by_country(matches, args.application):
        print_entry(key, answers[key], key in load_locks())


def command_alias(data, args):
    """Add another form wording to an existing answer. The value is not changed."""
    answers = data["answers"]
    if args.key not in answers:
        sys.exit(f"NOT FOUND: {args.key}.")
    aliases = answers[args.key].setdefault("also_asked_as", [])
    if args.wording in aliases:
        sys.exit(f"'{args.wording}' is already listed for {args.key}.")
    aliases.append(args.wording)
    save_data(data)
    print(f"ALIAS ADDED: '{args.wording}' now finds {args.key}")


def command_add(data, args):
    answers = data["answers"]
    if args.key in answers:
        who = candidate_first_name()
        sys.exit(
            f"REFUSED: {args.key} already exists with value "
            f"'{answers[args.key]['value']}'. Existing answers are not amended. "
            f"Use 'correct' only if {who} says the stored value is a mistake."
        )
    entry = {
        "label": args.label,
        "value": args.value,
        "confirmed": date.today().isoformat(),
        "source": args.source,
    }
    if args.also_asked_as:
        entry["also_asked_as"] = args.also_asked_as
    if args.note:
        entry["note"] = args.note
    answers[args.key] = entry
    save_data(data)
    print(f"ADDED: {args.key} = {args.value}")
    if is_email_key(args.key):
        lock_key(args.key, answers, load_locks())
        print(f"LOCKED: {args.key} is an email address and can never be changed")


def command_correct(data, args):
    answers = data["answers"]
    if args.key not in answers:
        sys.exit(f"NOT FOUND: {args.key}. Use 'add' for new answers.")
    if args.key in load_locks():
        who = candidate_first_name()
        sys.exit(
            f"REFUSED: {args.key} is locked and can never be changed. "
            f"Do not edit the file to get around this. If {who} asks for a "
            "change, tell them only they can do it by hand (see AGENTS.md)."
        )
    entry = answers[args.key]
    entry.setdefault("history", []).append(
        {
            "old_value": entry["value"],
            "replaced_on": date.today().isoformat(),
            "reason": args.reason,
        }
    )
    entry["value"] = args.value
    entry["confirmed"] = date.today().isoformat()
    save_data(data)
    print(f"CORRECTED: {args.key} = {args.value}")


def command_lock(data, args):
    answers = data["answers"]
    if args.key not in answers:
        sys.exit(f"NOT FOUND: {args.key}.")
    locks = load_locks()
    if args.key in locks:
        sys.exit(f"{args.key} is already locked.")
    lock_key(args.key, answers, locks)
    print(f"LOCKED: {args.key} can never be changed")


def command_verify(answers, _args):
    """Locks were already checked in main(); also check base CV if onboarding is complete."""
    cfg = load_config()
    locks = load_locks()
    for key in sorted(locks):
        print(f"OK locked and unchanged: {key} = {answers[key]['value']}")
    if "contact.email" not in answers:
        print("NOTE: contact.email is not stored yet (complete onboarding first).")
        return
    email = answers["contact.email"]["value"]
    engine = doc_engine(cfg)
    cv_file = (WORKSPACE / "CV_html" / "cv.html") if engine == "html" else (WORKSPACE / "CV_latex" / "cv-llt.tex")
    if onboarding_complete(cfg) and cv_file.exists():
        content = cv_file.read_text(encoding="utf-8")
        # Templates may use @EMAIL@ placeholder (filled dynamically by application_docs.py new).
        if email not in content and "@EMAIL@" not in content:
            who = candidate_first_name(cfg)
            where = channel_phrase(cfg)
            sys.exit(
                f"PROBLEM: {cv_file.relative_to(WORKSPACE)} does not contain {email} or @EMAIL@. "
                f"STOP and tell {who} {where}."
            )
        print(f"OK {cv_file.relative_to(WORKSPACE)} matches locked email")


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("list", help="show every key and value")

    get_parser = commands.add_parser("get", help="show one answer by exact key")
    get_parser.add_argument("key")
    get_parser.add_argument("--application", help="application folder; needed for right-to-work answers")

    search_parser = commands.add_parser("search", help="find answers by key, label or form wording")
    search_parser.add_argument("text")
    search_parser.add_argument("--application", help="application folder; needed for right-to-work answers")

    add_parser = commands.add_parser("add", help="store a NEW answer")
    add_parser.add_argument("key", help="lowercase section.name, e.g. salary.current")
    add_parser.add_argument("--label", required=True)
    add_parser.add_argument("--value", required=True)
    add_parser.add_argument("--source", required=True, help="who confirmed it and where")
    add_parser.add_argument("--also-asked-as", nargs="*", default=[])
    add_parser.add_argument("--note", default="")

    correct_parser = commands.add_parser("correct", help="fix a stored answer confirmed to be wrong")
    correct_parser.add_argument("key")
    correct_parser.add_argument("--value", required=True)
    correct_parser.add_argument("--reason", required=True)

    alias_parser = commands.add_parser("alias", help="add another form wording to an existing answer")
    alias_parser.add_argument("key")
    alias_parser.add_argument("wording")

    lock_parser = commands.add_parser("lock", help="make an answer permanent (cannot be undone here)")
    lock_parser.add_argument("key")

    commands.add_parser("verify", help="check that locked answers are unchanged")
    return parser


def main():
    args = build_parser().parse_args()
    data = load_data()
    answers = data.setdefault("answers", {})
    if args.command != "lock":
        check_locks(answers, load_locks())

    if args.command == "list":
        command_list(answers, args)
    elif args.command == "get":
        command_get(answers, args)
    elif args.command == "search":
        command_search(answers, args)
    elif args.command == "add":
        command_add(data, args)
    elif args.command == "correct":
        command_correct(data, args)
    elif args.command == "alias":
        command_alias(data, args)
    elif args.command == "lock":
        command_lock(data, args)
    elif args.command == "verify":
        command_verify(answers, args)


if __name__ == "__main__":
    main()
