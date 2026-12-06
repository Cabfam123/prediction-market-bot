"""Read-only access to Kalshi's public market data. No account, no key, no orders."""
import json
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://api.elections.kalshi.com/trade-api/v2"
HEADERS = {
    "Accept": "application/json",
    "User-Agent": "prediction-market-bot/1 (paper-trading research; github.com/Cabfam123/prediction-market-bot)",
}


class KalshiError(Exception):
    pass


def get(path, params=None, retries=4):
    url = BASE + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = ""
            try:
                body = e.read().decode("utf-8", errors="replace")[:300]
            except Exception:
                pass
            last = f"HTTP {e.code}: {body}"
            if e.code in (429, 500, 502, 503, 504):
                time.sleep(2 * (attempt + 1))
                continue
            raise KalshiError(f"{url} -> {last}")
        except Exception as e:  # network hiccup
            last = repr(e)
            time.sleep(2 * (attempt + 1))
    raise KalshiError(f"{url} -> {last}")


def paged(path, key, params, max_pages=40):
    out, cursor = [], None
    for _ in range(max_pages):
        p = dict(params)
        if cursor:
            p["cursor"] = cursor
        data = get(path, p)
        out.extend(data.get(key) or [])
        cursor = data.get("cursor")
        if not cursor:
            break
        time.sleep(0.12)
    return out


def scan(path, key, params, keep, max_pages=300):
    """Page through a list, keeping only items where keep(item) is true.
    Returns (kept, scanned_count, finished)."""
    kept, scanned, cursor = [], 0, None
    for _ in range(max_pages):
        p = dict(params)
        if cursor:
            p["cursor"] = cursor
        data = get(path, p)
        items = data.get(key) or []
        scanned += len(items)
        kept.extend(i for i in items if keep(i))
        cursor = data.get("cursor")
        if not cursor:
            return kept, scanned, True
        time.sleep(0.1)
    return kept, scanned, False


def market(ticker):
    return get(f"/markets/{ticker}")["market"]


def event(ticker):
    data = get(f"/events/{ticker}")
    return data.get("event", data)


def series(ticker):
    data = get(f"/series/{ticker}")
    return data.get("series", data)


def orderbook(ticker):
    data = get(f"/markets/{ticker}/orderbook")
    return data.get("orderbook_fp") or data.get("orderbook") or {}


def dollars(x):
    if x is None or x == "":
        return None
    try:
        return float(x)
    except (TypeError, ValueError):
        return None
