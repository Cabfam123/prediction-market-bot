# Handoff - Prediction Market Bot (as of 2026-12-28)

Read this first in any new chat about this project. It replaces the long
first chat. Everything below lives in Anthony's account or in this
repository, so nothing depends on that chat.

## Working with Anthony

- New to coding: plain English, define terms the first time, numbered
  click-by-click steps whenever he has to do something. After a change, one
  short paragraph on what changed and what to check. Never leave the next
  action unclear.
- "Ask me permissions if you need." Ask before anything that affects the live
  bot or would restart the count. He likes to confirm a list before building.
- No money beyond his Claude plan. Paper trading only: no Kalshi account, no
  real orders, ever.
- Never publish his email. Never paste, print or log access keys: they live in
  GitHub Secrets (`FRED_API_KEY`, `EIA_API_KEY`).
- He watches his Claude usage: prefer efficient approaches. Long chats cost
  more per message.
- Time zone: US Central.

## What exists and where

| Thing | Where |
|---|---|
| Code and data (public) | this repository: `bot/`, `run.py`, `data/`, `forecasts/`, instruction files |
| The robot | GitHub Actions, `.github/workflows/bot.yml`: hourly cron `17 * * * *` (unreliable), plus a run on every push to `run.py`, `bot/**`, `tests/**` or the workflow. 20-minute timeout. |
| Dashboard | Data-type artifact "Prediction Market Bot", slug `ec4b7a5d-7c27-4207-b29c-53d1d9957051`, https://claude.ai/artifact/WBN8HiNXmiXMWD39t2JLgx (private to Anthony). Home view lists the bots from `bot/bots.json`; clicking Bot 1 v1 opens its stats. It reads the git tag `dashboard`, which the robot rewrites every run. Its page is `files/index.html` in the artifact (call `list_files`, then read it). |
| Daily research | scheduled task `trig_01G7LYvdRELNuDhgbvHLcTAE`, 10:43 Pacific every day, follows `RESEARCH-INSTRUCTIONS.md` (v1) and commits `forecasts/<time>.json` + `tests/last_research.txt` |
| Weekly review | scheduled task `trig_01AuhyRDkUBRDbFygQCutH1P`, Sundays 13:34 Pacific, follows `REVIEW-INSTRUCTIONS.md`. Save-only: writes `data/scoreboard.postmortems.jsonl` and `data/scoreboard.lessons.md`, which nothing uses yet. First run Dec 27 worked. |
| Old index doc | Claude Doc "Prediction bot index" (`84d298f4-bbe3-4bd3-8f2a-25978603fffa`): replaced by the dashboard. He never said whether to delete it. Don't use it. |
| His computer | `C:\Users\Owner\OneDrive\Coding\Prediction Market Bot\SUCCESS-RULES.md` (a copy) and `CLAUDE.md` in `Coding` pointing here. The old stock and crypto bots are deleted. |

## The test (SUCCESS-RULES.md)

Pass = NET ahead after 150 settled bets AND beat 95% of 10,000 no-skill
replays (the luck check). Key rules: **8** research never sees market prices;
**10** any change to how the bot chooses markets, estimates chances or bets
restarts the count ("if unsure, it counts"); **13** no long shots under 10c.
Version 2 adds **14**: no bet when research is more than 30 points from the
market midpoint, with fallback to another market in the same event.

Version 1 at 2026-12-28 22:37 UTC: 48 of 150 settled, net -$6.41, luck rank
74.4%, 57 bets placed, 9 open. Forecast error: bot 0.130, market 0.094.
Earlier findings: entertainment losses come from overconfidence on
live-updating numbers; economics profit is mostly two cheap wins; bets more
than 30 points from the market lose (the reason for rule 14); the track record
shows overconfidence in the 40-70% bands.

## One robot run (`bot/cycle.py`)

settle -> trade -> candidates (every 3 h, `data/candidates.json` + index) ->
forecast scores -> review packet -> scoreboard -> publish `dashboard` tag ->
keys check -> fact sheet and research pack. `run.py` first moves to the
newest `main` (fixes lost results when runs wait in line). Fees use Kalshi's
taker formula; prices come from Kalshi's public API, which only GitHub's
computers can reach.

## Version 2: built, switched off until Anthony approves

`VERSION = "v1"` in `bot/config.py`; every version 2 switch follows from it.

- **Dead events dropped** (no two-sided market). v1 only logs the count.
- **Gap rule 14**, in `bot/trade.py`. Tested: identical decisions with it off.
- **Fact sheet** (`bot/facts.py`): FRED, EIA, AAA (robots.txt respected,
  history in `data/facts_history/`), Treasury, TSA, weather (NWS forecast as
  the main number, Open-Meteo 31-member ensemble for spread, readings so far),
  typical moves from history. No Kalshi prices. Records each event's topic,
  latest number and date for the pack.
