"""Checks that the free data keys (FRED, EIA) work, by asking each service one
small question. It never prints, logs or saves the keys themselves: only
"ok", "missing" or the kind of error. Read-only; it doesn't touch any bet.
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request

from .store import DATA, iso, log, parse_time, read_json, write_json

PATH = os.path.join(DATA, "keys_check.json")
RECHECK_HOURS = 6


def _ask(url):
    req = urllib.request.Request(url, headers={"User-Agent": "prediction-market-bot/1 (paper-trading research)"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _check(name, key, url, looks_right):
    if not key:
        return "missing"
    try:
        return "ok" if looks_right(_ask(url)) else "unexpected answer"
    except urllib.error.HTTPError as e:
        return f"refused (HTTP {e.code})"  # never str(e): it could carry the address with the key
    except Exception as e:
        return f"error ({type(e).__name__})"


def run(now):
    last = read_json(PATH, {})
    when = parse_time(last.get("checked_at"))
    if when and last.get("fred") == "ok" and last.get("eia") == "ok" \
            and (now - when).total_seconds() < RECHECK_HOURS * 3600:
        return
    fred = os.environ.get("FRED_API_KEY", "").strip()
    eia = os.environ.get("EIA_API_KEY", "").strip()
    out = {
        "checked_at": iso(now),
        "fred": _check("FRED", fred, "https://api.stlouisfed.org/fred/series?" + urllib.parse.urlencode(
            {"series_id": "ICSA", "api_key": fred, "file_type": "json"}), lambda d: bool(d.get("seriess"))),
        "eia": _check("EIA", eia, "https://api.eia.gov/v2/?" + urllib.parse.urlencode({"api_key": eia}),
                      lambda d: bool(d.get("response"))),
    }
    write_json(PATH, out)
    log(f"keys check: FRED {out['fred']}, EIA {out['eia']}")
