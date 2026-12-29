# Prediction Market Bot — Success Rules

**Locked: Saturday 5 December 2026, before any code was written or any bet was placed.**

These rules decide whether the bot works. They were agreed in advance so the result
cannot be explained away afterwards. They do not change during the test. If anything
here is ever edited, the edit and its date go in the change log at the bottom, and the
bet count restarts at zero.

---

## What is being tested

Whether a Claude-driven bot can research Kalshi prediction markets, estimate the chance
of each outcome better than the market price does, and come out **net ahead after all
costs**. Paper money only. No real money is used during the test.

## The two levels of success

**Level 1 — PASS (Anthony's rule)**
After the **first 150 settled bets**, the bot's total profit is above $0.00 after every
fee and every cent of price markup.

> Passing means: worth continuing. It does not yet mean "use real money".
> A bot with no skill at all passes about 1 time in 4 by luck (simulation, 5 Dec 2026).

**Level 2 — PROBABLY REAL (the luck check)**
At the end, the exact 150 bets the bot made are replayed 10,000 times as if the bot had
no skill: each bet wins with a chance equal to the market's fair price at the moment the
bet was placed (the midpoint between the best buy and sell offers, recorded at the time).
Same stake, same price paid, same fees. If the bot's real profit is higher than 95% of
those 10,000 replays, luck is an unlikely explanation.

> Only after Level 2 is small real money worth discussing.
> The exact bar depends on which bets were made (long shots swing wildly, so they need a
> bigger lead). In testing it was usually +5% to +20% of the total amount bet.

## Ground rules

1. **Every bet counts.** Each bet is logged before its outcome is known, with: time,
   market, side (YES or NO), price paid, market midpoint, fee, the bot's own probability,
   and its reasoning. Nothing is deleted, excused or skipped. The test stops at the
   **first** 150 settled bets — never "keep going until it looks good".
2. **Same size every bet: $10 of paper money.** The bot buys as many whole contracts as
   $10 covers at the price paid. No bigger bets on "sure things".
3. **Real costs.** The bot pays the price actually offered at that moment (it takes an
   existing offer; it does not get the midpoint). If there aren't enough contracts at the
   best price, the rest fill at the next prices in the queue. Kalshi's fee is charged:
   round up(0.07 × contracts × price × (1 − price)), using any special multiplier Kalshi
   sets for that market.
4. **One bet per event.** Kalshi groups related markets into one event (for example, all
   the temperature ranges for one city on one day). The bot may bet on at most one market
   per event, and only once. No adding to a bet later.
5. **Hold to the end.** Every bet is held until the market settles. No selling early.
6. **Only markets that settle within 30 days** of the bet.
7. **No sports markets.**
8. **Its own number first.** The bot writes down its probability before it is shown the
   market price, so the price can't sway its research.
9. **The bot decides how often to bet.** It bets only when its probability beats the price
   by more than the costs plus a safety margin. There is no minimum number of bets per day
   and no deadline.
10. **Frozen during the test.** Any change to how the bot chooses markets, estimates
    probabilities or decides to bet restarts the count at zero. If unsure whether a
    change counts, it counts. Bets from earlier versions stay in the log, labelled.
11. **Settled means settled.** Only markets that resolve YES or NO count toward the 150.
    Markets Kalshi cancels or voids are logged but don't count.
12. **No real money until Level 1 passes**, and none worth discussing until Level 2.
13. **No long shots.** The bot never buys a contract side whose average price is under
    10¢. Research on over 300,000 Kalshi contracts found cheap long shots are where the
    average trader loses the most. Betting *against* a long shot (buying the expensive
    side) is allowed.
14. **No bets far from the market** (from version 2). The bot doesn't bet when its own
    chance is more than 30 points from the market's midpoint. If another market in the same
    event passes every rule, it may bet on that one instead. In version 1, bets with gaps
    that large were the ones that lost.

## Planned for later — not part of this test

**Bot 2: bet sizing and its own prices.** Same research and probabilities as Bot 1, but
it decides how much to put on each bet and what price to offer, instead of taking
existing offers. It starts only after Bot 1 is running and producing forecasts, and its
own rules (including how to judge whether an offer would really have been filled) are
written and locked before its first bet. Bot 2 does not change Bot 1's test in any way.

## Change log

- **5 December 2026** — Added rule 13 (no long shots), agreed with Anthony before the
  first bet was placed. The bet count was 0, so nothing restarted.
- **SWITCH-DATE** — Version 2 starts, approved by Anthony. Added rule 14 (no bets more than
  30 points from the market). Research now works from the robot's research pack: up to 15
  events a day from official numbers and up to 6 from news, instead of up to 8 in all.
  Events nobody is trading are left out. The bet count restarts at 0 of 150. Version 1
  stopped at V1-SETTLED settled bets without finishing its test, so it has no pass or fail;
  its bets stay in the log, labelled v1.
