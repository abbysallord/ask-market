import math

def _mean(xs):
    s = 0.0
    for x in xs:
        s += x
    return s / len(xs)

def _sd(xs):
    n = len(xs)
    m = _mean(xs)
    v = 0.0
    for x in xs:
        d = x - m
        v += d * d
    return math.sqrt(v / (n - 1))

def _window_closes(closes, t, n):
    if t + 1 < n:
        return None
    xs = []
    for i in range(t - n + 1, t + 1):
        if closes[i] is None:
            return None
        xs.append(closes[i])
    return xs

def _month_last_closes(days):
    out = []
    for i in range(len(days) - 1):
        if days[i][0:7] != days[i + 1][0:7]:
            out.append(i)
    return out

def _rsi_series(closes):
    n = len(closes)
    rsi = [None] * n
    first = None
    for i in range(n):
        if closes[i] is not None:
            first = i
            break
    if first is None:
        return rsi
    bars = []
    for i in range(first, n):
        if closes[i] is None:
            break
        bars.append(closes[i])
    if len(bars) < 15:
        return rsi
    gains = []
    losses = []
    for i in range(1, 15):
        ch = bars[i] - bars[i - 1]
        if ch > 0:
            gains.append(ch)
            losses.append(0.0)
        else:
            gains.append(0.0)
            losses.append(-ch)
    avg_gain = _mean(gains)
    avg_loss = _mean(losses)
    if avg_gain == 0.0 and avg_loss == 0.0:
        rsi[first + 14] = 50.0
    else:
        rsi[first + 14] = 100.0 * avg_gain / (avg_gain + avg_loss)
    for i in range(15, len(bars)):
        ch = bars[i] - bars[i - 1]
        g = ch if ch > 0 else 0.0
        l = -ch if ch < 0 else 0.0
        avg_gain = (avg_gain * 13.0 + g) / 14.0
        avg_loss = (avg_loss * 13.0 + l) / 14.0
        if avg_gain == 0.0 and avg_loss == 0.0:
            rsi[first + i] = 50.0
        else:
            rsi[first + i] = 100.0 * avg_gain / (avg_gain + avg_loss)
    return rsi

def _stock_day_return(opens, closes, t, e, x, last, sold_at_close):
    if sold_at_close:
        if opens[t] is None or closes[t] is None:
            return 0.0
        return closes[t] / opens[t] - 1.0
    if t == e:
        if x is not None and t == x:
            if opens[t] is None or closes[t] is None:
                return 0.0
            return closes[t] / opens[t] - 1.0
        if opens[t] is None or closes[t] is None:
            return 0.0
        return closes[t] / opens[t] - 1.0
    if x is not None and t == x:
        if opens[t] is None or closes[t - 1] is None:
            return 0.0
        return opens[t] / closes[t - 1] - 1.0
    if t == last and x is None:
        if closes[t] is None or closes[t - 1] is None:
            return 0.0
        return closes[t] / closes[t - 1] - 1.0
    if closes[t] is None or closes[t - 1] is None:
        return 0.0
    return closes[t] / closes[t - 1] - 1.0

def _fill_trade_returns(opens, closes, e, x, n, sold_at_close):
    last = n - 1
    rets = [0.0] * n
    if x is None:
        end = last
    else:
        end = x
    for t in range(e, end + 1):
        rets[t] = _stock_day_return(opens, closes, t, e, x, last, sold_at_close)
    return rets

def _compound(rets, e, x, n):
    last = n - 1
    end = last if x is None else x
    p = 1.0
    for t in range(e, end + 1):
        p *= (1.0 + rets[t])
    return p - 1.0

def _z_at(closes, t):
    xs = _window_closes(closes, t, 20)
    if xs is None:
        return None
    m = _mean(xs)
    s = _sd(xs)
    if s == 0.0:
        return 0.0
    return (closes[t] - m) / s

def _mean_sd_at(closes, t):
    xs = _window_closes(closes, t, 20)
    if xs is None:
        return None, None
    return _mean(xs), _sd(xs)

