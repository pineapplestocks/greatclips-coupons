"""
Generate the coupon website from scraped data.
Embeds coupon data directly into the HTML file.
"""

import json
import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from html import escape as html_escape
from coupon_validity import is_expired
import offer_details

# Paths
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(SCRIPT_DIR, "data", "coupons.json")
TEMPLATE_FILE = os.path.join(SCRIPT_DIR, "template.html")
OUTPUT_DIR = os.path.join(SCRIPT_DIR, "docs")  # GitHub Pages uses /docs
OUTPUT_FILE = os.path.join(OUTPUT_DIR, "index.html")
BLOCKED_COUPON_CODES = {"6bWu89Y", "yMEcKko"}
BLOCKED_COUPON_URLS = {f"https://offers.greatclips.com/{code}" for code in BLOCKED_COUPON_CODES}


def _ensure_utf8_stdout():
    """Keep emoji logs working on Windows terminals that default to cp1252."""
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8")
            except Exception:
                pass


_ensure_utf8_stdout()


def escape_html(value):
    return html_escape("" if value is None else str(value), quote=True)


def js_string(value):
    return json.dumps("" if value is None else str(value))


def js_call(function_name, *args):
    call = f"{function_name}({', '.join(js_string(arg) for arg in args)})"
    return html_escape(call, quote=True)


def copy_link_handler(url):
    call = (
        f"navigator.clipboard.writeText({js_string(url)}); "
        "this.textContent='✓'; "
        "setTimeout(() => this.textContent='📋', 2000)"
    )
    return html_escape(call, quote=True)


def is_blocked_coupon(coupon):
    return (
        (coupon.get("coupon_code") or "") in BLOCKED_COUPON_CODES
        or (coupon.get("url") or "") in BLOCKED_COUPON_URLS
    )


STATE_NAMES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho",
    "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi",
    "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
    "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming", "DC": "Washington DC",
    "AB": "Alberta", "BC": "British Columbia", "MB": "Manitoba", "NB": "New Brunswick",
    "NL": "Newfoundland", "NS": "Nova Scotia", "ON": "Ontario", "PE": "Prince Edward Island",
    "QC": "Quebec", "SK": "Saskatchewan",
}

CANADIAN_PROVINCES = {"AB", "BC", "MB", "NB", "NL", "NS", "ON", "PE", "QC", "SK"}

# Scraper sometimes truncates long area names pulled from ad copy.
AREA_NAME_FIXES = {
    "n-Leduc-Ft Sask-Sherwood Park-St Albert-Beaumont-Spruce Grove":
        "Edmonton-Leduc-Ft Sask-Sherwood Park-St Albert-Beaumont-Spruce Grove",
}


# Values that mean "we do not know where this coupon is valid".
UNKNOWN_STATES = {"UNKNOWN", "OTHER", "N/A", "NA", "NONE", "NULL", "TBD"}
UNKNOWN_LOCATION_LABEL = "Location not listed"


def is_unknown_state(value):
    return (value or "").strip().upper() in UNKNOWN_STATES or not (value or "").strip()


def is_dollar_off(coupon):
    return offer_details.is_dollar_off(coupon)


def deal_label(coupon):
    """'$5 off' for a dollar-off offer, otherwise the price ('$7.99')."""
    return offer_details.deal_label(coupon)


def is_haircut_price(coupon):
    """Dollar-off amounts and offers outside the US are not US haircut prices."""
    if is_dollar_off(coupon):
        return False
    state = (coupon.get("state") or "").strip().upper()
    return state not in CANADIAN_PROVINCES and (coupon.get("country") or "US") != "CA"


def state_display_name(code):
    return STATE_NAMES.get((code or "").upper(), code or "")


def normalize_coupons(coupons):
    """Clean data issues before rendering: junk rows, UNKNOWN state, truncated area names."""
    cleaned = []
    for coupon in coupons:
        if is_expired(coupon):
            continue
        has_price = bool(coupon.get("price"))
        has_location = bool(coupon.get("location_name") or coupon.get("area_name") or coupon.get("city"))
        if not has_price and not has_location:
            continue

        # An offer whose location we could not read keeps no state at all. It used
        # to be filed under a fake state "Other", which then showed up as a state
        # chip, a section heading and "lowest price ... in Other" in the analysis.
        if (coupon.get("state") or "").strip().upper() in UNKNOWN_STATES:
            coupon = {**coupon, "state": ""}

        for field in ("area_name", "location_name"):
            value = coupon.get(field) or ""
            for broken, fixed in AREA_NAME_FIXES.items():
                if broken in value:
                    value = value.replace(broken, fixed)
            value = re.sub(r"(?i)^only\s+at\s+", "", value)
            if value != (coupon.get(field) or ""):
                coupon = {**coupon, field: value}
        cleaned.append(coupon)
    return cleaned


def format_date(date_str):
    """Format an ISO timestamp like the browser-side helper."""
    if not date_str or date_str == "Unknown":
        return "Unknown"

    try:
        parsed = datetime.fromisoformat(date_str.replace("Z", "+00:00"))
    except ValueError:
        return date_str

    months = [
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    ]
    day = parsed.day
    suffix = "th"
    if day in (1, 21, 31):
        suffix = "st"
    elif day in (2, 22):
        suffix = "nd"
    elif day in (3, 23):
        suffix = "rd"
    return f"{months[parsed.month - 1]} {day}{suffix}, {parsed.year}"


def parse_scraped_datetime(date_str):
    if not date_str or date_str == "Unknown":
        return datetime.now()

    try:
        return datetime.fromisoformat(date_str.replace("Z", "+00:00"))
    except ValueError:
        return datetime.now()


def get_board_updated_dt(data, coupons):
    """Latest data-update datetime across scraped_at, generated_at, and last_verified."""
    base_dt = parse_scraped_datetime(data.get("scraped_at", ""))
    best_date = base_dt.strftime("%Y-%m-%d")
    candidates = [str(data.get("generated_at") or "")[:10]]
    candidates += [str(c.get("last_verified") or "")[:10] for c in coupons if c.get("last_verified")]
    for cand in candidates:
        if re.match(r"^\d{4}-\d{2}-\d{2}$", cand) and cand > best_date:
            best_date = cand
    if best_date != base_dt.strftime("%Y-%m-%d"):
        return datetime.strptime(best_date, "%Y-%m-%d")
    return base_dt


def get_expiration(coupon):
    expiration = coupon.get("expiration")
    if expiration and expiration != "N/A":
        return expiration

    return "No expiry listed"


def format_city_state(coupon):
    city = re.sub(r",+$", "", coupon.get("city", "") or "").strip()
    state = (coupon.get("state") or "").strip()
    if is_unknown_state(state) and state.upper() not in {"AREA", "US"}:
        state = ""
    if city and state:
        return f"{city}, {state}"
    if city:
        return city
    if state:
        return state
    return ""


# Great Clips ships its nationwide offer looking like a regional one:
#   {"state": "AREA", "market": "US", "area_name": "participating US"}
# so the state/area_name guards below rejected it and the coupon valid at every US
# salon was displayed as just another local market deal.
NATIONWIDE_RE = re.compile(
    r"\b(?:participating\s+us\b|us\s+area\b|all\s+us\b|all\s+of\s+the\s+us\b"
    r"|nationwide|entire\s+us\b|across\s+the\s+us\b)",
    re.I,
)


def is_nationwide(coupon):
    """True for a coupon valid at participating salons anywhere in the US."""
    if (coupon.get("from_market") or coupon.get("address")):
        return False  # a specific salon listing is never the nationwide offer
    for field in ("market", "state"):
        if (coupon.get(field) or "").strip().upper() == "US":
            return True
    blob = " ".join(
        str(coupon.get(key) or "")
        for key in ("area_name", "location_name", "participating_location_note")
    )
    return bool(NATIONWIDE_RE.search(blob))


def is_universal(coupon):
    loc = (coupon.get("location_name") or "").strip()
    state = (coupon.get("state") or "").upper()
    address = (coupon.get("address") or "").strip()
    city = (coupon.get("city") or "").strip()

    if is_nationwide(coupon):
        return True

    if state in {"AREA", "UNKNOWN"} or coupon.get("area_name"):
        return False

    if state == "US":
        return True
    if "ALL US" in loc.upper() or "ALL LOCATIONS" in loc.upper():
        return True
    if (not loc or loc.upper() == "GREAT CLIPS") and not address and not city and state == "US":
        return True
    return False


def is_area_based(coupon):
    # Rows expanded from a market coupon are salon listings, never area cards.
    # Checked first because the " area" test below matches real street names -
    # "1827 W Bay Area Blvd" in Webster, TX filed a genuine salon as an area offer.
    if coupon.get("from_market"):
        return False
    # "participating US Area" is nationwide, not a region, despite the wording.
    if is_nationwide(coupon):
        return False
    state = (coupon.get("state") or "").upper()
    loc = (coupon.get("location_name") or "").lower()
    return bool(state == "AREA" or coupon.get("area_name") or " area" in loc)


def get_price(coupon):
    try:
        return float((coupon.get("price") or "$999").replace("$", ""))
    except Exception:
        return 999.0


def get_price_badge(price):
    if price <= 5:
        return "bg-emerald-500 text-white"
    if price <= 8:
        return "bg-teal-500 text-white"
    if price <= 10:
        return "bg-amber-700 text-white"
    return "bg-orange-700 text-white"


def safe_id_component(value):
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "-", (value or "").strip())
    return cleaned or "other"


def render_coupon_image(coupon, priority=False):
    image_url = coupon.get("image_url") or ""
    if not image_url:
        return ""

    attrs = (
        'fetchpriority="high" decoding="async"'
        if priority
        else 'loading="lazy" decoding="async"'
    )
    return f"""
                                            <div class="w-full h-40 overflow-hidden">
                                                <img src="{escape_html(image_url)}" alt="Great Clips Coupon {escape_html(deal_label(coupon))}" width="400" height="200" {attrs} class="w-full h-full object-cover">
                                            </div>
    """


