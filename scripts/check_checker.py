# Test the grounding checker both ways against the live scenario context.
#  - true statements built from the real numbers, which must all pass
#  - seeded random fake figures of every kind, to measure how often a made-up
#    number slips through (the false-accept rate)
# The false-accept rates are written to outputs/checker_test.csv and quoted in
# the README limitations.

import json
import os
import random
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.checker import check_grounded

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "outputs")
CTX = os.path.join(OUT, "contexts")
SCENARIO = "widen_2020_rate_up_100"


def true_statements(ctx):
    p = ctx["portfolio"]
    bond = ctx["by_bond"][0]
    ccc = next(b for b in ctx["by_bond"] if b["rating"] == "CCC")
    return {
        "portfolio full_pct signed": "The portfolio value changed by %s%%." % p["full_pct"],
        "portfolio full_pct 'fell'": "The portfolio fell %s%%." % abs(p["full_pct"]),
        "worst bond id": "The worst bond was %s." % p["worst_bond"],
        "gap of move, no direction": "That is %s%% of the move." % abs(p["gap_pct_of_move"]),
        "approx dur+cvx": "The estimate was %s%%." % p["approx_dur_cvx_pct"],
        "rate shift in bps": "Rates rose %d bps." % ctx["rate_shift_bps"],
        "num bonds digits": "There are %d bonds." % p["num_bonds"],
        "num bonds word": "Twenty bonds in total.",
        "as-of date iso": "As of %s." % ctx["as_of"],
        "scenario name + value": "In %s the portfolio fell %s%%." % (ctx["scenario"], abs(p["full_pct"])),
        "a bond full_pct signed": "%s changed by %s%%." % (bond["bond_id"], bond["full_pct"]),
        "a bond maturity in years": "%s is a %g-year bond." % (bond["bond_id"], bond["maturity_years"]),
        "ccc spread in bps": "CCC spreads widened %g bps." % ccc["spread_shift_bps"],
        "two clauses": "With a %d bps rate rise, value fell %s%%." % (ctx["rate_shift_bps"], abs(p["full_pct"])),
    }


def measure(ctx, seed=0, n=3000):
    random.seed(seed)
    cats = [
        ("percent, 2 decimals, -20..20", lambda: "The figure was %.2f%%." % random.uniform(-20, 20)),
        ("percent, 1 decimal, -20..20", lambda: "The figure was %.1f%%." % random.uniform(-20, 20)),
        ("percent, whole, -50..50", lambda: "The figure was %d%%." % random.randint(-50, 50)),
        ("basis points, 0..2000", lambda: "The figure was %d bps." % random.randint(0, 2000)),
        ("price, 2 decimals, 80..110", lambda: "Priced at %.2f." % random.uniform(80, 110)),
        ("bonds count, 1..40", lambda: "There are %d bonds." % random.randint(1, 40)),
        ("years, 1..40", lambda: "A %d-year bond." % random.randint(1, 40)),
        ("dollars, up to 50 million", lambda: "It lost $%d." % random.randint(0, 50000000)),
        ("spelled out percent, 1..19", lambda: "It fell %s percent." % SPELLED[random.randint(1, 19)]),
        ("year, 1990..2030", lambda: "Like the year %d." % random.randint(1990, 2030)),
    ]
    rows = []
    for label, gen in cats:
        accepts = sum(check_grounded(gen(), ctx)[0] for _ in range(n))
        rows.append({"category": label, "samples": n, "false_accept_pct": round(accepts / n * 100, 1)})
    return pd.DataFrame(rows)


SPELLED = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven",
           8: "eight", 9: "nine", 10: "ten", 11: "eleven", 12: "twelve", 13: "thirteen",
           14: "fourteen", 15: "fifteen", 16: "sixteen", 17: "seventeen", 18: "eighteen",
           19: "nineteen"}


def main():
    ctx = json.load(open(os.path.join(CTX, SCENARIO + ".json")))

    print("True statements (all must pass):")
    failed = 0
    for label, text in true_statements(ctx).items():
        ok, unmatched = check_grounded(text, ctx)
        failed += not ok
        print("  [%s] %-30s %s" % ("PASS" if ok else "FAIL", label, "" if ok else unmatched))

    fa = measure(ctx)
    os.makedirs(OUT, exist_ok=True)
    fa.to_csv(os.path.join(OUT, "checker_test.csv"), index=False)
    print("\nFalse-accept rates (outputs/checker_test.csv):")
    print(fa.to_string(index=False))

    if failed:
        print("\n%d true statements failed." % failed)
        sys.exit(1)
    print("\nAll true statements passed.")


if __name__ == "__main__":
    main()
