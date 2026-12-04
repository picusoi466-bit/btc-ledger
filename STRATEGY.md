# BTC Ledger — Strategy

## Goal

Maximise `score = final BTC × (1 − worst drawdown)`. The score punishes
drawdown exactly as much as it rewards upside, so this bot is built to
**never lose in a downtrend** and to ride confirmed uptrends with a
trailing stop. It trades rarely: every fill costs 0.3%, so a trade must
earn its fee back.

## The signal

Each asset (ETH, SOL, RAY) is quoted in BTC (the ratio of its USDC price
to BTC's USDC price). The bot follows the ratio's trend with two EMAs:

- Fast EMA, 16 bars (4 hours); slow EMA, 32 bars (8 hours).
- Uptrend = fast EMA above slow EMA by more than 0.8% (`MIN_EDGE`).
  The edge requirement is the main whipsaw filter: a crossover that is
  barely above the slow average is usually noise, and entering on it
  churns fees.

## Entry

When an uptrend starts (fast crosses above slow by the edge) the bot may
enter during the next 8 bars (`ENTRY_WINDOW`), spending 40% of total
holdings (`ENTRY_PCT`). It enters at most one position per asset, and it
never buys after step 280 of the 288-step window (a buy that late fills
one bar before the forced closing sale and cannot earn its fee back).

## Exit

- **Trailing stop (2.5%)**: once in a position, the bot tracks the
  highest close since entry. If the close falls more than 2.5% below
  that peak, it sells 100% of the position.
- **Global cut (8%)**: if the bot's own equity falls more than 8%
  below its peak, it sells every position. This is a backstop for a
  sharp correlated crash; it did not trigger on the practice window.
- The bot deliberately does **not** exit on an EMA crossunder: in a
  real uptrend the fast EMA dips below the slow one on pullbacks, and
  selling there locks in the dip and pays a fee to re-enter.

## What it does not do

- It never trades on a single candle's direction (the house momentum
  baseline does, and it pays 0.23 BTC in fees on the practice window
  for a score of 0.62).
- It never uses volume (always "0" in this data), high/low (information
  only), wall-clock time, or unseeded randomness. Every decision is a
  deterministic function of the closes seen so far, so two runs agree
  exactly.
- It never stays in a position it cannot justify: if no asset shows a
  confirmed uptrend, it holds BTC and scores 1.0.

## Ledger tracking

The bot mirrors the replay's ledger in its own view (BTC balance,
quantities, latest closes, pending fills) so its sizing matches the
engine: a buy's spend leaves the balance only when it fills at the next
open, a sell's quantity is fixed at decision time, pending buys count
against the balance a new buy may use, and a sell that asks for more
than the position sells the whole position.

## Practice results (kit grade-local, process driver, 288 steps Dec 1–4)

| Bot | Score | Final BTC | Worst drawdown | Trades |
| --- | --- | --- | --- | --- |
| This bot | **1.0289** | 1.0466 | 1.69% | 4 |
| Buy & hold 33% × 3 | 1.0544 | 1.0809 | 2.45% | 3 |
| House momentum (1-candle) | 0.6209 | 0.7880 | 21.20% | 440 |
| Hold (no trades) | 1.0000 | 1.0000 | 0.00% | 0 |

Buy & hold wins the practice window because the window trends up the
whole way — but on the same candles run backwards (a downtrend with the
same volatility) buy & hold scores 0.82 while this bot scores 1.0000:
it makes no trades at all and keeps its BTC. The bot trades the
uptrend for a smaller gain in exchange for never losing in a downtrend,
which is the better expectation over an unknown 3-day window.
