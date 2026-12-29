"""Writes data/scoreboard.md (for people) and data/scoreboard.json (for programs)."""
import random

from . import forecast_scores

from .config import LUCK_PERCENTILE, LUCK_REPLAYS, LUCK_SEED, TEST_SIZE, VERSION
from .store import (BETS, DASHBOARD_JSON, DECISIONS, SCOREBOARD_JSON, SCOREBOARD_MD,
                    SETTLEMENTS, iso, read_json, read_jsonl, write_json, BOTS_REGISTRY)


def luck_check(rows, replays=LUCK_REPLAYS, seed=LUCK_SEED):
    """Replay the same bets as if the bot had no skill: each bet wins with a
    chance equal to the market's fair price (midpoint) when it was placed."""
    rng = random.Random(seed)
    usable = [(b["midpoint_side"], b["contracts"], b["cost"] + b["fee"]) for b, _ in rows
              if b.get("midpoint_side") is not None]
    if not usable:
        return None
    totals = []
    for _ in range(replays):
        t = 0.0
        for mid, n, allin in usable:
            t += (n if rng.random() < mid else 0) - allin
        totals.append(t)
    totals.sort()
    bar = totals[min(len(totals) - 1, int(len(totals) * LUCK_PERCENTILE / 100))]
    return {"bar": round(bar, 2), "totals": totals}


def _money(x):
    return f"{'+' if x >= 0 else '-'}${abs(x):,.2f}"


def earlier_versions(all_bets, sett):
    """One closing record for each version before the running one. Worked out from the ledgers, which are
    never edited, so it only changes while that version's last open bets settle, and then stays as it is."""
    out = []
    for version in sorted({b.get("bot_version") for b in all_bets} - {VERSION, None}):
        bets = [b for b in all_bets if b.get("bot_version") == version]
        rows = sorted(((b, sett[b["id"]]) for b in bets if b["id"] in sett and sett[b["id"]].get("counts")),
                      key=lambda r: (r[1]["settled_at"], r[0]["id"]))[:TEST_SIZE]
        net = round(sum(s["pnl"] for _, s in rows), 2)
        lc = luck_check(rows) if rows else None
        wins = sum(1 for _, s in rows if s.get("won"))
        out.append({
            "bot": f"bot1-{version}", "bot_version": version, "bets_placed": len(bets), "settled": len(rows),
            "test_size": TEST_SIZE, "wins": wins, "losses": len(rows) - wins, "net_profit": net,
            "money_bet": round(sum(b["cost"] + b["fee"] for b, _ in rows), 2),
            "open_bets": sum(1 for b in bets if b["id"] not in sett),
            "luck_rank_pct": round(100 * sum(1 for t in lc["totals"] if t < net) / len(lc["totals"]), 1) if lc else None,
            "first_bet": min(b["placed_at"] for b in bets)[:10], "last_bet": max(b["placed_at"] for b in bets)[:10],
        })
    return out


