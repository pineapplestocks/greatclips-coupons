"""Month rollover: everything month-dependent follows the clock, faked to 2027-01-01."""
import re
import sys
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import generate_monthly_pages as gmp  # noqa: E402
import generate_website as gw  # noqa: E402
import generate_local_pages as glp  # noqa: E402
import update_coupon_codes_page as ucc  # noqa: E402
import update_sitemap as us  # noqa: E402

JAN1 = datetime(2027, 1, 1, 0, 5)
DEC28 = datetime(2026, 12, 28, 9, 0)
NOINDEX = re.compile(r'<meta name="robots" content="noindex', re.I)


def robots_noindex(month, year, now):
    html, _ = gmp.generate_monthly_page(month, year, {}, now)
    return bool(NOINDEX.search(html))


class MonthRollover(unittest.TestCase):
    def test_monthly_window_on_jan1(self):
        self.assertTrue(robots_noindex(12, 2026, JAN1), "December 2026 must be noindex once past")
        self.assertFalse(robots_noindex(1, 2027, JAN1))
        self.assertFalse(robots_noindex(2, 2027, JAN1))
        self.assertFalse(robots_noindex(5, 2027, JAN1))   # horizon = 4 months ahead
        self.assertTrue(robots_noindex(6, 2027, JAN1))

    def test_monthly_window_today(self):
        self.assertFalse(robots_noindex(12, 2026, DEC28))
        self.assertFalse(robots_noindex(1, 2027, DEC28))
        self.assertTrue(robots_noindex(11, 2026, DEC28))

    def test_previous_year_still_generated(self):
        # Needed so december-2026.html is rewritten with noindex on Jan 1.
        self.assertTrue(gmp.month_page_exists(2026, JAN1))

    def test_sitemap_months(self):
        self.assertEqual(us.sitemap_month_slugs(JAN1), ["january-2027", "february-2027"])
        self.assertEqual(us.sitemap_month_slugs(DEC28), ["december-2026", "january-2027"])

    def test_homepage_month_links(self):
        html = gw.render_browse_links(JAN1)
        self.assertIn('href="/january-2027"', html)
        self.assertIn('href="/february-2027"', html)
        self.assertNotIn('href="/december-2026"', html)

    def test_coupon_codes_title(self):
        page, _ = ucc.build(JAN1)
        self.assertIn("Live Great Clips coupons for January 2027", page)
        self.assertNotIn("Working discount codes", page)
        self.assertIn("<title>Great Clips Coupon Codes (Updated January 2027)</title>", page)
        self.assertNotIn("December 2026)", page)

    def test_salon_title_year_rolls(self):
        cities, metros = glp.markets.build_all()
        city = cities["NJ/freehold"]
        metro = metros[city["metro_key"]]
        for day, year in ((JAN1, "2027"), (DEC28, "2026")):
            page = glp.build_city_page(city, metro, cities, glp.load_stats(), day.strftime("%Y-%m-%d"))
            self.assertIn(f"Haircut Deals ({year})", page)

    def test_coupon_codes_rules(self):
        page, _ = ucc.build(DEC28)
        self.assertNotIn("Get This Code", page)
        self.assertNotIn("14 days", page)
        self.assertNotIn("$5 haircut", page.replace("not a $5 haircut", ""))


if __name__ == "__main__":
    unittest.main()
