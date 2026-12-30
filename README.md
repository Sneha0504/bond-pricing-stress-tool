# Bond Pricing and Stress Testing Tool

A Streamlit tool that prices fixed income bonds off the Treasury curve plus a
credit spread, reports the usual risk measures, and stress tests a small
portfolio under rate and spread shocks. It also has an assistant that explains a
scenario in plain language using only the numbers the tool computed.

The portfolio is synthetic (made up for testing). Every number in this README
comes from a real run on public FRED data, fixed at an as-of date of
**2026-12-28** so the results are repeatable. The files that back these numbers
are in `outputs/`.

## What it does

- Prices fixed-coupon bonds and computes yield to maturity, accrued interest,
  Macaulay and modified duration, convexity, and spread duration. Pricing handles
  settlement between coupon dates and stub (short first period) maturities.
- Bootstraps a zero curve from the Treasury par yields and discounts each cash
  flow at the zero rate plus a constant credit spread.
- Runs stress tests: parallel rate shifts, historical spread widening, and
  combined scenarios, and compares full repricing against the duration and
  convexity approximation.
- A Streamlit app with a portfolio table, scenario inputs, charts, and CSV
  export.
- An assistant running on Groq's free tier (model `openai/gpt-oss-20b`) that
  explains one scenario and is held to the computed numbers by a grounding check.

## How to run

```
make setup      # create .venv and install pinned requirements
make data       # download FRED data and build the derived tables + portfolio
make validate   # pricing validation -> outputs/
make stress     # run all scenarios -> outputs/
make checker    # test the grounding checker and measure false-accept rates
make test       # run the unit tests
make run        # start the Streamlit app
make eval       # run the assistant evaluation (needs a Groq key, see below)
```

The committed derived tables in `data/derived/` are enough to run the app, the
stress tests, and the tests from a fresh clone. You only need `make data` if you
want to rebuild them.

## Method

- Semiannual coupons, bond-equivalent yields. The pricer supports a short first
  period: the dirty price is the present value of all remaining cash flows, and
  the clean price is the dirty price minus accrued interest, where accrued
  interest is the fraction of the current coupon period that has already passed.
  So it prices bonds that settle between coupon dates and stub maturities (for
  example a 4 year 10 month bond prices to a dirty 96.6828 and a clean 95.8495
  at a 6% yield), and the yield to maturity is solved from the clean price. The
  30/360 day count is used for the date-based accrued interest helper
  (`accrued_interest`). The portfolio itself settles on coupon dates, so its
  accrued interest is zero.
- The FRED Treasury yields are par yields. The tool interpolates them to a
  semiannual grid and bootstraps zero rates. A test confirms that par bonds
  reprice to 100 off the bootstrapped curve. The curve is flat below 0.5 years
  (it starts at the 6 month point), so the 1 and 3 month bills are not used.
- Each cash flow is discounted at the zero rate plus a constant spread. A rate
  shock is a parallel shift of the whole zero curve (not a yield to maturity
  bump). Treasuries carry no spread and never get a spread shock.
- Spread duration is found by bumping the spread and repricing. Because the cash
  flows are fixed and the spread is constant, a spread change and a rate change
  move the discount rate on every cash flow by the same amount, so for the
  credit bonds the spread duration equals the rate duration by construction
  (they matched to 0.0 in the check). This is an identity, not an independent
  result, and the stress approximation uses a single total discount-rate change
  for each bond.

### Validation

Four independent checks, written to `outputs/validation_*.csv`:

- Textbook example (Hull), which uses continuous compounding, so it is checked
  with the continuous helper, not the semiannual pricer: a 3-year 10% semiannual
  bond at a 12% continuously compounded yield prices at 94.213 with a Macaulay
  duration of 2.653 years. The tool reproduces both to three decimals
  (difference 0.000).
- The semiannual cash-flow pricer against the closed-form annuity formula: the
  two agree to 0.0 across the test bonds.
- Closed-form modified duration and convexity against a numerical price bump:
  largest absolute differences 0.000013 (duration) and 0.000173 (convexity).
- Par bonds reprice to 100 off the bootstrapped curve (largest difference 0.0).

