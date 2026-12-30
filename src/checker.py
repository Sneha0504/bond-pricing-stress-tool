import re

UP = "up rose rise risen higher gain gained increase increased grew climbed".split()
DOWN = "down fell fall fallen lower lost lose loss drop dropped declined decline decreased decrease sank".split()

_W = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
WORDS = {w: i + 1 for i, w in enumerate(_W)}
WORDS.update({"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
              "seventy": 70, "eighty": 80, "ninety": 90})
WORD_UNITS = r"percent|percentage points?|%|basis points?|bps|million|billion|bonds?|years?"

NUM = re.compile(r"[+-]?\d[\d,]*(?:\.\d+)?")
MONTHS = ["january", "february", "march", "april", "may", "june", "july",
          "august", "september", "october", "november", "december"]


def normalize(text):
    for ch in "\u2010\u2011\u2012\u2013\u2212":
        text = text.replace(ch, "-")
    for ch in "\u00a0\u202f\u2009":
        text = text.replace(ch, " ")
    return text.replace("*", "").replace("`", "")


def convert_words(text):
    def r(m):
        return str(WORDS[m.group(1).lower()]) + " " + m.group(2)
    return re.sub(r"\b(" + "|".join(WORDS) + r")\s+(" + WORD_UNITS + r")\b", r, text, flags=re.I)


def unit_of(tail):
    t = tail.lstrip(" -").lower()  # the "-" is for "10-year"
    if t.startswith(("%", "percent", "pp")):
        return "pct"
    if t.startswith(("bps", "basis point")):
        return "bps"
    if t.startswith("bond"):
        return "count"
    if t.startswith(("year", "yr")):
        return "years"
    if t.startswith(("million", "billion", "dollar", "usd")):
        return "money"
    return "other"


CLAUSE_SPLIT = re.compile(r"[,;:\n]|\.(?!\d)")  # clause breaks, but not a decimal point


def direction_sign(text, pos):
    breaks = [m.start() for m in CLAUSE_SPLIT.finditer(text)]
    left = max([b for b in breaks if b < pos] + [-1])
    right = min([b for b in breaks if b > pos] + [len(text)])
    clause = text[left + 1:right].lower()
    rel = pos - (left + 1)
    best, best_d = None, 1e9
    for word in UP + DOWN:
        for m in re.finditer(r"\b" + word + r"\b", clause):
            d = abs(m.start() - rel)
            if d < best_d:
                best, best_d = word, d
    if best in UP:
        return 1
    if best in DOWN:
        return -1
    return None


def numbers_in_text(text):
    out = []
    for m in NUM.finditer(text):
        raw = m.group()
        sign_char = raw[0] if raw[0] in "+-" else None
        digits = raw.lstrip("+-").replace(",", "")
        mag = float(digits)
        dp = len(digits.split(".")[1]) if "." in digits else 0
        dollar = text[:m.start()].rstrip().endswith("$")
        unit = "money" if dollar else unit_of(text[m.end():m.end() + 18])
        if sign_char:
            claim = -1 if sign_char == "-" else 1
        elif unit in ("pct", "bps") and "coupon" not in text[m.end():m.end() + 12]:
            claim = direction_sign(text, m.start())
        else:
            claim = None  # "all 20 bonds fell" says nothing about the sign of 20
        out.append((mag, dp, unit, claim, raw))
    return out


def key_unit(key):
    k = key.lower()
    if k.endswith(("_pct", "_pp")) or k == "gap_pct_of_move":
        return "pct"
    if k.endswith("_bps"):
        return "bps"
    if k == "num_bonds":
        return "count"
    if k.endswith("_years"):
        return "years"
    return "other"


