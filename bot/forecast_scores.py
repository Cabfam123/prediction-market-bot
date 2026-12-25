"""Scores every research forecast, not just the ones that became bets.

Each research run gives a chance for every market it looks at, and the bot
records it in data/decisions.jsonl along with the market's midpoint at that
moment. Most never become bets. Once their markets settle, this module checks
whether the bot's chance or the market's was closer to what happened.

It only READS the bot's ledgers and Kalshi's public results. It never changes
which markets are chosen, how chances are made, or whether a bet is placed,
so it does not touch the 150-bet test (SUCCESS-RULES.md, rule 10).

Outcomes are cached in data/forecast_results.json (results only, no prices).
The scores themselves go into scoreboard.json/.md, which research is told not
to open, and into the dashboard data, which is not saved in the repository.
"""
import glob
import json
import os
import time

from . import kalshi
from .store import DATA, DECISIONS, EVENT_CACHE, FORECASTS, log, parse_time, read_json, read_jsonl, iso, write_json

RESULTS = os.path.join(DATA, "forecast_results.json")
FINAL = {"finalized", "settled"}
MAX_LOOKUPS = 700          # per run, so the hourly run stays quick
TIME_BUDGET_S = 300
GAP_BUCKETS = [(0, 15, "Under 15 points"), (15, 30, "15 to 30 points"), (30, 101, "Over 30 points")]


def gap_bucket(points):
    for lo, hi, label in GAP_BUCKETS:
        if lo <= points < hi:
            return label
    return GAP_BUCKETS[-1][2]


def _forecasts():
    """One row per (research run, market) with a probability, in time order."""
    rows = []
    for d in read_jsonl(DECISIONS):
        if d.get("dry_run") or not d.get("market_ticker") or "prob_yes" not in d:
            continue
        p = d.get("prob_yes_used", d.get("prob_yes"))
        if p is None:
            continue
        rows.append({"t": d.get("t", ""), "file": d.get("forecast_file", ""), "event": d.get("event_ticker", ""),
                     "market": d["market_ticker"], "p": float(p), "mid": d.get("market_midpoint_yes"),
                     "version": d.get("bot_version")})
    rows.sort(key=lambda r: (r["file"], r["t"]))
    return rows


def update_results(now):
    """Look up outcomes for forecast markets that might have settled."""
    cache = read_json(RESULTS, {})
    tickers = []
    seen = set()
    for r in _forecasts():
        t = r["market"]
        if t in seen:
            continue
        seen.add(t)
        c = cache.get(t) or {}
        if c.get("final"):
            continue
        close = parse_time(c.get("close_time"))
        if close and close > now:
            continue  # not due yet; check again after it closes
        tickers.append(t)
    started, looked = time.time(), 0
    for t in tickers:
        if looked >= MAX_LOOKUPS or time.time() - started > TIME_BUDGET_S:
            break
        looked += 1
        try:
            m = kalshi.market(t)
        except kalshi.KalshiError as e:
            log(f"forecast scores: could not check {t}: {str(e)[:150]}")
            continue
        status = m.get("status")
        result = (m.get("result") or "").lower()
        entry = {"status": status, "checked_at": iso(now),
                 "close_time": m.get("close_time") or m.get("expected_expiration_time")}
        if status in FINAL:
            entry.update({"final": True, "result": result if result in ("yes", "no") else "void",
                          "settled_seen_at": iso(now), "title": (m.get("title") or "")[:200],
                          "yes_means": (m.get("yes_sub_title") or "")[:120],
                          "rules": (m.get("rules_primary") or "")[:600]})
        cache[t] = entry
        time.sleep(0.08)
    # Fill in question and rules on markets that settled before these were kept (review packet only).
    backfill = [t for t, c in cache.items() if c.get("final") and "title" not in c][:150]
    for t in backfill:
        if time.time() - started > TIME_BUDGET_S:
            break
        try:
            m = kalshi.market(t)
        except kalshi.KalshiError:
            continue
        cache[t].update({"title": (m.get("title") or "")[:200], "yes_means": (m.get("yes_sub_title") or "")[:120],
                         "rules": (m.get("rules_primary") or "")[:600]})
        time.sleep(0.08)
    write_json(RESULTS, cache)
    if tickers:
        log(f"forecast scores: checked {looked} of {len(tickers)} markets due")
    return cache


def _score(rows):
    """Average error (Brier) for bot and market on rows that have a market price."""
    priced = [r for r in rows if r["mid"] is not None]
    out = {"forecasts": len(rows), "events": len({r["event"] for r in rows}), "priced": len(priced),
           "priced_events": len({r["event"] for r in priced})}
    if rows:
        out["error_bot_all"] = round(sum((r["p"] - r["y"]) ** 2 for r in rows) / len(rows), 4)
    if priced:
        out["error_bot"] = round(sum((r["p"] - r["y"]) ** 2 for r in priced) / len(priced), 4)
        out["error_market"] = round(sum((r["mid"] - r["y"]) ** 2 for r in priced) / len(priced), 4)
        closer = sum(1 for r in priced if abs(r["p"] - r["y"]) < abs(r["mid"] - r["y"]))
        ties = sum(1 for r in priced if abs(r["p"] - r["y"]) == abs(r["mid"] - r["y"]))
        out["bot_closer_pct"] = round(100 * closer / len(priced), 1)
        out["ties"] = ties
    return out