def render_universal_card(coupon):
    price = coupon.get("price") or "N/A"
    return f"""
                                        <div class="bg-white/15 backdrop-blur-sm rounded-xl overflow-hidden hover:bg-white/25 transition-all duration-300 border border-white/20">
                                            {render_coupon_image(coupon, priority=True)}
                                            <div class="p-5">
                                                <div class="flex items-start justify-between mb-4">
                                                    <div class="bg-white rounded-lg px-4 py-2 shadow-lg">
                                                        <span class="text-3xl font-extrabold gradient-text">{escape_html(deal_label(coupon))}</span>
                                                    </div>
                                                    <span class="text-white/60 text-sm bg-white/10 px-2 py-1 rounded">
                                                        Exp: {escape_html(get_expiration(coupon))}
                                                    </span>
                                                </div>
                                                <h3 class="text-white font-semibold text-lg mb-1">Any Great Clips</h3>
                                                <p class="text-white/60 text-sm mb-4">Valid at participating US salons</p>
                                                <div class="space-y-2">
                                                    <button onclick='{js_call("getCoupon", coupon.get("url") or "", deal_label(coupon) or "", "US-wide", "", "")}'
                                                        class="block w-full bg-white text-purple-600 font-semibold py-3 px-4 rounded-lg text-center hover:bg-purple-50 transition-colors cursor-pointer">
                                                        Get your coupon now →
                                                    </button>
                                                    <button onclick='{js_call("shareCoupon", coupon.get("url") or "", deal_label(coupon) or "")}'
                                                        class="w-full bg-white/20 hover:bg-white/30 text-white font-medium py-2.5 px-4 rounded-lg text-center transition-colors flex items-center justify-center gap-2">
                                                        <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                                            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M8.684 13.342C8.886 12.938 9 12.482 9 12c0-.482-.114-.938-.316-1.342m0 2.684a3 3 0 110-2.684m0 2.684l6.632 3.316m-6.632-6l6.632-3.316m0 0a3 3 0 105.367-2.684 3 3 0 00-5.367 2.684zm0 9.316a3 3 0 105.368 2.684 3 3 0 00-5.368-2.684z"/>
                                                        </svg>
                                                        Share this coupon
                                                    </button>
                                                </div>
                                            </div>
                                        </div>
    """


def render_area_card(coupon):
    price = coupon.get("price") or "N/A"
    raw_area_name = coupon.get("area_name") or coupon.get("location_name") or "Regional"
    area_name = re.sub(r"(?i)^(only\s+at\s+)?participating\s+", "", raw_area_name)
    return f"""
                                        <div class="bg-white/15 backdrop-blur-sm rounded-xl overflow-hidden hover:bg-white/25 transition-all duration-300 border border-white/20">
                                            {render_coupon_image(coupon, priority=False)}
                                            <div class="p-5">
                                                <div class="flex items-start justify-between mb-4">
                                                    <div class="bg-white rounded-lg px-4 py-2 shadow-lg">
                                                        <span class="text-3xl font-extrabold text-orange-700">{escape_html(deal_label(coupon))}</span>
                                                    </div>
                                                    <span class="text-white/60 text-sm bg-white/10 px-2 py-1 rounded">
                                                        Exp: {escape_html(get_expiration(coupon))}
                                                    </span>
                                                </div>
                                                <h3 class="text-white font-semibold text-lg mb-1 flex items-center gap-1.5">
                                                    <svg class="w-4 h-4 flex-shrink-0 text-yellow-200" fill="currentColor" viewBox="0 0 20 20"><path fill-rule="evenodd" d="M5.05 4.05a7 7 0 119.9 9.9L10 18.9l-4.95-4.95a7 7 0 010-9.9zM10 11a2 2 0 100-4 2 2 0 000 4z" clip-rule="evenodd"/></svg>
                                                    {escape_html(area_name)}
                                                </h3>
                                                <p class="text-white/60 text-sm mb-4">Valid at participating salons in this area</p>
                                                <div class="space-y-2">
                                                    <button onclick='{js_call("getCoupon", coupon.get("url") or "", deal_label(coupon) or "", area_name, "", coupon.get("state") or "")}'
                                                        class="block w-full bg-white text-orange-700 font-semibold py-3 px-4 rounded-lg text-center hover:bg-orange-50 transition-colors cursor-pointer">
                                                        Get your coupon now →
                                                    </button>
                                                    <button onclick='{js_call("shareCoupon", coupon.get("url") or "", deal_label(coupon) or "")}'
                                                        class="w-full bg-white/20 hover:bg-white/30 text-white font-medium py-2.5 px-4 rounded-lg text-center transition-colors flex items-center justify-center gap-2">
                                                        <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                                            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M8.684 13.342C8.886 12.938 9 12.482 9 12c0-.482-.114-.938-.316-1.342m0 2.684a3 3 0 110-2.684m0 2.684l6.632 3.316m-6.632-6l6.632-3.316m0 0a3 3 0 105.367-2.684 3 3 0 00-5.367 2.684zm0 9.316a3 3 0 105.368 2.684 3 3 0 00-5.368-2.684z"/>
                                                        </svg>
                                                        Share this coupon
                                                    </button>
                                                </div>
                                            </div>
                                        </div>
    """


def render_regular_row(coupon):
    """One salon as a table row.

    Expanding market coupons to one entry per salon turned this list into ~960
    near-identical items, and a card each was both a very long scroll and about
    15 DOM nodes to carry four fields - with the street printed twice, once as the
    heading and again as the address. A row states each field once.
    """
    price = get_price(coupon)
    coupon_url = coupon.get("url") or ""
    return f"""
                                            <tr class="border-b border-slate-100 hover:bg-purple-50/40">
                                                <td class="py-2.5 pl-4 pr-3 whitespace-nowrap">
                                                    <span class="inline-flex items-center px-2.5 py-1 rounded-md text-sm font-bold {get_price_badge(price)}">{escape_html(deal_label(coupon) or "N/A")}</span>
                                                </td>
                                                <td class="py-2.5 pr-3 text-slate-900">{escape_html(coupon.get("address") or coupon.get("location_name") or "Great Clips")}</td>
                                                <td class="py-2.5 pr-3 text-slate-600 whitespace-nowrap">{escape_html(format_city_state(coupon))}</td>
                                                <td class="py-2.5 pr-3 text-slate-400 text-sm whitespace-nowrap hidden sm:table-cell">{escape_html(get_expiration(coupon))}</td>
                                                <td class="py-2.5 pr-4 text-right whitespace-nowrap">
                                                    <button onclick='{js_call("getCoupon", coupon_url, deal_label(coupon) or "", coupon.get("location_name") or "", coupon.get("city") or "", coupon.get("state") or "")}'
                                                        class="bg-gradient-to-r from-violet-600 to-purple-600 hover:from-violet-700 hover:to-purple-700 text-white text-sm font-semibold py-2 px-4 rounded-lg transition-all cursor-pointer">
                                                        Get Coupon
                                                    </button>
                                                </td>
                                            </tr>
    """


def render_state_section(state, coupons):
    state_id = safe_id_component(state)
    rows_html = "".join(render_regular_row(coupon) for coupon in coupons)
    count_label = "coupon" if len(coupons) == 1 else "coupons"
    return f"""
                                <div class="mb-10" id="state-{state_id}">
                                    <div class="flex items-center gap-3 mb-4">
                                        <h2 class="text-2xl font-bold text-slate-900">{escape_html(state)}</h2>
                                        <span class="bg-purple-100 text-purple-700 text-sm font-medium px-3 py-1 rounded-full">{len(coupons)} {count_label}</span>
                                    </div>
                                    <div class="bg-white rounded-2xl shadow-md shadow-slate-200/50 border border-slate-100 overflow-x-auto">
                                        <table class="w-full text-left min-w-[36rem]">
                                            <thead>
                                                <tr class="text-xs uppercase tracking-wide text-slate-600 border-b border-slate-100">
                                                    <th scope="col" class="py-2.5 pl-4 pr-3 font-semibold">Price</th>
                                                    <th scope="col" class="py-2.5 pr-3 font-semibold">Salon address</th>
                                                    <th scope="col" class="py-2.5 pr-3 font-semibold">City</th>
                                                    <th scope="col" class="py-2.5 pr-3 font-semibold hidden sm:table-cell">Expires</th>
                                                    <th scope="col" class="py-2.5 pr-4 font-semibold text-right">Coupon</th>
                                                </tr>
                                            </thead>
                                            <tbody>
{rows_html}                                            </tbody>
                                        </table>
                                    </div>
                                </div>
    """


