"""The maths. No AI here: the same card always gives the same answer."""
import math

import numpy as np

from . import data
from .card import DAYS, EVENTS, MONTHS

MIN_CASES = 30
MIN_SWING_DAYS = 20
DRAWS = 2000


def rsi(c, n=14):
    out = np.full(len(c), np.nan)
    if len(c) <= n:
        return out
    d = np.diff(c)
    up, down = np.maximum(d, 0), np.maximum(-d, 0)
    u, w = up[:n].mean(), down[:n].mean()
    for i in range(n, len(c)):
        if i > n:
            u, w = (u * (n - 1) + up[i - 1]) / n, (w * (n - 1) + down[i - 1]) / n
        out[i] = 100 * u / (u + w) if u + w else 50.0
    return out


def sma(c, n):
    out = np.full(len(c), np.nan)
    if len(c) >= n:
        s = np.cumsum(np.insert(c, 0, 0.0))
        out[n - 1:] = (s[n:] - s[:-n]) / n
    return out


def entered(hit):
    """True only on the day a condition starts, not every day it lasts."""
    return hit & ~np.concatenate([[False], hit[:-1]])


def fired(p, w):
    """Mask of days whose close completes the trigger. Uses nothing after that close."""
    c, n, t = p.c, len(p), w["type"]
    move = np.concatenate([[0.0], c[1:] / c[:-1] - 1])
    with np.errstate(invalid="ignore"):
        if t == "fall":
            return move <= -w["pct"] / 100 + 1e-12
        if t == "rise":
            return move >= w["pct"] / 100 - 1e-12
        if t in ("red_days", "green_days"):
            step = move < 0 if t == "red_days" else move > 0
            run = np.zeros(n, int)
            for i in range(1, n):
                run[i] = run[i - 1] + 1 if step[i] else 0
            return run == w["n"]
        if t in ("rsi_below", "rsi_above"):
            r = rsi(c)
            hit = entered(r < w["level"] if t == "rsi_below" else r > w["level"])
            hit[:15] = False
            return hit
        if t in ("cross_above", "cross_below"):
            gap = sma(c, w["short"]) - sma(c, w["long"])
            gap = gap if t == "cross_above" else -gap
            return np.concatenate([[False], (gap[:-1] <= 0) & (gap[1:] > 0)])
        if t in ("new_high", "new_low"):
            k, x = w["days"], c if t == "new_high" else -c
            out = np.zeros(n, bool)
            if n > k:
                top = np.lib.stride_tricks.sliding_window_view(x, k)[:-1].max(axis=1)
                out[k:] = x[k:] > top
            return out
    if t == "event":
        return np.isin(p.days, np.array(EVENTS[w["name"]], dtype="datetime64[D]"))
    # Calendar triggers are known in advance, so they start from the close before.
    nxt = p.days[1:]
    if t == "weekday":
        want = DAYS.index(w["day"])
        return np.append((nxt.astype(int) + 3) % 7 == want, False)
    month = p.days.astype("datetime64[M]")
    return np.append((month[1:] != month[:-1]) & (month[1:].astype(int) % 12 == MONTHS.index(w["month"])), False)


def starts(card, p):
    """Positions in p where the trigger fired, inside the card's dates."""
    s = p if card["signal"] == card["symbol"] else data.load(card["signal"])
    hit = np.isin(p.days, s.days[fired(s, card["when"])])
    return np.flatnonzero(hit & within(card, p))


def within(card, p):
    ok = np.ones(len(p), bool)
    if card["from"]:
        ok &= p.days >= np.datetime64(card["from"])
    if card["to"]:
        ok &= p.days <= np.datetime64(card["to"])
    return ok


def spaced(idx, hold, last):
    out, free = [], 0
    for i in idx:
        if i >= free and i + hold <= last:
            out.append(int(i))
            free = i + hold
    return np.array(out, int)


def t_tail(t, df):
    """Two-sided p-value of Student's t, by integrating its density."""
    t = abs(t)
    if not math.isfinite(t):
        return 0.0
    k = math.exp(math.lgamma((df + 1) / 2) - math.lgamma(df / 2)) / math.sqrt(df * math.pi)
    x = np.linspace(0, t, 4001)
    area = np.trapezoid(k * (1 + x * x / df) ** (-(df + 1) / 2), x)
    return max(0.0, 1 - 2 * float(area))


def random_means(pool, n, hold, rng, draws=DRAWS):
    """Average of n random non-overlapping windows, many times over."""
    span = len(pool) - (n - 1) * (hold - 1)
    if n < 1 or span < n:
        return None
    # n sorted picks from the free slots, then pushed apart by the holding period
    out = np.empty(draws)
    push = np.arange(n) * (hold - 1)
    for k in range(draws):
        out[k] = pool[np.sort(rng.choice(span, n, replace=False)) + push].mean()
    return out


