# Validate the pricing math two ways and write the results to outputs/.
# 1. Against a textbook example (Hull, continuous compounding).
# 2. Analytic duration and convexity against a numerical price bump.
# 3. That par bonds reprice to 100 off the bootstrapped curve.

import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.curve import build_curve, price_on_curve
from src.portfolio import load_portfolio, price_bond
from src.pricing import (
    convexity,
    macaulay_duration_continuous,
    modified_duration,
    price_continuous,
    price_from_yield,
    ytm,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "outputs")


def textbook_check():
    # Hull's example uses CONTINUOUS compounding, so it is checked with the
    # continuous helper, not the semiannual pricer: a 3-year bond, 10% coupon
    # paid semiannually, priced at a 12% continuously compounded yield. The book
    # gives price 94.213 and a Macaulay duration of 2.653 years.
    price = price_continuous(0.10, 3, 0.12)
    dur = macaulay_duration_continuous(0.10, 3, 0.12)
    return [
        {"check": "Hull bond price (continuous)", "computed": round(price, 3), "reference": 94.213,
         "difference": round(price - 94.213, 3)},
        {"check": "Hull bond duration (continuous, yrs)", "computed": round(dur, 3), "reference": 2.653,
         "difference": round(dur - 2.653, 3)},
    ]


def annuity_formula(coupon_rate, years, y, face=100.0, freq=2):
    # Closed-form price of a fixed-coupon bond with semiannual compounding, used
    # as a second, independent check on the cash-flow pricer.
    n = int(round(years * freq))
    c = face * coupon_rate / freq
    i = y / freq
    return c * (1 - (1 + i) ** (-n)) / i + face * (1 + i) ** (-n)


def annuity_check():
    # Compare the semiannual cash-flow pricer against the closed-form annuity.
    rows = []
    for coupon, years, y in [(0.05, 5, 0.05), (0.08, 10, 0.03), (0.02, 20, 0.06), (0.06, 30, 0.055)]:
        cf = price_from_yield(coupon, years, y)
        closed = annuity_formula(coupon, years, y)
        rows.append({
            "bond": "%.0f%% %dy @ %.1f%%" % (coupon * 100, years, y * 100),
            "cashflow_price": round(cf, 6),
            "annuity_formula_price": round(closed, 6),
            "difference": round(cf - closed, 8),
        })
    return rows


def numerical_vs_analytic():
    # Compare the closed-form modified duration and convexity against a small
    # numerical price shock, for a few bonds.
    rows = []
    cases = [
        (0.05, 5, 0.05),
        (0.03, 10, 0.045),
        (0.07, 30, 0.055),
        (0.00, 7, 0.05),   # zero coupon
    ]
    bump = 0.0001  # 1 basis point
    for coupon, years, y in cases:
        p0 = price_from_yield(coupon, years, y)
        up = price_from_yield(coupon, years, y + bump)
        down = price_from_yield(coupon, years, y - bump)

        mod_analytic = modified_duration(coupon, years, y)
        mod_numerical = -(up - down) / (2 * bump * p0)

        cvx_analytic = convexity(coupon, years, y)
        cvx_numerical = (up + down - 2 * p0) / (p0 * bump ** 2)

        rows.append({
            "bond": "%.0f%% %dy @ %.1f%%" % (coupon * 100, years, y * 100),
            "mod_dur_analytic": round(mod_analytic, 6),
            "mod_dur_numerical": round(mod_numerical, 6),
            "mod_dur_diff": round(mod_analytic - mod_numerical, 6),
            "convexity_analytic": round(cvx_analytic, 6),
            "convexity_numerical": round(cvx_numerical, 6),
            "convexity_diff": round(cvx_analytic - cvx_numerical, 6),
        })
    return rows


def ytm_round_trip():
    rows = []
    for coupon, years, y in [(0.05, 5, 0.05), (0.08, 10, 0.03), (0.02, 20, 0.06)]:
        p = price_from_yield(coupon, years, y)
        back = ytm(p, coupon, years)
        rows.append({
            "bond": "%.0f%% %dy" % (coupon * 100, years),
            "yield_in": y,
            "yield_out": round(back, 8),
            "difference": round(back - y, 10),
        })
    return rows


def par_reprice_check():
    # A bond whose coupon equals the par yield at that tenor should price at 100
    # off the bootstrapped zero curve.
    curve = build_curve()
    rows = []
    for t, par in zip(curve.grid, curve.par):
        if abs(t - round(t)) < 1e-9 and t in (1, 2, 5, 10, 20, 30):
            price = price_on_curve(curve, par, t)
            rows.append({
                "tenor_years": t,
                "par_yield_pct": round(par * 100, 4),
                "repriced": round(price, 6),
                "difference": round(price - 100, 6),
            })
    return rows


