#!/usr/bin/env python3
"""State-page facts from the live board, for every state page.

- Lowest-price tiles ("Lowest Coupon Price", "Best Price", "Lowest live XX price")
  show the lowest live fixed-price coupon in that state. With none, the tile says
  "None live" - never the nationwide dollar-off label.
- "as low as $X off" becomes the state's live fixed low, or drops "as low as".
- Texas-style "500+" salon tiles get the real count from data/salons.json.
- The stale ItemList > Offer ("$5 off Haircut Coupon" priced 7.99) is rebuilt from
  the state's live fixed-price coupons, or removed when there are none.
- State pages without a server-rendered coupon grid (texas) get one listing the
  state's live coupons.
"""
from __future__ import annotations

import html
import json
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from coupon_validity import is_expired  # noqa: E402
import national_offer  # noqa: E402

DOCS = ROOT / "docs"
STATE_LIST_START = "<!-- GC-STATE-LIVE:START -->"
STATE_LIST_END = "<!-- GC-STATE-LIVE:END -->"

CODES = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA",
    "colorado": "CO", "connecticut": "CT", "delaware": "DE", "florida": "FL", "georgia": "GA",
    "hawaii": "HI", "idaho": "ID", "illinois": "IL", "indiana": "IN", "iowa": "IA",
    "kansas": "KS", "kentucky": "KY", "louisiana": "LA", "maine": "ME", "maryland": "MD",
    "massachusetts": "MA", "michigan": "MI", "minnesota": "MN", "mississippi": "MS",
    "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV", "new-hampshire": "NH",
    "new-jersey": "NJ", "new-mexico": "NM", "new-york": "NY", "north-carolina": "NC",
    "north-dakota": "ND", "ohio": "OH", "oklahoma": "OK", "oregon": "OR", "pennsylvania": "PA",
    "rhode-island": "RI", "south-carolina": "SC", "south-dakota": "SD", "tennessee": "TN",
    "texas": "TX", "utah": "UT", "vermont": "VT", "virginia": "VA", "washington": "WA",
    "west-virginia": "WV", "wisconsin": "WI", "wyoming": "WY",
}


def _fixed(c: dict) -> float | None:
    if national_offer.is_dollar_off(c) or c.get("scope") == "national":
        return None
    if (c.get("country") or "US").upper() != "US":
        return None
    v = c.get("price_value")
    if v is None:
        m = re.search(r"(\d+\.\d\d)", str(c.get("price") or ""))
        v = float(m.group(1)) if m else None
    return float(v) if v is not None else None


def load_board(today: date | None = None) -> list[dict]:
    feed = json.loads((DOCS / "data" / "coupons.json").read_text(encoding="utf-8"))
    return [c for c in feed.get("coupons", []) if not is_expired(c, today)]


def salon_counts() -> Counter:
    raw = json.loads((ROOT / "data" / "salons.json").read_text(encoding="utf-8"))
    rows = raw.get("salons", raw) if isinstance(raw, dict) else raw
    return Counter((s.get("state") or "").upper() for s in rows if isinstance(s, dict))


def state_fixed(board: list[dict], code: str) -> list[dict]:
    return sorted((c for c in board if (c.get("state") or "").upper() == code and _fixed(c) is not None),
                  key=_fixed)


TILE_RE = re.compile(
    r'(<div class="text-(?:2xl|3xl) font-bold text-green-600">)([^<]*)(</div>\s*'
    r'<(p|div) class="[^"]*">(Lowest Coupon Price|Best Price|Lowest live [A-Z]{2} price)</\4>)'
)


def fix_tiles(text: str, low: float | None) -> str:
    def repl(m: re.Match) -> str:
        value = f"${low:.2f}" if low is not None else "None live"
        return m.group(1) + value + m.group(3)
    return TILE_RE.sub(repl, text)


def fix_as_low_as(text: str, low: float | None) -> str:
    if low is not None:
        return re.sub(r"as low as \$\d+(?:\.\d\d)? off", f"as low as ${low:.2f}", text)
    return re.sub(r"as low as \$\d+(?:\.\d\d)? off", "with current coupons", text)


def fix_count_tile(text: str, code: str, name: str, count: int) -> str:
    if not count:
        return text
    pat = re.compile(r'(<div class="text-3xl font-bold text-purple-600">)[\d,]+\+?(</div>\s*'
                     r'<p class="text-slate-600">Great Clips in ' + re.escape(name) + r'</p>)')
    return pat.sub(lambda m: m.group(1) + f"{count:,}" + m.group(2), text)


ITEMLIST_RE = re.compile(
    r'\s*<script type="application/ld\+json">\s*\{[^{}]*?"@type": "ItemList",'
    r'(?:(?!</script>).)*?</script>',
    re.S,
)


def fix_itemlist(text: str, name: str, fixed: list[dict]) -> str:
    if not ITEMLIST_RE.search(text):
        return text
    if not fixed:
        return ITEMLIST_RE.sub("", text, count=1)
    items = []
    for i, c in enumerate(fixed, 1):
        place = ", ".join(x for x in (c.get("location_name"), c.get("city")) if x) or name
        items.append({
            "@type": "Offer",
            "position": i,
            "name": f"{national_offer.deal_label(c)} Haircut Coupon - {place}, {name}",
            "description": f"Great Clips haircut coupon for {place}, {name}",
            "price": f"{_fixed(c):.2f}",
            "priceCurrency": "USD",
            "availability": "https://schema.org/InStock",
            "seller": {"@type": "Organization", "name": "Great Clips"},
        })
    block = {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": f"Great Clips Coupons in {name}",
        "description": f"Live fixed-price haircut coupons for Great Clips in {name}",
        "numberOfItems": len(items),
        "itemListElement": items,
    }
    rendered = '\n    <script type="application/ld+json">\n' + json.dumps(block, indent=8)[0:] + "\n    </script>"
    return ITEMLIST_RE.sub(lambda m: rendered, text, count=1)


