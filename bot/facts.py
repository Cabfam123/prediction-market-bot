"""The daily fact sheet (version 2): official numbers gathered by the robot.

For the topics on the current research list, the robot fetches official data
from free public sources (FRED, EIA, the European Central Bank, the Treasury,
TSA, AAA, the National Weather Service and Open-Meteo), works out how much each number usually moves
over the time left ("typical moves"), and writes one short page for research.

It NEVER includes Kalshi prices or anything worked out from them (rule 8).
Every number carries its source and date. A source that fails is named as
missing, and research looks that topic up the usual way.

Before the switch to version 2 this runs in test mode: the page is published
as the "facts-test" git tag only, so version 1's research never sees it.
"""
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .store import CANDIDATES, DATA, ROOT, append_jsonl, iso, log, read_json, read_jsonl

UA = "prediction-market-bot/2 (paper-trading research; https://github.com/Cabfam123/prediction-market-bot)"
TIME_BUDGET_S = 240
HISTORY_DIR = os.path.join(DATA, "facts_history")
AAA_HISTORY = os.path.join(HISTORY_DIR, "aaa.jsonl")
TEST_OUT = os.path.join(ROOT, ".dashboard", "facts_test.md")
REQUEST = os.path.join(ROOT, "tests", "facts_request.txt")  # research writes the time it asked for a fresh sheet
LIVE_MD = os.path.join(DATA, "facts.md")
LIVE_JSON = os.path.join(DATA, "facts.json")

_started = [0.0]


class Missing(Exception):
    pass


# What the sheet knows about each event it covers, for version 2's research pack:
# the topic heading, the latest number and its date, and any line that is about
# that event alone. Official numbers only, never prices.
_REG = {}


def _note(evs, topic, value=None, as_of=None, what=None, lines=None, freq=None, show=None,
          windows=None):
    """`show` is the value as text, for numbers that need more digits than _num gives.
    `windows` is event ticker -> the number of days its typical-moves line should cover."""
    for e in evs:
        t = e["event_ticker"] if isinstance(e, dict) else e
        _REG[t] = {"topic": topic, "value": value, "as_of": as_of, "what": what, "lines": lines or [], "freq": freq,
                   "show": show, "window": (windows or {}).get(t)}


def _short(name):
    return name.split(",")[0].split(" (")[0]


def _left():
    return TIME_BUDGET_S - (time.time() - _started[0])