def effective_duration_check():
    # For the portfolio bonds, compare the analytic modified duration (from the
    # flat yield to maturity) against an effective duration found by bumping the
    # whole curve, and check that spread duration matches rate duration for the
    # credit bonds (they should, since the cash flows are fixed).
    curve = build_curve()
    portfolio = load_portfolio()
    bump = 0.0001
    rows = []
    for _, bond in portfolio.iterrows():
        p0 = price_bond(curve, bond)
        up = price_bond(curve, bond, rate_shift=bump)
        down = price_bond(curve, bond, rate_shift=-bump)
        eff_rate_dur = -(up - down) / (2 * bump * p0)

        y = ytm(p0, bond["coupon_pct"] / 100.0, bond["maturity_years"])
        analytic_mod = modified_duration(bond["coupon_pct"] / 100.0, bond["maturity_years"], y)

        if bond["type"] == "Treasury":
            spread_dur = 0.0
        else:
            su = price_bond(curve, bond, spread_shift=bump)
            sd = price_bond(curve, bond, spread_shift=-bump)
            spread_dur = -(su - sd) / (2 * bump * p0)

        rows.append({
            "bond_id": bond["bond_id"],
            "type": bond["type"],
            "analytic_mod_dur": round(analytic_mod, 4),
            "effective_rate_dur": round(eff_rate_dur, 4),
            "effective_spread_dur": round(spread_dur, 4),
            "analytic_vs_effective_diff": round(analytic_mod - eff_rate_dur, 4),
            "rate_vs_spread_dur_diff": round(eff_rate_dur - spread_dur, 4) if bond["type"] != "Treasury" else None,
        })
    return rows


def main():
    os.makedirs(OUT, exist_ok=True)

    textbook = textbook_check()
    pd.DataFrame(textbook).to_csv(os.path.join(OUT, "validation_textbook.csv"), index=False)

    annuity = annuity_check()
    pd.DataFrame(annuity).to_csv(os.path.join(OUT, "validation_annuity.csv"), index=False)

    numeric = numerical_vs_analytic()
    pd.DataFrame(numeric).to_csv(os.path.join(OUT, "validation_numerical.csv"), index=False)

    rt = ytm_round_trip()
    pd.DataFrame(rt).to_csv(os.path.join(OUT, "validation_ytm.csv"), index=False)

    par = par_reprice_check()
    pd.DataFrame(par).to_csv(os.path.join(OUT, "validation_par_reprice.csv"), index=False)

    eff = effective_duration_check()
    pd.DataFrame(eff).to_csv(os.path.join(OUT, "validation_effective_duration.csv"), index=False)

    # The single worst absolute differences, handy for the README and resume.
    max_mod_diff = max(abs(r["mod_dur_diff"]) for r in numeric)
    max_cvx_diff = max(abs(r["convexity_diff"]) for r in numeric)
    max_par_diff = max(abs(r["difference"]) for r in par)
    max_annuity_diff = max(abs(r["difference"]) for r in annuity)
    max_eff_diff = max(abs(r["analytic_vs_effective_diff"]) for r in eff)
    spread_diffs = [abs(r["rate_vs_spread_dur_diff"]) for r in eff if r["rate_vs_spread_dur_diff"] is not None]
    max_spread_diff = max(spread_diffs)
    summary = pd.DataFrame([
        {"metric": "hull_price_diff", "value": textbook[0]["difference"]},
        {"metric": "hull_duration_diff", "value": textbook[1]["difference"]},
        {"metric": "max_abs_mod_dur_diff_analytic_vs_numerical", "value": round(max_mod_diff, 8)},
        {"metric": "max_abs_convexity_diff_analytic_vs_numerical", "value": round(max_cvx_diff, 8)},
        {"metric": "max_abs_par_reprice_diff", "value": round(max_par_diff, 8)},
        {"metric": "max_abs_annuity_vs_cashflow_price_diff", "value": round(max_annuity_diff, 10)},
        {"metric": "max_abs_analytic_vs_effective_dur_diff", "value": round(max_eff_diff, 6)},
        {"metric": "max_abs_rate_vs_spread_dur_diff_credit", "value": round(max_spread_diff, 8)},
    ])
    summary.to_csv(os.path.join(OUT, "validation_summary.csv"), index=False)

    print("Textbook check:")
    print(pd.DataFrame(textbook).to_string(index=False))
    print("\nAnalytic vs numerical:")
    print(pd.DataFrame(numeric).to_string(index=False))
    print("\nPar reprice check:")
    print(pd.DataFrame(par).to_string(index=False))
    print("\nSummary:")
    print(summary.to_string(index=False))


if __name__ == "__main__":
    main()
