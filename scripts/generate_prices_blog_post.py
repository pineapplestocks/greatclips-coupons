#!/usr/bin/env python3
"""Generate /blog/great-clips-prices-2026 from live coupon board data.

This page is our primary external backlink target (feeguides.com), so it keeps
the exact URL /blog/great-clips-prices-2026, stays indexable, and reports only
live board figures alongside clearly labeled typical salon menu prices.
"""
from __future__ import annotations
import html, json, statistics, sys
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT))
import national_offer  # noqa: E402
import historical_coupon_prices  # noqa: E402
from coupon_validity import is_expired  # noqa: E402

OUT_PATHS = [
    REPO_ROOT / "docs" / "blog" / "great-clips-prices-2026.html",
    REPO_ROOT / "pages" / "blog" / "great-clips-prices-2026.html",
]
FEED_PATH = REPO_ROOT / "docs" / "data" / "coupons.json"

def esc(text: object) -> str:
    return html.escape(str(text), quote=True)

def _fmt_price(val: float | None) -> str:
    return ("$" + f"{val:.2f}") if val is not None else "Varies"

def _numeric_price(c: dict) -> float | None:
    pv = c.get("price_value")
    if isinstance(pv, (int, float)) and pv < 999:
        return float(pv)
    try:
        v = float(str(c.get("price") or "").replace("$", "").strip())
        return v if v < 999 else None
    except ValueError:
        return None

def compute_prices_data(feed: dict) -> dict:
    scraped_raw = str(feed.get("scraped_at") or feed.get("generated_at") or "")
    scraped_iso = scraped_raw[:10]
    try:
        dt = datetime.strptime(scraped_iso, "%Y-%m-%d").date()
    except ValueError:
        dt = datetime.now().date()
        scraped_iso = dt.strftime("%Y-%m-%d")
    updated_label = f"{dt.strftime('%B')} {dt.day}, {dt.year}"
    coupons = [c for c in feed.get("coupons", []) if not is_expired(c)]
    nat = national_offer.national_offer({"coupons": coupons})
    nat_label = national_offer.deal_label(nat) if nat else None
    nat_is_off = bool(nat and national_offer.is_dollar_off(nat))
    us_fixed = [c for c in coupons if (c.get("country") or "US").upper() == "US" and not national_offer.is_dollar_off(c) and _numeric_price(c) is not None]
    prices = sorted(_numeric_price(c) for c in us_fixed if _numeric_price(c) is not None)
    return {
        "scraped_iso": scraped_iso, "updated_label": updated_label,
        "total_live": len(coupons), "us_fixed_count": len(us_fixed),
        "lowest": prices[0] if prices else None,
        "median": float(statistics.median(prices)) if prices else None,
        "highest": prices[-1] if prices else None,
        "under_10": sum(1 for p in prices if p < 10.0),
        "nat_label": nat_label, "nat_is_off": nat_is_off,
    }

def historical_table(h: dict) -> str:
    d = h["data"]
    rows = [("All tracked fixed-price coupons", h["median"], h["count"])]
    for code, label in (("TX", "Texas"), ("CA", "California"), ("AZ", "Arizona"),
                        ("GA", "Georgia"), ("FL", "Florida")):
        s = d["states"].get(code)
        if s:
            rows.append((label, "$%.2f" % s["median_price"], f"{s['unique_coupons']:,}"))
    body = "".join(
        f'<tr class="border-t border-slate-100"><td class="p-4">{esc(label)}</td>'
        f'<td class="p-4 font-semibold">{esc(median)}</td><td class="p-4">{esc(count)}</td></tr>'
        for label, median, count in rows
    )
    return (
        '<h2 class="text-2xl font-bold text-slate-900 mb-3">Historical Great Clips Coupon Prices</h2>'
        f'<p class="text-sm text-slate-600 mb-4">From our own archive, {esc(h["exact"])}. '
        'Compare these dated coupon figures with the regular price quoted by your salon. '
        f'Monthly median coupon prices ranged from {h["monthly_min"]} to {h["monthly_max"]}, '
        f'and the lowest fixed-price coupon tracked was {h["lowest"]}. '
        'Dollar-off discounts are excluded.</p>'
        '<div class="overflow-x-auto mb-4 border border-slate-200 rounded-xl"><table class="w-full text-sm">'
        '<thead class="bg-slate-100 text-slate-700"><tr>'
        '<th class="text-left p-4 font-semibold">Coupons tracked</th>'
        '<th class="text-left p-4 font-semibold">Median coupon price</th>'
        '<th class="text-left p-4 font-semibold">Fixed-price offers</th>'
        f'</tr></thead><tbody>{body}</tbody></table></div>'
        '<p class="text-sm text-slate-600 mb-8">Source: <a href="/blog/great-clips-coupon-prices-data-study" '
        'class="text-purple-700 underline">GreatClipsDeal coupon prices data study</a>.</p>'
    )