def _get(url, params=None, headers=None, as_json=True, timeout=20):
    if _left() < 5:
        raise Missing("out of time this run")
    if params:
        url = url + ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    h = {"User-Agent": UA, "Accept": "application/json" if as_json else "text/html,*/*"}
    h.update(headers or {})
    req = urllib.request.Request(url, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raise Missing(f"HTTP {e.code}")  # never str(e): the address may carry a key
    except Exception as e:
        raise Missing(type(e).__name__)
    return json.loads(body) if as_json else body


# ----------------------------------------------------------------- statistics

def _pct(vals, q):
    s = sorted(vals)
    if not s:
        return None
    k = (len(s) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def moves(series, days, years=2):
    """How much the number changed over `days` days, and its biggest rise and
    fall within such a window, across the last `years` years of `series`
    [(date, value)] sorted oldest first. None if there is too little history."""
    if not series or days <= 0:
        return None
    last = series[-1][0]
    start = last - timedelta(days=365 * years)
    pts = [(d, v) for d, v in series if d >= start]
    dates = [d for d, _ in pts]
    ch, up, down = [], [], []
    j = 0
    for i, (d, v) in enumerate(pts):
        target = d + timedelta(days=days)
        if target > last:
            break
        j = max(j, i + 1)
        while j < len(pts) and dates[j] < target:
            j += 1
        if j >= len(pts):
            break
        window = [x for _, x in pts[i:j + 1]]
        ch.append(pts[j][1] - v)
        up.append(max(window) - v)
        down.append(min(window) - v)
    if len(ch) < 20:
        return None
    return {"n": len(ch), "change": [_pct(ch, q) for q in (0.1, 0.25, 0.5, 0.75, 0.9)],
            "rise90": _pct(up, 0.9), "rise50": _pct(up, 0.5),
            "fall90": _pct(down, 0.1), "fall50": _pct(down, 0.5)}


def _num(v):
    """A plain number for people: 214,000 rather than 2.14e+05, 4.21 rather than 4.2100."""
    if v is None:
        return "?"
    if abs(v) >= 1000:
        return f"{v:,.0f}"
    if abs(v) >= 100:
        return f"{v:,.1f}"
    return f"{v:.4g}"


def _fmt(v, unit):
    if v is None:
        return "?"
    if unit == "%":
        return f"{v:+.2f} pts"
    if unit == "$":
        return f"{'+' if v >= 0 else '-'}${abs(v):.2f}"
    if unit == "c":
        return f"{v * 100:+.1f}¢"
    if unit == "k":
        return f"{v:+,.0f}"
    return f"{v:+.3g}"


def moves_lines(series, days_list, unit, label):
    out = []
    for days in sorted(set(days_list))[:6]:
        m = moves(series, days)
        if not m:
            continue
        lo, q1, med, q3, hi = m["change"]
        out.append(f"  - Over {days} day{'s' if days != 1 else ''} ({label}, last 2 years, {m['n']} windows): "
                   f"middle half of changes {_fmt(q1, unit)} to {_fmt(q3, unit)}; 8 in 10 between "
                   f"{_fmt(lo, unit)} and {_fmt(hi, unit)}. Biggest rise within the window: typically "
                   f"{_fmt(m['rise50'], unit)}, 1 in 10 times {_fmt(m['rise90'], unit)} or more. Biggest fall: "
                   f"typically {_fmt(m['fall50'], unit)}, 1 in 10 times {_fmt(m['fall90'], unit)} or worse.")
    return out


# --------------------------------------------------------------- the topics

def _series_of(event_ticker):
    return event_ticker.split("-", 1)[0]


FRED_TOPICS = [
    # (prefixes, FRED series id, name, unit for moves, frequency label)
    (("KXJOBLESSCLAIMS",), "ICSA", "Initial jobless claims, seasonally adjusted (Labor Department)", "k", "weekly"),
    (("KXCONTCLAIMS",), "CCSA", "Continuing jobless claims, seasonally adjusted (Labor Department)", "k", "weekly"),
    (("KXMORTGAGE",), "MORTGAGE30US", "30-year fixed mortgage rate, % (Freddie Mac)", "%", "weekly"),
    (("KXBALANCESHEET",), "WALCL", "Fed balance sheet, total assets, $ millions (Federal Reserve)", "k", "weekly"),
    (("KX10Y", "KXUST10", "KXNOTE10Y"), "DGS10", "10-year Treasury yield, % (Federal Reserve H.15)", "%", "daily"),
    (("KX2YR", "KXUST2"), "DGS2", "2-year Treasury yield, % (Federal Reserve H.15)", "%", "daily"),
    (("KX5YR", "KXUST5"), "DGS5", "5-year Treasury yield, % (Federal Reserve H.15)", "%", "daily"),
    (("KX7YR", "KXUST7"), "DGS7", "7-year Treasury yield, % (Federal Reserve H.15)", "%", "daily"),
    (("KX30YR", "KXUST30"), "DGS30", "30-year Treasury yield, % (Federal Reserve H.15)", "%", "daily"),
    (("KXWTI",), "DCOILWTICO", "WTI crude oil spot price, $ per barrel (EIA via FRED)", "$", "daily"),
    (("KXBRENT",), "DCOILBRENTEU", "Brent crude oil spot price, $ per barrel (EIA via FRED)", "$", "daily"),
    (("KXNATGAS",), "DHHNGSP", "Henry Hub natural gas spot price, $ per million Btu (EIA via FRED)", "$", "daily"),
    (("KXEURUSD",), "DEXUSEU", "US dollars per euro (Federal Reserve H.10, published with a lag)", "x", "daily"),
    (("KXUSDCAD",), "DEXCAUS", "Canadian dollars per US dollar (Federal Reserve H.10, published with a lag)", "x", "daily"),
    (("KXAUDUSD",), "DEXUSAL", "US dollars per Australian dollar (Federal Reserve H.10, published with a lag)", "x", "daily"),
    (("KXNZDUSD",), "DEXUSNZ", "US dollars per New Zealand dollar (Federal Reserve H.10, published with a lag)", "x", "daily"),
    (("KXUSDJPY",), "DEXJPUS", "Japanese yen per US dollar (Federal Reserve H.10, published with a lag)", "x", "daily"),
    (("KXUSDMXN",), "DEXMXUS", "Mexican pesos per US dollar (Federal Reserve H.10, published with a lag)", "x", "daily"),
]
FED_PREFIXES = ("KXFED", "KXRATECUT", "KXLARGECUT", "KXEMERCUTS", "KXZERORATE")
MONTHLY_TOPICS = [
    (("KXCPI",), "CPIAUCSL", "Consumer price index, all items (BLS)"),
    (("KXCPICORE", "KXCORECPI"), "CPILFESL", "Core consumer price index, excluding food and energy (BLS)"),
    (("KXU3", "KXUNEMP"), "UNRATE", "Unemployment rate, % (BLS)"),
    (("KXPAYROLLS", "KXJOBS"), "PAYEMS", "Nonfarm payrolls, thousands (BLS)"),
]
EIA_GAS_AREAS = {"US": "NUS", "CA": "SCA", "CO": "SCO", "FL": "SFL", "MA": "SMA", "MN": "SMN", "NY": "SNY",
                 "OH": "SOH", "TX": "STX", "WA": "SWA"}
STATE_NAMES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky",
    "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire",
    "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina", "ND": "North Dakota",
    "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island",
    "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont",
    "VA": "Virginia", "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming"}


def _settle_date(ev):
    times = [m.get("expected_settlement_time") or m.get("close_time") for m in ev.get("markets", [])]
    times = [t for t in times if t]
    if not times:
        return None
    try:
        return datetime.fromisoformat(min(times).replace("Z", "+00:00"))
    except ValueError:
        return None


def _windows(last_date, evs, now, freq):
    """(event ticker -> days its number has left to move, a note for the label). Counted from the number's
    date, or from today when a daily number is days old: research then looks up today's value itself."""
    old = freq == "daily" and (now.date() - last_date).days > 2
    w = {e["event_ticker"]: _days_until(now.date() if old else last_date, e) for e in evs}
    return {t: d for t, d in w.items() if d}, freq + (", counted from today" if old else "")


def _days_until(last_date, ev):
    st = _settle_date(ev)
    if not st or not last_date:
        return None
    return max(1, (st.date() - last_date).days)


# --------------------------------------------------------------------- FRED

def fred(series_id, start):
    key = os.environ.get("FRED_API_KEY", "").strip()
    if not key:
        raise Missing("no FRED key")
    d = _get("https://api.stlouisfed.org/fred/series/observations",
             {"series_id": series_id, "api_key": key, "file_type": "json", "observation_start": start})
    out = []
    for o in d.get("observations", []):
        try:
            out.append((datetime.strptime(o["date"], "%Y-%m-%d").date(), float(o["value"])))
        except (ValueError, KeyError):
            continue
    if not out:
        raise Missing("no observations")
    return out


# Today's exchange rates. FRED's copy of the Fed's H.10 rates runs about a week late, so the
# latest number comes from the European Central Bank's daily reference rates (free to reuse if
# the source is named). The ECB quotes everything per euro, so pairs without the euro are worked
# out from two of its rates. FRED still supplies the history for typical moves.
ECB = "https://www.ecb.europa.eu"
ECB_PATH = "/stats/eurofxref/eurofxref-daily.xml"
ECB_PAIRS = {  # FRED series -> the same rate worked out from the ECB's euro rates
    "DEXUSEU": lambda r: r["USD"],
    "DEXCAUS": lambda r: r["CAD"] / r["USD"],
    "DEXJPUS": lambda r: r["JPY"] / r["USD"],
    "DEXMXUS": lambda r: r["MXN"] / r["USD"],
    "DEXUSAL": lambda r: r["USD"] / r["AUD"],
    "DEXUSNZ": lambda r: r["USD"] / r["NZD"],
}


def ecb_rates():
    """(date, {currency: units per euro}) from the ECB's daily file."""
    if not _robots_ok(ECB, ECB_PATH):
        raise Missing("the ECB's site asks robots not to read it")
    time.sleep(5)  # its robots.txt asks for 5 seconds between requests
    xml = _get(ECB + ECB_PATH, as_json=False)
    day = re.search(r"""time=['"](\d{4}-\d{2}-\d{2})['"]""", xml)
    rates = {c: float(v) for c, v in
             re.findall(r"""currency=['"]([A-Z]{3})['"]\s+rate=['"]([0-9.]+)['"]""", xml)}
    if not day or not rates.get("USD"):
        raise Missing("no rates in the file")
    return datetime.strptime(day.group(1), "%Y-%m-%d").date(), rates


def _rate(v):
    """Exchange rates need more digits than _num gives: 1.4350, 162.57."""
    return f"{v:.4f}" if v < 50 else f"{v:.2f}"


def fx_sections(events, start, now):
    """The currency topics: the ECB's rate as the latest number, FRED for the history."""
    lines, covered = [], set()
    topics = [(t, [e for e in events if _series_of(e["event_ticker"]).startswith(t[0])])
              for t in FRED_TOPICS if t[1] in ECB_PAIRS]
    topics = [(t, evs) for t, evs in topics if evs]
    if not topics:
        return lines, covered
    try:
        ecb_day, rates = ecb_rates()
        ecb_problem = None
    except Missing as m:
        ecb_day, rates, ecb_problem = None, {}, str(m)
    for (_, sid, name, unit, freq), evs in topics:
        try:
            s = fred(sid, start)
        except Missing as m:
            s, fred_problem = [], str(m)
        try:
            now_v = ECB_PAIRS[sid](rates)
        except (KeyError, ZeroDivisionError):
            now_v = None
        lines.append(f"### {name}")
        if now_v is not None and (not s or ecb_day >= s[-1][0]):
            last_d, last_v = ecb_day, now_v
            how = "" if sid == "DEXUSEU" else ", worked out by the robot from its euro rates"
            lines.append(f"- Latest: **{_rate(last_v)}** for {last_d.isoformat()} (source: ECB euro reference rates{how}; "
                         "set about 14:15 Frankfurt time).")
        elif s:
            last_d, last_v = s[-1]
            lines.append(f"- Latest: **{_rate(last_v)}** for {last_d.isoformat()} (FRED series {sid}, {freq})."
                         + (f" The ECB's newer rate was not available this run ({ecb_problem})." if ecb_problem else ""))
        else:
            lines += [f"- Not available this run (FRED: {fred_problem}; ECB: {ecb_problem}). Look it up as usual.", ""]
            continue
        win, label = _windows(last_d, evs, now, freq)
        if s:
            lines.append(f"- Earlier values (FRED series {sid}): "
                         + ", ".join(f"{d.strftime('%b %d')}: {_rate(v)}" for d, v in s[-6:]) + ".")
            lines += moves_lines(s, win.values(), unit, label)
        else:
            lines.append(f"- History and typical moves not available this run (FRED: {fred_problem}).")
        lines += ["- Events on today's list: " + ", ".join(e["event_ticker"] for e in evs[:8]), ""]
        covered.update(e["event_ticker"] for e in evs)
        _note(evs, name, last_v, last_d.isoformat(), _short(name), freq=freq, show=_rate(last_v), windows=win)
    return lines, covered


def fred_section(events, now):
    lines, covered = [], set()
    start = (now - timedelta(days=365 * 3)).strftime("%Y-%m-%d")
    for prefixes, sid, name, unit, freq in FRED_TOPICS:
        if sid in ECB_PAIRS:
            continue  # fx_sections below
        evs = [e for e in events if _series_of(e["event_ticker"]).startswith(prefixes)]
        if not evs:
            continue
        try:
            s = fred(sid, start)
        except Missing as m:
            lines += [f"### {name}", f"- Not available this run ({m}). Look it up as usual.", ""]
            continue
        last_d, last_v = s[-1]
        prev = [v for d, v in s if d <= last_d - timedelta(days=7)]
        lines.append(f"### {name}")
        lines.append(f"- Latest: **{_num(last_v)}** for {last_d.isoformat()} (FRED series {sid}, {freq})."
                     + (f" A week earlier: {_num(prev[-1])}." if prev else ""))
        if len(s) >= 6:
            lines.append("- Recent values: " + ", ".join(f"{d.strftime('%b %d')}: {_num(v)}" for d, v in s[-6:]) + ".")
        win, label = _windows(last_d, evs, now, freq)
        lines += moves_lines(s, win.values(), unit, label)
        lines.append("- Events on today's list: " + ", ".join(e["event_ticker"] for e in evs[:8]))
        lines.append("")
        covered.update(e["event_ticker"] for e in evs)
        _note(evs, name, last_v, last_d.isoformat(), _short(name), freq=freq, windows=win)
    fx_lines, fx_cov = fx_sections(events, start, now)
    lines += fx_lines
    covered |= fx_cov
    # The Fed's target range
    evs = [e for e in events if _series_of(e["event_ticker"]).startswith(FED_PREFIXES)]
    if evs:
        try:
            up, lo = fred("DFEDTARU", start), fred("DFEDTARL", start)
            changes, prev = [], None
            for d, v in up:
                if prev is not None and v != prev:
                    changes.append(f"{d.isoformat()}: {prev:.2f}% to {v:.2f}% (upper bound)")
                prev = v
            lines += ["### The Federal Reserve's target range",
                      f"- Now: **{lo[-1][1]:.2f}% to {up[-1][1]:.2f}%** as of {up[-1][0].isoformat()} (FRED DFEDTARL/DFEDTARU).",
                      "- Changes in the last 3 years: " + ("; ".join(changes[-6:]) if changes else "none") + ".",
                      "- Events on today's list: " + ", ".join(e["event_ticker"] for e in evs[:8]), ""]
            covered.update(e["event_ticker"] for e in evs)
            _note(evs, "The Federal Reserve's target range")
        except Missing as m:
            lines += ["### The Federal Reserve's target range", f"- Not available this run ({m}).", ""]
    # Monthly releases
    for prefixes, sid, name in MONTHLY_TOPICS:
        evs = [e for e in events if _series_of(e["event_ticker"]).startswith(prefixes)
               and not _series_of(e["event_ticker"]).startswith(("KXCPICORE", "KXCORECPI") if sid == "CPIAUCSL" else ("~",))]
        if not evs:
            continue
        try:
            s = fred(sid, (now - timedelta(days=365 * 4)).strftime("%Y-%m-%d"))
        except Missing as m:
            lines += [f"### {name}", f"- Not available this run ({m}).", ""]
            continue
        lines.append(f"### {name}")
        if sid in ("CPIAUCSL", "CPILFESL"):
            mm = [(s[i][0], 100 * (s[i][1] / s[i - 1][1] - 1)) for i in range(1, len(s))]
            yy = [(s[i][0], 100 * (s[i][1] / s[i - 12][1] - 1)) for i in range(12, len(s))]
            lines.append(f"- Latest month {mm[-1][0].strftime('%b %Y')}: **{mm[-1][1]:+.2f}%** on the month, "
                         f"**{yy[-1][1]:+.2f}%** on the year (FRED {sid}, seasonally adjusted index).")
            lines.append("- Last 6 months, change on the month: " + ", ".join(f"{d.strftime('%b')}: {v:+.2f}%" for d, v in mm[-6:]) + ".")
            last36 = [v for _, v in mm[-36:]]
            lines.append(f"- Typical monthly change over the last 3 years: middle half {_pct(last36, .25):+.2f}% to "
                         f"{_pct(last36, .75):+.2f}%; 8 in 10 between {_pct(last36, .1):+.2f}% and {_pct(last36, .9):+.2f}%.")
        elif sid == "PAYEMS":
            ch = [(s[i][0], s[i][1] - s[i - 1][1]) for i in range(1, len(s))]
            lines.append(f"- Latest month {ch[-1][0].strftime('%b %Y')}: **{ch[-1][1]:+,.0f}k** jobs (FRED PAYEMS, revised data).")
            lines.append("- Last 6 months: " + ", ".join(f"{d.strftime('%b')}: {v:+,.0f}k" for d, v in ch[-6:]) + ".")
        else:
            lines.append(f"- Latest: **{s[-1][1]:.1f}** for {s[-1][0].strftime('%b %Y')} (FRED {sid}).")
            lines.append("- Last 6 months: " + ", ".join(f"{d.strftime('%b')}: {v:.1f}" for d, v in s[-6:]) + ".")
            ch = [s[i][1] - s[i - 1][1] for i in range(max(1, len(s) - 36), len(s))]
            lines.append(f"- Month-to-month change over the last 3 years: 8 in 10 between {_pct(ch, .1):+.1f} and {_pct(ch, .9):+.1f}.")
        lines.append("- Note: FRED shows the latest revised figures; markets usually settle on the first published number.")
        lines.append("- Events on today's list: " + ", ".join(e["event_ticker"] for e in evs[:8]))
        lines.append("")
        covered.update(e["event_ticker"] for e in evs)
        _note(evs, name)
    return lines, covered


# ---------------------------------------------------------------------- EIA

def eia(series_id):
    key = os.environ.get("EIA_API_KEY", "").strip()
    if not key:
        raise Missing("no EIA key")
    d = _get(f"https://api.eia.gov/v2/seriesid/{series_id}", {"api_key": key})
    out = []
    for row in (d.get("response") or {}).get("data", []):
        try:
            out.append((datetime.strptime(str(row["period"])[:10], "%Y-%m-%d").date(), float(row["value"])))
        except (ValueError, KeyError, TypeError):
            continue
    if not out:
        raise Missing("no data")
    return sorted(out)


def eia_section(events, now, states_needed):
    lines, covered = [], set()
    gas_evs = [e for e in events if _series_of(e["event_ticker"]).startswith("KXAAAGAS")]
    if gas_evs:
        areas = ["US"] + [s for s in sorted(states_needed) if s in EIA_GAS_AREAS]
        lines.append("### Weekly retail gasoline, regular, $ per gallon (EIA, published Mondays)")
        got = 0
        for a in areas:
            try:
                s = eia(f"PET.EMM_EPMR_PTE_{EIA_GAS_AREAS[a]}_DPG.W")
            except Missing as m:
                lines.append(f"- {a}: not available this run ({m}).")
                continue
            got += 1
            lines.append(f"- {'US average' if a == 'US' else STATE_NAMES[a]}: **${s[-1][1]:.3f}** week of {s[-1][0].isoformat()}; "
                         "last 4 weeks " + ", ".join(f"${v:.3f}" for _, v in s[-5:-1]) + ".")
            if a == "US":
                lines += moves_lines(s, [7], "c", "weekly, national")
        lines.append("- AAA's daily averages (below) are what the gas markets settle on; EIA is a weekly cross-check "
                     "and the stand-in for history until the robot has saved enough AAA days.")
        lines.append("")
        covered.update(e["event_ticker"] for e in gas_evs)
        if got:
            _note(gas_evs, "Weekly retail gasoline, regular, $ per gallon (EIA, published Mondays)")
    extra = [
        (("KXDIESEL",), "PET.EMD_EPD2D_PTE_NUS_DPG.W", "Weekly retail diesel, US average, $ per gallon (EIA)", "c"),
        (("KXBARRELS", "KXOILPROD"), "PET.WCRFPUS2.W", "US crude oil field production, thousand barrels per day, weekly (EIA)", "k"),
        (("KXCRUDESTOCK", "KXOILINV"), "PET.WCESTUS1.W", "US commercial crude oil stocks, thousand barrels, weekly (EIA)", "k"),
        (("KXNATGASSTOR", "KXGASSTORAGE"), "NG.NW2_EPG0_SWO_R48_BCF.W", "Natural gas in storage, lower 48, billion cubic feet, weekly (EIA)", "k"),
    ]
    for prefixes, sid, name, unit in extra:
        evs = [e for e in events if _series_of(e["event_ticker"]).startswith(prefixes)]
        if not evs:
            continue
        try:
            s = eia(sid)
        except Missing as m:
            lines += [f"### {name}", f"- Not available this run ({m}).", ""]
            continue
        lines += [f"### {name}", f"- Latest: **{_num(s[-1][1])}** for {s[-1][0].isoformat()}; previous weeks "
                  + ", ".join(_num(v) for _, v in s[-5:-1]) + "."]
        win, label = _windows(s[-1][0], evs, now, "weekly")
        lines += moves_lines(s, win.values(), unit, label)
        lines += ["- Events on today's list: " + ", ".join(e["event_ticker"] for e in evs[:8]), ""]
        covered.update(e["event_ticker"] for e in evs)
        _note(evs, name, s[-1][1], s[-1][0].isoformat(), _short(name), freq="weekly", windows=win)
    return lines, covered


# --------------------------------------------------------------------- AAA

def _robots_ok(base, path):
    try:
        rp = urllib.robotparser.RobotFileParser()
        rp.parse(_get(base + "/robots.txt", as_json=False).splitlines())
        return rp.can_fetch(UA, base + path)
    except Missing:
        return True  # no robots.txt to follow


def _aaa_table(html):
    """Regular-grade averages from an AAA page: {"current": 3.123, "yesterday": ..., ...}."""
    out = {}
    for label, key in (("Current Avg", "current"), ("Yesterday Avg", "yesterday"), ("Week Ago Avg", "week_ago"),
                       ("Month Ago Avg", "month_ago"), ("Year Ago Avg", "year_ago")):
        m = re.search(re.escape(label) + r"\.?\s*</td>\s*<td[^>]*>\s*\$?\s*([0-9]+\.[0-9]+)", html)
        if m:
            out[key] = float(m.group(1))
    return out


def aaa_section(events, now, states_needed):
    evs = [e for e in events if _series_of(e["event_ticker"]).startswith("KXAAAGAS")]
    if not evs:
        return [], set()
    heading = "AAA daily average, regular gasoline, $ per gallon (the gas markets settle on these)"
    lines = ["### " + heading]
    by_state = {}
    base = "https://gasprices.aaa.com"
    if not _robots_ok(base, "/"):
        return lines + ["- AAA's site asks robots not to read it, so the robot skipped it. Use EIA above and look AAA up as usual.", ""], set()
    today = now.astimezone(ZoneInfo("America/New_York")).date().isoformat()
    rows = []
    for st in ["US"] + sorted(states_needed):
        path = "/" if st == "US" else f"/?state={st}"
        if st != "US" and not _robots_ok(base, path):
            continue
        try:
            t = _aaa_table(_get(base + path, as_json=False))
        except Missing as m:
            lines.append(f"- {st}: not available this run ({m}).")
            continue
        if "current" not in t:
            lines.append(f"- {st}: the page did not show its averages table.")
            continue
        name = "US average" if st == "US" else STATE_NAMES.get(st, st)
        day = (t["current"] - t["yesterday"]) * 100 if "yesterday" in t else None
        # AAA publishes 4 decimals and the gas markets settle on them unrounded, so show them all:
        # rounded prices next to an unrounded change looked wrong and hid which side of a cutoff it was.
        lines.append(f"- {name}: **${t['current']:.4f}** today"
                     + (f"; yesterday ${t['yesterday']:.4f} (**{day:+.2f}¢** in a day)" if day is not None else "")
                     + (f"; a week ago ${t['week_ago']:.4f}" if "week_ago" in t else "")
                     + (f"; a month ago ${t['month_ago']:.4f}" if "month_ago" in t else "") + ".")
        by_state[st] = {"value": t["current"], "lines": [lines[-1]], "name": name}
        rows.append({"date": today, "area": st, **t})
    # Keep the robot's own daily history, to work out typical day-to-day moves later.
    have = {(r.get("date"), r.get("area")) for r in read_jsonl(AAA_HISTORY)}
    os.makedirs(HISTORY_DIR, exist_ok=True)
    for r in rows:
        if (r["date"], r["area"]) not in have:
            append_jsonl(AAA_HISTORY, r)
    hist = {}
    for r in read_jsonl(AAA_HISTORY):
        if r.get("current") is not None:
            hist.setdefault(r["area"], {})[r["date"]] = r["current"]
    days_saved = max((len(v) for v in hist.values()), default=0)
    if days_saved >= 30:
        for st in ["US"] + sorted(states_needed):
            h = sorted(hist.get(st, {}).items())
            ch = [100 * (h[i][1] - h[i - 1][1]) for i in range(1, len(h))]
            if len(ch) >= 20 and st in by_state:
                lines.append(f"  - {st} typical day-to-day move ({len(ch)} saved days): 8 in 10 between "
                             f"{_pct(ch, .1):+.1f}¢ and {_pct(ch, .9):+.1f}¢; middle half {_pct(ch, .25):+.1f}¢ to {_pct(ch, .75):+.1f}¢.")
                by_state[st]["lines"].append(lines[-1])
    else:
        lines.append(f"- The robot has saved {days_saved} day(s) of AAA averages so far; day-to-day typical moves "
                     "appear once it has 30.")
    lines.append("- Events on today's list: " + ", ".join(e["event_ticker"] for e in evs[:12]))
    lines.append("")
    for e in evs:
        b = by_state.get(_gas_state(e)) or by_state.get("US")
        if b:
            _note([e], heading, b["value"], today, f"AAA {b['name']} regular gas", b["lines"], freq="daily",
                  show=f"${b['value']:.4f}")
    return lines, {e["event_ticker"] for e in evs}


NATIONAL_GAS = ("KXAAAGASMAX", "KXAAAGASMIN", "KXAAAGASW", "KXAAAGASD")


def _gas_state(e):
    s = _series_of(e["event_ticker"])
    tail = s[-2:]
    return tail if tail in STATE_NAMES and s not in NATIONAL_GAS else "US"


def gas_states(events):
    """Two-letter states named by AAA state gas markets on the list (KXAAAGASCDWA, KXAAAGASEOYNJ, KXAAAGASMTX...)."""
    out = set()
    for e in events:
        s = _series_of(e["event_ticker"])
        if s.startswith("KXAAAGAS"):
            tail = s[-2:]
            if tail in STATE_NAMES and s not in NATIONAL_GAS:
                out.add(tail)
    return out


# ------------------------------------------------------------ Treasury, TSA

def treasury_section(events, now):
    evs = [e for e in events if _series_of(e["event_ticker"]).startswith(("KXTGA", "KXDEBT", "KXTREASCASH"))]
    if not evs:
        return [], set()
    lines = ["### Treasury cash and debt (Treasury's Fiscal Data site)"]
    try:
        d = _get("https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/dts/operating_cash_balance",
                 {"sort": "-record_date", "page[size]": "600",
                  "filter": f"record_date:gte:{(now - timedelta(days=800)).strftime('%Y-%m-%d')}"})
        pts = {}
        for r in d.get("data", []):
            at = (r.get("account_type") or "").lower()
            if "closing balance" in at:
                val = r.get("open_today_bal") if r.get("open_today_bal") not in (None, "", "null") else r.get("close_today_bal")
                try:
                    pts[datetime.strptime(r["record_date"], "%Y-%m-%d").date()] = float(val) / 1000.0  # $ billions
                except (TypeError, ValueError, KeyError):
                    pass
        s = sorted(pts.items())
        if s:
            lines.append(f"- Treasury General Account closing balance: **${s[-1][1]:,.0f} billion** on {s[-1][0].isoformat()}; "
                         "previous days " + ", ".join(f"${v:,.0f}B" for _, v in s[-6:-1]) + " (Daily Treasury Statement).")
            days = [x for x in (_days_until(s[-1][0], e) for e in evs) if x]
            lines += moves_lines(s, days, "x", "daily, $ billions")
    except Missing as m:
        lines.append(f"- Cash balance not available this run ({m}).")
    try:
        d = _get("https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v2/accounting/od/debt_to_penny",
                 {"sort": "-record_date", "page[size]": "5"})
        r = (d.get("data") or [{}])[0]
        lines.append(f"- Total public debt outstanding: **${float(r['tot_pub_debt_out_amt']) / 1e12:,.3f} trillion** on {r['record_date']} (Debt to the Penny).")
    except (Missing, KeyError, ValueError, TypeError) as m:
        lines.append(f"- Debt to the Penny not available this run ({type(m).__name__}).")
    lines += ["- Events on today's list: " + ", ".join(e["event_ticker"] for e in evs[:8]), ""]
    return lines, {e["event_ticker"] for e in evs}


def tsa_section(events, now):
    evs = [e for e in events if _series_of(e["event_ticker"]).startswith("KXTSA")]
    if not evs:
        return [], set()
    lines = ["### TSA checkpoint passenger counts (tsa.gov)"]
    try:
        html = _get("https://www.tsa.gov/travel/passenger-volumes", as_json=False)
        try:  # last year's page, for the same-weekday comparison
            html += _get(f"https://www.tsa.gov/travel/passenger-volumes/{now.year - 1}", as_json=False)
        except Missing:
            pass
        pairs = re.findall(r"(\d{1,2}/\d{1,2}/\d{4})\s*</td>\s*<td[^>]*>\s*([\d,]+)", html)
        pts = sorted({datetime.strptime(d, "%m/%d/%Y").date(): int(n.replace(",", "")) for d, n in pairs}.items())
        if not pts:
            raise Missing("no table found on the page")
        lines.append("- Latest days: " + ", ".join(f"{d.strftime('%a %b %d')}: {n:,}" for d, n in pts[-8:]) + ".")
        by = dict(pts)
        yoy = []
        for d, n in pts[-28:]:
            ly = d - timedelta(days=364)  # same weekday last year
            if ly in by:
                yoy.append(100 * (n / by[ly] - 1))
        if yoy:
            lines.append(f"- Versus the same weekday a year earlier, last {len(yoy)} days: middle half "
                         f"{_pct(yoy, .25):+.1f}% to {_pct(yoy, .75):+.1f}%, latest {yoy[-1]:+.1f}%.")
        else:
            lines.append("- Last year's numbers for the same days were not on the page; compare with tsa.gov's year pages.")
    except Missing as m:
        lines.append(f"- Not available this run ({m}). Look it up as usual on tsa.gov.")
    lines += ["- Events on today's list: " + ", ".join(e["event_ticker"] for e in evs[:8]), ""]
    return lines, {e["event_ticker"] for e in evs}


# ------------------------------------------------------------------ weather

def _station(ev):
    for m in ev.get("markets", []):
        g = re.search(r"\((CLI[A-Z]{3}|K[A-Z]{3})\)", m.get("rules_primary", ""))
        if g:
            code = g.group(1)
            return "K" + code[3:] if code.startswith("CLI") else code
    return None


def _target_date(ev):
    for m in ev.get("markets", []):
        g = re.search(r"for ([A-Z][a-z]{2} \d{1,2}, \d{4})", m.get("rules_primary", ""))
        if g:
            try:
                return datetime.strptime(g.group(1), "%b %d, %Y").date()
            except ValueError:
                pass
    return None


def weather_section(events, now):
    evs = []
    for e in events:
        s = _series_of(e["event_ticker"])
        if s.startswith(("KXHIGH", "KXLOWT")):
            st, day = _station(e), _target_date(e)
            if st and day:
                evs.append((e, st, day, "low" if s.startswith("KXLOWT") else "high"))
    if not evs:
        return [], set()
    heading = "Temperatures for the weather markets"
    lines = ["### " + heading,
             "Each line: the National Weather Service forecast for the station's area (use this as the main number), "
             "the spread of the 31 GFS ensemble forecasts (Open-Meteo), and, for today, the station's readings so far. "
             "The ensemble is raw model output on a coarse grid, read hourly: at a single station it can be several "
             "degrees off (coasts, valleys and deserts most of all), and its range is usually too narrow. Use it mainly "
             "for how much the forecasts disagree, not as the forecast itself.", ""]
    covered, cache = set(), {}
    for e, st, day, kind in sorted(evs, key=lambda x: (x[2], x[1]))[:40]:
        if _left() < 20:
            lines.append("- (Ran out of time for the remaining weather events this run.)")
            break
        try:
            if st not in cache:
                info = _get(f"https://api.weather.gov/stations/{st}", headers={"Accept": "application/geo+json"})
                lon, lat = info["geometry"]["coordinates"][:2]
                tz = ZoneInfo(info["properties"].get("timeZone") or "America/New_York")
                ens = _get("https://ensemble-api.open-meteo.com/v1/ensemble",
                           {"latitude": f"{lat:.4f}", "longitude": f"{lon:.4f}", "hourly": "temperature_2m",
                            "models": "gfs_seamless", "temperature_unit": "fahrenheit", "timezone": "UTC",
                            "forecast_days": "8"})
                try:
                    pts = _get(f"https://api.weather.gov/points/{lat:.4f},{lon:.4f}", headers={"Accept": "application/geo+json"})
                    fc = _get(pts["properties"]["forecast"], headers={"Accept": "application/geo+json"})["properties"]["periods"]
                except (Missing, KeyError, TypeError):
                    fc = []
                cache[st] = (lat, lon, tz, ens, fc, info["properties"].get("name", st))
            lat, lon, tz, ens, fc, sname = cache[st]
            std = tz.utcoffset(datetime(day.year, 1, 15)) or timedelta(0)  # climate days use local standard time
            t0 = datetime(day.year, day.month, day.day, tzinfo=timezone.utc) - std
            t1 = t0 + timedelta(days=1)
            hourly = ens.get("hourly", {})
            times = [datetime.fromisoformat(t).replace(tzinfo=timezone.utc) for t in hourly.get("time", [])]
            idx = [i for i, t in enumerate(times) if t0 <= t < t1]
            members = [k for k in hourly if k.startswith("temperature_2m")]
            vals = []
            for k in members:
                xs = [hourly[k][i] for i in idx if hourly[k][i] is not None]
                if len(xs) >= 18:
                    vals.append(max(xs) if kind == "high" else min(xs))
            part = [f"- **{sname} ({st}), {kind} on {day.strftime('%a %b %d')}** ({e['event_ticker']}):"]
            if vals:
                part.append(f"ensemble {len(vals)} forecasts {min(vals):.0f}–{max(vals):.0f}°F, middle half "
                            f"{_pct(vals, .25):.0f}–{_pct(vals, .75):.0f}°F, median {_pct(vals, .5):.0f}°F.")
            else:
                part.append("ensemble not available for this day.")
            nws, nws_high = [], None
            for p in fc:
                ps = datetime.fromisoformat(p["startTime"]).date()
                if kind == "high" and p.get("isDaytime") and ps == day:
                    nws_high = p.get("temperature")
                    nws.append(f"NWS {p['name']}: high {p['temperature']}°{p.get('temperatureUnit', 'F')} ({p.get('shortForecast', '')})")
                if kind == "low" and not p.get("isDaytime") and ps in (day - timedelta(days=1), day):
                    nws.append(f"NWS {p['name']}: low {p['temperature']}°{p.get('temperatureUnit', 'F')}")
            if nws:
                part.append("; ".join(nws) + ".")
            local_now = now.astimezone(timezone(std))
            if local_now.date() == day:
                try:
                    obs = _get(f"https://api.weather.gov/stations/{st}/observations",
                               {"start": t0.strftime("%Y-%m-%dT%H:%M:%SZ")}, headers={"Accept": "application/geo+json"})
                    temps = [f["properties"]["temperature"]["value"] for f in obs.get("features", [])
                             if f["properties"].get("temperature", {}).get("value") is not None]
                    if temps:
                        f = [c * 9 / 5 + 32 for c in temps]
                        part.append(f"So far today at the station: high {max(f):.0f}°F, low {min(f):.0f}°F "
                                    f"({len(f)} readings up to {local_now.strftime('%H:%M')} local standard time).")
                except Missing:
                    pass
            lines.append(" ".join(part))
            covered.add(e["event_ticker"])
            _note([e], heading, nws_high if isinstance(nws_high, (int, float)) else None, day.isoformat(),
                  "NWS forecast high" if nws_high is not None else None, [lines[-1]])
        except (Missing, KeyError, TypeError, ValueError) as m:
            lines.append(f"- {st} {kind} on {day}: not available this run ({type(m).__name__}: {str(m)[:60]}).")
    lines.append("")
    return lines, covered


# --------------------------------------------------------------------- build

def _fallback_topics(lines, cov):
    """Topic heading for the covered events of sections that don't note events themselves
    (Treasury, TSA). Skipped when the section got no data this run."""
    data = [ln for ln in lines if ln.startswith("- ") and not ln.startswith("- Events on today's list")]
    if not data or all("not available" in ln.lower() for ln in data):
        return
    head, first = None, None
    for ln in lines:
        if ln.startswith("### "):
            head = ln[4:].strip()
            first = first or head
            continue
        for t in cov:
            if t not in _REG and t in ln and head:
                _note([t], head)
    for t in cov:
        if t not in _REG and first:
            _note([t], first)


def build(now):
    _started[0] = time.time()
    _REG.clear()
    doc = read_json(CANDIDATES, {})
    events = doc.get("events", [])
    states = gas_states(events)
    md = [f"# Fact sheet - {iso(now)}", "",
          "Official numbers gathered by the robot for topics on today's research list. No prediction-market "
          "prices. Every number has its source and date; check the market's own rules for the exact source "
          "and time it settles on. A topic marked not available: look it up as usual.", ""]
    covered, sources = set(), {}
    for name, fn in (("Economic data (FRED)", lambda: fred_section(events, now)),
                     ("Energy (EIA)", lambda: eia_section(events, now, states)),
                     ("Gas prices (AAA)", lambda: aaa_section(events, now, states)),
                     ("Treasury", lambda: treasury_section(events, now)),
                     ("Airport traffic (TSA)", lambda: tsa_section(events, now)),
                     ("Weather", lambda: weather_section(events, now))):
        try:
            lines, cov = fn()
        except Exception as e:  # one source failing must never stop the rest
            lines, cov = [f"### {name}", f"- Failed this run ({type(e).__name__}).", ""], set()
        if lines:
            md += [f"## {name}", ""] + lines
            sources[name] = len(cov)
            if name in ("Treasury", "Airport traffic (TSA)"):
                _fallback_topics(lines, cov)
        covered |= cov
    md += ["## Events this sheet covers", "", ", ".join(sorted(covered)) or "None today.", ""]
    return "\n".join(md) + "\n", {"built_at": iso(now), "covered_events": sorted(covered), "sections": sources,
                                  "events": {t: _REG[t] for t in sorted(covered) if t in _REG}}


def run(now, live=False):
    """Test mode (version 1): publish as the facts-test tag only. Live (version 2): data/facts.md."""
    if not live and os.environ.get("GITHUB_ACTIONS") != "true":
        return None
    md, meta = build(now)
    if live:
        with open(LIVE_MD, "w", encoding="utf-8") as f:
            f.write(md)
        with open(LIVE_JSON, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=1)
    else:
        os.makedirs(os.path.dirname(TEST_OUT), exist_ok=True)
        with open(TEST_OUT, "w", encoding="utf-8") as f:
            f.write(md)
        from . import publish
        publish.tag("facts-test", TEST_OUT)
    log(f"facts: {'live' if live else 'test'} sheet built, {len(meta['covered_events'])} events covered, "
        f"sections {meta['sections']}, {time.time() - _started[0]:.0f}s")
    return md, meta
