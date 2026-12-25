"""The test card: the only thing an AI writes. Everything here is checked by code."""
from datetime import date
from functools import lru_cache

from . import data
from .strategies import NAMES as STRATEGIES

# Union Budget days, full budgets only (the 2019 and 2024 interim budgets are left out).
EVENTS = {"budget": ["2017-02-01", "2018-02-01", "2019-07-05", "2020-02-01", "2021-02-01", "2022-02-01",
                     "2023-02-01", "2024-07-23", "2025-02-01", "2026-02-01"]}
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday"]
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december"]
REASONS = {
    "other_data": "It needs data or a rule this tool doesn't have. It only knows daily prices and a fixed set of tests.",
    "prediction": "It asks what will happen. Past prices can't answer that.",
    "advice": "It asks what you should do with your money. This tool doesn't give advice.",
    "account": "It asks about your account or an order. This tool can only read prices.",
    "unclear": "It isn't clear enough to test.",
}
MEASURES = ["recovery", "return", "volatility", "max_fall"]
# trigger: {field: (type, low, high)}
TRIGGERS = {
    "fall": {"pct": (float, 0.1, 50)}, "rise": {"pct": (float, 0.1, 50)},
    "red_days": {"n": (int, 1, 20)}, "green_days": {"n": (int, 1, 20)},
    "rsi_below": {"level": (float, 1, 99)}, "rsi_above": {"level": (float, 1, 99)},
    "cross_above": {"short": (int, 2, 400), "long": (int, 3, 500)},
    "cross_below": {"short": (int, 2, 400), "long": (int, 3, 500)},
    "new_high": {"days": (int, 2, 1000)}, "new_low": {"days": (int, 2, 1000)},
    "weekday": {"day": DAYS}, "month": {"month": MONTHS}, "event": {"name": list(EVENTS)},
}


NEXT = {
    "advice": ["which stocks gave the best returns this year?", "test RSI rotation, z-score and breakout strategies"],
    "prediction": ["what does Nifty usually do after a new 52-week high?", "is there really a December rally in Nifty?"],
    "account": ["compare Infosys, TCS and Wipro since 2022"],
    "other_data": ["what does Nifty do after a new 52-week high?", "test pairs trading, gap and close-to-open strategies", "what does TCS do after falling 5% in a day?"],
    "unclear": ["if I'd put 5000 in Nifty every time it fell 2%, would I beat a monthly SIP?",
                "test RSI rotation, pairs trading and z-score strategies", "which stocks recovered fastest after the 2020 crash?"],
}


class CardError(Exception):
    pass


@lru_cache(maxsize=1)
def names():
    out = {}
    for sym, m in data.members().items():
        out[sym.lower()] = sym
        name = m["name"].lower().rstrip(".")
        out[name] = sym
        for end in (" limited", " ltd"):
            if name.endswith(end):
                out[name.removesuffix(end)] = sym
    for word, sym in {"nifty": data.INDEX, "nifty 50": data.INDEX, "nifty50": data.INDEX, "bank nifty": "NIFTY BANK",
                      "banknifty": "NIFTY BANK", "nifty bank": "NIFTY BANK", "niftybees": "NIFTYBEES",
                      "goldbees": "GOLDBEES", "gold": "GOLDBEES"}.items():
        out[word] = sym
    return out


def symbol(x):
    if not isinstance(x, str) or not x.strip():
        raise CardError("a symbol must be text")
    key = " ".join(x.lower().replace("nse:", "").split())
    if key in names():
        return names()[key]
    close = sorted({s for n, s in names().items() if key in n})
    hint = f" Did you mean {', '.join(close[:5])}?" if close else ""
    raise CardError(f"no prices for {x!r}.{hint}")


def one_of(x, allowed):
    return isinstance(x, str) and x in allowed


def assumed(raw):
    """The AI's own notes, as a short list of text whatever shape it sent."""
    notes = raw.get("assumed") if isinstance(raw, dict) else None
    notes = [notes] if isinstance(notes, str) else notes if isinstance(notes, list) else []
    return [x.strip()[:200] for x in notes if isinstance(x, str) and x.strip()][:3]


def number(field, x, kind, low, high):
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not abs(x) < 1e15 or (kind is int and x != int(x)):
        raise CardError(f"{field} must be a {'whole ' if kind is int else ''}number")
    if not low <= x <= high:
        raise CardError(f"{field} must be between {low} and {high}")
    return kind(x)