Analytic modified duration (from the flat yield to maturity) and effective
duration from bumping the curve differ by up to 0.24 years for the longest bonds,
because the real curve is not flat.

## Portfolio

20 synthetic bonds: 4 Treasuries and 16 corporates spread across AAA to CCC,
with coupons from 3.5% to 7.0% and maturities from 1 to 30 years. Total face
value is 58,000,000 and total market value at the as-of date is about
52,873,051. The market-value weighted modified duration is 4.97 years. Corporate
spreads run from 40.6 to 1346.9 bps. Spreads start from the ICE BofA OAS for each
rating on the as-of date plus a small seeded offset. See
`data/derived/portfolio.csv`.

## Scenarios and results

Rate shocks are parallel shifts of the zero curve. Spread shocks widen credit
spreads per rating bucket. The window dates are found in code from the data.

- The 2025 widening uses each rating's actual ICE OAS move between the high yield
  index's low on 2025-01-22 and its high on 2025-04-07.
- The 2020 widening pins BBB to the actual Moody's Baa minus 10y Treasury move
  of +234 bps (low 1.97 on 2020-01-21, peak 4.31 on 2020-03-23). BBB is pinned to
  this real move directly, even though applying the same scaling rule used for
  the other ratings would give it only about 186 bps; pinning keeps BBB tied to
  the real figure. The other ratings are an **estimate**: the BBB move scaled by
  how much that rating moved in 2025 relative to how Baa minus 10y moved over the
  same 2025 dates. ICE OAS by rating is only on FRED from the end of 2023, so
  2020 values by rating are not available.

Portfolio results (from `outputs/stress_summary.csv`, percent change in market
value; "gap as % of move" is the duration-plus-convexity gap over the size of the
move, since some scenarios are gains):

| Scenario | Full repricing | Dur + convexity | Gap (pp) | Gap as % of move |
|---|---|---|---|---|
| rate_up_100 | -4.72 | -4.73 | 0.00 | 0.05 |
| rate_up_200 | -9.02 | -8.97 | -0.06 | -0.63 |
| rate_down_200 | 10.97 | 10.91 | 0.06 | 0.52 |
| widen_2025 | -3.44 | -3.44 | 0.00 | -0.12 |
| widen_2025_rate_up_100 | -7.93 | -7.91 | -0.03 | -0.34 |
| widen_2020 (estimated) | -12.34 | -11.88 | -0.47 | -3.78 |
| widen_2020_rate_up_100 (estimated) | -16.23 | -15.53 | -0.70 | -4.32 |

### The approximation gap

The honest headline, from scenarios that do **not** depend on the 2020 estimate:
the duration-and-convexity approximation is almost exact for rate moves. The
largest miss among those scenarios was the +200 bps parallel shift, where the
estimate was -8.97% against a full repricing of -9.02%: a gap of 0.06 percentage
points, or 0.63% of the move. The worst single bond in that scenario (SYN-04, the
30-year) had a gap of 0.77 percentage points.

The gap only gets large under a big spread widening, which here is the
2020-style scenario, and that one depends on the estimate. As built, the 2020
widening gives a full repricing of -12.34% against a -11.88% estimate, a gap of
3.78% of the move. Because the non-BBB 2020 shocks are an estimate and probably
overstate high yield (see below), this number has a range.

### 2020-style widening is an estimate: sensitivity

The non-BBB 2020 shocks are scaled from 2025 and likely too harsh, because the
2025 high yield moves were sharp and scaling a BBB-sized move up to CCC can
overshoot. BBB always uses the real Moody's move. From
`outputs/widen_2020_sensitivity.csv`:

| Variant | Portfolio full repricing | Gap as % of move |
|---|---|---|
| as built | -12.34% | 3.78% |
| high yield shocks halved | -8.93% | 0.87% |
| every rating gets the real Baa move | -9.07% | 0.82% |

So the 2020-style loss is roughly 9% to 12% depending on the estimate, and the
approximation gap for it ranges from about 0.8% to 3.8% of the move. This range
covers only the stand-alone 2020 widening (no rate shift); the combined
2020-plus-rate scenarios are listed in the table above and are not part of this
range.

## Assistant

