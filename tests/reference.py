import math
from datetime import datetime

MONTHS = {
    'january': 1, 'february': 2, 'march': 3, 'april': 4,
    'may': 5, 'june': 6, 'july': 7, 'august': 8,
    'september': 9, 'october': 10, 'november': 11, 'december': 12,
}

WEEKDAYS = {
    'monday': 0, 'tuesday': 1, 'wednesday': 2, 'thursday': 3,
    'friday': 4, 'saturday': 5, 'sunday': 6,
}


def allowed(day, frm, to):
    if frm is not None and day < frm:
        return False
    if to is not None and day > to:
        return False
    return True


def first_last_allowed(bars, frm, to):
    first = None
    last = None
    i = 0
    while i < len(bars):
        if allowed(bars[i][0], frm, to):
            if first is None:
                first = i
            last = i
        i = i + 1
    return first, last


def mean(xs):
    if len(xs) == 0:
        return None
    s = 0.0
    i = 0
    while i < len(xs):
        s = s + xs[i]
        i = i + 1
    return s / len(xs)


def weekday_of(day):
    y = int(day[0:4])
    m = int(day[5:7])
    d = int(day[8:10])
    return datetime(y, m, d).weekday()


def sma_at(closes, i, period):
    if i < period - 1:
        return None
    s = 0.0
    k = i - period + 1
    while k <= i:
        s = s + closes[k]
        k = k + 1
    return s / period


def rsi_series(closes):
    n = len(closes)
    rsi = [None] * n
    if n < 15:
        return rsi
    avg_gain = 0.0
    avg_loss = 0.0
    i = 1
    while i <= 14:
        ch = closes[i] - closes[i - 1]
        if ch > 0:
            avg_gain = avg_gain + ch
        elif ch < 0:
            avg_loss = avg_loss - ch
        i = i + 1
    avg_gain = avg_gain / 14.0
    avg_loss = avg_loss / 14.0
    if avg_loss == 0:
        rsi[14] = 100.0
    else:
        rs = avg_gain / avg_loss
        rsi[14] = 100.0 - 100.0 / (1.0 + rs)
    i = 15
    while i < n:
        ch = closes[i] - closes[i - 1]
        gain = 0.0
        loss = 0.0
        if ch > 0:
            gain = ch
        elif ch < 0:
            loss = -ch
        avg_gain = (avg_gain * 13.0 + gain) / 14.0
        avg_loss = (avg_loss * 13.0 + loss) / 14.0
        if avg_loss == 0:
            rsi[i] = 100.0
        else:
            rs = avg_gain / avg_loss
            rsi[i] = 100.0 - 100.0 / (1.0 + rs)
        i = i + 1
    return rsi


def run_length(closes, i, down):
    nrun = 0
    k = i
    while k >= 1:
        if down:
            if closes[k] < closes[k - 1]:
                nrun = nrun + 1
                k = k - 1
            else:
                break
        else:
            if closes[k] > closes[k - 1]:
                nrun = nrun + 1
                k = k - 1
            else:
                break
    return nrun


