"""The research pack (version 2): one short page with everything research needs.

The robot sorts the candidate list into two lanes:
- Quick lane: events the fact sheet covers. The pack shows the official numbers,
  the typical moves, each market's line and how far the latest number is from it.
  Research forecasts these from the pack alone, without searching the web.
- Deep lane: events that need news. The pack shows the rules, the markets and a
  few recent headlines from GDELT's free news index, so research starts ahead.

It NEVER includes Kalshi prices or anything worked out from them (rule 8). The
only thing it reads from Kalshi is each market's line (its strike), which is in
the rules anyway. Headlines that mention odds, betting or prediction markets are
thrown out.

Before the switch to version 2 the pack is a test copy only: the "pack-test"
git tag, which version 1's research never reads.
"""
import glob
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from . import facts as F
from . import kalshi
from .config import (DEEP_LIST, DEEP_PICK, PACK_MIN_HOURS, QUICK_LIST, QUICK_PER_TOPIC, QUICK_PICK,
                     RELOOK_DAYS)
from .store import BETS, CANDIDATES, DATA, FORECASTS, ROOT, iso, log, parse_time, read_json, read_jsonl

FORMAT = 5  # bump to rebuild the pack (and the fact sheet with it) on the next run
LIVE_MD = os.path.join(DATA, "research_pack.md")
LIVE_JSON = os.path.join(DATA, "research_pack.json")
TEST_OUT = os.path.join(ROOT, ".dashboard", "pack_test.md")
GDELT = "https://api.gdeltproject.org/api/v2/doc/doc"
HEADLINE_BUDGET_S = 150
GDELT_GAP_S = 6  # GDELT asks for one request every 5 seconds
MAX_MARKETS_SHOWN = 16

ODDS = re.compile(r"kalshi|polymarket|predictit|manifold|metaculus|prediction[- ]market|\bodds\b|betting|"
                  r"\bbettors?\b|\bbets?\b|wager|sportsbook|bookmaker|bookies|draftkings|fanduel|bet365|betmgm|"
                  r"implied probabilit|fedwatch|\bpric(?:ed|es|ing) in\b|futures (?:imply|show|point)|"
                  r"traders (?:see|price|bet)", re.I)
BAD_DOMAINS = ("kalshi", "polymarket", "predictit", "oddschecker", "covers.com", "actionnetwork", "vegasinsider",
               "oddsshark", "sportsbookreview", "manifold.markets", "metaculus")
STOP = set("""will would the a an of on in at to for by and or be is are was were with from this that than what which
who how when where whether more less above below over under end ending close closing price prices rate rates week
weekly month monthly year yearly annual day daily today tomorrow tonight new top next last first between before after
during least most much many any each per get gets hit hits reach reaches see sees issue issues make makes take
announce announces say says said number total count highest lowest high low exceed exceeds yes official officially
confirm confirmed become becomes""".split())
CALENDAR = set("""jan january feb february mar march apr april may jun june jul july aug august sep sept september oct
october nov november dec december mon monday tue tuesday wed wednesday thu thursday fri friday sat saturday sun
sunday est edt utc""".split())


# ------------------------------------------------------------------ helpers

def _settles(ev):
    ts = [parse_time(m.get("expected_settlement_time") or m.get("close_time")) for m in ev.get("markets", [])]
    ts = [t for t in ts if t]
    return min(ts) if ts else None


def _when(t, now):
    return f"{t.strftime('%a %b %d %H:%M')} UTC ({max(0, (t - now).total_seconds()) / 3600:.0f} h left)"


def _clip(text, n):
    text = re.sub(r"\s+", " ", (text or "")).strip()
    return text if len(text) <= n else text[: n - 3] + "..."


def last_looks():
    """event ticker -> time of its latest real forecast."""
    out = {}
    for path in glob.glob(os.path.join(FORECASTS, "*.json")):
        try:
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict) or d.get("dry_run"):
            continue
        t = parse_time(d.get("made_at"))
        for fc in d.get("forecasts") or []:
            et = fc.get("event_ticker") if isinstance(fc, dict) else None
            if et and t and (et not in out or t > out[et]):
                out[et] = t
    return out