def render_html(d: dict) -> str:
    low_txt = _fmt_price(d["lowest"])
    med_txt = _fmt_price(d["median"])
    high_txt = _fmt_price(d["highest"])
    h = historical_coupon_prices.load()
    cell = f"From {low_txt} (varies by salon)" if d["lowest"] is not None else "Check live coupons"
    nat_line = (f" A separate <strong>{esc(d['nat_label'])} nationwide offer</strong> is also live at participating US salons (a dollar-off discount applied to the local menu price, not a haircut price)." if d["nat_label"] and d["nat_is_off"] else (f" A <strong>{esc(d['nat_label'])} nationwide offer</strong> is also live at participating US salons." if d["nat_label"] else ""))
    meta_desc = (f"Great Clips haircut prices for 2026 (updated {d['updated_label']}): regular adult, senior and kids prices vary by salon; {h['count']} fixed-price coupons tracked {h['period']} had a median of {h['median']}, " + (f"and live coupons starting at {low_txt} ({d['total_live']} active offers)." if d["lowest"] is not None else f"plus {d['total_live']} live offers on the board."))
    live_summary = (f"As of {d['updated_label']}, our scan shows {d['total_live']} live Great Clips offer{'s' if d['total_live'] != 1 else ''}: {d['us_fixed_count']} US fixed-price haircut coupons starting at {low_txt} (median {med_txt}, highest {high_txt})." if d["lowest"] is not None else f"As of {d['updated_label']}, our scan shows {d['total_live']} live Great Clips offer{'s' if d['total_live'] != 1 else ''}.")

    article_schema = {
        "@context":"https://schema.org","@type":"Article",
        "headline":"Great Clips Prices 2026 - Typical Haircut Prices & Live Coupon Deals",
        "description":meta_desc,"image":"https://greatclipsdeal.com/logo.png",
        "datePublished":"2026-01-01","dateModified":d["scraped_iso"],
        "author":{"@type":"Organization","name":"GreatClipsDeal","url":"https://greatclipsdeal.com/"},
        "publisher":{"@type":"Organization","name":"GreatClipsDeal","logo":{"@type":"ImageObject","url":"https://greatclipsdeal.com/logo.png"}},
    }
    faq_schema = {
        "@context":"https://schema.org","@type":"FAQPage",
        "mainEntity":[
            {"@type":"Question","name":"How much is a haircut at Great Clips in 2026?","acceptedAnswer":{"@type":"Answer","text":("Regular Great Clips prices for adult, senior and kids haircuts are set by each franchise salon and vary by location. {h['sentence']} Those are historical coupon prices, not regular menu prices. " + (f"With a live coupon as of {d['updated_label']}, US fixed-price offers start at {low_txt}." if d["lowest"] is not None else "Check greatclipsdeal.com for current live offers."))}},
            {"@type":"Question","name":"How much can I save with a Great Clips coupon?","acceptedAnswer":{"@type":"Answer","text":f"Savings vary by salon and current promotion. {live_summary}"}},
        ],
    }
    breadcrumb_schema = {
        "@context":"https://schema.org","@type":"BreadcrumbList",
        "itemListElement":[
            {"@type":"ListItem","position":1,"name":"Home","item":"https://greatclipsdeal.com/"},
            {"@type":"ListItem","position":2,"name":"Blog","item":"https://greatclipsdeal.com/blog/"},
            {"@type":"ListItem","position":3,"name":"Great Clips Prices 2026","item":"https://greatclipsdeal.com/blog/great-clips-prices-2026"},
        ],
    }

    return (
        '<!DOCTYPE html><html lang="en"><head>'
        '<script async src="https://www.googletagmanager.com/gtag/js?id=G-90ZQ7M4EFR"></script>'
        "<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}gtag('js',new Date());gtag('config','G-90ZQ7M4EFR');</script>"
        '<meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0"><meta name="google-adsense-account" content="ca-pub-3200720519944493">'
        + '<title>Great Clips Prices 2026 - Complete Haircut Price List &amp; Live Coupons</title>'
        + f'<meta name="description" content="{esc(meta_desc)}"><link rel="canonical" href="https://greatclipsdeal.com/blog/great-clips-prices-2026">'
        + f'<meta property="og:type" content="article"><meta property="og:url" content="https://greatclipsdeal.com/blog/great-clips-prices-2026"><meta property="og:title" content="Great Clips Prices 2026 - Typical Prices &amp; Live Coupons"><meta property="og:description" content="{esc(meta_desc)}"><meta property="og:image" content="https://greatclipsdeal.com/logo.png">'
        + '<link rel="stylesheet" href="/assets/tailwind.css"><link rel="icon" type="image/png" sizes="32x32" href="/favicon-32x32.png"><link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png"><style>.gradient-bg{background:linear-gradient(135deg,#667eea 0%,#764ba2 100%)}</style>'
        + f'<script type="application/ld+json">{json.dumps(article_schema)}</script><script type="application/ld+json">{json.dumps(faq_schema)}</script><script type="application/ld+json">{json.dumps(breadcrumb_schema)}</script>'
        + '</head><body class="bg-slate-50 min-h-screen text-slate-800">'
        + f'<header class="gradient-bg text-white py-12"><div class="max-w-3xl mx-auto px-4"><nav class="mb-6 text-sm"><a href="/" class="text-white/90 hover:text-white underline">&larr; Back to Coupons</a><span class="mx-2 text-white/60">/</span><a href="/blog/" class="text-white/90 hover:text-white underline">Blog</a></nav><span class="bg-blue-600 text-white text-xs font-bold px-3 py-1 rounded-full uppercase tracking-wide">Price Guide</span><h1 class="text-4xl md:text-5xl font-extrabold mt-4 mb-4">Great Clips Prices 2026</h1><p class="text-xl text-white/90">Typical menu prices + live coupon data updated from today&rsquo;s board</p><p class="text-white/80 text-sm mt-2">Last updated: {esc(d["updated_label"])}</p></div></header>'
        + f'<main class="max-w-3xl mx-auto px-4 py-12"><article class="bg-white rounded-2xl shadow-md p-8 md:p-12"><p class="text-lg text-slate-700 mb-6">Wondering how much a haircut costs at Great Clips? Regular prices for adults, seniors (65+) and kids are set by each franchise salon, so exact rates vary by location. {h['sentence']} These historical figures describe coupon prices, not regular menu prices, and exclude dollar-off discounts.{nat_line}</p>'
        + f'<div class="bg-purple-50 border border-purple-200 rounded-xl p-6 mb-8"><h2 class="text-xl font-bold text-slate-900 mb-3">Live Coupon Prices Today ({esc(d["updated_label"])})</h2><div class="grid grid-cols-2 sm:grid-cols-4 gap-3 mb-4 text-center"><div class="bg-white rounded-lg p-3 border border-purple-100"><div class="text-xl font-extrabold text-emerald-700 tabular-nums">{low_txt}</div><div class="text-xs text-slate-600">Lowest US Live</div></div><div class="bg-white rounded-lg p-3 border border-purple-100"><div class="text-xl font-extrabold text-slate-900 tabular-nums">{med_txt}</div><div class="text-xs text-slate-600">Median US Live</div></div><div class="bg-white rounded-lg p-3 border border-purple-100"><div class="text-xl font-extrabold text-slate-900 tabular-nums">{d["total_live"]}</div><div class="text-xs text-slate-600">Total Live Offers</div></div><div class="bg-white rounded-lg p-3 border border-purple-100"><div class="text-xl font-extrabold text-purple-700 tabular-nums">{d["under_10"]}</div><div class="text-xs text-slate-600">US Cuts Under $10</div></div></div><a href="/" class="inline-block bg-purple-700 text-white font-semibold px-5 py-2.5 rounded-lg hover:bg-purple-800 transition-colors">See today&rsquo;s Great Clips coupons &rarr;</a></div>'
        + f'<h2 class="text-2xl font-bold text-slate-900 mb-3">Great Clips Regular Menu Prices (Vary by Salon)</h2><p class="text-sm text-slate-600 mb-4">Because Great Clips locations are independently franchised, menu prices vary by city and salon. Confirm exact pricing with your local salon before your visit.</p><div class="overflow-x-auto mb-8 border border-slate-200 rounded-xl"><table class="w-full text-sm"><thead class="bg-slate-100 text-slate-700"><tr><th class="text-left p-4 font-semibold">Service</th><th class="text-left p-4 font-semibold">Regular Menu Price*</th><th class="text-left p-4 font-semibold text-emerald-700">With Live Coupon</th></tr></thead><tbody><tr class="border-t border-slate-100"><td class="p-4">Adult Haircut</td><td class="p-4">Set by each salon</td><td class="p-4 text-emerald-700 font-semibold">{esc(cell)}</td></tr><tr class="border-t border-slate-100 bg-slate-50"><td class="p-4">Senior Haircut (65+)</td><td class="p-4">Set by each salon</td><td class="p-4 text-emerald-700 font-semibold">{esc(cell)}</td></tr><tr class="border-t border-slate-100"><td class="p-4">Kids Haircut</td><td class="p-4">Set by each salon</td><td class="p-4 text-emerald-700 font-semibold">{esc(cell)}</td></tr></tbody></table></div><p class="text-xs text-slate-500 -mt-6 mb-8">*Each franchise salon sets its regular price. Our archive records coupon prices and does not record separate regular prices for adults, seniors or kids.</p>'
        + historical_table(h)
        + '<h2 class="text-2xl font-bold text-slate-900 mb-3">How to Save at Great Clips</h2><ul class="list-disc list-inside text-slate-700 space-y-2 mb-8"><li><strong>Use Live Coupons:</strong> Check <a href="/" class="text-purple-700 underline">today&rsquo;s live coupons</a> or browse by state on the <a href="/states" class="text-purple-700 underline">all-states hub</a>.</li><li><strong>Senior Discount (65+):</strong> Available at participating locations; it can&rsquo;t be combined with a coupon, so compare and pick whichever saves more. <a href="/senior-discount" class="text-purple-700 underline">See senior discount details</a>.</li><li><strong>Track historical pricing:</strong> See state-by-state live and past coupon prices in our <a href="/blog/great-clips-coupon-prices-data-study" class="text-purple-700 underline">coupon prices data study</a>.</li></ul><div class="bg-slate-900 text-white rounded-xl p-6 text-center"><h2 class="text-xl font-bold mb-2">Ready to Save on Your Next Haircut?</h2><p class="text-slate-300 text-sm mb-4">Updated several times a day from official Great Clips promotions.</p><a href="/" class="inline-block bg-purple-600 hover:bg-purple-500 text-white font-semibold px-6 py-3 rounded-lg transition-colors">See today&rsquo;s Great Clips coupons</a></div><div class="mt-8 pt-6 border-t border-slate-200 grid sm:grid-cols-2 gap-4 text-sm"><a href="/blog/great-clips-senior-discount" class="block p-4 border border-slate-200 rounded-lg hover:border-purple-300"><p class="font-bold text-slate-900">Senior Discount Guide</p><p class="text-slate-600">How to get it and compare with coupons</p></a><a href="/blog/great-clips-coupon-prices-data-study" class="block p-4 border border-slate-200 rounded-lg hover:border-purple-300"><p class="font-bold text-slate-900">Coupon Prices Data Study</p><p class="text-slate-600">Live board &amp; state-by-state breakdown</p></a></div></article></main><footer class="bg-slate-900 text-slate-400 py-8 mt-12"><div class="max-w-3xl mx-auto px-4 text-center text-sm"><p>&copy; 2026 GreatClipsDeal.com &middot; Independent coupon tracker, not affiliated with Great Clips Inc.</p></div></footer></body></html>\n'
    )

def generate() -> dict:
    feed = json.loads(FEED_PATH.read_text(encoding="utf-8"))
    data = compute_prices_data(feed)
    markup = render_html(data)
    for out_path in OUT_PATHS:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(markup, encoding="utf-8")
    return data

if __name__ == "__main__":
    d = generate()
    print(f"Wrote great-clips-prices-2026.html: updated={d['scraped_iso']}, total={d['total_live']}, lowest={_fmt_price(d['lowest'])}, nat={d['nat_label']}")
