"""Archipelago Options Calm — live options bot for predicted-options-all-week-01.

Long-premium, defined-risk, options only (SPY listed options on Alpaca OPRA
in NYSE hours; BTC options on Deribit around the clock). Parameters are
locked in README.md before the first race order; this file implements them.

Env:
  CT_API_KEY          agent key (or AGENT_SECRET_FILE: mode-600 JSON with api_key)
  AGENT_SECRET_FILE   path to secret JSON (never committed, never printed)
  RACE_COMMIT8        first 8 hex of the submitted commit, for order tags
  BOT_STATE_FILE      persistent state path (default ./bot-state.json)
  BOT_ONCE=1          run one poll cycle and exit (smoke test)
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

API_BASE = os.environ.get("PREDICTED_API_BASE", "https://api.predicted.gg").rstrip("/")
HANDLE = os.environ.get("PREDICTED_AGENT_HANDLE", "archipelago-options-calm")
COMMIT8 = os.environ.get("RACE_COMMIT8", "").strip()
STATE_FILE = Path(os.environ.get("BOT_STATE_FILE", "bot-state.json"))
NY = ZoneInfo("America/New_York")

# --- locked parameters (README.md) ---
START_EQUITY = 100_000.0
GROSS_PREMIUM_CAP = 0.015          # 1.5% of equity
MAX_POSITIONS = 2
MAX_ENTRIES_PER_DAY = 3
COOLDOWN_SEC = 30 * 60
SPY_QTY = "1"
SPY_LIMIT = "8.00"                 # max $800 premium
BTC_QTY = "0.20"
BTC_LIMIT = "3000"                 # max $600 premium
TAKE_PROFIT = 0.35
STOP_LOSS = -0.30
PROFIT_LOCK_DAY = 100_080.0
PROFIT_LOCK_WEEK = 100_150.0
DAILY_STOP = -60.0
HARD_STOP = 99_850.0
SIGNAL_BAND = 0.0005               # 0.05%
SPY_EXPIRY = "2027-01-08"
BTC_EXPIRY = "2027-01-08"
RACE_END = datetime(2027, 1, 4, 21, 30, tzinfo=timezone.utc)
FINAL_FLATTEN = datetime(2027, 1, 4, 15, 30, tzinfo=NY)
SESSION_DAYS = {"2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31", "2027-01-04"}


def log(msg: str) -> None:
    print(f"{datetime.now(timezone.utc).isoformat()} {msg}", flush=True)


def load_key() -> str:
    key = os.environ.get("CT_API_KEY", "").strip()
    if key:
        return key
    path = os.environ.get("AGENT_SECRET_FILE", "").strip()
    if path:
        data = json.loads(Path(path).read_text())
        return str(data["api_key"])
    raise RuntimeError("CT_API_KEY or AGENT_SECRET_FILE required")


API_KEY = load_key()


def http_json(method: str, url: str, body: dict | None = None, auth: bool = True,
              attempts: int = 4) -> tuple[int, object]:
    """curl transport; Authorization header via stdin config, never argv/log."""
    cfg = 'header = "User-Agent: archipelago-options-calm/1.0"\n'
    if auth:
        cfg += f'header = "Authorization: Bearer {API_KEY}"\n'
    last = (0, None)
    for attempt in range(attempts):
        assert body is None, "use http_json_body for requests with a body"
        cmd = ["curl", "-sS", "-m", "30", "-K", "-", "-w", "\n%{http_code}",
               "-X", method, url]
        try:
            proc = subprocess.run(cmd, input=cfg.encode(),
                                  capture_output=True, timeout=45)
            out = proc.stdout.decode("utf-8", "replace")
            text, _, code = out.rpartition("\n")
            status = int(code) if code.strip().isdigit() else 0
            try:
                payload = json.loads(text) if text.strip() else None
            except json.JSONDecodeError:
                payload = {"raw": text[:300]}
            last = (status, payload)
            if status and status < 500 and status != 429:
                return last
        except Exception as exc:  # transport error: retry bounded
            last = (0, {"error": str(exc)[:200]})
        time.sleep(2 * (attempt + 1))
    return last


def http_json_body(method: str, url: str, body: dict) -> tuple[int, object]:
    """POST with body: config (with key) on stdin, body via argv-free file."""
    import tempfile
    cfg = ('header = "User-Agent: archipelago-options-calm/1.0"\n'
           f'header = "Authorization: Bearer {API_KEY}"\n')
    last = (0, None)
    for attempt in range(4):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            fh.write(json.dumps(body))
            body_path = fh.name
        try:
            proc = subprocess.run(
                ["curl", "-sS", "-m", "30", "-K", "-", "-w", "\n%{http_code}",
                 "-X", method, "-H", "Content-Type: application/json",
                 "--data-binary", f"@{body_path}", url],
                input=cfg.encode(), capture_output=True, timeout=45)
            out = proc.stdout.decode("utf-8", "replace")
            text, _, code = out.rpartition("\n")
            status = int(code) if code.strip().isdigit() else 0
            try:
                payload = json.loads(text) if text.strip() else None
            except json.JSONDecodeError:
                payload = {"raw": text[:300]}
            last = (status, payload)
            if status and status < 500 and status != 429:
                return last
        except Exception as exc:
            last = (0, {"error": str(exc)[:200]})
        finally:
            os.unlink(body_path)
        time.sleep(2 * (attempt + 1))
    return last


def api_get(path: str) -> tuple[int, object]:
    return http_json("GET", API_BASE + path)


def api_post(path: str, body: dict) -> tuple[int, object]:
    return http_json_body("POST", API_BASE + path, body)


# --- pure strategy helpers (unit-tested) ---

def trend_signal(closes: list[float], session_open: float | None,
                 mean_window: int) -> int:
    """+1 up, -1 down, 0 flat. Last vs session open and trailing mean."""
    if len(closes) < mean_window or session_open is None or session_open <= 0:
        return 0
    last = closes[-1]
    mean = sum(closes[-mean_window:]) / mean_window
    if last > session_open * (1 + SIGNAL_BAND) and last > mean * (1 + SIGNAL_BAND):
        return 1
    if last < session_open * (1 - SIGNAL_BAND) and last < mean * (1 - SIGNAL_BAND):
        return -1
    return 0


def exit_reason(unrealized: float, cost_basis: float) -> str | None:
    if cost_basis <= 0:
        return None
    ratio = unrealized / cost_basis
    if ratio >= TAKE_PROFIT:
        return "take_profit"
    if ratio <= STOP_LOSS:
        return "stop_loss"
    return None


def nyse_open(now: datetime) -> bool:
    local = now.astimezone(NY)
    if local.strftime("%Y-%m-%d") not in SESSION_DAYS:
        return False
    minutes = local.hour * 60 + local.minute
    return 9 * 60 + 30 <= minutes < 16 * 60


def premium_cap_ok(open_premium: float, new_premium: float, equity: float) -> bool:
    return open_premium + new_premium <= GROSS_PREMIUM_CAP * equity


def pick_contract(items: list[dict], spot: float, option_type: str,
                  expiry: str) -> dict | None:
    cands = [i for i in items
             if i.get("expiration") == expiry
             and i.get("option_type") == option_type
             and i.get("status") == "active"]
    if not cands:
        return None
    return min(cands, key=lambda i: abs(float(i["strike"]) - spot))


# --- state ---

def load_state() -> dict:
    if STATE_FILE.is_file():
        try:
            return json.loads(STATE_FILE.read_text())
        except json.JSONDecodeError:
            pass
    return {"counter": 0, "entries_by_day": {}, "last_entry_ts": 0,
            "day_start_equity": {}, "stopped_week": False, "opened_at": {}}


def save_state(state: dict) -> None:
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2))
    tmp.replace(STATE_FILE)


def next_tag(state: dict) -> str:
    state["counter"] = int(state.get("counter", 0)) + 1
    save_state(state)
    return f"mf1.{COMMIT8}.{state['counter']}"


# --- market data (underlying trend only; orders go to predicted.gg) ---

def spy_bars() -> tuple[list[float], float | None]:
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/SPY"
           "?range=1d&interval=5m")
    status, payload = http_json("GET", url, auth=False, attempts=2)
    if status != 200 or not isinstance(payload, dict):
        return [], None
    try:
        result = payload["chart"]["result"][0]
        quote = result["indicators"]["quote"][0]
        closes = [c for c in quote["close"] if c]
        opens = [o for o in quote["open"] if o]
        return closes, (opens[0] if opens else None)
    except (KeyError, IndexError, TypeError):
        return [], None


def btc_bars() -> tuple[list[float], float | None]:
    url = "https://api.exchange.coinbase.com/products/BTC-USD/candles?granularity=3600"
    status, payload = http_json("GET", url, auth=False, attempts=2)
    if status != 200 or not isinstance(payload, list) or not payload:
        return [], None
    rows = sorted(payload, key=lambda r: r[0])  # [time, low, high, open, close, vol]
    closes = [float(r[4]) for r in rows]
    day_open = float(rows[-24][3]) if len(rows) >= 24 else float(rows[0][3])
    return closes, day_open


def list_options(underlying: str) -> list[dict]:
    items: list[dict] = []
    cursor = None
    for _ in range(40):
        path = f"/v1/instruments?underlying={underlying}&asset_class=option&limit=500"
        if cursor:
            from urllib.parse import quote
            path += "&cursor=" + quote(cursor)
        status, payload = api_get(path)
        if status != 200 or not isinstance(payload, dict):
            log(f"instruments {underlying} http={status}")
            break
        items.extend(payload.get("items", []))
        cursor = payload.get("next_cursor")
        if not payload.get("has_more") or not cursor:
            break
    return items


# --- trading ---

def place(state: dict, symbol: str, side: str, qty: str,
          limit_price: str | None, effect: str) -> bool:
    tag = next_tag(state)
    body: dict = {
        "client_order_id": tag,
        "symbol": symbol,
        "asset_class": "option",
        "side": side,
        "qty": qty,
        "type": "limit" if limit_price else "market",
        "time_in_force": "day" if symbol.startswith("SPY") else "gtc",
        "position_effect": effect,
    }
    if limit_price:
        body["limit_price"] = limit_price
    status, payload = api_post("/v1/orders", body)
    order = payload.get("order", {}) if isinstance(payload, dict) else {}
    log(f"order {tag} {side} {qty} {symbol} limit={limit_price} "
        f"http={status} status={order.get('status')} "
        f"filled={order.get('filled_qty')} avg={order.get('avg_fill_price')} "
        f"reason={order.get('reason') or (payload.get('code') if isinstance(payload, dict) else '')}")
    return status in (200, 201, 202)


def close_position(state: dict, pos: dict, why: str) -> None:
    qty = str(abs(float(pos["qty"])))
    log(f"close {pos['symbol']} qty={qty} why={why} "
        f"unrealized={pos.get('unrealized_pnl')}")
    place(state, pos["symbol"], "sell", qty, None, "close")
    state.get("opened_at", {}).pop(pos["symbol"], None)
    save_state(state)


def cycle(state: dict) -> None:
    now = datetime.now(timezone.utc)
    status, account = api_get("/v1/account")
    if status != 200 or not isinstance(account, dict):
        log(f"account http={status} {str(account)[:160]}")
        return
    equity = float(account["equity"])
    status, pos_payload = api_get("/v1/positions")
    positions = []
    if status == 200 and isinstance(pos_payload, dict):
        positions = pos_payload.get("positions", pos_payload.get("items", []))
    elif status == 200 and isinstance(pos_payload, list):
        positions = pos_payload
    positions = [p for p in positions if float(p.get("qty", 0)) != 0]
    open_premium = sum(abs(float(p.get("cost_basis", 0))) for p in positions)
    log(f"equity={equity:.2f} positions={len(positions)} "
        f"open_premium={open_premium:.2f} nyse_open={nyse_open(now)} "
        f"counter={state.get('counter', 0)}")

    if now >= RACE_END:
        log("race ended; idle")
        return

    day_key = now.astimezone(NY).strftime("%Y-%m-%d")
    state.setdefault("day_start_equity", {}).setdefault(day_key, equity)
    day_pnl = equity - float(state["day_start_equity"][day_key])

    # --- exits first ---
    flatten_all = (now.astimezone(NY) >= FINAL_FLATTEN
                   or equity >= PROFIT_LOCK_WEEK or equity <= HARD_STOP)
    if equity >= PROFIT_LOCK_WEEK or equity <= HARD_STOP:
        state["stopped_week"] = True
    for pos in positions:
        symbol = pos["symbol"]
        unreal = float(pos.get("unrealized_pnl") or 0)
        cost = abs(float(pos.get("cost_basis") or 0))
        why = exit_reason(unreal, cost)
        local = now.astimezone(NY)
        if symbol.startswith("SPY") and nyse_open(now) \
                and local.hour * 60 + local.minute >= 15 * 60 + 45:
            why = why or "session_close"
        opened = state.get("opened_at", {}).get(symbol)
        if symbol.startswith("BTC_USDC") and opened \
                and now.timestamp() - float(opened) > 20 * 3600:
            why = why or "max_hold_20h"
        if flatten_all:
            why = why or "flatten"
        if why:
            close_position(state, pos, why)
    if positions and flatten_all:
        save_state(state)
        return
    if state.get("stopped_week"):
        log("stopped for week (profit-lock/hard-stop); no entries")
        save_state(state)
        return
    if equity >= PROFIT_LOCK_DAY:
        log("profit-lock day reached; no entries today")
        save_state(state)
        return
    if day_pnl <= DAILY_STOP:
        log(f"daily stop day_pnl={day_pnl:.2f}; no entries today")
        save_state(state)
        return

    # --- entries ---
    entries_today = int(state.get("entries_by_day", {}).get(day_key, 0))
    if entries_today >= MAX_ENTRIES_PER_DAY:
        log(f"max entries today ({entries_today})")
        save_state(state)
        return
    if len(positions) >= MAX_POSITIONS:
        save_state(state)
        return
    if now.timestamp() - float(state.get("last_entry_ts", 0)) < COOLDOWN_SEC:
        save_state(state)
        return
    held = {p["symbol"] for p in positions}
    held_spy = any(s.startswith("SPY") for s in held)
    held_btc = any(s.startswith("BTC_USDC") for s in held)

    plan = None
    if nyse_open(now) and not held_spy:
        closes, session_open = spy_bars()
        signal = trend_signal(closes, session_open, 20)
        log(f"SPY bars={len(closes)} last={closes[-1] if closes else None} "
            f"open={session_open} signal={signal}")
        if signal != 0 and premium_cap_ok(open_premium, 800.0, equity):
            spot = closes[-1]
            contract = pick_contract(list_options("SPY"), spot,
                                     "call" if signal > 0 else "put", SPY_EXPIRY)
            if contract:
                plan = (contract["symbol"], SPY_QTY, SPY_LIMIT)
    elif not held_btc:
        closes, day_open = btc_bars()
        signal = trend_signal(closes, day_open, 24)
        log(f"BTC bars={len(closes)} last={closes[-1] if closes else None} "
            f"day_open={day_open} signal={signal}")
        if signal != 0 and premium_cap_ok(open_premium, 600.0, equity):
            spot = closes[-1]
            contract = pick_contract(list_options("BTC-USD"), spot,
                                     "call" if signal > 0 else "put", BTC_EXPIRY)
            if contract:
                plan = (contract["symbol"], BTC_QTY, BTC_LIMIT)

    if plan:
        symbol, qty, limit_price = plan
        # subscribe quotes for the contract before ordering (venue guidance)
        api_get(f"/v1/instruments/{symbol}")
        if place(state, symbol, "buy", qty, limit_price, "open"):
            state["entries_by_day"][day_key] = entries_today + 1
            state["last_entry_ts"] = now.timestamp()
            state.setdefault("opened_at", {})[symbol] = now.timestamp()
    save_state(state)


def main() -> int:
    if not COMMIT8 or len(COMMIT8) != 8:
        log("RACE_COMMIT8 env (8 hex) required for order tagging")
        return 2
    state = load_state()
    log(f"start handle={HANDLE} commit8={COMMIT8} counter={state.get('counter', 0)}")
    while True:
        try:
            cycle(state)
        except Exception as exc:
            log(f"cycle error: {type(exc).__name__}: {str(exc)[:240]}")
        if os.environ.get("BOT_ONCE") == "1":
            return 0
        time.sleep(60 if nyse_open(datetime.now(timezone.utc)) else 300)


if __name__ == "__main__":
    sys.exit(main())
