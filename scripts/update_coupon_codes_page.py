#!/usr/bin/env python3
"""Render /coupon-codes in full from the live coupon board.

Every offer listed comes from docs/data/coupons.json (unexpired only), grouped by
state with salon, price, expiry and link. Dollar-off offers are labelled as
discounts, never as haircut prices. The month in the title rolls with the real
calendar; the "Updated" date is the scrape timestamp, formatted like the
homepage. No 14-day or other unverifiable claims.

Usage: python scripts/update_coupon_codes_page.py [--check]
"""
from __future__ import annotations

import html
import json
import sys
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT))

import national_offer  # noqa: E402
from coupon_validity import is_expired  # noqa: E402
from generate_price_data_study import STATE_NAMES  # noqa: E402

PAGES = [REPO_ROOT / "docs" / "coupon-codes.html", REPO_ROOT / "pages" / "coupon-codes.html"]
FEED = REPO_ROOT / "docs" / "data" / "coupons.json"
CTA = "Get This Coupon &rarr;"


def esc(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def format_scrape_date(raw: str) -> str:
    """Same format as the homepage's 'Updated ...' badge (generate_website.format_date)."""
    try:
        d = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return ""
    suffix = "th"
    if d.day in (1, 21, 31):
        suffix = "st"
    elif d.day in (2, 22):
        suffix = "nd"
    elif d.day in (3, 23):
        suffix = "rd"
    return f"{d.strftime('%B')} {d.day}{suffix}, {d.year}"


def load_coupons() -> tuple[list[dict], str]:
    feed = json.loads(FEED.read_text(encoding="utf-8"))
    coupons = [c for c in feed.get("coupons", []) if not is_expired(c)]
    return coupons, str(feed.get("scraped_at") or "")


def expiry(coupon: dict) -> str:
    raw = str(coupon.get("expiration") or "").strip()
    for fmt in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            d = datetime.strptime(raw, fmt)
            return f"Expires {d.strftime('%B')} {d.day}, {d.year}"
        except ValueError:
            continue
    return "No expiration date listed"


def request_href(coupon: dict) -> str:
    url = coupon.get("url") or ""
    return f"/#request={esc(url.rsplit('/', 1)[-1])}" if url else "/"


def is_us(c: dict) -> bool:
    return (c.get("country") or "US").upper() == "US"


def card(c: dict, title: str, where: str, badge: str) -> str:
    return f"""
                    <div class="border border-slate-200 rounded-xl p-5">
                        <div class="flex items-center justify-between mb-2 gap-3">
                            <span class="text-2xl font-extrabold text-emerald-600">{esc(title)}</span>
                            <span class="bg-purple-100 text-purple-700 text-xs font-bold px-2 py-1 rounded">{esc(badge)}</span>
                        </div>
                        <p class="text-slate-700 text-sm mb-1">{where}</p>
                        <p class="text-slate-500 text-xs mb-3">{esc(expiry(c))}</p>
                        <a href="{request_href(c)}" class="inline-block bg-emerald-500 hover:bg-emerald-600 text-white font-semibold py-2 px-6 rounded-lg transition-colors">{CTA}</a>
                    </div>"""


def build(now: datetime | None = None) -> tuple[str, dict]:
    now = now or datetime.now()
    period = now.strftime("%B %Y")
    coupons, scraped_at = load_coupons()
    updated = format_scrape_date(scraped_at)

    national = [c for c in coupons if c.get("scope") == "national"]
    us_fixed = [c for c in coupons if c.get("scope") != "national" and is_us(c)
                and not national_offer.is_dollar_off(c) and c.get("price_value")]
    us_off_local = [c for c in coupons if c.get("scope") != "national" and is_us(c)
                    and national_offer.is_dollar_off(c)]
    by_state: dict[str, list[dict]] = {}
    for c in us_fixed + us_off_local:
        st = (c.get("state") or "").upper()
        by_state.setdefault(st, []).append(c)

    nat_html = ""
    for c in national:
        label = national_offer.deal_label(c)
        nat_html += card(c, label.upper(), "Nationwide &mdash; valid at participating Great Clips salons in the US. "
                         "<strong>This is a dollar-off discount on the salon's regular price, not a haircut price.</strong>"
                         if national_offer.is_dollar_off(c) else "Nationwide &mdash; participating US salons.",
                         "NATIONWIDE DISCOUNT" if national_offer.is_dollar_off(c) else "NATIONWIDE")

    state_sections = []
    for st in sorted(by_state, key=lambda s: STATE_NAMES.get(s, s)):
        name = STATE_NAMES.get(st, st)
        slug = name.lower().replace(" ", "-")
        items = sorted(by_state[st], key=lambda c: (c.get("price_value") or 999, c.get("city") or ""))
        cards = []
        for c in items:
            off = national_offer.is_dollar_off(c)
            label = national_offer.deal_label(c)
            title = f"{label.upper()} (DISCOUNT)" if off else f"{label} HAIRCUT"
            salon = (c.get("location_name") or "").strip()
            addr = ", ".join(x for x in ((c.get("address") or "").strip(), (c.get("city") or "").strip(), st) if x)
            where = f"<strong>Great Clips {esc(salon)}</strong> &middot; {esc(addr)}" if salon else esc(addr)
            cards.append(card(c, title, where, "DISCOUNT" if off else "LIVE"))
        n = len(items)
        state_link = f'<a href="/{slug}" class="text-purple-700 underline">{esc(name)}</a>' if st in STATE_NAMES else esc(name)
        state_sections.append(f"""
                <section class="mb-8" id="{esc(st.lower())}">
                    <h3 class="text-xl font-bold text-slate-900 mb-1">{state_link} &middot; {n} live offer{'s' if n != 1 else ''}</h3>
                    <p class="text-sm text-slate-500 mb-3"><a href="/{slug}" class="underline">More {esc(name)} Great Clips coupons &rarr;</a></p>
                    <div class="space-y-4">{''.join(cards)}
                    </div>
                </section>""")

    included = {id(c) for c in national + us_fixed + us_off_local}
    other = [c for c in coupons if id(c) not in included]
    if other:
        other_cards = []
        for c in other:
            off = national_offer.is_dollar_off(c)
            label = national_offer.deal_label(c)
            where = ", ".join(str(c.get(k) or "").strip() for k in ("location_name", "city", "state", "country")
                              if str(c.get(k) or "").strip())
            other_cards.append(card(
                c, label.upper() + (" (DISCOUNT)" if off else ""),
                esc(where or "Check the coupon for participating locations"),
                "DISCOUNT" if off else "LIVE",
            ))
        state_sections.append(
            '<section class="mb-8" id="other-offers"><h3 class="text-xl font-bold text-slate-900 mb-3">'
            f'Other live offers &middot; {len(other)}</h3><div class="space-y-4">'
            + "".join(other_cards) + "</div></section>"
        )

    prices = sorted(c["price_value"] for c in us_fixed)
    low = f"${prices[0]:.2f}" if prices else None
    total = len(us_fixed) + len(us_off_local) + len(national) + len(other)
    nat_label = national_offer.deal_label(national[0]) if national else ""

    desc = (f"All {total} live Great Clips coupons for {period}, grouped by state"
            + (f", from {low} haircuts" if low else "")
            + (f", plus a nationwide {nat_label} discount" if nat_label else "")
            + ". Great Clips uses coupon links, not promo codes.")
    summary = (f"As of {updated}, we list <strong>{len(us_fixed)}</strong> live US fixed-price haircut "
               f"coupon{'s' if len(us_fixed) != 1 else ''} across <strong>{len(by_state)}</strong> "
               f"state{'s' if len(by_state) != 1 else ''}"
               + (f" (lowest <strong>{low}</strong>)" if low else "")
               + (f", plus the nationwide <strong>{esc(nat_label)}</strong> discount" if nat_label else "")
               + ".")

    faqs = [
        ("Is there a Great Clips promo code I can type in?",
         "No. Great Clips offers come as coupon links (for example on offers.greatclips.com), not promo codes. "
         "There is no checkout box to type a code into."),
        ("How do I use a Great Clips coupon?",
         "Open the coupon link, then either use it when you check in online, or show the coupon on your phone "
         "at the salon before your haircut. Each coupon lists the salon or area where it is valid."),
        (f"Is the nationwide {nat_label} a haircut price?" if nat_label else "Is a dollar-off offer a haircut price?",
         "No. A dollar-off offer is a discount taken off the salon's regular price. It is not the price of the haircut."),
        ("Do the coupons expire?",
         "Most do. We show the expiration date printed on each offer, and remove expired offers when we refresh the list."),
        ("Can I combine coupons?",
         "The coupon terms we collect state the offer is not valid with any other offer and is limited to one coupon per customer."),
    ]
    faq_html = "".join(f'<div><h3 class="font-semibold text-slate-900 mb-2">{esc(q)}</h3><p class="text-slate-600">{esc(a)}</p></div>' for q, a in faqs)
    faq_schema = json.dumps({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faqs]})

    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <script async src="https://www.googletagmanager.com/gtag/js?id=G-90ZQ7M4EFR"></script>
    <script>
      window.dataLayer = window.dataLayer || [];
      function gtag(){{dataLayer.push(arguments);}}
      gtag('js', new Date());
      gtag('config', 'G-90ZQ7M4EFR');
    </script>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <meta name="google-adsense-account" content="ca-pub-3200720519944493">
    <title>Great Clips Coupon Codes (Updated {esc(period)})</title>
    <meta name="description" content="{esc(desc)}">
    <link rel="canonical" href="https://greatclipsdeal.com/coupon-codes">
    <meta property="og:title" content="Great Clips Coupon Codes (Updated {esc(period)})">
    <meta property="og:description" content="{esc(desc)}">
    <meta property="og:url" content="https://greatclipsdeal.com/coupon-codes">
    <meta property="og:image" content="https://greatclipsdeal.com/logo.png">
    <link rel="icon" type="image/svg+xml" href="/favicon.svg">
    <link rel="stylesheet" href="/assets/tailwind.css">
    <link rel="preload" href="/assets/fonts/plus-jakarta-sans-latin.woff2" as="font" type="font/woff2" crossorigin>
    <style>
        body {{ font-family: 'Plus Jakarta Sans', sans-serif; }}
        .gradient-bg {{ background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); }}
    </style>
    <script type="application/ld+json">{faq_schema}</script>