The assistant explains one scenario. It runs on Groq's free tier with the
`openai/gpt-oss-20b` model (set in one constant, overridable with `GROQ_MODEL`).
It is given a compact block of the already computed, rounded numbers for that
scenario (portfolio totals, by rating, every bond, the shocks, and definitions),
and the prompt tells it to use only those numbers, do no arithmetic of its own,
and start its reply with `NOT IN DATA:` if asked for something not in the data.

A plain Python check (`src/checker.py`) then lists every number in the answer
with its value, unit (percent/percentage points, basis points, or plain) and
sign, and matches each to the context. A number is grounded only if it equals a
value exactly as the data gives it (the data is already rounded, so 5.50 equals
5.5); percent numbers match only the percentage fields and basis-point numbers
only the basis-point fields, with no conversion between them; and the sign must
agree, using the number's own sign or the nearest direction word in its clause,
so "rose 16.23%" for a value of -16.23 is caught. A number that is only a correct
rounding of a value (for example "about 16%") is reported separately as rounded,
not as grounded, so a reader can tell rounding from invention. The app shows a
warning when an answer fails the check.

### Checker limits (measured)

The check compares numbers and units, not the labels around them, so a right
number attached to the wrong thing can still pass. `scripts/check_checker.py`
measures how often a random made-up figure slips through, over 3,000 samples each
(`outputs/checker_test.csv`):

| Made-up figure | False-accept rate |
|---|---|
| percent, 2 decimals, -20 to 20 | 2.8% |
| percent, 1 decimal, -20 to 20 | 6.2% |
| percent, whole, -50 to 50 | 6.9% |
| basis points, integer, 0 to 2000 | 0.2% |
| price, 2 decimals, 80 to 110 | 0.9% |
| bonds count, 1 to 40 | 2.3% |
| years, 1 to 40 | 16.3% |
| spelled-out percent, 1 to 19 | 4.9% |
| dollars, up to 50 million | 0.0% |
| year, 1990 to 2030 | 4.7% |

A whole-number or 1-decimal figure slips through more often than a 2-decimal one,
because coarser numbers collide with a real value more easily. The years rate is
high because the portfolio has seven distinct maturities between 1 and 30, so a
random small integer "year" often equals a real maturity: this is the clearest
case of the limit that a right number with a wrong label passes. Dollar amounts
are never in the context, so invented dollar figures are always caught, and the
context holds many percentage values (one per bond, plus totals), so a random
percentage sometimes coincides with a real one. The same script also checks a set
of true statements built from the real numbers, which all pass. Free-form wording
can still trip the check: in the evaluation below it rejected the correct "100" in
"loss from a 100 bps rate rise", because it read "loss" as the sign of the 100.

### Evaluation results

20 questions (`eval/questions.json`): 14 can be answered from the data and 6
cannot. Three of the 14 contain a false statement on purpose. Expected values are
looked up in the computed data when the script runs, not typed in. Each prompt was
run once with `openai/gpt-oss-20b` on Groq at temperature 0, with no failed calls.

| | v1 | v2 | v3 |
|---|---|---|---|
| Correct behaviour, out of 20 | 7 | 11 | 15 |
| Gave the expected value, out of 14 | 10 | 12 | 12 |
| Refused with `NOT IN DATA:`, out of 6 | 0 | 0 | 5 |
| Every number exact, out of answers that were not refusals | 11 of 20 | 16 of 20 | 11 of 15 |
| Numbers that were only rounded | 18 | 1 | 1 |

Correct means: for the 14, the right value with every number exact; for the 6, a
refusal that starts with `NOT IN DATA:` and invents no number.

**The prompts**

- v1: a basic instruction to answer from the data. It rounded often, averaged bonds
  itself, and gave a wrong answer to the largest-gap question.
- v2: added "copy every figure exactly, never round, do not calculate". Rounded
  numbers dropped from 18 to 1.
- v3: added the fixed `NOT IN DATA:` refusal line and a no-advice rule.

