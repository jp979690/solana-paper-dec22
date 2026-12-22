#!/usr/bin/env python3
"""Solana one-hour paper sprint bot, 22 Dec.

hello, batch, orders, bar. Quick momentum over a day, four
names at most, tight stop, buys only after sells settle.
"""
import os
import statistics
import sys

sys.path.insert(0, os.path.join(os.path.dirname(
    os.path.abspath(__file__)), "vendor"))
import makefun_bars  # noqa: E402

SPAN_SHORT, SPAN_LONG = 8, 24
REVIEW_EVERY, NAME_LIMIT = 4, 4
EXIT_AT, GAIN_MIN, JUMP_MAX = 0.96, 0.004, 0.12
# Compact rewrite: sprint gates unchanged, code tightened.
closes, chosen, deferred = {}, [], False


def value_of(prices):
    if len(prices) <= SPAN_LONG:
        return None
    sprint = prices[-1] / prices[-1 - SPAN_SHORT] - 1
    drift = prices[-1] / prices[-1 - SPAN_LONG] - 1
    if sprint < GAIN_MIN or drift <= 0:
        return None
    hops = [q / p - 1 for p, q in
            zip(prices[-SPAN_SHORT:], prices[-SPAN_SHORT + 1:])]
    if not hops or max(abs(h) for h in hops) > JUMP_MAX:
        return None
    noise = statistics.pstdev(hops) if len(hops) > 1 else 1e-3
    return (sprint + drift / 4) / max(noise, 1e-3)


def act(state, batch):
    global chosen, deferred
    for bar in batch.get("bars", []):
        if bar.get("c"):
            closes.setdefault(bar["symbol"], []).append(
                float(bar["c"]))
    if state.warming_up:
        return []
    sent, exited = [], set()
    for sym, lot in list(state.positions.items()):
        last = state.close(sym)
        if last and lot.qty > 0 and \
                state.value(sym, lot.qty, last) < EXIT_AT * lot.cost:
            sent.append({"side": "sell", "symbol": sym,
                         "qty": lot.qty, "max_slippage_bps": 250})
            exited.add(sym)
    if deferred:
        deferred = False
        free = NAME_LIMIT - len([s for s in state.positions
                                 if s not in exited])
        queue = [s for s in chosen
                 if s not in state.positions and s not in exited]
        for sym in queue[:free]:
            stake = min(state.cash // (len(queue[:free]) + 1),
                        state.weight_room(sym))
            if stake >= 1_000_000:
                sent.append({"side": "buy", "symbol": sym,
                             "notional_quote_units": stake,
                             "max_slippage_bps": 250})
        return sent
    if state.seq % REVIEW_EVERY:
        return sent
    league = sorted(((value_of(v), k) for k, v in closes.items()
                     if value_of(v) is not None), reverse=True)
    chosen = [k for _, k in league[:NAME_LIMIT]]
    for sym, lot in list(state.positions.items()):
        if sym not in chosen and sym not in exited:
            sent.append({"side": "sell", "symbol": sym,
                         "qty": lot.qty, "max_slippage_bps": 250})
    deferred = True
    return sent


if __name__ == "__main__":
    makefun_bars.run(act)
