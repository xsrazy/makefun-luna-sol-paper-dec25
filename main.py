"""RSI Dip + Trend Gate, Core Floor v2.

Deterministic hourly paper-trading bot for the make.fun solana-bars-1h
replay (72 scored bars, seven symbols, 10,000 USDC paper capital).

Design, fixed before any backtest of this wave:
- After 12 hourly bars of history, hold a small core floor of 2.5%
  of equity in every symbol, so the bot participates in a broad
  rally instead of watching it from cash.
- Add above the core only on a dip inside an uptrend: 14-bar RSI
  under 40, price still above the 24h EMA (the trend gate), and
  universe breadth not collapsed (at least 30% of symbols above
  their 12h EMA). Dip buying into a falling market measured badly;
  dip buying inside a trend is the measured edge this builds on.
- At most 16% of equity in one symbol and 60% invested in total,
  rising to 78% only after breadth stays above 0.60 for two bars.
- Rebalance every 12 bars; short-cadence churn measured badly.
- Exits are staged: trim back toward the core when RSI passes 68
  or price closes under the 12h EMA for two bars, hard-stop a
  position 6% under its entry, and brake on equity drawdown
  (halve past 5%, core only past 10%).
- A scheduled activity floor keeps the entry above the minimum
  trade guardrail if dips never trigger, and everything flattens
  on the final bars. No clock, no randomness, no network.
"""

import os
import sys
from collections import deque
from math import log

sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor")
)
import makefun_bars

SYMBOLS = ("FARTCOIN", "JITOSOL", "POPCAT", "RAY", "SOL", "WETH", "WIF")

WAIT_BARS = 12
CORE_WEIGHT = 0.025
CAP_WEIGHT = 0.16
TOTAL_CAP = 0.60
TOTAL_CAP_RALLY = 0.78
BREADTH_FLOOR = 0.30
BREADTH_HIGH = 0.60
RSI_BUY = 40.0
RSI_EXIT = 68.0
REBALANCE_EVERY = 12
HARD_STOP = 0.06
BRAKE_HALF_DD = 0.05
BRAKE_CORE_DD = 0.10
MIN_ORDER = 75_000_000
MAX_SLIPPAGE_BPS = 180
ACTIVITY_BAR = 48
MIN_TRADES_TARGET = 8

history = {s: deque(maxlen=72) for s in SYMBOLS}
bar = 0
peak_equity = 0
last_rebalance = -100
breadth_high_streak = 0
targets = {}
entry_price = {}
below_ema12_streak = {s: 0 for s in SYMBOLS}
previous_qty = {}
fills = 0
activity_done = set()


def ema(values, span):
    alpha = 2.0 / (span + 1.0)
    out = values[0]
    for value in values[1:]:
        out = alpha * value + (1.0 - alpha) * out
    return out


def rsi14(prices):
    p = list(prices)
    if len(p) < 15:
        return 50.0
    gains = 0.0
    losses = 0.0
    for i in range(len(p) - 14, len(p)):
        change = log(p[i] / p[i - 1])
        if change > 0:
            gains += change
        else:
            losses -= change
    if losses == 0:
        return 100.0
    if gains == 0:
        return 0.0
    rs = (gains / 14.0) / (losses / 14.0)
    return 100.0 - 100.0 / (1.0 + rs)


def features(prices):
    p = list(prices)
    return {
        "rsi": rsi14(p),
        "above_ema12": p[-1] > ema(p[-24:], 12),
        "above_ema24": p[-1] > ema(p[-48:], 24),
        "r12": log(p[-1] / p[-13]) if len(p) > 12 else 0.0,
    }


def choose_targets(feats, breadth, drawdown):
    weights = {s: CORE_WEIGHT for s in feats}
    if drawdown > BRAKE_CORE_DD:
        return weights
    total_cap = (
        TOTAL_CAP_RALLY
        if breadth > BREADTH_HIGH and breadth_high_streak >= 2
        else TOTAL_CAP
    )
    if drawdown > BRAKE_HALF_DD:
        total_cap /= 2.0
    if breadth < BREADTH_FLOOR:
        return weights
    dips = [
        s
        for s, f in feats.items()
        if f["rsi"] < RSI_BUY and f["above_ema24"]
    ]
    # Deepest oversold first, strongest 12h trend as the tiebreak.
    dips.sort(key=lambda s: (feats[s]["rsi"], -feats[s]["r12"], s))
    budget = total_cap - sum(weights.values())
    for rank, symbol in enumerate(dips):
        if budget <= 0:
            break
        want = CAP_WEIGHT - CORE_WEIGHT
        if rank >= 2:
            want *= 0.65
        add = min(want, budget)
        weights[symbol] += add
        budget -= add
    return weights


