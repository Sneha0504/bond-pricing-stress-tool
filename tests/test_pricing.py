from src.pricing import (
    accrued_from_years,
    accrued_interest,
    clean_price,
    convexity,
    days_30_360,
    dirty_price,
    macaulay_duration,
    macaulay_duration_continuous,
    modified_duration,
    price_continuous,
    price_from_yield,
    schedule,
    ytm,
    ytm_from_clean,
)


def test_par_bond_prices_at_100():
    # When the coupon equals the yield, the bond prices at par.
    price = price_from_yield(0.05, 10, 0.05)
    assert abs(price - 100) < 1e-6


def test_discount_bond_below_par():
    price = price_from_yield(0.03, 10, 0.05)
    assert price < 100


def test_premium_bond_above_par():
    price = price_from_yield(0.07, 10, 0.05)
    assert price > 100


def test_ytm_round_trip():
    p = price_from_yield(0.04, 7, 0.035)
    y = ytm(p, 0.04, 7)
    assert abs(y - 0.035) < 1e-8


def test_hull_textbook_price():
    # Hull: 3-year 10% semiannual bond at 12% continuous yield prices at 94.213.
    price = price_continuous(0.10, 3, 0.12)
    assert abs(price - 94.213) < 0.001


def test_hull_textbook_duration():
    dur = macaulay_duration_continuous(0.10, 3, 0.12)
    assert abs(dur - 2.653) < 0.001


def test_modified_vs_numerical_duration():
    coupon, years, y = 0.05, 20, 0.045
    bump = 0.0001
    p0 = price_from_yield(coupon, years, y)
    up = price_from_yield(coupon, years, y + bump)
    down = price_from_yield(coupon, years, y - bump)
    numerical = -(up - down) / (2 * bump * p0)
    analytic = modified_duration(coupon, years, y)
    assert abs(analytic - numerical) < 1e-4


def test_convexity_vs_numerical():
    coupon, years, y = 0.06, 15, 0.05
    bump = 0.0001
    p0 = price_from_yield(coupon, years, y)
    up = price_from_yield(coupon, years, y + bump)
    down = price_from_yield(coupon, years, y - bump)
    numerical = (up + down - 2 * p0) / (p0 * bump ** 2)
    analytic = convexity(coupon, years, y)
    assert abs(analytic - numerical) < 1e-2


def test_macaulay_longer_than_modified():
    mac = macaulay_duration(0.05, 10, 0.05)
    mod = modified_duration(0.05, 10, 0.05)
    assert mac > mod


def test_zero_coupon_duration_equals_maturity():
    # A zero coupon bond's Macaulay duration is its maturity.
    mac = macaulay_duration(0.0, 10, 0.05)
    assert abs(mac - 10) < 1e-9


def test_30_360_day_count():
    # Half a year is 180 days under 30/360.
    assert days_30_360((2026, 1, 1), (2026, 7, 1)) == 180
    # Jan 31 becomes Jan 30 under the US rule, so this spans 28 days.
    assert days_30_360((2026, 1, 31), (2026, 2, 28)) == 28


def test_accrued_interest_half_period():
    # Settlement halfway through a semiannual period accrues half the coupon.
    ai = accrued_interest(0.06, (2026, 1, 1), (2026, 4, 1), (2026, 7, 1))
    assert abs(ai - 1.5) < 1e-9  # coupon is 3.0 per period, half of it


def test_schedule_on_coupon_date():
    # An exact half-year maturity settles on a coupon date: w = 1.
    n, w = schedule(5)
    assert n == 10 and abs(w - 1) < 1e-9


def test_schedule_stub():
    # 4 years 10 months: 10 coupons left, next one two thirds of a period away.
    n, w = schedule(4 + 10 / 12)
    assert n == 10
    assert abs(w - 2 / 3) < 1e-6


def test_stub_dirty_clean_and_ytm():
    # A 5% bond, 4y10m to maturity, priced at a 6% yield. Dirty 96.6828, clean
    # 95.8495, accrued 0.8333.
    years = 4 + 10 / 12
    dirty = dirty_price(0.05, years, 0.06)
    clean = clean_price(0.05, years, 0.06)
    accrued = accrued_from_years(0.05, years)
    assert abs(dirty - 96.6828) < 1e-3
    assert abs(clean - 95.8495) < 1e-3
    assert abs(accrued - 0.8333) < 1e-3
    # YTM solved from the clean price gives back 6%.
    assert abs(ytm_from_clean(clean, 0.05, years) - 0.06) < 1e-6


def test_under_half_a_year():
    # A bond with less than half a year left has a single payment.
    n, w = schedule(0.3)
    assert n == 1
    assert abs(w - 0.6) < 1e-9
    price = price_from_yield(0.04, 0.3, 0.05)
    assert price > 0


def test_stub_duration_works():
    # Duration and convexity should still compute for a stub bond.
    years = 4 + 10 / 12
    assert modified_duration(0.05, years, 0.06) > 0
    assert convexity(0.05, years, 0.06) > 0


def test_on_coupon_dirty_equals_clean():
    # When the bond settles on a coupon date, accrued is zero.
    assert abs(accrued_from_years(0.05, 5)) < 1e-12
    assert abs(dirty_price(0.05, 5, 0.05) - clean_price(0.05, 5, 0.05)) < 1e-12
