#!/usr/bin/env python3
"""Keep /coupon-codes in step with the live coupon board.

The page used to ship four hard-coded cards ($5.99, $6.99, $7.99, $8.99) that
were not live coupons, a title frozen on "2026", and a claim that coupons are
"valid for 14 days after you first access them" that no official page confirms
for every coupon. This rewrites those parts from docs/data/coupons.json on every
scrape; the rest of the page is left as it is.

Usage: python scripts/update_coupon_codes_page.py [--check]
"""
from __future__ import annotations

import html
import json
import re
import sys
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT))

import national_offer  # noqa: E402
from coupon_validity import is_expired  # noqa: E402

PAGE = REPO_ROOT / "docs" / "coupon-codes.html"
FEED = REPO_ROOT / "docs" / "data" / "coupons.json"
MAX_CARDS = 6
UNKNOWN = {"", "OTHER", "UNKNOWN", "N/A"}

CARDS_RE = re.compile(
    r'(<h2[^>]*>Current Great Clips Discount Codes</h2>\s*<div class="space-y-4 mb-8">)(.*?)(\n\s*</div>\s*\n\s*<div class="text-center">)',
    re.S,
)


def esc(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def load_coupons() -> tuple[list[dict], str]:
    feed = json.loads(FEED.read_text(encoding="utf-8"))
    coupons = [c for c in feed.get("coupons", []) if not is_expired(c)]
    return coupons, str(feed.get("scraped_at") or "")


def where(coupon: dict) -> str:
    scope = coupon.get("scope")
    if scope == "national":
        return "Valid at participating Great Clips salons anywhere in the US"
    if scope == "area":
        area = (coupon.get("area_name") or coupon.get("market") or "").replace("participating ", "").strip()
        return f"Valid at participating {area} area salons" if area else "Regional offer"
    city = (coupon.get("city") or "").strip()
    state = (coupon.get("state") or "").strip().upper()
    salon = (coupon.get("location_name") or "").strip()
    if state in UNKNOWN:
        state = ""
    place = ", ".join(p for p in (city, state) if p)
    if salon and place:
        return f"Great Clips {salon}, {place}"
    if place:
        return f"Great Clips in {place}"
    return "See the official offer page for where it is valid"


def expiry(coupon: dict) -> str:
    raw = str(coupon.get("expiration") or "").strip()
    for fmt in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            d = datetime.strptime(raw, fmt)
            return f"Expires {d.strftime('%B')} {d.day}, {d.year}"
        except ValueError:
            continue
    return ""


def sort_key(coupon: dict):
    # Nationwide first, then real haircut prices low to high, dollar-off after.
    return (
        0 if coupon.get("scope") == "national" else 1,
        1 if national_offer.is_dollar_off(coupon) else 0,
        coupon.get("price_value") or 999,
    )


def render_cards(coupons: list[dict]) -> str:
    if not coupons:
        return """
                <div class="border border-slate-200 rounded-xl p-5">
                    <p class="text-slate-600">No live coupon is verified right now. Check the homepage for the next update.</p>
                </div>"""
    cards = []
    ordered = sorted(coupons, key=sort_key)[:MAX_CARDS]
    for i, c in enumerate(ordered):
        label = national_offer.deal_label(c)
        off = national_offer.is_dollar_off(c)
        title = f"{label.upper()} A HAIRCUT" if off else f"{label} HAIRCUT"
        if c.get("scope") == "national":
            badge, badge_cls = "NATIONWIDE", "bg-emerald-500 text-white"
        elif i == 0 or (len(ordered) > 1 and ordered[0].get("scope") == "national" and i == 1):
            badge, badge_cls = "LOWEST PRICE", "bg-emerald-500 text-white"
        else:
            badge, badge_cls = "LIVE", "bg-purple-100 text-purple-700"
        if national_offer.is_dollar_off(c) and c.get("scope") != "national":
            badge = "DISCOUNT"
        border = "border-2 border-emerald-200 bg-emerald-50" if i == 0 else "border border-slate-200"
        exp = expiry(c)
        exp_html = f'\n                    <p class="text-slate-500 text-xs mb-3">{esc(exp)}</p>' if exp else ""
        url = c.get("url") or "/"
        cards.append(f"""
                <div class="{border} rounded-xl p-5">
                    <div class="flex items-center justify-between mb-2">
                        <span class="text-2xl font-extrabold text-emerald-600">{esc(title)}</span>
                        <span class="{badge_cls} text-xs font-bold px-2 py-1 rounded">{badge}</span>
                    </div>
                    <p class="text-slate-600 text-sm mb-3">{esc(where(c))}</p>{exp_html}
                    <a href="{esc(url)}" target="_blank" rel="noopener nofollow" class="inline-block bg-emerald-500 hover:bg-emerald-600 text-white font-semibold py-2 px-6 rounded-lg transition-colors">
                        Get This Code &rarr;
                    </a>
                </div>""")
    return "\n".join(cards)


def update(text: str, now: datetime | None = None) -> str:
    now = now or datetime.now()
    period = now.strftime("%B %Y")
    coupons, _ = load_coupons()

    text = re.sub(
        r"<title>Great Clips Coupon Codes[^-<]*- Online &amp; In-Store Codes</title>"
        r"|<title>Great Clips Coupon Codes[^<]*</title>",
        f"<title>Great Clips Coupon Codes (Updated {period})</title>",
        text,
        count=1,
    )
    text = re.sub(
        r"Working discount codes for (?:\d{4}|[A-Z][a-z]+ \d{4})",
        f"Working discount codes for {period}",
        text,
    )
    text = re.sub(
        r'(<meta (?:property="og:title"|name="twitter:title") content="Great Clips Coupon Codes)[^"]*(")',
        rf"\g<1> (Updated {period})\g<2>",
        text,
    )

    # Meta descriptions: no fixed price range. When the board has US haircut
    # prices, quote the live lowest one; otherwise make no price claim.
    prices = [
        c["price_value"] for c in coupons
        if c.get("price_value") and not national_offer.is_dollar_off(c)
        and (c.get("country") or "US") != "CA"
    ]
    if prices:
        low = "$" + f"{min(prices):.2f}"
        desc = (f"Find Great Clips coupon codes for {period}. Haircut coupons from "
                f"{low} on the live board. No promo code needed - just show the coupon!")
        og = f"Get Great Clips coupon codes. Haircut coupons from {low} today."
    else:
        desc = (f"Find Great Clips coupon codes for {period}. Current haircut coupons, "
                "updated daily. No promo code needed - just show the coupon!")
        og = "Get Great Clips coupon codes. Current haircut coupons, updated daily."
    text = re.sub(r'(<meta name="description" content=")[^"]*(")',
                  lambda m: m.group(1) + html.escape(desc, quote=True) + m.group(2), text, count=1)
    text = re.sub(r'(<meta property="og:description" content=")[^"]*(")',
                  lambda m: m.group(1) + html.escape(og, quote=True) + m.group(2), text, count=1)
    text = re.sub(r'(<meta name="twitter:description" content=")[^"]*(")',
                  lambda m: m.group(1) + html.escape(og, quote=True) + m.group(2), text, count=1)

    def cards(match: re.Match) -> str:
        return match.group(1) + render_cards(coupons) + match.group(3)

    text, n = CARDS_RE.subn(cards, text, count=1)
    if not n:
        print("  ! coupon-codes: card block not found")

    text = text.replace(
        "Yes, most coupons are valid for 14 days after you first access them. "
        "We show expiration dates on each coupon when available.",
        "Yes. Each coupon has its own terms, and many print an expiration date on the "
        "official offer page. We show that date on each coupon when it is available.",
    )
    return text


def run(check: bool = False) -> bool:
    original = PAGE.read_text(encoding="utf-8")
    updated = update(original)
    if updated != original and not check:
        PAGE.write_text(updated, encoding="utf-8")
    print(f"coupon-codes: {'changed' if updated != original else 'unchanged'}{' (check)' if check else ''}")
    return updated != original


def main() -> int:
    run("--check" in sys.argv)
    return 0


if __name__ == "__main__":
    sys.exit(main())
