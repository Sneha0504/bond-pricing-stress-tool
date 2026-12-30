# Streamlit app for the bond pricing and stress testing tool.
# Tabs: Portfolio, Stress test, Approximation check, Assistant.
# The portfolio is synthetic. All numbers come from a repeatable run on public
# FRED data fixed at the as-of date.

import json
import os

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

from src.assistant import ask, credentials_available, model_name
from src.curve import build_curve
from src.portfolio import load_portfolio, portfolio_measures
from src.stress import build_scenarios, portfolio_line, run_scenario

AS_OF = "2026-12-28"
ROOT = os.path.dirname(os.path.abspath(__file__))

st.set_page_config(page_title="Bond Pricing and Stress Testing Tool", layout="wide")


@st.cache_data
def get_measures():
    curve = build_curve()
    portfolio = load_portfolio()
    measures = portfolio_measures(curve, portfolio)
    return portfolio, measures


def get_curve():
    return build_curve()


def bar_chart(labels, values, title, ylabel):
    fig, ax = plt.subplots(figsize=(9, 4))
    colors = ["#c0392b" if v < 0 else "#27ae60" for v in values]
    ax.bar(labels, values, color=colors)
    ax.axhline(0, color="black", linewidth=0.8)
    ax.set_title(title)
    ax.set_ylabel(ylabel)
    ax.grid(axis="y", linestyle=":", linewidth=0.6, alpha=0.7)
    ax.set_axisbelow(True)
    plt.xticks(rotation=60, ha="right", fontsize=8)
    fig.tight_layout()
    return fig


st.title("Bond Pricing and Stress Testing Tool")
st.caption("Synthetic portfolio. As-of " + AS_OF + ". Data: FRED (Treasury par yields, ICE BofA OAS, Moody's Baa).")

portfolio, measures = get_measures()
curve = get_curve()
scenarios = build_scenarios()

tab1, tab2, tab3, tab4 = st.tabs(["Portfolio", "Stress test", "Approximation check", "Assistant"])

with tab1:
    st.subheader("Synthetic portfolio and risk measures")
    st.write("Price is per 100 of face value. Durations are in years, convexity in years squared.")
    st.dataframe(measures, width='stretch')
    measures_out = measures.copy()
    measures_out["synthetic"] = "yes"
    st.download_button(
        "Download portfolio measures (CSV)",
        measures_out.to_csv(index=False),
        file_name="portfolio_measures.csv",
    )

    st.subheader("Treasury zero curve (bootstrapped from par yields)")
    curve_df = pd.DataFrame({
        "years": curve.grid,
        "par_yield_pct": [p * 100 for p in curve.par],
        "zero_rate_pct": [z * 100 for z in curve.zero],
    })
    fig, ax = plt.subplots(figsize=(9, 4))
    ax.plot(curve_df["years"], curve_df["par_yield_pct"], label="par yield", marker="o", markersize=3)
    ax.plot(curve_df["years"], curve_df["zero_rate_pct"], label="zero rate", marker="o", markersize=3)
    ax.set_xlabel("maturity (years)")
    ax.set_ylabel("rate (%)")
    ax.grid(linestyle=":", linewidth=0.6, alpha=0.7)
    ax.set_axisbelow(True)
    ax.legend()
    fig.tight_layout()
    st.pyplot(fig)

