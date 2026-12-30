# Bond pricing math for fixed-coupon bonds.
# Conventions: semiannual coupons, bond-equivalent yields (compounded twice a
# year), 30/360 accrued interest. Prices are quoted per 100 of face value.

import math

from scipy.optimize import brentq

FREQ = 2  # coupons per year


def schedule(years, freq=FREQ):
    # How many coupons are left and how far away the next one is, in periods.
    # w is the fraction of a period until the next coupon (0 < w <= 1). When the
    # bond settles on a coupon date w is 1 and the first coupon is a full period
    # away. A short first period (a stub, or settlement between coupon dates)
    # gives w < 1.
    total = years * freq
    n = int(math.ceil(total - 1e-9))
    if n < 1:
        n = 1
    w = total - (n - 1)
    return n, w


def cashflows(coupon_rate, years, freq=FREQ, face=100.0):
    # Cash flow times (in years) and amounts. Handles a short first period, so
    # it also works for settlement between coupon dates and stub maturities.
    n, w = schedule(years, freq)
    coupon = face * coupon_rate / freq
    times = [(w + k) / freq for k in range(n)]
    amounts = [coupon] * n
    amounts[-1] += face
    return times, amounts


def accrued_from_years(coupon_rate, years, freq=FREQ, face=100.0):
    # Accrued interest implied by a short first period: the part of the current
    # coupon already earned. Zero when the bond settles on a coupon date.
    n, w = schedule(years, freq)
    coupon = face * coupon_rate / freq
    return coupon * (1 - w)


def dirty_price(coupon_rate, years, y, freq=FREQ, face=100.0):
    # Present value of all the remaining cash flows (the full, or dirty, price).
    return price_from_yield(coupon_rate, years, y, freq, face)


def clean_price(coupon_rate, years, y, freq=FREQ, face=100.0):
    # Dirty price minus accrued interest, which is what gets quoted.
    return dirty_price(coupon_rate, years, y, freq, face) - accrued_from_years(coupon_rate, years, freq, face)


def ytm_from_clean(clean, coupon_rate, years, freq=FREQ, face=100.0):
    # Solve for the yield that reproduces a quoted (clean) price.
    accrued = accrued_from_years(coupon_rate, years, freq, face)
    return ytm(clean + accrued, coupon_rate, years, freq, face)


def price_from_cashflows(times, amounts, y, freq=FREQ):
    # Discount every cash flow at a flat yield y (compounded freq times a year).
    price = 0.0
    for t, a in zip(times, amounts):
        price += a / (1 + y / freq) ** (t * freq)
    return price


def price_from_yield(coupon_rate, years, y, freq=FREQ, face=100.0):
    times, amounts = cashflows(coupon_rate, years, freq, face)
    return price_from_cashflows(times, amounts, y, freq)


def ytm(price, coupon_rate, years, freq=FREQ, face=100.0):
    # Solve for the yield that reproduces a given price.
    def gap(y):
        return price_from_yield(coupon_rate, years, y, freq, face) - price
    return brentq(gap, -0.5, 2.0)


def macaulay_duration(coupon_rate, years, y, freq=FREQ, face=100.0):
    # Present-value weighted average time to the cash flows, in years.
    times, amounts = cashflows(coupon_rate, years, freq, face)
    price = 0.0
    weighted = 0.0
    for t, a in zip(times, amounts):
        pv = a / (1 + y / freq) ** (t * freq)
        price += pv
        weighted += t * pv
    return weighted / price


def modified_duration(coupon_rate, years, y, freq=FREQ, face=100.0):
    mac = macaulay_duration(coupon_rate, years, y, freq, face)
    return mac / (1 + y / freq)


def convexity(coupon_rate, years, y, freq=FREQ, face=100.0):
    # Second derivative of price with respect to yield, divided by price.
    # Units are years squared.
    times, amounts = cashflows(coupon_rate, years, freq, face)
    price = 0.0
    second = 0.0
    for t, a in zip(times, amounts):
        m = t * freq  # period index
        pv = a / (1 + y / freq) ** m
        price += pv
        second += a * m * (m + 1) / freq ** 2 / (1 + y / freq) ** (m + 2)
    return second / price


def days_30_360(start, end):
    # 30/360 US day count between two (year, month, day) tuples.
    y1, m1, d1 = start
    y2, m2, d2 = end
    if d1 == 31:
        d1 = 30
    if d2 == 31 and d1 == 30:
        d2 = 30
    return (y2 - y1) * 360 + (m2 - m1) * 30 + (d2 - d1)


def accrued_interest(coupon_rate, last_coupon, settlement, next_coupon, freq=FREQ, face=100.0):
    # Coupon earned between the last coupon date and settlement, 30/360.
    coupon = face * coupon_rate / freq
    earned = days_30_360(last_coupon, settlement)
    full = days_30_360(last_coupon, next_coupon)
    return coupon * earned / full


# Continuous compounding version, kept for checking against textbook examples
# that quote continuous rates (for example Hull's bond example).
def price_continuous(coupon_rate, years, rate, freq=FREQ, face=100.0):
    times, amounts = cashflows(coupon_rate, years, freq, face)
    price = 0.0
    for t, a in zip(times, amounts):
        price += a * math.exp(-rate * t)
    return price


def macaulay_duration_continuous(coupon_rate, years, rate, freq=FREQ, face=100.0):
    times, amounts = cashflows(coupon_rate, years, freq, face)
    price = 0.0
    weighted = 0.0
    for t, a in zip(times, amounts):
        pv = a * math.exp(-rate * t)
        price += pv
        weighted += t * pv
    return weighted / price
