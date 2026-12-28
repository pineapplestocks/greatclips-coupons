#!/usr/bin/env python3
"""Build data/salon_indexable_allowlist.json from a Bing-family sessions export.

Every /salons/<st>/<city> page with at least MIN_SESSIONS Bing-family sessions
(Bing + Yahoo + DuckDuckGo) that the size/coupon rule would otherwise noindex is
listed. generate_local_pages.py and update_sitemap.py both read the file.

    python3 scripts/build_salon_allowlist.py path/to/salons_bing_family.csv
"""
import csv
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "salon_indexable_allowlist.json"
MIN_SESSIONS = 2


def main() -> int:
    src = Path(sys.argv[1])
    rows = list(csv.DictReader(src.open(encoding="utf-8")))
    urls = []
    for r in rows:
        url = r["url"].strip().rstrip("/")
        if int(r.get("bing_family_sessions") or 0) < MIN_SESSIONS:
            continue
        parts = url.strip("/").split("/")
        if len(parts) != 3 or parts[0] != "salons":
            continue
        page = ROOT / "docs" / "salons" / parts[1] / f"{parts[2]}.html"
        if not page.exists():
            continue
        if 'content="noindex' not in page.read_text(encoding="utf-8"):
            continue  # already indexable by the size/coupon rule
        urls.append(url)
    urls = sorted(set(urls))
    OUT.write_text(json.dumps({
        "description": "Salon city pages kept indexable because they earned search traffic "
                       f"(>= {MIN_SESSIONS} Bing-family sessions).",
        "source": src.name,
        "built": date.today().isoformat(),
        "min_bing_family_sessions": MIN_SESSIONS,
        "urls": urls,
    }, indent=2) + "\n", encoding="utf-8")
    print(f"allow-list: {len(urls)} urls -> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
