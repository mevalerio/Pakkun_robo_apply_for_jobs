#!/usr/bin/env python3
"""Save a STAR example given by the candidate, so future applications find it.

Writes the example as its own file in profile/star/ (one file per example, so
memory search ranks each one individually), lists it in profile/24_star_examples.md
and profile/INDEX.md, records its source, and re-indexes the agent's memory search:

    python3 star_examples.py add --title "Short title" \
        --situation "..." --task "..." --action "..." --result "..." \
        --competencies "stakeholder management, data analysis" \
        --source "Candidate, 2026-12-10, for applications/<folder>"
    python3 star_examples.py list

Existing examples are never changed: "add" refuses a title that already exists.
"""

import argparse
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

from config import WORKSPACE, agent_id, candidate_first_name, channel_phrase

STAR_DIR = WORKSPACE / "profile" / "star"
LIST_FILE = WORKSPACE / "profile" / "24_star_examples.md"
INDEX_FILE = WORKSPACE / "profile" / "INDEX.md"
HEADING = re.compile(r"^# STAR ([A-Z]+)\. (.+)$", re.MULTILINE)


def fail(message):
    sys.exit(f"STOP: {message}")


def examples():
    """(letter, title) of every saved example, in letter order (A..Z, then AA...)."""
    if not STAR_DIR.exists():
        return []
    found = []
    for path in STAR_DIR.glob("*.md"):
        match = HEADING.search(path.read_text(encoding="utf-8"))
        if match:
            found.append((match.group(1), match.group(2).strip()))
    return sorted(found, key=lambda item: (len(item[0]), item[0]))


def next_letter(count):
    """A..Z, then AA, AB, ..."""
    label = ""
    while True:
        label = chr(ord("A") + count % 26) + label
        count = count // 26 - 1
        if count < 0:
            return label


def one_line(text):
    return re.sub(r"\s+", " ", text).strip()


def update_lists(letter, title, file_name):
    """Add the example to profile/24_star_examples.md and profile/INDEX.md."""
    LIST_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not LIST_FILE.exists():
        LIST_FILE.write_text("# STAR Examples\n\n", encoding="utf-8")
    with open(LIST_FILE, "a", encoding="utf-8") as handle:
        handle.write(f"- {letter}. {title}: `star/{file_name}`\n")
    if INDEX_FILE.exists():
        text = INDEX_FILE.read_text(encoding="utf-8")
        text, listed = re.subn(
            r"^(- `24_star_examples\.md`: .*)$",
            lambda match: f"{match.group(1)}; {letter}. {title}",
            text,
            count=1,
            flags=re.MULTILINE,
        )
        INDEX_FILE.write_text(text, encoding="utf-8")
        if not listed:
            print(f"NOTE: the sub-topic line for 24_star_examples.md was not found in {INDEX_FILE.name}.")


def reindex():
    """Re-index the Job Hunter agent's memory search so the new example is searchable."""
    aid = agent_id()
    openclaw = shutil.which("openclaw")
    if not openclaw:
        print(f"WARNING: openclaw not found in PATH. Run: openclaw memory index --agent {aid}")
        return
    result = subprocess.run(
        [openclaw, "memory", "index", "--agent", aid],
        capture_output=True, text=True, timeout=600,
    )
    last_line = (result.stdout.strip().splitlines() or [""])[-1]
    if result.returncode != 0:
        print(
            f"WARNING: the memory index was not updated. Run: openclaw memory index --agent {aid}\n"
            + (result.stderr or result.stdout).strip()[-300:]
        )
    else:
        print(last_line or "Memory index updated.")


def command_add(args):
    fields = {"Situation": args.situation, "Task": args.task, "Action": args.action, "Result": args.result}
    empty = [name for name, value in fields.items() if not value.strip()]
    if empty:
        who = candidate_first_name()
        where = channel_phrase()
        fail(f"{', '.join(empty)} missing. Ask {who} for it {where}; do not fill it in yourself.")
    title = one_line(args.title)
    saved = examples()
    if any(old.casefold() == title.casefold() for _, old in saved):
        fail(
            f"an example titled '{title}' already exists. Existing examples are never changed; "
            "give the new one a different title."
        )
    STAR_DIR.mkdir(parents=True, exist_ok=True)
    letter = next_letter(len(saved))
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60] or "example"
    path = STAR_DIR / f"{letter}_{slug}.md"
    lines = [f"# STAR {letter}. {title}", ""]
    lines += [f"**{name}:** {one_line(value)}\n" for name, value in fields.items()]
    if args.competencies:
        lines.append(f"**Competencies:** {one_line(args.competencies)}\n")
    lines.append(f"**Source:** {one_line(args.source)}; saved {date.today().isoformat()}.")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    update_lists(letter, title, path.name)
    print(f"SAVED {letter}. {title} in {path.relative_to(WORKSPACE)}")
    if args.no_index:
        print("Memory index not updated (--no-index).")
    else:
        reindex()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add", help="save a new STAR example and re-index memory search")
    add.add_argument("--title", required=True, help="short title, e.g. 'Survey design for SME programme'")
    for name in ("situation", "task", "action", "result"):
        add.add_argument(f"--{name}", required=True, help=f"{name}, in the candidate's own facts")
    add.add_argument("--competencies", default="", help="comma-separated competencies it shows")
    add.add_argument("--source", required=True, help="who gave it and when")
    add.add_argument("--no-index", action="store_true", help="do not re-index (testing only)")
    commands.add_parser("list", help="list the saved examples")
    args = parser.parse_args()

    if args.command == "add":
        command_add(args)
    else:
        for letter, title in examples():
            print(f"{letter}. {title}")


if __name__ == "__main__":
    main()
