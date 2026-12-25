import argparse
import json
import os
import sqlite3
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
    for f in (sys.stdout, sys.stderr):
        f.reconfigure(encoding="utf-8", errors="replace")
    try:
        if question.lower() == "update":
            failed = data.update()
            for s, why in failed.items():
                print(f"  {s}: {why}")
            most = f"Latest prices: {render.nice(data.latest())}." if data.latest() else "No prices saved."
            return print(f"{most} {len(failed)} symbols failed, listed above." if failed else most)
        if a.card:
            try:
                raw = json.loads(a.card)
            except ValueError:
                raise card.CardError("the card is not valid JSON")
            c, assumed = card.check(raw), card.assumed(raw)
        elif question:
            if not data.latest():
                raise data.DataError("no prices saved yet. Run: ask-market update")
            c, assumed = ask.to_card(question, a.model)
        else:
            return ap.print_help()
        r = engine.run(c)
        if a.json:
            r.pop("rand", None)
            print(json.dumps({"question": question, "card": c, "assumed": assumed, "result": r}, default=plain, ensure_ascii=False))
        else:
            print(render.screen(question, card.words(c), assumed, c, r, remember(c)))
        sys.stdout.flush()
    except BrokenPipeError:  # the reader, such as head, has closed
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    except (ask.AskError, card.CardError, data.DataError) as e:
        sys.exit(f"ask-market: {e}")
    except (sqlite3.Error, OSError) as e:
        sys.exit(f"ask-market: can't use the price file {data.DB} ({e}). If it is damaged, delete it and run: ask-market update")
    except KeyboardInterrupt:
        sys.exit("\nask-market: stopped")


if __name__ == "__main__":
    main()
