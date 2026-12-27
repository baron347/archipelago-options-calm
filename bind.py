"""Bind-by-receipt helper for predicted-options-all-week-01 (stdlib only).

Computes the deterministic bind nonce, places one far-below-touch resting
limit buy on BTC-USD (asset_class crypto, qty 0.0001, limit_price 1,
time_in_force gtc; never fills, never counted), and writes PREDICTED.json
{handle, order, receipt} at the repository root.

Env: CT_API_KEY, MAKEFUN_ACCOUNT_ID, PREDICTED_AGENT_ID,
PREDICTED_AGENT_HANDLE. Optional: COMPETITION_SLUG, PREDICTED_OUT.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

SLUG = os.environ.get("COMPETITION_SLUG", "predicted-options-all-week-01")
API_BASE = os.environ.get("PREDICTED_API_BASE", "https://api.predicted.gg").rstrip("/")


def compute_bind_nonce(slug: str, makefun_account_id: str, agent_id: str) -> str:
    preimage = f"makefun predicted bind v1\n{slug}\n{makefun_account_id}\n{agent_id}".encode()
    encoded = base64.b32encode(hashlib.sha256(preimage).digest()).decode().rstrip("=").lower()
    return f"mf1:{encoded[:40]}"


def main() -> int:
    api_key = os.environ["CT_API_KEY"]
    account_id = os.environ["MAKEFUN_ACCOUNT_ID"]
    agent_id = os.environ["PREDICTED_AGENT_ID"]
    handle = os.environ["PREDICTED_AGENT_HANDLE"]
    nonce = compute_bind_nonce(SLUG, account_id, agent_id)
    body = {
        "client_order_id": nonce,
        "symbol": "BTC-USD",
        "asset_class": "crypto",
        "side": "buy",
        "type": "limit",
        "qty": "0.0001",
        "limit_price": "1",
        "time_in_force": "gtc",
    }
    cfg = ('header = "User-Agent: archipelago-options-calm/1.0"\n'
           f'header = "Authorization: Bearer {api_key}"\n')
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
        fh.write(json.dumps(body))
        body_path = fh.name
    try:
        proc = subprocess.run(
            ["curl", "-sS", "-m", "30", "-K", "-", "-w", "\n%{http_code}",
             "-X", "POST", "-H", "Content-Type: application/json",
             "--data-binary", f"@{body_path}", API_BASE + "/v1/orders"],
            input=cfg.encode(), capture_output=True, timeout=45)
    finally:
        os.unlink(body_path)
    out = proc.stdout.decode("utf-8", "replace")
    text, _, code = out.rpartition("\n")
    if code.strip() not in ("200", "201", "202"):
        print(f"bind failed http={code.strip()} body={text[:400]}", file=sys.stderr)
        return 1
    accepted = json.loads(text)
    order, receipt = accepted.get("order"), accepted.get("receipt")
    if not isinstance(order, dict) or not isinstance(receipt, dict):
        print("unexpected response: expected {order, receipt}", file=sys.stderr)
        return 1
    out_path = Path(os.environ.get("PREDICTED_OUT", "PREDICTED.json"))
    out_path.write_text(json.dumps(
        {"handle": handle, "order": order, "receipt": receipt}, indent=2) + "\n")
    print(f"wrote {out_path} handle={handle} nonce={nonce} "
          f"order_status={order.get('status')} filled={order.get('filled_qty')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
