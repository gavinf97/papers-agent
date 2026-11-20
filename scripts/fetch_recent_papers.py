#!/usr/bin/env python3
"""Query Europe PMC for papers in the target journals published in a date window.

Stdlib only (urllib) -- no dependencies to install. Prints a compact JSON array
to stdout: [{title, doi, journal, date, abstract}, ...].
"""
import argparse
import json
import re
import sys
from pathlib import Path
import time
import urllib.error
import urllib.parse
import urllib.request

EUROPEPMC_URL = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
ABSTRACT_CHAR_LIMIT = 500

JOURNALS = [
    "Nature",
    "Nature Methods",
    "Nature Machine Intelligence",
    "Science",
    "Bioinformatics",
    "Scientific Data",
    "PLOS Computational Biology",
    "PLOS Biology",
    "Nucleic Acids Research",
    "Database (Oxford)",
    "EMBO Reports",
    "The EMBO Journal",
    "Frontiers in Artificial Intelligence",
    "Proceedings of the National Academy of Sciences of the United States of America",
]


# Researchers whose papers are always pulled in, from ANY journal or preprint
# server (not just JOURNALS above). Queries were checked against Europe PMC for
# name collisions: "Bateman A" and "Bridge A" alone match unrelated people, so
# they are pinned by ORCID (catches preprints) or institutional affiliation.
TRACKED_AUTHORS = [
    {"name": "Rob Finn", "query": 'AUTH:"Finn RD"'},  # EMBL-EBI (MGnify, HMMER)
    {"name": "Alex Bateman",  # EMBL-EBI (UniProt, InterPro, Pfam)
     "query": '(AUTHORID:"0000-0002-6982-4660" OR (AUTH:"Bateman A" AND AFF:"Hinxton"))'},
    {"name": "Patrick Aloy", "query": 'AUTH:"Aloy P"'},  # IRB Barcelona
    {"name": "Alan Bridge",  # SIB Swiss Institute of Bioinformatics (Swiss-Prot, Rhea, PROSITE)
     "query": '(AUTHORID:"0000-0003-2148-9135" OR (AUTH:"Bridge A" AND AFF:"Swiss Institute of Bioinformatics"))'},
]

MAX_ATTEMPTS = 4
REQUEST_TIMEOUT = 120  # combined 14-journal query regularly takes >30s


LOGS_DIR = Path(__file__).resolve().parent.parent / "logs"
LOG_TITLE_RE = re.compile(r"^- \[(.+?)\]\(https://doi\.org/", re.M)


def norm_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def logged_titles() -> set[str]:
    """Normalised titles of every paper already reported in a past log.

    Catches tracked-author papers already captured under a different DOI
    (e.g. preprint reported earlier, journal version now), which the DOI
    exclude list cannot see.
    """
    titles = set()
    for log in LOGS_DIR.glob("*.md"):
        titles.update(norm_title(t) for t in LOG_TITLE_RE.findall(log.read_text()))
    return titles


def build_query(since: str, until: str) -> str:
    journal_clause = " OR ".join(f'JOURNAL:"{j}"' for j in JOURNALS)
    return f'({journal_clause}) AND FIRST_PDATE:[{since} TO {until}]'


def fetch_page(query: str, cursor_mark: str, page_size: int = 100) -> dict:
    params = {
        "query": query,
        "format": "json",
        "resultType": "core",
        "pageSize": str(page_size),
        "cursorMark": cursor_mark,
    }
    url = f"{EUROPEPMC_URL}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": "papers-agent/1.0"})
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code < 500 or attempt == MAX_ATTEMPTS:
                raise
            err = e
        except (TimeoutError, urllib.error.URLError) as e:
            if attempt == MAX_ATTEMPTS:
                raise
            err = e
        wait = 10 * attempt
        print(f"Europe PMC request failed ({err}); retry {attempt}/{MAX_ATTEMPTS - 1} in {wait}s",
              file=sys.stderr)
        time.sleep(wait)


def fetch_all(query: str) -> list[dict]:
    """All records for a query, following cursor pagination."""
    records = []
    cursor_mark = "*"
    while True:
        page = fetch_page(query, cursor_mark)
        hits = page.get("resultList", {}).get("result", [])
        records.extend(hits)
        next_cursor = page.get("nextCursorMark")
        if not next_cursor or next_cursor == cursor_mark or not hits:
            return records
        cursor_mark = next_cursor


def extract(record: dict) -> dict | None:
    doi = record.get("doi")
    if not doi:
        return None
    abstract = record.get("abstractText", "")
    if len(abstract) > ABSTRACT_CHAR_LIMIT:
        abstract = abstract[:ABSTRACT_CHAR_LIMIT].rsplit(" ", 1)[0] + "..."
    return {
        "title": record.get("title", "").strip(),
        "doi": doi,
        "journal": record.get("journalInfo", {}).get("journal", {}).get("title", ""),
        "date": record.get("firstPublicationDate", ""),
        "abstract": abstract,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--since", required=True, help="YYYY-MM-DD, inclusive")
    parser.add_argument("--until", required=True, help="YYYY-MM-DD, inclusive")
    parser.add_argument("--out", help="write JSON to this file instead of stdout")
    parser.add_argument("--exclude-dois", default="", help="comma-separated DOIs to drop (already seen)")
    args = parser.parse_args()

    exclude = {d.strip() for d in args.exclude_dois.split(",") if d.strip()}
    results = {}  # doi -> item, insertion-ordered

    for record in fetch_all(build_query(args.since, args.until)):
        item = extract(record)
        if item:
            results.setdefault(item["doi"], item)

    date_clause = f"FIRST_PDATE:[{args.since} TO {args.until}]"
    for author in TRACKED_AUTHORS:
        for record in fetch_all(f"{author['query']} AND {date_clause}"):
            item = extract(record)
            if not item:
                continue
            item = results.setdefault(item["doi"], item)
            tags = item.setdefault("tracked_author", [])
            if author["name"] not in tags:
                tags.append(author["name"])

    # Tracked-author papers: drop ones already captured in a past log (by title),
    # and collapse preprint/journal pairs within this run (keep the journal one).
    past = logged_titles()
    by_title = {}
    for doi, item in list(results.items()):
        if not item.get("tracked_author"):
            continue
        key = norm_title(item["title"])
        if key in past:
            del results[doi]
            continue
        other = by_title.get(key)
        if other is None:
            by_title[key] = item
            continue
        keep, drop = (other, item) if other["journal"] or not item["journal"] else (item, other)
        for name in drop["tracked_author"]:
            if name not in keep["tracked_author"]:
                keep["tracked_author"].append(name)
        del results[drop["doi"]]
        by_title[key] = keep

    results = list(results.values())
    if exclude:
        results = [r for r in results if r["doi"] not in exclude]

    if args.out:
        with open(args.out, "w") as f:
            json.dump(results, f, indent=None)
        print(f"wrote {len(results)} candidates to {args.out}")
    else:
        json.dump(results, sys.stdout, indent=None)

if __name__ == "__main__":
    main()
