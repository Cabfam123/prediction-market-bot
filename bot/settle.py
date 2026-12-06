"""Records the outcome of every bet once Kalshi finalizes its market (rules 5, 11)."""
from . import kalshi
from .store import BETS, SETTLEMENTS, append_jsonl, iso, log, read_jsonl

FINAL_STATUSES = {"finalized", "settled"}


def run(now):
    settled = {s["bet_id"] for s in read_jsonl(SETTLEMENTS)}
    for b in read_jsonl(BETS):
        if b["id"] in settled:
            continue
        try:
            m = kalshi.market(b["market_ticker"])
        except kalshi.KalshiError as e:
            log(f"settle: could not check {b['market_ticker']}: {e}")
            continue
        if m.get("status") not in FINAL_STATUSES:
            continue
        result = (m.get("result") or "").lower()
        rec = {"bet_id": b["id"], "bot_version": b.get("bot_version"), "settled_at": iso(now),
               "market_status": m.get("status"), "result": result or "none"}
        if result in ("yes", "no"):
            won = result == b["side"]
            payout = float(b["contracts"]) if won else 0.0
            pnl = round(payout - b["cost"] - b["fee"], 4)
            rec.update({"won": won, "payout": payout, "pnl": pnl, "counts": True})
            log(f"settle: {b['id']} {'WON' if won else 'LOST'} {pnl:+.2f}")
        else:
            rec.update({"won": None, "payout": round(b["cost"] + b["fee"], 4), "pnl": 0.0, "counts": False})
            log(f"settle: {b['id']} market ended without yes/no ({result or 'none'}) - logged, not counted")
        append_jsonl(SETTLEMENTS, rec)
