#!/usr/bin/env python3
"""Refresh data/coupons.json from the official offer pages, without Facebook.

Fetches every stored offers.greatclips.com page, drops offers that have ended
or whose printed expiry has passed, and fills in the salon, city, state and
expiry the page lists plus whether the offer is a dollar-off discount. This is
the same verification the scraper runs (scraper.purge_ended_offers), so it can
be used to repair the stored data between scrapes.

Usage: python scripts/refresh_offer_details.py [--dry-run]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

import scraper  # noqa: E402


def main() -> int:
    dry_run = "--dry-run" in sys.argv
    path = Path(scraper.JSON_FILE)
    data = json.loads(path.read_text(encoding="utf-8"))
    before = data.get("coupons", [])
    report: dict = {}
    after = scraper.purge_ended_offers([dict(c) for c in before], report)
    print(f"{len(before)} stored -> {len(after)} live; verification {report}")
    for c in sorted(after, key=lambda c: c.get("coupon_code") or ""):
        print(
            f"  {c.get('coupon_code'):8} {c.get('price') or '':7} "
            f"{c.get('discount_type') or '-':5} {c.get('state') or '-':7} "
            f"{(c.get('city') or c.get('area_name') or '-'):20} {c.get('expiration') or '-'}"
        )
    if dry_run:
        return 0
    data["coupons"] = after
    data["total_coupons"] = len(after)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