def _width_at(closes, t):
    m, s = _mean_sd_at(closes, t)
    if m is None or m == 0.0:
        return None
    return 4.0 * s / m

def _is_squeeze_day(closes, t):
    if t < 119:
        return False
    widths = []
    for i in range(t - 119, t + 1):
        w = _width_at(closes, i)
        if w is None:
            return False
        widths.append(w)
    wtoday = widths[-1]
    mn = widths[0]
    for w in widths:
        if w < mn:
            mn = w
    return wtoday == mn

def _exit_open_after(n, e, pred, max_last_close):
    x = None
    last_check = n - 1
    for t in range(e, last_check + 1):
        hit = pred(t)
        if max_last_close is not None and t == max_last_close:
            hit = True
        if hit:
            if t + 1 < n:
                x = t + 1
            break
    return x

def _portfolio(n, trades, S, same_day_cost):
    gross = [0.0] * n
    net = [0.0] * n
    closed = []
    for t in range(n):
        active = []
        for tr in trades:
            e = tr['e']
            x = tr['x']
            if t < e:
                continue
            if x is None:
                active.append(tr)
            elif t <= x:
                active.append(tr)
        k = len(active)
        if k == 0:
            continue
        denom = S if S > k else k
        w = 1.0 / denom
        g = 0.0
        c = 0.0
        for tr in active:
            g += w * tr['rets'][t]
            rt = tr['rt']
            if tr['same_day']:
                if t == tr['e']:
                    c += rt * w
            else:
                if t == tr['e']:
                    c += 0.5 * rt * w
                if tr['x'] is not None and t == tr['x']:
                    c += 0.5 * rt * w
        gross[t] = g
        net[t] = g - c
    for tr in trades:
        if tr['x'] is None:
            continue
        own = _compound(tr['rets'], tr['e'], tr['x'], n)
        closed.append(own - tr['rt'])
    return gross, net, closed

def _run_zscore(days, prices, S):
    n = len(days)
    trades = []
    symbols = sorted(prices.keys())
    for sym in symbols:
        opens, closes = prices[sym]
        t = 0
        while t < n - 1:
            z = _z_at(closes, t)
            if z is not None and z <= -2.0:
                e = t + 1
                def pred(u, closes=closes):
                    zz = _z_at(closes, u)
                    return zz is not None and zz >= 0.0
                x = _exit_open_after(n, e, pred, e + 19)
                rets = _fill_trade_returns(opens, closes, e, x, n, False)
                trades.append({'e': e, 'x': x, 'rets': rets, 'rt': 0.0025, 'same_day': False, 'sym': sym})
                if x is None:
                    break
                t = x
            else:
                t += 1
    return _portfolio(n, trades, S, False)

def _run_squeeze(days, prices, S):
    n = len(days)
    trades = []
    symbols = sorted(prices.keys())
    for sym in symbols:
        opens, closes = prices[sym]
        squeeze_day = [False] * n
        for i in range(n):
            squeeze_day[i] = _is_squeeze_day(closes, i)
        t = 0
        while t < n - 1:
            m, s = _mean_sd_at(closes, t)
            recent = False
            start = t - 4
            if start < 0:
                start = 0
            for i in range(start, t + 1):
                if squeeze_day[i]:
                    recent = True
            ok = False
            if m is not None and closes[t] is not None and recent:
                if closes[t] > m + 2.0 * s:
                    ok = True
            if ok:
                e = t + 1
                def pred(u, closes=closes):
                    mm, ss = _mean_sd_at(closes, u)
                    if mm is None or closes[u] is None:
                        return False
                    return closes[u] < mm
                x = _exit_open_after(n, e, pred, None)
                rets = _fill_trade_returns(opens, closes, e, x, n, False)
                trades.append({'e': e, 'x': x, 'rets': rets, 'rt': 0.0025, 'same_day': False, 'sym': sym})
                if x is None:
                    break
                t = x
            else:
                t += 1
    return _portfolio(n, trades, S, False)

