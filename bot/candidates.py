"""Builds data/candidates.json: the list of markets the research step may look at.

On purpose this file contains NO prices, bids, offers or volumes (rule 8: the
bot writes its own probability before it sees the market price).
"""
from datetime import timedelta

from . import kalshi
from .config import (CANDIDATE_MAX_DAYS, CANDIDATE_MIN_HOURS, CANDIDATE_REFRESH_HOURS,
                     EXCLUDED_CATEGORIES, MAX_CANDIDATE_EVENTS, MAX_MARKETS_PER_EVENT,
                     MIN_MARKET_VOLUME, VERSION)
from .info import Info
from .store import (BETS, CANDIDATES, STATE, iso, log, parse_time, read_json, read_jsonl,
                    write_json)


def settle_time(m):
    return parse_time(m.get("expected_expiration_time")) or parse_time(m.get("close_time"))


def _clip(text, n):
    text = (text or "").strip()
    return text if len(text) <= n else text[: n - 3] + "..."


def maybe_build(now):
    state = read_json(STATE, {})
    last = parse_time(state.get("candidates_built_at"))
    if last and now - last < timedelta(hours=CANDIDATE_REFRESH_HOURS):
        return
    build(now)
    state = read_json(STATE, {})
    state["candidates_built_at"] = iso(now)
    write_json(STATE, state)


def build(now):
    min_ts = int((now + timedelta(hours=CANDIDATE_MIN_HOURS)).timestamp())
    max_ts = int((now + timedelta(days=CANDIDATE_MAX_DAYS)).timestamp())
    max_pages = 120
    markets = kalshi.paged("/markets", "markets", {
        "limit": 1000, "min_close_ts": min_ts, "max_close_ts": max_ts, "mve_filter": "exclude",
    }, max_pages=max_pages)
    if len(markets) >= max_pages * 1000:
        log(f"candidates: WARNING hit the {max_pages}-page limit; some markets were not scanned")
    latest = now + timedelta(days=CANDIDATE_MAX_DAYS)
    bet_events = {b["event_ticker"] for b in read_jsonl(BETS)}

    by_event = {}
    for m in markets:
        if m.get("status") != "active" or m.get("market_type") != "binary":
            continue
        if m.get("mve_collection_ticker") or str(m.get("ticker", "")).startswith("KXMVE"):
            continue
        st = settle_time(m)
        if not st or st > latest:
            continue
        if (kalshi.dollars(m.get("volume_fp")) or 0) < MIN_MARKET_VOLUME:
            continue
        if m.get("event_ticker") in bet_events:
            continue
        by_event.setdefault(m["event_ticker"], []).append(m)

    # soonest-settling events first
    order = sorted(by_event, key=lambda e: min(settle_time(m) for m in by_event[e]))
    info = Info()
    events_out, skipped_cat = [], 0
    for et in order:
        if len(events_out) >= MAX_CANDIDATE_EVENTS:
            break
        try:
            ev = info.event(et)
        except kalshi.KalshiError as e:
            log(f"candidates: could not load event {et}: {e}")
            continue
        if ev.get("category") in EXCLUDED_CATEGORIES:
            skipped_cat += 1
            continue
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
    log(f"candidates: {len(markets)} markets fetched, {len(by_event)} eligible events, "
        f"{skipped_cat} skipped as excluded category, {len(events_out)} written")
