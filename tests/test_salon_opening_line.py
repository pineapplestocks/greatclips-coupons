import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import generate_local_pages as g  # noqa: E402

CITY = {"key": "NE/omaha", "city": "Omaha", "state": "NE", "state_name": "Nebraska",
        "slug": "omaha", "lat": 41.26, "lng": -96.01, "metro_key": "NE/omaha", "salons": []}
OTHER = {"key": "AZ/chandler", "city": "Chandler", "state": "AZ", "state_name": "Arizona",
         "slug": "chandler", "lat": 33.30, "lng": -111.84, "metro_key": "AZ/phoenix", "salons": []}
NATIONAL = {"scope": "national", "price": "$5.00", "discount_type": "off", "deal_label": "$5 off", "state": "AREA"}
AZ = {"scope": "salon", "price": "$7.99", "state": "AZ", "location_name": "The Park",
      "city_keys": ["AZ/chandler"], "expiration": "12/31/2026"}


class OpeningLine(unittest.TestCase):
    def test_dollar_off_never_a_price(self):
        line = g.opening_line(CITY, {"NE/omaha": CITY}, [NATIONAL], NATIONAL)
        self.assertNotIn("$5 haircut", line)
        self.assertNotIn("$5.00", line)
        self.assertIn("dollar-off discount, not a haircut price", line)
        self.assertIn("No live local coupon is posted for Omaha right now.", line)
        self.assertTrue(line.startswith("A nationwide $5 off Great Clips offer is running now; it is a dollar-off discount"))

    def test_nearest_fixed_coupon(self):
        line = g.opening_line(CITY, {"NE/omaha": CITY, "AZ/chandler": OTHER}, [NATIONAL, AZ], NATIONAL)
        # Chandler is far from Omaha (> 50 mi): mentioned briefly, not led with.
        self.assertIn("nearest live fixed-price coupon is in Chandler, AZ", line)
        self.assertNotIn("$7.99", line)
        self.assertTrue(line.startswith("A nationwide $5 off"))

    def test_far_line_uses_state_history_with_period(self):
        stats = {"period": "2025-12-30 to 2026-07-06", "states": {"NE": {"lowest_price": 8.99}}}
        line = g.opening_line(CITY, {"NE/omaha": CITY, "AZ/chandler": OTHER}, [NATIONAL, AZ], NATIONAL, stats)
        self.assertIn("Tracked Nebraska fixed-price coupons ran as low as $8.99 (Dec 30, 2025 to Jul 6, 2026).", line)

    def test_near_coupon_still_named(self):
        near = dict(OTHER, key="NE/lincoln", city="Lincoln", state="NE", state_name="Nebraska", lat=40.81, lng=-96.70)
        az = dict(AZ, state="NE", city_keys=["NE/lincoln"])
        line = g.opening_line(CITY, {"NE/omaha": CITY, "NE/lincoln": near}, [NATIONAL, az], NATIONAL, {})
        self.assertIn("$7.99 at Great Clips The Park in Lincoln, NE", line)

    def test_local_coupon(self):
        line = g.opening_line(OTHER, {"AZ/chandler": OTHER}, [AZ])
        self.assertTrue(line.startswith("Live coupon in Chandler: a $7.99 haircut"))
        self.assertIn("expires Dec 31, 2026", line)

    def test_allowlist_loaded(self):
        data = json.loads((ROOT / "data/salon_indexable_allowlist.json").read_text())
        self.assertGreaterEqual(len(data["urls"]), 100)
        self.assertIn("UT/st-george", g.INDEX_ALLOWLIST)


if __name__ == "__main__":
    unittest.main()
