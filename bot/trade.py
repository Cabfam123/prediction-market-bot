"""Turns research forecasts into $10 paper bets at the real prices on offer."""
import glob
import json
import os
from datetime import timedelta

from . import kalshi, pricing
from .config import (EXCLUDED_CATEGORIES, FORECAST_MAX_AGE_HOURS, GAP_LIMIT, MAX_DAYS_TO_SETTLE,
                     MIN_CONTRACT_PRICE, PROB_CEIL, PROB_FLOOR, SAFETY_MARGIN, V2, VERSION)
from .candidates import settle_time
from .info import Info
from .store import (BETS, DECISIONS, FORECASTS, STATE, append_jsonl, iso, log, parse_time,
                    read_json, read_jsonl, write_json)


def _clamp(p):
    return max(PROB_FLOOR, min(PROB_CEIL, p))


def evaluate_market(m, book, prob_yes, fee_multiplier):
    """Best allowed side (YES or NO) for this market, with the all-in price and
    edge. Also returns the best long-shot side that rule 13 ruled out, if any."""
    best, best_longshot = None, None
    for side in ("yes", "no"):
        q = prob_yes if side == "yes" else 1 - prob_yes
        fills, n, cost = pricing.simulate_buy(book, side)
        if n <= 0:
            continue
        fee = pricing.taker_fee(fills, fee_multiplier)
        all_in = (cost + fee) / n
        edge = q - all_in
        option = {
            "side": side, "prob_side": round(q, 4), "contracts": n, "cost": round(cost, 4),
            "fee": fee, "avg_price": round(cost / n, 4), "all_in_per_contract": round(all_in, 4),
            "edge": round(edge, 4), "fills": fills,
            "midpoint_side": pricing.midpoint(book, side),
            "best_offer_side": pricing.asks(book, side)[0][0] if pricing.asks(book, side) else None,
        }
        if option["avg_price"] < MIN_CONTRACT_PRICE:
            if best_longshot is None or option["edge"] > best_longshot["edge"]:
                best_longshot = option
            continue
        if best is None or option["edge"] > best["edge"]:
            best = option
    return best, best_longshot


def _eligible(m, ev, now):
    if m.get("status") != "active":
        return f"market status is {m.get('status')}"
    if m.get("market_type") != "binary":
        return "not a yes/no market"
    if m.get("mve_collection_ticker") or str(m.get("ticker", "")).startswith("KXMVE"):
        return "combo market"
    if ev.get("category") in EXCLUDED_CATEGORIES:
        return f"category {ev.get('category')} excluded"
    st = settle_time(m)
    if not st or st > now + timedelta(days=MAX_DAYS_TO_SETTLE):
        return "settles more than 30 days out"
    return None


