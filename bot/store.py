"""Where everything is saved. Ledgers are append-only: nothing is ever deleted."""
import json
import os
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
FORECASTS = os.path.join(ROOT, "forecasts")

BETS = os.path.join(DATA, "bets.jsonl")
SETTLEMENTS = os.path.join(DATA, "settlements.jsonl")
DECISIONS = os.path.join(DATA, "decisions.jsonl")
STATE = os.path.join(DATA, "state.json")
CANDIDATES = os.path.join(DATA, "candidates.json")
CANDIDATES_INDEX = os.path.join(DATA, "candidates_index.md")
EVENT_CACHE = os.path.join(DATA, "event_cache.json")
SERIES_CACHE = os.path.join(DATA, "series_cache.json")
RUN_LOG = os.path.join(DATA, "run_log.txt")
SCOREBOARD_MD = os.path.join(DATA, "scoreboard.md")
SCOREBOARD_JSON = os.path.join(DATA, "scoreboard.json")
# Not in data/: the robot only saves data/ to the repository, and this file holds
# market prices and scores that the research step must not come across.
DASHBOARD_JSON = os.path.join(ROOT, ".dashboard", "dashboard.json")
# The list of bots on the dashboard's home page (edited by hand).
BOTS_REGISTRY = os.path.join(ROOT, "bot", "bots.json")


def utcnow():
    return datetime.now(timezone.utc)


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(s):
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, sort_keys=False)
        f.write("\n")
    os.replace(tmp, path)


def read_jsonl(path):
    out = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    out.append(json.loads(line))
    except FileNotFoundError:
        pass
    return out


def append_jsonl(path, rec):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, sort_keys=False) + "\n")


def log(msg):
    line = f"[{iso(utcnow())}] {msg}"
    print(line)
    os.makedirs(DATA, exist_ok=True)
    lines = []
    try:
        with open(RUN_LOG, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        pass
    lines.append(line)
    with open(RUN_LOG, "w", encoding="utf-8") as f:
        f.write("\n".join(lines[-3000:]) + "\n")
