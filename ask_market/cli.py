import argparse
import json
import sys
from datetime import datetime

import numpy as np

from . import ask, card, data, engine, render


def remember(c):
    """Count the different patterns tested here. Try enough and one looks real by luck."""
    db = data.connect()
    if c["kind"] == "event":
        with db:
            db.execute("insert or ignore into asked values(?,?)", (json.dumps(c, sort_keys=True), datetime.now().isoformat()))
    return db.execute("select count(*) from asked").fetchone()[0]


def plain(x):
    return x.tolist() if isinstance(x, (np.ndarray, np.generic)) else str(x)


def main():
    ap = argparse.ArgumentParser(prog="ask-market", description="Ask the Indian stock market a question.",
                                 epilog='First time: ask-market update. Then: ask-market "does Nifty bounce after 3 red days?"')
    ap.add_argument("question", nargs="*", help='your question, or "update" to download prices')
    ap.add_argument("--card", help="run a test card (JSON) directly, without AI")
    ap.add_argument("--json", action="store_true", help="print the card and the raw numbers")
    ap.add_argument("--model", default=ask.MODEL, help="Claude model that reads the question")
    a = ap.parse_args()
    question = " ".join(a.question).strip()
    try:
        if question == "update":
            failed = data.update()
            for s, why in failed.items():
                print(f"  {s}: {why}")
            return print(f"Prices are up to date, except {len(failed)} symbols listed above." if failed else "Prices are up to date.")
        if a.card:
            try:
                raw = json.loads(a.card)
            except ValueError:
                raise card.CardError("the card is not valid JSON")
            c, assumed = card.check(raw), raw.get("assumed") or []
        elif question:
            c, assumed = ask.to_card(question, a.model)
        else:
            return ap.print_help()
        r = engine.run(c)
    except (ask.AskError, card.CardError, data.DataError) as e:
        sys.exit(f"ask-market: {e}")
    if a.json:
        r.pop("rand", None)
        return print(json.dumps({"question": question, "card": c, "assumed": assumed, "result": r}, default=plain, ensure_ascii=False))
    print(render.screen(question, card.words(c), assumed, c, r, remember(c)))


if __name__ == "__main__":
    main()
