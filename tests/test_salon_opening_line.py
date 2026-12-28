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
        line = g.opening_line(CITY, {"NE/omaha": CITY}, [NATIONAL])
        self.assertNotIn("$5", line)
        self.assertIn("no live local coupon anywhere in Nebraska", line)

    def test_nearest_fixed_coupon(self):
        line = g.opening_line(CITY, {"NE/omaha": CITY, "AZ/chandler": OTHER}, [NATIONAL, AZ])
        self.assertIn("$7.99 at Great Clips The Park in Chandler, AZ", line)
        self.assertIn("miles away", line)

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
