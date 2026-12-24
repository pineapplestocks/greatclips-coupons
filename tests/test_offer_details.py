import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import offer_details  # noqa: E402


def page(description, terms):
    return (
        '<div style="display:none">This offer has ended</div>'
        f'<div id="description">{description}</div>'
        f'<div id="terms_and_conditions">{terms}</div>'
    )


class OfferDetailsTest(unittest.TestCase):
    def test_month_name_expiry(self):
        self.assertEqual(offer_details.parse_expiry("Taxes may apply. Expires Dec 25, 2026."), "12/25/2026")
        self.assertEqual(offer_details.parse_expiry("Offer expires Jan 8, 2027."), "01/08/2027")
        self.assertEqual(offer_details.parse_expiry("Offer expires 1/8/2027."), "01/08/2027")
        self.assertIsNone(offer_details.parse_expiry("Code must be used within 14 days of initial code generation."))

    def test_single_salon_with_at_in_name(self):
        facts = offer_details.facts_from_html(page(
            "Get a great haircut for $5.99 at Great Clips The Shops at Levelland at 409 E Hwy 114 in Levelland.",
            "Valid at Great Clips The Shops at Levelland at 409 E Hwy 114 in Levelland, TX. Expires Dec 11, 2026.",
        ))
        self.assertEqual(facts["scope"], "salon")
        self.assertEqual(facts["location_name"], "The Shops at Levelland")
        self.assertEqual(facts["address"], "409 E Hwy 114")
        self.assertEqual(facts["city"], "Levelland")
        self.assertEqual(facts["state"], "TX")
        self.assertEqual(facts["expiration"], "12/11/2026")
        self.assertEqual(facts["discount_type"], "price")

    def test_dollar_off_nationwide(self):
        facts = offer_details.facts_from_html(page(
            "Get a great haircut for $5.00 off only at participating US area Great Clips salons.",
            "Valid only at participating US Great Clips salons.",
        ))
        self.assertEqual(facts["discount_type"], "off")
        self.assertEqual(facts["scope"], "national")
        coupon = {"price": "$5.00", "discount_type": "off"}
        self.assertEqual(offer_details.deal_label(coupon), "$5 off")
        self.assertEqual(offer_details.deal_label({"price": "$7.99"}), "$7.99")

    def test_canadian_dollar_off(self):
        facts = offer_details.facts_from_html(page(
            "Get a great haircut for $3.00 off at Great Clips South Edmonton Commons at 9820 22 Ave NW in Edmonton.",
            "Valid at Great Clips South Edmonton Commons at 9820 22 Ave NW in Edmonton, AB. Expires Dec 25, 2026.",
        ))
        self.assertEqual(facts["country"], "CA")
        self.assertEqual(facts["discount_type"], "off")


if __name__ == "__main__":
    unittest.main()
