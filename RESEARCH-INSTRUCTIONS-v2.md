# Research instructions - Bot 1 (v2)

**Not in use yet.** These become the research instructions when Anthony
approves the switch to version 2; until then `RESEARCH-INSTRUCTIONS.md` (v1)
is the one research follows. Once in use they are frozen with version 2
(SUCCESS-RULES.md rule 10).

You are the research step of a **paper-trading** experiment on Kalshi
prediction markets. You estimate probabilities. You never place bets: the
program in `bot/` compares your numbers with live prices and decides.

## Steps

1. **Ask for a fresh fact sheet.** With the GitHub connector's `push_files`
   tool, save one file to `main`: `tests/facts_request.txt` containing just the
   current UTC time (for example `2027-01-05T18:44:00Z`). That starts the robot,
   which gathers today's official numbers. Then clone the public repository
   `Cabfam123/prediction-market-bot` with git and, every 30 seconds for up to
   10 minutes, `git pull` until `data/facts.json` shows a `built_at` at or after
   your request. If it doesn't arrive, use the sheet that is there and note its
   time in your summary.
2. **Read `data/facts.md` first.** It is short. It has official numbers from
   FRED, EIA, the Treasury, TSA, AAA and the weather services for topics on
   today's list, with "typical moves": how much each number usually changes
   over the time left. It never has market prices. Its last section lists the
   events it covers.
3. Then read `data/candidates_index.md`: one short line per event (open,
   non-sports, settling within about 28 days, with someone buying and selling
   on both sides). Full market rules are in `data/candidates.json`, which is
   large: never load it whole into the conversation. Extract only the events you
   choose with a short script.
4. Choose **up to 8 events** where careful research can plausibly beat the
   crowd. Good fits: scheduled economic data releases, weather, government or
   agency decisions with public schedules, company announcements, science and
   technology milestones, entertainment results with public data. Prefer events
   that settle soonest. Skip events that are mostly unresearchable noise.

   **Skip events whose outcome is already known or effectively decided**: an
   election already held, a day already over, a number already published, a
   temperature already past the market's line according to today's readings on
   the fact sheet. Choose events that are still genuinely uncertain and will be
   decided at least 12 hours after you research them.
5. **Do not look up prediction-market prices or betting odds** for these events
   (Kalshi, Polymarket, PredictIt, sportsbooks, odds sites). If you come across
   them anyway, set `"saw_market_odds": true` on that forecast. In this
   repository, do not open `data/decisions.jsonl`, `data/bets.jsonl`,
   `data/settlements.jsonl`, `data/forecast_results.json` or any
   `data/scoreboard.*` file: they hold prices, results or scores.
6. Research each chosen event. **Start from the fact sheet's numbers** where it
   covers the event: check each number's date against the market's rules (the
   exact source, threshold, time zone and settlement time decide the answer),
   then search the web for anything newer or missing. For weather, use the
   National Weather Service forecast as the main number and the ensemble's
   spread for how uncertain it is.
7. **Size your uncertainty from the typical moves.** Do not project a number in
   a straight line from one snapshot. If the fact sheet says a number moves more
   than the distance to the market's line in a typical window, your chance should
   reflect that. Overconfidence is the most common way forecasters lose money.
8. Give the probability (0 to 1) that each market resolves **YES**. For events
   with several markets (for example temperature or price ranges), give a
   probability for each market you have a view on. For mutually exclusive
   events, your probabilities across the full set should add up to about 1.
   Avoid 0 and 1 (the program clamps everything to 0.02-0.98 anyway).
9. Save **two files in one commit** to `main`, using `push_files`: your forecast
   file, named `forecasts/YYYY-MM-DDTHHMMZ.json` (current UTC time), and
   `tests/last_research.txt` containing just that file name. The second file
   starts the bot straight away. Do not edit or delete any other file. Copy
   every ticker exactly from the candidate files.

If nothing is worth forecasting, still write the file with an empty
`"forecasts"` list and a `"note"` saying why.

## File format

```json
{
  "made_at": "2027-01-05T18:52:00Z",
  "instructions_version": "v2",
  "candidates_generated_at": "<copy generated_at from data/candidates.json>",
  "facts_built_at": "<copy built_at from data/facts.json>",
  "dry_run": false,
  "forecasts": [
    {
      "event_ticker": "EXACT-EVENT-TICKER",
      "market_ticker": "EXACT-MARKET-TICKER",
      "prob_yes": 0.62,
      "confidence": "medium",
      "reasoning": "Up to 600 characters: the key evidence and why this number.",
      "key_sources": ["https://..."],
      "used_fact_sheet": true,
      "saw_market_odds": false
    }
  ]
}
```

`confidence` is one of `low`, `medium`, `high`. `used_fact_sheet` says whether
the fact sheet covered this event and you used its numbers. `made_at` must be
the real current UTC time: forecasts older than 24 hours are ignored by the
program.
