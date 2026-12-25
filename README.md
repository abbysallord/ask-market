# Ask the market

Ask a question about Indian stocks in plain words. Get an answer worked out from real prices, with the reasons not to trust it too much.

It uses [Kite CLI](https://github.com/zerodha/kite-cli) for prices and Claude to read the question. It is not made by or linked to Zerodha.

[See it answer five real questions](https://abbysallord.github.io/ask-market/)

![Six strategies tested on ten years of prices: none of them beat just holding](docs/screenshot.png)

It knows six well-known strategies, with fixed textbook rules, and it checks a winner again on only the older stocks to catch hindsight.

You can ask simpler things too:

```
$ ask-market "If I'd put 5000 in Nifty every time it fell 2%, would I beat a monthly SIP?"

  AHEAD, BUT ONLY BECAUSE OF 2020

  Money put in         ₹2,75,000
  Your rule            ₹5,84,619
  Monthly instead      ₹5,08,566

  55 buys. Your rule ended 15.0% ahead.
  24 of them were in 2020. Leave 2020 out and it ends 8.2% behind.
```

More to try:

```
ask-market "what does TCS do after falling 5% in a day?"
ask-market "which stocks recovered fastest after the 2020 crash?"
ask-market "compare Infosys, TCS and Wipro since 2022"
```

## Set up

You need [Kite CLI](https://github.com/zerodha/kite-cli) logged in to your own Zerodha account, [Claude Code](https://claude.com/claude-code), and [uv](https://docs.astral.sh/uv/).

```
git clone https://github.com/abbysallord/ask-market
cd ask-market
uv tool install .
ask-market update     # downloads 10 years of daily prices, about 6 minutes the first time
ask-market "does nifty bounce after 3 red days in a row?"
```

To use it inside Claude Code, copy `skill/` to `~/.claude/skills/ask-market`.

## How it works

1. Claude turns your question into a small test card: which stock, when, what to measure. It sees only your question, never the prices, and does no maths.
2. Code checks the card. If the card can't hold your question, it says so instead of guessing.
3. Fixed code runs the card on prices stored on your computer and writes the answer. You see what was tested in plain words, so you can spot a misunderstanding.

It can only read prices. The only two Kite commands it can run are `market resolve` and `historical candles`. It has no code for orders, holdings or funds.

## How well does it work?

Measured on 24 December 2026.

| Check | Result |
|---|---|
| Right card, 40 hidden questions run once | 39 of 40 |
| Right card, 14 strategy questions added later | 14 of 14 |
| Bad questions refused (same 40) | 13 of 13, with no good question refused |
| Maths against a second version written by Grok | 582 random cases, all equal |
| Strategies against a second version by Grok | 96 random markets, all equal |
| "Finds" a pattern in fake markets that have none | 3.0% of 4,786 |
| Finds a planted +1% pattern | 54 of 60 |
| Finds a planted +0.5% pattern | 28 of 60 |

What these don't show: 40 questions is a small test, and half of all the questions were written by Grok from the same rules Claude reads, half by the Claude session that built this. Real questions will be messier. It also misses about half of small patterns, so "no clear difference" doesn't mean there is nothing there.

Run them yourself: `uv run pytest`, `uv run python evals/calibrate.py`, `uv run python evals/understand.py hidden`. The exact rules are in [docs/MATHS.md](docs/MATHS.md).

## Limits

- Today's Nifty 500 leaves out companies that failed or dropped out, so stock results look better than they were.
- Daily prices only. No news, company results, volume or dividends. Strategy tests include assumed trading costs; the other answers leave costs out.
- Splits of a company into two can look like a crash. Big one-day falls are flagged, but prices alone can't settle it.
- "After it happened" is measured from that day's close, which you couldn't always have bought at.
- Union Budget days are the only events it knows.
- Not investment advice.

## License

[MIT](LICENSE)
