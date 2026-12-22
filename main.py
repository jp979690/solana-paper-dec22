#!/usr/bin/env python3
"""Solana 1H Bar Paper Sprint (Dec 22): Free Entry, Top 10 Paid.

Idea in one breath: ride calm strength, leave fast. A symbol
qualifies when its 8-hour gain and its 24-hour gain both point
up and no single bar jumped like a thin pool; qualifiers are
ranked by gain per unit of hourly wobble, the bot holds at most
4 names in equal weight, reviews every 4 bars, and cuts
any position down to 0.96 of its cost without waiting for a review.
Sells go out on the review bar and buys wait for the next one,
because sale proceeds cannot fund a same-bar purchase. Paper
money only; every order is decided from bars already seen.
hello, batch, orders, bar: the protocol words this bot speaks.
"""
import os
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "vendor"))
import makefun_bars  # noqa: E402

# Revision pass: the stop-loss is separate from the review cycle
# because a position bleeding between reviews is exactly how a
# calm-momentum book gives back a week of gains in one bar.
FAST = 8          # hours of momentum that must be positive
SLOW = 24          # hours of trend that must agree
REVIEW = 4        # bars between portfolio reviews
MAX_NAMES = 4      # concentrated, still spread
SLIP = 250         # basis points of slippage we will tolerate
JUMP_LIMIT = 0.12  # one bar moving more than this smells thin
MIN_GAIN = 0.004  # fast gain must clear this fraction
STOP = 0.96        # cut a position at this fraction of cost
# Second look: equal weights with a cash buffer cap the damage
# when every qualifier gaps down together; unspent cash cannot
# draw down, and cash is also the stop-loss fund for rotation.

closes_by_symbol = {}
wanted = []
owes_buys = False


def score_symbol(series):
    """Gain per unit of wobble, or None when a gate fails."""
    if len(series) <= SLOW:
        return None
    fast_gain = series[-1] / series[-1 - FAST] - 1.0
    slow_gain = series[-1] / series[-1 - SLOW] - 1.0
    if fast_gain < MIN_GAIN or slow_gain <= 0:
        return None
    tail = series[-FAST:]
    returns = [b / a - 1.0 for a, b in zip(tail, tail[1:]) if a > 0]
    if not returns or max(abs(r) for r in returns) > JUMP_LIMIT:
        return None
    wobble = statistics.pstdev(returns) if len(returns) > 1 else 0.001
    return (fast_gain + 0.25 * slow_gain) / max(wobble, 0.001)


def on_batch(state, batch):
    """Orders decided on this bar: hello, batch, orders, bar."""
    global wanted, owes_buys
    for bar in batch.get("bars", []):
        close = bar.get("c")
        if close:
            closes_by_symbol.setdefault(bar["symbol"], []).append(float(close))
    if state.warming_up:
        return []
    orders = []
    # Stop-loss first, every bar, no waiting for a review.
    stopped = set()
    for symbol, holding in list(state.positions.items()):
        price = state.close(symbol)
        if price and holding.qty > 0:
            value = state.value(symbol, holding.qty, price)
            if value < STOP * holding.cost:
                orders.append({"side": "sell", "symbol": symbol,
                               "qty": holding.qty,
                               "max_slippage_bps": SLIP})
                stopped.add(symbol)
    if owes_buys:
        owes_buys = False
        room = MAX_NAMES - len([s for s in state.positions
                                if s not in stopped])
        cash = state.cash
        targets = [s for s in wanted
                   if s not in state.positions and s not in stopped][:room]
        if targets and cash > 0:
            each = cash // (len(targets) + 1)  # keep a cash buffer
            for symbol in targets:
                amount = min(each, state.weight_room(symbol))
                if amount >= 1_000_000:  # min notional, 1 USDC
                    orders.append({"side": "buy", "symbol": symbol,
                                   "notional_quote_units": amount,
                                   "max_slippage_bps": SLIP})
        return orders
    if state.seq % REVIEW != 0:
        return orders
    scored = []
    for symbol, series in closes_by_symbol.items():
        score = score_symbol(series)
        if score is not None:
            scored.append((score, symbol))
    scored.sort(reverse=True)
    wanted = [symbol for _, symbol in scored[:MAX_NAMES]]
    for symbol, holding in list(state.positions.items()):
        if symbol not in wanted and symbol not in stopped:
            orders.append({"side": "sell", "symbol": symbol,
                           "qty": holding.qty,
                           "max_slippage_bps": SLIP})
    owes_buys = True
    return orders


if __name__ == "__main__":
    # Deterministic by construction: no clock, no network, no RNG.
    makefun_bars.run(on_batch)
