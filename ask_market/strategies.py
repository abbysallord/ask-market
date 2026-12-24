"""Seven well-known strategies with fixed textbook rules. See docs/MATHS.md for the exact wording."""
import math

import numpy as np

from . import data

HELD, SAME_DAY, SLOTS = 0.0025, 0.0010, 10
NAMES = {
    "pairs": ("Pairs trading", "when two similar stocks drift apart, buy the lower one and short the higher one until they meet"),
    "squeeze": ("Volatility squeeze breakout", "buy when a stock breaks upward after its quietest spell in 120 days"),
    "gap": ("Gap continuation", "buy at the open when a stock opens 2% or more up, sell at that day's close"),
    "zscore": ("Z-score mean reversion", "buy when a stock is 2 deviations below its 20-day average, sell when it is back"),
    "rsi_rotation": ("RSI rotation", "each month, hold the 10 stocks with the strongest RSI"),
    "overnight": ("Close to open", "buy every close, sell the next open"),
}


def windows(x, n):
    out = np.full((n - 1, *x.shape[1:], n), np.nan)
    return np.concatenate([out, np.lib.stride_tricks.sliding_window_view(x, n, axis=0)]) if len(x) >= n else np.full((*x.shape, n), np.nan)


def panel(symbols, card):
    ref = data.load(data.INDEX)
    days = ref.days
    if card.get("from"):
        days = days[days >= np.datetime64(card["from"])]
    if card.get("to"):
        days = days[days <= np.datetime64(card["to"])]
    keep, opens, closes = [], [], []
    for s in symbols:
        try:
            p = data.load(s)
        except data.DataError:
            continue
        o, c = np.full(len(days), np.nan), np.full(len(days), np.nan)
        _, a, b = np.intersect1d(days, p.days, return_indices=True)
        if len(a) < 2:
            continue
        o[a], c[a] = p.o[b], p.c[b]
        keep.append(s)
        opens.append(o)
        closes.append(c)
    if len(days) < 30 or not keep:
        raise data.DataError("not enough prices in those dates")
    O, C = np.array(opens).T, np.array(closes).T
    here = np.isfinite(C)
    listed = np.maximum.accumulate(here, 0).sum(1)
    ok = here.sum(1) > listed / 2  # leaves out one-hour Diwali sessions that most stocks have no price for
    if ok.sum() < 30:
        raise data.DataError("not enough prices in those dates")
    return days[ok], keep, O[ok], C[ok]


def month_ends(days, half=False):
    m = days.astype("datetime64[M]").astype(int)
    ends = np.flatnonzero(m[1:] != m[:-1])
    return ends[np.isin(m[ends] % 12, (5, 11))] if half else ends


def path(O, C, j, e, x):
    """Daily returns of one stock bought at the open of day e and sold at the open of day x (None: still held)."""
    last = len(C) - 1 if x is None else x
    r = np.empty(last - e + 1)
    r[0] = C[e, j] / O[e, j] - 1
    r[1:] = C[e + 1:last + 1, j] / C[e:last, j] - 1
    if x is not None:
        r[-1] = O[x, j] / C[x - 1, j] - 1
    return np.nan_to_num(r)


def book(T, trades, slots):
    """trades: (first day, daily returns, closed?, round-trip cost). Shared equally, at most 1/slots each."""
    active, gross, cost = np.zeros(T), np.zeros(T), np.zeros(T)
    for e, r, _, _ in trades:
        active[e:e + len(r)] += 1
    w = 1 / np.maximum(slots, active)
    for e, r, closed, fee in trades:
        span = slice(e, e + len(r))
        gross[span] += w[span] * r
        cost[e] += w[e] * fee / 2
        if closed:
            cost[e + len(r) - 1] += w[e + len(r) - 1] * fee / 2
    return gross, gross - cost, np.array([np.prod(1 + r) - 1 - fee for _, r, closed, fee in trades if closed])


def swing(O, C, enter, leave, longest=None):
    """One trade at a time per stock. Signals at a close act at the next open."""
    T, out = len(C), []
    for j in range(C.shape[1]):
        t = 0
        hits = np.flatnonzero(enter[:, j])
        while True:
            k = np.searchsorted(hits, t)
            if k == len(hits) or hits[k] + 1 >= T:
                break
            e = hits[k] + 1
            stop = np.flatnonzero(leave[e:, j])
            q = e + stop[0] if len(stop) else T
            if longest:
                q = min(q, e + longest - 1)
            x = q + 1 if q + 1 < T else None
            out.append((e, path(O, C, j, e, x), x is not None, HELD))
            if x is None:
                break
            t = x
    return out


def bands(C, n=20):
    w = windows(C, n)
    return w.mean(-1), w.std(-1, ddof=1)


def zscore(O, C, slots, **_):
    m, s = bands(C)
    with np.errstate(all="ignore"):
        z = (C - m) / s
        return book(len(C), swing(O, C, z <= -2, z >= 0, 20), slots)


def squeeze(O, C, slots, **_):
    m, s = bands(C)
    with np.errstate(all="ignore"):
        width = 4 * s / m
        quiet = width <= windows(width, 120).min(-1)
        recent = windows(quiet.astype(float), 5)
        recent = np.nan_to_num(recent).max(-1) > 0
        for i in range(min(4, len(C))):
            recent[i] = quiet[:i + 1].any(0)
        return book(len(C), swing(O, C, recent & (C > m + 2 * s), C < m), slots)


def gap(O, C, slots, **_):
    with np.errstate(all="ignore"):
        hit = np.zeros(C.shape, bool)
        hit[1:] = O[1:] / C[:-1] - 1 >= 0.02
        r = np.where(hit, C / O - 1, np.nan)
    hit &= np.isfinite(r)
    w = hit.sum(1) / np.maximum(slots, hit.sum(1))
    gross = np.where(hit.any(1), np.nansum(np.where(hit, r, 0), 1) / np.maximum(1, hit.sum(1)), 0) * w
    return gross, gross - w * SAME_DAY, r[hit] - SAME_DAY