def subsections(md):
    """Fact-sheet topic heading -> its lines (without the events list line)."""
    out, cur = {}, None
    for line in md.splitlines():
        if line.startswith("### "):
            cur = line[4:].strip()
            out[cur] = []
        elif line.startswith("## "):
            cur = None
        elif cur is not None and line.strip() and not line.startswith("- Events on today's list"):
            out[cur].append(line)
    return out


class Strikes:
    """Fetches each event's lines: market ticker -> strike fields. Only those fields are kept:
    no prices (rule 8). Stops asking after 3 failures in a row, so an outage can't use up the run."""

    def __init__(self):
        self.failed_in_a_row = 0

    def get(self, event_ticker):
        if self.failed_in_a_row >= 3:
            return {}
        try:
            data = kalshi.get("/markets", {"event_ticker": event_ticker, "limit": 200}, retries=2)
        except kalshi.KalshiError:
            self.failed_in_a_row += 1
            return {}
        self.failed_in_a_row = 0
        return {m.get("ticker"): {k: m.get(k) for k in ("strike_type", "floor_strike", "cap_strike")}
                for m in data.get("markets") or []}


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _g(x):
    return f"{x:,.12g}"  # every digit of the line: 2,600,000 and 3.335, never 2.6e+06


def _line(k):
    """(type, low end, high end) of a market's line, or None if it isn't a plain number."""
    t, lo, hi = (k or {}).get("strike_type"), _f((k or {}).get("floor_strike")), _f((k or {}).get("cap_strike"))
    if t in ("greater", "greater_or_equal") and lo is not None:
        return t, lo, None
    if t in ("less", "less_or_equal") and hi is not None:
        return t, None, hi
    if t == "between" and lo is not None and hi is not None:
        return t, lo, hi
    return None


def line_text(k):
    """A market's exact line in words, straight from Kalshi's strike fields."""
    ln = _line(k)
    if not ln:
        return None
    t, lo, hi = ln
    return {"greater": lambda: f"above {_g(lo)}", "greater_or_equal": lambda: f"{_g(lo)} or above",
            "less": lambda: f"below {_g(hi)}", "less_or_equal": lambda: f"{_g(hi)} or below",
            "between": lambda: f"{_g(lo)} to {_g(hi)}"}[t]()


def says_line(yes, k):
    """True when the YES wording already states the exact line ("Above 1.4325"), so printing it again
    would only cost usage. "100 or above" against a line of "above 100" is not the same, and stays."""
    ln = _line(k)
    if not ln:
        return False
    t, lo, hi = ln
    y = (yes or "").lower()
    nums = [float(n.replace(",", "")) for n in re.findall(r"-?\d[\d,]*(?:\.\d+)?|-?\.\d+", y)]
    if t == "between":
        return nums == [lo, hi]
    words = {"greater": r"^(?:above|more than|over)\b", "greater_or_equal": r"^at least\b|\bor (?:above|more|higher)\b",
             "less": r"^(?:below|less than|under)\b", "less_or_equal": r"^at most\b|\bor (?:below|less|lower)\b"}
    return nums == [lo if hi is None else hi] and bool(re.search(words[t], y))


RULE_LINE = re.compile(r"\bis ((?:greater|less|above|below|between|at least|at most)\b.{1,90}?)"
                       r"(?: according to\b|,? then the market\b)")


def rule_line(m):
    """A market's line from its own rules, for the "change" markets whose strike fields Kalshi
    leaves blank ("Small decrease": greater than -1.5 and less than or equal to -0.5 cents)."""
    g = RULE_LINE.search(re.sub(r"\s+", " ", m.get("rules_primary") or ""))
    return g.group(1) if g and re.search(r"\d", g.group(1)) else None


