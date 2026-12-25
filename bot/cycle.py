"""One full bot cycle. GitHub runs this every hour."""
import traceback

from . import candidates, facts, forecast_scores, keys_check, publish, review_packet, scoreboard, settle, trade
from .config import FACT_SHEET_LIVE, FACTS_TEST_EVERY_HOURS
from .store import STATE, parse_time, read_json
from .store import DATA, iso, log, utcnow, write_json
import os


def fact_sheet(now):
    """Version 1: a private test copy every few hours (the facts-test tag only).
    Version 2: data/facts.md for research, rebuilt when research asks for a fresh
    one (tests/facts_request.txt) and otherwise every 6 hours."""
    state = read_json(STATE, {})
    key = "facts_built_at" if FACT_SHEET_LIVE else "facts_test_built_at"
    last = parse_time(state.get(key))
    every = 6 if FACT_SHEET_LIVE else FACTS_TEST_EVERY_HOURS
    asked = None
    if FACT_SHEET_LIVE and os.path.exists(facts.REQUEST):
        with open(facts.REQUEST, encoding="utf-8") as f:
            asked = parse_time(f.read().strip())
    fresh = last and (now - last).total_seconds() < every * 3600
    if fresh and not (asked and asked > last):
        return
    facts.run(now, live=FACT_SHEET_LIVE)
    state = read_json(STATE, {})
    state[key] = iso(now)
    write_json(STATE, state)


def run():
    now = utcnow()
    os.makedirs(DATA, exist_ok=True)
    errors = []
    for name, fn in (("settle", settle.run), ("trade", trade.run),
                     ("candidates", candidates.maybe_build), ("forecast scores", forecast_scores.run),
                     ("review packet", review_packet.run),
                     ("scoreboard", scoreboard.build),
                     ("publish", publish.run), ("keys check", keys_check.run), ("fact sheet", fact_sheet)):
        try:
            fn(now)
        except Exception:
            errors.append(name)
            log(f"ERROR in {name}:\n{traceback.format_exc()}")
    write_json(os.path.join(DATA, "last_run.json"), {"ran_at": iso(now), "errors": errors})
    log(f"cycle done ({'errors in ' + ', '.join(errors) if errors else 'no errors'})")
    return 0
