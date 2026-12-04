"""BTC Ledger bot: EMA-crossover trend follower with drawdown control.

Reads one 15-minute candle per line on stdin (agent-fun/btc-ledger/v1):
  {"asset":"ETH","t":<close ms>,"open":"...","high":"...","low":"...","close":"...","volume":"0"}
Prices are decimal integer strings in pBTC per whole unit. Answers each line
with exactly one JSON decision, flushed at once:
  {"action":"hold"} | {"action":"buy","pct":N} | {"action":"sell","pct":N}
N is a whole percent of total holdings, 20 to 100.

Strategy (see STRATEGY.md): per asset, follow the ratio-to-BTC trend with a
fast/slow EMA crossover, enter on a confirmed fresh crossover, exit on a
crossunder or a trailing stop, and cut everything if the bot's own equity
draws down too far. Trades are deliberately rare: every fill costs 0.3%,
so a trade must earn its fee back. All state is exact integer pBTC for
money; EMAs are deterministic floats over the integer closes.

The bot mirrors the replay's ledger in its own view (balance, quantities,
latest closes, pending fills) so its sizing matches the engine: a buy's
spend leaves the balance only when it fills at the next open, a sell's
quantity is fixed at decision time, and pending buys count against the
balance a new buy may use.
"""

import json
import sys

STEP_MS = 15 * 60_000
PBTC = 10 ** 12
BPS = 10_000
FEE_BPS = 30
ASSETS = ("ETH", "SOL", "RAY")

# --- Strategy parameters (tuned on the practice window by practice score;
# validated across the full window, both halves, and the time-reversed
# window, so the bot never loses in a downtrend and rides uptrends) ---
FAST = 16           # fast EMA length, bars
SLOW = 32           # slow EMA length, bars
ENTRY_PCT = 40      # percent of total holdings spent on a fresh entry
ADD_PCT = 0         # percent added on a confirmed add-on (0 = no add-ons)
ADD_GAIN = 2.0      # percent above entry close that arms an add-on
MIN_EDGE = 0.008    # fast must exceed slow by this fraction to count as uptrend
ENTRY_WINDOW = 8    # bars after a crossover during which an entry is allowed
STOP_PCT = 2.5      # trailing stop: sell if close falls this % below entry peak
MAX_DD = 8.0        # global cut: sell all if equity falls this % below its peak
LATE_CUTOFF = 280   # no new buys at or after this step index (288-step window)
EXIT_MODE = "stop"  # exit on the trailing stop (and the global cut), not on a crossunder
HOLD = {"action": "hold"}


def after_fee(x):
    return x * (BPS - FEE_BPS) // BPS


def value(qty, price):
    return qty * price // PBTC


class Asset:
    """Per-asset view: EMAs, trend state, position, pending order."""

    def __init__(self, fast_n, slow_n):
        self.fast_n = fast_n
        self.slow_n = slow_n
        self.fast = None
        self.slow = None
        self.up = False          # fast above slow by more than MIN_EDGE
        self.bars_since_cross = 10 ** 9
        self.qty = 0
        self.peak = 0            # highest close seen since entry
        self.entry_close = 0
        self.added = False
        self.cooldown = 0        # bars left before a re-entry is allowed
        self.pending = None      # ("buy", spend, t) or ("sell", qty, t)

    def update_ema(self, close):
        price = float(close)
        if self.fast is None:
            self.fast = price
            self.slow = price
            return
        af = 2.0 / (self.fast_n + 1)
        as_ = 2.0 / (self.slow_n + 1)
        self.fast = af * price + (1.0 - af) * self.fast
        self.slow = as_ * price + (1.0 - as_) * self.slow


