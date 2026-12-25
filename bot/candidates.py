"""Builds data/candidates.json: the list of markets the research step may look at.

On purpose this file contains NO prices, bids, offers or volumes (rule 8: the
bot writes its own probability before it sees the market price).
"""
import os
from datetime import timedelta

from . import kalshi
from .config import (CANDIDATE_LOOKAHEAD_EVENTS, CANDIDATE_MAX_DAYS, CANDIDATE_MIN_HOURS,
                     CANDIDATE_REFRESH_HOURS, DROP_DEAD_EVENTS, EXCLUDED_CATEGORIES, MAX_CANDIDATE_EVENTS,
                     MAX_MARKET_PAGES, MAX_MARKETS_PER_EVENT, MIN_MARKET_VOLUME, VERSION)
from .info import Info
from .store import (BETS, CANDIDATES, CANDIDATES_INDEX, STATE, iso, log, parse_time, read_json,
                    read_jsonl, write_json)


def settle_time(m):
    return parse_time(m.get("expected_expiration_time")) or parse_time(m.get("close_time"))


def _clip(text, n):
    text = (text or "").strip()
    return text if len(text) <= n else text[: n - 3] + "..."


LIST_FORMAT = 4  # bump to force a rebuild after changing how the list is made


def two_sided(m):
    """True when someone is bidding on both YES and NO, so a price exists to bet against.
    Used only to drop dead events; the price itself never goes on the list (rule 8)."""
    def bid(side):
        d = kalshi.dollars(m.get(f"{side}_bid_dollars"))
        if d is None and m.get(f"{side}_bid") is not None:
            try:
                d = float(m.get(f"{side}_bid")) / 100.0
            except (TypeError, ValueError):
                d = None
        return d or 0.0
    return bid("yes") > 0 and bid("no") > 0


def maybe_build(now):
    state = read_json(STATE, {})
    last = parse_time(state.get("candidates_built_at"))
    fresh = last and now - last < timedelta(hours=CANDIDATE_REFRESH_HOURS)
    if fresh and os.path.exists(CANDIDATES_INDEX) and state.get("candidates_format") == LIST_FORMAT:
        return
    build(now)
    state = read_json(STATE, {})
    state["candidates_built_at"] = iso(now)
    state["candidates_format"] = LIST_FORMAT
    write_json(STATE, state)


def build(now):
    min_ts = int((now + timedelta(hours=CANDIDATE_MIN_HOURS)).timestamp())
    max_ts = int((now + timedelta(days=CANDIDATE_MAX_DAYS)).timestamp())
    latest = now + timedelta(days=CANDIDATE_MAX_DAYS)
    bet_events = {b["event_ticker"] for b in read_jsonl(BETS)}

    def keep(m):
        if m.get("status") != "active" or m.get("market_type") != "binary":
            return False
        if m.get("mve_collection_ticker") or str(m.get("ticker", "")).startswith("KXMVE"):
            return False
        st = settle_time(m)
        if not st or st > latest:
            return False
        if (kalshi.dollars(m.get("volume_fp")) or 0) < MIN_MARKET_VOLUME:
            return False
        occurred = parse_time(m.get("occurrence_datetime"))
        if occurred and occurred < now:
            return False  # the event already happened: outcome known, market one-sided
        return m.get("event_ticker") not in bet_events

    markets, scanned, finished = kalshi.scan("/markets", "markets", {
        "limit": 1000, "min_close_ts": min_ts, "max_close_ts": max_ts, "mve_filter": "exclude",
    }, keep, max_pages=MAX_MARKET_PAGES)
    if not finished:
        log(f"candidates: WARNING stopped after {MAX_MARKET_PAGES} pages; some markets were not scanned")

    by_event = {}
    for m in markets:
        by_event.setdefault(m["event_ticker"], []).append(m)
    dead = [e for e, ms in by_event.items() if not any(two_sided(m) for m in ms)]
    if DROP_DEAD_EVENTS:
        for e in dead:
            by_event.pop(e, None)
        log(f"candidates: dropped {len(dead)} dead events (nobody buying or selling on one side)")
    else:
        log(f"candidates: {len(dead)} of {len(by_event)} eligible events look dead (version 2 would drop them)")

    # Look at the soonest-settling events, sort them into categories, then
    # take one event from each category in turn so the list stays varied.
    order = sorted(by_event, key=lambda e: min(settle_time(m) for m in by_event[e]))
    info = Info()
    buckets, skipped_cat = {}, 0
    for et in order[:CANDIDATE_LOOKAHEAD_EVENTS]:
        try:
            ev = info.event(et)
        except kalshi.KalshiError as e:
            log(f"candidates: could not load event {et}: {e}")
            continue
        if ev.get("category") in EXCLUDED_CATEGORIES:
            skipped_cat += 1
            continue
        buckets.setdefault(ev.get("category") or "Other", []).append((et, ev))
    chosen = []
    while len(chosen) < MAX_CANDIDATE_EVENTS and any(buckets.values()):
        for cat in sorted(buckets):
            if buckets[cat] and len(chosen) < MAX_CANDIDATE_EVENTS:
                chosen.append(buckets[cat].pop(0))
    chosen.sort(key=lambda x: min(settle_time(m) for m in by_event[x[0]]))

    events_out = []
    for et, ev in chosen:
        ms = sorted(by_event[et], key=lambda m: m.get("ticker", ""))[:MAX_MARKETS_PER_EVENT]
        events_out.append({
            "event_ticker": et,
            "event_title": ev.get("title", ""),
            "event_sub_title": ev.get("sub_title", ""),
            "category": ev.get("category", ""),
            "mutually_exclusive": ev.get("mutually_exclusive", False),
            "settlement_sources": ev.get("settlement_sources", []),
            "markets": [{
                # Whitelisted, price-free fields only.
                "market_ticker": m.get("ticker"),
                "title": m.get("title", ""),
                "yes_means": m.get("yes_sub_title", ""),
                "no_means": m.get("no_sub_title", ""),
                "rules_primary": _clip(m.get("rules_primary"), 1500),
                "rules_secondary": _clip(m.get("rules_secondary"), 1500),
                "close_time": m.get("close_time"),
                "expected_settlement_time": m.get("expected_expiration_time"),
            } for m in ms],
        })
    info.save()
    write_json(CANDIDATES, {
        "generated_at": iso(now),
        "bot_version": VERSION,
        "note": "No prices on purpose (SUCCESS-RULES.md rule 8). Do not look up market odds.",
        "event_count": len(events_out),
        "events": events_out,
    })
    lines = [f"# Research candidates - {iso(now)}", "",
             "One line per event: category | event ticker | title | markets | expected settlement (UTC).",
             "Full rules for each market are in data/candidates.json. No prices here on purpose (rule 8).", ""]
    for e in events_out:
        settles = min((m["expected_settlement_time"] or m["close_time"] or "") for m in e["markets"])[:16]
        lines.append(f"- {e['category']} | {e['event_ticker']} | {e['event_title']} "
                     f"{('- ' + e['event_sub_title']) if e['event_sub_title'] else ''}| "
                     f"{len(e['markets'])} | {settles}")
    with open(CANDIDATES_INDEX, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    log(f"candidates: scanned {scanned} markets ({'complete' if finished else 'INCOMPLETE'}), "
        f"{len(by_event)} eligible events, {skipped_cat} sports skipped among the first "
        f"{CANDIDATE_LOOKAHEAD_EVENTS}, {len(events_out)} written")
