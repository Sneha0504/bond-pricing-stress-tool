from src.curve import Curve, interp, price_on_curve


def test_interp_flat_outside():
    pts = [(1, 0.04), (5, 0.05)]
    assert interp(0.5, pts) == 0.04
    assert interp(10, pts) == 0.05


def test_interp_midpoint():
    pts = [(1, 0.04), (3, 0.06)]
    assert abs(interp(2, pts) - 0.05) < 1e-12


def make_curve():
    # A simple upward sloping par curve.
    par_points = [(0.5, 0.040), (1, 0.042), (2, 0.045), (5, 0.047),
                  (10, 0.050), (20, 0.054), (30, 0.055)]
    return Curve(par_points)


def test_par_bonds_reprice_to_100():
    curve = make_curve()
    for t, par in zip(curve.grid, curve.par):
        if t in (1, 2, 5, 10, 20, 30):
            price = price_on_curve(curve, par, t)
            assert abs(price - 100) < 1e-6


def test_zero_rates_are_reasonable():
    curve = make_curve()
    for z in curve.zero:
        assert 0 < z < 0.1


def test_spread_lowers_price():
    curve = make_curve()
    no_spread = price_on_curve(curve, 0.05, 10, spread=0.0)
    with_spread = price_on_curve(curve, 0.05, 10, spread=0.01)
    assert with_spread < no_spread
