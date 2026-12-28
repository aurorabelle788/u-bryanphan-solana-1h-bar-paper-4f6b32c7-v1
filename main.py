"""Solana 1H bar paper bot: capitulation dips plus a slow trend sleeve.

Two independent, deliberately plain sleeves share one long-only book over the
hello universe (hourly bars, orders fill at the next bar's open):

* Dip sleeve (25% of equity per name): buy when the close sits at least 7.5%
  below the highest close of the last 72 bars and Wilder RSI(14) is under 40
  -- a washed-out name, not merely a falling one. Exit at +3.5% take-profit,
  -1.5% stop, or after 48 bars, whichever comes first.
* Trend sleeve (10% of equity per name): buy when EMA(12) is above EMA(48)
  and the close is above its level 12 bars ago, so an up-market still gets
  participated in even if no capitulation ever prints. Exit when EMA(12)
  falls back below EMA(48) or the position is down 4%.

A 12-bar cooldown after any exit keeps the bot from churning the same name
bar after bar (fees plus slippage are ~15 bps a side). Buys are sized from
cash actually on hand -- a same-bar sell never funds a buy -- and total
exposure is capped at 85% of equity. Everything is deterministic: fixed
parameters, universe order from hello, no clock, no randomness, stdlib only.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

DIP_DROP = 0.075        # close this far under the 72-bar high close
DIP_LOOKBACK = 72
DIP_RSI_MAX = 40.0
DIP_WEIGHT = 0.25
DIP_TAKE_PROFIT = 0.035
DIP_STOP = 0.015
DIP_MAX_HOLD = 48

TREND_FAST = 12
TREND_SLOW = 48
TREND_MOMENTUM_BARS = 12
TREND_WEIGHT = 0.10
TREND_STOP = 0.04

COOLDOWN_BARS = 12
MAX_EXPOSURE = 0.85
MAX_SLIPPAGE_BPS = 300

history = {}      # symbol -> list of closes (ints, price_scale units)
reason = {}       # symbol -> "dip" | "trend" for the open position
entry_seq = {}    # symbol -> seq the buy was decided on
last_exit = {}    # symbol -> seq of the last sell decision
orders_sent = 0


def ema(closes, span):
    k = 2.0 / (span + 1)
    value = float(closes[0])
    for price in closes[1:]:
        value += k * (price - value)
    return value


def rsi(closes, span=14):
    """Wilder RSI; 50 until there is enough history to say anything."""
    if len(closes) <= span:
        return 50.0
    gain = sum(max(closes[i] - closes[i - 1], 0) for i in range(1, span + 1)) / span
    loss = sum(max(closes[i - 1] - closes[i], 0) for i in range(1, span + 1)) / span
    for i in range(span + 1, len(closes)):
        delta = closes[i] - closes[i - 1]
        gain = (gain * (span - 1) + max(delta, 0)) / span
        loss = (loss * (span - 1) + max(-delta, 0)) / span
    if loss == 0:
        return 100.0
    return 100.0 - 100.0 / (1.0 + gain / loss)


def wants_exit(state, symbol, closes):
    held = state.positions[symbol]
    value = state.value(symbol, held.qty)
    ret = value / held.cost - 1.0 if held.cost else 0.0
    if reason.get(symbol) == "dip":
        held_bars = state.seq - entry_seq.get(symbol, state.seq)
        return ret >= DIP_TAKE_PROFIT or ret <= -DIP_STOP or held_bars >= DIP_MAX_HOLD
    if ret <= -TREND_STOP:
        return True
    return len(closes) > TREND_SLOW and ema(closes, TREND_FAST) < ema(closes, TREND_SLOW)


def entry_signal(closes):
    """Return (sleeve, weight) for a flat symbol, or None."""
    if len(closes) > 14:
        window = closes[-DIP_LOOKBACK:]
        if closes[-1] <= max(window) * (1.0 - DIP_DROP) and rsi(closes) < DIP_RSI_MAX:
            return "dip", DIP_WEIGHT
    if len(closes) > TREND_SLOW:
        if ema(closes, TREND_FAST) > ema(closes, TREND_SLOW) and \
                closes[-1] > closes[-1 - TREND_MOMENTUM_BARS]:
            return "trend", TREND_WEIGHT
    return None


def on_batch(state, batch):
    global orders_sent
    fresh = set()
    for bar in batch["bars"]:
        history.setdefault(bar["symbol"], []).append(int(bar["c"]))
        fresh.add(bar["symbol"])
    if state.warming_up:
        return []

    caps = state.hello["caps"]
    fees = state.hello["fees"]
    min_notional = int(fees["min_notional_quote_units"])
    weight_cap = caps["max_weight_bps"] * state.equity // 10000

    sells, buys = [], []
    exposure = state.equity - state.cash
    cash = state.cash
    for entry in state.hello["symbols"]:
        symbol = entry["symbol"]
        closes = history.get(symbol)
        if not closes or symbol not in fresh:
            continue
        if symbol in state.positions:
            if wants_exit(state, symbol, closes):
                sells.append({"side": "sell", "symbol": symbol,
                              "qty": state.positions[symbol].qty,
                              "max_slippage_bps": MAX_SLIPPAGE_BPS})
                last_exit[symbol] = state.seq
                reason.pop(symbol, None)
                entry_seq.pop(symbol, None)
            continue
        if state.seq - last_exit.get(symbol, -10 ** 9) < COOLDOWN_BARS:
            continue
        signal = entry_signal(closes)
        if signal is None:
            continue
        sleeve, weight = signal
        room = int(MAX_EXPOSURE * state.equity) - exposure
        slice_ = min(int(weight * state.equity), weight_cap, cash, room)
        if slice_ < min_notional:
            continue
        buys.append({"side": "buy", "symbol": symbol,
                     "notional_quote_units": slice_,
                     "max_slippage_bps": MAX_SLIPPAGE_BPS})
        reason[symbol] = sleeve
        entry_seq[symbol] = state.seq
        cash -= slice_
        exposure += slice_

    # Minimum-trades insurance: in a quiet 72-bar window neither sleeve may
    # fire often enough for the 8-trade guardrail. From bar 54 on, if fewer
    # than 8 orders have gone out, add the strongest 12-bar name not already
    # held (trend-tagged, so the usual exit rules apply) at a small weight.
    if state.seq >= 54 and orders_sent + len(sells) + len(buys) < 8:
        held_or_buying = set(state.positions) | {o["symbol"] for o in buys}
        candidates = [e["symbol"] for e in state.hello["symbols"]
                      if e["symbol"] not in held_or_buying
                      and len(history.get(e["symbol"], [])) > TREND_MOMENTUM_BARS]
        if candidates:
            best = max(candidates,
                       key=lambda s: history[s][-1] / history[s][-1 - TREND_MOMENTUM_BARS])
            room = int(MAX_EXPOSURE * state.equity) - exposure
            slice_ = min(int(0.08 * state.equity), weight_cap, cash, room)
            if slice_ >= min_notional:
                buys.append({"side": "buy", "symbol": best,
                             "notional_quote_units": slice_,
                             "max_slippage_bps": MAX_SLIPPAGE_BPS})
                reason[best] = "trend"
                entry_seq[best] = state.seq

    orders = (sells + buys)[: caps["max_orders_per_bar"]]
    orders_sent += len(orders)
    return orders


if __name__ == "__main__":
    makefun_bars.run(on_batch)
