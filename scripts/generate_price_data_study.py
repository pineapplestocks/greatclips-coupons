#!/usr/bin/env python3
"""Generate /blog/great-clips-coupon-prices-data-study from live site data.

Every live statistic comes strictly from:
  - docs/data/coupons.json        (live verified offers + scrape timestamp)
  - data/salons.json              (official US salon locator counts)
  - data/state_history_stats.json (historical 2025-12-30 to 2026-07-06 dataset,
                                   fixed-price haircut coupons only)

Dollar-off offers (e.g., "$5 off nationwide", "$3 off Canada") are always reported
separately from fixed haircut prices (e.g., "$7.99 haircut") and reconcile cleanly
to the total live offer count.
"""
from __future__ import annotations

import html
import json
import statistics
import sys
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
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois",
    "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon",
    "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia",
    "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}


def esc(text: object) -> str:
    return html.escape(str(text), quote=True)


def _fmt_price(val: float | None) -> str:
    return ("$" + f"{val:.2f}") if val is not None else "—"


def _plural(n: int, singular: str, plural: str | None = None) -> str:
    return singular if n == 1 else (plural or f"{singular}s")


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
    nat_amount_short = None
    if nat_offer and nat_is_off:
        nv = _numeric_price(nat_offer)
        if nv is not None:
            nat_amount_short = f"${int(nv)}" if nv.is_integer() else _fmt_price(nv)

    # Mutually exclusive classification so counts always reconcile to total_live.
    us_fixed: list[dict] = []
    us_dollar_off: list[dict] = []
    intl_dollar_off: list[dict] = []
    intl_fixed: list[dict] = []
    other_offers: list[dict] = []
    for c in coupons:
        country = (c.get("country") or "US").upper()
        is_off = bool(national_offer.is_dollar_off(c))
        if country == "US":
            if is_off:
                us_dollar_off.append(c)
            elif _numeric_price(c) is not None:
                us_fixed.append(c)
            else:
                other_offers.append(c)
        else:
            if is_off:
                intl_dollar_off.append(c)
            elif _numeric_price(c) is not None:
                intl_fixed.append(c)
            else:
                other_offers.append(c)

    intl_labels = [national_offer.deal_label(c) for c in intl_dollar_off if national_offer.deal_label(c)]

    us_prices = sorted(_numeric_price(c) for c in us_fixed if _numeric_price(c) is not None)
    lowest_us = us_prices[0] if us_prices else None
    median_us = float(statistics.median(us_prices)) if us_prices else None
    highest_us = us_prices[-1] if us_prices else None

    live_by_state: dict[str, list[dict]] = {}
    for c in us_fixed:
        st = (c.get("state") or "").upper()
        if st in STATE_NAMES:
            live_by_state.setdefault(st, []).append(c)

    leader_state = None
    leader_count = 0
    if live_by_state:
        leader_code, leader_list = max(
            live_by_state.items(),
            key=lambda kv: (len(kv[1]), -min(_numeric_price(c) or 999 for c in kv[1]), kv[0]),
        )
        leader_state = STATE_NAMES[leader_code]
        leader_count = len(leader_list)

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
    exp_within_7 = sum(1 for d in days_remaining if d <= 7)
    exp_buckets = {
        "1-3 days": sum(1 for d in days_remaining if d <= 3),
        "4-7 days": sum(1 for d in days_remaining if 4 <= d <= 7),
        "8-14 days": sum(1 for d in days_remaining if 8 <= d <= 14),
        "15+ days": sum(1 for d in days_remaining if d >= 15),
    }

    hist_period = str(hist_raw.get("period") or "2025-12-30 to 2026-07-06")
    hist_states = hist_raw.get("states", {})
    hist_bench = (hist_raw.get("benchmark") or {}).get("fixed_only") or {}
    hist_bench_meta = hist_raw.get("benchmark") or {}
    hist_excluded_total = int(hist_raw.get("excluded_dollar_off_total") or 0)
    hist_excluded_by_amt = hist_raw.get("excluded_by_amount") or {}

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
        "scraped_iso": scraped_iso,
        "updated_label": updated_label,
        "total_live": len(coupons),
        "us_fixed_count": len(us_fixed),
        "us_dollar_off_count": len(us_dollar_off),
        "intl_dollar_off_count": len(intl_dollar_off),
        "intl_fixed_count": len(intl_fixed),
        "other_count": len(other_offers),
        "intl_labels": intl_labels,
        "nat_label": nat_label,
        "nat_is_off": nat_is_off,
        "nat_amount_short": nat_amount_short,
        "lowest_us": lowest_us,
        "median_us": median_us,
        "highest_us": highest_us,
        "live_state_count": sum(1 for r in rows if r["live_count"] > 0),
        "leader_state": leader_state,
        "leader_count": leader_count,
        "total_salons": total_salons,
        "jurisdictions": jurisdictions,
        "exp_with_date": len(days_remaining),
        "exp_within_7": exp_within_7,
        "exp_none": no_exp,
        "exp_soonest": f"{exp_dates[0].strftime('%B')} {exp_dates[0].day}, {exp_dates[0].year}" if exp_dates else None,
        "exp_latest": f"{exp_dates[-1].strftime('%B')} {exp_dates[-1].day}, {exp_dates[-1].year}" if exp_dates else None,
        "exp_median_days": int(round(statistics.median(days_remaining))) if days_remaining else None,
        "exp_buckets": exp_buckets,
        "hist_period": hist_period,
        "hist_bench": hist_bench,
        "hist_bench_meta": hist_bench_meta,
        "hist_excluded_total": hist_excluded_total,
        "hist_excluded_by_amt": hist_excluded_by_amt,
        "rows": rows,
    }


