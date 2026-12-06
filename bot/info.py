"""Event and series details (category, fee multiplier), cached between runs."""
from . import kalshi
from .store import EVENT_CACHE, SERIES_CACHE, read_json, write_json


class Info:
    def __init__(self):
        self.events = read_json(EVENT_CACHE, {})
        self.series = read_json(SERIES_CACHE, {})
        self.dirty = False

    def event(self, event_ticker):
        if event_ticker not in self.events:
            ev = kalshi.event(event_ticker)
            self.events[event_ticker] = {
                "title": ev.get("title", ""),
                "sub_title": ev.get("sub_title", ""),
                "category": ev.get("category", ""),
                "series_ticker": ev.get("series_ticker", ""),
                "mutually_exclusive": bool(ev.get("mutually_exclusive")),
                "settlement_sources": [s.get("name", "") for s in (ev.get("settlement_sources") or [])][:8],
            }
            self.dirty = True
        return self.events[event_ticker]

    def series_info(self, series_ticker):
        if not series_ticker:
            return {"fee_type": "unknown", "fee_multiplier": 1.0, "category": ""}
        if series_ticker not in self.series:
            s = kalshi.series(series_ticker)
            try:
                mult = float(s.get("fee_multiplier", 1) or 1)
            except (TypeError, ValueError):
                mult = 1.0
            self.series[series_ticker] = {
                "fee_type": s.get("fee_type", "unknown"),
                "fee_multiplier": mult,
                "category": s.get("category", ""),
            }
            self.dirty = True
        return self.series[series_ticker]

    def save(self):
        if self.dirty:
            write_json(EVENT_CACHE, self.events)
            write_json(SERIES_CACHE, self.series)
            self.dirty = False