def forecast_details():
    """(forecast file, market) -> what research wrote: confidence, reasoning, sources."""
    out = {}
    for path in glob.glob(os.path.join(FORECASTS, "*.json")):
        try:
            with open(path, encoding="utf-8") as f:
                doc = json.load(f)
        except (OSError, ValueError):
            continue
        if doc.get("dry_run"):
            continue
        name = os.path.basename(path)
        for item in doc.get("forecasts") or []:
            out[(name, item.get("market_ticker"))] = {
                "confidence": (item.get("confidence") or "unlabelled").lower(),
                "reasoning": str(item.get("reasoning", ""))[:700],
                "sources": (item.get("key_sources") or [])[:5],
                "made_at": doc.get("made_at"),
            }
    return out


BANDS = [(i / 10, (i + 1) / 10) for i in range(10)]


def track_record(scored, details):
    """How the bot's own chances turned out. Needs no market prices.
    Saved only (scoreboard.json/.md, which research must not open); nothing uses it."""
    rows = []
    for i, (lo, hi) in enumerate(BANDS):
        rs = [r for r in scored if lo <= r["p"] < hi or (hi == 1.0 and r["p"] == 1.0)]
        if rs:
            rows.append({"dimension": "chance", "group": f"{int(lo * 100)}-{int(hi * 100)}%", "order": i,
                         "forecasts": len(rs), "events": len({r["event"] for r in rs}),
                         "avg_bot_chance_pct": round(100 * sum(r["p"] for r in rs) / len(rs), 1),
                         "happened_pct": round(100 * sum(r["y"] for r in rs) / len(rs), 1)})

    def leaning(rs):
        # Turn each forecast toward the side the bot favoured: how sure it was vs how often it was right.
        q = [max(r["p"], 1 - r["p"]) for r in rs]
        right = [1.0 if (r["p"] >= 0.5) == (r["y"] == 1.0) else 0.0 for r in rs]
        return {"forecasts": len(rs), "events": len({r["event"] for r in rs}),
                "avg_sure_pct": round(100 * sum(q) / len(q), 1), "right_pct": round(100 * sum(right) / len(right), 1)}

    cats = {}
    for r in scored:
        cats.setdefault(r["category"], []).append(r)
    for i, (c, rs) in enumerate(sorted(cats.items(), key=lambda kv: -len(kv[1]))):
        rows.append({"dimension": "category", "group": c, "order": i, **leaning(rs)})
    labels = {}
    for r in scored:
        lab = (details.get((r["file"], r["market"])) or {}).get("confidence", "unlabelled")
        labels.setdefault(lab, []).append(r)
    for i, lab in enumerate(["high", "medium", "low", "unlabelled"]):
        if lab in labels:
            rows.append({"dimension": "confidence", "group": lab, "order": i, **leaning(labels[lab])})
    return rows


def build(now, version):
    """Returns (summary dict, table rows) for the scoreboard and dashboard."""
    cache = read_json(RESULTS, {})
    events = read_json(EVENT_CACHE, {})
    rows = [r for r in _forecasts() if r["version"] == version]
    first_file = {}
    for r in rows:
        first_file.setdefault(r["event"], r["file"])
    scored, waiting, void = [], 0, 0
    for r in rows:
        r["repeat"] = r["file"] != first_file[r["event"]]
        c = cache.get(r["market"]) or {}
        res = c.get("result") if c.get("final") else None
        if res in ("yes", "no"):
            r["y"] = 1.0 if res == "yes" else 0.0
            info = events.get(r["event"]) or {}
            r["category"] = (info.get("category") if isinstance(info, dict) else None) or "Other"
            if r["mid"] is not None:
                r["gap"] = gap_bucket(100 * abs(r["p"] - r["mid"]))
            scored.append(r)
        elif res == "void":
            void += 1
        else:
            waiting += 1

    table = []

    def add(dimension, group, rs, order):
        if not rs:
            return
        s = _score(rs)
        table.append({"dimension": dimension, "group": group, "order": order, **s})

    add("overall", "All forecasts", scored, 0)
    cats = sorted({r["category"] for r in scored})
    for i, c in enumerate(sorted(cats, key=lambda c: -sum(1 for r in scored if r["category"] == c))):
        add("category", c, [r for r in scored if r["category"] == c], i)
    for i, (_, _, label) in enumerate(GAP_BUCKETS):
        add("gap", label, [r for r in scored if r.get("gap") == label], i)
    add("look", "First look at the event", [r for r in scored if not r["repeat"]], 0)
    add("look", "Repeat look (event seen on an earlier day)", [r for r in scored if r["repeat"]], 1)

    overall = _score(scored)
    summary = {
        "forecasts_total": len(rows), "forecasts_scored": len(scored), "forecasts_waiting": waiting,
        "forecasts_void": void, "forecast_events_scored": overall.get("events", 0),
        "forecasts_priced_scored": overall.get("priced", 0),
        "forecast_error_bot": overall.get("error_bot"), "forecast_error_market": overall.get("error_market"),
        "forecast_bot_closer_pct": overall.get("bot_closer_pct"),
    }
    try:
        summary["track_record"] = track_record(scored, forecast_details())
    except Exception as e:  # saving the track record must never stop scoring
        log(f"forecast scores: track record failed: {e!r}")
    return summary, table


def run(now):
    update_results(now)
