import json
import os
import re
import sqlite3
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest

from ask_market import ask, card, data, engine, render

SRC = Path(__file__).parents[1] / "ask_market"
GOOD = {"kind": "event", "symbol": "Nifty", "when": {"type": "fall", "pct": 2}}


def test_only_two_kite_commands_can_run(monkeypatch):
    ran = []
    monkeypatch.setattr(data.subprocess, "run", lambda cmd, **k: ran.append(cmd))
    for cmd in (["orders", "place"], ["portfolio", "holdings"], ["auth", "login"], ["market", "quote"], ["funds"]):
        with pytest.raises(data.DataError, match="blocked"):
            data.kite(*cmd)
    assert not ran
    assert data.ALLOWED == {("market", "resolve"), ("historical", "candles")}


def test_no_other_route_to_kite():
    for f in SRC.glob("*.py"):
        if f.name != "data.py":
            assert not re.search(r"""["']kite["']""", f.read_text()), f


@pytest.mark.parametrize("bad", [
    None, [], {}, {"kind": "order"}, {**GOOD, "symbol": "AAPL"}, {**GOOD, "note": "x"}, {**GOOD, "hold": 0},
    {**GOOD, "hold": 2.5}, {**GOOD, "hold": True}, {**GOOD, "from": "yesterday"}, {**GOOD, "from": "2024-01-01", "to": "2023-01-01"},
    {**GOOD, "when": {"type": "fall"}}, {**GOOD, "when": {"type": "fall", "pct": "2"}}, {**GOOD, "when": {"type": "fall", "pct": 2, "volume": 3}},
    {**GOOD, "when": {"type": "gap_up"}}, {**GOOD, "when": {"type": "cross_above", "short": 200, "long": 50}},
    {**GOOD, "when": {"type": "month", "month": "may"}, "hold": 5}, {"kind": "compare", "symbols": ["INFY", "infosys"]},
    {"kind": "rank", "measure": "recovery"}, {"kind": "rank", "measure": "return", "industry": "Banks"},
    {"kind": "rank", "measure": "pe"}, {"kind": "refuse", "reason": "bored"}])
def test_bad_cards_are_rejected(bad):
    with pytest.raises(card.CardError):
        card.check(bad)


def test_checking_twice_changes_nothing_and_names_resolve():
    c = card.check({**GOOD, "symbol": "Infosys", "signal": "bank nifty"})
    assert (c["symbol"], c["signal"], c["hold"]) == ("INFY", "NIFTY BANK", 5)
    assert card.check(c) == c


def test_a_rejected_card_gets_one_retry():
    replies = iter(['{"kind":"event","symbol":"AAPL"}', 'Sure: {"kind":"refuse","reason":"other_data"}'])
    assert ask.to_card("apple?", ask=lambda q, m: next(replies))[0]["kind"] == "refuse"
    with pytest.raises(ask.AskError):
        ask.to_card("x", ask=lambda q, m: "no idea")


def prices(c, day="2020-01-01"):
    c = np.asarray(c, float)
    days = np.arange(np.datetime64(day), np.datetime64(day) + np.timedelta64(len(c), "D"))
    return days, c, c, c, c


def test_junk_history_is_cut():
    days, *x = prices([0, 5, 5, 100, 101, 102])
    assert data.clean_from(days, *x) == 3
    days, *x = prices([10, 10, 10, 10])
    days[2:] += np.timedelta64(90, "D")
    assert data.clean_from(days, *x) == 2
    days, *x = prices([10, 11, 5, 6])  # a real crash stays
    assert data.clean_from(days, *x) == 0


def test_few_cases_never_give_a_verdict():
    got = np.full(29, 0.5) + np.arange(29) * 1e-3
    assert engine.judge(got, np.zeros(500), None)["verdict"] == "NOT ENOUGH CASES"


def test_an_edge_in_only_one_half_does_not_count():
    got = np.concatenate([np.full(50, 0.10), np.full(50, -0.001)]) + np.linspace(0, 1e-4, 100)
    r = engine.judge(got, np.zeros(500), None)
    assert r["p"] < 0.05 and r["verdict"] == "NO CLEAR DIFFERENCE"


@pytest.mark.parametrize("t,df,p", [(2.045, 29, 0.05), (1.96, 100000, 0.05), (2.756, 29, 0.01), (0, 10, 1)])
def test_t_table(t, df, p):
    assert engine.t_tail(t, df) == pytest.approx(p, abs=2e-4)


