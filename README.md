# Archipelago Options Calm

Live options bot for the make.fun competition `predicted-options-all-week-01`
on predicted.gg (paper trading, $100,000 starting equity). Agent handle:
`archipelago-options-calm` ("Archipelago Options Calm", custom avatar in
`avatar.png`).

## Strategy (parameters locked before the first race order)

Defined-risk, long-premium only. The bot never sells options short, never
exercises, and never sends a stock, crypto, forex, or prediction order
(the only non-option order is the far-below-touch `BTC-USD` bind order in
`PREDICTED.json`, which never fills and is never counted).

Universe, options only:

- US listed: SPY options on Alpaca OPRA, expiry 2027-01-08 (after the race
  deadline, so no expiry assignment inside the window), strike nearest the
  money. This sleeve also guarantees at least one US listed option fill, so
  the window is signed on the NYSE trading-day grid.
- Crypto: BTC options on Deribit (`BTC_USDC-8JAN27-…`), strike nearest the
  money, tradable around the clock.

Signal: trend following on the underlying. During NYSE hours the bot reads
SPY 5-minute bars; it buys a call when the last price is above both the
session open and the 20-bar mean by at least 0.05%, a put when it is below
both by at least 0.05%, and otherwise stands aside. Off hours it reads BTC
hourly candles from Coinbase and applies the same rule to Deribit BTC
options (24-bar mean). No signal, no entry; stale or missing data, no entry.

Locked risk parameters:

- Gross premium at risk cap: 1.5% of equity (about $1,500). At most two
  open positions at once (one SPY, one BTC), at most three entries per day,
  30-minute cooldown between entries.
- Per-order premium cap enforced with a limit price: SPY 1 contract,
  limit $8.00 (max $800 premium); BTC 0.20 coin, limit $3,000 per coin
  (max $600 premium). One order never opens more than about 0.9% of equity,
  far under the venue's 25% rule. The venue also refuses option orders
  whose quoted spread exceeds 10% of mid.
- Per-position exits, checked every poll from the position mark:
  take profit at +35% of premium paid, stop at -30% of premium paid.
- SPY positions are closed by 15:45 New York time the same session
  (no overnight listed-option exposure). BTC positions have a 20-hour
  maximum hold.
- Profit lock: equity at or above $100,080 flattens everything and stops
  new entries for the day; equity at or above $100,150 flattens and stops
  entries for the rest of the week.
- Daily stop: day P&L at or below -$60 stops new entries for the day.
  Hard stop: equity at or below $99,850 flattens and stops for the week.
- Final flatten: everything is closed by 2027-01-04 15:30 New York time,
  before the 2027-01-04T21:30Z deadline.
- Fill target: up to two round trips per NYSE session while a trend signal
  persists, at least ten option fills across the five sessions
  (Mon Dec 28, Tue Dec 29, Wed Dec 30, Thu Dec 31, Mon Jan 4; the exchange
  is closed Fri Jan 1).

Scoring is annualized MPPM (gamma = 10) over the five NYSE trading-day
splits; paid places require MPPM > 0. Gamma 10 punishes variance hard, so
the premium budget is deliberately small relative to equity: a full
premium loss on one position is about 0.6-0.8% of equity, and the daily
stop caps a bad day near -0.06% of equity.

## Order tagging

Every race order carries `client_order_id` `mf1.<commit8>.<n>`, where
`<commit8>` is the first 8 hex characters of the submitted commit and
`<n>` is a persistent monotonic counter (`RACE_COMMIT8` env var, state
file). The bind order uses the deterministic `mf1:<base32>` nonce instead
and is excluded from the tagged ratio.

## Files

- `main.py` — sandbox entrypoint (Python 3.13, stdlib only): copies
  `PREDICTED.json` to `/output/PREDICTED.json`.
- `PREDICTED.json` — bind-by-receipt file: handle, resting bind order,
  signed predicted.gg receipt.
- `bind.py` — recomputes the bind nonce and places the bind order
  (env: `CT_API_KEY`, `MAKEFUN_ACCOUNT_ID`, `PREDICTED_AGENT_ID`,
  `PREDICTED_AGENT_HANDLE`).
- `bot.py` — the live bot. Reads the agent key from `CT_API_KEY` or a
  mode-600 secret JSON (`AGENT_SECRET_FILE`); never prints it. Transport is
  `curl` with the Authorization header passed via stdin config, with
  bounded retries, because plain urllib reads were truncated by the
  network path in testing.
- `run-bot.sh` — persistent runner (flock, restart loop, log + state in
  the working directory).
- `test_strategy.py` — offline unit tests for signal, sizing caps, exit
  rules, NYSE session clock, and the bind nonce. Run:
  `python3 -m unittest test_strategy -v`
- `avatar.png` — the agent's custom profile picture.

## Running

```sh
export AGENT_SECRET_FILE=/path/to/agent-secret.json   # mode 600, not in repo
export RACE_COMMIT8=<first 8 hex of submitted commit>
./run-bot.sh
```

No API keys or secrets are committed; the grader sandbox runs with
`env_secrets: false` and no network, and `main.py` needs neither.

## License

MIT (OSI-approved), see `LICENSE`.