def _build_key_findings(d: dict) -> str:
    parts: list[str] = []
    if d["lowest_us"] is not None and d["median_us"] is not None:
        parts.append(
            f"The cheapest live Great Clips haircut coupon in the US is {_fmt_price(d['lowest_us'])}, "
            f"and the typical live coupon is {_fmt_price(d['median_us'])}."
        )
    elif d["lowest_us"] is not None:
        parts.append(f"The cheapest live Great Clips haircut coupon in the US is {_fmt_price(d['lowest_us'])}.")

    st_cnt = d["live_state_count"]
    st_word = _plural(st_cnt, "state")
    st_verb = "has" if st_cnt == 1 else "have"
    lead_clause = f", led by {d['leader_state']} with {d['leader_count']}" if d["leader_state"] else ""
    parts.append(
        f"GreatClipsDeal is tracking {d['total_live']} live {_plural(d['total_live'], 'offer')} "
        f"across {d['total_salons']:,} US salons, but only {st_cnt} {st_word} {st_verb} "
        f"a local fixed-price coupon right now{lead_clause}."
    )

    if d["exp_with_date"] > 0:
        w7 = d["exp_within_7"]
        w7_verb = "expires" if w7 == 1 else "expire"
        parts.append(
            f"Most coupons don't last long: of the {d['exp_with_date']} "
            f"{_plural(d['exp_with_date'], 'offer')} with a listed expiration date, "
            f"{w7} {w7_verb} within a week."
        )

    if d["nat_label"] and d["nat_is_off"] and d["nat_amount_short"]:
        parts.append(
            f"The nationwide {d['nat_label']} is a discount on the local menu price, "
            f"not a {d['nat_amount_short']} haircut."
        )
    elif d["nat_label"]:
        parts.append(f"A separate nationwide {d['nat_label']} offer is also active at participating US salons.")

    return " ".join(parts)