def live_list_html(name: str, code: str, fixed: list[dict], board: list[dict]) -> str:
    cards = []
    for c in fixed:
        label = national_offer.deal_label(c)
        place = ", ".join(x for x in (c.get("location_name"), c.get("city")) if x)
        exp = (c.get("expiration") or "").strip()
        code_id = (c.get("url") or "").rstrip("/").rsplit("/", 1)[-1]
        cards.append(
            '<div class="coupon-card bg-white rounded-xl overflow-hidden shadow-md border border-slate-100">'
            '<div class="p-5">'
            f'<span class="bg-green-100 text-green-800 text-sm font-bold px-2 py-1 rounded">{html.escape(label)}</span>'
            f'<p class="text-slate-700 mt-3">{html.escape(label)} haircut coupon - {html.escape(place)}, {code}'
            + (f" (expires {html.escape(exp)})" if exp else "") + "</p>"
            f'<a href="/#request={html.escape(code_id)}" class="mt-4 block w-full bg-purple-700 text-white text-center py-2 rounded-lg hover:bg-purple-800 font-medium">Get Coupon</a>'
            "</div></div>"
        )
    if cards:
        body = '<div class="grid md:grid-cols-2 gap-6">' + "".join(cards) + "</div>"
    else:
        nat = [c for c in board if c.get("scope") == "national"]
        extra = ""
        if nat:
            lab = national_offer.deal_label(nat[0])
            kind = " dollar-off discount" if national_offer.is_dollar_off(nat[0]) else " coupon"
            extra = f" A nationwide <strong>{html.escape(lab)}</strong>{kind} is running instead."
        body = (f'<p class="text-slate-600">No live {html.escape(name)} fixed-price coupon is on the board right now.{extra} '
                '<a href="/" class="text-purple-700 underline font-semibold">See all live coupons</a></p>')
    return (f"{STATE_LIST_START}\n"
            f'        <section class="mb-8" id="live-{code.lower()}-coupons">\n'
            f'            <h2 class="text-2xl font-bold text-slate-900 mb-4">Live {html.escape(name)} coupons</h2>\n'
            f"            {body}\n"
            f"        </section>\n        {STATE_LIST_END}")


def fix_texas_claims(text: str, name: str, code: str, low: float | None) -> str:
    """Title/meta/FAQ that quote the dollar-off label as if it were a haircut price."""
    if low is not None:
        text = re.sub(r"(<title>Great Clips Coupons " + re.escape(name) + r" \d{4} - )\$\d+(?:\.\d\d)? off Haircuts in " + code,
                      lambda m: m.group(1) + f"Haircuts from ${low:.2f} in " + code, text)
        text = re.sub(r"Get \$\d+(?:\.\d\d)? off haircuts in ", f"Find haircut coupons from ${low:.2f} in ", text)
        text = re.sub(r"can pay as little as \$\d+(?:\.\d\d)? off\.", f"coupons have been as low as ${low:.2f}.", text)
    else:
        text = re.sub(r"(<title>Great Clips Coupons " + re.escape(name) + r" \d{4} - )\$\d+(?:\.\d\d)? off Haircuts in " + code,
                      lambda m: m.group(1) + "Local Haircut Deals", text)
        text = re.sub(r"Get \$\d+(?:\.\d\d)? off haircuts in ", "Find haircut coupons in ", text)
        text = re.sub(r"can pay as little as \$\d+(?:\.\d\d)? off\.", "see the coupons that are live now.", text)
    text = text.replace("Updated daily with official Great Clips coupons", "Updated several times a day with official Great Clips coupons")
    text = text.replace(">Daily</div>", ">Several times a day</div>")
    text = text.replace("Updated daily.", "Updated several times a day.")
    text = text.replace("We update our coupon database daily", "We update our coupon database several times a day")
    return text


def refresh(today: date | None = None, check: bool = False) -> int:
    board = load_board(today)
    counts = salon_counts()
    changed = 0
    for slug, code in CODES.items():
        path = DOCS / f"{slug}.html"
        if not path.exists():
            continue
        name = slug.replace("-", " ").title()
        orig = path.read_text(encoding="utf-8")
        text = orig
        fixed = state_fixed(board, code)
        low = _fixed(fixed[0]) if fixed else None
        text = fix_tiles(text, low)
        text = fix_as_low_as(text, low)
        text = fix_count_tile(text, code, name, counts.get(code, 0))
        text = fix_itemlist(text, name, fixed)
        text = fix_texas_claims(text, name, code, low)
        if 'id="couponGrid"' not in text:
            block = live_list_html(name, code, fixed, board)
            if STATE_LIST_START in text:
                text = re.sub(re.escape(STATE_LIST_START) + r".*?" + re.escape(STATE_LIST_END),
                              lambda m: block, text, count=1, flags=re.S)
            elif "<!-- Quick Stats -->" in text:
                text = text.replace("<!-- Quick Stats -->", block + "\n\n        <!-- Quick Stats -->", 1)
        if text != orig:
            changed += 1
            if not check:
                path.write_text(text, encoding="utf-8")
    return changed


if __name__ == "__main__":
    print("state pages refreshed:", refresh(check="--check" in sys.argv))
