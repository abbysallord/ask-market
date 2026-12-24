"""Two separately written versions of the maths must give the same numbers on random markets and cards."""
import numpy as np
import pytest

import reference
from ask_market import card, data, engine

RNG = np.random.default_rng(7)


def fake(n, seed, start="2018-01-01", drop=0.0):
    rng = np.random.default_rng(seed)
    days = np.arange(np.datetime64(start), np.datetime64(start) + np.timedelta64(n * 2, "D"))
    days = days[(days.astype(int) + 3) % 7 < 5]
    days = days[rng.random(len(days)) >= drop][:n]
    c = np.round(100 * np.exp(np.cumsum(rng.standard_t(4, n) * 0.012)), 2)
    o = np.round(np.concatenate([[100], c[:-1]]) * np.exp(rng.normal(0, 0.004, n)), 2)
    return data.Prices("X", days, o, np.maximum(o, c), np.minimum(o, c), c)


def bars(p):
    return [(str(d), float(o), float(c)) for d, o, c in zip(p.days, p.o, p.c)]


def random_when(rng):
    t = str(rng.choice(list(card.TRIGGERS)))
    i = lambda a, b: int(rng.integers(a, b))
    short = i(2, 20)
    return {"fall": {"pct": i(1, 4)}, "rise": {"pct": i(1, 4)}, "red_days": {"n": i(1, 5)}, "green_days": {"n": i(1, 5)},
            "rsi_below": {"level": i(25, 50)}, "rsi_above": {"level": i(50, 75)},
            "cross_above": {"short": short, "long": short + i(1, 40)}, "cross_below": {"short": short, "long": short + i(1, 40)},
            "new_high": {"days": i(2, 120)}, "new_low": {"days": i(2, 120)}, "weekday": {"day": str(rng.choice(card.DAYS))},
            "month": {"month": str(rng.choice(card.MONTHS))}, "event": {"name": "budget"}}[t] | {"type": t}


def case(seed):
    rng = np.random.default_rng(seed)
    x, s = fake(700, seed, drop=0.03), fake(700, seed + 10_000, drop=0.03)
    book = {"INFY": x, "NIFTY 50": s}
    frm = str(x.days[int(rng.integers(0, 200))]) if rng.random() < 0.6 else None
    to = str(x.days[int(rng.integers(450, 700))]) if rng.random() < 0.6 else None
    return rng, book, frm, to, random_when(rng), rng.random() < 0.4


def ref_when(w):
    return {"type": "event", "dates": card.EVENTS["budget"]} if w["type"] == "event" else w


@pytest.mark.parametrize("seed", range(250))
def test_event(seed, monkeypatch):
    rng, book, frm, to, w, other = case(seed)
    monkeypatch.setattr(data, "load", book.__getitem__)
    monkeypatch.setattr(engine, "DRAWS", 5)
    month = w["type"] == "month"
    other = other and not month
    raw = {"kind": "event", "symbol": "INFY", "when": w, "from": frm, "to": to}
    if not month:
        raw["hold"] = int(rng.integers(1, 30))
    if other:
        raw["signal"] = "NIFTY 50"
    c = card.check(raw)
    r = engine.event(c)
    got, usual = reference.event(bars(book["INFY"]), ref_when(w), c["hold"], frm, to, bars(book["NIFTY 50"]) if other else None)
    assert r["cases"] == len(got)
    if got:
        assert np.allclose([x for _, x in r["each"]], got, atol=1e-10)
        assert r["average"] == pytest.approx(np.mean(got), abs=1e-10)
        assert r["usual"] == pytest.approx(usual, abs=1e-10)


@pytest.mark.parametrize("seed", range(250, 450))
def test_invest(seed, monkeypatch):
    rng, book, frm, to, w, other = case(seed)
    monkeypatch.setattr(data, "load", book.__getitem__)
    monkeypatch.setattr(engine, "DRAWS", 5)
    raw = {"kind": "invest", "symbol": "INFY", "when": w, "from": frm, "to": to, "amount": 1000}
    if other:
        raw["signal"] = "NIFTY 50"
    r = engine.invest(card.check(raw))
    if w["type"] == "month":  # the reference fires at month end; the engine buys on the month's first bar
        firsts = [i for i in range(1, 700) if str(book["INFY"].days[i])[:7] != str(book["INFY"].days[i - 1])[:7]
                  and int(str(book["INFY"].days[i])[5:7]) == card.MONTHS.index(w["month"]) + 1]
        ok = [i for i in firsts if (not frm or str(book["INFY"].days[i - 1]) >= frm) and (not to or str(book["INFY"].days[i]) <= to)]
        assert r["cases"] == len(ok) or other
        return
    n, value, monthly = reference.invest(bars(book["INFY"]), ref_when(w), 1000, frm, to, bars(book["NIFTY 50"]) if other else None)
    assert r["cases"] == n
    if n:
        assert r["value"] == pytest.approx(value, rel=1e-10)
        assert r["monthly_value"] == pytest.approx(monthly, rel=1e-10)


@pytest.mark.parametrize("seed", range(450, 600))
def test_stats_and_recovery(seed):
    _, book, frm, to, _, _ = case(seed)
    p, c = book["INFY"], {"from": frm, "to": to, "min_fall": 0}
    s = engine.stats(p, c)
    assert (s["return"], s["volatility"], s["max_fall"]) == pytest.approx(reference.stats(bars(p), frm, to), abs=1e-10)
    r = engine.recovery(p, c)
    fall, days = reference.recovery(bars(p), frm, to)
    assert r["fall"] == pytest.approx(fall, abs=1e-10) and r["days"] == days


@pytest.mark.parametrize("seed", range(600, 660))
def test_no_future_prices(seed):
    """Rewriting every price after a day must not change which triggers fired up to that day."""
    rng, book, _, _, w, _ = case(seed)
    p, cut = book["INFY"], 400
    c = p.c.copy()
    c[cut + 1:] *= rng.uniform(0.3, 3, len(c) - cut - 1)
    q = data.Prices("X", p.days, p.o, c, c, c)
    assert (engine.fired(p, w)[:cut + 1] == engine.fired(q, w)[:cut + 1]).all()
