
import base64
import json
import sys
import tempfile
import unittest
import urllib.error
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

import generate_website as website
import scrape_watchdog as watchdog
from scrape_freshness import stale_reason


def coupon(i, expiration, state="CA", price="$12.99", **extra):
    c = {
        "url": f"https://offers.greatclips.com/test{i}",
        "price": price,
        "state": state,
        "city": "Test",
        "address": "1 Main St",
        "location_name": "Test salon",
        "discount_type": "price",
        "country": "US",
        "expiration": expiration,
    }
    c.update(extra)
    return c


class HomepageTests(unittest.TestCase):
    def test_expiration_uses_calendar_days_and_unique_offers(self):
        now = datetime(2026, 12, 31, 16, 14)
        cs = [
            coupon(1, "12/31/2026"),
            coupon(2, "2027-01-01"),
            coupon(3, "01/07/2027"),
            coupon(4, "01/08/2027"),
            coupon(5, "12/30/2026"),
            coupon(6, None),
            coupon(7, "01/02/2027", state="AREA", address="", location_name="participating Phoenix area",
                   area_name="participating Phoenix", market="Phoenix"),
        ]
        cs.append({**cs[6], "from_market": True, "state": "AZ", "address": "2 Main St"})
        stats = website.compute_deal_stats(cs, now)
        self.assertEqual(stats["expiring_week_count"], 4)

    def test_singular_and_all_states(self):
        now = datetime(2027, 1, 1, 8)
        cs = [
            coupon(1, "01/02/2027", "CA", "$9.99", last_verified="2027-01-01"),
            coupon(2, "01/20/2027", "CA"),
            coupon(3, "01/20/2027", "TX"),
            coupon(4, "01/20/2027", "VA"),
            coupon(5, "01/20/2027", "NY"),
        ]
        stats = website.compute_deal_stats(cs, now)
        text = website.render_deal_report(stats, now)
        self.assertIn("1 of today's coupons gets you a haircut", text)
        self.assertIn("1 of today's coupons expires within the next seven days.", text)
        for state in ("California", "Texas", "Virginia", "New York"):
            self.assertIn(state, text)
        self.assertIn("1 offer was re-verified", text)

        cs[1]["price"] = "$8.99"
        cs[1]["expiration"] = "01/03/2027"
        text = website.render_deal_report(website.compute_deal_stats(cs, now), now)
        self.assertIn("2 of today's coupons get you a haircut", text)
        self.assertIn("2 of today's coupons expire within the next seven days.", text)

    def test_duration_comes_from_data_or_is_omitted(self):
        self.assertIn("18 days", website.historical_duration_sentence())
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(website, "SCRIPT_DIR", tmp):
            self.assertEqual(website.historical_duration_sentence(), "")
            path = Path(tmp) / "data"
            path.mkdir()
            (path / "state_history_stats.json").write_text(json.dumps({
                "period": "2025-12-30 to 2026-07-06",
                "benchmark": {"fixed_only": {"median_life_days": None, "life_sample": 0}},
            }))
            self.assertEqual(website.historical_duration_sentence(), "")

    def test_social_images_are_self_hosted(self):
        import re
        home = (ROOT / "docs" / "index.html").read_text()
        for key in ("og:image", "twitter:image"):
            self.assertRegex(home, re.escape(key) + r'" content="https://greatclipsdeal\.com/')
        for path in (ROOT / "docs").rglob("*.html"):
            for tag in re.findall(r"<meta\b[^>]*>", path.read_text(errors="replace"), re.I):
                m = re.search(r"""(?:property|name)=["'](?:og:image|twitter:image)((?::url|:secure_url)?)["']""", tag, re.I)
                if m:
                    content = re.search(r"""content=["']([^"']+)["']""", tag, re.I)
                    if content:
                        self.assertTrue(content.group(1).startswith("https://greatclipsdeal.com/"),
                                        f"{path}: {tag}")


class FakeGitHub:
    def __init__(self, age_hours=1):
        self.now = datetime(2027, 1, 1, 20, 0, tzinfo=timezone.utc)
        self.set_age(age_hours)
        self.issues = []
        self.calls = []
        self.active = False
        self.label = True
        self.fail_dispatch = False

    def set_age(self, hours):
        self.scraped = self.now - timedelta(hours=hours)

    @property
    def writes(self):
        return [c for c in self.calls if c[0] != "GET"]

    def request(self, method, path, body=None):
        self.calls.append((method, path, body))
        stamp = self.scraped.isoformat().replace("+00:00", "Z")
        success = {"run_number": 1, "status": "completed", "conclusion": "success",
                   "updated_at": stamp, "html_url": "https://github.com/example/run/1"}
        if method == "GET":
            if path.startswith("actions/workflows/scrape.yml/runs"):
                runs = [success]
                if self.active and "status=success" not in path:
                    runs = [{"status": "in_progress", "html_url": "https://github.com/example/run/2"}]
                return {"workflow_runs": runs}
            if path.startswith("contents/"):
                from scrape_freshness import PHOENIX
                local = self.scraped.astimezone(PHOENIX).replace(tzinfo=None).isoformat()
                raw = json.dumps({"scraped_at": local}).encode()
                return {"content": base64.b64encode(raw).decode()}
            if path.startswith("issues?"):
                return [i for i in self.issues if i["state"] == "open"]
            if path == "labels/stale-scrape":
                if not self.label:
                    raise urllib.error.HTTPError(path, 404, "not found", {}, None)
                return {"name": "stale-scrape"}
        if path == "labels" and method == "POST":
            self.label = True
            return body
        if path.endswith("/dispatches"):
            if self.fail_dispatch:
                raise RuntimeError("dispatch failed")
            return None
        if path == "issues" and method == "POST":
            issue = {**body, "number": len(self.issues) + 1, "state": "open"}
            self.issues.append(issue)
            return issue
        if path.endswith("/comments"):
            return {}
        if method == "PATCH" and path.startswith("issues/"):
            issue = self.issues[int(path.split("/")[1]) - 1]
            issue.update(body)
            return issue
        raise AssertionError((method, path))

    def run(self, **kw):
        with mock.patch("builtins.print"):
            return watchdog.run(self, "owner/repo", now=self.now, **kw)


