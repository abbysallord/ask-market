"""Local daily prices, downloaded once with the user's own Kite login."""
import csv
import json
import os
import sqlite3
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

import numpy as np

HOME = Path(os.environ.get("ASK_MARKET_HOME", Path.home() / ".local/share/ask-market"))
DB = HOME / "prices.db"
INDEX = "NIFTY 50"
EXTRA = [INDEX, "NIFTY BANK", "NIFTYBEES", "GOLDBEES"]
YEARS = 10
SPAN = 1900  # days per request; Kite caps one daily request at 2,000
HOLE = 45  # days without a price that mean the earlier history can't be trusted
LEAP = 0.8  # one-day rise that no listed stock makes
SPLIT = 0.35  # one-day fall worth flagging as a possible company split
GAP = 0.36  # Kite allows 3 historical requests a second

# The only Kite commands this program can run. All are read-only.
ALLOWED = {("market", "resolve"), ("historical", "candles")}


class DataError(Exception):
    pass


def kite(*args):
    if tuple(args[:2]) not in ALLOWED:
        raise DataError(f"blocked: kite {' '.join(args[:2])}")
    try:
        run = subprocess.run(["kite", "--json", *args], capture_output=True, text=True, encoding="utf-8", timeout=40)
    except FileNotFoundError:
        raise DataError("Kite CLI is not installed: https://github.com/zerodha/kite-cli")
    except subprocess.TimeoutExpired:
        raise DataError("Kite did not answer in time")
    try:
        out = json.loads(run.stdout)
    except ValueError:
        raise DataError(run.stderr.strip()[:200] or "Kite returned no data")
    if run.returncode or (isinstance(out, dict) and out.get("ok") is False):
        err = out.get("error", {}) if isinstance(out, dict) else {}
        raise DataError(err.get("message", "Kite error"))
    return out


def members():
    with open(Path(__file__).with_name("nifty500.csv"), newline="", encoding="utf-8") as f:
        return {r["Symbol"]: {"name": r["Company Name"], "industry": r["Industry"]} for r in csv.DictReader(f)}


def connect():
    HOME.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB)
    db.execute("create table if not exists bars(symbol text, day text, o real, h real, l real, c real, v real,"
               " primary key(symbol, day)) without rowid")
    db.execute("create table if not exists asked(card text primary key, at text)")
    return db


class Limiter:
    def __init__(self, gap):
        self.gap, self.next, self.lock = gap, 0.0, threading.Lock()

    def wait(self):
        with self.lock:
            now = time.monotonic()
            at = max(now, self.next)
            self.next = at + self.gap
        time.sleep(at - now)


def token(symbol):
    found = {m["tradingsymbol"]: m for m in kite("market", "resolve", f"NSE:{symbol}").get("matches") or []
             if m["exchange"] == "NSE"}
    for name in (symbol, f"{symbol}-RR", f"{symbol}-BE", f"{symbol}-BZ"):  # REITs and restricted series
        if name in found:
            return str(found[name]["instrument_token"])
    raise DataError("not found on Kite")


def fetch(symbol, start, end, limiter):
    tok, rows = token(symbol), []
    while start <= end:
        stop = min(start + timedelta(days=SPAN), end)
        for attempt in range(4):
            limiter.wait()
            try:
                got = kite("historical", "candles", "--instrument-token", tok, "--interval", "day",
                           "--from", f"{start} 00:00:00", "--to", f"{stop} 23:59:59")
                break
            except DataError as e:
                if logged_out(e) or attempt == 3:
                    raise
                time.sleep(2 ** attempt)
        for c in got["candles"] if isinstance(got, dict) else got:
            c = list(c.values()) if isinstance(c, dict) else c
            rows.append((symbol, c[0][:10], *map(float, c[1:6])))
        start = stop + timedelta(days=1)
    return rows


def logged_out(error):
    return "session" in str(error).lower() or "logged" in str(error).lower()


