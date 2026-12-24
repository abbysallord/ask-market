"""Does the AI write the right card? Usage: understand.py dev|hidden [model]"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ask_market import ask
from ask_market.card import CardError, check

here = Path(__file__).parent


def one(row):
    try:
        want = check(row["card"])
    except CardError as e:
        return row, None, f"bad right card: {e}"
    try:
        got = ask.to_card(row["q"], model)[0]
    except ask.AskError as e:
        got = {"kind": "error", "why": str(e)}
    if want["kind"] == "strategy" == got["kind"]:  # the wording of an untestable strategy is free, the count is not
        want["cant"], got["cant"] = len(want["cant"]), len(got["cant"])
    return row, want, got


name = sys.argv[1]
model = sys.argv[2] if len(sys.argv) > 2 else ask.MODEL
rows = [json.loads(x) for x in (here / f"{name}.jsonl").read_text().splitlines()]
with ThreadPoolExecutor(6) as ex:
    res = list(ex.map(one, rows))
used = [r for r in res if r[1]]
no = lambda c: c["kind"] == "refuse"
exact = sum(w == g for _, w, g in used)
tp = sum(no(w) and no(g) for _, w, g in used)
fp = sum(not no(w) and no(g) for _, w, g in used)
fn = sum(no(w) and not no(g) for _, w, g in used)
answerable = [(w, g) for _, w, g in used if not no(w)]
P, R = tp / (tp + fp or 1), tp / (tp + fn or 1)
print(f"{name} / {model}: {len(used)} questions")
print(f"right card, exact match: {exact}/{len(used)} = {exact / len(used):.0%}  (answerable only: {sum(w == g for w, g in answerable)}/{len(answerable)})")
print(f"refusals: precision {P:.0%}, recall {R:.0%}, F1 {2 * P * R / (P + R or 1):.2f}  (caught {tp} of {tp + fn}, refused {fp} good ones)")
for row, w, g in res:
    if w != g:
        diff = g if not w or w["kind"] != g["kind"] else {k: (w.get(k), g.get(k)) for k in w if w.get(k) != g.get(k)}
        print(f"- [{row['by']}] {row['q']}\n    right: {row['card']}\n    got:   {diff}")
