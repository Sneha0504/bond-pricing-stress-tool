import json
import os
import threading
from datetime import datetime, timezone

from dotenv import load_dotenv

from src.checker import check_grounded

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPTS = os.path.join(ROOT, "prompts")
LOGS = os.path.join(ROOT, "logs")

load_dotenv(os.path.join(ROOT, ".env"))

DEFAULT_GROQ_MODEL = "openai/gpt-oss-20b"
REFUSE_PREFIX = "NOT IN DATA:"
MAX_COMPLETION_TOKENS = 1400

_log_lock = threading.Lock()

BOND_COLS = ["bond_id", "rating", "maturity_years", "coupon_pct", "spread_shift_bps",
             "price_base", "price_shocked", "full_pct", "approx_dur_cvx_pct", "gap_pp"]


def credentials_available():
    return bool(os.environ.get("GROQ_API_KEY"))


def model_name():
    return os.environ.get("GROQ_MODEL", DEFAULT_GROQ_MODEL)


def load_prompt(version):
    with open(os.path.join(PROMPTS, version + ".txt")) as f:
        return f.read().strip()


def compact_context(context):
    # A small text block to keep the token count down on the free tier.
    lines = [
        "scenario: %s | as_of %s | rate_shift_bps %s" % (
            context["scenario"], context["as_of"], context["rate_shift_bps"]),
        "portfolio: " + json.dumps(context["portfolio"], separators=(",", ":")),
        "by_rating: " + json.dumps(context["by_rating"], separators=(",", ":")),
        "bonds (" + ",".join(BOND_COLS) + "):",
    ]
    for b in context["by_bond"]:
        lines.append("  " + ",".join(str(b[c]) for c in BOND_COLS))
    lines.append("definitions: " + json.dumps(context["definitions"], separators=(",", ":")))
    lines.append("note: " + context["note"])
    return "\n".join(lines)


def build_messages(context, question, prompt_version):
    system = load_prompt(prompt_version)
    user = ("Here is the computed data for one scenario. Use only these numbers.\n\n"
            + compact_context(context) + "\n\nQuestion: " + question)
    return system, user


def error_message(e):
    return type(e).__name__ + ": " + str(e)[:120]


def read_response(resp):
    choice = resp.choices[0]
    content = (choice.message.content or "").strip()
    usage = getattr(resp, "usage", None)
    use = None
    if usage is not None:
        use = {"prompt_tokens": getattr(usage, "prompt_tokens", None),
               "completion_tokens": getattr(usage, "completion_tokens", None),
               "total_tokens": getattr(usage, "total_tokens", None)}
    return content, choice.finish_reason, use


def log_interaction(record):
    os.makedirs(LOGS, exist_ok=True)
    with _log_lock:
        with open(os.path.join(LOGS, "assistant.jsonl"), "a") as f:
            f.write(json.dumps(record) + "\n")


def ask(context, question, prompt_version="v3", client=None):
    system, user = build_messages(context, question, prompt_version)

    if client is None:
        if not credentials_available():
            raise RuntimeError(
                "No GROQ_API_KEY found. Put it in a local .env to run the assistant. "
                "Nothing was sent and nothing was logged."
            )
        from groq import Groq
        client = Groq(api_key=os.environ["GROQ_API_KEY"], max_retries=5)

    record = {
        "time": datetime.now(timezone.utc).isoformat(),
        "prompt_version": prompt_version,
        "model": model_name(),
        "scenario": context.get("scenario"),
        "question": question,
        "system_prompt": system,
        "user_prompt": user,
    }

    try:
        resp = client.chat.completions.create(
            model=model_name(),
            messages=[{"role": "system", "content": system},
                      {"role": "user", "content": user}],
            temperature=0,
            max_completion_tokens=MAX_COMPLETION_TOKENS,
            reasoning_effort="low",
        )
    except Exception as e:
        record.update({"error": error_message(e), "answer": None, "grounded": None,
                       "refused": None, "finish_reason": "error", "usage": None, "unmatched": []})
        log_interaction(record)
        return record

    answer, finish, usage = read_response(resp)
    if not answer:
        record.update({"error": "empty response from model", "answer": answer, "grounded": None,
                       "refused": None, "finish_reason": finish, "usage": usage, "unmatched": []})
        log_interaction(record)
        return record

    grounded, unmatched = check_grounded(answer, context)
    record.update({
        "answer": answer,
        "finish_reason": finish,
        "usage": usage,
        "grounded": grounded,
        "unmatched": unmatched,
        "refused": answer.strip().startswith(REFUSE_PREFIX),
        "error": None,
    })
    log_interaction(record)
    return record