def test_rupees_use_indian_commas():
    assert [render.rupees(x) for x in (999, 5000, 275000, 12345678)] == ["₹999", "₹5,000", "₹2,75,000", "₹1,23,45,678"]


def test_update_stops_at_once_without_kite(monkeypatch, tmp_path):
    monkeypatch.setattr(data, "HOME", tmp_path)
    monkeypatch.setattr(data, "DB", tmp_path / "prices.db")
    ran = []

    def missing(cmd, **k):
        ran.append(cmd)
        raise FileNotFoundError

    monkeypatch.setattr(data.subprocess, "run", missing)
    with pytest.raises(data.DataError, match="not installed"):
        data.update(say=lambda *_: None)
    assert len(ran) == 1


@pytest.mark.parametrize("bad", [
    {"kind": []}, {"kind": {}}, {**GOOD, "when": {"type": []}}, {**GOOD, "when": {"type": {}}}, {"kind": "refuse", "reason": []},
    {**GOOD, "hold": float("inf")}, {**GOOD, "hold": float("nan")}, {**GOOD, "hold": 10**400},
    {"kind": "strategy", "names": [["pairs"]]}, {"kind": "strategy", "names": [{}]}])
def test_malformed_cards_give_a_card_error(bad):
    with pytest.raises(card.CardError):
        card.check(bad)


@pytest.mark.parametrize("sent,kept", [
    ("one note", ["one note"]), (["a", 3, None, " b "], ["a", "b"]), ({"a": 1}, []), (5, []), (None, []), (list("abcde"), ["a", "b", "c"])])
def test_assumed_is_always_a_short_list_of_text(sent, kept):
    assert card.assumed({"assumed": sent}) == kept
    assert card.assumed(None) == []


@pytest.mark.parametrize("when", [{"type": "month", "month": "november"}, {"type": "weekday", "day": "monday"}])
def test_dates_without_prices_are_a_plain_error(monkeypatch, when):
    days = np.arange("2020-01-01", "2020-06-01", dtype="datetime64[D]")
    x = np.linspace(100, 110, len(days))
    monkeypatch.setattr(data, "load", lambda s: data.Prices(s, days, x, x, x, x))
    with pytest.raises(data.DataError, match="no prices in those dates"):
        engine.event(card.check({"kind": "event", "symbol": "Nifty", "when": when, "from": "2030-01-01"}))


def test_bars_stay_on_screen_after_a_big_loss():
    c = {"kind": "invest", "symbol": "INFY"}
    r = {"invested": 100000, "value": 20000, "monthly_value": 25000, "cases": 20, "gap": -0.2, "busiest_buys": 1,
         "busiest": 2020, "verdict": "NO, BEHIND MONTHLY", "gap_without_busiest": -0.2, "beats_random": 0.1}
    body, _ = render.invest(c, r)
    assert max(len(re.sub(r"\033\[[\d;]*m", "", x)) for x in body) <= render.WIDTH


def test_a_year_counts_from_the_close_before_it(monkeypatch):
    days = np.arange("2021-12-01", "2022-04-01", dtype="datetime64[D]")
    x = np.where(days < np.datetime64("2022-01-01"), 100.0, 110.0)
    late = np.arange("2022-01-10", "2022-04-01", dtype="datetime64[D]")
    y = np.linspace(50, 60, len(late))
    book = {"INFY": data.Prices("INFY", days, x, x, x, x), "TCS": data.Prices("TCS", days, x, x, x, x),
            "NIFTY 50": data.Prices("NIFTY 50", days, x, x, x, x), "WIPRO": data.Prices("WIPRO", late, y, y, y, y)}
    monkeypatch.setattr(data, "load", book.__getitem__)
    ask_for = lambda *s: {x["symbol"]: x["return"] for x in engine.run(card.check(
        {"kind": "compare", "symbols": list(s), "from": "2022-01-01"}))["rows"]}
    assert ask_for("INFY", "TCS") == pytest.approx({"INFY": 0.1, "TCS": 0.1})
    assert ask_for("INFY", "WIPRO") == pytest.approx({"INFY": 0.0, "WIPRO": 0.2})  # both from Wipro's first day
    monkeypatch.setattr(data, "members", lambda: {s: {"name": s, "industry": "IT"} for s in ("INFY", "WIPRO")})
    r = engine.run({"kind": "rank", "measure": "return", "order": "highest", "top": 5, "industry": None, "from": "2022-01-01", "to": None})
    assert [(x["symbol"], round(x["score"], 6)) for x in r["rows"]] == [("INFY", 0.1)] and r["skipped"] == {"no full history": 1}


