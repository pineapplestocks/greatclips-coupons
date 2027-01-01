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
from datetime import date, datetime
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


PRICE_MARK = "<!--gc-live-price-->"
PRICE_MARK_END = "<!--/gc-live-price-->"
FAQ_FALLBACK = "Prices vary by salon; check each coupon for its price and participating locations."


def live_price_sentence(name: str, fixed: list[dict]) -> str:
    """Name the lowest live fixed-price coupon and where it applies."""
    if not fixed:
        return ""
    c = fixed[0]
    sentence = "The lowest live %s coupon right now is $%.2f" % (name, _fixed(c))
    loc = html.unescape(str(c.get("location_name") or "").strip())
    city = html.unescape(str(c.get("city") or "").strip())
    if loc and city:
        sentence += f" at {loc} in {city}"
    elif loc:
        sentence += f" at {loc}"
    elif city:
        sentence += f" in {city}"
    return sentence.rstrip(".") + "."


def clean_prose(text: str, name: str, fixed: list[dict]) -> str:
    """Remove unbacked price, coverage and waiting claims; insert live data."""
    sentence = live_price_sentence(name, fixed)
    slot = PRICE_MARK + PRICE_MARK_END
    faq = sentence or FAQ_FALLBACK

    faq_pat = re.compile(r'"text":\s*("(?:[^"\\]|\\.)*")')

    def faq_replace(m):
        value = json.loads(m.group(1))
        if (re.match(r"Great Clips haircuts in .+ typically cost ", value)
                or value.startswith("The lowest live ")
                or value == FAQ_FALLBACK):
            return '"text": ' + json.dumps(faq)
        return m.group(0)

    text = faq_pat.sub(faq_replace, text)

    whole = [
        r"Regular haircut prices in [^<]+?typically range from [^<]+?\.\s*With our coupons,[^<]*",
        r"Regular prices at [^<]+?Great Clips locations typically range from [^<]+?\.\s*With our coupons,[^<]*",
        r"Without a coupon, expect to pay [^<]+?\.\s*With our coupons,[^<]*",
        r"With our coupons, you can get haircuts for as low as [^<]*?\.",
        r"With our coupons, you can get a haircut for as low as [^<]*?\. Check our homepage for the current best deals\.",
        r"With our daily-updated coupons, [^<]*?residents can save <strong>[^<]*</strong>\.\s*(?:The cheapest coupon running right now is [^<]*?\.|Live coupon prices and dollar-off discounts vary by week and salon—check the current board for active offers\.)",
        r"Prices typically start at <strong>[^<]*</strong> with a coupon, compared to [^<]*?regular price\.",
    ]
    for pat in whole:
        text = re.sub(pat, lambda m: slot, text)

    # A FAQ must still answer its question; use wording without a price.
    text = re.sub(
        r'(<h[23][^>]*>[^<]*(?:cheapest|How much)[^<]*</h[23]>\s*<p[^>]*>)\s*<!--gc-live-price-->.*?<!--/gc-live-price-->',
        lambda m: m.group(1) + "<!--gc-live-price-faq--><!--/gc-live-price-faq-->",
        text, flags=re.S,
    )
    text = re.sub(re.escape(PRICE_MARK) + r".*?" + re.escape(PRICE_MARK_END),
                  lambda m: PRICE_MARK + html.escape(sentence, quote=False) + PRICE_MARK_END, text, flags=re.S)
    text = re.sub(r"<!--gc-live-price-faq-->.*?<!--/gc-live-price-faq-->",
                  lambda m: "<!--gc-live-price-faq-->" + html.escape(faq, quote=False) + "<!--/gc-live-price-faq-->",
                  text, flags=re.S)

    # Keep an empty paragraph marked so a later scrape can fill it again.
    text = text.replace(" data-gc-price-empty>", ">")
    text = re.sub(
        r'(<p(?:\s[^>]*)?)(>)(\s*' + re.escape(PRICE_MARK) + re.escape(PRICE_MARK_END) + r'\s*</p>)',
        lambda m: m.group(1) + ' data-gc-price-empty' + m.group(2) + m.group(3), text
    )
    if 'data-gc-price-empty>' in text and '<style data-gc-price-style>' not in text:
        text = text.replace('</head>', '<style data-gc-price-style>[data-gc-price-empty]{display:none}</style>\n</head>', 1)

    text = re.sub(
        r"Most coupons work at any Great Clips location in ([^<]+?)\. Just show the coupon at checkout!",
        lambda m: f"Check each coupon to see which Great Clips locations in {m.group(1)} accept it before you visit.",
        text,
    )
    text = re.sub(
        r"Most coupons are accepted at Great Clips locations throughout ([^<]+?)\. Some may be specific to certain areas\. Check the coupon details or call ahead if unsure\.",
        lambda m: f"Coupons may be limited to specific salons or areas in {m.group(1)}. Check the coupon details or call ahead if unsure.",
        text,
    )
    text = re.sub(
        r"Most coupons are accepted at participating salons across ([^<]+?)\. Some may be specific to certain cities - check the coupon details and confirm locally\.",
        lambda m: f"Coupons may be limited to specific salons or cities in {m.group(1)}. Check the coupon details and confirm locally.",
        text,
    )
    text = re.sub(
        r"Most coupons work at all ([^<]+?) locations, but some are specific to certain salons\. Check the coupon details before visiting\.",
        "Each coupon lists where it is valid. Check the coupon details before visiting.",
        text,
    )
    text = re.sub(
        r"(<strong>Visit Great Clips</strong> - )Go to any [^<]+? location",
        lambda m: m.group(1) + "Go to a salon listed on the coupon",
        text,
    )
    text = re.sub(
        r"Go to any of the [^<]*?Great Clips locations (?:in|near) ([^<]+?)\.",
        "Go to a Great Clips location that accepts your coupon.",
        text,
    )
    text = re.sub(
        r"Many ([^<]+?) locations offer location-specific coupons in addition to the universal coupons that work anywhere\.",
        lambda m: f"Check each {m.group(1)} coupon for the salons where it is valid.",
        text,
    )
    text = text.replace("Haircut deals for all TX locations", "Haircut deals at participating TX locations")
    text = re.sub(
        r"Find Great Clips coupons for Texas locations\. (?:Get \$[^<\"]*?|Find haircut coupons[^<\"]*?) & all TX cities\.",
        "Find Great Clips coupons for Texas locations. Check which salons accept each coupon.",
        text,
    )
    text = text.replace("Find Great Clips coupons for all Texas locations.", "Find Great Clips coupons for participating Texas locations.")
    text = re.sub(r"(?i)valid at all (?:US|U\.S\.|United States) locations", "valid at participating US locations", text)

    text = re.sub(
        r'\s*<p class="text-slate-600">\s*<strong>Pro tip:</strong> Use the Great Clips app to check wait times at [^<]*? before you go!\s*</p>',
        "", text,
    )
    text = text.replace(
        "Use the Great Clips app to check in online and reduce your wait time.",
        "You can also check in online with the Great Clips app.",
    )
    text = text.replace(
        "You can also check in online via their app to save time.",
        "You can also check in online via their app.",
    )
    text = text.replace(
        "Florida coupons can change fast around busy tourist weeks, so the safest workflow is to open the newest coupon, check the expiration, and show it before the haircut starts.",
        "Before your haircut, open the coupon, check the expiration date, and confirm which salons accept it.",
    )

    text = re.sub(r"Visit any Great Clips in ([^<]+?) and show the coupon at checkout",
                  lambda m: f"Visit a Great Clips in {m.group(1)} that accepts your coupon and show it at checkout", text)
    text = re.sub(r"Coupons are typically accepted at participating salons in ([^<]+?)\. Filter by city on our main page and confirm locally\.",
                  lambda m: f"Check each coupon to see which salons in {m.group(1)} accept it. Filter by city on our main page and confirm locally.", text)
    text = re.sub(r"Our coupons are pulled from official Great Clips Facebook ads and are typically accepted at participating salons in ([^<]+?)\.",
                  lambda m: f"Our coupons are pulled from official Great Clips Facebook ads. Check each coupon to see which participating salons accept it.", text)
    text = re.sub(r"(coupon market covers [\d,]+ salons across [\d,]+ cities), and market-wide offers are generally valid at any of them\.",
                  r"\1. Check each coupon for the salons where it is valid.", text)
    text = re.sub(r"Yes! Most ([^<]+?) Great Clips locations offer senior discounts for customers 65\+\.",
                  "Check with your salon about senior discounts.", text)
    text = re.sub(r"[A-Z][A-Za-z ]+? shoppers usually see a mix of statewide and metro-specific Great Clips offers\. This page helps you start with the broadest coupon view, then narrow down to city pages when local coverage is stronger\.",
                  "Check each coupon for the locations where it is valid. Use this page to find coupons, or browse the city pages below.", text)
    text = text.replace(
        "Ohio usually has strong statewide coupon coverage, but the best value can still vary between Columbus, Cleveland, Cincinnati, Toledo, and Akron.",
        "Check each Ohio coupon for its participating salons in Columbus, Cleveland, Cincinnati, Toledo, and Akron.")
    text = text.replace(
        "Florida deals tend to cluster around large metro areas like Miami, Orlando, Tampa, and Jacksonville, especially when seasonal travel spikes.",
        "Check each Florida coupon for participating salons in Miami, Orlando, Tampa, Jacksonville, and other cities.")
    text = text.replace(
        "Find Great Clips haircut coupons for Texas. Daily updated deals from $5.99-$8.99 at Texas Great Clips locations.",
        "Find Great Clips haircut coupons for Texas. Check which salons accept each coupon.")

    # Nationwide blocks are rewritten by inject_local_links in docs/; keep source copies aligned.
    text = re.sub(r"nationwide, valid at participating Great Clips salons anywhere in the United\s+States &ndash; including all [^<]*?\. Unlike the\s+market-specific offers below, this one does not depend on where you are\.",
                  "nationwide, valid at participating Great Clips salons in the United States. It is not limited to a single city or market.", text)
    text = re.sub(r"and is valid at participating Great Clips salons anywhere in the United States, including the [^<\"]*? in [^<\"?]*?\. It is not tied to a city or market, so it applies here regardless of which local offers are running\.",
                  "and is valid at participating Great Clips salons in the United States. It is not tied to a city or market. Participation is set by each franchise owner, so confirm at the salon.", text)
    text = re.sub(r'participating Great Clips salons across the United States, including \d+ in [^"]*\."',
                  lambda m: 'participating Great Clips salons across the United States; confirm participation at the salon."', text)

    text = re.sub(r"Texas has one of the highest concentrations of Great Clips salons in the United States, with ([\d,]+) locations across the state\. From Houston to El Paso, you're never far from a Great Clips\.",
                  r"There are \1 Great Clips locations in Texas.", text)

    # Metadata and headings that quote a dollar-off discount as a haircut price.
    text = re.sub(r"Get \$\d+(?:\.\d\d)? off haircuts (at|in)\b", lambda m: f"Get haircut coupons {m.group(1)}", text)
    text = re.sub(r"- \$\d+(?:\.\d\d)? off Haircut Deals", "- Local Haircut Deals", text)
    text = re.sub(r"- \$\d+(?:\.\d\d)? off & Local Haircut Deals", "- Local Haircut Deals", text)
    text = re.sub(r"- \$\d+(?:\.\d\d)? off Haircuts (?=[A-Z][a-z]+ \d{4})", "- Local Haircut Deals ", text)
    text = re.sub(r"Get \$\d+(?:\.\d\d)? off haircut deals", "Find haircut coupon deals", text)
    return text