def distance(value, k, label="latest"):
    """How far the latest number (or forecast) is from a market's line, in words."""
    ln = _line(k)
    if value is None or not ln:
        return None
    _, lo, hi = ln
    edge = lo if hi is None else hi
    if value and edge and not 0.01 < abs(value / edge) < 100:
        return None  # different units, such as thousands of barrels against a line in millions
    if lo is not None and hi is not None:
        if lo <= value <= hi:
            return f"{label} is inside it"
        d = value - hi if value > hi else value - lo
    else:
        d = value - edge
    gap = round(abs(d), 4)
    if not gap:
        return f"{label} is right on it"
    return f"{label} is {F._num(gap)} {'above' if d > 0 else 'below'} it"


CHANGE = re.compile(r"\b(?:chang(?:e|es|ed)|increas(?:e|es|ed)|decreas(?:e|es|ed))\b", re.I)


def about_change(e, ks):
    """True when the markets are about how much a number changes, not its level, so the distance
    from the latest level to the line would mean nothing."""
    texts = [e.get("event_title")]
    for m in e.get("markets", []):
        texts += [m.get("title"), m.get("yes_means")]
    if any(CHANGE.search(t or "") for t in texts):
        return True
    return any((_f(k.get(s)) or 0) < 0 for k in (ks or {}).values() for s in ("floor_strike", "cap_strike"))


# ---------------------------------------------------------------- headlines

class _Clock:
    def __init__(self):
        self.start, self.last, self.calls, self.busy = time.time(), 0.0, 0, False

    def left(self):
        return HEADLINE_BUDGET_S - (time.time() - self.start)


PRICE_CATEGORIES = ("Commodities", "Financials", "Crypto")


def query_words(title, category=None):
    """Up to 3 search words from an event title: names first, then the longest other words.
    One word alone finds mostly unrelated stories, so it gets "price" for price markets
    and is otherwise not searched."""
    names, other = [], []
    for i, w in enumerate(re.findall(r"[A-Za-z][A-Za-z0-9']*", title or "")):
        w = re.sub(r"'s$", "", w).strip("'")
        lw = w.lower()
        if "'" in w or lw in STOP or lw in CALENDAR or len(w) < 3 or (len(w) == 3 and not w.isupper()):
            continue
        if lw in (x.lower() for x in names + other):
            continue
        (names if (w.isupper() or (w[0].isupper() and i > 0)) else other).append(w)
    other.sort(key=len, reverse=True)
    words = (names[:2] + other)[:3]
    if len(words) == 1:
        return words + ["price"] if category in PRICE_CATEGORIES else []
    return words


def _gdelt(params, clock):
    """One GDELT request, spaced at least GDELT_GAP_S after the previous one finished;
    one retry after a pause if GDELT says to slow down (HTTP 429)."""
    for attempt in (1, 2):
        if clock.busy:
            raise TimeoutError("the news index was busy earlier in this run")
        if clock.left() < 25:
            raise TimeoutError("out of time this run")
        wait = (GDELT_GAP_S if attempt == 1 else 15) - (time.time() - clock.last)
        if wait > 0:
            time.sleep(wait)
        req = urllib.request.Request(GDELT + "?" + urllib.parse.urlencode(params), headers={"User-Agent": F.UA})
        clock.calls += 1
        try:
            with urllib.request.urlopen(req, timeout=min(25, max(5, clock.left() - 5))) as resp:
                body = resp.read().decode("utf-8", "replace")
            return json.loads(body).get("articles") or []
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt == 2:
                clock.busy = True  # GitHub's computers share addresses; when GDELT turns them away, stop asking
            if e.code != 429 or attempt == 2:
                raise
        finally:
            clock.last = time.time()