def fires_on(bars, w):
    n = len(bars)
    closes = []
    i = 0
    while i < n:
        closes.append(bars[i][2])
        i = i + 1
    fired = [False] * n
    t = w['type']

    if t == 'fall' or t == 'rise':
        pct = w['pct']
        i = 1
        while i < n:
            r = closes[i] / closes[i - 1] - 1.0
            if t == 'fall':
                if r <= -pct / 100.0:
                    fired[i] = True
            else:
                if r >= pct / 100.0:
                    fired[i] = True
            i = i + 1

    elif t == 'red_days' or t == 'green_days':
        if 'n' in w:
            need = w['n']
        else:
            need = w['days']
        down = t == 'red_days'
        i = 1
        while i < n:
            if run_length(closes, i, down) == need:
                fired[i] = True
            i = i + 1

    elif t == 'rsi_below' or t == 'rsi_above':
        level = w['level']
        rsi = rsi_series(closes)
        in_zone = False
        if rsi[14] is not None:
            if t == 'rsi_below':
                if rsi[14] < level:
                    in_zone = True
            else:
                if rsi[14] > level:
                    in_zone = True
        i = 15
        while i < n:
            now = False
            if t == 'rsi_below':
                if rsi[i] < level:
                    now = True
            else:
                if rsi[i] > level:
                    now = True
            if now and not in_zone:
                fired[i] = True
            in_zone = now
            i = i + 1

    elif t == 'cross_above' or t == 'cross_below':
        short = w['short']
        longp = w['long']
        i = 1
        while i < n:
            s0 = sma_at(closes, i - 1, short)
            l0 = sma_at(closes, i - 1, longp)
            s1 = sma_at(closes, i, short)
            l1 = sma_at(closes, i, longp)
            if s0 is not None and l0 is not None and s1 is not None and l1 is not None:
                d0 = s0 - l0
                d1 = s1 - l1
                if t == 'cross_above':
                    if d0 <= 0 and d1 > 0:
                        fired[i] = True
                else:
                    if d0 >= 0 and d1 < 0:
                        fired[i] = True
            i = i + 1

    elif t == 'new_high' or t == 'new_low':
        look = w['days']
        i = look
        while i < n:
            ok = True
            k = 1
            while k <= look:
                if t == 'new_high':
                    if not (closes[i] > closes[i - k]):
                        ok = False
                else:
                    if not (closes[i] < closes[i - k]):
                        ok = False
                k = k + 1
            if ok:
                fired[i] = True
            i = i + 1

    elif t == 'event':
        dates = w['dates']
        i = 0
        while i < n:
            day = bars[i][0]
            j = 0
            hit = False
            while j < len(dates):
                if dates[j] == day:
                    hit = True
                j = j + 1
            if hit:
                fired[i] = True
            i = i + 1

    elif t == 'weekday':
        want = WEEKDAYS[w['day']]
        i = 0
        while i < n - 1:
            if weekday_of(bars[i + 1][0]) == want:
                fired[i] = True
            i = i + 1

    elif t == 'month':
        want = MONTHS[w['month']]
        i = 0
        while i < n:
            m = int(bars[i][0][5:7])
            last_of_month = False
            if i == n - 1:
                last_of_month = False
            else:
                m2 = int(bars[i + 1][0][5:7])
                y2 = int(bars[i + 1][0][0:4])
                y = int(bars[i][0][0:4])
                if y2 != y or m2 != m:
                    last_of_month = True
            if m == want and last_of_month:
                fired[i] = True
            i = i + 1

    return fired


def trigger_indices(bars, w, signal_bars):
    if signal_bars is None:
        src = bars
    else:
        src = signal_bars
    fired = fires_on(src, w)
    if signal_bars is None:
        out = []
        i = 0
        while i < len(fired):
            if fired[i]:
                out.append(i)
            i = i + 1
        return out
    date_to_i = {}
    i = 0
    while i < len(bars):
        date_to_i[bars[i][0]] = i
        i = i + 1
    out = []
    j = 0
    while j < len(src):
        if fired[j]:
            day = src[j][0]
            if day in date_to_i:
                out.append(date_to_i[day])
        j = j + 1
    return out


def prev_ym(ym):
    y = int(ym[0:4])
    m = int(ym[5:7])
    if m == 1:
        return '%04d-12' % (y - 1)
    return '%04d-%02d' % (y, m - 1)


def month_event(bars, w, frm, to):
    n = len(bars)
    months = []
    i = 0
    while i < n:
        ym = bars[i][0][0:7]
        if len(months) == 0 or months[-1][0] != ym:
            months.append([ym, i, i])
        else:
            months[-1][2] = i
        i = i + 1

    last_close_of = {}
    k = 0
    while k < len(months):
        ym = months[k][0]
        last_i = months[k][2]
        last_close_of[ym] = bars[last_i][2]
        k = k + 1

    want = MONTHS[w['month']]
    results = []
    others = []
    k = 0
    while k < len(months):
        ym = months[k][0]
        first_i = months[k][1]
        last_i = months[k][2]
        finished = False
        if last_i < n - 1:
            finished = True
        first_ok = allowed(bars[first_i][0], frm, to)
        last_ok = allowed(bars[last_i][0], frm, to)
        pym = prev_ym(ym)
        has_prev = pym in last_close_of
        if finished and first_ok and last_ok and has_prev:
            r = bars[last_i][2] / last_close_of[pym] - 1.0
            mnum = int(ym[5:7])
            if mnum == want:
                results.append(r)
            else:
                others.append(r)
        k = k + 1
    return results, mean(others)


