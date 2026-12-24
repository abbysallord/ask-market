"""60 questions to work on, 40 kept hidden until the end. Same mix of author and refusals in both."""
import json
import random
from pathlib import Path

from ask_market.card import CardError, check

here = Path(__file__).parent
rng, dev, hidden = random.Random(2026), [], []
for who in ("mine", "grok"):
    rows = [json.loads(x) for x in (here / f"{who}.jsonl").read_text().splitlines()]
    for r in rows:
        r["by"] = who
        try:
            check(r["card"])
        except CardError as e:
            r["invalid"] = str(e)
    for refuse in (True, False):
        group = [r for r in rows if (r["card"]["kind"] == "refuse") == refuse]
        rng.shuffle(group)
        k = round(len(group) * 0.4)
        hidden += group[:k]
        dev += group[k:]
for name, rows in (("dev", dev), ("hidden", hidden)):
    (here / f"{name}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    print(name, len(rows), "refusals", sum(r["card"]["kind"] == "refuse" for r in rows), "invalid right cards", sum("invalid" in r for r in rows))
