from src.curve import build_curve
from src.portfolio import load_portfolio, portfolio_measures
from src.stress import build_scenarios, portfolio_line, run_scenario, spread_shift_for


def test_treasury_gets_no_spread_shift():
    treasury = {"type": "Treasury", "rating": "UST"}
    spread_map = {"UST": 999, "BBB": 50}
    assert spread_shift_for(treasury, spread_map) == 0.0


def test_corporate_gets_its_rating_shift():
    bond = {"type": "Corporate", "rating": "BBB"}
    spread_map = {"BBB": 234}
    assert spread_shift_for(bond, spread_map) == 234


def test_approximation_close_for_small_shock():
    curve = build_curve()
    portfolio = load_portfolio()
    measures = portfolio_measures(curve, portfolio)
    scenario = {"rate_bps": 50, "spread": None}
    df = run_scenario(curve, portfolio, measures, scenario)
    line = portfolio_line("rate_up_50", df)
    # For a small parallel shock the gap should be tiny.
    assert abs(line["gap_pp"]) < 0.05


def test_big_shock_has_larger_gap_than_small():
    curve = build_curve()
    portfolio = load_portfolio()
    measures = portfolio_measures(curve, portfolio)
    small = portfolio_line("s", run_scenario(curve, portfolio, measures, {"rate_bps": 50, "spread": None}))
    big = portfolio_line("b", run_scenario(curve, portfolio, measures, {"rate_bps": 200, "spread": None}))
    assert abs(big["gap_pp"]) > abs(small["gap_pp"])


def test_all_scenarios_run():
    curve = build_curve()
    portfolio = load_portfolio()
    measures = portfolio_measures(curve, portfolio)
    for name, sc in build_scenarios().items():
        df = run_scenario(curve, portfolio, measures, sc)
        assert len(df) == len(portfolio)
        line = portfolio_line(name, df)
        assert "full_pct" in line
