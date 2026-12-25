"""Prepares the weekly review packet: settled events with what research said
about them and what actually happened. It holds NO market prices, so the
weekly review (REVIEW-INSTRUCTIONS.md) can only learn lessons about method.

Saved as data/scoreboard.review_packet.json. Research is told not to open
data/scoreboard.* files, and nothing in the bot reads the review's output, so
this changes no decision (SUCCESS-RULES.md, rule 10).
"""
import os

from .forecast_scores import RESULTS, forecast_details
from .store import BETS, DATA, DECISIONS, EVENT_CACHE, SETTLEMENTS, iso, read_json, read_jsonl, write_json

PACKET = os.path.join(DATA, "scoreboard.review_packet.json")
POSTMORTEMS = os.path.join(DATA, "scoreboard.postmortems.jsonl")
MAX_EVENTS = 20
MAX_MARKETS_PER_EVENT = 8


def run(now):
    results = read_json(RESULTS, {})
    events = read_json(EVENT_CACHE, {})
    reviewed = {p.get("event_ticker") for p in read_jsonl(POSTMORTEMS)}
    details = forecast_details()
    bets = {b["event_ticker"]: b for b in read_jsonl(BETS)}
    settled = {s["bet_id"]: s for s in read_jsonl(SETTLEMENTS)}

    # Every real forecast, grouped by event, keeping the latest research run's view of each market.
    by_event = {}
    for d in read_jsonl(DECISIONS):
        if d.get("dry_run") or not d.get("market_ticker") or "prob_yes" not in d:
            continue
        ev = by_event.setdefault(d["event_ticker"], {})
        prev = ev.get(d["market_ticker"])
        if prev is None or d.get("forecast_file", "") > prev.get("forecast_file", ""):
            ev[d["market_ticker"]] = d

    candidates = []
    for et, markets in by_event.items():
        if et in reviewed:
            continue
        outcomes = {t: results.get(t) or {} for t in markets}
        if not all(o.get("final") for o in outcomes.values()):
            continue  # wait until every forecast market in the event has settled
        rows, err = [], 0.0
        for t, d in markets.items():
            o = outcomes[t]
            if o.get("result") not in ("yes", "no"):
                continue
            y = 1.0 if o["result"] == "yes" else 0.0
            p = float(d.get("prob_yes_used", d.get("prob_yes")))
            err += (p - y) ** 2
            det = details.get((d.get("forecast_file"), t)) or {}
            rows.append({
                "market_ticker": t, "question": o.get("title", ""), "yes_means": o.get("yes_means", ""),
                "rules": o.get("rules", ""), "bot_chance_yes_pct": round(100 * p, 1),
                "confidence": det.get("confidence"), "outcome": o["result"].upper(),
                "reasoning": det.get("reasoning", ""), "sources": det.get("sources", []),
                "researched_at": det.get("made_at"), "_err": (p - y) ** 2,
            })
        if not rows:
            continue
        rows.sort(key=lambda r: -r["_err"])
        for r in rows:
            r.pop("_err")
        info = events.get(et) or {}
        bet = bets.get(et)
        bet_note = None
        if bet:
            s = settled.get(bet["id"])
            bet_note = {"market_ticker": bet["market_ticker"], "side": bet["side"].upper(),
                        "result": ("won" if s and s.get("won") else "lost") if s and s.get("counts") else "void or open"}
        candidates.append({
            "event_ticker": et, "title": info.get("title", "") if isinstance(info, dict) else "",
            "category": info.get("category", "") if isinstance(info, dict) else "",
            "was_bet_on": bet_note, "markets_forecast": len(rows),
            "average_error": round(err / len(rows), 4), "markets": rows[:MAX_MARKETS_PER_EVENT],
        })

    # Bets first, then the biggest misses, so the review spends its time where it matters.
    candidates.sort(key=lambda e: (e["was_bet_on"] is None, -e["average_error"]))
    packet = {
        "built_at": iso(now),
        "note": ("Settled events for the weekly review. No market prices on purpose: judge the method, "
                 "not the result. Errors are the bot's own (0 = perfect, 1 = completely wrong)."),
        "events_waiting": len(candidates),
        "events": candidates[:MAX_EVENTS],
    }
    write_json(PACKET, packet)