def render_universal_section(coupons):
    if not coupons:
        return ""

    max_cols = min(len(coupons), 4)
    cards_html = "".join(render_universal_card(coupon) for coupon in coupons)
    return f"""
                <section class="max-w-7xl mx-auto px-4 -mt-8 relative z-10 mb-8">
                    <div class="bg-gradient-to-r from-violet-600 via-purple-600 to-indigo-600 rounded-2xl p-1 universal-glow">
                        <div class="bg-gradient-to-r from-violet-600 via-purple-600 to-indigo-600 rounded-xl p-6 md:p-8 relative overflow-hidden">
                            <div class="absolute top-0 right-0 w-64 h-64 bg-white/10 rounded-full -translate-y-1/2 translate-x-1/2 blur-3xl"></div>
                            <div class="absolute bottom-0 left-0 w-48 h-48 bg-white/10 rounded-full translate-y-1/2 -translate-x-1/2 blur-3xl"></div>

                            <div class="relative">
                                <div class="flex flex-col md:flex-row md:items-center md:justify-between gap-4 mb-6">
                                    <div>
                                        <div class="inline-flex items-center gap-2 bg-white/20 rounded-full px-3 py-1 mb-2">
                                            <svg class="w-4 h-4 text-yellow-300" fill="currentColor" viewBox="0 0 20 20">
                                                <path d="M9.049 2.927c.3-.921 1.603-.921 1.902 0l1.07 3.292a1 1 0 00.95.69h3.462c.969 0 1.371 1.24.588 1.81l-2.8 2.034a1 1 0 00-.364 1.118l1.07 3.292c.3.921-.755 1.688-1.54 1.118l-2.8-2.034a1 1 0 00-1.175 0l-2.8 2.034c-.784.57-1.838-.197-1.539-1.118l1.07-3.292a1 1 0 00-.364-1.118L2.98 8.72c-.783-.57-.38-1.81.588-1.81h3.461a1 1 0 00.951-.69l1.07-3.292z"/>
                                            </svg>
                                            <span class="text-white text-sm font-semibold">BEST VALUE</span>
                                        </div>
                                        <h2 class="text-2xl md:text-3xl font-bold text-white">Overall Best Coupon For Now</h2>
                                        <p class="text-white/70 mt-1">If you cannot find your individual location — check the offer page for terms</p>
                                    </div>
                                </div>

                                <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-{max_cols} gap-4">
{cards_html}                                </div>
                            </div>
                        </div>
                    </div>
                </section>
    """


def render_area_section(coupons):
    if not coupons:
        return ""

    max_cols = min(len(coupons), 4)
    cards_html = "".join(render_area_card(coupon) for coupon in coupons)
    return f"""
                <section class="max-w-7xl mx-auto px-4 mb-8 relative z-10">
                    <div class="bg-gradient-to-r from-amber-500 via-orange-500 to-red-500 rounded-2xl p-1">
                        <div class="bg-gradient-to-r from-amber-500 via-orange-500 to-red-500 rounded-xl p-6 md:p-8 relative overflow-hidden">
                            <div class="absolute top-0 right-0 w-64 h-64 bg-white/10 rounded-full -translate-y-1/2 translate-x-1/2 blur-3xl"></div>
                            <div class="absolute bottom-0 left-0 w-48 h-48 bg-white/10 rounded-full translate-y-1/2 -translate-x-1/2 blur-3xl"></div>

                            <div class="relative">
                                <div class="flex flex-col md:flex-row md:items-center md:justify-between gap-4 mb-6">
                                    <div>
                                        <div class="inline-flex items-center gap-2 bg-white/20 rounded-full px-3 py-1 mb-2">
                                            <svg class="w-4 h-4 text-yellow-200" fill="currentColor" viewBox="0 0 20 20">
                                                <path fill-rule="evenodd" d="M5.05 4.05a7 7 0 119.9 9.9L10 18.9l-4.95-4.95a7 7 0 010-9.9zM10 11a2 2 0 100-4 2 2 0 000 4z" clip-rule="evenodd"/>
                                            </svg>
                                            <span class="text-white text-sm font-semibold">REGIONAL DEALS</span>
                                        </div>
                                        <h2 class="text-2xl md:text-3xl font-bold text-white">Area-Based Coupons</h2>
                                        <p class="text-white/70 mt-1">Valid at participating Great Clips in specific regions</p>
                                    </div>
                                </div>

                                <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-{max_cols} gap-4">
{cards_html}                                </div>
                            </div>
                        </div>
                    </div>
                </section>
    """


def render_state_options(states):
    return "".join(f'<option value="{escape_html(state)}">{escape_html(state)}</option>' for state in states)


def render_state_nav(states):
    """The "Jump to state" chips, as filter buttons rather than anchors.

    These used to be `<a href="#state-XX">`, which was broken twice over: the
    server-rendered grid is capped at STATIC_GRID_LIMIT cards, so most states
    have no `id="state-XX"` section to jump to, and renderResults() rebuilds
    the grid on every filter change anyway. Filtering is also what a visitor
    means by clicking a state.

    This nav is the one that ships. The JS render() in template.html builds an
    equivalent block, but it early-returns whenever #resultsGrid already exists
    -- which it always does here -- so that copy never runs on the built page.
    jumpToState()/syncStateNav() live in template.html and drive #stateFilter.
    """
    return "".join(
        f"""
                                    <button type="button" data-state="{escape_html(state)}" aria-pressed="false"
                                            onclick="jumpToState('{escape_html(state)}')"
                                            class="px-3 py-1.5 text-sm bg-slate-100 hover:bg-purple-100 text-slate-700 hover:text-purple-700 rounded-lg transition-colors font-medium cursor-pointer">
                                        {escape_html(state)}
                                    </button>
        """
        for state in states
    )


# Cap on how many location cards are rendered into the HTML itself. All of them
# still ship in COUPON_DATA, so once JS runs the filters show everything; this only
# bounds the server-rendered fallback, which would otherwise be ~1.4 MB of markup
# after area coupons are expanded to one card per salon.
STATIC_GRID_LIMIT = 48


def render_results_grid(regular_coupons):
    sorted_regular = sorted(regular_coupons, key=get_price)[:STATIC_GRID_LIMIT]
    by_state = {}
    for coupon in sorted_regular:
        state = coupon.get("state") or ""
        if is_unknown_state(state):
            state = UNKNOWN_LOCATION_LABEL
        by_state.setdefault(state, []).append(coupon)

    sorted_states = sorted(
        by_state.keys(), key=lambda state: (state == UNKNOWN_LOCATION_LABEL, state)
    )
    return "".join(render_state_section(state, by_state[state]) for state in sorted_states)


def parse_expiration_date(coupon):
    expiration = coupon.get("expiration")
    if not expiration or expiration == "N/A":
        return None
    for fmt in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(expiration).strip(), fmt)
        except ValueError:
            continue
    return None


