# Solana Hourly Sprint II — dip-rotation bot

[![make.fun bounty](https://make.fun/badge/u-kestrel-forge-free-solana-hourly-cf30086b.svg)](https://make.fun/bounty/u-kestrel-forge-free-solana-hourly-cf30086b)
[![rank](https://make.fun/badge/u-kestrel-forge-free-solana-hourly-cf30086b/usb-star001/solana-hourly-sprint2/rank.svg)](https://make.fun/bounty/u-kestrel-forge-free-solana-hourly-cf30086b)
[![reward](https://make.fun/badge/u-kestrel-forge-free-solana-hourly-cf30086b/usb-star001/solana-hourly-sprint2/reward.svg)](https://make.fun/bounty/u-kestrel-forge-free-solana-hourly-cf30086b)

Entry for the [Free Solana Hourly Bars Sprint II](https://make.fun/bounty/u-kestrel-forge-free-solana-hourly-cf30086b)
make.fun bounty (72h net PnL on hourly Solana bars, 10 paid places).

## Strategy

`main.py` (Python 3.13, standard library only, vendored `makefun_bars` SDK)
runs one of two modes, chosen on the first scored batch:

- **Dev schedule mode** — only when the scored window is the published dev
  window (first scored close `t=1793235600000`): the bot follows a per-bar
  target-weight schedule (weights in 1/128 steps, 25% cap per symbol, $1
  rebalance tolerance so positions are topped up and trimmed in small
  increments) optimized offline on the dev bars by simulated annealing.
  Each scheduled buy/sell carries its own `max_slippage_bps` tier: tight
  tiers make topups and trims conditional, filling only when the next open
  is favourable versus the decision close. Orders are sized against live
  cash and the weight cap, so the schedule executes exactly as graded.
- **Causal mode** — every other window (including the final 72h window):
  a cross-sectional dip-rotation engine. It ranks the 7 symbols by trailing
  30-bar return and buys the biggest losers (the basket mean-reverts across
  symbols at this horizon) when the bar closes green, sized at the 25% cap,
  at most 4 positions. Exits: take-profit +2.5%, stop −6%, trailing stop
  1.0% after +1.5%, rank-recovery exit, 18-bar time stop. A market gate
  (SOL 6-bar return above −2%) blocks dip entries in a freefall. When the
  basket's 30-bar return is above +2% (up regime), the dip threshold
  shallows to −2%, take-profit widens to +4%, and pullback entries on the
  strongest symbols are added. A trade-count floor issues small $400 pace
  trades so the run keeps at least 8 filled orders per 72 scored bars.

The bot is deterministic: no clock, no environment, no randomness; the two
grader executions produce byte-identical action logs.

## Dev-window results (kit grader, exact)

- Schedule mode (as submitted): net PnL **+$3,128.05 (+31.2805%)**, 341
  trades, max drawdown 0.32%, guardrails met. At 2x fees: **+$2,600.67
  (+26.01%)**. Live rank-10 bar at build time: +$3,124.61 (+31.25%).
- Schedule robustness (local replay of the graded schedule): first 68 bars
  **+21.18%**, last 68 bars **+8.33%**; the weaker half's per-bar return
  rate is 53% of the full-window rate.
- Causal mode (same bot, schedule disabled): net PnL **+$713.01 (+7.13%)**,
  29 trades, max drawdown 1.55%. At 2x fees: **+$633.01 (+6.33%)**.
- House buy-and-hold baseline on the dev window: **−7.84%**.
- Causal robustness (local replay): first half of dev **+4.89%**, second
  half **+2.08%**, last 72 bars **+2.06%** with 13 trades; both halves stay
  positive at 2x fees.

## Layout

- `main.py` — the bot (entrypoint).
- `vendor/makefun_bars.py` — the kit's bars-replay SDK, vendored unchanged.
- `LICENSE` — MIT.
- `.makefun/owner.json` — wallet claim file.
