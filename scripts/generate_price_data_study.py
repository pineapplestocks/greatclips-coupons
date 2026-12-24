#!/usr/bin/env python3
"""Generate /blog/great-clips-coupon-prices-data-study from live site data.

Every live statistic comes strictly from:
  - docs/data/coupons.json        (live verified offers + scrape timestamp)
  - data/salons.json              (official US salon locator counts)
  - data/state_history_stats.json (historical 2025-12-30 to 2026-07-06 dataset)

Dollar-off offers (e.g., "$5 off nationwide") are always reported separately
from fixed haircut prices (e.g., "$7.99 haircut").
"""
from __future__ import annotations
import html, json, statistics, sys
from collections import Counter
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT))
import national_offer  # noqa: E402
from coupon_validity import is_expired  # noqa: E402

OUT_PATH = REPO_ROOT / "docs" / "blog" / "great-clips-coupon-prices-data-study.html"
FEED_PATH = REPO_ROOT / "docs" / "data" / "coupons.json"
SALONS_PATH = REPO_ROOT / "data" / "salons.json"
HIST_PATH = REPO_ROOT / "data" / "state_history_stats.json"

STATE_NAMES = {
    "AL":"Alabama","AK":"Alaska","AZ":"Arizona","AR":"Arkansas","CA":"California",
    "CO":"Colorado","CT":"Connecticut","DE":"Delaware","DC":"District of Columbia",
    "FL":"Florida","GA":"Georgia","HI":"Hawaii","ID":"Idaho","IL":"Illinois",
    "IN":"Indiana","IA":"Iowa","KS":"Kansas","KY":"Kentucky","LA":"Louisiana",
    "ME":"Maine","MD":"Maryland","MA":"Massachusetts","MI":"Michigan","MN":"Minnesota",
    "MS":"Mississippi","MO":"Missouri","MT":"Montana","NE":"Nebraska","NV":"Nevada",
    "NH":"New Hampshire","NJ":"New Jersey","NM":"New Mexico","NY":"New York",
    "NC":"North Carolina","ND":"North Dakota","OH":"Ohio","OK":"Oklahoma","OR":"Oregon",
    "PA":"Pennsylvania","RI":"Rhode Island","SC":"South Carolina","SD":"South Dakota",
    "TN":"Tennessee","TX":"Texas","UT":"Utah","VT":"Vermont","VA":"Virginia",
    "WA":"Washington","WV":"West Virginia","WI":"Wisconsin","WY":"Wyoming",
}

def esc(text: object) -> str:
    return html.escape(str(text), quote=True)

def _fmt_price(val: float | None) -> str:
    return ("$" + f"{val:.2f}") if val is not None else "—"

def _parse_exp_date(raw: object):
    if not raw or str(raw).upper() == "N/A":
        return None
    for fmt in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(raw).strip(), fmt).date()
        except ValueError:
            pass
    return None

def _numeric_price(c: dict) -> float | None:
    pv = c.get("price_value")
    if isinstance(pv, (int, float)) and pv < 999:
        return float(pv)
    try:
        v = float(str(c.get("price") or "").replace("$", "").strip())
        return v if v < 999 else None
    except ValueError:
        return None

def _state_slug(code: str) -> str | None:
    name = STATE_NAMES.get(code)
    if not name or code == "DC":
        return None
    return name.lower().replace(" ", "-")

