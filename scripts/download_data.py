# Downloads the public data we need from FRED and builds the small derived
# tables the app uses. Raw files go in data/raw (not committed, licensing).
# Derived tables go in data/derived and are committed.
#
# FRED serves plain CSV with no key:
#   https://fred.stlouisfed.org/graph/fredgraph.csv?id=SERIES
# Missing values show up as blank or ".".
#
# If data/raw/SERIES.csv already exists it is reused, so you can download the
# files by hand if the network is blocked. Pass --refresh to re-download.

import argparse
import io
import os
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import requests

# We freeze the as-of date so results are repeatable. Re-running this script
# must not silently move it.
AS_OF = "2026-12-28"

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RAW = os.path.join(ROOT, "data", "raw")
DERIVED = os.path.join(ROOT, "data", "derived")

# Treasury par yield series and the maturity (in years) each one stands for.
# The curve is built on a semiannual grid starting at 0.5 years, so the 1 and 3
# month bills are not used and are left out.
TREASURY = {
    "DGS6MO": 0.5,
    "DGS1": 1.0,
    "DGS2": 2.0,
    "DGS3": 3.0,
    "DGS5": 5.0,
    "DGS7": 7.0,
    "DGS10": 10.0,
    "DGS20": 20.0,
    "DGS30": 30.0,
}

# ICE BofA option-adjusted spread series, one per rating bucket, plus indexes.
OAS = {
    "AAA": "BAMLC0A1CAAA",
    "AA": "BAMLC0A2CAA",
    "A": "BAMLC0A3CA",
    "BBB": "BAMLC0A4CBBB",
    "BB": "BAMLH0A1HYBB",
    "B": "BAMLH0A2HYB",
    "CCC": "BAMLH0A3HYC",
    "HY_INDEX": "BAMLH0A0HYM2",
    "CORP_INDEX": "BAMLC0A0CM",
}

# Moody's Baa minus 10y Treasury, used for the 2020 scenario (on FRED from 1990).
BAA10Y = "BAA10Y"


def fred_csv(series_id):
    url = "https://fred.stlouisfed.org/graph/fredgraph.csv"
    params = {"id": series_id}
    r = requests.get(url, params=params, timeout=30)
    r.raise_for_status()
    df = pd.read_csv(io.StringIO(r.text))
    df.columns = ["date", "value"]
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
    return df


def load_series(series_id, refresh):
    # Reuse a file already in data/raw if present (download it by hand from FRED
    # if the network is blocked). A hand-downloaded file has the FRED header
    # "observation_date,SERIES"; our own saved files use "date,value". Either
    # way the first column is the date and the second is the value.
    path = os.path.join(RAW, series_id + ".csv")
    if os.path.exists(path) and not refresh:
        df = pd.read_csv(path)
        df = df.iloc[:, :2]
        df.columns = ["date", "value"]
        df["value"] = pd.to_numeric(df["value"], errors="coerce")
        df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
        return df
    df = fred_csv(series_id)
    df.to_csv(path, index=False)
    return df


def load_all(series_ids, refresh):
    out = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = pool.map(lambda s: (s, load_series(s, refresh)), series_ids)
        for sid, df in results:
            out[sid] = df
    return out


def value_asof(df, date):
    # Latest non-missing value on or before the given date.
    sub = df[(df["date"] <= date) & (df["value"].notna())]
    if len(sub) == 0:
        return None, None
    row = sub.iloc[-1]
    return float(row["value"]), row["date"]


def value_on(df, date):
    sub = df[(df["date"] == date) & (df["value"].notna())]
    if len(sub) == 0:
        return None
    return float(sub.iloc[0]["value"])


def peak_and_prior_low(df, year):
    # Find the series peak within a year, and its lowest value earlier in that
    # same year before the peak date. Returns (low_date, low_val, peak_date,
    # peak_val).
    y = df[(df["date"] >= str(year) + "-01-01") &
           (df["date"] <= str(year) + "-12-31") & df["value"].notna()].copy()
    y = y.sort_values("date").reset_index(drop=True)
    peak_idx = y["value"].idxmax()
    peak_date = y.loc[peak_idx, "date"]
    peak_val = float(y.loc[peak_idx, "value"])
    before = y[y["date"] < peak_date]
    low_idx = before["value"].idxmin()
    low_date = before.loc[low_idx, "date"]
    low_val = float(before.loc[low_idx, "value"])
    return low_date, low_val, peak_date, peak_val


