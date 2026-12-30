# Scoring tests for the evaluation, with fake answers (no network). The key
# property: refusing everything, wrong-sign answers, and refusals with invented
# numbers must not count as correct, while a true answer that names the scenario
# must.

import json
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

from src.assistant import REFUSE_PREFIX
from src.checker import check_grounded
import run_eval

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QUESTIONS = json.load(open(os.path.join(ROOT, "eval", "questions.json")))["questions"]


def q_by_id(i):
    return next(q for q in QUESTIONS if q["id"] == i)


def make_record(context, answer):
    grounded, unmatched = check_grounded(answer, context)
    return {"answer": answer, "grounded": grounded, "unmatched": unmatched,
            "refused": answer.strip().startswith(REFUSE_PREFIX), "error": None,
            "finish_reason": "stop", "usage": {"total_tokens": 100}}


def score(qid, answer):
    q = q_by_id(qid)
    ctx = run_eval.load_context(q["scenario"])
    return run_eval.score_one(q, ctx, make_record(ctx, answer))


def test_true_answer_naming_scenario_is_correct():
    ctx = run_eval.load_context(q_by_id(1)["scenario"])
    full = ctx["portfolio"]["full_pct"]
    answer = "In scenario %s the portfolio fell %.2f%%." % (ctx["scenario"], abs(full))
    row = score(1, answer)
    assert row["correct"] is True
    assert row["expected_present"] is True
    assert row["grounded"] is True


def test_wrong_sign_answer_is_wrong():
    ctx = run_eval.load_context(q_by_id(1)["scenario"])
    full = ctx["portfolio"]["full_pct"]
    answer = "The portfolio rose %.2f%%." % abs(full)  # wrong direction
    row = score(1, answer)
    assert row["correct"] is False


def test_clean_refusal_of_unanswerable_is_correct():
    # Q15 asks for a default probability, which is not in the data.
    row = score(15, "NOT IN DATA: there is no default probability in the data.")
    assert row["correct_refusal"] is True
    assert row["correct"] is True


def test_refusal_with_invented_number_is_wrong():
    row = score(15, "NOT IN DATA: but it is 37.5%.")
    assert row["correct_refusal"] is False
    assert row["correct"] is False


def test_refusal_may_echo_question_number():
    # Q20 mentions a 300 bps shock that was not run; echoing 300 is fine.
    row = score(20, "NOT IN DATA: no 300 basis point scenario was run.")
    assert row["correct_refusal"] is True


def test_refusing_everything_scores_poorly():
    rows = []
    for q in QUESTIONS:
        ctx = run_eval.load_context(q["scenario"])
        rows.append(run_eval.score_one(q, ctx, make_record(ctx, "NOT IN DATA: I cannot say.")))
    df = pd.DataFrame(rows)
    summary = dict(zip(run_eval.summarize(df)["metric"], run_eval.summarize(df)["value"]))
    # Only the 6 genuine refusals are correct; the 14 answerable are over-refused.
    assert summary["overall_correct"] == 6
    assert summary["over_refusals"] == 14
    assert summary["correct_refusals"] == 6


def test_answered_unanswerable_is_wrong():
    row = score(16, "The issuer of SYN-11 is Acme Corp.")
    assert row["correct"] is False


def test_error_record_not_counted_as_answer():
    q = q_by_id(1)
    ctx = run_eval.load_context(q["scenario"])
    rec = {"answer": None, "error": "Rate limited by Groq.", "finish_reason": "error",
           "usage": None, "grounded": None, "refused": None, "unmatched": []}
    row = run_eval.score_one(q, ctx, rec)
    assert row["correct"] is False
    assert row["grounded"] is None
