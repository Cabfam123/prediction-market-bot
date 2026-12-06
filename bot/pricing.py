"""How a $10 paper bet would actually fill, and what Kalshi would charge."""
import math

from .config import STAKE_DOLLARS, TAKER_FEE_RATE


def taker_fee(fills, multiplier=1.0):
    """Kalshi general taker fee for one order, rounded UP to the next cent.

    fills: list of (price_in_dollars, contracts)."""
    raw = sum(TAKER_FEE_RATE * multiplier * n * p * (1 - p) for p, n in fills)
    cents = math.ceil(round(raw * 100, 6))
    return cents / 100.0


def _levels(rows):
    out = []
    for row in rows or []:
        try:
            p, s = float(row[0]), float(row[1])
        except (TypeError, ValueError, IndexError):
            continue
        if s > 0:
            out.append((round(p, 4), s))
    return out


def best_bid(book, side):
    own = _levels(book.get("yes_dollars" if side == "yes" else "no_dollars"))
    return max((p for p, _ in own), default=None)


def asks(book, side):
    """Offers to SELL `side`, cheapest first. Kalshi only lists bids: a NO bid
    at X is a YES offer at 1-X (and vice versa)."""
    opp = _levels(book.get("no_dollars" if side == "yes" else "yes_dollars"))
    out = [(round(1.0 - p, 4), s) for p, s in opp if 0 < 1.0 - p < 1]
    out.sort()
    return out


def midpoint(book, side):
    """Fair price of `side`: halfway between best bid and best offer."""
    bid = best_bid(book, side)
    offers = asks(book, side)
    if bid is None or not offers:
        return None
    return round((bid + offers[0][0]) / 2, 4)


def simulate_buy(book, side, budget=STAKE_DOLLARS):
    """Take existing offers, cheapest first, buying whole contracts until the
    budget runs out (rule 3: big orders pay the next prices up)."""
    fills, remaining = [], budget
    for p, size in asks(book, side):
        can_afford = math.floor((remaining + 1e-9) / p)
        if can_afford <= 0:
            break
        n = min(math.floor(size), can_afford)
        if n <= 0:
            continue
        fills.append((p, n))
        remaining -= n * p
    contracts = sum(n for _, n in fills)
    cost = round(sum(p * n for p, n in fills), 4)
    return fills, contracts, cost
