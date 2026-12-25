"""The answer screen."""
import re
import sys
from datetime import date

import numpy as np

from .card import NEXT
from .engine import MIN_CASES
from .strategies import HELD, NAMES, SAME_DAY

WIDTH = 74
GOOD, BAD, NOTE = "1;32", "1;31", "1;33"


def paint(s, code):
    return f"\033[{code}m{s}\033[0m"


def pct(x, d=2):
    return f"{x * 100:+.{d}f}%"


def rupees(x):
    s, neg = f"{abs(x):.0f}", "-" if x < 0 else ""
    head, tail = s[:-3], s[-3:]
    return f"{neg}₹" + (re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", head) + "," + tail if head else tail)


def nice(d):
    d = date.fromisoformat(d)
    return f"{d.day} {d:%b %Y}"


def wrap(s, first="  ", rest="  "):
    line, out = first, []
    for w in s.split():
        if len(line) + len(w) + 1 > WIDTH and line.strip():
            out.append(line.rstrip())
            line = rest
        line += w + " "
    return out + [line.rstrip()]


def bar(x, top, width, code="34"):
    n = 0 if not top else max(0.0, x / top * width)
    whole = int(n)
    return paint("█" * whole + " ▏▎▍▌▋▊▉"[int((n - whole) * 8)].strip(), code)


def histogram(rand, got, height=6, width=60):
    lo, hi = min(rand.min(), got), max(rand.max(), got)
    counts, _ = np.histogram(rand, bins=width, range=(lo, hi if hi > lo else lo + 1))
    mark = min(width - 1, int((got - lo) / ((hi - lo) or 1) * width))
    out = []
    for level in range(height, 0, -1):
        cells = [" ▁▂▃▄▅▆▇█"[int(np.clip(round((c / counts.max() * height - level + 1) * 8), 0, 8))] for c in counts]
        out.append("  " + paint("".join(cells[:mark]), "34") + paint("┃", NOTE) + paint("".join(cells[mark + 1:]), "34"))
    label = "this case"
    pad = max(0, min(width - len(label), mark - len(label) // 2))
    return out + ["  " + " " * pad + paint(label, NOTE)]


def event(c, r):
    if "average" not in r:
        return [f"  It happened {r['cases']} times in this period."], []
    when = c["when"].get("month") or c["when"].get("day")
    out = [f"  {'':<16}{(when or 'after it').capitalize():>10}{'Usually':>12}",
           f"  {'Average move':<16}{pct(r['average']):>10}{pct(r['usual']):>12}",
           f"  {'Went up':<16}{r['up'] * 100:>9.0f}%{r['usual_up'] * 100:>11.0f}%", "",
           f"  {r['cases']} cases. Best {pct(r['best'], 1)}, worst {pct(r['worst'], 1)}.", ""]
    if r["cases"] <= 12:
        top = max(abs(x) for _, x in r["each"]) or 1
        out += [f"  {nice(d):<13}{pct(x, 1):>7}  {bar(abs(x), top, 30, '32' if x > 0 else '31')}" for d, x in r["each"]]
    elif r["rand"] is not None:
        out += [f"  Blue: {len(r['rand']):,} sets of {r['cases']} random picks from the same years"] + histogram(r["rand"], r["average"])
    notes = []
    if r["verdict"] == "NOT ENOUGH CASES":
        notes.append(f"With under {MIN_CASES} cases, an average like this can easily be luck.")
    elif r["verdict"] == "NO CLEAR DIFFERENCE":
        notes.append("The gap is small enough to be luck, or it didn't last across both halves of the period.")
    else:
        notes.append("A gap this big is unlikely to be luck, and it showed up in both halves of the period. That doesn't mean it will continue.")
    if c["symbol"] not in ("NIFTY 50", "NIFTY BANK"):
        notes.append("Dividends are left out.")
    return out, notes


def invest(c, r):
    if "value" not in r:
        return ["  It never happened in this period."], []
    top = max(r["invested"], r["value"], r["monthly_value"])
    row = lambda name, v, code: f"  {name:<18}{rupees(v):>12}  {bar(v, top, 36, code)}"
    out = [row("Money put in", r["invested"], "2"), row("Your rule", r["value"], NOTE), row("Monthly instead", r["monthly_value"], "34"), "",
           f"  {r['cases']} buys. Your rule ended {abs(r['gap']) * 100:.1f}% {'ahead' if r['gap'] > 0 else 'behind'}."]
    notes = []
    if r["busiest_buys"] > r["cases"] / 4 or "ONLY BECAUSE" in r["verdict"]:
        w = r["gap_without_busiest"]
        tail = "" if w is None else f" Leave {r['busiest']} out and it ends {abs(w) * 100:.1f}% {'ahead' if w > 0 else 'behind'}."
        out += wrap(f"{r['busiest_buys']} of them were in {r['busiest']}.{tail}")
    if r["beats_random"] is not None:
        notes.append(f"It beat {min(99, int(r['beats_random'] * 100))}% of 2,000 tries at buying on the same number of random days.")
    notes.append("This is one stretch of history, not proof. You'd also need the cash ready each time. Costs and dividends are left out.")
    return out, notes


def rank(c, r):
    if not r["rows"]:
        return ["  No stock matched."], []
    top = max(abs(x["score"]) for x in r["rows"]) or 1
    d = 1 if top < 0.5 else 0
    show = {"recovery": lambda x: f"{x:.0f} days", "max_fall": lambda x: f"-{x * 100:.{d}f}%", "return": lambda x: f"{x * 100:+,.{d}f}%",
            "volatility": lambda x: f"{x * 100:.0f}%/yr"}[c["measure"]]
    out = []
    for i, x in enumerate(r["rows"], 1):
        extra = f"  fell {abs(x['fall']) * 100:.0f}%{'' if x['kept'] else ' *'}" if c["measure"] == "recovery" else ""
        out.append(f"  {i:>2} {x['symbol']:<12}{show(x['score']):>10}  {bar(abs(x['score']), top, 26 if extra else 34, '31' if x['score'] < 0 else '34')}{extra}")
    idx = r["index"]
    if idx:
        v = idx.get("days") if c["measure"] == "recovery" else abs(idx["max_fall"]) if c["measure"] == "max_fall" else idx[c["measure"]]
        if v is not None:
            out += ["", f"  Nifty 50 itself: {show(v)}. The middle stock of {r['counted']}: {show(r['middle'])}."]
    notes = ["Only companies in today's Nifty 500 are counted. Ones that failed or dropped out are missing, so the list looks better than reality."]
    if c["measure"] == "recovery":
        notes.insert(0, "Days are trading days from the low back to the old high.")
        if any(not x["kept"] for x in r["rows"]):
            notes.insert(1, "* It didn't last: three months later the stock was 20% or more below that high again.")
        if n := r["skipped"].get("not back yet"):
            notes.append(f"{n} stocks still haven't got back.")
    if n := r["skipped"].get("no full history"):
        notes.append(f"{n} stocks were left out because their prices don't cover the whole period, mostly newer listings.")
    return out, notes


def swings(x):
    return f"{'too short':>12}" if x is None else f"{x * 100:>9.0f}%/yr"


def compare(c, r):
    out = [f"  {'':<14}{'Return':>10}{'Swings':>12}{'Biggest fall':>16}"]
    d = 1 if any(x["volatility"] is None for x in r["rows"]) else 0
    out += [f"  {x['symbol']:<14}{x['return'] * 100:>+9.{d}f}%{swings(x['volatility'])}{x['max_fall'] * 100:>15.{d}f}%" for x in r["rows"]]
    return out, ["Dividends are left out."]


def strategy(c, r):
    row = lambda n, x, extra="": f"  {n:<27}{x['yearly'] * 100:>+7.1f}%{x['max_fall'] * 100:>10.0f}%{x['sharpe']:>8.2f}{extra}"
    out = [paint(f"  {'After costs':<27}{'Per year':>8}{'Worst':>11}{'Sharpe':>8}{'Trades':>9}{'Won':>6}", "2")]
    for x in r["rows"]:
        won = f"{x['trades']:>9,}{x['winners'] * 100:>5.0f}%" if x["trades"] else f"{'daily':>9}{'-':>6}"
        out.append(paint(row(NAMES[x["name"]][0], x, won), GOOD if x["beats"] else BAD if x["yearly"] < 0 else "0"))
    out += ["", row("Just holding it" if c["symbol"] else "Just holding all of them", r["hold"])]
    if not c["symbol"]:
        out.append(row("Nifty 50", r["index"]))
    good = [NAMES[x["name"]][0] for x in r["rows"] if x["beats"]]
    out += [""] + [paint(x, "1") for x in wrap(f"Beat just holding, and held up when checked: {', '.join(good) or 'none of them'}.")]
    for x in r["rows"]:
        if x["beats"] and x["sharpe"] < r["hold"]["sharpe"]:
            out += wrap(f"But {NAMES[x['name']][0]} was a rougher ride: for the risk taken, holding did better "
                        f"(Sharpe {r['hold']['sharpe']:.2f} against {x['sharpe']:.2f}).")
        if x["both_halves"] and not x["beats"]:
            out += wrap(f"{NAMES[x['name']][0]} looks like a winner, but on the {r['old_stocks']} stocks listed the whole time it made "
                        f"{pct(x['old_yearly'], 1)} a year against {pct(r['old_hold'], 1)} for holding them. That points to hindsight.")
    lost = [x for x in r["rows"] if x["before_costs"] > 0.05 and x["yearly"] < 0]
    for x in lost:
        out += wrap(f"{NAMES[x['name']][0]} made {pct(x['before_costs'], 0)} a year before costs. Costs ate all of it.")
    for x in c["cant"]:
        out += wrap(f"Couldn't test: {x}. Needs data or rules this tool doesn't have.")
    notes = [f"{NAMES[x['name']][0]}: {NAMES[x['name']][1]}." for x in r["rows"]] if len(r["rows"]) <= 2 else \
        ["Fixed textbook rules, written down before seeing any result. They are in docs/MATHS.md."]
    if not c["symbol"]:
        notes.append("These are today's Nifty 500 companies, so past winners are baked in. Expect less in real life.")
    notes.append(f"Costs assumed: {HELD * 100:.2f}% per round trip, {SAME_DAY * 100:.2f}% if sold the same day. Real trades also move the price, most of all at the open.")
    if "pairs" in c["names"]:
        notes.append("Holding a short overnight needs futures, which many of these stocks don't have.")
    return out, notes


def screen(question, words, assumed, c, r, asked=0):
    out = [""]
    if question:
        out += [paint(x, "1") for x in wrap(question)] + [""]
    if c["kind"] == "refuse":
        out += ["  " + paint("CAN'T ANSWER THIS", NOTE)] + wrap(words) + ["", "  Try one of these:"]
        out += [paint(f'  ask-market "{q}"', "36") for q in NEXT[c["reason"]]] + [""]
        return finish(out)
    if r.get("last"):
        out += [paint(f"  Prices from Kite CLI, {nice(r['first'])} to {nice(r['last'])}", "36")]
    out += [paint(x, "2") for x in wrap("What I tested: " + words)]
    for a in assumed:
        out += [paint(x, "2") for x in wrap("I assumed: " + a)]
    body, notes = {"event": event, "invest": invest, "rank": rank, "compare": compare, "strategy": strategy}[c["kind"]](c, r)
    if c.get("from") and r.get("first") and (date.fromisoformat(r["first"]) - date.fromisoformat(c["from"])).days > 10:
        out += [paint(x, NOTE) for x in wrap(f"The saved prices only start on {nice(r['first'])}, so earlier dates are not in this answer.")]
    v = r["verdict"]
    out += [""]
    if v not in ("RANKED", "COMPARED", "TESTED"):
        code = GOOD if v.startswith(("HIGHER", "YES")) else BAD if v.startswith(("LOWER", "NO,")) else NOTE
        out += ["  " + paint(v, code), ""]
    out += body + [""]
    for sym, d, x in r.get("suspects", [])[:4]:
        notes.append(f"Check {sym}: it shows a {abs(x) * 100:.0f}% fall on {nice(d)}. That can be a real crash or a company split, and prices alone can't tell.")
    if asked >= 5 and c["kind"] == "event":
        notes.append(f"You've now tested {asked} patterns. Test 20 and about one will look real by luck.")
    for n in notes:
        out += [paint(x, "2") for x in wrap(n, "  · ", "    ")]
    out += [paint(x, "2") for x in wrap("Daily prices only. Not investment advice.", "  · ", "    ")]
    return finish(out + [""])


def finish(lines):
    s = "\n".join(lines)
    return s if sys.stdout.isatty() else re.sub(r"\033\[[\d;]*m", "", s)
