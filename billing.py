"""Remaining API credit, estimated.

Anthropic shows the remaining prepaid balance only on the Console's Billing page; there is no
API for it. So the balance is estimated as

    starting credit (config.json "credit") - costs since that date

where the costs come from
  - the Admin API cost report (organization-wide, as billed; needs ANTHROPIC_ADMIN_KEY), or
  - otherwise the illustrator's own run logs (only the illustrator's usage, at list prices).

After buying credits, update "credit" in config.json (new amount and date).
"""
import datetime
import glob
import json
import os
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))


def _since(config):
    c = config.get("credit") or {}
    return float(c.get("amount_usd", 0)), datetime.date.fromisoformat(c.get("since", "1970-01-01"))


def spent_from_logs(since, results_dir=None):
    """Sum of logged run costs since the date (demo runs excluded)."""
    results_dir = results_dir or os.path.join(HERE, "results")
    total = 0.0
    cutoff = datetime.datetime.combine(since, datetime.time())
    for path in glob.glob(os.path.join(results_dir, "**", "*.run.json"), recursive=True):
        if os.sep + "attempts" + os.sep in path:
            continue
        folder = os.path.dirname(path)
        if os.path.exists(os.path.join(folder, "demo.txt")):
            continue
        if datetime.datetime.fromtimestamp(os.path.getmtime(path)) < cutoff:
            continue
        try:
            with open(path, encoding="utf-8") as f:
                total += float(json.load(f).get("cost_usd", 0))
        except (OSError, ValueError):
            continue
    return total


def spent_from_admin_api(since, admin_key, base_url=None, timeout=20):
    """Organization-wide cost since the date, in USD, from GET /v1/organizations/cost_report.
    Amounts are decimal strings in cents; daily buckets; paginated."""
    base_url = base_url or os.environ.get("ANTHROPIC_ADMIN_BASE_URL", "https://api.anthropic.com")
    end = datetime.datetime.now(datetime.timezone.utc).date() + datetime.timedelta(days=1)
    start = since
    cents = 0.0
    while start < end:                      # at most 31 daily buckets per request
        stop = min(end, start + datetime.timedelta(days=31))
        page = None
        while True:
            q = {"starting_at": f"{start.isoformat()}T00:00:00Z", "ending_at": f"{stop.isoformat()}T00:00:00Z",
                 "limit": 31}
            if page:
                q["page"] = page
            req = urllib.request.Request(f"{base_url}/v1/organizations/cost_report?{urllib.parse.urlencode(q)}",
                                         headers={"x-api-key": admin_key, "anthropic-version": "2023-06-01",
                                                  "User-Agent": "MathIllustrator/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.load(r)
            for bucket in data.get("data", []):
                for res in bucket.get("results", []):
                    if str(res.get("currency", "USD")).upper() == "USD":
                        cents += float(res.get("amount", 0) or 0)
            if data.get("has_more") and data.get("next_page"):
                page = data["next_page"]
            else:
                break
        start = stop
    return cents / 100.0


def balance(config, admin_key=None, results_dir=None, spent_override=None):
    """{"balance", "spent", "amount", "since", "source"} or None if no credit is configured."""
    amount, since = _since(config)
    if amount <= 0:
        return None
    source, spent = "logs", None
    if admin_key:
        try:
            spent, source = spent_from_admin_api(since, admin_key), "admin"
        except Exception:                   # noqa: BLE001 - fall back to the logs, never break the page
            spent = None
    if spent is None and spent_override is not None:      # the hosted app: from the figures' index
        spent, source = float(spent_override), "logs"
    if spent is None:
        spent, source = spent_from_logs(since, results_dir), "logs"
    return {"balance": amount - spent, "spent": spent, "amount": amount, "since": since.isoformat(), "source": source}
