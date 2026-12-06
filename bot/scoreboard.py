"""Writes data/scoreboard.md (for people) and data/scoreboard.json (for programs)."""
import random

from .config import LUCK_PERCENTILE, LUCK_REPLAYS, LUCK_SEED, TEST_SIZE, VERSION
from .store import (BETS, DECISIONS, SCOREBOARD_JSON, SCOREBOARD_MD, SETTLEMENTS, iso,
                    read_jsonl, write_json)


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


def build(now):
    bets = [b for b in read_jsonl(BETS) if b.get("bot_version") == VERSION]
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

    decisions = read_jsonl(DECISIONS)
    summary = {
        "updated_at": iso(now), "bot_version": VERSION, "settled_in_test": n, "test_size": TEST_SIZE,
        "net_pnl": net, "staked": staked, "wins": wins, "losses": n - wins,
        "open_bets": len(open_bets), "level1": level1, "level2": level2,
        "luck_bar": lc["bar"] if lc else None, "luck_percentile_rank": pct_rank,
        "brier_bot": bot_err, "brier_market": mkt_err,
        "total_bets_placed": len(bets), "decisions_logged": len(decisions),
    }
    write_json(SCOREBOARD_JSON, summary)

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
    L += ["", f"*{len(decisions)} research forecasts have been checked against live prices so far "
          f"(see data/decisions.jsonl). Most do not become bets.*", ""]
    with open(SCOREBOARD_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    return summary
