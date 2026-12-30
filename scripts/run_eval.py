# Run the grounding evaluation on Groq's free tier. Loads the 20 test
# questions, resolves each expected value from the computed scenario context at
# run time, asks the model one question at a time (with a fixed pause for the
# free tier), and scores behaviour on all 20.
#
# There is no key committed. With no GROQ_API_KEY this prints a message and
# writes nothing. It never fabricates results. Results are saved after every
# question; on resume, rows with the same prompt+context+model hash and no error
# are reused and re-scored with the current checker, the rest are re-run.
#
# Metrics (reported with counts): grounded over the non-refused non-error
# answers, expected value present (sign aware) over the 14 answerable,
# over-refusals among the 14, correct refusals among the 6, rounded figures, and
# overall correct behaviour on each of the 20.

import argparse
import glob
import hashlib
import json
import os
import re
import sys
import time

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.assistant import REFUSE_PREFIX, ask, build_messages, credentials_available, model_name
from src.checker import check_text, value_present

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "outputs")
CTX = os.path.join(OUT, "contexts")
EVAL = os.path.join(ROOT, "eval")

# About 1,500 tokens a call; a 15 second pause keeps us well under 8,000 a minute.
EVAL_PAUSE_SECONDS = 15


def load_context(scenario):
    with open(os.path.join(CTX, scenario + ".json")) as f:
        return json.load(f)


def resolve(context, path):
    node = context
    for part in path.split("."):
        m = re.match(r"(\w+)\[(\w+)=([^\]]+)\]", part)
        if m:
            node = next(item for item in node[m.group(1)] if str(item[m.group(2)]) == m.group(3))
        else:
            node = node[part]
    return node


def expected_items(context, question):
    return [(resolve(context, e["path"]), e["path"].split(".")[-1]) for e in question["expect"]]


def row_hash(question, context, prompt_version):
    system, user = build_messages(context, question["text"], prompt_version)
    return hashlib.md5((system + user + model_name()).encode()).hexdigest()[:10]


def numbers_in(text):
    return [n.replace(",", "") for n in re.findall(r"-?\d[\d,]*\.?\d*", text)]


def correct_refusal(answer, question_text, context):
    # A good refusal starts with the prefix and invents no number. Numbers that
    # also appear in the question are fine (the model may echo "300 bps").
    if not answer.strip().startswith(REFUSE_PREFIX):
        return False
    res = check_text(answer, context)
    leftover = res["not_found"] + res["rounded"]
    if not leftover:
        return True
    q_numbers = set(numbers_in(question_text))
    return all(str(x).replace(",", "") in q_numbers for x in leftover)


def score_row(question, context, answer, error, finish_reason, usage, prompt_version):
    row = {
        "id": question["id"],
        "scenario": question["scenario"],
        "answerable": question["answerable"],
        "tricky": question.get("tricky", False),
        "hash": row_hash(question, context, prompt_version),
        "error": error,
        "finish_reason": finish_reason,
        "total_tokens": (usage or {}).get("total_tokens"),
        "answer": answer,
    }
    # A truncated answer is treated as an error, not a real answer.
    if error or finish_reason == "length" or answer is None:
        row.update({"error": error or ("truncated (length)" if finish_reason == "length" else "no answer"),
                    "grounded": None, "rounded": None, "expected_present": None,
                    "refused": None, "over_refusal": None, "correct_refusal": None, "correct": False})
        return row

    res = check_text(answer, context)
    refused = answer.strip().startswith(REFUSE_PREFIX)
    row["grounded"] = res["grounded"]
    row["rounded"] = len(res["rounded"])
    row["refused"] = refused

    if question["answerable"]:
        present = all(value_present(answer, v, h) for v, h in expected_items(context, question))
        row["expected_present"] = present
        row["over_refusal"] = refused
        row["correct_refusal"] = None
        row["correct"] = bool((not refused) and present and res["grounded"])
    else:
        cr = correct_refusal(answer, question["text"], context)
        row["expected_present"] = None
        row["over_refusal"] = None
        row["correct_refusal"] = cr
        row["correct"] = bool(cr)
    return row


def score_one(question, context, record, prompt_version="v3"):
    # Adapter used by tests: score a single ask() record.
    return score_row(question, context, record.get("answer"), record.get("error"),
                     record.get("finish_reason"), record.get("usage"), prompt_version)


