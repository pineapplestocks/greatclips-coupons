
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import refresh_state_pages as s
import ensure_static_root_files as e


class January2027RefreshTests(unittest.TestCase):
    def test_state_title_uses_city_and_never_dollar_off(self):
        offer = {"state": "TX", "price_value": 9.99, "location_name": "Frontier Crossing",
                 "city": "Elgin", "scope": "local"}
        self.assertEqual(
            s.state_title("Texas", [offer], 2027),
            "Great Clips Coupons Texas 2027 - Live Coupons, Lowest $9.99 in Elgin",
        )
        self.assertNotIn("$", s.state_title("Arizona", [], 2027))

    def test_stats_card_disappears_and_returns(self):
        p = ROOT / "docs" / "arizona.html"
        text = p.read_text(encoding="utf-8")
        self.assertNotIn("lowest live AZ price", text)
        live = s.fix_lowest_stats(text, "AZ", 8.99)
        self.assertIn("$8.99</div><p class=\"text-slate-600\">lowest live AZ price", live)
        self.assertEqual(s.fix_lowest_stats(live, "AZ", 8.99), live)
        self.assertEqual(s.fix_lowest_stats(live, "AZ", None), text)

    def test_social_image_replacement_keeps_body_images(self):
        cdn = "https://example.ssl.cf1.rackcdn.com/uploads_production/promotion_images/a.jpg"
        text = (f'<meta property="og:image" content="{cdn}">'
                f'<meta name="twitter:image" content="{cdn}">'
                f'<img src="{cdn}">')
        out = e.fix_social_images(text)
        self.assertEqual(out.count('content="https://greatclipsdeal.com/logo.png"'), 2)
        self.assertIn(f'<img src="{cdn}">', out)


if __name__ == "__main__":
    unittest.main()