def historical_duration_sentence():
    """Describe the data study's computed median lifespan, if it is available."""
    try:
        path = Path(SCRIPT_DIR) / "data" / "state_history_stats.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        b = data["benchmark"]["fixed_only"]
        days = b.get("median_life_days")
        sample = b.get("life_sample")
        start, end = data["period"].split(" to ")
        fmt = lambda s: datetime.strptime(s, "%Y-%m-%d").strftime("%b %Y")
        if isinstance(days, bool) or not isinstance(days, (int, float)) or days <= 0:
            return ""
        if not isinstance(sample, int) or sample <= 0:
            return ""
        label = f"{days:g}"
        unit = "day" if days == 1 else "days"
        total = b.get("count")
        if isinstance(total, int) and total > sample:
            lead = (f" Of the {total:,} fixed-price coupons we tracked from {fmt(start)} to {fmt(end)}, "
                    f"{sample:,} had a listed expiration date. For those, ")
        else:
            lead = f" For the {sample:,} fixed-price coupons we tracked from {fmt(start)} to {fmt(end)}, "
        return (
            lead +
            f"the median time from first seeing a coupon to its expiration was {label} {unit} "
            f'(<a href="/blog/great-clips-coupon-prices-data-study" class="text-purple-600 hover:underline">'
            "our data study</a>)."
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ""


def compute_deal_stats(coupons, scraped_dt):
    """Compute the numbers that drive the editorial copy. All values come from live data.

    `regular` is the local half of the board - the per-salon rows expanded from
    market coupons. It deliberately excludes the nationwide offer, which is pinned
    separately so that no filter can hide it.

    Every headline number below has to add that offer back in, though. A coupon
    valid at all 4,300 US salons is the cheapest haircut available to almost every
    reader, so leaving it out of the aggregates made the page understate itself
    badly: it advertised "$9.99 lowest price today" and "8 states" while a $5.00
    coupon good in all 50 was live and shown directly underneath.
    """
    regular = [c for c in coupons if not is_universal(c) and not is_area_based(c)]
    # Only fixed US haircut prices count toward "lowest price", median and range.
    # A "$3.00 off" offer is a discount, not a $3.00 haircut, and a Canadian
    # offer is not a US price.
    priced = sorted(
        [(get_price(c), c) for c in regular if get_price(c) < 999 and is_haircut_price(c)],
        key=lambda pair: pair[0],
    )

    national_offers = [c for c in coupons if is_universal(c)]
    national = min(national_offers, key=get_price) if national_offers else None
    national_is_off = is_dollar_off(national) if national else False
    national_price = get_price(national) if national and not national_is_off else None
    if national_price is not None and national_price >= 999:
        national_price = None

    stats = {
        "location_count": len(regular),
        "priced_count": len(priced),
        "cheapest": None,
        "cheapest_price": None,
        "cheapest_count": 0,
        "median_price": None,
        "max_price": None,
        "under_10_count": 0,
        "state_codes": [],
        "top_states": [],
        "has_canada": False,
        "expiring_week_count": 0,
        "area_count": sum(1 for c in coupons if is_area_based(c)),
        "verified_today": 0,
        "national": national,
        "national_price": national_price,
        "national_is_off": national_is_off,
        "national_label": deal_label(national) if national else "",
        "national_count": len(national_offers),
        # Every live offer, nationwide included - what "active coupons" means.
        "active_count": len(regular)
        + sum(1 for c in coupons if is_area_based(c))
        + len(national_offers),
        # The lowest price a reader can actually get today, from either half of
        # the board, and whether it comes from the nationwide offer.
        "best_price": None,
        "best_is_national": False,
    }

    if priced:
        prices = [price for price, _ in priced]
        cheapest_price = prices[0]
        stats["cheapest_price"] = cheapest_price
        stats["cheapest"] = priced[0][1]
        stats["cheapest_count"] = sum(1 for p in prices if p == cheapest_price)
        stats["median_price"] = prices[len(prices) // 2]
        stats["max_price"] = prices[-1]
        stats["under_10_count"] = sum(1 for p in prices if p < 10)

    candidates = [p for p in (stats["cheapest_price"], national_price) if p is not None]
    if candidates:
        stats["best_price"] = min(candidates)
        stats["best_is_national"] = (
            national_price is not None and national_price <= (stats["cheapest_price"] or national_price)
        )
    if national_price is not None and national_price < 10:
        stats["under_10_count"] += 1

    by_state = {}
    for coupon in regular:
        code = (coupon.get("state") or "").strip()
        if code and code != "Other":
            by_state.setdefault(code, 0)
            by_state[code] += 1
    stats["state_codes"] = sorted(by_state)
    # List every state, with a stable order when counts are tied.
    stats["top_states"] = sorted(by_state.items(), key=lambda kv: (-kv[1], kv[0]))
    stats["has_canada"] = any(code.upper() in CANADIAN_PROVINCES for code in by_state)

    # Expiration is a calendar date, valid through that whole day. Count each
    # distinct offer once, including nationwide and regional offers.
    start_day = scraped_dt.date()
    end_day = start_day + timedelta(days=7)
    seen_offers = set()
    for index, coupon in enumerate(coupons):
        if coupon.get("from_market"):
            continue
        key = coupon.get("url") or coupon.get("coupon_code") or index
        if key in seen_offers:
            continue
        seen_offers.add(key)
        expires = parse_expiration_date(coupon)
        if expires and start_day <= expires.date() <= end_day:
            stats["expiring_week_count"] += 1

    scan_day = scraped_dt.strftime("%Y-%m-%d")
    verified_dates = [
        str(c.get("last_verified") or "")[:10]
        for c in coupons
        if re.match(r"^\d{4}-\d{2}-\d{2}$", str(c.get("last_verified") or "")[:10])
    ]
    verified_day = max(verified_dates) if verified_dates else scan_day
    stats["verified_day"] = verified_day
    stats["verified_today"] = sum(
        1 for c in coupons if str(c.get("last_verified") or "")[:10] == verified_day
    )
    return stats


def format_price(value):
    if value is None:
        return "N/A"
    return f"${value:.2f}"


def place_phrase(coupon):
    """' in Chandler, AZ' / ' at South Edmonton Commons' / '' - never a fake state."""
    if not coupon:
        return ""
    place = format_city_state(coupon)
    if place:
        return f" in {place}"
    name = (coupon.get("location_name") or "").strip()
    if name:
        return f" at {name}"
    return ""


def national_offer_phrase(stats):
    """'$5 off' or '$5.00' for the nationwide offer, as displayed."""
    return stats.get("national_label") or format_price(stats.get("national_price"))


def coverage_noun(stats):
    return "states and provinces" if stats["has_canada"] else "states"


def location_noun(stats):
    if len(stats["state_codes"]) == 1:
        return "province" if stats["has_canada"] else "state"
    return coverage_noun(stats)


def coupons_count_phrase(count, singular, plural, active_count=None):
    if count == 1 and active_count == 1:
        return f"Today's only coupon {singular}"
    verb = singular if count == 1 else plural
    return f"{count} of today's coupons {verb}"


def render_stats_strip(stats, formatted_date):
    if not stats["priced_count"] and not stats["national"]:
        return ""

    # Where the cheapest price comes from. The nationwide offer has no city, so it
    # is described by its reach instead of by a location.
    if stats["best_is_national"]:
        cheapest_where = ", valid at participating salons nationwide"
    else:
        cheapest = stats["cheapest"]
        cheapest_where = place_phrase(cheapest)

    # A nationwide coupon reaches every state, so the coverage tile counts states
    # with a *local* deal only when there is no nationwide offer to speak of.
    if stats["national"]:
        coverage_value, coverage_label = national_offer_phrase(stats), "valid nationwide"
    else:
        coverage_value = str(len(stats["state_codes"]))
        coverage_label = coverage_noun(stats)

    local_states = len(stats["state_codes"])
    if stats["national"]:
        reach_phrase = (
            f"one of them valid at participating salons in all 50 states and the rest "
            f"concentrated in {local_states} {location_noun(stats)}"
            if local_states
            else "valid at participating salons in all 50 states"
        )
    else:
        reach_phrase = f"across {local_states} {coverage_noun(stats)}"

    tiles = [
        (str(stats["active_count"]), "active coupon" if stats["active_count"] == 1 else "active coupons"),
        (coverage_value, coverage_label),
        (format_price(stats["best_price"]), "lowest price today"),
        (format_price(stats["median_price"]), "typical local price"),
    ]
    tiles_html = "".join(
        f"""
                            <div class="text-center">
                                <p class="text-2xl md:text-3xl font-extrabold text-purple-700">{escape_html(value)}</p>
                                <p class="text-xs md:text-sm text-slate-500 font-medium">{escape_html(label)}</p>
                            </div>
        """
        for value, label in tiles
    )

    return f"""
                <!-- Live data strip -->
                <section class="max-w-7xl mx-auto px-4 mt-2 mb-6 relative z-10">
                    <div class="bg-white rounded-2xl shadow-lg shadow-slate-200/60 border border-slate-100 p-5 md:p-6">
                        <div class="grid grid-cols-2 md:grid-cols-4 gap-4 mb-4">
{tiles_html}
                        </div>
                        <p class="text-slate-600 text-sm md:text-base leading-relaxed">
                            Several times a day our system scans Great Clips' official Facebook advertising and indexes each live
                            coupon it finds — as of {escape_html(formatted_date)}, that's
                            <strong>{stats["active_count"]} active {"offer" if stats["active_count"] == 1 else "offers"}</strong>, {escape_html(reach_phrase)}.
                            The cheapest haircut on the board right now is
                            <strong>{escape_html(format_price(stats["best_price"]))}</strong>{escape_html(cheapest_where)}.
                            Every card links straight to the official offer page on offers.greatclips.com — no codes to type and
                            no email signup. Read <a href="/how-we-verify-coupons" class="text-purple-600 hover:underline font-medium">how we verify coupons</a>
                            or compare against <a href="/prices" class="text-purple-600 hover:underline font-medium">regular Great Clips prices</a>.
                        </p>
                    </div>
                </section>
    """


def render_deal_report(stats, scraped_dt):
    if not stats["priced_count"] and not stats["national"]:
        return ""

    report_date = scraped_dt.strftime("%B %d, %Y").replace(" 0", " ")
    duration_sentence = historical_duration_sentence()
    cheapest = stats["cheapest"]
    cheapest_place = format_city_state(cheapest) if cheapest else ""
    cheapest_location = (cheapest.get("location_name") or "").strip() if cheapest else ""
    cheapest_where = place_phrase(cheapest)

    # The regional count covers only the local half of the board; say so, rather
    # than let a reader take it for the site's whole coverage.
    national_clause = ""
    if stats["national"]:
        if stats["national_is_off"]:
            national_clause = (
                f", plus a {national_offer_phrase(stats)} nationwide offer good in all 50"
            )
        elif stats["national_price"] is not None:
            national_clause = (
                f", plus a {format_price(stats['national_price'])} nationwide offer good in all 50"
            )

    if stats["best_is_national"]:
        # The nationwide offer undercuts every local one, so it is the answer to
        # "what is the cheapest haircut today" for a reader anywhere in the country.
        cheapest_sentence = (
            f"The lowest price on the board is {format_price(stats['best_price'])}, and it is the "
            f"nationwide offer — valid at participating Great Clips salons in all 50 states, so it "
            f"applies wherever you are."
        )
        if stats["cheapest_price"] is not None:
            cheapest_sentence += (
                f" The cheapest market-specific coupon is "
                f"{format_price(stats['cheapest_price'])}{cheapest_where}."
            )
    elif stats["cheapest_price"] is None:
        cheapest_sentence = ""
    elif stats["cheapest_count"] > 1:
        cheapest_sentence = (
            f"The lowest price on the board is {format_price(stats['cheapest_price'])}, currently offered at "
            f"{stats['cheapest_count']} locations"
        )
        if cheapest_where:
            cheapest_sentence += (
                f", including {cheapest_location}{cheapest_where}"
                if cheapest_location and cheapest_place
                else f", including {cheapest_where.split(' ', 2)[2]}"
            )
        cheapest_sentence += "."
    else:
        cheapest_sentence = (
            f"The lowest price on the board is {format_price(stats['cheapest_price'])}{cheapest_where}."
        )

    if stats["national"] and stats["national_is_off"]:
        off_sentence = (
            f"A {national_offer_phrase(stats)} coupon is also running nationwide, valid at "
            f"participating salons anywhere in the US; that is a discount off the regular "
            f"price, not a {national_offer_phrase(stats).replace(' off', '')} haircut."
        )
        cheapest_sentence = f"{cheapest_sentence} {off_sentence}".strip()

    top_states = stats["top_states"]
    if top_states:
        leader_code, leader_count = top_states[0]
        leader_name = state_display_name(leader_code)
        runners = ", ".join(
            f"{state_display_name(code)} ({count})" for code, count in top_states[1:]
        )
        coupon_noun = "coupon" if leader_count == 1 else "coupons"
        if runners:
            coverage_sentence = f"{leader_name} leads the board with {leader_count} active {coupon_noun}, followed by {runners}"
        else:
            coverage_sentence = f"{leader_name} is the only {'province' if leader_code.upper() in CANADIAN_PROVINCES else 'state'} on the board, with {leader_count} active {coupon_noun}"
        coverage_sentence += "."
    else:
        coverage_sentence = ""

    expiring = stats["expiring_week_count"]
    if expiring:
        phrase = coupons_count_phrase(expiring, "expires", "expire", stats["active_count"])
        advice = "If it matches your salon" if expiring == 1 else "If one of them matches your salon"
        expiring_sentence = (
            f"<strong>{phrase} within the next seven days.</strong> "
            f"{advice}, plan your visit this week — once a franchise promotion "
            "ends, there is no guarantee the next one will match the price."
        )
    else:
        expiring_sentence = (
            "None of today's coupons expire in the next seven days, so you have some breathing room "
            "to plan your visit."
        )
    under_10 = stats["under_10_count"]
    under_10_sentence = coupons_count_phrase(under_10, "gets", "get", stats["active_count"]) + " you a haircut for under $10."

    area_count = stats["area_count"]
    loc_count = stats["location_count"]
    loc_noun = "salon" if loc_count == 1 else "salons"
    if area_count > 0:
        area_noun = "regional offer" if area_count == 1 else "regional offers"
        valid_word = "valid at" if area_count == 1 else "valid between them at"
        lead_sentence = (
            f"Our latest scan indexed {area_count} {area_noun}, {valid_word} "
            f'<strong class="text-slate-900">{loc_count} {loc_noun}</strong> across '
            f"{len(stats['state_codes'])} {location_noun(stats)}{escape_html(national_clause)}."
        )
        fallback_phrase = "fall back to the best regional offer above"
    elif loc_count > 0:
        offer_noun = "single-salon offer" if loc_count == 1 else "single-salon offers"
        lead_sentence = (
            f"Our latest scan indexed "
            f'<strong class="text-slate-900">{loc_count} {offer_noun}</strong> across '
            f"{len(stats['state_codes'])} {location_noun(stats)}{escape_html(national_clause)}."
        )
        fallback_phrase = "check the nationwide offer above" if stats["national"] else "check back after our next scan"
    else:
        lead_sentence = (
            f"Our latest scan found {stats['active_count']} active "
            f"{'offer' if stats['active_count'] == 1 else 'offers'}{escape_html(national_clause)}."
        )
        fallback_phrase = "check the nationwide offer above" if stats["national"] else "check back after our next scan"

    verified_label = scraped_dt.strftime("%B %d").replace(" 0", " ")
    if stats.get("verified_day"):
        try:
            vd = datetime.strptime(stats["verified_day"], "%Y-%m-%d")
            verified_label = vd.strftime("%B %d").replace(" 0", " ")
        except ValueError:
            pass

    return f"""
                <!-- Deal Report -->
                <section class="max-w-4xl mx-auto px-4 pb-12">
                    <article class="bg-white rounded-2xl shadow-sm border border-slate-100 p-6 md:p-10">
                        <p class="text-sm font-semibold text-purple-600 uppercase tracking-wide mb-2">Daily analysis</p>
                        <h2 class="text-2xl md:text-3xl font-bold text-slate-900 mb-6">Great Clips Deal Report — {escape_html(report_date)}</h2>

                        <div class="prose-slate space-y-4 text-slate-600 leading-relaxed">
                            <p>
                                {lead_sentence}
                                {escape_html(cheapest_sentence)} The typical (median) local coupon today is
                                <strong class="text-slate-900">{escape_html(format_price(stats["median_price"]))}</strong>, with prices running as high as
                                {escape_html(format_price(stats["max_price"]))} in higher-cost metro areas —
                                {under_10_sentence}
                            </p>
                            <p>
                                {escape_html(coverage_sentence)} That distribution isn't random: Great Clips coupons are funded by
                                individual franchise owners, not corporate, so deal density follows local franchise advertising budgets and
                                competition between salons. A state with lots of coupons this week can go quiet next month, and vice versa —
                                which is why we re-scan several times a day instead of maintaining a static list. If your state isn't on the board
                                today, check the <a href="/states" class="text-purple-600 hover:underline font-medium">state directory</a> or {fallback_phrase}.
                            </p>
                            <p>
                                {expiring_sentence}{duration_sentence}
                            </p>
                            <p class="text-sm text-slate-500 border-t border-slate-100 pt-4">
                                <strong class="text-slate-600">Methodology:</strong> every figure above is computed from our live dataset —
                                {stats["verified_today"]} {"offer was" if stats["verified_today"] == 1 else "offers were"} re-verified on {escape_html(verified_label)}.
                                Coupons are collected exclusively from Great Clips' official Facebook advertising and link directly to
                                offers.greatclips.com. We don't create, modify, or exaggerate offers.
                                Full process: <a href="/how-we-verify-coupons" class="text-purple-700 underline hover:text-purple-900">how we verify coupons</a> ·
                                <a href="/prices" class="text-purple-700 underline hover:text-purple-900">Great Clips price guide</a> ·
                                <a href="/calculator" class="text-purple-700 underline hover:text-purple-900">savings calculator</a>
                            </p>
                        </div>
                    </article>
                </section>
    """


def expand_area_coupons(coupons):
    """Turn each market coupon into one listing per salon it is valid at.

    Great Clips issues most offers per market - "participating Chicagoland",
    "participating Houston" - so on its own the location list came up empty even
    with 16 live coupons. A Houston coupon is honoured at all six Cypress salons,
    so it should appear against each of them.

    The expanded rows deliberately carry no `area_name` and a real city/state, so
    the page's own isAreaBased()/isUniversal() helpers file them under
    location-specific coupons while the original market card stays in the area
    section. Returns [] if the salon database is missing, leaving the site
    unchanged.
    """
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent / "scripts"))
        import markets  # noqa: PLC0415
    except Exception as exc:  # noqa: BLE001
        print(f"   Skipping area expansion ({exc})")
        return []

    try:
        cities, _metros = markets.build_all()
    except SystemExit as exc:  # data/salons.json absent
        print(f"   Skipping area expansion ({exc})")
        return []

    lookup = markets.build_city_lookup(cities)
    rows = []
    expanded_markets = 0

    # A statewide coupon ("participating NJ, PA & DE") resolves its states but not
    # its cities, so filtering on scope == "area" alone dropped it entirely: 221
    # salons in NJ, PA and DE had a $13.99 coupon that produced no listing at all
    # and went uncounted. Its cities are every city in those states.
    cities_by_state: dict[str, list[str]] = {}
    for key, city in cities.items():
        cities_by_state.setdefault(city["state"], []).append(key)

    for coupon in coupons:
        resolved = markets.coupon_market_keys(coupon, cities, lookup)
        city_keys = list(resolved.get("city_keys") or [])
        if resolved["scope"] == "state" and not city_keys:
            for code in resolved.get("states") or []:
                city_keys.extend(cities_by_state.get(code, []))
        elif resolved["scope"] != "area":
            # "NE & Central PA" and friends resolve to nothing. Expanding them
            # across all of PA would claim a north-eastern offer is valid in
            # Pittsburgh, so they stay area cards only until the market resolves.
            continue
        if not city_keys:
            continue
        market_label = re.sub(
            r"^(?:only\s+)?(?:at\s+)?participating\s+",
            "",
            coupon.get("area_name") or coupon.get("market") or "",
            flags=re.I,
        ).strip()
        expanded_markets += 1

        for city_key in city_keys:
            city = cities.get(city_key)
            if not city:
                continue
            city_page = f"/salons/{city['state'].lower()}/{city['slug']}"
            for salon in city["salons"]:
                rows.append(
                    {
                        "url": coupon.get("url"),
                        "coupon_code": coupon.get("coupon_code"),
                        "price": coupon.get("price"),
                        "location_name": salon["street"],
                        "address": salon["street"],
                        "city": city["city"],
                        "state": city["state"],
                        "zip_code": salon.get("zip") or "",
                        "expiration": coupon.get("expiration"),
                        "last_verified": coupon.get("last_verified"),
                        "market_name": market_label,
                        "discount_type": coupon.get("discount_type"),
                        "from_market": True,
                        "city_page": city_page,
                    }
                )

    if rows:
        print(
            f"   Expanded {expanded_markets} market coupon(s) to "
            f"{len(rows)} salon listings"
        )
    return rows