def build_curve(raw):
    rows = []
    for sid, years in TREASURY.items():
        if years <= 0:
            raise SystemExit("Maturity must be positive, got " + str(years) + " for " + sid)
        val, used = value_asof(raw[sid], AS_OF)
        if val is None:
            raise SystemExit("No Treasury data for " + sid + " on or before " + AS_OF)
        rows.append({"series": sid, "years": years, "par_yield_pct": val, "obs_date": used})
    df = pd.DataFrame(rows).sort_values("years")
    df.to_csv(os.path.join(DERIVED, "treasury_curve.csv"), index=False)
    return df


def build_shocks(raw):
    ratings = ["AAA", "AA", "A", "BBB", "BB", "B", "CCC"]

    # 2025 widening window: the HY index peak and its lowest point earlier in
    # 2025, both found in code.
    hy_low_date, hy_low_val, hy_high_date, hy_high_val = peak_and_prior_low(raw["BAMLH0A0HYM2"], 2025)

    move_2025 = {}
    for r in ratings:
        df = raw[OAS[r]]
        lo = value_on(df, hy_low_date)
        hi = value_on(df, hy_high_date)
        if lo is None or hi is None:
            raise SystemExit("Missing OAS for " + r + " on the 2025 window dates")
        move_2025[r] = round((hi - lo) * 100.0, 1)  # percentage points -> bps

    # BAA10Y move over the same 2025 window (the scaling benchmark).
    baa = raw[BAA10Y]
    baa_lo_2025 = value_on(baa, hy_low_date)
    baa_hi_2025 = value_on(baa, hy_high_date)
    baa_move_2025 = (baa_hi_2025 - baa_lo_2025) * 100.0  # bps

    # 2020 widening: BBB is pinned to the actual BAA10Y move, found the same way
    # (peak and the lowest point earlier in 2020).
    baa_low_date, baa_low_val, baa_peak_date, baa_peak_val = peak_and_prior_low(baa, 2020)
    baa_move_2020 = round((baa_peak_val - baa_low_val) * 100.0, 1)  # bps, ~234

    # Other ratings in 2020 are an ESTIMATE: scale the BBB (BAA10Y) move by how
    # much that rating moved in 2025 relative to how BAA10Y moved in 2025.
    move_2020 = {}
    for r in ratings:
        if r == "BBB":
            move_2020[r] = baa_move_2020
        else:
            factor = move_2025[r] / baa_move_2025
            move_2020[r] = round(baa_move_2020 * factor, 1)

    rows = []
    for r in ratings:
        rows.append({
            "rating": r,
            "widen_2025_bps": move_2025[r],
            "widen_2020_bps": move_2020[r],
            "widen_2020_is_estimate": "no" if r == "BBB" else "yes",
        })
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(DERIVED, "scenario_shocks.csv"), index=False)

    meta = pd.DataFrame([
        {"item": "as_of", "value": AS_OF},
        {"item": "hy_low_2025_date", "value": hy_low_date},
        {"item": "hy_low_2025_val", "value": hy_low_val},
        {"item": "hy_high_2025_date", "value": hy_high_date},
        {"item": "hy_high_2025_val", "value": hy_high_val},
        {"item": "baa10y_2025_move_bps", "value": round(baa_move_2025, 1)},
        {"item": "baa10y_low_2020_date", "value": baa_low_date},
        {"item": "baa10y_low_2020_val", "value": baa_low_val},
        {"item": "baa10y_peak_2020_date", "value": baa_peak_date},
        {"item": "baa10y_peak_2020_val", "value": baa_peak_val},
        {"item": "baa10y_2020_move_bps", "value": baa_move_2020},
    ])
    meta.to_csv(os.path.join(DERIVED, "data_facts.csv"), index=False)
    return df


def build_oas_asof(raw):
    ratings = ["AAA", "AA", "A", "BBB", "BB", "B", "CCC"]
    rows = []
    for r in ratings:
        val, used = value_asof(raw[OAS[r]], AS_OF)
        rows.append({"rating": r, "oas_bps": round(val * 100.0, 1), "obs_date": used})
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(DERIVED, "oas_asof.csv"), index=False)
    return df


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--refresh", action="store_true", help="re-download even if raw files exist")
    args = parser.parse_args()

    os.makedirs(RAW, exist_ok=True)
    os.makedirs(DERIVED, exist_ok=True)
    series = list(TREASURY) + list(OAS.values()) + [BAA10Y]
    print("Loading", len(series), "FRED series (refresh=%s)..." % args.refresh)
    raw = load_all(series, args.refresh)
    print("Building derived tables for as-of", AS_OF)
    curve = build_curve(raw)
    shocks = build_shocks(raw)
    oas = build_oas_asof(raw)
    print("Treasury curve:")
    print(curve.to_string(index=False))
    print("Scenario shocks (bps):")
    print(shocks.to_string(index=False))
    print("As-of OAS (bps):")
    print(oas.to_string(index=False))
    print("Done.")


if __name__ == "__main__":
    main()
