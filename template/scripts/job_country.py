#!/usr/bin/env python3
"""Record which country a job is in, so right-to-work answers match it.

Reads the job's location from schema.org JobPosting JSON-LD data on the job
page (or open browser tab) and writes applications/<folder>/job_country.json:

    {"countries_in_advert": ["UK", "US"], "applying_for": "UK", "source": "..."}

    python3 job_country.py applications/<folder> --url <job link>
    python3 job_country.py applications/<folder> --browser [--profile openclaw] [--target <tab>]
    python3 job_country.py applications/<folder> --set UK --source "advert says London"

If the candidate's home_country (from config.json) is among the countries,
applying_for defaults to it. If there is exactly one country, it is that one.
Otherwise applying_for stays empty and right-to-work lookups ask for a decision.
"""

import argparse
import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

from config import candidate_first_name, home_country

OUTPUT_NAME = "job_country.json"

COUNTRY_NAMES = {
    "UK": ("gb", "gbr", "uk", "united kingdom", "great britain", "england", "scotland", "wales",
           "northern ireland", "london", "manchester", "edinburgh", "birmingham"),
    "US": ("us", "usa", "united states", "united states of america", "u.s.", "u.s.a."),
    "CA": ("ca", "can", "canada", "toronto", "vancouver", "montreal"),
    "AU": ("au", "aus", "australia", "sydney", "melbourne"),
    "NZ": ("nz", "nzl", "new zealand", "auckland", "wellington"),
    "IE": ("ie", "irl", "ireland", "dublin"),
    "DE": ("de", "deu", "germany", "deutschland", "berlin", "munich"),
    "FR": ("fr", "fra", "france", "paris"),
    "IT": ("it", "ita", "italy", "italia", "milan", "rome"),
    "ES": ("es", "esp", "spain", "madrid", "barcelona"),
    "NL": ("nl", "nld", "netherlands", "the netherlands", "amsterdam"),
    "CH": ("ch", "che", "switzerland", "zurich", "geneva"),
    "SE": ("se", "swe", "sweden", "stockholm"),
    "NO": ("no", "nor", "norway", "oslo"),
    "DK": ("dk", "dnk", "denmark", "copenhagen"),
    "BE": ("be", "bel", "belgium", "brussels"),
    "AT": ("at", "aut", "austria", "vienna"),
    "SG": ("sg", "sgp", "singapore"),
    "JP": ("jp", "jpn", "japan", "tokyo"),
}

READ_JSON_LD_JS = r"""
return Array.from(document.querySelectorAll('script[type="application/ld+json"]')).map((s) => s.textContent);
"""


def fail(message):
    sys.exit(f"STOP: {message}")


def normalise_country(value):
    text = re.sub(r"\s+", " ", str(value or "")).strip().lower()
    if not text:
        return None
    for country, names in COUNTRY_NAMES.items():
        if text in names:
            return country
    words = " " + re.sub(r"[^a-z.]+", " ", text) + " "
    for country, names in COUNTRY_NAMES.items():
        if any(f" {name} " in words for name in names if len(name) > 2 or name in ("uk", "us")):
            return country
    return text.upper() if len(text) <= 3 else text.title()


def countries_from_json_ld(blocks):
    """Collect countries from every JobPosting found in the JSON-LD blocks."""
    found = []

    def add(value):
        country = normalise_country(value)
        if country and country not in found:
            found.append(country)

    def from_place(place):
        if isinstance(place, list):
            for item in place:
                from_place(item)
            return
        if not isinstance(place, dict):
            return
        address = place.get("address", place)
        if isinstance(address, list):
            for item in address:
                from_place({"address": item})
            return
        if isinstance(address, dict):
            country = address.get("addressCountry")
            if isinstance(country, dict):
                country = country.get("name") or country.get("identifier")
            add(country or address.get("addressRegion") or address.get("addressLocality"))
        elif isinstance(address, str):
            add(address.split(",")[-1])
        if place.get("name") and "address" not in place:
            add(place["name"])

    def visit(node):
        if isinstance(node, list):
            for item in node:
                visit(item)
        elif isinstance(node, dict):
            types = node.get("@type")
            types = types if isinstance(types, list) else [types]
            if "JobPosting" in types:
                from_place(node.get("jobLocation"))
                from_place(node.get("applicantLocationRequirements"))
            for key in ("@graph", "itemListElement"):
                if key in node:
                    visit(node[key])

    for block in blocks:
        try:
            visit(json.loads(block))
        except (json.JSONDecodeError, TypeError):
            continue
    return found


def blocks_from_url(url):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            page = response.read().decode("utf-8", "replace")
    except Exception as error:
        print(f"note: could not fetch the job link ({error.__class__.__name__})")
        return []
    return re.findall(r'(?is)<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page)


def blocks_from_browser(profile, target):
    command = ["openclaw", "browser", "evaluate", "--fn", READ_JSON_LD_JS, "--json"]
    if profile:
        command += ["--browser-profile", profile]
    if target:
        command += ["--target-id", target]
    result = subprocess.run(command, capture_output=True, text=True, timeout=90)
    if result.returncode != 0:
        fail("could not read the page in the browser: " + (result.stderr or result.stdout).strip()[-300:])
    output = result.stdout
    data = json.loads(output[output.index(output.lstrip()[0]):])
    while isinstance(data, dict):
        data = data.get("result", data.get("value", []))
        if isinstance(data, str):
            data = json.loads(data)
    return data if isinstance(data, list) else []


def choose(countries, preferred=None):
    preferred = (preferred or home_country() or "").upper()
    if preferred and preferred in countries:
        return preferred
    if len(countries) == 1:
        return countries[0]
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder")
    parser.add_argument("--url", help="the job link")
    parser.add_argument("--browser", action="store_true", help="read the job page open in the browser")
    parser.add_argument("--profile")
    parser.add_argument("--target")
    parser.add_argument("--set", dest="manual", help="country decided from the advert text, e.g. UK")
    parser.add_argument("--source", default="", help="with --set: where the country was read")
    args = parser.parse_args()

    folder = Path(args.folder)
    if not folder.is_dir():
        fail(f"{folder} is not an application folder.")

    if args.manual:
        countries, source = [normalise_country(args.manual)], f"set by Job Hunter: {args.source or 'advert text'}"
    else:
        countries, source = [], ""
        if args.url:
            countries = countries_from_json_ld(blocks_from_url(args.url))
            source = "job link page data"
        if not countries and args.browser:
            countries = countries_from_json_ld(blocks_from_browser(args.profile, args.target))
            source = "browser page data"
        if not countries:
            fail(
                "the job page has no machine-readable location. Read the country from the advert "
                "and run again with --set <country> --source \"<where it says so>\"."
            )

    preferred = home_country()
    record = {
        "countries_in_advert": countries,
        "applying_for": choose(countries, preferred),
        "source": source,
        "url": args.url or "",
    }
    (folder / OUTPUT_NAME).write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    who = candidate_first_name()
    applying = record["applying_for"] or f"NOT DECIDED (several countries without {preferred or 'home country'}: ask {who} once)"
    print(f"Countries in advert: {', '.join(countries)} | Applying for: {applying}")


if __name__ == "__main__":
    main()
