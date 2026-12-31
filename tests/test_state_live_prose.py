
import json
import re
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import refresh_state_pages as s


class StateLiveProseTests(unittest.TestCase):
    def setUp(self):
        self.offer = {"state": "TX", "price_value": 9.99, "location_name": "Frontier Crossing",
                      "city": "Elgin", "scope": "local"}
        self.page = (
            '<html><head><script type="application/ld+json">'
            '{"@type":"Answer","text":"Great Clips haircuts in Texas typically cost $15-19 without a coupon. '
            'With coupons, save money."}</script></head><body>'
            '<p>Regular haircut prices in Texas typically range from $15-18, slightly lower than the national average. '
            'With our coupons, you can get haircuts for as low as $9.99 at any Texas location.</p>'
            '<h3>How much is a haircut at Great Clips in Texas?</h3>'
            '<p>Regular prices at Texas Great Clips locations typically range from $15-$21 for an adult haircut. '
            'With our coupons, you can pay as little as $9.99!</p>'
            '<p>Most coupons work at any Great Clips location in Texas. Just show the coupon at checkout!</p>'
            '</body></html>'
        )

    def schema(self, text):
        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', text, re.S)
        return json.loads(m.group(1))["text"]

    def test_live_price_names_salon_and_city(self):
        text = s.clean_prose(self.page, "Texas", [self.offer])
        sentence = "The lowest live Texas coupon right now is $9.99 at Frontier Crossing in Elgin."
        self.assertEqual(self.schema(text), sentence)
        self.assertIn("<p><!--gc-live-price-->" + sentence, text)
        self.assertNotIn("typically range", text)
        self.assertNotIn("national average", text)
        self.assertNotIn("any Texas location", text)
        self.assertNotIn("any Great Clips location", text)
        self.assertEqual(s.clean_prose(text, "Texas", [self.offer]), text)

    def test_removes_and_restores_price_as_board_changes(self):
        live = s.clean_prose(self.page, "Texas", [self.offer])
        empty = s.clean_prose(live, "Texas", [])
        self.assertNotIn("$9.99", empty)
        self.assertIn("<p data-gc-price-empty><!--gc-live-price--><!--/gc-live-price--></p>", empty)
        self.assertEqual(self.schema(empty), s.FAQ_FALLBACK)
        self.assertIn("<!--gc-live-price-faq-->" + s.FAQ_FALLBACK, empty)
        self.assertEqual(s.clean_prose(empty, "Texas", []), empty)
        other = dict(self.offer, price_value=8.99, location_name="Main Street", city="Austin")
        again = s.clean_prose(empty, "Texas", [other])
        self.assertIn("$8.99 at Main Street in Austin.", again)
        self.assertNotIn("data-gc-price-empty>", again)
        self.assertEqual(s.clean_prose(empty, "Texas", [self.offer]).count("$9.99"), 3)

    def test_dollar_off_is_not_a_fixed_price(self):
        discount = {"state": "TX", "price": "$5 off", "price_value": None, "scope": "national",
                    "city": "Austin", "is_dollar_off": True}
        self.assertEqual(s.state_fixed([discount], "TX"), [])

    def test_published_state_and_city_pages_have_no_old_claims(self):
        paths = []
        for base in (ROOT / "docs", ROOT / "pages"):
            paths += [base / f"{slug}.html" for slug in s.CODES if (base / f"{slug}.html").exists()]
            paths += list((base / "cities").glob("*.html"))
        bad = re.compile(
            r"typically range from \$|typically cost \$|national average|"
            r"at any [A-Z][a-z]+ location|Visit any Great Clips in|"
            r"as low as \$\d+(?:\.\d+)? off|can pay as little as|"
            r"customers coupons|reduce your wait time|check wait times",
            re.I,
        )
        for path in paths:
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertIsNone(bad.search(path.read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
