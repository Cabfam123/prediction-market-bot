"""One full bot cycle. GitHub runs this every hour."""
import traceback

from . import candidates, facts, forecast_scores, keys_check, publish, review_packet, scoreboard, settle, trade
from .config import FACT_SHEET_LIVE, FACTS_TEST_EVERY_HOURS
from .store import STATE, parse_time, read_json
from .store import DATA, iso, log, utcnow, write_json
import os


def fact_sheet(now):
    """Version 1: a test copy every few hours, published as the facts-test tag only."""
    if FACT_SHEET_LIVE:
        return  # in version 2 the sheet is built before research instead
    state = read_json(STATE, {})
    last = parse_time(state.get("facts_test_built_at"))
    if last and (now - last).total_seconds() < FACTS_TEST_EVERY_HOURS * 3600:
        return
    facts.run(now, live=False)
    state = read_json(STATE, {})
    state["facts_test_built_at"] = iso(now)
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