- **Research pack** (`bot/pack.py`): about 30 events in two lanes. Quick lane
  (fact-sheet events): numbers, typical moves, each market's line and the
  distance to it; research forecasts up to 15 with no web search. Deep lane:
  rules and markets; research forecasts up to 6 with web search. Re-looks
  (forecast in the last 7 days) only when headlines show news. Headlines come
  from GDELT, which usually refuses GitHub's computers (HTTP 429), so they're
  mostly empty. A free news API key would fix that if it's ever worth it.
- **`RESEARCH-INSTRUCTIONS-v2.md`**: reads only the pack. Not in use yet.
- Test copies: git tags `facts-test` and `pack-test`, rebuilt every 3 hours.
  Read one with `git fetch origin 'refs/tags/pack-test:refs/tags/pack-test'`
  then `git tag -l --format='%(contents)' pack-test`.

Usage tests (holiday promotion: usage goes twice as far until Jan 3, 2027):
version 1 research, 8 events = about 7 points of the 5-hour session; version 2
research on the test pack (Dec 28), 20 events, 21 searches, 7 minutes = about 5
points and about 1% of the week. Anthony chose 15 quick + 6 deep, said no to a
cheaper model ("we need sharp") and no to a second daily run.

## Next steps, in order

A. **Fixes the version 2 usage test found** (version 2 only, safe now):
   1. `pack.py`: show no distance when a number is days old (oil compared a
      6-day-old spot price with futures lines); fetch strikes for every listed
      event and print each market's exact line; no distance for "change"
      markets (title says change/increase/decrease, or a negative strike);
      AAA one-day change from the rounded prices (it printed -0.5c where the
      prices give -0.4c).
   2. `facts.py`: add the European Central Bank's daily reference rates
      (eurofxref-daily.xml; check its robots.txt and terms) for EUR/USD,
      USD/CAD, USD/JPY, AUD/USD, NZD/USD and USD/MXN, so currency events are
      fresh (FRED's are about 10 days old).
   3. `RESEARCH-INSTRUCTIONS-v2.md`: pass `blocked_domains` on every web
      search (kalshi.com, polymarket.com, predictit.org, probsee.com,
      frenzycap.com, coinrithm.com, oddschecker.com, covers.com,
      actionnetwork.com, vegasinsider.com, oddsshark.com, manifold.markets,
      metaculus.com, draftkings.com, fanduel.com); odds sites leaked into a
      search in the test. If an event looks already decided, one search to
      confirm, then move on. Version 1 has the same leak, but changing its
      instructions would restart its count, so leave it.
   4. Bump `pack.FORMAT` so the next run rebuilds the test pack, then read it.
B. **Switch bookkeeping:** version 2 bet numbering (`next_id` per version); a
   frozen version 1 final record on the dashboard (the v1 card reads the live
   summary today); rule 14 and a change-log entry in `SUCCESS-RULES.md`;
   copy `RESEARCH-INSTRUCTIONS-v2.md` over `RESEARCH-INSTRUCTIONS.md`;
   rewrite the daily research task's prompt (it hard-codes v1 steps:
   `candidates_index.md`, "up to 8 events"); set `VERSION = "v2"`; maybe copy
   `lane` and `used_fact_sheet` into bets.
C. **Full version 2 test**, then Anthony's explicit yes to switch. Switching
   restarts the count at 0.
D. Keep `bot/bots.json` current: the dashboard home reads it.

## Parked: needs Anthony's approval

- **Bot 2** (names its own price): explained; its rules need his approval
  before anything is built.
- **Bot 3** (robot-made forecasts by formula, no Claude usage): saved idea.
- **Skip re-looks**: decide after the restart, from the savings.
- **Track record and weekly lessons**: keep saving, don't use for decisions
  until there's more data.

## Gotchas

- This workspace's shell reaches only GitHub and package registries. Kalshi,
  FRED, EIA, AAA and GDELT are reachable only from GitHub Actions: test
  locally with stubs, push, then read the robot's tags and `data/run_log.txt`.
- GitHub connector: `push_files` takes at most 64 KB per call; text of 2,000+
  characters can be sent as `sha256:<hex>:<absolute path>`, shorter text must
  be inline. It can't edit `.github/workflows/` (Anthony pastes those by
  hand). Every connector push to a code path starts a robot run.
- Dashboard (Data type): rows must be flat (nested objects arrive as JSON
  text, which is why bot steps are their own dataset); keep the one-writer
  meta tag; run the page check after edits. `dashboard.json` stays out of the
  repo (`.dashboard/`).
- The built-in browser can read claude.ai but can't click on it.
- Research and review must never open `data/decisions.jsonl`,
  `data/bets.jsonl`, `data/settlements.jsonl`, `data/forecast_results.json`
  or `data/scoreboard.*` (prices and results).
