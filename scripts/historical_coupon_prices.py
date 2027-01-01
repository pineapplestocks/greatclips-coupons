
"""Dated coupon statistics from data/state_history_stats.json.

These are historical fixed-price coupon amounts, not regular salon menu prices.
"""
import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load() -> dict:
    data = json.loads((ROOT / "data" / "state_history_stats.json").read_text(encoding="utf-8"))
    start_raw, end_raw = [x.strip() for x in data["period"].split(" to ")]
    start = datetime.strptime(start_raw, "%Y-%m-%d")
    end = datetime.strptime(end_raw, "%Y-%m-%d")
    b = data["benchmark"]
    fixed = b["fixed_only"]
    period = f"{start.strftime('%b')} {start.year} to {end.strftime('%b')} {end.year}"
    exact = (f"{start.strftime('%b')} {start.day}, {start.year} to "
             f"{end.strftime('%b')} {end.day}, {end.year}")
    money = lambda v: "$%.2f" % v
    median = money(fixed["median"])
    count = f"{fixed['count']:,}"
    return {
        "data": data, "period": period, "exact": exact,
        "median": median, "count": count,
        "lowest": money(fixed["lowest"]),
        "monthly_min": money(fixed["monthly_median_min"]),
        "monthly_max": money(fixed["monthly_median_max"]),
        "sentence": (f"Great Clips coupons we tracked from {period} had a median of "
                     f"{median} ({count} fixed-price offers)."),
        "texas": money(b["tx_median"]),
        "california": money(b["ca_median"]),
        "fixed": fixed,
    }