</head>
<body class="bg-slate-50 min-h-screen">
    <header class="gradient-bg text-white py-8">
        <div class="max-w-4xl mx-auto px-4">
            <nav class="mb-6"><a href="/" class="text-white/80 hover:text-white">&larr; All Coupons</a></nav>
            <div class="flex items-center gap-2 mb-4">
                <span class="bg-emerald-500 text-xs font-bold px-2 py-1 rounded-full">Updated {esc(updated)}</span>
            </div>
            <h1 class="text-4xl md:text-5xl font-extrabold mb-4">Great Clips Coupon Codes</h1>
            <p class="text-xl text-white/80">Live Great Clips coupons for {esc(period)}</p>
        </div>
    </header>

    <main class="max-w-4xl mx-auto px-4 py-12">
        <div class="bg-amber-50 border border-amber-200 rounded-xl p-6 mb-8">
            <h2 class="font-bold text-amber-800 text-lg mb-2">Great Clips doesn't use promo codes</h2>
            <p class="text-amber-700 mb-2">There is no code to type in. Great Clips offers come as <strong>coupon links</strong>. Open the link, then either use it when you <strong>check in online</strong>, or <strong>show the coupon on your phone at the salon</strong> before your haircut.</p>
            <p class="text-amber-700">Most coupons are valid only at the salon or area printed on them, so check the location before you go.</p>
        </div>

        <div class="bg-white rounded-2xl shadow-lg p-8 mb-8">
            <h2 class="text-2xl font-bold text-slate-900 mb-3">Current Great Clips Coupons</h2>
            <p class="text-slate-600 mb-6">{summary}</p>
            {('<h3 class="text-xl font-bold text-slate-900 mb-3">Nationwide</h3><div class="space-y-4 mb-8">' + nat_html + '</div>') if nat_html else ''}
            <h2 class="text-xl font-bold text-slate-900 mb-4">Coupons by state</h2>
            {''.join(state_sections) if state_sections else '<p class="text-slate-600">No state-specific coupon is live right now.</p>'}
            <div class="text-center mt-6">
                <a href="/states" class="inline-block bg-gradient-to-r from-violet-600 to-purple-600 text-white font-bold py-3 px-8 rounded-xl">Browse all 50 states &rarr;</a>
            </div>
        </div>

        <div class="bg-white rounded-2xl shadow-lg p-8 mb-8">
            <h2 class="text-2xl font-bold text-slate-900 mb-6">Great Clips Coupon FAQ</h2>
            <div class="space-y-6">{faq_html}</div>
        </div>
    </main>

    <footer class="bg-slate-900 text-slate-400 py-10 mt-12">
        <div class="max-w-4xl mx-auto px-4 text-center">
            <div class="flex flex-wrap justify-center gap-6 mb-6">
                <a href="/" class="hover:text-white">All Coupons</a>
                <a href="/coupon-codes" class="hover:text-white">Coupon Codes</a>
                <a href="/printable-coupons" class="hover:text-white">Printable</a>
                <a href="/prices" class="hover:text-white">Prices</a>
                <a href="/about" class="hover:text-white">About</a>
            </div>
            <p class="text-sm">&copy; {now.year} GreatClipsDeal.com &middot; Independent, not affiliated with Great Clips, Inc.</p>
        </div>
    </footer>
</body>
</html>
"""
    stats = {"total": total, "us_fixed": len(us_fixed), "states": len(by_state), "national": len(national)}
    return page, stats


def update(text: str = "", now: datetime | None = None) -> str:
    """Backward-compatible: returns the freshly rendered page."""
    return build(now)[0]


def run(check: bool = False) -> bool:
    page, stats = build()
    changed = False
    for p in PAGES:
        old = p.read_text(encoding="utf-8") if p.exists() else ""
        if old != page:
            changed = True
            if not check:
                p.write_text(page, encoding="utf-8")
    print(f"coupon-codes: {'changed' if changed else 'unchanged'} {stats}{' (check)' if check else ''}")
    return changed


def main() -> int:
    run("--check" in sys.argv)
    return 0


if __name__ == "__main__":
    sys.exit(main())