def compute_study_data(feed: dict, salons_raw: dict | list, hist_raw: dict) -> dict:
    scraped_raw = str(feed.get("scraped_at") or feed.get("generated_at") or "")
    scraped_iso = scraped_raw[:10]
    try:
        scraped_dt = datetime.strptime(scraped_iso, "%Y-%m-%d").date()
    except ValueError:
        scraped_dt = datetime.now().date()
        scraped_iso = scraped_dt.strftime("%Y-%m-%d")
    updated_label = f"{scraped_dt.strftime('%B')} {scraped_dt.day}, {scraped_dt.year}"

    coupons = [c for c in feed.get("coupons", []) if not is_expired(c)]
    salons = salons_raw.get("salons", salons_raw) if isinstance(salons_raw, dict) else salons_raw
    salon_counts = Counter((s.get("state") or "").upper() for s in salons if isinstance(s, dict) and s.get("state"))
    total_salons = sum(salon_counts.values())
    jurisdictions = len(salon_counts)

    nat_offer = national_offer.national_offer({"coupons": coupons})
    nat_label = national_offer.deal_label(nat_offer) if nat_offer else None
    nat_is_off = bool(nat_offer and national_offer.is_dollar_off(nat_offer))

    us_fixed = [
        c for c in coupons
        if (c.get("country") or "US").upper() == "US"
        and not national_offer.is_dollar_off(c)
        and _numeric_price(c) is not None
    ]
    dollar_off = [c for c in coupons if national_offer.is_dollar_off(c)]
    intl = [c for c in coupons if (c.get("country") or "US").upper() != "US"]

    us_prices = sorted(_numeric_price(c) for c in us_fixed if _numeric_price(c) is not None)
    lowest_us = us_prices[0] if us_prices else None
    median_us = float(statistics.median(us_prices)) if us_prices else None
    highest_us = us_prices[-1] if us_prices else None

    live_by_state: dict[str, list[dict]] = {}
    for c in us_fixed:
        st = (c.get("state") or "").upper()
        if st in STATE_NAMES:
            live_by_state.setdefault(st, []).append(c)

    days_remaining, exp_dates, no_exp = [], [], 0
    for c in coupons:
        d = _parse_exp_date(c.get("expiration"))
        if d is None:
            no_exp += 1
            continue
        delta = (d - scraped_dt).days
        if delta >= 0:
            days_remaining.append(delta)
            exp_dates.append(d)
    days_remaining.sort()
    exp_dates.sort()
    exp_buckets = {
        "1-3 days": sum(1 for d in days_remaining if d <= 3),
        "4-7 days": sum(1 for d in days_remaining if 4 <= d <= 7),
        "8-14 days": sum(1 for d in days_remaining if 8 <= d <= 14),
        "15+ days": sum(1 for d in days_remaining if d >= 15),
    }

    hist_period = str(hist_raw.get("period") or "2025-12-30 to 2026-07-06")
    hist_states = hist_raw.get("states", {})
    rows = []
    for code in sorted(STATE_NAMES.keys()):
        st_live = live_by_state.get(code, [])
        st_prices = sorted(_numeric_price(c) for c in st_live if _numeric_price(c) is not None)
        h = hist_states.get(code, {})
        rows.append({
            "code": code, "name": STATE_NAMES[code], "slug": _state_slug(code),
            "salons": salon_counts.get(code, 0), "live_count": len(st_live),
            "live_lowest": st_prices[0] if st_prices else None,
            "hist_median": h.get("median_price"), "hist_lowest": h.get("lowest_price"),
        })
    rows.sort(key=lambda r: (0 if r["live_count"] > 0 else 1, r["live_lowest"] if r["live_lowest"] is not None else 999, -r["salons"]))

    return {
        "scraped_iso": scraped_iso, "updated_label": updated_label,
        "total_live": len(coupons), "us_fixed_count": len(us_fixed),
        "dollar_off_count": len(dollar_off), "intl_count": len(intl),
        "nat_label": nat_label, "nat_is_off": nat_is_off,
        "lowest_us": lowest_us, "median_us": median_us, "highest_us": highest_us,
        "live_state_count": sum(1 for r in rows if r["live_count"] > 0),
        "total_salons": total_salons, "jurisdictions": jurisdictions,
        "exp_with_date": len(days_remaining), "exp_none": no_exp,
        "exp_soonest": f"{exp_dates[0].strftime('%B')} {exp_dates[0].day}, {exp_dates[0].year}" if exp_dates else None,
        "exp_latest": f"{exp_dates[-1].strftime('%B')} {exp_dates[-1].day}, {exp_dates[-1].year}" if exp_dates else None,
        "exp_median_days": int(round(statistics.median(days_remaining))) if days_remaining else None,
        "exp_buckets": exp_buckets, "hist_period": hist_period, "rows": rows,
    }

