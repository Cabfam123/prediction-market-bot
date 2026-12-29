# Switching to version 2

Everything here is prepared and **not in use**. Do this only after Anthony's
explicit yes, given after the full practice run. It stops version 1 and restarts
the count at 0. Do it well away from 10:43 AM Pacific, when research runs.

1. If he picked a different number of events, change `QUICK_PICK` and `DEEP_PICK`
   in `bot/config.py` (the lists follow on their own) and the "15", "6" and "21"
   in `switch/SUCCESS-RULES.md` and `switch/bots.json`.
2. Fill in `SWITCH-DATE` and `V1-SETTLED` in those two files.
3. In **one commit** to `main`: `bot/config.py` with `VERSION = "v2"`,
   `switch/SUCCESS-RULES.md` as `SUCCESS-RULES.md`, `switch/bots.json` as
   `bot/bots.json`, and `HANDOFF.md`.
4. Straight after, set the daily research task's prompt
   (`trig_01G7LYvdRELNuDhgbvHLcTAE`) to `switch/daily-task-prompt.txt`. It is the
   same single task, so version 1 and version 2 never both use tokens.
5. Check the robot's run: no errors, `data/research_pack.json` exists, the
   dashboard shows version 2 at 0 of 150 and version 1 as Retired with its record.
6. Check the first real research run the next day.

**Removing version 1.** Anthony wants it gone after the switch. The switch itself
ends its token use. Its bets stay in `data/bets.jsonl` (success rule 1: nothing is
deleted) and its last open bets still settle. Once they have, ask whether he also
wants its card off the dashboard, then remove `bot1-v1` from `bot/bots.json` and
delete `RESEARCH-INSTRUCTIONS.md`.