def run(now):
    state = read_json(STATE, {})
    processed = set(state.get("processed_forecast_files", []))
    bets = read_jsonl(BETS)
    bet_events = {b["event_ticker"] for b in bets}
    next_id = sum(1 for b in bets if b.get("bot_version") == VERSION) + 1  # each version numbers its own bets
    info = Info()

    for path in sorted(glob.glob(os.path.join(FORECASTS, "*.json"))):
        name = os.path.basename(path)
        if name in processed:
            continue
        try:
            with open(path, encoding="utf-8") as f:
                doc = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            log(f"trade: unreadable forecast file {name}: {e}")
            processed.add(name)
            continue
        dry = bool(doc.get("dry_run"))
        made_at = parse_time(doc.get("made_at"))
        base = {"t": iso(now), "forecast_file": name, "bot_version": VERSION, "dry_run": dry}
        if not made_at or now - made_at > timedelta(hours=FORECAST_MAX_AGE_HOURS):
            append_jsonl(DECISIONS, {**base, "outcome": "skipped: forecast file missing made_at or older than 24h"})
            processed.add(name)
            continue

        groups = {}
        for item in doc.get("forecasts") or []:
            groups.setdefault(item.get("event_ticker"), []).append(item)

        for event_ticker, items in groups.items():
            if event_ticker in bet_events:
                append_jsonl(DECISIONS, {**base, "event_ticker": event_ticker,
                                         "outcome": "skipped: already bet on this event (rule 4)"})
                continue
            try:
                ev = info.event(event_ticker)
                fee_mult = info.series_info(ev.get("series_ticker")).get("fee_multiplier", 1.0)
            except kalshi.KalshiError as e:
                append_jsonl(DECISIONS, {**base, "event_ticker": event_ticker, "outcome": f"error: {e}"})
                continue

            options = []
            for item in items:
                rec = {**base, "event_ticker": event_ticker, "market_ticker": item.get("market_ticker")}
                try:
                    p = float(item.get("prob_yes"))
                except (TypeError, ValueError):
                    append_jsonl(DECISIONS, {**rec, "outcome": "skipped: no usable prob_yes"})
                    continue
                if not 0 <= p <= 1:
                    append_jsonl(DECISIONS, {**rec, "outcome": "skipped: prob_yes outside 0..1"})
                    continue
                p_used = _clamp(p)
                try:
                    m = kalshi.market(item["market_ticker"])
                    if m.get("event_ticker") != event_ticker:
                        append_jsonl(DECISIONS, {**rec, "outcome": "skipped: market not in that event"})
                        continue
                    why_not = _eligible(m, ev, now)
                    if why_not:
                        append_jsonl(DECISIONS, {**rec, "prob_yes": p, "outcome": f"skipped: {why_not}"})
                        continue
                    book = kalshi.orderbook(item["market_ticker"])
                except kalshi.KalshiError as e:
                    append_jsonl(DECISIONS, {**rec, "outcome": f"error: {e}"})
                    continue
                mid_yes = pricing.midpoint(book, "yes")
                if mid_yes is None:
                    append_jsonl(DECISIONS, {**rec, "prob_yes": p, "outcome": "skipped: no two-sided market",
                                             "best_yes_bid": pricing.best_bid(book, "yes"),
                                             "best_no_bid": pricing.best_bid(book, "no")})
                    continue
                best, longshot = evaluate_market(m, book, p_used, fee_mult)
                if longshot is not None and longshot["edge"] >= SAFETY_MARGIN and (
                        best is None or longshot["edge"] > best["edge"]):
                    append_jsonl(DECISIONS, {
                        **rec, "prob_yes": p, "prob_yes_used": p_used, "market_midpoint_yes": mid_yes,
                        "longshot_side": longshot["side"], "longshot_avg_price": longshot["avg_price"],
                        "longshot_edge": longshot["edge"],
                        "note": "best edge was a long shot under 10 cents - not allowed (rule 13)"})
                if best is None:
                    append_jsonl(DECISIONS, {**rec, "prob_yes": p,
                                             "outcome": "skipped: only long shots or nothing on offer"})
                    continue
                qualifies = best["edge"] >= SAFETY_MARGIN
                outcome = "qualifies" if qualifies else f"no bet: edge {best['edge']:+.3f} below {SAFETY_MARGIN:.2f}"
                if qualifies and GAP_LIMIT is not None and best["midpoint_side"] is not None \
                        and round(best["prob_side"] - best["midpoint_side"], 4) > GAP_LIMIT:
                    qualifies = False  # rule 14; another market in this event may still qualify
                    outcome = (f"no bet: gap {100 * (best['prob_side'] - best['midpoint_side']):.0f} points "
                               f"over the {100 * GAP_LIMIT:.0f}-point limit (rule 14)")
                append_jsonl(DECISIONS, {
                    **rec, "prob_yes": p, "prob_yes_used": p_used, "market_midpoint_yes": mid_yes,
                    "best_side": best["side"], "all_in_per_contract": best["all_in_per_contract"],
                    "edge": best["edge"], "outcome": outcome,
                })
                if qualifies:
                    options.append((best, item, m, p, p_used))

            if not options:
                continue
            # One bet per event: the market/side with the biggest edge.
            options.sort(key=lambda o: o[0]["edge"], reverse=True)
            best, item, m, p, p_used = options[0]
            bet = {
                "id": f"{VERSION}-{next_id:04d}",
                "bot_version": VERSION,
                "placed_at": iso(now),
                "forecast_file": name,
                "forecast_made_at": doc.get("made_at"),
                "event_ticker": event_ticker,
                "event_title": ev.get("title", ""),
                "category": ev.get("category", ""),
                "market_ticker": m.get("ticker"),
                "market_title": m.get("title", ""),
                "yes_means": m.get("yes_sub_title", ""),
                "side": best["side"],
                "prob_yes": p,
                "prob_yes_used": p_used,
                "prob_side": best["prob_side"],
                "contracts": best["contracts"],
                "avg_price": best["avg_price"],
                "cost": best["cost"],
                "fee": best["fee"],
                "fee_multiplier": fee_mult,
                "all_in_per_contract": best["all_in_per_contract"],
                "edge": best["edge"],
                "midpoint_side": best["midpoint_side"],
                "best_offer_side": best["best_offer_side"],
                "fills": best["fills"],
                "close_time": m.get("close_time"),
                "expected_settlement_time": m.get("expected_expiration_time"),
                "confidence": item.get("confidence"),
                "saw_market_odds": bool(item.get("saw_market_odds")),
                "reasoning": str(item.get("reasoning", ""))[:800],
                "sources": (item.get("key_sources") or [])[:5],
            }
            if V2:
                bet["lane"] = item.get("lane")
                bet["used_fact_sheet"] = item.get("used_fact_sheet")
            if dry:
                append_jsonl(DECISIONS, {**base, "event_ticker": event_ticker,
                                         "outcome": "DRY RUN - would have bet", "would_bet": bet})
                log(f"trade: DRY RUN would bet {bet['side'].upper()} {bet['market_ticker']} "
                    f"x{bet['contracts']} @ {bet['avg_price']:.2f} (edge {bet['edge']:+.3f})")
                continue
            append_jsonl(BETS, bet)
            bet_events.add(event_ticker)
            next_id += 1
            log(f"trade: BET {bet['id']} {bet['side'].upper()} {bet['market_ticker']} "
                f"x{bet['contracts']} @ {bet['avg_price']:.2f} + fee {bet['fee']:.2f} (edge {bet['edge']:+.3f})")

        processed.add(name)

    info.save()
    state = read_json(STATE, {})
    state["processed_forecast_files"] = sorted(processed)
    write_json(STATE, state)