def fix_texas_claims(text: str, name: str, code: str, low: float | None) -> str:
    """Title/meta/FAQ that quote the dollar-off label as if it were a haircut price."""
    if low is not None:
        text = re.sub(r"(<title>Great Clips Coupons " + re.escape(name) + r" \d{4} - )\$\d+(?:\.\d\d)? off Haircuts in " + code,
                      lambda m: m.group(1) + f"Haircuts from ${low:.2f} in " + code, text)
        text = re.sub(r"Get \$\d+(?:\.\d\d)? off haircuts in ", f"Find haircut coupons from ${low:.2f} in ", text)
    else:
        text = re.sub(r"(<title>Great Clips Coupons " + re.escape(name) + r" \d{4} - )\$\d+(?:\.\d\d)? off Haircuts in " + code,
                      lambda m: m.group(1) + "Local Haircut Deals", text)
        text = re.sub(r"Get \$\d+(?:\.\d\d)? off haircuts in ", "Find haircut coupons in ", text)
    text = text.replace("Updated daily with official Great Clips coupons", "Updated several times a day with official Great Clips coupons")
    text = text.replace(">Daily</div>", ">Several times a day</div>")
    text = text.replace("Updated daily.", "Updated several times a day.")
    text = text.replace("We update our coupon database daily", "We update our coupon database several times a day")
    return text


