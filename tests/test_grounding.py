from src.checker import check_grounded, check_text, convert_words, value_present

CONTEXT = {
    "scenario": "widen_2020_rate_up_100",
    "as_of": "2026-12-28",
    "rate_shift_bps": 100,
    "portfolio": {
        "num_bonds": 20,
        "full_pct": -16.23,
        "approx_dur_cvx_pct": -15.53,
        "gap_pp": -0.70,
        "gap_pct_of_move": -4.32,
        "worst_bond": "SYN-16",
        "worst_bond_gap_pp": -7.90,
    },
    "by_rating": [{"rating": "BBB", "full_pct": -18.20}, {"rating": "CCC", "full_pct": -33.0}],
    "by_bond": [
        {"bond_id": "SYN-16", "rating": "B", "maturity_years": 10, "coupon_pct": 6.5,
         "spread_shift_bps": 896.3, "price_base": 103.4, "full_pct": -24.5},
    ],
}


# ---- grounded answers pass (exact only) ------------------------------------

def test_exact_answer_passes():
    assert check_grounded("The portfolio fell 16.23%, the estimate was -15.53%.", CONTEXT)[0]


def test_bps_quoted_in_bps_passes():
    assert check_grounded("Rates rose 100 bps.", CONTEXT)[0]


def test_unicode_minus_and_hyphen():
    assert check_grounded("\u221216.23 % for SYN\u201116.", CONTEXT)[0]


def test_two_clauses_with_directions():
    assert check_grounded("With a 100 bps rate rise, value fell 16.23%.", CONTEXT)[0]


def test_gap_of_move_no_direction():
    assert check_grounded("(4.32% of the move)", CONTEXT)[0]


def test_date_iso_and_words():
    assert check_grounded("As of 2026-12-28 the losses were large.", CONTEXT)[0]
    assert check_grounded("As of December 28, 2026 the losses were large.", CONTEXT)[0]


def test_scenario_name_removed():
    assert check_grounded("In widen_2020_rate_up_100 the portfolio fell 16.23%.", CONTEXT)[0]


def test_twenty_bonds_word():
    assert check_grounded("Twenty bonds in the portfolio.", CONTEXT)[0]


# ---- ungrounded / wrong answers fail ---------------------------------------

def test_rounded_is_not_grounded():
    res = check_text("The portfolio fell about 16%.", CONTEXT)
    assert res["grounded"] is False
    assert res["rounded"] == ["16"]  # flagged as rounded, not invented


def test_wrong_sign_fails():
    assert not check_grounded("The portfolio rose 16.23%.", CONTEXT)[0]
    assert not check_grounded("+16.23% this scenario.", CONTEXT)[0]
    assert not check_grounded("16.23% higher.", CONTEXT)[0]


def test_wrong_sign_on_positive_value_fails():
    # +5.21 exists in another scenario; "fell 5.21%" claims a loss.
    ctx = dict(CONTEXT)
    ctx["portfolio"] = dict(CONTEXT["portfolio"], full_pct=5.21)
    assert not check_grounded("The portfolio fell 5.21%.", ctx)[0]


def test_percent_not_converted_to_bps():
    # 234% must not match a 234 bps value (no unit conversion).
    ctx = dict(CONTEXT)
    ctx["by_bond"] = [dict(CONTEXT["by_bond"][0], spread_shift_bps=234)]
    assert not check_grounded("Spreads widened 234%.", ctx)[0]


def test_money_is_flagged():
    assert not check_grounded("The portfolio lost $8,775,000.", CONTEXT)[0]
    assert not check_grounded("It lost twelve million dollars.", CONTEXT)[0]


def test_count_does_not_borrow_maturity():
    # A maturity of 10 is in the data, but "30 bonds" is a count and must fail.
    assert not check_grounded("There are 30 bonds.", CONTEXT)[0]


def test_made_up_bond_id_and_year_fail():
    assert not check_grounded("SYN-99 was the worst.", CONTEXT)[0]
    assert not check_grounded("Bond 99 was the worst.", CONTEXT)[0]
    assert not check_grounded("This is like 2008.", CONTEXT)[0]


def test_convert_words_only_with_units():
    assert "16 percent" in convert_words("sixteen percent")
    assert "20 bonds" in convert_words("twenty bonds")
    assert "one scenario" in convert_words("one scenario")  # not a unit, left alone


# ---- value_present, sign and unit aware ------------------------------------

def test_value_present_sign_aware():
    assert value_present("The portfolio fell 16.23%.", -16.23, "full_pct")
    assert not value_present("The portfolio rose 16.23%.", -16.23, "full_pct")
    assert value_present("It changed by -16.23%.", -16.23, "full_pct")


def test_value_present_bps_needs_bps_or_plain():
    assert value_present("Spreads widened 896.3 bps.", 896.3, "spread_shift_bps")
    # Quoted as a percent, it should not count for a bps field.
    assert not value_present("Spreads widened 896.3%.", 896.3, "spread_shift_bps")


def test_value_present_bond_id():
    assert value_present("The worst was SYN-16.", "SYN-16", "worst_bond")
    assert not value_present("The worst was SYN-01.", "SYN-16", "worst_bond")


def test_direction_words_only_apply_to_rates():
    ctx = {"scenario": "widen_2020_rate_up_100",
           "portfolio": {"num_bonds": 20, "full_pct": -16.23, "worst_bond": "SYN-16"},
           "by_bond": [{"bond_id": "SYN-16", "maturity_years": 10, "coupon_pct": 7.0,
                        "price_base": 78.65, "price_shocked": 67.8, "full_pct": -46.25}]}
    good = ["All 20 bonds lost value.",
            "The price of SYN-16 fell from 78.65 to 67.8.",
            "In the 2020 widening the portfolio fell 16.23%.",
            "SYN-16 is a 10-year bond that lost 46.25%.",
            "SYN\u201116 (10\u2011year, 7 % coupon) fell 46.25\u202f%."]
    for text in good:
        assert check_grounded(text, ctx)[0], text
    for text in ["The portfolio rose 16.23%.", "SYN-16 is a 12-year bond.", "It fell 16%."]:
        assert not check_grounded(text, ctx)[0], text
    assert value_present("SYN\u201116 had the largest gap", "SYN-16", "worst_bond")
    assert not value_present("SYN-15 had the largest gap", "SYN-16", "worst_bond")


def test_negative_zero_is_grounded():
    ctx = {"portfolio": {"gap_pp": -0.0}}
    assert check_grounded("The gap was -0.0 percentage points.", ctx)[0]
