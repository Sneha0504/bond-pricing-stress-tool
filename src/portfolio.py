# Load the synthetic portfolio and compute price and risk measures for each
# bond off the Treasury curve plus its credit spread.

import os

import pandas as pd

from src.curve import price_on_curve
from src.pricing import convexity, macaulay_duration, modified_duration, ytm

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DERIVED = os.path.join(ROOT, "data", "derived")


def load_portfolio():
    return pd.read_csv(os.path.join(DERIVED, "portfolio.csv"))


def price_bond(curve, bond, rate_shift=0.0, spread_shift=0.0):
    # rate_shift and spread_shift are in decimals. Treasuries carry no spread
    # and are never given a spread shock.
    spread = bond["spread_bps"] / 10000.0
    is_treasury = bond["type"] == "Treasury"
    sshift = 0.0 if is_treasury else spread_shift
    return price_on_curve(
        curve,
        bond["coupon_pct"] / 100.0,
        bond["maturity_years"],
        spread=spread,
        rate_shift=rate_shift,
        spread_shift=sshift,
    )


def bond_measures(curve, bond):
    # Base price, yield to maturity, and the risk measures the table shows.
    # Durations and convexity use the bond's own yield to maturity. Spread
    # duration is found by bumping the spread and repricing (effective), which
    # for a fixed cash flow bond equals the rate duration by construction.
    price = price_bond(curve, bond)
    y = ytm(price, bond["coupon_pct"] / 100.0, bond["maturity_years"])
    coupon = bond["coupon_pct"] / 100.0
    years = bond["maturity_years"]
    mac = macaulay_duration(coupon, years, y)
    mod = modified_duration(coupon, years, y)
    cvx = convexity(coupon, years, y)

    # Effective spread duration: -(P(+1bp spread) - P(-1bp spread)) / (2*1bp*P).
    bump = 0.0001
    if bond["type"] == "Treasury":
        spread_dur = 0.0
    else:
        up = price_bond(curve, bond, spread_shift=bump)
        down = price_bond(curve, bond, spread_shift=-bump)
        spread_dur = -(up - down) / (2 * bump * price)

    return {
        "bond_id": bond["bond_id"],
        "type": bond["type"],
        "rating": bond["rating"],
        "coupon_pct": round(coupon * 100, 4),
        "maturity_years": years,
        "face_value": bond["face_value"],
        "spread_bps": bond["spread_bps"],
        "price": round(price, 4),
        "ytm_pct": round(y * 100, 4),
        "macaulay_dur": round(mac, 4),
        "modified_dur": round(mod, 4),
        "convexity": round(cvx, 4),
        "spread_dur": round(spread_dur, 4),
    }


def portfolio_measures(curve, portfolio):
    rows = [bond_measures(curve, bond) for _, bond in portfolio.iterrows()]
    return pd.DataFrame(rows)


def market_value(price, face):
    # Price is per 100 of face.
    return price * face / 100.0
