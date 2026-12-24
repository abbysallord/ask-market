"""How often does the tool claim a pattern that isn't there, and how often does it find one that is?"""
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from ask_market import card, data, engine

WHEN = [({"type": "fall", "pct": 1.5}, 5), ({"type": "rise", "pct": 1.5}, 1), ({"type": "red_days", "n": 3}, 5),
        ({"type": "green_days", "n": 3}, 21), ({"type": "new_high", "days": 100}, 5), ({"type": "new_low", "days": 50}, 5),
        ({"type": "weekday", "day": "monday"}, 1), ({"type": "rsi_above", "level": 60}, 10)]


def market(kind, rng, n=2480, edge=0.0, when=None, hold=5):
    """Fake daily prices whose moves can't be predicted, unless an edge is planted."""
    z = rng.standard_normal(n) if kind != "fat tails" else rng.standard_t(4, n) / np.sqrt(2)
    if kind == "panics":  # calm and wild spells; falls make the next days wilder, as in real markets
        r, var = np.empty(n), 1e-4
        for i in range(n):
            r[i] = np.sqrt(var) * z[i]
            var = 2e-6 + 0.04 * r[i] ** 2 + 0.12 * r[i] ** 2 * (r[i] < 0) + 0.88 * var
            var = min(var, 4e-3)
    else:
        r = 0.01 * z
    r = np.clip(r - r.mean() * 0 + 0.0004, -0.3, 0.3)
    days = np.arange(np.datetime64("2017-01-02"), np.datetime64("2030-01-01"))
    days = days[(days.astype(int) + 3) % 7 < 5][:n]
    if edge:  # lift the days after the trigger, walking forward so later triggers see earlier lifts
        for i in range(210, n - hold - 1):
            c = np.exp(np.cumsum(r[: i + 1]))[-210:]
            if engine.fired(data.Prices("X", days[:len(c)], c, c, c, c), when)[-1]:
                r[i + 1:i + 1 + hold] += edge / hold
    c = 100 * np.exp(np.cumsum(r))
    o = np.concatenate([[100], c[:-1]])
    return data.Prices("NIFTY 50", days, o, c, c, c)


def one(job):
    kind, k, edge, seed = job
    when, hold = WHEN[k]
    rng = np.random.default_rng([seed, k, int(edge * 1e6)])
    data.load = lambda s: p
    p = market(kind, rng, edge=edge, when=when, hold=hold)
    r = engine.event(card.check({"kind": "event", "symbol": "NIFTY 50", "when": when, "hold": hold}), seed=seed)
    return kind, k, edge, r["verdict"]


def main(n):
    jobs = [(kind, k, 0.0, s) for kind in ("plain", "fat tails", "panics") for k in range(len(WHEN)) for s in range(n)]
    planted = [("panics", 2, e, s) for e in (0.005, 0.01, 0.02) for s in range(60)]
    with ProcessPoolExecutor(6) as ex:
        res = list(ex.map(one, jobs + planted, chunksize=20))
    bad = lambda v: v in ("HIGHER THAN USUAL", "LOWER THAN USUAL")
    null = [r for r in res if r[2] == 0 and r[3] != "NOT ENOUGH CASES"]
    print(f"no pattern: {len(null)} fake markets judged, false finds {np.mean([bad(r[3]) for r in null]):.1%}")
    for kind in ("plain", "fat tails", "panics"):
        x = [bad(r[3]) for r in null if r[0] == kind]
        print(f"  {kind:<10} {np.mean(x):.1%} of {len(x)}")
    for k, (w, h) in enumerate(WHEN):
        x = [bad(r[3]) for r in null if r[1] == k]
        print(f"  {w['type']:<10} hold {h:<3} {np.mean(x):.1%} of {len(x)}" if x else f"  {w['type']} none judged")
    for e in (0.005, 0.01, 0.02):
        x = Counter(r[3] for r in res if r[2] == e)
        print(f"planted +{e:.1%} over 5 days after 3 red days: found {x['HIGHER THAN USUAL']}/{sum(x.values())}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 200)