def _run_gap(days, prices, S):
    n = len(days)
    trades = []
    symbols = sorted(prices.keys())
    for t in range(1, n):
        for sym in symbols:
            opens, closes = prices[sym]
            if opens[t] is None or closes[t - 1] is None:
                continue
            if opens[t] >= closes[t - 1] * 1.02:
                e = t
                x = t
                rets = _fill_trade_returns(opens, closes, e, x, n, True)
                trades.append({'e': e, 'x': x, 'rets': rets, 'rt': 0.001, 'same_day': True, 'sym': sym})
    return _portfolio(n, trades, S, True)

def _run_overnight(days, prices):
    n = len(days)
    gross = [0.0] * n
    net = [0.0] * n
    symbols = sorted(prices.keys())
    for t in range(1, n):
        rs = []
        for sym in symbols:
            opens, closes = prices[sym]
            if opens[t] is None or closes[t - 1] is None:
                continue
            rs.append(opens[t] / closes[t - 1] - 1.0)
        if len(rs) == 0:
            continue
        s = 0.0
        for r in rs:
            s += r
        g = s / len(rs)
        gross[t] = g
        net[t] = g - 0.0025
    return gross, net, []

def _run_rsi_rotation(days, prices, S):
    n = len(days)
    trades = []
    symbols = sorted(prices.keys())
    rsi_map = {}
    for sym in symbols:
        rsi_map[sym] = _rsi_series(prices[sym][1])
    mlast = _month_last_closes(days)
    for mi in range(len(mlast)):
        m = mlast[mi]
        ranked = []
        for sym in symbols:
            r = rsi_map[sym][m]
            if r is None:
                continue
            ranked.append((r, sym))
        ranked.sort(key=lambda p: (-p[0], p[1]))
        top = []
        for i in range(len(ranked)):
            if i >= 10:
                break
            top.append(ranked[i][1])
        if m + 1 >= n:
            continue
        e = m + 1
        if mi + 1 < len(mlast):
            x = mlast[mi + 1] + 1
            if x >= n:
                x = None
        else:
            x = None
        for sym in top:
            opens, closes = prices[sym]
            rets = _fill_trade_returns(opens, closes, e, x, n, False)
            trades.append({'e': e, 'x': x, 'rets': rets, 'rt': 0.0025, 'same_day': False, 'sym': sym})
    return _portfolio(n, trades, S, False)

def _norm_diff_window(closes_a, closes_b, i0, i1, base_a, base_b):
    diffs = []
    for i in range(i0, i1 + 1):
        if closes_a[i] is None or closes_b[i] is None:
            return None
        diffs.append(closes_a[i] / base_a - closes_b[i] / base_b)
    return diffs

def _pair_day_return(opens_l, closes_l, opens_s, closes_s, t, e, x, last):
    rl = _stock_day_return(opens_l, closes_l, t, e, x, last, False)
    rs = _stock_day_return(opens_s, closes_s, t, e, x, last, False)
    return rl - rs

def _fill_pair_returns(pa, pb, long_is_a, e, x, n):
    last = n - 1
    rets = [0.0] * n
    end = last if x is None else x
    opens_a, closes_a = pa
    opens_b, closes_b = pb
    for t in range(e, end + 1):
        if long_is_a:
            rets[t] = _pair_day_return(opens_a, closes_a, opens_b, closes_b, t, e, x, last)
        else:
            rets[t] = _pair_day_return(opens_b, closes_b, opens_a, closes_a, t, e, x, last)
    return rets