def build_results_label(rows, salons):
    """"N local coupons at M salons" - the two numbers the list actually has."""
    coupon_word = "local coupon" if rows == 1 else "local coupons"
    salon_word = "salon" if salons == 1 else "salons"
    label = f'<span class="font-semibold text-slate-900">{rows}</span> {coupon_word}'
    if salons and salons != rows:
        label += f' at <span class="font-semibold text-slate-900">{salons}</span> {salon_word}'
    return label


def render_national_banner(coupons):
    """Server-rendered twin of the pinned nationwide banner.

    Present in the HTML so a crawler - or a reader with JS blocked - still sees
    that a coupon valid at every US salon is running.
    """
    national = sorted(
        (c for c in coupons if is_nationwide(c)), key=get_price
    )
    if not national:
        return ""
    offer = national[0]
    price = escape_html(deal_label(offer))
    suffix = " a haircut" if is_dollar_off(offer) else ""
    return f"""
                        <div class="bg-emerald-50 border border-emerald-200 rounded-2xl p-5 mb-6 flex flex-wrap items-center justify-between gap-4">
                            <div class="flex items-center gap-3">
                                <span class="text-2xl">🌎</span>
                                <div>
                                    <p class="font-semibold text-slate-900">Valid at every location: {price}{suffix} nationwide coupon</p>
                                    <p class="text-sm text-slate-600">Works at participating Great Clips salons anywhere in the US, whatever you filter by.</p>
                                </div>
                            </div>
                            <button onclick='{js_call("getCoupon", offer.get("url") or "", deal_label(offer) or "", "Nationwide", "", "")}'
                                class="bg-gradient-to-r from-emerald-600 to-teal-600 hover:from-emerald-700 hover:to-teal-700 text-white font-semibold py-2.5 px-5 rounded-xl transition-all shadow-md">
                                Get Coupon
                            </button>
                        </div>"""


