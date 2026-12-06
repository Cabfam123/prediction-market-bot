"""Connection test: can GitHub's computers read Kalshi's public market data?

Read-only. No account, no API key, no orders. Writes what it finds to
test-results/ so Claude can read the answer.
"""
import json
import os
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone

BASE = "https://api.elections.kalshi.com/trade-api/v2"
HEADERS = {
    "Accept": "application/json",
    "User-Agent": "prediction-market-bot/0.1 (paper-trading research; github.com/Cabfam123/prediction-market-bot)",
}
OUT_DIR = "test-results"


def get(path, params=None):
    url = BASE + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    started = time.time()
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = resp.read().decode("utf-8")
            return {"url": url, "status": resp.status, "seconds": round(time.time() - started, 2),
                    "data": json.loads(body), "error": None}
    except urllib.error.HTTPError as e:
        try:
            detail = e.read().decode("utf-8")[:1000]
        except Exception:
            detail = ""
        return {"url": url, "status": e.code, "seconds": round(time.time() - started, 2),
                "data": None, "error": f"HTTP {e.code}: {detail}"}
    except Exception as e:  # blocked network, DNS failure, timeout
        return {"url": url, "status": None, "seconds": round(time.time() - started, 2),
                "data": None, "error": repr(e)}


def meta(r):
    return {k: r[k] for k in ("url", "status", "seconds", "error")}


def num(m, keys):
    for k in keys:
        v = m.get(k)
        if v is None or v == "":
            continue
        try:
            return float(v)
        except (TypeError, ValueError):
            continue
    return 0.0


def parse_time(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except Exception:
        return None


def main():
    now = datetime.now(timezone.utc)
    horizon = now + timedelta(days=30)
    report = {"ran_at_utc": now.isoformat(), "checks": {}}
    lines = [f"Kalshi connection test - {now:%Y-%m-%d %H:%M} UTC", ""]

    # 1. Basic market list
    r = get("/markets", {"status": "open", "limit": 100})
    markets = (r["data"] or {}).get("markets", []) if r["data"] else []
    report["checks"]["markets"] = meta(r)
    report["checks"]["markets"]["count_returned"] = len(markets)
    if markets:
        report["checks"]["markets"]["first_market_keys"] = sorted(markets[0].keys())
    ok1 = r["status"] == 200 and len(markets) > 0
    lines.append(f"1. Open markets list: {'OK' if ok1 else 'FAILED'} (status {r['status']}, {len(markets)} returned, {r['seconds']}s)")
    if r["error"]:
        lines.append(f"   error: {r['error'][:300]}")

    # 2. Events with nested markets, paged, to see categories and scale
    categories = Counter()
    cats_30d = Counter()
    events_seen = 0
    markets_30d = 0
    sample_event = None
    best_market = None
    best_volume = -1.0
    cursor = None
    pages = 0
    ev_meta = None
    for _ in range(10):
        params = {"status": "open", "limit": 200, "with_nested_markets": "true"}
        if cursor:
            params["cursor"] = cursor
        r = get("/events", params)
        if ev_meta is None:
            ev_meta = meta(r)
        if r["status"] != 200 or not r["data"]:
            ev_meta = meta(r)
            break
        pages += 1
        evs = r["data"].get("events", [])
        if evs and "first_event_keys" not in report:
            report["first_event_keys"] = sorted(evs[0].keys())
        for ev in evs:
            events_seen += 1
            cat = ev.get("category") or "(none)"
            categories[cat] += 1
            for m in ev.get("markets", []) or []:
                ct = parse_time(m.get("close_time"))
                if ct and ct <= horizon:
                    markets_30d += 1
                    cats_30d[cat] += 1
                if cat != "Sports" and not str(m.get("ticker", "")).startswith("KXMVE"):
                    vol = num(m, ("volume_24h", "volume_24h_fp", "volume", "volume_fp"))
                    if vol > best_volume:
                        best_volume = vol
                        best_market = m
                        sample_event = ev
        cursor = r["data"].get("cursor")
        if not cursor:
            break
        time.sleep(0.25)
    report["checks"]["events"] = ev_meta
    report["events_scan"] = {
        "pages": pages,
        "events_seen": events_seen,
        "categories": categories.most_common(),
        "markets_closing_within_30d": markets_30d,
        "markets_closing_within_30d_by_category": cats_30d.most_common(),
    }
    ok2 = pages > 0
    lines.append(f"2. Events scan: {'OK' if ok2 else 'FAILED'} ({pages} pages, {events_seen} open events, {markets_30d} markets closing within 30 days)")
    if categories:
        lines.append("   categories: " + ", ".join(f"{c} {n}" for c, n in categories.most_common(15)))

    # 3. Series (fee information) and 4. order book for the busiest non-sports market
    if sample_event is not None:
        ev_copy = dict(sample_event)
        ev_copy["markets"] = (sample_event.get("markets") or [])[:3]
        report["sample_event"] = ev_copy
        report["sample_market"] = best_market
        series_ticker = sample_event.get("series_ticker")
        if series_ticker:
            r = get(f"/series/{series_ticker}")
            report["checks"]["series"] = meta(r)
            report["sample_series"] = r["data"]
            lines.append(f"3. Series info ({series_ticker}): {'OK' if r['status'] == 200 else 'FAILED'} (status {r['status']})")
        if best_market is not None:
            t = best_market.get("ticker")
            r = get(f"/markets/{t}/orderbook")
            report["checks"]["orderbook"] = meta(r)
            report["sample_orderbook"] = r["data"]
            lines.append(f"4. Order book ({t}): {'OK' if r['status'] == 200 else 'FAILED'} (status {r['status']})")

    # 5. A settled market, to see how results are reported
    r = get("/markets", {"status": "settled", "limit": 5})
    settled = (r["data"] or {}).get("markets", []) if r["data"] else []
    report["checks"]["settled"] = meta(r)
    if settled:
        report["sample_settled_market"] = settled[0]
    lines.append(f"5. Settled markets: {'OK' if r['status'] == 200 and settled else 'FAILED'} (status {r['status']}, {len(settled)} returned)")

    lines.append("")
    lines.append("VERDICT: " + ("GitHub can read Kalshi data." if ok1 and ok2 else "GitHub could NOT read Kalshi data - see errors above."))

    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, "kalshi_test.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, default=str)
    with open(os.path.join(OUT_DIR, "kalshi_test.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        os.makedirs(OUT_DIR, exist_ok=True)
        with open(os.path.join(OUT_DIR, "kalshi_test.txt"), "w", encoding="utf-8") as f:
            f.write("TEST CRASHED\n" + traceback.format_exc())
        print(traceback.format_exc())
