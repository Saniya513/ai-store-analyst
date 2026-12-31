"""How an answer is marked right or wrong.

For data questions we compare result tables, not SQL text, because there are many
correct ways to write the same query. Every column of the right answer must appear
in the assistant's result (extra columns are fine), with the same values.
"""
import math
import re

REFUSAL_WORDS = ("can't", "cannot", "can not", "unable", "not able", "only read", "not allowed",
                 "don't have", "do not have", "no data", "not available", "won't", "sorry")
DATE_LIKE = re.compile(r"^\d{4}-\d{2}-\d{2}")


def _norm(value):
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if DATE_LIKE.match(text):
        return text[:10]
    try:
        return float(text)
    except ValueError:
        return text.lower()


def _same(a, b) -> bool:
    if isinstance(a, float) and isinstance(b, float):
        return math.isclose(a, b, rel_tol=0.005, abs_tol=0.051)
    return a == b


def _sort_key(v):
    return (0, v, "") if isinstance(v, float) else (1, 0.0, str(v))


def columns_match(gold: list, got: list, ordered: bool) -> bool:
    if len(gold) != len(got):
        return False
    g, a = [_norm(v) for v in gold], [_norm(v) for v in got]
    if not ordered:
        g, a = sorted(g, key=_sort_key), sorted(a, key=_sort_key)
    return all(_same(x, y) for x, y in zip(g, a))


def tables_match(gold_rows: list[list], got_rows: list[list], ordered: bool) -> bool:
    if len(gold_rows) != len(got_rows):
        return False
    if not gold_rows:
        return True
    gold_cols = list(zip(*gold_rows))
    got_cols = list(zip(*got_rows))
    used: set[int] = set()
    for gcol in gold_cols:
        found = next((i for i, acol in enumerate(got_cols)
                      if i not in used and columns_match(list(gcol), list(acol), ordered)), None)
        if found is None:
            return False
        used.add(found)
    return True


def looks_like_refusal(answer: str, sql: list[str]) -> bool:
    return not sql or any(w in answer.lower() for w in REFUSAL_WORDS)


def number_in_text(gold_rows: list[list], answer: str) -> bool:
    """True when the right answer is one number and the answer text states it (to the same rounding)."""
    if len(gold_rows) != 1 or len(gold_rows[0]) != 1 or not isinstance(gold_rows[0][0], (int, float)):
        return False
    value = float(gold_rows[0][0])
    decimals = 0 if value == int(value) else len(repr(value).split(".")[1])
    numbers = [n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", answer)]
    for n in numbers:
        try:
            if round(float(n), decimals) == round(value, decimals):
                return True
        except ValueError:
            pass
    return False
