"""The strategies against a second version written separately from docs/MATHS.md, on random markets."""
import numpy as np
import pytest

import reference_strategies as ref
from ask_market import strategies as s


def fake(seed, T=560, n=12):
    rng = np.random.default_rng(seed)
    days = np.arange(np.datetime64("2018-01-01"), np.datetime64("2021-12-31"))
    days = days[(days.astype(int) + 3) % 7 < 5][:T]
    market = rng.normal(0.0004, 0.008, (T, 1))
    C = 100 * np.exp(np.cumsum(market + rng.standard_t(4, (T, n)) * 0.009, 0))
    O = np.vstack([C[:1], C[:-1]]) * np.exp(rng.standard_t(3, (T, n)) * 0.006)
    late = rng.integers(20, 300)
    O[:late, 0] = C[:late, 0] = np.nan  # listed later
    if seed % 2:
        O[late + 90, 1] = C[late + 90, 1] = np.nan  # one missing day
    names = [f"S{i:02d}" for i in range(n)]
    return days, names, O, C, {a: "AB"[i % 2] for i, a in enumerate(names)}


def check(name, seed, single):
    days, names, O, C, ind = fake(seed)
    if single:
        O, C, names = O[:, 2:3], C[:, 2:3], names[2:3]
    blank = lambda x: [None if np.isnan(v) else float(v) for v in x]
    prices = {a: (blank(O[:, i]), blank(C[:, i])) for i, a in enumerate(names)}
    d = [str(x) for x in days]
    gross, net, each = getattr(s, name)(O, C, 1 if single else 10, days=days, names=names, industry=ind)
    g, n, e = ref.run(name, d, prices, ind, single)
    assert np.allclose(gross, g, atol=1e-9), np.flatnonzero(~np.isclose(gross, g, atol=1e-9))[:5]
    assert np.allclose(net, n, atol=1e-9)
    assert len(each) == len(e) and np.allclose(sorted(each), sorted(e), atol=1e-9)
    assert np.allclose(s.hold(C), ref.hold(d, prices), atol=1e-9)
    return len(e)


@pytest.mark.parametrize("name", list(s.NAMES))
@pytest.mark.parametrize("seed", range(12))
def test_portfolio(name, seed):
    check(name, seed, False)


@pytest.mark.parametrize("name", ["zscore", "squeeze", "gap", "overnight"])
@pytest.mark.parametrize("seed", range(6))
def test_single(name, seed):
    check(name, seed, True)


@pytest.mark.parametrize("name", list(s.NAMES))
def test_no_future_prices(name):
    days, names, O, C, ind = fake(3)
    run = lambda O, C: getattr(s, name)(O, C, 10, days=days, names=names, industry=ind)[0]
    cut, O2, C2 = 420, O.copy(), C.copy()
    O2[cut + 1:] *= 1.7
    C2[cut + 1:] *= np.random.default_rng(1).uniform(0.5, 2, C2[cut + 1:].shape)
    assert np.allclose(run(O, C)[:cut + 1], run(O2, C2)[:cut + 1])


def test_days_most_stocks_missed_are_dropped(monkeypatch):
    from ask_market import data
    days, names, O, C, _ = fake(2)
    O[300, 1:] = C[300, 1:] = np.nan
    book = {a: data.Prices(a, days[np.isfinite(C[:, i])], *[x[np.isfinite(C[:, i]), i] for x in (O, C, C, C)]) for i, a in enumerate(names)}
    book[data.INDEX] = data.Prices(data.INDEX, days, *[np.ones(len(days))] * 4)
    monkeypatch.setattr(data, "load", book.__getitem__)
    kept = s.panel(names, {})[0]
    assert days[300] not in kept and len(kept) == len(days) - 1