def catch_up(symbol, last, first, end, limiter):
    """New bars, and whether they replace the old ones. Kite rewrites old prices after a split or bonus,
    so the last saved day is fetched again: if its close moved, the whole history is fetched again."""
    if not last:
        return fetch(symbol, first, end, limiter), True
    day, close = last
    rows = fetch(symbol, date.fromisoformat(day), end, limiter)
    again = next((r[5] for r in rows if r[1] == day), close)
    if abs(again - close) > 0.001 * close:
        return fetch(symbol, first, end, limiter), True
    return rows, False


def update(symbols=None, say=print):
    """Fetch what is missing up to yesterday. Today's candle is unfinished."""
    symbols = symbols or EXTRA + list(members())
    end = date.today() - timedelta(days=1)
    first = date.today() - timedelta(days=round(YEARS * 365.25))
    db, limiter, failed, done = connect(), Limiter(GAP), {}, 0
    last = {s: (d, c) for s, d, c in db.execute("select symbol, max(day), c from bars group by symbol")}
    oldest = db.execute("select min(day) from bars where symbol=?", (INDEX,)).fetchone()[0]
    if oldest:  # a stock fetched again must cover the same years as the rest
        first = min(first, date.fromisoformat(oldest))
    todo = [s for s in symbols if s not in last or last[s][0] < str(end)]
    if todo:
        token(INDEX)  # stop here if Kite is missing or logged out
    with ThreadPoolExecutor(4) as pool:
        jobs = {pool.submit(catch_up, s, last.get(s), first, end, limiter): s for s in todo}
        try:
            for job in as_completed(jobs):
                done += 1
                try:
                    rows, fresh = job.result()
                    with db:
                        if fresh and rows:
                            db.execute("delete from bars where symbol=?", (jobs[job],))
                        db.executemany("insert or replace into bars values(?,?,?,?,?,?,?)", rows)
                except DataError as e:
                    if logged_out(e):
                        raise
                    failed[jobs[job]] = str(e)
                if done % 50 == 0 or done == len(jobs):
                    say(f"{done}/{len(jobs)} checked")
        except BaseException:  # logged out or Ctrl+C: what is saved stays, the rest is not tried
            pool.shutdown(cancel_futures=True)
            raise
    return failed


def latest():
    return connect().execute("select max(day) from bars where symbol=?", (INDEX,)).fetchone()[0]


class Prices:
    """Bars for one symbol as aligned arrays."""

    def __init__(self, symbol, days, o, h, l, c):
        self.symbol, self.days = symbol, np.asarray(days, dtype="datetime64[D]")
        self.o, self.h, self.l, self.c = (np.asarray(x, float) for x in (o, h, l, c))

    def __len__(self):
        return len(self.c)


def clean_from(days, o, h, l, c):
    """First bar after the last sign of junk: a zero price, a long hole, or an impossible jump up."""
    bad = np.flatnonzero((np.minimum.reduce([o, h, l, c]) <= 0)) + 1
    hole = np.flatnonzero(np.diff(days).astype(int) > HOLE) + 1
    with np.errstate(all="ignore"):
        leap = np.flatnonzero(c[1:] / c[:-1] - 1 > LEAP) + 1
    return max([0, *bad, *hole, *leap])


def jumps(p, mask=None):
    """One-day falls so big they may be a company split, which daily prices can't tell from a crash."""
    r = p.c[1:] / p.c[:-1] - 1
    hit = r < -SPLIT
    if mask is not None:
        hit &= mask[1:]
    return [(str(p.days[i + 1]), float(r[i])) for i in np.flatnonzero(hit)]


@lru_cache(maxsize=None)
def load(symbol):
    rows = connect().execute("select day,o,h,l,c from bars where symbol=? order by day", (symbol,)).fetchall()
    if not rows:
        raise DataError(f"no prices for {symbol}. Run: ask-market update")
    days, *ohlc = zip(*rows)
    days, ohlc = np.asarray(days, dtype="datetime64[D]"), [np.asarray(x, float) for x in ohlc]
    k = clean_from(days, *ohlc)
    if k >= len(days):
        raise DataError(f"the prices for {symbol} don't look right, so I won't use them")
    return Prices(symbol, days[k:], *(x[k:] for x in ohlc))