def render_browse_links(scraped_dt):
    cur_label = scraped_dt.strftime("%B %Y")
    cur_slug = scraped_dt.strftime("%B-%Y").lower()
    if scraped_dt.month == 12:
        nxt_dt = scraped_dt.replace(year=scraped_dt.year + 1, month=1, day=1)
    else:
        nxt_dt = scraped_dt.replace(month=scraped_dt.month + 1, day=1)
    nxt_label = nxt_dt.strftime("%B %Y")
    nxt_slug = nxt_dt.strftime("%B-%Y").lower()
    all_states = [
        ("Alabama", "/alabama"), ("Alaska", "/alaska"), ("Arizona", "/arizona"),
        ("Arkansas", "/arkansas"), ("California", "/california"), ("Colorado", "/colorado"),
        ("Connecticut", "/connecticut"), ("Delaware", "/delaware"), ("Florida", "/florida"),
        ("Georgia", "/georgia"), ("Hawaii", "/hawaii"), ("Idaho", "/idaho"),
        ("Illinois", "/illinois"), ("Indiana", "/indiana"), ("Iowa", "/iowa"),
        ("Kansas", "/kansas"), ("Kentucky", "/kentucky"), ("Louisiana", "/louisiana"),
        ("Maine", "/maine"), ("Maryland", "/maryland"), ("Massachusetts", "/massachusetts"),
        ("Michigan", "/michigan"), ("Minnesota", "/minnesota"), ("Mississippi", "/mississippi"),
        ("Missouri", "/missouri"), ("Montana", "/montana"), ("Nebraska", "/nebraska"),
        ("Nevada", "/nevada"), ("New Hampshire", "/new-hampshire"), ("New Jersey", "/new-jersey"),
        ("New Mexico", "/new-mexico"), ("New York", "/new-york"), ("North Carolina", "/north-carolina"),
        ("North Dakota", "/north-dakota"), ("Ohio", "/ohio"), ("Oklahoma", "/oklahoma"),
        ("Oregon", "/oregon"), ("Pennsylvania", "/pennsylvania"), ("Rhode Island", "/rhode-island"),
        ("South Carolina", "/south-carolina"), ("South Dakota", "/south-dakota"), ("Tennessee", "/tennessee"),
        ("Texas", "/texas"), ("Utah", "/utah"), ("Vermont", "/vermont"),
        ("Virginia", "/virginia"), ("Washington", "/washington"), ("West Virginia", "/west-virginia"),
        ("Wisconsin", "/wisconsin"), ("Wyoming", "/wyoming"),
    ]
    top_cities = [
        ("San Antonio", "/salons/tx/san-antonio"), ("Las Vegas", "/salons/nv/las-vegas"),
        ("Phoenix", "/salons/az/phoenix"), ("Houston", "/salons/tx/houston"),
        ("Dallas", "/salons/tx/dallas"), ("Chicago", "/salons/il/chicago"),
        ("Atlanta", "/salons/ga/atlanta"), ("Columbus", "/salons/oh/columbus"),
    ]
    st_html = "".join(
        f'<a href="{url}" class="rounded-md bg-slate-50 border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-purple-50 hover:text-purple-700 hover:border-purple-200 transition-colors">{escape_html(label)}</a>'
        for label, url in all_states
    )
    ct_html = "".join(
        f'<a href="{url}" class="rounded-lg bg-slate-50 border border-slate-200 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-purple-50 hover:text-purple-700 hover:border-purple-200 transition-colors">{escape_html(label)}</a>'
        for label, url in top_cities
    )
    return f"""
                <!-- Internal links: Monthly, Research, State & City (server-rendered) -->
                <section class="max-w-7xl mx-auto px-4 pb-12">
                    <div class="bg-white rounded-2xl shadow-sm border border-slate-100 p-6 md:p-8 space-y-6">
                        <div>
                            <h2 class="text-xl font-bold text-slate-900 mb-3">Coupons by month</h2>
                            <div class="flex flex-wrap gap-2">
                                <a href="/{cur_slug}" class="rounded-lg bg-purple-50 border border-purple-200 px-4 py-2 text-sm font-semibold text-purple-700 hover:bg-purple-100 transition-colors">{escape_html(cur_label)} Coupons</a>
                                <a href="/{nxt_slug}" class="rounded-lg bg-slate-50 border border-slate-200 px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-purple-50 hover:text-purple-700 hover:border-purple-200 transition-colors">{escape_html(nxt_label)} Coupons</a>
                                <a href="/coupon-codes" class="rounded-lg bg-slate-50 border border-slate-200 px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-purple-50 hover:text-purple-700 hover:border-purple-200 transition-colors">Coupon Codes</a>
                            </div>
                        </div>
                        <div>
                            <h2 class="text-xl font-bold text-slate-900 mb-3">Price guides &amp; coupon research</h2>
                            <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2">
                                <a href="/blog/great-clips-coupon-prices-data-study" class="rounded-lg bg-purple-50 border border-purple-200 px-3 py-2.5 text-sm font-semibold text-purple-700 hover:bg-purple-100 transition-colors">Live Coupon Prices Data Study</a>
                                <a href="/blog/great-clips-prices-2026" class="rounded-lg bg-slate-50 border border-slate-200 px-3 py-2.5 text-sm font-semibold text-slate-700 hover:bg-purple-50 hover:text-purple-700 hover:border-purple-200 transition-colors">Great Clips Prices Guide (2026)</a>
                                <a href="/prices" class="rounded-lg bg-slate-50 border border-slate-200 px-3 py-2.5 text-sm font-semibold text-slate-700 hover:bg-purple-50 hover:text-purple-700 hover:border-purple-200 transition-colors">Haircut Prices Overview</a>
                                <a href="/blog/" class="rounded-lg bg-slate-50 border border-slate-200 px-3 py-2.5 text-sm font-semibold text-slate-700 hover:bg-purple-50 hover:text-purple-700 hover:border-purple-200 transition-colors">All Guides &amp; Blog →</a>
                            </div>
                        </div>
                        <div>
                            <h2 class="text-xl font-bold text-slate-900 mb-3">Browse all 50 states</h2>
                            <div class="flex flex-wrap gap-1.5">{st_html}</div>
                            <p class="mt-2 text-sm"><a href="/states" class="text-purple-700 underline hover:text-purple-900 font-medium">View state directory with live offer counts →</a></p>
                        </div>
                        <div>
                            <h2 class="text-xl font-bold text-slate-900 mb-3">Major salon hubs</h2>
                            <div class="grid grid-cols-2 sm:grid-cols-4 gap-2">{ct_html}</div>
                            <p class="mt-2 text-sm"><a href="/salons/" class="text-purple-700 underline hover:text-purple-900 font-medium">Browse full salon directory →</a></p>
                        </div>
                    </div>
                </section>
    """

