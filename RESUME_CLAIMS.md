# Resume claims, tested against the real build

Each claim below was checked against the code and the files in `outputs/`. Marks
are TRUE, PARTLY TRUE, or FALSE. Numbers are copied from the output files.

## (a) Pricing and risk, validated against a second method

Claim as written in the spec:
"Built a Streamlit tool that prices bonds from a Treasury curve and credit spread
and reports duration, convexity, and spread duration, validated against a second
method."

**TRUE.**

- The tool prices bonds off a zero curve bootstrapped from FRED Treasury par
  yields plus a per-bond credit spread (`src/curve.py`, `src/portfolio.py`), and
  the Streamlit app shows price, YTM, Macaulay and modified duration, convexity,
  and spread duration (`app.py`, `outputs/portfolio_measures.csv`).
- Validated several ways (`outputs/validation_*.csv`): closed-form duration and
  convexity match a numerical price bump within 0.000013 and 0.000173; the
  semiannual pricer matches the closed-form annuity formula to 0.0; par bonds
  reprice to 100 off the curve (difference 0.0); and a textbook example (Hull's
  3-year 10% bond at a 12% continuous yield = 94.213, duration 2.653) reproduces
  to three decimals.

Resume-ready version:
"Built a Streamlit bond tool that prices fixed income off a bootstrapped
Treasury zero curve plus a credit spread and reports YTM, Macaulay and modified
duration, convexity, and spread duration; validated the analytics against a
numerical price bump and a closed-form annuity formula (agreement within 2e-4)
and against a textbook example (matched to three decimals)."

## (b) Stress testing and the approximation gap

Claim as written in the spec:
"Stress tested a [actual]-bond synthetic portfolio under rate and spread shocks,
and showed the duration-and-convexity approximation missed full repricing by
[actual]%."

**TRUE**, with the numbers filled in and the estimate called out.

- The portfolio has **20** synthetic bonds (`data/derived/portfolio.csv`).
- Scenarios run: parallel rate shifts of +/-100 and +/-200 bps, a 2025 historical
  spread widening and an estimated 2020-style widening, and the two widenings
  combined with +/-100 bps (`outputs/stress_summary.csv`).
- Leading with the scenarios that do not depend on the 2020 estimate: the
  duration-and-convexity approximation is almost exact for rate moves. The
  largest miss among them was the +200 bps shift, where the estimate was -8.97%
  against a full repricing of -9.02%, a gap of **0.63%** of the move (0.06
  percentage points; 0.77 percentage points for the worst single bond).
- Under the estimated 2020-style widening the gap is larger: as built, full
  repricing -12.34% against a -11.88% estimate, a gap of **3.78%** of the move.
  Because the non-BBB 2020 shocks are an estimate (BBB uses the real Moody's Baa
  move of +234 bps), this ranges from about 0.8% to 3.8% of the move across the
  sensitivity variants (`outputs/widen_2020_sensitivity.csv`).

Resume-ready version:
"Stress tested a 20-bond synthetic fixed income portfolio under parallel rate
shifts (+/-100, +/-200 bps) and spread widening (2025 historical and an estimated
2020-style widening); the duration-plus-convexity approximation tracked full
repricing to within 0.63% of the move for rate shocks, and missed by about 0.8%
to 3.8% of the move under the estimated 2020-style widening."

## (c) Assistant grounded in computed results

Claim as written in the spec:
"Added an LLM explainer grounded in computed results, with [actual]% of [actual]
test answers staying within the data."

**TRUE with 75% of 20, if "within the data" is explained as below.**

- Built: the assistant (Groq free tier, `openai/gpt-oss-20b`) gets only the computed
  numbers for one scenario, must start with `NOT IN DATA:` when the answer is not
  there, and every number in its reply is checked by `src/checker.py`. Prompts and
  outputs are logged.
- Result for the prompt the app uses (v3): **15 of 20 correct (75%)**, meaning the right
  value with every number exact, or a proper refusal (`outputs/eval_summary_v3.csv`).
- What to be careful about:
  - It is 20 questions, run once, on one small model.
  - v3 scored 15 against 11 for v2, but v2 also declined 5 of the 6 unanswerable
    questions in its own words, and the check wrongly rejected one correct v2 answer.
    Counting those, v2 has 17. Do not say the final prompt made the answers more
    accurate.
  - The clear prompt gain is v1 to v2: rounded numbers went from 18 to 1.
  - Do not say it never makes up numbers. In one answer it added two bonds together
    and reported -62.05%.
  - The assistant uses Groq, not the Claude API that the spec asked for.

Resume-ready version:
"Added an LLM explainer restricted to computed results, with an automatic check on
every number it writes; 75% of 20 test answers were fully correct and within the data,
with the failures documented."

## The two or three most important real numbers

1. For rate shocks the duration-plus-convexity approximation tracks full
   repricing to within 0.63% of the move (+200 bps); under the estimated
   2020-style widening the gap is about 0.8% to 3.8% of the move.
2. Pricing analytics validated to within 2e-4 against a numerical bump and 0.0
   against the closed-form annuity formula; par bonds reprice to 100 exactly.
3. LLM explainer: 15 of 20 test answers (75%) fully correct and within the data.

Background: 20-bond synthetic portfolio, market-value weighted modified duration of 4.97
years, total market value about 52.9 million at the 2026-12-28 as-of date.