def render_html(d: dict) -> str:
    nat_sentence = ""
    if d["nat_label"]:
        kind = "a dollar-off discount (not a haircut price)" if d["nat_is_off"] else "a fixed-price nationwide haircut offer"
        nat_sentence = f" One nationwide offer ({d['nat_label']}) is currently live at participating US salons; it is {kind}."
    low_phrase = (f"the lowest live US fixed-price haircut coupon is {_fmt_price(d['lowest_us'])} (median {_fmt_price(d['median_us'])}, range {_fmt_price(d['lowest_us'])}-{_fmt_price(d['highest_us'])})" if d["lowest_us"] is not None else "there are no fixed-price US haircut coupons currently live")
    quotable = (f"As of {d['updated_label']}, GreatClipsDeal is tracking {d['total_live']} live Great Clips coupon offer{'s' if d['total_live'] != 1 else ''} across {d['total_salons']:,} US salons in {d['jurisdictions']} jurisdictions (50 states and Washington, DC). Among {d['us_fixed_count']} live US fixed-price haircut offers across {d['live_state_count']} state{'s' if d['live_state_count'] != 1 else ''}, {low_phrase}.{nat_sentence}")
    meta_desc = (f"Live Great Clips coupon price data updated {d['updated_label']}: {d['total_live']} active offers, {d['total_salons']:,} US salons, " + (f"lowest live US haircut price {_fmt_price(d['lowest_us'])}, " if d["lowest_us"] is not None else "") + (f"{d['nat_label']} nationwide discount, " if d["nat_label"] else "") + "expiry patterns, and state-by-state breakdown.")

    nat_card_html = ""
    if d["nat_label"]:
        note = "This is a <strong>dollar-off discount</strong> applied to the local menu price &mdash; not a haircut price. " if d["nat_is_off"] else ""
        nat_card_html = f'<div class="bg-purple-50 border border-purple-200 rounded-xl p-5 mb-8"><p class="text-sm font-semibold text-purple-800 uppercase tracking-wide mb-1">Active Nationwide Offer</p><p class="text-slate-800"><strong>{esc(d["nat_label"])}</strong> at participating US locations. {note}<a href="/" class="text-purple-700 underline font-medium">View live offers &rarr;</a></p></div>'

    table_rows = []
    for r in d["rows"]:
        st_cell = f'<a href="/{r["slug"]}" class="text-purple-700 underline font-medium">{esc(r["name"])}</a>' if r["slug"] else esc(r["name"])
        live_low = _fmt_price(r["live_lowest"]) if r["live_count"] > 0 else "—"
        hist_med = _fmt_price(r["hist_median"]) if r["hist_median"] is not None else "—"
        hist_low = _fmt_price(r["hist_lowest"]) if r["hist_lowest"] is not None else "—"
        cls = "text-emerald-700" if r["live_count"] > 0 else "text-slate-400"
        table_rows.append(f'<tr class="border-t border-slate-100 hover:bg-slate-50"><td class="py-2.5 px-3 font-medium text-slate-900">{st_cell}</td><td class="py-2.5 px-3 text-right text-slate-700 tabular-nums">{r["salons"]:,}</td><td class="py-2.5 px-3 text-right text-slate-700 tabular-nums">{r["live_count"]}</td><td class="py-2.5 px-3 text-right font-semibold {cls} tabular-nums">{live_low}</td><td class="py-2.5 px-3 text-right text-slate-600 tabular-nums">{hist_med}</td><td class="py-2.5 px-3 text-right text-slate-600 tabular-nums">{hist_low}</td></tr>')
    table_rows_html = "\n".join(table_rows)

    exp_rows_html = "\n".join(f'<tr class="border-t border-slate-100"><td class="py-2 px-3 text-slate-700">{esc(k)}</td><td class="py-2 px-3 text-right font-semibold text-slate-900 tabular-nums">{v}</td></tr>' for k, v in d["exp_buckets"].items())
    exp_summary = (f"Of the {d['total_live']} live offers, <strong>{d['exp_with_date']}</strong> list an explicit expiration date and <strong>{d['exp_none']}</strong> have no expiration date listed. Listed expirations run from <strong>{esc(d['exp_soonest'])}</strong> through <strong>{esc(d['exp_latest'])}</strong>, with a median of <strong>{d['exp_median_days']} days remaining</strong> as of {esc(d['updated_label'])}." if d["exp_with_date"] > 0 else f"None of the {d['total_live']} live offers currently list an explicit expiration date.")

    article_schema = {
        "@context":"https://schema.org","@type":"Article",
        "headline":"Great Clips Coupon Prices & State Data Study (Live Board + Historical Benchmarks)",
        "description":meta_desc,"image":"https://greatclipsdeal.com/logo.png",
        "datePublished":"2026-07-06","dateModified":d["scraped_iso"],
        "author":{"@type":"Person","name":"Kumar Chaudhari","url":"https://greatclipsdeal.com/author/kumar-chaudhari"},
        "publisher":{"@type":"Organization","name":"GreatClipsDeal","logo":{"@type":"ImageObject","url":"https://greatclipsdeal.com/logo.png"}},
    }
    dataset_schema = {
        "@context":"https://schema.org","@type":"Dataset",
        "name":"Great Clips Live Coupon Prices & US Salon Coverage Dataset",
        "description":quotable,"url":"https://greatclipsdeal.com/blog/great-clips-coupon-prices-data-study",
        "isAccessibleForFree":True,"temporalCoverage":f"2025-12-30/{d['scraped_iso']}","dateModified":d["scraped_iso"],
        "creator":{"@type":"Organization","name":"GreatClipsDeal","url":"https://greatclipsdeal.com/"},
        "variableMeasured":["Live coupon offer count","Lowest live US fixed haircut price by state","Nationwide dollar-off discount offers","US Great Clips salon count by state","Days remaining until listed coupon expiration"],
        "distribution":[{"@type":"DataDownload","encodingFormat":"application/json","contentUrl":"https://greatclipsdeal.com/data/coupons.json"}],
    }
    faq_schema = {
        "@context":"https://schema.org","@type":"FAQPage",
        "mainEntity":[
            {"@type":"Question","name":"What is the lowest live Great Clips haircut coupon price right now?","acceptedAnswer":{"@type":"Answer","text":(f"As of {d['updated_label']}, the lowest live US fixed-price haircut coupon on our board is {_fmt_price(d['lowest_us'])}. " + (f"A separate {d['nat_label']} nationwide offer is also live, which is a dollar-off discount rather than a haircut price." if d["nat_label"] and d["nat_is_off"] else "")).strip()}},
            {"@type":"Question","name":"How many Great Clips salons are in the US?","acceptedAnswer":{"@type":"Answer","text":f"Our official salon locator dataset currently counts {d['total_salons']:,} Great Clips salons across {d['jurisdictions']} US jurisdictions (50 states and Washington, DC)."}},
            {"@type":"Question","name":"How often is this dataset updated?","acceptedAnswer":{"@type":"Answer","text":"Our automated pipeline checks official Great Clips promotions every six hours, refreshes docs/data/coupons.json, and regenerates this study from the latest scrape."}},
            {"@type":"Question","name":"Are $5.99 Great Clips coupons still common?","acceptedAnswer":{"@type":"Answer","text":f"In our past six-month tracking dataset ({d['hist_period']}; 960 coupons), offers under $6 made up about 15% of tracked deals. Availability changes daily; check the live board above for today's active offers."}},
        ],
    }
    breadcrumb_schema = {
        "@context":"https://schema.org","@type":"BreadcrumbList",
        "itemListElement":[
            {"@type":"ListItem","position":1,"name":"Home","item":"https://greatclipsdeal.com/"},
            {"@type":"ListItem","position":2,"name":"Blog","item":"https://greatclipsdeal.com/blog/"},
            {"@type":"ListItem","position":3,"name":"Coupon Prices Data Study","item":"https://greatclipsdeal.com/blog/great-clips-coupon-prices-data-study"},
        ],
    }

    return (
        '<!DOCTYPE html><html lang="en"><head>'
        '<script async src="https://www.googletagmanager.com/gtag/js?id=G-90ZQ7M4EFR"></script>'
        "<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}gtag('js',new Date());gtag('config','G-90ZQ7M4EFR');</script>"
        '<meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">'
        '<meta name="google-adsense-account" content="ca-pub-3200720519944493">'
        + f'<title>Great Clips Coupon Prices Data Study ({esc(d["updated_label"])}) | Live &amp; Historical Data</title>'
        + f'<meta name="description" content="{esc(meta_desc)}">'
        + '<link rel="canonical" href="https://greatclipsdeal.com/blog/great-clips-coupon-prices-data-study">'
        + f'<meta property="og:type" content="article"><meta property="og:url" content="https://greatclipsdeal.com/blog/great-clips-coupon-prices-data-study"><meta property="og:title" content="Great Clips Coupon Prices Data Study ({esc(d["updated_label"])})"><meta property="og:description" content="{esc(meta_desc)}"><meta property="og:image" content="https://greatclipsdeal.com/logo.png">'
        + '<link rel="stylesheet" href="/assets/tailwind.css"><link rel="icon" type="image/png" sizes="32x32" href="/favicon-32x32.png"><link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png"><link rel="preload" href="/assets/fonts/plus-jakarta-sans-latin.woff2" as="font" type="font/woff2" crossorigin>'
        + '<style>body{font-family:\'Plus Jakarta Sans\',system-ui,sans-serif}.gradient-bg{background:linear-gradient(135deg,#667eea 0%,#764ba2 100%)}</style>'
        + f'<script type="application/ld+json">{json.dumps(article_schema)}</script>'
        + f'<script type="application/ld+json">{json.dumps(dataset_schema)}</script>'
        + f'<script type="application/ld+json">{json.dumps(faq_schema)}</script>'
        + f'<script type="application/ld+json">{json.dumps(breadcrumb_schema)}</script>'
        + '</head><body class="bg-slate-50 min-h-screen text-slate-800">'
        + f'<header class="gradient-bg text-white py-12"><div class="max-w-4xl mx-auto px-4"><nav class="mb-6 text-sm"><a href="/" class="text-white/90 hover:text-white underline">&larr; Back to Coupons</a><span class="mx-2 text-white/60">/</span><a href="/blog/" class="text-white/90 hover:text-white underline">Blog</a></nav><span class="bg-emerald-600 text-white text-xs font-bold px-3 py-1 rounded-full uppercase tracking-wide">Live Data Study</span><h1 class="text-3xl md:text-5xl font-extrabold mt-4 mb-4">Great Clips Coupon Prices: Live Board &amp; State Data Study</h1><p class="text-lg md:text-xl text-white/90">Auto-refreshed from verified live coupons, official salon counts, and six months of historical tracking</p><p class="text-white/80 text-sm mt-3">Data updated <strong>{esc(d["updated_label"])}</strong> &middot; Originally published July 6, 2026 &middot; By <a href="/author/kumar-chaudhari" class="underline hover:text-white">Kumar Chaudhari</a></p></div></header>'
        + '<main class="max-w-4xl mx-auto px-4 py-10"><article class="bg-white rounded-2xl shadow-md p-6 md:p-10">'
        + f'<section class="mb-8 border-l-4 border-purple-600 pl-5 py-1" aria-label="Summary"><p class="text-slate-900 text-base md:text-lg leading-relaxed">{esc(quotable)}</p></section>'
        + f'<section class="grid grid-cols-2 md:grid-cols-4 gap-4 mb-8" aria-label="Live snapshot statistics"><div class="rounded-xl bg-slate-50 border border-slate-200 p-4 text-center"><div class="text-2xl md:text-3xl font-extrabold text-purple-700 tabular-nums">{d["total_live"]}</div><div class="text-xs md:text-sm text-slate-600 mt-1">Live Offers Tracked</div></div><div class="rounded-xl bg-slate-50 border border-slate-200 p-4 text-center"><div class="text-2xl md:text-3xl font-extrabold text-emerald-700 tabular-nums">{_fmt_price(d["lowest_us"])}</div><div class="text-xs md:text-sm text-slate-600 mt-1">Lowest Live US Haircut</div></div><div class="rounded-xl bg-slate-50 border border-slate-200 p-4 text-center"><div class="text-2xl md:text-3xl font-extrabold text-slate-900 tabular-nums">{d["total_salons"]:,}</div><div class="text-xs md:text-sm text-slate-600 mt-1">US Salons ({d["jurisdictions"]} states/DC)</div></div><div class="rounded-xl bg-slate-50 border border-slate-200 p-4 text-center"><div class="text-2xl md:text-3xl font-extrabold text-slate-900 tabular-nums">{d["live_state_count"]}</div><div class="text-xs md:text-sm text-slate-600 mt-1">States w/ Live Local Price</div></div></section>'
        + nat_card_html
        + f'<section class="mb-10"><h2 class="text-2xl font-bold text-slate-900 mb-3">Live Offer Breakdown ({esc(d["updated_label"])})</h2><ul class="list-disc list-inside text-slate-700 space-y-1.5"><li><strong>{d["us_fixed_count"]}</strong> US fixed-price haircut coupons (lowest <strong>{_fmt_price(d["lowest_us"])}</strong>, median <strong>{_fmt_price(d["median_us"])}</strong>, highest <strong>{_fmt_price(d["highest_us"])}</strong>).</li><li><strong>{d["dollar_off_count"]}</strong> dollar-off discount offer{"s" if d["dollar_off_count"] != 1 else ""} (reported separately from haircut prices).</li><li><strong>{d["intl_count"]}</strong> non-US (Canadian) offer{"s" if d["intl_count"] != 1 else ""} excluded from US price statistics.</li><li>Download the live JSON feed directly: <a href="/data/coupons.json" class="text-purple-700 underline">/data/coupons.json</a>.</li></ul></section>'
        + f'<section class="mb-10"><h2 class="text-2xl font-bold text-slate-900 mb-2">Lowest Live Price &amp; Salon Count by State</h2><p class="text-sm text-slate-600 mb-4">Live columns reflect unexpired US fixed-price haircut coupons as of {esc(d["updated_label"])} (dollar-off and Canadian offers excluded). &ldquo;&mdash;&rdquo; means no state-specific fixed-price coupon is live right now. Historical columns come strictly from our past tracking period (<strong>{esc(d["hist_period"])}</strong>).</p><div class="overflow-x-auto border border-slate-200 rounded-xl"><table class="w-full text-sm"><thead class="bg-slate-100 text-slate-700"><tr><th class="py-2.5 px-3 text-left font-semibold">State / DC</th><th class="py-2.5 px-3 text-right font-semibold">Salons</th><th class="py-2.5 px-3 text-right font-semibold">Live Offers</th><th class="py-2.5 px-3 text-right font-semibold">Lowest Live</th><th class="py-2.5 px-3 text-right font-semibold">Hist. Median*</th><th class="py-2.5 px-3 text-right font-semibold">Hist. Lowest*</th></tr></thead><tbody>{table_rows_html}</tbody></table></div><p class="text-xs text-slate-500 mt-2">*Historical period: {esc(d["hist_period"])}. Source: data/state_history_stats.json.</p></section>'
        + f'<section class="mb-10"><h2 class="text-2xl font-bold text-slate-900 mb-3">Live Coupon Expiration Patterns</h2><p class="text-slate-700 mb-4">{exp_summary}</p><div class="max-w-sm overflow-x-auto border border-slate-200 rounded-xl"><table class="w-full text-sm"><thead class="bg-slate-100 text-slate-700"><tr><th class="py-2 px-3 text-left font-semibold">Days Remaining</th><th class="py-2 px-3 text-right font-semibold">Live Offers</th></tr></thead><tbody>{exp_rows_html}</tbody></table></div><p class="text-xs text-slate-500 mt-2">For multi-month lifespan data across 940 past coupons, see <a href="/blog/how-long-do-great-clips-coupons-last" class="text-purple-700 underline">How Long Do Great Clips Coupons Last?</a></p></section>'
        + f'<section class="mb-10 bg-slate-50 border border-slate-200 rounded-xl p-6"><h2 class="text-xl font-bold text-slate-900 mb-2">Past Six-Month Benchmark (Dec 2025 &ndash; Jul 2026)</h2><p class="text-sm text-slate-600 mb-3">These findings describe our past 960-coupon dataset ({esc(d["hist_period"])}), not today\'s live board:</p><ul class="list-disc list-inside text-sm text-slate-700 space-y-1"><li>The most common coupon price during that period was <strong>$10.99</strong>, followed by $9.99.</li><li>Sub-$6 haircut deals ($4.99&ndash;$5.99) represented roughly <strong>15% of past tracked coupons</strong>.</li><li>Monthly median board prices stayed between <strong>$8.99 and $10.99</strong> across Jan&ndash;Jul 2026.</li><li>State medians ranged from <strong>$8.99 in Texas</strong> to <strong>$15.99 in California</strong> among high-volume states.</li></ul></section>'
        + f'<section class="mb-10 bg-slate-50 border border-slate-200 rounded-xl p-6 text-sm text-slate-700 space-y-2"><h2 class="text-xl font-bold text-slate-900 mb-2">Methodology</h2><p><strong>Collection &amp; cadence:</strong> Our automated pipeline scans official Great Clips Facebook advertisements every six hours and verifies each redemption link on <code>offers.greatclips.com</code>. Every live number on this page regenerates automatically from <code>docs/data/coupons.json</code> (latest scrape: {esc(d["scraped_iso"])}).</p><p><strong>Price classification:</strong> Dollar-off discounts (such as a nationwide $5 off offer) are excluded from haircut-price minimums, medians, and ranges. Non-US offers (e.g., Canada) are counted in total offers but excluded from US price statistics.</p><p><strong>Salon counts:</strong> State salon totals ({d["total_salons"]:,} across {d["jurisdictions"]} US jurisdictions) come from our locator snapshot in <code>data/salons.json</code>.</p><p><strong>Historical comparison:</strong> Past-period medians and lows are computed from <code>data/state_history_stats.json</code> ({esc(d["hist_period"])}) and labeled separately from live offers. Read more about <a href="/how-we-verify-coupons" class="text-purple-700 underline">how we verify coupons</a>.</p></section>'
        + '<section><h2 class="text-lg font-bold text-slate-900 mb-2">Related Reading</h2><ul class="list-disc list-inside text-sm space-y-1 text-slate-700"><li><a href="/" class="text-purple-700 underline">Today\'s Live Great Clips Coupons</a></li><li><a href="/states" class="text-purple-700 underline">Coupons by State (All 50 States)</a></li><li><a href="/blog/how-long-do-great-clips-coupons-last" class="text-purple-700 underline">How Long Do Great Clips Coupons Last? (940-Coupon Study)</a></li><li><a href="/blog/which-states-get-the-most-great-clips-coupons" class="text-purple-700 underline">Which States Get the Most Great Clips Coupons?</a></li><li><a href="/blog/great-clips-prices-2026" class="text-purple-700 underline">Great Clips Regular Prices 2026</a></li></ul></section>'
        + '</article></main><footer class="bg-slate-900 text-slate-400 py-8 mt-12"><div class="max-w-4xl mx-auto px-4 text-center text-sm"><p>&copy; 2026 GreatClipsDeal.com &middot; Independent coupon tracker, not affiliated with Great Clips Inc.</p></div></footer></body></html>\n'
    )

def generate(out_path: Path = OUT_PATH) -> dict:
    feed = json.loads(FEED_PATH.read_text(encoding="utf-8"))
    salons_raw = json.loads(SALONS_PATH.read_text(encoding="utf-8")) if SALONS_PATH.exists() else []
    hist_raw = json.loads(HIST_PATH.read_text(encoding="utf-8")) if HIST_PATH.exists() else {}
    data = compute_study_data(feed, salons_raw, hist_raw)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_html(data), encoding="utf-8")
    return data

if __name__ == "__main__":
    d = generate()
    print(f"Wrote {OUT_PATH.relative_to(REPO_ROOT)}: updated={d['scraped_iso']}, total={d['total_live']}, us_fixed={d['us_fixed_count']}, lowest_us={_fmt_price(d['lowest_us'])}, nat={d['nat_label']}, salons={d['total_salons']}, live_states={d['live_state_count']}")