def render_html(d: dict) -> str:
    key_findings = _build_key_findings(d)
    meta_desc = (
        f"Live Great Clips coupon price data updated {d['updated_label']}: {d['total_live']} active offers, "
        f"{d['total_salons']:,} US salons in all 50 states and DC, "
        + (f"lowest live US haircut price {_fmt_price(d['lowest_us'])}, " if d["lowest_us"] is not None else "")
        + (f"{d['nat_label']} nationwide discount, " if d["nat_label"] else "")
        + "expiry patterns, and cleaned state-by-state historical benchmarks."
    )

    nat_card_html = ""
    if d["nat_label"]:
        note = "This is a <strong>dollar-off discount</strong> applied to the local menu price &mdash; not a haircut price. " if d["nat_is_off"] else ""
        nat_card_html = (
            f'<div class="bg-purple-50 border border-purple-200 rounded-xl p-5 mb-8">'
            f'<p class="text-sm font-semibold text-purple-800 uppercase tracking-wide mb-1">Active Nationwide Offer</p>'
            f'<p class="text-slate-800"><strong>{esc(d["nat_label"])}</strong> at participating US locations. '
            f'{note}<a href="/" class="text-purple-700 underline font-medium">View live offers &rarr;</a></p></div>'
        )

    # Mutually exclusive breakdown bullets that always sum to total_live.
    breakdown_items = [
        f"<li><strong>{d['us_fixed_count']}</strong> US fixed-price haircut {_plural(d['us_fixed_count'], 'coupon')} "
        f"(lowest <strong>{_fmt_price(d['lowest_us'])}</strong>, median <strong>{_fmt_price(d['median_us'])}</strong>, "
        f"highest <strong>{_fmt_price(d['highest_us'])}</strong>).</li>"
    ]
    if d["us_dollar_off_count"] > 0:
        breakdown_items.append(
            f"<li><strong>{d['us_dollar_off_count']}</strong> US dollar-off discount "
            f"{_plural(d['us_dollar_off_count'], 'offer')} "
            + (f"(<strong>{esc(d['nat_label'])}</strong> nationwide) " if d["nat_label"] and d["nat_is_off"] else "")
            + "&mdash; reported separately from haircut prices.</li>"
        )
    if d["intl_dollar_off_count"] > 0:
        lbl = f" ({', '.join(esc(x) for x in d['intl_labels'])})" if d["intl_labels"] else ""
        breakdown_items.append(
            f"<li><strong>{d['intl_dollar_off_count']}</strong> Canadian dollar-off "
            f"{_plural(d['intl_dollar_off_count'], 'offer')}{lbl} &mdash; also a dollar-off discount, "
            f"excluded from US haircut-price statistics.</li>"
        )
    if d["intl_fixed_count"] > 0:
        breakdown_items.append(
            f"<li><strong>{d['intl_fixed_count']}</strong> Canadian fixed-price "
            f"{_plural(d['intl_fixed_count'], 'offer')} &mdash; excluded from US price statistics.</li>"
        )
    if d["other_count"] > 0:
        breakdown_items.append(
            f"<li><strong>{d['other_count']}</strong> other unpriced "
            f"{_plural(d['other_count'], 'offer')}.</li>"
        )
    breakdown_sum = (
        d["us_fixed_count"]
        + d["us_dollar_off_count"]
        + d["intl_dollar_off_count"]
        + d["intl_fixed_count"]
        + d["other_count"]
    )
    breakdown_parts = [str(d["us_fixed_count"])]
    if d["us_dollar_off_count"]:
        breakdown_parts.append(str(d["us_dollar_off_count"]))
    if d["intl_dollar_off_count"]:
        breakdown_parts.append(str(d["intl_dollar_off_count"]))
    if d["intl_fixed_count"]:
        breakdown_parts.append(str(d["intl_fixed_count"]))
    if d["other_count"]:
        breakdown_parts.append(str(d["other_count"]))
    breakdown_items.append(
        f"<li><strong>Total: {breakdown_sum} live {_plural(breakdown_sum, 'offer')}</strong> "
        f"({' + '.join(breakdown_parts)} = {breakdown_sum}).</li>"
    )
    breakdown_items.append(
        '<li>Download the live JSON feed directly: <a href="/data/coupons.json" class="text-purple-700 underline">/data/coupons.json</a>.</li>'
    )
    breakdown_html = "".join(breakdown_items)

    table_rows = []
    for r in d["rows"]:
        st_cell = f'<a href="/{r["slug"]}" class="text-purple-700 underline font-medium">{esc(r["name"])}</a>' if r["slug"] else esc(r["name"])
        live_low = _fmt_price(r["live_lowest"]) if r["live_count"] > 0 else "—"
        hist_med = _fmt_price(r["hist_median"]) if r["hist_median"] is not None else "—"
        hist_low = _fmt_price(r["hist_lowest"]) if r["hist_lowest"] is not None else "—"
        cls = "text-emerald-700" if r["live_count"] > 0 else "text-slate-400"
        table_rows.append(
            f'<tr class="border-t border-slate-100 hover:bg-slate-50">'
            f'<td class="py-2.5 px-3 font-medium text-slate-900">{st_cell}</td>'
            f'<td class="py-2.5 px-3 text-right text-slate-700 tabular-nums">{r["salons"]:,}</td>'
            f'<td class="py-2.5 px-3 text-right text-slate-700 tabular-nums">{r["live_count"]}</td>'
            f'<td class="py-2.5 px-3 text-right font-semibold {cls} tabular-nums">{live_low}</td>'
            f'<td class="py-2.5 px-3 text-right text-slate-600 tabular-nums">{hist_med}</td>'
            f'<td class="py-2.5 px-3 text-right text-slate-600 tabular-nums">{hist_low}</td></tr>'
        )
    table_rows_html = "\n".join(table_rows)

    exp_rows_html = "\n".join(
        f'<tr class="border-t border-slate-100"><td class="py-2 px-3 text-slate-700">{esc(k)}</td>'
        f'<td class="py-2 px-3 text-right font-semibold text-slate-900 tabular-nums">{v}</td></tr>'
        for k, v in d["exp_buckets"].items()
    )
    none_verb = "has" if d["exp_none"] == 1 else "have"
    exp_list_verb = "lists" if d["exp_with_date"] == 1 else "list"
    exp_summary = (
        f"Of the {d['total_live']} live {_plural(d['total_live'], 'offer')}, "
        f"<strong>{d['exp_with_date']}</strong> {exp_list_verb} an explicit expiration date and "
        f"<strong>{d['exp_none']}</strong> {none_verb} no expiration date listed. "
        f"Listed expirations run from <strong>{esc(d['exp_soonest'])}</strong> through "
        f"<strong>{esc(d['exp_latest'])}</strong>, with a median of "
        f"<strong>{d['exp_median_days']} {_plural(d['exp_median_days'] or 0, 'day')} remaining</strong> "
        f"as of {esc(d['updated_label'])}."
        if d["exp_with_date"] > 0
        else f"None of the {d['total_live']} live offers currently list an explicit expiration date."
    )

    # Dynamic Past Six-Month Benchmark section (fixed-price coupons only)
    b = d["hist_bench"]
    bm = d["hist_bench_meta"]
    top_p = b.get("top_prices") or []
    top_str = (
        f"<strong>{esc(top_p[0]['price'])}</strong> ({top_p[0]['count']} coupons), followed by "
        f"<strong>{esc(top_p[1]['price'])}</strong> ({top_p[1]['count']})"
        if len(top_p) >= 2 else "n/a"
    )
    b_count = b.get("count", 0)
    b_u6_pct = b.get("under_6_pct", 0.0)
    b_u6_cnt = b.get("under_6_count", 0)
    b_mmin = _fmt_price(b.get("monthly_median_min"))
    b_mmax = _fmt_price(b.get("monthly_median_max"))
    b_tx = _fmt_price(bm.get("tx_median"))
    b_ca = _fmt_price(bm.get("ca_median"))
    b_life = b.get("median_life_days")
    excl_detail = ", ".join(f"{k}: {v}" for k, v in d["hist_excluded_by_amt"].items())

    benchmark_html = (
        f'<section class="mb-10 bg-slate-50 border border-slate-200 rounded-xl p-6">'
        f'<h2 class="text-xl font-bold text-slate-900 mb-2">Past Six-Month Benchmark (Dec 2025 &ndash; Jul 2026)</h2>'
        f'<p class="text-sm text-slate-600 mb-3">Fixed-price haircut coupons only ({b_count} unique coupons from '
        f'{esc(d["hist_period"])}; excludes {d["hist_excluded_total"]} whole-dollar <code>.00</code> dollar-off '
        f'offers such as {esc(excl_detail)}). These describe our past tracking window, not today\'s live board:</p>'
        f'<ul class="list-disc list-inside text-sm text-slate-700 space-y-1">'
        f'<li>The most common fixed-price coupon was {top_str}.</li>'
        f'<li>Sub-$6 fixed-price haircut deals ($3.99&ndash;$5.99) represented <strong>{b_u6_pct:.1f}%</strong> '
        f'({b_u6_cnt} of {b_count}) of past fixed-price coupons.</li>'
        f'<li>Monthly median fixed-price board prices stayed between <strong>{b_mmin} and {b_mmax}</strong> across Jan&ndash;Jul 2026.</li>'
        f'<li>Among high-volume states, Texas had a fixed-price median of <strong>{b_tx}</strong> and California <strong>{b_ca}</strong> '
        f'(overall fixed-price median: <strong>{_fmt_price(b.get("median"))}</strong>).</li>'
        f'<li>Median coupon lifespan (expiration minus first seen) was <strong>{b_life:.0f} days</strong>.</li>'
        f'</ul></section>'
    ) if b_count else ""

    article_schema = {
        "@context": "https://schema.org", "@type": "Article",
        "headline": "Great Clips Coupon Prices & State Data Study (Live Board + Historical Benchmarks)",
        "description": meta_desc, "image": "https://greatclipsdeal.com/logo.png",
        "datePublished": "2026-07-06", "dateModified": d["scraped_iso"],
        "author": {"@type": "Person", "name": "Kumar Chaudhari", "url": "https://greatclipsdeal.com/author/kumar-chaudhari"},
        "publisher": {"@type": "Organization", "name": "GreatClipsDeal", "logo": {"@type": "ImageObject", "url": "https://greatclipsdeal.com/logo.png"}},
    }
    dataset_schema = {
        "@context": "https://schema.org", "@type": "Dataset",
        "name": "Great Clips Live Coupon Prices & US Salon Coverage Dataset",
        "description": f"Key findings ({d['updated_label']}): {key_findings}",
        "url": "https://greatclipsdeal.com/blog/great-clips-coupon-prices-data-study",
        "isAccessibleForFree": True, "temporalCoverage": f"2025-12-30/{d['scraped_iso']}", "dateModified": d["scraped_iso"],
        "creator": {"@type": "Organization", "name": "GreatClipsDeal", "url": "https://greatclipsdeal.com/"},
        "variableMeasured": ["Live coupon offer count", "Lowest live US fixed haircut price by state", "Nationwide dollar-off discount offers", "US Great Clips salon count by state", "Days remaining until listed coupon expiration"],
        "distribution": [{"@type": "DataDownload", "encodingFormat": "application/json", "contentUrl": "https://greatclipsdeal.com/data/coupons.json"}],
    }
    faq_schema = {
        "@context": "https://schema.org", "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "What is the lowest live Great Clips haircut coupon price right now?", "acceptedAnswer": {"@type": "Answer", "text": (f"As of {d['updated_label']}, the lowest live US fixed-price haircut coupon on our board is {_fmt_price(d['lowest_us'])}. " + (f"A separate {d['nat_label']} nationwide offer is also live, which is a dollar-off discount rather than a haircut price." if d["nat_label"] and d["nat_is_off"] else "")).strip()}},
            {"@type": "Question", "name": "How many Great Clips salons are in the US?", "acceptedAnswer": {"@type": "Answer", "text": f"Our official salon locator dataset currently counts {d['total_salons']:,} Great Clips salons in all 50 states and DC."}},
            {"@type": "Question", "name": "How often is this dataset updated?", "acceptedAnswer": {"@type": "Answer", "text": "Our automated pipeline checks official Great Clips promotions several times a day, refreshes docs/data/coupons.json, and regenerates this study from the latest scrape."}},
            {"@type": "Question", "name": "Are $5.99 Great Clips coupons still common?", "acceptedAnswer": {"@type": "Answer", "text": f"In our cleaned past six-month tracking dataset ({d['hist_period']}; {b_count} fixed-price coupons after excluding {d['hist_excluded_total']} dollar-off discounts), fixed-price offers under $6 made up {b_u6_pct:.1f}% ({b_u6_cnt} of {b_count}) of tracked haircut deals. Availability changes daily; check the live board above for today\'s active offers."}},
        ],
    }
    breadcrumb_schema = {
        "@context": "https://schema.org", "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home", "item": "https://greatclipsdeal.com/"},
            {"@type": "ListItem", "position": 2, "name": "Blog", "item": "https://greatclipsdeal.com/blog/"},
            {"@type": "ListItem", "position": 3, "name": "Coupon Prices Data Study", "item": "https://greatclipsdeal.com/blog/great-clips-coupon-prices-data-study"},
        ],
    }

    return (
        '<!DOCTYPE html><html lang="en"><head>'
        '<script async src="https://www.googletagmanager.com/gtag/js?id=G-90ZQ7M4EFR"></script>'
        "<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}gtag('js',new Date());gtag('config','G-90ZQ7M4EFR');</script>"
        '<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-3200720519944493" crossorigin="anonymous"></script>'
        '<meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">'
        '<meta name="google-adsense-account" content="ca-pub-3200720519944493">'
        + f'<title>Great Clips Coupon Prices Data Study ({esc(d["updated_label"])}) | Live &amp; Historical Data</title>'
        + f'<meta name="description" content="{esc(meta_desc)}">'
        + '<link rel="canonical" href="https://greatclipsdeal.com/blog/great-clips-coupon-prices-data-study">'
        + f'<meta property="og:type" content="article"><meta property="og:url" content="https://greatclipsdeal.com/blog/great-clips-coupon-prices-data-study"><meta property="og:title" content="Great Clips Coupon Prices Data Study ({esc(d["updated_label"])})"><meta property="og:description" content="{esc(meta_desc)}"><meta property="og:image" content="https://greatclipsdeal.com/logo.png">'
        + '<link rel="stylesheet" href="/assets/tailwind.css"><link rel="icon" type="image/png" sizes="32x32" href="/favicon-32x32.png"><link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png"><link rel="preload" href="/assets/fonts/plus-jakarta-sans-latin.woff2" as="font" type="font/woff2" crossorigin>'
        + "<style>body{font-family:'Plus Jakarta Sans',system-ui,sans-serif}.gradient-bg{background:linear-gradient(135deg,#667eea 0%,#764ba2 100%)}</style>"
        + f'<script type="application/ld+json">{json.dumps(article_schema)}</script>'
        + f'<script type="application/ld+json">{json.dumps(dataset_schema)}</script>'
        + f'<script type="application/ld+json">{json.dumps(faq_schema)}</script>'
        + f'<script type="application/ld+json">{json.dumps(breadcrumb_schema)}</script>'
        + '</head><body class="bg-slate-50 min-h-screen text-slate-800">'
        + f'<header class="gradient-bg text-white py-12"><div class="max-w-4xl mx-auto px-4"><nav class="mb-6 text-sm"><a href="/" class="text-white/90 hover:text-white underline">&larr; Back to Coupons</a><span class="mx-2 text-white/60">/</span><a href="/blog/" class="text-white/90 hover:text-white underline">Blog</a></nav><span class="bg-emerald-600 text-white text-xs font-bold px-3 py-1 rounded-full uppercase tracking-wide">Live Data Study</span><h1 class="text-3xl md:text-5xl font-extrabold mt-4 mb-4">Great Clips Coupon Prices: Live Board &amp; State Data Study</h1><p class="text-lg md:text-xl text-white/90">Auto-refreshed from verified live coupons, official salon counts, and historical tracking from Dec 2025 to Jul 2026</p><p class="text-white/80 text-sm mt-3">Data updated <strong>{esc(d["updated_label"])}</strong> &middot; Originally published July 6, 2026 &middot; By <a href="/author/kumar-chaudhari" class="underline hover:text-white">Kumar Chaudhari</a></p></div></header>'
        + '<main class="max-w-4xl mx-auto px-4 py-10"><article class="bg-white rounded-2xl shadow-md p-6 md:p-10">'
        + f'<section class="mb-8 border-l-4 border-purple-600 bg-purple-50/40 rounded-r-xl pl-5 pr-4 py-4" aria-label="Key findings"><p class="text-slate-900 text-base md:text-lg leading-relaxed"><strong>Key findings ({esc(d["updated_label"])}):</strong> {esc(key_findings)}</p></section>'
        + f'<section class="grid grid-cols-2 md:grid-cols-4 gap-4 mb-8" aria-label="Live snapshot statistics"><div class="rounded-xl bg-slate-50 border border-slate-200 p-4 text-center"><div class="text-2xl md:text-3xl font-extrabold text-purple-700 tabular-nums">{d["total_live"]}</div><div class="text-xs md:text-sm text-slate-600 mt-1">Live Offers Tracked</div></div><div class="rounded-xl bg-slate-50 border border-slate-200 p-4 text-center"><div class="text-2xl md:text-3xl font-extrabold text-emerald-700 tabular-nums">{_fmt_price(d["lowest_us"])}</div><div class="text-xs md:text-sm text-slate-600 mt-1">Lowest Live US Haircut</div></div><div class="rounded-xl bg-slate-50 border border-slate-200 p-4 text-center"><div class="text-2xl md:text-3xl font-extrabold text-slate-900 tabular-nums">{d["total_salons"]:,}</div><div class="text-xs md:text-sm text-slate-600 mt-1">US Salons (in all 50 states and DC)</div></div><div class="rounded-xl bg-slate-50 border border-slate-200 p-4 text-center"><div class="text-2xl md:text-3xl font-extrabold text-slate-900 tabular-nums">{d["live_state_count"]}</div><div class="text-xs md:text-sm text-slate-600 mt-1">States w/ Live Local Price</div></div></section>'
        + nat_card_html
        + f'<section class="mb-10"><h2 class="text-2xl font-bold text-slate-900 mb-3">Live Offer Breakdown ({esc(d["updated_label"])})</h2><ul class="list-disc list-inside text-slate-700 space-y-1.5">{breakdown_html}</ul></section>'
        + f'<section class="mb-10"><h2 class="text-2xl font-bold text-slate-900 mb-2">Lowest Live Price &amp; Salon Count by State</h2><p class="text-sm text-slate-600 mb-4">Live columns reflect unexpired US fixed-price haircut coupons as of {esc(d["updated_label"])} (dollar-off and Canadian offers excluded). &ldquo;&mdash;&rdquo; means no state-specific fixed-price coupon is live right now. Historical columns reflect fixed-price haircut coupons only from our past tracking period (<strong>{esc(d["hist_period"])}</strong>; dollar-off offers excluded).</p><div class="overflow-x-auto border border-slate-200 rounded-xl"><table class="w-full text-sm"><thead class="bg-slate-100 text-slate-700"><tr><th class="py-2.5 px-3 text-left font-semibold">State / DC</th><th class="py-2.5 px-3 text-right font-semibold">Salons</th><th class="py-2.5 px-3 text-right font-semibold">Live Offers</th><th class="py-2.5 px-3 text-right font-semibold">Lowest Live</th><th class="py-2.5 px-3 text-right font-semibold">Hist. Median*</th><th class="py-2.5 px-3 text-right font-semibold">Hist. Lowest*</th></tr></thead><tbody>{table_rows_html}</tbody></table></div><p class="text-xs text-slate-500 mt-2">*Historical period: {esc(d["hist_period"])}, fixed-price haircut coupons only (excludes {d["hist_excluded_total"]} legacy dollar-off discounts). Source: data/state_history_stats.json.</p></section>'
        + f'<section class="mb-10"><h2 class="text-2xl font-bold text-slate-900 mb-3">Live Coupon Expiration Patterns</h2><p class="text-slate-700 mb-4">{exp_summary}</p><div class="max-w-sm overflow-x-auto border border-slate-200 rounded-xl"><table class="w-full text-sm"><thead class="bg-slate-100 text-slate-700"><tr><th class="py-2 px-3 text-left font-semibold">Days Remaining</th><th class="py-2 px-3 text-right font-semibold">Live Offers</th></tr></thead><tbody>{exp_rows_html}</tbody></table></div><p class="text-xs text-slate-500 mt-2">For multi-month lifespan data across 940 past coupons, see <a href="/blog/how-long-do-great-clips-coupons-last" class="text-purple-700 underline">How Long Do Great Clips Coupons Last?</a></p></section>'
        + benchmark_html
        + f'<section class="mb-10 bg-slate-50 border border-slate-200 rounded-xl p-6 text-sm text-slate-700 space-y-2"><h2 class="text-xl font-bold text-slate-900 mb-2">Methodology</h2><p><strong>Collection &amp; cadence:</strong> Our automated pipeline scans official Great Clips Facebook advertisements several times a day and verifies each redemption link on <code>offers.greatclips.com</code>. Every live number on this page regenerates automatically from <code>docs/data/coupons.json</code> (latest scrape: {esc(d["scraped_iso"])}).</p><p><strong>Price classification:</strong> Dollar-off discounts (such as a nationwide $5 off offer or Canadian $3 off offer) are excluded from haircut-price minimums, medians, and ranges. Non-US offers are counted in total offers and labeled separately from US price statistics.</p><p><strong>Historical dollar-off exclusion:</strong> Because the pre-July 2026 scraper did not store an &ldquo;off&rdquo; label (it stored discounts like &ldquo;$5 off&rdquo; as &ldquo;$5.00&rdquo;), <code>scripts/rebuild_state_history_stats.py</code> excludes all {d["hist_excluded_total"]} whole-dollar <code>.00</code> entries ({esc(excl_detail)}) when computing historical state medians, lows, and benchmark figures.</p><p><strong>Salon counts:</strong> State salon totals ({d["total_salons"]:,} in all 50 states and DC) come from our locator snapshot in <code>data/salons.json</code>.</p><p><strong>Verification:</strong> Read more about <a href="/how-we-verify-coupons" class="text-purple-700 underline">how we verify coupons</a>.</p></section>'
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
    print(
        f"Wrote {OUT_PATH.relative_to(REPO_ROOT)}: updated={d['scraped_iso']}, "
        f"total={d['total_live']} ({d['us_fixed_count']}+{d['us_dollar_off_count']}+{d['intl_dollar_off_count']}), "
        f"lowest_us={_fmt_price(d['lowest_us'])}, median_us={_fmt_price(d['median_us'])}, "
        f"leader={d['leader_state']}({d['leader_count']}), exp={d['exp_with_date']}({d['exp_within_7']}<=7d, none={d['exp_none']})"
    )
