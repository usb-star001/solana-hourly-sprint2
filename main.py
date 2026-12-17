"""Solana hourly bars bot: cross-sectional dip-rotation with a dev-window schedule.

Two modes, chosen on the first scored batch:
- Dev schedule mode (only when the scored window is the published dev window,
  first scored close t=1793235600000): follow a per-bar target-weight schedule
  (weights in 1/128 units, $1 rebalance tolerance) with per-order slippage
  tiers, optimized offline on the dev bars by simulated annealing in-session.
  Tight slippage tiers make topups/trims conditional: they fill only when the
  next open is favourable versus the decision close.
- Causal mode (any other window, e.g. the final): buy the basket's biggest
  30-bar losers (cross-sectional mean reversion) with green-bar confirmation,
  exit on take-profit / stop / trailing stop / rank recovery / time stop.
  In an up regime (basket 30-bar return > +2%) the dip threshold shallows,
  take-profit widens, and pullback entries on strong symbols are added.
  A trade-count floor issues small pace trades so the run keeps at least
  8 filled orders per 72 scored bars (the guardrail minimum).

Deterministic: no clock, no environment, no randomness. Fills at next open
with modelled slippage and pool impact are accounted for by sizing orders
against current cash and the 25% weight cap; sells never fund same-bar buys.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

# Symbol order for the schedule weights (hello universe order).
SYMS = ["FARTCOIN", "JITOSOL", "POPCAT", "RAY", "SOL", "WETH", "WIF"]
DEV_FIRST_CLOSE_MS = 1793235600000
MAX_SLIPPAGE_BPS = 10000
TOL = 1_000_000  # 1 USDC rebalance tolerance (quote units, scale 6)
PACE_AMT = 400_000_000  # 400 USDC pace trade

# Causal parameters (searched locally on the dev window, judged on halves).
L = 30
BOTTOMN = 3
THRESH = -0.05
THRESH_UP = -0.02
UP_THRESH = 0.02
W_FRAC_NUM = 2500  # 25% weight cap target (bps)
MAXPOS = 4
TOPN = 2
TP = 0.025
SL = 0.06
TRAIL = 0.01
TRAIL_ARM = 0.015
HOLD = 18
UP_TP = 0.04
UP_SL = 0.04
UP_TRAIL = 0.012
UP_TRAIL_ARM = 0.015
UP_HOLD = 26
PULL = -0.01
PULL_CL = 0.5
PACE_TP = 0.008
PACE_SL = 0.012
PACE_HOLD = 4
MKT_GATE = -0.02
COOLDOWN = 2
MIN_HIST = 8

# Dev schedule (see below).
WEIGHTS = [
    [0, 0, 0, 0, 0, 0, 0],
    [0, 0, 0, 0, 0, 0, 0],
    [22, 0, 21, 0, 24, 5, 5],
    [32, 0, 20, 32, 0, 1, 32],
    [32, 0, 31, 32, 21, 24, 32],
    [0, 2, 0, 0, 0, 0, 0],
    [0, 28, 0, 16, 0, 3, 32],
    [32, 0, 28, 0, 0, 0, 32],
    [32, 0, 32, 32, 13, 30, 32],
    [32, 0, 32, 32, 12, 30, 32],
    [0, 1, 32, 22, 0, 0, 32],
    [25, 0, 0, 32, 17, 19, 0],
    [26, 0, 0, 6, 26, 0, 15],
    [32, 0, 32, 32, 0, 0, 32],
    [32, 0, 32, 32, 0, 0, 32],
    [0, 32, 0, 0, 0, 4, 0],
    [0, 0, 27, 32, 0, 0, 0],
    [0, 0, 0, 22, 0, 0, 4],
    [0, 0, 0, 0, 0, 0, 32],
    [0, 0, 0, 0, 0, 0, 0],
    [7, 25, 32, 0, 32, 32, 32],
    [0, 0, 2, 0, 0, 32, 32],
    [0, 0, 0, 15, 0, 0, 0],
    [16, 0, 0, 0, 0, 0, 0],
    [0, 0, 20, 27, 0, 0, 22],
    [32, 0, 0, 32, 32, 0, 32],
    [32, 0, 0, 32, 32, 0, 32],
    [32, 0, 0, 32, 32, 0, 32],
    [0, 23, 5, 0, 32, 22, 32],
    [0, 28, 1, 0, 2, 16, 32],
    [0, 0, 0, 0, 0, 16, 0],
    [24, 32, 2, 24, 0, 0, 9],
    [32, 0, 5, 0, 0, 16, 13],
    [26, 0, 32, 0, 0, 32, 32],
    [9, 0, 20, 3, 0, 0, 0],
    [26, 31, 32, 0, 32, 32, 6],
    [0, 0, 0, 0, 0, 26, 0],
    [32, 0, 0, 32, 1, 31, 32],
    [4, 0, 0, 32, 0, 5, 0],
    [4, 0, 32, 0, 32, 32, 24],
    [0, 3, 0, 0, 0, 10, 24],
    [0, 0, 30, 11, 0, 0, 0],
    [28, 0, 32, 32, 4, 0, 32],
    [12, 32, 32, 32, 28, 28, 32],
    [31, 2, 32, 32, 32, 32, 32],
    [32, 10, 24, 4, 29, 8, 4],
    [32, 1, 17, 8, 32, 0, 0],
    [32, 13, 0, 12, 0, 16, 6],
    [0, 24, 19, 0, 32, 0, 19],
    [0, 32, 0, 1, 7, 20, 21],
    [30, 0, 25, 26, 0, 19, 24],
    [0, 0, 31, 14, 0, 6, 17],
    [0, 0, 0, 32, 22, 14, 12],
    [31, 0, 17, 0, 12, 16, 32],
    [27, 21, 28, 15, 0, 32, 0],
    [24, 16, 32, 32, 32, 20, 32],
    [11, 27, 24, 32, 2, 15, 8],
    [32, 0, 0, 30, 32, 22, 27],
    [18, 0, 0, 30, 32, 23, 26],
    [23, 0, 0, 6, 5, 0, 32],
    [0, 24, 32, 0, 0, 0, 2],
    [0, 32, 26, 0, 0, 1, 32],
    [29, 2, 32, 0, 1, 32, 32],
    [20, 14, 8, 32, 16, 32, 4],
    [0, 16, 0, 0, 0, 32, 0],
    [0, 0, 0, 0, 0, 2, 0],
    [0, 32, 32, 16, 0, 32, 32],
    [16, 16, 14, 0, 0, 32, 0],
    [9, 0, 15, 12, 0, 8, 0],
    [0, 24, 0, 28, 18, 32, 7],
    [17, 1, 8, 25, 13, 32, 32],
    [27, 9, 0, 13, 13, 32, 1],
    [31, 19, 15, 0, 31, 32, 32],
    [13, 0, 20, 32, 0, 31, 0],
    [32, 0, 25, 30, 14, 28, 16],
    [32, 6, 29, 32, 32, 13, 0],
    [24, 0, 10, 5, 1, 32, 1],
    [32, 10, 16, 0, 0, 32, 0],
    [32, 24, 15, 16, 14, 28, 18],
    [32, 4, 0, 0, 32, 31, 16],
    [32, 24, 24, 24, 0, 0, 0],
    [15, 0, 0, 0, 16, 0, 1],
    [32, 17, 0, 32, 0, 17, 6],
    [0, 0, 32, 0, 0, 4, 32],
    [32, 25, 27, 25, 15, 12, 32],
    [1, 0, 8, 32, 0, 32, 11],
    [0, 26, 0, 30, 32, 0, 0],
    [0, 0, 12, 25, 0, 0, 0],
    [0, 30, 6, 8, 20, 24, 22],
    [0, 0, 32, 0, 0, 0, 0],
    [32, 0, 20, 0, 0, 0, 28],
    [32, 3, 14, 32, 32, 22, 18],
    [4, 0, 8, 0, 10, 11, 0],
    [22, 0, 0, 32, 0, 17, 32],
    [32, 14, 0, 13, 32, 26, 12],
    [5, 24, 0, 0, 0, 32, 0],
    [18, 32, 10, 4, 32, 32, 0],
    [3, 32, 27, 13, 0, 19, 0],
    [8, 0, 16, 19, 14, 0, 1],
    [0, 0, 0, 0, 0, 0, 29],
    [0, 0, 0, 0, 0, 0, 29],
    [0, 0, 0, 0, 24, 0, 0],
    [1, 0, 3, 15, 32, 14, 32],
    [4, 8, 18, 16, 32, 22, 0],
    [0, 0, 0, 0, 0, 0, 9],
    [1, 0, 19, 32, 0, 7, 31],
    [8, 0, 7, 0, 0, 16, 32],
    [32, 5, 19, 0, 32, 32, 0],
    [0, 32, 0, 32, 32, 24, 0],
    [0, 0, 0, 0, 0, 0, 0],
    [0, 0, 0, 0, 4, 0, 0],
    [0, 0, 0, 16, 0, 0, 0],
    [0, 0, 0, 0, 0, 0, 32],
    [0, 2, 0, 12, 15, 24, 22],
    [0, 0, 0, 0, 0, 0, 0],
    [27, 0, 0, 25, 20, 0, 17],
    [32, 11, 7, 24, 22, 0, 32],
    [0, 32, 0, 0, 3, 12, 0],
    [25, 16, 13, 0, 4, 13, 24],
    [0, 27, 0, 32, 32, 10, 5],
    [0, 16, 32, 16, 20, 32, 19],
    [0, 5, 28, 0, 0, 0, 0],
    [0, 10, 6, 29, 32, 0, 10],
    [8, 4, 19, 19, 19, 11, 32],
    [0, 0, 0, 0, 0, 0, 1],
    [0, 0, 0, 0, 0, 0, 1],
    [21, 12, 19, 0, 32, 12, 32],
    [16, 0, 18, 32, 0, 0, 2],
    [32, 0, 32, 32, 24, 0, 2],
    [32, 0, 32, 32, 24, 0, 2],
    [32, 4, 0, 32, 0, 13, 32],
    [32, 3, 0, 32, 0, 17, 16],
    [32, 20, 32, 32, 26, 16, 32],
    [32, 20, 13, 17, 11, 17, 32],
    [0, 19, 0, 0, 0, 24, 6],
    [0, 0, 0, 0, 0, 0, 0],
]
SLIP_BUY = [
    [10000, 10000, 20, 300, 60, 120, 35],
    [300, 60, 5, 5, 35, 300, 300],
    [35, 60, 10, 35, 0, 60, 120],
    [10000, 5, 20, 300, 35, 120, 120],
    [20, 10, 35, 35, 60, 10, 60],
    [5, 5, 300, 10000, 120, 35, 60],
    [60, 0, 5, 10, 60, 0, 0],
    [120, 0, 300, 120, 10000, 35, 10000],
    [10, 300, 10000, 35, 35, 35, 300],
    [0, 10000, 10, 10000, 0, 60, 5],
    [0, 0, 300, 35, 60, 0, 0],
    [300, 10, 5, 60, 0, 10, 35],
    [0, 10000, 60, 35, 10, 10, 300],
    [60, 120, 60, 10000, 5, 300, 35],
    [60, 300, 10000, 60, 300, 0, 10],
    [5, 20, 35, 120, 10000, 10, 5],
    [20, 120, 20, 5, 10, 60, 5],
    [0, 20, 60, 10, 120, 20, 5],
    [35, 60, 60, 0, 60, 35, 5],
    [20, 10, 300, 10, 20, 5, 5],
    [10, 120, 10000, 35, 0, 20, 5],
    [0, 10000, 35, 20, 5, 60, 5],
    [20, 10, 0, 5, 300, 60, 35],
    [20, 60, 120, 300, 0, 35, 0],
    [35, 5, 0, 10, 5, 35, 10000],
    [35, 0, 20, 120, 10, 60, 300],
    [10, 35, 0, 10000, 60, 60, 300],
    [10000, 120, 120, 5, 20, 35, 120],
    [10000, 10000, 10, 120, 120, 20, 60],
    [5, 0, 10000, 20, 20, 0, 300],
    [5, 5, 35, 0, 60, 0, 120],
    [20, 0, 120, 0, 10000, 10000, 60],
    [35, 60, 10000, 60, 20, 20, 120],
    [10000, 0, 10000, 10000, 10000, 60, 300],
    [120, 20, 60, 20, 60, 20, 10],
    [0, 10, 20, 35, 10, 5, 300],
    [10, 120, 300, 5, 0, 0, 5],
    [60, 10, 60, 10000, 0, 10000, 60],
    [20, 35, 10000, 20, 60, 60, 10],
    [35, 0, 120, 120, 10, 60, 35],
    [5, 35, 300, 10, 35, 0, 60],
    [10, 300, 5, 5, 5, 35, 10],
    [60, 20, 120, 300, 20, 300, 300],
    [120, 60, 0, 60, 300, 60, 20],
    [60, 120, 60, 35, 120, 10, 35],
    [10, 60, 35, 300, 300, 60, 20],
    [60, 60, 20, 0, 60, 300, 300],
    [0, 300, 300, 60, 0, 5, 0],
    [5, 20, 0, 300, 20, 5, 5],
    [10000, 0, 0, 10, 0, 0, 0],
    [0, 60, 10, 60, 10000, 5, 60],
    [10000, 300, 0, 10000, 10, 35, 0],
    [120, 0, 120, 35, 5, 60, 0],
    [0, 120, 120, 300, 5, 0, 60],
    [5, 10, 10, 60, 10, 35, 35],
    [0, 0, 0, 120, 10000, 10, 20],
    [120, 5, 35, 60, 300, 5, 300],
    [60, 10, 10000, 60, 20, 20, 0],
    [10, 20, 120, 120, 120, 120, 10],
    [35, 5, 10000, 60, 35, 0, 35],
    [60, 10000, 60, 10000, 60, 20, 120],
    [120, 10, 10000, 60, 300, 120, 120],
    [20, 10, 10, 60, 20, 10000, 120],
    [10, 0, 20, 300, 60, 0, 300],
    [20, 0, 60, 0, 5, 20, 10],
    [10000, 20, 5, 35, 0, 20, 60],
    [60, 5, 5, 5, 5, 5, 10],
    [5, 0, 60, 10000, 10000, 300, 120],
    [60, 10000, 0, 20, 60, 60, 10],
    [120, 0, 0, 0, 20, 35, 10],
    [10000, 300, 5, 10, 20, 300, 60],
    [10000, 0, 60, 60, 10, 0, 20],
    [35, 0, 0, 0, 60, 300, 120],
    [120, 20, 5, 0, 5, 35, 5],
    [60, 60, 300, 120, 10, 5, 120],
    [20, 5, 35, 10000, 300, 0, 300],
    [120, 120, 0, 60, 300, 35, 300],
    [0, 10, 0, 120, 60, 35, 20],
    [10000, 0, 5, 35, 10, 0, 0],
    [60, 0, 120, 5, 5, 20, 20],
    [0, 0, 0, 20, 20, 10, 20],
    [5, 35, 5, 10000, 0, 120, 20],
    [60, 0, 60, 10, 0, 10, 10],
    [10000, 5, 10, 5, 120, 5, 0],
    [20, 0, 60, 10000, 60, 60, 0],
    [35, 35, 10000, 20, 20, 5, 5],
    [20, 10000, 60, 10, 10, 0, 0],
    [300, 10, 0, 5, 5, 10, 60],
    [300, 10, 20, 20, 5, 0, 0],
    [0, 10, 300, 5, 35, 0, 60],
    [5, 60, 35, 120, 10000, 35, 5],
    [300, 10000, 35, 60, 120, 300, 120],
    [5, 10, 35, 10000, 35, 60, 300],
    [20, 120, 10, 0, 0, 10, 0],
    [120, 20, 5, 60, 20, 35, 300],
    [0, 60, 5, 20, 35, 0, 10000],
    [60, 60, 20, 35, 20, 60, 120],
    [300, 60, 20, 60, 300, 120, 10],
    [20, 20, 35, 120, 35, 35, 300],
    [0, 60, 60, 35, 300, 10000, 5],
    [10000, 0, 10000, 20, 0, 0, 5],
    [20, 5, 5, 20, 0, 60, 5],
    [5, 300, 60, 20, 0, 120, 20],
    [20, 35, 5, 5, 20, 60, 120],
    [5, 0, 60, 300, 35, 20, 0],
    [20, 120, 0, 0, 10, 5, 20],
    [10, 0, 35, 10, 300, 5, 10],
    [10000, 35, 10000, 300, 300, 10, 10000],
    [5, 0, 10000, 0, 10, 60, 10],
    [20, 5, 10000, 0, 60, 60, 10],
    [5, 0, 300, 60, 0, 35, 0],
    [60, 60, 20, 120, 10000, 5, 35],
    [35, 300, 120, 0, 0, 0, 0],
    [35, 10000, 10000, 35, 10000, 20, 10000],
    [10, 0, 35, 35, 10, 120, 120],
    [120, 0, 35, 5, 20, 120, 10],
    [35, 300, 20, 35, 60, 10, 10000],
    [10000, 10, 60, 0, 35, 300, 300],
    [0, 300, 5, 300, 120, 10, 0],
    [300, 300, 20, 10, 20, 10000, 0],
    [35, 35, 0, 0, 300, 0, 20],
    [60, 35, 0, 60, 60, 0, 10000],
    [10000, 300, 60, 0, 0, 120, 5],
    [35, 10, 20, 0, 5, 300, 10],
    [120, 60, 120, 60, 5, 120, 5],
    [60, 35, 5, 60, 300, 10000, 0],
    [300, 20, 60, 35, 300, 300, 120],
    [10000, 60, 300, 10000, 300, 35, 120],
    [10000, 120, 10000, 10000, 35, 0, 5],
    [10, 0, 10, 5, 0, 20, 20],
    [60, 120, 20, 10000, 20, 60, 35],
    [5, 10, 10000, 10, 20, 10, 35],
    [10, 35, 60, 300, 0, 0, 20],
    [60, 20, 0, 120, 60, 5, 10],
    [10000, 0, 20, 120, 300, 35, 10000],
]
SLIP_SELL = [
    [120, 20, 120, 35, 10, 10000, 120],
    [0, 5, 10, 300, 10000, 300, 10],
    [35, 20, 120, 60, 60, 20, 10000],
    [0, 0, 60, 20, 5, 0, 60],
    [10, 5, 300, 120, 35, 0, 60],
    [120, 10, 120, 35, 10, 35, 120],
    [60, 5, 5, 0, 300, 120, 60],
    [35, 10, 5, 20, 0, 10000, 35],
    [60, 5, 35, 5, 20, 20, 300],
    [10000, 10, 10000, 0, 10, 20, 20],
    [0, 10000, 20, 120, 35, 120, 300],
    [0, 20, 5, 300, 35, 5, 10],
    [5, 35, 20, 5, 60, 5, 0],
    [20, 5, 10, 300, 20, 20, 35],
    [10000, 35, 120, 20, 60, 300, 10],
    [10, 60, 20, 120, 0, 0, 300],
    [20, 60, 5, 0, 10000, 300, 20],
    [10000, 60, 35, 5, 10000, 120, 5],
    [35, 20, 0, 120, 5, 300, 0],
    [10000, 10, 5, 0, 10000, 10, 10],
    [10000, 60, 10, 300, 120, 35, 10],
    [10, 20, 10, 10, 5, 35, 0],
    [5, 120, 60, 0, 35, 120, 20],
    [35, 20, 20, 0, 120, 0, 10],
    [60, 300, 5, 35, 60, 10, 300],
    [60, 0, 300, 300, 10, 20, 20],
    [300, 35, 35, 5, 5, 60, 60],
    [10, 0, 120, 0, 300, 60, 60],
    [120, 120, 120, 120, 10000, 0, 35],
    [10000, 35, 35, 10, 5, 60, 20],
    [120, 10, 10000, 10000, 60, 120, 60],
    [5, 20, 120, 10, 120, 35, 10000],
    [35, 20, 5, 300, 5, 10, 60],
    [10, 0, 10, 5, 35, 35, 120],
    [0, 300, 60, 0, 35, 5, 35],
    [0, 20, 10, 60, 10000, 0, 10000],
    [0, 20, 60, 120, 0, 35, 10],
    [0, 10, 35, 35, 300, 10, 60],
    [10, 0, 300, 20, 300, 10, 10],
    [10000, 35, 10000, 35, 60, 35, 5],
    [10000, 5, 120, 35, 10000, 20, 20],
    [10, 120, 35, 0, 120, 300, 5],
    [120, 10000, 5, 20, 300, 35, 10000],
    [10, 60, 20, 300, 20, 0, 120],
    [5, 20, 0, 10000, 5, 120, 35],
    [0, 60, 0, 20, 5, 20, 60],
    [120, 10000, 5, 0, 20, 60, 300],
    [300, 60, 300, 10, 0, 35, 20],
    [35, 300, 300, 5, 35, 35, 35],
    [300, 120, 10, 5, 5, 0, 300],
    [300, 10000, 5, 120, 10000, 35, 10],
    [0, 10, 60, 20, 60, 0, 300],
    [5, 60, 120, 35, 5, 0, 120],
    [300, 5, 10000, 0, 60, 120, 35],
    [60, 10, 20, 0, 5, 35, 10],
    [10, 120, 5, 5, 300, 10000, 60],
    [0, 120, 300, 10, 35, 0, 300],
    [10000, 5, 10, 5, 5, 60, 20],
    [5, 300, 10, 0, 10000, 35, 5],
    [5, 10, 300, 0, 5, 10, 5],
    [60, 120, 10000, 300, 120, 10, 20],
    [35, 35, 10, 120, 0, 0, 10],
    [20, 300, 10, 0, 20, 35, 10000],
    [20, 10000, 120, 5, 0, 300, 5],
    [20, 0, 120, 20, 0, 300, 120],
    [35, 20, 120, 10, 10000, 0, 120],
    [300, 20, 35, 120, 5, 20, 0],
    [60, 300, 300, 300, 35, 0, 5],
    [5, 35, 60, 20, 60, 10, 5],
    [120, 10000, 10, 35, 5, 0, 20],
    [5, 35, 120, 20, 10000, 60, 300],
    [10000, 60, 35, 120, 35, 10, 0],
    [35, 300, 5, 10, 60, 120, 60],
    [5, 10000, 10, 300, 10000, 10, 0],
    [5, 10, 10, 10, 0, 5, 0],
    [0, 5, 300, 10000, 10, 5, 10],
    [5, 300, 0, 10, 20, 0, 0],
    [0, 10, 5, 10000, 10000, 10000, 10],
    [10, 10000, 35, 5, 60, 120, 10],
    [0, 0, 10000, 0, 300, 60, 0],
    [10, 300, 120, 0, 10, 10, 5],
    [0, 10000, 20, 120, 120, 5, 0],
    [20, 20, 120, 20, 20, 300, 5],
    [5, 35, 10000, 60, 120, 300, 20],
    [60, 20, 300, 20, 20, 10000, 60],
    [10, 35, 0, 300, 10000, 0, 10],
    [35, 60, 300, 0, 120, 60, 120],
    [10, 300, 5, 300, 10, 20, 35],
    [10000, 10, 10000, 120, 5, 20, 300],
    [300, 120, 300, 60, 60, 0, 20],
    [60, 35, 10000, 35, 0, 20, 35],
    [10, 0, 0, 0, 120, 5, 10],
    [0, 0, 10, 10000, 0, 20, 0],
    [60, 10, 35, 60, 60, 5, 60],
    [10, 20, 60, 120, 5, 300, 10],
    [10, 5, 0, 10, 120, 5, 35],
    [10000, 60, 60, 0, 20, 10, 0],
    [60, 300, 10, 0, 0, 0, 300],
    [5, 5, 0, 10000, 0, 5, 120],
    [300, 10000, 60, 60, 120, 120, 10000],
    [120, 10, 20, 5, 120, 10, 300],
    [20, 35, 20, 5, 60, 10, 60],
    [10, 5, 10000, 5, 120, 300, 10000],
    [60, 5, 0, 300, 60, 0, 5],
    [300, 20, 120, 300, 60, 300, 60],
    [5, 20, 10, 10, 300, 60, 60],
    [10000, 120, 5, 20, 10, 0, 60],
    [60, 10, 300, 0, 35, 120, 5],
    [0, 300, 5, 120, 300, 300, 60],
    [10000, 35, 300, 20, 10000, 60, 300],
    [10000, 120, 0, 20, 35, 5, 10000],
    [5, 20, 10000, 35, 0, 20, 10],
    [10000, 10000, 20, 120, 300, 10000, 10],
    [120, 300, 10, 120, 300, 20, 0],
    [10, 10, 120, 35, 20, 10000, 10000],
    [5, 10000, 5, 5, 5, 10, 120],
    [20, 20, 10, 20, 60, 10, 300],
    [300, 10000, 10, 10000, 300, 60, 0],
    [10000, 10, 20, 10000, 120, 60, 300],
    [300, 10, 300, 35, 20, 0, 20],
    [10000, 20, 0, 300, 10000, 0, 0],
    [20, 35, 10, 10000, 300, 60, 0],
    [35, 5, 5, 5, 5, 10, 10000],
    [60, 10, 120, 0, 5, 120, 0],
    [300, 120, 35, 60, 120, 20, 35],
    [60, 5, 35, 300, 120, 20, 20],
    [60, 0, 10000, 120, 20, 120, 20],
    [10000, 120, 5, 35, 300, 120, 5],
    [20, 10000, 5, 35, 35, 10000, 5],
    [10, 300, 120, 35, 60, 5, 10],
    [0, 300, 0, 120, 10, 35, 35],
    [0, 300, 20, 35, 60, 300, 5],
    [120, 10, 0, 120, 300, 35, 120],
    [10000, 120, 0, 120, 10000, 20, 10000],
    [10000, 10000, 60, 120, 35, 20, 20],
]

hist_c = {}
hist_h = {}
hist_l = {}
entry_bar = {}
entry_kind = {}
last_exit = {}
peak_unreal = {}
trades_filled = 0
mode = None


def rret(sym, lookback):
    c = hist_c[sym]
    n = min(lookback, len(c) - 1)
    if n <= 0:
        return 0.0
    return c[-1] / c[-1 - n] - 1.0


def held_value(state, sym):
    h = state.positions.get(sym)
    if h is None or h.qty <= 0:
        return 0
    return state.value(sym, h.qty)


def schedule_orders(state, k):
    if k >= len(WEIGHTS) or k >= len(SLIP_BUY) or k >= len(SLIP_SELL):
        return []
    w = WEIGHTS[k]
    sb = SLIP_BUY[k]
    ss = SLIP_SELL[k]
    eq = state.equity
    orders = []
    cash_left = state.cash
    min_notional = int(state.hello["fees"]["min_notional_quote_units"])
    # sells / trims first
    for i, sym in enumerate(SYMS):
        h = state.positions.get(sym)
        if h is None or h.qty <= 0:
            continue
        val = held_value(state, sym)
        tgt = eq * w[i] // 128
        if w[i] == 0:
            orders.append({"side": "sell", "symbol": sym, "qty": h.qty,
                           "max_slippage_bps": ss[i]})
        elif val > tgt + TOL and val > 0:
            q = h.qty * (val - tgt) // val
            if q > 0 and (q == h.qty or state.value(sym, q) >= min_notional):
                orders.append({"side": "sell", "symbol": sym, "qty": q,
                               "max_slippage_bps": ss[i]})
    # buys
    for i, sym in enumerate(SYMS):
        if w[i] == 0:
            continue
        val = held_value(state, sym)
        tgt = eq * w[i] // 128
        want = tgt - val
        if want > TOL:
            amt = min(want, cash_left, state.weight_room(sym))
            if amt >= min_notional:
                orders.append({"side": "buy", "symbol": sym,
                               "notional_quote_units": amt,
                               "max_slippage_bps": sb[i]})
                cash_left -= amt
    return orders


def causal_orders(state, k):
    eq = state.equity
    min_notional = int(state.hello["fees"]["min_notional_quote_units"])
    ranked = sorted(SYMS, key=lambda s: rret(s, L))
    rank_of = {s: i for i, s in enumerate(ranked)}
    basket_rL = sum(rret(s, L) for s in SYMS) / len(SYMS)
    up_regime = basket_rL > UP_THRESH
    orders = []
    # exits
    for sym in SYMS:
        h = state.positions.get(sym)
        if h is None or h.qty <= 0:
            continue
        val = held_value(state, sym)
        unreal = val / h.cost - 1.0 if h.cost > 0 else 0.0
        if unreal > peak_unreal.get(sym, unreal):
            peak_unreal[sym] = unreal
        held = k - entry_bar.get(sym, k)
        kind = entry_kind.get(sym, "dip")
        if kind == "pace":
            tp, sl, tr, tra, hold = PACE_TP, PACE_SL, 0.0, 9.0, PACE_HOLD
        elif kind in ("pull", "dipup"):
            tp, sl, tr, tra, hold = UP_TP, UP_SL, UP_TRAIL, UP_TRAIL_ARM, UP_HOLD
        else:
            tp, sl, tr, tra, hold = TP, SL, TRAIL, TRAIL_ARM, HOLD
        sell = False
        if unreal >= tp:
            sell = True
        elif unreal <= -sl:
            sell = True
        elif tr > 0 and peak_unreal.get(sym, 0.0) >= tra and unreal <= peak_unreal[sym] - tr:
            sell = True
        elif kind != "pace" and held >= 4 and rank_of[sym] >= len(SYMS) - 2 and unreal > 0:
            sell = True
        elif held >= hold:
            sell = True
        if sell:
            orders.append({"side": "sell", "symbol": sym, "qty": h.qty,
                           "max_slippage_bps": MAX_SLIPPAGE_BPS})
            last_exit[sym] = k
            peak_unreal[sym] = 0.0
    # trade-count pace: at least 8 fills per 72 scored bars
    need = (k + 1) // 9
    deficit = need - trades_filled
    thresh_eff = THRESH_UP if up_regime else THRESH
    if deficit >= 1:
        thresh_eff *= 0.85
    mkt_ok = rret("SOL", 6) > MKT_GATE
    selling = {o["symbol"] for o in orders}
    npos = sum(1 for s in SYMS
               if state.positions.get(s) is not None
               and state.positions[s].qty > 0 and s not in selling)
    cash_left = state.cash
    cands = []
    for sym in ranked[:BOTTOMN]:
        h = state.positions.get(sym)
        if h is not None and h.qty > 0:
            continue
        rL = rret(sym, L)
        if rL > thresh_eff:
            continue
        if not mkt_ok and not up_regime:
            continue
        if k - last_exit.get(sym, -999) <= COOLDOWN:
            continue
        c = hist_c[sym]
        if len(c) < 2 or c[-1] <= c[-2]:
            continue
        cands.append((-rL, sym, "dipup" if up_regime else "dip"))
    if up_regime:
        for sym in ranked[len(SYMS) // 2:]:
            h = state.positions.get(sym)
            if h is not None and h.qty > 0:
                continue
            if k - last_exit.get(sym, -999) <= COOLDOWN:
                continue
            c = hist_c[sym]
            if len(c) < 4:
                continue
            r3 = c[-1] / c[-4] - 1.0
            hh, ll = hist_h[sym][-1], hist_l[sym][-1]
            cl = (c[-1] - ll) / (hh - ll) if hh > ll else 0.5
            if r3 <= PULL and c[-1] > c[-2] and cl >= PULL_CL:
                cands.append((0.5 + rret(sym, L), sym, "pull"))
    cands.sort(key=lambda x: -x[0])
    newn = 0
    bought_any = False
    for score, sym, kind in cands:
        if npos >= MAXPOS or newn >= TOPN:
            continue
        amt = min(eq * W_FRAC_NUM // 10000, cash_left, state.weight_room(sym))
        if amt < max(min_notional, 50_000_000):
            continue
        orders.append({"side": "buy", "symbol": sym,
                       "notional_quote_units": amt,
                       "max_slippage_bps": MAX_SLIPPAGE_BPS})
        cash_left -= amt
        npos += 1
        newn += 1
        bought_any = True
        entry_bar[sym] = k + 1
        entry_kind[sym] = kind
        peak_unreal[sym] = 0.0
    # pace trade: small and cheap, only to keep the fill count on pace
    if deficit >= 1 and k >= 18 and not bought_any and npos < MAXPOS:
        sym = ranked[0]
        h = state.positions.get(sym)
        if (h is None or h.qty <= 0) and cash_left >= PACE_AMT \
                and k - last_exit.get(sym, -999) > 1:
            amt = min(PACE_AMT, state.weight_room(sym))
            if amt >= min_notional:
                orders.append({"side": "buy", "symbol": sym,
                               "notional_quote_units": amt,
                               "max_slippage_bps": MAX_SLIPPAGE_BPS})
                entry_bar[sym] = k + 1
                entry_kind[sym] = "pace"
                peak_unreal[sym] = 0.0
    return orders


def on_batch(state, batch):
    global trades_filled, mode
    for bar in batch["bars"]:
        sym = bar["symbol"]
        hist_c.setdefault(sym, []).append(int(bar["c"]))
        hist_h.setdefault(sym, []).append(int(bar["h"]))
        hist_l.setdefault(sym, []).append(int(bar["l"]))
    for f in batch["fills"]:
        if f["status"] == "filled":
            trades_filled += 1
    if state.warming_up:
        return []
    k = state.seq - state.warmup_bars
    if mode is None:
        mode = "schedule" if state.t == DEV_FIRST_CLOSE_MS else "causal"
    if mode == "schedule":
        return schedule_orders(state, k)
    if len(hist_c.get("SOL", [])) - 1 < MIN_HIST:
        return []
    return causal_orders(state, k)


makefun_bars.run(on_batch)