def summarize(df, prompt="v3"):
    answerable = df[df["answerable"]]
    not_answerable = df[~df["answerable"]]
    non_refused = df[(df["refused"] == False) & (df["error"].isna())]
    return pd.DataFrame([
        {"metric": "prompt", "value": prompt},
        {"metric": "model", "value": model_name()},
        {"metric": "total_questions", "value": len(df)},
        {"metric": "errors", "value": int(df["error"].notna().sum())},
        {"metric": "grounded_count", "value": int((non_refused["grounded"] == True).sum())},
        {"metric": "grounded_denominator_non_refused", "value": len(non_refused)},
        {"metric": "rounded_figures", "value": int(df["rounded"].fillna(0).sum())},
        {"metric": "expected_present_count", "value": int((answerable["expected_present"] == True).sum())},
        {"metric": "answerable_total", "value": len(answerable)},
        {"metric": "over_refusals", "value": int((answerable["over_refusal"] == True).sum())},
        {"metric": "correct_refusals", "value": int((not_answerable["correct_refusal"] == True).sum())},
        {"metric": "not_answerable_total", "value": len(not_answerable)},
        {"metric": "overall_correct", "value": int(df["correct"].sum())},
        {"metric": "overall_pct", "value": round(df["correct"].mean() * 100, 1)},
    ])


def write_comparison():
    rows = []
    for path in sorted(glob.glob(os.path.join(OUT, "eval_results_*.csv"))):
        df = pd.read_csv(path)
        if df["error"].notna().any():
            continue  # only complete runs
        prompt = os.path.basename(path).replace("eval_results_", "").replace(".csv", "")
        s = dict(zip(summarize(df, prompt)["metric"], summarize(df, prompt)["value"]))
        rows.append({"prompt": prompt, "overall_correct": s["overall_correct"],
                     "grounded_count": s["grounded_count"], "rounded_figures": s["rounded_figures"],
                     "expected_present": s["expected_present_count"], "correct_refusals": s["correct_refusals"]})
    if rows:
        pd.DataFrame(rows).to_csv(os.path.join(OUT, "eval_comparison.csv"), index=False)
        print("Wrote eval_comparison.csv for prompts:", ", ".join(r["prompt"] for r in rows))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--prompt", default="v3")
    parser.add_argument("--restart", action="store_true", help="ignore saved progress")
    args = parser.parse_args()

    questions = json.load(open(os.path.join(EVAL, "questions.json")))["questions"]

    if not credentials_available():
        print("No GROQ_API_KEY found.")
        print("The evaluation has NOT been run and no results were written.")
        print("To run it, put GROQ_API_KEY in a local .env and run: make eval")
        print("  (or ./.venv/bin/python scripts/run_eval.py --prompt " + args.prompt + ")")
        return

    results_path = os.path.join(OUT, "eval_results_" + args.prompt + ".csv")

    # Reuse saved rows that still match the current prompt+context+model and have
    # no error; re-score their saved answers with the current checker.
    reuse = {}
    if os.path.exists(results_path) and not args.restart:
        prev = pd.read_csv(results_path)
        for _, r in prev.iterrows():
            q = next((x for x in questions if x["id"] == int(r["id"])), None)
            if q is None or pd.notna(r.get("error")):
                continue
            ctx = load_context(q["scenario"])
            if r.get("hash") == row_hash(q, ctx, args.prompt):
                reuse[int(r["id"])] = score_row(q, ctx, r["answer"], None, r.get("finish_reason"),
                                                 {"total_tokens": r.get("total_tokens")}, args.prompt)
        if reuse:
            print("Resuming: reusing %d saved answers." % len(reuse))

    rows = list(reuse.values())
    print("Running %d questions on prompt %s with %s" % (len(questions), args.prompt, model_name()))
    for q in questions:
        if q["id"] in reuse:
            continue
        ctx = load_context(q["scenario"])
        record = ask(ctx, q["text"], prompt_version=args.prompt)
        row = score_row(q, ctx, record.get("answer"), record.get("error"),
                        record.get("finish_reason"), record.get("usage"), args.prompt)
        rows.append(row)
        pd.DataFrame(sorted(rows, key=lambda r: int(r["id"]))).to_csv(results_path, index=False)
        state = "error" if row["error"] else ("correct" if row["correct"] else "wrong")
        print("Q%02d [%s] %s" % (q["id"], state, (row["answer"] or "")[:70].replace("\n", " ")))
        time.sleep(EVAL_PAUSE_SECONDS)

    df = pd.DataFrame(sorted(rows, key=lambda r: int(r["id"])))
    df.to_csv(results_path, index=False)

    if df["error"].notna().any():
        n = int(df["error"].notna().sum())
        print("\nRun incomplete: %d error rows. No summary written. Re-run to retry those." % n)
        old_summary = os.path.join(OUT, "eval_summary_" + args.prompt + ".csv")
        if os.path.exists(old_summary):
            os.remove(old_summary)
        return

    summary = summarize(df, args.prompt)
    summary.to_csv(os.path.join(OUT, "eval_summary_" + args.prompt + ".csv"), index=False)
    df[~df["correct"]].to_csv(os.path.join(OUT, "eval_failures_" + args.prompt + ".csv"), index=False)
    print(summary.to_string(index=False))
    write_comparison()


if __name__ == "__main__":
    main()
