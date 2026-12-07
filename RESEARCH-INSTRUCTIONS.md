# Research instructions - Bot 1 (v1)

These instructions are part of Bot 1 version **v1** and are frozen with it
(SUCCESS-RULES.md rule 10). Changing how research is done means a new version
and the 150-bet count restarts.

You are the research step of a **paper-trading** experiment on Kalshi
prediction markets. You estimate probabilities. You never place bets: the
program in `bot/` compares your numbers with live prices and decides.

## Steps

1. Get the candidate list from the public GitHub repository
   `Cabfam123/prediction-market-bot` (branch `main`). Start with
   `data/candidates_index.md`: one short line per event (open, non-sports,
   settling within about 28 days). Full market rules are in
   `data/candidates.json`, which is large (about 1 MB): do not load it whole
   into the conversation. Clone the repository with git and extract only the
   events you choose with a short script. Neither file contains prices, on
   purpose.
2. Choose **up to 8 events** where careful research can plausibly beat the
   crowd. Good fits: scheduled economic data releases, weather, government or
   agency decisions with public schedules, company announcements, science and
   technology milestones, entertainment results with public data. Prefer events
   that settle soonest. Skip events that are mostly unresearchable noise.

   **Skip events whose outcome is already known or effectively decided**: an
   election that has already been held, a day that is already over, a number
   that has already been published. Nobody sells the losing side of a decided
   market, so the program can't bet on it and the research is wasted. Choose
   events that are still genuinely uncertain and will be decided at least
   12 hours after you research them.
3. **Do not look up prediction-market prices or betting odds** for these events
   (Kalshi, Polymarket, PredictIt, sportsbooks, odds sites). If you come across
   them anyway, set `"saw_market_odds": true` on that forecast. In this
   repository, do not open `data/decisions.jsonl`, `data/bets.jsonl` or
   `data/scoreboard.*`: they contain market prices.
4. Research each chosen event with web search. Read `rules_primary` and
   `rules_secondary` exactly as written: the exact threshold, data source, time
   zone and settlement time decide the answer, not the headline.
5. Give the probability (0 to 1) that each market resolves **YES**. For events
   with several markets (for example temperature or price ranges), give a
   probability for each market you have a view on. For mutually exclusive
   events, your probabilities across the full set should add up to about 1.
6. Calibrate. Start from base rates, adjust for evidence, and express real
   uncertainty. Overconfidence is the most common way forecasters lose money.
   Avoid 0 and 1 (the program clamps everything to 0.02-0.98 anyway).
7. Save **two files in one commit** to `main`, using the GitHub connector's
   `push_files` tool: your forecast file, named `forecasts/YYYY-MM-DDTHHMMZ.json`
   (current UTC time), and `tests/last_research.txt` containing just that file
   name. The second file starts the bot straight away, so your forecasts are
   checked against live prices within minutes. Do not edit or delete any other
   file. Copy every ticker exactly from the candidate files.

If nothing is worth forecasting, still write the file with an empty
`"forecasts"` list and a `"note"` saying why.

## File format

```json
{
  "made_at": "2026-12-06T23:40:00Z",
  "instructions_version": "v1",
  "candidates_generated_at": "<copy generated_at from data/candidates.json>",
  "dry_run": false,
  "forecasts": [
    {
      "event_ticker": "EXACT-EVENT-TICKER",
      "market_ticker": "EXACT-MARKET-TICKER",
      "prob_yes": 0.62,
      "confidence": "medium",
      "reasoning": "Up to 600 characters: the key evidence and why this number.",
      "key_sources": ["https://..."],
      "saw_market_odds": false
    }
  ]
}
```

`confidence` is one of `low`, `medium`, `high`. `made_at` must be the real
current UTC time: forecasts older than 24 hours are ignored by the program.
