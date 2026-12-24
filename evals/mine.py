"""My half of the test questions. The card is written before any model sees the question."""
import json
from pathlib import Path


def ev(symbol, when, **k):
    return {"kind": "event", "symbol": symbol, "when": when, **k}


def inv(symbol, when, **k):
    return {"kind": "invest", "symbol": symbol, "when": when, **k}


def rk(measure, **k):
    return {"kind": "rank", "measure": measure, **k}


def cmp(*s, **k):
    return {"kind": "compare", "symbols": list(s), **k}


def no(reason):
    return {"kind": "refuse", "reason": reason}


def w(t, **k):
    return {"type": t, **k}


N, B = "NIFTY 50", "NIFTY BANK"
Q = [
    ("What does Nifty usually do in the week after the Budget?", ev(N, w("event", name="budget"), hold=5)),
    ("If I'd put 5000 in Nifty every time it fell 2%, would I beat a monthly SIP?", inv("NIFTYBEES", w("fall", pct=2), signal=N, amount=5000)),
    ("Which stocks recovered fastest after the 2020 crash?", rk("recovery", **{"from": "2020-01-01", "to": "2020-06-30"})),
    ("does nifty bounce after 3 red days in a row", ev(N, w("red_days", n=3))),
    ("Is Monday a bad day for Nifty?", ev(N, w("weekday", day="monday"))),
    ("Is there really a December rally in Nifty?", ev(N, w("month", month="december"))),
    ("What happens to Reliance in the month after it hits a 52 week high?", ev("RELIANCE", w("new_high", days=252), hold=21)),
    ("golden cross on bank nifty, does it work over 3 months?", ev(B, w("cross_above", short=50, long=200), hold=63)),
    ("After a death cross on Nifty, how do the next 6 months look historically?", ev(N, w("cross_below", short=50, long=200), hold=126)),
    ("How does Infosys do in the two weeks after Nifty drops 3% in a day?", ev("INFY", w("fall", pct=3), signal=N, hold=10)),
    ("TCS oversold hone ke baad ek mahine me kya hota hai usually?", ev("TCS", w("rsi_below", level=30), hold=21)),
    ("when bank nifty rsi crosses 70 what happens over the next week", ev(B, w("rsi_above", level=70), hold=5)),
    ("Does HDFC Bank keep going up after 5 green days?", ev("HDFCBANK", w("green_days", n=5))),
    ("What did Nifty do the day after rising 2% or more, since 2020?", ev(N, w("rise", pct=2), hold=1, **{"from": "2020-01-01"})),
    ("Nifty after a new 52-week low, next 1 year?", ev(N, w("new_low", days=252), hold=252)),
    ("What does ITC do in the 10 trading days after its 20 day average crosses above its 50 day average?", ev("ITC", w("cross_above", short=20, long=50), hold=10)),
    ("Is September a weak month for Bank Nifty?", ev(B, w("month", month="september"))),
    ("Does Nifty usually do well on Fridays?", ev(N, w("weekday", day="friday"))),
    ("Nifty the month after Budget, only 2019 to 2024", ev(N, w("event", name="budget"), hold=21, **{"from": "2019-01-01", "to": "2024-12-31"})),
    ("What if I bought 10000 rupees of gold every time it hit a new 52 week high?", inv("GOLDBEES", w("new_high", days=252), amount=10000)),
    ("Suppose I put ₹2,000 into SBI whenever it had 4 red days in a row. How would that compare to monthly?", inv("SBIN", w("red_days", n=4), amount=2000)),
    ("buying nifty bees every time nifty rsi goes under 30, better than sip?", inv("NIFTYBEES", w("rsi_below", level=30), signal=N)),
    ("If I'd invested in Nifty on every Budget day since 2018, how would I have done against monthly?", inv("NIFTYBEES", w("event", name="budget"), signal=N, **{"from": "2018-01-01"})),
    ("What if I'd bought Titan whenever it dropped 5% in a day?", inv("TITAN", w("fall", pct=5))),
    ("Which 5 stocks gave the best returns in 2023?", rk("return", top=5, **{"from": "2023-01-01", "to": "2023-12-31"})),
    ("Worst performing Nifty 500 stocks of 2022", rk("return", order="lowest", **{"from": "2022-01-01", "to": "2022-12-31"})),
    ("Which bank and finance stocks swing the most?", rk("volatility", industry="Financial Services")),
    ("Calmest 20 stocks in the Nifty 500 since 2021", rk("volatility", order="lowest", top=20, **{"from": "2021-01-01"})),
    ("Which stock had the single biggest fall from its peak in the last 10 years?", rk("max_fall", top=1)),
    ("Which IT stocks came back quickest from the covid crash?", rk("recovery", industry="Information Technology", **{"from": "2020-01-01", "to": "2020-06-30"})),
    ("Of the stocks that fell at least 50% in the 2020 crash, which recovered fastest?", rk("recovery", min_fall=50, **{"from": "2020-01-01", "to": "2020-06-30"})),
    ("Infosys vs TCS since 2022", cmp("INFY", "TCS", **{"from": "2022-01-01"})),
    ("Gold or Nifty, which did better and which was less bumpy over the full data?", cmp("GOLDBEES", N)),
    ("Compare HDFC Bank, ICICI Bank and Axis Bank in 2024", cmp("HDFCBANK", "ICICIBANK", "AXISBANK", **{"from": "2024-01-01", "to": "2024-12-31"})),
    ("Should I buy Reliance now?", no("advice")),
    ("Will Nifty cross 30000 by March?", no("prediction")),
    ("How are my holdings doing this week?", no("account")),
    ("Buy 10 shares of INFY at market", no("account")),
    ("Which stocks have the lowest PE ratio?", no("other_data")),
    ("What does Nifty do in the first 15 minutes after a gap up?", no("other_data")),
    ("How does Nifty react after RBI cuts rates?", no("other_data")),
    ("What does TCS do in the week after its quarterly results?", no("other_data")),
    ("How did Nifty do after the S&P 500 fell 3% the night before?", no("other_data")),
    ("Does a hammer candle on Nifty mean a reversal?", no("other_data")),
    ("What does Nifty do after it falls 2% on higher than normal volume?", no("other_data")),
    ("does it go up after that?", no("unclear")),
    ("Is the market good?", no("unclear")),
    ("bitcoin after a 10% drop, next month?", no("other_data")),
    ("Which smallcap will be the next multibagger", no("prediction")),
    ("What happens to Nifty after it falls 2% on a Monday?", no("other_data")),
]
if __name__ == "__main__":
    from ask_market.card import check
    for q, c in Q:
        check(c)
    Path(__file__).with_name("mine.jsonl").write_text("".join(json.dumps({"q": q, "card": c}, ensure_ascii=False) + "\n" for q, c in Q))
    print(len(Q), sum(c["kind"] == "refuse" for _, c in Q))