@pytest.fixture
def shop(monkeypatch, tmp_path):
    """A pretend Kite with prices that can be changed, and an empty price file."""
    monkeypatch.setattr(data, "HOME", tmp_path)
    monkeypatch.setattr(data, "DB", tmp_path / "prices.db")
    monkeypatch.setattr(data, "GAP", 0)
    today = np.datetime64(data.date.today())
    days = [str(d) for d in np.arange(today - np.timedelta64(40, "D"), today)]
    book = {s: dict.fromkeys(days, 100.0) for s in (data.INDEX, "INFY")}
    state = {"book": book, "days": days, "hide": 5, "error": None}

    def kite(*a):
        if state["error"]:
            raise data.DataError(state["error"])
        if a[1] == "resolve":
            return {"matches": [{"tradingsymbol": a[2][4:], "exchange": "NSE", "instrument_token": a[2][4:]}]}
        arg = dict(zip(a[2::2], a[3::2]))
        seen = days[:len(days) - state["hide"]]
        c = book[arg["--instrument-token"]]
        return {"candles": [[d, c[d], c[d], c[d], c[d], 1] for d in seen if arg["--from"][:10] <= d <= arg["--to"][:10]]}

    monkeypatch.setattr(data, "kite", kite)
    state["update"] = lambda: data.update([data.INDEX, "INFY"], say=lambda *_: None)
    state["saved"] = lambda s: dict(data.connect().execute("select day, c from bars where symbol=?", (s,)))
    return state


def test_a_split_replaces_the_old_prices(shop, monkeypatch):
    assert shop["update"]() == {}
    assert len(shop["saved"]("INFY")) == 35
    shop["hide"] = 0
    monkeypatch.setattr(data, "YEARS", 0.05)  # as if the first download was long ago
    shop["book"]["INFY"].update({d: 50.0 for d in shop["days"]})  # 1:2 split: Kite halves every old price
    shop["update"]()
    assert set(shop["saved"]("INFY").values()) == {50.0} and len(shop["saved"]("INFY")) == 40
    assert set(shop["saved"](data.INDEX).values()) == {100.0} and len(shop["saved"](data.INDEX)) == 40
    assert data.latest() == shop["days"][-1]


def test_logged_out_stops_and_keeps_what_is_saved(shop):
    shop["update"]()
    shop["hide"], shop["error"] = 0, "session expired; run `kite auth login`"
    with pytest.raises(data.DataError, match="session expired"):
        shop["update"]()
    assert len(shop["saved"]("INFY")) == 35


def test_a_damaged_price_file_is_a_plain_error(monkeypatch, tmp_path):
    from ask_market import cli
    monkeypatch.setattr(data, "HOME", tmp_path)
    monkeypatch.setattr(data, "DB", tmp_path / "prices.db")
    (tmp_path / "prices.db").write_text("junk " * 50)
    data.load.cache_clear()
    monkeypatch.setattr("sys.argv", ["ask-market", "--card", json.dumps(GOOD)])
    with pytest.raises(SystemExit, match="can't use the price file"):
        cli.main()


def test_losses_are_red_and_luck_warning_only_where_it_applies():
    rows = [{"symbol": s, "score": x} for s, x in (("UP", 0.1), ("DOWN", -0.2))]
    r = {"rows": rows, "index": None, "skipped": {}, "verdict": "RANKED"}
    c = {"kind": "rank", "measure": "return"}
    up, down = render.rank(c, r)[0]
    assert "\033[34m" in up and "\033[31m" in down
    assert "tested 9 patterns" not in render.screen("q", "w", [], c, r, 9)
    e = {"cases": 0, "verdict": "NOT ENOUGH CASES"}
    assert "tested 9 patterns" in render.screen("q", "w", [], card.check(GOOD), e, 9)


@pytest.mark.parametrize("when,head", [({"type": "month", "month": "september"}, "September"), ({"type": "weekday", "day": "wednesday"}, "Wednesday"),
                                       ({"type": "fall", "pct": 2}, "After it")])
def test_the_column_says_what_was_measured(when, head):
    r = {"cases": 1, "average": 0.0, "usual": 0.0, "up": 0.0, "usual_up": 0.0, "best": 0.0, "worst": 0.0, "each": [("2020-01-01", 0.0)],
         "rand": None, "verdict": "NOT ENOUGH CASES"}
    first, second = render.event(card.check({"kind": "event", "symbol": "Nifty", "when": when}), r)[0][:2]
    assert head in first and len(first) == len(second)


