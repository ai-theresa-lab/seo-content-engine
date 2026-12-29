"""Minimal Ahrefs API v3 client with a unit counter and an optional budget.

Key: env AHREFS_API_KEY, else the file named by AHREFS_API_KEY_FILE, else ~/.config/ahrefs/api_key.
Never put the key in site.yaml or the repo.

  python tools/blog-pipeline/ahrefs.py usage     plan, units used/limit (free)
"""
import json
import os
import pathlib
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://api.ahrefs.com/v3"
UNITS = {"used": 0, "budget": None}


class BudgetSpent(Exception):
    pass


def key():
    k = os.environ.get("AHREFS_API_KEY")
    f = pathlib.Path(os.environ.get("AHREFS_API_KEY_FILE") or "~/.config/ahrefs/api_key").expanduser()
    if not k and f.exists():
        k = f.read_text().strip()
    if not k:
        raise SystemExit(f"No Ahrefs key: set AHREFS_API_KEY or AHREFS_API_KEY_FILE (default {f})")
    return k


def has_key():
    try:
        return bool(key())
    except SystemExit:
        return False


def get(path, **params):
    """GET an endpoint; list params are joined with commas. Raises BudgetSpent once the budget is used up
    (checked before each call, so the last call may overshoot it)."""
    if UNITS["budget"] is not None and UNITS["used"] >= UNITS["budget"]:
        raise BudgetSpent(f"Ahrefs budget of {UNITS['budget']} units spent")
    q = {k: ",".join(v) if isinstance(v, (list, tuple)) else v for k, v in params.items() if v is not None}
    req = urllib.request.Request(f"{BASE}{path}?{urllib.parse.urlencode(q)}",
                                 headers={"Authorization": f"Bearer {key()}", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            UNITS["used"] += int(float(r.headers.get("x-api-units-cost-total-actual") or 0))
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise SystemExit(f"Ahrefs HTTP {e.code} on {path}: {e.read().decode()[:500]}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["usage"]:
        print(json.dumps(get("/subscription-info/limits-and-usage"), indent=2))
    else:
        sys.exit(__doc__)