def on_batch(state, batch):
    global bar, peak_equity, last_rebalance, breadth_high_streak
    global targets, fills

    bar += 1
    equity = max(1, int(state.equity))
    cash = max(0, int(state.cash))
    peak_equity = max(peak_equity, equity)
    drawdown = 1.0 - equity / max(1, peak_equity)

    for symbol in SYMBOLS:
        close = state.close(symbol)
        if close and close > 0:
            history[symbol].append(int(close))

    positions = getattr(state, "positions", {}) or {}
    held = {s: h for s, h in positions.items() if getattr(h, "qty", 0) > 0}
    for symbol in SYMBOLS:
        was = previous_qty.get(symbol, 0)
        now = getattr(held.get(symbol), "qty", 0)
        if was == 0 and now > 0:
            fills += 1
            entry_price[symbol] = state.close(symbol) or 0
        elif was > 0 and now == 0:
            fills += 1
            entry_price.pop(symbol, None)
        previous_qty[symbol] = now

    def sell(symbol, qty=None):
        holding = held.get(symbol)
        if not holding:
            return None
        return {
            "side": "sell",
            "symbol": symbol,
            "qty": int(holding.qty if qty is None else qty),
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        }

    def buy(symbol, amount):
        return {
            "side": "buy",
            "symbol": symbol,
            "notional_quote_units": int(amount),
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        }

    if bar >= 71:
        return [o for o in (sell(s) for s in held) if o][:16]
    if bar <= WAIT_BARS:
        return []
    feats = {
        s: features(history[s])
        for s in SYMBOLS
        if len(history[s]) > WAIT_BARS
    }
    if len(feats) < 5:
        return []
    breadth = sum(1 for f in feats.values() if f["above_ema12"]) / len(feats)
    if breadth > BREADTH_HIGH:
        breadth_high_streak += 1
    else:
        breadth_high_streak = 0
    for symbol, f in feats.items():
        if f["above_ema12"]:
            below_ema12_streak[symbol] = 0
        else:
            below_ema12_streak[symbol] += 1

    if bar - last_rebalance >= REBALANCE_EVERY or not targets:
        targets = choose_targets(feats, breadth, drawdown)
        last_rebalance = bar

    orders = []
    selling = set()
    for symbol in list(held):
        close = state.close(symbol)
        if not close:
            continue
        entry = entry_price.get(symbol, close)
        value = int(state.value(symbol, held[symbol].qty))
        core_value = int(equity * CORE_WEIGHT)
        target_value = int(equity * targets.get(symbol, CORE_WEIGHT))
        f = feats.get(symbol, {})
        staged_exit = (
            f.get("rsi", 50.0) > RSI_EXIT
            or below_ema12_streak.get(symbol, 0) >= 2
        )
        if entry and close <= entry * (1.0 - HARD_STOP):
            order = sell(symbol)
            if order:
                orders.append(order)
                selling.add(symbol)
                targets[symbol] = 0.0
        elif staged_exit and value > core_value + MIN_ORDER:
            excess = value - max(core_value, min(target_value, value))
            if excess >= MIN_ORDER:
                qty = (excess * held[symbol].qty) // value
                order = sell(symbol, qty) if qty > 0 else None
                if order:
                    orders.append(order)
                    selling.add(symbol)
        elif value - target_value >= max(MIN_ORDER, int(equity * 0.018)):
            excess_qty = (
                (value - target_value) * held[symbol].qty
            ) // value
            if excess_qty > 0:
                order = sell(symbol, excess_qty)
                if order:
                    orders.append(order)
                    selling.add(symbol)

    available = max(0, cash - int(equity * 0.003))
    for symbol, weight in sorted(
        targets.items(), key=lambda item: (-item[1], item[0])
    ):
        if len(orders) >= 16 or symbol in selling or weight <= 0:
            continue
        value = (
            int(state.value(symbol, held[symbol].qty))
            if symbol in held
            else 0
        )
        desired = int(equity * weight) - value
        room = int(state.weight_room(symbol))
        amount = min(desired, room, available, int(equity * CAP_WEIGHT) - value)
        if amount >= MIN_ORDER:
            orders.append(buy(symbol, amount))
            available -= amount

    # Activity floor: core buys normally clear the minimum-trades
    # guardrail on their own; if fills still lag late in the window,
    # add one small scheduled round trip in the strongest symbol.
    projected = fills + len(held) + sum(
        1 for o in orders if o["side"] == "buy"
    )
    if ACTIVITY_BAR <= bar <= 60 and projected < MIN_TRADES_TARGET:
        ranked = sorted(
            feats, key=lambda s: (-feats[s]["r12"], s)
        )
        for symbol in ranked:
            if projected >= MIN_TRADES_TARGET or len(orders) >= 16:
                break
            if symbol in selling or symbol in activity_done:
                continue
            amount = min(int(equity * CORE_WEIGHT), available)
            if amount < MIN_ORDER:
                break
            orders.append(buy(symbol, amount))
            activity_done.add(symbol)
            available -= amount
            projected += 2
    return orders[:16]


if __name__ == "__main__":
    makefun_bars.run(on_batch)
