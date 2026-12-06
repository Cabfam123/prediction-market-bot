# Prediction Market Bot (paper trading only)

An experiment: can Claude research Kalshi prediction markets well enough to
come out **net ahead after all costs** over 150 bets? Paper money only. No
Kalshi account, no API key, no real orders.

**Scoreboard:** [data/scoreboard.md](data/scoreboard.md)
**Rules, locked before any bet:** [SUCCESS-RULES.md](SUCCESS-RULES.md)

## How it works

1. **Every hour** GitHub runs `run.py` (free, on GitHub's computers). It:
   - settles finished bets,
   - turns new research forecasts into $10 paper bets at the real prices on
     offer, plus Kalshi's fee - only when the bot's chance beats the all-in
     price by at least 5 points, and never on a side priced under 10 cents,
   - refreshes `data/candidates.json`, the list of markets research may look
     at (no prices in it, on purpose),
   - updates the scoreboard.
2. **Once a day** a scheduled Claude task follows
   [RESEARCH-INSTRUCTIONS.md](RESEARCH-INSTRUCTIONS.md): it picks up to 8
   events, researches them, and saves its probabilities in `forecasts/`.

## Files

| Path | What it is |
|---|---|
| `bot/config.py` | All settings. Frozen for version v1 once the first bet is placed. |
| `data/bets.jsonl` | Every paper bet, written before the outcome is known. Never edited. |
| `data/settlements.jsonl` | Outcome of each bet. |
| `data/decisions.jsonl` | Every forecast checked against prices, including the ones not bet on. |
| `data/run_log.txt` | What each hourly run did. |
| `tests/` | Read-only connection test. |