def day(field, x):
    if x is None:
        return None
    try:
        return date.fromisoformat(x).isoformat()
    except (TypeError, ValueError):
        raise CardError(f"{field} must be a date like 2020-01-31")


def trigger(w):
    if not isinstance(w, dict) or not one_of(w.get("type"), TRIGGERS):
        raise CardError(f"when.type must be one of: {', '.join(TRIGGERS)}")
    spec = TRIGGERS[w["type"]]
    if extra := set(w) - set(spec) - {"type"}:
        raise CardError(f"{w['type']} does not use: {', '.join(sorted(extra))}")
    out = {"type": w["type"]}
    for field, rule in spec.items():
        if field not in w:
            raise CardError(f"{w['type']} needs {field}")
        if isinstance(rule, list):
            if str(w[field]).lower() not in rule:
                raise CardError(f"{field} must be one of: {', '.join(rule)}")
            out[field] = str(w[field]).lower()
        else:
            out[field] = number(field, w[field], *rule)
    if "short" in out and out["short"] >= out["long"]:
        raise CardError("short must be smaller than long")
    return out


FIELDS = {"event": {"symbol", "signal", "when", "hold"}, "invest": {"symbol", "signal", "when", "amount"},
          "rank": {"measure", "order", "top", "industry", "min_fall"}, "compare": {"symbols"},
          "strategy": {"names", "symbol", "cant"}, "refuse": {"reason"}}


def check(card):
    """Return the card with every default filled in, or raise CardError."""
    if not isinstance(card, dict) or not one_of(card.get("kind"), FIELDS):
        raise CardError(f"kind must be one of: {', '.join(FIELDS)}")
    kind = card["kind"]
    shared = {"kind", "assumed"} | (set() if kind == "refuse" else {"from", "to"})
    if extra := set(card) - FIELDS[kind] - shared:
        raise CardError(f"a {kind} card does not use: {', '.join(sorted(extra))}")
    if kind == "refuse":
        if not one_of(card.get("reason"), REASONS):
            raise CardError(f"reason must be one of: {', '.join(REASONS)}")
        return {"kind": kind, "reason": card["reason"]}
    out = {"kind": kind, "from": day("from", card.get("from")), "to": day("to", card.get("to"))}
    if out["from"] and out["to"] and out["from"] >= out["to"]:
        raise CardError("from must be before to")
    if kind in ("event", "invest"):
        out["symbol"] = symbol(card.get("symbol"))
        out["signal"] = symbol(card.get("signal") or card.get("symbol"))
        out["when"] = trigger(card.get("when"))
        if kind == "event":
            whole = out["when"]["type"] == "month"
            if whole and card.get("hold") is not None:
                raise CardError("a month card measures the whole month, so leave out hold")
            default = 1 if out["when"]["type"] == "weekday" else 5
            out["hold"] = None if whole else number("hold", card.get("hold", default), int, 1, 500)
        else:
            out["amount"] = number("amount", card.get("amount", 5000), float, 1, 1e9)
    elif kind == "strategy":
        picked = card.get("names")
        if not isinstance(picked, list) or not picked or any(not one_of(n, STRATEGIES) for n in picked):
            raise CardError(f"names must list some of: {', '.join(STRATEGIES)}")
        out["names"] = [n for n in STRATEGIES if n in picked]
        out["symbol"] = symbol(card["symbol"]) if card.get("symbol") else None
        if out["symbol"] and {"pairs", "rsi_rotation"} & set(picked):
            raise CardError("pairs and rsi_rotation need many stocks, so leave out symbol")
        cant = card.get("cant") or []
        if not isinstance(cant, list) or any(not isinstance(x, str) or len(x) > 60 for x in cant):
            raise CardError("cant must list short names")
        out["cant"] = sorted(" ".join(x.split()) for x in cant)[:10]
    elif kind == "compare":
        syms = card.get("symbols")
        if not isinstance(syms, list) or not 2 <= len(syms) <= 10:
            raise CardError("symbols must list 2 to 10 names")
        out["symbols"] = sorted({symbol(s) for s in syms})
        if len(out["symbols"]) < 2:
            raise CardError("symbols must be different")
    else:
        if card.get("measure") not in MEASURES:
            raise CardError(f"measure must be one of: {', '.join(MEASURES)}")
        out["measure"] = card["measure"]
        out["order"] = card.get("order", "lowest" if card["measure"] == "recovery" else "highest")
        if out["order"] not in ("highest", "lowest"):
            raise CardError("order must be highest or lowest")
        out["top"] = number("top", card.get("top", 10), int, 1, 50)
        groups = {m["industry"].lower(): m["industry"] for m in data.members().values()}
        ind = card.get("industry")
        if ind is not None and str(ind).lower() not in groups:
            raise CardError(f"industry must be one of: {', '.join(sorted(groups.values()))}")
        out["industry"] = groups[ind.lower()] if ind else None
        if out["measure"] == "recovery":
            if not (out["from"] and out["to"]):
                raise CardError("recovery needs from and to around the crash")
            out["min_fall"] = number("min_fall", card.get("min_fall", 20), float, 0, 95)
        elif "min_fall" in card:
            raise CardError("only recovery uses min_fall")
    return out


