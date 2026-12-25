"""One full bot cycle. GitHub runs this every hour."""
import traceback

from . import candidates, forecast_scores, keys_check, publish, review_packet, scoreboard, settle, trade
from .store import DATA, iso, log, utcnow, write_json
import os


def run():
    now = utcnow()
    os.makedirs(DATA, exist_ok=True)
    errors = []
    for name, fn in (("settle", settle.run), ("trade", trade.run),
                     ("candidates", candidates.maybe_build), ("forecast scores", forecast_scores.run),
                     ("review packet", review_packet.run),
                     ("scoreboard", scoreboard.build),
                     ("publish", publish.run), ("keys check", keys_check.run)):
        try:
            fn(now)
        except Exception:
            errors.append(name)
            log(f"ERROR in {name}:\n{traceback.format_exc()}")
    write_json(os.path.join(DATA, "last_run.json"), {"ran_at": iso(now), "errors": errors})
    log(f"cycle done ({'errors in ' + ', '.join(errors) if errors else 'no errors'})")
    return 0
