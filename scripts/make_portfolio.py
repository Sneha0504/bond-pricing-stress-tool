# Build a small SYNTHETIC portfolio of 20 bonds. Everything here is made up for
# testing the tool. Spreads start from the as-of ICE OAS for each rating bucket
# plus a small seeded offset. Nothing is a real security.

import os
import random

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DERIVED = os.path.join(ROOT, "data", "derived")

SEED = 7


def main():
    random.seed(SEED)
    oas = pd.read_csv(os.path.join(DERIVED, "oas_asof.csv"))
    oas_by_rating = dict(zip(oas["rating"], oas["oas_bps"]))

    # A fixed spread of ratings so the mix is sensible and repeatable.
    plan = [
        ("Treasury", None),
        ("Treasury", None),
        ("Treasury", None),
        ("Treasury", None),
        ("Corporate", "AAA"),
        ("Corporate", "AAA"),
        ("Corporate", "AA"),
        ("Corporate", "AA"),
        ("Corporate", "A"),
        ("Corporate", "A"),
        ("Corporate", "BBB"),
        ("Corporate", "BBB"),
        ("Corporate", "BBB"),
        ("Corporate", "BB"),
        ("Corporate", "BB"),
        ("Corporate", "B"),
        ("Corporate", "B"),
        ("Corporate", "CCC"),
        ("Corporate", "CCC"),
        ("Corporate", "A"),
    ]

    maturities = [1, 2, 3, 5, 7, 10, 15, 20, 30]

    rows = []
    for i, (kind, rating) in enumerate(plan, start=1):
        maturity = random.choice(maturities)
        if kind == "Treasury":
            # Coupon roughly near current yields.
            coupon = round(random.uniform(3.5, 5.0) * 2) / 2
            spread = 0.0
            rating_label = "UST"
        else:
            coupon = round(random.uniform(3.0, 7.5) * 2) / 2
            base = oas_by_rating[rating]
            # Small synthetic offset so bonds in a bucket are not identical.
            offset = random.uniform(-15, 25)
            spread = round(base + offset, 1)
            rating_label = rating
        face = random.choice([1_000_000, 2_000_000, 5_000_000])
        rows.append({
            "bond_id": "SYN-%02d" % i,
            "type": kind,
            "rating": rating_label,
            "coupon_pct": coupon,
            "maturity_years": maturity,
            "face_value": face,
            "spread_bps": spread,
            "synthetic": "yes",
        })

    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(DERIVED, "portfolio.csv"), index=False)
    print("Wrote synthetic portfolio with", len(df), "bonds")
    print(df.to_string(index=False))


if __name__ == "__main__":
    main()
