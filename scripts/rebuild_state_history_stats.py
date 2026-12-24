#!/usr/bin/env python3
"""Rebuild data/state_history_stats.json from git history (2025-12-30..2026-07-06).

Excludes dollar-off discounts from haircut-price statistics. Because the pre-July
2026 scraper did not store an "off" label (it wrote "$5 off" directly as "$5.00"),
whole-dollar .00 amounts ($3.00, $5.00, $6.00, $7.00, $10.00) are excluded alongside
any offer flagged by national_offer.is_dollar_off().

Also stores a benchmark block so scripts/generate_price_data_study.py renders the
Past Six-Month Benchmark section and FAQ from computed data rather than hardcoded text.
"""
from __future__ import annotations

import json
import re
import statistics
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = REPO_ROOT / "data" / "state_history_stats.json"
PERIOD_START = "2025-12-30"
PERIOD_END = "2026-07-06"
CANADIAN = {"AB", "BC", "MB", "NB", "NL", "NS", "ON", "PE", "QC", "SK"}
NON_STATE = {"AREA", "US", "USA", "NONE", "UNKNOWN", ""}

sys.path.insert(0, str(REPO_ROOT / "scripts"))
import national_offer  # noqa: E402


def _parse_exp(raw: object):
    if not raw or str(raw).upper() == "N/A":
        return None
    for fmt in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(raw).strip(), fmt).date()
        except ValueError:
            pass
    return None


