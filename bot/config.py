"""Bot 1 settings.

FROZEN once the first real (non-dry-run) bet is placed. Changing anything here
that affects which markets are chosen, how probabilities are used, or when a
bet is placed means a new VERSION, and the 150-bet count restarts at zero
(SUCCESS-RULES.md, rule 10).
"""

VERSION = "v1"

# --- Money (rules 2 and 3) --------------------------------------------------
STAKE_DOLLARS = 10.00        # paper money spent on contracts per bet (fee is on top)
TAKER_FEE_RATE = 0.07        # Kalshi general fee: roundup(0.07 x M x C x P x (1-P))

# --- When to bet (rule 9) ---------------------------------------------------
SAFETY_MARGIN = 0.05         # bot's chance must beat the all-in price per contract by 5 points
PROB_FLOOR = 0.02            # research probabilities are clamped to 2%..98%,
PROB_CEIL = 0.98             # so a careless "0%" or "100%" can't fake a huge edge
MIN_CONTRACT_PRICE = 0.10    # rule 13: never buy a side whose average price is under 10 cents

# --- Which markets (rules 4, 6, 7) ------------------------------------------
MAX_DAYS_TO_SETTLE = 30      # checked again at the moment of betting
CANDIDATE_MAX_DAYS = 28      # research list: settles within 28 days (2 days' slack)
CANDIDATE_MIN_HOURS = 6      # research list: skip markets closing within 6 hours
EXCLUDED_CATEGORIES = {"Sports"}
MIN_MARKET_VOLUME = 100      # contracts traded so far; skips dead markets
MAX_CANDIDATE_EVENTS = 300   # size cap on the list handed to research
CANDIDATE_LOOKAHEAD_EVENTS = 6000  # events whose category is checked before mixing (sports crowd the soonest ones)
MAX_MARKET_PAGES = 300       # 1,000 markets per page
MAX_MARKETS_PER_EVENT = 40
CANDIDATE_REFRESH_HOURS = 3

# --- Forecasts ---------------------------------------------------------------
FORECAST_MAX_AGE_HOURS = 24  # forecasts older than this are not bet on

# --- Version 2 (built in advance; all of it stays OFF while VERSION is "v1") --
V2 = VERSION == "v2"
DROP_DEAD_EVENTS = V2        # leave out events with nobody buying or selling on one side
GAP_LIMIT = 0.30 if V2 else None   # rule 14: no bet when the bot and the market are more than 30 points apart
FACT_SHEET_LIVE = V2         # research reads data/facts.md; before that it is only a test copy
FACTS_TEST_EVERY_HOURS = 3   # how often the test copy is rebuilt
# The research pack (version 2): the robot's short list, in two lanes, rebuilt with the fact sheet.
QUICK_PICK = 15              # research forecasts up to 15 quick-lane events (numbers only, no web search)
DEEP_PICK = 6                # and up to 6 deep-lane events (news, with web search)
QUICK_LIST = QUICK_PICK + 5  # events offered in each lane: a few more than the picks so weak ones can be skipped
DEEP_LIST = DEEP_PICK + 4    # (to research more or fewer events, change only the two picks above; rule 10 applies)
QUICK_PER_TOPIC = 6          # at most 6 quick events from one fact-sheet topic, to keep the list varied
PACK_MIN_HOURS = 12          # leave out events that settle within 12 hours
RELOOK_DAYS = 7              # an event forecast in the last 7 days is a re-look: deep lane only with news since

# --- Scoring (SUCCESS-RULES.md) ---------------------------------------------
TEST_SIZE = 150
LUCK_REPLAYS = 10000
LUCK_PERCENTILE = 95
LUCK_SEED = 20261205