def judge(got, pool, rand):
    """HIGHER or LOWER only if two different tests and both halves of time agree."""
    n, usual = len(got), pool.mean()
    if n < MIN_CASES:
        return {"p": None, "verdict": "NOT ENOUGH CASES"}
    diff, sd = got.mean() - usual, got.std(ddof=1)
    p = t_tail(diff / (sd / math.sqrt(n)), n - 1) if sd else 1.0
    if rand is not None:
        side = min((rand <= got.mean()).sum(), (rand >= got.mean()).sum())
        p = max(p, min(1.0, 2 * (side + 1) / (len(rand) + 1)))
    halves = got[:n // 2].mean() - usual, got[n // 2:].mean() - usual
    clear = p < 0.05 and halves[0] * halves[1] > 0
    return {"p": p, "verdict": ("HIGHER THAN USUAL" if diff > 0 else "LOWER THAN USUAL") if clear else "NO CLEAR DIFFERENCE"}


def event(card, seed=1):
    p = data.load(card["symbol"])
    ok, rng = within(card, p), np.random.default_rng(seed)
    if not ok.any():
        raise data.DataError("no prices in those dates")
    if card["when"]["type"] == "month":
        month = p.days.astype("datetime64[M]")
        ends = np.flatnonzero(month[1:] != month[:-1])  # last bar of each finished month
        a, b = ends[:-1], ends[1:]
        keep = ok[a + 1] & ok[b]
        a, b = a[keep], b[keep]
        rets = p.c[b] / p.c[a] - 1
        mine = month[b].astype(int) % 12 == MONTHS.index(card["when"]["month"])
        got, pool, at, rand = rets[mine], rets[~mine], p.days[b[mine]], None
        if len(got) and len(pool):
            rand = np.array([rng.choice(rets, len(got), replace=False).mean() for _ in range(DRAWS)])
    else:
        hold, idx = card["hold"], np.flatnonzero(ok)
        last = idx[-1]
        at_i = spaced(starts(card, p), hold, last)
        got = p.c[at_i + hold] / p.c[at_i] - 1 if len(at_i) else np.array([])
        base = np.arange(idx[0], last - hold + 1)
        if len(base) < 1:
            raise data.DataError("not enough prices in those dates")
        pool = p.c[base + hold] / p.c[base] - 1
        calendar = card["when"]["type"] == "weekday"
        at = p.days[at_i + 1] if calendar else p.days[at_i]
        rand = random_means(pool, len(got), hold, rng) if len(got) else None
    out = {"cases": len(got), "first": str(p.days[ok][0]), "last": str(p.days[ok][-1])}
    if not len(got) or not len(pool):
        return {**out, "verdict": "NOT ENOUGH CASES"}
    return {**out, "average": got.mean(), "usual": pool.mean(), "up": (got > 0).mean(), "usual_up": (pool > 0).mean(),
            "best": got.max(), "worst": got.min(), **judge(got, pool, rand),
            "each": [(str(d), float(r)) for d, r in zip(at, got)], "rand": rand}


def invest(card, seed=1):
    p = data.load(card["symbol"])
    ok = np.flatnonzero(within(card, p))
    if len(ok) < 30:
        raise data.DataError("not enough prices in those dates")
    first, last = ok[0], ok[-1]
    buy = starts(card, p) + 1  # the next open after the trigger
    buy = buy[buy <= last]
    out = {"cases": len(buy), "first": str(p.days[first]), "last": str(p.days[last])}
    if not len(buy):
        return {**out, "verdict": "NOT ENOUGH CASES"}
    month = p.days.astype("datetime64[M]")
    monthly = np.array([i for i in range(first, last + 1) if i == first or month[i] != month[i - 1]])
    total = card["amount"] * len(buy)
    grow = p.c[last] / p.o
    value, plain = card["amount"] * grow[buy].sum(), total / len(monthly) * grow[monthly].sum()
    rng = np.random.default_rng(seed)
    size = last - first + 1
    rand = np.array([total * grow[first + rng.choice(size, len(buy), replace=False)].mean() for _ in range(DRAWS)]) \
        if len(buy) <= size else None
    gap = value / plain - 1
    years = p.days.astype("datetime64[Y]").astype(int) + 1970
    busiest = int(np.bincount(years[buy]).argmax())
    b, m = buy[years[buy] != busiest], monthly[years[monthly] != busiest]
    without = float(grow[b].mean() / grow[m].mean() - 1) if len(b) and len(m) else None
    verdict = "ABOUT THE SAME" if abs(gap) < 0.01 else "YES, AHEAD OF MONTHLY" if gap > 0 else "NO, BEHIND MONTHLY"
    if abs(gap) >= 0.01 and without is not None and gap * without < 0:
        verdict = f"{'AHEAD' if gap > 0 else 'BEHIND'}, BUT ONLY BECAUSE OF {busiest}"
    return {**out, "invested": total, "value": value, "monthly_value": plain, "months": len(monthly), "gap": gap,
            "busiest": busiest, "busiest_buys": int((years[buy] == busiest).sum()), "gap_without_busiest": without,
            "beats_random": float((rand < value).mean()) if rand is not None else None,
            "each": [(str(p.days[i]), float(grow[i] - 1)) for i in buy], "rand": rand,
            "verdict": verdict}


def max_fall(c):
    return float((c / np.maximum.accumulate(c) - 1).min())


def recovery(p, card):
    """Trading days from the crash low back to the high before it."""
    idx = np.flatnonzero(within(card, p))
    if len(idx) < 5:
        return None
    c = p.c[idx]
    low = int(np.argmin(c / np.maximum.accumulate(c)))
    high = c[:low + 1].max()
    fall = c[low] / high - 1
    if fall > -card["min_fall"] / 100:
        return None
    after = np.flatnonzero(p.c[idx[low]:] >= high)
    later = p.c[idx[low] + after[0]:][:61] if len(after) else None
    return {"kept": bool(later[-1] >= 0.8 * high) if len(after) else None,
            "fall": float(fall), "low": str(p.days[idx[low]]), "days": int(after[0]) if len(after) else None,
            "back": str(p.days[idx[low] + after[0]]) if len(after) else None}


def stats(p, card, before=True):
    """Counts from the close before the first day, so the first day's move is included."""
    idx = np.flatnonzero(within(card, p))
    if not len(idx):
        return None
    c = p.c[max(idx[0] - before, 0):idx[-1] + 1]
    if len(c) < 2:
        return None
    swings = float(np.diff(np.log(c)).std(ddof=1) * math.sqrt(252)) if len(idx) >= MIN_SWING_DAYS else None
    return {"return": float(c[-1] / c[0] - 1), "volatility": swings,
            "max_fall": max_fall(c), "first": str(p.days[idx[0]]), "last": str(p.days[idx[-1]])}


def rank(card):
    rows, skipped = [], {"no full history": 0, "smaller fall": 0, "not back yet": 0}
    ref = data.load(data.INDEX)
    inside = np.flatnonzero(within(card, ref))
    if not len(inside):
        raise data.DataError("no prices in those dates")
    if card["measure"] == "volatility" and len(inside) < MIN_SWING_DAYS:
        raise data.DataError(f"swings need at least {MIN_SWING_DAYS} trading days, and those dates have {len(inside)}")
    days = ref.days[inside]
    # a stock that hardly traded is not comparable
    enough = MIN_SWING_DAYS if card["measure"] == "volatility" else min(MIN_SWING_DAYS, len(inside) // 2 + 1)
    first = days[0] if card["measure"] == "recovery" else ref.days[max(inside[0] - 1, 0)]
    for sym, m in data.members().items():
        if card["industry"] and m["industry"] != card["industry"]:
            continue
        try:
            p = data.load(sym)
        except data.DataError:
            skipped["no full history"] += 1
            continue
        if p.days[0] > first:  # listed later: a shorter life is not comparable
            skipped["no full history"] += 1
            continue
        if card["measure"] == "recovery":
            r = recovery(p, card)
            if r is None:
                skipped["smaller fall"] += 1
            elif r["days"] is None:
                skipped["not back yet"] += 1
            else:
                rows.append((r["days"], sym, m["name"], r))
        elif within(card, p).sum() >= enough and (s := stats(p, card)):
            rows.append((abs(s["max_fall"]) if card["measure"] == "max_fall" else s[card["measure"]], sym, m["name"], s))
        else:
            skipped["no full history"] += 1
    rows.sort(key=lambda r: ((-r[0] if card["order"] == "highest" else r[0]), r[1]))
    index = recovery(ref, {**card, "min_fall": 0}) if card["measure"] == "recovery" else stats(ref, card)
    return {"counted": len(rows), "skipped": {k: v for k, v in skipped.items() if v}, "index": index,
            "middle": float(np.median([r[0] for r in rows])) if rows else None,
            "rows": [{"symbol": s, "name": n, "score": v, **d} for v, s, n, d in rows[:card["top"]]],
            "first": str(days[0]), "last": str(days[-1]), "verdict": "RANKED" if rows else "NOTHING MATCHED"}


def compare(card):
    ps = [data.load(s) for s in card["symbols"]]
    start = max(p.days[0] for p in ps)
    before = bool(card["from"]) and str(start) < card["from"]  # everyone has a close to count from
    shared = {**card, "from": card["from"] if before else str(start)}
    rows = []
    for p in ps:
        if not (s := stats(p, shared, before)):
            raise data.DataError("not enough prices in those dates")
        rows.append({"symbol": p.symbol, **s})
    return {"rows": rows, "first": rows[0]["first"], "last": rows[0]["last"], "verdict": "COMPARED"}


def suspects(card, r):
    """Possible company splits in the prices behind this answer."""
    if card["kind"] == "rank":
        syms = [x["symbol"] for x in r["rows"]]
    else:
        syms = card["symbols"] if card["kind"] == "compare" else [card["symbol"], card["signal"]]
    out = []
    for s in dict.fromkeys(syms):
        p = data.load(s)
        out += [(s, *j) for j in data.jumps(p, within(card, p))]
    return out


def run(card):
    if card["kind"] == "refuse":
        return {"verdict": "CAN'T ANSWER THIS"}
    if card["kind"] == "strategy":
        from . import strategies
        return strategies.run(card)
    r = {"event": event, "invest": invest, "rank": rank, "compare": compare}[card["kind"]](card)
    return {**r, "suspects": suspects(card, r)}
