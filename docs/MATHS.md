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
- return: last allowed close over first allowed close, minus 1
- volatility: standard deviation (n-1) of daily log returns, times sqrt(252)
- max_fall: the lowest value of close over highest close so far, minus 1
- recovery: find the bar with the lowest `close / highest close so far` in the window (the low). The old high is the highest close in the window up to that bar. Recovery is the number of bars from the low to the first close at or above the old high, looking past the window's end.