def _load_unique_coupons() -> list[dict]:
    log = subprocess.check_output(
        ["git", "log", "--reverse", "--format=%H %cs", "--", "data/coupons.json"],
        cwd=REPO_ROOT,
        text=True,
    ).splitlines()
    window = [
        (line.split()[0], line.split()[1])
        for line in log
        if PERIOD_START <= line.split()[1] <= PERIOD_END
    ]
    proc = subprocess.Popen(
        ["git", "cat-file", "--batch"],
        cwd=REPO_ROOT,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    query = "".join(f"{sha}:data/coupons.json\n" for sha, _ in window).encode()
    raw_out, _ = proc.communicate(query)

    pos = 0
    unique: dict[str, dict] = {}
    for _sha, cdate in window:
        nl = raw_out.index(b"\n", pos)
        hdr = raw_out[pos:nl].decode()
        pos = nl + 1
        if hdr.endswith("missing"):
            continue
        size = int(hdr.split()[2])
        body = raw_out[pos : pos + size]
        pos += size + 1
        try:
            data = json.loads(body)
        except Exception:
            continue
        items = data if isinstance(data, list) else data.get("coupons", [])
        for c in items:
            if not isinstance(c, dict):
                continue
            url = (c.get("url") or "").strip()
            key = url or (
                f"{c.get('state','')}|{c.get('city','')}|"
                f"{c.get('price','')}|{c.get('expiration','')}"
            )
            if key not in unique:
                unique[key] = {**c, "_first_seen": cdate}
    return list(unique.values())


def _is_excluded_dollar_off(c: dict, val: float) -> bool:
    if national_offer.is_dollar_off(c):
        return True
    blob = " ".join(str(c.get(k) or "") for k in ("price", "deal_label", "offer_type", "discount"))
    if re.search(r"\boff\b|\bsave\s+\$", blob, re.I):
        return True
    # Pre-July 2026 scraper did not record an "off" flag; whole-dollar .00 entries
    # ($3.00, $5.00, $6.00, $7.00, $10.00) represent dollar-off discounts rather
    # than fixed-price .99 haircut coupons.
    if val.is_integer():
        return True
    return False


def _summarize(recs: list[dict]) -> dict:
    nums = [r["_val"] for r in recs]
    under6 = sum(1 for x in nums if x < 6.0)
    top = Counter(f"${x:.2f}" for x in nums).most_common(3)
    by_month: dict[str, list[float]] = defaultdict(list)
    lives: list[int] = []
    for r in recs:
        by_month[r["_first_seen"][:7]].append(r["_val"])
        ed = _parse_exp(r.get("expiration"))
        if ed is not None:
            fs = datetime.strptime(r["_first_seen"], "%Y-%m-%d").date()
            delta = (ed - fs).days
            if 0 <= delta <= 365:
                lives.append(delta)
    monthly_medians = {
        m: round(float(statistics.median(v)), 2)
        for m, v in sorted(by_month.items())
        if "2026-01" <= m <= "2026-07"
    }
    return {
        "count": len(nums),
        "lowest": round(min(nums), 2) if nums else None,
        "median": round(float(statistics.median(nums)), 2) if nums else None,
        "under_6_count": under6,
        "under_6_pct": round(100.0 * under6 / len(nums), 1) if nums else 0.0,
        "top_prices": [{"price": p, "count": cnt} for p, cnt in top],
        "monthly_median_min": min(monthly_medians.values()) if monthly_medians else None,
        "monthly_median_max": max(monthly_medians.values()) if monthly_medians else None,
        "median_life_days": round(float(statistics.median(lives)), 1) if lives else None,
        "life_sample": len(lives),
    }


def rebuild() -> dict:
    all_recs = _load_unique_coupons()
    priced_all: list[dict] = []
    fixed_only: list[dict] = []
    excluded_counts: Counter[str] = Counter()
    by_state: dict[str, list[float]] = defaultdict(list)

    for c in all_recs:
        ps = str(c.get("price") or "").strip()
        m = re.match(r"^\$?(\d+(?:\.\d{1,2})?)$", ps)
        if not m:
            continue
        val = float(m.group(1))
        if val <= 0 or val >= 999:
            continue
        rec = {**c, "_val": val}
        priced_all.append(rec)
        if _is_excluded_dollar_off(c, val):
            excluded_counts[f"${val:.2f}"] += 1
            continue
        fixed_only.append(rec)
        st = (c.get("state") or "").strip().upper()
        if len(st) == 2 and st not in CANADIAN and st not in NON_STATE:
            by_state[st].append(val)

    states_out: dict[str, dict] = {}
    for st in sorted(by_state.keys()):
        vals = by_state[st]
        states_out[st] = {
            "unique_coupons": len(vals),
            "median_price": round(float(statistics.median(vals)), 2),
            "lowest_price": round(min(vals), 2),
        }

    # High-volume states (>= 20 fixed-price coupons) for range summary
    hv = {st: info for st, info in states_out.items() if info["unique_coupons"] >= 20}
    hv_min = min(hv.items(), key=lambda kv: kv[1]["median_price"]) if hv else None
    hv_max = max(hv.items(), key=lambda kv: kv[1]["median_price"]) if hv else None

    payload = {
        "period": f"{PERIOD_START} to {PERIOD_END}",
        "methodology_note": (
            "Fixed-price haircut coupons only. Excludes dollar-off discounts and legacy "
            "whole-dollar .00 amounts (pre-July 2026 scraper did not preserve an 'off' flag)."
        ),
        "excluded_dollar_off_total": sum(excluded_counts.values()),
        "excluded_by_amount": dict(sorted(excluded_counts.items(), key=lambda kv: float(kv[0].replace("$", "")))),
        "benchmark": {
            "fixed_only": _summarize(fixed_only),
            "before_excluding_dollar_off": _summarize(priced_all),
            "tx_median": states_out.get("TX", {}).get("median_price"),
            "ca_median": states_out.get("CA", {}).get("median_price"),
            "high_vol_min_state": hv_min[0] if hv_min else None,
            "high_vol_min_median": hv_min[1]["median_price"] if hv_min else None,
            "high_vol_max_state": hv_max[0] if hv_max else None,
            "high_vol_max_median": hv_max[1]["median_price"] if hv_max else None,
        },
        "states": states_out,
    }
    OUT_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


if __name__ == "__main__":
    p = rebuild()
    print(f"Wrote {OUT_PATH.relative_to(REPO_ROOT)}: {len(p['states'])} US states, excluded={p['excluded_dollar_off_total']} {p['excluded_by_amount']}")
    print("BEFORE:", json.dumps(p["benchmark"]["before_excluding_dollar_off"]))
    print("AFTER :", json.dumps(p["benchmark"]["fixed_only"]))
    print("TX/CA :", p["benchmark"]["tx_median"], "/", p["benchmark"]["ca_median"], "| HV range:", p["benchmark"]["high_vol_min_state"], p["benchmark"]["high_vol_min_median"], "to", p["benchmark"]["high_vol_max_state"], p["benchmark"]["high_vol_max_median"])