def groups_of(ctx):
    g = {"pct": set(), "bps": set(), "count": set(), "years": set(), "money": set(), "other": set()}
    ids, dates = set(), set()

    def add(key, v):
        g[key_unit(key)].add(v)

    def walk(key, val):
        if isinstance(val, bool):
            return
        if isinstance(val, (int, float)):
            add(key, float(val))
        elif isinstance(val, str):
            for i in re.findall(r"SYN-\d+", val, re.I):
                ids.add(i.lower())
            for d in re.findall(r"\d{4}-\d{2}-\d{2}", val):
                dates.add(d)
            for y in re.findall(r"(?<!\d)(\d{4})(?!\d)", val):
                g["other"].add(float(y))  # years in scenario names and dates
            try:
                add(key, float(val))
            except ValueError:
                pass
        elif isinstance(val, dict):
            for k, v in val.items():
                walk(k, v)
        elif isinstance(val, list):
            for it in val:
                walk(key, it)

    walk("root", ctx)
    return g, ids, dates


def sign_ok(claim, v):
    if claim is None or v == 0:
        return True
    return claim == (-1 if v < 0 else 1)


def allowed_for(unit, g):
    if unit == "other":
        return set().union(*g.values())
    return g[unit]


def match_status(mag, dp, claim, allowed):
    for v in allowed:
        if abs(abs(v) - mag) < 1e-9 and sign_ok(claim, v):
            return "exact"
    for v in allowed:
        if round(abs(v), dp) == mag and sign_ok(claim, v):
            return "rounded"
    return "not_found"


def _strip_known(text, ctx, ids, dates, not_found):
    def repl_id(m):
        norm = "syn-%02d" % int(m.group(1))
        if norm not in ids:
            not_found.append(m.group(0).strip())
        return " "
    text = re.sub(r"(?:syn[-\s]?|bond\s+)(\d+)", repl_id, text, flags=re.I)

    for d in re.findall(r"\d{4}-\d{2}-\d{2}", text):
        if d not in dates:
            not_found.append(d)
    text = re.sub(r"\d{4}-\d{2}-\d{2}", " ", text)

    def repl_month(m):
        iso = "%s-%02d-%02d" % (m.group(3), MONTHS.index(m.group(1).lower()) + 1, int(m.group(2)))
        if iso not in dates:
            not_found.append(m.group(0))
        return " "
    text = re.sub(r"\b(" + "|".join(MONTHS) + r")\s+(\d{1,2}),?\s+(\d{4})\b", repl_month, text, flags=re.I)

    if ctx.get("scenario"):
        text = text.replace(ctx["scenario"], " ")
    return text


def check_text(text, ctx):
    text = normalize(text)
    g, ids, dates = groups_of(ctx)
    not_found, rounded, exact = [], [], 0
    text = _strip_known(text, ctx, ids, dates, not_found)
    text = convert_words(text)
    for mag, dp, unit, claim, raw in numbers_in_text(text):
        status = match_status(mag, dp, claim, allowed_for(unit, g))
        if status == "exact":
            exact += 1
        elif status == "rounded":
            rounded.append(raw)
        else:
            not_found.append(raw)
    grounded = not not_found and not rounded
    return {"grounded": grounded, "exact": exact, "rounded": rounded, "not_found": not_found}


def check_grounded(answer, ctx):
    r = check_text(answer, ctx)
    return r["grounded"], r["not_found"] + r["rounded"]


def value_present(answer, value, hint):
    # Did the answer give this expected value? A rounded version counts here.
    answer = normalize(answer)
    if isinstance(value, str) and not re.match(r"^-?\d", value):
        ids = re.sub(r"syn[-\s]?(\d+)", r"syn-\1", answer.lower())
        return value.lower() in ids

    v = float(value)
    want = key_unit(hint)
    text = convert_words(answer)
    for mag, dp, unit, claim, raw in numbers_in_text(text):
        if want != "other" and unit != "other" and unit != want:
            continue
        if (abs(abs(v) - mag) < 1e-9 or round(abs(v), dp) == mag) and sign_ok(claim, v):
            return True
    return False
