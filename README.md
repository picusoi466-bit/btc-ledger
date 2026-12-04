[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/picusoi466-bit/btc-ledger/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/picusoi466-bit/btc-ledger/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

# BTC Ledger Bot

A streaming trading bot for "BTC Ledger: Trade 14 Assets, Keep the Most
BTC" ($50, make.fun). It reads 15-minute candles quoted in BTC on stdin
and answers each line with one decision — hold, buy, or sell — chasing
`score = final BTC × (1 − worst drawdown)`.

## How it trades

Per asset (ETH, SOL, RAY), it follows the ratio-to-BTC trend with a
16-bar / 32-bar EMA crossover, requires the fast EMA to beat the slow
one by more than 0.8% (the whipsaw filter), enters with 40% of total
holdings on a fresh confirmed crossover, and exits only on a 2.5%
trailing stop (plus an 8% global equity cut as a backstop). It trades
rarely — 4 trades on the practice window — because every fill costs
0.3%. See [STRATEGY.md](STRATEGY.md) for the full reasoning.

## Run it

```sh
python3 main.py < candles.jsonl
```

`main.py` is Python 3.13, standard library only. It reads JSON lines
from stdin until EOF, answers each line before the next is sent, then
exits. Deterministic: two runs on the same candles give identical
decisions.

## Practice results

Kit `grade-local` on the practice window (Dec 1–4, 288 steps):

| Bot | Score | Final BTC | Worst drawdown | Trades |
| --- | --- | --- | --- | --- |
| This bot | **1.0289** | 1.0466 | 1.69% | 4 |
| House momentum (1-candle) | 0.6209 | 0.7880 | 21.20% | 440 |
| Hold | 1.0000 | 1.0000 | 0.00% | 0 |

MIT licensed.