def build_static_app_html(coupons, scraped_at):
    universal_coupons = [coupon for coupon in coupons if is_universal(coupon)]
    area_coupons = [coupon for coupon in coupons if is_area_based(coupon)]
    regular_coupons = [coupon for coupon in coupons if not is_universal(coupon) and not is_area_based(coupon)]
    regular_coupons = sorted(regular_coupons, key=get_price)
    states = sorted({
        coupon.get("state") for coupon in regular_coupons
        if coupon.get("state") and not is_unknown_state(coupon.get("state"))
    })
    formatted_date = format_date(scraped_at)

    scraped_dt = parse_scraped_datetime(scraped_at)
    deal_stats = compute_deal_stats(coupons, scraped_dt)
    stats_strip = render_stats_strip(deal_stats, formatted_date)
    deal_report = render_deal_report(deal_stats, scraped_dt)
    # Month links follow the real calendar so they roll over on the 1st even if
    # the most recent scrape is from the previous month.
    browse_links = render_browse_links(datetime.now())

    universal_section = render_universal_section(universal_coupons)
    area_section = render_area_section(area_coupons)
    state_options = render_state_options(states)
    state_nav = render_state_nav(states)
    results_grid = render_results_grid(regular_coupons)
    national_banner = render_national_banner(coupons)
    # One row is one coupon at one salon, and overlapping markets mean a salon can
    # appear twice - a Pittsburgh salon carries both the Pittsburgh market coupon
    # and the tri-state one. So the row count is not a salon count, and neither is
    # a count of places a coupon works: the nationwide offer pinned directly below
    # this line is valid at every one of the ~4,300 US salons. Say exactly what the
    # list holds instead.
    results_count = len(regular_coupons)
    results_salons = len({
        (
            (c.get("address") or "").strip(),
            (c.get("city") or "").strip(),
            (c.get("state") or "").strip(),
        )
        for c in regular_coupons
    })
    results_label = build_results_label(results_count, results_salons)

    return f"""
                <!-- Navigation -->
                <nav class="bg-white/95 backdrop-blur-sm shadow-sm sticky top-0 z-50 border-b border-slate-100">
                    <div class="max-w-7xl mx-auto px-4">
                        <div class="flex justify-between items-center h-14">
                            <a href="/" class="flex items-center gap-2">
                                <img src="/logo.webp" alt="GreatClipsDeal" width="32" height="32" decoding="async" class="h-8 w-8 rounded-full object-cover">
                                <span class="font-bold text-lg text-purple-600 hidden sm:inline">GreatClipsDeal</span>
                            </a>
                            <div class="hidden md:flex items-center gap-6 text-sm">
                                <a href="/states" class="text-slate-600 hover:text-purple-600 font-medium transition-colors">Browse by State</a>
                                <a href="/calculator" class="text-slate-600 hover:text-purple-600 font-medium transition-colors">Savings Calculator</a>
                                <a href="/how-to-use" class="text-slate-600 hover:text-purple-600 font-medium transition-colors">How to Use</a>
                                <a href="/blog/" class="text-slate-600 hover:text-purple-600 font-medium transition-colors">Blog</a>
                                <a href="/faq" class="text-slate-600 hover:text-purple-600 font-medium transition-colors">FAQ</a>
                            </div>
                            <button id="mobileMenuBtn" type="button" aria-label="Toggle navigation menu" aria-expanded="false" onclick="toggleMobileMenu()" class="md:hidden text-slate-600 p-2">
                                <svg class="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                    <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 6h16M4 12h16M4 18h16"></path>
                                </svg>
                            </button>
                        </div>
                        <!-- Mobile Menu -->
                        <div id="mobileMenu" class="hidden md:hidden pb-4 border-t border-slate-100 pt-3">
                            <div class="flex flex-col gap-3">
                                <a href="/states" class="text-slate-600 hover:text-purple-600 font-medium py-1">Browse by State</a>
                                <a href="/calculator" class="text-slate-600 hover:text-purple-600 font-medium py-1">Savings Calculator</a>
                                <a href="/how-to-use" class="text-slate-600 hover:text-purple-600 font-medium py-1">How to Use</a>
                                <a href="/blog/" class="text-slate-600 hover:text-purple-600 font-medium py-1">Blog</a>
                                <a href="/faq" class="text-slate-600 hover:text-purple-600 font-medium py-1">FAQ</a>
                                <a href="/about" class="text-slate-600 hover:text-purple-600 font-medium py-1">About</a>
                                <a href="/contact" class="text-slate-600 hover:text-purple-600 font-medium py-1">Contact</a>
                            </div>
                        </div>
                    </div>
                </nav>

                <main>
                <!-- Header -->
                <header class="relative overflow-hidden">
                    <div class="absolute inset-0 gradient-bg opacity-95"></div>
                    <div class="absolute inset-0 bg-[url('data:image/svg+xml,%3Csvg width=\"30\" height=\"30\" viewBox=\"0 0 30 30\" xmlns=\"http://www.w3.org/2000/svg\"%3E%3Cpath d=\"M15 0C6.716 0 0 6.716 0 15c0 8.284 6.716 15 15 15 8.284 0 15-6.716 15-15C30 6.716 23.284 0 15 0zm0 27C8.373 27 3 21.627 3 15S8.373 3 15 3s12 5.373 12 12-5.373 12-12 12z\" fill=\"%23fff\" fill-opacity=\".05\"/%3E%3C/svg%3E')] opacity-30"></div>
                    <div class="relative max-w-7xl mx-auto px-4 py-12 md:py-16">
                        <div class="text-center">
                            <div class="inline-flex items-center gap-2 bg-white/20 backdrop-blur-sm rounded-full px-4 py-1.5 mb-4 updated-badge-glow">
                                <span class="w-2 h-2 bg-emerald-400 rounded-full animate-pulse shadow-lg shadow-emerald-400/50"></span>
                                <span class="text-white text-sm font-medium">Updated {escape_html(formatted_date)}</span>
                            </div>
                            <h1 class="text-4xl md:text-5xl font-extrabold text-white mb-3 tracking-tight">
                                <span class="inline-block scissors-animation">✂️</span> Great Clips Coupons
                            </h1>
                            <p class="text-white/80 text-lg md:text-xl max-w-2xl mx-auto">
                                Today's working Great Clips coupons, checked several times a day
                            </p>
                        </div>
                    </div>
                </header>

{universal_section}
{area_section}
{stats_strip}

                <!-- Filters -->
                <section class="max-w-7xl mx-auto px-4 py-6">
                    <div class="glass rounded-2xl p-6 shadow-lg shadow-slate-200/50 border border-white/50">
                        <div class="flex items-center gap-2 mb-4">
                            <svg class="w-5 h-5 text-slate-500" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M3 4a1 1 0 011-1h16a1 1 0 011 1v2.586a1 1 0 01-.293.707l-6.414 6.414a1 1 0 00-.293.707V17l-4 4v-6.586a1 1 0 00-.293-.707L3.293 7.293A1 1 0 013 6.586V4z"/>
                            </svg>
                            <span class="font-semibold text-slate-700">Filter Location Coupons</span>
                        </div>
                        <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
                            <div class="relative">
                                <svg class="absolute left-3 top-1/2 -translate-y-1/2 w-5 h-5 text-slate-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                    <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z"/>
                                </svg>
                                <input type="text" id="search" placeholder="Search city or location..."
                                    oninput="debounceSearch()"
                                    class="w-full pl-10 pr-4 py-3 bg-white border border-slate-200 rounded-xl focus:ring-2 focus:ring-purple-500 focus:border-purple-500 transition-all outline-none">
                            </div>
                            <label for="stateFilter" class="sr-only">Filter by state</label>
                            <select id="stateFilter" aria-label="Filter by state" onchange="renderResults(); syncStateNav()"
                                class="w-full px-4 py-3 bg-white border border-slate-200 rounded-xl focus:ring-2 focus:ring-purple-500 focus:border-purple-500 transition-all outline-none appearance-none cursor-pointer">
                                <option value="">All States</option>
{state_options}
                            </select>
                            <label for="maxPrice" class="sr-only">Maximum price</label>
                            <select id="maxPrice" aria-label="Maximum price" onchange="renderResults()"
                                class="w-full px-4 py-3 bg-white border border-slate-200 rounded-xl focus:ring-2 focus:ring-purple-500 focus:border-purple-500 transition-all outline-none appearance-none cursor-pointer">
                                <option value="">Any Price</option>
                                <option value="5">Under $5</option>
                                <option value="8">Under $8</option>
                                <option value="10">Under $10</option>
                                <option value="12">Under $12</option>
                            </select>
                            <label for="sortBy" class="sr-only">Sort coupons</label>
                            <select id="sortBy" aria-label="Sort coupons" onchange="renderResults()"
                                class="w-full px-4 py-3 bg-white border border-slate-200 rounded-xl focus:ring-2 focus:ring-purple-500 focus:border-purple-500 transition-all outline-none appearance-none cursor-pointer">
                                <option value="price">Price: Low to High</option>
                                <option value="expiration">Expiration Date</option>
                                <option value="location">Location Name</option>
                            </select>
                        </div>
                    </div>
                </section>

                <!-- Quick State Navigation -->
                <section class="max-w-7xl mx-auto px-4 mb-6">
                    <div class="bg-white rounded-xl shadow-sm border border-slate-100 p-4">
                        <p class="text-sm text-slate-500 mb-3 font-medium">Jump to state:</p>
                        <div class="flex flex-wrap gap-2" id="stateNav">
{state_nav}
                        </div>
                    </div>
                </section>

                <!-- Results -->
                <section class="max-w-7xl mx-auto px-4 pb-12">
                    <div class="flex items-center justify-between mb-6">
                        <p id="resultsCount" class="text-slate-600">
                            {results_label}
                        </p>
                    </div>

                    <!-- Nationwide offer, pinned so no filter can hide it -->
                    <div id="nationalBanner">{national_banner}</div>

                    <!-- Coupons organized by state -->
                    <div id="resultsGrid">
{results_grid}                    </div>
                </section>

{deal_report}
{browse_links}
                </main>

                <!-- Footer -->
                <footer class="bg-slate-900 text-slate-400 py-12">
                    <div class="max-w-7xl mx-auto px-4">
                        <!-- Footer Navigation Grid -->
                        <div class="grid grid-cols-2 md:grid-cols-4 gap-8 mb-10">
                            <div>
                                <h3 class="text-white font-bold mb-4">Popular Coupons</h3>
                                <ul class="space-y-2 text-sm">
                                    <li><a href="/coupon-codes" class="hover:text-purple-400 transition-colors">Coupon Codes</a></li>
                                    <li><a href="/prices" class="hover:text-purple-400 transition-colors">Great Clips Prices</a></li>
                                    <li><a href="/printable-coupons" class="hover:text-purple-400 transition-colors">Printable Coupons</a></li>
                                    <li><a href="/senior-discount" class="hover:text-purple-400 transition-colors">Senior Discounts</a></li>
                                </ul>
                            </div>
                            <div>
                                <h3 class="text-white font-bold mb-4">Browse by State</h3>
                                <ul class="space-y-2 text-sm">
                                    <li><a href="/california" class="hover:text-purple-400 transition-colors">California</a></li>
                                    <li><a href="/texas" class="hover:text-purple-400 transition-colors">Texas</a></li>
                                    <li><a href="/florida" class="hover:text-purple-400 transition-colors">Florida</a></li>
                                    <li><a href="/states" class="text-purple-400 hover:text-purple-300 font-medium transition-colors">All 50 States →</a></li>
                                </ul>
                            </div>
                            <div>
                                <h3 class="text-white font-bold mb-4">Resources</h3>
                                <ul class="space-y-2 text-sm">
                                    <li><a href="/how-to-use" class="hover:text-purple-400 transition-colors">How to Use Coupons</a></li>
                                    <li><a href="/prices" class="hover:text-purple-400 transition-colors">Great Clips Prices</a></li>
                                    <li><a href="/calculator" class="hover:text-purple-400 transition-colors">Savings Calculator</a></li>
                                    <li><a href="/faq" class="hover:text-purple-400 transition-colors">FAQ</a></li>
                                    <li><a href="/blog/" class="hover:text-purple-400 transition-colors">Blog</a></li>
                                </ul>
                            </div>
                            <div>
                                <h3 class="text-white font-bold mb-4">Company</h3>
                                <ul class="space-y-2 text-sm">
                                    <li><a href="/about" class="hover:text-purple-400 transition-colors">About Us</a></li>
                                    <li><a href="/contact" class="hover:text-purple-400 transition-colors">Contact</a></li>
                                    <li><a href="/privacy" class="hover:text-purple-400 transition-colors">Privacy Policy</a></li>
                                    <li><a href="/terms" class="hover:text-purple-400 transition-colors">Terms of Service</a></li>
                                </ul>
                            </div>
                        </div>

                        <!-- SEO Content Section -->
                        <div class="mb-10 text-left max-w-4xl mx-auto border-t border-slate-800 pt-10">
                            <h2 class="text-xl font-bold text-white mb-4">About Great Clips Coupons</h2>
                            <p class="mb-4 text-slate-300">
                                Great Clips doesn't publish coupons in one central place. Individual franchise owners run their own
                                promotions through Facebook advertising, which means the deals are scattered, short-lived, and easy to
                                miss. This site exists to solve that problem: our automated system scans those official ads several times a
                                day and organizes every live coupon by state, city, and price, so you can check one page instead of
                                hoping the right ad finds you.
                            </p>
                            <p class="mb-6 text-slate-300">
                                Every offer links directly to Great Clips' own
                                redemption page — we never rewrite, exaggerate, or invent deals. If nothing is listed for your area
                                today, the best universal offer at the top of the page is honored at participating salons nationwide.
                            </p>

                            <h3 class="text-lg font-semibold text-white mb-3">Frequently Asked Questions</h3>
                            <div class="space-y-4 text-sm">
                                <div>
                                    <h4 class="font-medium text-white">How do I use a Great Clips coupon?</h4>
                                    <p class="text-slate-400">Click "Get Coupon" to open the official Great Clips offer page. Save or print the coupon and show it to the stylist before your haircut. <a href="/how-to-use" class="text-purple-300 underline hover:text-white">See full guide</a>.</p>
                                </div>
                                <div>
                                    <h4 class="font-medium text-white">Are these Great Clips coupons legitimate?</h4>
                                    <p class="text-slate-400">Yes! All coupons are sourced from official Great Clips Facebook advertisements and link directly to offers.greatclips.com.</p>
                                </div>
                                <div>
                                    <h4 class="font-medium text-white">How often are coupons updated?</h4>
                                    <p class="text-slate-400">We automatically scan for new Great Clips coupons several times a day and update this page with the latest deals.</p>
                                </div>
                                <div>
                                    <h4 class="font-medium text-white">Can I use multiple Great Clips coupons?</h4>
                                    <p class="text-slate-400">No, Great Clips coupons are limited to one per customer per visit. Choose the best deal for your location.</p>
                                </div>
                            </div>
                            <p class="mt-4"><a href="/faq" class="text-purple-400 hover:text-purple-300 font-medium">View all FAQs →</a></p>
                        </div>

                        <div class="border-t border-slate-800 pt-6 text-center">
                            <p class="mb-2">Coupons sourced from public Facebook ads • Checked several times a day</p>
                            <p class="text-sm text-slate-500">© 2025-2026 GreatClipsDeal.com. Not affiliated with Great Clips Inc.</p>
                        </div>
                    </div>
                </footer>
    """