def headlines(title, clock, since=None, n=4, category=None):
    """Up to n recent English headlines for an event title, newest first, odds stories removed.
    Returns (list, note). Each item: {"date", "domain", "title"}."""
    words = query_words(title, category)
    if not words:
        return [], "the title is too vague to search"
    params = {"query": " ".join(words) + " sourcelang:english", "mode": "artlist", "maxrecords": "25",
              "format": "json", "timespan": "4d", "sort": "datedesc"}
    try:
        arts = _gdelt(params, clock)
    except urllib.error.HTTPError as e:
        return [], f"not available this run (HTTP {e.code})"
    except TimeoutError as e:
        return [], f"not fetched: {e}"
    except Exception as e:  # GDELT down, slow, or answered with a text message
        return [], f"not available this run ({type(e).__name__})"
    out, seen = [], set()
    for a in arts:
        t, dom = _clip(a.get("title"), 120), (a.get("domain") or "").lower()
        if not t or ODDS.search(t) or any(b in dom for b in BAD_DOMAINS):
            continue
        key = t.lower()[:60]
        if key in seen:
            continue
        seen.add(key)
        try:
            when = datetime.strptime(a.get("seendate", ""), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if since and when <= since:
            continue
        out.append({"date": when, "domain": dom, "title": t})
        if len(out) >= n:
            break
    return out, (f"searched for: {' '.join(words)}" if out else f"none found for: {' '.join(words)}")


# -------------------------------------------------------------------- build

def stale_days(info, now):
    """Days old, for a daily number that should be fresh (a live price) but is not; else 0."""
    if (info or {}).get("freq") != "daily" or not info.get("as_of"):
        return 0
    try:
        age = (now.date() - datetime.strptime(info["as_of"], "%Y-%m-%d").date()).days
    except ValueError:
        return 0
    return age if age > 2 else 0


def select(events, covered, looks, now, bet_on=()):
    """Splits the candidate list into the quick lane and the deep lane. No prices are used."""
    soon = now + timedelta(hours=PACK_MIN_HOURS)
    recent = now - timedelta(days=RELOOK_DAYS)
    ok, too_soon = [], 0
    for e in events:
        if e["event_ticker"] in bet_on:
            continue  # one bet per event (rule 4): researching it again could not lead to a bet
        st = _settles(e)
        if not st:
            continue
        if st < soon:
            too_soon += 1
            continue
        ok.append((st, e))
    ok.sort(key=lambda x: x[0])
    relook = lambda e: looks.get(e["event_ticker"]) is not None and looks[e["event_ticker"]] > recent
    # Quick lane: soonest first; up-to-date numbers before stale ones, new events before re-looks;
    # at most QUICK_PER_TOPIC per topic.
    quick, per_topic = [], {}
    pool = [e for _, e in ok if e["event_ticker"] in covered]
    rank = {e["event_ticker"]: (relook(e), stale_days(covered[e["event_ticker"]], now) > 0, i) for i, e in enumerate(pool)}
    for e in sorted(pool, key=lambda e: rank[e["event_ticker"]]):
        topic = covered[e["event_ticker"]]["topic"]
        if len(quick) < QUICK_LIST and per_topic.get(topic, 0) < QUICK_PER_TOPIC:
            quick.append(e)
            per_topic[topic] = per_topic.get(topic, 0) + 1
    # Deep lane: fresh events, one category at a time so the list stays varied.
    rest = [e for _, e in ok if e["event_ticker"] not in covered]
    buckets = {}
    for e in rest:
        if not relook(e):
            buckets.setdefault(e.get("category") or "Other", []).append(e)
    deep = []
    while len(deep) < DEEP_LIST and any(buckets.values()):
        for cat in sorted(buckets, key=lambda c: _settles(buckets[c][0]) if buckets[c] else now + timedelta(days=999)):
            if buckets[cat] and len(deep) < DEEP_LIST:
                deep.append(buckets[cat].pop(0))
    relooks = [e for e in rest if relook(e)]
    return quick, deep, relooks, too_soon, len(pool), len(rest)


def _markets_lines(e, ks=None, value=None, label="latest"):
    out = []
    ms = e.get("markets", [])
    change = about_change(e, ks)
    for m in ms[:MAX_MARKETS_SHOWN]:
        bits = [f"  - `{m.get('market_ticker')}` · YES: {_clip(m.get('yes_means') or m.get('title'), 90)}"]
        k = (ks or {}).get(m.get("market_ticker"))
        line, d = line_text(k) or (rule_line(m) if change else None), distance(value, k, label)
        if line and not says_line(m.get("yes_means"), k):
            bits.append(f"line: {line}")
        if d:
            bits.append(d)
        out.append(" · ".join(bits))
    if len(ms) > MAX_MARKETS_SHOWN:
        out.append(f"  - ...and {len(ms) - MAX_MARKETS_SHOWN} more markets: print them from data/candidates.json if needed.")
    return out


def _head(e, now, looks):
    st = _settles(e)
    src = ", ".join(s for s in (e.get("settlement_sources") or []) if s)[:120]
    sub = f" ({_clip(e.get('event_sub_title'), 80)})" if e.get("event_sub_title") else ""
    lines = [f"- **`{e['event_ticker']}`** {_clip(e.get('event_title'), 120)}{sub}",
             f"  Settles {_when(st, now)}" + (f" · source: {src}" if src else "")
             + (" · one answer only (the markets are mutually exclusive)" if e.get("mutually_exclusive") else "")]
    if e["event_ticker"] in looks:
        lines.append(f"  Looked at before on {looks[e['event_ticker']].strftime('%b %d')}.")
    ms = e.get("markets", [])
    if ms:
        lines.append(f"  Rules (first market): {_clip(ms[0].get('rules_primary'), 320)}")
    return lines


def build(now, md, meta):
    doc = read_json(CANDIDATES, {})
    events = doc.get("events", [])
    covered = meta.get("events") or {}  # events the sheet has numbers for; the rest go to the deep lane
    looks = last_looks()
    bet_on = {b.get("event_ticker") for b in read_jsonl(BETS)} & {e["event_ticker"] for e in events}
    quick, deep, relooks, too_soon, n_quick_pool, n_rest = select(events, covered, looks, now, bet_on)
    subs = subsections(md)
    lines_of = Strikes()
    own = {ln for info in covered.values() for ln in info.get("lines") or []}  # lines that belong to one event

    out = [f"# Research pack - {iso(now)}", "",
           "Version 2's short list, made by the robot from today's candidate list and fact sheet. "
           "No prediction-market prices anywhere on this page (rule 8). A market's exact line is printed "
           "when its YES wording doesn't already state it.", "",
           f"- **Quick lane:** forecast up to **{QUICK_PICK}** of the {len(quick)} events below from the numbers "
           "on this page. No web search (see the instructions for the one exception).",
           f"- **Deep lane:** forecast up to **{DEEP_PICK}** of the events below. These need news: start from "
           "the headlines, then search the web.",
           f"- Fact sheet built {meta.get('built_at', '?')}; candidate list {doc.get('generated_at', '?')}.", ""]

    out += ["## Quick lane", ""]
    if not quick:
        out += ["No events on today's list are covered by the fact sheet.", ""]
    by_topic = {}
    for e in quick:
        by_topic.setdefault(covered[e["event_ticker"]]["topic"], []).append(e)
    for topic, evs in by_topic.items():
        out.append(f"### {topic}")
        days = {covered[e["event_ticker"]].get("window") for e in evs} - {None}
        for ln in subs.get(topic, []):
            over = re.match(r"\s*- Over (\d+) day", ln)
            if ln not in own and not (over and days and int(over.group(1)) not in days):
                out.append(ln)
        out.append("")
        for e in evs:
            info = covered[e["event_ticker"]]
            out += _head(e, now, looks)
            out += ["  " + ln.lstrip() for ln in info.get("lines") or []]
            value = info.get("value")
            if value is not None and not info.get("lines") and not subs.get(topic):  # else it is just above
                out.append(f"  Latest {info.get('what') or 'number'}: **{info.get('show') or F._num(value)}**"
                           + (f" ({info['as_of']})" if info.get("as_of") else "") + ".")
            old = stale_days(info, now)
            ks = lines_of.get(e["event_ticker"])
            if about_change(e, ks):
                value = None  # the line is a change; the latest level can't be compared with it
                out.append("  Note: these markets are about the change, not the level, so no distance is shown.")
            if old:
                value = None  # an old number's distance to a live-price line misleads
                out.append(f"  Note: this number is {old} days old, so no distance is shown. The market settles on a "
                           "live price: one web search for today's value is allowed.")
            label = "the forecast" if (info.get("what") or "").startswith("NWS") else "latest"
            out += _markets_lines(e, ks, value, label)
            out.append("")

    out += ["## Deep lane", ""]
    clock = _Clock()
    shown = 0
    note_at, without = len(out), 0
    for e in deep:
        hs, note = headlines(e.get("event_title"), clock, category=e.get("category"))
        out += _head(e, now, looks) + _markets_lines(e, lines_of.get(e["event_ticker"]))
        without += not hs
        out += ([f"  Recent headlines ({note}):"] if hs else []) + [f"  - {h['date'].strftime('%b %d')} · {h['domain']} · {h['title']}" for h in hs]
        out.append("")
        shown += 1
    if without:
        out[note_at:note_at] = [f"No recent headlines were found for {without} of these {len(deep)} events: search as usual.", ""]
    added = 0
    for e in relooks:  # re-looks only when there is news since the last look
        if shown >= DEEP_LIST or clock.left() < 25:
            break
        hs, note = headlines(e.get("event_title"), clock, since=looks.get(e["event_ticker"]), category=e.get("category"))
        if not hs:
            continue
        out += _head(e, now, looks) + _markets_lines(e, lines_of.get(e["event_ticker"]))
        out += [f"  News since the last look ({note}):"] + [f"  - {h['date'].strftime('%b %d')} · {h['domain']} · {h['title']}" for h in hs]
        out.append("")
        shown, added = shown + 1, added + 1
        deep.append(e)

    out += ["## Left out today", "",
            f"- {too_soon} events settle within {PACK_MIN_HOURS} hours.",
            f"- {len(bet_on)} events were used already (one bet per event).",
            f"- {max(0, n_quick_pool - len(quick))} more events the fact sheet covers (the quick lane keeps the "
            f"soonest {QUICK_LIST}, at most {QUICK_PER_TOPIC} per topic). The full fact sheet is in data/facts.md.",
            f"- {max(0, n_rest - len(deep))} more events that need news (fresh ones first; {len(relooks) - added} "
            f"were looked at in the last {RELOOK_DAYS} days with no news found since).",
            f"- Headlines: {clock.calls} searches of GDELT's free news index"
            + (" (it turned the robot away this run, so some events have none: search as usual)." if clock.busy else "."), ""]
    pack_meta = {"built_at": iso(now), "facts_built_at": meta.get("built_at"),
                 "candidates_generated_at": doc.get("generated_at"),
                 "quick": [e["event_ticker"] for e in quick], "deep": [e["event_ticker"] for e in deep],
                 "limits": {"quick": QUICK_PICK, "deep": DEEP_PICK}}
    return "\n".join(out) + "\n", pack_meta


def run(now, live, md, meta):
    t0 = time.time()
    text, pack_meta = build(now, md, meta)
    if live:
        with open(LIVE_MD, "w", encoding="utf-8") as f:
            f.write(text)
        with open(LIVE_JSON, "w", encoding="utf-8") as f:
            json.dump(pack_meta, f, indent=1)
    else:
        os.makedirs(os.path.dirname(TEST_OUT), exist_ok=True)
        with open(TEST_OUT, "w", encoding="utf-8") as f:
            f.write(text)
        from . import publish
        publish.tag("pack-test", TEST_OUT)
    log(f"pack: {'live' if live else 'test'} pack built, {len(pack_meta['quick'])} quick and "
        f"{len(pack_meta['deep'])} deep events, {len(text) // 1000} KB, {time.time() - t0:.0f}s")
