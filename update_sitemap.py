#!/usr/bin/env python3
"""
Generate a trimmed sitemap-main.xml and sitemap.xml index containing only
strong, indexable pages with real <lastmod> dates.

Rules enforced here:
- Excludes thin /cities/* legacy pages and any file containing a noindex meta tag.
- Removes sitemap-salons.xml from the sitemap index (and deletes stale file on disk).
- Includes only current and next month pages (past & far-future months excluded).
- Keeps ALL 50 state pages (including /arizona, /florida, etc.).
- Keeps /blog/, /blog/great-clips-coupon-prices-data-study, /blog/great-clips-prices-2026
  (our feeguides.com backlink target), and all real indexable blog posts.
- Includes /salons/ hub plus indexable /salons/<st>/<city> pages only (generated
  without noindex by generate_local_pages.py: live local coupon OR salon_count >= 10).
- Computes real <lastmod> values from JSON-LD dateModified, scraped_at (for live
  board/price pages only), git log commit date, or file mtime — never stamps
  today's date across static pages.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

REPO_ROOT = Path(__file__).resolve().parent
DOCS_DIR = REPO_ROOT / "docs"
FEED_FILE = DOCS_DIR / "data" / "coupons.json"
SITE_URL = "https://greatclipsdeal.com"

MONTH_NAMES = [
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
]

STATE_PRIORITY = {
    "california": "0.9",
    "florida": "0.9",
    "new-york": "0.9",
    "texas": "0.9",
}

ALL_STATES = [
    "alabama", "alaska", "arizona", "arkansas", "california", "colorado",
    "connecticut", "delaware", "florida", "georgia", "hawaii", "idaho",
    "illinois", "indiana", "iowa", "kansas", "kentucky", "louisiana", "maine",
    "maryland", "massachusetts", "michigan", "minnesota", "mississippi",
    "missouri", "montana", "nebraska", "nevada", "new-hampshire", "new-jersey",
    "new-mexico", "new-york", "north-carolina", "north-dakota", "ohio",
    "oklahoma", "oregon", "pennsylvania", "rhode-island", "south-carolina",
    "south-dakota", "tennessee", "texas", "utah", "vermont", "virginia",
    "washington", "west-virginia", "wisconsin", "wyoming",
]

STATE_CODE_TO_SLUG = {
    "AL": "alabama", "AK": "alaska", "AZ": "arizona", "AR": "arkansas",
    "CA": "california", "CO": "colorado", "CT": "connecticut", "DE": "delaware",
    "FL": "florida", "GA": "georgia", "HI": "hawaii", "ID": "idaho",
    "IL": "illinois", "IN": "indiana", "IA": "iowa", "KS": "kansas",
    "KY": "kentucky", "LA": "louisiana", "ME": "maine", "MD": "maryland",
    "MA": "massachusetts", "MI": "michigan", "MN": "minnesota", "MS": "mississippi",
    "MO": "missouri", "MT": "montana", "NE": "nebraska", "NV": "nevada",
    "NH": "new-hampshire", "NJ": "new-jersey", "NM": "new-mexico", "NY": "new-york",
    "NC": "north-carolina", "ND": "north-dakota", "OH": "ohio", "OK": "oklahoma",
    "OR": "oregon", "PA": "pennsylvania", "RI": "rhode-island", "SC": "south-carolina",
    "SD": "south-dakota", "TN": "tennessee", "TX": "texas", "UT": "utah",
    "VT": "vermont", "VA": "virginia", "WA": "washington", "WV": "west-virginia",
    "WI": "wisconsin", "WY": "wyoming",
}

NOINDEX_RE = re.compile(
    r'<meta\s+[^>]*name=["\']robots["\'][^>]*content=["\'][^"\']*noindex',
    re.I,
)
DATE_MOD_RE = re.compile(r'"dateModified"\s*:\s*"(\d{4}-\d{2}-\d{2})')


def _load_feed_meta() -> tuple[str | None, set[str], set[str]]:
    """Return (scraped_date, live_state_slugs, live_city_keys)."""
    if not FEED_FILE.exists():
        return None, set(), set()
    try:
        data = json.loads(FEED_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None, set(), set()

    scraped_at = data.get("scraped_at") or ""
    scraped_date = scraped_at[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", scraped_at) else None
    live_states: set[str] = set()
    live_city_keys: set[str] = set()
    for c in data.get("coupons") or []:
        scope = c.get("scope")
        if scope in ("national", "universal"):
            continue
        st = (c.get("state") or "").upper()
        if st in STATE_CODE_TO_SLUG:
            live_states.add(STATE_CODE_TO_SLUG[st])
        for st_extra in (c.get("coupon_states") or []):
            if str(st_extra).upper() in STATE_CODE_TO_SLUG:
                live_states.add(STATE_CODE_TO_SLUG[str(st_extra).upper()])
        for ck in (c.get("city_keys") or []):
            live_city_keys.add(ck)
    return scraped_date, live_states, live_city_keys


def _is_noindex(path: Path) -> bool:
    try:
        head = path.read_text(encoding="utf-8", errors="replace")[:4000]
    except OSError:
        return True
    return bool(NOINDEX_RE.search(head))


def _jsonld_date_modified(path: Path) -> str | None:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    m = DATE_MOD_RE.search(text)
    return m.group(1) if m else None


def _git_lastmod_map() -> dict[str, str]:
    """Build a single map of docs/... path -> YYYY-MM-DD from git history."""
    mapping: dict[str, str] = {}
    try:
        out = subprocess.check_output(
            ["git", "log", "--format=__DATE__%cs", "--name-only", "--", "docs"],
            cwd=REPO_ROOT,
            text=True,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.CalledProcessError):
        return mapping
    cur_date: str | None = None
    for line in out.splitlines():
        if line.startswith("__DATE__"):
            cur_date = line[8:].strip()
        elif line.strip() and cur_date and line.strip() not in mapping:
            mapping[line.strip()] = cur_date
    return mapping


def _file_date(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d")


def _lastmod(
    path: Path,
    git_dates: dict[str, str],
    scraped_date: str | None,
    prefer_live: bool = False,
) -> str:
    dm = _jsonld_date_modified(path)
    if prefer_live and scraped_date:
        return scraped_date
    if dm:
        return dm
    rel = path.relative_to(REPO_ROOT).as_posix()
    if rel in git_dates:
        return git_dates[rel]
    return _file_date(path)


def _render_urlset(entries: list[tuple[str, str, str, str]]) -> str:
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for loc, lastmod, freq, priority in entries:
        lines.append(
            f"  <url>\n"
            f"    <loc>{escape(loc)}</loc>\n"
            f"    <lastmod>{escape(lastmod)}</lastmod>\n"
            f"    <changefreq>{freq}</changefreq>\n"
            f"    <priority>{priority}</priority>\n"
            f"  </url>"
        )
    lines.append("</urlset>\n")
    return "\n".join(lines)


def sitemap_month_slugs(now: datetime) -> list[str]:
    """Current and next month slugs, e.g. ['january-2027', 'february-2027']."""
    if now.month == 12:
        nxt = (now.year + 1, 1)
    else:
        nxt = (now.year, now.month + 1)
    return [f"{MONTH_NAMES[now.month - 1]}-{now.year}", f"{MONTH_NAMES[nxt[1] - 1]}-{nxt[0]}"]


def generate_sitemap(now: datetime | None = None) -> tuple[str, int, int, str]:
    """Build trimmed sitemap-main.xml.

    Returns (xml, included_count, skipped_noindex_count, max_lastmod).
    """
    now = now or datetime.now()
    scraped_date, live_states, live_city_keys = _load_feed_meta()
    git_dates = _git_lastmod_map()

    entries: list[tuple[str, str, str, str]] = []
    seen: set[str] = set()
    skipped_noindex = 0

    def add(loc: str, html_path: Path, freq: str, priority: str, prefer_live: bool = False) -> None:
        nonlocal skipped_noindex
        if loc in seen:
            return
        if not html_path.exists():
            return
        if _is_noindex(html_path):
            skipped_noindex += 1
            return
        seen.add(loc)
        lastmod = _lastmod(html_path, git_dates, scraped_date, prefer_live=prefer_live)
        entries.append((loc, lastmod, freq, priority))

    # 1. Homepage
    add(f"{SITE_URL}/", DOCS_DIR / "index.html", "daily", "1.0", prefer_live=True)

    # 2. Strong core & landing pages
    core_pages = [
        ("coupon-codes", "daily", "0.9", True),
        ("states", "weekly", "0.9", True),
        ("5-99-coupon", "daily", "0.8", True),
        ("6-99-coupon", "daily", "0.8", True),
        ("printable-coupons", "daily", "0.8", True),
        ("senior-discount", "weekly", "0.8", False),
        ("prices", "weekly", "0.8", True),
        ("how-we-verify-coupons", "weekly", "0.8", False),
        ("how-to-use", "monthly", "0.8", False),
        ("faq", "monthly", "0.8", False),
        ("calculator", "monthly", "0.7", False),
        ("about", "monthly", "0.6", False),
        ("contact", "monthly", "0.5", False),
        ("privacy", "yearly", "0.3", False),
        ("terms", "yearly", "0.3", False),
    ]
    for slug, freq, priority, live in core_pages:
        add(f"{SITE_URL}/{slug}", DOCS_DIR / f"{slug}.html", freq, priority, prefer_live=live)

    # 3. Current & next month ONLY (past & far-future excluded)
    for slug in sitemap_month_slugs(now):
        add(f"{SITE_URL}/{slug}", DOCS_DIR / f"{slug}.html", "weekly", "0.8", prefer_live=True)

    # 4. ALL 50 state pages
    for state in ALL_STATES:
        prio = STATE_PRIORITY.get(state, "0.8")
        add(
            f"{SITE_URL}/{state}",
            DOCS_DIR / f"{state}.html",
            "daily",
            prio,
            prefer_live=(state in live_states),
        )

    # 5. Blog hub + real blog posts (explicitly guarantees data study & prices-2026) + author
    add(f"{SITE_URL}/blog/", DOCS_DIR / "blog" / "index.html", "weekly", "0.8", prefer_live=True)
    live_blog_slugs = {
        "great-clips-coupon-prices-data-study",
        "great-clips-prices-2026",
    }
    blog_dir = DOCS_DIR / "blog"
    if blog_dir.exists():
        for p in sorted(blog_dir.glob("*.html")):
            if p.stem == "index":
                continue
            prio = "0.9" if p.stem in live_blog_slugs else "0.7"
            add(
                f"{SITE_URL}/blog/{p.stem}",
                p,
                "weekly",
                prio,
                prefer_live=(p.stem in live_blog_slugs),
            )
    add(
        f"{SITE_URL}/author/kumar-chaudhari",
        DOCS_DIR / "author" / "kumar-chaudhari.html",
        "monthly",
        "0.5",
        prefer_live=False,
    )

    # 6. Salon directory hub + ONLY indexable /salons/<st>/<city> pages
    salons_dir = DOCS_DIR / "salons"
    if salons_dir.exists():
        add(f"{SITE_URL}/salons/", salons_dir / "index.html", "weekly", "0.8", prefer_live=False)
        for p in sorted(salons_dir.glob("*/*.html")):
            st_lower = p.parent.name
            slug = p.stem
            city_key = f"{st_lower.upper()}/{slug}"
            add(
                f"{SITE_URL}/salons/{st_lower}/{slug}",
                p,
                "weekly",
                "0.7",
                prefer_live=(city_key in live_city_keys),
            )

    # Traffic-earned salon pages (data/salon_indexable_allowlist.json, also read
    # by generate_local_pages.py) must be listed; fail loudly if one is missing.
    allow_file = Path(__file__).resolve().parent / "data" / "salon_indexable_allowlist.json"
    if allow_file.exists():
        listed = {e[0] for e in entries}
        missing = [u for u in json.loads(allow_file.read_text(encoding="utf-8")).get("urls", [])
                   if f"{SITE_URL}{u}" not in listed]
        if missing:
            raise SystemExit(f"Allow-listed salon pages missing from sitemap (still noindex?): {missing[:5]}")

    max_lastmod = max((e[1] for e in entries), default=(scraped_date or now.strftime("%Y-%m-%d")))
    xml = _render_urlset(entries)
    return xml, len(entries), skipped_noindex, max_lastmod


def generate_sitemap_index(children: list[tuple[str, str]]) -> str:
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for name, lastmod in children:
        lines.append(
            f"  <sitemap>\n"
            f"    <loc>{SITE_URL}/{name}</loc>\n"
            f"    <lastmod>{lastmod}</lastmod>\n"
            f"  </sitemap>"
        )
    lines.append("</sitemapindex>\n")
    return "\n".join(lines)


def _write(relative_path: str, text: str) -> Path:
    path = DOCS_DIR / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def update_sitemap(now: datetime | None = None) -> None:
    """Write trimmed sitemap-main.xml and sitemap.xml index (no sitemap-salons.xml)."""
    main_xml, main_count, skipped_noindex, max_lastmod = generate_sitemap(now)
    _write("sitemap-main.xml", main_xml)

    # Remove stale sitemap-salons.xml so it is no longer served or referenced.
    old_salons = DOCS_DIR / "sitemap-salons.xml"
    if old_salons.exists():
        old_salons.unlink()
        print("🗑️  Removed stale docs/sitemap-salons.xml")

    _write("sitemap.xml", generate_sitemap_index([("sitemap-main.xml", max_lastmod)]))
    print(
        f"✅ sitemap-main.xml: {main_count} URLs "
        f"(skipped {skipped_noindex} noindex pages, max lastmod {max_lastmod})"
    )
    print(f"✅ sitemap.xml index -> sitemap-main.xml ({main_count} URLs total)")


def main() -> None:
    update_sitemap()


if __name__ == "__main__":
    main()