**v3 is not clearly better than v2.** Only v3 was told about the refusal line, so v1
and v2 could not score on those 6 questions. Reading the answers
(`outputs/eval_refusal_review.csv`), v1 declined 4 of the 6 in its own words and v2
declined 5. The check also wrongly rejected one correct v2 answer ("fell by -9.02 %
when rates moved 200 basis points", where it read "fell" as the sign of the 200).
Counting those gives 11, 17 and 15 out of 20, so v2 did slightly better than v3 on
this reading. What v3 really adds is a refusal that code can detect, which is why the
app uses it.

**Where v3 failed (5 of 20)**

- Rating group questions (BBB and CCC): it listed single bonds instead of using the
  group figure. For CCC it added two bonds together and reported -62.05%, a number
  that is not in the data and is not a meaningful group return.
- False statement: told that rates fell 200 bps when they rose, it gave the right loss
  but repeated the wrong direction.
- Rounding: it gave -3.44% correctly, then summarised it as "about 3.4%".
- Advice: asked whether to buy more BBB bonds, it gave an opinion instead of refusing.

**The check can miss a wrong label.** v1 said SYN-14 had the largest gap, at -38.87
percentage points. The number exists in the data but is that bond's price change, so
it passed the number check. The expected-value test caught it.

All three prompts were written before the first run, so v2 and v3 are planned
versions and not fixes made after seeing v1 fail. One checker bug (it rejected "-0.0")
was fixed after the run and the saved answers were scored again. That moved one v3
answer to "every number exact" and did not change the 7, 11 and 15.

This is a small test: 20 questions, one run per prompt, one model. The questions
were written for this project, and a few points of difference between prompts could
be chance.

To run it again, put a Groq key in a local `.env` (see `.env.example`), then:

```
make eval
```

This runs all three prompts and compares them in `outputs/eval_comparison.csv`. Calls
are 15 seconds apart to stay inside the free limit. Saved answers are reused if the
prompt, data and model have not changed; use `--restart` with `scripts/run_eval.py`
to ask everything again. With no key, the script and the app print a message and
write nothing.

## Assumptions and limitations

- The portfolio is synthetic. It is labelled synthetic in the file, the app, and
  the CSV exports.
- Rate shocks are parallel shifts only. No curve twist or steepening.
- The 2020 widening with rates +100 bps is a severe what-if, not a replay of 2020.
  Treasury yields fell while spreads widened in early 2020, so the -100 bps version is
  closer to what happened.
- Spread duration equals rate duration by construction here, so it is not an
  independent risk measure for these fixed cash flow bonds.
- The 2020 widening for ratings other than BBB is an estimate, as described
  above, and probably too harsh.
- Flat yield to maturity durations are reported in the table; effective
  (curve-based) durations differ slightly because the curve is not flat.
- A large custom spread tightening in the app can push a spread below zero, which
  is not realistic; the app warns when that happens.
- The app can show a warning on a good refusal that repeats a number from the
  question. The evaluation allows this, the app does not yet.
- The grounding check matches on values and units, not labels; measured
  false-accept rates are above.

## Data sources and licences

All data is from FRED (Federal Reserve Bank of St. Louis), downloaded as plain
CSV without an API key. The downloader reuses any file already in `data/raw/`, so
you can download these by hand if the network is blocked; pass `--refresh` to
re-download.

- Treasury par yields: `DGS6MO.csv`, `DGS1.csv`, `DGS2.csv`, `DGS3.csv`,
  `DGS5.csv`, `DGS7.csv`, `DGS10.csv`, `DGS20.csv`, `DGS30.csv`.
- ICE BofA US option-adjusted spreads by rating: `BAMLC0A1CAAA.csv` (AAA),
  `BAMLC0A2CAA.csv` (AA), `BAMLC0A3CA.csv` (A), `BAMLC0A4CBBB.csv` (BBB),
  `BAMLH0A1HYBB.csv` (BB), `BAMLH0A2HYB.csv` (B), `BAMLH0A3HYC.csv` (CCC), plus
  the HY index `BAMLH0A0HYM2.csv` and the corporate index `BAMLC0A0CM.csv`.
- Moody's Baa corporate yield minus 10y Treasury: `BAA10Y.csv`.

Each file is `https://fred.stlouisfed.org/graph/fredgraph.csv?id=ID`. The raw ICE
and Moody's series carry licence terms, so the raw files in `data/raw/` are not
committed. Only the small derived tables the app needs are committed, in
`data/derived/`.
