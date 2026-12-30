# Build a zero-coupon curve from the Treasury par yields and discount cash
# flows off it. FRED gives par yields at a handful of tenors. We interpolate to
# a semiannual grid and bootstrap the zero rates, then test that par bonds
# reprice to 100.

import os

import pandas as pd

from src.pricing import cashflows

FREQ = 2

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DERIVED = os.path.join(ROOT, "data", "derived")


def load_par_yields():
    df = pd.read_csv(os.path.join(DERIVED, "treasury_curve.csv"))
    # tenor years -> par yield as a decimal
    return list(zip(df["years"].tolist(), (df["par_yield_pct"] / 100.0).tolist()))


def interp(x, points):
    # Linear interpolation on a list of (x, y) points, flat outside the ends.
    points = sorted(points)
    if x <= points[0][0]:
        return points[0][1]
    if x >= points[-1][0]:
        return points[-1][1]
    for i in range(1, len(points)):
        x0, y0 = points[i - 1]
        x1, y1 = points[i]
        if x <= x1:
            w = (x - x0) / (x1 - x0)
            return y0 + w * (y1 - y0)
    return points[-1][1]


class Curve:
    def __init__(self, par_points, max_years=30, freq=FREQ):
        self.freq = freq
        # Semiannual grid from 0.5 years out to the longest tenor.
        n = int(round(max_years * freq))
        self.grid = [(i + 1) / freq for i in range(n)]
        self.par = [interp(t, par_points) for t in self.grid]
        self._bootstrap()

    def _bootstrap(self):
        # Solve for discount factors one tenor at a time.
        self.df = []
        for c in self.par:
            coupon = 100.0 * c / self.freq
            s = sum(self.df)  # sum of earlier discount factors
            df_k = (100.0 - coupon * s) / (coupon + 100.0)
            self.df.append(df_k)
        # Zero rates (semiannually compounded) implied by the discount factors.
        self.zero = []
        for i, df in enumerate(self.df):
            periods = i + 1
            z = self.freq * ((1.0 / df) ** (1.0 / periods) - 1.0)
            self.zero.append(z)

    def zero_rate(self, t):
        return interp(t, list(zip(self.grid, self.zero)))

    def discount_factor(self, t, spread=0.0, rate_shift=0.0):
        # Discount at the zero rate plus a constant spread, with an optional
        # parallel shift of the whole zero curve. All in decimals.
        z = self.zero_rate(t) + rate_shift
        return 1.0 / (1 + (z + spread) / self.freq) ** (t * self.freq)


def build_curve():
    return Curve(load_par_yields())


def price_on_curve(curve, coupon_rate, years, spread=0.0, rate_shift=0.0, spread_shift=0.0, face=100.0):
    # Price a fixed-coupon bond off the curve. Cash flows fall on a semiannual
    # grid and settle on a coupon date.
    times, amounts = cashflows(coupon_rate, years, FREQ, face)
    price = 0.0
    for t, a in zip(times, amounts):
        price += a * curve.discount_factor(t, spread + spread_shift, rate_shift)
    return price