def state_title(name: str, fixed: list[dict], year: int) -> str:
    """Name the city of the lowest live coupon instead of implying a statewide price."""
    prefix = f"Great Clips Coupons {name} {year} - "
    if not fixed:
        return prefix + "Live Coupons and Participating Salons"
    c = fixed[0]
    city = html.unescape(str(c.get("city") or "").strip())
    place = f" in {city}" if city else " at a participating salon"
    price = "$%.2f" % _fixed(c)
    title = prefix + "Live Coupons, Lowest " + price + place
    return html.escape(title, quote=True).replace('&#x27;', '&#39;')


def fix_lowest_stats(text: str, code: str, low: float | None) -> str:
    """Keep the tracked-data block's 'lowest live' card in sync with the live board."""
    start = text.find("<!-- Tracked Data -->")
    if start == -1:
        return text
    head_end = text.find("</div>", start)
    grid = re.compile(r'<div class="grid md:grid-cols-[23] gap-6 mb-6">').search(text, start)
    if not grid or grid.start() - start > 1000:
        return text
    end = text.find('<p class="text-slate-600">These figures come from', grid.end())
    if end == -1:
        return text
    section = text[grid.end():end]
    card = re.compile(
        r'\s*<div class="rounded-xl border border-slate-200 p-5 text-center">'
        r'<div class="text-3xl font-bold text-purple-600">[^<]*</div>'
        r'<p class="text-slate-600">lowest live ' + re.escape(code) + r' price</p></div>'
    )
    existing = card.search(section)
    if low is None:
        new_section = card.sub("", section)
    else:
        new_card = (
            '<div class="rounded-xl border border-slate-200 p-5 text-center">'
            '<div class="text-3xl font-bold text-purple-600">$%.2f</div>'
            '<p class="text-slate-600">lowest live %s price</p></div>'
        ) % (low, code)
        if existing:
            new_section = section[:existing.start()] + "\n                " + new_card + section[existing.end():]
        else:
            median = re.search(
                r'<p class="text-slate-600">median coupon price in ' + re.escape(code) + r'</p>\s*</div>',
                section,
            )
            if not median:
                return text
            new_section = section[:median.end()] + "\n                " + new_card + section[median.end():]
    cols = "3" if low is not None else "2"
    new_grid = f'<div class="grid md:grid-cols-{cols} gap-6 mb-6">'
    return text[:grid.start()] + new_grid + new_section + text[end:]


