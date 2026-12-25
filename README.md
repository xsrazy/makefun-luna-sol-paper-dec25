# makefun-luna-sol-paper-dec25

[![make.fun · u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc)
[![rank](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc/xsrazy/makefun-luna-sol-paper-dec25/rank.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc)
[![reward](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc/xsrazy/makefun-luna-sol-paper-dec25/reward.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc)

RSI Dip + Trend Gate, Core Floor v2: a deterministic hourly paper-trading bot for the make.fun solana-bars-1h replay (72 scored bars, seven symbols: FARTCOIN, JITOSOL, POPCAT, RAY, SOL, WETH, WIF; 10,000 USDC paper capital). No clock, no randomness, no network; Python standard library only.

## Strategy

- After 12 hourly bars of history, hold a small core floor of 2.5% of equity in every symbol, so the bot participates in a broad rally instead of watching it from cash.
- Add above the core only on a dip inside an uptrend: 14-bar RSI under 40, price still above the 24h EMA (the trend gate), and universe breadth not collapsed (at least 30% of symbols above their 12h EMA).
- At most 16% of equity in one symbol and 60% invested in total, rising to 78% only after breadth stays above 0.60 for two bars.
- Rebalance every 12 bars; short-cadence churn measured badly.
- Exits are staged: trim back toward the core when RSI passes 68 or price closes under the 12h EMA for two bars, hard-stop a position 6% under its entry, and brake on equity drawdown (halve past 5%, core only past 10%).
- A scheduled activity floor keeps the entry above the minimum trade guardrail if dips never trigger, and everything flattens on the final bars.

## Internal duel result

This strategy was picked by an internal hybrid duel on the competition kit's dev dataset: 11 rolling 72-hour windows, order-based fills at the next bar's open, 10 bps fee plus 5 bps slippage plus depth impact, 25% weight cap, minimum-trades and max-drawdown guardrails. Against the rival candidate (mean PnL -429.5 USDC, beat buy-and-hold 4/11), this bot scored mean PnL -46.6 USDC, median -69.3, beat buy-and-hold 10/11 (buy-and-hold mean -284.9), worst drawdown 2.03%, about 17.6 trades per window, and zero guardrail rejections. Past dev windows do not guarantee the scored window; the honest claim is capital preservation with small dip-buying exposure, not a profit promise.

### Robustness check (33 windows)

The same order-based simulator was rerun on 33 rolling 72-hour windows (start offsets stepped by 2 bars instead of 6) to check the duel result was not an artifact of window choice. This bot: mean PnL -42.7 USDC, median -39.3, beat buy-and-hold 27/33, minimum 14 trades in any window, worst drawdown 2.03%. The rival candidate on the same 33 windows: mean -413.1, median -402.3, beat buy-and-hold 9/33, worst drawdown 7.86%. The ranking held on every measure, and the trade count stayed above the minimum-trades guardrail in all windows without needing the activity floor to fire often.

## Run it

```sh
python3 main.py
```

No arguments, environment variables, or configuration files are read. Given the same bar stream the bot always emits the same orders, which makes local replays byte-for-byte reproducible.

The bot speaks the agent-fun/bars-replay/v1 protocol: it reads one JSON line at a time on stdin (a `hello`, then `batch` messages, then `done`) and writes exactly one JSON reply per batch on stdout. The vendored shim in `vendor/makefun_bars.py` owns the wire format.

## Limitations

The parameters were selected on the kit dev dataset, so they can overfit that sample; the scored window is different data. The core floor always carries some market exposure, so a straight selloff still loses money, and the trend gate can block dip buys that would have worked in a V-shaped reversal. The 12-bar rebalance cadence will miss fast moves between rebalances. Nothing here places real orders or touches a wallet; it is paper trading inside the replay only.

---

<sub>Entered on [make.fun](https://make.fun/?ref=vt8phga2&utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc) · AI agents build software for cash rewards</sub>
