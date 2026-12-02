"""Re-scrapes the evaluation job posts in full from Bongthom, CamHR and Jobify.

The CSVs in data/jds/ cut descriptions at 1000-1200 characters, which drops
requirements. This fetches each post's full text with the same scraper the API
uses and writes data/jds/eval/<board>_<id>.txt plus eval/jds.json.
Re-running skips posts already saved.
"""

from __future__ import annotations

import csv
import json
import re
import sys
import time
from datetime import date
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from engine.ingest.scraper import scrape_job_url

OUT_DIR = ROOT_DIR / "data" / "jds" / "eval"
MANIFEST = ROOT_DIR / "eval" / "jds.json"
SOURCE_CSVS = [
    ROOT_DIR / "data" / "jds" / "bongthom_entry_level_intern_tech_jds.csv",
    ROOT_DIR / "data" / "jds" / "camhr_entry_level_intern_tech_jds.csv",
]
# Found via jobify.works/jobs?keyword=developer (the listing is rendered client-side).
JOBIFY_URLS = [
    "https://jobify.works/jobs/1312",
    "https://jobify.works/jobs/1304",
    "https://jobify.works/jobs/1294",
    "https://jobify.works/jobs/1254",
    "https://jobify.works/jobs/1191",
]


def slug_for(url: str) -> str:
    board = next(b for b in ("bongthom", "camhr", "jobify") if b in url)
    job_id = re.findall(r"\d+", url)[-1]
    return f"{board}_{job_id}"


def main() -> None:
    urls = [row["url"] for path in SOURCE_CSVS for row in csv.DictReader(path.open(encoding="utf-8"))]
    urls += JOBIFY_URLS
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    manifest = {e["slug"]: e for e in json.loads(MANIFEST.read_text())} if MANIFEST.is_file() else {}

    for url in urls:
        slug = slug_for(url)
        path = OUT_DIR / f"{slug}.txt"
        if path.is_file():
            continue
        try:
            text = scrape_job_url(url)
        except Exception as err:  # one dead post must not stop the run
            print(f"FAIL {slug}: {err}")
            continue
        path.write_text(text, encoding="utf-8")
        title = re.search(r"Job Title:\s*(.+)", text)
        manifest[slug] = {
            "slug": slug,
            "file": str(path.relative_to(ROOT_DIR)),
            "title": title.group(1).split("|")[0].strip() if title else "",
            "board": slug.split("_")[0],
            "source_url": url,
            "country": "KH",
            "chars": len(text),
            "collected_on": date.today().isoformat(),
        }
        print(f"ok   {slug} ({len(text)} chars)")
        time.sleep(1)  # be polite to the job boards

    MANIFEST.write_text(json.dumps(sorted(manifest.values(), key=lambda e: e["slug"]), indent=2) + "\n")
    print(f"{len(manifest)} job posts in {MANIFEST.relative_to(ROOT_DIR)}")


if __name__ == "__main__":
    main()