def event(bars, w, hold, frm, to, signal_bars=None):
    if w['type'] == 'month':
        return month_event(bars, w, frm, to)

    first, last = first_last_allowed(bars, frm, to)
    results = []
    usual_vals = []
    if first is None:
        return results, None

    i = first
    while i <= last:
        j = i + hold
        if j <= last and j < len(bars) and allowed(bars[j][0], frm, to):
            usual_vals.append(bars[j][2] / bars[i][2] - 1.0)
        i = i + 1

    triggers = trigger_indices(bars, w, signal_bars)
    prev_start = None
    t = 0
    while t < len(triggers):
        i = triggers[t]
        if allowed(bars[i][0], frm, to):
            take = True
            if prev_start is not None:
                if i < prev_start + hold:
                    take = False
            j = i + hold
            if j > last or j >= len(bars):
                take = False
            elif not allowed(bars[j][0], frm, to):
                take = False
            if take:
                results.append(bars[j][2] / bars[i][2] - 1.0)
                prev_start = i
        t = t + 1

    return results, mean(usual_vals)


def invest(bars, w, amount, frm, to, signal_bars=None):
    first, last = first_last_allowed(bars, frm, to)
    if first is None:
        return 0, 0.0, 0.0

    triggers = trigger_indices(bars, w, signal_bars)
    n_buys = 0
    final_value = 0.0
    t = 0
    while t < len(triggers):
        i = triggers[t]
        if allowed(bars[i][0], frm, to):
            if i + 1 < len(bars) and allowed(bars[i + 1][0], frm, to):
                n_buys = n_buys + 1
                final_value = final_value + amount * bars[last][2] / bars[i + 1][1]
        t = t + 1

    month_opens = []
    seen = {}
    i = first
    while i <= last:
        if allowed(bars[i][0], frm, to):
            ym = bars[i][0][0:7]
            if ym not in seen:
                seen[ym] = True
                month_opens.append(i)
        i = i + 1

    monthly_value = 0.0
    if n_buys > 0 and len(month_opens) > 0:
        total = amount * n_buys
        piece = total / len(month_opens)
        m = 0
        while m < len(month_opens):
            bi = month_opens[m]
            monthly_value = monthly_value + piece * bars[last][2] / bars[bi][1]
            m = m + 1

    return n_buys, final_value, monthly_value


def stats(bars, frm, to):
    allowed = [
        i
        for i, (day, _o, _c) in enumerate(bars)
        if (frm is None or day >= frm) and (to is None or day <= to)
    ]
    if not allowed:
        return (None, None, None)

    first = allowed[0]
    last = allowed[-1]
    start = first - 1 if first else first
    closes = [bars[i][2] for i in range(start, last + 1)]

    ret = closes[-1] / closes[0] - 1

    logs = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes))]
    if len(logs) < 2:
        vol = 0.0
    else:
        n = len(logs)
        mean = sum(logs) / n
        vol = math.sqrt(sum((x - mean) ** 2 for x in logs) / (n - 1)) * math.sqrt(252)

    peak = closes[0]
    max_fall = 0.0
    for c in closes:
        if c > peak:
            peak = c
        fall = c / peak - 1.0
        if fall < max_fall:
            max_fall = fall

    return (ret, vol, max_fall)


def recovery(bars, frm, to):
    first, last = first_last_allowed(bars, frm, to)
    if first is None:
        return None, None

    hi = bars[first][2]
    low_i = first
    low_ratio = 1.0
    old_high = bars[first][2]
    i = first
    while i <= last:
        c = bars[i][2]
        if c > hi:
            hi = c
        ratio = c / hi
        if ratio < low_ratio:
            low_ratio = ratio
            low_i = i
            old_high = hi
        i = i + 1

    fall = low_ratio - 1.0
    days = None
    j = low_i
    while j < len(bars):
        if bars[j][2] >= old_high:
            days = j - low_i
            break
        j = j + 1
    return fall, days