def _run_pairs(days, prices, industry, S):
    n = len(days)
    trades = []
    symbols = sorted(prices.keys())
    mlast = _month_last_closes(days)
    forms = []
    for i in mlast:
        mo = days[i][5:7]
        if mo == '06' or mo == '12':
            if i >= 252:
                forms.append(i)
    for fi in range(len(forms)):
        f = forms[fi]
        i0 = f - 251
        i1 = f
        eligible = []
        for sym in symbols:
            opens, closes = prices[sym]
            good = True
            for i in range(i0, i1 + 1):
                if closes[i] is None:
                    good = False
                    break
            if not good:
                continue
            if closes[i0] == 0.0:
                continue
            eligible.append(sym)
        by_ind = {}
        for sym in eligible:
            ind = industry[sym] if sym in industry else ''
            if ind not in by_ind:
                by_ind[ind] = []
            by_ind[ind].append(sym)
        cand = []
        for ind in by_ind:
            group = by_ind[ind]
            group.sort()
            for a_i in range(len(group)):
                for b_i in range(a_i + 1, len(group)):
                    a = group[a_i]
                    b = group[b_i]
                    ca = prices[a][1]
                    cb = prices[b][1]
                    base_a = ca[i0]
                    base_b = cb[i0]
                    diffs = _norm_diff_window(ca, cb, i0, i1, base_a, base_b)
                    if diffs is None:
                        continue
                    dist = 0.0
                    for d in diffs:
                        dist += d * d
                    cand.append((dist, a, b, base_a, base_b, diffs))
        cand.sort(key=lambda p: (p[0], p[1], p[2]))
        chosen = []
        for i in range(len(cand)):
            if i >= 10:
                break
            chosen.append(cand[i])
        if fi + 1 < len(forms):
            period_last = forms[fi + 1]
        else:
            period_last = None
        for dist, a, b, base_a, base_b, diffs in chosen:
            sd = _sd(diffs)
            opens_a, closes_a = prices[a]
            opens_b, closes_b = prices[b]
            t = f
            end_signal = n - 1
            if period_last is not None:
                end_signal = period_last
            while t < n - 1:
                if period_last is not None and t >= period_last:
                    break
                if closes_a[t] is None or closes_b[t] is None:
                    t += 1
                    continue
                diff = closes_a[t] / base_a - closes_b[t] / base_b
                beyond = False
                if diff > 2.0 * sd or diff < -2.0 * sd:
                    beyond = True
                if beyond:
                    e = t + 1
                    long_is_a = diff < 0.0
                    x = None
                    for u in range(e, n):
                        crossed = False
                        if closes_a[u] is not None and closes_b[u] is not None:
                            d2 = closes_a[u] / base_a - closes_b[u] / base_b
                            if long_is_a:
                                if d2 >= 0.0:
                                    crossed = True
                            else:
                                if d2 <= 0.0:
                                    crossed = True
                        force = False
                        if period_last is not None and u == period_last:
                            force = True
                        if crossed or force:
                            if u + 1 < n:
                                x = u + 1
                            break
                    rets = _fill_pair_returns(prices[a], prices[b], long_is_a, e, x, n)
                    trades.append({'e': e, 'x': x, 'rets': rets, 'rt': 0.005, 'same_day': False, 'sym': a + '|' + b})
                    if x is None:
                        break
                    t = x
                else:
                    t += 1
    gross, net, closed_raw = _portfolio(n, trades, S, False)
    closed = []
    for tr in trades:
        if tr['x'] is None:
            continue
        own = _compound(tr['rets'], tr['e'], tr['x'], n)
        closed.append(own - tr['rt'])
    return gross, net, closed

def run(name, days, prices, industry, single=False):
    S = 1 if single else 10
    if name == 'zscore':
        return _run_zscore(days, prices, S)
    if name == 'squeeze':
        return _run_squeeze(days, prices, S)
    if name == 'gap':
        return _run_gap(days, prices, S)
    if name == 'overnight':
        return _run_overnight(days, prices)
    if name == 'rsi_rotation':
        return _run_rsi_rotation(days, prices, S)
    if name == 'pairs':
        return _run_pairs(days, prices, industry, S)
    n = len(days)
    z = [0.0] * n
    return z, list(z), []

def hold(days, prices):
    n = len(days)
    out = [0.0] * n
    symbols = list(prices.keys())
    for t in range(1, n):
        rs = []
        for sym in symbols:
            closes = prices[sym][1]
            if closes[t] is not None and closes[t - 1] is not None:
                rs.append(closes[t] / closes[t - 1] - 1.0)
        if len(rs) == 0:
            out[t] = 0.0
        else:
            s = 0.0
            for r in rs:
                s += r
            out[t] = s / len(rs)
    return out