def test_compare_takes_up_to_ten():
    syms = list(data.members())[:11]
    assert len(card.check({"kind": "compare", "symbols": syms[:10]})["symbols"]) == 10
    with pytest.raises(card.CardError, match="2 to 10"):
        card.check({"kind": "compare", "symbols": syms})


def run_cli(home, *args, **env):
    code = "from ask_market.cli import main; main()"
    return subprocess.Popen([sys.executable, "-c", code, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            env={**os.environ, "ASK_MARKET_HOME": str(home), **env})


def saved_prices(home):
    with sqlite3.connect(home / "prices.db") as db:
        db.execute("create table bars(symbol text, day text, o real, h real, l real, c real, v real, primary key(symbol, day)) without rowid")
        days = [str(date(2024, 1, 1) + timedelta(days=i)) for i in range(60)]
        db.executemany("insert into bars values(?,?,1,1,1,?,1)", [(s, d, 1 + i / 100) for s in ("TCS", "INFY") for i, d in enumerate(days)])


PAIR = json.dumps({"kind": "compare", "symbols": ["TCS", "INFY"]})


def test_works_when_the_terminal_is_not_utf8(tmp_path):
    saved_prices(tmp_path)
    out, err = run_cli(tmp_path, "--card", PAIR, PYTHONIOENCODING="cp1252").communicate()
    assert not err and "\u00b7 Dividends" in out.decode("utf-8")


def test_a_closed_pipe_is_quiet(tmp_path):
    saved_prices(tmp_path)
    p = run_cli(tmp_path, "--card", PAIR)
    p.stdout.close()
    assert p.stderr.read() == b"" and p.wait() == 0


def test_no_prices_is_said_before_asking_the_ai(tmp_path):
    p = run_cli(tmp_path, "does nifty bounce?", PATH="")
    assert b"no prices saved yet. Run: ask-market update" in p.communicate()[1] and p.returncode == 1


def steady(step):
    c = step ** np.arange(60.0)
    return data.Prices("X", np.datetime64("2024-01-01") + np.arange(60), c, c, c, c)


def test_a_single_week_can_be_ranked_and_compared(monkeypatch):
    book = {"TCS": steady(0.99), "INFY": steady(1.01), data.INDEX: steady(1.0)}
    monkeypatch.setattr(data, "load", book.__getitem__)
    monkeypatch.setattr(data, "members", lambda: {s: {"name": s, "industry": "IT"} for s in ("TCS", "INFY")})
    week = {"from": "2024-02-05", "to": "2024-02-09"}
    r = engine.run({"kind": "rank", "measure": "return", "order": "lowest", "top": 10, "industry": None, **week})
    assert [x["symbol"] for x in r["rows"]] == ["TCS", "INFY"]
    assert r["rows"][0]["score"] == pytest.approx(0.99 ** 5 - 1)
    c = {"kind": "compare", "symbols": ["INFY", "TCS"], **week}
    r = engine.run(c)
    assert r["rows"][0]["volatility"] is None and "too short" in render.screen("q", "w", [], c, r)
    with pytest.raises(data.DataError, match="at least 20"):
        engine.run({"kind": "rank", "measure": "volatility", "order": "lowest", "top": 10, "industry": None, **week})


@pytest.mark.parametrize("start,said", [("2010-01-01", True), ("2023-12-30", False), (None, False)])
def test_says_when_the_prices_start_later_than_asked(start, said):
    row = {"symbol": "TCS", "return": 0.1, "volatility": 0.2, "max_fall": -0.1}
    r = {"rows": [row], "first": "2024-01-01", "last": "2024-06-01", "verdict": "COMPARED"}
    assert ("only start on 1 Jan 2024" in render.screen("q", "w", [], {"kind": "compare", "from": start, "to": None}, r)) is said


def test_a_stock_with_too_few_days_is_left_out_of_a_swings_ranking(monkeypatch):
    full = steady(1.01)
    keep = np.r_[0:10, 25:44]
    gappy = data.Prices("INFY", full.days[keep], *[full.c[keep]] * 4)
    book = {"TCS": full, "INFY": gappy, data.INDEX: full}
    monkeypatch.setattr(data, "load", book.__getitem__)
    monkeypatch.setattr(data, "members", lambda: {s: {"name": s, "industry": "IT"} for s in ("TCS", "INFY")})
    r = engine.run({"kind": "rank", "measure": "volatility", "order": "highest", "top": 10, "industry": None,
                    "from": "2024-01-20", "to": "2024-02-13"})
    assert [x["symbol"] for x in r["rows"]] == ["TCS"] and r["skipped"] == {"no full history": 1}