def generate_website():
    print("🌐 Generating website...")
    
    # Load coupon data
    if not os.path.exists(DATA_FILE):
        print(f"❌ Data file not found: {DATA_FILE}")
        return
    
    with open(DATA_FILE, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    coupons = data.get('coupons', [])
    original_count = len(coupons)
    coupons = [coupon for coupon in coupons if not is_blocked_coupon(coupon)]
    coupons = normalize_coupons(coupons)
    print(f"   Loaded {original_count} coupons")
    if len(coupons) != original_count:
        print(f"   Removed/cleaned {original_count - len(coupons)} blocked or junk coupon(s)")

    # A market coupon is valid at every salon in that market, so list it against
    # each one; without this the location list sits at zero while 16 offers are live.
    coupons = coupons + expand_area_coupons(coupons)
    
    # Load template
    if not os.path.exists(TEMPLATE_FILE):
        print(f"❌ Template not found: {TEMPLATE_FILE}")
        return
    
    with open(TEMPLATE_FILE, 'r', encoding='utf-8') as f:
        html = f.read()

    board_dt = get_board_updated_dt(data, coupons)
    scraped_at = board_dt.isoformat()
    scraped_dt = board_dt
    homepage_year = str(scraped_dt.year)
    homepage_period = scraped_dt.strftime("%B %Y")
    schema_date = scraped_dt.strftime("%Y-%m-%d")
    offer_count = str(len(coupons))

    # Replace placeholder with actual data
    # Compact, not indent=8: expanding market coupons to one row per salon makes
    # this ~960 records, and pretty-printing them cost about half a megabyte of
    # whitespace in a file every visitor downloads.
    # Card data read by the homepage JS: a dollar-off offer ("$5 OFF") is a
    # discount, not a haircut price, so its price field reads "$5 off" too.
    card_coupons = [
        {**c, "price": deal_label(c)} if is_dollar_off(c) else c for c in coupons
    ]
    coupons_json = json.dumps(card_coupons, separators=(",", ":"))
    html = re.sub(
        r'const COUPON_DATA = \[\];',
        lambda _: f'const COUPON_DATA = {coupons_json};',
        html
    )

    static_app_html = build_static_app_html(coupons, scraped_at)
    html = html.replace('{{STATIC_APP_HTML}}', static_app_html)
    deal_stats = compute_deal_stats(coupons, scraped_dt)
    if deal_stats['national']:
        nat_phrase = national_offer_phrase(deal_stats)
        meta_desc = f'Live Great Clips coupons for {homepage_period}, including {nat_phrase} nationwide. Checked several times a day from official Great Clips promotions.'
        og_desc = f'Live Great Clips coupons for {homepage_period}, including {nat_phrase} nationwide. Checked several times a day.'
        twitter_desc = f'Live Great Clips coupons, including {nat_phrase} nationwide. Checked several times a day.'
    else:
        meta_desc = f'Live Great Clips coupons for {homepage_period}. Checked several times a day from official Great Clips promotions.'
        og_desc = f'Live Great Clips coupons for {homepage_period}. Checked several times a day.'
        twitter_desc = 'Live Great Clips coupons. Checked several times a day.'
    html = html.replace('{{HOMEPAGE_YEAR}}', homepage_year)
    html = html.replace('{{HOMEPAGE_PERIOD}}', homepage_period)
    html = html.replace('{{HOMEPAGE_META_DESCRIPTION}}', escape_html(meta_desc))
    html = html.replace('{{HOMEPAGE_OG_DESCRIPTION}}', escape_html(og_desc))
    html = html.replace('{{HOMEPAGE_TWITTER_DESCRIPTION}}', escape_html(twitter_desc))
    html = html.replace('{{SCHEMA_OFFER_COUNT}}', offer_count)
    html = html.replace('{{SCHEMA_VALID_FROM}}', schema_date)
    html = html.replace('{{SCHEMA_DATE_MODIFIED}}', schema_date)

    item_list_elements = []
    seen_item_urls = set()
    for c in coupons:
        url = (c.get("url") or "").strip()
        if not url or url in seen_item_urls:
            continue
        seen_item_urls.add(url)
        label = deal_label(c)
        if is_universal(c):
            item_name = f"Great Clips {label} Haircut Coupon (Nationwide)"
        else:
            place = format_city_state(c) or (c.get("location_name") or "").strip()
            suffix = f" - {place}" if place else ""
            item_name = f"Great Clips {label} Haircut Coupon{suffix}"
        item_list_elements.append({
            "@type": "ListItem",
            "position": len(item_list_elements) + 1,
            "name": item_name,
            "url": url,
        })
        if len(item_list_elements) >= 10:
            break
    item_list_elements.append({
        "@type": "ListItem",
        "position": len(item_list_elements) + 1,
        "name": "Great Clips Coupons by State",
        "url": "https://greatclipsdeal.com/states",
    })
    item_list_body = (
        f'"name": "Great Clips Coupons - {homepage_period}",\n'
        f'        "description": "Current Great Clips haircut coupons checked several times a day",\n'
        f'        "numberOfItems": {len(item_list_elements)},\n'
        f'        "itemListOrder": "https://schema.org/ItemListOrderDescending",\n'
        f'        "itemListElement": {json.dumps(item_list_elements, indent=12)}'
    )
    html = html.replace('{{SCHEMA_ITEM_LIST_BODY}}', item_list_body)

    # Add last updated timestamp (pass full ISO date for JS formatting)
    updated_at = scraped_at
    html = html.replace('{{LAST_UPDATED}}', updated_at if updated_at else 'Unknown')
    
    # Create output directory
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    
    # Write output
    with open(OUTPUT_FILE, 'w', encoding='utf-8') as f:
        f.write(html)
    
    print(f"   ✅ Created: {OUTPUT_FILE}")
    
    # Keep sitemap updates opt-in so this build only touches the owned homepage file.
    sitemap_file = os.path.join(OUTPUT_DIR, "sitemap.xml")
    if os.environ.get("UPDATE_SITEMAP") == "1" and os.path.exists(sitemap_file):
        today = datetime.now().strftime('%Y-%m-%d')
        with open(sitemap_file, 'r', encoding='utf-8') as f:
            sitemap = f.read()
        sitemap = re.sub(r'<lastmod>\d{4}-\d{2}-\d{2}</lastmod>', f'<lastmod>{today}</lastmod>', sitemap)
        with open(sitemap_file, 'w', encoding='utf-8') as f:
            f.write(sitemap)
        print(f"   ✅ Updated sitemap date: {today}")
    
    # Stats
    us_count = sum(1 for c in coupons if c.get('state') == 'US')
    with_loc = sum(1 for c in coupons if c.get('location_name'))
    
    print()
    print("📊 Website Stats:")
    print(f"   Total coupons: {len(coupons)}")
    print(f"   Universal (US): {us_count}")
    print(f"   With location: {with_loc}")


if __name__ == "__main__":
    generate_website()