class WatchdogTests(unittest.TestCase):
    def test_boundary_and_fresh(self):
        gh = FakeGitHub(12)
        gh.run()
        self.assertEqual(gh.writes, [])
        self.assertIsNotNone(stale_reason(None, gh.now))

    def test_stale_dispatch_update_and_close(self):
        gh = FakeGitHub(13)
        gh.label = False
        gh.run()
        self.assertEqual(sum(c[1].endswith("/dispatches") for c in gh.writes), 1)
        self.assertEqual(gh.issues[0]["labels"], ["stale-scrape"])
        self.assertTrue(gh.label)
        gh.active = True
        gh.run()
        self.assertEqual(len(gh.issues), 1)
        self.assertEqual(sum(c[1].endswith("/dispatches") for c in gh.writes), 1)
        gh.active = False
        gh.set_age(0)
        gh.run()
        self.assertEqual(gh.issues[0]["state"], "closed")

    def test_dry_run_and_dispatch_failure(self):
        gh = FakeGitHub(1)
        gh.run(simulate_stale=True)
        self.assertEqual(gh.writes, [])
        gh = FakeGitHub(20)
        gh.fail_dispatch = True
        with self.assertRaises(RuntimeError):
            gh.run()
        self.assertEqual(len(gh.issues), 1)

    def test_published_feed_stale_even_if_run_recent(self):
        gh = FakeGitHub(1)
        original = gh.request

        def request(method, path, body=None):
            if path.startswith("contents/"):
                old = (gh.now - timedelta(hours=14)).isoformat()
                return {"content": base64.b64encode(json.dumps({"scraped_at": old}).encode()).decode()}
            return original(method, path, body)

        gh.request = request
        gh.run()
        self.assertEqual(len(gh.issues), 1)


class BufferTests(unittest.TestCase):
    def setUp(self):
        try:
            import twitter_poster
        except ImportError as exc:
            self.skipTest(str(exc))
        self.tp = twitter_poster

    def test_expired_and_invalid_coupons_are_excluded(self):
        today = self.tp.phoenix_today()
        yesterday = (today - timedelta(days=1)).strftime("%m/%d/%Y")
        cs = [
            coupon(1, yesterday),
            coupon(2, today.strftime("%m/%d/%Y")),
            coupon(3, None),
            coupon(4, "not a date"),
        ]
        selected = self.tp.select_coupons(cs, {"posted": []}, 10)
        self.assertEqual({c["url"] for c in selected}, {cs[1]["url"], cs[2]["url"]})

    def test_stale_data_skips_all_posts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "coupons.json"
            published = root / "docs" / "data" / "coupons.json"
            published.parent.mkdir(parents=True)
            fresh = datetime.now(timezone.utc).isoformat()
            old = (datetime.now(timezone.utc) - timedelta(hours=13)).isoformat()
            with mock.patch.multiple(self.tp, ROOT_DIR=root, COUPONS_FILE=source):
                source.write_text(json.dumps({"scraped_at": fresh}))
                published.write_text(json.dumps({"scraped_at": fresh}))
                self.assertIsNone(self.tp.current_data_stale_reason())
                published.write_text(json.dumps({"scraped_at": old}))
                self.assertIsNotNone(self.tp.current_data_stale_reason())
                source.write_text(json.dumps({"scraped_at": old}))
                args = SimpleNamespace(max_posts=1, dry_run=False)
                with mock.patch.object(self.tp, "parse_args", return_value=args), \
                     mock.patch.object(self.tp, "post_to_buffer") as buffer, \
                     mock.patch.object(self.tp, "post_tweet") as tweet, \
                     mock.patch.object(self.tp, "save_json") as save, \
                     mock.patch("builtins.print"):
                    self.assertEqual(self.tp.main(), 0)
                    buffer.assert_not_called()
                    tweet.assert_not_called()
                    save.assert_not_called()


if __name__ == "__main__":
    unittest.main()