with tab2:
    st.subheader("Stress test")
    preset = st.selectbox("Preset scenario", list(scenarios.keys()), index=len(scenarios) - 2)
    st.write("Or set a custom shock:")
    col1, col2 = st.columns(2)
    use_custom = col1.checkbox("Use custom shock instead")
    rate_bps = col1.slider("Parallel rate shift (bps)", -300, 300, 100, 25)
    spread_bps = col2.slider("Spread widening for all corporates (bps)", -200, 800, 100, 25)

    if use_custom:
        spread_map = {r: spread_bps for r in ["AAA", "AA", "A", "BBB", "BB", "B", "CCC"]}
        scenario = {"rate_bps": rate_bps, "spread": spread_map}
        name = "custom"
        # A large tightening can push a bond's spread below zero, which is not
        # realistic. Warn if that happens for any corporate.
        corp = portfolio[portfolio["type"] == "Corporate"]
        if (corp["spread_bps"] + spread_bps < 0).any():
            st.warning("This spread shock makes some corporate spreads go negative, "
                       "which is not realistic. Treat those results with care.")
    else:
        scenario = scenarios[preset]
        name = preset
    if "widen_2020" in name:
        st.info("The 2020 widening for ratings other than BBB is an ESTIMATE scaled from 2025 moves. "
                "BBB uses the actual Moody's Baa minus 10y Treasury move of +234 bps. See the 2020 "
                "sensitivity table in the README for how much the estimate matters.")

    df = run_scenario(curve, portfolio, measures, scenario)
    line = portfolio_line(name, df)

    st.markdown("**Portfolio result**")
    st.write(pd.DataFrame([line]))

    st.pyplot(bar_chart(df["bond_id"].tolist(), df["full_pct"].tolist(),
                        "Full repricing change by bond: " + name, "price change (%)"))

    st.dataframe(df, width='stretch')
    df_out = df.copy()
    df_out["synthetic"] = "yes"
    st.download_button(
        "Download scenario results (CSV)",
        df_out.to_csv(index=False),
        file_name="stress_" + name + ".csv",
    )

with tab3:
    st.subheader("Approximation check: duration and convexity vs full repricing")
    st.write("Gap = full repricing percent minus the duration-plus-convexity estimate, in percentage points.")
    rows = []
    for nm, sc in scenarios.items():
        d = run_scenario(curve, portfolio, measures, sc)
        rows.append(portfolio_line(nm, d))
    summary = pd.DataFrame(rows)
    st.dataframe(summary, width='stretch')

    fig, ax = plt.subplots(figsize=(9, 4))
    ax.bar(summary["scenario"], summary["full_pct"], width=0.4, align="edge", label="full repricing", color="#2980b9")
    ax.bar(summary["scenario"], summary["approx_dur_cvx_pct"], width=-0.4, align="edge", label="dur + convexity", color="#e67e22")
    ax.axhline(0, color="black", linewidth=0.8)
    ax.set_ylabel("portfolio change (%)")
    ax.grid(axis="y", linestyle=":", linewidth=0.6, alpha=0.7)
    ax.set_axisbelow(True)
    plt.xticks(rotation=60, ha="right", fontsize=8)
    ax.legend()
    fig.tight_layout()
    st.pyplot(fig)
    summary_out = summary.copy()
    summary_out["synthetic"] = "yes"
    st.download_button("Download approximation summary (CSV)", summary_out.to_csv(index=False), file_name="approximation_summary.csv")

with tab4:
    st.subheader("Assistant")
    st.write("The assistant explains one scenario using only the computed numbers, running on "
             "Groq (" + model_name() + "). Every figure in its answer is checked against the data.")
    if not credentials_available():
        st.warning("No GROQ_API_KEY is set, so the assistant cannot run. Put a key in a local .env "
                   "to use it. Nothing is sent and nothing is logged without a key.")
    scen = st.selectbox("Scenario to explain", list(scenarios.keys()), index=len(scenarios) - 2, key="assist_scen")
    question = st.text_input("Ask about this scenario", "What happened to the whole portfolio and by how much did the approximation miss?")
    if st.button("Ask"):
        if not credentials_available():
            st.error("Cannot ask without a GROQ_API_KEY.")
        else:
            ctx_path = os.path.join(ROOT, "outputs", "contexts", scen + ".json")
            context = json.load(open(ctx_path))
            record = ask(context, question)
            if record.get("error"):
                st.error("The assistant could not answer: " + record["error"])
            else:
                st.write(record["answer"])
                if record["finish_reason"] == "length":
                    st.warning("The answer was cut off at the token limit.")
                if record["grounded"]:
                    st.success("Every number in this answer was found in the scenario data.")
                else:
                    st.error("Warning: these figures were not found in the data: " + str(record["unmatched"]))
