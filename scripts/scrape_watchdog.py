#!/usr/bin/env python3
"""Detect stale coupon data, dispatch a new scrape, and manage a GitHub alert."""
import argparse
import base64
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scrape_freshness import MAX_AGE, parse_timestamp, stale_reason

LABEL = "stale-scrape"
SCRAPE = "scrape.yml"
ACTIVE = {"queued", "in_progress", "waiting", "pending", "requested"}


class GitHub:
    def __init__(self):
        self.repo = os.environ["GITHUB_REPOSITORY"]
        self.token = os.environ["GITHUB_TOKEN"]
        self.base = os.environ.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")

    def request(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(
            f"{self.base}/repos/{self.repo}/{path.lstrip('/')}",
            data=data,
            method=method,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "greatclipsdeal-scrape-watchdog",
                "Content-Type": "application/json",
            },
        )
        with urllib.request.urlopen(req, timeout=30) as response:
            raw = response.read()
            return json.loads(raw) if raw else None


def open_issues(gh):
    issues = []
    page = 1
    while True:
        batch = gh.request("GET", f"issues?state=open&labels={LABEL}&per_page=100&page={page}")
        issues.extend(i for i in batch if "pull_request" not in i)
        if len(batch) < 100:
            return sorted(issues, key=lambda i: i["number"])
        page += 1


def published_feed(gh, branch):
    try:
        result = gh.request(
            "GET", "contents/docs/data/coupons.json?ref=" + urllib.parse.quote(branch, safe="")
        )
        return json.loads(base64.b64decode(result["content"]).decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return {}
        raise
    except (ValueError, KeyError):
        return {}


def ensure_label(gh):
    try:
        gh.request("GET", f"labels/{LABEL}")
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise
        try:
            gh.request("POST", "labels", {
                "name": LABEL,
                "color": "d73a4a",
                "description": "Coupon scraping is more than 12 hours behind",
            })
        except urllib.error.HTTPError as create_exc:
            if create_exc.code != 422:
                raise


def run(gh, repo, branch="main", now=None, dry_run=False, simulate_stale=False):
    now = now or datetime.now(timezone.utc)
    if simulate_stale:
        dry_run = True

    recent = gh.request(
        "GET", f"actions/workflows/{SCRAPE}/runs?branch={urllib.parse.quote(branch, safe='')}&per_page=100"
    ).get("workflow_runs", [])
    successes = gh.request(
        "GET",
        f"actions/workflows/{SCRAPE}/runs?branch={urllib.parse.quote(branch, safe='')}"
        "&status=success&per_page=1",
    ).get("workflow_runs", [])
    feed = published_feed(gh, branch)
    issues = open_issues(gh)

    last = successes[0] if successes else None
    reasons = []
    feed_reason = stale_reason(feed.get("scraped_at"), now)
    if feed_reason:
        reasons.append("Published coupon feed: " + feed_reason)
    if not last:
        reasons.append("No successful Scrape Great Clips Coupons run was found.")
    else:
        finished = parse_timestamp(last.get("updated_at") or last.get("created_at"))
        if finished is None or now - finished > MAX_AGE:
            reasons.append(
                f"Last successful scrape run (#{last.get('run_number', '?')}) finished at "
                f"{last.get('updated_at') or last.get('created_at')}: {last.get('html_url', '')}"
            )
    if simulate_stale:
        reasons.append("Simulated stale data for a dry run.")

    print(f"Published scraped_at: {feed.get('scraped_at')}")
    if last:
        print(f"Last successful scrape: {last.get('html_url')} ({last.get('updated_at')})")
    print(f"Open {LABEL} issues: {len(issues)}")

    checked = now.strftime("%Y-%m-%d %H:%M UTC")
    if not reasons:
        print("Coupon data is fresh. No scrape needed.")
        for issue in issues:
            if dry_run:
                print(f"[dry run] Would close issue #{issue['number']}.")
                continue
            gh.request("POST", f"issues/{issue['number']}/comments", {
                "body": f"Scraping has recovered. Last successful run: "
                        f"{last.get('html_url', '')}. Checked {checked}. Closing this issue."
            })
            gh.request("PATCH", f"issues/{issue['number']}", {
                "state": "closed", "state_reason": "completed"
            })
            print(f"Closed issue #{issue['number']}.")
        return 0

    print("Stale coupon data:")
    for reason in reasons:
        print(" - " + reason)

    active = [r for r in recent if r.get("status") in ACTIVE]
    dispatch_error = None
    if active:
        action = f"A scrape is already queued or running: {active[0].get('html_url', '')}. No additional scrape was started."
    elif dry_run:
        action = "[dry run] Would dispatch Scrape Great Clips Coupons."
    else:
        try:
            gh.request("POST", f"actions/workflows/{SCRAPE}/dispatches", {"ref": branch})
            action = f"Started a new Scrape Great Clips Coupons run at {checked}."
        except Exception as exc:
            dispatch_error = exc
            action = f"Could not start the scrape workflow: {exc}"
    print(action)

    owner = repo.split("/")[0]
    body = (
        f"@{owner} Coupon data on greatclipsdeal.com is stale (threshold: 12 hours).\n\n"
        + "\n".join(f"- {reason}" for reason in reasons)
        + f"\n\n{action}\n\nLast checked: {checked}. "
          "This issue closes automatically after a successful scrape restores fresh data."
    )
    if dry_run:
        if issues:
            print(f"[dry run] Would update issue #{issues[0]['number']}.")
        else:
            print(f"[dry run] Would open a GitHub issue labeled {LABEL}.")
        return 0

    if issues:
        gh.request("PATCH", f"issues/{issues[0]['number']}", {"body": body})
        print(f"Updated issue #{issues[0]['number']}.")
    else:
        ensure_label(gh)
        created = gh.request("POST", "issues", {
            "title": "Coupon data is stale: scraping is more than 12 hours behind",
            "body": body,
            "labels": [LABEL],
        })
        print(f"Opened issue #{created['number']}: {created.get('html_url', '')}")
    if dispatch_error:
        raise dispatch_error
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--simulate-stale", action="store_true",
                        help="Simulate stale data without dispatching or changing issues")
    args = parser.parse_args()
    gh = GitHub()
    return run(
        gh, gh.repo,
        branch=os.environ.get("DEFAULT_BRANCH", "main"),
        dry_run=args.dry_run,
        simulate_stale=args.simulate_stale,
    )


if __name__ == "__main__":
    sys.exit(main())
