# How each number is worked out

Prices are daily bars: day, open, close. `c[i]` and `o[i]` are the close and open of bar `i`. Bars outside the card's `from` and `to` (both inclusive) can't start or end anything. Indicators may use earlier bars.

## Triggers
A trigger fires on bar `i` using closes up to `c[i]` only.
- fall / rise: `c[i]/c[i-1]-1 <= -pct%` / `>= +pct%`
- red_days / green_days n: the run of lower / higher closes ending at `i` is exactly `n` long (so it fires once per run)
- rsi_below / rsi_above: Wilder's 14-day RSI. Seed the average gain and loss with the simple mean of the first 14 changes; that gives RSI at bar 14. It fires on the first day RSI is below / above the level, not again until RSI has left that side. It never fires on bars 0 to 14.
- cross_above: with `d = SMA(short) - SMA(long)`, both defined, `d[i-1] <= 0` and `d[i] > 0`. cross_below is the mirror image.
- new_high / new_low n: `c[i]` is above / below every one of the previous `n` closes
- event: the bar's day is on the list
- weekday: bar `i+1` falls on that weekday (known in advance, so it starts from the close before)

If `signal` is another symbol, the trigger is worked out on its bars and matched to the symbol's bars by date.

## event
Go through triggers in time order. Take trigger `i` if no earlier taken trade is still open (`i >=` the previous start + hold) and `i+hold` is not after the last bar allowed. Each result is `c[i+hold]/c[i]-1`.
"Usual" is the mean of `c[i+hold]/c[i]-1` over every bar `i` from the first allowed bar, with `i+hold` allowed.

For a month: each finished calendar month's result is its last close over the previous month's last close, minus 1. Its first and last bars must both be allowed. "Usual" is the mean of all the other months.

## invest
Buy at `o[i+1]` after every trigger `i` (overlaps are fine) if bar `i+1` is allowed. The trigger bar must be allowed too. Final value is `amount * c[last]/o[i+1]`, summed, where `last` is the last allowed bar.
Monthly: the same total, split equally over the first allowed bar of every calendar month, bought at the open.

## compare and rank
The start bar is the last bar before the first allowed bar, so a year's return counts its first day, the way published returns do. If there is no earlier bar, the start bar is the first allowed bar.
- return: last allowed close over the start bar's close, minus 1
- volatility: standard deviation (n-1) of daily log returns from the start bar to the last allowed bar, times sqrt(252). Only given when at least 20 bars are allowed
- max_fall: the lowest value of close over highest close so far, minus 1, from the start bar to the last allowed bar

In a comparison, if any of the stocks has no bar before `from`, all of them start on the first day that every one of them has traded, and that day is the start bar for all. In a ranking, stocks whose first bar is after the Nifty 50's start bar are left out.
- recovery: find the bar with the lowest `close / highest close so far` in the window (the low). The old high is the highest close in the window up to that bar. Recovery is the number of bars from the low to the first close at or above the old high, looking past the window's end.

## strategy
These rules were fixed before any result was seen. They are common textbook versions, not tuned.

`days` is the Nifty 50's trading days inside the card's dates. Days on which half or fewer of the listed stocks have a price are left out (one-hour Diwali sessions). Every stock's open and close are lined up to those days, with a blank where a stock has no price. Average, standard deviation (n-1) and RSI windows use a stock's own last bars and need all of them inside the dates; a stock with a blank in the window gives no signal. The stocks are today's Nifty 500, or one symbol if the card names one.

A trade is bought at the open of day `e` and sold at the open of day `x`. Its daily returns are `c[e]/o[e]-1` on day e, `c[t]/c[t-1]-1` on the days between, and `o[x]/c[x-1]-1` on day x. If a price needed for a day is blank, that day's return is 0. A trade still open at the end is valued at the last close and not sold.

**Portfolio.** On each day, every trade active that day (e to x inclusive) gets weight `1/max(S, number active)`, with S = 10 for stocks and 1 for a single symbol. The rest is cash earning nothing. The day's return is the weighted sum. Cost is half the round-trip cost times the weight, charged on day e and again on day x. Round trip: 0.25% for anything held overnight, 0.10% for same-day trades. "Before costs" is the same with no cost.

- **zscore**: `z = (c - mean20) / sd20`, both over the last 20 closes including today. If no trade is open in that stock and z <= -2 at a close, buy at the next open. Sell at the next open after the first close (from day e onward) with z >= 0, or after the 20th close counting day e as the 1st.
- **squeeze**: band width = `4 * sd20 / mean20`. A squeeze day is one whose width is the lowest of the last 120 widths including today. If no trade is open, any of the last 5 days including today was a squeeze day, and `c > mean20 + 2 * sd20`, buy at the next open. Sell at the next open after the first close (from day e onward) with `c < mean20`.
- **gap**: if a day's open is at least 2% above the previous close, buy at that open and sell at that same close. One day, return `c/o-1`. Weight as above, whole round trip charged that day.
- **overnight**: buy every close, sell at the next open: return `o[t]/c[t-1]-1` on day t for every stock with both prices, equal weights `1/number of stocks that day` (no minimum of 10), whole round trip charged each day.
- **rsi_rotation**: at the last close of each month, rank the stocks by 14-day Wilder RSI (as above, seeded at the first bar inside the dates) and hold the top 10 from the next open to the open after the next month's last close. Ties: alphabetical. Every month all 10 are sold and bought again at full cost.
- **pairs**: at the last close of each June and December with at least 252 days before it, take the stocks with no blanks in the last 252 days. Within each industry, divide each stock's closes by its first close of the window. A pair's distance is the sum of squared differences. Keep the 10 pairs with the smallest distance over all industries (ties: alphabetical). `sd` is the standard deviation (n-1) of the difference in the window. Trade them until the next June or December last close. Keep dividing by the same first closes. When no trade is open in the pair and the difference is beyond 2 sd at a close, at the next open buy the lower stock and short the higher one. Close both at the next open after the difference has reached or crossed zero, or after the period's last close. The pair is one trade: its daily return is the long's return minus the short's, and its cost is twice the round trip. No new trade is opened on the period's last close.

**Holding instead**: every stock with a close on both days, equal weights each day, no cost.

**Metrics**: per year = `(product of (1 + daily return)) ^ (252 / number of days) - 1`, over the days after the first. Worst fall is the lowest total over highest total so far, minus 1, starting from 1. Sharpe = mean / sd (n-1) of daily returns times sqrt(252). Winners = share of closed trades whose own compounded return after its round-trip cost is above 0.

**Hindsight check.** If a strategy beats holding after costs in both halves of the period, it is run again on only the stocks with prices on each of the first 5 days, against holding those. It counts as beating holding only if it wins there too. (Added after RSI rotation won on all 500 stocks: on the older ones it did no better than 300 sets of random monthly picks.)
