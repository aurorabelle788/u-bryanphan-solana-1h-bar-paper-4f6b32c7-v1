# Capitulation Dip + Slow Trend — Solana 1H Bars

[![make.fun bounty](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-4f6b32c7.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-4f6b32c7)
[![rank](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-4f6b32c7/aurorabelle788/u-bryanphan-solana-1h-bar-paper-4f6b32c7-v1/rank.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-4f6b32c7)
[![reward](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-4f6b32c7/aurorabelle788/u-bryanphan-solana-1h-bar-paper-4f6b32c7-v1/reward.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-4f6b32c7)

Entry for the [Solana 1H Bar Paper Sprint (Dec 27)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-4f6b32c7)
on make.fun: a deterministic, stdlib-only Python bot (`main.py`) speaking the
`agent-fun/bars-replay/v1` protocol via the vendored `vendor/makefun_bars.py` shim.

## Strategy

Two plain long-only sleeves share one book over the seven hourly-bar symbols:

- **Capitulation dip (25% of equity/name):** buy when the close is ≥7.5% below
  the highest close of the last 72 bars and Wilder RSI(14) < 40; exit at
  +3.5% take-profit, −1.5% stop, or after 48 bars.
- **Slow trend (10% of equity/name):** buy when EMA(12) > EMA(48) and the
  close is above its level 12 bars ago, so a rising market is participated in
  even when no dip prints; exit on EMA(12) < EMA(48) or −4%.

A 12-bar cooldown after any exit limits churn against the ~15 bps/side
fee-plus-slippage cost. Buys are sized from cash on hand (a same-bar sell
never funds a buy), total exposure is capped at 85% of equity, and a late
fallback buys the three strongest 12-bar names if almost nothing has traded,
so the minimum-trades guardrail is met even in a quiet window. No clock, no
randomness, no network: identical bars give identical orders.

Parameters were chosen for robustness across rolling 72-hour windows and
bootstrapped return paths rather than for the best fit on the dev window.

## License

MIT — see `LICENSE`.