def num(x):
    return f"{x:g}"


def when_words(w):
    t = w["type"]
    return {
        "fall": lambda: f"it falls {num(w['pct'])}% or more in a day",
        "rise": lambda: f"it rises {num(w['pct'])}% or more in a day",
        "red_days": lambda: f"it closes lower {w['n']} days in a row",
        "green_days": lambda: f"it closes higher {w['n']} days in a row",
        "rsi_below": lambda: f"its 14-day RSI drops below {num(w['level'])}",
        "rsi_above": lambda: f"its 14-day RSI rises above {num(w['level'])}",
        "cross_above": lambda: f"its {w['short']}-day average crosses above its {w['long']}-day average",
        "cross_below": lambda: f"its {w['short']}-day average crosses below its {w['long']}-day average",
        "new_high": lambda: f"it closes at a new {w['days']}-day high",
        "new_low": lambda: f"it closes at a new {w['days']}-day low",
        "weekday": lambda: f"every {w['day'].title()}",
        "month": lambda: f"every {w['month'].title()}",
        "event": lambda: "Budget day",
    }[t]()


def words(c):
    """The card in plain English, so a person can spot a misunderstanding."""
    span = f"from {c['from'] or 'the start of the data'} to {c['to'] or 'the latest close'}" if c["kind"] != "refuse" else ""
    if c["kind"] == "refuse":
        return REASONS[c["reason"]]
    if c["kind"] in ("event", "invest"):
        w = when_words(c["when"])
        if c["signal"] != c["symbol"]:
            w = w.replace("it ", f"{c['signal']} ", 1).replace("its ", f"{c['signal']}'s ", 1)
        if c["kind"] == "invest":
            lead = "on" if c["when"]["type"] in ("weekday", "month", "event") else "the day after"
            return f"Buy ₹{c['amount']:,.0f} of {c['symbol']} {lead} {w}, {span}. Compare with the same total invested monthly."
        if c["when"]["type"] == "month":
            return f"How {c['symbol']} did in {w}, {span}. Compare with its other months."
        n = f"{c['hold']} trading day{'s' if c['hold'] > 1 else ''}"
        if c["when"]["type"] == "weekday":
            return f"How {c['symbol']} did over {n} starting {w}, {span}. Compare with any {n}."
        return f"How {c['symbol']} did in the {n} after {w}, {span}. Compare with any {n}."
    if c["kind"] == "strategy":
        n = len(c["names"])
        return f"{n} strateg{'ies' if n > 1 else 'y'} on {c['symbol'] or 'the stocks in today' + chr(39) + 's Nifty 500'}, {span}. Compare with just holding."
    if c["kind"] == "compare":
        return f"Compare {', '.join(c['symbols'])} {span}: return, swings and biggest fall."
    group = f"{c['industry']} stocks in the Nifty 500" if c["industry"] else "Nifty 500 stocks"
    extra = f", only those that fell {num(c['min_fall'])}% or more" if c["measure"] == "recovery" else ""
    low = c["order"] == "lowest"
    what = {"recovery": f"that took the {'fewest' if low else 'most'} days to climb from their low back to the high before it",
            "return": f"with the {'lowest' if low else 'highest'} total return", "volatility": f"that swung the {'least' if low else 'most'}",
            "max_fall": f"with the {'smallest' if low else 'biggest'} fall from a high"}[c["measure"]]
    one = c["top"] == 1
    lead = "The one stock among " if one else f"The {c['top']} "
    return f"{lead}{group} {what}, {span}{extra}."
