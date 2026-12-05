"""cost = list x (1 - discount); sell = cost x multiplier (eased by cost), rounded UP to the next whole euro."""
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP

from . import config

CENT = Decimal("0.01")


def _d(x):
    return Decimal(str(x))


def multiplier(cost):
    """Linear easing between the breakpoints in config.PRICE_BREAKPOINTS; flat outside them."""
    pts = sorted(config.PRICE_BREAKPOINTS)
    c = float(cost)
    if c <= pts[0][0]:
        return pts[0][1]
    for (c0, m0), (c1, m1) in zip(pts, pts[1:]):
        if c <= c1:
            return round(m0 + (m1 - m0) * (c - c0) / (c1 - c0), 4)
    return pts[-1][1]


def round_sell(raw):
    """24.00 stays 24.00, 24.01 -> 25.00. Never down, never to .50."""
    raw = _d(raw).quantize(CENT, ROUND_HALF_UP)
    if config.roundUpToWholeEuro:
        return raw.to_integral_value(rounding=ROUND_CEILING).quantize(CENT)
    return raw


def price(list_price, override=None):
    """-> dict(list, cost, multiplier, suggested, sell, margin, override) as floats with 2 decimals."""
    if list_price is None:
        raise ValueError("no list price")
    lp = _d(list_price).quantize(CENT, ROUND_HALF_UP)
    cost = (lp * (Decimal(1) - _d(config.DISCOUNT))).quantize(CENT, ROUND_HALF_UP)
    mult = multiplier(cost)
    suggested = round_sell(cost * _d(mult))
    sell = _d(override).quantize(CENT, ROUND_HALF_UP) if override not in (None, "") else suggested
    margin = ((sell - cost) / sell) if sell > 0 else Decimal(0)
    return {
        "list": float(lp), "cost": float(cost), "multiplier": mult, "suggested": float(suggested),
        "sell": float(sell), "margin": round(float(margin), 4),
        "override": float(sell) if override not in (None, "") else None,
    }