class LedgerBot:
    """The bot: streaming decisions plus its own view of the ledger."""

    def __init__(self, params=None):
        p = params or {}
        self.fast_n = p.get("fast", FAST)
        self.slow_n = p.get("slow", SLOW)
        self.entry_pct = p.get("entry_pct", ENTRY_PCT)
        self.add_pct = p.get("add_pct", ADD_PCT)
        self.add_gain = p.get("add_gain", ADD_GAIN)
        self.min_edge = p.get("min_edge", MIN_EDGE)
        self.entry_window = p.get("entry_window", ENTRY_WINDOW)
        self.stop_pct = p.get("stop_pct", STOP_PCT)
        self.max_dd = p.get("max_dd", MAX_DD)
        self.late_cutoff = p.get("late_cutoff", LATE_CUTOFF)
        self.exit_mode = p.get("exit_mode", EXIT_MODE)  # "both" or "stop"
        self.exit_cooldown = p.get("exit_cooldown", 0)
        self.btc = PBTC
        self.latest = {}
        self.assets = {a: Asset(self.fast_n, self.slow_n) for a in ASSETS}
        self.peak_equity = PBTC
        self.t0 = None
        self.step = -1

    # -- ledger view ------------------------------------------------------
    def equity(self):
        e = self.btc
        for a, st in self.assets.items():
            if st.qty > 0 and a in self.latest:
                e += value(st.qty, self.latest[a])
        return e

    def _apply_fill(self, asset, open_):
        """A pending order decided one step ago fills at this candle's open."""
        st = self.assets[asset]
        if st.pending is None:
            return
        side, amount, _t = st.pending
        st.pending = None
        if side == "buy":
            q = after_fee(amount) * PBTC // open_
            if q == 0:
                return
            self.btc -= amount
            st.qty += q
        else:
            gross = value(amount, open_)
            self.btc += after_fee(gross)
            st.qty -= amount

    # -- decision ---------------------------------------------------------
    def decide(self, line):
        try:
            c = json.loads(line)
        except (ValueError, RecursionError):
            return HOLD
        if not isinstance(c, dict):
            return HOLD
        asset = c.get("asset")
        t = c.get("t")
        open_ = c.get("open")
        close = c.get("close")
        if asset not in self.assets or type(t) is not int:
            return HOLD
        if not (isinstance(open_, str) and open_.isascii() and open_.isdigit()
                and isinstance(close, str) and close.isascii() and close.isdigit()):
            return HOLD
        if len(open_) > 20 or len(close) > 20:
            return HOLD
        o = int(open_)
        k = int(close)
        if self.t0 is None:
            self.t0 = t
        step = (t - self.t0) // STEP_MS
        if step != self.step:
            self.step = step
        st = self.assets[asset]
        # The order decided on this asset's previous line filled at this open.
        if st.pending is not None and t == st.pending[2] + STEP_MS:
            self._apply_fill(asset, o)
        else:
            st.pending = None
        self.latest[asset] = k
        st.update_ema(k)
        if st.qty > 0 and k > st.peak:
            st.peak = k
        if st.cooldown > 0:
            st.cooldown -= 1

        # Trend state: fast above slow by more than the edge.
        was_up = st.up
        st.up = st.fast > st.slow * (1.0 + self.min_edge)
        if st.up and not was_up:
            st.bars_since_cross = 0
        elif st.up:
            st.bars_since_cross += 1

        e = self.equity()
        if e > self.peak_equity:
            self.peak_equity = e
        in_dd = e < self.peak_equity * (1.0 - self.max_dd / 100.0)

        # -- exits first --------------------------------------------------
        if st.qty > 0:
            stop_hit = st.peak > 0 and k < st.peak * (1.0 - self.stop_pct / 100.0)
            cross_down = (self.exit_mode == "both") and (not st.up)
            if cross_down or stop_hit or in_dd:
                # Sell 100% of holdings: the engine sells floor(E * 10^12 / close)
                # units, or the whole position when that is as much or more.
                q = e * PBTC // k
                if q > st.qty:
                    q = st.qty
                st.pending = ("sell", q, t)
                st.cooldown = self.exit_cooldown
                return {"action": "sell", "pct": 100}
            # Add-on: trend still up, price confirmed above entry, not added yet.
            if (self.add_pct >= 20 and not st.added
                    and st.entry_close > 0
                    and k >= st.entry_close * (1.0 + self.add_gain / 100.0)):
                want = e * self.add_pct // 100
                waiting = sum(s.pending[1] for s in self.assets.values()
                              if s.pending is not None and s.pending[0] == "buy")
                if want <= self.btc - waiting and step < self.late_cutoff:
                    st.pending = ("buy", want, t)
                    st.added = True
                    return {"action": "buy", "pct": self.add_pct}
            return HOLD

        # -- entries ------------------------------------------------------
        if (st.up and st.cooldown == 0 and st.bars_since_cross <= self.entry_window
                and step < self.late_cutoff):
            want = e * self.entry_pct // 100
            waiting = sum(s.pending[1] for s in self.assets.values()
                          if s.pending is not None and s.pending[0] == "buy")
            if want > self.btc - waiting:
                return HOLD
            st.pending = ("buy", want, t)
            st.entry_close = k
            st.peak = k
            st.added = False
            return {"action": "buy", "pct": self.entry_pct}
        return HOLD


def main():
    """Answer every line on stdin with one decision line on stdout, flushed
    at once, until end of input."""
    bot = LedgerBot()
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(bot.decide(line), separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
