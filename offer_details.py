"""Read the facts printed on an official offers.greatclips.com page.

The scraper used to look for expiry dates written as MM/DD/YYYY, but the
official pages print "Expires Dec 25, 2026.", so expirations were never saved
and offers stayed on the board weeks after they ended. The pages also name the
salon, city and state/province of single-salon offers ("Valid at Great Clips
Park Place at 46 MacCorkle Ave SW in South Charleston, WV.") and say whether an
offer is a dollar-off discount ("Get a great haircut for $5.00 off ...") rather
than a fixed haircut price.
"""
from __future__ import annotations

import html as html_lib
import re
from datetime import datetime

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}

US_STATES = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "ID", "IL", "IN", "IA",
    "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ",
    "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT",
    "VA", "WA", "WV", "WI", "WY", "DC",
}
CA_PROVINCES = {"AB", "BC", "MB", "NB", "NL", "NS", "NT", "NU", "ON", "PE", "QC", "SK", "YT"}

_EXPIRY_RE = re.compile(
    r"expir(?:es|ation(?:\s+date)?)?\s*:?\s*(?:on\s+)?"
    r"(?:(\d{1,2})/(\d{1,2})/(\d{4})"
    r"|([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+(\d{4}))",
    re.I,
)
_OFF_RE = re.compile(r"\$\s*(\d+(?:\.\d{1,2})?)\s*off\b", re.I)
_PRICE_RE = re.compile(r"\$\s*(\d+(?:\.\d{1,2})?)")
_NATIONAL_RE = re.compile(r"participating\s+US\b", re.I)
_AREA_RE = re.compile(
    r"participating\s+(.+?)\s+area\s+Great Clips", re.I
)

def _split_salon(body: str) -> dict:
    """'<salon> at <address>' -> parts. Salon names can contain " at "
    ("The Shops at Levelland"), so split on the last " at " that is followed by
    a street number; otherwise on the last " at "."""
    parts = [m.start() for m in re.finditer(r"\s+at\s+", body)]
    if not parts:
        return {"location_name": body.strip()}
    numbered = [i for i in parts if re.match(r"\s*\d", body[i:].split(" at ", 1)[-1] if " at " in body[i:] else "")]
    idx = numbered[-1] if numbered else parts[-1]
    name, _, address = body[idx:].partition(" at ")
    # partition on the matched separator
    m = re.match(r"\s+at\s+(.*)$", body[idx:], re.S)
    address = m.group(1) if m else address
    return {"location_name": body[:idx].strip(), "address": address.strip()}


def _salon_from_terms(terms: str) -> dict | None:
    """'Valid at Great Clips <salon> at <address> in <city>, <ST>.'"""
    m = re.search(r"Valid (?:only )?at Great Clips\s+(.+?)\s+in\s+(.+?),\s*([A-Z]{2})\b", terms)
    if not m:
        return None
    out = _split_salon(m.group(1))
    out["city"] = m.group(2).strip()
    out["state"] = m.group(3).upper()
    return out


def _salon_from_description(description: str) -> dict | None:
    """'... at Great Clips <salon> at <address> in <city>.'"""
    m = re.search(r"at Great Clips\s+(.+?)\s+in\s+(.+?)\.(?:\s|$)", description)
    if not m:
        return None
    out = _split_salon(m.group(1))
    out["city"] = m.group(2).strip()
    return out


def page_sections(page_html: str) -> dict:
    """Description and terms text from an offer page (hidden templates excluded)."""
    try:
        from bs4 import BeautifulSoup  # noqa: PLC0415
    except ImportError:  # pragma: no cover
        BeautifulSoup = None
    desc = terms = ""
    if BeautifulSoup is not None:
        soup = BeautifulSoup(page_html, "html.parser")
        node = soup.select_one("#description")
        desc = node.get_text(" ", strip=True) if node else ""
        node = soup.select_one("#terms_and_conditions")
        terms = node.get_text(" ", strip=True) if node else ""
    if not desc and not terms:
        text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", page_html, flags=re.S)
        text = re.sub(r"\s+", " ", html_lib.unescape(re.sub(r"<[^>]+>", " ", text)))
        m = re.search(r"Description\s+(.*?)\s+To redeem", text)
        desc = m.group(1) if m else ""
        m = re.search(r"Terms and Conditions\s+(.*?)\s+All Great Clips", text)
        terms = m.group(1) if m else ""
    return {"description": re.sub(r"\s+", " ", desc).strip(),
            "terms": re.sub(r"\s+", " ", terms).strip()}


def parse_expiry(text: str) -> str | None:
    """Expiry printed on the page as MM/DD/YYYY, or None."""
    for m in _EXPIRY_RE.finditer(text or ""):
        if m.group(1):
            try:
                d = datetime(int(m.group(3)), int(m.group(1)), int(m.group(2)))
            except ValueError:
                continue
            return d.strftime("%m/%d/%Y")
        month = MONTHS.get(m.group(4)[:3].lower())
        if not month:
            continue
        try:
            d = datetime(int(m.group(6)), month, int(m.group(5)))
        except ValueError:
            continue
        return d.strftime("%m/%d/%Y")
    return None


def parse_offer(description: str, terms: str) -> dict:
    """Facts from the offer copy.

    Keys: readable, discount_type ('off'|'price'), amount, expiration,
    scope ('salon'|'national'|'area'|None), location_name, address, city,
    state, area_name, country ('US'|'CA'|None).
    """
    facts: dict = {"readable": bool(description or terms)}
    blob = f"{description} {terms}".strip()
    if not blob:
        return facts

    off = _OFF_RE.search(description or blob)
    price = _PRICE_RE.search(description or blob)
    if off:
        facts["discount_type"] = "off"
        facts["amount"] = float(off.group(1))
    elif price:
        facts["discount_type"] = "price"
        facts["amount"] = float(price.group(1))

    expiry = parse_expiry(terms) or parse_expiry(blob)
    if expiry:
        facts["expiration"] = expiry

    salon = _salon_from_terms(terms or "")
    if salon:
        facts.update(scope="salon", **salon)
    elif _NATIONAL_RE.search(blob) and not _AREA_RE.search(
        re.sub(r"participating\s+US\s+area", "", blob, flags=re.I)
    ):
        facts["scope"] = "national"
    else:
        area = _AREA_RE.search(blob)
        if area and not re.search(r"\bUS\b", area.group(1)):
            facts["scope"] = "area"
            facts["area_name"] = "participating " + area.group(1).strip()
        else:
            desc_salon = _salon_from_description(description or "")
            if desc_salon:
                facts.update(scope="salon", **desc_salon)

    state = facts.get("state")
    if state in CA_PROVINCES:
        facts["country"] = "CA"
    elif state in US_STATES or facts.get("scope") in {"national", "area"}:
        facts["country"] = "US"
    return facts


def facts_from_html(page_html: str) -> dict:
    sections = page_sections(page_html)
    return parse_offer(sections["description"], sections["terms"])


def is_dollar_off(coupon: dict) -> bool:
    return (coupon.get("discount_type") or "").lower() == "off"


def deal_label(coupon: dict) -> str:
    """'$5 off' for a dollar-off offer, otherwise the price, e.g. '$7.99'."""
    price = (coupon.get("price") or "").strip()
    if not is_dollar_off(coupon):
        return price
    amount = price.replace("$", "").strip()
    try:
        value = float(amount)
        amount = f"{value:g}" if value == int(value) else f"{value:.2f}"
    except ValueError:
        pass
    return f"${amount} off"
