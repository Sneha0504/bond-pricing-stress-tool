# Stress tests: reprice every bond under rate and spread shocks, and compare
# full repricing against the duration-and-convexity approximation.
#
# Rate shock = a parallel shift of the whole zero curve (not a yield-to-maturity
# bump). Spread shocks apply per rating bucket and never touch Treasuries.
#
# For a fixed cash flow bond priced off curve + spread, a rate shift and a
# spread shift both move the discount rate on every cash flow by the same
# amount, so the total discount-rate change dy = rate_shift + spread_shift is
# what the approximation uses.

import os

import pandas as pd

from src.portfolio import market_value, price_bond

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DERIVED = os.path.join(ROOT, "data", "derived")

# Below this size (in percent) a full repricing move is treated as too small to
# express the gap as a share of the loss (combined scenarios can net out).
SMALL_MOVE_PCT = 0.25


def load_spread_shifts():
    df = pd.read_csv(os.path.join(DERIVED, "scenario_shocks.csv"))
    widen_2025 = dict(zip(df["rating"], df["widen_2025_bps"]))
    widen_2020 = dict(zip(df["rating"], df["widen_2020_bps"]))
    return widen_2025, widen_2020


def build_scenarios():
    widen_2025, widen_2020 = load_spread_shifts()
    # Each scenario: a parallel rate shift (bps) and a spread-shift map (bps).
    scenarios = {
        "rate_up_100": {"rate_bps": 100, "spread": None},
        "rate_down_100": {"rate_bps": -100, "spread": None},
        "rate_up_200": {"rate_bps": 200, "spread": None},
        "rate_down_200": {"rate_bps": -200, "spread": None},
        "widen_2025": {"rate_bps": 0, "spread": widen_2025},
        "widen_2020": {"rate_bps": 0, "spread": widen_2020},
        "widen_2025_rate_up_100": {"rate_bps": 100, "spread": widen_2025},
        "widen_2025_rate_down_100": {"rate_bps": -100, "spread": widen_2025},
        "widen_2020_rate_up_100": {"rate_bps": 100, "spread": widen_2020},
        "widen_2020_rate_down_100": {"rate_bps": -100, "spread": widen_2020},
    }
    return scenarios


def widen_2020_variants():
    # Three versions of the 2020 widening, to show how much the estimate for the
    # non-BBB ratings matters. BBB is always the real Moody's Baa move.
    _, widen_2020 = load_spread_shifts()
    hy = ["BB", "B", "CCC"]
    as_built = dict(widen_2020)
    halved = {r: (v / 2 if r in hy else v) for r, v in widen_2020.items()}
    uniform = {r: widen_2020["BBB"] for r in widen_2020}  # every rating gets the Baa move
    return {"as_built": as_built, "hy_halved": halved, "uniform_baa": uniform}


def spread_shift_for(bond, spread_map):
    if spread_map is None or bond["type"] == "Treasury":
        return 0.0
    return spread_map.get(bond["rating"], 0.0)


def run_scenario(curve, portfolio, measures, scenario):
    # Returns a per-bond DataFrame of full repricing vs approximation.
    rate_shift = scenario["rate_bps"] / 10000.0
    rows = []
    for (_, bond), (_, m) in zip(portfolio.iterrows(), measures.iterrows()):
        spread_bps = spread_shift_for(bond, scenario["spread"])
        spread_shift = spread_bps / 10000.0

        p0 = m["price"]
        p1 = price_bond(curve, bond, rate_shift=rate_shift, spread_shift=spread_shift)
        full_pct = (p1 - p0) / p0 * 100.0

        # Total discount-rate change this bond sees.
        dy = rate_shift + spread_shift
        mod = m["modified_dur"]
        cvx = m["convexity"]
        approx_dur_only = -mod * dy * 100.0
        approx_dur_cvx = (-mod * dy + 0.5 * cvx * dy ** 2) * 100.0

        mv0 = market_value(p0, bond["face_value"])
        mv1 = market_value(p1, bond["face_value"])
        rows.append({
            "bond_id": bond["bond_id"],
            "type": bond["type"],
            "rating": bond["rating"],
            "maturity_years": bond["maturity_years"],
            "coupon_pct": bond["coupon_pct"],
            "rate_shift_bps": scenario["rate_bps"],
            "spread_shift_bps": spread_bps,
            "price_base": round(p0, 4),
            "price_shocked": round(p1, 4),
            "full_pct": round(full_pct, 4),
            "approx_dur_only_pct": round(approx_dur_only, 4),
            "approx_dur_cvx_pct": round(approx_dur_cvx, 4),
            "gap_pp": round(full_pct - approx_dur_cvx, 4),
            "mv_base": mv0,
            "mv_shocked": mv1,
        })
    return pd.DataFrame(rows)


def portfolio_line(name, df):
    # Aggregate one scenario to the portfolio level (market-value weighted).
    mv0 = df["mv_base"].sum()
    mv1 = df["mv_shocked"].sum()
    full_pct = (mv1 - mv0) / mv0 * 100.0

    # Market-value weighted approximation.
    w = df["mv_base"] / mv0
    approx_dur_only = (w * df["approx_dur_only_pct"]).sum()
    approx_dur_cvx = (w * df["approx_dur_cvx_pct"]).sum()

    gap_pp = full_pct - approx_dur_cvx
    # Gap as a share of the size of the move. We use the absolute move so a gain
    # and a loss are treated the same; some scenarios are gains, so this is a
    # share of the move, not of a loss.
    if abs(full_pct) >= SMALL_MOVE_PCT:
        gap_pct_of_move = gap_pp / abs(full_pct) * 100.0
    else:
        gap_pct_of_move = None

    # Worst bond by absolute approximation gap in this scenario.
    worst = df.iloc[df["gap_pp"].abs().idxmax()]

    return {
        "scenario": name,
        "full_pct": round(full_pct, 4),
        "approx_dur_only_pct": round(approx_dur_only, 4),
        "approx_dur_cvx_pct": round(approx_dur_cvx, 4),
        "gap_pp": round(gap_pp, 4),
        "gap_pct_of_move": None if gap_pct_of_move is None else round(gap_pct_of_move, 2),
        "worst_bond": worst["bond_id"],
        "worst_bond_gap_pp": round(worst["gap_pp"], 4),
    }
