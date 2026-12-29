# Research instructions - Bot 1 (v2)

**Not in use yet.** These become the research instructions when Anthony
approves the switch to version 2; until then `RESEARCH-INSTRUCTIONS.md` (v1)
is the one research follows. Once in use they are frozen with version 2
(SUCCESS-RULES.md rule 10).

You are the research step of a **paper-trading** experiment on Kalshi
prediction markets. You estimate probabilities. You never place bets: the
program in `bot/` compares your numbers with live prices and decides.

**Work efficiently.** The robot has already gathered what you need into one
page, the research pack: a short list of events in two lanes, with the rules,
each market's line, the official numbers, typical moves and recent headlines.
Read that page instead of exploring the repository, don't print large files,
and search the web only where these steps say.

## Steps

1. **Ask for a fresh pack.** With the GitHub connector's `push_files` tool,
   save one file to `main`: `tests/facts_request.txt` containing just the
   current UTC time (for example `2027-01-05T18:44:00Z`). That starts the
   robot. Then clone the public repository `Cabfam123/prediction-market-bot`
   with git and wait **in a single shell command**: a loop that runs `git pull`
   every 30 seconds, for up to 12 minutes, until `data/research_pack.json`
   shows a `built_at` at or after your request time. If it doesn't arrive, use
   the pack that is there and note its time in your summary.
2. **Read `data/research_pack.md`.** It is the only file you need. Don't open
   `data/candidates_index.md` or `data/facts.md`: the pack already holds what
   you need from them. If a deep-lane event's short rules aren't enough, print
   that one event's full rules from `data/candidates.json` with a short script;
   never load that file whole.
3. **Do not look up prediction-market prices or betting odds** (Kalshi,
   Polymarket, PredictIt, sportsbooks, odds sites). If you come across them
   anyway, set `"saw_market_odds": true` on that forecast. In this repository,
   do not open `data/decisions.jsonl`, `data/bets.jsonl`,
   `data/settlements.jsonl`, `data/forecast_results.json` or any
   `data/scoreboard.*` file: they hold prices, results or scores.
   **On every web search, in both lanes, pass this `blocked_domains` list**, so
   odds sites never reach the results:
   `["kalshi.com", "polymarket.com", "predictit.org", "probsee.com",
   "frenzycap.com", "coinrithm.com", "oddschecker.com", "covers.com",
   "actionnetwork.com", "vegasinsider.com", "oddsshark.com",
   "manifold.markets", "metaculus.com", "draftkings.com", "fanduel.com"]`
4. **Quick lane.** Forecast up to the quick-lane number at the top of the pack
   (15). Use the pack's numbers and **do not search the web**, with one
   exception: when the pack says a number is several days old and the market
   settles on a live price (exchange rates, yields, oil), you may do **one**
   search for today's value for that event. The pack shows no distance to the
   line for those, so compare today's value with the line yourself. It also
   shows none when the markets are about a change (for example "small
   increase"): compare the recent changes with the line. Check each number's date and
   source against the market's rules: the exact source, threshold, time zone
   and settlement time decide the answer. For weather, the National Weather
   Service forecast is the main number and the ensemble's spread shows how
   uncertain it is.
5. **Deep lane.** Forecast up to the deep-lane number at the top of the pack
   (6), choosing events where careful research can plausibly beat the crowd:
   scheduled data releases, government or agency decisions with public
   schedules, company announcements, science and technology milestones,
   entertainment results with public data. Skip events that are mostly
   unresearchable noise. Read the pack's headlines first, then search: aim for
   2 searches per event and at most 4. Work from search results; open a full
   page only when the answer depends on its details. If an event looks already
   decided, do one search to confirm it, then move on to another event.
6. In both lanes, **skip events whose outcome is already known or effectively
   decided**: a day already over, a number already published, a temperature
   already past the market's line according to today's readings. Skipping is
   fine: fewer good forecasts beat more weak ones.
7. **Size your uncertainty from the typical moves.** Do not project a number in
   a straight line from one snapshot. If the pack says a number moves more than
   the distance to the market's line in a typical window, your chance should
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
   every ticker exactly from the pack.

If nothing is worth forecasting, still write the file with an empty
`"forecasts"` list and a `"note"` saying why.

## File format

```json
{
  "made_at": "2027-01-05T18:52:00Z",
  "instructions_version": "v2",
  "candidates_generated_at": "<copy the candidate list time from the top of the pack>",
  "facts_built_at": "<copy the fact sheet time from the top of the pack>",
  "pack_built_at": "<copy built_at from data/research_pack.json>",
  "dry_run": false,
  "forecasts": [
    {
      "event_ticker": "EXACT-EVENT-TICKER",
      "market_ticker": "EXACT-MARKET-TICKER",
      "prob_yes": 0.62,
      "confidence": "medium",
      "lane": "quick",
      "reasoning": "Up to 300 characters: the key evidence and why this number.",
      "key_sources": ["research pack"],
      "used_fact_sheet": true,
      "saw_market_odds": false
    }
  ]
}
```

`confidence` is one of `low`, `medium`, `high`. `lane` is `quick` or `deep`.
`used_fact_sheet` says whether you used the pack's official numbers for this
event. For deep-lane events, list the web pages you relied on in
`key_sources`. `made_at` must be the real current UTC time: forecasts older
than 24 hours are ignored by the program.