def build(now):
    all_bets = read_jsonl(BETS)
    bets = [b for b in all_bets if b.get("bot_version") == VERSION]
    sett = {s["bet_id"]: s for s in read_jsonl(SETTLEMENTS)}
    settled_rows = [(b, sett[b["id"]]) for b in bets if b["id"] in sett]
    counted = [r for r in settled_rows if r[1].get("counts")]
    counted.sort(key=lambda r: (r[1]["settled_at"], r[0]["id"]))
    in_test = counted[:TEST_SIZE]
    open_bets = [b for b in bets if b["id"] not in sett]

    n = len(in_test)
    net = round(sum(s["pnl"] for _, s in in_test), 2)
    staked = round(sum(b["cost"] + b["fee"] for b, _ in in_test), 2)
    wins = sum(1 for _, s in in_test if s.get("won"))
    done = n >= TEST_SIZE

    lc = luck_check(in_test) if in_test else None
    pct_rank = None
    if lc:
        below = sum(1 for t in lc["totals"] if t < net)
        pct_rank = round(100 * below / len(lc["totals"]), 1)

    # Accuracy vs market (Brier score on YES probability; lower is better)
    bot_err = mkt_err = None
    if in_test:
        be = me = 0.0
        for b, s in in_test:
            y = 1.0 if s["result"] == "yes" else 0.0
            p_bot = b.get("prob_yes_used", b.get("prob_yes"))
            mid = b.get("midpoint_side")
            p_mkt = mid if b["side"] == "yes" else (1 - mid if mid is not None else None)
            be += (p_bot - y) ** 2
            me += ((p_mkt if p_mkt is not None else 0.5) - y) ** 2
        bot_err, mkt_err = round(be / n, 4), round(me / n, 4)

    if not done:
        level1 = f"IN PROGRESS - {n} of {TEST_SIZE} settled bets so far"
    else:
        level1 = "PASSED - net ahead after all costs" if net > 0 else "FAILED - not net ahead after all costs"
    if not lc:
        level2 = "not enough settled bets yet"
    else:
        beat = net > lc["bar"]
        word = ("PASSED" if beat else "FAILED") if done else ("on track" if beat else "not there yet")
        level2 = (f"{word} - luck bar {_money(lc['bar'])}; the bot is ahead of {pct_rank}% "
                  f"of no-skill replays" + ("" if done else " (provisional until bet 150)"))

    decisions = [d for d in read_jsonl(DECISIONS) if d.get("bot_version") == VERSION]
    try:
        fs_summary, fs_table = forecast_scores.build(now, VERSION)
    except Exception as e:  # scoring must never stop the scoreboard
        fs_summary, fs_table = {}, []
        from .store import log
        log(f"scoreboard: forecast scoring failed: {e!r}")
    summary = {
        "updated_at": iso(now), "bot_version": VERSION, "settled_in_test": n, "test_size": TEST_SIZE,
        "net_pnl": net, "staked": staked, "wins": wins, "losses": n - wins,
        "open_bets": len(open_bets), "level1": level1, "level2": level2,
        "luck_bar": lc["bar"] if lc else None, "luck_percentile_rank": pct_rank,
        "brier_bot": bot_err, "brier_market": mkt_err,
        "total_bets_placed": len(bets), "decisions_logged": len(decisions),
        **fs_summary,
    }
    track = summary.pop("track_record", [])
    write_json(SCOREBOARD_JSON, {**summary, "forecast_scores": fs_table, "track_record": track})

    L = [f"# Scoreboard - Bot 1 ({VERSION})", "",
         f"*Updated {iso(now)} (UTC). Paper money only. Rules: [SUCCESS-RULES.md](../SUCCESS-RULES.md)*", "",
         "## The test: first 150 settled bets", "",
         f"- **Settled bets counted:** {n} of {TEST_SIZE}",
         f"- **Net result after all costs:** {_money(net)}  ({wins} won, {n - wins} lost)",
         f"- **Paper money bet so far:** ${staked:,.2f}" + (f"  (return {100 * net / staked:+.1f}%)" if staked else ""),
         f"- **Level 1 - net ahead:** {level1}",
         f"- **Level 2 - luck check:** {level2}", ""]
    if bot_err is not None:
        L += ["## Were the bot's chances more accurate than the market's?", "",
              f"Average error on settled bets (lower is better): **bot {bot_err:.3f}** vs **market {mkt_err:.3f}**.", ""]
    L += [f"## Open bets ({len(open_bets)})", ""]
    if open_bets:
        L += ["| Bet | Placed | Market | Side | Contracts | Avg price | Cost + fee | Bot's chance | Settles |",
              "|---|---|---|---|---|---|---|---|---|"]
        for b in open_bets[-50:]:
            L.append(f"| {b['id']} | {b['placed_at'][:10]} | {b['market_title'][:60]} {b.get('yes_means','')[:30]} | "
                     f"{b['side'].upper()} | {b['contracts']} | {b['avg_price']:.2f} | ${b['cost'] + b['fee']:.2f} | "
                     f"{100 * b['prob_side']:.0f}% | {(b.get('expected_settlement_time') or b.get('close_time') or '')[:10]} |")
    else:
        L.append("None yet.")
    L += ["", "## Most recent settled bets", ""]
    if settled_rows:
        L += ["| Bet | Market | Side | Result | Profit/loss | Counts? |", "|---|---|---|---|---|---|"]
        for b, s in sorted(settled_rows, key=lambda r: r[1]["settled_at"], reverse=True)[:20]:
            L.append(f"| {b['id']} | {b['market_title'][:60]} | {b['side'].upper()} | {s['result'].upper()} | "
                     f"{_money(s['pnl'])} | {'yes' if s.get('counts') else 'no (void)'} |")
    else:
        L.append("None yet.")
    L += ["", "## Every forecast, not just bets", ""]
    if fs_summary.get("forecasts_priced_scored"):
        L += [f"{fs_summary['forecasts_scored']} forecasts have settled so far "
              f"({fs_summary['forecasts_waiting']} still waiting). On the "
              f"{fs_summary['forecasts_priced_scored']} that had a market price to compare, average error "
              f"(lower is better): **bot {fs_summary['forecast_error_bot']:.3f}** vs "
              f"**market {fs_summary['forecast_error_market']:.3f}**; the bot was closer on "
              f"{fs_summary['forecast_bot_closer_pct']:.0f}% of them. These don't count toward the 150-bet test.", "",
              "| Group | Forecasts | Events | Bot error | Market error | Bot closer |", "|---|---|---|---|---|---|"]
        for r in fs_table:
            if r.get("priced"):
                L.append(f"| {r['group']} | {r['priced']} | {r['priced_events']} | {r['error_bot']:.3f} | "
                         f"{r['error_market']:.3f} | {r['bot_closer_pct']:.0f}% |")
    else:
        L.append("No forecast markets have settled yet.")
    L += ["", "## The bot's own track record (saved only, not used)", "",
          "How the bot's chances turned out on every settled forecast. Nothing reads this yet.", ""]
    if track:
        L += ["| Bot said | Forecasts | Avg chance | Happened |", "|---|---|---|---|"]
        for r in [t for t in track if t["dimension"] == "chance"]:
            L.append(f"| {r['group']} | {r['forecasts']} | {r['avg_bot_chance_pct']:.0f}% | {r['happened_pct']:.0f}% |")
        L += ["", "| Group | Forecasts | How sure (avg) | Right |", "|---|---|---|---|"]
        for r in [t for t in track if t["dimension"] in ("category", "confidence")]:
            name = r["group"] if r["dimension"] == "category" else f"Labelled {r['group']}"
            L.append(f"| {name} | {r['forecasts']} | {r['avg_sure_pct']:.0f}% | {r['right_pct']:.0f}% |")
    else:
        L.append("Nothing settled yet.")
    L += ["", f"*{len(decisions)} research forecasts have been checked against live prices so far "
          f"(see data/decisions.jsonl). Most do not become bets.*", ""]
    with open(SCOREBOARD_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    write_dashboard(now, summary, bets, sett, in_test, decisions, fs_table, earlier_versions(all_bets, sett))
    return summary


def _status(text, table):
    for prefix, code in table.items():
        if text.startswith(prefix):
            return code
    return "unknown"


def _gap_pts(b):
    if b.get("midpoint_side") is None:
        return None
    return round(100 * (b["prob_side"] - b["midpoint_side"]), 1)


def bet_gaps(bets, sett, in_test):
    """Settled bets grouped by how far the bot's chance was from the market's."""
    out = []
    for i, (_, _, label) in enumerate(forecast_scores.GAP_BUCKETS):
        rs = [(b, s) for b, s in in_test if _gap_pts(b) is not None
              and forecast_scores.gap_bucket(abs(_gap_pts(b))) == label]
        still_open = sum(1 for b in bets if b["id"] not in sett and _gap_pts(b) is not None
                         and forecast_scores.gap_bucket(abs(_gap_pts(b))) == label)
        out.append({
            "gap": label, "order": i, "bets_settled": len(rs), "won": sum(1 for _, s in rs if s.get("won")),
            "bot_expected_wins": round(sum(b["prob_side"] for b, _ in rs), 1),
            "market_expected_wins": round(sum(b["midpoint_side"] for b, _ in rs), 1),
            "profit": round(sum(s["pnl"] for _, s in rs), 2), "open_bets": still_open,
        })
    return out


def write_dashboard(now, summary, bets, sett, in_test, decisions, fs_table=(), records=()):
    """Everything the dashboard page shows, in one small file. It is published as
    the "dashboard" tag and deliberately not saved in the repository, so the
    research step can't come across market prices or scores in it."""
    test_no = {b["id"]: i + 1 for i, (b, _) in enumerate(in_test)}
    rows = []
    for b in sorted(bets, key=lambda b: b["placed_at"], reverse=True):
        s = sett.get(b["id"])
        status = "open" if not s else ("void" if not s.get("counts") else ("won" if s.get("won") else "lost"))
        rows.append({
            "bet": b["id"], "placed": b["placed_at"], "category": b.get("category") or "Other",
            "market": (b.get("market_title") or "")[:120], "outcome_bet_on": (b.get("yes_means") or "")[:60],
            "side": b["side"].upper(), "contracts": b["contracts"],
            "cost": round(b["cost"] + b["fee"], 2), "bot_chance_pct": round(100 * b["prob_side"], 1),
            "price_paid_cents": round(100 * b["all_in_per_contract"], 1),
            "edge_pts": round(100 * b["edge"], 1), "status": status,
            "market_chance_pct": round(100 * b["midpoint_side"], 1) if b.get("midpoint_side") is not None else None,
            "gap_pts": _gap_pts(b),
            "profit": round(s["pnl"], 2) if s else None, "settled": s["settled_at"] if s else None,
            "settles": (b.get("expected_settlement_time") or b.get("close_time") or "")[:10],
            "test_no": test_no.get(b["id"]),
        })
    real = [d for d in decisions if not d.get("dry_run")]
    days = {}

    def bump(day, key):
        if day:
            days.setdefault(day, {"date": day, "forecasts_checked": 0, "bets_placed": 0, "bets_settled": 0})
            days[day][key] += 1
    for d in real:
        if d.get("market_ticker") and "prob_yes" in d:
            bump(d["t"][:10], "forecasts_checked")
    for b in bets:
        bump(b["placed_at"][:10], "bets_placed")
    for b, s in in_test:
        bump(s["settled_at"][:10], "bets_settled")
    research_runs = len({d.get("forecast_file") for d in real})
    open_rows = [r for r in rows if r["status"] == "open"]
    dash = {
        "dashboard_format": 2,
        "updated_at": iso(now),
        "summary": [{
            "updated_at": iso(now), "bot_version": summary["bot_version"],
            "settled_in_test": summary["settled_in_test"], "test_size": summary["test_size"],
            "net_profit": summary["net_pnl"], "money_bet": summary["staked"],
            "return_pct": round(100 * summary["net_pnl"] / summary["staked"], 1) if summary["staked"] else None,
            "wins": summary["wins"], "losses": summary["losses"],
            "win_rate_pct": round(100 * summary["wins"] / summary["settled_in_test"], 1) if summary["settled_in_test"] else None,
            "open_bets": len(open_rows), "open_money": round(sum(r["cost"] for r in open_rows), 2),
            "bets_placed": len(bets), "level1": summary["level1"], "level2": summary["level2"],
            "level1_status": _status(summary["level1"], {"IN PROGRESS": "in_progress", "PASSED": "passed",
                                                         "FAILED": "failed"}),
            "level2_status": _status(summary["level2"], {"not enough": "waiting", "on track": "on_track",
                                                         "not there yet": "behind", "PASSED": "passed",
                                                         "FAILED": "failed"}),
            "luck_bar": summary["luck_bar"], "luck_rank_pct": summary["luck_percentile_rank"],
            "error_bot": summary["brier_bot"], "error_market": summary["brier_market"],
            "forecasts_checked": sum(v["forecasts_checked"] for v in days.values()),
            "research_runs": research_runs,
            "forecasts_scored": summary.get("forecasts_scored", 0),
            "forecasts_waiting": summary.get("forecasts_waiting"),
            "forecasts_priced_scored": summary.get("forecasts_priced_scored", 0),
            "forecast_error_bot": summary.get("forecast_error_bot"),
            "forecast_error_market": summary.get("forecast_error_market"),
            "forecast_bot_closer_pct": summary.get("forecast_bot_closer_pct"),
        }],
        "bets": rows,
        "activity": [days[k] for k in sorted(days)][-60:],
        "bots": read_json(BOTS_REGISTRY, {}),
        "records": list(records),
        "bet_gaps": bet_gaps(bets, sett, in_test),
        "forecast_scores": [r for r in fs_table if r.get("priced")],
    }
    write_json(DASHBOARD_JSON, dash)
