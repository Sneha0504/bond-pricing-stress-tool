# Run every scenario, write the per-bond and portfolio-level result tables to
# outputs/, and save a compact JSON context per scenario for the assistant.

import json
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.curve import build_curve
from src.portfolio import load_portfolio, portfolio_measures
from src.stress import build_scenarios, portfolio_line, run_scenario, widen_2020_variants

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "outputs")
CTX = os.path.join(OUT, "contexts")

AS_OF = "2026-12-28"

DEFINITIONS = {
    "full_pct": "percent change in the bond or portfolio market value from full repricing",
    "approx_dur_only_pct": "percent change estimated from modified duration only",
    "approx_dur_cvx_pct": "percent change estimated from modified duration plus convexity",
    "gap_pp": "full_pct minus approx_dur_cvx_pct, in percentage points",
    "rate_shift": "parallel shift of the zero curve in basis points",
    "spread_shift": "change in credit spread in basis points, zero for Treasuries",
}


def context_for(scenario_name, scenario, df, line):
    # A compact, already rounded JSON for one scenario. The assistant may only
    # use these numbers and must not compute new ones.
    by_bond = []
    for _, r in df.iterrows():
        by_bond.append({
            "bond_id": r["bond_id"],
            "type": r["type"],
            "rating": r["rating"],
            "maturity_years": round(float(r["maturity_years"]), 4),
            "coupon_pct": round(float(r["coupon_pct"]), 4),
            "rate_shift_bps": int(r["rate_shift_bps"]),
            "spread_shift_bps": round(float(r["spread_shift_bps"]), 1),
            "price_base": round(float(r["price_base"]), 2),
            "price_shocked": round(float(r["price_shocked"]), 2),
            "full_pct": round(float(r["full_pct"]), 2),
            "approx_dur_cvx_pct": round(float(r["approx_dur_cvx_pct"]), 2),
            "gap_pp": round(float(r["gap_pp"]), 2),
        })

    # By rating totals (market-value weighted full percent).
    by_rating = []
    for rating, g in df.groupby("rating"):
        mv0 = g["mv_base"].sum()
        mv1 = g["mv_shocked"].sum()
        by_rating.append({
            "rating": rating,
            "full_pct": round((mv1 - mv0) / mv0 * 100.0, 2),
        })

    return {
        "as_of": AS_OF,
        "scenario": scenario_name,
        "rate_shift_bps": scenario["rate_bps"],
        "portfolio": {
            "num_bonds": len(df),
            "full_pct": round(float(line["full_pct"]), 2),
            "approx_dur_only_pct": round(float(line["approx_dur_only_pct"]), 2),
            "approx_dur_cvx_pct": round(float(line["approx_dur_cvx_pct"]), 2),
            "gap_pp": round(float(line["gap_pp"]), 2),
            "gap_pct_of_move": line["gap_pct_of_move"],
            "worst_bond": line["worst_bond"],
            "worst_bond_gap_pp": round(float(line["worst_bond_gap_pp"]), 2),
        },
        "by_rating": by_rating,
        "by_bond": by_bond,
        "definitions": DEFINITIONS,
        "note": "All figures come from a repeatable run on public FRED data. The portfolio is synthetic.",
    }


def main():
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(CTX, exist_ok=True)

    curve = build_curve()
    portfolio = load_portfolio()
    measures = portfolio_measures(curve, portfolio)
    measures.to_csv(os.path.join(OUT, "portfolio_measures.csv"), index=False)

    scenarios = build_scenarios()
    summary_rows = []
    for name, scenario in scenarios.items():
        df = run_scenario(curve, portfolio, measures, scenario)
        df.drop(columns=["mv_base", "mv_shocked"]).to_csv(
            os.path.join(OUT, "stress_" + name + ".csv"), index=False)
        line = portfolio_line(name, df)
        summary_rows.append(line)

        ctx = context_for(name, scenario, df, line)
        with open(os.path.join(CTX, name + ".json"), "w") as f:
            json.dump(ctx, f, indent=2)

    summary = pd.DataFrame(summary_rows)
    summary.to_csv(os.path.join(OUT, "stress_summary.csv"), index=False)

    # Sensitivity of the 2020-style widening to the estimate for the non-BBB
    # ratings: run it three ways (as built, high yield shocks halved, every
    # rating given the real Baa move). BBB is always the real move.
    sens_rows = []
    for variant, spread_map in widen_2020_variants().items():
        df = run_scenario(curve, portfolio, measures, {"rate_bps": 0, "spread": spread_map})
        line = portfolio_line("widen_2020_" + variant, df)
        sens_rows.append({
            "variant": variant,
            "full_pct": line["full_pct"],
            "approx_dur_cvx_pct": line["approx_dur_cvx_pct"],
            "gap_pp": line["gap_pp"],
            "gap_pct_of_move": line["gap_pct_of_move"],
        })
    sens = pd.DataFrame(sens_rows)
    sens.to_csv(os.path.join(OUT, "widen_2020_sensitivity.csv"), index=False)

    # Headline numbers for the README and resume. Lead with the scenarios that do
    # NOT depend on the 2020 estimate (the rate shifts and the 2025 widening),
    # then give the 2020-style result as estimated, with its range.
    sized = summary.dropna(subset=["gap_pct_of_move"]).copy()
    sized["abs_gap_share"] = sized["gap_pct_of_move"].abs()
    non_estimate = sized[~sized["scenario"].str.contains("2020")]
    best = non_estimate.loc[non_estimate["abs_gap_share"].idxmax()]
    full_range = sens["gap_pct_of_move"].abs()
    headline = pd.DataFrame([
        {"metric": "num_bonds", "value": len(portfolio)},
        {"metric": "non_estimate_worst_scenario", "value": best["scenario"]},
        {"metric": "non_estimate_worst_full_pct", "value": best["full_pct"]},
        {"metric": "non_estimate_worst_approx_dur_cvx_pct", "value": best["approx_dur_cvx_pct"]},
        {"metric": "non_estimate_worst_gap_pp", "value": best["gap_pp"]},
        {"metric": "non_estimate_worst_gap_pct_of_move", "value": best["gap_pct_of_move"]},
        {"metric": "widen_2020_as_built_full_pct", "value": sens.iloc[0]["full_pct"]},
        {"metric": "widen_2020_as_built_gap_pct_of_move", "value": sens.iloc[0]["gap_pct_of_move"]},
        {"metric": "widen_2020_gap_share_min", "value": round(full_range.min(), 2)},
        {"metric": "widen_2020_gap_share_max", "value": round(full_range.max(), 2)},
    ])
    headline.to_csv(os.path.join(OUT, "stress_headline.csv"), index=False)

    print("Portfolio measures written. Scenario summary:")
    print(summary.to_string(index=False))
    print("\n2020 sensitivity:")
    print(sens.to_string(index=False))
    print("\nHeadline:")
    print(headline.to_string(index=False))


if __name__ == "__main__":
    main()