def overnight(O, C, slots, **_):
    r = np.full(C.shape, np.nan)
    r[1:] = O[1:] / C[:-1] - 1
    n = np.isfinite(r).sum(1)
    gross = np.nansum(r, 1) / np.maximum(1, n)
    return gross, gross - np.where(n > 0, HELD, 0), np.array([])


def rsi_rotation(O, C, slots, days, names, **_):
    from .engine import rsi  # engine loads card, which loads this file
    R = np.full(C.shape, np.nan)
    for j in range(C.shape[1]):
        ok = np.flatnonzero(np.isfinite(C[:, j]))
        stop = np.flatnonzero(~np.isfinite(C[ok[0]:, j]))
        end = ok[0] + stop[0] if len(stop) else len(C)
        R[ok[0]:end, j] = rsi(C[ok[0]:end, j])
    ends, trades = month_ends(days), []
    for i, t in enumerate(ends):
        have = np.flatnonzero(np.isfinite(R[t]))
        best = sorted(have, key=lambda j: (-R[t, j], names[j]))[:10]
        x = ends[i + 1] + 1 if i + 1 < len(ends) else None
        trades += [(t + 1, path(O, C, j, t + 1, x), x is not None, HELD) for j in best]
    return book(len(C), trades, slots)


def pairs(O, C, slots, days, names, industry, **_):
    ends, T, trades = month_ends(days, half=True), len(C), []
    for t in ends[ends >= 252]:
        block = C[t - 251:t + 1]
        full = np.flatnonzero(np.isfinite(block).all(0))
        norm, found = block[:, full] / block[0, full], []
        for g in {industry[names[j]] for j in full}:
            at = [k for k, j in enumerate(full) if industry[names[j]] == g]
            x = norm[:, at]
            d = ((x[:, :, None] - x[:, None, :]) ** 2).sum(0)
            for a, b in zip(*np.triu_indices(len(at), 1)):
                p, q = sorted((at[a], at[b]), key=lambda k: names[full[k]])
                found.append((d[a, b], names[full[p]], names[full[q]], p, q))
        later = ends[ends > t]
        end = later[0] if len(later) else T - 1
        for _, _, _, p, q in sorted(found)[:10]:
            sd = (norm[:, p] - norm[:, q]).std(ddof=1)
            i, j = full[p], full[q]
            D = C[:, i] / block[0, i] - C[:, j] / block[0, j]
            u = t
            while u < end and u + 1 < T:
                if not abs(D[u]) > 2 * sd:
                    u += 1
                    continue
                side, e = np.sign(D[u]), u + 1
                back = np.flatnonzero(D[e:end + 1] * side <= 0)
                v = e + back[0] if len(back) else end
                x = v + 1 if v + 1 < T else None
                low, high = (j, i) if side > 0 else (i, j)
                trades.append((e, path(O, C, low, e, x) - path(O, C, high, e, x), x is not None, 2 * HELD))
                u = v + 1
                if x is None:
                    break
    return book(T, trades, slots)


def hold(C):
    r = np.full(C.shape, np.nan)
    r[1:] = C[1:] / C[:-1] - 1
    return np.nansum(r, 1) / np.maximum(1, np.isfinite(r).sum(1))


def yearly(r):
    r = r[1:]
    total = np.prod(1 + r)
    return float(total ** (252 / len(r)) - 1) if total > 0 else -1.0


def metrics(r):
    total = np.concatenate([[1], np.cumprod(1 + r[1:])])
    sd = r[1:].std(ddof=1)
    return {"yearly": yearly(r), "max_fall": float((total / np.maximum.accumulate(total) - 1).min()),
            "sharpe": float(r[1:].mean() / sd * math.sqrt(252)) if sd else 0.0}


def run(card):
    info = data.members()
    single = card["symbol"] is not None
    days, names, O, C = panel([card["symbol"]] if single else sorted(info), card)
    industry = {s: m["industry"] for s, m in info.items()}
    base, half, rows = hold(C), len(days) // 2, []
    old = np.isfinite(C[:5]).all(0)  # stocks listed the whole time: less room for hindsight
    old_names = [n for n, k in zip(names, old) if k]
    recheck = not single and 50 <= old.sum() < len(names)
    old_base = yearly(hold(C[:, old])) if recheck else None
    for name in card["names"]:
        gross, net, each = globals()[name](O, C, 1 if single else SLOTS, days=days, names=names, industry=industry)
        ahead = [yearly(net[a]) > yearly(base[a]) for a in (slice(0, half), slice(half - 1, None))]
        kept = None
        if recheck and all(ahead):
            kept = yearly(globals()[name](O[:, old], C[:, old], SLOTS, days=days, names=old_names, industry=industry)[1])
        rows.append({"old_yearly": kept, "beats": all(ahead) and (kept is None or kept > old_base), "name": name, **metrics(net), "before_costs": yearly(gross), "trades": len(each),
                     "winners": float((each > 0).mean()) if len(each) else None,
                     "beat_holding": yearly(net) > yearly(base), "both_halves": all(ahead)})
    index = data.load(data.INDEX)
    ix = index.c[np.isin(index.days, days)]
    rows.sort(key=lambda r: -r["yearly"])
    return {"rows": rows, "hold": metrics(base), "index": metrics(np.concatenate([[0], ix[1:] / ix[:-1] - 1])),
            "stocks": len(names), "old_stocks": int(old.sum()), "old_hold": old_base, "first": str(days[0]), "last": str(days[-1]), "verdict": "TESTED"}