def fix_state_titles(text: str, name: str, code: str, fixed: list[dict], year: int) -> str:
    from inject_local_links import remove_national_body
    title = state_title(name, fixed, year)
    text = re.sub(r"<title>.*?</title>", lambda m: f"<title>{title}</title>", text, count=1, flags=re.S)
    text = re.sub(r'(<meta property="og:title" content=")[^"]*(")', lambda m: m.group(1) + title + m.group(2), text, count=1)
    text = re.sub(r'(<meta name="twitter:title" content=")[^"]*(")', lambda m: m.group(1) + title + m.group(2), text, count=1)
    low = _fixed(fixed[0]) if fixed else None
    text = fix_lowest_stats(text, code, low)
    now = datetime.now()
    month = now.strftime("%B")
    text = re.sub(
        r'("name":\s*"Great Clips Coupons in ' + re.escape(name) + r' - )[A-Z][a-z]+ 20\d\d(")',
        lambda m: m.group(1) + f"{month} {year}" + m.group(2), text,
    )
    return remove_national_body(text)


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
        text = clean_prose(text, name, fixed)
        text = fix_state_titles(text, name, code, fixed, (today or datetime.now()).year)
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
    changed += refresh_city_and_source_prose(board, check)
    return changed



def refresh_city_and_source_prose(board: list[dict], check: bool = False) -> int:
    """Apply the same prose cleanup to city pages and the source copies in pages/."""
    from inject_local_links import read_city_identity
    names = {code: slug.replace("-", " ").title() for slug, code in CODES.items()}
    changed = 0
    targets = []
    for slug, code in CODES.items():
        targets.append((ROOT / "pages" / f"{slug}.html", code, names[code]))
    for base in (DOCS, ROOT / "pages"):
        for path in sorted((base / "cities").glob("*.html")):
            ident = read_city_identity(path.read_text(encoding="utf-8"))
            if ident and ident[1] in names:
                targets.append((path, ident[1], names[ident[1]]))
    for path, code, name in targets:
        if not path.is_file():
            continue
        orig = path.read_text(encoding="utf-8")
        fixed = state_fixed(board, code)
        text = clean_prose(orig, name, fixed)
        if path.parent == ROOT / "pages":
            text = fix_state_titles(text, name, code, fixed, datetime.now().year)
        if text != orig:
            changed += 1
            if not check:
                path.write_text(text, encoding="utf-8")
    return changed


if __name__ == "__main__":
    print("state pages refreshed:", refresh(check="--check" in sys.argv))
